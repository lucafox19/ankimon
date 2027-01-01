"""Each review brings the eggs on the team closer to hatching (#1562).

The rules are in eggs.py. This module applies them to the save.
"""

from ..services import services
from .badges_functions import check_for_badge, receive_badge
from .drawing_utils import show_message
from .eggs import add_review, is_cooked, is_egg, reviews_worth
from .pokemon_functions import shiny_chance

HATCH_LEVEL = 1
HATCHED_BADGE = 15
MESSAGE_COLOR = "#a17cf7"  # As for a catch

# Reviews that a busy database refused, as {(save file, individual_id): reviews}.
_unsaved = {}


def after_reviews(record, reviews):
    """The record of an egg after this many reviews, or of the Pokémon that hatched."""
    egg = record["egg"]
    for _ in range(reviews):
        egg = add_review(egg)
    if not is_cooked(egg):
        return {**record, "egg": egg}

    from .gift_codes import build_pokemon  # It loads much that most reviews don't need.

    pokemon = build_pokemon(egg["species_id"], HATCH_LEVEL, shiny_chance())
    # With the id of the egg, it also has the place of the egg on the team.
    return {**pokemon, "individual_id": record["individual_id"]}


def _party_abilities(db):
    """The abilities on the team, and that of the active Pokémon, which can be off it."""
    ids = [member["individual_id"] for member in db.get_team()]
    party = [*db.get_pokemons_by_individual_ids(ids), db.get_main_pokemon()]
    return [pokemon.get("ability") for pokemon in party if pokemon]


def count_review(collected_pokemon_ids, achievements):
    """Count one review for each egg on the team. Return the Pokémon that hatched.

    It never waits for a busy database. The next review counts for both then. An egg that
    can't be read stays as it is, and doesn't stop the review.
    """
    db = services.db
    hatched = []
    try:
        eggs = db.get_team_eggs()
        worth = reviews_worth(_party_abilities(db)) if eggs else 1
    except Exception as error:
        _log(f"Could not read the eggs on the team: {error!r}")
        return hatched
    for individual_id in eggs:
        key = (str(db.db_path), individual_id)
        reviews = _unsaved.pop(key, 0) + worth
        try:
            saved = db.update_egg(
                individual_id, lambda record, count=reviews: after_reviews(record, count)
            )
        except Exception as error:
            _log(f"Could not count a review for an egg: {error!r}")
            continue
        if saved is False:
            _unsaved[key] = reviews
        elif saved and not is_egg(saved):
            hatched.append(saved)
    for pokemon in hatched:
        collected_pokemon_ids.add(pokemon["id"])
    if hatched and not check_for_badge(achievements, HATCHED_BADGE):
        receive_badge(HATCHED_BADGE, achievements)
    return hatched


def announce(hatched):
    """Tell the player, and the open windows, what hatched."""
    from .gift_codes import after_opening
    from .pokedex_functions import get_pretty_name_for_name

    for pokemon in hatched:
        name = get_pretty_name_for_name(pokemon["name"])
        shiny = "Shiny " if pokemon["shiny"] else ""
        show_message(f"Oh? {shiny}{name} hatched from your egg!", MESSAGE_COLOR)
        after_opening("hatch", pokemon)


def _log(message):
    if services.logger is not None:
        services.logger.log("error", message)
