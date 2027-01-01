"""Suivi des corrections : comparer deux versions d'un projet et vérifier chaque ancienne faille."""

import uuid

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.base import Base


class FixReviewStatus:
    PREPARING = "preparing"
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    ACTIVE = (PREPARING, READY, RUNNING)


class FixVerdict:
    FIXED = "fixed"
    STILL_PRESENT = "still_present"
    NEEDS_REVIEW = "needs_review"

    ALL = (FIXED, STILL_PRESENT, NEEDS_REVIEW)


class CodeManifest(Base):
    """Empreintes d'une version du code. `owner_id` est un audit par agents ou un suivi."""

    __tablename__ = "code_manifests"

    owner_id = Column(String(36), primary_key=True)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    source_fingerprint = Column(String(64), nullable=True)
    data = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class FixReview(Base):
    __tablename__ = "fix_reviews"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    # La version de départ : un audit, ou le suivi précédent (v2 → v3).
    base_task_id = Column(String(36), ForeignKey("agent_tasks.id", ondelete="SET NULL"), nullable=True)
    base_review_id = Column(String(36), ForeignKey("fix_reviews.id", ondelete="SET NULL"), nullable=True)
    created_by = Column(String(36), ForeignKey("users.id"), nullable=False)

    number = Column(Integer, nullable=False, default=2)
    branch_name = Column(String(255), nullable=True)
    source_label = Column(String(500), nullable=True)
    source_fingerprint = Column(String(64), nullable=True)

    status = Column(String(20), nullable=False, default=FixReviewStatus.PREPARING, index=True)
    mode = Column(String(10), nullable=False, default="both")  # both, fixes, new
    model_name = Column(String(255), nullable=True)  # modèle(s) d'IA utilisé(s)
    sandbox_scope = Column(String(10), nullable=False, default="high")  # high, all, none
    token_budget = Column(Integer, nullable=True)
    tokens_used = Column(Integer, nullable=False, default=0)
    error_message = Column(Text, nullable=True)
    warnings = Column(JSON, nullable=True)
    changes = Column(JSON, nullable=True)
    known_findings = Column(JSON, nullable=True)  # {faille de l'audit des nouveautés: ancienne faille}
    audit_task_id = Column(String(36), ForeignKey("agent_tasks.id", ondelete="SET NULL"), nullable=True)
    owner = Column(JSON, nullable=True)
    run_id = Column(String(36), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    items = relationship(
        "FixReviewItem", back_populates="review", cascade="all, delete-orphan",
        order_by="FixReviewItem.position",
    )


class FixReviewItem(Base):
    """Une ancienne faille et ce qu'elle est devenue."""

    __tablename__ = "fix_review_items"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    review_id = Column(String(36), ForeignKey("fix_reviews.id", ondelete="CASCADE"), nullable=False, index=True)
    finding_id = Column(String(36), ForeignKey("agent_findings.id", ondelete="SET NULL"), nullable=True)
    position = Column(Integer, nullable=False, default=0)
    # Copie de la faille au moment du suivi : le résultat reste lisible si l'audit est supprimé.
    snapshot = Column(JSON, nullable=False)
    previous_verdict = Column(String(20), nullable=True)

    status = Column(String(20), nullable=False, default="pending")  # pending, running, done, failed, skipped
    error_message = Column(Text, nullable=True)
    verdict = Column(String(20), nullable=True)
    method = Column(String(10), nullable=True)  # test, reading
    reasoning = Column(Text, nullable=True)
    evidence = Column(JSON, nullable=True)
    remaining = Column(JSON, nullable=True)
    notes = Column(JSON, nullable=True)
    test_output = Column(Text, nullable=True)
    regression = Column(Boolean, nullable=False, default=False)
    tokens_used = Column(Integer, nullable=False, default=0)

    manual_verdict = Column(String(20), nullable=True)
    manual_comment = Column(Text, nullable=True)
    manual_by = Column(String(255), nullable=True)
    manual_at = Column(DateTime(timezone=True), nullable=True)

    review = relationship("FixReview", back_populates="items")

    @property
    def final_verdict(self) -> str | None:
        return self.manual_verdict or self.verdict
