from __future__ import annotations

from decimal import Decimal

from app.services.pix_parser import parse_pix_text

E2E = "E1234567890123456789012345678901"
assert len(E2E) == 32


def test_parser_layout_a_completo() -> None:
    text = "\n".join(
        [
            "COMPROVANTE DE TRANSFERENCIA PIX",
            "Valor R$ 1.234,56",
            "Data 24/12/2026",
            "Horario 14:35:20",
            "Pagador: Joao Silva Teste",
            "Recebedor: Maria Souza Teste",
            "Instituicao: Nubank",
            "ID da transacao: TX123456789",
            f"End-to-End: {E2E}",
            "Descricao: Pagamento de servico de teste",
        ]
    )
    result = parse_pix_text(text, ocr_confidence=0.9)
    f = result.fields
    assert result.document_type == "comprovante_pix"
    assert f["amount"] == Decimal("1234.56")
    assert f["date"] == "2026-12-24"
    assert f["time"] == "14:35:20"
    assert f["occurred_at"] == "2026-12-24T14:35:20"
    assert f["timezone"] is None
    assert f["payer_name"] == "Joao Silva Teste"
    assert f["receiver_name"] == "Maria Souza Teste"
    assert f["financial_institution"] == "Nubank"
    assert f["transaction_id"] == "TX123456789"
    assert f["end_to_end_id"] == E2E
    assert f["description"] == "Pagamento de servico de teste"
    assert result.missing_fields == []
    for field_name, confidence in result.field_confidence.items():
        assert confidence is not None, field_name
        assert 0.05 <= confidence <= 1.0, field_name
    assert any("Fuso horário" in alert for alert in result.alerts)


def test_parser_layout_b_com_timezone_e_end_to_end_ausente() -> None:
    text = "\n".join(
        [
            "COMPROVANTE PIX ENVIADO",
            "Para: Maria Souza Teste",
            "De: Joao Silva Teste",
            "Valor: 250,00",
            "Data: 23/12/2026 09:15 (BRT)",
            "Instituicao: Itau Unibanco",
            "Identificador da transacao: PIX-ABC-998877",
            "Descricao: Aluguel teste",
        ]
    )
    result = parse_pix_text(text, ocr_confidence=0.85)
    f = result.fields
    assert f["amount"] == Decimal("250.00")
    assert f["date"] == "2026-12-23"
    assert f["time"] == "09:15"
    assert f["timezone"] == "BRT"
    assert f["occurred_at"] == "2026-12-23T09:15:00-03:00"
    assert f["payer_name"] == "Joao Silva Teste"
    assert f["receiver_name"] == "Maria Souza Teste"
    assert f["financial_institution"] == "Itaú Unibanco"
    assert f["transaction_id"] == "PIX-ABC-998877"
    assert f["end_to_end_id"] is None
    assert f["description"] == "Aluguel teste"
    assert "end_to_end_id" in result.missing_fields
    assert any("End-to-End" in alert for alert in result.alerts)


def test_parser_layout_c_bancario_e_normalizacao_decimal() -> None:
    text = "\n".join(
        [
            "Comprovante de pagamento bancario",
            "Pago por: Empresa Teste Ltda",
            "Beneficiario: Fornecedor Teste ME",
            "Total: R$ 1,234.56",
            "Data: 2026-12-22",
            "Hora: 18:05",
            "Banco: Banco do Brasil",
            "Numero de controle: 9988776655",
        ]
    )
    result = parse_pix_text(text, ocr_confidence=0.8)
    f = result.fields
    assert f["amount"] == Decimal("1234.56")
    assert f["payer_name"] == "Empresa Teste Ltda"
    assert f["receiver_name"] == "Fornecedor Teste ME"
    assert f["date"] == "2026-12-22"
    assert f["time"] == "18:05"
    assert f["financial_institution"] == "Banco do Brasil"
    assert f["transaction_id"] == "9988776655"
    assert f["end_to_end_id"] is None
    assert f["description"] is None
    assert result.document_type == "comprovante_bancario"
    assert "description" in result.missing_fields


def test_parser_campos_ausentes_nao_inventa() -> None:
    text = "COMPROVANTE\nValor: R$ 10,00"
    result = parse_pix_text(text, ocr_confidence=0.7)
    f = result.fields
    assert f["amount"] == Decimal("10.00")
    for field_name in (
        "date",
        "time",
        "payer_name",
        "receiver_name",
        "financial_institution",
        "transaction_id",
        "end_to_end_id",
        "description",
    ):
        assert f[field_name] is None, field_name
        assert result.field_confidence[field_name] is None
        assert field_name in result.missing_fields
    assert f["occurred_at"] is None
    assert f["timezone"] is None
    assert any("não identificado" in alert for alert in result.alerts)


def test_parser_documento_ilegivel_ou_vazio() -> None:
    for text in ("", "   \n\n", "@@@ ### $$$ 12345 %%%"):
        result = parse_pix_text(text)
        assert all(
            result.fields[name] is None
            for name in (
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
        )
        assert result.document_type == "desconhecido"
        assert result.fields["occurred_at"] is None
        assert len(result.missing_fields) == 9
        assert any("Tipo de comprovante" in alert for alert in result.alerts)


def test_parser_data_iso_timezone_explicita_e_confianca_ocr() -> None:
    text = "\n".join(
        [
            "PIX recebido",
            "Valor: R$ 1,50",
            "Data: 2026-12-24",
            "Horario: 08:00:00 -03:00",
            "Pagador: Joao Silva Teste",
            "Recebedor: Maria Souza Teste",
            "Banco: Santander",
            "ID da transacao: ABC123456",
        ]
    )
    result = parse_pix_text(text, ocr_confidence=0.5)
    f = result.fields
    assert f["timezone"] == "-03:00"
    assert f["occurred_at"] == "2026-12-24T08:00:00-03:00"
    assert result.field_confidence["amount"] is not None
    assert result.field_confidence["amount"] < 0.5
    assert result.field_confidence["payer_name"] is not None
    assert result.field_confidence["payer_name"] < 0.5
    assert result.field_confidence["end_to_end_id"] is None
