"""A restart and the exports leave eggs alone (#1562)."""

import json
from types import SimpleNamespace

import pytest

from Ankimon.functions.collection_repair import repair_collection
from Ankimon.functions.eggs import new_egg_record, without_eggs
from Ankimon.pyobj.database_manager import AnkimonDB
from Ankimon.services import services
from test_showdown_single_dialog import showdown_env  # noqa: F401

STATS = ("hp", "atk", "def", "spa", "spd", "spe")
PIKACHU = {
    "individual_id": "pikachu",
    "id": 25,
    "name": "Pikachu",
    "nickname": "",
    "gender": "M",
    "level": 20,
    "ability": "static",
    "type": ["electric"],
    "attacks": ["Thunderbolt"],
    "ev": dict.fromkeys(STATS, 0),
    "iv": dict.fromkeys(STATS, 31),
}


@pytest.fixture
def egg():
    return new_egg_record(129, {129: 5})


@pytest.fixture
def db(tmp_path, monkeypatch, egg):
    """A save with an egg, and an Eevee from an old version that lacks most fields."""
    db = AnkimonDB(db_path=tmp_path / "eggs.db")
    monkeypatch.setattr(services, "db", db)
    monkeypatch.setattr(services, "main_pokemon", None)
    db.save_pokemon(egg)
    db.save_pokemon({"individual_id": "eevee", "id": 133, "name": "eevee", "level": 5})
    yield db
    db.close()


def test_only_eggs_are_left_out(egg):
    assert without_eggs([egg, PIKACHU]) == [PIKACHU]
    assert without_eggs(None) == []


def test_the_repair_at_startup_changes_pokemon_but_not_eggs(db, egg):
    saved = json.dumps(db.get_pokemon(egg["individual_id"]))
    repair_collection()
    assert db.get_pokemon("eevee")["attacks"]  # The repair did run.
    assert json.dumps(db.get_pokemon(egg["individual_id"])) == saved


def test_the_main_screen_shows_no_egg_when_there_is_no_team(db):
    from Ankimon.gui_classes.overview_team import load_pokemon_team

    assert [pokemon["individual_id"] for pokemon in load_pokemon_team()] == ["eevee"]


@pytest.mark.parametrize("export", ["export_all_pkmn_showdown", "flex_pokemon_collection"])
def test_exports_skip_an_egg(showdown_env, monkeypatch, egg, export):  # noqa: F811
    module, copied, errors = showdown_env.module, [], []
    clipboard = SimpleNamespace(setText=copied.append)
    monkeypatch.setattr(
        module, "mw", SimpleNamespace(app=SimpleNamespace(clipboard=lambda: clipboard))
    )
    monkeypatch.setattr(module.QDialog, "exec", lambda _self: None)
    monkeypatch.setattr(
        module, "show_warning_with_traceback", lambda **shown: errors.append(shown)
    )
    module.services.db = SimpleNamespace(get_all_pokemon=lambda: [egg, PIKACHU])
    getattr(module, export)()
    assert not errors
    assert copied[-1].startswith("Pikachu (M)") and "Thunderbolt" in copied[-1]
