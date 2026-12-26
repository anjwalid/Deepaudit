"""Nom et logo de l'installation, journal d'administration, dernière connexion."""

import base64
import io

import pytest
from PIL import Image
from sqlalchemy import select

from app.core import security
from app.models import AdminEvent, User
from app.services import branding
from app.services.report_generator import ReportGenerator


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
    assert default.json() == {"name": "DeepAudit", "show_name": True, "logo": None}

    for user in ("owner",):
        body = {"name": "X", "show_name": True}
        assert (await rbac_client.put("/branding", json=body, headers=auth(user))).status_code == 403
        assert (await upload(rbac_client, picture(), headers=auth(user))).status_code == 403
        assert (await rbac_client.delete("/branding/logo", headers=auth(user))).status_code == 403

    saved = await rbac_client.put("/branding", json={"name": "  Audit   Interne ", "show_name": False})
    assert saved.status_code == 200, saved.text
    assert (await upload(rbac_client, picture("JPEG"), "logo.jpg")).status_code == 200
    current = (await rbac_client.get("/branding", headers=anonymous)).json()
    assert (current["name"], current["show_name"]) == ("Audit Interne", False)
    logo = Image.open(io.BytesIO(base64.b64decode(current["logo"].split(",")[1])))
    assert (logo.format, logo.size) == ("PNG", (480, 120))

    assert (await rbac_client.delete("/branding/logo")).json()["logo"] is None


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
    assert [image.image.size for image in page.images] == [(480, 120)]
