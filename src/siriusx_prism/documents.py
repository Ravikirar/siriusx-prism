"""Read attached documents as plain text, locally. Nothing is uploaded until
the user sends a request. Supports text-like files, .docx and .pdf."""
import re
import zipfile
from html import unescape
from pathlib import Path

TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".log", ".xml", ".html", ".htm",
                 ".yaml", ".yml", ".ini", ".cfg", ".toml", ".py", ".js", ".ts", ".java", ".c", ".cpp",
                 ".cs", ".go", ".rs", ".rb", ".php", ".sql", ".sh", ".ps1", ".bat", ".css", ".rtf", ""}
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_CHARS = 400_000


class DocumentError(ValueError):
    pass


def _docx(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        info = archive.getinfo("word/document.xml")
        if info.file_size > 50 * 1024 * 1024:
            raise DocumentError("too large")
        xml = archive.read(info).decode("utf-8", "replace")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab/>", "\t", xml)
    return unescape(re.sub(r"<[^>]+>", "", xml))


def _pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader  # noqa: PLC0415
    except ImportError as error:
        raise DocumentError("pdf unsupported") from error
    reader = PdfReader(str(path))
    if reader.is_encrypted:
        raise DocumentError("encrypted")
    parts = []
    for page in reader.pages[:500]:
        parts.append(page.extract_text() or "")
        if sum(map(len, parts)) > MAX_CHARS:
            break
    return "\n".join(parts)


def read(path_like) -> dict:
    path = Path(path_like)
    if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise DocumentError("unreadable")
    suffix = path.suffix.lower()
    if suffix == ".docx":
        text = _docx(path)
    elif suffix == ".pdf":
        text = _pdf(path)
    elif suffix in TEXT_SUFFIXES:
        raw = path.read_bytes()
        if b"\x00" in raw[:4096]:
            raise DocumentError("binary")
        for encoding in ("utf-8-sig", "utf-16", "cp1252"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise DocumentError("encoding")
    else:
        raise DocumentError("unsupported")
    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise DocumentError("empty")
    truncated = len(text) > MAX_CHARS
    return {"source": path.name[:200], "content": text[:MAX_CHARS], "truncated": truncated}
