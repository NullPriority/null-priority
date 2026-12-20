"""Stage B real runtime handlers/intents for P2 Batch 1 ``p2-sb-01``.

1. Brimaz, King of Oreskos — ``BrimazBlockTokenHandler`` / ``BrimazBlockTokenIntent``
2. Mirko, Obsessive Theorist — ``MirkoEndStepReanimateIntent`` / ``execute_mirko_reanimate_intent``

Choice handlers for Rampaging Yao Guai and Mirko live in
``quorune.semantic_choices.p2_b1_w06_choices`` to avoid circular imports.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.p2_b1_w06 import (
    BRIMAZ_BLOCK_HANDLER_ID,
    BRIMAZ_BLOCK_OP,
    BRIMAZ_RUNTIME_DEPS,
)
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

_BRIMAZ_TOKEN_CHARACTERISTICS = FrozenMap({
    "type_line": "Token Creature — Cat Soldier",
    "colors": ("W",),
    "power": "1",
    "toughness": "1",
    "keywords": ("Vigilance",),
})


@dataclass(frozen=True, slots=True)
class BrimazBlockTokenIntent:
    actor: str
    stack_ref: str
    blocked_attacker_ref: str | None
    quantity: int
    name: str
    characteristics: FrozenMap
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.name, self.reason)):
            raise SemanticNodeError("Brimaz block token intent requires nonempty identities")
        if self.blocked_attacker_ref is not None and (
            type(self.blocked_attacker_ref) is not str or not self.blocked_attacker_ref
        ):
            raise SemanticNodeError("Brimaz blocked_attacker_ref must be a nonempty string or None")
        if type(self.quantity) is not int or self.quantity < 1:
            raise SemanticNodeError("Brimaz token quantity must be a positive integer")


@dataclass(frozen=True, slots=True)
class BrimazBlockTokenHandler:
    operation: str = BRIMAZ_BLOCK_OP
    handler_id: str = BRIMAZ_BLOCK_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.1", "509.1b", "509.4", "603.2")
    capability_dependencies: tuple[str, ...] = BRIMAZ_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Brimaz block token requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        quantity = effect.get("quantity", 1)
        if type(quantity) is not int or quantity < 1:
            raise SemanticNodeError("Brimaz block token quantity must be a positive integer")
        name = str(effect.get("name") or "Cat Soldier Token")
        blocked_ref = effect.get("_blocked_attacker_ref")
        if blocked_ref is not None and (not isinstance(blocked_ref, str) or not blocked_ref.strip()):
            raise SemanticNodeError("Brimaz blocked attacker reference is malformed")
        chars = effect.get("characteristics")
        frozen_chars = FrozenMap(thaw_value(chars)) if isinstance(chars, Mapping) else _BRIMAZ_TOKEN_CHARACTERISTICS
        intent = BrimazBlockTokenIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            blocked_attacker_ref=blocked_ref.strip() if isinstance(blocked_ref, str) else None,
            quantity=quantity,
            name=name,
            characteristics=frozen_chars,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_brimaz_block_token_intent(sink: Any, intent: BrimazBlockTokenIntent) -> tuple[str, ...]:
    """Create Brimaz's Cat Soldier token(s) and enter blocking the specified attacker."""
    from ..block_transition_engine_adapter import commit_engine_put_blocking
    from ..combat_relationship_state import BlockDeclarationAssignment, current_attacker
    from ..token_creation import create_tokens

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Brimaz block token requires its current resolving stack trigger")

    created_refs = create_tokens(
        sink,
        intent.actor,
        name=intent.name,
        quantity=intent.quantity,
        tapped=False,
        characteristics=thaw_value(intent.characteristics),
        reason=intent.reason,
    )
    if not created_refs or not intent.blocked_attacker_ref:
        return tuple(created_refs)

    attacker = next(
        (card for card in sink.state.cards.values() if card.ref == intent.blocked_attacker_ref),
        None,
    )
    if attacker is None or not current_attacker(sink.state.combat, attacker):
        return tuple(created_refs)

    assignments = []
    for ref in created_refs:
        tok = next((c for c in sink.state.cards.values() if c.ref == ref), None)
        if tok is not None and tok.zone == "battlefield" and not tok.phased_out and tok.controller == intent.actor:
            assignments.append(
                BlockDeclarationAssignment(
                    blocker_object_id=tok.object_id,
                    attacker_object_id=attacker.object_id,
                )
            )
    if assignments:
        commit_engine_put_blocking(
            sink,
            controller=intent.actor,
            assignments=tuple(assignments),
        )
    return tuple(created_refs)


@dataclass(frozen=True, slots=True)
class MirkoEndStepReanimateIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    counter: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.card_ref,
                self.expected_logical_object_id,
                self.counter,
                self.reason,
            )
        ):
            raise SemanticNodeError("Mirko reanimate intent requires nonempty identities")


def execute_mirko_reanimate_intent(sink: Any, intent: MirkoEndStepReanimateIntent) -> str | None:
    """Move the chosen graveyard creature to the battlefield with a finality counter (CR 122.1h)."""
    from ..entry_counter_model import EffectEntryCounter
    from ..semantic_runtime.intents import ZoneMoveIntent

    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"graveyard"})
    if card is None or card.owner != intent.actor or card.logical_object_id != intent.expected_logical_object_id:
        return None
    zone_intent = ZoneMoveIntent(
        actor=intent.actor,
        object_ref=intent.card_ref,
        expected_zones=("graveyard",),
        destination="battlefield",
        reason=intent.reason,
        new_controller=intent.actor,
        tapped_policy="untapped",
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
        effect_entry_counters=(
            EffectEntryCounter(intent.counter, 1, intent.actor, intent.stack_ref, "122.6a"),
        ),
    )
    sink.move_object_intent(zone_intent)
    return intent.card_ref


P2_B1_W06_INTENT_TYPES = (BrimazBlockTokenIntent, MirkoEndStepReanimateIntent)


def execute_p2_b1_w06_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, BrimazBlockTokenIntent):
        return intent.actor, execute_brimaz_block_token_intent(sink, intent)
    if isinstance(intent, MirkoEndStepReanimateIntent):
        return intent.actor, execute_mirko_reanimate_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b1_w06 intent {type(intent).__name__}")


__all__ = [
    "BrimazBlockTokenHandler",
    "BrimazBlockTokenIntent",
    "MirkoEndStepReanimateIntent",
    "P2_B1_W06_INTENT_TYPES",
    "execute_brimaz_block_token_intent",
    "execute_mirko_reanimate_intent",
    "execute_p2_b1_w06_intent",
]
