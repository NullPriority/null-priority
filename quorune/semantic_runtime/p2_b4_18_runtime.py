"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-138`` (``p2-b4-18``).

Cards covered:
1. Valiant Endeavor (``4ba1f2c5-6456-4809-a563-fd5bd311869a``, AFC)
   - ``Roll two d6 and choose one result. Destroy each creature with power
     greater than or equal to that result. Then create a number of 2/2 white
     Knight creature tokens with vigilance equal to the other result.``

2. Vrondiss, Rage of Ancients (``2160c837-342b-409f-a1db-0ec5ac023ccf``, AFC)
   - ``Enrage — Whenever Vrondiss is dealt damage, you may create a 5/4 red
     and green Dragon Spirit creature token with "When this token deals damage,
     sacrifice it."``
   - ``Whenever you roll one or more dice, you may have Vrondiss deal 1 damage
     to itself.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.die_roll_occurrence import (
    FixedDieRollOccurrence,
    plan_fixed_die_roll,
    publish_roll_event,
)
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VALIANT_ENDEAVOR_ORACLE_ID = "4ba1f2c5-6456-4809-a563-fd5bd311869a"
VALIANT_ENDEAVOR_NAME = "Valiant Endeavor"
VALIANT_ENDEAVOR_CAPABILITY = (
    "spell.valiant_endeavor.roll_two_d6_destroy_and_create_knights"
)
VALIANT_ENDEAVOR_TEMPLATE_ID = "p2-b4-18-valiant-endeavor-v1"
VALIANT_ENDEAVOR_OP = "p2_b4_18_valiant_endeavor"
VALIANT_ENDEAVOR_HANDLER_ID = "choice.p2_b4_18.valiant_endeavor.v1"
VALIANT_ENDEAVOR_DIE_ROLLED_EVENT = "p2.b4_18.valiant_endeavor.die_rolled"
VALIANT_ENDEAVOR_EVENT = "p2.b4_18.valiant_endeavor.resolved"
VALIANT_ENDEAVOR_DIE_ROLL_ANNOTATION = "p2_b4_18_valiant_endeavor_roll"

VRONDISS_ORACLE_ID = "2160c837-342b-409f-a1db-0ec5ac023ccf"
VRONDISS_NAME = "Vrondiss, Rage of Ancients"
VRONDISS_ENRAGE_CAPABILITY = "trigger.vrondiss.enrage_create_dragon_spirit_token"
VRONDISS_ENRAGE_TEMPLATE_ID = "p2-b4-18-vrondiss-enrage-v1"
VRONDISS_ENRAGE_OP = "p2_b4_18_vrondiss_enrage"
VRONDISS_ENRAGE_HANDLER_ID = "choice.p2_b4_18.vrondiss_enrage.v1"
VRONDISS_ENRAGE_EVENT = "p2.b4_18.vrondiss.enrage_resolved"

VRONDISS_DICE_ROLL_CAPABILITY = "trigger.vrondiss.dice_roll_self_damage"
VRONDISS_DICE_ROLL_TEMPLATE_ID = "p2-b4-18-vrondiss-dice-roll-v1"
VRONDISS_DICE_ROLL_OP = "p2_b4_18_vrondiss_dice_roll"
VRONDISS_DICE_ROLL_HANDLER_ID = "choice.p2_b4_18.vrondiss_dice_roll.v1"
VRONDISS_DICE_ROLL_EVENT = "p2.b4_18.vrondiss.dice_roll_resolved"

VRONDISS_DRAGON_SPIRIT_SAC_EVENT = "p2.b4_18.vrondiss.dragon_spirit_sacrificed"
VRONDISS_DRAGON_SPIRIT_TAG = "p2_b4_18_dragon_spirit_sac_on_damage"

KNIGHT_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "name": "Knight",
    "type_line": "Token Creature — Knight",
    "types": ["Creature"],
    "subtypes": ["Knight"],
    "colors": ["W"],
    "power": 2,
    "toughness": 2,
    "keywords": ["Vigilance"],
}

DRAGON_SPIRIT_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "name": "Dragon Spirit",
    "type_line": "Token Creature — Dragon Spirit",
    "types": ["Creature"],
    "subtypes": ["Dragon", "Spirit"],
    "colors": ["R", "G"],
    "power": 5,
    "toughness": 4,
    "keywords": [],
    "oracle_text": "When this token deals damage, sacrifice it.",
}

P2_B4_18_ORACLE_IDS: dict[str, str] = {
    VALIANT_ENDEAVOR_NAME: VALIANT_ENDEAVOR_ORACLE_ID,
    VRONDISS_NAME: VRONDISS_ORACLE_ID,
}

P2_B4_18_OPS: frozenset[str] = frozenset(
    {
        VALIANT_ENDEAVOR_OP,
        VRONDISS_ENRAGE_OP,
        VRONDISS_DICE_ROLL_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _card_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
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
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _card_keywords(host_or_query: Any, card: Any) -> tuple[str, ...]:
    collected: list[str] = []
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            kw = data.get("keywords")
            if isinstance(kw, (list, tuple, set, frozenset)):
                collected.extend(str(k).lower() for k in kw)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        kw = ann.get("keywords")
        if isinstance(kw, (list, tuple, set, frozenset)):
            collected.extend(str(k).lower() for k in kw)
        if ann.get("indestructible") is True:
            collected.append("indestructible")
    kw = getattr(card, "keywords", None)
    if isinstance(kw, (list, tuple, set, frozenset)):
        collected.extend(str(k).lower() for k in kw)
    query_fn = getattr(host_or_query, "_public_object_query_result", None)
    if callable(query_fn):
        try:
            row = query_fn(card, _maximum_layer=None)
            row_kw = getattr(row, "keywords", None) or getattr(row, "effective_keywords", None)
            if isinstance(row_kw, (list, tuple, set, frozenset)):
                collected.extend(str(k).lower() for k in row_kw)
        except Exception:
            pass
    return tuple(collected)


def _is_indestructible(host_or_query: Any, card: Any) -> bool:
    return "indestructible" in _card_keywords(host_or_query, card)


def card_effective_power(host_or_query: Any, card: Any) -> int:
    """Return effective power (Layer 7c) with graceful fallback to annotations/printed."""
    ann = getattr(card, "annotations", None)
    temp_bonus = 0
    if isinstance(ann, Mapping):
        try:
            temp_bonus = int(ann.get("temp_power_bonus", 0))
        except (TypeError, ValueError):
            temp_bonus = 0
    query_fn = getattr(host_or_query, "_public_object_query_result", None)
    if callable(query_fn):
        try:
            row = query_fn(card, _maximum_layer=None)
            eff_p = getattr(row, "effective_power", None)
            if eff_p is not None:
                return int(eff_p) + temp_bonus
        except Exception:
            pass
    if isinstance(ann, Mapping):
        base = ann.get("power")
        if base is not None:
            try:
                counters = getattr(card, "counters", {}) or {}
                c_delta = int(counters.get("+1/+1", 0)) - int(counters.get("-1/-1", 0))
                return int(base) + temp_bonus + c_delta
            except (TypeError, ValueError):
                pass
    printed_p = getattr(card, "power", None)
    if printed_p is not None:
        try:
            return int(printed_p) + temp_bonus
        except (TypeError, ValueError):
            pass
    return temp_bonus


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, details)


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        annotations = list(annotations or ())
        state.annotations = annotations
    return annotations


def _turn_seed(state: Any) -> int:
    config = getattr(state, "config", None)
    if config is not None and getattr(config, "seed", None) is not None:
        return int(config.seed)
    return int(getattr(state, "seed", 0) or 0)


def _current_turn_sequence(state: Any) -> int:
    return int(getattr(state, "turn_sequence", 0))


def _dispatch_event(host: Any, event_name: str, payload: dict[str, Any]) -> None:
    dispatch = getattr(host, "_dispatch_semantic_event", None)
    if callable(dispatch):
        try:
            dispatch(event_name, payload)
        except Exception:
            pass


def roll_valiant_endeavor_dice(
    host_or_query: Any,
    *,
    seat: str,
    source_ref: str,
    ordinal: int = 1,
) -> FixedDieRollOccurrence:
    """Roll two deterministic d6 for Valiant Endeavor via ``plan_fixed_die_roll``."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state)
    instruction_key = f"p2_b4_18:valiant_endeavor:{source_ref}:t{turn_seq}:r{ordinal}"
    return plan_fixed_die_roll(
        6,
        seed=_turn_seed(state),
        instruction_key=instruction_key,
        seat=seat,
        rolls=2,
    )


def _battlefield_creatures(host_or_query: Any) -> tuple[Any, ...]:
    state = _resolve_state(host_or_query)
    creatures: list[Any] = []
    for card in state.cards.values():
        if card.zone != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if _is_creature(host_or_query, card):
            creatures.append(card)
    creatures.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(creatures)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ValiantEndeavorIntent:
    """Roll two d6, choose one result as destroy threshold, create Knights equal to other."""

    actor: str
    source_ref: str
    roll_results: tuple[int, int]
    chosen_index: int

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("ValiantEndeavorIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("ValiantEndeavorIntent requires a valid source_ref")
        if (
            not isinstance(self.roll_results, tuple)
            or len(self.roll_results) != 2
            or any(type(v) is not int or not (1 <= v <= 6) for v in self.roll_results)
        ):
            raise SemanticNodeError(
                f"ValiantEndeavorIntent roll_results must be two ints in 1..6; got {self.roll_results!r}"
            )
        if type(self.chosen_index) is not int or self.chosen_index not in (0, 1):
            raise SemanticNodeError(
                f"ValiantEndeavorIntent chosen_index must be 0 or 1; got {self.chosen_index!r}"
            )

    @property
    def destroy_threshold(self) -> int:
        return self.roll_results[self.chosen_index]

    @property
    def token_count(self) -> int:
        return self.roll_results[1 - self.chosen_index]


@dataclass(frozen=True, slots=True)
class VrondissEnrageIntent:
    """Optionally create a 5/4 red and green Dragon Spirit token with sacrifice-on-damage."""

    actor: str
    source_ref: str
    create_token: bool

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("VrondissEnrageIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("VrondissEnrageIntent requires a valid source_ref")
        if type(self.create_token) is not bool:
            raise SemanticNodeError("VrondissEnrageIntent create_token must be a bool")


@dataclass(frozen=True, slots=True)
class VrondissDiceRollIntent:
    """Optionally have Vrondiss deal 1 damage to itself when controller rolls one or more dice."""

    actor: str
    source_ref: str
    deal_damage: bool

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("VrondissDiceRollIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("VrondissDiceRollIntent requires a valid source_ref")
        if type(self.deal_damage) is not bool:
            raise SemanticNodeError("VrondissDiceRollIntent deal_damage must be a bool")


@dataclass(frozen=True, slots=True)
class VrondissDragonSpiritSacrificeIntent:
    """Sacrifice a Vrondiss Dragon Spirit token when it deals damage."""

    actor: str
    token_ref: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("VrondissDragonSpiritSacrificeIntent requires a valid actor")
        if type(self.token_ref) is not str or not self.token_ref:
            raise SemanticNodeError(
                "VrondissDragonSpiritSacrificeIntent requires a valid token_ref"
            )


P2_B4_18_INTENT_TYPES: tuple[type, ...] = (
    ValiantEndeavorIntent,
    VrondissEnrageIntent,
    VrondissDiceRollIntent,
    VrondissDragonSpiritSacrificeIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_18_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_18_OPS:
        return None
    if raw_effect.get("p2_b4_18_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_18_version for {op}")

    actor = str(item.controller)
    source_ref = ""
    card_oid = getattr(item, "card_object_id", None)
    if card_oid:
        source_card = host.state.cards.get(card_oid)
        if source_card is not None:
            source_ref = source_card.ref
    if not source_ref:
        source_oid = getattr(item, "source_object_id", None)
        if source_oid:
            source_card = host.state.cards.get(source_oid)
            if source_card is not None:
                source_ref = source_card.ref
    if not source_ref:
        source_ref = str(
            getattr(item, "source_ref", None) or getattr(item, "ref", "") or ""
        )

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_valiant_endeavor(
    sink: Any,
    intent: ValiantEndeavorIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    turn_seq = _current_turn_sequence(state)
    destroy_threshold = intent.destroy_threshold
    token_count = intent.token_count

    roll_record = {
        "kind": VALIANT_ENDEAVOR_DIE_ROLL_ANNOTATION,
        "source_ref": intent.source_ref,
        "player": intent.actor,
        "sides": 6,
        "natural_results": list(intent.roll_results),
        "chosen_index": intent.chosen_index,
        "destroy_threshold": destroy_threshold,
        "token_count": token_count,
        "turn_sequence": turn_seq,
    }
    _ensure_annotations_list(state).append(roll_record)
    _log_event(
        sink,
        intent.actor,
        VALIANT_ENDEAVOR_DIE_ROLLED_EVENT,
        f"{VALIANT_ENDEAVOR_NAME}: {intent.actor} rolled {intent.roll_results[0]} and "
        f"{intent.roll_results[1]} on 2d6 (destroy >= {destroy_threshold}, "
        f"create {token_count} Knight token(s))",
        dict(roll_record),
    )

    # Publish the standard dice roll event (once per instruction, CR 706.2)
    occurrence = FixedDieRollOccurrence(
        seat=intent.actor,
        instruction_key=f"p2_b4_18:valiant_endeavor:{intent.source_ref}:t{turn_seq}",
        sides=6,
        samples=intent.roll_results,
        ignored_indices=(),
        results=intent.roll_results,
    )
    try:
        publish_roll_event(sink, occurrence)
    except Exception:
        _dispatch_event(sink, "random.dice.rolled", {"player": intent.actor})

    # Step 1: Destroy each creature with effective power >= destroy_threshold.
    to_destroy: list[Any] = []
    skipped_indestructible: list[str] = []
    for card in _battlefield_creatures(sink):
        power = card_effective_power(sink, card)
        if power < destroy_threshold:
            continue
        if _is_indestructible(sink, card):
            skipped_indestructible.append(str(card.ref))
            continue
        to_destroy.append(card)

    destroyed_refs: list[str] = []
    if to_destroy:
        from ..zone_transitions import ZoneTransitionOwner

        owner_helper = ZoneTransitionOwner(sink)
        oids = [card.object_id for card in to_destroy]
        dest_controllers = {
            card.object_id: card.owner for card in to_destroy
        }
        destroyed_refs = [str(card.ref) for card in to_destroy]
        move_sim = getattr(owner_helper, "move_cards_simultaneously", None)
        if callable(move_sim):
            changes = [(oid, "graveyard") for oid in oids]
            move_sim(
                changes,
                destination_controllers=dest_controllers,
                reason=VALIANT_ENDEAVOR_NAME,
            )
        else:
            for card in to_destroy:
                owner_helper.move_card(
                    card.object_id,
                    "graveyard",
                    controller=card.owner,
                    reason=VALIANT_ENDEAVOR_NAME,
                )

    # Step 2: "Then" create token_count 2/2 white Knight creature tokens with vigilance.
    # Newly created tokens are NOT destroyed by step 1 even if destroy_threshold <= 2.
    created_token_refs: list[str] = []
    if token_count > 0:
        from ..token_creation import create_tokens

        refs = create_tokens(
            sink,
            intent.actor,
            name="Knight",
            quantity=token_count,
            tapped=False,
            characteristics=dict(KNIGHT_TOKEN_CHARACTERISTICS),
            reason=VALIANT_ENDEAVOR_NAME,
        )
        created_token_refs = [str(r) for r in refs]

    details = {
        "outcome": "resolved",
        "source_ref": intent.source_ref,
        "roll_results": list(intent.roll_results),
        "chosen_index": intent.chosen_index,
        "destroy_threshold": destroy_threshold,
        "destroyed_refs": destroyed_refs,
        "skipped_indestructible_refs": skipped_indestructible,
        "token_count": token_count,
        "created_token_refs": created_token_refs,
    }
    _log_event(
        sink,
        intent.actor,
        VALIANT_ENDEAVOR_EVENT,
        f"{VALIANT_ENDEAVOR_NAME}: destroyed {len(destroyed_refs)} creature(s) "
        f"(power >= {destroy_threshold}), created {len(created_token_refs)} Knight token(s)",
        details,
    )
    return intent.actor, details


def _execute_vrondiss_enrage(
    sink: Any,
    intent: VrondissEnrageIntent,
) -> tuple[str, dict[str, Any]]:
    if not intent.create_token:
        details = {
            "outcome": "declined",
            "source_ref": intent.source_ref,
            "created_token_refs": [],
        }
        _log_event(
            sink,
            intent.actor,
            VRONDISS_ENRAGE_EVENT,
            f"{VRONDISS_NAME}: declined to create Dragon Spirit token",
            details,
        )
        return intent.actor, details

    from ..token_creation import create_tokens

    refs = create_tokens(
        sink,
        intent.actor,
        name="Dragon Spirit",
        quantity=1,
        tapped=False,
        characteristics=dict(DRAGON_SPIRIT_TOKEN_CHARACTERISTICS),
        reason=f"{VRONDISS_NAME} (Enrage)",
    )
    created_refs = [str(r) for r in refs]

    for ref in created_refs:
        token = _card_by_ref(sink, ref)
        if token is not None:
            ann = getattr(token, "annotations", None)
            if not isinstance(ann, dict):
                ann = dict(ann or {})
                token.annotations = ann
            ann[VRONDISS_DRAGON_SPIRIT_TAG] = True
            ann["oracle_text"] = "When this token deals damage, sacrifice it."

    details = {
        "outcome": "created_token",
        "source_ref": intent.source_ref,
        "created_token_refs": created_refs,
    }
    _log_event(
        sink,
        intent.actor,
        VRONDISS_ENRAGE_EVENT,
        f"{VRONDISS_NAME}: created a 5/4 red and green Dragon Spirit creature token",
        details,
    )
    return intent.actor, details


def _execute_vrondiss_dice_roll(
    sink: Any,
    intent: VrondissDiceRollIntent,
) -> tuple[str, dict[str, Any]]:
    if not intent.deal_damage:
        details = {
            "outcome": "declined",
            "source_ref": intent.source_ref,
            "damage_dealt": 0,
        }
        _log_event(
            sink,
            intent.actor,
            VRONDISS_DICE_ROLL_EVENT,
            f"{VRONDISS_NAME}: declined to deal 1 damage to itself",
            details,
        )
        return intent.actor, details

    source = _card_by_ref(sink, intent.source_ref)
    if (
        source is None
        or source.zone != "battlefield"
        or getattr(source, "phased_out", False)
    ):
        details = {
            "outcome": "fizzled",
            "reason": "source_missing",
            "source_ref": intent.source_ref,
            "damage_dealt": 0,
        }
        _log_event(
            sink,
            intent.actor,
            VRONDISS_DICE_ROLL_EVENT,
            f"{VRONDISS_NAME}: fizzled (no longer on battlefield)",
            details,
        )
        return intent.actor, details

    source.marked_damage = int(getattr(source, "marked_damage", 0) or 0) + 1
    details = {
        "outcome": "dealt_self_damage",
        "source_ref": intent.source_ref,
        "damage_dealt": 1,
        "marked_damage": source.marked_damage,
    }
    _log_event(
        sink,
        intent.actor,
        VRONDISS_DICE_ROLL_EVENT,
        f"{VRONDISS_NAME}: dealt 1 damage to itself (marked damage now {source.marked_damage})",
        details,
    )
    _dispatch_event(
        sink,
        "damage.dealt",
        {
            "source": source.object_id,
            "source_ref": source.ref,
            "target": source.object_id,
            "target_ref": source.ref,
            "amount": 1,
            "controller": intent.actor,
        },
    )
    return intent.actor, details


def _execute_dragon_spirit_sacrifice(
    sink: Any,
    intent: VrondissDragonSpiritSacrificeIntent,
) -> tuple[str, dict[str, Any]]:
    token = _card_by_ref(sink, intent.token_ref)
    if (
        token is None
        or token.zone != "battlefield"
        or getattr(token, "phased_out", False)
    ):
        details = {
            "outcome": "skipped",
            "reason": "token_not_on_battlefield",
            "token_ref": intent.token_ref,
        }
        _log_event(
            sink,
            intent.actor,
            VRONDISS_DRAGON_SPIRIT_SAC_EVENT,
            "Dragon Spirit token sacrifice skipped (no longer on battlefield)",
            details,
        )
        return intent.actor, details

    from ..zone_transitions import ZoneTransitionOwner

    ZoneTransitionOwner(sink).move_card(
        token.object_id,
        "graveyard",
        controller=token.owner,
        reason="Dragon Spirit dealt damage (sacrifice trigger)",
    )
    details = {
        "outcome": "sacrificed",
        "token_ref": intent.token_ref,
    }
    _log_event(
        sink,
        intent.actor,
        VRONDISS_DRAGON_SPIRIT_SAC_EVENT,
        f"{intent.actor} sacrificed Dragon Spirit token after it dealt damage",
        details,
    )
    return intent.actor, details


def execute_p2_b4_18_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ValiantEndeavorIntent):
        return _execute_valiant_endeavor(sink, intent)
    if isinstance(intent, VrondissEnrageIntent):
        return _execute_vrondiss_enrage(sink, intent)
    if isinstance(intent, VrondissDiceRollIntent):
        return _execute_vrondiss_dice_roll(sink, intent)
    if isinstance(intent, VrondissDragonSpiritSacrificeIntent):
        return _execute_dragon_spirit_sacrifice(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_18 intent: {type(intent).__name__}")
