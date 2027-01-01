"""Two rules from the games: five eggs at most, and warm abilities (#1562)."""

import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from Ankimon.ankimon_profile_web.profile_data import ProfileData
from Ankimon.functions import egg_hatching
from Ankimon.functions.eggs import defeats_worth, is_egg, new_egg_record, steps_per_defeat
from Ankimon.pyobj.database_manager import AnkimonDB
from Ankimon.services import services

TEAM_JS = (
    Path(__file__).resolve().parents[1] / "src/Ankimon/ankimon_profile_web/team.js"
)
MAGIKARP = 129


@pytest.fixture
def db(tmp_path, monkeypatch):
    save = AnkimonDB(db_path=tmp_path / "party.db")
    monkeypatch.setattr(services, "db", save)
    monkeypatch.setattr(services, "main_pokemon", None)
    monkeypatch.setattr(services, "logger", SimpleNamespace(log=lambda *_args: None))
    monkeypatch.setattr(egg_hatching, "_unsaved", {})
    save.save_main_pokemon(pokemon("eevee", "Run Away"))
    yield save
    save.close()


def pokemon(key, ability):
    return {"individual_id": key, "name": "eevee", "id": 133, "level": 5, "ability": ability}


def add_egg(db, cycles=5):
    record = new_egg_record(MAGIKARP, {MAGIKARP: cycles})
    db.save_pokemon(record)
    return record["individual_id"]


def put_on_team(db, *ids):
    db.save_team([{"individual_id": key} for key in ids])


def steps_of_one_defeat(db, key):
    before = db.get_pokemon(key)["egg"]["steps_remaining"]
    egg_hatching.count_defeat({})
    return before - db.get_pokemon(key)["egg"]["steps_remaining"]


@pytest.mark.parametrize("ability", ["Flame Body", "flame-body", "Magma Armor", "Steam Engine"])
def test_a_warm_ability_counts_double_and_does_not_stack(ability):
    assert defeats_worth(["Static", ability]) == 2
    assert defeats_worth([ability, "Flame Body"]) == 2


def test_other_abilities_change_nothing():
    assert defeats_worth([]) == defeats_worth(["Blaze", None, "Shell Armor"]) == 1


def test_it_must_be_on_the_team_or_active(db):
    key = add_egg(db, cycles=20)
    db.save_pokemon(pokemon("slugma", "Flame Body"))
    put_on_team(db, "eevee", key)
    assert steps_of_one_defeat(db, key) == steps_per_defeat  # It is in the PC.
    put_on_team(db, "eevee", key, "slugma")
    assert steps_of_one_defeat(db, key) == 2 * steps_per_defeat
    put_on_team(db, key)
    db.set_main_pokemon("slugma")
    assert steps_of_one_defeat(db, key) == 2 * steps_per_defeat


def test_a_magikarp_hatches_in_half_the_defeats(db):
    key = add_egg(db)
    db.save_pokemon(pokemon("slugma", "Magma Armor"))
    put_on_team(db, key, "slugma")
    for _ in range(-(-640 // (2 * steps_per_defeat)) - 1):
        egg_hatching.count_defeat({})
    assert is_egg(db.get_pokemon(key))
    assert egg_hatching.count_defeat({})[0]["id"] == MAGIKARP


def test_a_team_can_have_five_eggs_but_not_six(db):
    eggs = [add_egg(db) for _ in range(6)]
    settings = SimpleNamespace(get=lambda _key, default=None: default, set=lambda *_args: None)
    page = ProfileData("", None, settings, None)
    data = page.get_team_data()
    assert data["max_eggs"] == 5
    result = page.handle_save_team(eggs, None, None, data["saved_ids"])
    assert result == {
        "ok": False,
        "message": "Your team can have 5 eggs at most. Nothing was saved.",
    }
    assert db.get_team(with_eggs=True) == []
    assert page.handle_save_team([*eggs[:5], "eevee"], None, None, data["saved_ids"])["ok"]
    assert len(db.get_team(with_eggs=True)) == 6


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js runs the page's code")
def test_the_picker_refuses_a_sixth_egg_but_can_switch_one():
    script = TEAM_JS.read_text(encoding="utf-8")
    start = script.index("    function refusal(m)")
    code = script[start : script.index("    function renderRoster", start)]
    program = f"""
        const sameId = (a, b) => a?.id === b?.id;
        const egg = (id) => ({{id, n: 'Egg', egg: 1}});
        const state = {{maxEggs: 5, picker: {{slot: 5}}, team: [...'abcde'].map(egg).concat(null)}};
        {code}
        const full = refusal(egg('f'));
        const pokemon = refusal({{id: 'p', n: 'Pikachu'}});
        state.picker.slot = 0;
        console.log(JSON.stringify([full, pokemon, refusal(egg('f'))]));
    """
    result = subprocess.run(["node", "-e", program], capture_output=True, check=True)
    assert json.loads(result.stdout.decode("utf-8")) == [
        "Your team can have 5 eggs at most.",
        "",
        "",
    ]
