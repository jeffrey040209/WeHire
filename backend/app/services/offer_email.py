"""The job offer email in the company's format, as HTML and plain text, with the offer files attached.

Same look as the interview invitation: greeting, the documents attached, the guideline for filling them in, the
reply-by line, then the sender's signature and logo. Every value is escaped: names and lists are typed by staff.
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from html import escape
from urllib.parse import quote, urlencode

from app.services.interview_email import LOGO_PATH, TIMEZONE, logo_data_url

DEFAULT_DOCUMENTS = ["Offer Letter", "Employee Particulars Form", "Borang TP3"]
DEFAULT_PASSWORD_HINT = "DDMMYYYY (Date of Birth)"


def default_guideline(year: int | None = None) -> list[str]:
    """How to fill in Borang TP3 (income from earlier employers this year)."""
    y = year or datetime.now(TIMEZONE).year
    return [
        "Fill in Bahagian A",
        "Fill in Bahagian B",
        f"Fill in Bahagian C1 (Total GROSS BASIC in {y} ONLY - 今年{y}的total basic)",
        f"Fill in Bahagian C3 (Total EMPLOYEE EPF in {y} ONLY - 今年{y}的total epf)",
        "Fill in Bahagian C5 (PCB if have)",
        f"Fill in Bahagian D14 (EIS if have - total EIS in {y} ONLY)",
        "Sign",
    ]


def defaults() -> dict:
    return {"documents": DEFAULT_DOCUMENTS, "guideline": default_guideline(), "password_hint": DEFAULT_PASSWORD_HINT}


@dataclass(frozen=True)
class OfferEmail:
    candidate_name: str
    candidate_email: str
    position: str
    documents: list
    guideline: list
    reply_by: date | None
    password_hint: str
    signature: dict
    company: str = ""
    cc: list = field(default_factory=list)
    # (filename, media type, bytes); only the sent message carries them.
    attachments: list = field(default_factory=list)


def day(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def subject(offer: OfferEmail) -> str:
    return f"Offer of Employment – {offer.position}" + (f" ({offer.company})" if offer.company else "")


def _signature_lines(offer: OfferEmail) -> list[str]:
    sign = offer.signature
    return [line for line in (sign.get("name", ""), sign.get("title", ""), sign.get("phone", "")) if line]


def _ask(offer: OfferEmail) -> tuple[str, str, str]:
    """The reply line as (before, the bold "reply to all" part, after), built from the attached documents:
    "Kindly sign the Offer Letter, fill up the Employee Particulars Form, Borang TP3 and" / "reply to all" / "..."."""
    docs = list(offer.documents)
    if docs:
        steps = [f"sign the {docs[0]}"] + ([f"fill up the {', '.join(docs[1:])}"] if docs[1:] else [])
        before, after = f"Kindly {', '.join(steps)} and", " with your signed copy"
    else:
        before, after = "Kindly", " to accept this offer"
    return before, "reply to all", after


def _closing(offer: OfferEmail) -> str:
    where = f"in {offer.company}" if offer.company else "with us"
    return f"We are pleased that you have joined us and look forward to your continuous growth and success {where}."


def text(offer: OfferEmail) -> str:
    out = [f"Hi {offer.candidate_name},", "",
           f"Happy to inform you that we wish to employ you to fill the position of {offer.position}. "
           "We are delighted to have you and trust that you will have a fulfilling career and growth with us.", ""]
    if offer.documents:
        out += ["Attached herewith the documents for your further action."] + [f"  {n}. {item}" for n, item in enumerate(offer.documents, 1)]
    if offer.guideline:
        out += ["Guideline:"] + [f"• {item}" for item in offer.guideline]
    if offer.documents or offer.guideline:
        out.append("")
    before, bold, after = _ask(offer)
    out += [f"{before} {bold}{after}" + (f" by {day(offer.reply_by)}" if offer.reply_by else "") + ".", "", _closing(offer), ""]
    if offer.password_hint:
        out += [f"Password Format: {offer.password_hint}", ""]
    out += ["Warmest Regards,"] + _signature_lines(offer)
    return "\n".join(out)


MARK = '<mark style="background:#ece5ff;color:#4c2fb8;border-radius:4px;padding:0 3px">{}</mark>'


def html(offer: OfferEmail, *, highlight: bool = False, logo_cid: str | None = None) -> str:
    """highlight marks the values typed for this offer, for the preview while preparing it (never in the sent email)."""
    p = 'style="margin:0 0 14px"'
    mark = MARK.format if highlight else (lambda value: value)
    parts = ['<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.6;color:#1f1d24">',
             f"<p {p}>Hi <b>{escape(offer.candidate_name)}</b>,</p>",
             f"<p {p}>Happy to inform you that we wish to employ you to fill the position of <b>{mark(escape(offer.position))}</b>. "
             "We are delighted to have you and trust that you will have a fulfilling career and growth with us.</p>"]
    if offer.documents:
        parts.append('<p style="margin:0">Attached herewith the documents for your further action.</p>'
                     '<ol style="margin:0 0 6px;padding-left:44px">' + "".join(f"<li>{escape(item)}</li>" for item in offer.documents) + "</ol>")
    if offer.guideline:
        parts.append('<p style="margin:0"><b>Guideline</b>:</p><ul style="margin:0 0 14px;padding-left:22px">'
                     + "".join(f"<li>{escape(item)}</li>" for item in offer.guideline) + "</ul>")
    elif offer.documents:
        parts[-1] = parts[-1].replace('margin:0 0 6px', 'margin:0 0 14px')
    before, bold, after = _ask(offer)
    by = f" by <b>{mark(day(offer.reply_by))}</b>" if offer.reply_by else ""
    parts.append(f"<p {p}>{escape(before)} <b>{bold}</b>{escape(after)}{by}.</p>")
    parts.append(f"<p {p}>{escape(_closing(offer))}</p>")
    if offer.password_hint:
        parts.append(f"<p {p}>Password Format: {escape(offer.password_hint)}</p>")
    parts.append('<p style="margin:18px 0 0">Warmest Regards,<br>' + "<br>".join(escape(line) for line in _signature_lines(offer)) + "</p>")
    logo_src = f"cid:{logo_cid}" if logo_cid else logo_data_url()
    parts.append(f'<p style="margin:12px 0 0"><img src="{escape(logo_src)}" alt="WeHire" width="36" height="36"'
                 ' style="display:block;width:36px;height:36px"></p>')
    parts.append("</div>")
    return "".join(parts)


def mime(offer: OfferEmail) -> bytes:
    """Gmail message: plain-text alternative, inline logo, CC addresses and the offer files."""
    message = EmailMessage()
    message["To"] = formataddr((offer.candidate_name, offer.candidate_email))
    if offer.cc:
        message["Cc"] = ", ".join(offer.cc)
    message["Subject"] = subject(offer)
    message.set_content(text(offer))
    logo_cid = make_msgid(domain="wehire.local")
    message.add_alternative(html(offer, logo_cid=logo_cid[1:-1]), subtype="html")
    message.get_payload()[-1].add_related(LOGO_PATH.read_bytes(), maintype="image", subtype="png", cid=logo_cid)
    for filename, media_type, data in offer.attachments:
        maintype, _, subtype = media_type.partition("/")
        message.add_attachment(data, maintype=maintype or "application", subtype=subtype or "octet-stream", filename=filename)
    return message.as_bytes()


def compose_url(offer: OfferEmail) -> str:
    """Gmail's compose window with To, Cc, Subject and the plain-text body (the files are attached by hand)."""
    values = {"view": "cm", "fs": "1", "to": offer.candidate_email, "su": subject(offer), "body": text(offer)}
    if offer.cc:
        values["cc"] = ",".join(offer.cc)
    return "https://mail.google.com/mail/?" + urlencode(values, quote_via=quote)
