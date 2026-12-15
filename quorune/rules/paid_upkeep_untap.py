"""Optional upkeep payment for a chosen set of tapped nonflying creatures."""

from ..replacement.immutable import immutable_fingerprint

OPERATION = "choose_paid_creature_untap"
MECHANIC = "scheduled-paid-creature-untap"
REQUIREMENTS = ("trigger.event.scheduled_player_result", "permanent.untap.effect",
                "permanent.tap_state.fixed_set", "effect.choice.optional_fixed_mana_payment")


def effect(player="$context.player"):
    return {"op": OPERATION, "schema_version": 1, "player": player, "generic_per_creature": 2,
            "excluded_keyword": "flying"}


def node_dependencies(effects, target_schema, mechanics):
    from .scheduled_player_shapes import SCHEDULED_PLAYER_MECHANIC

    if (target_schema is None and len(effects) == 1 and MECHANIC in mechanics
            and SCHEDULED_PLAYER_MECHANIC in mechanics
            and immutable_fingerprint(effects[0]) == immutable_fingerprint(effect())):
        return REQUIREMENTS
    return ()


def eligible(row, actor):
    return (row.zone == "battlefield" and row.controller == actor and not row.phased_out and row.tapped
            and "creature" in row.types and "flying" not in row.keywords)
