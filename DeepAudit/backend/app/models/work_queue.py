"""La charge de l'installation : ses limites, et la file où chaque audit attend son tour."""

import uuid

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.sql import func

from app.db.base import Base


class LoadSettings(Base):
    """Limites choisies par un administrateur et état du modèle d'IA. Une seule ligne, id = 1."""

    __tablename__ = "load_settings"

    id = Column(Integer, primary_key=True, autoincrement=False)
    parallel_audits = Column(Integer, nullable=False)
    audits_per_person = Column(Integer, nullable=True)  # NULL : pas de limite
    agents_per_audit = Column(Integer, nullable=False)
    # Analyse fichier par fichier
    scan_requests = Column(Integer, nullable=False)
    scan_gap_ms = Column(Integer, nullable=False)

    model_checked_at = Column(DateTime(timezone=True), nullable=True)
    model_down_since = Column(DateTime(timezone=True), nullable=True)  # NULL : le modèle répond
    model_problem = Column(Text, nullable=True)


class QueueTicket(Base):
    """Un travail qui attend son tour ou qui tourne. La ligne disparaît quand il est fini."""

    __tablename__ = "queue_tickets"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    kind = Column(String(20), nullable=False)  # voir app/services/work_queue/kinds.py
    work_id = Column(String(36), nullable=False, index=True)  # audit, suivi, analyse ou lancement prévu, selon le genre
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    options = Column(JSON, nullable=False, default=dict)
    rank = Column(Integer, nullable=False, default=0, server_default="0")  # plus grand : passe devant
    retries = Column(Integer, nullable=False, default=0, server_default="0")
    queued_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    started_at = Column(DateTime(timezone=True), nullable=True)  # NULL : en attente
    owner = Column(JSON, nullable=True)
