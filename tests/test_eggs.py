"""Eggs sit on the team, but they can't battle (#1562)."""

from types import SimpleNamespace

import pytest

from Ankimon.functions.eggs import (
    add_defeat,
    is_cooked,
    is_egg,
    load_hatch_cycles,
    new_egg,
    new_egg_record,
    steps_per_defeat,
)
from Ankimon.functions.gift_lock import why_locked
from Ankimon.pyobj.database_manager import AnkimonDB
from Ankimon.resources import poke_species_path
from Ankimon.services import services

MAGIKARP = 129


@pytest.fixture
def db(tmp_path, monkeypatch):
    """An empty save in a temporary folder, with Eevee as the active Pokemon."""
    monkeypatch.setattr(services, "logger", SimpleNamespace(log=lambda *_args: None))
    save = AnkimonDB(db_path=tmp_path / "ankimon.db")
    monkeypatch.setattr(services, "db", save)
    save.save_main_pokemon({"individual_id": "eevee", "name": "eevee", "id": 133, "level": 5})
    yield save
    save.close()


@pytest.fixture
def egg(db):
    """A Magikarp egg that is saved and on the team."""
    record = new_egg_record(MAGIKARP, {MAGIKARP: 5})
    assert db.save_pokemon(record)
    db.save_team([{"individual_id": "eevee"}, {"individual_id": record["individual_id"]}])
    return record


def test_magikarp_hatches_after_5_egg_cycles():
    egg = new_egg(MAGIKARP, load_hatch_cycles(poke_species_path))
    defeats = 0
    while not is_cooked(egg):
        egg = add_defeat(egg)
        defeats += 1
    # 5 cycles of 128 steps, at any pace. A part of a defeat counts as one more.
    assert (defeats - 1) * steps_per_defeat < 5 * 128 <= defeats * steps_per_defeat


def test_only_an_egg_is_an_egg(egg):
    assert is_egg(egg)
    assert not is_egg({"name": "magikarp", "id": MAGIKARP})
    assert not is_egg(None)


def test_an_egg_keeps_its_data_and_has_no_moves(db, egg):
    saved = db.get_pokemon(egg["individual_id"])
    assert saved["egg"] == egg["egg"]
    assert "attacks" not in saved


def test_an_egg_cannot_be_the_active_pokemon(db, egg):
    assert why_locked(egg, db) == "An egg can't battle until it hatches."
    assert not db.set_main_pokemon(egg["individual_id"])
    assert db.get_main_pokemon()["individual_id"] == "eevee"


def test_an_egg_has_a_place_on_the_team_but_does_not_fight(db, egg):
    assert db.get_team() == [{"individual_id": "eevee"}]
    assert db.get_team(with_locked=True)[1] == {"individual_id": egg["individual_id"]}


def test_an_egg_does_not_count_as_caught(db, egg):
    caught = db.execute(
        "SELECT 1 FROM captured_pokemon WHERE pokedex_id = ?", (MAGIKARP,)
    ).fetchall()
    assert not caught
