"""Le modèle d'IA commun : qui le règle, ce qui est gardé, ce qui est refusé."""

import json

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import select

from app.api.v1.endpoints import ai_model
from app.core import encryption, security
from app.core.config import settings
from app.models import AdminEvent, SharedModel, User, UserConfig
from app.services import shared_model
from app.services.llm.connection_test import ConnectionTest
from tests.test_project_rbac import team  # noqa: F401

ADDRESS = "https://ia.example/v1"
MODEL = {"llmProvider": "openai_compatible", "llmModel": "modele-commun", "llmBaseUrl": ADDRESS}
KEY = "cle-tres-secrete"


def auth(user_id):
    return {"Authorization": f"Bearer {security.create_access_token(user_id)}"}


@pytest.fixture
def tried(monkeypatch):
    """Remplace le vrai essai du modèle. Mettre `tried.works = False` pour simuler une panne."""

    class Tried(list):
        works = True

    calls = Tried()

    async def try_model(config):
        calls.append(config)
        return ConnectionTest(calls.works, "Connexion réussie" if calls.works else "Clé refusée", config["llmModel"])

    monkeypatch.setattr(ai_model, "try_model", try_model)
    return calls


@pytest.fixture(autouse=True)
def no_server_model(monkeypatch):
    for name in type(settings).model_fields:
        if name.endswith("_API_KEY"):
            monkeypatch.setattr(settings, name, None)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(settings, "LLM_MODEL", None)
    monkeypatch.setattr(settings, "LLM_BASE_URL", None)
    monkeypatch.setattr(settings, "ALLOW_CUSTOM_MODEL_ENDPOINTS", True)
    monkeypatch.setattr(settings, "MODEL_ALLOWED_ENDPOINTS", "")


async def save_personal(sessions, user_id, **config):
    async with sessions() as db:
        saved = encryption.encrypt_config(config, encryption.SENSITIVE_LLM_FIELDS)
        db.add(UserConfig(user_id=user_id, llm_config=json.dumps(saved), other_config='{"outputLanguage": "fr"}'))
        await db.commit()


async def test_a_member_can_neither_read_nor_change_it(rbac_client, tried):
    member = {"headers": auth("member")}
    answers = [
        await rbac_client.get("/model", **member),
        await rbac_client.get("/model/providers", **member),
        await rbac_client.put("/model", json=MODEL, **member),
        await rbac_client.post("/model/test", json=MODEL, **member),
        await rbac_client.post("/model/adopt", json={"user_id": "system_admin"}, **member),
        await rbac_client.delete("/model", **member),
        await rbac_client.delete("/model/personal-keys", **member),
        await rbac_client.put("/config/me", json={"llmConfig": {"llmModel": "le mien"}}, **member),
    ]
    assert {answer.status_code for answer in answers} == {403} and not tried
    status = (await rbac_client.get("/model/status", **member)).json()
    assert status == {"ready": False, "reason": shared_model.NOT_CONFIGURED}


async def test_the_key_is_tested_encrypted_and_never_shown(rbac_client, rbac_sessions, tried):
    saved = await rbac_client.put("/model", json={**MODEL, "llmApiKey": KEY})
    assert saved.status_code == 200, saved.text
    shown = saved.json()
    assert (shown["source"], shown["ready"], shown["has_key"]) == ("screen", True, True)
    assert KEY not in saved.text and KEY not in (await rbac_client.get("/model")).text
    async with rbac_sessions() as db:
        assert KEY not in (await db.get(SharedModel, 1)).config
        bundle = await shared_model.user_bundle(db, "member")
        assert bundle["llmConfig"]["llmApiKey"] == KEY
        events = (await db.scalars(select(AdminEvent).where(AdminEvent.action == "model.update"))).all()
        assert [event.detail for event in events] == ["openai_compatible : modele-commun"]
    assert (await rbac_client.get("/model/status", headers=auth("member"))).json()["ready"]


async def test_a_model_that_does_not_answer_is_not_saved(rbac_client, rbac_sessions, tried):
    await rbac_client.put("/model", json={**MODEL, "llmApiKey": KEY})
    tried.works = False
    refused = await rbac_client.put("/model", json={**MODEL, "llmModel": "autre"})
    assert refused.status_code == 400 and "Clé refusée" in refused.json()["detail"]
    assert (await rbac_client.get("/model")).json()["settings"]["llmModel"] == "modele-commun"


async def test_the_saved_key_never_leaves_for_another_address(rbac_client, tried):
    await rbac_client.put("/model", json={**MODEL, "llmApiKey": KEY})
    assert (await rbac_client.put("/model", json={**MODEL, "llmModel": "plus-grand", "llmBaseUrl": ADDRESS + "/"})).status_code == 200
    assert tried[-1]["llmApiKey"] == KEY
    tried.clear()
    for change in ({"llmBaseUrl": "https://ailleurs.example/v1"}, {"llmProvider": "openai"}):
        for call, path in ((rbac_client.put, "/model"), (rbac_client.post, "/model/test")):
            refused = await call(path, json={**MODEL, **change})
            assert refused.status_code == 400 and "saisissez à nouveau la clé" in refused.json()["detail"]
    assert not tried


async def test_a_key_that_cannot_be_decrypted_asks_for_a_new_one(rbac_client, rbac_sessions, tried):
    await rbac_client.put("/model", json={**MODEL, "llmApiKey": KEY})
    async with rbac_sessions() as db:
        row = await db.get(SharedModel, 1)
        config = json.loads(row.config)
        config["llmApiKey"] = config["llmApiKey"][:-8] + "AAAAAAA="  # chiffrée avec une autre clé de serveur
        row.config = json.dumps(config)
        await db.commit()
    shown = (await rbac_client.get("/model")).json()
    assert (shown["key_unreadable"], shown["ready"], shown["has_key"]) == (True, False, False)
    assert (await rbac_client.get("/model/status")).json()["reason"] == shared_model.KEY_LOST
    assert (await rbac_client.put("/model", json={**MODEL, "llmApiKey": "nouvelle"})).json()["ready"]


async def test_no_model_means_no_audit(team, rbac_client):  # noqa: F811
    for path, body in (("/agent-tasks/", {"project_id": "repo"}), ("/scan/instant", {"code": "x = 1", "language": "python"})):
        refused = await rbac_client.post(path, json=body)
        assert refused.status_code == 409 and refused.json()["detail"] == shared_model.NOT_CONFIGURED, refused.text


async def test_an_administrator_chooses_between_the_old_models(rbac_client, rbac_sessions, tried):
    async with rbac_sessions() as db:
        db.add(User(id="admin2", email="a2@test", hashed_password="x", role="admin", is_active=True, full_name="Deuxième"))
        await db.commit()
    await save_personal(rbac_sessions, "system_admin", **MODEL, llmApiKey="cle-un")
    await save_personal(rbac_sessions, "admin2", llmProvider="openai", llmModel="gpt", openaiApiKey="cle-deux")
    await save_personal(rbac_sessions, "member", llmProvider="openai", llmModel="perso", llmApiKey="cle-membre")

    page = await rbac_client.get("/model")
    assert {row["user_id"]: row["model"] for row in page.json()["candidates"]} == {"system_admin": "modele-commun", "admin2": "gpt"}
    assert page.json()["personal_keys"] == 3 and "cle-" not in page.text
    assert (await rbac_client.post("/model/adopt", json={"user_id": "member"})).status_code == 404

    adopted = await rbac_client.post("/model/adopt", json={"user_id": "admin2"})
    assert adopted.status_code == 200, adopted.text
    assert tried[-1]["llmApiKey"] == "cle-deux" and adopted.json()["candidates"] == []

    erased = (await rbac_client.delete("/model/personal-keys")).json()
    assert erased["personal_keys"] == 0 and erased["ready"]
    async with rbac_sessions() as db:
        rows = (await db.scalars(select(UserConfig))).all()
        assert {row.llm_config for row in rows} == {"{}"} and all("fr" in row.other_config for row in rows)


async def test_back_to_the_server_model(rbac_client, monkeypatch, tried):
    monkeypatch.setattr(settings, "LLM_API_KEY", "cle-du-serveur")
    await rbac_client.put("/model", json={**MODEL, "llmApiKey": KEY})
    shown = (await rbac_client.delete("/model")).json()
    assert (shown["source"], shown["ready"], shown["settings"]["llmProvider"]) == ("server", True, "openai")


async def test_claude_code_stays_personal_to_administrators(rbac_client, rbac_sessions, monkeypatch, tried):
    monkeypatch.setattr(settings, "CLAUDE_CODE_ENABLED", True)
    assert (await rbac_client.put("/model", json={"llmProvider": "claude_code"})).status_code == 200
    assert (await rbac_client.get("/model/status")).json()["ready"]
    assert (await rbac_client.get("/model/status", headers=auth("member"))).json()["reason"] == shared_model.ADMIN_ONLY


@pytest.mark.parametrize(
    ("second", "expected"), [({"llmModel": "m1"}, "m1"), ({"llmModel": "m2"}, None)], ids=["same", "different"]
)
def test_the_migration_takes_over_an_undisputed_model(second, expected):
    import importlib.util
    from pathlib import Path

    path = Path(__file__).parents[1] / "alembic/versions/020_add_shared_model.py"
    spec = importlib.util.spec_from_file_location("shared_model_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        for table in migration.AUDITS:
            connection.exec_driver_sql(f"CREATE TABLE {table} (id VARCHAR PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE users (id, full_name, email, role, is_active, is_superuser)")
        connection.exec_driver_sql("CREATE TABLE user_configs (user_id, llm_config, created_at, updated_at)")
        people = [("a", "admin", 1, {"llmModel": "m1"}), ("b", "admin", 1, second), ("c", "member", 1, {"llmModel": "perso"}),
                  ("d", "admin", 0, {"llmModel": "parti"})]
        for user, role, active, config in people:
            connection.exec_driver_sql("INSERT INTO users VALUES (?, ?, ?, ?, ?, 0)", (user, user, f"{user}@test", role, active))
            saved = json.dumps({"llmProvider": "openai", "llmApiKey": "gAAAAAchiffree", **config})
            connection.exec_driver_sql("INSERT INTO user_configs VALUES (?, ?, '2026-01-01', NULL)", (user, saved))
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            row = connection.exec_driver_sql("SELECT config FROM shared_model").first()
            if expected is None:
                assert row is None
            else:
                assert json.loads(row[0]) == {"llmProvider": "openai", "llmApiKey": "gAAAAAchiffree", "llmModel": expected}
            migration.downgrade()
        assert not sa.inspect(connection).has_table("shared_model")


@pytest.mark.parametrize(("method", "path"), [
    ("GET", "/database/export"), ("POST", "/database/import"), ("DELETE", "/database/clear"), ("GET", "/database/stats"), ("GET", "/database/health"),
])
async def test_personal_backup_and_erasing_are_for_administrators(rbac_client, method, path):
    files = {"files": {"file": ("b.json", b"{}", "application/json")}} if method == "POST" else {}
    assert (await rbac_client.request(method, path, headers=auth("member"), **files)).status_code == 403
    assert (await rbac_client.request(method, path, **files)).status_code not in (401, 403)
