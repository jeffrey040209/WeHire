"""Private conversation records and value-free tool execution receipts."""

from sqlalchemy import (
    ForeignKey,
    Identity,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    CheckConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, SoftDeleteMixin


class AssistantConversation(SoftDeleteMixin, Base):
    __tablename__ = "assistant_conversations"
    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )


class AssistantMessage(SoftDeleteMixin, Base):
    __tablename__ = "assistant_messages"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id", "idempotency_key", name="uq_assistant_message_request"
        ),
        CheckConstraint("role IN ('user','assistant')", name="assistant_message_role"),
    )
    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("assistant_conversations.id", ondelete="RESTRICT"), index=True
    )
    job_id: Mapped[int | None] = mapped_column(
        ForeignKey("processing_jobs.id", ondelete="RESTRICT"), unique=True
    )
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    references: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), default=list
    )


class AssistantToolCall(SoftDeleteMixin, Base):
    __tablename__ = "assistant_tool_calls"
    __table_args__ = (
        UniqueConstraint(
            "job_id", "attempt", "position", name="uq_assistant_tool_execution"
        ),
    )
    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("processing_jobs.id", ondelete="RESTRICT"), index=True
    )
    attempt: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer)
    tool_name: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))
    duration_ms: Mapped[int] = mapped_column(Integer)
