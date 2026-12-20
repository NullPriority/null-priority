"""Stage B semantic runtime for P2 Bundle ``p2-b3-21`` (``p2-sb-81``).

Cards wired end-to-end:
1. Emergent Woodwurm (``a74e41b4-6284-453c-a586-d575735dca65``)
   - ``{6}{G}`` Creature — Wurm (4/4)
   - ``Backup 3`` (CR 702.165a): When this creature enters, put three +1/+1 counters
     on target creature. If that's another creature, it gains the following attack
     trigger ability until end of turn.
   - ``Whenever this creature attacks, look at the top X cards of your library,
     where X is its power. You may put a permanent card with mana value X or less
     from among them onto the battlefield. Put the rest on the bottom of your
     library in a random order.``

2. Excise the Imperfect (``d3264482-2a5a-45e8-987f-593b8aceac12``)
   - ``{1}{W}{W}`` Instant
   - ``Exile target nonland permanent. Its controller incubates X, where X is its
     mana value.``
   - Reuses ``IncubateIntent`` and ``quorune.incubate_execution.execute_incubate_intent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from random import Random
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap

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
