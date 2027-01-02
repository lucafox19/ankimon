"""
Have Rest cure its user's status and put it to sleep for exactly two turns.

The engine heals the user, but leaves a status it already had in place, which then
keeps the sleep off. And it gives every sleeper the same chance to wake on each turn,
because it doesn't know how long one has slept. When Rest fails is
``ability_rules.sleep``'s.
"""

from ...poke_engine import constants, instruction_generator
from ..ability_rules.layering import layer
from ..move_tracking import _RESTED, _tracks_move_outcomes

REST_TURNS = 2


def _sleeper(state, side):
    """Who ``side``'s Pokémon is, so that its sleep waits for it on the bench."""
    if side == constants.OPPONENT:
        return side, None
    return side, str(getattr(state, "_ankimon_main_individual_id", None))


def _turns_left(state, side):
    """How many more turns Rest keeps ``side`` asleep, or None for any other sleep."""
    return getattr(state, "_ankimon_rest_sleep", {}).get(_sleeper(state, side))


def saved_sleep(pokemon):
    """The sleep to go on with in a new encounter. See ``save_sleep``."""
    saved = getattr(pokemon, "rest_sleep", None)
    return dict(saved) if isinstance(saved, dict) else {}


def save_sleep(state, pokemon):
    """Keep the sleep of the player's Pokémon on the active one, like its status.

    The game drops the battle's state when the next wild Pokémon appears. It loads each
    Pokémon that switches in into the same object, so this has those on the bench too.
    """
    pokemon.rest_sleep = {
        sleeper: turns
        for sleeper, turns in state._ankimon_rest_sleep.items()
        if sleeper[0] == constants.USER
    }


def forget_ended_sleep(state):
    """Drop the turns of a Pokémon that something else woke, such as an Awakening."""
    for side in (constants.USER, constants.OPPONENT):
        active = instruction_generator.get_side_from_state(state, side).active
        if active.status != constants.SLEEP or active.hp <= 0:
            state._ankimon_rest_sleep.pop(_sleeper(state, side), None)


def record_turn(state, rested):
    """Count a turn of sleep. ``rested`` has the sides that used Rest on it."""
    forget_ended_sleep(state)
    for side in (constants.USER, constants.OPPONENT):
        sleeper = _sleeper(state, side)
        if side in rested:
            state._ankimon_rest_sleep[sleeper] = REST_TURNS
        elif sleeper in state._ankimon_rest_sleep:
            turns = state._ankimon_rest_sleep[sleeper]
            state._ankimon_rest_sleep[sleeper] = max(0, turns - 1)


def _rest(mutator, side, attacking_side, user, _target):
    """What Rest does besides healing, which the engine does after this.

    It puts the user to sleep here and not through the engine's own step, which a
    Substitute would block.
    """
    effects = []
    if user.status is not None:
        effects.append((constants.MUTATOR_REMOVE_STATUS, side, user.status))
    poison_turns = attacking_side.side_conditions[constants.TOXIC_COUNT]
    if poison_turns:
        effects.append(
            (constants.MUTATOR_SIDE_END, side, constants.TOXIC_COUNT, poison_turns)
        )
    effects.append((constants.MUTATOR_APPLY_STATUS, side, constants.SLEEP))
    if _tracks_move_outcomes(mutator):
        effects.append(_RESTED[side])
    return effects


def _sleeps_out_rest(original):
    """Keep only the outcome that fits the turns left: asleep, or awake after them."""

    def get_instructions_from_statuses_that_freeze_the_state(
        mutator, attacker, defender, move, opponent_move, instruction
    ):
        turns = _turns_left(mutator.state, attacker)
        if turns is None:
            return original(
                mutator, attacker, defender, move, opponent_move, instruction
            )
        # Wake-Up Slap may have woken it earlier in this turn.
        mutator.apply(instruction.instructions)
        user = instruction_generator.get_side_from_state(mutator.state, attacker).active
        asleep = user.status == constants.SLEEP
        mutator.reverse(instruction.instructions)
        chance = instruction.percentage
        outcomes = original(
            mutator, attacker, defender, move, opponent_move, instruction
        )
        if not asleep:
            return outcomes
        wakes = (constants.MUTATOR_REMOVE_STATUS, attacker, constants.SLEEP)
        kept = [
            outcome
            for outcome in outcomes
            if (wakes in outcome.instructions) == (turns == 0)
        ]
        total = sum(outcome.percentage for outcome in kept)
        if not total:
            return outcomes
        for outcome in kept:
            outcome.update_percentage(chance / total)
        return kept

    return get_instructions_from_statuses_that_freeze_the_state


def _install_rest():
    from ...poke_engine.special_effects.moves import move_special_effect

    # The engine looks the move up by name in that module.
    move_special_effect.rest = _rest
    layer(
        instruction_generator,
        "get_instructions_from_statuses_that_freeze_the_state",
        "rest",
        _sleeps_out_rest,
    )
