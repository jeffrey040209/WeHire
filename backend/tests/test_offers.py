"""Job offers: HR records the terms, sends the offer email with its files, and records the candidate's answer."""
from datetime import date, timedelta
from email import message_from_bytes, policy
from types import SimpleNamespace

from sqlalchemy import select

from app.models import ScreeningDecision, VacancyLifecycle
from app.services import google_workspace as google, interviews, offer_email as mail
from test_auth import harness  # noqa: F401
from test_interview_feedback import interview, signed_in

SIGNATURE = {"name": "Hr Example", "title": "HR Executive", "phone": "+60 12-000 0000"}
PDF = b"%PDF-1.4\n% offer letter\n"


def terms(**extra):
    return {"position": "AI Agent Engineer", "salary": "6500.00", "salary_period": "month",
            "start_date": (date.today() + timedelta(days=30)).isoformat(), "reply_by": (date.today() + timedelta(days=7)).isoformat(),
            "documents": ["Offer Letter", " ", "Employee Particulars Form"], "guideline": ["Fill in Bahagian A", "Sign"],
            "password_hint": "DDMMYYYY (Date of Birth)", "cc": ["boss@example.com", "BOSS@example.com"], "signature": SIGNATURE, **extra}


def live(h):
    """The pipeline board shows approved, not archived, vacancies."""
    h.db.add(VacancyLifecycle(vacancy_id=h.vacancies[0].id, status="approved"))
    h.db.commit()


def decide(h, headers, row, decision="offer"):
    url = f"/staff/interviews/{row.id}/feedback"
    assert h.client.put(f"{url}/form", json={"kind": "both"}, headers=headers).status_code == 200
    assert h.client.post(f"{url}/decision", json={"decision": decision}, headers=headers).status_code == 200


def card(h, app_id):
    return next(i for i in h.client.get("/staff/pipeline").json()["items"] if i["application_id"] == app_id)


def funnel(h):
    metric = h.client.get(f"/staff/dashboard/metrics?vacancy_id={h.vacancies[0].id}").json()
    return {step["key"]: step["count"] for step in metric["funnel"]}


def outcomes(h, app_id):
    return [d.outcome for d in h.db.scalars(select(ScreeningDecision).where(ScreeningDecision.application_id == app_id)
                                            .order_by(ScreeningDecision.id))]


def test_the_email_follows_the_template_with_the_signature():
    offer = mail.OfferEmail(candidate_name="Lee Chen Zhun", candidate_email="lee@example.com", position="AI Agent Engineer",
        documents=mail.DEFAULT_DOCUMENTS, guideline=["Sign"], reply_by=date(2026, 5, 29), password_hint=mail.DEFAULT_PASSWORD_HINT,
        signature=SIGNATURE, company="Example Sdn Bhd", cc=["boss@example.com"], attachments=[("offer.pdf", "application/pdf", PDF)])
    text = mail.text(offer)
    assert text.startswith("Hi Lee Chen Zhun,") and "fill the position of AI Agent Engineer" in text
    assert ("Kindly sign the Offer Letter, fill up the Employee Particulars Form, Borang TP3 and reply to all "
            "with your signed copy by 29/05/2026.") in text
    assert "Password Format: DDMMYYYY (Date of Birth)" in text and "HR Executive" in text and "+60 12-000 0000" in text
    message = message_from_bytes(mail.mime(offer), policy=policy.default)
    assert message["To"] == "Lee Chen Zhun <lee@example.com>" and message["Cc"] == "boss@example.com"
    assert [part.get_filename() for part in message.iter_attachments() if part.get_filename()] == ["offer.pdf"]
    assert "<b>reply to all</b>" in mail.html(offer)


def test_hr_prepares_an_offer_attaches_files_and_sends_it_from_gmail(harness, monkeypatch):
    h = harness
    headers = signed_in(h)
    live(h)
    app_id = h.applications["bob"].id
    row = interview(h)
    url = f"/staff/applications/{app_id}/offer"

    # Only a shortlisted candidate gets an offer.
    blank = h.client.get(url).json()
    assert blank["offer"] is None and blank["defaults"]["documents"] == mail.DEFAULT_DOCUMENTS and blank["role"]
    assert h.client.put(url, json=terms(), headers=headers).status_code == 409
    decide(h, headers, row)
    assert card(h, app_id)["stage"] == "offer" and card(h, app_id)["offer"] is None

    preview = h.client.post(f"{url}/preview", json=terms(), headers=headers).json()
    assert preview["subject"].startswith("Offer of Employment – AI Agent Engineer") and preview["cc"] == ["boss@example.com"]
    bad = h.client.put(url, json=terms(cc=["not-an-email"]), headers=headers)
    assert bad.status_code == 422 and bad.json()["detail"] == "Check the CC email addresses."
    saved = h.client.put(url, json=terms(salary=None), headers=headers)
    assert saved.status_code == 200, saved.text
    offer = saved.json()["offer"]
    assert offer["status"] == "draft" and offer["documents"] == ["Offer Letter", "Employee Particulars Form"]
    assert offer["cc"] == ["boss@example.com"] and saved.json()["signature"]["title"] == "HR Executive"
    assert funnel(h)["offer"] == 0  # a draft is not sent yet
    assert card(h, app_id)["offer"]["status"] == "draft"

    files = f"/staff/offers/{offer['id']}/attachments"
    fake = h.client.post(files, files={"file": ("letter.pdf", b"not a pdf", "application/pdf")}, headers=headers)
    assert fake.status_code == 415
    added = h.client.post(files, files={"file": ("../Offer Letter.pdf", PDF, "application/pdf")}, headers=headers)
    assert added.status_code == 200, added.text
    attachment = added.json()["offer"]["attachments"][0]
    assert attachment["filename"] == "Offer Letter.pdf"
    assert h.client.get(f"{files}/{attachment['id']}").content == PDF

    # Sending needs the salary, then goes out from the user's Gmail with the file attached.
    monkeypatch.setattr(interviews, "_google", lambda db, auth, scope: ("token", SimpleNamespace(google_email="hr@example.com")))
    sent = []
    monkeypatch.setattr(google, "send_upload", lambda token, raw: sent.append(raw) or "message-id")
    incomplete = h.client.post(f"/staff/offers/{offer['id']}/send", headers=headers)
    assert incomplete.status_code == 409 and "the salary" in incomplete.json()["detail"] and not sent
    assert h.client.put(url, json=terms(), headers=headers).json()["offer"]["salary"] == "6500.00"
    done = h.client.post(f"/staff/offers/{offer['id']}/send", headers=headers)
    assert done.status_code == 200, done.text
    assert done.json()["offer"]["status"] == "sent" and done.json()["offer"]["sent_by"] == "Hr Example"
    message = message_from_bytes(sent[0], policy=policy.default)
    assert message["Cc"] == "boss@example.com"
    assert [p.get_filename() for p in message.iter_attachments() if p.get_filename()] == ["Offer Letter.pdf"]

    # A sent offer is fixed.
    assert h.client.put(url, json=terms(), headers=headers).status_code == 409
    assert h.client.delete(f"{files}/{attachment['id']}", headers=headers).status_code == 409
    assert h.client.post(f"/staff/offers/{offer['id']}/sent", headers=headers).status_code == 409
    assert card(h, app_id)["stage"] == "offer" and card(h, app_id)["offer"]["status"] == "sent"

    accepted = h.client.post(f"/staff/offers/{offer['id']}/response", json={"outcome": "accepted"}, headers=headers)
    assert accepted.status_code == 200 and accepted.json()["offer"]["status"] == "accepted"
    assert card(h, app_id)["stage"] == "hired"
    assert funnel(h)["offer"] == 1 and funnel(h)["hired"] == 1


def test_an_offer_marked_as_sent_and_declined_moves_to_rejected(harness):
    h = harness
    headers = signed_in(h)
    live(h)
    app_id = h.applications["bob"].id
    decide(h, headers, interview(h))
    offer = h.client.put(f"/staff/applications/{app_id}/offer", json=terms(), headers=headers).json()["offer"]
    early = h.client.post(f"/staff/offers/{offer['id']}/response", json={"outcome": "declined"}, headers=headers)
    assert early.status_code == 409
    copy = h.client.get(f"/staff/offers/{offer['id']}/email").json()
    assert copy["to"] and "mail.google.com" in copy["compose_url"] and "reply to all" in copy["text"]
    assert h.client.post(f"/staff/offers/{offer['id']}/sent", headers=headers).json()["offer"]["status"] == "sent"

    declined = h.client.post(f"/staff/offers/{offer['id']}/response", json={"outcome": "declined", "reason": "Took another offer"},
                             headers=headers)
    assert declined.status_code == 200, declined.text
    assert declined.json()["offer"]["decline_reason"] == "Took another offer" and declined.json()["can_respond"] is False
    assert outcomes(h, app_id)[-1] == "reject"
    remark = h.db.scalar(select(ScreeningDecision.remark).where(ScreeningDecision.application_id == app_id)
                         .order_by(ScreeningDecision.id.desc()).limit(1))
    assert remark == "Offer declined: Took another offer"
    assert card(h, app_id)["stage"] == "rejected" and card(h, app_id)["offer"]["status"] == "declined"
    assert funnel(h)["offer"] == 1 and funnel(h)["hired"] == 0  # a declined offer was still sent
