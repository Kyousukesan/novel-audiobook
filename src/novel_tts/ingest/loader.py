"""小说文件导入模块（支持 TXT / EPUB / DOCX）与基础分章。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

CHAPTER_PATTERN = re.compile(
    r"^\s*(第[0-9一二三四五六七八九十百千万两]+[章节回卷集].*|Chapter\s+\d+.*)$",
    re.IGNORECASE,
)


@dataclass
class Chapter:
    chapter_id: str
    title: str
    content: str


def _split_chapters_from_text(text: str) -> list[Chapter]:
    lines = text.splitlines()
    chapters: list[Chapter] = []
    current_title = "序章"
    buffer: list[str] = []

    for line in lines:
        if CHAPTER_PATTERN.match(line):
            body = "\n".join(buffer).strip()
            if body:
                chapters.append(
                    Chapter(
                        chapter_id=f"chapter_{len(chapters) + 1:04d}",
                        title=current_title,
                        content=body,
                    )
                )
            current_title = line.strip()
            buffer = []
        else:
            buffer.append(line)

    tail = "\n".join(buffer).strip()
    if tail:
        chapters.append(
            Chapter(
                chapter_id=f"chapter_{len(chapters) + 1:04d}",
                title=current_title,
                content=tail,
            )
        )
    return chapters


def load_novel(file_path: str | Path) -> list[Chapter]:
    """根据扩展名读取 TXT / EPUB / DOCX 并返回章节列表。"""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"小说文件不存在: {path}")

    suffix = path.suffix.lower()
    if suffix == ".txt":
        return _split_chapters_from_text(path.read_text(encoding="utf-8"))

    if suffix == ".docx":
        from docx import Document

        doc = Document(str(path))
        full_text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        return _split_chapters_from_text(full_text)

    if suffix == ".epub":
        from bs4 import BeautifulSoup
        from ebooklib import ITEM_DOCUMENT, epub

        book = epub.read_epub(str(path))
        chapters: list[Chapter] = []
        for item in book.get_items_of_type(ITEM_DOCUMENT):
            soup = BeautifulSoup(item.get_content(), "html.parser")
            text = soup.get_text("\n").strip()
            if not text:
                continue
            first_line = text.splitlines()[0].strip()[:60]
            chapters.append(
                Chapter(
                    chapter_id=f"chapter_{len(chapters) + 1:04d}",
                    title=first_line,
                    content=text,
                )
            )
        return chapters

    raise ValueError(f"不支持的文件格式: {suffix}（仅支持 .txt / .epub / .docx）")
