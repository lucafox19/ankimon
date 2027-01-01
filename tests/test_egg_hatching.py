"""Defeats hatch the eggs on the team (#1562)."""

import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from Ankimon.functions import egg_hatching
from Ankimon.functions.eggs import is_egg, new_egg_record, steps_per_defeat
from Ankimon.pyobj.database_manager import AnkimonDB
from Ankimon.services import services

MAGIKARP = 129
DEFEATS_TO_HATCH = -(-640 // steps_per_defeat)  # Rounded up, so that any pace works


@pytest.fixture
def db(tmp_path, monkeypatch):
    save = AnkimonDB(db_path=tmp_path / "hatching.db")
    monkeypatch.setattr(services, "db", save)
    monkeypatch.setattr(services, "logger", SimpleNamespace(log=lambda *_args: None))
    monkeypatch.setattr(egg_hatching, "_unsaved", {})
    save.save_main_pokemon({"individual_id": "eevee", "name": "eevee", "id": 133, "level": 5})
    yield save
    save.close()


def add_egg(db, species=MAGIKARP):
    record = new_egg_record(species, {species: 5})
    db.save_pokemon(record)
    return record["individual_id"]


def put_on_team(db, *ids):
    db.save_team([{"individual_id": key} for key in ids])


def steps(db, key):
    return db.get_pokemon(key)["egg"]["steps_remaining"]


def defeat(times=1, badges=None):
    badges = {} if badges is None else badges
    return [
        pokemon for _ in range(times) for pokemon in egg_hatching.count_defeat(badges)
    ]


def test_a_defeat_counts_for_each_egg_on_the_team_only(db):
    first, second, in_pc = add_egg(db), add_egg(db), add_egg(db)
    put_on_team(db, first, "eevee", second)
    assert defeat() == []
    assert [steps(db, key) for key in (first, second, in_pc)] == [
        640 - steps_per_defeat,
        640 - steps_per_defeat,
        640,
    ]


def test_the_egg_becomes_a_pokemon_in_the_same_slot(db):
    key = add_egg(db)
    put_on_team(db, key, "eevee")
    badges = {}
    assert defeat(DEFEATS_TO_HATCH - 1, badges) == [] and not badges
    assert db.get_pokemon_count() == 1 and MAGIKARP not in db.get_caught_ids()

    (hatched,) = defeat(1, badges)
    saved = db.get_pokemon(key)
    assert hatched["individual_id"] == saved["individual_id"] == key
    assert not is_egg(saved) and "egg" not in saved
    assert (saved["id"], saved["level"], saved["attacks"]) == (MAGIKARP, 1, ["splash"])
    # Now it can battle, and it counts as caught.
    assert db.get_team() == [{"individual_id": key}, {"individual_id": "eevee"}]
    assert MAGIKARP in db.get_caught_ids()
    assert db.get_pokemon_count() == 2
    assert badges == {"15": True}
    # There is nothing left to hatch.
    assert defeat() == [] and db.get_pokemon(key) == saved


def test_a_busy_save_neither_blocks_the_battle_nor_loses_it(db):
    key = add_egg(db)
    put_on_team(db, key)
    other = sqlite3.connect(db.db_path)
    other.execute("BEGIN IMMEDIATE")
    assert defeat(2) == []
    other.rollback()
    other.close()
    assert steps(db, key) == 640
    defeat()
    assert steps(db, key) == 640 - 3 * steps_per_defeat


def test_a_broken_egg_does_not_stop_the_others(db):
    broken, good = add_egg(db, species=999999), add_egg(db)
    put_on_team(db, broken, good)
    assert [pokemon["individual_id"] for pokemon in defeat(DEFEATS_TO_HATCH)] == [good]
    assert is_egg(db.get_pokemon(broken))


def test_only_a_defeat_in_the_game_hatches_an_egg():
    """The whole way, from an answer to the message, without Anki."""
    code = """
from harness.driver import Driver
d = Driver(
    seed={"main": {"species": "Snorlax", "level": 90, "moves": ["swift"]}},
    settings_overrides={"battle.cards_per_round": 1, "battle.automatic_battle": 0},
)
from Ankimon.functions.eggs import new_egg_record, steps_per_defeat  # Driver sets the path.
db = d.services.db
main = db.get_main_pokemon()["individual_id"]
egg = new_egg_record(129, {129: 2})
egg["egg"]["steps_remaining"] = 2 * steps_per_defeat
key = egg["individual_id"]
db.save_pokemon(egg)
db.save_team([{"individual_id": main}, {"individual_id": key}])

def win(choice):
    d.set_enemy(species="Rattata", level=3, moves=["splash"])
    events = []
    while d.services.enemy_pokemon.hp > 0:
        events += d.answer("good")
    return events, choice()

def steps():
    return db.get_pokemon(key)["egg"]["steps_remaining"]

win(d.catch)
assert steps() == 2 * steps_per_defeat  # Neither the answers nor a catch count.
win(d.defeat)
assert steps() == steps_per_defeat
before, events = win(d.defeat)
assert not [e for e in before if e["type"] == "hatch"]
assert [e["id"] for e in events if e["type"] == "hatch"] == [129], events
messages = [str(e["message"]) for e in events if e["type"] == "tooltip"]
assert any("Magikarp hatched from your egg!" in message for message in messages), messages
assert db.get_pokemon(key)["name"] == "magikarp"
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
