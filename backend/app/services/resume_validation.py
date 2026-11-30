"""Untrusted-file validation subprocess. No extraction, execution or network access."""
from io import BytesIO
import json,posixpath,re,resource,stat,sys,zipfile
from urllib.parse import urlsplit
from defusedxml.ElementTree import fromstring
from pypdf import PdfReader
from pypdf.generic import DictionaryObject,ArrayObject,IndirectObject


class InvalidFile(Exception):
    pass


def safe_url(value):
    return not any(ord(c)<32 for c in value) and urlsplit(value).scheme.lower() in {"http","https","mailto"}


def pdf(data,max_pages):
    if not re.match(rb"%PDF-(?:1\.[0-9]|2\.0)",data) or not data.rstrip().endswith(b"%%EOF"):
        raise InvalidFile("invalid_file")
    reader=PdfReader(BytesIO(data),strict=True)
    if reader.is_encrypted:raise InvalidFile("encrypted_file")
    if not 1 <= len(reader.pages) <= max_pages:raise InvalidFile("page_limit")
    blocked={"/JS","/JavaScript","/OpenAction","/AA","/Launch","/EmbeddedFiles","/RichMedia","/XFA","/AcroForm","/AF"}
    seen=set();stack=[(reader.trailer,0)];nodes=0
    while stack:
        item,depth=stack.pop();nodes+=1
        if nodes>20000 or depth>60:raise InvalidFile("complex_file")
        if isinstance(item,IndirectObject):
            key=(item.idnum,item.generation)
            if key in seen:continue
            seen.add(key);item=item.get_object()
        if isinstance(item,DictionaryObject):
            if blocked.intersection(item.keys()):raise InvalidFile("active_content")
            action=item.get("/S")
            if isinstance(action,IndirectObject):action=action.get_object()
            if str(action) in {"/Launch","/JavaScript","/SubmitForm","/ImportData","/GoToR","/GoToE","/Rendition","/RichMediaExecute"}:raise InvalidFile("active_content")
            if action is not None:
                if str(action)=="/URI":
                    if not safe_url(str(item.get("/URI",""))):raise InvalidFile("active_content")
                elif str(action)!="/GoTo" and str(item.get("/Type",""))=="/Action":raise InvalidFile("active_content")
            stack.extend((value,depth+1) for value in item.values())
        elif isinstance(item,ArrayObject):stack.extend((value,depth+1) for value in item)
    return "pdf"


def docx(data,max_uncompressed):
    with zipfile.ZipFile(BytesIO(data)) as archive:
        infos=archive.infolist();names=[i.filename for i in infos]
        if len(infos)>200 or len(set(n.casefold() for n in names))!=len(names):raise InvalidFile("unsafe_archive")
        if not {"[Content_Types].xml","word/document.xml","_rels/.rels"}.issubset(names):raise InvalidFile("invalid_file")
        if sum(i.file_size for i in infos)>max_uncompressed:raise InvalidFile("archive_limit")
        total=0;document_ok=False;types_ok=False;package_ok=False
        for info in infos:
            name=info.filename;lower=name.lower()
            if ("\\" in name or name.startswith("/") or ".." in name.split("/") or ":" in name or
                stat.S_ISLNK(info.external_attr >> 16) or info.flag_bits & 1 or
                info.compress_type not in {zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED}):raise InvalidFile("unsafe_archive")
            if any(x in lower for x in ("vbaproject","activex","embeddings/")) or lower.endswith((".bin",".exe",".dll",".com")):
                raise InvalidFile("active_content")
            if info.file_size>100*max(info.compress_size,1):raise InvalidFile("archive_limit")
            if info.is_dir():continue
            with archive.open(info) as stream:raw=stream.read(max_uncompressed-total+1)
            total+=len(raw)
            if total>max_uncompressed:raise InvalidFile("archive_limit")
            if lower.endswith((".xml",".rels")):
                root=fromstring(raw,forbid_dtd=True,forbid_entities=True,forbid_external=True)
                if name=="[Content_Types].xml" and root.tag!="{http://schemas.openxmlformats.org/package/2006/content-types}Types":raise InvalidFile("invalid_file")
                if lower.endswith(".rels") and root.tag!="{http://schemas.openxmlformats.org/package/2006/relationships}Relationships":raise InvalidFile("invalid_file")
                for node in root.iter():
                    if str(node.tag).rsplit("}",1)[-1] in {"altChunk","object","control"}:raise InvalidFile("active_content")
                    if str(node.tag).endswith("}Relationship"):
                        target=node.attrib.get("Target","");kind=node.attrib.get("Type","")
                        if node.attrib.get("TargetMode","").lower()=="external":
                            if not kind.endswith("/hyperlink") or not safe_url(target):raise InvalidFile("active_content")
                        else:
                            if "\\" in target or ":" in target or target.startswith("/"):raise InvalidFile("unsafe_archive")
                            folder="" if name=="_rels/.rels" else posixpath.dirname(posixpath.dirname(name))
                            resolved=posixpath.normpath(posixpath.join(folder,target))
                            if resolved.startswith("../"):raise InvalidFile("unsafe_archive")
                            if name=="_rels/.rels" and kind.endswith("/officeDocument") and resolved=="word/document.xml":package_ok=True
                    if str(node.tag).endswith("}Override"):
                        content=node.attrib.get("ContentType","").lower()
                        if any(x in content for x in ("macroenabled","vbaproject","oleobject","activex")):raise InvalidFile("active_content")
                        if node.attrib.get("PartName")=="/word/document.xml" and content=="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml":types_ok=True
                    instructions=[v for k,v in node.attrib.items() if k.endswith("}instr")]
                    if str(node.tag).endswith("}instrText"):instructions.append(node.text or "")
                    for instruction in instructions:
                        words=instruction.split()
                        if words and words[0].upper() not in {"PAGE","NUMPAGES"}:raise InvalidFile("active_content")
                if name=="word/document.xml":document_ok=root.tag=="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}document"
        if not (document_ok and types_ok and package_ok):raise InvalidFile("invalid_file")
    return "docx"


def main():
    # Limits are applied before any untrusted input is read.
    resource.setrlimit(resource.RLIMIT_CPU,(5,5))
    resource.setrlimit(resource.RLIMIT_FSIZE,(0,0))
    if sys.platform.startswith("linux"):resource.setrlimit(resource.RLIMIT_AS,(512*1024*1024,512*1024*1024))
    limits=json.loads(sys.argv[1]);data=sys.stdin.buffer.read(limits["max_bytes"]+1)
    try:
        if not data or len(data)>limits["max_bytes"]:raise InvalidFile("file_size")
        if data.startswith(b"%PDF-"):kind=pdf(data,limits["max_pages"])
        elif data.startswith(b"PK\x03\x04"):kind=docx(data,limits["max_uncompressed"])
        else:raise InvalidFile("invalid_file")
        print(json.dumps({"file_type":kind}))
    except InvalidFile as error:print(json.dumps({"error":str(error)}))
    except Exception:print(json.dumps({"error":"invalid_file"}))


if __name__=="__main__":main()
