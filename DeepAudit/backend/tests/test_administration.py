"""Nom et logo de l'installation, journal d'administration, dernière connexion."""

import base64
import io
import shutil
import subprocess

import pytest
from PIL import Image
from sqlalchemy import select

from app.core import security
from app.models import AdminEvent, User
from app.services import attack_report, branding, code_review_report
from app.services.fix_tracking import report as fix_report
from app.services.report_generator import ReportGenerator
from app.services.report_locale import ReportLocale
from tests.test_attack_report import _context as attack_context
from tests.test_code_review_report import _context as audit_context


def auth(user_id):
    return {"Authorization": f"Bearer {security.create_access_token(user_id)}"}


def picture(kind="PNG", size=(1200, 300)):
    output = io.BytesIO()
    Image.new("RGB", size, "#c8401f").save(output, kind)
    return output.getvalue()


async def upload(client, content, name="logo.png", **kwargs):
    return await client.put("/branding/logo", files={"file": (name, content)}, **kwargs)


async def test_branding_is_public_to_read_and_admin_only_to_change(rbac_client):
    anonymous = {"Authorization": ""}
    default = await rbac_client.get("/branding", headers=anonymous)
    assert default.json() == {
        "name": "DeepAudit", "show_name": True, "logo": None, "icon": None, "tab_name": None, "menu_align": "left", "login_align": "left",
        "report_align": "right", "logo_size": "medium", "logo_white_background": True,
    }

    for user in ("owner",):
        body = {"name": "X", "show_name": True}
        assert (await rbac_client.put("/branding", json=body, headers=auth(user))).status_code == 403
        assert (await upload(rbac_client, picture(), headers=auth(user))).status_code == 403
        assert (await rbac_client.delete("/branding/logo", headers=auth(user))).status_code == 403
        files = {"file": ("icon.png", picture())}
        assert (await rbac_client.put("/branding/icon", files=files, headers=auth(user))).status_code == 403
        assert (await rbac_client.delete("/branding/icon", headers=auth(user))).status_code == 403

    saved = await rbac_client.put("/branding", json={"name": "  Audit   Interne ", "show_name": False})
    assert saved.status_code == 200, saved.text
    assert (await upload(rbac_client, picture("JPEG"), "logo.jpg")).status_code == 200
    current = (await rbac_client.get("/branding", headers=anonymous)).json()
    assert (current["name"], current["show_name"]) == ("Audit Interne", False)
    logo = Image.open(io.BytesIO(base64.b64decode(current["logo"].split(",")[1])))
    assert (logo.format, logo.size) == ("PNG", (960, 240))

    assert (await rbac_client.delete("/branding/logo")).json()["logo"] is None


async def test_tab_icon_and_layout_are_independent_from_the_logo(rbac_client):
    await upload(rbac_client, picture())
    for kind in ("PNG", "ICO"):
        saved = await rbac_client.put("/branding/icon", files={"file": ("icon", picture(kind, (200, 100)))})
        assert saved.status_code == 200, saved.text
    saved = saved.json()
    icon = Image.open(io.BytesIO(base64.b64decode(saved["icon"].split(",")[1])))
    # Carrée, l'image au milieu et du vide autour.
    assert icon.width == icon.height and icon.getpixel((0, 0))[3] == 0 and icon.getpixel((icon.width // 2, icon.height // 2))[3] == 255
    assert saved["logo"] and saved["icon"] != saved["logo"]
    layout = {"name": "Audit", "tab_name": " Audit  Interne ", "menu_align": "center", "login_align": "right", "report_align": "left",
              "logo_size": "large", "logo_white_background": False}
    done = (await rbac_client.put("/branding", json=layout)).json()
    assert {key: done[key] for key in layout} == {**layout, "tab_name": "Audit Interne"}
    # Un réglage absent ne change pas ; un nom d'onglet vide revient au nom de l'application.
    done = (await rbac_client.put("/branding", json={"name": "Audit", "tab_name": ""})).json()
    assert (done["tab_name"], done["menu_align"], done["logo_white_background"]) == (None, "center", False)
    done = (await rbac_client.delete("/branding/logo")).json()
    assert done["icon"] and done["logo"] is None
    assert (await rbac_client.delete("/branding/icon")).json()["icon"] is None
    assert (await rbac_client.put("/branding", json={"name": "Audit", "menu_align": "top"})).status_code == 422


@pytest.mark.parametrize("name", ["", "   ", "a" * 41, "<b>x</b>", "a\u202eb"])
async def test_invalid_names_are_rejected(rbac_client, name):
    assert (await rbac_client.put("/branding", json={"name": name})).status_code == 422


@pytest.mark.parametrize(
    "content, status",
    [
        (b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', 400),
        (b"not an image", 400),
        (picture()[:200], 400),
        (b"0" * (branding.MAX_UPLOAD_BYTES + 1), 413),
    ],
)
async def test_unsafe_logos_are_rejected(rbac_client, content, status):
    assert (await upload(rbac_client, content)).status_code == status
    assert (await rbac_client.put("/branding/icon", files={"file": ("icon.svg", content)})).status_code == status


async def test_admin_actions_are_logged_without_secrets(rbac_client, rbac_sessions):
    created = await rbac_client.post(
        "/users/", json={"email": "new@example.org", "password": "S3cret-value", "full_name": "New"}
    )
    user_id = created.json()["id"]
    await rbac_client.put(f"/users/{user_id}", json={"password": "An0ther-value"})
    await rbac_client.put(f"/users/{user_id}", json={"full_name": "Renamed", "email": "new@example.org"})
    await rbac_client.put(f"/users/{user_id}", json={"full_name": "Renamed"})
    await rbac_client.post(f"/users/{user_id}/toggle-status")
    await rbac_client.put(f"/users/{user_id}", json={"is_active": True})
    await rbac_client.delete(f"/users/{user_id}")

    page = (await rbac_client.get("/admin/events")).json()
    actions = [(item["action"], item["target"], item["detail"]) for item in page["items"]]
    assert page["total"] == 6
    assert sorted(actions, key=str) == sorted(
        [
            ("user.create", "new@example.org", "member"),
            ("user.password", "new@example.org", "password"),
            ("user.update", "new@example.org", "full_name"),
            ("user.disable", "new@example.org", None),
            ("user.enable", "new@example.org", "is_active"),
            ("user.delete", "new@example.org", None),
        ],
        key=str,
    )
    assert "value" not in str(actions)
    assert (await rbac_client.get("/admin/events", headers=auth("owner"))).status_code == 403


async def test_a_refused_action_leaves_no_trace(rbac_client, rbac_sessions):
    assert (await rbac_client.delete("/users/system_admin")).status_code == 400
    async with rbac_sessions() as db:
        assert (await db.scalars(select(AdminEvent))).all() == []


async def test_login_records_the_date_without_touching_the_profile(rbac_client, rbac_sessions):
    async with rbac_sessions() as db:
        user = await db.get(User, "owner")
        user.hashed_password = security.get_password_hash("secret-1")
        await db.commit()
        await db.refresh(user)
        email, updated = user.email, user.updated_at
    login = await rbac_client.post("/auth/login", data={"username": email, "password": "secret-1"})
    assert login.status_code == 200, login.text
    async with rbac_sessions() as db:
        user = await db.get(User, "owner")
        assert user.last_login_at is not None
        assert user.updated_at == updated

    activity = await rbac_client.get("/admin/users/owner/activity")
    assert activity.status_code == 200, activity.text
    assert {"projects", "audits", "usage"} == set(activity.json())
    assert (await rbac_client.get("/admin/users/owner/activity", headers=auth("owner"))).status_code == 403


def test_the_pdf_report_carries_the_configured_name_and_logo():
    pypdf = pytest.importorskip("pypdf")
    brand = branding.Brand("R&D Audit", True, branding.encode_logo(picture()))
    pdf = ReportGenerator.generate_instant_report({"issues": []}, "python", 1.0, brand=brand)
    page = pypdf.PdfReader(io.BytesIO(pdf)).pages[0]
    assert "R&D Audit" in page.extract_text()
    assert [image.image.size for image in page.images] == [(960, 240)]


def _logo_box(pdf, tmp_path):
    """Où la couleur du logo apparaît sur la première page, en part de la largeur."""
    if not shutil.which("pdftoppm"):
        pytest.skip("pdftoppm absent")
    (tmp_path / "r.pdf").write_bytes(pdf)
    subprocess.run(["pdftoppm", "-r", "50", "-f", "1", "-l", "1", "-png", "-singlefile", tmp_path / "r.pdf", tmp_path / "r"], check=True)
    page = Image.open(tmp_path / "r.png").convert("RGB")
    xs = [x for x in range(page.width) for y in range(page.height // 5) if all(abs(a - b) < 12 for a, b in zip(page.getpixel((x, y)), (1, 2, 254), strict=True))]
    return min(xs) / page.width, max(xs) / page.width


@pytest.mark.parametrize("kind", ["audit", "attack", "follow_up"])
def test_every_report_places_the_logo_where_the_admin_wants(kind, tmp_path):
    output = io.BytesIO()
    Image.new("RGB", (1200, 300), (1, 2, 254)).save(output, "PNG")
    logo = branding.encode_logo(output.getvalue())

    def box(align, size="medium"):
        brand = branding.Brand(logo_png=logo, report_align=align, logo_size=size)
        if kind == "audit":
            pdf = code_review_report.render(audit_context([]) | brand.report_logo, brand.logo_png)
        elif kind == "attack":
            pdf = attack_report.render(attack_context([]) | brand.report_logo, brand.logo_png)
        else:
            pdf = fix_report.render({"t": ReportLocale("fr"), "total": {}, "title": "Suivi", "project": "Boutique"} | brand.report_logo, brand.logo_png)
        return _logo_box(pdf, tmp_path)

    left, center, right = box("left"), box("center"), box("right")
    assert left[1] < 0.5 < right[0]
    assert abs(sum(center) / 2 - 0.5) < 0.02
    small, large = box("right", "small"), box("right", "large")
    assert small[1] - small[0] < right[1] - right[0] < large[1] - large[0]
