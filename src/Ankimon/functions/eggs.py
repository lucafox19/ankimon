##egg rules 12/30/2026

import csv
import uuid

default_cycle_steps = 128
steps_per_defeat = 32  ##so four defeats are one egg cycle. lower is slower
default_cycles = 20


def load_hatch_cycles(path):
    ##checks the egg cycles for each species on startup only
    with open(path, encoding="utf-8") as file:
        return {
            int(row["id"]): int(row["hatch_counter"] or default_cycles)
            for row in csv.DictReader(file)
        }


def new_egg(species_id, hatch_cycles):
    cycles_required = hatch_cycles.get(species_id, default_cycles)
    return {"species_id": species_id, "steps_remaining": cycles_required * default_cycle_steps}


def add_defeat(egg):
    steps_remaining = max(0, egg["steps_remaining"] - steps_per_defeat)
    return {**egg, "steps_remaining": steps_remaining}


def is_cooked(egg):
    return egg["steps_remaining"] == 0

def new_egg_record(species_id, hatch_cycles):
    return {"individual_id": str(uuid.uuid4()), "egg": new_egg(species_id, hatch_cycles)}

def is_egg(pokemon):
    return isinstance(pokemon, dict) and isinstance(pokemon.get("egg"),dict)


def without_eggs(pokemon_list):
    ##for code that needs a level, moves or CP, which an egg doesn't have yet
    return [pokemon for pokemon in pokemon_list or [] if not is_egg(pokemon)]


##rules from the games: five eggs at most, and a warm pokemon halves the steps
max_team_eggs = 5
warm_abilities = ("flamebody", "magmaarmor", "steamengine")


def defeats_worth(abilities):
    ##how many defeats one counts as. two warm pokemon don't stack
    for ability in abilities:
        if "".join(letter for letter in str(ability).lower() if letter.isalpha()) in warm_abilities:
            return 2
    return 1
