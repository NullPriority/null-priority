"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-80`` (``p2-b3-20``).

Cards covered:
1. Brimaz, Blight of Oreskos (``a6e7cbfc-6d5a-4a67-9dad-d512d3c97bda``, MOC)
   - Node 0: ``Whenever you cast a Phyrexian creature or artifact creature
     spell, incubate X, where X is that spell's mana value.``
   - Node 1: ``At the beginning of each end step, if a Phyrexian died under
     your control this turn, proliferate.``
2. Dromoka's Command (``3bd8ea71-cbcc-4659-b9a8-88cf27ee12d8``, 2X2)
   - ``Choose two —``
     - Mode 1 (``prevent_spell_damage``): Prevent all damage target instant or
       sorcery spell would deal this turn.
     - Mode 2 (``sacrifice_enchantment``): Target player sacrifices an
       enchantment of their choice.
     - Mode 3 (``plus_one_counter``): Put a +1/+1 counter on target creature.
     - Mode 4 (``fight``): Target creature you control fights target creature
       you don't control.
   - Modes execute in printed order (CR 608.2c / 700.2). So choosing
     ``plus_one_counter`` + ``fight`` places the +1/+1 counter before the
     fight damage is dealt.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..damage_modifier_state import (
    ChosenDamageSource,
    DamageModifierDuration,
    DamagePreventionShield,
    DamageSubject,
    PreventionDamageKind,
    PreventionMode,
    PreventionRecipientKind,
)
from ..incubate_model import IncubateIntent
from .context import SemanticNodeError
from .zone_move_intent import ZoneMoveIntent

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BRIMAZ_ORACLE_ID = "a6e7cbfc-6d5a-4a67-9dad-d512d3c97bda"
BRIMAZ_NAME = "Brimaz, Blight of Oreskos"
BRIMAZ_INCUBATE_CAPABILITY = "triggered.brimaz.cast_phyrexian_or_artifact_creature_incubate_mv"
BRIMAZ_PROLIFERATE_CAPABILITY = "triggered.brimaz.end_step_phyrexian_died_proliferate"
BRIMAZ_INCUBATE_OP = "p2_b3_20_brimaz_incubate"
BRIMAZ_PROLIFERATE_OP = "p2_b3_20_brimaz_end_step_proliferate"
BRIMAZ_INCUBATE_HANDLER_ID = "choice.p2_b3_20.brimaz_incubate.v1"
BRIMAZ_PROLIFERATE_HANDLER_ID = "choice.p2_b3_20.brimaz_end_step_proliferate.v1"

DROMOKAS_COMMAND_ORACLE_ID = "3bd8ea71-cbcc-4659-b9a8-88cf27ee12d8"
DROMOKAS_COMMAND_NAME = "Dromoka's Command"
DROMOKAS_COMMAND_CAPABILITY = "spell.modal.dromokas_command_choose_two"
DROMOKAS_COMMAND_MODAL_OP = "p2_b3_20_dromokas_command_modal"
DROMOKAS_COMMAND_MODE_PREVENT_OP = "p2_b3_20_dromokas_command_mode_prevent"
DROMOKAS_COMMAND_MODE_SACRIFICE_OP = "p2_b3_20_dromokas_command_mode_sacrifice"
DROMOKAS_COMMAND_MODE_COUNTER_OP = "p2_b3_20_dromokas_command_mode_counter"
DROMOKAS_COMMAND_MODE_FIGHT_OP = "p2_b3_20_dromokas_command_mode_fight"
DROMOKAS_COMMAND_HANDLER_ID = "choice.p2_b3_20.dromokas_command.v1"

DROMOKAS_MODE_PREVENT = "prevent_spell_damage"
DROMOKAS_MODE_SACRIFICE = "sacrifice_enchantment"
DROMOKAS_MODE_COUNTER = "plus_one_counter"
DROMOKAS_MODE_FIGHT = "fight"
DROMOKAS_MODE_ORDER: tuple[str, ...] = (
    DROMOKAS_MODE_PREVENT,
    DROMOKAS_MODE_SACRIFICE,
    DROMOKAS_MODE_COUNTER,
    DROMOKAS_MODE_FIGHT,
)

P2_B3_20_ORACLE_IDS: dict[str, str] = {
    BRIMAZ_NAME: BRIMAZ_ORACLE_ID,
    DROMOKAS_COMMAND_NAME: DROMOKAS_COMMAND_ORACLE_ID,
}

P2_B3_20_OPS: frozenset[str] = frozenset(
    {
        BRIMAZ_INCUBATE_OP,
        BRIMAZ_PROLIFERATE_OP,
        DROMOKAS_COMMAND_MODAL_OP,
        DROMOKAS_COMMAND_MODE_PREVENT_OP,
        DROMOKAS_COMMAND_MODE_SACRIFICE_OP,
        DROMOKAS_COMMAND_MODE_COUNTER_OP,
        DROMOKAS_COMMAND_MODE_FIGHT_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _non_empty_str(value: Any, *, field: str) -> str:
    if type(value) is not str or not value.strip():
        raise SemanticNodeError(f"p2-b3-20 requires non-empty {field}")
    return value


def _lookup_card_record(card_db: Any, card_or_row: Any) -> Any | None:
    if card_or_row is None or card_db is None:
        return None
    name = getattr(card_or_row, "printed_name", None) or getattr(card_or_row, "name", None)
    for method_name, arg in (
        ("by_oracle_id", getattr(card_or_row, "oracle_id", None)),
        ("lookup", str(name) if name else ""),
    ):
        if not arg:
            continue
        fn = getattr(card_db, method_name, None)
        if not callable(fn):
            continue
        try:
            rec = fn(arg)
            if rec is not None:
                return rec
        except Exception:
            continue
    return None


def _types_and_subtypes(obj: Any, card_db: Any = None) -> tuple[set[str], set[str]]:
    types = {str(t).casefold() for t in (getattr(obj, "types", None) or ())}
    subtypes = {str(s).casefold() for s in (getattr(obj, "subtypes", None) or ())}
    type_line = str(getattr(obj, "type_line", "") or "")
    if type_line:
        parsed_types, parsed_subtypes, _ = type_parts(type_line)
        types |= {t.casefold() for t in parsed_types}
        subtypes |= {s.casefold() for s in parsed_subtypes}
    if not types and card_db is not None:
        rec = _lookup_card_record(card_db, obj)
        if rec is not None:
            rec_tl = str(getattr(rec, "type_line", "") or "")
            if rec_tl:
                parsed_types, parsed_subtypes, _ = type_parts(rec_tl)
                types |= {t.casefold() for t in parsed_types}
                subtypes |= {s.casefold() for s in parsed_subtypes}
    return types, subtypes


def is_phyrexian_or_artifact_creature_spell(obj: Any, card_db: Any = None) -> bool:
    """Return True iff ``obj`` is a Phyrexian creature or artifact creature spell."""
    if obj is None:
        return False
    types, subtypes = _types_and_subtypes(obj, card_db=card_db)
    if "creature" not in types:
        return False
    return "phyrexian" in subtypes or "artifact" in types


def is_phyrexian_permanent(obj: Any, card_db: Any = None) -> bool:
    """Return True iff ``obj`` has the Phyrexian subtype."""
    if obj is None:
        return False
    _, subtypes = _types_and_subtypes(obj, card_db=card_db)
    return "phyrexian" in subtypes


def is_enchantment_permanent(obj: Any, card_db: Any = None) -> bool:
    """Return True iff ``obj`` has the Enchantment card type."""
    if obj is None:
        return False
    types, _ = _types_and_subtypes(obj, card_db=card_db)
    return "enchantment" in types


def is_creature_permanent(obj: Any, card_db: Any = None) -> bool:
    """Return True iff ``obj`` has the Creature card type."""
    if obj is None:
        return False
    types, _ = _types_and_subtypes(obj, card_db=card_db)
    return "creature" in types


def is_instant_or_sorcery_spell(obj: Any, card_db: Any = None) -> bool:
    """Return True iff ``obj`` is an instant or sorcery spell."""
    if obj is None:
        return False
    types, _ = _types_and_subtypes(obj, card_db=card_db)
    return "instant" in types or "sorcery" in types


def spell_mana_value(obj: Any, card_db: Any = None) -> int:
    """Return non-negative integer mana value for ``obj``."""
    raw = getattr(obj, "mana_value", None)
    if raw is None and card_db is not None:
        rec = _lookup_card_record(card_db, obj)
        if rec is not None:
            raw = getattr(rec, "mana_value", None)
    if raw is None:
        return 0
    try:
        return max(0, int(round(float(raw))))
    except (TypeError, ValueError):
        return 0


def phyrexian_died_under_control_this_turn(
    state: Any,
    controller: str,
    card_db: Any = None,
) -> bool:
    """Return True iff a Phyrexian died under ``controller``'s control this turn.

    Inspects real ``Event`` objects on ``state.events`` (never ``.log``).
    """
    current_turn = getattr(state, "turn_sequence", getattr(state, "turn_number", None))
    events = getattr(state, "events", None) or ()
    cards = getattr(state, "cards", None) or {}
    for event in reversed(events):
        code = str(getattr(event, "code", None) or getattr(event, "kind", "") or "")
        ev_turn = getattr(event, "turn_sequence", getattr(event, "turn_number", None))
        if current_turn is not None and ev_turn is not None and ev_turn != current_turn:
            continue
        payload = getattr(event, "details", None)
        if not isinstance(payload, Mapping):
            payload = getattr(event, "payload", None) or {}
        if not isinstance(payload, Mapping):
            payload = {}
        is_death = code in ("zone.change", "permanent.died", "card.died", "zone_transition")
        if not is_death:
            continue
        if code in ("zone.change", "zone_transition"):
            from_zone = str(payload.get("from_zone") or payload.get("origin") or "")
            to_zone = str(payload.get("to_zone") or payload.get("destination") or "")
            if from_zone != "battlefield" or to_zone != "graveyard":
                continue
        ev_controller = (
            payload.get("controller")
            or payload.get("last_controller")
            or payload.get("from_controller")
        )
        object_id = payload.get("object_id") or payload.get("card_id")
        card = cards.get(object_id) if object_id else None
        if ev_controller is None and card is not None:
            ev_controller = getattr(card, "controller", None)
        if ev_controller != controller:
            continue
        if payload.get("subtypes") is not None:
            subtypes = {str(s).casefold() for s in (payload.get("subtypes") or ())}
            if "phyrexian" in subtypes:
                return True
        if card is not None and is_phyrexian_permanent(card, card_db=card_db):
            return True
    return False


def _card_by_ref(sink: Any, ref: str) -> Any | None:
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


def _stack_item_by_id(sink: Any, stack_id: str) -> Any | None:
    for item in getattr(sink.state, "stack", None) or ():
        if str(getattr(item, "stack_id", "")) == stack_id or str(getattr(item, "ref", "")) == stack_id:
            return item
    return None


def _creature_effective_power(sink: Any, card: Any) -> int:
    """Compute a creature's current power including +1/+1 and -1/-1 counters."""
    if card is None:
        return 0
    raw = getattr(card, "power", None)
    ann = getattr(card, "annotations", None)
    if raw is None and isinstance(ann, Mapping):
        raw = ann.get("power")
    if raw is None and getattr(sink, "card_db", None) is not None:
        rec = _lookup_card_record(sink.card_db, card)
        if rec is not None:
            raw = getattr(rec, "power", None)
    if isinstance(raw, int) and not isinstance(raw, bool):
        base = raw
    elif isinstance(raw, str) and raw.strip().lstrip("-").isdigit():
        base = int(raw.strip())
    elif isinstance(raw, float):
        base = int(raw)
    else:
        base = 0
    counters = getattr(card, "counters", None) or {}
    if isinstance(counters, Mapping):
        plus = counters.get("+1/+1", 0)
        minus = counters.get("-1/-1", 0)
        base += (int(plus or 0) if not isinstance(plus, bool) else 0) - (int(minus or 0) if not isinstance(minus, bool) else 0)
    return max(0, base)


def _apply_damage_to_creature(sink: Any, target: Any, amount: int) -> None:
    if amount <= 0:
        return
    current = int(getattr(target, "marked_damage", 0) or 0)
    target.marked_damage = current + amount


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BrimazIncubateIntent:
    actor: str
    amount: int
    source_ref: str
    reason: str

    def __post_init__(self) -> None:
        _non_empty_str(self.actor, field="actor")
        _non_empty_str(self.source_ref, field="source_ref")
        _non_empty_str(self.reason, field="reason")
        if type(self.amount) is not int or self.amount < 0:
            raise SemanticNodeError("Brimaz incubate intent requires non-negative int amount")


@dataclass(frozen=True, slots=True)
class BrimazProliferateIntent:
    actor: str
    permanent_refs: tuple[str, ...] = ()
    player_seats: tuple[str, ...] = ()
    reason: str = BRIMAZ_NAME

    def __post_init__(self) -> None:
        _non_empty_str(self.actor, field="actor")
        _non_empty_str(self.reason, field="reason")
        object.__setattr__(self, "permanent_refs", tuple(str(r) for r in self.permanent_refs))
        object.__setattr__(self, "player_seats", tuple(str(s) for s in self.player_seats))


@dataclass(frozen=True, slots=True)
class DromokasCommandIntent:
    actor: str
    modes: tuple[str, ...]
    prevent_spell_stack_id: str | None = None
    sacrifice_player: str | None = None
    sacrifice_enchantment_ref: str | None = None
    counter_creature_ref: str | None = None
    fight_own_creature_ref: str | None = None
    fight_opposing_creature_ref: str | None = None
    source_object_id: str | None = None
    reason: str = DROMOKAS_COMMAND_NAME

    def __post_init__(self) -> None:
        _non_empty_str(self.actor, field="actor")
        _non_empty_str(self.reason, field="reason")
        modes = tuple(str(m) for m in self.modes)
        if len(modes) != 2 or len(set(modes)) != 2:
            raise SemanticNodeError("Dromoka's Command requires exactly two distinct modes")
        unknown = [m for m in modes if m not in DROMOKAS_MODE_ORDER]
        if unknown:
            raise SemanticNodeError(f"Unknown Dromoka's Command mode(s): {unknown!r}")
        # Always store modes in canonical printed order (CR 608.2c / 700.2).
        ordered = tuple(m for m in DROMOKAS_MODE_ORDER if m in modes)
        object.__setattr__(self, "modes", ordered)


P2_B3_20_INTENT_TYPES: tuple[type, ...] = (
    BrimazIncubateIntent,
    BrimazProliferateIntent,
    DromokasCommandIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_20_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, BrimazIncubateIntent):
        return intent.actor, _execute_brimaz_incubate(sink, intent)
    if isinstance(intent, BrimazProliferateIntent):
        return intent.actor, _execute_brimaz_proliferate(sink, intent)
    if isinstance(intent, DromokasCommandIntent):
        return intent.actor, _execute_dromokas_command(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-20 intent: {intent!r}")


def _execute_brimaz_incubate(sink: Any, intent: BrimazIncubateIntent) -> dict[str, Any]:
    from ..incubate_execution import execute_incubate_intent

    created = execute_incubate_intent(
        sink,
        IncubateIntent(
            actor=intent.actor,
            controller=intent.actor,
            amount=intent.amount,
            source_ref=intent.source_ref,
            reason=intent.reason,
        ),
    )
    return {
        "incubated": True,
        "amount": intent.amount,
        "created_tokens": list(created) if created is not None else [],
    }


def _execute_brimaz_proliferate(sink: Any, intent: BrimazProliferateIntent) -> dict[str, Any]:
    proliferated_permanents: list[str] = []
    proliferated_players: list[str] = []

    for ref in intent.permanent_refs:
        card = _card_by_ref(sink, ref)
        if card is None or card.zone != "battlefield" or card.phased_out:
            continue
        changed = False
        for counter_name, count in list((getattr(card, "counters", None) or {}).items()):
            if int(count) > 0:
                card.counters[counter_name] = int(count) + 1
                changed = True
        if changed:
            proliferated_permanents.append(card.ref)

    for seat in intent.player_seats:
        player = sink.state.players.get(seat)
        if player is None or not getattr(player, "in_game", True):
            continue
        changed = False
        p_counters = getattr(player, "counters", None)
        if isinstance(p_counters, dict):
            for counter_name, count in list(p_counters.items()):
                if int(count) > 0:
                    p_counters[counter_name] = int(count) + 1
                    changed = True
        else:
            poison = int(getattr(player, "poison", 0) or 0)
            if poison > 0:
                player.poison = poison + 1
                changed = True
        if changed:
            proliferated_players.append(seat)

    return {
        "proliferated_permanents": proliferated_permanents,
        "proliferated_players": proliferated_players,
    }


def _execute_dromokas_command(sink: Any, intent: DromokasCommandIntent) -> dict[str, Any]:
    from ..sacrifice_prohibition_model import sacrifice_is_prohibited

    results: dict[str, Any] = {"modes": list(intent.modes)}

    for mode in intent.modes:
        if mode == DROMOKAS_MODE_PREVENT:
            stack_id = intent.prevent_spell_stack_id
            if not stack_id:
                results[mode] = {"prevented": False, "reason": "no_target_spell"}
                continue
            item = _stack_item_by_id(sink, stack_id)
            source_obj_id = str(
                getattr(item, "source_object_id", None)
                or getattr(item, "card_object_id", None)
                or stack_id
            )
            source_ref = str(getattr(item, "ref", None) or stack_id)
            turn_seq = int(getattr(sink.state, "turn_sequence", getattr(sink.state, "turn_number", 0)) or 0)
            shield_id = f"p2_b3_20:dromoka:{source_ref}:{len(sink.state.damage_prevention_shields) + 1}"
            shield = DamagePreventionShield(
                shield_id=shield_id,
                source_id=str(intent.source_object_id or "dromokas_command"),
                controller=intent.actor,
                subject=DamageSubject(ref="any", kind="any", controller=intent.actor),
                mode=PreventionMode.ALL,
                remaining=None,
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                created_turn_sequence=turn_seq,
                damage_kind=PreventionDamageKind.ANY,
                recipient_kind=PreventionRecipientKind.ANY,
                chosen_source=ChosenDamageSource(ref=source_ref, object_id=source_obj_id),
                label=f"{DROMOKAS_COMMAND_NAME}: prevent all damage from {source_ref}",
            )
            sink.state.damage_prevention_shields.append(shield)
            results[mode] = {
                "prevented": True,
                "shield_id": shield_id,
                "target_stack_id": stack_id,
            }

        elif mode == DROMOKAS_MODE_SACRIFICE:
            target_seat = intent.sacrifice_player
            ench_ref = intent.sacrifice_enchantment_ref
            if not target_seat:
                results[mode] = {"sacrificed": False, "reason": "no_target_player"}
                continue
            ench = _card_by_ref(sink, ench_ref) if ench_ref else None
            if ench is None:
                # Pick first legal enchantment controlled by target_seat if none pre-selected.
                for candidate in sink.state.cards.values():
                    if (
                        candidate.zone == "battlefield"
                        and not candidate.phased_out
                        and candidate.controller == target_seat
                        and is_enchantment_permanent(candidate, card_db=getattr(sink, "card_db", None))
                        and not sacrifice_is_prohibited(sink.state, candidate)
                    ):
                        ench = candidate
                        break
            if (
                ench is None
                or ench.zone != "battlefield"
                or ench.phased_out
                or ench.controller != target_seat
                or sacrifice_is_prohibited(sink.state, ench)
            ):
                results[mode] = {"sacrificed": False, "reason": "no_sacrificable_enchantment"}
                continue
            sink.move_object_intent(
                ZoneMoveIntent(
                    actor=target_seat,
                    object_ref=ench.ref,
                    expected_zones=("battlefield",),
                    destination="graveyard",
                    reason=f"{DROMOKAS_COMMAND_NAME} (sacrifice enchantment)",
                    optional_if_missing=True,
                    expected_zone_change_counter=ench.zone_change_counter,
                )
            )
            results[mode] = {"sacrificed": True, "player": target_seat, "ref": ench.ref}

        elif mode == DROMOKAS_MODE_COUNTER:
            creature_ref = intent.counter_creature_ref
            creature = _card_by_ref(sink, creature_ref) if creature_ref else None
            if creature is None or creature.zone != "battlefield" or creature.phased_out:
                results[mode] = {"counter_added": False, "reason": "target_unavailable"}
                continue
            creature.counters["+1/+1"] = int(creature.counters.get("+1/+1", 0)) + 1
            results[mode] = {
                "counter_added": True,
                "ref": creature.ref,
                "plus_one_counters": int(creature.counters["+1/+1"]),
            }

        elif mode == DROMOKAS_MODE_FIGHT:
            own = _card_by_ref(sink, intent.fight_own_creature_ref) if intent.fight_own_creature_ref else None
            opp = _card_by_ref(sink, intent.fight_opposing_creature_ref) if intent.fight_opposing_creature_ref else None
            if (
                own is None
                or opp is None
                or own.zone != "battlefield"
                or opp.zone != "battlefield"
                or own.phased_out
                or opp.phased_out
                or own.controller != intent.actor
                or opp.controller == intent.actor
            ):
                results[mode] = {"fought": False, "reason": "target_unavailable"}
                continue
            # CR 701.12a: each creature deals damage equal to its power simultaneously.
            own_power = _creature_effective_power(sink, own)
            opp_power = _creature_effective_power(sink, opp)
            _apply_damage_to_creature(sink, opp, own_power)
            _apply_damage_to_creature(sink, own, opp_power)
            results[mode] = {
                "fought": True,
                "own_ref": own.ref,
                "own_power": own_power,
                "opp_ref": opp.ref,
                "opp_power": opp_power,
            }

    return results


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_20_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    ctx = getattr(item, "context", None) or {}
    if op == BRIMAZ_INCUBATE_OP:
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_source_ref": str(
                getattr(item, "ref", None)
                or getattr(item, "source_object_id", None)
                or BRIMAZ_NAME
            ),
            "_mana_value": int(ctx.get("spell_mana_value", ctx.get("mana_value", 0)) or 0),
        }
    if op == BRIMAZ_PROLIFERATE_OP:
        return {
            **dict(raw_effect),
            "_actor": item.controller,
        }
    if op == DROMOKAS_COMMAND_MODAL_OP:
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_source_object_id": getattr(item, "source_object_id", None),
            "_modes": tuple(ctx.get("modes", ()) or ()),
            "_prevent_spell_stack_id": ctx.get("prevent_spell_stack_id"),
            "_sacrifice_player": ctx.get("sacrifice_player"),
            "_sacrifice_enchantment_ref": ctx.get("sacrifice_enchantment_ref"),
            "_counter_creature_ref": ctx.get("counter_creature_ref"),
            "_fight_own_creature_ref": ctx.get("fight_own_creature_ref"),
            "_fight_opposing_creature_ref": ctx.get("fight_opposing_creature_ref"),
        }
    if op in (
        DROMOKAS_COMMAND_MODE_PREVENT_OP,
        DROMOKAS_COMMAND_MODE_SACRIFICE_OP,
        DROMOKAS_COMMAND_MODE_COUNTER_OP,
        DROMOKAS_COMMAND_MODE_FIGHT_OP,
    ):
        return dict(raw_effect)
    return None


__all__ = [
    "BRIMAZ_INCUBATE_CAPABILITY",
    "BRIMAZ_INCUBATE_HANDLER_ID",
    "BRIMAZ_INCUBATE_OP",
    "BRIMAZ_NAME",
    "BRIMAZ_ORACLE_ID",
    "BRIMAZ_PROLIFERATE_CAPABILITY",
    "BRIMAZ_PROLIFERATE_HANDLER_ID",
    "BRIMAZ_PROLIFERATE_OP",
    "BrimazIncubateIntent",
    "BrimazProliferateIntent",
    "DROMOKAS_COMMAND_CAPABILITY",
    "DROMOKAS_COMMAND_HANDLER_ID",
    "DROMOKAS_COMMAND_MODAL_OP",
    "DROMOKAS_COMMAND_MODE_COUNTER_OP",
    "DROMOKAS_COMMAND_MODE_FIGHT_OP",
    "DROMOKAS_COMMAND_MODE_PREVENT_OP",
    "DROMOKAS_COMMAND_MODE_SACRIFICE_OP",
    "DROMOKAS_COMMAND_NAME",
    "DROMOKAS_COMMAND_ORACLE_ID",
    "DROMOKAS_MODE_COUNTER",
    "DROMOKAS_MODE_FIGHT",
    "DROMOKAS_MODE_ORDER",
    "DROMOKAS_MODE_PREVENT",
    "DROMOKAS_MODE_SACRIFICE",
    "DromokasCommandIntent",
    "P2_B3_20_INTENT_TYPES",
    "P2_B3_20_OPS",
    "P2_B3_20_ORACLE_IDS",
    "bind_p2_b3_20_effect",
    "execute_p2_b3_20_intent",
    "is_creature_permanent",
    "is_enchantment_permanent",
    "is_instant_or_sorcery_spell",
    "is_phyrexian_or_artifact_creature_spell",
    "is_phyrexian_permanent",
    "phyrexian_died_under_control_this_turn",
    "spell_mana_value",
]
