"""Draw events of a player attached to the source Aura at trigger time."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native

TEMPLATE = "fixed-typed-effect-attached-player-draw-v1"
ATTACHMENT = "attachment.reference.current_or_lki"


def attached_draw_condition(*, opponent_only):
    attached = {"field": "source_attached_player", "op": "eq", "value": "$context.player"}
    if not opponent_only:
        return attached
    return {"all": [attached, {"field": "player", "op": "ne", "value": "$source.controller"}]}


def attached_draw_dependencies(program):
    if getattr(program, "provenance", {}).get("template_id") != TEMPLATE:
        return ()
    opponent = len(program.effects) == 1
    if opponent:
        effects = ({"op": "offer_optional_effect", "player": "$controller", "effects": [
            {"op": "draw", "player": "$controller", "count": 1, "private": True},
        ]},)
        results = ("effect.choice.optional_fixed", "zone.draw.library_to_hand")
    else:
        effects = (
            {"op": "lose_life", "player": "$context.player", "amount": 2},
            {"op": "life", "player": "$controller", "delta": 2},
        )
        results = ("resolution.event_player.fixed_result", "life.change.effect")
    if not native.native_closed_turn_result(
        program, ("trigger:", "card.drawn", "battlefield"),
        (effects, None, attached_draw_condition(opponent_only=opponent)),
        (CURRENT_ABILITY_FRAGMENT_COVERAGE,), TEMPLATE,
    ):
        raise ValueError("Enchanted player draw requires the original attachment and exact action")
    return (ATTACHMENT, "trigger.effect.fixed_event", "trigger.event.normalized_card_draw",
            "trigger.placement.apnap", *results)
