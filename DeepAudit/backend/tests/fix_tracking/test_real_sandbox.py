"""La vraie sandbox Docker de DeepAudit : l'attaque est rejouée dans un conteneur sans réseau.

Lancé seulement si Docker et l'image existent (FIX_TRACKING_DOCKER=1).
"""

import os

import pytest

from app.services.audit_engine.sandbox import PersistentSandbox

from .faux import good_agent, key_of, submission
from .piege import GOOD, V1, V2
from .test_review_flow import TITLES, checked, create

pytestmark = pytest.mark.skipif(not os.getenv("FIX_TRACKING_DOCKER"), reason="Docker non demandé")

ATTACK = """import sqlite3, depot
db = sqlite3.connect(':memory:')
db.execute('CREATE TABLE produits (id, nom, visible)')
db.executemany('INSERT INTO produits VALUES (?, ?, 1)', [(1, 'pomme'), (2, 'poire')])
assert len(depot.chercher(db, 'pomme')) == 1
print('lignes', len(depot.chercher(db, "' OR '1'='1")))
"""


def attacker(task, turn, messages):
    finding = task["findings"][0]
    if key_of(finding) != "sql":
        return good_agent(task, turn, messages)
    if turn == 0:
        return [("sandbox_exec", {"script_language": "python", "script_content": ATTACK}), ("code_search", {"query": "SELECT id, nom"})]
    seen = " ".join(m["content"] for m in messages if m["role"] == "tool")
    assert "depot.py" in seen
    if "lignes 0" in seen:
        return [submission(finding["finding_id"], {**GOOD["sql"], "attack_result": "blocked"})]
    assert "lignes 2" in seen, seen[:500]
    return [submission(finding["finding_id"], dict(
        verdict="still_present", reasoning="L'attaque renvoie tous les produits.", remaining=["GET /produits"], attack_result="succeeded",
        evidence=[("depot.py", 10, "    return db.execute(requete).fetchall()")]))]


async def test_attack_blocked_then_succeeding_in_the_real_sandbox(shop):
    shop.ai.use(attacker, sandbox=PersistentSandbox)
    review = await checked(shop)
    item = {TITLES[i["title"]]: i for i in review["items"]}["sql"]
    assert review["warnings"] == [], review["warnings"]
    assert (item["final_verdict"], item["method"]) == ("fixed", "test") and "lignes 0" in item["test_output"]

    await shop.upload({**V2, "depot.py": V1["depot.py"]})
    review = await create(shop)
    await shop.call("POST", f"/{review['id']}/start", json={"mode": "fixes"})
    item = {TITLES[i["title"]]: i for i in (await shop.call("GET", f"/{review['id']}"))["items"]}["sql"]
    assert (item["final_verdict"], item["method"]) == ("still_present", "test") and "lignes 2" in item["test_output"]
