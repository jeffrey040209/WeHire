"""Bounded original-file processing. Parsing never inherits application secrets."""
import json
import os
from pathlib import Path
import subprocess
import sys
from app.schemas.evidence import ParsedDocument

class ProcessingError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)

def parse_original(data, limits, timeout):
    try:
        result = subprocess.run([sys.executable, "-m", "app.services.document_parser", json.dumps(limits)],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout,
            cwd=Path(__file__).resolve().parents[2], env={"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1"})
        if result.returncode != 0 or len(result.stdout) > limits["max_chars"]*12 + 2000000:
            raise ValueError("Parser output limit")
        return ParsedDocument.model_validate_json(result.stdout)
    except (subprocess.TimeoutExpired, ValueError, OSError):
        return ParsedDocument(segments=[], status="extraction_failed")

def render_page(data, snapshot, page):
    import base64
    limits={"max_bytes":snapshot.max_bytes,"max_pages":snapshot.max_pages,"page":page}
    try:
        result=subprocess.run([sys.executable,"-m","app.services.resume_render",json.dumps(limits)],
            input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=snapshot.parse_timeout,
            cwd=Path(__file__).resolve().parents[2],env={"PATH":os.defpath,"PYTHONDONTWRITEBYTECODE":"1"})
        if result.returncode!=0 or len(result.stdout)>5500000:
            raise ValueError("Render failed")
        png=json.loads(result.stdout)["png"]
        binary=base64.b64decode(png,validate=True)
        if not binary.startswith(b"\x89PNG\r\n\x1a\n") or len(binary)>4000000:
            raise ValueError("Invalid image")
        return "data:image/png;base64,"+png
    except (subprocess.TimeoutExpired,ValueError,KeyError,TypeError,OSError):
        raise ProcessingError("render_failed") from None


def preview(data, kind, settings):
    parsed = parse_original(data, {"kind":kind, "max_bytes":settings.resume_max_bytes,
        "max_pages":settings.resume_max_pages,"max_uncompressed":settings.resume_docx_max_uncompressed_bytes,
        "max_chars":settings.resume_text_max_chars}, settings.resume_validation_timeout_seconds)
    return {"text":"\n\n".join(s.text for s in parsed.segments) or None, "status":parsed.status, "truncated":parsed.truncated}
