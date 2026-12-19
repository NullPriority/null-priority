from __future__ import annotations

"""Winota, Joiner of Forces — non-Human attack trigger with top-6 Human attacking entry
and end-of-turn indestructible grant (CR 508.4 / CR 611.2a / CR 613.1f / CR 701.20).
"""

from collections.abc import Mapping
import re
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
from ..continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from .attacking_card_entry import AttackingEntryRecipient, _current_destination, _entry_side

WINOTA_CAPABILITY = "library.select.top_attacking_indestructible"
WINOTA_TEMPLATE_ID = "winota-top6-human-attacking-indestructible-v1"
WINOTA_VERSION = 51
WINOTA_LOOK_COUNT = 6

_WINOTA_CLAUSE = re.compile(
    r"^Whenever a non-Human creature you control attacks, look at the top six cards of "
    r"your library\. You may put a Human creature card from among them onto the battlefield "
    r"tapped and attacking\. It gains indestructible until end of turn\. Put the rest of the "
    r"cards on the bottom of your library in a random order\.?$",
    re.IGNORECASE,
)


def winota_human_predicate() -> dict[str, Any]:
    return ObjectQuerySpec(
        zones=("library",),
        types_all=("creature",),
        subtypes_all=("human",),
    ).to_dict()


def winota_effect(*, player: str = "$controller") -> dict[str, Any]:
    return {
        "op": "fixed_library_selection",
        "schema_version": WINOTA_VERSION,
        "player": player,
        "look_count": WINOTA_LOOK_COUNT,
        "public_reveal": False,
        "selected_reveal": True,
        "selection_policy": "up_to_matching",
        "minimum": 0,
        "maximum": 1,
        "predicate_groups": [[winota_human_predicate()]],
        "remainder_destination": "library_bottom",
        "remainder_order": "random",
        "selected_destination": "battlefield",
        "entry_tapped": True,
        "attacking_entry": True,
        "indestructible_eot": True,
    }


def validate_winota_effect(effect: Mapping[str, Any]) -> None:
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or type(raw.get("schema_version")) is not int
        or raw != winota_effect(player=raw.get("player", "$controller"))
    ):
        raise ValueError("Winota library selection requires its exact closed top-6 Human attacking shape")


def winota_condition() -> dict[str, Any]:
    from ..qualified_attack_model import ATTACK_FACT_PREFIX

    return {
        "all": [
            {"field": ATTACK_FACT_PREFIX + "version", "op": "eq", "value": 1},
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"not": {"field": ATTACK_FACT_PREFIX + "subtypes", "op": "contains_any", "value": ["human"]}},
        ]
    }


def winota_trigger_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: Any,
    capability_registry: Any,
    capability_profile: str,
    residuals: list[Any],
):
    if _WINOTA_CLAUSE.fullmatch(material_line.strip()) is None:
        return None
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleNode, append_residual

    from ..qualified_attack_model import QUALIFIED_ATTACK_CAPABILITY

    needs = (
        "trigger.event.normalized_public_action",
        "trigger.placement.apnap",
        QUALIFIED_ATTACK_CAPABILITY,
        "library.select.fixed_controller",
        "library.select.battlefield_controller",
        "combat.entry.selected_card_attacking",
        WINOTA_CAPABILITY,
    )
    gate = explicit_capabilities_gate(
        needs,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blocked = (
        (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=line,
                span=span,
                reason="Top-6 Human tapped-and-attacking indestructible entry requires its dedicated capability",
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )
    closure = gate.closure
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event="creature.attacks",
        event_condition=winota_condition(),
        lowerable=True,
        exact=not blocked,
        template_id=WINOTA_TEMPLATE_ID,
        effects=(winota_effect(),),
        mechanics=("cr-603-handling-triggered-abilities", "cr-508-declare-attackers-step", "cr-701-20-look-at"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def winota_attack_recipients(host: Any, actor: str, rows: Any) -> tuple[str, ...]:
    del rows
    sides = _entry_side(host, actor)
    if sides is None:
        return ()
    defenders = sides.reachable_defenders(host, actor)
    permanents = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        types = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0]
        if ("planeswalker" in types or "battle" in types) and _current_destination(
            host, actor, defenders, AttackingEntryRecipient(card.ref, card.logical_object_id)
        ) is not None:
            permanents.append(card.ref)
    return (*defenders, *sorted(permanents))


def resolve_winota_entry_recipient(host: Any, actor: str, target_ref: str) -> AttackingEntryRecipient:
    if target_ref in host.state.players:
        return AttackingEntryRecipient(target_ref, None)
    card = host._resolve_object(actor, target_ref, zones={"battlefield"}, owned_only=False)
    return AttackingEntryRecipient(card.ref, card.logical_object_id)


def grant_winota_indestructible_eot(host: Any, source_stack_ref: str, moved: Any, looked: Any) -> None:
    original = {identity.object_id: identity.logical_object_id for identity in looked}
    entered = tuple(
        card
        for card in moved
        if card.zone == "battlefield" and original.get(card.object_id) != card.logical_object_id
    )
    if not entered:
        return
    effect = create_resolution_continuous_effect(
        host,
        source=ResolutionEffectSource(source_stack_ref),
        targets=entered,
        layer=Layer.ABILITY,
        sublayer="6",
        operations=(ContinuousOperation("add_ability", "Indestructible"),),
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
    )
    if effect is None:
        from .library_selection import LibrarySelectionError

        raise LibrarySelectionError("Winota indestructible grant requires continuous-effect state")


def prepare_winota_selection(effect: Mapping[str, Any], context: Any):
    from ..object_query import object_matches_query
    from ..semantic_choices.model import (
        AutoContinue,
        ScalarChoice,
        SemanticChoiceError,
        SemanticChoicePreparation,
        SemanticChoiceRequest,
    )
    from ..semantic_runtime.intents import LibrarySelectionIntent, RevealLibraryCardsIntent
    from .library_selection import LibrarySelectionArrangement, LibrarySelectionObjectIdentity

    actor = context.actor
    if actor != context.stack_controller:
        raise SemanticChoiceError("Winota library selection belongs to its resolving controller")
    try:
        validate_winota_effect(effect)
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    refs = context.query.library_refs(actor, top_first=True)[:WINOTA_LOOK_COUNT]
    rows = tuple(context.query.object(ref, zones=("library",)) for ref in refs)
    if any(row is None or row.owner != actor or not row.physical_card for row in rows):
        raise SemanticChoiceError("Winota library selection requires controller's physical top cards")
    identities = tuple(
        LibrarySelectionObjectIdentity(row.object_id, row.logical_object_id, row.ref) for row in rows
    )
    human_spec = ObjectQuerySpec.from_dict(winota_human_predicate())
    eligible = tuple(row.ref for row in rows if object_matches_query(row, human_spec))
    recipients = tuple(context.query.choice_candidate_refs())
    prep_intents = (
        (
            RevealLibraryCardsIntent(
                actor=actor,
                player=actor,
                viewer=actor,
                refs_top_first=refs,
                reason=context.stack_label,
                public=False,
            ),
        )
        if refs
        else ()
    )
    if not refs or not eligible or not recipients:
        if not refs:
            return SemanticChoicePreparation(
                None, FrozenMap(effect), auto_continue=AutoContinue("Library is empty")
            )
        arrangement = LibrarySelectionArrangement(
            looked=identities,
            selected_refs=(),
            remainder_refs=refs,
            selected_destination="battlefield",
            entry_tapped=True,
            remainder_destination="library_bottom",
            remainder_order="random",
        )
        return SemanticChoicePreparation(
            None,
            FrozenMap(effect),
            auto_continue=AutoContinue("No eligible Human or attack target; randomize remainder"),
            preparation_intents=(
                *prep_intents,
                LibrarySelectionIntent(
                    actor=actor,
                    player=actor,
                    arrangement=arrangement,
                    reason=context.stack_label,
                    source_stack_ref=context.stack_ref,
                    looked_are_public=False,
                    selected_are_public=False,
                ),
            ),
        )
    options = ("decline", *(f"{ref}@{target}" for ref in eligible for target in recipients))
    continuation = FrozenMap(
        {
            **dict(effect),
            "_choice_actor": actor,
            "_looked_objects": [identity.to_dict() for identity in identities],
            "_eligible_groups": [list(eligible)],
            "_winota_recipients": list(recipients),
            "_stack_label": context.stack_label,
            "_stack_ref": context.stack_ref,
        }
    )
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt=(
                "You may put a Human creature card from the top six cards of your library "
                "onto the battlefield tapped and attacking a defending player, planeswalker, or battle."
            ),
            choice=ScalarChoice(field_name="winota_choice", legal_values=options),
            public_context=FrozenMap({"looked_count": len(refs)}),
        ),
        continuation_effect=continuation,
        preparation_intents=prep_intents,
    )


def complete_winota_selection(continuation: Any, response: Mapping[str, Any], query: Any):
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError
    from ..semantic_runtime.intents import LibrarySelectionIntent
    from .library_selection import LibrarySelectionArrangement, LibrarySelectionObjectIdentity

    effect = continuation.effect
    actor = str(effect["_choice_actor"])
    raw = response.get("winota_choice")
    if type(raw) is not str:
        raise SemanticChoiceError("Choose a Human creature and defending recipient or decline")
    looked = tuple(LibrarySelectionObjectIdentity.from_dict(v) for v in effect["_looked_objects"])
    refs = tuple(item.ref for item in looked)
    eligible = set(effect["_eligible_groups"][0])
    recipients = set(effect["_winota_recipients"])
    if raw == "decline":
        selected: tuple[str, ...] = ()
        attack_target = None
    else:
        parts = raw.split("@", 1)
        if len(parts) != 2 or parts[0] not in eligible or parts[1] not in recipients:
            raise SemanticChoiceError("Selected Human creature or defending recipient is invalid")
        selected = (parts[0],)
        attack_target = parts[1]
    remainder = tuple(ref for ref in refs if ref not in selected)
    arrangement = LibrarySelectionArrangement(
        looked=looked,
        selected_refs=selected,
        remainder_refs=remainder,
        selected_destination="battlefield",
        entry_tapped=True,
        remainder_destination="library_bottom",
        remainder_order="random",
    )
    return SemanticChoiceCompletion(
        intents=(
            LibrarySelectionIntent(
                actor=actor,
                player=actor,
                arrangement=arrangement,
                reason=str(effect["_stack_label"]),
                source_stack_ref=str(effect["_stack_ref"]),
                looked_are_public=False,
                selected_are_public=bool(selected),
                attacking_entry_target=attack_target,
            ),
        )
    )


__all__ = [
    "WINOTA_CAPABILITY",
    "WINOTA_LOOK_COUNT",
    "WINOTA_TEMPLATE_ID",
    "WINOTA_VERSION",
    "complete_winota_selection",
    "grant_winota_indestructible_eot",
    "prepare_winota_selection",
    "resolve_winota_entry_recipient",
    "validate_winota_effect",
    "winota_attack_recipients",
    "winota_condition",
    "winota_effect",
    "winota_human_predicate",
    "winota_trigger_node",
]
