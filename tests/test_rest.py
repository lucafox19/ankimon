"""Rest cures a status and sleeps for exactly two turns, in real battle turns (#1588)."""

from pathlib import Path
import subprocess
import sys
import textwrap

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_BOOT = """
import random
from harness.driver import Driver
from harness.fixtures import build_pokemon
driver = Driver(
    first_encounter=False,
    settings_overrides={"battle.review_based_damage": False},
)
from Ankimon import poke_engine_hooks as bridge
from Ankimon.poke_engine import constants

def fighter(species="Mewtwo", hp=10, **spec):
    return build_pokemon({"species": species, "level": 50, "moves": ["Rest"],
                          "hp": hp, **spec})

def turn(user, foe, state=None, move="rest", foe_move="splash", reset=None, seed=0):
    random.seed(seed)
    reset = int(state is None) if reset is None else reset
    result = bridge.simulate_battle_with_poke_engine(
        user, foe, move, foe_move, reset, state
    )
    return result[0], result[1]

def rest(user, foe, state=None, **options):
    # Full paralysis can stop it, so try until it acts.
    for seed in range(20):
        info, after = turn(user, foe, state, seed=seed, **options)
        if info["acted"]["user"]:
            return info, after
    raise AssertionError("never acted")
"""


def _run(code):
    result = subprocess.run(
        [sys.executable, "-c", _BOOT + textwrap.dedent(code)],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("status", ["par", "brn", "psn", "tox"])
def test_rest_replaces_a_status_with_sleep(status):
    _run(f"""
        user = fighter()
        user.battle_status = {status!r}
        info, state = rest(user, fighter("Raticate"))
        assert state.user.active.status == constants.SLEEP
        assert state.user.active.hp == user.max_hp
        changes = [i for i in info["instructions"] if "status" in i[0]]
        assert changes == [["remove_status", "user", {status!r}],
                           ["apply_status", "user", "slp"]], changes
    """)


def test_bad_poison_starts_over_after_rest():
    _run("""
        user, foe = fighter(hp=60), fighter("Raticate")
        user.battle_status = "tox"
        _, state = turn(user, foe, move="splash")
        assert state.user.side_conditions[constants.TOXIC_COUNT] == 1
        _, state = rest(user, foe, state)
        assert state.user.side_conditions[constants.TOXIC_COUNT] == 0
    """)


@pytest.mark.parametrize("side", ["user", "opponent"])
def test_the_sleep_lasts_two_turns_for_either_side(side):
    _run(f"""
        side = {side!r}
        for seed in range(25):
            user, foe = fighter(), fighter("Raticate")
            moves = dict(move="splash", foe_move="splash")
            moves["move" if side == "user" else "foe_move"] = "rest"
            _, state = turn(user, foe, seed=seed, **moves)
            acted = []
            for later in range(3):
                info, state = turn(user, foe, state, move="splash", seed=seed + later)
                acted.append(info["acted"][side])
            assert acted == [False, False, True], (seed, acted)
            assert getattr(state, side).active.status is None
    """)


def test_other_sleep_still_ends_at_random():
    _run("""
        woke = set()
        for seed in range(40):
            user = fighter()
            user.battle_status = "slp"
            info, _ = turn(user, fighter("Raticate"), move="splash", seed=seed)
            woke.add(info["acted"]["user"])
        assert woke == {True, False}
    """)


def test_a_cure_forgets_the_turns_rest_had_left():
    _run("""
        woke = set()
        for seed in range(40):
            user, foe = fighter(), fighter("Raticate")
            _, state = turn(user, foe)
            assert bridge.clear_active_pokemon_status(state, user)
            _, state = turn(user, foe, state, move="splash")
            state.user.active.status = constants.SLEEP  # from something else
            info, _ = turn(user, foe, state, move="splash", seed=seed)
            woke.add(info["acted"]["user"])
        assert woke == {True, False}
    """)


def test_the_sleep_carries_on_in_the_next_encounter():
    _run("""
        for seed in range(25):
            user = fighter()
            _, state = turn(user, fighter("Raticate"), seed=seed)
            user.battle_status = "slp"
            foe, acted = fighter("Pidgey"), []
            for later in range(3):
                info, state = turn(user, foe, state, move="splash",
                                   reset=int(later == 0), seed=seed + later)
                acted.append(info["acted"]["user"])
            assert acted == [False, False, True], (seed, acted)
            assert "opponent" not in {key[0] for key in state._ankimon_rest_sleep}
    """)


def test_the_sleep_waits_on_the_bench():
    _run("""
        for seed in range(25):
            user, other, foe = fighter(), fighter("Snorlax"), fighter("Raticate")
            user.individual_id, other.individual_id = "one", "two"
            _, state = turn(user, foe, seed=seed)
            user.battle_status = "slp"
            switch = bridge.COMPANION_SWITCH
            _, state = turn(other, foe, state, move="splash", reset=switch)
            acted = []
            for later in range(3):
                info, state = turn(user, foe, state, move="splash",
                                   reset=0 if later else switch, seed=seed + later)
                acted.append(info["acted"]["user"])
            assert acted == [False, False, True], (seed, acted)
    """)


def test_rest_works_behind_a_substitute():
    _run("""
        user = fighter()
        _, state = turn(user, fighter("Raticate"), move="splash")
        state.user.active.volatile_status.add(constants.SUBSTITUTE)
        _, state = turn(user, fighter("Raticate"), state)
        assert state.user.active.status == constants.SLEEP
    """)


@pytest.mark.parametrize(
    "setup",
    [
        "state.user.active.hp = state.user.active.maxhp",
        "state.user.active.ability = 'insomnia'",
        "state.user.active.ability = 'sweetveil'",
        "state.user.active.ability = 'purifyingsalt'",
        "state.field = constants.ELECTRIC_TERRAIN",
        "state.field = constants.MISTY_TERRAIN",
    ],
)
def test_rest_fails_without_healing_or_curing(setup):
    _run(f"""
        user, foe = fighter(), fighter("Raticate")
        _, state = turn(user, foe, move="splash")
        state.user.active.status = constants.PARALYZED
        {setup}
        before = state.user.active.hp
        for seed in range(10):
            _, after = turn(user, foe, state, seed=seed)
            assert after.user.active.status == constants.PARALYZED
            assert after.user.active.hp == before
            state = after
    """)


def test_the_player_reads_that_rest_put_it_to_sleep():
    _run("""
        from Ankimon.functions import battle_functions as text
        from Ankimon.services import services

        user, foe = fighter(), fighter("Raticate")
        user.battle_status = "par"
        for seed in range(20):
            random.seed(seed)
            result = bridge.simulate_battle_with_poke_engine(
                user, foe, "rest", "splash", 1, None
            )
            if result[0]["acted"]["user"]:
                break
        text.update_pokemon_battle_status(result[0], foe, user)
        lines = [str(line) for line in text.battle_lines(
            result[0], 1, user, foe, "rest", "splash", result[3], result[2],
            user.hp, foe.hp, user.battle_status, 1, services.translator, result[5],
        )]
        assert any("falls asleep" in line for line in lines), lines
        assert not any("still asleep" in line for line in lines), lines
    """)
