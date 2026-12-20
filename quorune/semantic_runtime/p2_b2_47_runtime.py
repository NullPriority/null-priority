"""Stage B real runtime handlers, binders, and intents for P2 Batch 2 ``p2-sb-57``
(``p2-b2-47`` Ashcloud Phoenix + ``p2-b2-48`` Everything Comes to Dust).

Cards covered:
1. Ashcloud Phoenix (``fb2d7c3d-b68f-410e-9a73-cfcbfe702ade``, MKC)
   - Node 0: Flying (native ``printed-keyword-list-v1``).
   - Node 1: When this creature dies, return it to the battlefield face down
     under your control. (wired here)
   - Node 2: Morph {4}{R}{R} (native ``morph-fixed-mana-face-down-special-action-v1``).
   - Node 3: When this creature is turned face up, it deals 2 damage to each
     player. (native ``fixed-typed-effect-public-face-up-trigger-v1``).
2. Everything Comes to Dust (``39acc3d0-85fc-4814-93f2-e709c3b2c86b``, WHO)
   - Node 0: Convoke (native ``ordinary-convoke-payment-v1``).
   - Node 1: Exile all creatures except those that share a creature type with a
     creature that convoked this spell, all artifacts, and all enchantments.
     (wired here)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..convoke import ConvokePaymentPlan
from ..rules.convoked_connive import RECEIPT as CONVOKE_RECEIPT
from ..rules.p2_common import normalize_tokens
from ..zone_object_state import turn_card_face_down
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from .zone_move_intent import ZoneMoveIntent

# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

ASHCLOUD_PHOENIX_NAME = "Ashcloud Phoenix"
ASHCLOUD_PHOENIX_ORACLE_ID = "fb2d7c3d-b68f-410e-9a73-cfcbfe702ade"
ASHCLOUD_PHOENIX_TEMPLATE_ID = "p2-b2-47-ashcloud-phoenix-dies-return-face-down-v1"
ASHCLOUD_PHOENIX_CAPABILITY = "trigger.self_dies.return_battlefield_face_down"
ASHCLOUD_PHOENIX_OP = "p2_b2_47_ashcloud_phoenix_return_face_down"
ASHCLOUD_PHOENIX_HANDLER_ID = "p2.b2_47.ashcloud_phoenix_return_face_down.v1"
ASHCLOUD_PHOENIX_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "casting.morph.fixed_mana",
)

EVERYTHING_COMES_TO_DUST_NAME = "Everything Comes to Dust"
EVERYTHING_COMES_TO_DUST_ORACLE_ID = "39acc3d0-85fc-4814-93f2-e709c3b2c86b"
EVERYTHING_COMES_TO_DUST_TEMPLATE_ID = "p2-b2-48-everything-comes-to-dust-resolve-v1"
EVERYTHING_COMES_TO_DUST_CAPABILITY = "spell.everything_comes_to_dust_exile_non_convoker_types"
EVERYTHING_COMES_TO_DUST_OP = "p2_b2_48_everything_comes_to_dust"
EVERYTHING_COMES_TO_DUST_HANDLER_ID = "p2.b2_48.everything_comes_to_dust.v1"
EVERYTHING_COMES_TO_DUST_RUNTIME_DEPS: tuple[str, ...] = (
    "casting.payment.convoke",
    "permanent.exile.effect",
    "zone.change.destination_replacement",
)

P2_B2_47_CAPABILITIES: tuple[str, ...] = (
    ASHCLOUD_PHOENIX_CAPABILITY,
    EVERYTHING_COMES_TO_DUST_CAPABILITY,
)

P2_B2_47_ORACLE_IDS: dict[str, str] = {
    ASHCLOUD_PHOENIX_NAME: ASHCLOUD_PHOENIX_ORACLE_ID,
    EVERYTHING_COMES_TO_DUST_NAME: EVERYTHING_COMES_TO_DUST_ORACLE_ID,
}

P2_B2_47_OPS: frozenset[str] = frozenset({
    ASHCLOUD_PHOENIX_OP,
    EVERYTHING_COMES_TO_DUST_OP,
})


def _find_resolving_item(sink: Any, stack_ref: str, actor: str, *, label: str) -> Any:
    for item in reversed(sink.state.stack):
        if item.ref == stack_ref:
            if item.controller != actor or item.context.get("currently_resolving") is not True:
                raise SemanticNodeError(f"{label} requires its current resolving stack item")
            return item
    raise SemanticNodeError(f"{label} requires its current resolving stack item")


def _extract_types_and_subtypes(sink: Any, card: Any) -> tuple[frozenset[str], frozenset[str]]:
    """Return ``(card_types, subtypes)`` for a battlefield permanent or card record.

    Respects face-down status (CR 708.2: face-down permanent is a colorless 2/2
    creature with no creature types). Uses ``characteristic_evaluation.type_parts``
    for CR 205 vocabulary-validated splitting of supertypes, types, and subtypes.
    """
    if getattr(card, "face_down", False):
        return frozenset({"creature"}), frozenset()

    type_line = getattr(card, "type_line", None)
    if not type_line:
        rec = sink.card_record(card)
        if rec is not None:
            type_line = getattr(rec, "type_line", None)
    if isinstance(type_line, str) and type_line.strip():
        parsed_types, parsed_subtypes, _parsed_supertypes = type_parts(type_line)
        return normalize_tokens(parsed_types), normalize_tokens(parsed_subtypes)
    return frozenset(), frozenset()


def _collect_convoker_creature_types(sink: Any, item: Any) -> frozenset[str]:
    """Collect the union of creature types among creatures that convoked ``item``.

    Checks:
    1. ``item.context["actual_convoked_creature_receipt"]`` (CR 702.51 receipt
       shape from ``quorune.rules.convoked_connive``).
    2. ``item.context["convoke_payment"]`` (``ConvokePaymentPlan`` dict).
    3. ``item.context["convoker_creature_types"]`` (optional pre-recorded LKI
       creature types snapshot).
    4. ``item.context["convoked_creature_ids"]`` (optional list of object IDs).
    """
    types: set[str] = set()
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}

    pre_recorded = ctx.get("convoker_creature_types")
    if isinstance(pre_recorded, (list, tuple, set, frozenset)):
        types.update(normalize_tokens(pre_recorded))

    candidate_ids: list[tuple[str, str | None]] = []

    receipt = ctx.get(CONVOKE_RECEIPT)
    if isinstance(receipt, Mapping):
        for row in receipt.get("rows", ()) or ():
            if isinstance(row, Mapping):
                oid = row.get("object_id")
                lid = row.get("logical_object_id")
                if isinstance(oid, str) and oid:
                    candidate_ids.append((oid, lid if isinstance(lid, str) else None))

    raw_plan = ctx.get("convoke_payment")
    if isinstance(raw_plan, Mapping):
        try:
            plan = ConvokePaymentPlan.from_dict(raw_plan)
            for contribution in plan.contributions:
                cand = contribution.candidate
                if cand.object_id:
                    candidate_ids.append((cand.object_id, cand.logical_object_id))
        except (TypeError, ValueError):
            for row in raw_plan.get("contributions", ()) or ():
                if isinstance(row, Mapping):
                    cand = row.get("candidate")
                    if isinstance(cand, Mapping) and isinstance(cand.get("object_id"), str):
                        candidate_ids.append((cand["object_id"], cand.get("logical_object_id")))

    for raw_id in ctx.get("convoked_creature_ids", ()) or ():
        if isinstance(raw_id, str) and raw_id:
            candidate_ids.append((raw_id, None))

    seen: set[str] = set()
    for oid, expected_lid in candidate_ids:
        if oid in seen:
            continue
        seen.add(oid)
        card = sink.state.cards.get(oid)
        if card is None:
            continue
        # If the creature moved zones and got a new incarnation, skip mismatching lid
        if expected_lid is not None and card.logical_object_id != expected_lid:
            continue
        card_types, subtypes = _extract_types_and_subtypes(sink, card)
        if "creature" in card_types:
            types.update(subtypes)

    return frozenset(types)


# ---------------------------------------------------------------------------
# 1. Ashcloud Phoenix — dies trigger returns it face down under your control
# ---------------------------------------------------------------------------


def bind_ashcloud_phoenix_return_face_down(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Ashcloud Phoenix's dies trigger to its dying card incarnation."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Ashcloud Phoenix return trigger requires a resolving triggered ability")

    ctx = item.context if isinstance(item.context, Mapping) else {}
    source_obj_id = (
        ctx.get("source_object_id")
        or ctx.get("object_id")
        or getattr(item, "source_object_id", None)
        or getattr(item, "card_object_id", None)
    )
    source_logical_id = (
        ctx.get("source_logical_object_id")
        or ctx.get("logical_object_id")
        or getattr(item, "source_logical_object_id", None)
    )

    bound = dict(raw_effect)
    bound["_stack_ref"] = item.ref
    bound["_source_object_id"] = source_obj_id if isinstance(source_obj_id, str) else None
    bound["_source_logical_object_id"] = (
        source_logical_id if isinstance(source_logical_id, str) else None
    )
    return bound


@dataclass(frozen=True, slots=True)
class AshcloudPhoenixReturnFaceDownIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    source_logical_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Ashcloud Phoenix intent requires nonempty identities")
        if self.source_object_id is not None and (
            type(self.source_object_id) is not str or not self.source_object_id
        ):
            raise SemanticNodeError("Ashcloud Phoenix source_object_id must be a nonempty string or None")
        if self.source_logical_object_id is not None and (
            type(self.source_logical_object_id) is not str or not self.source_logical_object_id
        ):
            raise SemanticNodeError(
                "Ashcloud Phoenix source_logical_object_id must be a nonempty string or None"
            )


@dataclass(frozen=True, slots=True)
class AshcloudPhoenixReturnFaceDownHandler:
    operation: str = ASHCLOUD_PHOENIX_OP
    handler_id: str = ASHCLOUD_PHOENIX_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.return_face_down"
    rule_references: tuple[str, ...] = ("400.7", "603.1", "603.2", "603.3b", "702.37", "708.2", "708.9")
    capability_dependencies: tuple[str, ...] = ASHCLOUD_PHOENIX_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Ashcloud Phoenix trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        source_obj_id = effect.get("_source_object_id") or getattr(context.source, "object_id", None)
        source_logical_id = effect.get("_source_logical_object_id") or getattr(
            context.source, "logical_object_id", None
        )
        intent = AshcloudPhoenixReturnFaceDownIntent(
            actor=actor,
            stack_ref=str(effect.get("_stack_ref") or context.source.stack_ref),
            source_object_id=source_obj_id if isinstance(source_obj_id, str) and source_obj_id else None,
            source_logical_object_id=(
                source_logical_id if isinstance(source_logical_id, str) and source_logical_id else None
            ),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_ashcloud_phoenix_return_face_down_intent(
    sink: Any,
    intent: AshcloudPhoenixReturnFaceDownIntent,
) -> str | None:
    """Return Ashcloud Phoenix from the graveyard to the battlefield face down.

    Per Scryfall ruling 2014-09-20:
    - If Ashcloud Phoenix leaves the graveyard before its dies ability resolves,
      it won't return to the battlefield.
    - Once it returns face down, every player knows which face-down creature it
      is (``known_to`` includes all seats).
    - It enters as a 2/2 colorless creature with no name, mana cost, creature
      types, or abilities (``turn_card_face_down``), and can be turned face up
      for its morph cost later.
    """
    item = _find_resolving_item(sink, intent.stack_ref, intent.actor, label="Ashcloud Phoenix")
    if not intent.source_object_id:
        return None
    card = sink.state.cards.get(intent.source_object_id)
    if (
        card is None
        or card.zone != "graveyard"
        or card.is_token
        or card.object_kind != "card"
        or (
            intent.source_logical_object_id is not None
            and card.logical_object_id != intent.source_logical_object_id
        )
    ):
        sink._log(
            intent.actor,
            "trigger.return_face_down.skipped",
            f"Ashcloud Phoenix left the graveyard before {item.ref} resolved.",
            {"stack": item.ref, "object_id": intent.source_object_id, "reason": "not_in_graveyard"},
            importance=1,
        )
        return None

    with sink.transaction():
        zone_intent = ZoneMoveIntent(
            actor=intent.actor,
            object_ref=card.ref,
            expected_zones=("graveyard",),
            destination="battlefield",
            reason=intent.reason,
            new_controller=intent.actor,
            tapped_policy="untapped",
            semantic_events=False,
            optional_if_missing=True,
            expected_zone_change_counter=card.zone_change_counter,
        )
        sink.move_object_intent(zone_intent)
        moved = sink.state.cards.get(intent.source_object_id)
        if moved is not None and moved.zone == "battlefield" and not moved.is_token:
            turn_card_face_down(moved)
            moved.known_to = sorted(sink.state.players.keys())
            sink._log(
                intent.actor,
                "permanent.returned_face_down",
                f"{moved.ref} returned to the battlefield face down under {intent.actor}'s control.",
                {"stack": item.ref, "card": moved.ref, "controller": intent.actor},
                importance=2,
            )
            return moved.ref
    return None


# ---------------------------------------------------------------------------
# 2. Everything Comes to Dust — exile non-convoker-type creatures, all
#    artifacts, and all enchantments
# ---------------------------------------------------------------------------


def bind_everything_comes_to_dust(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Everything Comes to Dust's resolution effect to its resolving spell."""
    del host
    if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
        raise ValueError("Everything Comes to Dust requires a resolving spell or spell copy")
    bound = dict(raw_effect)
    bound["_stack_ref"] = item.ref
    return bound


@dataclass(frozen=True, slots=True)
class EverythingComesToDustIntent:
    actor: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Everything Comes to Dust intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class EverythingComesToDustHandler:
    operation: str = EVERYTHING_COMES_TO_DUST_OP
    handler_id: str = EVERYTHING_COMES_TO_DUST_HANDLER_ID
    schema_version: int = 1
    family: str = "permanent.exile"
    rule_references: tuple[str, ...] = ("608.2", "701.10", "701.10a", "702.51", "702.51a")
    capability_dependencies: tuple[str, ...] = EVERYTHING_COMES_TO_DUST_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Everything Comes to Dust requires a resolving stack spell")
        actor = context.query.require_active_seat(context.actor)
        intent = EverythingComesToDustIntent(
            actor=actor,
            stack_ref=str(effect.get("_stack_ref") or context.source.stack_ref),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_everything_comes_to_dust_intent(
    sink: Any,
    intent: EverythingComesToDustIntent,
) -> dict[str, Any]:
    """Exile all creatures not sharing a creature type with a convoker, all artifacts, and all enchantments."""
    item = _find_resolving_item(sink, intent.stack_ref, intent.actor, label="Everything Comes to Dust")
    convoker_types = _collect_convoker_creature_types(sink, item)

    to_exile: list[Any] = []
    for card in sink.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        card_types, subtypes = _extract_types_and_subtypes(sink, card)
        is_artifact = "artifact" in card_types
        is_enchantment = "enchantment" in card_types
        is_creature = "creature" in card_types
        if is_artifact or is_enchantment:
            to_exile.append(card)
        elif is_creature and not (subtypes & convoker_types):
            to_exile.append(card)

    exiled_refs: list[str] = []
    with sink.transaction():
        for card in to_exile:
            zone_intent = ZoneMoveIntent(
                actor=intent.actor,
                object_ref=card.ref,
                expected_zones=("battlefield",),
                destination="exile",
                reason=intent.reason,
                optional_if_missing=True,
                expected_zone_change_counter=card.zone_change_counter,
            )
            sink.move_object_intent(zone_intent)
            moved = sink.state.cards.get(card.object_id)
            if moved is not None and moved.zone == "exile":
                exiled_refs.append(moved.ref)

    sink._log(
        intent.actor,
        "spell.exiled_batch",
        f"Everything Comes to Dust exiled {len(exiled_refs)} permanent(s).",
        {
            "stack": item.ref,
            "convoker_creature_types": sorted(convoker_types),
            "exiled_refs": exiled_refs,
        },
        importance=2,
    )
    return {
        "convoker_creature_types": tuple(sorted(convoker_types)),
        "exiled_refs": tuple(exiled_refs),
    }


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

P2_B2_47_HANDLERS: tuple[Any, ...] = (
    AshcloudPhoenixReturnFaceDownHandler(),
    EverythingComesToDustHandler(),
)

P2_B2_47_INTENT_TYPES = (
    AshcloudPhoenixReturnFaceDownIntent,
    EverythingComesToDustIntent,
)


def execute_p2_b2_47_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, AshcloudPhoenixReturnFaceDownIntent):
        return intent.actor, execute_ashcloud_phoenix_return_face_down_intent(sink, intent)
    if isinstance(intent, EverythingComesToDustIntent):
        return intent.actor, execute_everything_comes_to_dust_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_47 intent {type(intent).__name__}")


def bind_p2_b2_47_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == ASHCLOUD_PHOENIX_OP:
        return bind_ashcloud_phoenix_return_face_down(host, item, raw_effect)
    if op == EVERYTHING_COMES_TO_DUST_OP:
        return bind_everything_comes_to_dust(host, item, raw_effect)
    return None


__all__ = [
    "ASHCLOUD_PHOENIX_CAPABILITY",
    "ASHCLOUD_PHOENIX_HANDLER_ID",
    "ASHCLOUD_PHOENIX_NAME",
    "ASHCLOUD_PHOENIX_OP",
    "ASHCLOUD_PHOENIX_ORACLE_ID",
    "ASHCLOUD_PHOENIX_RUNTIME_DEPS",
    "ASHCLOUD_PHOENIX_TEMPLATE_ID",
    "AshcloudPhoenixReturnFaceDownHandler",
    "AshcloudPhoenixReturnFaceDownIntent",
    "EVERYTHING_COMES_TO_DUST_CAPABILITY",
    "EVERYTHING_COMES_TO_DUST_HANDLER_ID",
    "EVERYTHING_COMES_TO_DUST_NAME",
    "EVERYTHING_COMES_TO_DUST_OP",
    "EVERYTHING_COMES_TO_DUST_ORACLE_ID",
    "EVERYTHING_COMES_TO_DUST_RUNTIME_DEPS",
    "EVERYTHING_COMES_TO_DUST_TEMPLATE_ID",
    "EverythingComesToDustHandler",
    "EverythingComesToDustIntent",
    "P2_B2_47_CAPABILITIES",
    "P2_B2_47_HANDLERS",
    "P2_B2_47_INTENT_TYPES",
    "P2_B2_47_OPS",
    "P2_B2_47_ORACLE_IDS",
    "bind_ashcloud_phoenix_return_face_down",
    "bind_everything_comes_to_dust",
    "bind_p2_b2_47_effect",
    "execute_ashcloud_phoenix_return_face_down_intent",
    "execute_everything_comes_to_dust_intent",
    "execute_p2_b2_47_intent",
]
