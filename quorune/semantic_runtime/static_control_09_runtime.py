"""Consolidated P2 Stage B runtime module: static_control_09_runtime.

Bundles: p2_b2_22_runtime, p2_b3_32_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from random import Random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .semantic_runtime_helpers_04 import require_non_empty_str_fields
from .intents import IntentPlan
from ..life_state import pay_life_cost
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from ..rules.p2_host_helpers import lookup_card_by_ref


def _card_by_ref(host: Any, ref: str) -> Any | None:
    return lookup_card_by_ref(host, ref, unwrap_state=True)
from .semantic_runtime_helpers_05 import shared_card_has_type_via_parts
def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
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
    card_db = getattr(host, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        rec = card_db.by_oracle_id(oracle_id)
        if rec is not None and getattr(rec, "type_line", None):
            return str(rec.type_line)
    return ""
from .event_logging import emit_log_event


def _emit_event(
    sink: Any,
    kind: str,
    message: str,
    details: Mapping[str, Any],
    *,
    actor: str | None = None,
    changed_players: list[str] | None = None,
) -> None:
    emit_log_event(
        sink,
        kind,
        message,
        details,
        actor=actor,
        changed_players=changed_players or [],
        importance=2,
    )
from ..characteristic_evaluation import shared_is_historic_type_line


# === p2_b2_22_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & dependency constants
# ---------------------------------------------------------------------------

SUSAN_FOREMAN_NAME = "Susan Foreman"
SUSAN_FOREMAN_ORACLE_ID = "0f21f3b1-aee9-4272-ad02-067aa5f6a7c8"
SUSAN_FOREMAN_TEMPLATE_ID = "p2-b2-22-susan-foreman-planeswalk-v1"
SUSAN_FOREMAN_CAPABILITY = "replacement.planeswalk.top_two_planar_deck"
SUSAN_FOREMAN_OP = "p2_b2_22_susan_planeswalk_replace"
SUSAN_FOREMAN_HANDLER_ID = "p2.b2_22.susan-planeswalk-replace.v1"
SUSAN_FOREMAN_CHOICE_HANDLER_ID = "choice.p2_b2_22.susan-planeswalk-replace.v1"
SUSAN_PLANAR_DECK_ANNOTATION_KEY = "p2_b2_22_planar_deck"
SUSAN_FOREMAN_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_public_action",
)

TEGAN_JOVANKA_NAME = "Tegan Jovanka"
TEGAN_JOVANKA_ORACLE_ID = "ac46f435-5b25-4b46-b89f-175bca81b9ad"
TEGAN_JOVANKA_TEMPLATE_ID = "p2-b2-22-tegan-jovanka-brave-heart-v1"
TEGAN_JOVANKA_CAPABILITY = "trigger.attack.brave_heart_historic_creature"
TEGAN_JOVANKA_OP = "p2_b2_22_tegan_brave_heart"
TEGAN_JOVANKA_CHOICE_HANDLER_ID = "choice.p2_b2_22.tegan-brave-heart.v1"
TEGAN_JOVANKA_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
    "target.permanent.characteristic_predicate",
    "continuous.characteristics.fixed_public_state",
)

P2_B2_22_CAPABILITIES: tuple[str, ...] = (
    SUSAN_FOREMAN_CAPABILITY,
    TEGAN_JOVANKA_CAPABILITY,
)

P2_B2_22_ORACLE_IDS: dict[str, str] = {
    SUSAN_FOREMAN_NAME: SUSAN_FOREMAN_ORACLE_ID,
    TEGAN_JOVANKA_NAME: TEGAN_JOVANKA_ORACLE_ID,
}

P2_B2_22_OPS = frozenset({
    SUSAN_FOREMAN_OP,
    TEGAN_JOVANKA_OP,
})


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _require_resolving_item(sink: Any, stack_ref: str, actor: str, *, label: str) -> Any:
    for item in reversed(sink.state.stack):
        if item.ref == stack_ref:
            if item.controller != actor or item.context.get("currently_resolving") is not True:
                raise SemanticNodeError(f"{label} requires its current resolving stack item")
            return item
    raise SemanticNodeError(f"{label} stack item {stack_ref} is no longer resolving")


def _next_stack_ref(host: Any, prefix: str) -> tuple[str, str]:
    state = host.state
    seq = int(state.ref_counters.get(prefix, 0)) + 1
    state.ref_counters[prefix] = seq
    stack_id = f"{prefix}-{seq}"
    return stack_id, f"stack:{stack_id}"


def _program_for_oracle_op(host: Any, oracle_id: str, op_name: str) -> Any | None:
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return None
    for program in semantics.programs_for_oracle(oracle_id):
        if host.semantic_program_is_current_trusted(program) and any(
            (e.get("op") if hasattr(e, "get") else None) == op_name
            for e in (program.effects or ())
        ):
            return program
    return None


def _source_has_active_trusted_op(host: Any, card: Any, oracle_id: str, op_name: str) -> bool:
    from ..ability_fragment_primitives import INTRINSIC_ABILITIES_REMOVED
    from ..entry_copy import copiable_oracle_id

    if card.zone != "battlefield" or card.phased_out:
        return False
    if copiable_oracle_id(card) != oracle_id:
        return False
    data = host._effective_card_data(card)
    if data.get(INTRINSIC_ABILITIES_REMOVED) is True:
        return False
    return _program_for_oracle_op(host, oracle_id, op_name) is not None


def _state_of(host_or_state: Any) -> Any:
    return getattr(host_or_state, "state", host_or_state)


def _unwrap_engine(session_or_engine: Any) -> Any:
    return getattr(session_or_engine, "engine", session_or_engine)


# ---------------------------------------------------------------------------
# 1. Susan Foreman — Planar deck & planeswalk replacement (CR 614.1a / 614.5)
# ---------------------------------------------------------------------------

def _find_planar_deck_entry(state: Any, seat: str) -> dict[str, Any] | None:
    for entry in reversed(state.annotations):
        if (
            isinstance(entry, dict)
            and entry.get("kind") == SUSAN_PLANAR_DECK_ANNOTATION_KEY
            and entry.get("seat") == seat
        ):
            return entry
    return None


def setup_planar_deck(
    host_or_state: Any,
    seat: str,
    planar_cards: Sequence[str],
    *,
    current_plane: str | None = None,
) -> dict[str, Any]:
    """Configure ``seat``'s planar deck (top-to-bottom) in ``state.annotations``.

    Stored in ``GameState.annotations`` so it participates in snapshots and
    ``authoritative_state_hash`` without being leaked raw by ``StateProjector``.
    """
    if type(seat) is not str or not seat:
        raise ValueError("Planar deck seat must be a nonempty string")
    deck = [str(card) for card in planar_cards]
    if any(not name for name in deck):
        raise ValueError("Planar card identifiers must be nonempty strings")
    if current_plane is not None and (type(current_plane) is not str or not current_plane):
        raise ValueError("Current plane must be a nonempty string or None")

    state = _state_of(host_or_state)
    entry = _find_planar_deck_entry(state, seat)
    if entry is None:
        entry = {
            "kind": SUSAN_PLANAR_DECK_ANNOTATION_KEY,
            "seat": seat,
            "deck": list(deck),
            "current_plane": current_plane,
        }
        state.annotations.append(entry)
    else:
        entry["deck"] = list(deck)
        entry["current_plane"] = current_plane
    return {
        "seat": seat,
        "deck": list(entry["deck"]),
        "current_plane": entry["current_plane"],
    }


def planar_deck_snapshot(host_or_state: Any, seat: str) -> dict[str, Any]:
    """Return a detached snapshot of ``seat``'s planar deck, or an empty Planechase view."""
    state = _state_of(host_or_state)
    entry = _find_planar_deck_entry(state, seat)
    if entry is None:
        return {"seat": seat, "deck": [], "current_plane": None, "active": False}
    return {
        "seat": seat,
        "deck": [str(c) for c in entry.get("deck", ())],
        "current_plane": entry.get("current_plane"),
        "active": True,
    }


def active_susan_foreman_sources(host: Any, seat: str) -> tuple[Any, ...]:
    """Return active battlefield Susan Foreman permanents controlled by ``seat``."""
    state = getattr(host, "state", None)
    if state is None:
        return ()
    sources = [
        card
        for card in state.cards.values()
        if card.controller == seat
        and _source_has_active_trusted_op(host, card, SUSAN_FOREMAN_ORACLE_ID, SUSAN_FOREMAN_OP)
    ]
    sources.sort(key=lambda c: (c.ref, c.object_id))
    return tuple(sources)


def perform_ordinary_planeswalk(
    host: Any,
    seat: str,
    *,
    reason: str = "planeswalk",
) -> dict[str, Any]:
    """Execute one unreplaced planeswalk for ``seat`` (CR 901.14 / 901.15).

    If ``seat`` has no planar deck cards, safely records a no-op planeswalk event.
    """
    state = host.state
    entry = _find_planar_deck_entry(state, seat)
    if entry is None or not entry.get("deck"):
        current_plane = entry.get("current_plane") if entry is not None else None
        host._log(
            seat,
            "planeswalk.noop",
            f"{seat} attempted to planeswalk with no cards in planar deck.",
            {"seat": seat, "reason": reason},
            importance=1,
        )
        return {
            "seat": seat,
            "planeswalked": False,
            "previous_plane": current_plane,
            "current_plane": current_plane,
        }

    previous_plane = entry.get("current_plane")
    new_plane = str(entry["deck"].pop(0))
    if previous_plane is not None:
        entry["deck"].append(str(previous_plane))
    entry["current_plane"] = new_plane
    host._log(
        seat,
        "planeswalk.performed",
        f"{seat} planeswalked to {new_plane}.",
        {"seat": seat, "current_plane": new_plane, "reason": reason},
        importance=2,
    )
    return {
        "seat": seat,
        "planeswalked": True,
        "previous_plane": previous_plane,
        "current_plane": new_plane,
    }


def bind_susan_planeswalk_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Susan Foreman's planeswalk replacement effect to the top two planar cards."""
    if raw_effect.get("p2_b2_22_version") != 1:
        raise ValueError("Susan Foreman planeswalk replacement requires p2_b2_22_version == 1")
    seat = str(raw_effect.get("player") or item.controller)
    if seat != item.controller:
        raise ValueError("Susan Foreman planeswalk replacement must apply to its controller")
    applied_raw = raw_effect.get("applied_source_ids")
    if applied_raw is None:
        applied_raw = item.context.get("applied_source_ids") or ()
    applied_ids = tuple(str(x) for x in applied_raw if isinstance(x, str) and x)
    source_id = str(raw_effect.get("source_object_id") or item.source_object_id or "")
    source_ref = str(raw_effect.get("source_ref") or item.context.get("source_ref") or "")
    snap = planar_deck_snapshot(host, seat)
    top_two = tuple(snap["deck"][:2])
    return {
        "op": SUSAN_FOREMAN_OP,
        "p2_b2_22_version": 1,
        "player": seat,
        "source_object_id": source_id,
        "source_ref": source_ref,
        "applied_source_ids": list(applied_ids),
        "top_two": list(top_two),
    }


@dataclass(frozen=True, slots=True)
class SusanForemanPlaneswalkIntent:
    """Reorder the top two cards of ``actor``'s planar deck, then planeswalk (CR 614.1a / 614.5)."""

    actor: str
    stack_ref: str
    source_object_id: str
    source_ref: str
    top_two: tuple[str, str]
    chosen_bottom: str
    applied_source_ids: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Susan Foreman planeswalk intent requires nonempty actor")
        if type(self.stack_ref) is not str or not self.stack_ref:
            raise SemanticNodeError("Susan Foreman planeswalk intent requires nonempty stack_ref")
        if not isinstance(self.top_two, tuple) or len(self.top_two) != 2:
            raise SemanticNodeError("Susan Foreman planeswalk intent requires exactly two top planar cards")
        if self.chosen_bottom not in self.top_two:
            raise SemanticNodeError("Chosen bottom planar card must be one of the looked-at top two cards")


def execute_susan_foreman_planeswalk_intent(
    sink: Any,
    intent: SusanForemanPlaneswalkIntent,
) -> dict[str, Any]:
    """Commit Susan Foreman's look-top-two reorder and then perform the planeswalk.

    CR 614.5: Records ``intent.source_object_id`` in ``applied_source_ids`` so the
    subsequent ``then planeswalk`` cannot be replaced again by the same Susan Foreman.
    Looked-at card order and the bottom choice are logged strictly ``visibility=[actor]``.
    """
    _require_resolving_item(sink, intent.stack_ref, intent.actor, label=SUSAN_FOREMAN_NAME)
    entry = _find_planar_deck_entry(sink.state, intent.actor)
    if entry is None or len(entry.get("deck", ())) < 2:
        return {
            "replaced": False,
            **perform_ordinary_planeswalk(sink, intent.actor, reason=intent.reason),
        }

    actual_top_two = (str(entry["deck"][0]), str(entry["deck"][1]))
    if actual_top_two != intent.top_two:
        raise SemanticNodeError("Planar deck top two changed before Susan Foreman replacement committed")

    first, second = actual_top_two
    chosen_bottom = intent.chosen_bottom
    chosen_top = second if chosen_bottom == first else first
    rest = [str(c) for c in entry["deck"][2:]]
    entry["deck"] = [chosen_top, *rest, chosen_bottom]

    next_applied = tuple(
        dict.fromkeys((*intent.applied_source_ids, *(s for s in (intent.source_object_id,) if s)))
    )
    # Private log: only the deciding controller sees which two cards were looked at and ordered.
    sink._log(
        intent.actor,
        "planeswalk.susan_reordered",
        f"{intent.actor} looked at the top two cards of their planar deck and ordered one on top and one on bottom.",
        {
            "seat": intent.actor,
            "source_ref": intent.source_ref,
            "top_two": list(actual_top_two),
            "bottom": chosen_bottom,
            "top": chosen_top,
        },
        visibility=[intent.actor],
        importance=2,
    )

    result = perform_ordinary_planeswalk(sink, intent.actor, reason=f"{SUSAN_FOREMAN_NAME} replacement")
    return {
        "replaced": True,
        "applied_source_ids": next_applied,
        **result,
    }


def trigger_planeswalk_action(
    session_or_engine: Any,
    seat: str,
    *,
    applied_source_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Attempt to planeswalk for ``seat``, applying an active Susan Foreman replacement if eligible.

    - If an eligible trusted Susan Foreman controlled by ``seat`` has not yet replaced
      this planeswalk event (CR 614.5) AND ``seat``'s planar deck has at least 2 cards,
      pushes a resolving replacement ``StackItem`` and opens the ``actor_private``
      ``SusanForemanPlanarChoiceHandler`` decision.
    - Otherwise (no active Susan Foreman, already applied this event, or < 2 planar cards),
      performs the ordinary planeswalk immediately (no-op if deck is empty).
    """
    from ..entity_models import StackItem

    engine = _unwrap_engine(session_or_engine)
    if seat not in engine.state.players:
        raise ValueError(f"Unknown seat {seat!r}")
    applied = tuple(str(x) for x in applied_source_ids if isinstance(x, str) and x)
    eligible = [
        src for src in active_susan_foreman_sources(engine, seat)
        if src.object_id not in applied
    ]
    snap = planar_deck_snapshot(engine, seat)

    if not eligible or len(snap["deck"]) < 2:
        result = perform_ordinary_planeswalk(engine, seat, reason="planeswalk")
        if engine.state.pending_decision is None and not engine.state.game_over:
            engine._issue_priority(seat)
        return {"replaced": False, "pending_choice": False, "applied_source_ids": applied, **result}

    source = eligible[0]
    program = _program_for_oracle_op(engine, SUSAN_FOREMAN_ORACLE_ID, SUSAN_FOREMAN_OP)
    if program is None:
        result = perform_ordinary_planeswalk(engine, seat, reason="planeswalk")
        if engine.state.pending_decision is None and not engine.state.game_over:
            engine._issue_priority(seat)
        return {"replaced": False, "pending_choice": False, "applied_source_ids": applied, **result}

    stack_id, stack_ref = _next_stack_ref(engine, "susan-planeswalk")
    effect = {
        "op": SUSAN_FOREMAN_OP,
        "p2_b2_22_version": 1,
        "player": seat,
        "source_object_id": source.object_id,
        "source_ref": source.ref,
        "applied_source_ids": list(applied),
        "top_two": list(snap["deck"][:2]),
    }
    item = StackItem(
        stack_id=stack_id,
        ref=stack_ref,
        kind="triggered_ability",
        controller=seat,
        label=f"{SUSAN_FOREMAN_NAME} planeswalk replacement",
        card_object_id=source.object_id,
        source_object_id=source.object_id,
        semantic_key=program.key,
        context={
            "currently_resolving": True,
            "event": "replace",
            "source_ref": source.ref,
            "source_logical_object_id": source.logical_object_id,
            "applied_source_ids": list(applied),
        },
    )
    engine.state.stack.append(item)
    if (
        engine.state.pending_decision is not None
        and engine.state.pending_decision.kind == "priority"
    ):
        engine.permissions.close_decision()
    engine._begin_semantic_choice(
        item=item,
        effect=effect,
        remaining=[],
        destination=None,
        note=f"{SUSAN_FOREMAN_NAME} planeswalk replacement",
        instruction_pointer=0,
    )
    return {
        "replaced": True,
        "pending_choice": engine.state.pending_decision is not None,
        "stack_ref": stack_ref,
        "source_ref": source.ref,
        "applied_source_ids": (*applied, source.object_id),
    }


@dataclass(frozen=True, slots=True)
class SusanForemanPlaneswalkNoopHandler:
    operation: str = SUSAN_FOREMAN_OP
    handler_id: str = SUSAN_FOREMAN_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.planeswalk"
    rule_references: tuple[str, ...] = ("614.1a", "614.5", "614.7", "901.14", "901.15")
    capability_dependencies: tuple[str, ...] = SUSAN_FOREMAN_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        del effect, context
        return IntentPlan(self.operation, self.handler_id, ())


# ---------------------------------------------------------------------------
# 2. Tegan Jovanka — Brave Heart (CR 508.3d / 608.2b / 613.1f / 613.4c / 700.6)
# ---------------------------------------------------------------------------

def is_historic_type_line(type_line: str) -> bool:
    """Return True iff ``type_line`` is historic (Artifact, Legendary, or Saga; CR 700.6)."""
    return shared_is_historic_type_line(type_line, type_parts_fn=type_parts, casefold=False)


def is_historic_card(host: Any, card: Any) -> bool:
    """Return True iff ``card`` is currently historic under effective characteristics (CR 700.6)."""
    eff = host._effective_card_data(card)
    return is_historic_type_line(str(eff.get("type_line") or ""))


def is_historic_creature_card(host: Any, card: Any) -> bool:
    """Return True iff ``card`` is currently a historic creature (CR 700.6)."""
    eff = host._effective_card_data(card)
    type_line = str(eff.get("type_line") or "")
    card_types, subtypes, supertypes = type_parts(type_line)
    return (
        "creature" in card_types
        and ("artifact" in card_types or "legendary" in supertypes or "saga" in subtypes)
    )


def active_tegan_jovanka_sources(host: Any, seat: str) -> tuple[Any, ...]:
    """Return active battlefield Tegan Jovanka permanents controlled by ``seat``."""
    state = getattr(host, "state", None)
    if state is None:
        return ()
    sources = [
        card
        for card in state.cards.values()
        if card.controller == seat
        and _source_has_active_trusted_op(host, card, TEGAN_JOVANKA_ORACLE_ID, TEGAN_JOVANKA_OP)
    ]
    sources.sort(key=lambda c: (c.ref, c.object_id))
    return tuple(sources)


def tegan_jovanka_attack_trigger_items(
    host: Any,
    controller: str,
    attacker_refs: Sequence[str] | None = None,
) -> list[Any]:
    """Build one ``player.attacks`` ``StackItem`` per active Tegan Jovanka (CR 508.3d).

    Triggers once per declare attackers step when ``controller`` attacks with at least
    one creature — NOT once per attacking creature. Tegan herself need not attack.
    """
    from ..combat_relationship_state import current_attacker
    from ..entity_models import StackItem

    if attacker_refs is None:
        refs = [
            card.ref
            for card in host.state.cards.values()
            if card.zone == "battlefield"
            and not card.phased_out
            and card.controller == controller
            and current_attacker(host.state.combat, card)
        ]
    else:
        refs = [str(ref) for ref in attacker_refs if isinstance(ref, str) and ref.strip()]
    unique_refs = sorted(set(refs))
    if not unique_refs:
        return []

    program = _program_for_oracle_op(host, TEGAN_JOVANKA_ORACLE_ID, TEGAN_JOVANKA_OP)
    if program is None:
        return []

    items: list[Any] = []
    for source in active_tegan_jovanka_sources(host, controller):
        stack_id, stack_ref = _next_stack_ref(host, "tegan-brave-heart")
        items.append(
            StackItem(
                stack_id=stack_id,
                ref=stack_ref,
                kind="triggered_ability",
                controller=controller,
                label=f"{TEGAN_JOVANKA_NAME} — Brave Heart",
                card_object_id=source.object_id,
                source_object_id=source.object_id,
                semantic_key=program.key,
                context={
                    "event": "player.attacks",
                    "player": controller,
                    "attacker_refs": list(unique_refs),
                    "source_ref": source.ref,
                    "source_logical_object_id": source.logical_object_id,
                },
            )
        )
    return items


def bind_tegan_brave_heart_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Tegan Jovanka's ``Whenever you attack`` trigger to the attacking creatures."""
    if raw_effect.get("p2_b2_22_version") != 1:
        raise ValueError("Tegan Jovanka Brave Heart requires p2_b2_22_version == 1")
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Tegan Jovanka Brave Heart requires a resolving triggered ability")
    if item.context.get("event") != "player.attacks":
        raise ValueError("Tegan Jovanka Brave Heart requires a player.attacks occurrence")

    attacker_refs = item.context.get("attacker_refs")
    if attacker_refs is None:
        from ..combat_relationship_state import current_attacker

        refs = [
            card.ref
            for card in host.state.cards.values()
            if card.zone == "battlefield"
            and not card.phased_out
            and current_attacker(host.state.combat, card)
        ]
    else:
        refs = [str(ref) for ref in attacker_refs if isinstance(ref, str) and ref.strip()]
    return {
        "op": TEGAN_JOVANKA_OP,
        "p2_b2_22_version": 1,
        "player": item.controller,
        "attacker_refs": sorted(set(refs)),
    }


@dataclass(frozen=True, slots=True)
class TeganBraveHeartIntent:
    """Grant +1/+1 (Layer 7c) and indestructible (Layer 6) until end of turn."""

    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        require_non_empty_str_fields(
            (self.actor, self.stack_ref, self.target_ref, self.expected_logical_object_id, self.reason),
            "Tegan Jovanka Brave Heart intent requires nonempty identities",
        )


def execute_tegan_brave_heart_intent(
    sink: Any,
    intent: TeganBraveHeartIntent,
) -> bool:
    """Revalidate target attacking historic creature and grant +1/+1 and indestructible until EOT."""
    from ..combat_relationship_state import current_attacker
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionContinuousComponent,
        ResolutionEffectSource,
        create_resolution_continuous_effect_components,
    )

    item = _require_resolving_item(sink, intent.stack_ref, intent.actor, label=TEGAN_JOVANKA_NAME)
    target = sink._resolve_object(intent.actor, intent.target_ref, zones={"battlefield"})
    if (
        target is None
        or target.zone != "battlefield"
        or target.phased_out
        or target.logical_object_id != intent.expected_logical_object_id
        or not current_attacker(sink.state.combat, target)
        or not is_historic_creature_card(sink, target)
    ):
        sink._log(
            intent.actor,
            "effect.target.fizzled",
            f"Brave Heart fizzled: {intent.target_ref} is no longer an attacking historic creature.",
            {"stack": item.ref, "target": intent.target_ref, "reason": "target_illegal"},
            importance=1,
        )
        return False

    source = ResolutionEffectSource(
        stack_ref=item.ref,
        object_id=item.source_object_id,
        logical_object_id=item.context.get("source_logical_object_id"),
    )
    components = (
        ResolutionContinuousComponent(
            Layer.ABILITY,
            "6",
            (ContinuousOperation("add_ability", "Indestructible"),),
        ),
        ResolutionContinuousComponent(
            Layer.POWER_TOUGHNESS,
            "7c",
            (ContinuousOperation("modify_power_toughness", (1, 1)),),
        ),
    )
    create_resolution_continuous_effect_components(
        sink,
        source=source,
        targets=(target,),
        components=components,
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
    )
    sink._log(
        intent.actor,
        "effect.brave_heart_applied",
        f"{target.printed_name} gets +1/+1 and gains indestructible until end of turn ({TEGAN_JOVANKA_NAME}).",
        {"stack": item.ref, "target": target.ref, "reason": intent.reason},
        importance=2,
    )
    return True


# ---------------------------------------------------------------------------
# Unified binding, intent dispatch, and handler registry exports
# ---------------------------------------------------------------------------

def bind_p2_b2_22_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == SUSAN_FOREMAN_OP:
        return bind_susan_planeswalk_effect(host, item, raw_effect)
    if op == TEGAN_JOVANKA_OP:
        return bind_tegan_brave_heart_effect(host, item, raw_effect)
    return None


P2_B2_22_INTENT_TYPES = (
    SusanForemanPlaneswalkIntent,
    TeganBraveHeartIntent,
)


def execute_p2_b2_22_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, SusanForemanPlaneswalkIntent):
        return intent.actor, execute_susan_foreman_planeswalk_intent(sink, intent)
    if isinstance(intent, TeganBraveHeartIntent):
        return intent.actor, execute_tegan_brave_heart_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_22 intent {type(intent).__name__}")


P2_B2_22_HANDLERS: tuple[Any, ...] = (SusanForemanPlaneswalkNoopHandler(),)


# === p2_b3_32_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ANRAKYR_ORACLE_ID = "32476743-c9d4-49ca-bec2-0669c215841b"
ANRAKYR_NAME = "Anrakyr the Traveller"
ANRAKYR_CAPABILITY = "trigger.anrakyr_the_traveller.attack_cast_artifact_pay_life"
ANRAKYR_TEMPLATE_ID = "p2-b3-32-anrakyr-the-traveller-attack-v1"
ANRAKYR_OP = "p2_b3_32_anrakyr_the_traveller_attack"
ANRAKYR_HANDLER_ID = "choice.p2_b3_32.anrakyr_the_traveller.v1"
ANRAKYR_EVENT = "p2.b3_32.anrakyr_the_traveller.resolved"

CHAOS_MUTATION_ORACLE_ID = "1a240953-26e0-429f-9663-dcfe5bc2c1c7"
CHAOS_MUTATION_NAME = "Chaos Mutation"
CHAOS_MUTATION_CAPABILITY = "spell.chaos_mutation.exile_creatures_different_controllers_polymorph"
CHAOS_MUTATION_TEMPLATE_ID = "p2-b3-32-chaos-mutation-v1"
CHAOS_MUTATION_OP = "p2_b3_32_chaos_mutation"
CHAOS_MUTATION_HANDLER_ID = "choice.p2_b3_32.chaos_mutation.v1"
CHAOS_MUTATION_EVENT = "p2.b3_32.chaos_mutation.resolved"

P2_B3_32_ORACLE_IDS: dict[str, str] = {
    ANRAKYR_NAME: ANRAKYR_ORACLE_ID,
    CHAOS_MUTATION_NAME: CHAOS_MUTATION_ORACLE_ID,
}

P2_B3_32_OPS: frozenset[str] = frozenset(
    {
        ANRAKYR_OP,
        CHAOS_MUTATION_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------





def is_creature_card(host: Any, card: Any) -> bool:
    return shared_card_has_type_via_parts(
        host,
        card,
        "creature",
        card_type_line_fn=_card_type_line,
        type_parts_fn=type_parts,
    )


def is_artifact_card(host: Any, card: Any) -> bool:
    return shared_card_has_type_via_parts(
        host,
        card,
        "artifact",
        card_type_line_fn=_card_type_line,
        type_parts_fn=type_parts,
    )


def is_artifact_row(row: Any) -> bool:
    if row is None:
        return False
    types = {str(t).casefold() for t in (getattr(row, "types", None) or ())}
    if "artifact" in types:
        return True
    tl = str(getattr(row, "type_line", "") or "")
    if tl:
        parsed_types, _, _ = type_parts(tl)
        return "artifact" in parsed_types
    return False


def card_mana_value(host: Any, card: Any) -> int:
    from .damage_removal_01_runtime import _card_mana_value

    return int(_card_mana_value(host, card))


def _row_mana_value(row: Any, host: Any | None = None) -> int:
    mv = getattr(row, "mana_value", None)
    if isinstance(mv, int) and mv >= 0:
        return mv
    if host is not None:
        card = _card_by_ref(host, str(getattr(row, "ref", "")))
        if card is not None:
            return card_mana_value(host, card)
    return 0




def _active_apnap_seats(host: Any, actor: str) -> tuple[str, ...]:
    seats = tuple(host.state.turn_order)
    if actor in seats:
        return tuple(apnap_order(seats, actor))
    return seats


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AnrakyrCastArtifactIntent:
    actor: str
    stack_ref: str
    card_ref: str | None
    expected_logical_object_id: str | None
    origin: str | None
    source_ref: str | None = None
    reason: str = ANRAKYR_NAME

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Anrakyr intent requires nonempty actor")
        if type(self.stack_ref) is not str or not self.stack_ref:
            raise SemanticNodeError("Anrakyr intent requires nonempty stack_ref")
        if self.origin is not None and self.origin not in ("hand", "graveyard"):
            raise SemanticNodeError("Anrakyr origin must be 'hand', 'graveyard', or None")
        if type(self.reason) is not str or not self.reason:
            raise SemanticNodeError("Anrakyr intent requires nonempty reason")


@dataclass(frozen=True, slots=True)
class ChaosMutationIntent:
    actor: str
    targets: tuple[tuple[str, str | None], ...]  # (ref, expected_logical_object_id)
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    reason: str = CHAOS_MUTATION_NAME

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("Chaos Mutation intent requires nonempty actor")
        if type(self.reason) is not str or not self.reason:
            raise SemanticNodeError("Chaos Mutation intent requires nonempty reason")
        for row in self.targets:
            if not isinstance(row, tuple) or len(row) != 2 or type(row[0]) is not str or not row[0]:
                raise SemanticNodeError("Chaos Mutation targets must be (ref, logical_id) tuples")


P2_B3_32_INTENT_TYPES: tuple[type, ...] = (
    AnrakyrCastArtifactIntent,
    ChaosMutationIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_32_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, AnrakyrCastArtifactIntent):
        return intent.actor, _execute_anrakyr_cast_artifact(sink, intent)
    if isinstance(intent, ChaosMutationIntent):
        return intent.actor, _execute_chaos_mutation(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-32 intent: {intent!r}")


def _execute_anrakyr_cast_artifact(
    sink: Any,
    intent: AnrakyrCastArtifactIntent,
) -> dict[str, Any]:
    from ..rules.resolving_cast_payments import commit_resolving_cast
    from .damage_removal_01_runtime import _free_cast_pairs

    actor = intent.actor
    actor_player = sink.state.players.get(actor)
    if actor_player is None or not actor_player.in_game:
        return {"cast": False, "life_paid": 0, "reason": "controller_inactive"}

    if not intent.card_ref or not intent.origin:
        _emit_event(
            sink,
            ANRAKYR_EVENT,
            f"{actor} declined to cast an artifact via {ANRAKYR_NAME}.",
            {
                "controller": actor,
                "cast": False,
                "declined": True,
                "card_ref": None,
                "origin": None,
                "mana_value": 0,
                "life_paid": 0,
            },
            actor=actor,
            changed_players=[actor],
        )
        return {"cast": False, "declined": True, "life_paid": 0}

    card = _card_by_ref(sink, intent.card_ref)
    if (
        card is None
        or card.zone != intent.origin
        or card.owner != actor
        or (
            intent.expected_logical_object_id is not None
            and card.logical_object_id != intent.expected_logical_object_id
        )
        or not is_artifact_card(sink, card)
    ):
        _emit_event(
            sink,
            ANRAKYR_EVENT,
            f"{ANRAKYR_NAME}: chosen artifact is no longer available to cast.",
            {
                "controller": actor,
                "cast": False,
                "reason": "card_missing_or_invalid",
                "card_ref": intent.card_ref,
                "origin": intent.origin,
                "mana_value": 0,
                "life_paid": 0,
            },
            actor=actor,
            changed_players=[actor],
        )
        return {"cast": False, "reason": "card_missing_or_invalid", "life_paid": 0}

    mana_value = card_mana_value(sink, card)
    if actor_player.life < mana_value:
        _emit_event(
            sink,
            ANRAKYR_EVENT,
            f"{actor} cannot pay {mana_value} life to cast {card.printed_name} via {ANRAKYR_NAME}.",
            {
                "controller": actor,
                "cast": False,
                "reason": "insufficient_life",
                "card_ref": card.ref,
                "card_name": card.printed_name,
                "origin": intent.origin,
                "mana_value": mana_value,
                "life_paid": 0,
            },
            actor=actor,
            changed_players=[actor],
        )
        return {"cast": False, "reason": "insufficient_life", "life_paid": 0}

    pairs = _free_cast_pairs(
        sink,
        actor,
        card,
        origin=intent.origin,
        id_prefix="anrakyr-pay-life",
    )
    if not pairs:
        _emit_event(
            sink,
            ANRAKYR_EVENT,
            f"{card.printed_name} cannot be cast right now via {ANRAKYR_NAME}.",
            {
                "controller": actor,
                "cast": False,
                "reason": "not_castable",
                "card_ref": card.ref,
                "card_name": card.printed_name,
                "origin": intent.origin,
                "mana_value": mana_value,
                "life_paid": 0,
            },
            actor=actor,
            changed_players=[actor],
        )
        return {"cast": False, "reason": "not_castable", "life_paid": 0}

    _public, option, target_card = pairs[0]
    original_logical = target_card.logical_object_id
    card_name = target_card.printed_name
    response: dict[str, Any] = {
        "card": target_card.ref,
        "cost_option": option["id"],
        "auto_pay": True,
        "from": intent.origin,
    }
    for field in ("face", "cast_method"):
        if option.get(field) is not None:
            response[field] = option[field]

    with sink.transaction():
        commit_resolving_cast(
            sink,
            actor=actor,
            response=response,
            origin=intent.origin,
            payment_id=f"{intent.stack_ref}:anrakyr:{original_logical}",
            force_without_mana_cost=True,
        )
        life_paid = 0
        if mana_value > 0:
            pay_life_cost(
                sink,
                actor,
                mana_value,
                source_ref=intent.source_ref,
                recorded_by_caller=True,
            )
            life_paid = mana_value

    _emit_event(
        sink,
        ANRAKYR_EVENT,
        (
            f"{actor} paid {life_paid} life to cast {card_name} "
            f"from {intent.origin} via {ANRAKYR_NAME}."
        ),
        {
            "controller": actor,
            "cast": True,
            "card_ref": intent.card_ref,
            "card_name": card_name,
            "origin": intent.origin,
            "mana_value": mana_value,
            "life_paid": life_paid,
        },
        actor=actor,
        changed_players=[actor],
    )
    return {
        "cast": True,
        "card_ref": intent.card_ref,
        "card_name": card_name,
        "origin": intent.origin,
        "mana_value": mana_value,
        "life_paid": life_paid,
    }


def _execute_chaos_mutation(
    sink: Any,
    intent: ChaosMutationIntent,
) -> dict[str, Any]:
    had_targets = bool(intent.targets)
    if not had_targets:
        _emit_event(
            sink,
            CHAOS_MUTATION_EVENT,
            f"{CHAOS_MUTATION_NAME} resolved with no targets.",
            {
                "controller": intent.actor,
                "fizzled": False,
                "exiled_refs": (),
                "results": (),
            },
            actor=intent.actor,
            changed_players=[intent.actor],
        )
        return {"fizzled": False, "exiled_refs": (), "results": ()}

    # Revalidate targets on resolution (CR 608.2b) & enforce different controllers.
    legal_targets: list[tuple[str, Any]] = []
    seen_controllers: set[str] = set()
    for ref, expected_logical_id in intent.targets:
        card = _card_by_ref(sink, ref)
        if (
            card is None
            or card.zone != "battlefield"
            or getattr(card, "phased_out", False)
            or not is_creature_card(sink, card)
            or (
                expected_logical_id is not None
                and card.logical_object_id != expected_logical_id
            )
        ):
            continue
        controller = str(card.controller)
        if controller in seen_controllers:
            raise SemanticNodeError(
                f"{CHAOS_MUTATION_NAME}: targets must be controlled by different players"
            )
        seen_controllers.add(controller)
        legal_targets.append((controller, card))

    if not legal_targets:
        _emit_event(
            sink,
            CHAOS_MUTATION_EVENT,
            f"{CHAOS_MUTATION_NAME} fizzled: all targets are illegal.",
            {
                "controller": intent.actor,
                "fizzled": True,
                "exiled_refs": (),
                "results": (),
            },
            actor=intent.actor,
            changed_players=[intent.actor],
        )
        return {"fizzled": True, "exiled_refs": (), "results": ()}

    # Order legal targets in APNAP order by their controller.
    order_index = {
        seat: idx for idx, seat in enumerate(_active_apnap_seats(sink, intent.actor))
    }
    legal_targets.sort(key=lambda pair: order_index.get(pair[0], len(order_index)))

    # Step 1: Exile all legal target creatures (remembering each controller & logical id).
    exiled_entries: list[tuple[str, str, str]] = []
    exiled_refs: list[str] = []
    for controller, card in legal_targets:
        logical_id = str(card.logical_object_id)
        card_ref = str(card.ref)
        sink.move_card(card.object_id, "exile", reason=intent.reason)
        exiled_entries.append((controller, card_ref, logical_id))
        exiled_refs.append(card_ref)

    # Step 2: For each creature exiled this way, reveal from top of controller's
    # library until a creature card is revealed, put it onto the battlefield,
    # then put the rest on the bottom in a deterministic random order.
    results: list[dict[str, Any]] = []
    changed_players: list[str] = [intent.actor]
    seed = getattr(getattr(sink.state, "config", None), "seed", 0)
    revision = getattr(sink.state, "revision", 0)
    event_seq = getattr(sink.state, "event_sequence", 0)

    for controller, exiled_ref, exiled_logical_id in exiled_entries:
        if controller not in changed_players:
            changed_players.append(controller)
        player_obj = sink.state.players.get(controller)
        if player_obj is None or not player_obj.in_game:
            results.append(
                {
                    "controller": controller,
                    "exiled_ref": exiled_ref,
                    "revealed_refs": (),
                    "put_onto_battlefield_ref": None,
                    "bottomed_refs": (),
                }
            )
            continue

        library_ids = list(player_obj.zones.get("library") or ())
        revealed_cards: list[Any] = []
        non_creature_ids: list[str] = []
        hit_card: Any | None = None
        consumed_count = 0

        # Index -1 is top of library, 0 is bottom.
        for oid in reversed(library_ids):
            consumed_count += 1
            lib_card = sink.state.cards.get(oid)
            if lib_card is None:
                continue
            revealed_cards.append(lib_card)
            if is_creature_card(sink, lib_card):
                hit_card = lib_card
                break
            non_creature_ids.append(oid)

        unrevealed_ids = (
            library_ids[: len(library_ids) - consumed_count]
            if consumed_count < len(library_ids)
            else []
        )

        # Deterministic random shuffle of the non-creature revealed cards.
        rng = Random(
            f"{seed}|p2_b3_32:chaos_mutation:v1|{revision}|{event_seq}|"
            f"{controller}|{exiled_logical_id}"
        )
        shuffled_bottom_ids = list(non_creature_ids)
        rng.shuffle(shuffled_bottom_ids)

        # Update library order: shuffled rest on bottom (index 0..), unrevealed on top.
        player_obj.zones["library"] = shuffled_bottom_ids + unrevealed_ids

        put_ref: str | None = None
        if hit_card is not None:
            # Put hit_card back in library momentarily if move_card expects it in zones["library"].
            player_obj.zones["library"].append(hit_card.object_id)
            moved = sink.move_card(
                hit_card.object_id,
                "battlefield",
                controller=controller,
                reason=intent.reason,
            )
            put_ref = str(getattr(moved, "ref", hit_card.ref))

        revealed_refs = tuple(str(c.ref) for c in revealed_cards)
        bottomed_refs = tuple(
            str(sink.state.cards[oid].ref)
            for oid in shuffled_bottom_ids
            if oid in sink.state.cards
        )
        results.append(
            {
                "controller": controller,
                "exiled_ref": exiled_ref,
                "revealed_refs": revealed_refs,
                "put_onto_battlefield_ref": put_ref,
                "bottomed_refs": bottomed_refs,
            }
        )

    _emit_event(
        sink,
        CHAOS_MUTATION_EVENT,
        (
            f"{CHAOS_MUTATION_NAME} exiled {len(exiled_refs)} creature(s) and "
            f"polymorphed {len(results)} controller(s)."
        ),
        {
            "controller": intent.actor,
            "fizzled": False,
            "exiled_refs": tuple(exiled_refs),
            "results": tuple(results),
        },
        actor=intent.actor,
        changed_players=changed_players,
    )
    return {
        "fizzled": False,
        "exiled_refs": tuple(exiled_refs),
        "results": tuple(results),
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_32_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == ANRAKYR_OP:
        if raw_effect.get("p2_b3_32_version") != 1:
            raise ValueError("Anrakyr the Traveller effect requires p2_b3_32_version == 1")
        ctx = getattr(item, "context", None) or {}
        source_obj_id = getattr(item, "source_object_id", None)
        source_card = host.state.cards.get(source_obj_id) if source_obj_id else None
        source_ref = ctx.get("source_ref") or (source_card.ref if source_card is not None else None)
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_stack_ref": item.ref,
            "_source_ref": source_ref,
        }

    if op == CHAOS_MUTATION_OP:
        if raw_effect.get("p2_b3_32_version") != 1:
            raise ValueError("Chaos Mutation effect requires p2_b3_32_version == 1")
        raw_targets = raw_effect.get("_targets")
        if raw_targets is None:
            raw_targets = list(getattr(item, "targets", ()) or ())
        seen_controllers: set[str] = set()
        bound_targets: list[tuple[str, str | None]] = []
        for entry in raw_targets:
            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                ref = str(entry[0])
                logical_id = str(entry[1]) if entry[1] is not None else None
            else:
                ref = str(entry)
                card = _card_by_ref(host, ref)
                logical_id = card.logical_object_id if card is not None else None
            card = _card_by_ref(host, ref)
            if card is not None and card.zone == "battlefield":
                ctrl = str(card.controller)
                if ctrl in seen_controllers:
                    raise ValueError(
                        f"{CHAOS_MUTATION_NAME}: targets must be controlled by different players"
                    )
                seen_controllers.add(ctrl)
            bound_targets.append((ref, logical_id))
        ctx = getattr(item, "context", None) or {}
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_targets": tuple(bound_targets),
            "_source_object_id": getattr(item, "source_object_id", None),
            "_source_logical_object_id": ctx.get("source_logical_object_id"),
        }

    return None


__all__ = [
    "P2_B2_22_CAPABILITIES",
    "P2_B2_22_HANDLERS",
    "P2_B2_22_INTENT_TYPES",
    "P2_B2_22_OPS",
    "P2_B2_22_ORACLE_IDS",
    "SUSAN_FOREMAN_CAPABILITY",
    "SUSAN_FOREMAN_CHOICE_HANDLER_ID",
    "SUSAN_FOREMAN_HANDLER_ID",
    "SUSAN_FOREMAN_NAME",
    "SUSAN_FOREMAN_OP",
    "SUSAN_FOREMAN_ORACLE_ID",
    "SUSAN_FOREMAN_RUNTIME_DEPS",
    "SUSAN_FOREMAN_TEMPLATE_ID",
    "SUSAN_PLANAR_DECK_ANNOTATION_KEY",
    "SusanForemanPlaneswalkIntent",
    "SusanForemanPlaneswalkNoopHandler",
    "TEGAN_JOVANKA_CAPABILITY",
    "TEGAN_JOVANKA_CHOICE_HANDLER_ID",
    "TEGAN_JOVANKA_NAME",
    "TEGAN_JOVANKA_OP",
    "TEGAN_JOVANKA_ORACLE_ID",
    "TEGAN_JOVANKA_RUNTIME_DEPS",
    "TEGAN_JOVANKA_TEMPLATE_ID",
    "TeganBraveHeartIntent",
    "active_susan_foreman_sources",
    "active_tegan_jovanka_sources",
    "bind_p2_b2_22_effect",
    "bind_susan_planeswalk_effect",
    "bind_tegan_brave_heart_effect",
    "execute_p2_b2_22_intent",
    "execute_susan_foreman_planeswalk_intent",
    "execute_tegan_brave_heart_intent",
    "is_historic_card",
    "is_historic_creature_card",
    "is_historic_type_line",
    "perform_ordinary_planeswalk",
    "planar_deck_snapshot",
    "setup_planar_deck",
    "tegan_jovanka_attack_trigger_items",
    "trigger_planeswalk_action",
    "ANRAKYR_CAPABILITY",
    "ANRAKYR_EVENT",
    "ANRAKYR_HANDLER_ID",
    "ANRAKYR_NAME",
    "ANRAKYR_OP",
    "ANRAKYR_ORACLE_ID",
    "ANRAKYR_TEMPLATE_ID",
    "AnrakyrCastArtifactIntent",
    "CHAOS_MUTATION_CAPABILITY",
    "CHAOS_MUTATION_EVENT",
    "CHAOS_MUTATION_HANDLER_ID",
    "CHAOS_MUTATION_NAME",
    "CHAOS_MUTATION_OP",
    "CHAOS_MUTATION_ORACLE_ID",
    "CHAOS_MUTATION_TEMPLATE_ID",
    "ChaosMutationIntent",
    "P2_B3_32_INTENT_TYPES",
    "P2_B3_32_OPS",
    "P2_B3_32_ORACLE_IDS",
    "bind_p2_b3_32_effect",
    "card_mana_value",
    "execute_p2_b3_32_intent",
    "is_artifact_card",
    "is_artifact_row",
    "is_creature_card",
]
