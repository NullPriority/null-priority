"""Stage B semantic runtime for P2 Bundle ``p2-b3-17`` (``p2-sb-77``).

Cards wired end-to-end:
1. Subjugate the Hobbits (``eb56141a-eb43-40e9-8ff1-e0ef5424f6a4``)
   - ``{5}{U}{U}`` Sorcery
   - ``Gain control of each noncommander creature with mana value 3 or less.``
   - Reuses ``gain_control_of_refs`` with ``ContinuousEffectDuration.ZONE_OBJECT``
     (indefinite Layer 2 control change, CR 613.1b). Skips commanders (CR 903.3)
     and creatures with mana value > 3.

2. Summons of Saruman (``aede5485-7b8c-4e29-a3a4-9a3513dc733f``)
   - ``{X}{U}{R}`` Sorcery
   - ``Amass Orcs X. Mill X cards. You may cast an instant or sorcery spell with
      mana value X or less from among them without paying its mana cost.``
   - ``Flashback—{3}{U}{R}, Exile X cards from your graveyard.``
   - Reuses ``create_tokens`` (0/0 black Orc Army token), Layer 4 ``add_subtype``
     for existing Armies (CR 701.47b), ``mill_cards`` / ``current_public_milled_cards``,
     and ``SummonsOfSarumanCastChoiceHandler`` for the optional free cast.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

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
    from ..model import StackItem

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
