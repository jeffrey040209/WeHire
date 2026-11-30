"""Legacy preview entrypoint; all source parsing lives in document_parser now."""
import json
import sys
from app.services.document_parser import parse

def main():
    limits = json.loads(sys.argv[1])
    try:
        parsed = parse(sys.stdin.buffer.read(limits["max_bytes"]+1), limits)
        result = {"text":"\n\n".join(s.text for s in parsed.segments) or None, "status":parsed.status, "truncated":parsed.truncated}
    except Exception:
        result = {"text":None,"status":"extraction_failed","truncated":False}
    print(json.dumps(result))

if __name__ == "__main__":
    main()
