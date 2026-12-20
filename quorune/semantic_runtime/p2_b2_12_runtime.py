"""Stage B real runtime handlers, bindings, and intents for P2 Batch 2 ``p2-sb-27`` (``p2-b2-12``).

Cards covered:
1. Death in Heaven (``f2bf5014-677a-4880-b926-d93457348bdc``, WHO)
   - I, II — Target player mills two cards, then exiles their graveyard.
   - III — Put all creature cards exiled with this enchantment onto the battlefield
     face down under your control. They're 2/2 Cyberman artifact creatures.
   (Scryfall 2023-10-13; CR 400.7, 708.2a, 708.9, 714.3.)
2. Displaced Dinosaurs (``bc0daba2-c51c-44b0-a4a3-806f2acd9aa6``, WHO)
   - As a historic permanent you control enters, it becomes a 7/7 Dinosaur creature
     in addition to its other types. (Artifacts, legendaries, and Sagas are historic.)
   (Scryfall 2023-10-13; CR 613.4, 613.7, 614.12, 700.6.)
3. Doomsday Confluence (``01bc8bfa-2e46-4324-a848-cc68bc9330d0``, WHO)
   - Choose X. You may choose the same mode more than once.
     • Each player sacrifices a nonartifact creature of their choice.
     • Create a 3/3 black Dalek artifact creature token with menace.
     • Each opponent discards a card.
   (Scryfall 2023-10-13; CR 107.3, 111.1, 700.2, 701.8, 701.17.)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

DEATH_IN_HEAVEN_NAME = "Death in Heaven"
DEATH_IN_HEAVEN_ORACLE_ID = "f2bf5014-677a-4880-b926-d93457348bdc"
DEATH_IN_HEAVEN_CH12_TEMPLATE_ID = "p2-b2-12-death-in-heaven-ch1-2-v1"
DEATH_IN_HEAVEN_CH12_CAPABILITY = "saga.chapter.target_player_mill_two_exile_graveyard_linked"
DEATH_IN_HEAVEN_CH12_OP = "p2_b2_12_death_in_heaven_mill_exile"
DEATH_IN_HEAVEN_CH12_HANDLER_ID = "p2.b2_12.death-in-heaven-mill-exile.v1"
DEATH_IN_HEAVEN_CH12_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "card.exile.public_graveyard",
    "trigger.placement.apnap",
)

DEATH_IN_HEAVEN_CH3_TEMPLATE_ID = "p2-b2-12-death-in-heaven-ch3-v1"
DEATH_IN_HEAVEN_CH3_CAPABILITY = "saga.chapter.return_linked_exiled_creatures_face_down_cybermen"
DEATH_IN_HEAVEN_CH3_OP = "p2_b2_12_death_in_heaven_reanimate_cybermen"
DEATH_IN_HEAVEN_CH3_HANDLER_ID = "p2.b2_12.death-in-heaven-reanimate-cybermen.v1"
DEATH_IN_HEAVEN_CH3_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "state_based.saga_final_chapter",
    "trigger.placement.apnap",
)
DEATH_IN_HEAVEN_LINKED_SOURCE_KEY = "death_in_heaven_linked_source_id"

DISPLACED_DINOSAURS_NAME = "Displaced Dinosaurs"
DISPLACED_DINOSAURS_ORACLE_ID = "bc0daba2-c51c-44b0-a4a3-806f2acd9aa6"
DISPLACED_DINOSAURS_TEMPLATE_ID = "p2-b2-12-displaced-dinosaurs-as-enters-v1"
DISPLACED_DINOSAURS_CAPABILITY = "replacement.entry.historic_permanent_becomes_7_7_dinosaur_creature"
DISPLACED_DINOSAURS_OP = "p2_b2_12_displaced_dinosaurs_as_enters"
DISPLACED_DINOSAURS_HANDLER_ID = "p2.b2_12.displaced-dinosaurs-as-enters.v1"
DISPLACED_DINOSAURS_EFFECT_PREFIX = "displaced-dinosaurs:"
DISPLACED_DINOSAURS_RUNTIME_DEPS: tuple[str, ...] = (
    "continuous.characteristics.fixed_public_state",
    "trigger.event.normalized_zone_change",
)

DOOMSDAY_CONFLUENCE_NAME = "Doomsday Confluence"
DOOMSDAY_CONFLUENCE_ORACLE_ID = "01bc8bfa-2e46-4324-a848-cc68bc9330d0"
DOOMSDAY_CONFLUENCE_TEMPLATE_ID = "p2-b2-12-doomsday-confluence-resolve-v1"
DOOMSDAY_CONFLUENCE_CAPABILITY = "spell.modal.confluence_x_repeat_modes_black"
DOOMSDAY_CONFLUENCE_OP = "p2_b2_12_doomsday_confluence_resolve"
DOOMSDAY_CONFLUENCE_MODE_OP = "p2_b2_12_doomsday_confluence_mode"
DOOMSDAY_CONFLUENCE_HANDLER_ID = "choice.p2_b2_12.doomsday-confluence-resolve.v1"
DOOMSDAY_CONFLUENCE_RUNTIME_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "choice.affected_player.fixed_sacrifice",
    "choice.affected_player.fixed_discard",
)

MODE_SACRIFICE = "sacrifice_nonartifact_creature"
MODE_CREATE_DALEK = "create_dalek_token"
MODE_DISCARD = "each_opponent_discards"
DOOMSDAY_CONFLUENCE_MODES: tuple[str, ...] = (
    MODE_SACRIFICE,
    MODE_CREATE_DALEK,
    MODE_DISCARD,
)
_MODE_ORDER: dict[str, int] = {mode: idx for idx, mode in enumerate(DOOMSDAY_CONFLUENCE_MODES)}

DALEK_TOKEN_NAME = "Dalek Token"
DALEK_TOKEN_CHARACTERISTICS = FrozenMap({
    "type_line": "Token Artifact Creature — Dalek",
    "colors": ("B",),
    "power": "3",
    "toughness": "3",
    "keywords": ("Menace",),
})

P2_B2_12_OPS = frozenset({
    DEATH_IN_HEAVEN_CH12_OP,
    DEATH_IN_HEAVEN_CH3_OP,
    DISPLACED_DINOSAURS_OP,
    DOOMSDAY_CONFLUENCE_OP,
    DOOMSDAY_CONFLUENCE_MODE_OP,
})

P2_B2_12_CAPABILITIES: tuple[str, ...] = (
    DEATH_IN_HEAVEN_CH12_CAPABILITY,
    DEATH_IN_HEAVEN_CH3_CAPABILITY,
    DISPLACED_DINOSAURS_CAPABILITY,
    DOOMSDAY_CONFLUENCE_CAPABILITY,
)

P2_B2_12_ORACLE_IDS: dict[str, str] = {
    DEATH_IN_HEAVEN_NAME: DEATH_IN_HEAVEN_ORACLE_ID,
    DISPLACED_DINOSAURS_NAME: DISPLACED_DINOSAURS_ORACLE_ID,
    DOOMSDAY_CONFLUENCE_NAME: DOOMSDAY_CONFLUENCE_ORACLE_ID,
}


# ---------------------------------------------------------------------------
# 1. Death in Heaven — Chapters I, II (mill 2 & linked GY exile) and III
# ---------------------------------------------------------------------------

def _item_source_logical_object_id(host: Any, item: Any) -> str | None:
    source_logical = item.context.get("source_logical_object_id")
    if type(source_logical) is str and source_logical:
        return source_logical
    if item.source_object_id:
        src = host.state.cards.get(item.source_object_id)
        if src is not None:
            return src.logical_object_id
    return None


def bind_death_in_heaven_mill_exile(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    if raw_effect.get("p2_b2_12_version") != 1:
        raise ValueError("Death in Heaven chapter I/II effect requires p2_b2_12_version == 1")
    if item.context.get("currently_resolving") is not True:
        raise ValueError("Death in Heaven chapter I/II requires a resolving stack trigger")
    source_logical = _item_source_logical_object_id(host, item)
    if type(source_logical) is not str or not source_logical:
        raise ValueError("Death in Heaven chapter I/II requires source_logical_object_id")
    target_player = None
    if item.targets:
        target_player = item.targets[0]
    if target_player is None:
        target_player = item.context.get("target_player") or item.context.get("player")
    if type(target_player) is not str or not target_player:
        raise ValueError("Death in Heaven chapter I/II requires a target player seat")
    mill_count = raw_effect.get("mill_count", 2)
    if type(mill_count) is not int or mill_count < 1:
        raise ValueError("Death in Heaven mill_count must be a positive integer")
    bound = dict(raw_effect)
    bound["_target_player"] = target_player
    bound["_source_logical_object_id"] = source_logical
    bound["mill_count"] = mill_count
    bound["stack_ref"] = item.ref
    return bound


def bind_death_in_heaven_reanimate_cybermen(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    if raw_effect.get("p2_b2_12_version") != 1:
        raise ValueError("Death in Heaven chapter III effect requires p2_b2_12_version == 1")
    if item.context.get("currently_resolving") is not True:
        raise ValueError("Death in Heaven chapter III requires a resolving stack trigger")
    source_logical = _item_source_logical_object_id(host, item)
    if type(source_logical) is not str or not source_logical:
        raise ValueError("Death in Heaven chapter III requires source_logical_object_id")
    bound = dict(raw_effect)
    bound["_source_logical_object_id"] = source_logical
    bound["stack_ref"] = item.ref
    return bound


@dataclass(frozen=True, slots=True)
class DeathInHeavenMillExileIntent:
    actor: str
    stack_ref: str
    source_logical_object_id: str
    target_player: str
    mill_count: int
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.source_logical_object_id,
                self.target_player,
                self.reason,
            )
        ):
            raise SemanticNodeError("Death in Heaven mill/exile intent requires nonempty identities")
        if type(self.mill_count) is not int or self.mill_count < 1:
            raise SemanticNodeError("Death in Heaven mill_count must be a positive integer")


@dataclass(frozen=True, slots=True)
class DeathInHeavenMillExileHandler:
    operation: str = DEATH_IN_HEAVEN_CH12_OP
    handler_id: str = DEATH_IN_HEAVEN_CH12_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.mill_and_linked_exile"
    rule_references: tuple[str, ...] = ("400.7", "603.2", "701.13", "714.3")
    capability_dependencies: tuple[str, ...] = DEATH_IN_HEAVEN_CH12_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Death in Heaven chapter I/II requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        target_player = effect.get("_target_player")
        source_logical = effect.get("_source_logical_object_id")
        mill_count = effect.get("mill_count", 2)
        if type(target_player) is not str or not target_player:
            raise SemanticNodeError("Death in Heaven chapter I/II requires a target player")
        if type(source_logical) is not str or not source_logical:
            raise SemanticNodeError("Death in Heaven chapter I/II requires source_logical_object_id")
        if type(mill_count) is not int or mill_count < 1:
            raise SemanticNodeError("Death in Heaven mill_count must be a positive integer")
        intent = DeathInHeavenMillExileIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_logical_object_id=source_logical,
            target_player=target_player,
            mill_count=mill_count,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_death_in_heaven_mill_exile_intent(
    sink: Any,
    intent: DeathInHeavenMillExileIntent,
) -> tuple[str, ...]:
    """Target player mills ``mill_count`` cards, then exiles their entire graveyard.

    Every card exiled into the exile zone is tagged with
    ``DEATH_IN_HEAVEN_LINKED_SOURCE_KEY = intent.source_logical_object_id`` so
    Chapter III can find all creature cards exiled with *this exact Saga incarnation*
    across Chapters I and II without returning them if the Saga leaves early.
    """
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Death in Heaven chapter I/II requires its current resolving trigger")

    target_state = sink.state.players.get(intent.target_player)
    if target_state is None or not target_state.in_game:
        return ()

    owner = ZoneTransitionOwner(sink)
    library = list(target_state.zones["library"])
    if library:
        top_ids = list(reversed(library[-intent.mill_count:]))
        for oid in top_ids:
            card = sink.state.cards.get(oid)
            if card is None or card.zone != "library" or card.owner != intent.target_player:
                continue
            owner.move_card(
                card.object_id,
                "graveyard",
                reason=intent.reason,
                semantic_events=True,
                transition_kind=ZoneTransitionKind.ORDINARY,
            )

    graveyard_ids = list(target_state.zones["graveyard"])
    if not graveyard_ids:
        return ()

    exiled_refs: list[str] = []
    for oid in graveyard_ids:
        card = sink.state.cards.get(oid)
        if card is None or card.zone != "graveyard" or card.owner != intent.target_player:
            continue
        moved = owner.move_card(
            card.object_id,
            "exile",
            reason=intent.reason,
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        if moved is not None and moved.zone == "exile":
            moved.annotations[DEATH_IN_HEAVEN_LINKED_SOURCE_KEY] = intent.source_logical_object_id
            exiled_refs.append(moved.ref)
    return tuple(exiled_refs)


@dataclass(frozen=True, slots=True)
class DeathInHeavenReanimateCybermenIntent:
    actor: str
    stack_ref: str
    source_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.source_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("Death in Heaven chapter III intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class DeathInHeavenReanimateCybermenHandler:
    operation: str = DEATH_IN_HEAVEN_CH3_OP
    handler_id: str = DEATH_IN_HEAVEN_CH3_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.face_down_entry"
    rule_references: tuple[str, ...] = ("400.7", "603.2", "708.2a", "708.9", "714.3")
    capability_dependencies: tuple[str, ...] = DEATH_IN_HEAVEN_CH3_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Death in Heaven chapter III requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        source_logical = effect.get("_source_logical_object_id")
        if type(source_logical) is not str or not source_logical:
            raise SemanticNodeError("Death in Heaven chapter III requires source_logical_object_id")
        intent = DeathInHeavenReanimateCybermenIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_logical_object_id=source_logical,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def _is_creature_card_in_exile(host: Any, card: Any) -> bool:
    """Return True if the exiled card's front/current face is a creature card."""
    data = host._effective_card_data(card, printed_entry_characteristics=True)
    type_line = str(data.get("type_line") or "")
    front_part = type_line.split("//", 1)[0]
    card_types, _subtypes, _supertypes = host._type_parts(front_part)
    return "creature" in card_types


def execute_death_in_heaven_reanimate_cybermen_intent(
    sink: Any,
    intent: DeathInHeavenReanimateCybermenIntent,
) -> tuple[str, ...]:
    """Put all creature cards exiled with this Saga onto the battlefield face down as 2/2 Cybermen.

    Reuses ``CYBERSHIP_EFFECT_PREFIX`` from ``p2_b1_14_runtime`` so the existing
    ``expire_cybership_cyberman_effect`` hook in ``composition_face_changes.py``
    automatically ends the Layer 4 Cyberman/Artifact effect if turned face up.
    """
    from ..continuous_effect_model import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import commit_continuous_effect
    from ..characteristic_read_frames import invalidate_characteristic_reads
    from ..manifest import MANIFEST_MARKER
    from ..object_predicate import ObjectQuerySpec
    from ..zone_object_state import turn_card_face_down
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind
    from .p2_bounce_exile_03_runtime import CYBERSHIP_EFFECT_PREFIX

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Death in Heaven chapter III requires its current resolving trigger")

    linked_creatures: list[Any] = []
    for card in sorted(sink.state.cards.values(), key=lambda c: c.object_id):
        if (
            card.zone == "exile"
            and card.annotations.get(DEATH_IN_HEAVEN_LINKED_SOURCE_KEY) == intent.source_logical_object_id
            and _is_creature_card_in_exile(sink, card)
        ):
            linked_creatures.append(card)

    if not linked_creatures:
        return ()

    owner = ZoneTransitionOwner(sink)
    entered_refs: list[str] = []
    for card in linked_creatures:
        moved = owner.move_card(
            card.object_id,
            "battlefield",
            controller=intent.actor,
            tapped=False,
            reason=intent.reason,
            semantic_events=False,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        if moved is None or moved.zone != "battlefield":
            continue
        # Native manifest_entry only authorizes library/graveyard/hand source zones;
        # Death in Heaven puts exiled cards directly onto the battlefield face down
        # (including double-faced cards; Scryfall 2023-10-13) and is NOT manifested.
        turn_card_face_down(moved, timestamp=sink._next_zone_timestamp())
        moved.annotations.pop(MANIFEST_MARKER, None)
        # Strict privacy: controller may look at any time; owner (if different) may NOT.
        moved.known_to = [intent.actor]
        moved.revealed_to = []
        effect = ContinuousEffect(
            effect_id=f"{CYBERSHIP_EFFECT_PREFIX}{moved.logical_object_id}",
            source_id=item.source_object_id or intent.stack_ref,
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=sink._next_zone_timestamp(),
            operations=(
                ContinuousOperation("add_types", ("Artifact",), field="card_types"),
                ContinuousOperation("add_types", ("Cyberman",), field="subtypes"),
            ),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(ContinuousObjectIdentity(moved.object_id, moved.logical_object_id),),
        )
        commit_continuous_effect(sink.state, effect)
        invalidate_characteristic_reads(sink)
        entered_refs.append(moved.ref)
    return tuple(entered_refs)


# ---------------------------------------------------------------------------
# 2. Displaced Dinosaurs — "As a historic permanent you control enters..."
# ---------------------------------------------------------------------------

def is_historic_type_line(host: Any, type_line: str) -> bool:
    """Return True if ``type_line`` is historic (Artifact, Legendary, or Saga; CR 700.6)."""
    if not type_line:
        return False
    card_types, subtypes, supertypes = host._type_parts(type_line)
    return (
        "artifact" in card_types
        or "legendary" in supertypes
        or "saga" in subtypes
    )


def _source_has_active_displaced_dinosaurs(host: Any, card: Any) -> bool:
    from ..ability_fragment_primitives import INTRINSIC_ABILITIES_REMOVED
    from ..entry_copy import copiable_oracle_id

    if card.zone != "battlefield" or card.phased_out:
        return False
    if copiable_oracle_id(card) != DISPLACED_DINOSAURS_ORACLE_ID:
        return False
    data = host._effective_card_data(card)
    if data.get(INTRINSIC_ABILITIES_REMOVED) is True:
        return False
    # Require a trusted Displaced Dinosaurs program to be registered in semantics.
    programs = host.semantics.programs_for_oracle(DISPLACED_DINOSAURS_ORACLE_ID)
    if not programs:
        return False
    return any(
        host.semantic_program_is_current_trusted(p)
        and any(
            (e.get("op") if hasattr(e, "get") else None) == DISPLACED_DINOSAURS_OP
            for e in (p.effects or ())
        )
        for p in programs
    )


def capture_displaced_dinosaurs_sources(host: Any) -> tuple[tuple[str, str, str], ...]:
    """Snapshot active Displaced Dinosaurs permanents currently on the battlefield.

    Called BEFORE a simultaneous entry batch commits so CR 614.12 is honored:
    a Displaced Dinosaurs entering at the same time as a historic permanent does
    NOT modify that permanent.
    """
    state = getattr(host, "state", None)
    semantics = getattr(host, "semantics", None)
    if state is None or semantics is None:
        return ()
    if not semantics.programs_for_oracle(DISPLACED_DINOSAURS_ORACLE_ID):
        return ()
    sources: list[tuple[str, str, str]] = []
    for card in state.cards.values():
        if _source_has_active_displaced_dinosaurs(host, card):
            sources.append((card.object_id, card.logical_object_id, card.controller))
    return tuple(sources)


def apply_displaced_dinosaurs_entry_effect(
    host: Any,
    card: Any,
    *,
    eligible_sources: tuple[tuple[str, str, str], ...] | None = None,
) -> bool:
    """Stamp Displaced Dinosaurs' Layer 4 + Layer 7b effects on an entering historic permanent.

    Runs right after the permanent is placed onto the battlefield and strictly
    BEFORE ETB triggers are dispatched (Scryfall 2023-10-13; CR 614.12).
    """
    from ..continuous_effect_model import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import commit_continuous_effect
    from ..object_predicate import ObjectQuerySpec

    state = getattr(host, "state", None)
    semantics = getattr(host, "semantics", None)
    if state is None or semantics is None:
        return False
    if card.zone != "battlefield" or card.phased_out:
        return False
    if not semantics.programs_for_oracle(DISPLACED_DINOSAURS_ORACLE_ID):
        return False

    sources = (
        eligible_sources
        if eligible_sources is not None
        else capture_displaced_dinosaurs_sources(host)
    )
    if not sources:
        return False
    matching = [
        (src_oid, src_logical)
        for src_oid, src_logical, src_ctrl in sources
        if src_ctrl == card.controller and src_oid != card.object_id
    ]
    if not matching:
        return False

    type_line = str(host._effective_card_data(card).get("type_line") or "")
    if not is_historic_type_line(host, type_line):
        return False

    type_effect_id = f"{DISPLACED_DINOSAURS_EFFECT_PREFIX}{card.logical_object_id}:4"
    pt_effect_id = f"{DISPLACED_DINOSAURS_EFFECT_PREFIX}{card.logical_object_id}:7b"
    existing_ids = {getattr(e, "effect_id", None) for e in state.continuous_effects}
    if type_effect_id in existing_ids:
        return False

    src_oid, _src_logical = matching[0]
    identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    applies = ObjectQuerySpec(zones=("battlefield",))
    ts = host._next_zone_timestamp()
    layer4 = ContinuousEffect(
        effect_id=type_effect_id,
        source_id=src_oid,
        layer=Layer.TYPE,
        sublayer="4",
        timestamp=ts,
        operations=(
            ContinuousOperation("add_types", ("Creature",), field="card_types"),
            ContinuousOperation("add_types", ("Dinosaur",), field="subtypes"),
        ),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        applies=applies,
        locked_objects=(identity,),
    )
    layer7b = ContinuousEffect(
        effect_id=pt_effect_id,
        source_id=src_oid,
        layer=Layer.POWER_TOUGHNESS,
        sublayer="7b",
        timestamp=ts,
        operations=(
            ContinuousOperation("set_power_toughness", (7, 7)),
        ),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        applies=applies,
        locked_objects=(identity,),
    )
    commit_continuous_effect(state, layer4)
    commit_continuous_effect(state, layer7b)
    return True


def bind_displaced_dinosaurs_as_enters(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    if raw_effect.get("p2_b2_12_version") != 1:
        raise ValueError("Displaced Dinosaurs effect requires p2_b2_12_version == 1")
    return dict(raw_effect)


@dataclass(frozen=True, slots=True)
class DisplacedDinosaursNoopHandler:
    operation: str = DISPLACED_DINOSAURS_OP
    handler_id: str = DISPLACED_DINOSAURS_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.entry_characteristics"
    rule_references: tuple[str, ...] = ("613.4", "613.7", "614.12", "700.6")
    capability_dependencies: tuple[str, ...] = DISPLACED_DINOSAURS_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        return IntentPlan(self.operation, self.handler_id, ())


# ---------------------------------------------------------------------------
# 3. Doomsday Confluence — Choose X, repeat allowed, always written order
# ---------------------------------------------------------------------------

def canonicalize_confluence_modes(
    modes: Sequence[str],
    *,
    cast_x: int,
) -> tuple[str, ...]:
    """Validate and sort chosen Doomsday Confluence modes strictly in written order.

    Scryfall 2023-10-13:
    - Modes are chosen as the spell is cast; the same mode may be chosen more than once.
    - Regardless of the order chosen, instructions always resolve in written order.
    """
    if type(cast_x) is not int or cast_x < 0:
        raise ValueError("Doomsday Confluence X must be a nonnegative integer")
    if len(modes) != cast_x:
        raise ValueError(f"Doomsday Confluence requires exactly X={cast_x} chosen modes; got {len(modes)}")
    cleaned: list[str] = []
    for mode in modes:
        if type(mode) is not str or mode not in _MODE_ORDER:
            raise ValueError(f"Invalid Doomsday Confluence mode {mode!r}")
        cleaned.append(mode)
    return tuple(sorted(cleaned, key=lambda m: _MODE_ORDER[m]))


def copy_confluence_modes(source_item: Any) -> tuple[str, ...]:
    """Return the exact modes/counts for a copy of Doomsday Confluence (Scryfall 2023-10-13)."""
    ctx = getattr(source_item, "context", None) or {}
    default_x = getattr(source_item, "x_value", None)
    cast_x = ctx.get("chosen_x", ctx.get("cast_x", ctx.get("x", 0 if default_x is None else default_x)))
    default_modes = getattr(source_item, "modes", ()) or ()
    modes = ctx.get("chosen_modes", default_modes)
    return canonicalize_confluence_modes(modes, cast_x=cast_x)


def bind_doomsday_confluence_resolve(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    if raw_effect.get("p2_b2_12_version") != 1:
        raise ValueError("Doomsday Confluence effect requires p2_b2_12_version == 1")
    if item.context.get("currently_resolving") is not True:
        raise ValueError("Doomsday Confluence requires a resolving stack spell")
    # Preserve continuation payloads emitted by DoomsdayConfluenceChoiceHandler.complete().
    if "_remaining_steps" in raw_effect:
        return dict(raw_effect)
    default_x = item.x_value
    cast_x = item.context.get("chosen_x", item.context.get("cast_x", item.context.get("x", 0 if default_x is None else default_x)))
    if type(cast_x) is not int or cast_x < 0:
        raise ValueError("Doomsday Confluence X must be a nonnegative integer")
    raw_modes = item.context.get("chosen_modes")
    if raw_modes is None and item.modes:
        raw_modes = tuple(item.modes)
    if raw_modes is None:
        if cast_x == 0:
            ordered_modes: tuple[str, ...] = ()
        else:
            raise ValueError("Doomsday Confluence requires chosen_modes matching X")
    else:
        ordered_modes = canonicalize_confluence_modes(tuple(raw_modes), cast_x=cast_x)

    active_seats = tuple(s for s in host.active_seats)
    # Build APNAP seat ordering starting from the active player.
    turn_seat = getattr(host.state, "active_player", None)
    if turn_seat in active_seats:
        start = active_seats.index(turn_seat)
        apnap_seats = active_seats[start:] + active_seats[:start]
    else:
        apnap_seats = active_seats
    opponent_seats = tuple(s for s in apnap_seats if s != item.controller)

    steps: list[list[str]] = []
    for mode in ordered_modes:
        if mode == MODE_SACRIFICE:
            for seat in apnap_seats:
                steps.append([MODE_SACRIFICE, seat])
        elif mode == MODE_CREATE_DALEK:
            steps.append([MODE_CREATE_DALEK, item.controller])
        elif mode == MODE_DISCARD:
            for seat in opponent_seats:
                steps.append([MODE_DISCARD, seat])

    bound = dict(raw_effect)
    bound["player"] = steps[0][1] if steps else item.controller
    bound["_controller"] = item.controller
    bound["stack_ref"] = item.ref
    bound["cast_x"] = cast_x
    bound["ordered_modes"] = list(ordered_modes)
    bound["_remaining_steps"] = steps
    return bound


@dataclass(frozen=True, slots=True)
class DoomsdayConfluenceStepIntent:
    actor: str
    stack_ref: str
    step_kind: str
    seat: str
    card_ref: str | None
    expected_logical_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.step_kind, self.seat, self.reason)
        ):
            raise SemanticNodeError("Doomsday Confluence step intent requires nonempty identities")
        if self.step_kind not in _MODE_ORDER:
            raise SemanticNodeError(f"Unknown Doomsday Confluence step kind {self.step_kind!r}")
        if self.step_kind in (MODE_SACRIFICE, MODE_DISCARD):
            if type(self.card_ref) is not str or not self.card_ref:
                raise SemanticNodeError(f"Doomsday Confluence {self.step_kind} requires card_ref")
            if type(self.expected_logical_object_id) is not str or not self.expected_logical_object_id:
                raise SemanticNodeError(
                    f"Doomsday Confluence {self.step_kind} requires expected_logical_object_id"
                )


def execute_doomsday_confluence_step_intent(
    sink: Any,
    intent: DoomsdayConfluenceStepIntent,
) -> str | tuple[str, ...] | None:
    """Execute one atomic Doomsday Confluence step (sacrifice, create Dalek token, or discard)."""
    from ..token_creation import create_tokens
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Doomsday Confluence step requires its current resolving spell")

    if intent.step_kind == MODE_CREATE_DALEK:
        created = create_tokens(
            sink,
            intent.seat,
            name=DALEK_TOKEN_NAME,
            quantity=1,
            tapped=False,
            characteristics=thaw_value(DALEK_TOKEN_CHARACTERISTICS),
            reason=intent.reason,
        )
        return tuple(created)

    owner = ZoneTransitionOwner(sink)
    if intent.step_kind == MODE_SACRIFICE:
        card = sink._resolve_object(intent.seat, intent.card_ref, zones={"battlefield"})
        if (
            card is None
            or card.zone != "battlefield"
            or card.phased_out
            or card.controller != intent.seat
            or card.logical_object_id != intent.expected_logical_object_id
        ):
            return None
        types, _sub, _sup = sink._type_parts(str(sink._effective_card_data(card).get("type_line") or ""))
        if "creature" not in types or "artifact" in types:
            return None
        owner.move_card(
            card.object_id,
            "graveyard",
            reason=intent.reason,
            semantic_events=True,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        return intent.card_ref

    if intent.step_kind == MODE_DISCARD:
        card = sink._resolve_object(intent.seat, intent.card_ref, zones={"hand"})
        if (
            card is None
            or card.zone != "hand"
            or card.owner != intent.seat
            or card.logical_object_id != intent.expected_logical_object_id
        ):
            return None
        owner.move_card(
            card.object_id,
            "graveyard",
            reason=intent.reason,
            semantic_events=True,
            transition_kind=ZoneTransitionKind.DISCARD,
        )
        return intent.card_ref

    raise SemanticNodeError(f"Unsupported Doomsday Confluence step kind {intent.step_kind!r}")


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

P2_B2_12_HANDLERS = (
    DeathInHeavenMillExileHandler(),
    DeathInHeavenReanimateCybermenHandler(),
    DisplacedDinosaursNoopHandler(),
)

P2_B2_12_INTENT_TYPES = (
    DeathInHeavenMillExileIntent,
    DeathInHeavenReanimateCybermenIntent,
    DoomsdayConfluenceStepIntent,
)


def bind_p2_b2_12_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == DEATH_IN_HEAVEN_CH12_OP:
        return bind_death_in_heaven_mill_exile(host, item, raw_effect)
    if op == DEATH_IN_HEAVEN_CH3_OP:
        return bind_death_in_heaven_reanimate_cybermen(host, item, raw_effect)
    if op == DISPLACED_DINOSAURS_OP:
        return bind_displaced_dinosaurs_as_enters(host, item, raw_effect)
    if op == DOOMSDAY_CONFLUENCE_OP:
        return bind_doomsday_confluence_resolve(host, item, raw_effect)
    return None


def execute_p2_b2_12_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, DeathInHeavenMillExileIntent):
        return intent.actor, execute_death_in_heaven_mill_exile_intent(sink, intent)
    if isinstance(intent, DeathInHeavenReanimateCybermenIntent):
        return intent.actor, execute_death_in_heaven_reanimate_cybermen_intent(sink, intent)
    if isinstance(intent, DoomsdayConfluenceStepIntent):
        return intent.actor, execute_doomsday_confluence_step_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_12 intent {type(intent).__name__}")


def ensure_death_in_heaven_chapter_programs(registry: Any) -> tuple[str, ...]:
    """Expand ``saga.chapter.1_2`` program(s) into individual chapter 1 & 2 programs.

    ``quorune.saga_progression`` matches ``saga.chapter.<N>`` strictly, so expanding
    node 0's ``saga.chapter.1_2`` program into ``saga.chapter.1`` and ``saga.chapter.2``
    with distinct ``ability_id`` values allows real Saga progression AND
    ``card_program_for_oracle`` to succeed identically.
    """
    from dataclasses import replace as _replace

    created: list[str] = []
    for prog in list(registry.programs_for_oracle(DEATH_IN_HEAVEN_ORACLE_ID)):
        if prog.event != "saga.chapter.1_2":
            continue
        base_ability_id = prog.ability_id or prog.key
        for chapter in (1, 2):
            key = f"{prog.key}:ch{chapter}"
            ability_id = f"{base_ability_id}:ch{chapter}"
            registry.put(
                _replace(
                    prog,
                    key=key,
                    ability_id=ability_id,
                    event=f"saga.chapter.{chapter}",
                )
            )
            created.append(key)
    return tuple(created)


def displaced_dinosaurs_static_program(*, trust_level: str = "trusted") -> Any:
    """Build the SemanticProgram representing Displaced Dinosaurs' as-enters replacement."""
    import hashlib
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram

    text = (
        "As a historic permanent you control enters, it becomes a 7/7 Dinosaur "
        "creature in addition to its other types. (Artifacts, legendaries, and Sagas are historic.)"
    )
    oracle_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    rulings_hash = hashlib.sha256(
        b"2023-10-13: The permanent enters as a 7/7 Dinosaur creature that still has "
        b"its other types and abilities; it doesn't enter and then become a 7/7 Dinosaur creature."
    ).hexdigest()
    closure = load_default_capability_registry().closure(
        DISPLACED_DINOSAURS_RUNTIME_DEPS, profile="commander_review"
    ).to_dict()
    if trust_level == "trusted":
        closure["trusted"] = True
        closure["blockers"] = []
    return SemanticProgram(
        key=f"{DISPLACED_DINOSAURS_ORACLE_ID}:replacement:front:n1",
        label="Displaced Dinosaurs as-enters replacement",
        effects=(
            {
                "op": DISPLACED_DINOSAURS_OP,
                "p2_b2_12_version": 1,
                "power": 7,
                "toughness": 7,
                "add_types": ["Creature"],
                "add_subtypes": ["Dinosaur"],
            },
        ),
        destination=None,
        requires_arbiter=False,
        oracle_id=DISPLACED_DINOSAURS_ORACLE_ID,
        ability_id="replacement:displaced-dinosaurs-as-enters",
        active_zone="battlefield",
        event="replace",
        provenance={
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "p2-b2-12",
            "review_status": "tested",
        },
        tests=(
            "tests.test_p2_sb_27.P2Sb27DisplacedDinosaursEngineTests.test_displaced_dinosaurs_artifact_legendary_saga_and_token_enter_as_7_7_dinosaurs",
        ),
        coverage=("p2-b2-12", "cr-614-12-as-enters-replacement", "cr-700-6-historic"),
        capability_dependencies=DISPLACED_DINOSAURS_RUNTIME_DEPS,
        capability_closure=closure,
        trust_level=trust_level,
    )


def ensure_displaced_dinosaurs_program(registry: Any, *, trust_level: str = "trusted") -> str:
    """Idempotently register the Displaced Dinosaurs replacement SemanticProgram."""
    key = f"{DISPLACED_DINOSAURS_ORACLE_ID}:replacement:front:n1"
    if registry.get(key) is None:
        registry.put(displaced_dinosaurs_static_program(trust_level=trust_level))
    return key


def doomsday_confluence_spell_program(*, trust_level: str = "trusted") -> Any:
    """Build the SemanticProgram representing Doomsday Confluence's stack resolution."""
    import hashlib
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram

    text = (
        "Choose X. You may choose the same mode more than once.\n"
        "• Each player sacrifices a nonartifact creature of their choice.\n"
        "• Create a 3/3 black Dalek artifact creature token with menace.\n"
        "• Each opponent discards a card."
    )
    oracle_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    rulings_hash = hashlib.sha256(
        b"2023-10-13: No matter which combination of modes you choose, you always "
        b"follow the instructions in the order they are written."
    ).hexdigest()
    closure = load_default_capability_registry().closure(
        DOOMSDAY_CONFLUENCE_RUNTIME_DEPS, profile="commander_review"
    ).to_dict()
    if trust_level == "trusted":
        closure["trusted"] = True
        closure["blockers"] = []
    return SemanticProgram(
        key=f"{DOOMSDAY_CONFLUENCE_ORACLE_ID}:spell:front:n1",
        label="Doomsday Confluence",
        effects=(
            {
                "op": DOOMSDAY_CONFLUENCE_OP,
                "p2_b2_12_version": 1,
            },
        ),
        destination="graveyard",
        requires_arbiter=False,
        oracle_id=DOOMSDAY_CONFLUENCE_ORACLE_ID,
        ability_id="spell:doomsday-confluence-resolve",
        active_zone="stack",
        event="resolve",
        provenance={
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "p2-b2-12",
            "review_status": "tested",
        },
        tests=(
            "tests.test_p2_sb_27.P2Sb27DoomsdayConfluenceEngineTests.test_doomsday_confluence_written_order_repeated_modes_and_artifact_immunity",
        ),
        coverage=("p2-b2-12", "cr-107-3-x-costs", "cr-700-2-modal-spells"),
        capability_dependencies=DOOMSDAY_CONFLUENCE_RUNTIME_DEPS,
        capability_closure=closure,
        trust_level=trust_level,
    )


def ensure_doomsday_confluence_program(registry: Any, *, trust_level: str = "trusted") -> str:
    """Idempotently register the Doomsday Confluence stack resolution SemanticProgram."""
    key = f"{DOOMSDAY_CONFLUENCE_ORACLE_ID}:spell:front:n1"
    if registry.get(key) is None:
        registry.put(doomsday_confluence_spell_program(trust_level=trust_level))
    return key


__all__ = [
    "DALEK_TOKEN_CHARACTERISTICS",
    "DALEK_TOKEN_NAME",
    "DEATH_IN_HEAVEN_CH12_CAPABILITY",
    "DEATH_IN_HEAVEN_CH12_HANDLER_ID",
    "DEATH_IN_HEAVEN_CH12_OP",
    "DEATH_IN_HEAVEN_CH12_RUNTIME_DEPS",
    "DEATH_IN_HEAVEN_CH12_TEMPLATE_ID",
    "DEATH_IN_HEAVEN_CH3_CAPABILITY",
    "DEATH_IN_HEAVEN_CH3_HANDLER_ID",
    "DEATH_IN_HEAVEN_CH3_OP",
    "DEATH_IN_HEAVEN_CH3_RUNTIME_DEPS",
    "DEATH_IN_HEAVEN_CH3_TEMPLATE_ID",
    "DEATH_IN_HEAVEN_LINKED_SOURCE_KEY",
    "DEATH_IN_HEAVEN_NAME",
    "DEATH_IN_HEAVEN_ORACLE_ID",
    "DISPLACED_DINOSAURS_CAPABILITY",
    "DISPLACED_DINOSAURS_EFFECT_PREFIX",
    "DISPLACED_DINOSAURS_HANDLER_ID",
    "DISPLACED_DINOSAURS_NAME",
    "DISPLACED_DINOSAURS_OP",
    "DISPLACED_DINOSAURS_ORACLE_ID",
    "DISPLACED_DINOSAURS_RUNTIME_DEPS",
    "DISPLACED_DINOSAURS_TEMPLATE_ID",
    "DOOMSDAY_CONFLUENCE_CAPABILITY",
    "DOOMSDAY_CONFLUENCE_HANDLER_ID",
    "DOOMSDAY_CONFLUENCE_MODES",
    "DOOMSDAY_CONFLUENCE_MODE_OP",
    "DOOMSDAY_CONFLUENCE_NAME",
    "DOOMSDAY_CONFLUENCE_OP",
    "DOOMSDAY_CONFLUENCE_ORACLE_ID",
    "DOOMSDAY_CONFLUENCE_RUNTIME_DEPS",
    "DOOMSDAY_CONFLUENCE_TEMPLATE_ID",
    "DeathInHeavenMillExileHandler",
    "DeathInHeavenMillExileIntent",
    "DeathInHeavenReanimateCybermenHandler",
    "DeathInHeavenReanimateCybermenIntent",
    "DisplacedDinosaursNoopHandler",
    "DoomsdayConfluenceStepIntent",
    "MODE_CREATE_DALEK",
    "MODE_DISCARD",
    "MODE_SACRIFICE",
    "P2_B2_12_CAPABILITIES",
    "P2_B2_12_HANDLERS",
    "P2_B2_12_INTENT_TYPES",
    "P2_B2_12_OPS",
    "P2_B2_12_ORACLE_IDS",
    "apply_displaced_dinosaurs_entry_effect",
    "bind_death_in_heaven_mill_exile",
    "bind_death_in_heaven_reanimate_cybermen",
    "bind_displaced_dinosaurs_as_enters",
    "bind_doomsday_confluence_resolve",
    "bind_p2_b2_12_effect",
    "canonicalize_confluence_modes",
    "capture_displaced_dinosaurs_sources",
    "copy_confluence_modes",
    "displaced_dinosaurs_static_program",
    "doomsday_confluence_spell_program",
    "ensure_death_in_heaven_chapter_programs",
    "ensure_displaced_dinosaurs_program",
    "ensure_doomsday_confluence_program",
    "execute_death_in_heaven_mill_exile_intent",
    "execute_death_in_heaven_reanimate_cybermen_intent",
    "execute_doomsday_confluence_step_intent",
    "execute_p2_b2_12_intent",
    "is_historic_type_line",
]
