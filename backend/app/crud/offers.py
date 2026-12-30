from sqlalchemy import select

from app.models import Offer, OfferAttachment


def for_application(db, app_id, *, lock=False):
    """The application's live offer, if any."""
    statement = select(Offer).where(Offer.application_id == app_id)
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement)


def get(db, offer_id, *, lock=False):
    statement = select(Offer).where(Offer.id == offer_id)
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement)


def for_applications(db, app_ids):
    return {row.application_id: row for row in db.scalars(select(Offer).where(Offer.application_id.in_(app_ids)))} if app_ids else {}


def add(db, **values):
    row = Offer(**values)
    db.add(row)
    db.flush()
    return row


def attachments(db, offer_id):
    return list(db.scalars(select(OfferAttachment).where(OfferAttachment.offer_id == offer_id).order_by(OfferAttachment.id)))


def attachment(db, offer_id, attachment_id):
    return db.scalar(select(OfferAttachment).where(OfferAttachment.id == attachment_id, OfferAttachment.offer_id == offer_id))


def add_attachment(db, **values):
    row = OfferAttachment(**values)
    db.add(row)
    db.flush()
    return row
