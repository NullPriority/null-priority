"""Consolidated P2 Stage B runtime module: draw_library_03_runtime.

Bundles: p2_b2_21_runtime, p2_b4_03_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
import copy

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from .semantic_runtime_helpers_02 import shared_program_has_op_458e1482 as _program_has_op
from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


# === p2_b2_21_runtime ===
# ---------------------------------------------------------------------------
# Constants & metadata
# ---------------------------------------------------------------------------

LEELA_NAME = "Leela, Sevateem Warrior"
LEELA_ORACLE_ID = "4ae972ea-d5d8-4064-9d91-5b2040d7dcbf"
LEELA_TEMPLATE_ID = "p2-b2-21-leela-extra-draw-counter-v1"
LEELA_CAPABILITY = "trigger.leela.opponent_extra_draw_counter"
LEELA_OP = "p2_b2_21_leela_add_counter"
LEELA_HANDLER_ID = "p2.b2_21.leela-extra-draw-counter.v1"
LEELA_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_card_draw",
    "trigger.placement.apnap",
)

NYSSA_NAME = "Nyssa of Traken"
NYSSA_ORACLE_ID = "07802bd6-29ca-40c5-beba-c2baf7a92555"
NYSSA_TEMPLATE_ID = "p2-b2-21-nyssa-sonic-booster-v1"
NYSSA_CAPABILITY = "trigger.nyssa.sonic_booster_artifact_sacrifice_reflexive"
NYSSA_SACRIFICE_OP = "p2_b2_21_nyssa_sonic_booster_sac"
NYSSA_CHOOSE_TARGETS_OP = "p2_b2_21_nyssa_sonic_booster_choose_targets"
NYSSA_REFLEXIVE_OP = "p2_b2_21_nyssa_sonic_booster_reflexive"
NYSSA_SACRIFICE_HANDLER_ID = "choice.p2_b2_21.nyssa-sacrifice-artifacts.v1"
NYSSA_CHOOSE_TARGETS_HANDLER_ID = "choice.p2_b2_21.nyssa-reflexive-targets.v1"
NYSSA_REFLEXIVE_HANDLER_ID = "p2.b2_21.nyssa-reflexive-resolve.v1"
NYSSA_SACRIFICED_COUNT_CONTEXT = "nyssa_sacrificed_count"
NYSSA_SACRIFICED_REFS_CONTEXT = "nyssa_sacrificed_refs"
NYSSA_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_public_action",
    "trigger.reflexive.selected_sacrifice",
    "permanent.tap.effect",
    "zone.draw.library_to_hand",
    "target.revalidate_resolution",
    "trigger.placement.apnap",
)

PERI_BROWN_NAME = "Peri Brown"
PERI_BROWN_ORACLE_ID = "2fadf4aa-1b7e-4e72-ad20-809a59ddccf8"
PERI_BROWN_TEMPLATE_ID = "p2-b2-21-peri-brown-historic-convoke-v1"
PERI_BROWN_CAPABILITY = "continuous.grant.first_historic_spell_convoke"
PERI_BROWN_OP = "p2_b2_21_peri_brown_historic_convoke"
PERI_BROWN_HANDLER_ID = "p2.b2_21.peri-brown-historic-convoke.v1"
HISTORIC_CAST_TURN_FIELD = "p2_b2_21_historic_spell_cast_turn"
HISTORIC_CAST_COUNT_FIELD = "p2_b2_21_historic_spell_cast_count"
PERI_BROWN_RUNTIME_DEPS: tuple[str, ...] = (
    "casting.payment.convoke",
    "trigger.event.normalized_spell_cast",
)

P2_B2_21_CAPABILITIES: tuple[str, ...] = (
    LEELA_CAPABILITY,
    NYSSA_CAPABILITY,
    PERI_BROWN_CAPABILITY,
)

P2_B2_21_ORACLE_IDS: dict[str, str] = {
    LEELA_NAME: LEELA_ORACLE_ID,
    NYSSA_NAME: NYSSA_ORACLE_ID,
    PERI_BROWN_NAME: PERI_BROWN_ORACLE_ID,
}

P2_B2_21_OPS: frozenset[str] = frozenset({
    LEELA_OP,
    NYSSA_SACRIFICE_OP,
    NYSSA_CHOOSE_TARGETS_OP,
    NYSSA_REFLEXIVE_OP,
    PERI_BROWN_OP,
})

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _require_resolving_item(sink: Any, stack_ref: str, actor: str, label: str) -> Any:
    item = next(
        (
            entry
            for entry in reversed(sink.state.stack)
            if entry.ref == stack_ref
            and entry.controller == actor
            and entry.context.get("currently_resolving") is True
        ),
        None,
    )
    if item is None:
        raise SemanticNodeError(f"{label} requires its current resolving stack item")
    return item




def _card_has_lost_all_abilities(host: Any, card: Any) -> bool:
    if not getattr(host.state, "continuous_effects", None):
        return False
    try:
        eff = host._effective_card_data(card)
    except Exception:
        return False
    return isinstance(eff, Mapping) and eff.get("abilities_removed") is True


def _card_has_battlefield_op(host: Any, card: Any, op: str) -> bool:
    if (
        card is None
        or card.zone != "battlefield"
        or getattr(card, "phased_out", False)
        or getattr(card, "face_down", False)
    ):
        return False
    if _card_has_lost_all_abilities(host, card):
        return False
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return False
    effective = getattr(host, "_effective_card_data", None)
    data = effective(card) if callable(effective) else None
    oracle_id = (data or {}).get("oracle_id") or getattr(card, "oracle_id", None)
    copy_overrides = (card.annotations or {}).get("copy_overrides")
    if isinstance(copy_overrides, Mapping) and copy_overrides.get("oracle_id"):
        oracle_id = copy_overrides["oracle_id"]
    if not oracle_id:
        return False
    for program in semantics.programs_for_oracle(str(oracle_id)):
        if (
            getattr(program, "active_zone", None) == "battlefield"
            and _program_has_op(program, op)
            and host.semantic_program_is_current_trusted(program)
        ):
            return True
    return False


def _effective_type_parts_safe(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    if hasattr(host, "_effective_type_parts"):
        try:
            card_types, subtypes, supertypes = host._effective_type_parts(card)
            return (
                {str(v).casefold() for v in card_types},
                {str(v).casefold() for v in subtypes},
                {str(v).casefold() for v in supertypes},
            )
        except Exception:
            pass
    type_line = ""
    if callable(getattr(host, "_effective_card_data", None)):
        try:
            type_line = str((host._effective_card_data(card) or {}).get("type_line") or "")
        except Exception:
            type_line = ""
    if not type_line and hasattr(host, "card_record"):
        try:
            rec = host.card_record(card)
            type_line = str(getattr(rec, "type_line", "") or "")
        except Exception:
            type_line = ""
    if not type_line:
        init = getattr(card, "initial_identity", None)
        type_line = str(getattr(init, "type_line", "") or "")
    from ..characteristic_evaluation import type_parts

    card_types, subtypes, supertypes = type_parts(type_line)
    return (
        {str(v).casefold() for v in card_types},
        {str(v).casefold() for v in subtypes},
        {str(v).casefold() for v in supertypes},
    )


def _effective_keywords_lower(host: Any, card: Any) -> set[str]:
    result: set[str] = set()
    if callable(getattr(host, "_effective_card_data", None)):
        try:
            eff = host._effective_card_data(card) or {}
            for kw in eff.get("keywords") or ():
                result.add(str(kw).casefold())
        except Exception:
            pass
    for kw in getattr(card, "temporary_keywords", ()) or ():
        result.add(str(kw).casefold())
    return result


def is_artifact_permanent(host: Any, card: Any) -> bool:
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    card_types, _subtypes, _supertypes = _effective_type_parts_safe(host, card)
    return "artifact" in card_types


def is_creature_permanent(host: Any, card: Any) -> bool:
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    card_types, _subtypes, _supertypes = _effective_type_parts_safe(host, card)
    return "creature" in card_types


def is_creature_targetable_by(host: Any, card: Any, actor: str) -> bool:
    """Return True iff ``card`` is a legal target creature for ``actor``."""
    if not is_creature_permanent(host, card):
        return False
    keywords = _effective_keywords_lower(host, card)
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and card.controller != actor:
        return False
    return True


def nyssa_legal_artifact_refs(query_or_host: Any, controller: str) -> tuple[str, ...]:
    """Return sorted battlefield artifact refs controlled by ``controller``."""
    state = query_or_host.state
    refs: list[str] = []
    for card in state.cards.values():
        if card.zone == "battlefield" and not getattr(card, "phased_out", False) and card.controller == controller:
            if is_artifact_permanent(query_or_host, card):
                refs.append(card.ref)
    refs.sort()
    return tuple(refs)


def nyssa_legal_creature_target_refs(query_or_host: Any, actor: str) -> tuple[str, ...]:
    """Return sorted legal creature target refs on the battlefield for ``actor``."""
    state = query_or_host.state
    refs: list[str] = []
    for card in state.cards.values():
        if card.zone == "battlefield" and not getattr(card, "phased_out", False):
            if is_creature_targetable_by(query_or_host, card, actor):
                refs.append(card.ref)
    refs.sort()
    return tuple(refs)


# ---------------------------------------------------------------------------
# 1. Leela, Sevateem Warrior — extra opponent draw -> +1/+1 counter on Leela
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LeelaAddCounterIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    count: int = 1
    reason: str = "Leela, Sevateem Warrior"

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Leela intent requires a nonempty actor seat")
        if type(self.stack_ref) is not str or not self.stack_ref:
            raise SemanticNodeError("Leela intent requires its resolving stack ref")
        if type(self.count) is not int or self.count < 1:
            raise SemanticNodeError("Leela counter count must be a positive integer")


def bind_leela_add_counter_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    bound = dict(raw_effect)
    src_obj_id = str(getattr(item, "source_object_id", "") or "")
    bound["_source_object_id"] = src_obj_id
    src_logical = str(item.context.get("source_logical_object_id") or "")
    if not src_logical and src_obj_id:
        src_card = host.state.cards.get(src_obj_id)
        if src_card is not None:
            src_logical = src_card.logical_object_id
    bound["_source_logical_object_id"] = src_logical
    return bound


def execute_leela_add_counter_intent(
    sink: Any,
    intent: LeelaAddCounterIntent,
) -> dict[str, Any]:
    from ..counter_state import CounterChange, commit_counter_changes, plan_counter_changes

    _require_resolving_item(sink, intent.stack_ref, intent.actor, label=LEELA_NAME)
    if not intent.source_object_id or not intent.source_logical_object_id:
        return {"counter_added": False, "count": 0}
    card = sink.state.cards.get(intent.source_object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or getattr(card, "phased_out", False)
        or card.logical_object_id != intent.source_logical_object_id
    ):
        sink._log(
            intent.actor,
            "counter.skipped",
            f"{LEELA_NAME} is no longer on the battlefield; no +1/+1 counter placed.",
            {"source_object_id": intent.source_object_id, "stack": intent.stack_ref},
            importance=2,
        )
        return {"counter_added": False, "count": 0}
    commit_counter_changes(
        sink,
        plan_counter_changes(
            sink,
            [
                CounterChange(
                    "permanent",
                    card.object_id,
                    "+1/+1",
                    intent.count,
                    expected_zone="battlefield",
                    expected_logical_object_id=card.logical_object_id,
                )
            ],
        ),
    )
    return {"counter_added": True, "count": intent.count, "card": card.ref}


@dataclass(frozen=True, slots=True)
class LeelaExtraDrawCounterHandler:
    operation: str = LEELA_OP
    handler_id: str = LEELA_HANDLER_ID
    schema_version: int = 1
    family: str = "counter.placement"
    rule_references: tuple[str, ...] = ("121.1", "121.4", "122.1a", "504.1", "603.2")
    capability_dependencies: tuple[str, ...] = LEELA_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Leela trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        count = int(effect.get("count", 1))
        intent = LeelaAddCounterIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=str(effect.get("_source_object_id") or context.source.object_id or ""),
            source_logical_object_id=str(
                effect.get("_source_logical_object_id") or context.source.logical_object_id or ""
            ),
            count=count,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


# ---------------------------------------------------------------------------
# 2. Nyssa of Traken — Sonic Booster (sac any number of artifacts -> reflexive)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NyssaSacrificeArtifactsIntent:
    actor: str
    stack_ref: str
    artifact_refs: tuple[str, ...]
    expected_logical_ids: tuple[tuple[str, str], ...]
    reason: str = "Nyssa of Traken Sonic Booster"

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Nyssa sacrifice intent requires a nonempty actor seat")
        if type(self.stack_ref) is not str or not self.stack_ref:
            raise SemanticNodeError("Nyssa sacrifice intent requires its resolving stack ref")
        if len(set(self.artifact_refs)) != len(self.artifact_refs):
            raise SemanticNodeError("Nyssa sacrifice artifact refs must be distinct")


@dataclass(frozen=True, slots=True)
class NyssaEnqueueReflexiveIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    sacrificed_count: int
    target_refs: tuple[str, ...]
    target_logical_ids: tuple[tuple[str, str], ...]
    reason: str = "Nyssa of Traken Sonic Booster"

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Nyssa reflexive enqueue intent requires a nonempty actor")
        if type(self.stack_ref) is not str or not self.stack_ref:
            raise SemanticNodeError("Nyssa reflexive enqueue intent requires its resolving stack ref")
        if type(self.sacrificed_count) is not int or self.sacrificed_count < 0:
            raise SemanticNodeError("Nyssa sacrificed count must be a nonnegative integer")
        if len(set(self.target_refs)) != len(self.target_refs):
            raise SemanticNodeError("Nyssa reflexive target refs must be distinct")
        if len(self.target_refs) > self.sacrificed_count:
            raise SemanticNodeError("Nyssa reflexive targets cannot exceed artifacts sacrificed")


@dataclass(frozen=True, slots=True)
class NyssaReflexiveResolveIntent:
    actor: str
    stack_ref: str
    sacrificed_count: int
    had_targets: bool
    target_refs: tuple[str, ...]
    target_logical_ids: tuple[tuple[str, str], ...]
    reason: str = "Nyssa of Traken Sonic Booster"

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Nyssa reflexive resolve intent requires a nonempty actor")
        if type(self.stack_ref) is not str or not self.stack_ref:
            raise SemanticNodeError("Nyssa reflexive resolve intent requires its resolving stack ref")
        if type(self.sacrificed_count) is not int or self.sacrificed_count < 1:
            raise SemanticNodeError("Nyssa reflexive resolve count must be positive")


def bind_nyssa_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    op = raw_effect.get("op")
    bound = dict(raw_effect)
    bound["player"] = item.controller
    src_obj_id = str(getattr(item, "source_object_id", "") or "")
    bound["_source_object_id"] = src_obj_id
    src_logical = str(item.context.get("source_logical_object_id") or "")
    if not src_logical and src_obj_id:
        src_card = host.state.cards.get(src_obj_id)
        if src_card is not None:
            src_logical = src_card.logical_object_id
    bound["_source_logical_object_id"] = src_logical
    if op == NYSSA_SACRIFICE_OP:
        legal_artifacts = list(nyssa_legal_artifact_refs(host, item.controller))
        bound["_legal_artifacts"] = legal_artifacts
        bound["_artifact_logical_ids"] = {
            c.ref: str(c.logical_object_id)
            for c in host.state.cards.values()
            if c.ref in legal_artifacts
        }
    elif op == NYSSA_CHOOSE_TARGETS_OP:
        count = int(item.context.get(NYSSA_SACRIFICED_COUNT_CONTEXT, 0))
        bound[NYSSA_SACRIFICED_COUNT_CONTEXT] = count
        legal_targets = list(nyssa_legal_creature_target_refs(host, item.controller)) if count > 0 else []
        bound["_legal_targets"] = legal_targets
        bound["_target_logical_ids"] = {
            c.ref: str(c.logical_object_id)
            for c in host.state.cards.values()
            if c.ref in legal_targets
        }
    return bound


def execute_nyssa_sacrifice_artifacts_intent(
    sink: Any,
    intent: NyssaSacrificeArtifactsIntent,
) -> dict[str, Any]:
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    item = _require_resolving_item(sink, intent.stack_ref, intent.actor, label=NYSSA_NAME)
    expected_by_ref = dict(intent.expected_logical_ids)
    sacrificed_refs: list[str] = []
    owner = ZoneTransitionOwner(sink)
    for ref in intent.artifact_refs:
        card = next(
            (
                c
                for c in sink.state.cards.values()
                if c.ref == ref
                and c.zone == "battlefield"
                and not getattr(c, "phased_out", False)
                and c.controller == intent.actor
                and (ref not in expected_by_ref or c.logical_object_id == expected_by_ref[ref])
                and is_artifact_permanent(sink, c)
            ),
            None,
        )
        if card is None:
            continue
        owner.move_card(
            card.object_id,
            "graveyard",
            reason=f"{intent.reason} sacrifice",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        sacrificed_refs.append(ref)

    count = len(sacrificed_refs)
    item.context[NYSSA_SACRIFICED_COUNT_CONTEXT] = count
    item.context[NYSSA_SACRIFICED_REFS_CONTEXT] = list(sacrificed_refs)
    return {"sacrificed": count, "sacrificed_refs": list(sacrificed_refs)}


def execute_nyssa_enqueue_reflexive_intent(
    sink: Any,
    intent: NyssaEnqueueReflexiveIntent,
) -> str | None:
    from ..entity_models import StackItem
    from ..trigger_processing import enqueue_trigger_batch

    _require_resolving_item(sink, intent.stack_ref, intent.actor, label=NYSSA_NAME)
    if intent.sacrificed_count <= 0:
        return None

    ref = sink._next_ref("S")
    target_logical_map = dict(intent.target_logical_ids)
    chosen_targets = list(intent.target_refs)
    reflexive_item = StackItem(
        stack_id=sink._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=intent.actor,
        label=f"{NYSSA_NAME} — Sonic Booster (tap up to {intent.sacrificed_count}, draw {intent.sacrificed_count})",
        source_object_id=intent.source_object_id or None,
        card_object_id=None,
        targets=chosen_targets,
        visibility=list(sink.seats),
        context={
            "event": "trigger.reflexive",
            "reflexive_parent": intent.stack_ref,
            "source_logical_object_id": intent.source_logical_object_id,
            NYSSA_SACRIFICED_COUNT_CONTEXT: intent.sacrificed_count,
            "dynamic_effects": [
                {
                    "op": NYSSA_REFLEXIVE_OP,
                    "p2_b2_21_version": 1,
                    "player": intent.actor,
                    NYSSA_SACRIFICED_COUNT_CONTEXT: intent.sacrificed_count,
                    "had_targets": bool(chosen_targets),
                    "target_refs": chosen_targets,
                    "target_logical_ids": target_logical_map,
                }
            ],
        },
    )
    enqueue_trigger_batch(sink, [reflexive_item])
    return ref


def execute_nyssa_reflexive_resolve_intent(
    sink: Any,
    intent: NyssaReflexiveResolveIntent,
) -> dict[str, Any]:
    _require_resolving_item(sink, intent.stack_ref, intent.actor, label=f"{NYSSA_NAME} reflexive")
    expected_by_ref = dict(intent.target_logical_ids)
    legal_targets: list[Any] = []
    if intent.had_targets:
        for ref in intent.target_refs:
            card = next(
                (
                    c
                    for c in sink.state.cards.values()
                    if c.ref == ref
                    and (ref not in expected_by_ref or c.logical_object_id == expected_by_ref[ref])
                    and is_creature_targetable_by(sink, c, intent.actor)
                ),
                None,
            )
            if card is not None:
                legal_targets.append(card)
        # CR 608.2b / Scryfall ruling 2332: if at least one target was chosen and
        # all targets are illegal on resolution, remove from stack and do nothing
        # (no creatures tapped, no cards drawn).
        if not legal_targets:
            sink._log(
                intent.actor,
                "ability.fizzle",
                f"{NYSSA_NAME}'s reflexive ability does not resolve; all targets are illegal.",
                {
                    "player": intent.actor,
                    "stack": intent.stack_ref,
                    "targets": list(intent.target_refs),
                },
                importance=2,
            )
            return {"fizzled": True, "tapped_refs": [], "drawn": 0}

    tapped_refs: list[str] = []
    for card in legal_targets:
        if not card.tapped:
            card.tapped = True
            tapped_refs.append(card.ref)
            sink._log(
                intent.actor,
                "permanent.tapped",
                f"{card.printed_name} becomes tapped.",
                {"card": card.ref, "object_id": card.object_id, "reason": intent.reason},
                importance=1,
            )

    sink.apply_effect(
        {"op": "draw", "player": intent.actor, "count": intent.sacrificed_count, "private": True},
        actor=intent.actor,
    )
    return {
        "fizzled": False,
        "tapped_refs": tapped_refs,
        "drawn": intent.sacrificed_count,
    }


@dataclass(frozen=True, slots=True)
class NyssaReflexiveResolveHandler:
    operation: str = NYSSA_REFLEXIVE_OP
    handler_id: str = NYSSA_REFLEXIVE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.reflexive"
    rule_references: tuple[str, ...] = ("121.1", "603.12", "608.2b", "701.26a")
    capability_dependencies: tuple[str, ...] = NYSSA_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Nyssa reflexive resolution requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        count = int(effect.get(NYSSA_SACRIFICED_COUNT_CONTEXT, 0))
        had_targets = bool(effect.get("had_targets", False))
        raw_refs = tuple(str(r) for r in (effect.get("target_refs") or ()))
        raw_map = effect.get("target_logical_ids") or {}
        logical_pairs = tuple(
            sorted((str(k), str(v)) for k, v in raw_map.items())
            if isinstance(raw_map, Mapping)
            else ()
        )
        intent = NyssaReflexiveResolveIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            sacrificed_count=count,
            had_targets=had_targets,
            target_refs=raw_refs,
            target_logical_ids=logical_pairs,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


# ---------------------------------------------------------------------------
# 3. Peri Brown — first historic spell you cast each turn has convoke
# ---------------------------------------------------------------------------


def is_historic_type_line(type_line: str | None) -> bool:
    """Return True iff ``type_line`` is historic (CR 700.6: artifact, legendary, or Saga)."""
    if not type_line:
        return False
    from ..characteristic_evaluation import type_parts

    card_types, subtypes, supertypes = type_parts(str(type_line))
    return (
        "artifact" in {v.casefold() for v in card_types}
        or "legendary" in {v.casefold() for v in supertypes}
        or "saga" in {v.casefold() for v in subtypes}
    )


def historic_spells_cast_this_turn(state: Any, seat: str) -> int:
    """Return the count of historic spells ``seat`` has already cast this turn."""
    player = state.players.get(seat)
    if player is None:
        return 0
    stats = getattr(player, "stats", None)
    if not isinstance(stats, Mapping):
        return 0
    if stats.get(HISTORIC_CAST_TURN_FIELD) != state.turn_sequence:
        return 0
    count = stats.get(HISTORIC_CAST_COUNT_FIELD, 0)
    return int(count) if type(count) is int and count > 0 else 0


def record_peri_brown_historic_cast(state: Any, seat: str, type_line: str | None) -> int | None:
    """Record a committed historic spell cast by ``seat`` and return its 1-based ordinal."""
    if not is_historic_type_line(type_line):
        return None
    player = state.players.get(seat)
    if player is None:
        return None
    prior = historic_spells_cast_this_turn(state, seat)
    ordinal = prior + 1
    player.stats[HISTORIC_CAST_TURN_FIELD] = state.turn_sequence
    player.stats[HISTORIC_CAST_COUNT_FIELD] = ordinal
    return ordinal


def _active_peri_brown_exists(host: Any, seat: str) -> bool:
    state = getattr(host, "state", None)
    if state is None:
        return False
    for card in state.cards.values():
        if card.controller == seat and _card_has_battlefield_op(host, card, PERI_BROWN_OP):
            return True
    return False


def peri_brown_grants_convoke(
    host: Any,
    seat: str,
    record: Any,
    *,
    schema: Mapping[str, Any] | None = None,
) -> bool:
    """Return True iff Peri Brown currently grants convoke to this spell cast.

    CR 700.6 + CR 702.51:
    - ``seat`` must control a live, face-up, unphased Peri Brown on the battlefield
      (not stripped of abilities by Layer 6).
    - The spell being cast must be historic (artifact, legendary, or Saga).
    - ``seat`` must not have already cast a historic spell earlier this turn
      (including before Peri Brown entered or spells that were countered).
    """
    if record is None or not seat:
        return False
    type_line = str((schema or {}).get("type_line") or getattr(record, "type_line", "") or "")
    if not is_historic_type_line(type_line):
        return False
    if historic_spells_cast_this_turn(host.state, seat) > 0:
        return False
    return _active_peri_brown_exists(host, seat)


@dataclass(frozen=True, slots=True)
class PeriBrownHistoricConvokeHandler:
    operation: str = PERI_BROWN_OP
    handler_id: str = PERI_BROWN_HANDLER_ID
    schema_version: int = 1
    family: str = "continuous.grant"
    rule_references: tuple[str, ...] = ("601.2", "700.6", "702.51a", "702.51b", "702.51c")
    capability_dependencies: tuple[str, ...] = PERI_BROWN_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        del effect, context
        return IntentPlan(self.operation, self.handler_id, ())


# ---------------------------------------------------------------------------
# Combined dispatch helpers for minimal hooks
# ---------------------------------------------------------------------------


def bind_p2_b2_21_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == LEELA_OP:
        return bind_leela_add_counter_effect(host, item, raw_effect)
    if op in (NYSSA_SACRIFICE_OP, NYSSA_CHOOSE_TARGETS_OP, NYSSA_REFLEXIVE_OP):
        return bind_nyssa_effect(host, item, raw_effect)
    if op == PERI_BROWN_OP:
        return dict(raw_effect)
    return None


P2_B2_21_INTENT_TYPES: tuple[type, ...] = (
    LeelaAddCounterIntent,
    NyssaSacrificeArtifactsIntent,
    NyssaEnqueueReflexiveIntent,
    NyssaReflexiveResolveIntent,
)


def execute_p2_b2_21_intent(sink: Any, intent: Any) -> Any:
    if isinstance(intent, LeelaAddCounterIntent):
        return intent.actor, execute_leela_add_counter_intent(sink, intent)
    if isinstance(intent, NyssaSacrificeArtifactsIntent):
        return intent.actor, execute_nyssa_sacrifice_artifacts_intent(sink, intent)
    if isinstance(intent, NyssaEnqueueReflexiveIntent):
        return intent.actor, execute_nyssa_enqueue_reflexive_intent(sink, intent)
    if isinstance(intent, NyssaReflexiveResolveIntent):
        return intent.actor, execute_nyssa_reflexive_resolve_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b2_21 intent {type(intent).__name__}")


P2_B2_21_HANDLERS: tuple[Any, ...] = (
    LeelaExtraDrawCounterHandler(),
    NyssaReflexiveResolveHandler(),
    PeriBrownHistoricConvokeHandler(),
)


# === p2_b4_03_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

HAUNTING_IMITATION_ORACLE_ID = "c96ed5b2-6286-4f54-becb-c07f54335e63"
HAUNTING_IMITATION_NAME = "Haunting Imitation"
HAUNTING_IMITATION_CAPABILITY = "spell.haunting_imitation.reveal_copy_spirit_or_return"
HAUNTING_IMITATION_TEMPLATE_ID = "p2-b4-03-haunting-imitation-v1"
HAUNTING_IMITATION_OP = "p2_b4_03_haunting_imitation"
HAUNTING_IMITATION_HANDLER_ID = "choice.p2_b4_03.haunting_imitation.v1"
HAUNTING_IMITATION_REVEAL_EVENT = "p2.b4_03.haunting_imitation.revealed"
HAUNTING_IMITATION_EVENT = "p2.b4_03.haunting_imitation.resolved"

IMPOSING_GRANDEUR_ORACLE_ID = "c9ef02d6-717d-4f2a-aa10-0af717d6360f"
IMPOSING_GRANDEUR_NAME = "Imposing Grandeur"
IMPOSING_GRANDEUR_CAPABILITY = "spell.imposing_grandeur.each_player_may_wheel_by_commander_mv"
IMPOSING_GRANDEUR_TEMPLATE_ID = "p2-b4-03-imposing-grandeur-v1"
IMPOSING_GRANDEUR_OP = "p2_b4_03_imposing_grandeur"
IMPOSING_GRANDEUR_HANDLER_ID = "choice.p2_b4_03.imposing_grandeur.v1"
IMPOSING_GRANDEUR_EVENT = "p2.b4_03.imposing_grandeur.resolved"

P2_B4_03_ORACLE_IDS: dict[str, str] = {
    HAUNTING_IMITATION_NAME: HAUNTING_IMITATION_ORACLE_ID,
    IMPOSING_GRANDEUR_NAME: IMPOSING_GRANDEUR_ORACLE_ID,
}

P2_B4_03_OPS: frozenset[str] = frozenset(
    {
        HAUNTING_IMITATION_OP,
        IMPOSING_GRANDEUR_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------



def _active_seats_in_apnap_order(host_or_query: Any, start_seat: str | None = None) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    raw_order = tuple(getattr(state, "turn_order", None) or state.players.keys())
    if not raw_order:
        return ()
    anchor = start_seat
    if not anchor or anchor not in raw_order:
        anchor = getattr(state, "active_player", None)
    if not anchor or anchor not in raw_order:
        anchor = raw_order[0]
    ordered = apnap_order(raw_order, anchor)
    active_seats_fn = getattr(state, "active_seats", None)
    if callable(active_seats_fn):
        active_set = set(active_seats_fn())
    else:
        active_set = {
            seat for seat, ps in state.players.items()
            if getattr(ps, "in_game", True)
        }
    return tuple(seat for seat in ordered if seat in active_set)


def _top_library_card(host_or_query: Any, player: str) -> Any | None:
    """Return the top card of ``player``'s library (``library[-1]``), or ``None``."""
    state = _resolve_state(host_or_query)
    player_state = state.players.get(player)
    if player_state is None:
        return None
    library = player_state.zones.get("library", ())
    if not library:
        return None
    return state.cards.get(library[-1])


def _card_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = getattr(host_or_query, "db", None) or getattr(host_or_query, "card_db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in {t.lower() for t in types}


def card_mana_value(host_or_query: Any, card: Any) -> int:
    """Return the nonnegative integer mana value of ``card``."""
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping) and data.get("mana_value") is not None:
            return max(0, int(data["mana_value"]))
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("mana_value") is not None:
        return max(0, int(ann["mana_value"]))
    direct = getattr(card, "mana_value", None)
    if direct is not None:
        return max(0, int(direct))
    db = getattr(host_or_query, "db", None) or getattr(host_or_query, "card_db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "mana_value", None) is not None:
                return max(0, int(rec.mana_value))
        except Exception:
            pass
    return 0


def greatest_owned_commander_mv(host_or_query: Any, player: str) -> int:
    """Return the greatest mana value of a commander owned by ``player``
    currently on the battlefield or in the command zone (0 if none).
    """
    state = _resolve_state(host_or_query)
    best = 0
    for card in state.cards.values():
        if (
            getattr(card, "owner", None) == player
            and getattr(card, "is_commander", False)
            and getattr(card, "zone", None) in ("battlefield", "command")
            and not getattr(card, "phased_out", False)
        ):
            mv = card_mana_value(host_or_query, card)
            if mv > best:
                best = mv
    return best


def _append_unique_ci(items: list[str], value: str) -> None:
    needle = value.casefold()
    if all(existing.casefold() != needle for existing in items):
        items.append(value)


def _split_type_line_display(type_line: str) -> tuple[list[str], list[str], list[str]]:
    """Split a display type line into (supertypes, card_types, subtypes) preserving case."""
    supertypes_known = {"basic", "legendary", "ongoing", "snow", "world"}
    if "—" in type_line:
        left, right = type_line.split("—", 1)
        subtypes = [tok for tok in right.strip().split() if tok]
    else:
        left = type_line
        subtypes = []
    supertypes: list[str] = []
    card_types: list[str] = []
    for tok in left.strip().split():
        if tok.casefold() in supertypes_known:
            supertypes.append(tok)
        else:
            card_types.append(tok)
    return supertypes, card_types, subtypes


def _apply_haunting_imitation_exceptions(copyable: Mapping[str, Any]) -> dict[str, Any]:
    """Apply Haunting Imitation's CR 707.9 copy exceptions:
    1/1, Spirit in addition to its other types, and has flying.
    """
    updated = copy.deepcopy(dict(copyable))
    tl_supers, tl_types, tl_subs = _split_type_line_display(str(updated.get("type_line") or ""))

    supertypes: list[str] = []
    for raw in (*tl_supers, *(updated.get("supertypes") or ())):
        _append_unique_ci(supertypes, str(raw))

    card_types: list[str] = []
    for raw in (*tl_types, *(updated.get("card_types") or ())):
        _append_unique_ci(card_types, str(raw))
    _append_unique_ci(card_types, "Creature")

    subtypes: list[str] = []
    for raw in (*tl_subs, *(updated.get("subtypes") or ())):
        _append_unique_ci(subtypes, str(raw))
    _append_unique_ci(subtypes, "Spirit")

    left = " ".join((*supertypes, *card_types))
    updated["type_line"] = f"{left} — {' '.join(subtypes)}" if subtypes else left
    if "supertypes" in updated:
        updated["supertypes"] = list(supertypes)
    if "card_types" in updated:
        updated["card_types"] = list(card_types)
    if "subtypes" in updated:
        updated["subtypes"] = list(subtypes)

    updated["power"] = "1"
    updated["toughness"] = "1"

    keywords: list[str] = [str(k) for k in (updated.get("keywords") or ())]
    _append_unique_ci(keywords, "Flying")
    updated["keywords"] = keywords

    return updated


# ---------------------------------------------------------------------------
# 1. Haunting Imitation
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HauntingImitationIntent:
    actor: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("HauntingImitationIntent requires nonempty string fields")


def execute_haunting_imitation_intent(sink: Any, intent: HauntingImitationIntent) -> tuple[str, ...]:
    """Resolve Haunting Imitation:
    - Each player reveals the top card of their library (in APNAP order).
    - For each creature card revealed this way, create a 1/1 Spirit token copy
      with flying under the spell controller's control.
    - If no creature cards were revealed this way, return Haunting Imitation to
      its owner's hand.
    """
    from ..token_creation import create_tokens, token_copy_snapshot

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Haunting Imitation requires its current resolving stack item")

    active_player = getattr(sink.state, "active_player", None) or intent.actor
    seats = _active_seats_in_apnap_order(sink, active_player)

    revealed_entries: list[dict[str, Any]] = []
    revealed_creatures: list[tuple[str, Any]] = []

    for seat in seats:
        top_card = _top_library_card(sink, seat)
        if top_card is None:
            continue
        is_creature = _is_creature_card(sink, top_card)
        revealed_entries.append(
            {
                "player": seat,
                "card_ref": top_card.ref,
                "card_name": top_card.printed_name,
                "is_creature": is_creature,
            }
        )
        sink._log(
            seat,
            HAUNTING_IMITATION_REVEAL_EVENT,
            f"{HAUNTING_IMITATION_NAME}: {seat} revealed {top_card.printed_name} from the top of their library.",
            {
                "player": seat,
                "card_ref": top_card.ref,
                "card_name": top_card.printed_name,
                "is_creature": is_creature,
            },
        )
        if is_creature:
            revealed_creatures.append((seat, top_card))

    created_refs: list[str] = []
    returned_to_hand = False

    if revealed_creatures:
        for _owner_seat, card in revealed_creatures:
            snapshot = token_copy_snapshot(sink, card)
            chars = _apply_haunting_imitation_exceptions(snapshot["characteristics"])
            modified_snapshot = {
                "oracle_id": snapshot["oracle_id"],
                "printed_name": snapshot["printed_name"],
                "annotations": {
                    **copy.deepcopy(dict(snapshot["annotations"])),
                    "copy_overrides": copy.deepcopy(chars),
                },
                "characteristics": chars,
            }
            refs = create_tokens(
                sink,
                intent.actor,
                name="",
                quantity=1,
                copy_of=card.ref,
                copy_source_zone="battlefield",
                copy_snapshot=modified_snapshot,
                reason=intent.reason,
            )
            created_refs.extend(refs)
    else:
        spell_card = sink.state.cards.get(item.card_object_id) if item.card_object_id else None
        if (
            spell_card is not None
            and spell_card.zone == "stack"
            and not getattr(spell_card, "is_spell_copy", False)
        ):
            sink.move_card(
                spell_card.object_id,
                "hand",
                controller=spell_card.owner,
                reason=f"{HAUNTING_IMITATION_NAME}: no creature cards revealed; return to owner's hand",
            )
            returned_to_hand = True

    sink._log(
        intent.actor,
        HAUNTING_IMITATION_EVENT,
        (
            f"{HAUNTING_IMITATION_NAME}: created {len(created_refs)} Spirit token copy(s)."
            if created_refs
            else (
                f"{HAUNTING_IMITATION_NAME}: no creature cards revealed; returned to owner's hand."
                if returned_to_hand
                else f"{HAUNTING_IMITATION_NAME}: no creature cards revealed."
            )
        ),
        {
            "controller": intent.actor,
            "revealed": revealed_entries,
            "created_token_refs": list(created_refs),
            "returned_to_hand": returned_to_hand,
        },
    )
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# 2. Imposing Grandeur
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ImposingGrandeurIntent:
    actor: str
    stack_ref: str
    choosing_players: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("ImposingGrandeurIntent requires nonempty string fields")
        if any(type(p) is not str or not p for p in self.choosing_players):
            raise SemanticNodeError("ImposingGrandeurIntent choosing_players must be nonempty seat names")


def execute_imposing_grandeur_intent(sink: Any, intent: ImposingGrandeurIntent) -> tuple[str, ...]:
    """Resolve Imposing Grandeur:
    - Each player in ``intent.choosing_players`` discards their hand.
    - Then each player in ``intent.choosing_players`` draws cards equal to the
      greatest mana value of a commander they own on the battlefield or in the
      command zone.
    """
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Imposing Grandeur requires its current resolving stack item")

    discarded_counts: dict[str, int] = {}
    drawn_counts: dict[str, int] = {}

    # Step 1: all choosing players discard their hands (CR 608.2 / ruling).
    for seat in intent.choosing_players:
        ps = sink.state.players.get(seat)
        if ps is None:
            continue
        hand_ids = list(ps.zones.get("hand", ()))
        count = 0
        for oid in hand_ids:
            card = sink.state.cards.get(oid)
            if card is not None and card.zone == "hand":
                sink.move_card(
                    oid,
                    "graveyard",
                    controller=card.owner,
                    reason=f"{IMPOSING_GRANDEUR_NAME}: {seat} discards their hand",
                )
                count += 1
        discarded_counts[seat] = count

    # Step 2: all choosing players draw cards equal to greatest owned commander MV.
    for seat in intent.choosing_players:
        ps = sink.state.players.get(seat)
        if ps is None or not getattr(ps, "in_game", True):
            continue
        draw_count = greatest_owned_commander_mv(sink, seat)
        if draw_count > 0:
            sink.draw(seat, draw_count, reason=intent.reason)
        drawn_counts[seat] = draw_count

    sink._log(
        intent.actor,
        IMPOSING_GRANDEUR_EVENT,
        f"{IMPOSING_GRANDEUR_NAME}: {len(intent.choosing_players)} player(s) discarded and drew.",
        {
            "controller": intent.actor,
            "choosing_players": list(intent.choosing_players),
            "discarded_counts": discarded_counts,
            "drawn_counts": drawn_counts,
        },
    )
    return ()


# ---------------------------------------------------------------------------
# Intent registry & execution dispatch
# ---------------------------------------------------------------------------

P2_B4_03_INTENT_TYPES: tuple[type, ...] = (
    HauntingImitationIntent,
    ImposingGrandeurIntent,
)


def execute_p2_b4_03_intent(sink: Any, intent: Any) -> tuple[str, ...]:
    if isinstance(intent, HauntingImitationIntent):
        return execute_haunting_imitation_intent(sink, intent)
    if isinstance(intent, ImposingGrandeurIntent):
        return execute_imposing_grandeur_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b4-03 intent type: {type(intent).__name__}")


def bind_p2_b4_03_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_03_OPS:
        return None
    if raw_effect.get("p2_b4_03_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b4_03_version for op {op!r}")

    bound = dict(raw_effect)
    bound["_actor"] = item.controller
    bound["_stack_ref"] = item.ref
    source_ref = getattr(item, "source_ref", None)
    if source_ref:
        bound["_source_ref"] = source_ref
    return bound


__all__ = [
    "HISTORIC_CAST_COUNT_FIELD",
    "HISTORIC_CAST_TURN_FIELD",
    "LEELA_CAPABILITY",
    "LEELA_HANDLER_ID",
    "LEELA_NAME",
    "LEELA_OP",
    "LEELA_ORACLE_ID",
    "LEELA_RUNTIME_DEPS",
    "LEELA_TEMPLATE_ID",
    "LeelaAddCounterIntent",
    "LeelaExtraDrawCounterHandler",
    "NYSSA_CAPABILITY",
    "NYSSA_CHOOSE_TARGETS_HANDLER_ID",
    "NYSSA_CHOOSE_TARGETS_OP",
    "NYSSA_NAME",
    "NYSSA_ORACLE_ID",
    "NYSSA_REFLEXIVE_HANDLER_ID",
    "NYSSA_REFLEXIVE_OP",
    "NYSSA_RUNTIME_DEPS",
    "NYSSA_SACRIFICED_COUNT_CONTEXT",
    "NYSSA_SACRIFICED_REFS_CONTEXT",
    "NYSSA_SACRIFICE_HANDLER_ID",
    "NYSSA_SACRIFICE_OP",
    "NYSSA_TEMPLATE_ID",
    "NyssaEnqueueReflexiveIntent",
    "NyssaReflexiveResolveHandler",
    "NyssaReflexiveResolveIntent",
    "NyssaSacrificeArtifactsIntent",
    "P2_B2_21_CAPABILITIES",
    "P2_B2_21_HANDLERS",
    "P2_B2_21_INTENT_TYPES",
    "P2_B2_21_OPS",
    "P2_B2_21_ORACLE_IDS",
    "PERI_BROWN_CAPABILITY",
    "PERI_BROWN_HANDLER_ID",
    "PERI_BROWN_NAME",
    "PERI_BROWN_OP",
    "PERI_BROWN_ORACLE_ID",
    "PERI_BROWN_RUNTIME_DEPS",
    "PERI_BROWN_TEMPLATE_ID",
    "PeriBrownHistoricConvokeHandler",
    "bind_leela_add_counter_effect",
    "bind_nyssa_effect",
    "bind_p2_b2_21_effect",
    "execute_leela_add_counter_intent",
    "execute_nyssa_enqueue_reflexive_intent",
    "execute_nyssa_reflexive_resolve_intent",
    "execute_nyssa_sacrifice_artifacts_intent",
    "execute_p2_b2_21_intent",
    "historic_spells_cast_this_turn",
    "is_artifact_permanent",
    "is_creature_permanent",
    "is_creature_targetable_by",
    "is_historic_type_line",
    "nyssa_legal_artifact_refs",
    "nyssa_legal_creature_target_refs",
    "peri_brown_grants_convoke",
    "record_peri_brown_historic_cast",
    "HAUNTING_IMITATION_CAPABILITY",
    "HAUNTING_IMITATION_EVENT",
    "HAUNTING_IMITATION_HANDLER_ID",
    "HAUNTING_IMITATION_NAME",
    "HAUNTING_IMITATION_OP",
    "HAUNTING_IMITATION_ORACLE_ID",
    "HAUNTING_IMITATION_REVEAL_EVENT",
    "HAUNTING_IMITATION_TEMPLATE_ID",
    "IMPOSING_GRANDEUR_CAPABILITY",
    "IMPOSING_GRANDEUR_EVENT",
    "IMPOSING_GRANDEUR_HANDLER_ID",
    "IMPOSING_GRANDEUR_NAME",
    "IMPOSING_GRANDEUR_OP",
    "IMPOSING_GRANDEUR_ORACLE_ID",
    "IMPOSING_GRANDEUR_TEMPLATE_ID",
    "P2_B4_03_INTENT_TYPES",
    "P2_B4_03_OPS",
    "P2_B4_03_ORACLE_IDS",
    "HauntingImitationIntent",
    "ImposingGrandeurIntent",
    "bind_p2_b4_03_effect",
    "card_mana_value",
    "execute_haunting_imitation_intent",
    "execute_imposing_grandeur_intent",
    "execute_p2_b4_03_intent",
    "greatest_owned_commander_mv",
]
