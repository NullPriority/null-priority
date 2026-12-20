"""Stage B real runtime binders, intents, and executors for P2 Bundle ``p2-b2-32`` (``p2-sb-47``).

Cards covered (``continuous.control``):
1. Vault 87: Forced Evolution (``1eb22223-edd4-42bf-a127-e16191cbd1c1``, PIP)
   - Chapter I (already compiled natively): Gain control of target non-Mutant
     creature for as long as you control this Saga (``until_source_control_changes``).
   - Chapter II (wired here): Put a +1/+1 counter on target creature you control.
     It becomes a Mutant in addition to its other types (Layer 4, ``ZONE_OBJECT``).
   - Chapter III (already compiled natively): Draw cards equal to the greatest power
     among Mutants you control.
2. Connive // Concoct (``6e07e7ae-1bb7-4831-adb9-a5e71b7d79e3``, GRN)
   - Connive (already compiled natively): Gain control of target creature with power
     2 or less (indefinite ``zone_object`` duration).
   - Concoct (wired here): Surveil 3 (native ``SurveilChoiceHandler``), then return
     a creature card from your graveyard to the battlefield (no finality counter;
     may return a creature card just surveilled into the graveyard).

Choice handlers live in ``quorune.semantic_choices.p2_b2_32_choices``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

VAULT_87_NAME = "Vault 87: Forced Evolution"
VAULT_87_ORACLE_ID = "1eb22223-edd4-42bf-a127-e16191cbd1c1"
VAULT_87_CH2_TEMPLATE_ID = "p2-b2-32-vault-87-ch2-v1"
VAULT_87_CH2_CAPABILITY = "saga.vault_87.ch2_counter_and_add_mutant_subtype"
VAULT_87_CH2_OP = "p2_b2_32_vault_87_ch2"
VAULT_87_CH2_HANDLER_ID = "choice.p2_b2_32.vault-87-ch2.v1"
VAULT_87_CH2_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "counter.producer.fixed_effect",
    "counter.placement.quantity_replacement",
    "trigger.placement.apnap",
)

CONNIVE_CONCOCT_NAME = "Connive // Concoct"
CONNIVE_FACE_NAME = "Connive"
CONCOCT_FACE_NAME = "Concoct"
CONNIVE_CONCOCT_ORACLE_ID = "6e07e7ae-1bb7-4831-adb9-a5e71b7d79e3"
CONCOCT_TEMPLATE_ID = "p2-b2-32-concoct-resolve-v1"
CONCOCT_CAPABILITY = "spell.concoct_surveil_3_and_reanimate_creature"
CONCOCT_REANIMATE_OP = "p2_b2_32_concoct_reanimate"
CONCOCT_REANIMATE_HANDLER_ID = "choice.p2_b2_32.concoct-reanimate.v1"
CONCOCT_RUNTIME_DEPS: tuple[str, ...] = (
    "library.surveil.fixed_controller",
    "zone.change.destination_replacement",
)

P2_B2_32_CAPABILITIES: tuple[str, ...] = (
    VAULT_87_CH2_CAPABILITY,
    CONCOCT_CAPABILITY,
)

P2_B2_32_ORACLE_IDS: dict[str, str] = {
    VAULT_87_NAME: VAULT_87_ORACLE_ID,
    CONNIVE_CONCOCT_NAME: CONNIVE_CONCOCT_ORACLE_ID,
}

P2_B2_32_OPS: frozenset[str] = frozenset({
    VAULT_87_CH2_OP,
    CONCOCT_REANIMATE_OP,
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


def _source_ids_from_item(host: Any, item: Any) -> tuple[str, str]:
    src_oid = str(getattr(item, "source_object_id", None) or "")
    src_lid = str(
        getattr(item, "source_logical_object_id", None)
        or (item.context or {}).get("source_logical_object_id")
        or ""
    )
    if src_oid and not src_lid:
        src_card = host.state.cards.get(src_oid)
        if src_card is not None:
            src_lid = src_card.logical_object_id
    return src_oid, src_lid


def _is_targetable_by_host(host: Any, card: Any, actor: str) -> bool:
    keywords = {str(k).casefold() for k in host._combat_keywords(card)}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and card.controller != actor:
        return False
    return True


# ---------------------------------------------------------------------------
# Stack-resolution binder (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------


def bind_p2_b2_32_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B2_32_OPS:
        return None
    if op == VAULT_87_CH2_OP:
        if item.kind not in {"triggered_ability", "triggered_ability_copy"}:
            raise ValueError("Vault 87 chapter II requires a triggered ability on the stack")
        src_oid, src_lid = _source_ids_from_item(host, item)
        bound = dict(raw_effect)
        bound["player"] = item.controller
        bound["_source_object_id"] = src_oid
        bound["_source_logical_object_id"] = src_lid
        return bound
    if op == CONCOCT_REANIMATE_OP:
        if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
            raise ValueError("Concoct reanimate requires a resolving spell or spell copy")
        bound = dict(raw_effect)
        bound["player"] = item.controller
        return bound
    return None


# ---------------------------------------------------------------------------
# 1. Vault 87: Forced Evolution — Chapter II intent & executor
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Vault87Ch2Intent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    source_object_id: str
    source_logical_object_id: str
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
            raise SemanticNodeError("Vault 87 chapter II intent requires nonempty identities")


def execute_vault_87_ch2_intent(sink: Any, intent: Vault87Ch2Intent) -> str | None:
    """Put a +1/+1 counter on target creature you control; add subtype Mutant (ZONE_OBJECT)."""
    from ..continuous_effect_state import ResolutionEffectSource
    from ..counter_placement import (
        CounterPlacementRequest,
        commit_prepared_counter_placements,
        prepare_counter_placements,
    )
    from ..zone_object_subtype_grants import commit_zone_object_subtype_addition

    item = _require_resolving_item(sink, intent.stack_ref, intent.actor, VAULT_87_NAME)
    card = next((c for c in sink.state.cards.values() if c.ref == intent.target_ref), None)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.controller != intent.actor
        or card.logical_object_id != intent.expected_logical_object_id
    ):
        return None
    types, _, _ = sink._effective_type_parts(card)
    if "creature" not in types or not _is_targetable_by_host(sink, card, intent.actor):
        return None

    source_ref = intent.stack_ref
    if intent.source_object_id:
        src_card = sink.state.cards.get(intent.source_object_id)
        if src_card is not None and src_card.ref:
            source_ref = src_card.ref

    request = CounterPlacementRequest(
        subject_kind="permanent",
        subject_id=card.object_id,
        counter_name="+1/+1",
        amount=1,
        placing_player=intent.actor,
        source_ref=source_ref,
    )
    prepared = prepare_counter_placements(
        sink,
        (request,),
        event_ids=(f"counter.place:{intent.stack_ref}:{card.ref}:vault_87_ch2",),
    )
    commit_prepared_counter_placements(sink, prepared, reason=intent.reason)

    # Re-verify object stayed on battlefield as same incarnation before applying Layer 4 subtype.
    if (
        card.zone == "battlefield"
        and not card.phased_out
        and card.logical_object_id == intent.expected_logical_object_id
    ):
        source = ResolutionEffectSource(
            stack_ref=item.ref,
            object_id=intent.source_object_id or None,
            logical_object_id=intent.source_logical_object_id or None,
        )
        commit_zone_object_subtype_addition(
            sink,
            card=card,
            source=source,
            subtype="mutant",
        )
        sink._log(
            intent.actor,
            "effect.vault_87_ch2",
            f"Put a +1/+1 counter on {card.printed_name}; it became a Mutant in addition to its other types.",
            {"object": card.ref, "subtype": "Mutant", "counter": "+1/+1", "reason": intent.reason},
            importance=2,
            changed_objects=[card.object_id],
        )
    return card.ref


# ---------------------------------------------------------------------------
# 2. Connive // Concoct — Concoct reanimate intent & executor
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConcoctReanimateIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.card_ref,
                self.expected_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("Concoct reanimate intent requires nonempty identities")


def execute_concoct_reanimate_intent(sink: Any, intent: ConcoctReanimateIntent) -> str | None:
    """Return the chosen creature card from your graveyard to the battlefield."""
    from .intents import ZoneMoveIntent

    _require_resolving_item(sink, intent.stack_ref, intent.actor, CONCOCT_FACE_NAME)
    card = next((c for c in sink.state.cards.values() if c.ref == intent.card_ref), None)
    if (
        card is None
        or card.zone != "graveyard"
        or card.owner != intent.actor
        or card.logical_object_id != intent.expected_logical_object_id
    ):
        return None
    types, _, _ = sink._effective_type_parts(card)
    if "creature" not in types:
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
    )
    sink.move_object_intent(zone_intent)
    return intent.card_ref


# ---------------------------------------------------------------------------
# Intent dispatcher (called from creation_execution.py)
# ---------------------------------------------------------------------------

P2_B2_32_INTENT_TYPES: tuple[type, ...] = (
    Vault87Ch2Intent,
    ConcoctReanimateIntent,
)


def execute_p2_b2_32_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, Vault87Ch2Intent):
        return intent.actor, execute_vault_87_ch2_intent(sink, intent)
    if isinstance(intent, ConcoctReanimateIntent):
        return intent.actor, execute_concoct_reanimate_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b2_32 intent {type(intent).__name__}")


__all__ = [
    "CONCOCT_CAPABILITY",
    "CONCOCT_FACE_NAME",
    "CONCOCT_REANIMATE_HANDLER_ID",
    "CONCOCT_REANIMATE_OP",
    "CONCOCT_RUNTIME_DEPS",
    "CONCOCT_TEMPLATE_ID",
    "CONNIVE_CONCOCT_NAME",
    "CONNIVE_CONCOCT_ORACLE_ID",
    "CONNIVE_FACE_NAME",
    "ConcoctReanimateIntent",
    "P2_B2_32_CAPABILITIES",
    "P2_B2_32_INTENT_TYPES",
    "P2_B2_32_OPS",
    "P2_B2_32_ORACLE_IDS",
    "VAULT_87_CH2_CAPABILITY",
    "VAULT_87_CH2_HANDLER_ID",
    "VAULT_87_CH2_OP",
    "VAULT_87_CH2_RUNTIME_DEPS",
    "VAULT_87_CH2_TEMPLATE_ID",
    "VAULT_87_NAME",
    "VAULT_87_ORACLE_ID",
    "Vault87Ch2Intent",
    "bind_p2_b2_32_effect",
    "execute_concoct_reanimate_intent",
    "execute_p2_b2_32_intent",
    "execute_vault_87_ch2_intent",
]
