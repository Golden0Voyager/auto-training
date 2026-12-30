from __future__ import annotations

import io
import math
import struct
import zlib

import pypdfium2 as pdfium
from pypdf import PdfReader

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 5
TEXT_MIN_CHARS = 200
MAX_TEXT_CHARS = 200_000
MAX_RENDER_PIXELS = 30_000_000
MAX_RENDER_EDGE = 20_000
RENDER_SCALE = 200 / 72

TEXT_TOO_LONG = "PDF 文本内容过多，请拆分后再上传"
PAGE_TOO_LARGE = "PDF 页面尺寸过大，请拆分后再上传"
PAGE_SIZE_INVALID = "PDF 页面尺寸无效"

PDF_MIME = "application/pdf"
IMAGE_MIMES = {"image/png", "image/jpeg", "image/webp"}
SUPPORTED_MIMES = IMAGE_MIMES | {PDF_MIME}
MIME_BY_SUFFIX = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}


def normalize_mime(content_type: str | None, filename: str | None) -> str:
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime == "image/jpg":
        mime = "image/jpeg"
    if mime in SUPPORTED_MIMES:
        return mime
    if mime in ("", "application/octet-stream"):
        name = (filename or "").strip()
        suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
        return MIME_BY_SUFFIX.get(suffix, mime or "application/octet-stream")
    return mime


def extract_document(data: bytes, mime: str) -> tuple[list[bytes], str | None]:
    """Return (page images, extracted text) for a supported upload."""
    if not data:
        raise ValueError("文件为空")
    normalized = normalize_mime(mime, None)
    if normalized in IMAGE_MIMES:
        return [data], None
    if normalized == PDF_MIME:
        return _extract_pdf(data)
    raise ValueError("仅支持 PNG / JPEG / WebP / PDF 文件")


def check_text_budget(text: str) -> str:
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError(TEXT_TOO_LONG)
    return text


def check_image_budget(width: int, height: int) -> None:
    if width <= 0 or height <= 0:
        raise ValueError(PAGE_SIZE_INVALID)
    if (
        width > MAX_RENDER_EDGE
        or height > MAX_RENDER_EDGE
        or width * height > MAX_RENDER_PIXELS
    ):
        raise ValueError(PAGE_TOO_LARGE)


def render_pixel_size(
    width_pt: float, height_pt: float, scale: float = RENDER_SCALE
) -> tuple[int, int]:
    if (
        isinstance(width_pt, bool)
        or isinstance(height_pt, bool)
        or not isinstance(width_pt, (int, float))
        or not isinstance(height_pt, (int, float))
        or not math.isfinite(width_pt)
        or not math.isfinite(height_pt)
        or width_pt <= 0
        or height_pt <= 0
    ):
        raise ValueError(PAGE_SIZE_INVALID)
    width = math.ceil(width_pt * scale)
    height = math.ceil(height_pt * scale)
    check_image_budget(width, height)
    return width, height


class _TextBudgetExceededError(Exception):
    pass


def _extract_page_text(page, limit: int) -> str:
    used = 0

    def visit(text, *_args):
        nonlocal used
        if not text:
            return
        used += len(text)
        if used > limit:
            raise _TextBudgetExceededError

    return page.extract_text(visitor_text=visit) or ""


def _extract_pdf(data: bytes) -> tuple[list[bytes], str | None]:
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise ValueError("无法读取 PDF 文件") from exc
    if reader.is_encrypted:
        raise ValueError("PDF 已加密，请上传未加密文件")
    try:
        pages = list(reader.pages)
    except Exception as exc:
        raise ValueError("无法读取 PDF 文件") from exc
    if not pages:
        raise ValueError("PDF 文件没有页面")
    if len(pages) > MAX_PDF_PAGES:
        raise ValueError("PDF 超过 5 页，请拆分后再上传")
    texts: list[str] = []
    remaining = MAX_TEXT_CHARS
    try:
        for page in pages:
            page_text = _extract_page_text(page, remaining)
            remaining -= len(page_text)
            texts.append(page_text)
    except _TextBudgetExceededError as exc:
        raise ValueError(TEXT_TOO_LONG) from exc
    except Exception as exc:
        raise ValueError("无法读取 PDF 文件") from exc
    text = check_text_budget("\n".join(texts).strip())
    if len(text) >= TEXT_MIN_CHARS:
        return [], text
    return _render_pdf(data), None


def _render_pdf(data: bytes) -> list[bytes]:
    try:
        document = pdfium.PdfDocument(data)
    except Exception as exc:
        raise ValueError("无法渲染 PDF 页面") from exc
    images: list[bytes] = []
    try:
        for index in range(min(len(document), MAX_PDF_PAGES)):
            page = document[index]
            render_pixel_size(*page.get_size())
            bitmap = page.render(
                scale=RENDER_SCALE,
                fill_color=(255, 255, 255, 255),
                rev_byteorder=True,
            )
            try:
                check_image_budget(bitmap.width, bitmap.height)
                images.append(_encode_png(bitmap))
            finally:
                bitmap.close()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("无法渲染 PDF 页面") from exc
    finally:
        document.close()
    if not images:
        raise ValueError("PDF 文件没有页面")
    return images


def _encode_png(bitmap) -> bytes:
    if bitmap.n_channels != 3:
        raise ValueError("PDF 页面渲染格式不受支持")
    width, height, stride = bitmap.width, bitmap.height, bitmap.stride
    row_size = width * 3
    pixels = memoryview(bitmap.buffer)
    raw = bytearray()
    for row in range(height):
        start = row * stride
        raw.append(0)
        raw.extend(pixels[start:start + row_size])
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        + _png_chunk(b"IEND", b"")
    )


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    checksum = zlib.crc32(tag + payload) & 0xFFFFFFFF
    return (
        struct.pack(">I", len(payload))
        + tag
        + payload
        + struct.pack(">I", checksum)
    )
