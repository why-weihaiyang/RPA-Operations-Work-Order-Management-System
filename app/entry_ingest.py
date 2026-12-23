# -*- coding: utf-8 -*-
"""录入辅助：文本清洗与图片/PDF 接收校验。本阶段不做 OCR。"""
import os
import re

MAX_TEXT_CHARS = 20000
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 10

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
PDF_EXTS = {".pdf"}
ALLOWED_EXTS = IMAGE_EXTS | PDF_EXTS

_PDF_PAGE_RE = re.compile(rb"/Type\s*/Page(?!s)")


class EntryIngestError(ValueError):
    pass


def clean_entry_text(text: str) -> str:
    raw = "" if text is None else str(text)
    cleaned = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        raise EntryIngestError("请粘贴需要传入的文本")
    if len(cleaned) > MAX_TEXT_CHARS:
        raise EntryIngestError("文本过长，请控制在 %d 字以内" % MAX_TEXT_CHARS)
    return cleaned


def _ext_of(filename: str) -> str:
    return os.path.splitext(filename or "")[1].lower()


def _detect_kind(filename: str, content_type: str, blob: bytes) -> str:
    ext = _ext_of(filename)
    ctype = (content_type or "").lower()
    if blob.startswith(b"%PDF") or ext in PDF_EXTS or ctype == "application/pdf":
        return "pdf"
    if blob.startswith(b"\xff\xd8\xff") or ext in {".jpg", ".jpeg"} or ctype in {"image/jpeg", "image/jpg"}:
        return "image"
    if blob.startswith(b"\x89PNG\r\n\x1a\n") or ext == ".png" or ctype == "image/png":
        return "image"
    if (len(blob) >= 12 and blob[:4] == b"RIFF" and blob[8:12] == b"WEBP") or ext == ".webp" or ctype == "image/webp":
        return "image"
    raise EntryIngestError("仅支持 jpg / png / webp 图片或 PDF 文件")


def _pdf_page_count(blob: bytes) -> int:
    if not blob.startswith(b"%PDF"):
        raise EntryIngestError("文件不是有效的 PDF")
    pages = len(_PDF_PAGE_RE.findall(blob))
    if pages <= 0:
        # 少数 PDF 页对象写法不同，至少确认文件可读
        if b"endobj" not in blob:
            raise EntryIngestError("PDF 文件损坏或无法读取")
        pages = 1
    return pages


def inspect_entry_file(filename: str, content_type: str, blob: bytes) -> dict:
    if not blob:
        raise EntryIngestError("上传文件是空的")
    if len(blob) > MAX_FILE_BYTES:
        raise EntryIngestError("文件过大，请控制在 10 MB 以内")

    ext = _ext_of(filename)
    if ext and ext not in ALLOWED_EXTS:
        raise EntryIngestError("仅支持 jpg / png / webp 图片或 PDF 文件")

    kind = _detect_kind(filename, content_type, blob)
    page_count = 1
    mime = content_type or ""

    if kind == "pdf":
        page_count = _pdf_page_count(blob)
        if page_count > MAX_PDF_PAGES:
            raise EntryIngestError("PDF 页数过多，请控制在 %d 页以内" % MAX_PDF_PAGES)
        mime = "application/pdf"
    elif blob.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif blob.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif len(blob) >= 12 and blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        raise EntryIngestError("图片文件损坏或无法读取")

    safe_name = os.path.basename(filename or ("upload.pdf" if kind == "pdf" else "upload.png"))
    return {
        "filename": safe_name,
        "content_type": mime,
        "size": len(blob),
        "page_count": page_count,
        "file_kind": kind,
    }
