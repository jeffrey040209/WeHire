"""One bounded PDF page -> PNG. Runs in an isolated, secret-free subprocess."""
import base64
from io import BytesIO
import json
import resource
import sys
import pypdfium2 as pdfium

def main():
    # Limits are applied before any untrusted input is read.
    resource.setrlimit(resource.RLIMIT_CPU, (8,8))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0,0))
    if sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_AS, (768*1024*1024,768*1024*1024))
    limits=json.loads(sys.argv[1])
    data=sys.stdin.buffer.read(limits["max_bytes"]+1)
    if len(data)>limits["max_bytes"]:
        raise ValueError("Render limit")
    with pdfium.PdfDocument(data) as document:
        if not 0 < limits["page"] <= len(document) <= limits["max_pages"]:
            raise ValueError("Page limit")
        page=document[limits["page"]-1]
        try:
            width,height=page.get_size()
            if min(width,height)<=0:
                raise ValueError("Invalid page")
            scale=min(2,1600/max(width,height))
            bitmap=page.render(scale=scale)
            try:
                image=bitmap.to_pil()
                output=BytesIO()
                image.save(output,format="PNG")
                if len(output.getvalue())>4000000:
                    raise ValueError("Image limit")
                print(json.dumps({"png":base64.b64encode(output.getvalue()).decode("ascii")}))
            finally:
                bitmap.close()
        finally:
            page.close()

if __name__ == "__main__":
    main()
