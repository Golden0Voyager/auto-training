from __future__ import annotations

import io
import struct
import zlib

import pypdfium2 as pdfium
from pypdf import PdfReader


MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 5
TEXT_MIN_CHARS = 200
RENDER_SCALE = 200 / 72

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
    try:
        text = "\n".join((page.extract_text() or "") for page in pages).strip()
    except Exception as exc:
        raise ValueError("无法读取 PDF 文件") from exc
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
            bitmap = page.render(
                scale=RENDER_SCALE,
                fill_color=(255, 255, 255, 255),
                rev_byteorder=True,
            )
            try:
                images.append(_encode_png(bitmap))
            finally:
                bitmap.close()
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
