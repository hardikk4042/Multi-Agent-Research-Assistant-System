"""Document parser tool.
Supports PDF and plain‑text files. Returns a list of normalized source dicts:
    {
        "source_id": str,
        "title": str,   # filename
        "page": int,    # 1‑based page number for PDFs, 0 for txt
        "content": str,
    }
"""
import os
import uuid
from typing import List, Dict

import fitz  # pymupdf

async def parse_pdf(path: str) -> List[Dict]:
    """Extract text page‑by‑page from a PDF file.
    Each page becomes a separate source entry.
    """
    doc = fitz.open(path)
    sources = []
    for page_num in range(len(doc)):
        page = doc.load_page(page_num)
        text = page.get_text("text")
        sources.append({
            "source_id": str(uuid.uuid4()),
            "title": os.path.basename(path),
            "page": page_num + 1,
            "content": text.strip(),
        })
    doc.close()
    return sources

async def parse_txt(path: str) -> List[Dict]:
    """Read a plain‑text file. The whole file is a single source (page=0)."""
    with open(path, "r", encoding="utf-8") as f:
        content = f.read().strip()
    return [{
        "source_id": str(uuid.uuid4()),
        "title": os.path.basename(path),
        "page": 0,
        "content": content,
    }]

async def doc_parser(file_path: str) -> List[Dict]:
    """Dispatch based on file extension.
    Returns a list of normalized source dicts.
    """
    _, ext = os.path.splitext(file_path.lower())
    if ext == ".pdf":
        return await parse_pdf(file_path)
    elif ext in {".txt", ".md"}:
        return await parse_txt(file_path)
    else:
        raise ValueError(f"Unsupported document type: {ext}")
