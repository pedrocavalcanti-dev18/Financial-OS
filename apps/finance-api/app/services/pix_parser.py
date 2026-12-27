"""Parser determinístico de comprovantes PIX.

Não usa LLM, modelos generativos ou serviços externos. Interpreta somente o
texto extraído pelo OCR usando regex, perfis extensíveis de bancos e parser
inteligente de datas. Campos não identificados permanecem None (nunca inventados).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as date_cls
from datetime import datetime, timedelta, timezone as tz_cls
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
import unicodedata
from typing import Any

from app.services.bank_profiles import (
    BankProfile,
    detect_bank_profile,
    extract_section_person,
)
from app.services.date_parser import extract_receipt_date

PARSER_VERSION = "pix-parser-1.1"
PARSER_FIELD_NAMES = (
    "amount",
    "date",
    "time",
    "payer_name",
    "receiver_name",
    "financial_institution",
    "transaction_id",
    "end_to_end_id",
    "description",
)
ESSENTIAL_FIELDS = (
    "amount",
    "date",
    "time",
    "payer_name",
    "receiver_name",
    "financial_institution",
    "transaction_id",
)

_FIELD_ALERT_TEXT = {
    "amount": "Valor da transação não identificado.",
    "date": "Data não identificada.",
    "time": "Horário não identificado.",
    "payer_name": "Nome do pagador não identificado.",
    "receiver_name": "Nome do recebedor não identificado.",
    "financial_institution": "Instituição financeira não identificada.",
    "transaction_id": "Identificador da transação não identificado.",
    "end_to_end_id": "Código End-to-End não identificado (campo opcional).",
    "description": "Descrição não identificada (campo opcional).",
}

_MONEY_RE = re.compile(
    r"(?:R\$\s*|RS\s*)?"
    r"(?<![\d.,])("
    r"\d{1,3}(?:\.\d{3})+,\d{2}"
    r"|\d{1,3}(?:,\d{3})+\.\d{2}"
    r"|\d+,\d{2}"
    r"|\d+\.\d{2}"
    r")(?![\d.,])",
    re.IGNORECASE,
)
_MONEY_PREFIX_RE = re.compile(
    r"(?:R\$|RS)\s*"
    r"(?<![\d.,])("
    r"\d{1,3}(?:\.\d{3})+,\d{2}"
    r"|\d{1,3}(?:,\d{3})+\.\d{2}"
    r"|\d+,\d{2}"
    r"|\d+\.\d{2}"
    r")(?![\d.,])",
    re.IGNORECASE,
)
_TIME_RE = re.compile(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?!\d)")
_TZ_RE = re.compile(r"(?<![A-Za-z0-9])(UTC|GMT|BRT|BRST|Z|[+-]\d{2}:?\d{2})\b", re.IGNORECASE)
_E2E_RE = re.compile(r"\b(E[0-9A-Za-z]{31})\b")
_TX_TOKEN_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9._:\-]{5,79})")

_KNOWN_INSTITUTIONS = {
    "nubank": "Nubank",
    "nu pagamentos": "Nubank",
    "nu pagamentos s.a": "Nubank",
    "nu pagamentos - ip": "Nubank",
    "itau": "Itaú",
    "itau unibanco": "Itaú Unibanco",
    "bradesco": "Bradesco",
    "banco do brasil": "Banco do Brasil",
    "santander": "Santander",
    "caixa economica federal": "Caixa Econômica Federal",
    "caixa economica": "Caixa Econômica",
    "caixa": "Caixa",
    "banco inter": "Banco Inter",
    "inter": "Inter",
    "c6 bank": "C6 Bank",
    "c6": "C6 Bank",
    "picpay": "PicPay",
    "mercado pago": "Mercado Pago",
    "pagbank": "PagBank",
    "pagseguro": "PagBank",
    "sicoob": "Sicoob",
    "sicredi": "Sicredi",
    "btg": "BTG Pactual",
    "btg pactual": "BTG Pactual",
    "xp investimentos": "XP Investimentos",
    "banco original": "Banco Original",
    "neon": "Neon",
    "stone": "Stone",
    "will bank": "Will Bank",
    "next": "Next",
    "iti": "Iti",
    "wise": "Wise",
    "revolut": "Revolut",
    "banco pan": "Banco Pan",
    "safra": "Safra",
    "banco sofisa": "Banco Sofisa",
    "banco safra": "Banco Safra",
}

_LABEL_START_RE = re.compile(
    r"^\s*(valor|data|hora|horario|pagador|recebedor|beneficiario|favorecido|"
    r"instituicao|banco|id|identificador|end|descricao|mensagem|tipo|comprovante|"
    r"pix|cpf|cnpj|agencia|conta|chave|nome|origem|destino)\b",
    re.IGNORECASE,
)


@dataclass
class PixParseResult:
    document_type: str
    fields: dict[str, Any]
    missing_fields: list[str]
    alerts: list[str]
    field_confidence: dict[str, float | None]
    parser_version: str = PARSER_VERSION
    bank_profile: dict[str, Any] | None = None
    date_ambiguous: bool = False
    date_format_detected: str | None = None


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    return ascii_text.lower()


def _clean_value(raw: str) -> str:
    value = raw.replace("\u00a0", " ")
    value = value.strip(" \t\r\n:;-–—|=•·")
    value = re.sub(r"\s{2,}", " ", value)
    return value.strip()


def _extract_label_value(
    lines: list[str],
    patterns: list[tuple[str, float]],
    *,
    allow_next_line: bool = True,
) -> tuple[str | None, float | None, int | None]:
    for index, line in enumerate(lines):
        folded = _fold(line)
        for pattern, confidence in patterns:
            match = re.search(pattern, folded, re.IGNORECASE)
            if not match:
                continue
            value = _clean_value(line[match.end() :])
            if value:
                return value, confidence, index
            if not allow_next_line:
                continue
            for next_index in range(index + 1, min(index + 3, len(lines))):
                candidate = _clean_value(lines[next_index])
                if not candidate:
                    continue
                if _LABEL_START_RE.match(_fold(candidate)):
                    break
                return candidate, confidence, next_index
    return None, None, None


def _parse_decimal_money(raw: str) -> Decimal | None:
    if not raw:
        return None
    text = raw.replace("\u00a0", " ")
    match = _MONEY_RE.search(text)
    if not match:
        return None
    token = match.group(1).strip()
    if "," in token and "." in token:
        if token.rfind(",") > token.rfind("."):
            token = token.replace(".", "").replace(",", ".")
        else:
            token = token.replace(",", "")
    elif "," in token:
        if token.count(",") == 1 and len(token.split(",")[1]) == 2:
            token = token.replace(".", "").replace(",", ".")
        else:
            token = token.replace(",", "")
    elif "." in token:
        if token.count(".") > 1:
            token = token.replace(".", "")
        elif len(token.split(".")[1]) == 3 and len(token.split(".")[0]) <= 3:
            token = token.replace(".", "")
    try:
        value = Decimal(token).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None
    if value <= 0:
        return None
    return value


def _extract_amount(lines: list[str]) -> tuple[Decimal | None, float | None, int | None]:
    patterns = [
        (r"\bvalor(?:\s+(?:da\s+transacao|do\s+pix|enviado|recebido|pago))?\s*[:;\-–—|]?\s*", 0.95),
        (r"\bquantia\s*[:;\-–—|]?\s*", 0.9),
        (r"\btotal\s*[:;\-–—|]?\s*", 0.85),
    ]
    raw, confidence, line_idx = _extract_label_value(lines, patterns, allow_next_line=True)
    if raw:
        amount = _parse_decimal_money(raw)
        if amount is not None:
            return amount, confidence or 0.9, line_idx
    for idx, line in enumerate(lines):
        match = _MONEY_PREFIX_RE.search(line)
        if match:
            amount = _parse_decimal_money(match.group(0))
            if amount is not None:
                return amount, 0.8, idx
    return None, None, None


def _extract_time_and_timezone(
    lines: list[str],
    *,
    preferred_line_index: int | None = None,
) -> tuple[str | None, str | None, float | None, int | None]:
    time_labels = r"\b(?:hora|horario)\s*[:;\-–—|]?\s*"
    preferred: list[tuple[int, str, float]] = []
    if preferred_line_index is not None and 0 <= preferred_line_index < len(lines):
        preferred.append((preferred_line_index, lines[preferred_line_index], 0.95))
    for idx, line in enumerate(lines):
        folded = _fold(line)
        if re.search(time_labels, folded) or re.search(r"\bdata\b", folded):
            preferred.append((idx, line, 0.95))
    preferred.extend((idx, line, 0.75) for idx, line in enumerate(lines))

    time_value: str | None = None
    time_conf: float | None = None
    time_line_idx: int | None = None
    timezone_value: str | None = None
    timezone_line: str | None = None
    seen: set[int] = set()
    for idx, line, confidence in preferred:
        if idx in seen:
            continue
        seen.add(idx)
        match = _TIME_RE.search(line)
        if not match:
            continue
        hour = int(match.group(1))
        minute = int(match.group(2))
        second = match.group(3)
        time_value = f"{hour:02d}:{minute:02d}" + (f":{int(second):02d}" if second else "")
        time_conf = confidence
        time_line_idx = idx
        timezone_line = line
        break

    for line in lines:
        if timezone_line is not None and line != timezone_line:
            continue
        tz_match = _TZ_RE.search(line)
        if tz_match:
            timezone_value = tz_match.group(1).strip().upper()
            break
    if timezone_value is None and timezone_line is None:
        tz_match = _TZ_RE.search("\n".join(lines))
        if tz_match:
            timezone_value = tz_match.group(1).strip().upper()

    return time_value, timezone_value, time_conf, time_line_idx


def _build_occurred_at(
    date_value: str | None,
    time_value: str | None,
    timezone_value: str | None,
) -> str | None:
    if not date_value:
        return None
    parsed_date = date_cls.fromisoformat(date_value)
    if time_value:
        parts = [int(part) for part in time_value.split(":")]
        if len(parts) == 2:
            parts.append(0)
        hour, minute, second = parts
    else:
        hour, minute, second = 0, 0, 0
    offset: timedelta | None = None
    if timezone_value:
        if timezone_value in {"UTC", "GMT", "Z"}:
            offset = timedelta(0)
        elif timezone_value == "BRT":
            offset = timedelta(hours=-3)
        elif timezone_value == "BRST":
            offset = timedelta(hours=-2)
        else:
            match = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", timezone_value)
            if match:
                sign = 1 if match.group(1) == "+" else -1
                offset = sign * timedelta(
                    hours=int(match.group(2)), minutes=int(match.group(3))
                )
    tzinfo = tz_cls(offset) if offset is not None else None
    return datetime(
        parsed_date.year, parsed_date.month, parsed_date.day,
        hour, minute, second, tzinfo=tzinfo,
    ).isoformat()


def _validate_person_value(raw: str | None) -> str | None:
    if not raw:
        return None
    value = _clean_value(raw)
    value = re.split(r"\s{2,}", value)[0]
    if len(value) < 2 or len(value) > 240:
        return None
    if not re.search(r"[A-Za-zÀ-ÿ]{2,}", value):
        return None
    if re.fullmatch(r"[\d.\-/*]+", value):
        return None
    return value


def _extract_person(
    lines: list[str],
    label_patterns: list[tuple[str, float]],
) -> tuple[str | None, float | None, int | None]:
    raw, confidence, line_idx = _extract_label_value(
        lines, label_patterns, allow_next_line=True
    )
    value = _validate_person_value(raw)
    if not value:
        return None, None, None
    return value, confidence, line_idx


def _extract_institution(
    lines: list[str],
    bank_profile: BankProfile | None = None,
) -> tuple[str | None, float | None, int | None]:
    if bank_profile is not None:
        # Localiza linha correspondente para confiança por campo
        for idx, line in enumerate(lines):
            folded_line = _fold(line)
            for ident in bank_profile.identifiers:
                if re.search(rf"(?<![a-z0-9]){re.escape(ident)}(?![a-z0-9])", folded_line):
                    return bank_profile.display_name, 0.92, idx
        return bank_profile.display_name, 0.9, None

    full_text = "\n".join(lines)
    folded_full = _fold(full_text)
    for key in sorted(_KNOWN_INSTITUTIONS, key=len, reverse=True):
        if re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", folded_full):
            line_idx = next(
                (
                    idx
                    for idx, line in enumerate(lines)
                    if re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", _fold(line))
                ),
                None,
            )
            return _KNOWN_INSTITUTIONS[key], 0.85, line_idx

    patterns = [
        (r"\binstituicao(?:\s+financeira)?\s*[:;\-–—|]?\s*", 0.95),
        (r"\bemitido\s+por\s*[:;\-–—|]?\s*", 0.9),
        (r"\bprocessado\s+por\s*[:;\-–—|]?\s*", 0.9),
        (r"\bbanco\s*[:;\-–—|]?\s*", 0.85),
    ]
    raw, confidence, line_idx = _extract_label_value(lines, patterns, allow_next_line=True)
    if not raw:
        return None, None, None
    value = _clean_value(raw)
    if len(value) < 2 or len(value) > 160:
        return None, None, None
    if not re.search(r"[A-Za-zÀ-ÿ]{2,}", value):
        return None, None, None
    return value, confidence, line_idx


def _extract_transaction_id(lines: list[str]) -> tuple[str | None, float | None, int | None]:
    patterns = [
        (r"\bid\s+da\s+transacao\s*[:;\-–—|]?\s*", 0.95),
        (r"\bidentificador\s+da\s+transacao\s*[:;\-–—|]?\s*", 0.95),
        (r"\bidentificador\s+(?:do\s+)?pix\s*[:;\-–—|]?\s*", 0.95),
        (r"\bcodigo\s+da\s+transacao\s*[:;\-–—|]?\s*", 0.95),
        (r"\bnumero\s+de\s+controle\s*[:;\-–—|]?\s*", 0.9),
        (r"\bnro\.?\s*unico\s*[:;\-–—|]?\s*", 0.9),
        (r"\bid\s+transacao\s*[:;\-–—|]?\s*", 0.9),
        (r"\bid\s+do\s+pix\s*[:;\-–—|]?\s*", 0.9),
        (r"\bautenticacao\s*[:;\-–—|]?\s*", 0.85),
    ]
    raw, confidence, line_idx = _extract_label_value(lines, patterns, allow_next_line=True)
    if not raw:
        return None, None, None
    match = _TX_TOKEN_RE.search(raw.replace(" ", ""))
    if not match:
        return None, None, None
    value = match.group(1).strip(".-:")
    if len(value) < 6:
        return None, None, None
    return value, confidence, line_idx


def _extract_end_to_end(lines: list[str], text: str) -> tuple[str | None, float | None, int | None]:
    for idx, line in enumerate(lines):
        compact_line = re.sub(r"[ \t\u00a0]+", "", line)
        match = _E2E_RE.search(compact_line)
        if match:
            return match.group(1).upper(), 0.95, idx
    compact = re.sub(r"[ \t\u00a0]+", "", text)
    match = _E2E_RE.search(compact)
    if not match:
        return None, None, None
    return match.group(1).upper(), 0.95, None


def _extract_description(lines: list[str]) -> tuple[str | None, float | None, int | None]:
    patterns = [
        (r"\bdescricao\s*[:;\-–—|]?\s*", 0.9),
        (r"\bmensagem\s*[:;\-–—|]?\s*", 0.85),
        (r"\binformacao\s+adicional\s*[:;\-–—|]?\s*", 0.85),
        (r"\bobservacao\s*[:;\-–—|]?\s*", 0.8),
        (r"\bmotivo\s*[:;\-–—|]?\s*", 0.8),
        (r"\bfinalidade\s*[:;\-–—|]?\s*", 0.8),
    ]
    raw, confidence, line_idx = _extract_label_value(lines, patterns, allow_next_line=True)
    if not raw:
        return None, None, None
    value = _clean_value(raw)
    if not value:
        return None, None, None
    return value[:500], confidence, line_idx


def _detect_document_type(folded_text: str, end_to_end_id: str | None) -> str:
    if re.search(r"\bpix\b", folded_text) or end_to_end_id:
        return "comprovante_pix"
    if "comprovante" in folded_text:
        if any(word in folded_text for word in ("transferencia", "pagamento", "bancario")):
            return "comprovante_bancario"
        return "comprovante"
    return "desconhecido"


def missing_field_alerts(fields: dict[str, Any]) -> list[str]:
    return [
        _FIELD_ALERT_TEXT[name]
        for name in PARSER_FIELD_NAMES
        if fields.get(name) is None
    ]


def _token_ocr_confidence(
    raw_value: Any,
    line_index: int | None,
    *,
    line_confidences: list[float] | None,
    word_confidences: list[tuple[str, float]] | None,
    fallback_ocr_confidence: float | None,
) -> float | None:
    """Calcula confiança real do OCR para um campo específico usando tokens/linha."""
    # 1. Tenta confiança direta das palavras OCR que correspondem ao valor extraído
    if word_confidences and raw_value is not None:
        value_tokens = [
            tok for tok in re.findall(r"[A-Za-zÀ-ÿ0-9]+", _fold(str(raw_value))) if len(tok) >= 2
        ]
        if value_tokens:
            matched_confs: list[float] = []
            for word, wconf in word_confidences:
                folded_word = _fold(word)
                if any(tok in folded_word or folded_word in tok for tok in value_tokens if len(folded_word) >= 2):
                    matched_confs.append(wconf)
            if matched_confs:
                return sum(matched_confs) / len(matched_confs)

    # 2. Usa a confiança real da linha onde o campo foi encontrado
    if line_confidences and line_index is not None and 0 <= line_index < len(line_confidences):
        return line_confidences[line_index]

    # 3. Fallback para média global (ex.: testes unitários de texto puro)
    return fallback_ocr_confidence


def _field_confidence(
    present: bool,
    rule_confidence: float | None,
    ocr_factor: float | None,
    *,
    cap: float | None = None,
) -> float | None:
    if not present or rule_confidence is None:
        return None
    factor = 1.0 if ocr_factor is None else max(0.0, min(1.0, ocr_factor))
    score = max(0.05, min(1.0, rule_confidence * factor))
    if cap is not None:
        score = min(score, cap)
    return round(score, 2)


def parse_pix_text(
    raw_text: str,
    *,
    ocr_confidence: float | None = None,
    line_confidences: list[float] | None = None,
    word_confidences: list[tuple[str, float]] | None = None,
) -> PixParseResult:
    text = (raw_text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    folded_full = _fold(text)

    # 1. Identifica perfil do banco emissor (arquitetura extensível; Nubank implementado)
    bank_profile = detect_bank_profile(text)
    bank_date_order = bank_profile.date_order if bank_profile is not None else None

    # 2. Valor, data inteligente e horário/fuso
    amount, amount_conf, amount_line = _extract_amount(lines)
    date_result = extract_receipt_date(
        lines,
        full_text=text,
        bank_date_order=bank_date_order,
    )
    date_value = date_result.iso_date
    date_conf = date_result.confidence
    date_line = date_result.line_index

    time_value, timezone_value, time_conf, time_line = _extract_time_and_timezone(
        lines, preferred_line_index=date_line
    )

    # 3. Pagador / Recebedor (priorizando perfil do banco quando identificado)
    generic_payer_patterns: list[tuple[str, float]] = [
        (r"\bnome\s+do\s+pagador\s*[:;\-–—|]?\s*", 0.95),
        (r"\bpagador(?:\s+do\s+pix)?\s*[:;\-–—|]?\s*", 0.95),
        (r"\bpago\s+por\s*[:;\-–—|]?\s*", 0.9),
        (r"\bremetente\s*[:;\-–—|]?\s*", 0.9),
        (r"\bconta\s+de\s+origem\s*[:;\-–—|]?\s*", 0.85),
        (r"^\s*origem\s*[:;\-–—|]?\s*", 0.85),
        (r"^\s*de\s*[:;\-–—|]\s*", 0.85),
    ]
    generic_receiver_patterns: list[tuple[str, float]] = [
        (r"\bnome\s+do\s+recebedor\s*[:;\-–—|]?\s*", 0.95),
        (r"\brecebedor(?:\s+do\s+pix)?\s*[:;\-–—|]?\s*", 0.95),
        (r"\bbeneficiario\s*[:;\-–—|]?\s*", 0.9),
        (r"\bfavorecido\s*[:;\-–—|]?\s*", 0.9),
        (r"\bdestinatario\s*[:;\-–—|]?\s*", 0.85),
        (r"\bconta\s+de\s+destino\s*[:;\-–—|]?\s*", 0.85),
        (r"^\s*destino\s*[:;\-–—|]?\s*", 0.85),
        (r"^\s*para\s*[:;\-–—|]\s*", 0.85),
    ]

    payer_name: str | None = None
    payer_conf: float | None = None
    payer_line: int | None = None
    receiver_name: str | None = None
    receiver_conf: float | None = None
    receiver_line: int | None = None

    if bank_profile is not None:
        # Primeiro tenta extração por seção multi-linha (ex.: Nubank Origem -> Nome -> ...)
        if bank_profile.payer_section_headers:
            sec_val, sec_conf, sec_line = extract_section_person(
                lines,
                bank_profile.payer_section_headers,
                bank_profile.receiver_section_headers,
            )
            valid = _validate_person_value(sec_val)
            if valid:
                payer_name, payer_conf, payer_line = valid, sec_conf, sec_line
        if bank_profile.receiver_section_headers:
            sec_val, sec_conf, sec_line = extract_section_person(
                lines,
                bank_profile.receiver_section_headers,
                bank_profile.payer_section_headers,
            )
            valid = _validate_person_value(sec_val)
            if valid:
                receiver_name, receiver_conf, receiver_line = valid, sec_conf, sec_line

        if payer_name is None and bank_profile.payer_patterns:
            payer_name, payer_conf, payer_line = _extract_person(
                lines, list(bank_profile.payer_patterns)
            )
        if receiver_name is None and bank_profile.receiver_patterns:
            receiver_name, receiver_conf, receiver_line = _extract_person(
                lines, list(bank_profile.receiver_patterns)
            )

    if payer_name is None:
        payer_name, payer_conf, payer_line = _extract_person(lines, generic_payer_patterns)
    if receiver_name is None:
        receiver_name, receiver_conf, receiver_line = _extract_person(lines, generic_receiver_patterns)

    institution, institution_conf, institution_line = _extract_institution(
        lines, bank_profile=bank_profile
    )
    transaction_id, tx_conf, tx_line = _extract_transaction_id(lines)
    end_to_end_id, e2e_conf, e2e_line = _extract_end_to_end(lines, text)
    description, description_conf, description_line = _extract_description(lines)
    document_type = _detect_document_type(folded_full, end_to_end_id)
    occurred_at = _build_occurred_at(date_value, time_value, timezone_value)

    fields: dict[str, Any] = {
        "amount": amount,
        "date": date_value,
        "time": time_value,
        "timezone": timezone_value,
        "occurred_at": occurred_at,
        "payer_name": payer_name,
        "receiver_name": receiver_name,
        "financial_institution": institution,
        "transaction_id": transaction_id,
        "end_to_end_id": end_to_end_id,
        "description": description,
        "document_type": document_type,
    }
    rule_specs: dict[str, tuple[float | None, Any, int | None, Any, float | None]] = {
        "amount": (amount_conf, amount, amount_line, amount, None),
        "date": (
            date_conf,
            date_value,
            date_line,
            date_result.raw_match or date_value,
            0.55 if date_result.is_ambiguous else None,
        ),
        "time": (time_conf, time_value, time_line, time_value, None),
        "payer_name": (payer_conf, payer_name, payer_line, payer_name, None),
        "receiver_name": (receiver_conf, receiver_name, receiver_line, receiver_name, None),
        "financial_institution": (
            institution_conf,
            institution,
            institution_line,
            institution,
            None,
        ),
        "transaction_id": (tx_conf, transaction_id, tx_line, transaction_id, None),
        "end_to_end_id": (e2e_conf, end_to_end_id, e2e_line, end_to_end_id, None),
        "description": (description_conf, description, description_line, description, None),
    }

    field_confidence: dict[str, float | None] = {}
    for name in PARSER_FIELD_NAMES:
        r_conf, val, l_idx, match_token, cap = rule_specs[name]
        if val is None:
            field_confidence[name] = None
            continue
        field_ocr = _token_ocr_confidence(
            match_token,
            l_idx,
            line_confidences=line_confidences,
            word_confidences=word_confidences,
            fallback_ocr_confidence=ocr_confidence,
        )
        field_confidence[name] = _field_confidence(
            True, r_conf, field_ocr, cap=cap
        )

    missing_fields = [
        name for name in PARSER_FIELD_NAMES if fields[name] is None
    ]
    alerts: list[str] = missing_field_alerts(fields)
    if date_result.is_ambiguous and date_result.ambiguity_alert:
        alerts.append(date_result.ambiguity_alert)
    if document_type == "desconhecido":
        alerts.append("Tipo de comprovante não identificado.")
    if date_value and time_value and timezone_value is None:
        alerts.append("Fuso horário não informado no comprovante.")

    return PixParseResult(
        document_type=document_type,
        fields=fields,
        missing_fields=missing_fields,
        alerts=alerts,
        field_confidence=field_confidence,
        bank_profile=bank_profile.to_metadata() if bank_profile is not None else None,
        date_ambiguous=date_result.is_ambiguous,
        date_format_detected=date_result.format_detected,
    )
