"""Testes automatizados do parser de datas, perfis bancários (Nubank) e confiança por campo."""
from __future__ import annotations

from decimal import Decimal
import pytest

from app.services.bank_profiles import (
    PLANNED_BANK_PROFILES,
    SUPPORTED_BANK_PROFILES,
    detect_bank_profile,
)
from app.services.date_parser import extract_receipt_date
from app.services.pix_parser import parse_pix_text


@pytest.mark.parametrize(
    "raw_date,expected_iso",
    [
        ("12/12/2026", "2026-12-12"),
        ("12/12/26", "2026-12-12"),
        ("12-12-2026", "2026-12-12"),
        ("12.12.2026", "2026-12-12"),
        ("2026-12-12", "2026-12-12"),
        ("2026/12/12", "2026-12-12"),
        ("12 DEZ 2026", "2026-12-12"),
        ("12 de Dezembro de 2026", "2026-12-12"),
        ("12 dezembro 2026", "2026-12-12"),
        ("12 Dec 2026", "2026-12-12"),
        ("Dec 12, 2026", "2026-12-12"),
        ("December 12, 2026", "2026-12-12"),
        ("12/Dec/2026", "2026-12-12"),
        ("12/DEZ/2026", "2026-12-12"),
        ("05 JAN 2026", "2026-01-05"),
        ("14 FEV 2026", "2026-02-14"),
        ("03 Março 2026", "2026-03-03"),
        ("21 ABR 2026", "2026-04-21"),
        ("01 MAI 2026", "2026-05-01"),
        ("15 JUN 2026", "2026-06-15"),
        ("09 JUL 2026", "2026-07-09"),
        ("18 AGO 2026", "2026-08-18"),
        ("07 SET 2026", "2026-09-07"),
        ("12 OUT 2026", "2026-10-12"),
        ("15 NOV 2026", "2026-11-15"),
        ("Feb 14, 2026", "2026-02-14"),
        ("April 21, 2026", "2026-04-21"),
        ("May 1, 2026", "2026-05-01"),
        ("Aug 18, 2026", "2026-08-18"),
        ("Sept 7, 2026", "2026-09-07"),
        ("Oct 12, 2026", "2026-10-12"),
        ("24/12/26", "2026-12-24"),
        ("12/24/2026", "2026-12-24"),
    ],
)
def test_date_parser_all_supported_formats(raw_date: str, expected_iso: str) -> None:
    text = f"COMPROVANTE PIX\nData: {raw_date}\nValor: R$ 50,00"
    result = extract_receipt_date(text.splitlines(), full_text=text)
    assert result.iso_date == expected_iso, f"Falhou para {raw_date}: {result}"
    assert result.is_ambiguous is False


@pytest.mark.parametrize(
    "invalid_date",
    [
        "31/02/2026",
        "29/02/2025",
        "32/01/2026",
        "00/12/2026",
        "13/13/2026",
        "32 DEZ 2026",
        "Feb 30, 2026",
    ],
)
def test_date_parser_rejects_invalid_dates(invalid_date: str) -> None:
    text = f"COMPROVANTE PIX\nData: {invalid_date}\nValor: R$ 50,00"
    result = extract_receipt_date(text.splitlines(), full_text=text)
    assert result.iso_date is None


def test_date_parser_flags_ambiguous_date_without_bank_profile() -> None:
    text = "COMPROVANTE PIX\nData: 05/06/2026\nValor: R$ 50,00"
    parsed = parse_pix_text(text, ocr_confidence=0.9)
    assert parsed.fields["date"] == "2026-06-05"
    assert parsed.date_ambiguous is True
    assert parsed.field_confidence["date"] is not None
    assert parsed.field_confidence["date"] <= 0.55
    assert any("ambígua" in alert.lower() for alert in parsed.alerts)


def test_date_parser_disambiguates_with_english_context() -> None:
    text = "Payment Receipt\nDate: 05/06/2026\nAmount: $50.00"
    result = extract_receipt_date(text.splitlines(), full_text=text)
    assert result.iso_date == "2026-05-06"
    assert result.is_ambiguous is True


def test_date_parser_disambiguates_with_bank_profile() -> None:
    text = "Nubank\nComprovante Pix\nData: 05/06/2026\nValor: R$ 50,00"
    parsed = parse_pix_text(text, ocr_confidence=0.9)
    assert parsed.fields["date"] == "2026-06-05"
    assert parsed.date_ambiguous is False
    assert parsed.bank_profile is not None
    assert parsed.bank_profile["id"] == "nubank"


def test_date_parser_ignores_due_date_and_processing_date() -> None:
    text = "\n".join(
        [
            "COMPROVANTE PIX",
            "Data de vencimento: 30/12/2026",
            "Data de processamento: 26/12/2026",
            "Data da transacao: 12 DEZ 2026",
            "Horario: 14:35:20 BRT",
            "Valor: R$ 100,00",
        ]
    )
    parsed = parse_pix_text(text, ocr_confidence=0.9)
    assert parsed.fields["date"] == "2026-12-12"
    assert parsed.fields["time"] == "14:35:20"
    assert parsed.fields["timezone"] == "BRT"
    assert parsed.fields["occurred_at"] == "2026-12-12T14:35:20-03:00"


def test_nubank_profile_section_layout_origem_destino() -> None:
    text = "\n".join(
        [
            "Comprovante de transferência",
            "12 DEZ 2026 - 14:35:20",
            "Valor",
            "R$ 349,90",
            "Tipo de transferência",
            "Pix",
            "Destino",
            "Nome",
            "Maria Clara Oliveira",
            "CPF",
            "•••.123.456-••",
            "Instituição",
            "ITAU UNIBANCO S.A.",
            "Origem",
            "Nome",
            "João Pedro Santos",
            "Instituição",
            "NU PAGAMENTOS - IP",
            "Agência",
            "0001",
            "Conta",
            "1234567-8",
            "ID da transação",
            "E1823612020261212173500123456789",
        ]
    )
    parsed = parse_pix_text(text, ocr_confidence=0.92)
    f = parsed.fields
    assert f["amount"] == Decimal("349.90")
    assert f["date"] == "2026-12-12"
    assert f["time"] == "14:35:20"
    assert f["payer_name"] == "João Pedro Santos"
    assert f["receiver_name"] == "Maria Clara Oliveira"
    assert f["financial_institution"] == "Nubank"
    assert f["transaction_id"] == "E1823612020261212173500123456789"
    assert f["end_to_end_id"] == "E1823612020261212173500123456789"
    assert parsed.bank_profile is not None
    assert parsed.bank_profile["id"] == "nubank"
    assert parsed.bank_profile["field_labels"] == {
        "payer_name": "Origem",
        "receiver_name": "Destino",
    }


def test_nubank_profile_inline_origem_destino() -> None:
    text = "\n".join(
        [
            "NUBANK - COMPROVANTE PIX",
            "Valor: R$ 75,00",
            "12 de Dezembro de 2026 09:10 BRT",
            "ORIGEM: Carlos Eduardo Lima",
            "DESTINO: Ana Beatriz Costa",
            "ID da transacao: NU9988776655",
        ]
    )
    parsed = parse_pix_text(text, ocr_confidence=0.9)
    assert parsed.fields["payer_name"] == "Carlos Eduardo Lima"
    assert parsed.fields["receiver_name"] == "Ana Beatriz Costa"
    assert parsed.fields["date"] == "2026-12-12"
    assert parsed.fields["occurred_at"] == "2026-12-12T09:10:00-03:00"
    assert parsed.fields["financial_institution"] == "Nubank"
    assert parsed.bank_profile["field_labels"]["payer_name"] == "Origem"
    assert parsed.bank_profile["field_labels"]["receiver_name"] == "Destino"


def test_bank_profile_registry_extensibility_and_honesty() -> None:
    assert any(p.id == "nubank" and p.supported for p in SUPPORTED_BANK_PROFILES)
    planned_ids = {p.id for p in PLANNED_BANK_PROFILES}
    assert {
        "banco_do_brasil",
        "caixa",
        "itau",
        "bradesco",
        "santander",
        "inter",
        "c6_bank",
        "picpay",
        "mercado_pago",
    } <= planned_ids
    assert all(p.supported is False for p in PLANNED_BANK_PROFILES)
    assert detect_bank_profile("Itau Unibanco") is None
    assert detect_bank_profile("NU PAGAMENTOS - IP").id == "nubank"


def test_per_field_ocr_confidence_varies_independently() -> None:
    text = "\n".join(
        [
            "COMPROVANTE PIX",
            "Valor: R$ 150,00",
            "Horario: 14:35",
            "Banco: Nubank",
            "ID da transacao: TX987654321",
        ]
    )
    word_confs = [
        ("150,00", 0.96),
        ("14:35", 0.72),
        ("Nubank", 0.80),
        ("TX987654321", 0.94),
    ]
    parsed = parse_pix_text(
        text,
        ocr_confidence=0.85,
        word_confidences=word_confs,
    )
    assert parsed.field_confidence["date"] is None
    assert parsed.field_confidence["amount"] != parsed.field_confidence["time"]
    assert parsed.field_confidence["amount"] > parsed.field_confidence["time"]
    assert parsed.field_confidence["transaction_id"] > parsed.field_confidence["financial_institution"]
