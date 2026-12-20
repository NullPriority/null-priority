"""Stage B semantic runtime for P2 Bundle ``p2-b3-31`` (``p2-sb-91``).

Cards wired:
1. Sanwell, Avenger Ace (``4884ad6c-2290-44fc-ab9e-6e6b75b2d69a``)
   - ``{1}{W}`` Legendary Creature — Human Pilot (3/1)
   - Static: ``As long as an artifact creature you control is attacking,
     prevent all damage that would be dealt to Sanwell.``
   - Triggered (``permanent.tap``): ``Whenever Sanwell becomes tapped, exile
     the top six cards of your library. You may cast a Vehicle or artifact
     creature spell from among them. Then put the rest on the bottom of your
     library in a random order.``

2. Terisiare's Devastation (``03c1e376-1410-4321-90fe-a6997e8db85a``)
   - ``{X}{2}{B}{B}`` Sorcery
   - ``You lose X life and create X tapped Powerstone tokens. Then all
     creatures get -1/-1 until end of turn for each artifact you control.``
     (The newly created Powerstone tokens count toward the artifact total.
     CR 611.2c: only creatures on the battlefield as the spell resolves are
     affected by the -N/-N modifier until end of turn.)
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..compiler.token_templates import PREDEFINED_TOKENS
from ..model import CardInstance, StackItem

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SANWELL_ORACLE_ID = "4884ad6c-2290-44fc-ab9e-6e6b75b2d69a"
SANWELL_NAME = "Sanwell, Avenger Ace"
SANWELL_PREVENT_TEMPLATE_ID = "p2-b3-31-sanwell-prevent-damage-v1"
SANWELL_TAP_EXILE_TEMPLATE_ID = "p2-b3-31-sanwell-tap-exile-v1"
SANWELL_PREVENT_CAPABILITY = "replacement.damage.sanwell_prevent_while_artifact_creature_attacking"
SANWELL_TAP_EXILE_CAPABILITY = "trigger.sanwell.becomes_tapped_exile_six_cast_vehicle_or_artifact_creature"
SANWELL_PREVENT_OP = "p2_b3_31_sanwell_prevent_damage"
SANWELL_TAP_EXILE_OP = "p2_b3_31_sanwell_tap_exile"
SANWELL_TAP_EXILE_HANDLER_ID = "choice.p2_b3_31.sanwell-tap-exile.v1"
SANWELL_EXILE_COUNT = 6

TERISIARES_DEVASTATION_ORACLE_ID = "03c1e376-1410-4321-90fe-a6997e8db85a"
TERISIARES_DEVASTATION_NAME = "Terisiare's Devastation"
TERISIARES_DEVASTATION_TEMPLATE_ID = "p2-b3-31-terisiares-devastation-v1"
TERISIARES_DEVASTATION_CAPABILITY = "spell.terisiares_devastation.lose_life_powerstones_minus_pt"
TERISIARES_DEVASTATION_OP = "p2_b3_31_terisiares_devastation"

POWERSTONE_TOKEN_DEF: dict[str, Any] = dict(PREDEFINED_TOKENS["powerstone token"].definition())

P2_B3_31_OPS: frozenset[str] = frozenset({
    SANWELL_PREVENT_OP,
    SANWELL_TAP_EXILE_OP,
    TERISIARES_DEVASTATION_OP,
})

# ---------------------------------------------------------------------------
# Characteristic helpers
# ---------------------------------------------------------------------------


def _card_type_parts(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    """Return casefolded ``(types, subtypes, supertypes)`` for ``card``."""
    eff_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            eff = eff_fn(card)
            if isinstance(eff, Mapping):
                raw_tl = str(eff.get("type_line") or "")
                types, subtypes, supertypes = type_parts(raw_tl)
                t_set = {str(t).casefold() for t in types if t}
                s_set = {str(s).casefold() for s in subtypes if s}
                sup_set = {str(p).casefold() for p in supertypes if p}
                if eff.get("types"):
                    t_set |= {str(t).casefold() for t in eff["types"] if t}
                if eff.get("subtypes"):
                    s_set |= {str(s).casefold() for s in eff["subtypes"] if s}
                if eff.get("supertypes"):
                    sup_set |= {str(p).casefold() for p in eff["supertypes"] if p}
                if t_set or s_set:
                    return t_set, s_set, sup_set
        except Exception:
            pass

    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        t_set = {str(t).casefold() for t in (anns.get("types") or ()) if t}
        s_set = {str(s).casefold() for s in (anns.get("subtypes") or ()) if s}
        sup_set = {str(p).casefold() for p in (anns.get("supertypes") or ()) if p}
        tl = str(anns.get("type_line") or "")
        if tl:
            types, subtypes, supertypes = type_parts(tl)
            t_set |= {str(t).casefold() for t in types if t}
            s_set |= {str(s).casefold() for s in subtypes if s}
            sup_set |= {str(p).casefold() for p in supertypes if p}
        if t_set or s_set:
            return t_set, s_set, sup_set

    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        t_set = {str(t).casefold() for t in (chars.get("types") or ()) if t}
        s_set = {str(s).casefold() for s in (chars.get("subtypes") or ()) if s}
        sup_set = {str(p).casefold() for p in (chars.get("supertypes") or ()) if p}
        tl = str(chars.get("type_line") or "")
        if tl:
            types, subtypes, supertypes = type_parts(tl)
            t_set |= {str(t).casefold() for t in types if t}
            s_set |= {str(s).casefold() for s in subtypes if s}
            sup_set |= {str(p).casefold() for p in supertypes if p}
        if t_set or s_set:
            return t_set, s_set, sup_set

    card_db = getattr(host, "card_db", None)
    if card_db is not None and not getattr(card, "is_token", False):
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name and hasattr(card_db, "lookup"):
            try:
                rec = card_db.lookup(str(name))
                if rec is not None:
                    tl = str(getattr(rec, "type_line", "") or "")
                    if tl:
                        types, subtypes, supertypes = type_parts(tl)
                        return (
                            {str(t).casefold() for t in types if t},
                            {str(s).casefold() for s in subtypes if s},
                            {str(p).casefold() for p in supertypes if p},
                        )
            except Exception:
                pass
    return set(), set(), set()


def _is_artifact(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return "artifact" in types


def _is_creature(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return "creature" in types


def _is_artifact_creature(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return "artifact" in types and "creature" in types


def is_vehicle_or_artifact_creature(host: Any, card: Any) -> bool:
    """Return True if ``card`` is a Vehicle or an artifact creature."""
    types, subtypes, _ = _card_type_parts(host, card)
    return "vehicle" in subtypes or ("artifact" in types and "creature" in types)


def is_vehicle_or_artifact_creature_row(row: Any) -> bool:
    """Return True if a choice query row represents a Vehicle or artifact creature."""
    tl = str(getattr(row, "type_line", "") or "")
    types, subtypes, _ = type_parts(tl) if tl else ((), (), ())
    t_set = {str(t).casefold() for t in types if t}
    s_set = {str(s).casefold() for s in subtypes if s}
    raw_types = getattr(row, "types", None)
    if raw_types:
        t_set |= {str(t).casefold() for t in raw_types if t}
    raw_subtypes = getattr(row, "subtypes", None)
    if raw_subtypes:
        s_set |= {str(s).casefold() for s in raw_subtypes if s}
    return "vehicle" in s_set or ("artifact" in t_set and "creature" in t_set)


def _find_card(host: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    card = host.state.cards.get(ref)
    if card is not None:
        return card
    for candidate in host.state.cards.values():
        if candidate.ref == ref:
            return candidate
    return None


def _attacking_refs(state: Any) -> set[str]:
    """Collect refs/object_ids of all currently attacking creatures from ``state``."""
    attackers: set[str] = set()
    combat = getattr(state, "combat", None)
    if combat is not None:
        raw = getattr(combat, "attackers", None)
        if isinstance(raw, Mapping):
            for k in raw.keys():
                attackers.add(str(k))
        elif raw is not None:
            for item in raw:
                if isinstance(item, Mapping):
                    ref = item.get("attacker") or item.get("ref") or item.get("object_id")
                    if ref:
                        attackers.add(str(ref))
                elif hasattr(item, "ref"):
                    attackers.add(str(item.ref))
                    if hasattr(item, "object_id"):
                        attackers.add(str(item.object_id))
                else:
                    attackers.add(str(item))
    return attackers


def _is_card_attacking(state: Any, card: Any, attacking: set[str] | None = None) -> bool:
    if getattr(card, "attacking", False):
        return True
    refs = attacking if attacking is not None else _attacking_refs(state)
    return str(card.ref) in refs or str(card.object_id) in refs


# ---------------------------------------------------------------------------
# Sanwell, Avenger Ace helpers
# ---------------------------------------------------------------------------


def sanwell_controls_attacking_artifact_creature(host: Any, controller: str) -> bool:
    """Return True if ``controller`` controls any attacking artifact creature."""
    attacking = _attacking_refs(host.state)
    for card in host.state.cards.values():
        if card.zone != "battlefield" or getattr(card, "phased_out", False):
            continue
        if card.controller != controller:
            continue
        if _is_card_attacking(host.state, card, attacking) and _is_artifact_creature(host, card):
            return True
    return False


def sanwell_should_prevent_damage(host: Any, card: Any) -> bool:
    """Return True when Sanwell's static damage prevention ability is active."""
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    return sanwell_controls_attacking_artifact_creature(host, card.controller)


def resolve_sanwell_damage_prevention(
    sink: Any,
    card: Any,
    damage_amount: int,
    *,
    preventable: bool = True,
) -> dict[str, Any]:
    """Apply Sanwell's static damage prevention replacement effect."""
    if damage_amount <= 0:
        return {
            "damage_prevented": 0,
            "damage_remaining": 0,
            "active": False,
        }
    active = sanwell_should_prevent_damage(sink, card)
    if not active:
        return {
            "damage_prevented": 0,
            "damage_remaining": damage_amount,
            "active": False,
        }

    prevented = damage_amount if preventable else 0
    remaining = 0 if preventable else damage_amount

    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            card.controller,
            "damage.prevented",
            (
                f"{SANWELL_NAME} prevented {prevented} damage while an artifact creature attacks."
                if preventable
                else f"{SANWELL_NAME} could not prevent {damage_amount} unpreventable damage."
            ),
            {
                "object": card.ref,
                "damage_amount": damage_amount,
                "damage_prevented": prevented,
                "damage_remaining": remaining,
                "active": True,
                "preventable": preventable,
                "reason": SANWELL_NAME,
            },
            importance=1,
            changed_objects=[card.object_id],
        )

    return {
        "damage_prevented": prevented,
        "damage_remaining": remaining,
        "active": True,
    }


def _sanwell_deterministic_rng(state: Any, actor: str, stack_ref: str) -> random.Random:
    config = getattr(state, "config", None)
    seed = getattr(config, "seed", 0)
    turn_seq = getattr(state, "turn_sequence", 0)
    rev = getattr(state, "revision", 0)
    return random.Random(f"sanwell:{seed}:{turn_seq}:{rev}:{actor}:{stack_ref}")


# ---------------------------------------------------------------------------
# Terisiare's Devastation helpers
# ---------------------------------------------------------------------------


def count_controlled_artifacts(host: Any, controller: str) -> int:
    """Count non-phased-out Artifact permanents controlled by ``controller``."""
    count = 0
    for card in host.state.cards.values():
        if card.zone != "battlefield" or getattr(card, "phased_out", False):
            continue
        if card.controller != controller:
            continue
        if _is_artifact(host, card):
            count += 1
    return count


def _create_tapped_powerstone_tokens(
    sink: Any,
    actor: str,
    count: int,
    *,
    stack_ref: str,
    reason: str = TERISIARES_DEVASTATION_NAME,
) -> list[str]:
    """Create ``count`` tapped Powerstone tokens under ``actor``'s control."""
    if count <= 0:
        return []
    created_refs: list[str] = []
    player = sink.state.players[actor]
    battlefield = player.zones["battlefield"]
    for idx in range(count):
        sink.state.object_sequence = int(getattr(sink.state, "object_sequence", 0)) + 1
        obj_seq = sink.state.object_sequence
        object_id = f"token-powerstone-{obj_seq}"
        ref = f"{actor}:powerstone:{obj_seq}"
        token = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=None,
            printed_name=str(POWERSTONE_TOKEN_DEF["name"]),
            owner=actor,
            controller=actor,
            zone="battlefield",
            is_token=True,
            tapped=True,
            annotations={
                "name": str(POWERSTONE_TOKEN_DEF["name"]),
                "type_line": str(POWERSTONE_TOKEN_DEF["type_line"]),
                "types": ["Artifact"],
                "subtypes": ["Powerstone"],
                "supertypes": [],
                "colors": [],
                "oracle_text": str(POWERSTONE_TOKEN_DEF["display_text"]),
                "activated_ability_profile": str(POWERSTONE_TOKEN_DEF["activated_ability_profile"]),
            },
        )
        sink.state.cards[object_id] = token
        battlefield.append(object_id)
        created_refs.append(ref)

    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            "token.created",
            f"{actor} created {len(created_refs)} tapped Powerstone token(s) ({reason}).",
            {
                "count": len(created_refs),
                "token_name": "Powerstone",
                "tapped": True,
                "refs": created_refs,
                "stack_ref": stack_ref,
                "reason": reason,
            },
            importance=1,
            changed_objects=[
                cid for cid, c in sink.state.cards.items() if c.ref in set(created_refs)
            ],
        )
    return created_refs


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SanwellPreventDamageIntent:
    actor: str
    stack_ref: str
    object_ref: str
    damage_amount: int
    preventable: bool = True
    reason: str = SANWELL_NAME


@dataclass(frozen=True, slots=True)
class SanwellTapExileIntent:
    actor: str
    stack_ref: str
    chosen_ref: str | None = None
    exile_count: int = SANWELL_EXILE_COUNT
    reason: str = SANWELL_NAME


@dataclass(frozen=True, slots=True)
class TerisiaresDevastationIntent:
    actor: str
    stack_ref: str
    x_value: int = 0
    reason: str = TERISIARES_DEVASTATION_NAME


P2_B3_31_INTENT_TYPES = (
    SanwellPreventDamageIntent,
    SanwellTapExileIntent,
    TerisiaresDevastationIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_p2_b3_31_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind ``p2_b3_31_*`` raw effects from a resolving StackItem to intents."""
    del host
    op = raw_effect.get("op")
    if op == SANWELL_PREVENT_OP:
        obj_ref = str(
            raw_effect.get("object_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "card_object_id", None)
            or getattr(item, "source_ref", None)
            or item.ref
        )
        amount = int(raw_effect.get("damage_amount", 0))
        preventable = bool(raw_effect.get("preventable", True))
        return SanwellPreventDamageIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            object_ref=obj_ref,
            damage_amount=amount,
            preventable=preventable,
            reason=SANWELL_NAME,
        )
    if op == SANWELL_TAP_EXILE_OP:
        chosen_raw = raw_effect.get("chosen_ref")
        chosen_ref = str(chosen_raw) if chosen_raw else None
        return SanwellTapExileIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            chosen_ref=chosen_ref,
            exile_count=int(raw_effect.get("exile_count", SANWELL_EXILE_COUNT)),
            reason=SANWELL_NAME,
        )
    if op == TERISIARES_DEVASTATION_OP:
        raw_x = raw_effect.get("x_value")
        if raw_x is None:
            raw_x = getattr(item, "x_value", 0)
        x_val = max(0, int(raw_x or 0))
        return TerisiaresDevastationIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            x_value=x_val,
            reason=TERISIARES_DEVASTATION_NAME,
        )
    return None


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def execute_sanwell_prevent_damage_intent(
    sink: Any,
    intent: SanwellPreventDamageIntent,
) -> dict[str, Any]:
    card = _find_card(sink, intent.object_ref)
    if card is None:
        return {
            "damage_prevented": 0,
            "damage_remaining": max(0, intent.damage_amount),
            "active": False,
            "skipped": "card_not_found",
        }
    return resolve_sanwell_damage_prevention(
        sink,
        card,
        intent.damage_amount,
        preventable=intent.preventable,
    )


def execute_sanwell_tap_exile_intent(
    sink: Any,
    intent: SanwellTapExileIntent,
) -> dict[str, Any]:
    """Resolve Sanwell's ``becomes tapped`` trigger.

    1. Exile the top ``intent.exile_count`` cards (up to 6) of ``actor``'s library.
    2. If ``intent.chosen_ref`` is an eligible Vehicle or artifact creature among
       those exiled cards, cast it onto the stack.
    3. Put the remaining exiled cards on the bottom of ``actor``'s library in a
       deterministic random order.
    """
    player = sink.state.players.get(intent.actor)
    if player is None:
        return {"exiled_refs": [], "cast_ref": None, "bottom_refs": [], "skipped": "player_not_found"}

    library = player.zones["library"]
    exile_n = min(max(0, intent.exile_count), len(library))
    if exile_n == 0:
        return {"exiled_refs": [], "cast_ref": None, "bottom_refs": []}

    top_object_ids = list(library[-exile_n:])
    exiled_cards: list[Any] = []
    for oid in reversed(top_object_ids):
        card = sink.state.cards.get(oid)
        if card is None:
            continue
        sink.move_card(card.object_id, "exile", exiling_controller=intent.actor)
        exiled_cards.append(card)

    exiled_refs = [c.ref for c in exiled_cards]
    cast_ref: str | None = None
    remaining_cards = list(exiled_cards)

    if intent.chosen_ref:
        chosen_card = next((c for c in exiled_cards if c.ref == intent.chosen_ref), None)
        if chosen_card is not None and is_vehicle_or_artifact_creature(sink, chosen_card):
            sink.move_card(chosen_card.object_id, "stack")
            sink.state.stack_sequence = int(getattr(sink.state, "stack_sequence", 0)) + 1
            stack_id = f"stack-{sink.state.stack_sequence}"
            stack_item = StackItem(
                ref=f"stack:{sink.state.stack_sequence}",
                stack_id=stack_id,
                label=str(getattr(chosen_card, "printed_name", None) or chosen_card.ref),
                kind="spell",
                controller=intent.actor,
                card_object_id=chosen_card.object_id,
            )
            sink.state.stack.append(stack_item)
            cast_ref = chosen_card.ref
            remaining_cards = [c for c in exiled_cards if c.object_id != chosen_card.object_id]

    rng = _sanwell_deterministic_rng(sink.state, intent.actor, intent.stack_ref)
    rng.shuffle(remaining_cards)

    # Put remaining cards on the bottom of library (index 0 is bottom).
    bottom_refs: list[str] = []
    for card in remaining_cards:
        sink.move_card(card.object_id, "library")
        # Ensure moved card lands at the bottom (index 0)
        lib = player.zones["library"]
        if card.object_id in lib:
            lib.remove(card.object_id)
            lib.insert(0, card.object_id)
        bottom_refs.append(card.ref)

    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            intent.actor,
            "trigger.sanwell_tap_exile",
            (
                f"{SANWELL_NAME} exiled {len(exiled_refs)} card(s), "
                f"cast {cast_ref or 'none'}, and put {len(bottom_refs)} on the bottom in a random order."
            ),
            {
                "exiled_refs": exiled_refs,
                "cast_ref": cast_ref,
                "bottom_refs": bottom_refs,
                "reason": intent.reason,
            },
            importance=1,
            changed_objects=[c.object_id for c in exiled_cards],
        )

    return {
        "exiled_refs": exiled_refs,
        "cast_ref": cast_ref,
        "bottom_refs": bottom_refs,
    }


def execute_terisiares_devastation_intent(
    sink: Any,
    intent: TerisiaresDevastationIntent,
) -> dict[str, Any]:
    """Resolve Terisiare's Devastation.

    1. Controller loses X life.
    2. Controller creates X tapped Powerstone tokens.
    3. Count artifacts controlled by controller (including newly created Powerstones).
    4. All creatures currently on the battlefield get -N/-N until end of turn (CR 611.2c).
    """
    player = sink.state.players.get(intent.actor)
    if player is None:
        return {
            "x_value": intent.x_value,
            "life_lost": 0,
            "powerstones_created": [],
            "artifact_count": 0,
            "affected_creatures": [],
            "skipped": "player_not_found",
        }

    x_val = max(0, int(intent.x_value))

    # 1. Lose X life
    life_lost = 0
    if x_val > 0:
        player.life -= x_val
        life_lost = x_val
        log_fn = getattr(sink, "_log", None)
        if callable(log_fn):
            log_fn(
                intent.actor,
                "life.lose",
                f"{intent.actor} loses {x_val} life ({intent.reason}).",
                {"player": intent.actor, "amount": x_val, "life": player.life, "reason": intent.reason},
                importance=1,
                changed_players=[intent.actor],
            )

    # 2. Create X tapped Powerstone tokens
    created_refs = _create_tapped_powerstone_tokens(
        sink,
        intent.actor,
        x_val,
        stack_ref=intent.stack_ref,
        reason=intent.reason,
    )

    # 3. Count all artifacts controlled by actor AFTER Powerstones enter
    artifact_count = count_controlled_artifacts(sink, intent.actor)

    # 4. CR 611.2c: lock in creatures currently on the battlefield for -N/-N until EOT
    affected_refs: list[str] = []
    if artifact_count > 0:
        delta = -artifact_count
        turn_seq = int(getattr(sink.state, "turn_sequence", 0))
        for card in list(sink.state.cards.values()):
            if card.zone != "battlefield" or getattr(card, "phased_out", False):
                continue
            if not _is_creature(sink, card):
                continue
            affected_refs.append(card.ref)
            sink.state.annotations.append({
                "kind": "pt_modifier",
                "layer": "7c",
                "object_id": card.object_id,
                "object_ref": card.ref,
                "power_delta": delta,
                "toughness_delta": delta,
                "duration": "end_of_turn",
                "turn_sequence": turn_seq,
                "source": intent.reason,
                "controller": intent.actor,
            })

    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            intent.actor,
            "spell.terisiares_devastation",
            (
                f"{TERISIARES_DEVASTATION_NAME} (X={x_val}): lost {life_lost} life, "
                f"created {len(created_refs)} tapped Powerstone token(s), "
                f"gave {len(affected_refs)} creature(s) -{artifact_count}/-{artifact_count} until end of turn."
            ),
            {
                "x_value": x_val,
                "life_lost": life_lost,
                "powerstones_created": created_refs,
                "artifact_count": artifact_count,
                "affected_creatures": affected_refs,
                "reason": intent.reason,
            },
            importance=1,
            changed_players=[intent.actor] if life_lost > 0 else [],
        )

    return {
        "x_value": x_val,
        "life_lost": life_lost,
        "powerstones_created": created_refs,
        "artifact_count": artifact_count,
        "affected_creatures": affected_refs,
    }


def execute_p2_b3_31_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, SanwellPreventDamageIntent):
        return execute_sanwell_prevent_damage_intent(sink, intent)
    if isinstance(intent, SanwellTapExileIntent):
        return execute_sanwell_tap_exile_intent(sink, intent)
    if isinstance(intent, TerisiaresDevastationIntent):
        return execute_terisiares_devastation_intent(sink, intent)
    raise TypeError(f"Unsupported p2-b3-31 intent: {type(intent).__name__}")


P2_B3_31_HANDLERS: tuple[Any, ...] = ()
