"""Mysterious Stranger — ETB per-graveyard instant/sorcery exile + conditional random copy-cast.

When this creature enters, for each graveyard with an instant or sorcery card in it,
exile target instant or sorcery card from that graveyard. If two or more cards are
exiled this way, choose one of them at random and copy it. You may cast the copy
without paying its mana cost.
"""

from __future__ import annotations

from collections.abc import Mapping
import re

from ..errors import GameRuleError
from .effect_shape_walkers import nested_effects
from .rdup_2_common import (
    clean_effect,
    normalize_clause,
    validate_resolving_trigger,
    validate_trigger_program,
)


OPERATION = "mysterious_stranger_exile"
COPY_OFFER_OP = "mysterious_stranger_copy_offer"
APPLY_FIELD = "mysterious_stranger_apply"
TEMPLATE = "etb-per-graveyard-exile-random-copy-cast-v1"
EVENT = "permanent.enter"
EVENT_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}
CONTEXT_EXILED_KEY = "mysterious_stranger_exiled_refs"
CONTEXT_COPY_KEY = "mysterious_stranger_copy_ref"
DEPENDENCIES = (
    "card.exile.public_graveyard",
    "casting.resolution.random_own_graveyard_exile",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "target.revalidate_resolution",
)


def instruction(player: str = "$controller") -> dict:
    return {"op": OPERATION, "schema_version": 1, "player": player}


def matches_clause(text: str) -> bool:
    normalized = normalize_clause(text, strip_prefix=True)
    return re.fullmatch(
        r"when (?:this creature|mysterious stranger) enters, for each graveyard with an instant or sorcery card in it, "
        r"exile target instant or sorcery card from that graveyard\. if two or more cards are exiled this way, "
        r"choose one of them at random and copy it\. you may cast the copy without paying its mana cost\.",
        normalized,
        re.IGNORECASE,
    ) is not None


def program_dependencies(program) -> tuple[str, ...]:
    if not any(
        effect.get("op") in {OPERATION, COPY_OFFER_OP} or APPLY_FIELD in effect
        for effect in nested_effects((program.effects, program.handlers))
    ):
        return ()
    return validate_trigger_program(
        program,
        event=EVENT,
        event_condition=EVENT_CONDITION,
        expected_effects=(instruction(),),
        dependencies=DEPENDENCIES,
        error="Mysterious Stranger requires its exact ETB per-graveyard exile trigger",
        check_schema_version_index=0,
    )


def is_instant_or_sorcery_card(host, card) -> bool:
    if not card.is_card_object or card.zone != "graveyard":
        return False
    types = host._type_parts(host._effective_card_data(card)["type_line"])[0]
    return bool({"instant", "sorcery"}.intersection(types))


def apply_action(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    from ..impulse_access import grant_temporary_cast_permission
    from ..impulse_access_model import ImpulseAccessDuration, TemporaryCastPermissionGrant
    from ..zone_transitions import ZoneTransitionOwner
    from .random_selection import sample_identity_rows

    del operation
    clean = clean_effect(effect)
    action = clean.get("action")
    if clean.get("op") != "move" or type(clean.get(APPLY_FIELD)) is not int:
        raise GameRuleError("Mysterious Stranger action instruction is malformed")
    try:
        item = validate_resolving_trigger(
            host,
            effect,
            actor=actor,
            event=EVENT,
            program_dependencies=program_dependencies,
            dependencies=DEPENDENCIES,
            error="Mysterious Stranger lost its trusted resolving ETB trigger",
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    if action == "exile_one":
        if set(clean) != {"op", APPLY_FIELD, "action", "card"}:
            raise GameRuleError("Mysterious Stranger exile_one instruction is malformed")
        card_ref = clean["card"]
        card = next((c for c in host.state.cards.values() if c.ref == card_ref), None)
        if card is None or card.zone != "graveyard" or not is_instant_or_sorcery_card(host, card):
            return None
        prior_id = card.logical_object_id
        ZoneTransitionOwner(host).move_card(
            card.object_id,
            "exile",
            reason=reason or "Mysterious Stranger graveyard exile",
            semantic_events=True,
            replacement_selections=effect.get("_replacement_selections", ()),
        )
        after = host.state.cards.get(card.object_id)
        if after is not None and after.zone == "exile" and after.logical_object_id != prior_id:
            exiled = list(item.context.get(CONTEXT_EXILED_KEY, ()))
            if after.ref not in exiled:
                exiled.append(after.ref)
            item.context[CONTEXT_EXILED_KEY] = exiled
            return after.ref
        return None

    if action == "create_random_copy":
        if set(clean) != {"op", APPLY_FIELD, "action"}:
            raise GameRuleError("Mysterious Stranger create_random_copy instruction is malformed")
        exiled_refs = tuple(item.context.get(CONTEXT_EXILED_KEY, ()))
        if len(exiled_refs) < 2:
            return None
        choices = []
        by_ref = {}
        for ref in exiled_refs:
            card = next((c for c in host.state.cards.values() if c.ref == ref and c.zone == "exile"), None)
            if card is not None and card.is_card_object:
                choices.append({
                    "object_id": card.object_id,
                    "logical_object_id": card.logical_object_id,
                    "ref": card.ref,
                })
                by_ref[card.ref] = card
        if len(choices) < 2:
            return None
        selected = sample_identity_rows(
            tuple(choices),
            1,
            seed=host.state.config.seed,
            instruction_key=item.ref,
            namespace="mysterious-stranger-random-copy",
            seat=actor,
        )
        chosen_card = by_ref[selected[0]["ref"]]
        copy_card = host.create_card_copy(actor, chosen_card.object_id)
        grant_temporary_cast_permission(
            host,
            card=copy_card,
            grant=TemporaryCastPermissionGrant(
                player=actor,
                duration=ImpulseAccessDuration.END_OF_TURN,
                not_before_turn_sequence=None,
                without_mana_cost=True,
                source=item.ref,
            ),
            reason=reason or "Mysterious Stranger free copy cast",
            exclusive_free_cast=True,
        )
        item.context[CONTEXT_COPY_KEY] = copy_card.ref
        return copy_card.ref

    if action == "cast_copy":
        if set(clean) != {"op", APPLY_FIELD, "action", "copy_ref"}:
            raise GameRuleError("Mysterious Stranger cast_copy instruction is malformed")
        copy_ref = clean["copy_ref"]
        if copy_ref != item.context.get(CONTEXT_COPY_KEY):
            raise GameRuleError("Mysterious Stranger copy ref does not match the created copy")
        copy_card = next((c for c in host.state.cards.values() if c.ref == copy_ref), None)
        if copy_card is None or copy_card.zone != "exile" or not copy_card.is_card_copy:
            return None
        return host.cast_spell(
            actor,
            copy_card.ref,
            from_zone="exile",
            targets=(),
            x_value=0,
        )

    raise GameRuleError(f"Unknown Mysterious Stranger action: {action!r}")
