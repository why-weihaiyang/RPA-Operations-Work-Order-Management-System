# -*- coding: utf-8 -*-
"""将 PDF 按页渲染为图片，供多模态大模型直接阅读。本模块不做 OCR。"""
from typing import List

try:
    from .entry_ingest import EntryIngestError, MAX_PDF_PAGES
except ImportError:
    from entry_ingest import EntryIngestError, MAX_PDF_PAGES

RENDER_ZOOM = 2.0


def render_pdf_pages(blob: bytes) -> List[dict]:
    if not blob.startswith(b"%PDF"):
        raise EntryIngestError("文件不是有效的 PDF")
    try:
        import pymupdf
    except ImportError as exc:
        raise EntryIngestError("服务器未安装 PDF 转图片组件") from exc

    try:
        doc = pymupdf.open(stream=blob, filetype="pdf")
    except Exception as exc:
        raise EntryIngestError("PDF 文件损坏或无法读取") from exc

    try:
        page_count = doc.page_count
        if page_count <= 0:
            raise EntryIngestError("PDF 没有可识别的页面")
        if page_count > MAX_PDF_PAGES:
            raise EntryIngestError("PDF 页数过多，请控制在 %d 页以内" % MAX_PDF_PAGES)

        pages = []
        matrix = pymupdf.Matrix(RENDER_ZOOM, RENDER_ZOOM)
        for index in range(page_count):
            page = doc.load_page(index)
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            pages.append({
                "page": index + 1,
                "mime": "image/png",
                "bytes": pix.tobytes("png"),
            })
        return pages
    finally:
        doc.close()
