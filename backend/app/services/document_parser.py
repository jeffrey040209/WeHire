"""Sandbox subprocess entrypoint: shared source mapping for previews and evidence."""
from io import BytesIO
import json
import re
import resource
import sys
import zipfile
from defusedxml.ElementTree import fromstring
from pypdf import PdfReader
from app.schemas.evidence import ParsedDocument, SourceSegment

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

def clean(text):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text).strip()

def parse(data, limits):
    segments, empty = [], []
    length, truncated = 0, False
    def append(text, location, page=None):
        nonlocal length, truncated
        text = clean(text)
        if not text:
            return
        remaining = max(0, limits["max_chars"] - length - (2 if segments else 0))
        if len(text) > remaining:
            truncated = True
        text = text[:remaining]
        if text:
            segments.append(SourceSegment(key=f"s{len(segments)+1:06d}", location=location, page=page, text=text))
            length += len(text) + (2 if len(segments) > 1 else 0)
        if len(segments) >= 10000:
            raise ValueError("Source limit")
    if len(data) > limits["max_bytes"]:
        raise ValueError("File limit")
    if limits["kind"] == "pdf":
        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted or not 0 < len(reader.pages) <= limits["max_pages"]:
            raise ValueError("PDF limit")
        for number, page in enumerate(reader.pages, 1):
            text = page.extract_text() or ""
            if not clean(text):
                empty.append(number)
            append(text, f"pdf/page/{number}", number)
    else:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            names = archive.namelist()
            selected = sorted(n for n in names if re.fullmatch(r"word/header[0-9]+\.xml", n)) + ["word/document.xml"] + sorted(n for n in names if re.fullmatch(r"word/footer[0-9]+\.xml", n))
            total = 0
            def walk(node, path):
                if node.tag == W + "p":
                    text = "".join((part.text or "") if part.tag == W+"t" else "\t" if part.tag == W+"tab" else "\n" if part.tag in {W+"br", W+"cr"} else "" for part in node.iter())
                    append(text, path)
                    return
                counters = {}
                for child in node:
                    name = child.tag.rsplit("}", 1)[-1]
                    counters[name] = counters.get(name, 0) + 1
                    walk(child, f"{path}/{name}[{counters[name]}]")
            for name in selected:
                with archive.open(name) as stream:
                    raw = stream.read(limits["max_uncompressed"] - total + 1)
                total += len(raw)
                if total > limits["max_uncompressed"]:
                    raise ValueError("Expansion limit")
                root = fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)
                walk(root, f"{name}/{root.tag.rsplit('}', 1)[-1]}[1]")
    status = "partial_text" if segments and empty else "extracted" if segments else "needs_ocr" if empty else "no_text"
    return ParsedDocument(segments=segments, empty_pages=empty, truncated=truncated, status=status)

def main():
    # Limits are applied before any untrusted input is read.
    resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    if sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_AS, (512*1024*1024, 512*1024*1024))
    limits = json.loads(sys.argv[1])
    try:
        result = parse(sys.stdin.buffer.read(limits["max_bytes"]+1), limits)
    except Exception:
        result = ParsedDocument(segments=[], status="extraction_failed")
    print(result.model_dump_json())

if __name__ == "__main__":
    main()
