import uuid

from sqlalchemy import Boolean, Column, DateTime, Index, Integer, String, Text
from sqlalchemy.sql import func

from app.db.base import Base


class Branding(Base):
    """Nom et logo de l'installation. Une seule ligne, id = 1."""

    __tablename__ = "branding"

    id = Column(Integer, primary_key=True, autoincrement=False)
    name = Column(String(40), nullable=False)
    show_name = Column(Boolean, nullable=False, default=True)
    logo_png = Column(Text, nullable=True)  # PNG réencodé, en base64
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AdminEvent(Base):
    """Journal d'administration. Les noms sont copiés : la ligne survit à la suppression du compte."""

    __tablename__ = "admin_events"
    __table_args__ = (Index("ix_admin_events_created", "created_at"),)

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    actor_id = Column(String, nullable=False)
    actor = Column(String, nullable=False)
    action = Column(String(40), nullable=False)
    target = Column(String, nullable=True)
    detail = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
