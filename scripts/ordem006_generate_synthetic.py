"""Gera comprovantes PIX sintéticos para demonstração/testes (sem dados reais)."""
from __future__ import annotations

from pathlib import Path
import sys

from PIL import Image, ImageDraw, ImageFont

E2E_ID = "E1234567890123456789012345678901"

LAYOUT_A = [
    "COMPROVANTE DE TRANSFERENCIA PIX",
    "Valor R$ 1.234,56",
    "Data 24/12/2026",
    "Horario 14:35:20",
    "Pagador: Joao Silva Teste",
    "Recebedor: Maria Souza Teste",
    "Instituicao: Nubank",
    "ID da transacao: TX123456789",
    f"End-to-End: {E2E_ID}",
    "Descricao: Pagamento de servico de teste",
]

LAYOUT_B = [
    "COMPROVANTE PIX ENVIADO",
    "Para: Maria Souza Teste",
    "De: Joao Silva Teste",
    "Valor: 250,00",
    "Data: 23/12/2026 09:15 (BRT)",
    "Instituicao: Itau Unibanco",
    "Identificador da transacao: PIXABC998877",
    "Descricao: Aluguel teste",
]

LAYOUT_C = [
    "COMPROVANTE PIX - PAGAMENTO",
    "Pago por: Empresa Teste Ltda",
    "Beneficiario: Fornecedor Teste ME",
    "Total: R$ 89,90",
    "Data: 22/12/2026",
    "Hora: 18:05",
    "Banco: Banco do Brasil",
    "Numero de controle: 9988776655",
]

INCOMPLETE = [
    "COMPROVANTE PIX",
    "Valor: R$ 10,00",
    "Data: 24/12/2026",
]

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
]


def find_font() -> str:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    raise SystemExit("Nenhuma fonte TrueType encontrada")


def render(lines: list[str], font_path: str) -> Image.Image:
    font = ImageFont.truetype(font_path, 30)
    width = 1200
    line_gap = 50
    height = 50 + line_gap * len(lines) + 30
    image = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    y = 30
    for line in lines:
        draw.text((40, y), line, fill=(0, 0, 0), font=font)
        y += line_gap
    return image


def main() -> int:
    out_dir = (
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path("docs/evidence/ordem006-synthetic")
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    font_path = find_font()

    render(LAYOUT_A, font_path).save(out_dir / "layout_a_completo.png", "PNG")
    render(LAYOUT_B, font_path).save(
        out_dir / "layout_b_pdf.pdf", "PDF", resolution=120.0
    )
    render(LAYOUT_C, font_path).save(
        out_dir / "layout_c_jpg.jpg", "JPEG", quality=95
    )
    render(INCOMPLETE, font_path).save(out_dir / "incompleto.png", "PNG")
    Image.effect_noise((600, 300), 90).convert("RGB").save(
        out_dir / "ilegivel.png", "PNG"
    )

    for path in sorted(out_dir.iterdir()):
        print(f"{path.name} ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
