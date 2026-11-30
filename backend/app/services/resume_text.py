"""Bounded mechanical text reading, not LLM evidence extraction or OCR."""
from io import BytesIO
import json,re,sys,zipfile


def main():
    import resource
    resource.setrlimit(resource.RLIMIT_CPU,(5,5))
    resource.setrlimit(resource.RLIMIT_FSIZE,(0,0))
    if sys.platform.startswith("linux"):resource.setrlimit(resource.RLIMIT_AS,(512*1024*1024,512*1024*1024))
    limits=json.loads(sys.argv[1]);data=sys.stdin.buffer.read(limits["max_bytes"]+1)
    cap=limits["max_chars"];parts=[];length=0;truncated=False;empty_pages=0
    def append(text):
        nonlocal length,truncated
        # Remove NUL and unsafe display controls; retain readable whitespace.
        text=re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]","",text).strip()
        if not text:return
        if parts:text="\n\n"+text
        remaining=max(0,cap-length)
        if len(text)>remaining:truncated=True
        parts.append(text[:remaining]);length+=min(len(text),remaining)
    try:
        if len(data)>limits["max_bytes"]:raise ValueError()
        if limits["kind"]=="pdf":
            from pypdf import PdfReader
            reader=PdfReader(BytesIO(data),strict=True)
            if reader.is_encrypted or len(reader.pages)>limits["max_pages"]:raise ValueError()
            for index,page in enumerate(reader.pages):
                text=page.extract_text() or ""
                if not text.strip():empty_pages+=1
                append(text)
                if length>=cap:
                    truncated=truncated or index<len(reader.pages)-1
                    break
            status="needs_ocr" if not length else "partial_text" if empty_pages else "extracted"
        else:
            from defusedxml.ElementTree import fromstring
            namespace="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            with zipfile.ZipFile(BytesIO(data)) as archive:
                names=archive.namelist()
                selected=sorted(n for n in names if re.fullmatch(r"word/header[0-9]+\.xml",n))+["word/document.xml"]+sorted(n for n in names if re.fullmatch(r"word/footer[0-9]+\.xml",n))
                total=0
                for name in selected:
                    with archive.open(name) as stream:raw=stream.read(limits["max_uncompressed"]-total+1)
                    total+=len(raw)
                    if total>limits["max_uncompressed"]:raise ValueError()
                    root=fromstring(raw,forbid_dtd=True,forbid_entities=True,forbid_external=True)
                    for paragraph in root.iter(namespace+"p"):
                        text="".join(node.text or "" if node.tag==namespace+"t" else "\t" if node.tag==namespace+"tab" else "\n" if node.tag in {namespace+"br",namespace+"cr"} else "" for node in paragraph.iter())
                        append(text)
                        if length>=cap:truncated=True;break
                    if length>=cap:break
            status="extracted" if length else "no_text"
        print(json.dumps({"text":"".join(parts) or None,"status":status,"truncated":truncated}))
    except Exception:print(json.dumps({"text":None,"status":"extraction_failed","truncated":False}))


if __name__=="__main__":main()
