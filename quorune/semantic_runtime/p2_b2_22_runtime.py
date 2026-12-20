"""Stage B live CommanderEngine runtimes, bindings, and intents for P2 ``p2-sb-42`` (``p2-b2-22``).

Covers 2 ``format.commander`` (``Doctor's companion``) cards from WHO:
1. Susan Foreman (``0f21f3b1-aee9-4272-ad02-067aa5f6a7c8``)
   - Node 0: If you would planeswalk, instead look at the top two cards of your planar
     deck, put one on the bottom of your planar deck and the other on top, then planeswalk.
     (CR 614.1a, CR 614.5, CR 614.7, CR 901.14, CR 901.15; Scryfall 2023-10-13.)
   - Node 1: ``{T}: Add {G}.`` (already exact & trusted via ``mana.activated.fixed_output``).
   - Node 2: ``Doctor's companion`` (already exact & trusted via
     ``format.commander.pairing.doctors_companion``).
2. Tegan Jovanka (``ac46f435-5b25-4b46-b89f-175bca81b9ad``)
   - Node 0: Brave Heart — Whenever you attack, target attacking historic creature gets
     +1/+1 and gains indestructible until end of turn. (Artifacts, legendaries, and Sagas
     are historic.)
     (CR 508.3d, CR 603.2, CR 608.2b, CR 613.1f, CR 613.4c, CR 700.6, CR 702.12a-b;
     Scryfall 2023-10-13.)
   - Node 1: ``Doctor's companion`` (already exact & trusted via
     ``format.commander.pairing.doctors_companion``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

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
    from ..model import StackItem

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
    if not type_line:
        return False
    card_types, subtypes, supertypes = type_parts(type_line)
    return (
        "artifact" in card_types
        or "legendary" in supertypes
        or "saga" in subtypes
    )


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
    from ..model import StackItem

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
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.target_ref,
                self.expected_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("Tegan Jovanka Brave Heart intent requires nonempty identities")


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
]
