"""Consolidated P2 Stage B runtime module: mana_casting_08_runtime.

Bundles: p2_b3_17_runtime, p2_b4_24_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence
import hashlib
from typing import Any, Mapping

from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_card_by_ref_ed11a9b8 as _card_by_ref
from .semantic_runtime_helpers_01 import shared_log_event_4de3b2dd as _log_event
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_9b07a60a as _ensure_annotations_list
from .semantic_runtime_helpers_01 import shared_turn_seed_e8fc1f29 as _turn_seed
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_fc903167 as _current_turn_sequence


# === p2_b3_17_runtime ===
# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SUBJUGATE_ORACLE_ID = "eb56141a-eb43-40e9-8ff1-e0ef5424f6a4"
SUBJUGATE_NAME = "Subjugate the Hobbits"
SUBJUGATE_TEMPLATE_ID = "p2-b3-17-subjugate-the-hobbits-v1"
SUBJUGATE_CAPABILITY = "spell.subjugate_the_hobbits.mass_control_noncommander_mv3"
SUBJUGATE_OP = "p2_b3_17_subjugate_the_hobbits"
SUBJUGATE_DEPS: tuple[str, ...] = (
    SUBJUGATE_CAPABILITY,
    "control.gain_indefinite_zone_object",
)

SUMMONS_ORACLE_ID = "aede5485-7b8c-4e29-a3a4-9a3513dc733f"
SUMMONS_NAME = "Summons of Saruman"
SUMMONS_TEMPLATE_ID = "p2-b3-17-summons-of-saruman-resolve-v1"
SUMMONS_FLASHBACK_TEMPLATE_ID = "p2-b3-17-summons-of-saruman-flashback-v1"
SUMMONS_CAPABILITY = "spell.summons_of_saruman.amass_mill_free_cast"
SUMMONS_FLASHBACK_CAPABILITY = "casting.flashback.variable_exile_graveyard_cost"
SUMMONS_OP = "p2_b3_17_summons_of_saruman"
SUMMONS_CAST_CHOICE_OP = "p2_b3_17_summons_of_saruman_cast_choice"
SUMMONS_FLASHBACK_OP = "p2_b3_17_summons_of_saruman_flashback"
SUMMONS_CAST_HANDLER_ID = "p2-b3-17-summons-of-saruman-cast-choice"
SUMMONS_DEPS: tuple[str, ...] = (
    SUMMONS_CAPABILITY,
    "token.creation.fixed_definition",
    "library.mill.fixed_count",
)
SUMMONS_FLASHBACK_DEPS: tuple[str, ...] = (
    SUMMONS_FLASHBACK_CAPABILITY,
)

SUMMONS_ORC_ARMY_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "type_line": "Creature — Orc Army",
    "types": ["Creature"],
    "subtypes": ["Orc", "Army"],
    "colors": ["B"],
    "power": 0,
    "toughness": 0,
    "mana_value": 0,
}

SUMMONS_OF_SARUMAN_FLASHBACK_SPEC: dict[str, Any] = {
    "kind": "flashback",
    "mana_cost": "{3}{U}{R}",
    "exile_from_graveyard": "X",
    "capability": SUMMONS_FLASHBACK_CAPABILITY,
}

P2_B3_17_OPS: frozenset[str] = frozenset({
    SUBJUGATE_OP,
    SUMMONS_OP,
    SUMMONS_CAST_CHOICE_OP,
    SUMMONS_FLASHBACK_OP,
})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _lookup_card_record(host: Any, card: Any) -> Any | None:
    if getattr(card, "is_token", False):
        return None
    card_db = getattr(host, "card_db", None)
    if card_db is None:
        return None
    oid = getattr(card, "oracle_id", None)
    if oid and hasattr(card_db, "lookup_by_oracle_id"):
        try:
            rec = card_db.lookup_by_oracle_id(str(oid))
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if name and hasattr(card_db, "lookup"):
        try:
            return card_db.lookup(str(name))
        except Exception:
            return None
    return None


def _card_types(host: Any, card: Any) -> set[str]:
    """Return casefolded card types for a card/permanent."""
    from ..characteristic_evaluation import type_parts

    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query) and getattr(card, "zone", None) == "battlefield":
        try:
            result = public_query(card)
            types = getattr(result, "types", None)
            if types is not None:
                return {str(t).casefold() for t in types if t}
        except Exception:
            pass
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        raw_types = chars.get("types")
        if raw_types:
            return {str(t).casefold() for t in raw_types if t}
        tl = str(chars.get("type_line") or "")
        if tl:
            types, _, _ = type_parts(tl)
            return {str(t).casefold() for t in types if t}
    rec = _lookup_card_record(host, card)
    if rec is not None:
        tl = str(getattr(rec, "type_line", "") or "")
        if tl:
            types, _, _ = type_parts(tl)
            return {str(t).casefold() for t in types if t}
    return set()


def _card_subtypes(host: Any, card: Any) -> set[str]:
    """Return casefolded subtypes for a card/permanent."""
    from ..characteristic_evaluation import type_parts

    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query) and getattr(card, "zone", None) == "battlefield":
        try:
            result = public_query(card)
            subtypes = getattr(result, "subtypes", None)
            if subtypes is not None:
                return {str(s).casefold() for s in subtypes if s}
        except Exception:
            pass
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        raw_subtypes = chars.get("subtypes")
        if raw_subtypes:
            return {str(s).casefold() for s in raw_subtypes if s}
        tl = str(chars.get("type_line") or "")
        if tl:
            _, subs, _ = type_parts(tl)
            return {str(s).casefold() for s in subs if s}
    rec = _lookup_card_record(host, card)
    if rec is not None:
        tl = str(getattr(rec, "type_line", "") or "")
        if tl:
            _, subs, _ = type_parts(tl)
            return {str(s).casefold() for s in subs if s}
    return set()


def _card_is_creature(host: Any, card: Any) -> bool:
    return "creature" in _card_types(host, card)


def _card_is_instant_or_sorcery(host: Any, card: Any) -> bool:
    types = _card_types(host, card)
    return "instant" in types or "sorcery" in types


def _card_mana_value(host: Any, card: Any) -> int:
    """Return integer mana value for a card/permanent (CR 202.3)."""
    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query) and getattr(card, "zone", None) == "battlefield":
        try:
            result = public_query(card)
            mv = getattr(result, "mana_value", None)
            if mv is not None and not isinstance(mv, bool):
                return int(mv)
        except Exception:
            pass
    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping) and chars.get("mana_value") is not None:
        mv = chars["mana_value"]
        if not isinstance(mv, bool):
            return int(mv)
    rec = _lookup_card_record(host, card)
    if rec is not None:
        mv = getattr(rec, "mana_value", None)
        if mv is not None and not isinstance(mv, bool):
            return int(mv)
    return 0


def _extract_x_value(item: Any, raw_effect: Mapping[str, Any]) -> int:
    """Extract nonnegative integer X from a resolving StackItem or effect."""
    ctx = getattr(item, "context", None)
    candidates: list[Any] = []
    if isinstance(ctx, Mapping):
        for key in ("x_value", "chosen_x", "x", "X"):
            if key in ctx and ctx[key] is not None:
                candidates.append(ctx[key])
    for attr in ("x_value", "chosen_x"):
        val = getattr(item, attr, None)
        if val is not None:
            candidates.append(val)
    if "x_value" in raw_effect and raw_effect["x_value"] is not None:
        candidates.append(raw_effect["x_value"])
    if not candidates:
        return 0
    raw = candidates[0]
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValueError(f"{SUMMONS_NAME} requires an integer X value, got {raw!r}")
    if raw < 0:
        raise ValueError(f"{SUMMONS_NAME} requires nonnegative X, got {raw}")
    return raw


def _find_controlled_armies(host: Any, controller: str) -> list[Any]:
    return sorted(
        (
            card
            for card in host.state.cards.values()
            if card.zone == "battlefield"
            and not card.phased_out
            and card.controller == controller
            and "army" in _card_subtypes(host, card)
        ),
        key=lambda c: c.ref,
    )


def _eligible_milled_spell_refs(host: Any, milled_cards: Sequence[Any], x_value: int) -> tuple[str, ...]:
    eligible: list[str] = []
    for card in milled_cards:
        if card is None:
            continue
        if card.zone not in ("graveyard", "exile"):
            continue
        if getattr(card, "face_down", False):
            continue
        if not _card_is_instant_or_sorcery(host, card):
            continue
        if _card_mana_value(host, card) <= x_value:
            eligible.append(card.ref)
    return tuple(eligible)


def _find_card_by_ref(host: Any, ref: str) -> Any | None:
    for card in host.state.cards.values():
        if card.ref == ref:
            return card
    return None


def can_cast_summons_from_graveyard_with_flashback(
    host: Any,
    actor: str,
    card: Any,
    *,
    x_value: int,
) -> bool:
    """Return True if ``card`` is in ``actor``'s graveyard and enough other cards can be exiled for X."""
    if isinstance(x_value, bool) or not isinstance(x_value, int) or x_value < 0:
        return False
    if card.zone != "graveyard" or card.owner != actor:
        return False
    other_gy = [
        oid
        for oid in host.state.players[actor].zones["graveyard"]
        if oid != card.object_id
    ]
    return len(other_gy) >= x_value


def prepare_summons_flashback_exile(
    host: Any,
    actor: str,
    card: Any,
    *,
    exile_refs: Sequence[str],
    x_value: int,
) -> tuple[str, ...]:
    """Exile exactly X other cards from ``actor``'s graveyard as part of Flashback cost."""
    if not can_cast_summons_from_graveyard_with_flashback(host, actor, card, x_value=x_value):
        raise ValueError(f"{SUMMONS_NAME} cannot be cast with flashback for X={x_value}")
    if len(exile_refs) != x_value or len(set(exile_refs)) != x_value:
        raise ValueError(f"{SUMMONS_NAME} flashback requires exactly {x_value} distinct graveyard cards to exile")
    exiled_refs: list[str] = []
    targets: list[Any] = []
    for ref in exile_refs:
        target = _find_card_by_ref(host, ref)
        if target is None or target.zone != "graveyard" or target.owner != actor or target.object_id == card.object_id:
            raise ValueError(f"{SUMMONS_NAME} flashback exile card {ref!r} is not another card in {actor}'s graveyard")
        targets.append(target)
    for target in targets:
        host.move_card(target.object_id, "exile", reason=f"{SUMMONS_NAME} (flashback cost)", log=True)
        exiled_refs.append(target.ref)
    return tuple(exiled_refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SubjugateTheHobbitsIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    reason: str = SUBJUGATE_NAME


@dataclass(frozen=True, slots=True)
class SummonsOfSarumanIntent:
    actor: str
    stack_ref: str
    x_value: int
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    army_ref: str | None = None
    reason: str = SUMMONS_NAME


@dataclass(frozen=True, slots=True)
class SummonsOfSarumanCastChoiceIntent:
    actor: str
    stack_ref: str
    selected_ref: str | None
    x_value: int
    candidate_refs: tuple[str, ...] = ()
    reason: str = SUMMONS_NAME


P2_B3_17_INTENT_TYPES = (
    SubjugateTheHobbitsIntent,
    SummonsOfSarumanIntent,
    SummonsOfSarumanCastChoiceIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_p2_b3_17_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind ``p2_b3_17_*`` raw effects from a resolving StackItem to intents."""
    op = raw_effect.get("op")
    src_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None) or None
    src_lid = None
    if isinstance(getattr(item, "context", None), Mapping):
        src_lid = item.context.get("source_logical_object_id") or None
    if src_oid and not src_lid:
        src_card = host.state.cards.get(src_oid)
        if src_card is not None:
            src_lid = str(getattr(src_card, "logical_object_id", "") or "") or None

    if op == SUBJUGATE_OP:
        return SubjugateTheHobbitsIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            source_object_id=str(src_oid) if src_oid else None,
            source_logical_object_id=str(src_lid) if src_lid else None,
            reason=SUBJUGATE_NAME,
        )
    if op == SUMMONS_OP:
        x_value = _extract_x_value(item, raw_effect)
        army_ref = None
        if isinstance(getattr(item, "context", None), Mapping):
            raw_army = item.context.get("army_ref")
            if raw_army:
                army_ref = str(raw_army)
        return SummonsOfSarumanIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            x_value=x_value,
            source_object_id=str(src_oid) if src_oid else None,
            source_logical_object_id=str(src_lid) if src_lid else None,
            army_ref=army_ref,
            reason=SUMMONS_NAME,
        )
    return None


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def execute_subjugate_the_hobbits_intent(
    sink: Any,
    intent: SubjugateTheHobbitsIntent,
) -> dict[str, Any]:
    """Gain control of each noncommander creature with mana value 3 or less."""
    from ..continuous_effect_model import ContinuousEffectDuration
    from ..continuous_effect_state import ResolutionEffectSource
    from ..control_effects import gain_control_of_refs

    actor_player = sink.state.players.get(intent.actor)
    if actor_player is None or not actor_player.in_game:
        return {"gained": (), "skipped": "actor_not_in_game"}

    eligible = sorted(
        (
            card
            for card in sink.state.cards.values()
            if card.zone == "battlefield"
            and not card.phased_out
            and not bool(getattr(card, "is_commander", False))
            and _card_is_creature(sink, card)
            and _card_mana_value(sink, card) <= 3
        ),
        key=lambda c: c.ref,
    )

    if not eligible:
        sink._log(
            intent.actor,
            "control.none_eligible",
            f"{SUBJUGATE_NAME}: no eligible noncommander creatures with mana value 3 or less.",
            {"controller": intent.actor, "source": intent.stack_ref, "reason": intent.reason},
            importance=1,
            changed_players=[intent.actor],
        )
        return {"gained": ()}

    source_oid = intent.source_object_id or None
    source_lid = intent.source_logical_object_id or None
    if source_oid and not source_lid:
        src_card = sink.state.cards.get(source_oid)
        if src_card is not None:
            source_lid = str(getattr(src_card, "logical_object_id", "") or "") or None
    source = ResolutionEffectSource(
        object_id=source_oid,
        logical_object_id=source_lid,
        stack_ref=intent.stack_ref,
    )

    gain_control_of_refs(
        sink,
        actor=intent.actor,
        object_refs=tuple(c.ref for c in eligible),
        controller=intent.actor,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        source=source,
        reason=intent.reason,
    )

    gained_refs = tuple(c.ref for c in eligible)
    sink._log(
        intent.actor,
        "control.mass_gain",
        f"{SUBJUGATE_NAME}: {intent.actor} gained control of {len(gained_refs)} creature(s).",
        {
            "controller": intent.actor,
            "source": intent.stack_ref,
            "objects": list(gained_refs),
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=[c.object_id for c in eligible],
        changed_players=[intent.actor],
    )
    return {"gained": gained_refs}


def execute_summons_of_saruman_intent(
    sink: Any,
    intent: SummonsOfSarumanIntent,
) -> dict[str, Any]:
    """Amass Orcs X, mill X cards, and compute eligible instant/sorcery cards to cast free."""
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
    from ..milling import MillRequest, current_public_milled_cards, mill_cards
    from ..token_creation import create_tokens

    actor_player = sink.state.players.get(intent.actor)
    if actor_player is None or not actor_player.in_game:
        return {
            "army_ref": None,
            "created_token": False,
            "counters_added": 0,
            "milled_refs": (),
            "eligible_cast_refs": (),
            "skipped": "actor_not_in_game",
        }

    x_value = intent.x_value
    if isinstance(x_value, bool) or not isinstance(x_value, int) or x_value < 0:
        raise ValueError(f"{SUMMONS_NAME} requires nonnegative integer X, got {x_value!r}")

    source_oid = intent.source_object_id or None
    source_lid = intent.source_logical_object_id or None
    if source_oid and not source_lid:
        src_card = sink.state.cards.get(source_oid)
        if src_card is not None:
            source_lid = str(getattr(src_card, "logical_object_id", "") or "") or None
    source = ResolutionEffectSource(
        object_id=source_oid,
        logical_object_id=source_lid,
        stack_ref=intent.stack_ref,
    )

    # 1. Amass Orcs X (CR 701.47)
    armies = _find_controlled_armies(sink, intent.actor)
    created_token = False
    army_card: Any = None
    if armies:
        if intent.army_ref:
            for candidate in armies:
                if candidate.ref == intent.army_ref:
                    army_card = candidate
                    break
        if army_card is None:
            army_card = armies[0]
        if "orc" not in _card_subtypes(sink, army_card):
            create_resolution_continuous_effect(
                sink,
                source=source,
                targets=(army_card,),
                layer=Layer.TYPE,
                sublayer="4",
                operations=(ContinuousOperation("add_types", ("Orc",), field="subtypes"),),
                duration=ContinuousEffectDuration.ZONE_OBJECT,
            )
    else:
        token_refs = create_tokens(
            sink,
            intent.actor,
            name="Orc Army",
            quantity=1,
            tapped=False,
            characteristics=dict(SUMMONS_ORC_ARMY_TOKEN_CHARACTERISTICS),
            reason=f"{intent.reason} (amass Orcs)",
        )
        created_token = bool(token_refs)
        if token_refs:
            army_card = _find_card_by_ref(sink, token_refs[0])

    counters_added = 0
    if army_card is not None and x_value > 0:
        army_card.counters["+1/+1"] = int(army_card.counters.get("+1/+1", 0)) + x_value
        counters_added = x_value
        sink._log(
            intent.actor,
            "counter.add",
            f"Put {x_value} +1/+1 counter(s) on {army_card.ref} ({SUMMONS_NAME}).",
            {
                "object": army_card.ref,
                "counter": "+1/+1",
                "amount": x_value,
                "total": army_card.counters["+1/+1"],
                "reason": intent.reason,
            },
            importance=1,
            changed_objects=[army_card.object_id],
        )

    # 2. Mill X cards (CR 701.13)
    milled_cards: tuple[Any, ...] = ()
    if x_value > 0:
        mill_result = mill_cards(
            sink,
            MillRequest(
                actor=intent.actor,
                player=intent.actor,
                count=x_value,
                reason=intent.reason,
            ),
        )
        milled_cards = current_public_milled_cards(sink, mill_result)

    milled_refs = tuple(c.ref for c in milled_cards)
    eligible_cast_refs = _eligible_milled_spell_refs(sink, milled_cards, x_value)

    return {
        "army_ref": army_card.ref if army_card is not None else None,
        "created_token": created_token,
        "counters_added": counters_added,
        "milled_refs": milled_refs,
        "eligible_cast_refs": eligible_cast_refs,
        "x_value": x_value,
    }


def execute_summons_of_saruman_cast_choice_intent(
    sink: Any,
    intent: SummonsOfSarumanCastChoiceIntent,
) -> dict[str, Any]:
    """Cast the chosen milled instant/sorcery without paying its mana cost, or decline."""
    from ..entity_models import StackItem

    if intent.selected_ref is None:
        sink._log(
            intent.actor,
            "spell.free_cast_declined",
            f"{intent.actor} declined to cast a spell from among the cards milled by {SUMMONS_NAME}.",
            {"player": intent.actor, "source": intent.stack_ref, "reason": intent.reason},
            importance=1,
            changed_players=[intent.actor],
        )
        return {"cast_ref": None, "declined": True}

    if intent.candidate_refs and intent.selected_ref not in intent.candidate_refs:
        raise ValueError(f"{intent.selected_ref!r} is not among the eligible cards milled by {SUMMONS_NAME}")

    card = _find_card_by_ref(sink, intent.selected_ref)
    if card is None:
        raise ValueError(f"Selected card {intent.selected_ref!r} not found")
    if card.zone not in ("graveyard", "exile"):
        raise ValueError(f"Selected card {card.ref} is no longer in a public milled zone (zone={card.zone!r})")
    if not _card_is_instant_or_sorcery(sink, card):
        raise ValueError(f"Selected card {card.ref} is not an instant or sorcery")
    if _card_mana_value(sink, card) > intent.x_value:
        raise ValueError(f"Selected card {card.ref} has mana value greater than X={intent.x_value}")

    prev_zone = card.zone
    zone_list = sink.state.players[card.owner].zones.get(prev_zone)
    if zone_list is not None and card.object_id in zone_list:
        zone_list.remove(card.object_id)
    card.zone = "stack"
    card.controller = intent.actor
    card.zone_timestamp = sink._next_zone_timestamp()
    stack_ref = sink._next_ref("S")
    stack_item = StackItem(
        stack_id=sink._stable_runtime_id("stack", stack_ref),
        ref=stack_ref,
        kind="spell",
        controller=intent.actor,
        label=card.printed_name,
        card_object_id=card.object_id,
        source_object_id=card.object_id,
        context={
            "without_paying_mana_cost": True,
            "cast_via": SUMMONS_NAME,
            "source_stack_ref": intent.stack_ref,
        },
    )
    sink.state.stack.append(stack_item)
    sink._log(
        intent.actor,
        "spell.cast",
        f"{intent.actor} cast {card.printed_name} without paying its mana cost ({SUMMONS_NAME}).",
        {
            "player": intent.actor,
            "card": card.ref,
            "stack_item": stack_ref,
            "without_paying_mana_cost": True,
            "source": intent.stack_ref,
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=[card.object_id],
        changed_players=[intent.actor],
    )
    return {"cast_ref": card.ref, "stack_ref": stack_ref, "declined": False}


def execute_p2_b3_17_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, SubjugateTheHobbitsIntent):
        return execute_subjugate_the_hobbits_intent(sink, intent)
    if isinstance(intent, SummonsOfSarumanIntent):
        return execute_summons_of_saruman_intent(sink, intent)
    if isinstance(intent, SummonsOfSarumanCastChoiceIntent):
        return execute_summons_of_saruman_cast_choice_intent(sink, intent)
    raise TypeError(f"Unsupported p2-b3-17 intent: {type(intent).__name__}")


P2_B3_17_HANDLERS: tuple[Any, ...] = ()


# === p2_b4_24_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ZAFFAI_ORACLE_ID = "02d529df-6299-4e8f-9794-70c8061efdc4"
ZAFFAI_NAME = "Zaffai, Thunder Conductor"
ZAFFAI_CAPABILITY = "trigger.zaffai.magecraft_scry_token_random_damage"
ZAFFAI_TEMPLATE_ID = "p2-b4-24-zaffai-magecraft-v1"
ZAFFAI_OP = "p2_b4_24_zaffai_magecraft"
ZAFFAI_HANDLER_ID = "choice.p2_b4_24.zaffai_magecraft.v1"
ZAFFAI_EVENT = "p2.b4_24.zaffai.magecraft_resolved"
ZAFFAI_TOKEN_NAME = "Elemental"
ZAFFAI_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "type_line": "Token Creature — Elemental",
    "colors": ["U", "R"],
    "power": "4",
    "toughness": "4",
    "keywords": [],
}

NIKO_DEFIES_DESTINY_ORACLE_ID = "e79bf038-071e-448e-ad95-234c207a9575"
NIKO_DEFIES_DESTINY_NAME = "Niko Defies Destiny"

NIKO_CHAPTER_1_CAPABILITY = (
    "saga.niko_defies_destiny.chapter_1_gain_life_per_foretold"
)
NIKO_CHAPTER_1_TEMPLATE_ID = "p2-b4-24-niko-chapter-1-v1"
NIKO_CHAPTER_1_OP = "p2_b4_24_niko_chapter_1"
NIKO_CHAPTER_1_HANDLER_ID = "choice.p2_b4_24.niko_chapter_1.v1"
NIKO_CHAPTER_1_EVENT = "p2.b4_24.niko_defies_destiny.chapter_1_resolved"

NIKO_CHAPTER_2_CAPABILITY = "saga.niko_defies_destiny.chapter_2_add_restricted_wu"
NIKO_CHAPTER_2_TEMPLATE_ID = "p2-b4-24-niko-chapter-2-v1"
NIKO_CHAPTER_2_OP = "p2_b4_24_niko_chapter_2"
NIKO_CHAPTER_2_HANDLER_ID = "choice.p2_b4_24.niko_chapter_2.v1"
NIKO_CHAPTER_2_EVENT = "p2.b4_24.niko_defies_destiny.chapter_2_resolved"
NIKO_RESTRICTED_MANA_STATS_KEY = "p2_b4_24_niko_restricted_mana"

NIKO_CHAPTER_3_CAPABILITY = (
    "saga.niko_defies_destiny.chapter_3_return_foretell_from_graveyard"
)
NIKO_CHAPTER_3_TEMPLATE_ID = "p2-b4-24-niko-chapter-3-v1"
NIKO_CHAPTER_3_OP = "p2_b4_24_niko_chapter_3"
NIKO_CHAPTER_3_HANDLER_ID = "choice.p2_b4_24.niko_chapter_3.v1"
NIKO_CHAPTER_3_EVENT = "p2.b4_24.niko_defies_destiny.chapter_3_resolved"

P2_B4_24_ORACLE_IDS: dict[str, str] = {
    ZAFFAI_NAME: ZAFFAI_ORACLE_ID,
    NIKO_DEFIES_DESTINY_NAME: NIKO_DEFIES_DESTINY_ORACLE_ID,
}

P2_B4_24_OPS: frozenset[str] = frozenset(
    {
        ZAFFAI_OP,
        NIKO_CHAPTER_1_OP,
        NIKO_CHAPTER_2_OP,
        NIKO_CHAPTER_3_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------









def _player_stats(state: Any, seat: str) -> dict[str, Any]:
    player_state = state.players.get(seat)
    if player_state is None:
        raise SemanticNodeError(f"Unknown player seat: {seat}")
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats or {})
        player_state.stats = stats
    return stats






def _active_opponents(state: Any, actor: str) -> tuple[str, ...]:
    """Return sorted seats of opponents currently in the game."""
    opponents: list[str] = []
    for seat, player in state.players.items():
        if seat == actor:
            continue
        if not bool(getattr(player, "in_game", True)):
            continue
        opponents.append(str(seat))
    return tuple(sorted(opponents))


def select_zaffai_random_opponent(
    host_or_query: Any,
    *,
    actor: str,
    source_ref: str,
    spell_ref: str = "",
    ordinal: int = 1,
) -> str | None:
    """Deterministically choose an opponent at random for Zaffai's 10+ MV clause."""
    state = _resolve_state(host_or_query)
    opponents = _active_opponents(state, actor)
    if not opponents:
        return None
    if len(opponents) == 1:
        return opponents[0]
    turn_seq = _current_turn_sequence(state)
    seed = _turn_seed(state)
    material = f"{seed}:p2_b4_24:zaffai:{source_ref}:t{turn_seq}:{spell_ref}:r{ordinal}"
    digest = hashlib.sha256(material.encode("utf-8")).digest()
    index = int.from_bytes(digest[:8], "big") % len(opponents)
    return opponents[index]


def top_n_library_cards(
    host_or_query: Any,
    player: str,
    count: int,
) -> tuple[Any, ...]:
    """Return up to ``count`` cards from the top of ``player``'s library, top-first."""
    if count <= 0:
        return ()
    state = _resolve_state(host_or_query)
    player_state = state.players.get(player)
    if player_state is None:
        return ()
    library = tuple(player_state.zones.get("library", ()))
    if not library:
        return ()
    top_oids = list(reversed(library[-count:]))
    return tuple(card for oid in top_oids if (card := state.cards.get(oid)) is not None)


def _card_effective_data(host_or_query: Any, card: Any) -> Mapping[str, Any]:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            return data
    db = getattr(host_or_query, "db", None)
    if db is not None:
        lookup = getattr(db, "get_by_oracle_id", None) or getattr(db, "get", None)
        if callable(lookup):
            oid = getattr(card, "oracle_id", None)
            if oid:
                rec = lookup(oid)
                if rec is not None:
                    if isinstance(rec, Mapping):
                        return rec
                    raw = {
                        "mana_value": getattr(rec, "mana_value", None),
                        "oracle_text": getattr(rec, "oracle_text", None),
                        "keywords": getattr(rec, "keywords", None),
                    }
                    return raw
    return {}


def is_card_foretold_in_exile(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is currently a foretold card in exile."""
    if getattr(card, "zone", None) != "exile":
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("foretold") is True or ann.get("is_foretold") is True:
            return True
        if str(ann.get("exile_reason", "")).lower() == "foretell":
            return True
    if bool(getattr(card, "foretold", False)):
        return True
    return False


def count_owned_foretold_cards_in_exile(
    host_or_query: Any,
    owner_seat: str,
) -> tuple[str, ...]:
    """Return sorted refs of foretold cards owned by ``owner_seat`` in exile."""
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for card in state.cards.values():
        if getattr(card, "owner", None) != owner_seat:
            continue
        if is_card_foretold_in_exile(host_or_query, card):
            refs.append(card.ref)
    return tuple(sorted(refs))


def card_has_foretell(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has the foretell keyword ability."""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("has_foretell") is True:
            return True
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            if any(str(k).strip().lower() == "foretell" for k in ann_kw):
                return True
        ann_text = ann.get("oracle_text")
        if isinstance(ann_text, str) and "foretell" in ann_text.lower():
            return True

    data = _card_effective_data(host_or_query, card)
    keywords = data.get("keywords")
    if isinstance(keywords, (list, tuple, set, frozenset)):
        if any(str(k).strip().lower() == "foretell" for k in keywords):
            return True
    oracle_text = data.get("oracle_text")
    if isinstance(oracle_text, str) and "foretell" in oracle_text.lower():
        return True

    card_kw = getattr(card, "keywords", None)
    if isinstance(card_kw, (list, tuple, set, frozenset)):
        if any(str(k).strip().lower() == "foretell" for k in card_kw):
            return True
    return False


def legal_graveyard_foretell_cards(
    host_or_query: Any,
    owner_seat: str,
) -> tuple[str, ...]:
    """Return sorted refs of cards with foretell in ``owner_seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    player_state = state.players.get(owner_seat)
    if player_state is None:
        return ()
    graveyard = player_state.zones.get("graveyard", ())
    refs: list[str] = []
    for oid in graveyard:
        card = state.cards.get(oid)
        if card is None:
            continue
        if card.zone != "graveyard":
            continue
        if card_has_foretell(host_or_query, card):
            refs.append(card.ref)
    return tuple(sorted(refs))


def niko_restricted_mana_entries(
    state_or_host: Any,
    actor: str,
) -> tuple[dict[str, Any], ...]:
    """Return recorded Niko Defies Destiny chapter II restricted mana entries."""
    state = _resolve_state(state_or_host)
    player_state = state.players.get(actor)
    if player_state is None:
        return ()
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, Mapping):
        return ()
    entries = stats.get(NIKO_RESTRICTED_MANA_STATS_KEY, ())
    if not isinstance(entries, (list, tuple)):
        return ()
    return tuple(dict(entry) for entry in entries if isinstance(entry, Mapping))


def niko_can_spend_restricted_mana_for(action_kind: str) -> bool:
    """Return True if ``action_kind`` is allowed by Niko chapter II's mana restriction."""
    return action_kind in {"foretell", "cast_foretell_spell"}


def _resolve_spell_mana_value(
    host_or_query: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> int:
    for key in ("spell_mana_value", "mana_value"):
        val = raw_effect.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return max(0, int(val))
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("spell_mana_value", "mana_value"):
            val = context.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return max(0, int(val))
        spell_ref = context.get("spell_ref")
        if isinstance(spell_ref, str) and spell_ref:
            card = _card_by_ref(host_or_query, spell_ref)
            if card is not None:
                data = _card_effective_data(host_or_query, card)
                mv = data.get("mana_value")
                if isinstance(mv, (int, float)) and not isinstance(mv, bool):
                    return max(0, int(mv))
                ann = getattr(card, "annotations", None)
                if isinstance(ann, Mapping):
                    mv = ann.get("mana_value")
                    if isinstance(mv, (int, float)) and not isinstance(mv, bool):
                        return max(0, int(mv))
    return 0


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ZaffaiMagecraftIntent:
    """Resolve Zaffai's Magecraft trigger: scry 1, token if MV >= 5, 10 dmg if MV >= 10."""

    actor: str
    source_ref: str
    spell_mana_value: int
    top_refs: tuple[str, ...]
    bottom_refs: tuple[str, ...]
    spell_ref: str = ""
    spell_is_copy: bool = False
    ordinal: int = 1

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("ZaffaiMagecraftIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("ZaffaiMagecraftIntent requires a valid source_ref")
        if type(self.spell_mana_value) is not int or self.spell_mana_value < 0:
            raise SemanticNodeError(
                "ZaffaiMagecraftIntent spell_mana_value must be an int >= 0"
            )
        if not isinstance(self.top_refs, tuple) or not all(
            type(r) is str and r for r in self.top_refs
        ):
            raise SemanticNodeError("ZaffaiMagecraftIntent top_refs must be tuple[str, ...]")
        if not isinstance(self.bottom_refs, tuple) or not all(
            type(r) is str and r for r in self.bottom_refs
        ):
            raise SemanticNodeError(
                "ZaffaiMagecraftIntent bottom_refs must be tuple[str, ...]"
            )
        if type(self.ordinal) is not int or self.ordinal < 1:
            raise SemanticNodeError("ZaffaiMagecraftIntent ordinal must be an int >= 1")


@dataclass(frozen=True, slots=True)
class NikoChapter1Intent:
    """Gain 2 life for each foretold card you own in exile."""

    actor: str
    source_ref: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("NikoChapter1Intent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("NikoChapter1Intent requires a valid source_ref")


@dataclass(frozen=True, slots=True)
class NikoChapter2Intent:
    """Add {W}{U} restricted to foretelling cards or casting spells with foretell."""

    actor: str
    source_ref: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("NikoChapter2Intent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("NikoChapter2Intent requires a valid source_ref")


@dataclass(frozen=True, slots=True)
class NikoChapter3Intent:
    """Return target card with foretell from your graveyard to your hand."""

    actor: str
    source_ref: str
    target_ref: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("NikoChapter3Intent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("NikoChapter3Intent requires a valid source_ref")
        if type(self.target_ref) is not str or not self.target_ref:
            raise SemanticNodeError("NikoChapter3Intent requires a valid target_ref")


P2_B4_24_INTENT_TYPES: tuple[type, ...] = (
    ZaffaiMagecraftIntent,
    NikoChapter1Intent,
    NikoChapter2Intent,
    NikoChapter3Intent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_24_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_24_OPS:
        return None
    if raw_effect.get("p2_b4_24_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_24_version for {op}")

    actor = str(item.controller)
    source_ref = ""
    card_oid = getattr(item, "card_object_id", None)
    if card_oid:
        source_card = host.state.cards.get(card_oid)
        if source_card is not None:
            source_ref = source_card.ref
    if not source_ref:
        source_ref = str(
            getattr(item, "source_ref", None) or getattr(item, "ref", "") or ""
        )

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    if op == ZAFFAI_OP:
        bound["_spell_mana_value"] = _resolve_spell_mana_value(host, item, raw_effect)
        context = getattr(item, "context", None)
        if isinstance(context, Mapping):
            if "spell_ref" in context and context["spell_ref"]:
                bound["_spell_ref"] = str(context["spell_ref"])
            if "spell_is_copy" in context:
                bound["_spell_is_copy"] = bool(context["spell_is_copy"])
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_zaffai_magecraft(
    sink: Any,
    intent: ZaffaiMagecraftIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    player_state = state.players.get(intent.actor)

    # 1. Scry 1
    moved_to_bottom: list[str] = []
    kept_on_top: list[str] = []
    if player_state is not None:
        library = list(player_state.zones.get("library", ()))
        if library and (intent.top_refs or intent.bottom_refs):
            ref_to_oid = {
                card.ref: oid
                for oid in library
                if (card := state.cards.get(oid)) is not None
            }
            bottom_oids = [ref_to_oid[r] for r in intent.bottom_refs if r in ref_to_oid]
            top_oids = [ref_to_oid[r] for r in intent.top_refs if r in ref_to_oid]
            scry_set = set(bottom_oids) | set(top_oids)
            remaining = [oid for oid in library if oid not in scry_set]
            # library[-1] is the top of library; index 0 is the bottom.
            player_state.zones["library"] = (
                list(reversed(bottom_oids)) + remaining + list(reversed(top_oids))
            )
            moved_to_bottom = list(intent.bottom_refs)
            kept_on_top = list(intent.top_refs)

    # 2. If spell's mana value is 5 or greater, create a 4/4 blue and red Elemental token.
    created_token_refs: list[str] = []
    if intent.spell_mana_value >= 5:
        from ..token_creation import create_tokens

        refs = create_tokens(
            sink,
            intent.actor,
            name=ZAFFAI_TOKEN_NAME,
            quantity=1,
            tapped=False,
            characteristics=dict(ZAFFAI_TOKEN_CHARACTERISTICS),
            reason=ZAFFAI_NAME,
        )
        created_token_refs = list(refs)

    # 3. If spell's mana value is 10 or greater, Zaffai deals 10 damage to a random opponent.
    damaged_opponent: str | None = None
    damage_dealt = 0
    if intent.spell_mana_value >= 10:
        opponent = select_zaffai_random_opponent(
            sink,
            actor=intent.actor,
            source_ref=intent.source_ref,
            spell_ref=intent.spell_ref,
            ordinal=intent.ordinal,
        )
        if opponent is not None and opponent in state.players:
            state.players[opponent].life -= 10
            damaged_opponent = opponent
            damage_dealt = 10

    details: dict[str, Any] = {
        "outcome": "resolved",
        "source_ref": intent.source_ref,
        "spell_ref": intent.spell_ref,
        "spell_is_copy": intent.spell_is_copy,
        "spell_mana_value": intent.spell_mana_value,
        "kept_on_top": kept_on_top,
        "moved_to_bottom": moved_to_bottom,
        "created_token_refs": created_token_refs,
        "damaged_opponent": damaged_opponent,
        "damage_dealt": damage_dealt,
    }
    _log_event(
        sink,
        intent.actor,
        ZAFFAI_EVENT,
        f"{ZAFFAI_NAME}: magecraft resolved (mv={intent.spell_mana_value}, "
        f"tokens={len(created_token_refs)}, dmg={damage_dealt}"
        + (f" to {damaged_opponent}" if damaged_opponent else "")
        + ")",
        details,
    )
    return intent.actor, details


def _execute_niko_chapter_1(
    sink: Any,
    intent: NikoChapter1Intent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    foretold_refs = count_owned_foretold_cards_in_exile(sink, intent.actor)
    foretold_count = len(foretold_refs)
    life_gained = foretold_count * 2
    if life_gained > 0:
        state.players[intent.actor].life += life_gained

    details: dict[str, Any] = {
        "outcome": "life_gained" if life_gained > 0 else "no_foretold_cards",
        "source_ref": intent.source_ref,
        "foretold_count": foretold_count,
        "foretold_refs": list(foretold_refs),
        "life_gained": life_gained,
    }
    _log_event(
        sink,
        intent.actor,
        NIKO_CHAPTER_1_EVENT,
        f"{NIKO_DEFIES_DESTINY_NAME} I: {intent.actor} gained {life_gained} life "
        f"({foretold_count} foretold card(s) owned in exile)",
        details,
    )
    return intent.actor, details


def _execute_niko_chapter_2(
    sink: Any,
    intent: NikoChapter2Intent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    player_state = state.players[intent.actor]
    mana_pool = getattr(player_state, "mana_pool", None)
    if isinstance(mana_pool, dict):
        mana_pool["W"] = int(mana_pool.get("W", 0)) + 1
        mana_pool["U"] = int(mana_pool.get("U", 0)) + 1

    restriction_record: dict[str, Any] = {
        "kind": NIKO_RESTRICTED_MANA_STATS_KEY,
        "source_ref": intent.source_ref,
        "actor": intent.actor,
        "mana": {"W": 1, "U": 1},
        "restriction": "foretell_or_cast_foretell_only",
        "allowed_actions": ["foretell", "cast_foretell_spell"],
        "turn_sequence": _current_turn_sequence(state),
    }
    stats = _player_stats(state, intent.actor)
    existing = list(stats.get(NIKO_RESTRICTED_MANA_STATS_KEY, ()))
    existing.append(restriction_record)
    stats[NIKO_RESTRICTED_MANA_STATS_KEY] = existing
    _ensure_annotations_list(state).append(dict(restriction_record))

    details: dict[str, Any] = {
        "outcome": "mana_added",
        "source_ref": intent.source_ref,
        "mana_added": {"W": 1, "U": 1},
        "restriction": "foretell_or_cast_foretell_only",
    }
    _log_event(
        sink,
        intent.actor,
        NIKO_CHAPTER_2_EVENT,
        f"{NIKO_DEFIES_DESTINY_NAME} II: {intent.actor} added {{W}}{{U}} "
        "(spend only to foretell cards or cast spells with foretell)",
        details,
    )
    return intent.actor, details


def _execute_niko_chapter_3(
    sink: Any,
    intent: NikoChapter3Intent,
) -> tuple[str, dict[str, Any]]:
    target = _card_by_ref(sink, intent.target_ref)
    if (
        target is None
        or target.zone != "graveyard"
        or getattr(target, "owner", None) != intent.actor
    ):
        details = {
            "outcome": "fizzled",
            "reason": "target_missing",
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
        }
        _log_event(
            sink,
            intent.actor,
            NIKO_CHAPTER_3_EVENT,
            f"{NIKO_DEFIES_DESTINY_NAME} III: fizzled (target missing from graveyard)",
            details,
        )
        return intent.actor, details

    if not card_has_foretell(sink, target):
        details = {
            "outcome": "fizzled",
            "reason": "target_lacks_foretell",
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
        }
        _log_event(
            sink,
            intent.actor,
            NIKO_CHAPTER_3_EVENT,
            f"{NIKO_DEFIES_DESTINY_NAME} III: fizzled (target does not have foretell)",
            details,
        )
        return intent.actor, details

    card_name = target.printed_name
    from ..zone_transitions import ZoneTransitionOwner

    moved = ZoneTransitionOwner(sink).move_card(
        target.object_id,
        "hand",
        controller=intent.actor,
        reason=NIKO_DEFIES_DESTINY_NAME,
    )
    moved_ref = getattr(moved, "ref", intent.target_ref)
    details = {
        "outcome": "returned_to_hand",
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "returned_card_ref": moved_ref,
        "card_name": card_name,
    }
    _log_event(
        sink,
        intent.actor,
        NIKO_CHAPTER_3_EVENT,
        f"{NIKO_DEFIES_DESTINY_NAME} III: returned {card_name} from graveyard to hand",
        details,
    )
    return intent.actor, details


def execute_p2_b4_24_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ZaffaiMagecraftIntent):
        return _execute_zaffai_magecraft(sink, intent)
    if isinstance(intent, NikoChapter1Intent):
        return _execute_niko_chapter_1(sink, intent)
    if isinstance(intent, NikoChapter2Intent):
        return _execute_niko_chapter_2(sink, intent)
    if isinstance(intent, NikoChapter3Intent):
        return _execute_niko_chapter_3(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_24 intent: {type(intent).__name__}")
