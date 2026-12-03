"""OCR service extracting text from PDFs and images with local and API fallbacks."""

import base64
from dataclasses import dataclass, field
from functools import lru_cache
import io
import shutil

import httpx
import numpy as np
from PIL import Image
from pypdf import PdfReader
import pytesseract

from agent.core.config import get_settings
from agent.core.logging import configure_logging

logger = configure_logging()

try:
    import pypdfium2 as pdfium
except ImportError:  # pragma: no cover - optional runtime dependency
    pdfium = None  # type: ignore[assignment]

try:
    from rapidocr_onnxruntime import RapidOCR
except ImportError:  # pragma: no cover - optional runtime dependency
    RapidOCR = None  # type: ignore[assignment,misc]


@dataclass
class OCRResult:
    """Result returned by the OCR processing step."""

    text: str
    page_count: int
    ocr_engine: str
    warnings: list[str] = field(default_factory=list)


@lru_cache(maxsize=1)
def _get_rapidocr():
    """Lazily initialize and cache the local RapidOCR ONNX engine."""
    if RapidOCR is None:
        return None
    return RapidOCR()


def _ocr_image_with_rapidocr(image: Image.Image) -> str | None:
    engine = _get_rapidocr()
    if engine is None:
        return None
    rgb_image = image.convert("RGB")
    result, _ = engine(np.array(rgb_image))
    if not result:
        return ""
    lines = [
        str(item[1]).strip()
        for item in result
        if isinstance(item, (list, tuple)) and len(item) >= 2 and str(item[1]).strip()
    ]
    return "\n".join(lines).strip()


def _ocr_pil_image(image: Image.Image, warnings: list[str]) -> tuple[str, str]:
    """Run local OCR on a PIL image using RapidOCR first, then Tesseract if installed."""
    if RapidOCR is not None:
        try:
            text = _ocr_image_with_rapidocr(image)
            if text is not None:
                return text, "rapidocr"
        except Exception as exc:
            warnings.append(f"RapidOCR error: {type(exc).__name__}")

    if shutil.which("tesseract"):
        try:
            text = pytesseract.image_to_string(image).strip()
            return text, "pytesseract"
        except Exception as exc:
            warnings.append(f"Tesseract OCR error: {type(exc).__name__}")

    return "", "ocr-unavailable"


def _ocr_pdf_locally(raw_bytes: bytes, warnings: list[str]) -> tuple[str, str]:
    """Render PDF pages with pypdfium2 and run local OCR on each page."""
    if pdfium is None:
        warnings.append("pypdfium2 is not installed for local scanned-PDF OCR.")
        return "", "pypdf-no-text"

    pdf_doc = None
    try:
        pdf_doc = pdfium.PdfDocument(raw_bytes)
        page_texts: list[str] = []
        used_engine = "pypdfium2"
        for page in pdf_doc:
            pil_image = page.render(scale=2.0).to_pil()
            page_text, engine_name = _ocr_pil_image(pil_image, warnings)
            if engine_name != "ocr-unavailable":
                used_engine = f"pypdfium2+{engine_name}"
            if page_text:
                page_texts.append(page_text)
        combined = "\n".join(page_texts).strip()
        if combined:
            return combined, used_engine
        if used_engine != "pypdfium2":
            return "", used_engine
        warnings.append("No text detected in scanned PDF pages.")
        return "", "pypdf-no-text"
    except Exception as exc:
        warnings.append(f"Local PDF OCR error: {type(exc).__name__}")
        return "", "pypdf-no-text"
    finally:
        if pdf_doc is not None:
            pdf_doc.close()


def extract_text_from_document(raw_bytes: bytes, mime_type: str) -> OCRResult:
    """Extract text from PDF or image bytes using pypdf, external OCR API, or local OCR."""
    settings = get_settings()
    warnings: list[str] = []

    if mime_type == "application/pdf":
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages_text = [(page.extract_text() or "").strip() for page in reader.pages]
        combined = "\n".join(text for text in pages_text if text).strip()
        if combined:
            return OCRResult(
                text=combined,
                page_count=len(reader.pages),
                ocr_engine="pypdf-embedded-text",
                warnings=warnings,
            )

        if settings.ocr_endpoint_url.strip() and settings.ocr_api_key.strip():
            api_text = _call_external_ocr_api(raw_bytes, mime_type)
            if api_text:
                return OCRResult(
                    text=api_text,
                    page_count=len(reader.pages),
                    ocr_engine=settings.ocr_provider or "external-ocr-api",
                    warnings=warnings,
                )

        local_text, local_engine = _ocr_pdf_locally(raw_bytes, warnings)
        if local_text:
            return OCRResult(
                text=local_text,
                page_count=len(reader.pages),
                ocr_engine=local_engine,
                warnings=warnings,
            )

        if not warnings:
            warnings.append("No embedded text found in PDF; image OCR required for scanned pages.")
        return OCRResult(
            text="",
            page_count=len(reader.pages),
            ocr_engine=local_engine,
            warnings=warnings,
        )

    # Image document (PNG / JPEG)
    if settings.ocr_endpoint_url.strip() and settings.ocr_api_key.strip():
        api_text = _call_external_ocr_api(raw_bytes, mime_type)
        if api_text:
            return OCRResult(
                text=api_text,
                page_count=1,
                ocr_engine=settings.ocr_provider or "external-ocr-api",
                warnings=warnings,
            )

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            local_text, local_engine = _ocr_pil_image(img, warnings)
            if local_engine != "ocr-unavailable":
                return OCRResult(
                    text=local_text,
                    page_count=1,
                    ocr_engine=local_engine,
                    warnings=warnings,
                )
    except Exception as exc:
        warnings.append(f"Image decode error: {type(exc).__name__}")

    if not warnings:
        warnings.append("No local OCR engine available and no external OCR API configured.")
    return OCRResult(
        text="",
        page_count=1,
        ocr_engine="ocr-unavailable",
        warnings=warnings,
    )


def _call_external_ocr_api(raw_bytes: bytes, mime_type: str) -> str:
    settings = get_settings()
    endpoint = settings.ocr_endpoint_url.strip()
    api_key = settings.ocr_api_key.strip()
    provider = settings.ocr_provider.strip().lower()

    try:
        with httpx.Client(timeout=settings.ocr_timeout_seconds) as client:
            if provider == "mistral" or endpoint.rstrip("/").endswith("/v1/ocr"):
                encoded = base64.b64encode(raw_bytes).decode("ascii")
                data_uri = f"data:{mime_type};base64,{encoded}"
                document_payload = (
                    {"type": "document_url", "document_url": data_uri}
                    if mime_type == "application/pdf"
                    else {"type": "image_url", "image_url": data_uri}
                )
                response = client.post(
                    endpoint,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={"model": "mistral-ocr-latest", "document": document_payload},
                )
                response.raise_for_status()
                payload = response.json()
                pages = payload.get("pages", [])
                return "\n".join(
                    str(page.get("markdown", "")).strip()
                    for page in pages
                    if isinstance(page, dict) and str(page.get("markdown", "")).strip()
                ).strip()

            response = client.post(
                endpoint,
                headers={"Authorization": f"Bearer {api_key}"},
                files={"file": ("document", raw_bytes, mime_type)},
            )
            response.raise_for_status()
            payload = response.json()
            return str(payload.get("text", "")).strip()
    except Exception as exc:
        logger.warning("External OCR API call failed (%s)", type(exc).__name__)
        return ""
