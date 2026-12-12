import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampUUIDMixin
from app.models.user import User


class RunState(StrEnum):
    RECEIVED = "received"
    CLASSIFIED = "classified"
    GATHERING = "gathering"
    PROPOSED = "proposed"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    NEEDS_MANUAL_REVIEW = "needs_manual_review"


class Run(TimestampUUIDMixin, Base):
    """Workflow run tracking triage, evidence gathering, approval, and execution."""

    __tablename__ = "runs"
    __table_args__ = (
        UniqueConstraint(
            "requester_id",
            "idempotency_key",
            name="uq_runs_requester_idempotency_key",
        ),
        CheckConstraint(
            "state IN ('received', 'classified', 'gathering', 'proposed', "
            "'awaiting_approval', 'approved', 'rejected', 'executing', "
            "'completed', 'failed', 'needs_manual_review')",
            name="ck_runs_state",
        ),
        Index("ix_runs_requester_id_created_at", "requester_id", "created_at"),
        Index("ix_runs_state_created_at", "state", "created_at"),
    )

    requester_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    input_text: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=RunState.RECEIVED.value,
        server_default=RunState.RECEIVED.value,
    )
    classification: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    gathered_context: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    proposed_action: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    final_action: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    requester: Mapped[User] = relationship("User", foreign_keys=[requester_id])
