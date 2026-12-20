"""Closed time travel keyword action, including its printed reminder."""
_REMINDER = (
    " (For each suspended card you own and each permanent you control "
    "with a time counter on it, you may add or remove a time counter.)"
)


def time_travel_template(text: str):
    from .oracle_source_text import without_parenthetical_reminder

    normalized = " ".join(without_parenthetical_reminder(text).split()).casefold().removesuffix(".")
    counts = {
        "time travel": 1,
        "time travel, then time travel": 2,
        "time travel three times": 3,
    }
    count = counts.get(normalized)
    if count is None:
        return None
    template_id = "time-travel-v1" if count == 1 else f"time-travel-{count}-v1"
    return template_id, tuple({"op": "time_travel"} for _ in range(count)), None, ("time-travel",)


def targeted_time_template(text, card_name):
    from ..rules.targeted_time import CREATURE, OPPONENT, damage, reciprocal, restriction
    from .temporary_declaration_templates import ActivatedTemporaryDeclarationRestrictionTemplate
    line = " ".join(text.split())
    if ". Time travel" in line:
        prefix, tail = line.split(". Time travel", 1)
        first = targeted_time_template(prefix + ".", card_name)
        if first and first[0] != "shared-creature-type-damage-v1" and time_travel_template("Time travel" + tail):
            template, effects, schema, mechanics = first
            return template, (*effects, {"op": "time_travel"}), schema, (*mechanics, "time-travel")
        return None
    if line == ("Draw two cards, then you may exile a nonland card from your hand with a number of time counters "
                "on it equal to its mana value. Then target opponent does the same. Cards exiled this way that "
                "don't have suspend gain suspend."):
        return "reciprocal-hand-suspend-v1", reciprocal(), dict(OPPONENT), ("reciprocal-hand-suspend", "cr-115-targets")
    if line == "Target creature can't block this turn and becomes a Coward in addition to its other types until end of turn.":
        _, _, schema, mechanics = ActivatedTemporaryDeclarationRestrictionTemplate("cant_block").compiled()
        return "temporary-block-subtype-v1", restriction(), schema, (*mechanics, "temporary-block-subtype")
    if line == f"{card_name} deals 3 damage to target creature and each other creature that shares a creature type with it.":
        return "shared-creature-type-damage-v1", (damage(),), dict(CREATURE), ("shared-creature-type-damage", "cr-115-targets")
    return None
