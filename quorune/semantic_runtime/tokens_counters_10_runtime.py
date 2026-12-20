"""Consolidated P2 Stage B runtime module: tokens_counters_10_runtime.

Bundles: p2_b3_21_runtime, p2_b4_57_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from random import Random
from typing import Any, Mapping
import re

from ..replacement.immutable import FrozenMap
from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_02 import shared_card_controller_811a1a86 as _card_controller
from .semantic_runtime_helpers_02 import shared_card_owner_fb9a405c as _card_owner
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_e1f1ea9e as _ensure_stats_list


# === p2_b3_21_runtime ===
# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

EMERGENT_WOODWURM_ORACLE_ID = "a74e41b4-6284-453c-a586-d575735dca65"
EMERGENT_WOODWURM_NAME = "Emergent Woodwurm"
WOODWURM_BACKUP_TEMPLATE_ID = "p2-b3-21-emergent-woodwurm-backup-v1"
WOODWURM_ATTACK_TEMPLATE_ID = "p2-b3-21-emergent-woodwurm-attack-v1"
WOODWURM_BACKUP_CAPABILITY = "trigger.emergent_woodwurm.backup_grant"
WOODWURM_ATTACK_CAPABILITY = "trigger.emergent_woodwurm.attack_look_put_permanent"
WOODWURM_BACKUP_OP = "p2_b3_21_woodwurm_backup"
WOODWURM_ATTACK_OP = "p2_b3_21_woodwurm_attack"
WOODWURM_ATTACK_CHOICE_HANDLER_ID = "choice.p2_b3_21.woodwurm_attack.v1"

WOODWURM_BACKUP_DEPS: tuple[str, ...] = (
    "trigger.keyword.backup",
    WOODWURM_BACKUP_CAPABILITY,
    "counter.producer.fixed_effect",
    "target.revalidate_resolution",
)
WOODWURM_ATTACK_DEPS: tuple[str, ...] = (
    WOODWURM_ATTACK_CAPABILITY,
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)

EXCISE_THE_IMPERFECT_ORACLE_ID = "d3264482-2a5a-45e8-987f-593b8aceac12"
EXCISE_THE_IMPERFECT_NAME = "Excise the Imperfect"
EXCISE_TEMPLATE_ID = "p2-b3-21-excise-the-imperfect-v1"
EXCISE_CAPABILITY = "spell.excise_the_imperfect.exile_and_incubate_mv"
EXCISE_OP = "p2_b3_21_excise_the_imperfect"
EXCISE_DEPS: tuple[str, ...] = (
    EXCISE_CAPABILITY,
    "token.creation.incubate",
    "token.creation.defined_transforming",
    "counter.producer.effect_entry",
    "target.revalidate_resolution",
)

P2_B3_21_OPS: frozenset[str] = frozenset({
    WOODWURM_BACKUP_OP,
    WOODWURM_ATTACK_OP,
    EXCISE_OP,
})

PERMANENT_CARD_TYPES: frozenset[str] = frozenset({
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _card_type_parts(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    """Return casefolded ``(types, subtypes, supertypes)`` for ``card``."""
    from ..characteristic_evaluation import type_parts

    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query) and getattr(card, "zone", None) == "battlefield":
        try:
            result = public_query(card)
            t = {str(x).casefold() for x in (getattr(result, "types", None) or ()) if x}
            st = {str(x).casefold() for x in (getattr(result, "subtypes", None) or ()) if x}
            sup = {str(x).casefold() for x in (getattr(result, "supertypes", None) or ()) if x}
            if t:
                return t, st, sup
        except Exception:
            pass

    chars = getattr(card, "characteristics", None) or {}
    if isinstance(chars, Mapping):
        raw_line = chars.get("type_line")
        if raw_line:
            types, subtypes, supertypes = type_parts(str(raw_line))
            return (
                {str(x).casefold() for x in types if x},
                {str(x).casefold() for x in subtypes if x},
                {str(x).casefold() for x in supertypes if x},
            )

    card_db = getattr(host, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        record = card_db.by_oracle_id(oracle_id) if hasattr(card_db, "by_oracle_id") else None
        if record is None and hasattr(card_db, "lookup") and getattr(card, "printed_name", None):
            try:
                record = card_db.lookup(card.printed_name)
            except Exception:
                record = None
        if record is not None and getattr(record, "type_line", None):
            types, subtypes, supertypes = type_parts(str(record.type_line))
            return (
                {str(x).casefold() for x in types if x},
                {str(x).casefold() for x in subtypes if x},
                {str(x).casefold() for x in supertypes if x},
            )

    return set(), set(), set()


def _is_permanent_card(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return bool(types & PERMANENT_CARD_TYPES)


def _is_nonland_permanent(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return bool(types & PERMANENT_CARD_TYPES) and "land" not in types


def _card_mana_value(host: Any, card: Any) -> int:
    """Return non-negative integer mana value for ``card`` (CR 202.3)."""
    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query) and getattr(card, "zone", None) == "battlefield":
        try:
            result = public_query(card)
            mv = getattr(result, "mana_value", None)
            if mv is not None:
                return max(0, int(mv))
        except Exception:
            pass

    chars = getattr(card, "characteristics", None) or {}
    if isinstance(chars, Mapping) and chars.get("mana_value") is not None:
        return max(0, int(chars["mana_value"]))

    card_db = getattr(host, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id and hasattr(card_db, "by_oracle_id"):
        record = card_db.by_oracle_id(oracle_id)
        if record is not None and getattr(record, "mana_value", None) is not None:
            return max(0, int(record.mana_value))
    if card_db is not None and hasattr(card_db, "lookup") and getattr(card, "printed_name", None):
        try:
            record = card_db.lookup(card.printed_name)
            if record is not None and getattr(record, "mana_value", None) is not None:
                return max(0, int(record.mana_value))
        except Exception:
            pass
    return 0


def _card_power(host: Any, card: Any) -> int:
    """Return the current effective power of ``card`` (minimum 0 for top-X count)."""
    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query):
        try:
            result = public_query(card)
            power = getattr(result, "power", None)
            if power is not None:
                return max(0, int(power))
        except Exception:
            pass

    chars = getattr(card, "characteristics", None) or {}
    base = 0
    if isinstance(chars, Mapping) and chars.get("power") not in (None, ""):
        try:
            base = int(chars["power"])
        except (TypeError, ValueError):
            base = 0
    else:
        card_db = getattr(host, "card_db", None)
        oracle_id = getattr(card, "oracle_id", None)
        if card_db is not None and oracle_id and hasattr(card_db, "by_oracle_id"):
            record = card_db.by_oracle_id(oracle_id)
            if record is not None and getattr(record, "power", None) not in (None, ""):
                try:
                    base = int(record.power)
                except (TypeError, ValueError):
                    base = 0
    counters = getattr(card, "counters", None) or {}
    if isinstance(counters, Mapping):
        base += int(counters.get("+1/+1", 0) or 0)
        base -= int(counters.get("-1/-1", 0) or 0)
    return max(0, base)


def _extract_target_ref(item: Any, label: str) -> str:
    targets = tuple(getattr(item, "targets", ()) or ())
    if not targets:
        raise ValueError(f"{label} requires a target")
    raw = targets[0]
    if isinstance(raw, Mapping):
        ref = str(raw.get("ref") or raw.get("id") or raw.get("object_id") or "").strip()
    else:
        ref = str(raw).strip()
    if not ref:
        raise ValueError(f"{label} target reference is empty")
    return ref


def _find_card_by_ref(state: Any, ref: str) -> Any | None:
    if ref in state.cards:
        return state.cards[ref]
    for card in state.cards.values():
        if getattr(card, "ref", None) == ref or getattr(card, "object_id", None) == ref:
            return card
    return None


def _find_woodwurm_attack_semantic_key(host: Any) -> str | None:
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return None
    mapping = semantics if isinstance(semantics, Mapping) else getattr(semantics, "_programs", None)
    if isinstance(mapping, Mapping):
        for key, program in mapping.items():
            if getattr(program, "template_id", None) == WOODWURM_ATTACK_TEMPLATE_ID:
                return str(key)
    return None


def _source_identity(host: Any, item: Any) -> tuple[str | None, str | None, str | None]:
    src_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None) or None
    ctx = getattr(item, "context", None)
    src_lid = None
    src_ref = None
    if isinstance(ctx, Mapping):
        src_lid = ctx.get("source_logical_object_id") or None
        src_ref = ctx.get("source_ref") or None
        if not src_oid:
            src_oid = ctx.get("source_object_id") or ctx.get("card_object_id") or None
    if src_oid:
        src_card = host.state.cards.get(src_oid)
        if src_card is not None:
            if not src_lid:
                src_lid = str(getattr(src_card, "logical_object_id", "") or "") or None
            if not src_ref:
                src_ref = str(getattr(src_card, "ref", "") or "") or None
    elif src_ref:
        src_card = _find_card_by_ref(host.state, str(src_ref))
        if src_card is not None:
            src_oid = str(getattr(src_card, "object_id", "") or "") or None
            if not src_lid:
                src_lid = str(getattr(src_card, "logical_object_id", "") or "") or None
    return (
        str(src_oid) if src_oid else None,
        str(src_lid) if src_lid else None,
        str(src_ref) if src_ref else None,
    )


def _library_top_object_ids(state: Any, seat: str, count: int) -> tuple[str, ...]:
    if count <= 0:
        return ()
    player = state.players.get(seat)
    if player is None:
        return ()
    zones = getattr(player, "zones", None)
    if isinstance(zones, Mapping) and "library" in zones:
        library = list(zones["library"] or ())
    else:
        library = list(getattr(player, "library", ()) or ())
    if not library:
        return ()
    # Convention in quorune: end of library zone list is the top of the library.
    top = library[-count:]
    return tuple(str(oid) for oid in reversed(top))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WoodwurmBackupIntent:
    actor: str
    stack_ref: str
    target_ref: str
    amount: int = 3
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    source_ref: str | None = None
    granted_semantic_key: str | None = None
    reason: str = EMERGENT_WOODWURM_NAME


@dataclass(frozen=True, slots=True)
class WoodwurmAttackCommitIntent:
    actor: str
    stack_ref: str
    looked_refs: tuple[str, ...]
    chosen_ref: str | None
    max_mana_value: int
    source_ref: str | None = None
    reason: str = EMERGENT_WOODWURM_NAME


@dataclass(frozen=True, slots=True)
class ExciseTheImperfectIntent:
    actor: str
    stack_ref: str
    target_ref: str
    source_ref: str | None = None
    reason: str = EXCISE_THE_IMPERFECT_NAME


P2_B3_21_INTENT_TYPES = (
    WoodwurmBackupIntent,
    WoodwurmAttackCommitIntent,
    ExciseTheImperfectIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_p2_b3_21_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind ``p2_b3_21_*`` raw effects from a resolving StackItem."""
    op = raw_effect.get("op")
    if op == WOODWURM_BACKUP_OP:
        target_ref = _extract_target_ref(item, f"{EMERGENT_WOODWURM_NAME} (Backup)")
        src_oid, src_lid, src_ref = _source_identity(host, item)
        amount = int(raw_effect.get("amount", 3))
        granted_key = _find_woodwurm_attack_semantic_key(host)
        return WoodwurmBackupIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            target_ref=target_ref,
            amount=amount,
            source_object_id=src_oid,
            source_logical_object_id=src_lid,
            source_ref=src_ref,
            granted_semantic_key=granted_key,
            reason=EMERGENT_WOODWURM_NAME,
        )

    if op == WOODWURM_ATTACK_OP:
        actor = str(item.controller)
        src_oid, _, src_ref = _source_identity(host, item)
        src_card = host.state.cards.get(src_oid) if src_oid else (_find_card_by_ref(host.state, src_ref) if src_ref else None)
        power_x = _card_power(host, src_card) if src_card is not None else 0
        top_oids = _library_top_object_ids(host.state, actor, power_x)
        looked_refs: list[str] = []
        eligible_refs: list[str] = []
        for oid in top_oids:
            card = host.state.cards.get(oid)
            if card is None:
                continue
            ref = str(getattr(card, "ref", oid))
            looked_refs.append(ref)
            if _is_permanent_card(host, card) and _card_mana_value(host, card) <= power_x:
                eligible_refs.append(ref)
        return FrozenMap({
            "op": WOODWURM_ATTACK_OP,
            "p2_b3_21_version": 1,
            "controller": actor,
            "stack_ref": str(item.ref),
            "source_ref": src_ref or "",
            "max_mana_value": power_x,
            "looked_refs": tuple(looked_refs),
            "eligible_refs": tuple(eligible_refs),
        })

    if op == EXCISE_OP:
        target_ref = _extract_target_ref(item, EXCISE_THE_IMPERFECT_NAME)
        _, _, src_ref = _source_identity(host, item)
        return ExciseTheImperfectIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            target_ref=target_ref,
            source_ref=src_ref or str(item.ref),
            reason=EXCISE_THE_IMPERFECT_NAME,
        )

    return None


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def execute_woodwurm_backup_intent(
    sink: Any,
    intent: WoodwurmBackupIntent,
) -> dict[str, Any]:
    """Resolve Backup 3: put 3 +1/+1 counters on target; if another creature, grant attack trigger."""
    from ..ability_fragments import GrantedTriggeredAbilitySpec, ability_fragment_to_dict
    from ..continuous_effect_model import (
        ContinuousEffectDuration,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import (
        ResolutionEffectSource,
        create_resolution_continuous_effect,
    )
    from .intents import PlaceCountersIntent

    target = _find_card_by_ref(sink.state, intent.target_ref)
    if target is None or target.zone != "battlefield" or getattr(target, "phased_out", False):
        return {"counters_placed": 0, "granted": False, "skipped": "target_illegal"}

    types, _, _ = _card_type_parts(sink, target)
    if "creature" not in types:
        return {"counters_placed": 0, "granted": False, "skipped": "target_not_creature"}

    sink.place_counters_intent(
        PlaceCountersIntent(
            actor=intent.actor,
            object_refs=(target.ref,),
            counter_name="+1/+1",
            amount=intent.amount,
            reason=intent.reason,
            source_ref=intent.source_ref or intent.stack_ref,
        )
    )

    is_other = (
        intent.source_object_id is None
        or target.object_id != intent.source_object_id
    )
    granted = False
    if is_other:
        semantic_key = intent.granted_semantic_key or _find_woodwurm_attack_semantic_key(sink)
        if semantic_key:
            spec = GrantedTriggeredAbilitySpec(
                ability_id=f"backup-woodwurm-attack:{intent.stack_ref}:{target.object_id}",
                semantic_key=semantic_key,
                event="creature.attacks",
                label=f"{EMERGENT_WOODWURM_NAME} backup attack trigger",
            )
            source = ResolutionEffectSource(
                object_id=intent.source_object_id,
                logical_object_id=intent.source_logical_object_id,
                stack_ref=intent.stack_ref,
            )
            create_resolution_continuous_effect(
                sink,
                source=source,
                targets=(target,),
                layer=Layer.ABILITY,
                sublayer="6",
                operations=(ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(spec)),),
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            )
            sink._log(
                intent.actor,
                "effect.modify",
                f"{target.ref} gained {EMERGENT_WOODWURM_NAME}'s attack trigger until end of turn.",
                {"object": target.ref, "granted_semantic_key": semantic_key, "reason": intent.reason},
                importance=1,
                changed_objects=[target.object_id],
            )
            granted = True

    return {
        "target_ref": target.ref,
        "counters_placed": intent.amount,
        "granted": granted,
    }


def execute_woodwurm_attack_commit_intent(
    sink: Any,
    intent: WoodwurmAttackCommitIntent,
) -> dict[str, Any]:
    """Put chosen permanent card (mv <= X) onto battlefield; rest to bottom in random order."""
    player = sink.state.players.get(intent.actor)
    if player is None or not player.in_game:
        return {"put_onto_battlefield": None, "bottomed_count": 0, "skipped": "player_not_in_game"}

    # Revalidate looked cards are still in actor's library.
    still_in_library: list[Any] = []
    for ref in intent.looked_refs:
        card = _find_card_by_ref(sink.state, ref)
        if card is not None and card.zone == "library" and card.owner == intent.actor:
            still_in_library.append(card)

    put_ref: str | None = None
    remaining: list[Any] = list(still_in_library)
    if intent.chosen_ref:
        chosen_card = next(
            (c for c in still_in_library if c.ref == intent.chosen_ref or c.object_id == intent.chosen_ref),
            None,
        )
        if chosen_card is not None:
            if (
                _is_permanent_card(sink, chosen_card)
                and _card_mana_value(sink, chosen_card) <= intent.max_mana_value
            ):
                sink.move_card(
                    chosen_card.object_id,
                    "battlefield",
                    controller=intent.actor,
                    reason=intent.reason,
                )
                put_ref = chosen_card.ref
                remaining = [c for c in still_in_library if c.object_id != chosen_card.object_id]

    bottomed_count = 0
    if remaining:
        zones = getattr(player, "zones", None)
        use_zones = isinstance(zones, dict) and "library" in zones
        library = list(zones["library"]) if use_zones else list(player.library)
        remaining_ids = {c.object_id for c in remaining}
        kept_above = [oid for oid in library if oid not in remaining_ids]
        ordered_ids = [c.object_id for c in remaining if c.object_id in set(library)]
        rng = getattr(sink.state, "rng", None)
        if rng is None or not hasattr(rng, "shuffle"):
            rng = Random(f"{intent.stack_ref}:{intent.actor}:{','.join(ordered_ids)}")
        rng.shuffle(ordered_ids)
        # Index 0 is the bottom of library; end is the top.
        new_library = ordered_ids + kept_above
        if use_zones:
            zones["library"] = new_library
        else:
            player.library = new_library
        bottomed_count = len(ordered_ids)
        sink._log(
            intent.actor,
            "library.bottom_random",
            f"{intent.actor} put {bottomed_count} card(s) on the bottom of their library in a random order ({EMERGENT_WOODWURM_NAME}).",
            {"player": intent.actor, "count": bottomed_count, "reason": intent.reason},
            importance=1,
            changed_players=[intent.actor],
        )

    return {
        "put_onto_battlefield": put_ref,
        "bottomed_count": bottomed_count,
    }


def execute_excise_the_imperfect_intent(
    sink: Any,
    intent: ExciseTheImperfectIntent,
) -> dict[str, Any]:
    """Exile target nonland permanent; its controller incubates X where X is its mana value."""
    from ..incubate_execution import execute_incubate_intent
    from ..incubate_model import IncubateIntent

    target = _find_card_by_ref(sink.state, intent.target_ref)
    if target is None or target.zone != "battlefield" or getattr(target, "phased_out", False):
        return {"exiled": None, "incubated": 0, "tokens": (), "skipped": "target_illegal"}

    if not _is_nonland_permanent(sink, target):
        return {"exiled": None, "incubated": 0, "tokens": (), "skipped": "target_not_nonland_permanent"}

    # Capture controller and mana value before exiling (CR 608.2h).
    target_controller = str(target.controller)
    mana_value = _card_mana_value(sink, target)

    sink.move_card(target.object_id, "exile", reason=intent.reason)

    created = execute_incubate_intent(
        sink,
        IncubateIntent(
            actor=target_controller,
            controller=target_controller,
            amount=mana_value,
            source_ref=intent.source_ref or intent.stack_ref,
            reason=intent.reason,
        ),
    )

    sink._log(
        intent.actor,
        "spell.resolve",
        f"{EXCISE_THE_IMPERFECT_NAME}: exiled {target.ref}; {target_controller} incubated {mana_value}.",
        {
            "exiled": target.ref,
            "incubate_controller": target_controller,
            "incubate_amount": mana_value,
            "tokens": list(created),
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=[target.object_id],
        changed_players=[intent.actor, target_controller],
    )

    return {
        "exiled": target.ref,
        "incubate_controller": target_controller,
        "incubated": mana_value,
        "tokens": tuple(created),
    }


def execute_p2_b3_21_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, WoodwurmBackupIntent):
        return execute_woodwurm_backup_intent(sink, intent)
    if isinstance(intent, WoodwurmAttackCommitIntent):
        return execute_woodwurm_attack_commit_intent(sink, intent)
    if isinstance(intent, ExciseTheImperfectIntent):
        return execute_excise_the_imperfect_intent(sink, intent)
    raise TypeError(f"Unsupported p2-b3-21 intent: {type(intent).__name__}")


P2_B3_21_HANDLERS: tuple[Any, ...] = ()


# === p2_b4_57_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ALLIANCE_OF_ARMS_ORACLE_ID = "be2a4595-4378-4af8-8368-e3b2bb3cb5bb"
ALLIANCE_OF_ARMS_NAME = "Alliance of Arms"
ALLIANCE_OF_ARMS_CAPABILITY = "spell.alliance_of_arms.join_forces_soldier_tokens"
ALLIANCE_OF_ARMS_TEMPLATE_ID = "p2-b4-57-alliance-of-arms-resolve-v1"
ALLIANCE_OF_ARMS_OP = "p2_b4_57_alliance_of_arms"
ALLIANCE_OF_ARMS_HANDLER_ID = "choice.p2_b4_57.alliance_of_arms.v1"
ALLIANCE_OF_ARMS_RESOLVED_EVENT = "p2.b4_57.alliance_of_arms.resolved"
ALLIANCE_OF_ARMS_STATS_KEY = "p2_b4_57_alliance_of_arms_resolutions"

DEATH_MUTATION_ORACLE_ID = "6f705338-b00b-4a6d-924f-443e7c5670b7"
DEATH_MUTATION_NAME = "Death Mutation"
DEATH_MUTATION_CAPABILITY = (
    "spell.death_mutation.destroy_nonblack_no_regen_saproling_tokens"
)
DEATH_MUTATION_TEMPLATE_ID = "p2-b4-57-death-mutation-resolve-v1"
DEATH_MUTATION_OP = "p2_b4_57_death_mutation"
DEATH_MUTATION_HANDLER_ID = "choice.p2_b4_57.death_mutation.v1"
DEATH_MUTATION_RESOLVED_EVENT = "p2.b4_57.death_mutation.resolved"
DEATH_MUTATION_FIZZLED_EVENT = "p2.b4_57.death_mutation.fizzled"
DEATH_MUTATION_STATS_KEY = "p2_b4_57_death_mutation_resolutions"

P2_B4_57_ORACLE_IDS: dict[str, str] = {
    ALLIANCE_OF_ARMS_NAME: ALLIANCE_OF_ARMS_ORACLE_ID,
    DEATH_MUTATION_NAME: DEATH_MUTATION_ORACLE_ID,
}

P2_B4_57_OPS: frozenset[str] = frozenset(
    {
        ALLIANCE_OF_ARMS_OP,
        DEATH_MUTATION_OP,
    }
)

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

















def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    rec = getattr(card, "card_record", None) or getattr(card, "record", None)
    if rec is not None:
        return rec
    db = _resolve_card_db(host_or_query)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    name = str(getattr(card, "printed_name", "") or getattr(card, "name", "") or "")
    for fn_name, arg in (
        ("by_oracle_id", oracle_id),
        ("get_by_oracle_id", oracle_id),
        ("lookup", name),
        ("by_name", name),
        ("get", name),
    ):
        if not arg:
            continue
        fn = getattr(db, fn_name, None)
        if callable(fn):
            try:
                found = fn(arg)
                if found is not None:
                    return found
            except Exception:
                continue
    return None




def _next_token_seq(state: Any) -> int:
    seq = int(getattr(state, "_p2_b4_57_tok_seq", 0) or 0) + 1
    try:
        setattr(state, "_p2_b4_57_tok_seq", seq)
    except Exception:
        pass
    return seq


def _emit_event(sink: Any, event_type: str, payload: dict[str, Any]) -> None:
    emit = getattr(sink, "emit_event", None) or getattr(sink, "record_event", None)
    if callable(emit):
        try:
            emit(event_type, payload)
            return
        except TypeError:
            pass
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        actor = str(payload.get("controller") or "")
        try:
            log_fn(actor, event_type, event_type, dict(payload))
            return
        except Exception:
            pass
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        try:
            from ..entity_models import Event

            events.append(
                Event(
                    code=event_type,
                    summary=event_type,
                    details=dict(payload),
                    turn_sequence=int(payload.get("turn_sequence") or 0),
                )
            )
            return
        except Exception:
            pass
        events.append({"code": event_type, "summary": event_type, "details": dict(payload)})


def _move_card(
    sink: Any,
    object_id: str,
    dest: str,
    *,
    controller: str | None = None,
    reason: str = "",
) -> bool:
    state = _resolve_state(sink)
    card = (getattr(state, "cards", None) or {}).get(object_id)
    if card is None:
        return False
    prev_zone = str(getattr(card, "zone", "") or "").lower()
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            if controller is not None:
                move_fn(object_id, dest, controller=controller, reason=reason)
            else:
                move_fn(object_id, dest, reason=reason)
            return str(getattr(card, "zone", "") or "").lower() == dest.lower()
        except TypeError:
            try:
                if controller is not None:
                    move_fn(object_id, dest, controller=controller)
                else:
                    move_fn(object_id, dest)
                return str(getattr(card, "zone", "") or "").lower() == dest.lower()
            except Exception:
                pass
    engine = getattr(sink, "engine", None)
    if engine is not None:
        eng_move = getattr(engine, "move_card", None)
        if callable(eng_move):
            try:
                eng_move(object_id, dest, controller=controller)
                return str(getattr(card, "zone", "") or "").lower() == dest.lower()
            except Exception:
                pass
    if prev_zone == dest.lower():
        return False
    prev_owner = _card_owner(card)
    prev_ctrl = _card_controller(card)
    players = getattr(state, "players", None) or {}
    for seat in {prev_ctrl, prev_owner}:
        pstate = players.get(seat)
        zones = getattr(pstate, "zones", None) if pstate is not None else None
        if isinstance(zones, dict) and prev_zone in zones:
            z = zones[prev_zone]
            if isinstance(z, list) and object_id in z:
                z.remove(object_id)
            elif isinstance(z, set):
                z.discard(object_id)
    setattr(card, "zone", dest.lower())
    new_ctrl = controller if controller is not None else prev_ctrl
    setattr(card, "controller", new_ctrl)
    target_seat = prev_owner if dest.lower() in {"graveyard", "hand", "library", "exile"} else new_ctrl
    t_pstate = players.get(target_seat)
    t_zones = getattr(t_pstate, "zones", None) if t_pstate is not None else None
    if isinstance(t_zones, dict) and dest.lower() in t_zones:
        tz = t_zones[dest.lower()]
        if isinstance(tz, list) and object_id not in tz:
            tz.append(object_id)
        elif isinstance(tz, set):
            tz.add(object_id)
    return True


def _create_creature_token(
    sink: Any,
    controller: str,
    *,
    name: str,
    subtype: str,
    color: str,
    power: int = 1,
    toughness: int = 1,
    tag: str = "tok",
) -> str:
    from ..entity_models import CardInstance

    state = _resolve_state(sink)
    seq = _next_token_seq(state)
    oid = f"{tag}_{seq}"
    ref = f"ref_{tag}_{seq}"
    type_line = f"Token Creature — {subtype}"
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=f"token:{tag}",
        printed_name=name,
        marked_damage=0,
        annotations={
            "is_token": True,
            "is_creature": True,
            "type_line": type_line,
            "colors": (color,),
            "power": power,
            "toughness": toughness,
            "mana_value": 0,
            "mana_cost": "",
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        cards[oid] = token
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.get("battlefield")
            if isinstance(bf, list) and oid not in bf:
                bf.append(oid)
            elif isinstance(bf, set):
                bf.add(oid)
    return oid


def _card_type_line(host_or_query: Any, card: Any) -> str:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("type_line"):
            return str(copied["type_line"])
        if anns.get("type_line"):
            return str(anns["type_line"])
    tl = getattr(card, "type_line", None)
    if tl:
        return str(tl)
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None and getattr(rec, "type_line", None):
        return str(rec.type_line)
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping) and anns.get("is_creature") is True:
        return True
    return False


def _card_colors(host_or_query: Any, card: Any) -> tuple[str, ...]:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping) and copied.get("colors") is not None:
            return tuple(str(c).upper() for c in copied["colors"] if str(c).strip())
        if anns.get("colors") is not None:
            raw = anns["colors"]
            if isinstance(raw, (list, tuple, set, frozenset)):
                return tuple(str(c).upper() for c in raw if str(c).strip())
            if isinstance(raw, str) and raw.strip():
                return tuple(ch for ch in raw.upper() if ch in "WUBRG")
    raw_colors = getattr(card, "colors", None)
    if raw_colors is not None:
        if isinstance(raw_colors, (list, tuple, set, frozenset)):
            return tuple(str(c).upper() for c in raw_colors if str(c).strip())
        if isinstance(raw_colors, str) and raw_colors.strip():
            return tuple(ch for ch in raw_colors.upper() if ch in "WUBRG")
    mana_cost = str(getattr(card, "mana_cost", "") or "")
    if not mana_cost and isinstance(anns, Mapping):
        mana_cost = str(anns.get("mana_cost") or "")
    if not mana_cost:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            rec_colors = getattr(rec, "colors", None)
            if isinstance(rec_colors, (list, tuple, set, frozenset)) and rec_colors:
                return tuple(str(c).upper() for c in rec_colors if str(c).strip())
            mana_cost = str(getattr(rec, "mana_cost", "") or "")
    found: list[str] = []
    for ch in mana_cost.upper():
        if ch in "WUBRG" and ch not in found:
            found.append(ch)
    return tuple(found)


def _is_black_card(host_or_query: Any, card: Any) -> bool:
    return "B" in _card_colors(host_or_query, card)


def _has_keyword(host_or_query: Any, card: Any, keyword: str) -> bool:
    kw_lower = keyword.lower()
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        if anns.get(kw_lower) is True:
            return True
        kws = anns.get("keywords")
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == kw_lower for k in kws):
                return True
    kws_attr = getattr(card, "keywords", None)
    if isinstance(kws_attr, (list, tuple, set, frozenset)):
        if any(str(k).lower() == kw_lower for k in kws_attr):
            return True
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if isinstance(rec_kws, (list, tuple, set, frozenset)):
            if any(str(k).lower() == kw_lower for k in rec_kws):
                return True
    return False


def _mana_value_from_cost(mana_cost: str) -> int:
    """Compute mana value on the battlefield (CR 202.3; {X} = 0 per CR 202.3e)."""
    if not mana_cost:
        return 0
    total = 0
    for sym in _MANA_SYMBOL_RE.findall(mana_cost.upper()):
        if sym in {"X", "Y", "Z"}:
            continue
        if sym.isdigit():
            total += int(sym)
        elif "/" in sym:
            parts = sym.split("/")
            nums = [int(p) for p in parts if p.isdigit()]
            total += max(nums) if nums else 1
        else:
            total += 1
    return total


def creature_mana_value(host_or_query: Any, card: Any) -> int:
    """Return the mana value of ``card`` on the battlefield (CR 202.3)."""
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        copied = anns.get("copied_characteristics")
        if isinstance(copied, Mapping):
            mv = copied.get("mana_value")
            if isinstance(mv, (int, float)) and not isinstance(mv, bool):
                return max(0, int(mv))
            mc = copied.get("mana_cost")
            if mc:
                return _mana_value_from_cost(str(mc))
        mv = anns.get("mana_value")
        if isinstance(mv, (int, float)) and not isinstance(mv, bool):
            return max(0, int(mv))
        mc = anns.get("mana_cost")
        if mc:
            return _mana_value_from_cost(str(mc))
    mv_attr = getattr(card, "mana_value", None)
    if isinstance(mv_attr, (int, float)) and not isinstance(mv_attr, bool):
        return max(0, int(mv_attr))
    mc_attr = getattr(card, "mana_cost", None)
    if mc_attr:
        return _mana_value_from_cost(str(mc_attr))
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_mv = getattr(rec, "mana_value", None)
        if isinstance(rec_mv, (int, float)) and not isinstance(rec_mv, bool):
            return max(0, int(rec_mv))
        rec_mc = getattr(rec, "mana_cost", None)
        if rec_mc:
            return _mana_value_from_cost(str(rec_mc))
    return 0


def _available_mana_in_pool(pstate: Any) -> int | None:
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return None
    total = 0
    for val in pool.values():
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            total += val
    return total


def _deduct_generic_mana(pstate: Any, amount: int) -> int:
    """Deduct up to ``amount`` mana from ``pstate.mana_pool`` if present."""
    if amount <= 0:
        return 0
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        return amount
    remaining = amount
    order = ["C"] + sorted(k for k in pool.keys() if k != "C")
    for key in order:
        if remaining <= 0:
            break
        have = pool.get(key, 0)
        if isinstance(have, int) and not isinstance(have, bool) and have > 0:
            take = min(have, remaining)
            pool[key] = have - take
            remaining -= take
    return amount - remaining


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def join_forces_turn_order(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return in-game players in APNAP order starting with ``controller``."""
    state = _resolve_state(host_or_query)
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    players = getattr(state, "players", None) or {}
    if not turn_order:
        turn_order = tuple(players.keys())
    if controller and controller in turn_order:
        ordered = apnap_order(turn_order, controller)
    else:
        ordered = turn_order
    return tuple(
        seat
        for seat in ordered
        if seat in players and getattr(players[seat], "in_game", True) is not False
    )


def legal_targets_for_death_mutation(
    host_or_query: Any,
    controller: str = "",
) -> tuple[str, ...]:
    """Return refs of legal target nonblack creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        if _is_black_card(host_or_query, card):
            continue
        if _has_keyword(host_or_query, card, "shroud"):
            continue
        if controller and _card_controller(card) != controller:
            if _has_keyword(host_or_query, card, "hexproof"):
                continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def death_mutation_target_is_legal(
    host_or_query: Any,
    target_ref_or_id: str,
    controller: str = "",
) -> tuple[bool, str]:
    """Check whether ``target_ref_or_id`` is a legal target for Death Mutation."""
    state = _resolve_state(host_or_query)
    target = _card_by_object_id_or_ref(state, target_ref_or_id)
    if target is None:
        return False, "target_missing"
    if not _on_battlefield(target):
        return False, "target_left_battlefield"
    if not _is_creature_card(host_or_query, target):
        return False, "target_not_creature"
    if _is_black_card(host_or_query, target):
        return False, "target_is_black"
    if _has_keyword(host_or_query, target, "shroud"):
        return False, "target_has_shroud"
    if controller and _card_controller(target) != controller:
        if _has_keyword(host_or_query, target, "hexproof"):
            return False, "target_has_hexproof"
    return True, "legal"


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AllianceOfArmsIntent:
    controller: str
    source_ref: str
    source_object_id: str
    payments: tuple[tuple[str, int], ...] = ()
    enforce_mana_pool: bool = False
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class DeathMutationIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str
    target_object_id: str = ""
    turn_sequence: int = 0


P2_B4_57_INTENT_TYPES = (
    AllianceOfArmsIntent,
    DeathMutationIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_alliance_of_arms(sink: Any, intent: AllianceOfArmsIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    players = getattr(state, "players", None) or {}
    order = join_forces_turn_order(sink, intent.controller)
    requested_map: dict[str, int] = {
        str(seat): max(0, int(amount)) for seat, amount in intent.payments
    }

    paid_by_player: dict[str, int] = {}
    for seat in order:
        pstate = players.get(seat)
        if pstate is None:
            continue
        req = requested_map.get(seat, 0)
        avail = _available_mana_in_pool(pstate)
        if req <= 0:
            paid_by_player[seat] = 0
        elif avail is not None and (avail > 0 or intent.enforce_mana_pool):
            paid_by_player[seat] = _deduct_generic_mana(pstate, min(req, avail))
        else:
            paid_by_player[seat] = req

    total_paid = sum(paid_by_player.values())
    tokens_by_player: dict[str, list[str]] = {}
    if total_paid > 0:
        for seat in order:
            created: list[str] = []
            for _ in range(total_paid):
                oid = _create_creature_token(
                    sink,
                    seat,
                    name="Soldier",
                    subtype="Soldier",
                    color="W",
                    power=1,
                    toughness=1,
                    tag="tok_p2_b4_57_soldier",
                )
                created.append(oid)
            tokens_by_player[seat] = created
    else:
        for seat in order:
            tokens_by_player[seat] = []

    record = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "turn_order": list(order),
        "paid_by_player": dict(paid_by_player),
        "total_paid": total_paid,
        "tokens_per_player": total_paid,
        "tokens_by_player": {k: list(v) for k, v in tokens_by_player.items()},
        "turn_sequence": turn_seq,
    }
    ctrl_pstate = players.get(intent.controller)
    if ctrl_pstate is not None:
        records = _ensure_stats_list(ctrl_pstate, ALLIANCE_OF_ARMS_STATS_KEY)
        records.append(record)

    _emit_event(sink, ALLIANCE_OF_ARMS_RESOLVED_EVENT, record)
    return {"status": "resolved", **record}


def _execute_death_mutation(sink: Any, intent: DeathMutationIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    players = getattr(state, "players", None) or {}
    target_id = intent.target_object_id or intent.target_ref
    legal, reason = death_mutation_target_is_legal(sink, target_id, intent.controller)

    if not legal:
        payload = {
            "controller": intent.controller,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "target_object_id": intent.target_object_id,
            "target_ref": intent.target_ref,
            "destroyed": False,
            "destroy_reason": reason,
            "target_mana_value": 0,
            "tokens_created": 0,
            "token_object_ids": [],
            "turn_sequence": turn_seq,
        }
        ctrl_pstate = players.get(intent.controller)
        if ctrl_pstate is not None:
            _ensure_stats_list(ctrl_pstate, DEATH_MUTATION_STATS_KEY).append(payload)
        _emit_event(sink, DEATH_MUTATION_FIZZLED_EVENT, payload)
        return {"status": "fizzled", **payload}

    target = _card_by_object_id_or_ref(state, target_id)
    target_oid = str(getattr(target, "object_id", "") or "")
    target_ref = str(getattr(target, "ref", "") or "")

    # CR 608.2h: Capture last-known mana value before destroying.
    mv = max(0, creature_mana_value(sink, target))

    # CR 701.15: "It can't be regenerated" — ignore regeneration shields.
    # CR 702.12b: Indestructible still prevents destruction, but tokens are still created.
    if _has_keyword(sink, target, "indestructible"):
        destroyed = False
        destroy_reason = "indestructible"
    else:
        destroyed = _move_card(
            sink,
            target_oid,
            "graveyard",
            controller=_card_owner(target),
            reason="destroy_no_regen",
        )
        destroy_reason = "destroyed" if destroyed else "destroy_failed"

    token_ids: list[str] = []
    for _ in range(mv):
        oid = _create_creature_token(
            sink,
            intent.controller,
            name="Saproling",
            subtype="Saproling",
            color="G",
            power=1,
            toughness=1,
            tag="tok_p2_b4_57_saproling",
        )
        token_ids.append(oid)

    payload = {
        "controller": intent.controller,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "target_object_id": target_oid,
        "target_ref": target_ref,
        "destroyed": destroyed,
        "destroy_reason": destroy_reason,
        "can_regenerate": False,
        "target_mana_value": mv,
        "tokens_created": len(token_ids),
        "token_object_ids": token_ids,
        "turn_sequence": turn_seq,
    }
    ctrl_pstate = players.get(intent.controller)
    if ctrl_pstate is not None:
        _ensure_stats_list(ctrl_pstate, DEATH_MUTATION_STATS_KEY).append(payload)

    _emit_event(sink, DEATH_MUTATION_RESOLVED_EVENT, payload)
    return {"status": "resolved", **payload}


def execute_p2_b4_57_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, AllianceOfArmsIntent):
        return _execute_alliance_of_arms(sink, intent)
    if isinstance(intent, DeathMutationIntent):
        return _execute_death_mutation(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_57 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_57_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_57_OPS:
        return None
    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_oid = str(
        raw_effect.get("_source_object_id") or getattr(item, "source_object_id", "") or ""
    )
    source_ref = str(raw_effect.get("_source_ref") or "")
    if not source_ref and source_oid:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    bound = dict(raw_effect)
    bound["player"] = controller
    bound["_source_object_id"] = source_oid
    bound["_source_ref"] = source_ref
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        for key in (
            "payments",
            "enforce_mana_pool",
            "target_ref",
            "target_object_id",
            "chosen_ref",
        ):
            if key in ctx and key not in bound:
                bound[key] = ctx[key]
    return bound


__all__ = [
    "ALLIANCE_OF_ARMS_CAPABILITY",
    "ALLIANCE_OF_ARMS_HANDLER_ID",
    "ALLIANCE_OF_ARMS_NAME",
    "ALLIANCE_OF_ARMS_OP",
    "ALLIANCE_OF_ARMS_ORACLE_ID",
    "ALLIANCE_OF_ARMS_RESOLVED_EVENT",
    "ALLIANCE_OF_ARMS_STATS_KEY",
    "ALLIANCE_OF_ARMS_TEMPLATE_ID",
    "AllianceOfArmsIntent",
    "DEATH_MUTATION_CAPABILITY",
    "DEATH_MUTATION_FIZZLED_EVENT",
    "DEATH_MUTATION_HANDLER_ID",
    "DEATH_MUTATION_NAME",
    "DEATH_MUTATION_OP",
    "DEATH_MUTATION_ORACLE_ID",
    "DEATH_MUTATION_RESOLVED_EVENT",
    "DEATH_MUTATION_STATS_KEY",
    "DEATH_MUTATION_TEMPLATE_ID",
    "DeathMutationIntent",
    "P2_B4_57_INTENT_TYPES",
    "P2_B4_57_OPS",
    "P2_B4_57_ORACLE_IDS",
    "bind_p2_b4_57_effect",
    "creature_mana_value",
    "death_mutation_target_is_legal",
    "execute_p2_b4_57_intent",
    "join_forces_turn_order",
    "legal_targets_for_death_mutation",
]
