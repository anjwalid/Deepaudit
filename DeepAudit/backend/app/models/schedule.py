"""Planning : ce qui doit être lancé, et ce que chaque lancement prévu est devenu."""

import uuid

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.sql import func

from app.db.base import Base


class RunStatus:
    WAITING = "waiting"  # son heure est passée, il attend son tour
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    SKIPPED = "skipped"  # rien n'a changé
    MISSED = "missed"  # serveur éteint à l'heure prévue


class AuditSchedule(Base):
    __tablename__ = "audit_schedules"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by = Column(String(36), ForeignKey("users.id"), nullable=False)
    name = Column(String(255), nullable=True)
    kind = Column(String(20), nullable=False, default="audit")  # audit, follow_up
    options = Column(JSON, nullable=False, default=dict)

    # L'heure est gardée telle que la personne l'a choisie : 22h reste 22h quand l'heure change.
    start_date = Column(String(10), nullable=False)  # AAAA-MM-JJ
    time = Column(String(5), nullable=False)  # HH:MM
    timezone = Column(String(64), nullable=False, default="UTC")
    repeat = Column(String(10), nullable=False, default="none")  # none, daily, weekly, monthly
    weekdays = Column(JSON, nullable=True)  # 0 = lundi
    end_date = Column(String(10), nullable=True)  # dernier jour, quand la suite a été déplacée
    excluded = Column(JSON, nullable=True)  # jours retirés ou déplacés

    enabled = Column(Boolean, nullable=False, default=True)
    stop_reason = Column(Text, nullable=True)
    next_run_at = Column(DateTime(timezone=True), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class ScheduledRun(Base):
    __tablename__ = "scheduled_runs"
    # Deux serveurs ne peuvent pas lancer deux fois la même heure.
    __table_args__ = (UniqueConstraint("schedule_id", "planned_at", name="uq_scheduled_run"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    schedule_id = Column(String(36), ForeignKey("audit_schedules.id", ondelete="SET NULL"), nullable=True)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by = Column(String(36), ForeignKey("users.id"), nullable=False)
    kind = Column(String(20), nullable=False)
    options = Column(JSON, nullable=False, default=dict)
    repeated = Column(Boolean, nullable=False, default=False)
    planned_at = Column(DateTime(timezone=True), nullable=False, index=True)
    status = Column(String(20), nullable=False, default=RunStatus.WAITING, index=True)
    reason = Column(Text, nullable=True)
    task_id = Column(String(36), ForeignKey("agent_tasks.id", ondelete="SET NULL"), nullable=True)
    review_id = Column(String(36), ForeignKey("fix_reviews.id", ondelete="SET NULL"), nullable=True)
    owner = Column(JSON, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)
