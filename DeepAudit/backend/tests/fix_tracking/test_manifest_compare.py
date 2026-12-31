"""Morceaux 1 et 2 : les empreintes et le tri, sans IA."""

import pytest

from app.models import CodeManifest, Project
from app.services.audit_engine.intelligence import CodeIndex
from app.services.fix_tracking.compare import compare, focus_files
from app.services.fix_tracking.manifest import build_manifest, load_manifest, save_manifest

from .piege import V1, V2, write


@pytest.fixture
def versions(tmp_path):
    return write(tmp_path / "v1", V1), write(tmp_path / "v2", V2)


def test_the_trap_project_is_sorted_exactly(versions):
    changes = compare(*(build_manifest(root) for root in versions))
    assert changes["added"] == ["routes/support.py", "routes/virement.py", "securite.py"]
    assert changes["deleted"] == ["routes/outils.py"]
    assert changes["moved"] == [["routes/images.py", "services/images.py"]]
    assert changes["modified"] == ["app.py", "config.py", "depot.py", "requirements.txt", "routes/export.py", "static/avis.js"]
    assert changes["cosmetic"] == 1  # outils_texte.py
    assert [r["label"] for r in changes["routes_added"]] == ["/support/titulaire", "/virement"]
    assert [r["label"] for r in changes["routes_removed"]] == ["/ping"]
    assert changes["functions"]["depot.py"] == {"added": [], "changed": ["chercher"], "removed": []}
    assert {(d["name"], d["before"], d["after"]) for d in changes["dependencies"]} == {
        ("flask", "==2.0.1", "==3.0.3"), ("redis", None, "==5.0.0")}
    assert not changes["same_code"] and not changes["other_project"]
    assert focus_files(changes)[:2] == ["routes/support.py", "routes/virement.py"]


def test_nothing_changed(versions):
    changes = compare(build_manifest(versions[0]), build_manifest(versions[0]))
    assert changes["same_code"] and not focus_files(changes)


def test_fixes_only_and_features_only(tmp_path):
    fixes = write(tmp_path / "f", {**V1, "depot.py": V2["depot.py"]})
    features = write(tmp_path / "n", {**V1, "routes/virement.py": V2["routes/virement.py"]})
    base = build_manifest(write(tmp_path / "v1", V1))
    only_fixes, only_new = compare(base, build_manifest(fixes)), compare(base, build_manifest(features))
    assert (only_fixes["added"], only_fixes["modified"], only_fixes["routes_added"]) == ([], ["depot.py"], [])
    assert (only_new["added"], only_new["modified"]) == (["routes/virement.py"], [])


def test_indentation_is_a_real_change_but_blank_lines_are_not(tmp_path):
    base = build_manifest(write(tmp_path / "a", {"x.py": "if a:\n    b()\n    c()\n"}))
    moved_out = build_manifest(write(tmp_path / "b", {"x.py": "if a:\n    b()\nc()\n"}))
    spaced = build_manifest(write(tmp_path / "c", {"x.py": "if a:\n    b()   \n\n    c()\n"}))
    assert compare(base, moved_out)["modified"] == ["x.py"]
    assert compare(base, spaced)["modified"] == [] and compare(base, spaced)["cosmetic"] == 1


def test_removing_a_guard_is_seen(tmp_path):
    guarded = "@app.route('/x')\n@login_required\ndef x():\n    return 1\n"
    base = build_manifest(write(tmp_path / "a", {"x.py": guarded}))
    now = build_manifest(write(tmp_path / "b", {"x.py": guarded.replace("@login_required\n", "")}))
    assert compare(base, now)["functions"]["x.py"]["changed"] == ["x"]


def test_wrong_project_and_rewrite_are_flagged(tmp_path):
    base = build_manifest(write(tmp_path / "a", {f"a{i}.py": f"a = {i}\n" for i in range(12)}))
    other = build_manifest(write(tmp_path / "b", {f"b{i}.py": f"b = {i}\n" for i in range(12)}))
    rewritten = build_manifest(write(tmp_path / "c", {f"a{i}.py": f"c = {i}\n" for i in range(12)}))
    assert compare(base, other)["other_project"] and not compare(base, rewritten)["other_project"]
    assert compare(base, rewritten)["mostly_new"]


def test_a_route_moved_to_another_file_is_not_new(tmp_path):
    route = "@app.get('/x')\ndef x():\n    return 1\n"
    base = build_manifest(write(tmp_path / "a", {"a.py": route, "b.py": "z = 1\n"}))
    now = build_manifest(write(tmp_path / "b", {"a.py": "z = 2\n", "b.py": "z = 1\n" + route}))
    changes = compare(base, now)
    assert changes["routes_added"] == [] and changes["routes_removed"] == []


def test_odd_files_never_break_the_comparison(tmp_path):
    root = write(tmp_path / "a", {"package.json": "{ cassé", "pyproject.toml": "= =", "x.py": "def (:\n", "vide.py": "", "é à.py": "a = 1\n"})
    (root / "binaire.bin").write_bytes(bytes(range(256)) * 10)
    (root / "gros.sql").write_bytes(b"x" * (1024 * 1024 + 5))
    (root / "lien").symlink_to("/etc/passwd")
    manifest = build_manifest(root)
    assert {"binaire.bin", "gros.sql", "vide.py", "é à.py"} <= manifest["files"].keys()
    assert "lien" not in manifest["files"]
    assert compare(manifest, build_manifest(root))["same_code"]


def test_dependencies_folder_is_ignored(tmp_path):
    base = build_manifest(write(tmp_path / "a", {"a.js": "1\n"}))
    now = build_manifest(write(tmp_path / "b", {"a.js": "1\n", "node_modules/x/index.js": "2\n", ".git/config": "x"}))
    assert compare(base, now)["same_code"]


def test_index_and_previous_version_give_the_same_result(versions):
    direct = [build_manifest(root) for root in versions]
    with CodeIndex(versions[1]) as index:
        index.build()
        from_index = build_manifest(versions[1], index=index)
    assert from_index["symbols"] == direct[1]["symbols"] and from_index["routes"] == direct[1]["routes"]
    assert build_manifest(versions[1], previous=direct[0]) == direct[1]


def test_unknown_base_keeps_only_what_is_sure(versions):
    assert compare(None, build_manifest(versions[1])) == {"known": False, "files_total": len(V2)}
    quick = build_manifest(versions[0], outline=False)
    changes = compare(quick, build_manifest(versions[1]))
    assert not changes["outline"] and [r["label"] for r in changes["routes_added"]] == ["/support/titulaire", "/virement"]


async def test_manifest_round_trip_and_project_deletion(rbac_sessions, versions):
    manifest = build_manifest(versions[0])
    async with rbac_sessions() as db:
        db.add(Project(id="p", name="Boutique", owner_id="owner", source_type="zip"))
        await db.flush()
        await save_manifest(db, "audit", "p", manifest, "f" * 64)
        await db.commit()
        assert await load_manifest(db, "audit") == manifest and await load_manifest(db, "autre") is None
        await db.delete(await db.get(Project, "p"))
        await db.commit()
        db.expunge_all()
        assert await db.get(CodeManifest, "audit") is None
