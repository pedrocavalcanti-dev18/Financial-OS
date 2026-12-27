"""OCR local (Tesseract + Poppler + Pillow), sem serviços externos ou LLM."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError
import pytesseract
from pytesseract import Output

from app.core.config import Settings


class OcrProcessingError(Exception):
    """Erro controlado de OCR/PDF com mensagem segura para o usuário."""


@dataclass
class OcrResult:
    text: str
    page_count: int
    duration_ms: int
    engine: str = "tesseract"
    languages: str = "por+eng"
    mean_confidence: float = 0.0
    page_confidences: list[float] = field(default_factory=list)
    line_confidences: list[float] = field(default_factory=list)
    word_confidences: list[tuple[str, float]] = field(default_factory=list)
    rotation_applied: list[int] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _assemble_text_and_confidence(
    data: dict[str, list],
) -> tuple[str, float, list[float], list[tuple[str, float]]]:
    lines: list[list[str]] = []
    line_conf_lists: list[list[float]] = []
    key_previous: tuple[int, int, int] | None = None
    current: list[str] = []
    current_confs: list[float] = []
    confidences: list[float] = []
    word_confidences: list[tuple[str, float]] = []
    texts = data.get("text", [])
    confs = data.get("conf", [])
    blocks = data.get("block_num", [])
    pars = data.get("par_num", [])
    line_nums = data.get("line_num", [])
    for index, raw_text in enumerate(texts):
        token = str(raw_text or "").strip()
        if not token:
            continue
        try:
            confidence = float(confs[index])
        except (IndexError, TypeError, ValueError):
            confidence = -1.0
        key = (
            int(blocks[index]) if index < len(blocks) else 0,
            int(pars[index]) if index < len(pars) else 0,
            int(line_nums[index]) if index < len(line_nums) else 0,
        )
        if key_previous is not None and key != key_previous and current:
            lines.append(current)
            line_conf_lists.append(current_confs)
            current = []
            current_confs = []
        key_previous = key
        current.append(token)
        if confidence >= 0:
            norm_conf = max(0.0, min(1.0, confidence / 100.0))
            confidences.append(confidence)
            current_confs.append(norm_conf)
            word_confidences.append((token, round(norm_conf, 4)))
    if current:
        lines.append(current)
        line_conf_lists.append(current_confs)
    text = "\n".join(" ".join(words) for words in lines).strip()
    mean_conf = (
        max(0.0, min(1.0, sum(confidences) / len(confidences) / 100.0))
        if confidences
        else 0.0
    )
    line_confs = [
        round(sum(c_list) / len(c_list), 4) if c_list else round(mean_conf, 4)
        for c_list in line_conf_lists
    ]
    return text, round(mean_conf, 4), line_confs, word_confidences


class OcrService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        pytesseract.pytesseract.tesseract_cmd = "tesseract"

    def _preprocess(self, image: Image.Image, angle: int) -> Image.Image:
        current = ImageOps.exif_transpose(image).convert("RGB")
        if angle:
            current = current.rotate(
                -angle, expand=True, resample=Image.Resampling.BICUBIC, fillcolor=(255, 255, 255)
            )
        gray = ImageOps.grayscale(current)
        width, height = gray.size
        if width > 0 and width < 1200:
            scale = min(2.0, 1200.0 / width)
            if scale > 1.05:
                gray = gray.resize(
                    (int(width * scale), int(height * scale)),
                    Image.Resampling.LANCZOS,
                )
        # Redução leve de ruído (mediana 3x3) antes de contraste/nitidez.
        gray = gray.filter(ImageFilter.MedianFilter(size=3))
        gray = ImageOps.autocontrast(gray, cutoff=1)
        gray = gray.filter(ImageFilter.SHARPEN)
        return gray

    def _run_tesseract(
        self, image: Image.Image
    ) -> tuple[str, float, list[float], list[tuple[str, float]]]:
        try:
            data = pytesseract.image_to_data(
                image,
                lang=self.settings.ocr_lang,
                config="--psm 6",
                output_type=Output.DICT,
                timeout=self.settings.ocr_timeout_seconds,
            )
        except pytesseract.TesseractNotFoundError as exc:
            raise OcrProcessingError("Tesseract OCR não está disponível no ambiente") from exc
        except pytesseract.TesseractError as exc:
            raise OcrProcessingError("Falha no Tesseract OCR ao processar a imagem") from exc
        except RuntimeError as exc:
            if "timeout" in str(exc).lower():
                raise OcrProcessingError("Tempo esgotado no OCR da imagem") from exc
            raise OcrProcessingError("Falha no OCR da imagem") from exc
        return _assemble_text_and_confidence(data)

    def _detect_rotation(self, image: Image.Image) -> int:
        try:
            osd = pytesseract.image_to_osd(
                image,
                output_type=Output.DICT,
                timeout=min(15, self.settings.ocr_timeout_seconds),
            )
            rotation = int(osd.get("rotate", 0)) % 360
            return rotation
        except Exception:  # OSD é opcional; falha não deve impedir OCR
            return 0

    def _ocr_single_image(
        self, image: Image.Image
    ) -> tuple[str, float, int, list[float], list[tuple[str, float]]]:
        base = ImageOps.exif_transpose(image)
        rotation_hint = self._detect_rotation(base)
        candidate_angles: list[int] = [0]
        if rotation_hint:
            candidate_angles.extend([rotation_hint, (360 - rotation_hint) % 360])
        for angle in (90, 180, 270):
            if angle not in candidate_angles:
                candidate_angles.append(angle)

        best_text = ""
        best_conf = 0.0
        best_angle = 0
        best_line_confs: list[float] = []
        best_word_confs: list[tuple[str, float]] = []
        best_score = -1.0
        good_threshold = max(0.65, self.settings.ocr_min_confidence)

        for angle in candidate_angles:
            processed = self._preprocess(base, angle)
            text, confidence, line_confs, word_confs = self._run_tesseract(processed)
            score = confidence * (1.0 + min(len(text), 4000) / 1000.0) if text else 0.0
            if score > best_score:
                best_text, best_conf, best_angle, best_score = text, confidence, angle, score
                best_line_confs, best_word_confs = line_confs, word_confs
            if text and confidence >= good_threshold and len(text) >= 20:
                break

        # Fallback para documento de baixa qualidade: binarização simples.
        if not best_text or best_conf < 0.35:
            processed = self._preprocess(base, best_angle)
            thresholded = processed.point(lambda pixel: 255 if pixel > 170 else 0)
            text, confidence, line_confs, word_confs = self._run_tesseract(thresholded)
            score = confidence * (1.0 + min(len(text), 4000) / 1000.0) if text else 0.0
            if score > best_score:
                best_text, best_conf, best_angle, best_score = text, confidence, best_angle, score
                best_line_confs, best_word_confs = line_confs, word_confs

        return best_text, best_conf, best_angle, best_line_confs, best_word_confs

    def _process_image_path(self, path: Path) -> OcrResult:
        started = time.perf_counter()
        try:
            with Image.open(path) as image:
                image.load()
                text, confidence, rotation, line_confs, word_confs = self._ocr_single_image(image)
        except OcrProcessingError:
            raise
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise OcrProcessingError("Não foi possível abrir a imagem para OCR") from exc
        duration_ms = int((time.perf_counter() - started) * 1000)
        return OcrResult(
            text=text,
            page_count=1,
            duration_ms=duration_ms,
            languages=self.settings.ocr_lang,
            mean_confidence=confidence,
            page_confidences=[confidence],
            line_confidences=line_confs,
            word_confidences=word_confs,
            rotation_applied=[rotation],
        )

    def _pdf_page_count(self, path: Path) -> int:
        pdfinfo = shutil.which("pdfinfo")
        if not pdfinfo:
            raise OcrProcessingError("Poppler pdfinfo não está disponível no ambiente")
        try:
            result = subprocess.run(
                [pdfinfo, str(path)],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise OcrProcessingError("Não foi possível inspecionar o PDF") from exc
        if result.returncode != 0:
            raise OcrProcessingError("Arquivo PDF inválido ou corrompido")
        match = re.search(r"Pages:\s+(\d+)", result.stdout or "")
        if not match:
            raise OcrProcessingError("Não foi possível identificar páginas do PDF")
        pages = int(match.group(1))
        if pages < 1:
            raise OcrProcessingError("PDF sem páginas")
        if pages > self.settings.max_pdf_pages:
            raise OcrProcessingError(
                f"PDF excede o limite de {self.settings.max_pdf_pages} páginas"
            )
        return pages

    def _process_pdf_path(self, path: Path) -> OcrResult:
        started = time.perf_counter()
        pdftoppm = shutil.which("pdftoppm")
        if not pdftoppm:
            raise OcrProcessingError("Poppler pdftoppm não está disponível no ambiente")
        expected_pages = self._pdf_page_count(path)
        page_texts: list[str] = []
        page_confidences: list[float] = []
        all_line_confidences: list[float] = []
        all_word_confidences: list[tuple[str, float]] = []
        rotations: list[int] = []
        notes: list[str] = []

        with tempfile.TemporaryDirectory(prefix="ocr-pdf-") as tmp_dir:
            prefix = Path(tmp_dir) / "page"
            try:
                rendered = subprocess.run(
                    [
                        pdftoppm,
                        "-png",
                        "-r",
                        str(self.settings.ocr_dpi),
                        str(path),
                        str(prefix),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=self.settings.ocr_timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise OcrProcessingError("Tempo esgotado ao converter PDF em imagens") from exc
            except OSError as exc:
                raise OcrProcessingError("Falha ao executar o Poppler") from exc
            if rendered.returncode != 0:
                raise OcrProcessingError("Falha ao converter PDF para imagens (Poppler)")

            files = sorted(
                Path(tmp_dir).glob("page-*.png"),
                key=lambda p: int(p.stem.rsplit("-", 1)[-1]),
            )
            if not files:
                raise OcrProcessingError("PDF não gerou imagens para OCR")
            for page_path in files:
                try:
                    with Image.open(page_path) as page_image:
                        page_image.load()
                        text, confidence, rotation, line_confs, word_confs = self._ocr_single_image(page_image)
                except OcrProcessingError as exc:
                    raise OcrProcessingError(
                        f"Falha no OCR da página {len(page_texts) + 1}: {exc}"
                    ) from exc
                except (UnidentifiedImageError, OSError, ValueError) as exc:
                    raise OcrProcessingError(
                        f"Não foi possível abrir a página {len(page_texts) + 1}"
                    ) from exc
                page_texts.append(text)
                page_confidences.append(confidence)
                all_line_confidences.extend(line_confs)
                all_word_confidences.extend(word_confs)
                rotations.append(rotation)

        if len(page_texts) != expected_pages:
            notes.append(
                f"PDF informou {expected_pages} páginas, OCR processou {len(page_texts)}"
            )
        duration_ms = int((time.perf_counter() - started) * 1000)
        mean_conf = (
            sum(page_confidences) / len(page_confidences)
            if page_confidences
            else 0.0
        )
        return OcrResult(
            text="\n\n".join(page_texts).strip(),
            page_count=len(page_texts),
            duration_ms=duration_ms,
            languages=self.settings.ocr_lang,
            mean_confidence=round(mean_conf, 4),
            page_confidences=[round(c, 4) for c in page_confidences],
            line_confidences=all_line_confidences,
            word_confidences=all_word_confidences,
            rotation_applied=rotations,
            notes=notes,
        )

    def process_file(self, path: Path, mime_type: str) -> OcrResult:
        if mime_type == "application/pdf":
            return self._process_pdf_path(path)
        if mime_type in ("image/png", "image/jpeg"):
            return self._process_image_path(path)
        raise OcrProcessingError("Tipo de arquivo não suportado para OCR")
