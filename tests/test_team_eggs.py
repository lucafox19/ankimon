"""An egg keeps its place when the Team page saves, and still can't be used (#1562)."""

import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from Ankimon.ankimon_profile_web.profile_data import ProfileData
from Ankimon.functions.eggs import new_egg_record
from Ankimon.pyobj.database_manager import AnkimonDB
from Ankimon.services import services

TEAM_JS = (
    Path(__file__).resolve().parents[1]
    / "src/Ankimon/ankimon_profile_web/team.js"
)
XP_SHARE = "trainer.xp_share"


@pytest.fixture
def db(tmp_path, monkeypatch):
    db = AnkimonDB(db_path=tmp_path / "eggs.db")
    monkeypatch.setattr(services, "db", db)
    monkeypatch.setattr(services, "main_pokemon", None)
    for number, key in ((25, "pikachu"), (131, "lapras")):
        db.save_pokemon({"individual_id": key, "id": number, "name": key, "level": 20})
    yield db
    db.close()


@pytest.fixture
def egg(db):
    record = new_egg_record(1, {1: 20})
    db.save_pokemon(record)
    db.save_team([{"individual_id": i} for i in ("pikachu", record["individual_id"], "lapras")])
    return record


@pytest.fixture
def page(db):
    values = {XP_SHARE: "lapras"}
    settings = SimpleNamespace(get=values.get, set=values.__setitem__)
    return ProfileData("", None, settings, None)


def stored(db):
    rows = db.execute("SELECT individual_id FROM team ORDER BY slot_position")
    return [row[0] for row in rows]


def test_the_page_shows_the_egg_in_its_slot(page, egg):
    key = egg["individual_id"]
    data = page.get_team_data()
    assert data["saved_ids"] == [m["id"] for m in data["team"]] == ["pikachu", key, "lapras"]
    shown = data["team"][1]
    assert (shown["n"], shown["egg"], shown["cp"]) == ("Egg", 1, 0)
    assert shown["steps"] == egg["egg"]["steps_remaining"]


def test_saving_the_team_keeps_the_egg(db, page, egg):
    key = egg["individual_id"]
    loaded = page.get_team_data()["saved_ids"]
    result = page.handle_save_team(["lapras", key, "pikachu"], "lapras", None, loaded)
    assert result["ok"] and stored(db) == ["lapras", key, "pikachu"]
    assert db.get_pokemon(key)["egg"] == egg["egg"]
    # It has a slot, but everything that battles still gets a team without it.
    assert [row["individual_id"] for row in db.get_team()] == ["lapras", "pikachu"]


def test_an_egg_taken_off_the_team_can_go_back(db, page, egg):
    key = egg["individual_id"]
    loaded = page.get_team_data()["saved_ids"]
    result = page.handle_save_team(["pikachu"], None, None, loaded)
    assert result["ok"] and stored(db) == ["pikachu"]
    choice = next(mon for mon in page.get_roster_data()["choices"] if mon["id"] == key)
    assert choice["egg"] and "unusable" not in choice
    result = page.handle_save_team(["pikachu", key], None, None, result["saved_ids"])
    assert result["ok"] and stored(db) == ["pikachu", key]


@pytest.mark.parametrize("role", ["xp_share", "companion"])
def test_an_egg_cannot_hold_xp_share_or_be_active(db, page, egg, role):
    key = egg["individual_id"]
    before = stored(db)
    chosen = (key, None) if role == "xp_share" else (None, key)
    result = page.handle_save_team(["pikachu", key], *chosen, before)
    assert not result["ok"] and "egg" in result["message"]
    assert stored(db) == before
    assert page.settings_obj.get(XP_SHARE) == "lapras"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js runs the page's code")
def test_the_page_leaves_eggs_out_of_the_rotation_and_xp_share():
    script = TEAM_JS.read_text(encoding="utf-8")
    code = script[
        script.index("    function rotationPlace") : script.index("    // ---------------- Editing")
    ]
    assert re.search(r"const getsXpShare", code)
    program = f"""
        const sameId = (a, b) => a?.id === b?.id;
        const state = {{team: [{{id: 'a'}}, {{id: 'egg', egg: 1}}, {{id: 'b'}}], rotation: 2, wholeTeamXp: true}};
        {code}
        console.log(JSON.stringify([[0, 1, 2].map(rotationPlace), state.team.map(getsXpShare)]));
    """
    result = subprocess.run(["node", "-e", program], capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == [[1, 0, 2], [True, False, True]]
