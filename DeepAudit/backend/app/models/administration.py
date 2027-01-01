import uuid

from sqlalchemy import Boolean, Column, DateTime, Index, Integer, String, Text, true
from sqlalchemy.sql import func

from app.db.base import Base


class Branding(Base):
    """Nom et logo de l'installation. Une seule ligne, id = 1."""

    __tablename__ = "branding"

    id = Column(Integer, primary_key=True, autoincrement=False)
    name = Column(String(40), nullable=False)
    show_name = Column(Boolean, nullable=False, default=True)
    logo_png = Column(Text, nullable=True)  # PNG réencodé, en base64
    icon_png = Column(Text, nullable=True)  # onglet du navigateur, carré
    tab_name = Column(String(40), nullable=True)
    # left, center, right
    menu_align = Column(String(6), nullable=False, default="left", server_default="left")
    login_align = Column(String(6), nullable=False, default="left", server_default="left")
    report_align = Column(String(6), nullable=False, default="right", server_default="right")
    logo_size = Column(String(6), nullable=False, default="medium", server_default="medium")  # small, medium, large
    logo_white_background = Column(Boolean, nullable=False, default=True, server_default=true())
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


class SharedModel(Base):
    """Le modèle d'IA de toute l'installation. Une seule ligne, id = 1. Sans ligne, celui du fichier .env sert."""

    __tablename__ = "shared_model"

    id = Column(Integer, primary_key=True, autoincrement=False)
    config = Column(Text, nullable=False)  # JSON, clés chiffrées
    updated_by = Column(String, nullable=True)  # nom copié, comme dans le journal
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
