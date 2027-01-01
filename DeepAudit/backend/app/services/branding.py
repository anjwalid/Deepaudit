"""Nom et logo affichés partout : interface, onglet du navigateur et rapports."""

import base64
import io
from dataclasses import dataclass, fields

from fastapi import HTTPException
from PIL import Image, ImageFile, UnidentifiedImageError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.administration import Branding

DEFAULT_NAME = "DeepAudit"
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_PIXELS = 25_000_000
MAX_SIZE = (960, 480)
ICON_SIZE = 256
REPORT_SCALES = {"small": 0.75, "medium": 1.0, "large": 1.35}


@dataclass(frozen=True)
class Brand:
    name: str = DEFAULT_NAME
    show_name: bool = True
    logo_png: str | None = None
    icon_png: str | None = None
    tab_name: str | None = None
    menu_align: str = "left"
    login_align: str = "left"
    report_align: str = "right"
    logo_size: str = "medium"
    logo_white_background: bool = True

    @property
    def report_logo(self) -> dict:
        """Ce que les PDF ont besoin de savoir pour placer le logo."""
        return {"logo_align": self.report_align, "logo_scale": REPORT_SCALES.get(self.logo_size, 1.0)}


async def get_brand(db: AsyncSession) -> Brand:
    row = await db.get(Branding, 1)
    return Brand(**{field.name: getattr(row, field.name) for field in fields(Brand)}) if row else Brand()


def _decode(content: bytes, formats: tuple[str, ...]) -> Image.Image:
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Le logo ne doit pas dépasser 2 Mo")
    # WeasyPrint accepte les images coupées pour tout le serveur dès le premier PDF. Pas ici.
    ImageFile.LOAD_TRUNCATED_IMAGES = False
    try:
        # Le SVG n'arrive jamais ici : le navigateur de l'administrateur l'a déjà changé en PNG.
        with Image.open(io.BytesIO(content), formats=formats) as image:
            if image.width * image.height > MAX_PIXELS:
                raise HTTPException(status_code=400, detail="Les dimensions du logo sont trop grandes")
            return image.convert("RGBA")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError) as error:
        raise HTTPException(
            status_code=400, detail="Image illisible. Utilisez un fichier SVG, PNG, JPEG ou WebP"
        ) from error


def _png(image: Image.Image) -> str:
    output = io.BytesIO()
    image.save(output, "PNG", optimize=True)
    return base64.b64encode(output.getvalue()).decode("ascii")


def encode_logo(content: bytes) -> str:
    """Décode puis réencode en PNG : rien du fichier d'origine n'est conservé tel quel."""
    image = _decode(content, ("PNG", "JPEG", "WEBP"))
    image.thumbnail(MAX_SIZE, Image.Resampling.LANCZOS)
    return _png(image)


def encode_icon(content: bytes) -> str:
    """L'icône de l'onglet : carrée, avec du vide autour si l'image ne l'est pas."""
    image = _decode(content, ("PNG", "JPEG", "WEBP", "ICO"))
    image.thumbnail((ICON_SIZE, ICON_SIZE), Image.Resampling.LANCZOS)
    side = max(image.size)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    return _png(square)
