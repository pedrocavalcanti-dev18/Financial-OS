"""Perfis extensíveis de bancos emissores para o parser PIX.

Cada perfil define identificadores textuais, padrão de data conhecido,
sinônimos de campos, regras específicas de extração (inclusive layouts em
seções multi-linha como Nubank) e rótulos de exibição para a interface.

Apenas bancos com `supported=True` possuem perfil implementado e testado.
Os demais estão listados na estrutura extensível como planejados (`supported=False`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
import unicodedata
from typing import Any

from app.services.date_parser import DateOrder


@dataclass(frozen=True)
class BankProfile:
    id: str
    display_name: str
    supported: bool
    identifiers: tuple[str, ...]
    date_order: DateOrder = "DMY"
    field_labels: dict[str, str] = field(default_factory=dict)
    payer_patterns: tuple[tuple[str, float], ...] = ()
    receiver_patterns: tuple[tuple[str, float], ...] = ()
    payer_section_headers: tuple[str, ...] = ()
    receiver_section_headers: tuple[str, ...] = ()

    def to_metadata(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.display_name,
            "supported": self.supported,
            "date_order": self.date_order,
            "field_labels": dict(self.field_labels),
        }


NUBANK_PROFILE = BankProfile(
    id="nubank",
    display_name="Nubank",
    supported=True,
    identifiers=(
        "nu pagamentos s.a",
        "nu pagamentos - ip",
        "nu pagamentos ip",
        "nu pagamentos",
        "260 - nu pagamentos",
        "nubank",
    ),
    date_order="DMY",
    field_labels={
        "payer_name": "Origem",
        "receiver_name": "Destino",
    },
    payer_patterns=(
        (r"^\s*origem\s*[:;\-–—|]?\s*", 0.95),
        (r"\bconta\s+de\s+origem\s*[:;\-–—|]?\s*", 0.92),
        (r"\bnome\s+da\s+origem\s*[:;\-–—|]?\s*", 0.92),
        (r"\bpagador(?:\s+do\s+pix)?\s*[:;\-–—|]?\s*", 0.92),
    ),
    receiver_patterns=(
        (r"^\s*destino\s*[:;\-–—|]?\s*", 0.95),
        (r"\bconta\s+de\s+destino\s*[:;\-–—|]?\s*", 0.92),
        (r"\bnome\s+do\s+destino\s*[:;\-–—|]?\s*", 0.92),
        (r"\brecebedor(?:\s+do\s+pix)?\s*[:;\-–—|]?\s*", 0.92),
    ),
    payer_section_headers=("origem", "quem pagou", "dados da origem"),
    receiver_section_headers=("destino", "quem recebeu", "dados do destino"),
)

# Perfis implementados e testados
SUPPORTED_BANK_PROFILES: tuple[BankProfile, ...] = (
    NUBANK_PROFILE,
)

# Catálogo extensível para bancos futuros (ainda NÃO implementados/testados)
PLANNED_BANK_PROFILES: tuple[BankProfile, ...] = (
    BankProfile(id="banco_do_brasil", display_name="Banco do Brasil", supported=False, identifiers=("banco do brasil",)),
    BankProfile(id="caixa", display_name="Caixa Econômica Federal", supported=False, identifiers=("caixa economica federal", "caixa economica")),
    BankProfile(id="itau", display_name="Itaú", supported=False, identifiers=("itau unibanco", "itau")),
    BankProfile(id="bradesco", display_name="Bradesco", supported=False, identifiers=("bradesco",)),
    BankProfile(id="santander", display_name="Santander", supported=False, identifiers=("santander",)),
    BankProfile(id="inter", display_name="Inter", supported=False, identifiers=("banco inter", "inter")),
    BankProfile(id="c6_bank", display_name="C6 Bank", supported=False, identifiers=("c6 bank",)),
    BankProfile(id="picpay", display_name="PicPay", supported=False, identifiers=("picpay",)),
    BankProfile(id="mercado_pago", display_name="Mercado Pago", supported=False, identifiers=("mercado pago",)),
)


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return normalized.encode("ascii", "ignore").decode("ascii").lower()


def detect_bank_profile(text: str) -> BankProfile | None:
    """Identifica um perfil de banco suportado a partir do texto OCR."""
    if not text:
        return None
    folded = _fold(text)
    for profile in SUPPORTED_BANK_PROFILES:
        for identifier in sorted(profile.identifiers, key=len, reverse=True):
            if re.search(rf"(?<![a-z0-9]){re.escape(identifier)}(?![a-z0-9])", folded):
                return profile
    return None


def detect_bank_profile_by_name(institution_name: str | None) -> BankProfile | None:
    """Identifica um perfil suportado a partir do nome do banco (ex.: após edição manual)."""
    if not institution_name:
        return None
    return detect_bank_profile(institution_name)


def extract_section_person(
    lines: list[str],
    section_headers: tuple[str, ...],
    stop_headers: tuple[str, ...],
) -> tuple[str | None, float | None, int | None]:
    """Extrai o nome de uma seção multi-linha (ex.: Nubank 'Origem' -> 'Nome' -> 'João Silva')."""
    if not section_headers:
        return None, None, None

    header_re = re.compile(
        r"^\s*(?:" + "|".join(re.escape(h) for h in section_headers) + r")\s*[:;\-–—|]?\s*$",
        re.IGNORECASE,
    )
    stop_re = re.compile(
        r"^\s*(?:" + "|".join(re.escape(h) for h in stop_headers) + r"|id\s+da\s+transacao|"
        r"identificador|end[\-\s]?to[\-\s]?end|valor|tipo\s+de\s+transferencia|"
        r"autenticacao|descricao|mensagem)\b",
        re.IGNORECASE,
    )
    name_label_re = re.compile(r"^\s*nome\s*[:;\-–—|]?\s*", re.IGNORECASE)
    skip_field_re = re.compile(
        r"^\s*(?:cpf|cnpj|instituicao|banco|agencia|conta|tipo\s+de\s+conta|chave)\b",
        re.IGNORECASE,
    )

    for idx, line in enumerate(lines):
        if not header_re.match(_fold(line)):
            continue
        # Procura "Nome" nas próximas linhas dentro da seção (máx 6 linhas)
        for j in range(idx + 1, min(idx + 7, len(lines))):
            candidate = lines[j].strip()
            folded_cand = _fold(candidate)
            if not candidate:
                continue
            if stop_re.match(folded_cand):
                break
            m_name = name_label_re.match(folded_cand)
            if m_name:
                inline_val = candidate[m_name.end() :].strip(" \t:;-–—|")
                if inline_val and re.search(r"[A-Za-zÀ-ÿ]{2,}", inline_val):
                    return inline_val, 0.95, j
                # Valor na linha seguinte ao rótulo "Nome"
                if j + 1 < len(lines):
                    next_val = lines[j + 1].strip(" \t:;-–—|")
                    if (
                        next_val
                        and not stop_re.match(_fold(next_val))
                        and not skip_field_re.match(_fold(next_val))
                        and re.search(r"[A-Za-zÀ-ÿ]{2,}", next_val)
                    ):
                        return next_val, 0.95, j + 1
                break
            if skip_field_re.match(folded_cand):
                continue
            # Se a primeira linha logo após "Origem" já for um nome direto (sem rótulo "Nome")
            if j == idx + 1 and re.search(r"[A-Za-zÀ-ÿ]{2,}", candidate):
                return candidate, 0.90, j
    return None, None, None
