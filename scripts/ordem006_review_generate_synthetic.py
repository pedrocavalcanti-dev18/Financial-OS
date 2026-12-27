"""Gera comprovantes PIX sintéticos para a demonstração de revisão/confirmação.

Dados fictícios; nenhuma informação bancária real. Reproduzível com Pillow.
"""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUTDIR = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "ordem006-review-synthetic"
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
]


def _font(size: int = 30) -> ImageFont.FreeTypeFont:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    raise RuntimeError("Fonte DejaVu/Arial/Segoe UI não encontrada")


def _render(lines: list[str], *, width: int = 1200, font_size: int = 30) -> Image.Image:
    font = _font(font_size)
    line_gap = 50
    image = Image.new("RGB", (width, 50 + line_gap * len(lines) + 30), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    y = 30
    for line in lines:
        draw.text((40, y), line, fill=(0, 0, 0), font=font)
        y += line_gap
    return image


def _token(prefix: str, seed: str, length: int) -> str:
    return prefix + sha256(seed.encode("utf-8")).hexdigest().upper()[:length]


def main() -> None:
    OUTDIR.mkdir(parents=True, exist_ok=True)
    tx_complete = _token("TXREV3", "financepix-review-complete-tx-v3", 10)
    e2e_complete = "E" + sha256(b"financepix-review-complete-e2e-v3").hexdigest().upper()[:31]
    tx_edit = _token("EDTREV3", "financepix-review-edit-tx-v3", 8)
    e2e_edit = "E" + sha256(b"financepix-review-edit-e2e-v3").hexdigest().upper()[:31]

    complete_lines = [
        "COMPROVANTE DE TRANSFERENCIA PIX",
        "Valor R$ 2.345,67",
        "Data 25/12/2026",
        "Horario 09:45:10",
        "Pagador: Ana Paula Revisao",
        "Recebedor: Carlos Eduardo Revisao",
        "Instituicao: Itau Unibanco",
        f"ID da transacao: {tx_complete}",
        f"End-to-End: {e2e_complete}",
        "Descricao: Teste de revisao completa",
    ]
    incomplete_lines = [
        "COMPROVANTE PIX - PAGAMENTO",
        "Valor: R$ 15,75",
        "Data: 25/12/2026",
        "Hora: 10:30",
        "Pagador: Cliente Teste Revisao",
        "Recebedor: Empresa Teste Revisao",
        "Banco: Nubank",
        "Descricao: Pagamento de teste revisao v3",
    ]

    _render(complete_lines).save(OUTDIR / "revisao_completa_v3.png", format="PNG")
    _render(incomplete_lines).save(OUTDIR / "revisao_incompleta_v3.png", format="PNG")

    manifest = {
        "note": "Comprovantes sintéticos com dados fictícios; nenhum dado bancário real.",
        "files": {
            "revisao_completa_v3.png": {
                "expected_fields": {
                    "amount": "2345.67",
                    "date": "2026-12-25",
                    "time": "09:45:10",
                    "payer_name": "Ana Paula Revisao",
                    "receiver_name": "Carlos Eduardo Revisao",
                    "financial_institution": "Itaú Unibanco",
                    "transaction_id": tx_complete,
                    "end_to_end_id": e2e_complete,
                    "description": "Teste de revisao completa",
                },
                "expected_missing": ["timezone"],
                "expected_document_type": "comprovante_pix",
            },
            "revisao_incompleta_v3.png": {
                "expected_fields": {
                    "amount": "15.75",
                    "date": "2026-12-25",
                    "time": "10:30",
                    "payer_name": "Cliente Teste Revisao",
                    "receiver_name": "Empresa Teste Revisao",
                    "financial_institution": "Nubank",
                    "description": "Pagamento de teste revisao v3",
                },
                "expected_missing": ["transaction_id", "end_to_end_id", "timezone"],
                "expected_document_type": "comprovante_pix",
            },
        },
        "review_edit_values": {
            "transaction_id": tx_edit,
            "end_to_end_id": e2e_edit,
            "timezone": "BRT",
        },
    }
    (OUTDIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("SYNTHETIC_DIR", OUTDIR)
    print("TX_COMPLETE", tx_complete, "E2E_COMPLETE", e2e_complete)
    print("TX_EDIT", tx_edit, "E2E_EDIT", e2e_edit)
    print("FILES", [p.name for p in sorted(OUTDIR.glob("*.png"))])


if __name__ == "__main__":
    main()
