"""Consolidated P2 Stage B runtime module: mana_casting_03_runtime.

Bundles: p2_b2_47_runtime, p2_b5_11_runtime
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
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_02 import shared_in_graveyard_4c762151 as _in_graveyard
from .semantic_runtime_helpers_02 import shared_in_exile_1ce0ba5a as _in_exile
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_e3629961 as _card_type_line
from .semantic_runtime_helpers_03 import shared_is_creature_72afb50a as _is_creature
from .semantic_runtime_helpers_03 import shared_card_keywords_d2a2fa31 as _card_keywords


# === p2_b2_47_runtime ===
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


# === p2_b5_11_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SHADOW_OF_THE_ENEMY_ORACLE_ID = "4f0c72ff-cd93-46a6-8649-2cd9ce8b8625"
SHADOW_OF_THE_ENEMY_NAME = "Shadow of the Enemy"
SHADOW_OF_THE_ENEMY_CAPABILITY = (
    "spell.shadow_of_the_enemy.exile_gy_creatures_cast_any_mana"
)
SHADOW_OF_THE_ENEMY_TEMPLATE_ID = "p2-b5-11-shadow-of-the-enemy-v1"
SHADOW_OF_THE_ENEMY_OP = "p2_b5_11_shadow_of_the_enemy"
SHADOW_OF_THE_ENEMY_HANDLER_ID = "choice.p2_b5_11.shadow_of_the_enemy.v1"
SHADOW_OF_THE_ENEMY_EVENT = "p2.b5_11.shadow_of_the_enemy.resolved"
SHADOW_OF_THE_ENEMY_CAST_EVENT = "p2.b5_11.shadow_of_the_enemy.cast"
SHADOW_OF_THE_ENEMY_STATS_KEY = "p2_b5_11_shadow_of_the_enemy_exiled"
SHADOW_OF_THE_ENEMY_ANNOTATION = "p2_b5_11_shadow_of_the_enemy"

GALION_ORACLE_ID = "9efb3aa4-0023-4e0e-8bd4-f4dff1b3be66"
GALION_NAME = "Galion, Elvenking's Butler"
GALION_CAPABILITY = "trigger.attacks.galion_set_other_creature_base_pt"
GALION_TEMPLATE_ID = "p2-b5-11-galion-attacks-v1"
GALION_OP = "p2_b5_11_galion_elvenkings_butler"
GALION_HANDLER_ID = "choice.p2_b5_11.galion_elvenkings_butler.v1"
GALION_EVENT = "p2.b5_11.galion_elvenkings_butler.resolved"
GALION_STATS_KEY = "p2_b5_11_galion_base_pt_riders"
GALION_ANNOTATION = "p2_b5_11_galion_base_pt"

P2_B5_11_ORACLE_IDS: dict[str, str] = {
    SHADOW_OF_THE_ENEMY_NAME: SHADOW_OF_THE_ENEMY_ORACLE_ID,
    GALION_NAME: GALION_ORACLE_ID,
}

P2_B5_11_OPS: frozenset[str] = frozenset(
    {
        SHADOW_OF_THE_ENEMY_OP,
        GALION_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------





























def _player_in_game(pstate: Any) -> bool:
    return bool(getattr(pstate, "in_game", True))


def _active_players(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", None) or players.keys())
    if not turn_order:
        return ()
    ordered = apnap_order(
        turn_order,
        actor if actor in turn_order else turn_order[0],
    )
    return tuple(
        seat
        for seat in ordered
        if seat in players and _player_in_game(players[seat])
    )


def _is_player_targetable_by_shadow(
    host_or_query: Any,
    seat: str,
    actor: str,
) -> bool:
    """Respect shroud, hexproof (for opponents), and protection from black/sorceries."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None or not _player_in_game(pstate):
        return False
    stats = getattr(pstate, "stats", None) or {}
    if isinstance(stats, Mapping):
        if stats.get("shroud") is True:
            return False
        if seat != actor and stats.get("hexproof") is True:
            return False
        prot = stats.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"black", "b", "sorcery", "sorceries", "everything"}:
                return False
    return True


def _is_targetable_by_galion(
    host_or_query: Any,
    card: Any,
) -> bool:
    """Galion targets another creature you control (hexproof doesn't block own ability)."""
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    if (
        "protection from green" in kws
        or "protection from creatures" in kws
        or "protection from everything" in kws
    ):
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("shroud") is True:
            return False
        prot = ann.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"green", "g", "creature", "creatures", "everything"}:
                return False
    return True


def _ensure_list_stat(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _append_card_annotation(card: Any, key: str, value: Any) -> None:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = dict(ann) if isinstance(ann, Mapping) else {}
        setattr(card, "annotations", ann)
    ann[key] = value


def _parse_int(val: Any) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, str):
        text = val.strip()
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            return None
    return None


def _card_effective_pt(
    host_or_query: Any,
    card: Any,
) -> tuple[int, int]:
    """Read a creature's current effective (power, toughness) including Layer 7c."""
    state = _resolve_state(host_or_query)
    db = _resolve_card_db(host_or_query)
    p: int | None = None
    t: int | None = None
    if hasattr(card, "effective_power") and hasattr(card, "effective_toughness"):
        try:
            ep = card.effective_power() if callable(card.effective_power) else card.effective_power
            et = card.effective_toughness() if callable(card.effective_toughness) else card.effective_toughness
            p = _parse_int(ep)
            t = _parse_int(et)
        except Exception:
            p = None
            t = None

    ann = getattr(card, "annotations", None)
    if p is None or t is None:
        base_p: int | None = None
        base_t: int | None = None
        if isinstance(ann, Mapping):
            # Check for Galion or other base P/T riders first
            galion_rider = ann.get(GALION_ANNOTATION)
            if isinstance(galion_rider, Mapping) and galion_rider.get("active", False):
                base_p = _parse_int(galion_rider.get("base_power"))
                base_t = _parse_int(galion_rider.get("base_toughness"))
            if base_p is None:
                base_p = _parse_int(ann.get("base_power"))
            if base_t is None:
                base_t = _parse_int(ann.get("base_toughness"))
        rec = _lookup_card_record(host_or_query, card)
        if base_p is None:
            base_p = _parse_int(getattr(card, "power", None))
        if base_p is None and rec is not None:
            base_p = _parse_int(getattr(rec, "power", None))
        if base_t is None:
            base_t = _parse_int(getattr(card, "toughness", None))
        if base_t is None and rec is not None:
            base_t = _parse_int(getattr(rec, "toughness", None))
        base_p = 0 if base_p is None else base_p
        base_t = 0 if base_t is None else base_t

        counters = getattr(card, "counters", None) or {}
        plus_one = int(counters.get("+1/+1", 0) or 0) if isinstance(counters, Mapping) else 0
        minus_one = int(counters.get("-1/-1", 0) or 0) if isinstance(counters, Mapping) else 0
        mod_p = 0
        mod_t = 0
        if isinstance(ann, Mapping):
            mod_p = int(_parse_int(ann.get("power_mod")) or 0)
            mod_t = int(_parse_int(ann.get("toughness_mod")) or 0)
        if p is None:
            p = base_p + plus_one - minus_one + mod_p
        if t is None:
            t = base_t + plus_one - minus_one + mod_t

    return int(p), int(t)


# ---------------------------------------------------------------------------
# 1. Shadow of the Enemy
# ---------------------------------------------------------------------------

def legal_shadow_of_the_enemy_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return active player seats legally targetable by Shadow of the Enemy."""
    return tuple(
        seat
        for seat in _active_players(host_or_query, actor)
        if _is_player_targetable_by_shadow(host_or_query, seat, actor)
    )


def _graveyard_creature_cards(
    host_or_query: Any,
    target_player: str,
) -> list[Any]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    out: list[Any] = []
    for card in cards.values():
        if _in_graveyard(card) and _card_owner(card) == target_player:
            if _is_creature(host_or_query, card):
                out.append(card)
    out.sort(key=lambda c: str(getattr(c, "object_id", "") or ""))
    return out


@dataclass(frozen=True, slots=True)
class ShadowOfTheEnemyIntent:
    actor: str
    source_ref: str
    target_player: str
    turn_sequence: int


def bind_p2_b5_11_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_11_OPS:
        return None
    if raw_effect.get("p2_b5_11_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_11_version for {op}")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    source_card = _card_by_object_id_or_ref(host, source_oid) if source_oid else None
    source_ref = (
        str(getattr(source_card, "ref", "") or "")
        if source_card is not None
        else str(raw_effect.get("_source_ref") or "")
    )
    bound = dict(raw_effect)
    bound["_actor"] = str(getattr(item, "controller", "") or "")
    bound["_source_ref"] = source_ref
    if op == SHADOW_OF_THE_ENEMY_OP:
        bound.setdefault("player", "$controller")
    return bound


def _exile_cards_for_shadow(
    sink: Any,
    card_oids: list[str],
    actor: str,
) -> None:
    if not card_oids:
        return
    from ..zone_transitions import ZoneTransitionOwner

    zto = ZoneTransitionOwner(sink)
    if len(card_oids) > 1 and hasattr(zto, "move_cards_simultaneously"):
        zto.move_cards_simultaneously(
            [(oid, "exile") for oid in card_oids],
            reason="shadow_of_the_enemy_exile",
        )
    else:
        for oid in card_oids:
            zto.move_card(
                oid,
                "exile",
                exiling_controller=actor,
            )


def _execute_shadow_of_the_enemy(
    sink: Any,
    intent: ShadowOfTheEnemyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    target_player = intent.target_player

    if not target_player or not _is_player_targetable_by_shadow(sink, target_player, actor):
        details: dict[str, Any] = {
            "card_name": SHADOW_OF_THE_ENEMY_NAME,
            "actor": actor,
            "source_ref": intent.source_ref,
            "target_player": target_player,
            "exiled_object_ids": [],
            "exiled_refs": [],
            "exiled_count": 0,
            "mana_of_any_type": True,
            "reason": "illegal_or_no_target",
            "turn_sequence": intent.turn_sequence,
        }
        sink._log(
            actor,
            SHADOW_OF_THE_ENEMY_EVENT,
            f"{SHADOW_OF_THE_ENEMY_NAME} resolved with no legal target",
            details,
        )
        return SHADOW_OF_THE_ENEMY_EVENT, details

    creatures = _graveyard_creature_cards(sink, target_player)
    exiled_oids = [str(getattr(c, "object_id", "") or "") for c in creatures]
    exiled_refs = [str(getattr(c, "ref", "") or "") for c in creatures]
    exiled_names = [str(getattr(c, "printed_name", "") or "") for c in creatures]

    # Record pre-move zone generation so CR 400.7 re-exile invalidates old riders.
    _exile_cards_for_shadow(sink, exiled_oids, actor)

    actor_state = players.get(actor)
    riders = _ensure_list_stat(actor_state, SHADOW_OF_THE_ENEMY_STATS_KEY) if actor_state is not None else None
    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source_card, "object_id", "") or "") if source_card is not None else ""

    for card in creatures:
        oid = str(getattr(card, "object_id", "") or "")
        ref = str(getattr(card, "ref", "") or "")
        name = str(getattr(card, "printed_name", "") or "")
        rider_id = f"{SHADOW_OF_THE_ENEMY_STATS_KEY}:{intent.turn_sequence}:{oid}"
        rider = {
            "rider_id": rider_id,
            "card_name": SHADOW_OF_THE_ENEMY_NAME,
            "caster": actor,
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "target_player": target_player,
            "object_id": oid,
            "ref": ref,
            "exiled_card_name": name,
            "turn_sequence": intent.turn_sequence,
            "mana_of_any_type": True,
            "active": True,
            "cast": False,
        }
        if riders is not None:
            riders.append(rider)
        _append_card_annotation(
            card,
            SHADOW_OF_THE_ENEMY_ANNOTATION,
            {
                "rider_id": rider_id,
                "caster": actor,
                "source_ref": intent.source_ref,
                "mana_of_any_type": True,
                "active": True,
            },
        )

    details = {
        "card_name": SHADOW_OF_THE_ENEMY_NAME,
        "actor": actor,
        "source_ref": intent.source_ref,
        "target_player": target_player,
        "exiled_object_ids": exiled_oids,
        "exiled_refs": exiled_refs,
        "exiled_names": exiled_names,
        "exiled_count": len(exiled_oids),
        "mana_of_any_type": True,
        "turn_sequence": intent.turn_sequence,
    }
    sink._log(
        actor,
        SHADOW_OF_THE_ENEMY_EVENT,
        f"{SHADOW_OF_THE_ENEMY_NAME} exiled {len(exiled_oids)} creature card(s) from {target_player}'s graveyard",
        details,
    )
    return SHADOW_OF_THE_ENEMY_EVENT, details


def shadow_of_the_enemy_castable_cards(
    host_or_query: Any,
    caster: str,
) -> tuple[str, ...]:
    """Return refs of exiled cards ``caster`` may currently cast via Shadow of the Enemy."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(caster)
    if pstate is None or not _player_in_game(pstate):
        return ()
    stats = getattr(pstate, "stats", None) or {}
    riders = stats.get(SHADOW_OF_THE_ENEMY_STATS_KEY) or []
    result: list[str] = []
    seen: set[str] = set()
    for rider in riders:
        if not isinstance(rider, dict) or not rider.get("active", False):
            continue
        if rider.get("cast", False):
            continue
        oid = str(rider.get("object_id") or "")
        card = _card_by_object_id_or_ref(host_or_query, oid)
        if card is None or not _in_exile(card):
            rider["active"] = False
            continue
        ann = getattr(card, "annotations", None) or {}
        marker = ann.get(SHADOW_OF_THE_ENEMY_ANNOTATION) if isinstance(ann, Mapping) else None
        if not isinstance(marker, Mapping) or marker.get("rider_id") != rider.get("rider_id"):
            # CR 400.7: card left exile and returned as a new object.
            rider["active"] = False
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in seen:
            seen.add(ref)
            result.append(ref)
    return tuple(result)


def can_cast_with_shadow_of_the_enemy(
    host_or_query: Any,
    caster: str,
    card_ref_or_oid: str,
) -> bool:
    """Return True if ``caster`` may cast ``card_ref_or_oid`` via Shadow of the Enemy."""
    card = _card_by_object_id_or_ref(host_or_query, card_ref_or_oid)
    if card is None:
        return False
    ref = str(getattr(card, "ref", "") or "")
    return ref in shadow_of_the_enemy_castable_cards(host_or_query, caster)


def mark_shadow_of_the_enemy_card_cast(
    sink: Any,
    caster: str,
    card_ref_or_oid: str,
) -> dict[str, Any] | None:
    """Consume the Shadow of the Enemy cast permission when casting an exiled card."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(caster)
    if pstate is None:
        return None
    card = _card_by_object_id_or_ref(sink, card_ref_or_oid)
    if card is None or not _in_exile(card):
        return None
    oid = str(getattr(card, "object_id", "") or "")
    stats = getattr(pstate, "stats", None) or {}
    riders = stats.get(SHADOW_OF_THE_ENEMY_STATS_KEY) or []
    for rider in riders:
        if not isinstance(rider, dict) or not rider.get("active", False):
            continue
        if rider.get("object_id") != oid or rider.get("cast", False):
            continue
        ann = getattr(card, "annotations", None) or {}
        marker = ann.get(SHADOW_OF_THE_ENEMY_ANNOTATION) if isinstance(ann, Mapping) else None
        if not isinstance(marker, Mapping) or marker.get("rider_id") != rider.get("rider_id"):
            rider["active"] = False
            continue
        rider["active"] = False
        rider["cast"] = True
        details = {
            "card_name": SHADOW_OF_THE_ENEMY_NAME,
            "caster": caster,
            "object_id": oid,
            "ref": str(getattr(card, "ref", "") or ""),
            "mana_of_any_type": True,
        }
        sink._log(
            caster,
            SHADOW_OF_THE_ENEMY_CAST_EVENT,
            f"{caster} cast {getattr(card, 'printed_name', oid)} via {SHADOW_OF_THE_ENEMY_NAME} (mana of any type)",
            details,
        )
        return details
    return None


# ---------------------------------------------------------------------------
# 2. Galion, Elvenking's Butler
# ---------------------------------------------------------------------------

def legal_galion_targets(
    host_or_query: Any,
    actor: str,
    source_ref_or_oid: str = "",
) -> tuple[str, ...]:
    """Return refs of other creatures controlled by ``actor`` legally targetable by Galion."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    source_card = (
        _card_by_object_id_or_ref(host_or_query, source_ref_or_oid)
        if source_ref_or_oid
        else None
    )
    source_oid = (
        str(getattr(source_card, "object_id", "") or "")
        if source_card is not None
        else ""
    )
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        oid = str(getattr(card, "object_id", "") or "")
        if source_oid and oid == source_oid:
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_galion(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    refs.sort()
    return tuple(refs)


@dataclass(frozen=True, slots=True)
class GalionElvenkingsButlerIntent:
    actor: str
    source_ref: str
    target_ref: str
    turn_sequence: int
    locked_power: int | None = None
    locked_toughness: int | None = None


def _execute_galion_elvenkings_butler(
    sink: Any,
    intent: GalionElvenkingsButlerIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    target_ref = intent.target_ref

    if not target_ref:
        details: dict[str, Any] = {
            "card_name": GALION_NAME,
            "actor": actor,
            "source_ref": intent.source_ref,
            "target_ref": "",
            "applied": False,
            "reason": "no_target_chosen",
            "turn_sequence": intent.turn_sequence,
        }
        sink._log(
            actor,
            GALION_EVENT,
            f"{GALION_NAME} attack trigger resolved with no target chosen",
            details,
        )
        return GALION_EVENT, details

    legal_refs = legal_galion_targets(sink, actor, intent.source_ref)
    target_card = _card_by_ref(sink, target_ref)
    if target_card is None or target_ref not in legal_refs:
        details = {
            "card_name": GALION_NAME,
            "actor": actor,
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "applied": False,
            "reason": "target_no_longer_legal",
            "turn_sequence": intent.turn_sequence,
        }
        sink._log(
            actor,
            GALION_EVENT,
            f"{GALION_NAME} attack trigger fizzled (target illegal on resolution)",
            details,
        )
        return GALION_EVENT, details

    # Lock in Galion's power and toughness at resolution (CR 608.2h).
    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    if intent.locked_power is not None and intent.locked_toughness is not None:
        new_p = int(intent.locked_power)
        new_t = int(intent.locked_toughness)
    elif source_card is not None:
        new_p, new_t = _card_effective_pt(sink, source_card)
    else:
        # Printed fallback for LKI if source object is completely unavailable.
        new_p, new_t = 4, 4

    target_oid = str(getattr(target_card, "object_id", "") or "")
    source_oid = (
        str(getattr(source_card, "object_id", "") or "")
        if source_card is not None
        else ""
    )

    ann = getattr(target_card, "annotations", None)
    if not isinstance(ann, dict):
        ann = dict(ann) if isinstance(ann, Mapping) else {}
        setattr(target_card, "annotations", ann)
    previous_base_power = ann.get("base_power")
    previous_base_toughness = ann.get("base_toughness")

    ann["base_power"] = new_p
    ann["base_toughness"] = new_t
    ann[GALION_ANNOTATION] = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "base_power": new_p,
        "base_toughness": new_t,
        "previous_base_power": previous_base_power,
        "previous_base_toughness": previous_base_toughness,
        "layer": "7b",
        "duration": "until_end_of_turn",
        "turn_sequence": intent.turn_sequence,
        "active": True,
    }

    actor_state = players.get(actor)
    if actor_state is not None:
        riders = _ensure_list_stat(actor_state, GALION_STATS_KEY)
        riders.append(
            {
                "card_name": GALION_NAME,
                "source_ref": intent.source_ref,
                "source_object_id": source_oid,
                "target_ref": target_ref,
                "target_object_id": target_oid,
                "base_power": new_p,
                "base_toughness": new_t,
                "previous_base_power": previous_base_power,
                "previous_base_toughness": previous_base_toughness,
                "layer": "7b",
                "duration": "until_end_of_turn",
                "turn_sequence": intent.turn_sequence,
                "active": True,
            }
        )

    details = {
        "card_name": GALION_NAME,
        "actor": actor,
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "target_object_id": target_oid,
        "base_power": new_p,
        "base_toughness": new_t,
        "layer": "7b",
        "duration": "until_end_of_turn",
        "applied": True,
        "turn_sequence": intent.turn_sequence,
    }
    sink._log(
        actor,
        GALION_EVENT,
        f"{GALION_NAME} set {getattr(target_card, 'printed_name', target_ref)}'s base P/T to {new_p}/{new_t} until end of turn",
        details,
    )
    return GALION_EVENT, details


def effective_galion_target_pt(
    host_or_query: Any,
    target_ref_or_oid: str,
) -> tuple[int, int]:
    """Compute effective (power, toughness) of a creature honoring Galion's Layer 7b base P/T."""
    card = _card_by_object_id_or_ref(host_or_query, target_ref_or_oid)
    if card is None:
        raise SemanticNodeError(f"Unknown card: {target_ref_or_oid}")
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        rider = ann.get(GALION_ANNOTATION)
        if isinstance(rider, Mapping) and rider.get("active", False):
            base_p = int(rider["base_power"])
            base_t = int(rider["base_toughness"])
            counters = getattr(card, "counters", None) or {}
            plus_one = int(counters.get("+1/+1", 0) or 0) if isinstance(counters, Mapping) else 0
            minus_one = int(counters.get("-1/-1", 0) or 0) if isinstance(counters, Mapping) else 0
            mod_p = int(_parse_int(ann.get("power_mod")) or 0)
            mod_t = int(_parse_int(ann.get("toughness_mod")) or 0)
            return base_p + plus_one - minus_one + mod_p, base_t + plus_one - minus_one + mod_t
    return _card_effective_pt(host_or_query, card)


def clear_galion_base_pt_effects(
    sink: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Cleanup Galion's until-end-of-turn Layer 7b base P/T effects (CR 514.2)."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    cleared = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(GALION_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if not isinstance(rider, dict) or not rider.get("active", False):
                continue
            if turn_sequence is not None and rider.get("turn_sequence") != turn_sequence:
                continue
            rider["active"] = False
            rider["ended_reason"] = "cleanup_end_of_turn"
            cleared += 1
            target_card = _card_by_object_id_or_ref(sink, str(rider.get("target_object_id") or ""))
            if target_card is None:
                continue
            ann = getattr(target_card, "annotations", None)
            if isinstance(ann, dict):
                prev_p = rider.get("previous_base_power")
                prev_t = rider.get("previous_base_toughness")
                if prev_p is None:
                    ann.pop("base_power", None)
                else:
                    ann["base_power"] = prev_p
                if prev_t is None:
                    ann.pop("base_toughness", None)
                else:
                    ann["base_toughness"] = prev_t
                cur = ann.get(GALION_ANNOTATION)
                if isinstance(cur, dict):
                    cur["active"] = False
                    cur["ended_reason"] = "cleanup_end_of_turn"
    return cleared


def execute_p2_b5_11_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ShadowOfTheEnemyIntent):
        return _execute_shadow_of_the_enemy(sink, intent)
    if isinstance(intent, GalionElvenkingsButlerIntent):
        return _execute_galion_elvenkings_butler(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_11 intent: {type(intent).__name__}")


P2_B5_11_INTENT_TYPES = (
    ShadowOfTheEnemyIntent,
    GalionElvenkingsButlerIntent,
)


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
