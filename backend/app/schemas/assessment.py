"""Bounded reported-result contracts; no suitability or inferred psychometric traits."""
from app.schemas.stored_ai import RetiredRepairCompatibility
from typing import Literal
from pydantic import Field, model_validator
from app.schemas.vacancy import Input
import re

Kind = Literal["disc", "iq"]
PROVIDERS = {"disc": {"123test", "crystal", "truity"}, "iq": {"mensa"}}
LINKS = {"disc": [
    {"name":"123test", "url":"https://www.123test.com/disc-personality-test/"},
    {"name":"Crystal", "url":"https://www.crystalknows.com/free-disc-assessment"},
    {"name":"Truity", "url":"https://www.truity.com/test/disc-personality-test"}],
    "iq":[{"name":"Mensa IQ Challenge", "url":"https://www.mensa.org/mensa-iq-challenge/#test"}]}

class AssessmentSnapshot(Input, RetiredRepairCompatibility):
    submission_id: int = Field(gt=0)
    application_id: int = Field(gt=0)
    configuration_id: int = Field(gt=0)
    source_revision: int = Field(gt=0)
    kind: Kind
    image_ids: list[int] = Field(min_length=1,max_length=3)
    provider: Literal["alibaba"] = "alibaba"
    model: str
    base_url: str
    timeout_seconds: int = Field(ge=1,le=60)
    temperature: float | None = None
    max_tokens: int = Field(ge=1,le=32768)

    parent_job_id: int | None = None

class ImageText(Input):
    image: int = Field(ge=1,le=3)
    text: str = Field(max_length=12000)

class ReportedField(Input):
    label: str = Field(min_length=1,max_length=100)
    value: str = Field(min_length=1,max_length=300)
    image: int = Field(ge=1,le=3)
    quote: str = Field(min_length=1,max_length=1500)

class ReportExtraction(Input):
    status: Literal["readable","partial","unreadable","wrong_type"]
    transcriptions: list[ImageText] = Field(min_length=1,max_length=3)
    fields: list[ReportedField] = Field(default_factory=list,max_length=30)

    @model_validator(mode="before")
    @classmethod
    def normalise(cls, data):
        """Tolerate harmless model formatting; evidence checks run afterwards in validate_report."""
        if not isinstance(data, dict):return data
        status=str(data.get("status","")).strip().lower().replace(" ","_").replace("-","_")
        rows=lambda value:[row for row in value if isinstance(row,dict)] if isinstance(value,list) else []
        texts=[{"image":row.get("image"),"text":str(row.get("text") or "")[:12000]} for row in rows(data.get("transcriptions"))]
        fields=[]
        for row in rows(data.get("fields")):
            label,value,quote=(str(row.get(key) or "").strip() for key in ("label","value","quote"))
            if label and value and quote and len(value)<=300 and len(quote)<=1500:
                fields.append({"label":label[:100],"value":value,"image":row.get("image"),"quote":quote})
        return {"status":{"wrong":"wrong_type","partially_readable":"partial"}.get(status,status),"transcriptions":texts[:3],"fields":fields[:30]}

MARKUP=re.compile(r"<[^>]*>|\*\*|__|`")


def clean(text):
    """Plain single-line text: markup removed, whitespace collapsed (React escapes the rest)."""
    return " ".join(MARKUP.sub("", str(text)).split()) if text is not None else ""


def short(text, limit):
    return text if len(text)<=limit else text[:limit-1].rsplit(" ",1)[0].rstrip(",;:")+"…"


class Explanation(Input):
    """Model wording is normalised instead of rejected; only an empty summary fails."""
    summary_sentences: list[str] = Field(min_length=1,max_length=6)
    highlights: list[str] = Field(default_factory=list,max_length=8)
    limitations: list[str] = Field(min_length=1,max_length=5)

    @model_validator(mode="before")
    @classmethod
    def normalise(cls, data):
        if not isinstance(data, dict):return data
        data={key:data.get(key) for key in ("summary_sentences","highlights","limitations")}
        listed=lambda value:[value] if isinstance(value,str) else value if isinstance(value,list) else []
        sentences=[]
        for item in listed(data.get("summary_sentences")):
            text=short(clean(item),500)
            if text:sentences.append(text if text[-1] in ".!?…" else text+".")
        data["summary_sentences"]=sentences[:6]
        joined=" ".join(data["summary_sentences"]);highlights=[]
        for item in listed(data.get("highlights")):
            text=clean(item).strip(" .,;:\"'“”‘’")
            if not text or len(text)>80:continue
            # Exact text first; otherwise a whole-word, case-insensitive match copied from the summary.
            found=text if text in joined else (m.group(0) if (m:=re.search(rf"(?<!\w){re.escape(text)}(?!\w)",joined,re.I)) else None)
            if found and found not in highlights:highlights.append(found)
        data["highlights"]=highlights[:8]
        limitations=[short(clean(item),400) for item in listed(data.get("limitations"))]
        data["limitations"]=[item for item in limitations if item][:5] or ["Candidate-uploaded screenshot; not independently verified."]
        return data

class AssessmentResult(Input):
    submission_id: int
    kind: Kind
    extracted: ReportExtraction
    explanation: Explanation
