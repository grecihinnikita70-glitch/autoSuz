from pathlib import Path
from typing import Any, Dict, List

import pdfplumber
from docx import Document as DocxDocument


def _read_pdf(file_path: str) -> Dict[str, Any]:
    """
    Читает PDF с помощью pdfplumber и возвращает текст по страницам.
    """
    pages_text: Dict[int, str] = {}
    with pdfplumber.open(file_path) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            pages_text[i] = text
    return {
        "pages": len(pages_text),
        "content_by_page": pages_text,
        "raw_metadata": {
            "type": "pdf",
            "dummy": False,
            "description": "Реальный парсинг PDF через pdfplumber.",
        },
    }


def _read_docx(file_path: str) -> Dict[str, Any]:
    """
    Читает DOCX с помощью python-docx и возвращает текст как минимум в покомпонентном виде.
    Для простоты считаем, что документ — одна "страница".
    """
    doc = DocxDocument(file_path)
    paragraphs: List[str] = [p.text for p in doc.paragraphs if p.text.strip()]
    full_text = "\n".join(paragraphs)

    return {
        "pages": 1,
        "content_by_page": {1: full_text},
        "raw_metadata": {
            "type": "docx",
            "dummy": False,
            "description": "Реальный парсинг DOCX через python-docx.",
        },
    }


def _read_plain_text(file_path: str) -> Dict[str, Any]:
    """
    Фолбэк для текстовых форматов, если не PDF/DOCX.
    """
    path = Path(file_path)
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        text = ""

    return {
        "pages": 1,
        "content_by_page": {1: text},
        "raw_metadata": {
            "type": "text",
            "dummy": False,
            "description": "Простой парсинг текстового файла.",
        },
    }


def parse_document(file_path: str) -> Dict[str, Any]:
    """
    Унифицированный вход в парсер документа.

    - Определяет тип файла по расширению;
    - вызывает соответствующий ридер (PDF / DOCX / текст);
    - возвращает структуру:
        {
            "pages": <int>,
            "content_by_page": {page_num: text, ...},
            "raw_metadata": {...}
        }
    """
    ext = Path(file_path).suffix.lower()

    if ext == ".pdf":
        return _read_pdf(file_path)
    if ext in {".docx"}:
        return _read_docx(file_path)

    # Простейший фолбэк — читаем как текст
    return _read_plain_text(file_path)

