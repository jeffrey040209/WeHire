"""The interview invitation email in the company's format, as HTML, plain text and a calendar file.

Three kinds share one layout: the invite, an updated time after a reschedule, and a cancellation. The HTML
goes into a Gmail draft (or is copied by HR); the plain text fills Gmail's compose link, which cannot carry
formatting. Every value is escaped: names, links and notes are typed by staff or read from resumes.
"""
from base64 import b64encode
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from html import escape
from pathlib import Path
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

TIMEZONE = ZoneInfo("Asia/Kuala_Lumpur")
LOGO_PATH = Path(__file__).resolve().parents[1] / "assets" / "email-logo.png"

DEFAULT_DOCUMENTS = [
    "Photocopy of Identity Card (IC) or Passport",
    "Photocopy of your latest three months' payslip",
]
DEFAULT_ADDITIONAL_INFO = ("The goal of this interview is for the Hiring Manager(s) to get to know you better, "
    "and for you to ask any questions that you may have.")
DEFAULT_PREPARATION = [
    "Dress Code: Formal Attire",
    "Allow yourself to be 15 Minutes earlier into the meeting room prior to the stated interview time.",
    "Share any knowledge and achievements that are not listed in your resume.",
    "Elaborate more and Support your achievements with reliable resources and data.",
    "Always use the STAR method to answer open-ended questions. S-Situation, T-Tasks, A-Actions & R-Results.",
]
DEFAULT_AGENDA = [
    "Welcome and Introductions: Meet the interviewers and get an overview of the interview process.",
    "Candidate Introduction: Introduce yourself, covering your background, work experience, and key achievements.",
    "Skills and Experience Discussion: Interviewers will ask questions to understand your skills and how they align with the role.",
    "Role and Team Overview: Learn more about the role, the team, and how you might fit in.",
    "Q & A Session: Opportunity for you to ask any questions you have about the role or company.",
    "Next Steps: Brief discussion on the next steps in the hiring process.",
]
ROUND_SUGGESTIONS = ["First interview", "Technical interview", "Final interview"]


def logo_data_url() -> str:
    """The logo inline, for previews (sent messages attach it and reference it by Content-ID)."""
    return f"data:image/png;base64,{b64encode(LOGO_PATH.read_bytes()).decode('ascii')}"


def defaults():
    return {"documents": DEFAULT_DOCUMENTS, "additional_info": DEFAULT_ADDITIONAL_INFO, "preparation": DEFAULT_PREPARATION,
        "agenda": DEFAULT_AGENDA, "rounds": ROUND_SUGGESTIONS, "duration_minutes": 60}


@dataclass(frozen=True)
class Invite:
    """Everything one email shows; built from an interview row and the candidate."""
    kind: str  # invite | reschedule | cancel
    interview_id: int
    sequence: int
    candidate_name: str
    candidate_email: str
    role: str
    round_name: str
    starts_at: datetime
    duration_minutes: int
    mode: str
    meeting_link: str | None
    location: str | None
    interviewers: list
    documents: list
    documents_due: date | None
    documents_received: bool
    additional_info: str
    preparation: list
    agenda: list
    signature: dict
    company: str = ""


def local(value: datetime) -> datetime:
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).astimezone(TIMEZONE)


def when(value: datetime) -> str:
    """Monday (May 18, 2026) 04:00 PM, in Malaysia time."""
    at = local(value)
    return f"{at:%A} ({at:%B} {at.day}, {at.year}) {at:%I:%M %p}"


def due(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def interview_type(invite: Invite) -> str:
    return "Online Interview Session" if invite.mode == "online" else "In-person Interview Session"


def subject(invite: Invite) -> str:
    """Names the round: "Technical Interview Invitation – Role at Company"; a round without the word
    interview (e.g. "Case study") goes in brackets: "Interview Invitation (Case Study) – Role"."""
    where = f" at {invite.company}" if invite.company else ""
    # Capitalise each word's first letter only, so acronyms such as HR stay as typed.
    name = " ".join(word[:1].upper() + word[1:] for word in invite.round_name.split())
    if name and "interview" in name.lower():
        heads = {"cancel": f"{name} Cancelled", "reschedule": f"Updated {name} Schedule", "invite": f"{name} Invitation"}
    else:
        note = f" ({name})" if name else ""
        heads = {"cancel": f"Interview Cancelled{note}", "reschedule": f"Updated Interview Schedule{note}", "invite": f"Interview Invitation{note}"}
    return f"{heads[invite.kind]} – {invite.role}{where}"


def _asks_documents(invite: Invite) -> bool:
    return bool(invite.documents) and not invite.documents_received


def _intro(invite: Invite) -> list[str]:
    """Opening paragraphs; the documents list sits between the first and the second."""
    if invite.kind == "cancel":
        return [f"We regret to inform you that your {invite.round_name.lower()} for the {invite.role} position, "
                f"scheduled for {when(invite.starts_at)}, has been cancelled.",
                "We apologise for any inconvenience caused and will be in touch with you regarding the next steps."]
    if invite.kind == "reschedule":
        first = f"Please note that your {invite.round_name.lower()} for the {invite.role} position has been rescheduled."
    else:
        first = ("Congratulations on advancing to the next stage of our interview process! We're excited to move forward"
                 + (" and would like to request a few documents from you as we finalize the interview details with our Hiring Manager."
                    if _asks_documents(invite) else f" with your application for the {invite.role} position."))
    if invite.kind == "reschedule":
        then = "The updated interview details are as follows:"
    elif _asks_documents(invite):
        then = "Once we've received and reviewed your documents, we will proceed with your interview, which has been scheduled as follows:"
    else:
        then = "Your interview has been scheduled as follows:"
    return [first, then]


def _interviewer_lines(invite: Invite) -> list[str]:
    return [f"{p['name']} - {p['role']}" if p.get("role") else p["name"] for p in invite.interviewers]


def _rows(invite: Invite) -> list[tuple[str, str, list[str] | None, bool]]:
    """(label, text, list items, numbered) for the Interview Details table."""
    rows = [("Interview Date & Time:", when(invite.starts_at), None, False),
            ("Interview Type:", interview_type(invite), None, False)]
    if invite.mode == "online":
        rows.append(("Interview Link:", invite.meeting_link or "To be shared", None, False))
    else:
        rows.append(("Interview Location:", invite.location or "To be shared", None, False))
    if invite.interviewers:
        rows.append(("Interviewer:", "", _interviewer_lines(invite), True))
    if invite.additional_info.strip():
        rows.append(("Additional Info:", invite.additional_info.strip(), None, False))
    if invite.preparation:
        rows.append(("Preparation required before the interview:", "", list(invite.preparation), False))
    if invite.agenda:
        rows.append(("Interview Agenda:", "", list(invite.agenda), True))
    return rows


def _signature_lines(invite: Invite) -> list[str]:
    sign = invite.signature
    return [line for line in (sign.get("name", ""), sign.get("title", ""), sign.get("phone", "")) if line]


def text(invite: Invite) -> str:
    """Plain-text version for Gmail's compose link and as the email's text part."""
    out = [f"Hi {invite.candidate_name},", ""]
    intro = _intro(invite)
    out += [intro[0], ""]
    if invite.kind != "cancel":
        if _asks_documents(invite):
            out += ["Documents Required:"] + [f"- {item}" for item in invite.documents]
            if invite.documents_due:
                out += ["", f"Please submit these documents by {due(invite.documents_due)}."]
            out.append("")
        out += [intro[1], "", "INTERVIEW DETAILS"]
        for label, value, items, numbered in _rows(invite):
            if items is None:
                out.append(f"{label} {value}")
            else:
                out.append(label)
                out += [f"  {n}. {item}" if numbered else f"  - {item}" for n, item in enumerate(items, 1)]
        out.append("")
    else:
        out += [intro[1], ""]
    out += ["Warmest Regards,"] + _signature_lines(invite)
    return "\n".join(out)


def _link(value: str) -> str:
    safe = escape(value)
    return f'<a href="{safe}" style="color:#5b3fd0">{safe}</a>' if value.startswith(("https://", "http://")) else safe


CELL = "border:1px solid #d6d3e0;padding:10px 12px;vertical-align:top;font-size:14px;line-height:1.5"


MARK = '<mark style="background:#ece5ff;color:#4c2fb8;border-radius:4px;padding:0 3px">{}</mark>'
HIGHLIGHTED = ("Interview Date & Time:", "Interview Link:", "Interview Location:", "Interviewer:")


def html(invite: Invite, *, highlight: bool = False, logo_cid: str | None = None) -> str:
    """The company layout: greeting, documents, the Interview Details table, then the signature and logo.
    The preview uses a data URL. Gmail messages reference the inline MIME part by Content-ID.
    highlight marks the values typed for this interview, for the preview while scheduling (never in the sent email)."""
    p = 'style="margin:0 0 14px"'
    mark = MARK.format if highlight else (lambda value: value)
    intro = _intro(invite)
    parts = [f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.6;color:#1f1d24">',
             f"<p {p}>Hi {escape(invite.candidate_name)},</p>", f"<p {p}>{escape(intro[0])}</p>"]
    if invite.kind != "cancel":
        if _asks_documents(invite):
            parts.append('<p style="margin:0 0 6px"><b>Documents Required:</b></p><ul style="margin:0 0 14px;padding-left:22px">'
                + "".join(f"<li>{escape(item)}</li>" for item in invite.documents) + "</ul>")
            if invite.documents_due:
                parts.append(f"<p {p}>Please submit these documents by <b>{mark(due(invite.documents_due))}</b>.</p>")
        parts.append(f"<p {p}>{escape(intro[1])}</p>")
        parts.append('<p style="margin:0 0 6px"><b>Interview Details:</b></p>'
            '<table cellpadding="0" cellspacing="0" style="border-collapse:collapse;width:100%;max-width:720px;margin:0 0 18px">')
        for label, value, items, numbered in _rows(invite):
            marked = mark if label in HIGHLIGHTED else (lambda value: value)
            if items is None:
                body = marked(_link(value) if label == "Interview Link:" else escape(value))
            else:
                tag = "ol" if numbered else "ul"
                body = f'<{tag} style="margin:0;padding-left:20px">' + "".join(f"<li>{marked(escape(item))}</li>" for item in items) + f"</{tag}>"
            parts.append(f'<tr><td style="{CELL};width:34%;background:#f4f2fa;font-weight:bold">{escape(label)}</td>'
                         f'<td style="{CELL}">{body}</td></tr>')
        parts.append("</table>")
    else:
        parts.append(f"<p {p}>{escape(intro[1])}</p>")
    parts.append('<p style="margin:18px 0 0">Warmest Regards,<br>' + "<br>".join(escape(line) for line in _signature_lines(invite)) + "</p>")
    logo_src = f"cid:{logo_cid}" if logo_cid else logo_data_url()
    parts.append(f'<p style="margin:12px 0 0"><img src="{escape(logo_src)}" alt="WeHire" width="36" height="36"'
                 ' style="display:block;width:36px;height:36px"></p>')
    parts.append("</div>")
    return "".join(parts)


def _ics_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n")


def _fold(line: str) -> str:
    """RFC 5545 folding: lines over 75 octets continue on the next line after a space."""
    data, out = line.encode(), []
    while len(data) > 75:
        cut = 75 if not out else 74
        while cut and (data[cut] & 0xC0) == 0x80:  # never split a UTF-8 character
            cut -= 1
        out.append(data[:cut].decode())
        data = data[cut:]
    out.append(data.decode())
    return "\r\n ".join(out)


def ics(invite: Invite, *, now: datetime | None = None) -> bytes:
    """A calendar file the candidate can open to add the interview; the same UID updates it after a reschedule."""
    stamp = (now or datetime.now(UTC)).astimezone(UTC)
    start = invite.starts_at.astimezone(UTC) if invite.starts_at.tzinfo else invite.starts_at.replace(tzinfo=UTC)
    where = invite.meeting_link if invite.mode == "online" else invite.location
    summary = f"{invite.round_name} – {invite.role}" + (f" ({invite.company})" if invite.company else "")
    details = [interview_type(invite)]
    if invite.mode == "online" and invite.meeting_link:
        details.append(f"Link: {invite.meeting_link}")
    if invite.interviewers:
        details.append("Interviewers: " + ", ".join(_interviewer_lines(invite)))
    description = "\n".join(details)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//WeHire//Interviews//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
        "BEGIN:VEVENT", f"UID:interview-{invite.interview_id}@wehire", f"SEQUENCE:{invite.sequence}",
        f"DTSTAMP:{stamp:%Y%m%dT%H%M%SZ}", f"DTSTART:{start:%Y%m%dT%H%M%SZ}",
        f"DTEND:{start + timedelta(minutes=invite.duration_minutes):%Y%m%dT%H%M%SZ}",
        f"SUMMARY:{_ics_text(summary)}", f"DESCRIPTION:{_ics_text(description)}", "STATUS:CONFIRMED"]
    if where:
        lines.append(f"LOCATION:{_ics_text(where)}")
    if invite.mode == "online" and invite.meeting_link and invite.meeting_link.startswith("https://"):
        lines.append(f"URL:{invite.meeting_link}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return ("\r\n".join(_fold(line) for line in lines) + "\r\n").encode()


def mime(invite: Invite) -> bytes:
    """Gmail message with a plain-text alternative, an inline logo and a calendar file for scheduled interviews."""
    message = EmailMessage()
    message["To"] = formataddr((invite.candidate_name, invite.candidate_email))
    message["Subject"] = subject(invite)
    message.set_content(text(invite))
    logo_cid = make_msgid(domain="wehire.local")
    message.add_alternative(html(invite, logo_cid=logo_cid[1:-1]), subtype="html")
    html_part = message.get_payload()[-1]
    html_part.add_related(LOGO_PATH.read_bytes(), maintype="image", subtype="png", cid=logo_cid)
    if invite.kind != "cancel":
        message.add_attachment(ics(invite), maintype="text", subtype="calendar", filename="interview.ics")
    return message.as_bytes()


def compose_url(invite: Invite) -> str:
    """Gmail's compose window with To, Subject and the plain-text body filled in."""
    return "https://mail.google.com/mail/?" + urlencode({"view": "cm", "fs": "1", "to": invite.candidate_email,
        "su": subject(invite), "body": text(invite)}, quote_via=quote)
