"""Neutral rules owner for simultaneous per-player graveyard reanimation as black decayed Zombies.

CR 101.4, 608.2c, 613.1d, 613.1e, 613.1f, 702.147:
- "For each player, choose a creature card in that player's graveyard. Put those
  cards onto the battlefield under your control. They're black Zombies in
  addition to their other colors and types and they gain decayed."
- Non-targeting: caster chooses one creature card per player in APNAP order
  during resolution (skipping players whose graveyard has no creature cards).
- All chosen cards enter simultaneously under the caster's control so they see
  each other enter for triggered abilities.
- Persistent ZONE_OBJECT layered effects:
  * Layer 4 (TYPE): add subtype "Zombie" only while the permanent is a creature.
  * Layer 5 (COLOR): add color "B" in addition to other colors.
  * Layer 6 (ABILITY): grant keyword "decayed" (even if not a creature).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import effective_type_line, type_parts
from ..continuous_effect_model import (
    ContinuousEffectDuration,
    ContinuousOperation,
    Layer,
)
from ..continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.card_lookup import card_by_ref_state_strict as _card_by_ref
from ..semantic_runtime.card_type_queries import is_creature_card_checked
from ..semantic_runtime.context import (
    SemanticNodeError,
    shared_require_version_flag,
    shared_resolve_state_player,
)
from ..semantic_runtime.event_logging import log_sink_event as _log_event
from ..semantic_runtime.state_access import resolve_state as _resolve_state
from .p2_common import apnap_order


MECHANIC = "reanimate-each-player-decayed-zombie"
TEMPLATE_ID = "spell-reanimate-each-player-decayed-zombie-v1"
OPERATION = "reanimate_each_player_decayed_zombie"
HANDLER_ID = "choice.reanimate_each_player_decayed_zombie.v1"
EVENT_CODE = "spell.reanimate_each_player_decayed_zombie.resolved"
DECAYED_ANNOTATION = "reanimate_each_player_decayed_zombie_decayed"
SCHEMA_VERSION = 1

DECAYED_CAPABILITY = "combat.trigger.decayed"
DESTINATION_REPLACEMENT_CAPABILITY = "zone.change.destination_replacement"
DEPENDENCIES: tuple[str, ...] = (
    DECAYED_CAPABILITY,
    DESTINATION_REPLACEMENT_CAPABILITY,
)
CORE_MECHANICS: tuple[str, ...] = (
    "cr-101-4",
    "cr-608-2c",
    "cr-613-1d",
    "cr-613-1e",
    "cr-613-1f",
    "cr-702-147",
    MECHANIC,
)
OPS: frozenset[str] = frozenset({OPERATION})


def _card_type_line(host_or_query: Any, card: Any) -> str:
    return effective_type_line(host_or_query, card)


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    return is_creature_card_checked(
        host_or_query,
        card,
        type_line_fn=_card_type_line,
        type_parts_fn=type_parts,
    )


def graveyard_creature_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of all creature cards currently in ``seat``'s graveyard."""
    if hasattr(host_or_query, "objects") and hasattr(host_or_query, "active_seats"):
        return tuple(
            sorted(
                row.ref
                for row in host_or_query.objects(zones=("graveyard",), owner=seat)
                if "creature" in (row.types or ())
            )
        )
    state, player = shared_resolve_state_player(host_or_query, seat, _resolve_state)
    if player is None:
        return ()
    gy = player.zones.get("graveyard")
    if gy is None:
        return ()
    result: list[str] = []
    for oid in gy:
        card = state.cards.get(oid)
        if card is None or card.zone != "graveyard":
            continue
        if is_creature_card(host_or_query, card):
            result.append(card.ref)
    return tuple(result)


def active_players_apnap(host_or_query: Any, caster: str) -> tuple[str, ...]:
    """Return active in-game seats ordered APNAP."""
    if hasattr(host_or_query, "active_seats") and not hasattr(host_or_query, "state") and not hasattr(host_or_query, "players"):
        seats = tuple(host_or_query.active_seats)
        if caster in seats:
            return apnap_order(seats, caster)
        return seats
    state = _resolve_state(host_or_query)
    seats = tuple(getattr(state, "turn_order", ()))
    active_turn = getattr(state, "active_player", caster) or caster
    if active_turn in seats:
        ordered = apnap_order(seats, active_turn)
    elif caster in seats:
        ordered = apnap_order(seats, caster)
    else:
        ordered = tuple(state.players.keys())
    return tuple(
        seat
        for seat in ordered
        if seat in state.players and getattr(state.players[seat], "in_game", True)
    )


@dataclass(frozen=True, slots=True)
class ReanimateEachPlayerDecayedZombieIntent:
    """Simultaneous reanimation of chosen graveyard creature cards as black Zombies with decayed."""

    actor: str
    source_ref: str
    chosen_refs: tuple[str, ...]

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise GameRuleError("ReanimateEachPlayerDecayedZombieIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise GameRuleError("ReanimateEachPlayerDecayedZombieIntent requires a valid source_ref")
        if not isinstance(self.chosen_refs, tuple) or any(
            type(ref) is not str or not ref for ref in self.chosen_refs
        ):
            raise GameRuleError(
                "ReanimateEachPlayerDecayedZombieIntent requires a tuple of valid card refs"
            )


INTENT_TYPES: tuple[type, ...] = (ReanimateEachPlayerDecayedZombieIntent,)


def bind_reanimate_each_player_decayed_zombie_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind per-player graveyard reanimation effect dictionary with controller and source refs."""
    op = raw_effect.get("op")
    if op not in OPS:
        return None
    shared_require_version_flag(raw_effect, "version", op, op_label="op=", repr_op=True)
    controller = getattr(item, "controller", None) or raw_effect.get("_actor")
    if type(controller) is not str or not controller:
        raise SemanticNodeError(f"Missing controller when binding op={op!r}")
    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    bound = dict(raw_effect)
    bound["_actor"] = controller
    bound["player"] = controller
    if source_ref:
        bound.setdefault("_source_ref", source_ref)
    stack_ref = getattr(item, "ref", None)
    if stack_ref:
        bound.setdefault("_stack_ref", stack_ref)
    return bound


def execute_reanimate_each_player_decayed_zombie_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    """Move all chosen graveyard creature cards simultaneously as black decayed Zombies."""
    if not isinstance(intent, ReanimateEachPlayerDecayedZombieIntent):
        raise SemanticNodeError(
            f"Unsupported reanimate-decayed-zombie intent: {type(intent).__name__}"
        )
    from ..zone_transition_model import ZoneTransitionKind
    from ..zone_transitions import ZoneTransitionOwner

    state = sink.state
    to_move: list[Any] = []
    seen_oids: set[str] = set()
    for ref in intent.chosen_refs:
        card = _card_by_ref(sink, ref)
        if card is None or card.zone != "graveyard":
            continue
        if card.object_id in seen_oids:
            continue
        if not is_creature_card(sink, card):
            continue
        seen_oids.add(card.object_id)
        to_move.append(card)

    if not to_move:
        details = {
            "outcome": "none_moved",
            "source_ref": intent.source_ref,
            "reanimated_refs": (),
        }
        _log_event(
            sink,
            intent.actor,
            EVENT_CODE,
            "No creature cards put onto the battlefield.",
            details,
        )
        return intent.actor, details

    moves = [(card.object_id, "battlefield") for card in to_move]
    transition_kinds = {card.object_id: ZoneTransitionKind.ORDINARY for card in to_move}
    controllers = {card.object_id: intent.actor for card in to_move}

    ZoneTransitionOwner(sink).move_cards_simultaneously(
        moves,
        reason=MECHANIC,
        transition_kinds=transition_kinds,
        destination_controllers=controllers,
    )

    reanimated_cards: list[Any] = []
    reanimated_refs: list[str] = []
    for old_card in to_move:
        live = _card_by_ref(sink, old_card.ref)
        if live is None:
            live = next(
                (
                    c
                    for c in state.cards.values()
                    if c.zone == "battlefield"
                    and getattr(c, "logical_object_id", None)
                    == getattr(old_card, "logical_object_id", None)
                ),
                None,
            )
        if live is not None and live.zone == "battlefield":
            reanimated_cards.append(live)
            reanimated_refs.append(live.ref)

    if reanimated_cards:
        effect_source = ResolutionEffectSource(stack_ref=intent.source_ref)

        # Layer 4: Zombie in addition to other types (only while a creature).
        create_resolution_continuous_effect(
            sink,
            source=effect_source,
            targets=reanimated_cards,
            layer=Layer.TYPE,
            sublayer="4",
            operations=(ContinuousOperation(op="add_types", value=("Zombie",)),),
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            required_types=("creature",),
        )
        # Layer 5: black in addition to other colors.
        create_resolution_continuous_effect(
            sink,
            source=effect_source,
            targets=reanimated_cards,
            layer=Layer.COLOR,
            sublayer="5",
            operations=(ContinuousOperation(op="add_colors", value=("B",)),),
            duration=ContinuousEffectDuration.ZONE_OBJECT,
        )
        # Layer 6: gain decayed (CR 702.147: can't block + sacrifice at end of combat after attacking).
        create_resolution_continuous_effect(
            sink,
            source=effect_source,
            targets=reanimated_cards,
            layer=Layer.ABILITY,
            sublayer="6",
            operations=(ContinuousOperation(op="add_ability", value="decayed"),),
            duration=ContinuousEffectDuration.ZONE_OBJECT,
        )

        if not isinstance(getattr(state, "annotations", None), list):
            state.annotations = list(getattr(state, "annotations", ()))
        for card in reanimated_cards:
            state.annotations.append(
                {
                    "kind": DECAYED_ANNOTATION,
                    "source_ref": intent.source_ref,
                    "card_ref": card.ref,
                    "object_id": card.object_id,
                    "controller": intent.actor,
                }
            )

    details = {
        "outcome": "reanimated",
        "source_ref": intent.source_ref,
        "reanimated_refs": tuple(reanimated_refs),
        "count": len(reanimated_refs),
    }
    _log_event(
        sink,
        intent.actor,
        EVENT_CODE,
        (
            f"Put {len(reanimated_refs)} creature card(s) onto the battlefield "
            f"under {intent.actor}'s control as black Zombies with decayed."
        ),
        details,
    )
    return intent.actor, details


def _extract_choice_state(
    effect: Mapping[str, Any],
    query: Any,
) -> tuple[str, str, tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    actor = effect.get("_actor") or effect.get("player")
    if type(actor) is not str or not actor:
        raise SemanticChoiceError("reanimate_each_player_decayed_zombie requires a valid controller")
    source_ref = effect.get("_source_ref") or effect.get("_stack_ref") or MECHANIC
    raw_order = effect.get("_order")
    if raw_order is None:
        order = active_players_apnap(query, actor)
    else:
        if not isinstance(raw_order, (list, tuple)) or any(
            type(seat) is not str or not seat for seat in raw_order
        ):
            raise SemanticChoiceError("reanimate_each_player_decayed_zombie player order is malformed")
        order = tuple(raw_order)
    raw_processed = effect.get("_processed", ())
    raw_chosen = effect.get("_chosen_refs", ())
    if not isinstance(raw_processed, (list, tuple)) or not isinstance(raw_chosen, (list, tuple)):
        raise SemanticChoiceError(
            "reanimate_each_player_decayed_zombie continuation state is malformed"
        )
    return (
        actor,
        str(source_ref),
        order,
        tuple(str(s) for s in raw_processed),
        tuple(str(r) for r in raw_chosen),
    )


def _has_future_candidates(query: Any, order: tuple[str, ...], processed: set[str]) -> bool:
    for seat in order:
        if seat in processed:
            continue
        if graveyard_creature_refs(query, seat):
            return True
    return False


@dataclass(frozen=True, slots=True)
class ReanimateEachPlayerDecayedZombieChoiceHandler:
    """Semantic choice handler selecting one creature card per player's graveyard in APNAP order."""

    operation: str = OPERATION
    handler_id: str = HANDLER_ID
    schema_version: int = SCHEMA_VERSION
    rule_references: tuple[str, ...] = ("101.4", "608.2c", "613.1d", "613.1e", "613.1f", "702.147")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "version",
        "player",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_order",
        "_processed",
        "_chosen_refs",
        "_current_seat",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "current_player",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ReanimateEachPlayerDecayedZombieIntent",)
    replay_fixture: str = MECHANIC
    test_modules: tuple[str, ...] = ("tests.test_choose_and_reanimate_spells_e2e",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        from ..semantic_choices.model import (
            ObjectChoice,
            SemanticChoiceError,
            automatic_preparation,
            requested_preparation,
        )
        if effect.get("version") != SCHEMA_VERSION:
            raise SemanticChoiceError(
                f"reanimate_each_player_decayed_zombie requires version == {SCHEMA_VERSION}"
            )
        actor, source_ref, order, processed, chosen = _extract_choice_state(effect, context.query)
        processed_set = set(processed)
        new_processed = list(processed)

        for seat in order:
            if seat in processed_set:
                continue
            candidates = graveyard_creature_refs(context.query, seat)
            if not candidates:
                new_processed.append(seat)
                processed_set.add(seat)
                continue
            cont = dict(effect)
            cont["_actor"] = actor
            cont["_source_ref"] = source_ref
            cont["_order"] = order
            cont["_processed"] = tuple(new_processed)
            cont["_chosen_refs"] = chosen
            cont["_current_seat"] = seat
            return requested_preparation(
                prompt=(
                    f"Choose a creature card in {seat}'s graveyard to put onto the "
                    "battlefield under your control."
                ),
                choice=ObjectChoice(
                    field_name="card_ref",
                    legal_refs=candidates,
                    zones=("graveyard",),
                ),
                public_context=FrozenMap(
                    {
                        "current_player": seat,
                        "source_ref": source_ref,
                    }
                ),
                continuation_effect=FrozenMap(cont),
            )

        return automatic_preparation(
            continuation_effect=None,
            reason="No creature cards in any player's graveyard.",
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        from ..semantic_choices.model import (
            SemanticChoiceCompletion,
            SemanticChoiceError,
            intent_completion,
        )
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        actor, source_ref, order, processed, chosen = _extract_choice_state(effect, query)
        current_seat = effect.get("_current_seat")
        if type(current_seat) is not str or not current_seat:
            raise SemanticChoiceError(
                "reanimate_each_player_decayed_zombie continuation missing _current_seat"
            )

        raw_sel = response.get("card_ref")
        if isinstance(raw_sel, (list, tuple)):
            if len(raw_sel) != 1 or type(raw_sel[0]) is not str:
                raise SemanticChoiceError(
                    "reanimate_each_player_decayed_zombie expects exactly one card_ref"
                )
            selected = raw_sel[0]
        elif type(raw_sel) is str:
            selected = raw_sel
        else:
            raise SemanticChoiceError(
                "reanimate_each_player_decayed_zombie response missing card_ref"
            )

        legal = set(graveyard_creature_refs(query, current_seat))
        if selected not in legal:
            raise SemanticChoiceError(
                f"Selected card {selected!r} is not a creature card in {current_seat}'s graveyard"
            )

        next_processed = (*processed, current_seat)
        next_chosen = (*chosen, selected)
        if not _has_future_candidates(query, order, set(next_processed)):
            return intent_completion(
                intent=ReanimateEachPlayerDecayedZombieIntent(
                    actor=actor,
                    source_ref=source_ref,
                    chosen_refs=next_chosen,
                )
            )

        next_effect = {
            "op": OPERATION,
            "version": SCHEMA_VERSION,
            "player": actor,
            "_actor": actor,
            "_source_ref": source_ref,
            "_order": order,
            "_processed": next_processed,
            "_chosen_refs": next_chosen,
        }
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap(next_effect),))


CHOICE_HANDLERS: tuple[Any, ...] = (ReanimateEachPlayerDecayedZombieChoiceHandler(),)

__all__ = [
    "CHOICE_HANDLERS",
    "CORE_MECHANICS",
    "DECAYED_ANNOTATION",
    "DECAYED_CAPABILITY",
    "DEPENDENCIES",
    "DESTINATION_REPLACEMENT_CAPABILITY",
    "EVENT_CODE",
    "HANDLER_ID",
    "INTENT_TYPES",
    "MECHANIC",
    "OPERATION",
    "OPS",
    "SCHEMA_VERSION",
    "TEMPLATE_ID",
    "ReanimateEachPlayerDecayedZombieChoiceHandler",
    "ReanimateEachPlayerDecayedZombieIntent",
    "active_players_apnap",
    "bind_reanimate_each_player_decayed_zombie_effect",
    "execute_reanimate_each_player_decayed_zombie_intent",
    "graveyard_creature_refs",
    "is_creature_card",
]
