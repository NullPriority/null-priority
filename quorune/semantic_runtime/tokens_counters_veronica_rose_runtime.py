"""Stage B real runtime handlers, binders, intents, and helpers for P2 spoke ``p2-sb-58``.

Covers two single-card bundles sharing predefined Junk tokens:
1. ``Veronica, Dissident Scribe`` (``p2-b2-49``, ``5bf01e86-d5f2-4639-9a07-f442fd1c3bb4``)
   - Menace (native ``combat.block.menace``).
   - Whenever Veronica attacks, you may discard a card. If you do, draw a card.
     (CR 508.1a / 508.2a / 603.2 / 608.2c / 701.8a / 701.9a).
   - Whenever you discard one or more nonland cards for the first time each turn,
     create a Junk token. (CR 111.10 / 603.2 / 608.2c; Scryfall 2024-03-08 #29244-#29246).
2. ``Rose, Cutthroat Raider`` (``p2-b2-50``, ``5a721c27-3e02-4f60-995e-b29d678d93b3``)
   - First strike (native ``combat.damage.participation.strike_steps``).
   - Raid — At end of combat on your turn, if you attacked this turn, create a Junk
     token for each opponent you attacked. (CR 111.10 / 511.1 / 511.2 / 603.2 / 603.4;
     Scryfall 2024-11-08 #28756, #28757).
   - Whenever you sacrifice a Junk, add {R}. (CR 106.1a / 603.2 / 605.1b / 701.21a;
     Scryfall 2024-03-08 #28753 — triggers for any reason, uses the stack).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..fixed_token_production import PREDEFINED_TOKENS
from ..entity_models import StackItem
from ..rules.p2_common import non_empty_str, require_nonneg_int
from ..trigger_batches import create_pending_trigger_batch
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card, oracle, template, op, handler, and capability constants
# ---------------------------------------------------------------------------

VERONICA_NAME = "Veronica, Dissident Scribe"
VERONICA_ORACLE_ID = "5bf01e86-d5f2-4639-9a07-f442fd1c3bb4"
VERONICA_ORACLE_TEXT_HASH = "fff45a58003a58bd58023ced292f4e50c890f1d1b12ad595e6af37ca7cf70acb"

VERONICA_ATTACK_TEMPLATE_ID = "p2-b2-49-veronica-attacks-loot-v1"
VERONICA_ATTACK_OP = "p2_b2_49_veronica_attacks_loot"
VERONICA_ATTACK_HANDLER_ID = "choice.p2-b2-49.veronica-attacks-loot.v1"
VERONICA_ATTACK_CAPABILITY = "trigger.attack.veronica_optional_discard_draw"
VERONICA_ATTACK_DEPS: tuple[str, ...] = (
    "choice.affected_player.fixed_discard",
    "effect.choice.optional_fixed",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)

VERONICA_DISCARD_TEMPLATE_ID = "p2-b2-49-veronica-first-nonland-discard-junk-v1"
VERONICA_DISCARD_OP = "p2_b2_49_veronica_first_nonland_discard_junk"
VERONICA_DISCARD_HANDLER_ID = "trigger.p2-b2-49.veronica-first-nonland-discard-junk.v1"
VERONICA_DISCARD_CAPABILITY = "trigger.discard.veronica_first_nonland_junk_token"
VERONICA_DISCARD_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "zone.impulse_access.fixed",
)

ROSE_NAME = "Rose, Cutthroat Raider"
ROSE_ORACLE_ID = "5a721c27-3e02-4f60-995e-b29d678d93b3"
ROSE_ORACLE_TEXT_HASH = "50b4ab56c8fd009a8c2d18c003e419331557a696894c73a02a2c34e0c99db3b0"

ROSE_RAID_TEMPLATE_ID = "p2-b2-50-rose-raid-end-of-combat-junk-v1"
ROSE_RAID_OP = "p2_b2_50_rose_raid_junk"
ROSE_RAID_HANDLER_ID = "trigger.p2-b2-50.rose-raid-junk.v1"
ROSE_RAID_CAPABILITY = "trigger.raid.rose_end_of_combat_junk_tokens"
ROSE_RAID_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.impulse_access.fixed",
)

ROSE_SAC_TEMPLATE_ID = "p2-b2-50-rose-sacrifice-junk-add-red-v1"
ROSE_SAC_OP = "p2_b2_50_rose_sacrifice_junk_mana"
ROSE_SAC_HANDLER_ID = "trigger.p2-b2-50.rose-sacrifice-junk-mana.v1"
ROSE_SAC_CAPABILITY = "trigger.sacrifice.rose_junk_add_red_mana"
ROSE_SAC_DEPS: tuple[str, ...] = (
    "mana.production.fixed_resolution",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

P2_B2_49_OPS: frozenset[str] = frozenset({
    VERONICA_ATTACK_OP,
    VERONICA_DISCARD_OP,
    ROSE_RAID_OP,
    ROSE_SAC_OP,
})

P2_B2_49_CAPABILITIES: tuple[str, ...] = (
    VERONICA_ATTACK_CAPABILITY,
    VERONICA_DISCARD_CAPABILITY,
    ROSE_RAID_CAPABILITY,
    ROSE_SAC_CAPABILITY,
)

P2_B2_49_ORACLE_IDS: dict[str, str] = {
    VERONICA_NAME: VERONICA_ORACLE_ID,
    ROSE_NAME: ROSE_ORACLE_ID,
}

# ---------------------------------------------------------------------------
# Pure rules helpers (shared between runtime, choices, and tests)
# ---------------------------------------------------------------------------


def junk_token_characteristics() -> dict[str, Any]:
    """Return a mutable copy of the canonical predefined Junk token characteristics."""
    return dict(PREDEFINED_TOKENS["junk token"].characteristics)


def is_land_type_line(type_line: str | None) -> bool:
    """Classify a card's type line using CR 205 vocabulary-validated ``type_parts``."""
    if not isinstance(type_line, str) or not type_line.strip():
        return False
    types, _subtypes, _supertypes = type_parts(type_line)
    return "land" in types


def is_junk_permanent(type_line: str | None) -> bool:
    """Return True if ``type_line`` carries the Junk artifact subtype."""
    if not isinstance(type_line, str) or not type_line.strip():
        return False
    types, subtypes, _supertypes = type_parts(type_line)
    return "junk" in subtypes and ("artifact" in types or "junk" in subtypes)


def veronica_should_trigger_on_discard(
    discarded_type_lines: Sequence[str | None],
    *,
    prior_nonland_discards_this_turn: int = 0,
) -> bool:
    """Return True iff this discard event contains a nonland card and is the first such discard this turn.

    - Discarding only land card(s) does NOT trigger Veronica and does NOT consume
      the once-per-turn window.
    - Discarding multiple nonland cards simultaneously as the first nonland discard
      of the turn triggers exactly once ("one or more nonland cards").
    """
    prior = require_nonneg_int(prior_nonland_discards_this_turn, "prior_nonland_discards_this_turn")
    if prior != 0:
        return False
    return any(not is_land_type_line(tl) for tl in discarded_type_lines)


def rose_attacked_opponent_seats(
    controller: str,
    attacked_defending_seats: Iterable[str],
    *,
    known_opponents: Iterable[str] | None = None,
) -> tuple[str, ...]:
    """Deduplicate opponents attacked by ``controller`` this turn for Rose's Raid trigger.

    Scryfall 2024-11-08 (#28756, #28757): Raid evaluates the entire turn — neither the
    attacking creature nor the attacked player/planeswalker/battle needs to remain in
    play or in the game when end of combat triggers. Therefore ``known_opponents`` is
    optional and only excludes ``controller`` itself when omitted.
    """
    actor = non_empty_str(controller, "controller")
    allowed = None if known_opponents is None else {str(s) for s in known_opponents if str(s) and str(s) != actor}
    seen: list[str] = []
    for raw in attacked_defending_seats:
        seat = str(raw or "").strip()
        if not seat or seat == actor:
            continue
        if allowed is not None and seat not in allowed:
            continue
        if seat not in seen:
            seen.append(seat)
    return tuple(seen)


def _find_resolving_item(sink: Any, stack_ref: str, actor: str, *, label: str) -> Any:
    for item in reversed(sink.state.stack):
        if item.ref == stack_ref:
            if (
                item.controller != actor
                or item.kind != "triggered_ability"
                or item.context.get("currently_resolving") is not True
            ):
                raise SemanticNodeError(f"{label} requires its current resolving triggered ability")
            return item
    raise SemanticNodeError(f"{label} requires its current resolving triggered ability")


# ---------------------------------------------------------------------------
# Trigger enqueue helpers for CommanderEngine live stack integration
# ---------------------------------------------------------------------------


def _next_trigger_ref(state: Any, prefix: str) -> str:
    counter = getattr(state, "next_stack_id", None)
    if isinstance(counter, int):
        state.next_stack_id = counter + 1
        return f"stack-{prefix}-{counter}"
    return f"stack-{prefix}-{len(state.stack) + len(state.pending_trigger_batches) + 1}"


def _append_pending_trigger_batch(engine: Any, item: StackItem) -> None:
    batch_ref = f"TB-{len(engine.state.pending_trigger_batches) + 1}-{item.ref}"
    batch = create_pending_trigger_batch(
        batch_id=f"trigger-batch:{batch_ref}",
        ref=batch_ref,
        items=(item.to_dict(),),
        apnap_order=tuple(engine.apnap_order()),
        turn_sequence=engine.state.turn_sequence,
        priority_epoch=engine.state.priority_epoch,
    )
    engine.state.pending_trigger_batches.append(batch)


def enqueue_veronica_first_nonland_discard_trigger(
    engine: Any,
    *,
    source_card: Any,
    discarded_type_lines: Sequence[str | None],
    prior_nonland_discards_this_turn: int = 0,
    semantic_key: str = VERONICA_DISCARD_TEMPLATE_ID,
) -> StackItem | None:
    """Enqueue Veronica's first-nonland-discard trigger onto ``pending_trigger_batches`` when eligible."""
    if not veronica_should_trigger_on_discard(
        discarded_type_lines,
        prior_nonland_discards_this_turn=prior_nonland_discards_this_turn,
    ):
        return None
    item = StackItem(
        stack_id=_next_trigger_ref(engine.state, "veronica-junk"),
        ref=_next_trigger_ref(engine.state, "veronica-junk"),
        kind="triggered_ability",
        controller=source_card.controller,
        label=VERONICA_NAME,
        card_object_id=None,
        source_object_id=source_card.object_id,
        semantic_key=semantic_key,
        context={
            "event": "card.discarded",
            "source_name": VERONICA_NAME,
            "source_logical_object_id": source_card.logical_object_id,
            "template_id": VERONICA_DISCARD_TEMPLATE_ID,
        },
    )
    _append_pending_trigger_batch(engine, item)
    return item


def enqueue_rose_raid_trigger(
    engine: Any,
    *,
    source_card: Any,
    attacked_defending_seats: Iterable[str],
    is_controllers_turn: bool = True,
    semantic_key: str = ROSE_RAID_TEMPLATE_ID,
) -> StackItem | None:
    """Enqueue Rose's Raid end-of-combat trigger if it is controller's turn and an opponent was attacked."""
    if not is_controllers_turn:
        return None
    opponents = rose_attacked_opponent_seats(source_card.controller, attacked_defending_seats)
    if not opponents:
        return None
    item = StackItem(
        stack_id=_next_trigger_ref(engine.state, "rose-raid"),
        ref=_next_trigger_ref(engine.state, "rose-raid"),
        kind="triggered_ability",
        controller=source_card.controller,
        label=ROSE_NAME,
        card_object_id=None,
        source_object_id=source_card.object_id,
        semantic_key=semantic_key,
        context={
            "event": "phase.end_of_combat",
            "source_name": ROSE_NAME,
            "source_logical_object_id": source_card.logical_object_id,
            "template_id": ROSE_RAID_TEMPLATE_ID,
            "attacked_opponents": list(opponents),
        },
    )
    _append_pending_trigger_batch(engine, item)
    return item


def enqueue_rose_sacrifice_junk_trigger(
    engine: Any,
    *,
    source_card: Any,
    sacrificed_type_line: str | None,
    sacrificed_by: str,
    semantic_key: str = ROSE_SAC_TEMPLATE_ID,
) -> StackItem | None:
    """Enqueue Rose's ``Whenever you sacrifice a Junk, add {R}.`` trigger (CR 605.1b: uses stack)."""
    if sacrificed_by != source_card.controller or not is_junk_permanent(sacrificed_type_line):
        return None
    item = StackItem(
        stack_id=_next_trigger_ref(engine.state, "rose-sac-junk"),
        ref=_next_trigger_ref(engine.state, "rose-sac-junk"),
        kind="triggered_ability",
        controller=source_card.controller,
        label=ROSE_NAME,
        card_object_id=None,
        source_object_id=source_card.object_id,
        semantic_key=semantic_key,
        context={
            "event": "permanent.sacrificed",
            "source_name": ROSE_NAME,
            "source_logical_object_id": source_card.logical_object_id,
            "template_id": ROSE_SAC_TEMPLATE_ID,
        },
    )
    _append_pending_trigger_batch(engine, item)
    return item


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VeronicaAttackLootIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    card_ref: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Veronica attack loot intent requires nonempty identities")
        if self.card_ref is not None and (type(self.card_ref) is not str or not self.card_ref):
            raise SemanticNodeError("Veronica attack loot card_ref must be None or a nonempty string")


@dataclass(frozen=True, slots=True)
class VeronicaFirstNonlandDiscardIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Veronica discard trigger intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class RoseRaidJunkIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    attacked_opponent_count: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Rose Raid intent requires nonempty identities")
        if type(self.attacked_opponent_count) is not int or self.attacked_opponent_count < 0:
            raise SemanticNodeError("Rose Raid attacked_opponent_count must be a nonnegative integer")


@dataclass(frozen=True, slots=True)
class RoseSacrificeJunkManaIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Rose sacrifice Junk mana intent requires nonempty identities")


P2_B2_49_INTENT_TYPES = (
    VeronicaAttackLootIntent,
    VeronicaFirstNonlandDiscardIntent,
    RoseRaidJunkIntent,
    RoseSacrificeJunkManaIntent,
)

# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------


def bind_p2_b2_49_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind resolving triggered ability effects for ``p2-b2-49`` and ``p2-b2-50``."""
    del host
    op = raw_effect.get("op")
    if op not in P2_B2_49_OPS:
        return None
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a currently resolving triggered ability")
    bound = dict(raw_effect)
    bound["controller"] = item.controller
    bound["stack_ref"] = item.ref
    bound["source_object_id"] = str(item.source_object_id or "")
    bound["source_logical_object_id"] = str(item.context.get("source_logical_object_id") or "")
    if op == ROSE_RAID_OP:
        raw_opps = item.context.get("attacked_opponents") or raw_effect.get("attacked_opponents") or ()
        bound["attacked_opponents"] = list(
            rose_attacked_opponent_seats(item.controller, raw_opps)
        )
    return bound


# ---------------------------------------------------------------------------
# Runtime handlers (non-choice triggered abilities)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VeronicaFirstNonlandDiscardHandler:
    operation: str = VERONICA_DISCARD_OP
    handler_id: str = VERONICA_DISCARD_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.10", "603.2", "608.2c", "701.8a", "701.9a")
    capability_dependencies: tuple[str, ...] = VERONICA_DISCARD_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Veronica discard trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        intent = VeronicaFirstNonlandDiscardIntent(
            actor=actor,
            stack_ref=str(effect.get("stack_ref") or context.source.stack_ref),
            source_object_id=str(effect.get("source_object_id") or context.source.object_id or ""),
            source_logical_object_id=str(
                effect.get("source_logical_object_id") or context.source.logical_object_id or ""
            ),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


@dataclass(frozen=True, slots=True)
class RoseRaidJunkHandler:
    operation: str = ROSE_RAID_OP
    handler_id: str = ROSE_RAID_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.10", "511.1", "511.2", "603.2", "603.4")
    capability_dependencies: tuple[str, ...] = ROSE_RAID_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Rose Raid trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        opponents = rose_attacked_opponent_seats(actor, effect.get("attacked_opponents") or ())
        intent = RoseRaidJunkIntent(
            actor=actor,
            stack_ref=str(effect.get("stack_ref") or context.source.stack_ref),
            source_object_id=str(effect.get("source_object_id") or context.source.object_id or ""),
            source_logical_object_id=str(
                effect.get("source_logical_object_id") or context.source.logical_object_id or ""
            ),
            attacked_opponent_count=len(opponents),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


@dataclass(frozen=True, slots=True)
class RoseSacrificeJunkManaHandler:
    operation: str = ROSE_SAC_OP
    handler_id: str = ROSE_SAC_HANDLER_ID
    schema_version: int = 1
    family: str = "mana.production"
    rule_references: tuple[str, ...] = ("106.1a", "603.2", "605.1b", "701.21a")
    capability_dependencies: tuple[str, ...] = ROSE_SAC_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Rose sacrifice Junk trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        intent = RoseSacrificeJunkManaIntent(
            actor=actor,
            stack_ref=str(effect.get("stack_ref") or context.source.stack_ref),
            source_object_id=str(effect.get("source_object_id") or context.source.object_id or ""),
            source_logical_object_id=str(
                effect.get("source_logical_object_id") or context.source.logical_object_id or ""
            ),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


P2_B2_49_HANDLERS = (
    VeronicaFirstNonlandDiscardHandler(),
    RoseRaidJunkHandler(),
    RoseSacrificeJunkManaHandler(),
)

# ---------------------------------------------------------------------------
# Intent execution (live CommanderEngine mutations)
# ---------------------------------------------------------------------------


def execute_p2_b2_49_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    """Execute a ``p2-b2-49`` / ``p2-b2-50`` intent against live ``CommanderEngine``."""
    if isinstance(intent, VeronicaAttackLootIntent):
        _find_resolving_item(sink, intent.stack_ref, intent.actor, label=VERONICA_NAME)
        if intent.card_ref is None:
            return intent.actor, {"discarded_ref": None, "discarded_nonland": False, "drew": 0}
        player = sink.state.players[intent.actor]
        hand = player.zones["hand"]
        if intent.card_ref not in hand:
            # CR 608.2c / "If you do": if chosen card is no longer in hand, do not draw.
            return intent.actor, {"discarded_ref": None, "discarded_nonland": False, "drew": 0}
        card = sink.state.cards[intent.card_ref]
        type_line = str(getattr(card, "type_line", "") or "")
        if not type_line and hasattr(sink, "_effective_card_data"):
            type_line = str(sink._effective_card_data(card).get("type_line") or "")
        nonland = not is_land_type_line(type_line)
        hand.remove(intent.card_ref)
        card.zone = "graveyard"
        player.zones["graveyard"].append(intent.card_ref)
        sink.draw(intent.actor, 1, reason=intent.reason)
        return intent.actor, {
            "discarded_ref": intent.card_ref,
            "discarded_nonland": nonland,
            "drew": 1,
        }

    if isinstance(intent, VeronicaFirstNonlandDiscardIntent):
        _find_resolving_item(sink, intent.stack_ref, intent.actor, label=VERONICA_NAME)
        created = sink.create_token(
            intent.actor,
            name="Junk",
            quantity=1,
            characteristics=junk_token_characteristics(),
            reason=intent.reason,
        )
        return intent.actor, {"created_tokens": tuple(created)}

    if isinstance(intent, RoseRaidJunkIntent):
        _find_resolving_item(sink, intent.stack_ref, intent.actor, label=ROSE_NAME)
        if intent.attacked_opponent_count == 0:
            return intent.actor, {"created_tokens": ()}
        created = sink.create_token(
            intent.actor,
            name="Junk",
            quantity=intent.attacked_opponent_count,
            characteristics=junk_token_characteristics(),
            reason=intent.reason,
        )
        return intent.actor, {"created_tokens": tuple(created)}

    if isinstance(intent, RoseSacrificeJunkManaIntent):
        _find_resolving_item(sink, intent.stack_ref, intent.actor, label=ROSE_NAME)
        player = sink.state.players[intent.actor]
        player.mana_pool["R"] = int(player.mana_pool.get("R", 0)) + 1
        return intent.actor, {"added_mana": {"R": 1}}

    raise SemanticNodeError(f"Unsupported p2-b2-49 intent: {type(intent).__name__}")
