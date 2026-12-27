"""Parser determinístico de datas para comprovantes PIX.

Suporta formatos numéricos e textuais em português e inglês, abreviações,
anos de 2 e 4 dígitos, contexto do banco/idioma, detecção de ambiguidade,
rejeição de datas impossíveis e filtragem de datas de vencimento/processamento.
Sem LLM ou serviços externos.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date as date_cls
import re
import unicodedata
from typing import Literal

DateOrder = Literal["DMY", "MDY", "YMD"]

MONTH_MAP: dict[str, int] = {
    # Português completo
    "janeiro": 1,
    "fevereiro": 2,
    "marco": 3,
    "abril": 4,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "agosto": 8,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12,
    # Português abreviado
    "jan": 1,
    "fev": 2,
    "mar": 3,
    "abr": 4,
    "mai": 5,
    "jun": 6,
    "jul": 7,
    "ago": 8,
    "set": 9,
    "out": 10,
    "nov": 11,
    "dez": 12,
    # Inglês completo
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
    # Inglês abreviado
    "feb": 2,
    "apr": 4,
    "aug": 8,
    "sep": 9,
    "sept": 9,
    "oct": 10,
    "dec": 12,
}

_MONTH_PATTERN = "|".join(sorted(MONTH_MAP.keys(), key=len, reverse=True))

# 2026-12-12 ou 2026/12/12
_DATE_YMD_RE = re.compile(r"(?<!\d)(\d{4})[\/\-](\d{1,2})[\/\-](\d{1,2})(?!\d)")

# 12/12/2026, 12/12/26, 12-12-2026, 12.12.2026
_DATE_NUMERIC_RE = re.compile(
    r"(?<!\d)(\d{1,2})([\/\-.])(\d{1,2})\2(\d{2}|\d{4})(?!\d)"
)

# 12 DEZ 2026, 12 de Dezembro de 2026, 12 dezembro 2026, 12 Dec 2026, 12/Dec/2026, 12-DEZ-26
_DATE_DMY_TEXT_RE = re.compile(
    rf"(?<!\d)(\d{{1,2}})(?:\s+de\s+|\s*[\/\-.]\s*|\s+)"
    rf"({_MONTH_PATTERN})\.?"
    rf"(?:\s+de\s+|\s*[\/\-.]\s*|,?\s+)(\d{{2}}|\d{{4}})(?!\d)",
    re.IGNORECASE,
)

# Dec 12, 2026 / December 12, 2026 / Dec. 12 2026
_DATE_MDY_TEXT_RE = re.compile(
    rf"(?<![a-z])({_MONTH_PATTERN})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{2}}|\d{{4}})(?!\d)",
    re.IGNORECASE,
)

# Rótulos que indicam explicitamente data da transação (alta prioridade)
_TX_DATE_LABEL_RE = re.compile(
    r"\b(?:data(?:\s+(?:da\s+transacao|do\s+pix|da\s+transferencia|do\s+pagamento|"
    r"e\s+hora|hora))?|realizado\s+em|efetuado\s+em|pago\s+em|date(?:\s+of\s+transaction)?)\b",
    re.IGNORECASE,
)

# Rótulos que NÃO representam a data principal do comprovante (vencimento, validade, processamento, etc.)
_NON_TX_DATE_LABEL_RE = re.compile(
    r"\b(?:vencimento|vence\s+em|data\s+de\s+vencimento|data\s+limite|validade|"
    r"valido\s+ate|expira(?:cao)?|due\s+date|expiration|agendad[oa]\s+para|"
    r"data\s+de\s+agendamento|data\s+de\s+processamento|processado\s+em|"
    r"processing\s+date|nascimento|data\s+de\s+emissao\s+do\s+extrato)\b",
    re.IGNORECASE,
)

_PT_BR_MARKERS_RE = re.compile(
    r"\b(?:pix|comprovante|transferencia|pagador|recebedor|instituicao|"
    r"horario|beneficiario|favorecido|cpf|cnpj|brt|brst|origem|destino|"
    r"descricao|valor|realizado|efetuado|agencia|conta)\b|r\$",
    re.IGNORECASE,
)

_EN_US_MARKERS_RE = re.compile(
    r"\b(?:receipt|payment\s+confirmation|transaction\s+date|payer|receiver|"
    r"usd|amount|wire\s+transfer|am|pm)\b|\$",
    re.IGNORECASE,
)


@dataclass
class ParsedDateResult:
    iso_date: str | None
    confidence: float | None
    line_index: int | None
    raw_match: str | None
    is_ambiguous: bool = False
    ambiguity_alert: str | None = None
    format_detected: str | None = None


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return normalized.encode("ascii", "ignore").decode("ascii").lower()


def _normalize_year(year: int) -> int | None:
    if year < 100:
        year = 2000 + year if year < 70 else 1900 + year
    if year < 1990 or year > 2100:
        return None
    return year


def _valid_date(year: int, month: int, day: int) -> date_cls | None:
    norm_year = _normalize_year(year)
    if norm_year is None:
        return None
    try:
        return date_cls(norm_year, month, day)
    except ValueError:
        return None


def _detect_language_date_order(folded_full: str) -> tuple[DateOrder | None, bool]:
    """Retorna (ordem_preferida, contexto_forte)."""
    pt_hits = len(_PT_BR_MARKERS_RE.findall(folded_full))
    en_hits = len(_EN_US_MARKERS_RE.findall(folded_full))
    if pt_hits >= 2 and pt_hits >= en_hits * 2:
        return "DMY", True
    if en_hits >= 2 and pt_hits == 0:
        return "MDY", True
    if pt_hits > en_hits:
        return "DMY", False
    if en_hits > pt_hits:
        return "MDY", False
    return None, False


def _parse_date_in_line(
    line: str,
    *,
    bank_date_order: DateOrder | None,
    lang_date_order: DateOrder | None,
    has_strong_lang: bool,
    base_confidence: float,
    line_index: int,
) -> ParsedDateResult | None:
    folded = _fold(line)

    # 1. Formatos textuais com mês (nunca ambíguos): 12 DEZ 2026, 12 de Dezembro de 2026, 12/Dec/2026
    m = _DATE_DMY_TEXT_RE.search(folded)
    if m:
        day = int(m.group(1))
        month = MONTH_MAP.get(m.group(2).lower())
        year = int(m.group(3))
        if month is not None:
            parsed = _valid_date(year, month, day)
            if parsed is not None:
                return ParsedDateResult(
                    iso_date=parsed.isoformat(),
                    confidence=min(0.98, base_confidence + 0.02),
                    line_index=line_index,
                    raw_match=m.group(0),
                    is_ambiguous=False,
                    format_detected="dmy_text",
                )

    # 2. Formatos textuais em inglês (nunca ambíguos): Dec 12, 2026 / December 12, 2026
    m = _DATE_MDY_TEXT_RE.search(folded)
    if m:
        month = MONTH_MAP.get(m.group(1).lower())
        day = int(m.group(2))
        year = int(m.group(3))
        if month is not None:
            parsed = _valid_date(year, month, day)
            if parsed is not None:
                return ParsedDateResult(
                    iso_date=parsed.isoformat(),
                    confidence=min(0.98, base_confidence + 0.02),
                    line_index=line_index,
                    raw_match=m.group(0),
                    is_ambiguous=False,
                    format_detected="mdy_text",
                )

    # 3. ISO / YMD (nunca ambíguo): 2026-12-12, 2026/12/12
    m = _DATE_YMD_RE.search(folded)
    if m:
        parsed = _valid_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if parsed is not None:
            return ParsedDateResult(
                iso_date=parsed.isoformat(),
                confidence=base_confidence,
                line_index=line_index,
                raw_match=m.group(0),
                is_ambiguous=False,
                format_detected="ymd",
            )

    # 4. Numérico: DD/MM/YYYY, DD/MM/YY, DD-MM-YYYY, DD.MM.YYYY ou MM/DD/YYYY
    for m in _DATE_NUMERIC_RE.finditer(folded):
        first = int(m.group(1))
        second = int(m.group(3))
        year = int(m.group(4))
        raw = m.group(0)

        # Se primeiro > 12 -> certamente DMY
        if first > 12 and second <= 12:
            parsed = _valid_date(year, second, first)
            if parsed is not None:
                return ParsedDateResult(
                    iso_date=parsed.isoformat(),
                    confidence=base_confidence,
                    line_index=line_index,
                    raw_match=raw,
                    is_ambiguous=False,
                    format_detected="dmy_numeric",
                )
            continue

        # Se segundo > 12 -> certamente MDY
        if second > 12 and first <= 12:
            parsed = _valid_date(year, first, second)
            if parsed is not None:
                return ParsedDateResult(
                    iso_date=parsed.isoformat(),
                    confidence=base_confidence,
                    line_index=line_index,
                    raw_match=raw,
                    is_ambiguous=False,
                    format_detected="mdy_numeric",
                )
            continue

        # Se ambos > 12 ou algum == 0 -> impossível
        if first == 0 or second == 0 or (first > 12 and second > 12):
            continue

        # Se iguais (ex.: 12/12/2026) -> não há ambiguidade
        if first == second:
            parsed = _valid_date(year, second, first)
            if parsed is not None:
                return ParsedDateResult(
                    iso_date=parsed.isoformat(),
                    confidence=base_confidence,
                    line_index=line_index,
                    raw_match=raw,
                    is_ambiguous=False,
                    format_detected="symmetric_numeric",
                )
            continue

        # Ambos entre 1 e 12 e diferentes (ex.: 05/06/2026) -> potencialmente ambíguo
        preferred_order = bank_date_order or lang_date_order or "DMY"
        if preferred_order == "MDY":
            parsed = _valid_date(year, first, second)
            fmt = "mdy_numeric_ambiguous"
        else:
            parsed = _valid_date(year, second, first)
            fmt = "dmy_numeric_ambiguous"
        if parsed is None:
            continue

        # Se o perfil do banco foi identificado, o padrão do banco desambigua com confiança
        if bank_date_order is not None:
            return ParsedDateResult(
                iso_date=parsed.isoformat(),
                confidence=min(base_confidence, 0.88),
                line_index=line_index,
                raw_match=raw,
                is_ambiguous=False,
                format_detected=f"{bank_date_order.lower()}_bank_profile",
            )

        # Sem perfil de banco conhecido: sinalizar ambiguidade para conferência humana
        alt_dmy = f"{first:02d}/{second:02d}"
        alt_mdy = f"{second:02d}/{first:02d}"
        conf = 0.55 if has_strong_lang else 0.45
        return ParsedDateResult(
            iso_date=parsed.isoformat(),
            confidence=min(base_confidence, conf),
            line_index=line_index,
            raw_match=raw,
            is_ambiguous=True,
            ambiguity_alert=(
                f"Data numérica ambígua ({raw} pode representar {alt_dmy} ou {alt_mdy}); "
                "confirme manualmente."
            ),
            format_detected=fmt,
        )

    return None


def extract_receipt_date(
    lines: list[str],
    *,
    full_text: str,
    bank_date_order: DateOrder | None = None,
) -> ParsedDateResult:
    """Extrai a data da transação do comprovante respeitando prioridade e contexto."""
    folded_full = _fold(full_text)
    lang_order, has_strong_lang = _detect_language_date_order(folded_full)

    # Agrupar linhas por prioridade:
    # 1) Linhas com rótulo explícito de data da transação (e sem rótulo de vencimento/processamento)
    # 2) Linhas imediatamente após um rótulo de data (ex.: "Data\n12 DEZ 2026")
    # 3) Demais linhas sem rótulo de vencimento/processamento (ex.: cabeçalho Nubank "12 DEZ 2026 - 14:35:20")
    candidates: list[tuple[int, str, float]] = []
    excluded_indices: set[int] = set()

    for idx, line in enumerate(lines):
        folded = _fold(line)
        if _NON_TX_DATE_LABEL_RE.search(folded):
            excluded_indices.add(idx)
            continue
        if _TX_DATE_LABEL_RE.search(folded):
            candidates.append((idx, line, 0.95))
            # Também checar próxima linha caso a data esteja na linha seguinte
            if idx + 1 < len(lines) and not _NON_TX_DATE_LABEL_RE.search(_fold(lines[idx + 1])):
                candidates.append((idx + 1, lines[idx + 1], 0.92))

    for idx, line in enumerate(lines):
        if idx in excluded_indices:
            continue
        candidates.append((idx, line, 0.80))

    seen_indices: set[int] = set()
    for idx, line, base_conf in candidates:
        if idx in seen_indices:
            continue
        seen_indices.add(idx)
        result = _parse_date_in_line(
            line,
            bank_date_order=bank_date_order,
            lang_date_order=lang_order,
            has_strong_lang=has_strong_lang,
            base_confidence=base_conf,
            line_index=idx,
        )
        if result is not None:
            return result

    return ParsedDateResult(
        iso_date=None,
        confidence=None,
        line_index=None,
        raw_match=None,
    )
