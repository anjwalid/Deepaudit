"""Nom et logo affichés partout : interface, onglet du navigateur et rapports."""

import base64
import io
from dataclasses import dataclass

from fastapi import HTTPException
from PIL import Image, ImageFile, UnidentifiedImageError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.administration import Branding

DEFAULT_NAME = "DeepAudit"
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_PIXELS = 25_000_000
MAX_SIZE = (480, 240)


@dataclass(frozen=True)
class Brand:
    name: str = DEFAULT_NAME
    show_name: bool = True
    logo_png: str | None = None


async def get_brand(db: AsyncSession) -> Brand:
    row = await db.get(Branding, 1)
    return Brand(row.name, row.show_name, row.logo_png) if row else Brand()


def encode_logo(content: bytes) -> str:
    """Décode puis réencode en PNG : rien du fichier d'origine n'est conservé tel quel."""
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Le logo ne doit pas dépasser 2 Mo")
    # WeasyPrint accepte les images coupées pour tout le serveur dès le premier PDF. Pas ici.
    ImageFile.LOAD_TRUNCATED_IMAGES = False
    try:
        # Le SVG est exclu : il peut contenir du script.
        with Image.open(io.BytesIO(content), formats=("PNG", "JPEG", "WEBP")) as image:
            if image.width * image.height > MAX_PIXELS:
                raise HTTPException(status_code=400, detail="Les dimensions du logo sont trop grandes")
            clean = image.convert("RGBA")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError) as error:
        raise HTTPException(
            status_code=400, detail="Logo illisible. Utilisez une image PNG, JPEG ou WebP"
        ) from error
    clean.thumbnail(MAX_SIZE, Image.Resampling.LANCZOS)
    output = io.BytesIO()
    clean.save(output, "PNG")
    return base64.b64encode(output.getvalue()).decode("ascii")
