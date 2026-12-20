"""Consolidated P2 Stage B runtime module: combat_triggers_11_runtime.

Bundles: p2_b2_01_runtime, p2_b5_24_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_02 import shared_ensure_card_annotations_dict_ce18c6ba as _ensure_card_annotations_dict


# === p2_b2_01_runtime ===
# ---------------------------------------------------------------------------
# Card & Capability Constants
# ---------------------------------------------------------------------------

CAMP_ORACLE_ID = "9bf498ce-6d6d-462f-9ec3-b36a2184aff7"
CAMP_NAME = "C.A.M.P."

MR_HOUSE_ORACLE_ID = "d4e54b48-956f-4467-8485-a5fdb44779fd"
MR_HOUSE_NAME = "Mr. House, President and CEO"
MR_HOUSE_TRIGGER_EVENT = "random.dice.result"
MR_HOUSE_TRIGGER_CAPABILITY = "trigger.die_roll.robot_and_treasure"
MR_HOUSE_TRIGGER_OP = "p2_b2_01_mr_house_roll_trigger"
MR_HOUSE_TRIGGER_HANDLER_ID = "trigger.p2-b2-01.mr-house-roll-trigger.v1"
MR_HOUSE_TRIGGER_TEMPLATE_ID = "p2-b2-01-mr-house-roll-trigger-v1"
MR_HOUSE_TRIGGER_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "trigger.placement.apnap",
)

MR_HOUSE_ACTIVATE_CAPABILITY = "activation.roll_d6_plus_treasure_mana"
MR_HOUSE_ACTIVATE_OP = "p2_b2_01_mr_house_roll_dice"
MR_HOUSE_ACTIVATE_HANDLER_ID = "activation.p2-b2-01.mr-house-roll-dice.v1"
MR_HOUSE_ACTIVATE_TEMPLATE_ID = "p2-b2-01-mr-house-roll-dice-v1"
MR_HOUSE_ACTIVATE_DEPS: tuple[str, ...] = (
    "random.die.controller_extra_ignore_lowest",
)
MR_HOUSE_TREASURE_MANA_CONTEXT = "p2_b2_01_treasure_mana_spent"

TAGGERDY_ORACLE_ID = "3cfea32e-6b52-441b-90aa-d8a137997297"
TAGGERDY_NAME = "Paladin Elizabeth Taggerdy"
TAGGERDY_CAPABILITY = "trigger.battalion.draw_and_put_creature_attacking"
TAGGERDY_BATTALION_OP = "p2_b2_01_taggerdy_battalion_entry"
TAGGERDY_BATTALION_HANDLER_ID = "choice.p2-b2-01.taggerdy-battalion-entry.v1"
TAGGERDY_BATTALION_TEMPLATE_ID = "p2-b2-01-taggerdy-battalion-v1"
TAGGERDY_LKI_POWER_CONTEXT = "p2_b2_01_taggerdy_lki_power"
TAGGERDY_RUNTIME_DEPS: tuple[str, ...] = (
    "zone.draw.library_to_hand",
    "combat.entry.selected_card_attacking",
    "trigger.placement.apnap",
)

P2_B2_01_CAPABILITIES: tuple[str, ...] = (
    MR_HOUSE_TRIGGER_CAPABILITY,
    MR_HOUSE_ACTIVATE_CAPABILITY,
    TAGGERDY_CAPABILITY,
)

_ROBOT_TOKEN_CHARACTERISTICS = FrozenMap({
    "type_line": "Token Artifact Creature — Robot",
    "colors": (),
    "power": "3",
    "toughness": "3",
    "keywords": (),
})


# ---------------------------------------------------------------------------
# Mr. House, President and CEO — Triggered Ability
# ---------------------------------------------------------------------------


def dispatch_numeric_die_results(host: Any, occurrence: Any) -> None:
    """Emit one ``random.dice.result`` event per numeric die result when observed."""
    from ..rules.die_roll_occurrence import numeric_results

    results = numeric_results(occurrence)
    if not results:
        return
    dispatch = getattr(host, "_dispatch_semantic_event", None)
    semantics = getattr(host, "semantics", None)
    if dispatch is None or semantics is None:
        return
    # Zero overhead/diff when no loaded program subscribes to random.dice.result.
    programs_for_event = getattr(semantics, "programs_for_event", None)
    if programs_for_event is not None and not programs_for_event(MR_HOUSE_TRIGGER_EVENT):
        return
    sides = getattr(occurrence, "sides", None)
    for result in results:
        dispatch(
            MR_HOUSE_TRIGGER_EVENT,
            {
                "player": occurrence.seat,
                "result": result,
                "sides": sides,
            },
        )


def bind_mr_house_roll_trigger(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Mr. House's resolving trigger to the individual die result that fired it."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Mr. House roll trigger requires a resolving triggered ability")
    event_ctx = item.context.get("event_context")
    raw_result = event_ctx.get("result") if isinstance(event_ctx, Mapping) else item.context.get("result")
    if type(raw_result) is not int:
        raise ValueError("Mr. House roll trigger requires an integer die result")
    return {
        **dict(raw_effect),
        "_controller": item.controller,
        "_die_result": raw_result,
    }


@dataclass(frozen=True, slots=True)
class MrHouseRollTriggerIntent:
    actor: str
    stack_ref: str
    die_result: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Mr. House roll trigger intent requires nonempty identities")
        if type(self.die_result) is not int:
            raise SemanticNodeError("Mr. House roll trigger die_result must be an integer")


@dataclass(frozen=True, slots=True)
class MrHouseRollTriggerHandler:
    operation: str = MR_HOUSE_TRIGGER_OP
    handler_id: str = MR_HOUSE_TRIGGER_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.1", "603.2", "706.1")
    capability_dependencies: tuple[str, ...] = MR_HOUSE_TRIGGER_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Mr. House roll trigger requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        die_result = effect.get("_die_result")
        if type(die_result) is not int:
            raise SemanticNodeError("Mr. House roll trigger requires a bound integer die result")
        intent = MrHouseRollTriggerIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            die_result=die_result,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_mr_house_roll_trigger_intent(
    sink: Any,
    intent: MrHouseRollTriggerIntent,
) -> tuple[str, ...]:
    """Create a 3/3 Robot (result >= 4) and also a Treasure (result >= 6)."""
    from ..fixed_token_production import TREASURE_TOKEN_CHARACTERISTICS
    from ..token_creation import create_tokens

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Mr. House roll trigger requires its current resolving stack item")

    if intent.die_result < 4:
        return ()

    created: list[str] = []
    created.extend(
        create_tokens(
            sink,
            intent.actor,
            name="Robot",
            quantity=1,
            tapped=False,
            characteristics=thaw_value(_ROBOT_TOKEN_CHARACTERISTICS),
            reason=intent.reason,
        )
    )
    if intent.die_result >= 6:
        created.extend(
            create_tokens(
                sink,
                intent.actor,
                name="Treasure",
                quantity=1,
                tapped=False,
                characteristics=dict(TREASURE_TOKEN_CHARACTERISTICS),
                reason=intent.reason,
            )
        )
    return tuple(created)


# ---------------------------------------------------------------------------
# Mr. House, President and CEO — Activated Ability
# ---------------------------------------------------------------------------


def count_consumed_treasure_mana(consumed_lots: Any) -> int:
    """Return total mana spent from Treasure provenance lots."""
    total = 0
    for lot in consumed_lots or ():
        if not isinstance(lot, Mapping) or lot.get("treasure") is not True:
            continue
        bundle = lot.get("bundle")
        if not isinstance(bundle, Mapping):
            continue
        for amt in bundle.values():
            if type(amt) is int and amt > 0:
                total += amt
    return total


def bind_mr_house_roll_dice(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Mr. House's activated ability to its sealed Treasure mana count."""
    del host
    if item.kind != "activated_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Mr. House die-roll activation requires a resolving activated ability")
    treasure_spent = item.context.get(MR_HOUSE_TREASURE_MANA_CONTEXT, 0)
    if type(treasure_spent) is not int or treasure_spent < 0:
        raise ValueError("Mr. House treasure_mana_spent must be a nonnegative integer")
    return {
        **dict(raw_effect),
        "_controller": item.controller,
        "_treasure_mana_spent": treasure_spent,
    }


@dataclass(frozen=True, slots=True)
class MrHouseRollDiceIntent:
    actor: str
    stack_ref: str
    dice_count: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Mr. House roll dice intent requires nonempty identities")
        if type(self.dice_count) is not int or self.dice_count < 1:
            raise SemanticNodeError("Mr. House dice_count must be a positive integer")


@dataclass(frozen=True, slots=True)
class MrHouseRollDiceHandler:
    operation: str = MR_HOUSE_ACTIVATE_OP
    handler_id: str = MR_HOUSE_ACTIVATE_HANDLER_ID
    schema_version: int = 1
    family: str = "random.die_roll"
    rule_references: tuple[str, ...] = ("602.2", "706.1", "706.2")
    capability_dependencies: tuple[str, ...] = MR_HOUSE_ACTIVATE_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Mr. House die-roll ability requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        treasure_spent = effect.get("_treasure_mana_spent", 0)
        if type(treasure_spent) is not int or treasure_spent < 0:
            raise SemanticNodeError("Mr. House treasure_mana_spent must be a nonnegative integer")
        intent = MrHouseRollDiceIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            dice_count=1 + treasure_spent,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_mr_house_roll_dice_intent(
    sink: Any,
    intent: MrHouseRollDiceIntent,
) -> tuple[int, ...]:
    """Roll ``dice_count`` d6s using the engine's deterministic die-roll pipeline."""
    from ..rules.retained_die_roll import plan_replaced_game_die, publish_replaced_game_die

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Mr. House die-roll ability requires its current resolving stack item")

    occurrence = plan_replaced_game_die(
        sink,
        item,
        sides=6,
        instruction_pointer=0,
        count=intent.dice_count,
    )
    publish_replaced_game_die(
        sink,
        item,
        occurrence,
        instruction_pointer=0,
    )
    return tuple(occurrence.results)


# ---------------------------------------------------------------------------
# Paladin Elizabeth Taggerdy — Battalion Trigger
# ---------------------------------------------------------------------------


def _live_or_captured_taggerdy_power(host: Any, item: Any) -> int | None:
    """Read Taggerdy's effective battlefield power, falling back to LKI (CR 608.2h)."""
    source_id = item.source_object_id or ""
    source = host.state.cards.get(source_id)
    expected_logical = item.context.get("source_logical_object_id")
    if (
        source is not None
        and source.zone == "battlefield"
        and not source.phased_out
        and (expected_logical is None or source.logical_object_id == expected_logical)
    ):
        power = host._numeric_stat(source.object_id, "power")
        if type(power) is int:
            return power
    captured = item.context.get(TAGGERDY_LKI_POWER_CONTEXT)
    if type(captured) is int:
        return captured
    return None


def capture_taggerdy_lki_power(
    host: Any,
    source: Any,
    program: Any,
    source_characteristics: Any = None,
) -> dict[str, Any]:
    """Snapshot Taggerdy's power when its Battalion trigger is put onto the stack."""
    if not any(
        isinstance(effect, Mapping) and effect.get("op") == TAGGERDY_BATTALION_OP
        for effect in program.effects
    ):
        return {}
    power: int | None = None
    if source is not None and source.zone == "battlefield" and not source.phased_out:
        raw = host._numeric_stat(source.object_id, "power")
        if type(raw) is int:
            power = raw
    if power is None and isinstance(source_characteristics, Mapping):
        raw_char = source_characteristics.get("power")
        if type(raw_char) is int:
            power = raw_char
        elif isinstance(raw_char, str):
            try:
                power = int(raw_char)
            except ValueError:
                power = None
    return {TAGGERDY_LKI_POWER_CONTEXT: power} if type(power) is int else {}


def bind_taggerdy_battalion(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Taggerdy's Battalion entry step to her live or last-known power."""
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Paladin Elizabeth Taggerdy Battalion trigger requires a resolving triggered ability")
    if raw_effect.get("_step") == "select_defender":
        return dict(raw_effect)
    power = _live_or_captured_taggerdy_power(host, item)
    if power is None:
        raise ValueError("Paladin Elizabeth Taggerdy Battalion trigger requires current or last-known power")
    return {
        "op": TAGGERDY_BATTALION_OP,
        "p2_b2_01_version": 1,
        "player": item.controller,
        "max_mana_value": power,
    }


@dataclass(frozen=True, slots=True)
class TaggerdyBattalionEntryIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    defender_ref: str | None
    defender_logical_object_id: str | None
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
            raise SemanticNodeError("Taggerdy entry intent requires nonempty identities")
        if self.defender_ref is not None and (type(self.defender_ref) is not str or not self.defender_ref):
            raise SemanticNodeError("Taggerdy defender_ref must be a nonempty string or None")
        if self.defender_logical_object_id is not None and (
            type(self.defender_logical_object_id) is not str or not self.defender_logical_object_id
        ):
            raise SemanticNodeError("Taggerdy defender_logical_object_id must be a nonempty string or None")


def execute_taggerdy_battalion_entry_intent(
    sink: Any,
    intent: TaggerdyBattalionEntryIntent,
) -> str | None:
    """Put the chosen hand creature card onto the battlefield tapped and attacking."""
    from ..rules.attacking_card_entry import AttackingEntryRecipient, is_attacking_player
    from ..zone_transitions import ZoneTransitionOwner

    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"hand"})
    if card is None or card.owner != intent.actor or card.logical_object_id != intent.expected_logical_object_id:
        return None
    attacking_entries = None
    if intent.defender_ref is not None and is_attacking_player(sink, intent.actor):
        recipient = AttackingEntryRecipient(intent.defender_ref, intent.defender_logical_object_id)
        attacking_entries = {card.object_id: recipient}
    ZoneTransitionOwner(sink).move_cards_simultaneously(
        ((card.object_id, "battlefield"),),
        reason=intent.reason,
        log=True,
        tapped=True,
        destination_controllers={card.object_id: intent.actor},
        putting_players={card.object_id: intent.actor},
        attacking_entries=attacking_entries,
    )
    return card.ref


# ---------------------------------------------------------------------------
# Registration Exports
# ---------------------------------------------------------------------------

P2_B2_01_HANDLERS = (
    MrHouseRollTriggerHandler(),
    MrHouseRollDiceHandler(),
)

P2_B2_01_INTENT_TYPES = (
    MrHouseRollTriggerIntent,
    MrHouseRollDiceIntent,
    TaggerdyBattalionEntryIntent,
)


def execute_p2_b2_01_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, MrHouseRollTriggerIntent):
        return intent.actor, execute_mr_house_roll_trigger_intent(sink, intent)
    if isinstance(intent, MrHouseRollDiceIntent):
        return intent.actor, execute_mr_house_roll_dice_intent(sink, intent)
    if isinstance(intent, TaggerdyBattalionEntryIntent):
        return intent.actor, execute_taggerdy_battalion_entry_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_01 intent {type(intent).__name__}")


# === p2_b5_24_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

THWIP_ORACLE_ID = "f7d11254-b48a-4016-a035-c0d6642fdfae"
THWIP_NAME = "Thwip!"
THWIP_CAPABILITY = "spell.thwip.pump_flying_spider_gain_life"
THWIP_TEMPLATE_ID = "p2-b5-24-thwip-v1"
THWIP_OP = "p2_b5_24_thwip"
THWIP_HANDLER_ID = "choice.p2_b5_24.thwip.v1"
THWIP_EVENT = "p2.b5_24.thwip.resolved"
THWIP_BUFF_ANNOTATION = "p2_b5_24_thwip_buffs"
THWIP_BUFF_TAG = "p2_b5_24_thwip"
THWIP_POWER_DELTA = 2
THWIP_TOUGHNESS_DELTA = 2
THWIP_SPIDER_LIFE_GAIN = 2

TIMELINE_INQUIRY_ORACLE_ID = "74a478c8-7498-43a6-ae0b-3964c5815b3d"
TIMELINE_INQUIRY_NAME = "Timeline Inquiry"
TIMELINE_INQUIRY_CAPABILITY = "spell.timeline_inquiry.teamwork_draw_three_or_discard"
TIMELINE_INQUIRY_TEMPLATE_ID = "p2-b5-24-timeline-inquiry-v1"
TIMELINE_INQUIRY_OP = "p2_b5_24_timeline_inquiry"
TIMELINE_INQUIRY_HANDLER_ID = "choice.p2_b5_24.timeline_inquiry.v1"
TIMELINE_INQUIRY_EVENT = "p2.b5_24.timeline_inquiry.drawn"

TIMELINE_INQUIRY_DISCARD_OP = "p2_b5_24_timeline_inquiry_discard"
TIMELINE_INQUIRY_DISCARD_HANDLER_ID = "choice.p2_b5_24.timeline_inquiry_discard.v1"
TIMELINE_INQUIRY_DISCARD_EVENT = "p2.b5_24.timeline_inquiry.discarded"

TEAMWORK_THRESHOLD = 2
TIMELINE_INQUIRY_DRAW_COUNT = 3

P2_B5_24_ORACLE_IDS: dict[str, str] = {
    THWIP_NAME: THWIP_ORACLE_ID,
    TIMELINE_INQUIRY_NAME: TIMELINE_INQUIRY_ORACLE_ID,
}

P2_B5_24_OPS: frozenset[str] = frozenset(
    {
        THWIP_OP,
        TIMELINE_INQUIRY_OP,
        TIMELINE_INQUIRY_DISCARD_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------









def _card_type_line(host_or_query: Any, card: Any) -> str:
    if hasattr(host_or_query, "_effective_card_data"):
        try:
            data = host_or_query._effective_card_data(card)
            if isinstance(data, Mapping) and data.get("type_line"):
                return str(data["type_line"])
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("type_line"):
        return str(ann["type_line"])
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is not None:
        name = getattr(card, "printed_name", None) or ""
        if name:
            try:
                row = card_db.lookup(name)
                if row is not None and getattr(row, "type_line", None):
                    return str(row.type_line)
            except Exception:
                pass
    return str(getattr(card, "type_line", "") or "")


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _is_spider(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    _, subtypes, _ = type_parts(tl)
    return "spider" in subtypes




def _creature_power(host_or_query: Any, card: Any) -> int:
    if hasattr(host_or_query, "_numeric_stat"):
        try:
            return int(host_or_query._numeric_stat(card.object_id, "power"))
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    power_mod = 0
    if isinstance(ann, Mapping):
        power_mod = int(ann.get("power_mod", 0) or 0)
        if "power" in ann and ann["power"] is not None:
            try:
                return int(ann["power"]) + power_mod
            except (TypeError, ValueError):
                pass
    raw_power = getattr(card, "power", None)
    if raw_power is not None:
        try:
            return int(raw_power) + power_mod
        except (TypeError, ValueError):
            pass
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is not None:
        name = getattr(card, "printed_name", None) or ""
        if name:
            try:
                row = card_db.lookup(name)
                if row is not None and getattr(row, "power", None) is not None:
                    return int(row.power) + power_mod
            except Exception:
                pass
    return power_mod


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=str(
                    getattr(state, "active_player", "")
                    or getattr(state, "active_seat", "")
                    or actor
                ),
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _move_card_zone_fallback(
    sink: Any,
    card: Any,
    destination: str,
    *,
    owner: str | None = None,
    controller: str | None = None,
) -> None:
    if hasattr(sink, "move_card"):
        kwargs: dict[str, Any] = {}
        if controller is not None:
            kwargs["controller"] = controller
        try:
            sink.move_card(card.object_id, destination, **kwargs)
            return
        except Exception:
            pass
    state = _resolve_state(sink)
    old_zone = str(getattr(card, "zone", "") or "")
    old_ctrl = str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")
    players = getattr(state, "players", None) or {}
    if old_ctrl in players and old_zone:
        src_list = players[old_ctrl].zones.get(old_zone)
        if isinstance(src_list, list) and card.object_id in src_list:
            src_list.remove(card.object_id)
    dest_seat = owner if destination in ("hand", "graveyard", "library") else controller
    if not dest_seat:
        dest_seat = str(getattr(card, "owner", "") or old_ctrl)
    if dest_seat in players:
        dst_list = players[dest_seat].zones.setdefault(destination, [])
        if card.object_id not in dst_list:
            dst_list.append(card.object_id)
    card.zone = destination
    if controller is not None:
        card.controller = controller
    elif destination in ("hand", "graveyard", "library"):
        card.controller = dest_seat


def _apply_thwip_buff(card: Any, turn_sequence: int) -> dict[str, Any]:
    anns = _ensure_card_annotations_dict(card)
    mods = anns.get("pt_modifiers")
    if not isinstance(mods, list):
        mods = list(mods) if isinstance(mods, (tuple, list)) else []
    pt_entry = {
        "power_delta": THWIP_POWER_DELTA,
        "toughness_delta": THWIP_TOUGHNESS_DELTA,
        "layer": "7c",
        "duration": "until_end_of_turn",
        "source_tag": THWIP_BUFF_TAG,
        "turn_sequence": int(turn_sequence),
    }
    mods.append(pt_entry)
    anns["pt_modifiers"] = mods
    anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + THWIP_POWER_DELTA
    anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + THWIP_TOUGHNESS_DELTA

    raw_kws = anns.get("keywords")
    kws = list(raw_kws) if isinstance(raw_kws, (list, tuple)) else []
    if not any(str(k).strip().lower() == "flying" for k in kws):
        kws.append("flying")
        granted_flying = True
    else:
        granted_flying = False
    anns["keywords"] = kws

    raw_temp_kws = anns.get("temp_keywords")
    temp_kws = list(raw_temp_kws) if isinstance(raw_temp_kws, (list, tuple)) else []
    temp_kws.append(
        {
            "keyword": "flying",
            "source_tag": THWIP_BUFF_TAG,
            "turn_sequence": int(turn_sequence),
        }
    )
    anns["temp_keywords"] = temp_kws

    buff_entry = {
        "source_tag": THWIP_BUFF_TAG,
        "power_delta": THWIP_POWER_DELTA,
        "toughness_delta": THWIP_TOUGHNESS_DELTA,
        "granted_flying": granted_flying,
        "turn_sequence": int(turn_sequence),
    }
    raw_buffs = anns.get(THWIP_BUFF_ANNOTATION)
    buffs = list(raw_buffs) if isinstance(raw_buffs, (list, tuple)) else []
    buffs.append(buff_entry)
    anns[THWIP_BUFF_ANNOTATION] = buffs
    return buff_entry


def clear_thwip_eot_buffs(state: Any, turn_sequence: int) -> int:
    """Expire Thwip! until-end-of-turn buffs created on ``turn_sequence``."""
    target_turn = int(turn_sequence)
    cleared = 0
    for card in state.cards.values():
        ann = card.annotations if isinstance(card.annotations, Mapping) else None
        if not ann or THWIP_BUFF_ANNOTATION not in ann:
            continue
        raw_buffs = ann.get(THWIP_BUFF_ANNOTATION)
        if not isinstance(raw_buffs, list) or not raw_buffs:
            continue
        keep_buffs: list[dict[str, Any]] = []
        expired_buffs: list[Mapping[str, Any]] = []
        for entry in raw_buffs:
            if isinstance(entry, Mapping) and int(entry.get("turn_sequence", -1)) == target_turn:
                expired_buffs.append(entry)
            else:
                keep_buffs.append(dict(entry) if isinstance(entry, Mapping) else entry)
        if not expired_buffs:
            continue
        anns = _ensure_card_annotations_dict(card)
        anns[THWIP_BUFF_ANNOTATION] = keep_buffs
        for b in expired_buffs:
            anns["power_mod"] = int(anns.get("power_mod", 0) or 0) - int(
                b.get("power_delta", 0) or 0
            )
            anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) - int(
                b.get("toughness_delta", 0) or 0
            )
            cleared += 1
        mods = anns.get("pt_modifiers")
        if isinstance(mods, list):
            anns["pt_modifiers"] = [
                m
                for m in mods
                if not (
                    isinstance(m, Mapping)
                    and m.get("source_tag") == THWIP_BUFF_TAG
                    and int(m.get("turn_sequence", -1)) == target_turn
                )
            ]
        temp_kws = anns.get("temp_keywords")
        if isinstance(temp_kws, list):
            anns["temp_keywords"] = [
                k
                for k in temp_kws
                if not (
                    isinstance(k, Mapping)
                    and k.get("source_tag") == THWIP_BUFF_TAG
                    and int(k.get("turn_sequence", -1)) == target_turn
                )
            ]
        still_has_flying = any(
            isinstance(k, Mapping) and str(k.get("keyword", "")).lower() == "flying"
            for k in (anns.get("temp_keywords") or [])
        )
        if (
            any(b.get("granted_flying") for b in expired_buffs)
            and not still_has_flying
        ):
            kws = anns.get("keywords")
            if isinstance(kws, list):
                anns["keywords"] = [
                    k for k in kws if str(k).strip().lower() != "flying"
                ]
    return cleared


def build_teamwork_declaration(
    host_or_query: Any,
    actor: str,
    teamwork_refs: tuple[str, ...] | list[str] = (),
    *,
    declared: bool | None = None,
    threshold: int = TEAMWORK_THRESHOLD,
) -> Any:
    """Build a ``TeamworkDeclaration`` from candidate creature refs."""
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    refs = tuple(str(r) for r in teamwork_refs if r)
    if declared is None:
        declared = bool(refs)
    if not declared:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    identities: list[FixedTapCostCandidate] = []
    seen_ids: set[str] = set()
    for ref in refs:
        card = _card_by_object_id_or_ref(host_or_query, ref)
        if card is None:
            raise SemanticNodeError(f"Unknown teamwork creature ref: {ref}")
        oid = str(getattr(card, "object_id", "") or "")
        if oid in seen_ids:
            raise SemanticNodeError(f"Duplicate teamwork creature ref: {ref}")
        seen_ids.add(oid)
        logical_id = str(getattr(card, "logical_object_id", "") or oid)
        identities.append(
            FixedTapCostCandidate(
                object_id=oid,
                object_ref=str(getattr(card, "ref", "") or ref),
                logical_object_id=logical_id,
            )
        )
    return TeamworkDeclaration(
        threshold=threshold,
        declared=True,
        identities=tuple(identities),
    )


def legal_creatures_for_thwip(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in players.values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and _is_creature(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(refs)


def legal_hand_cards_for_actor(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    player = players.get(actor)
    if player is None:
        return ()
    refs: list[str] = []
    for oid in player.zones.get("hand", ()):
        card = cards.get(oid)
        if card is not None:
            refs.append(str(card.ref))
    return tuple(refs)


def legal_teamwork_creatures(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    player = players.get(actor)
    if player is None:
        return ()
    refs: list[str] = []
    for oid in player.zones.get("battlefield", ()):
        card = cards.get(oid)
        if (
            card is not None
            and not bool(getattr(card, "tapped", False))
            and _is_creature(host_or_query, card)
        ):
            refs.append(str(card.ref))
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ThwipIntent:
    actor: str
    source_ref: str
    target_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class TimelineInquiryIntent:
    actor: str
    source_ref: str
    used_teamwork: bool = False
    teamwork_refs: tuple[str, ...] = ()
    tap_teamwork_creatures: bool = True
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class TimelineInquiryDiscardIntent:
    actor: str
    source_ref: str
    discard_ref: str
    turn_sequence: int = 0


P2_B5_24_INTENT_TYPES = (
    ThwipIntent,
    TimelineInquiryIntent,
    TimelineInquiryDiscardIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_24_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_24_OPS:
        return None
    if raw_effect.get("p2_b5_24_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_24_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        getattr(item, "controller", "")
        or raw_effect.get("_actor")
        or ""
    )
    if controller:
        bound.setdefault("_actor", controller)

    src_oid = getattr(item, "source_object_id", None) or getattr(
        item, "card_object_id", None
    )
    if src_oid and "_source_ref" not in bound:
        state = _resolve_state(host)
        src_card = (getattr(state, "cards", None) or {}).get(src_oid)
        if src_card is not None:
            bound["_source_ref"] = str(getattr(src_card, "ref", "") or "")
    if "_source_ref" not in bound:
        bound["_source_ref"] = str(getattr(item, "ref", "") or "")

    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        if op == THWIP_OP and "target_ref" not in bound and ctx.get("target_ref"):
            bound["target_ref"] = str(ctx["target_ref"])
        if op == TIMELINE_INQUIRY_OP:
            if "used_teamwork" not in bound and "used_teamwork" in ctx:
                bound["used_teamwork"] = bool(ctx["used_teamwork"])
            if "teamwork_refs" not in bound and ctx.get("teamwork_refs"):
                bound["teamwork_refs"] = tuple(str(r) for r in ctx["teamwork_refs"])
            if "teamwork_declaration" not in bound and ctx.get("teamwork_declaration") is not None:
                bound["teamwork_declaration"] = ctx["teamwork_declaration"]
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_thwip(sink: Any, intent: ThwipIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if target is None or getattr(target, "zone", None) != "battlefield" or not _is_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "resolved": False,
            "reason": "no_legal_target",
            "power_delta": 0,
            "toughness_delta": 0,
            "granted_flying": False,
            "is_spider": False,
            "life_gained": 0,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            THWIP_EVENT,
            f"{THWIP_NAME}: target no longer legal on battlefield",
            details,
        )
        return actor, details

    buff = _apply_thwip_buff(target, intent.turn_sequence)
    is_spider = _is_spider(sink, target)
    life_gained = 0
    if is_spider:
        players = getattr(state, "players", None) or {}
        player = players.get(actor)
        if player is not None:
            player.life = int(getattr(player, "life", 0)) + THWIP_SPIDER_LIFE_GAIN
            life_gained = THWIP_SPIDER_LIFE_GAIN

    details = {
        "source_ref": intent.source_ref,
        "target_ref": str(getattr(target, "ref", "") or intent.target_ref),
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "resolved": True,
        "power_delta": THWIP_POWER_DELTA,
        "toughness_delta": THWIP_TOUGHNESS_DELTA,
        "granted_flying": bool(buff["granted_flying"]),
        "is_spider": is_spider,
        "life_gained": life_gained,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        THWIP_EVENT,
        (
            f"{THWIP_NAME}: {getattr(target, 'printed_name', target.ref)} gets +2/+2 "
            f"and flying until end of turn"
            + (f"; Spider bonus gained {life_gained} life" if life_gained else "")
        ),
        details,
    )
    return actor, details


def _execute_timeline_inquiry(
    sink: Any, intent: TimelineInquiryIntent
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    players = getattr(state, "players", None) or {}
    player = players.get(actor)
    if player is None:
        raise SemanticNodeError(f"Unknown actor seat for {TIMELINE_INQUIRY_NAME}: {actor}")

    tapped_refs: list[str] = []
    used_teamwork = bool(intent.used_teamwork)
    if used_teamwork and intent.teamwork_refs:
        decl = build_teamwork_declaration(
            sink,
            actor,
            intent.teamwork_refs,
            declared=True,
            threshold=TEAMWORK_THRESHOLD,
        )
        source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
        cards_by_id = getattr(state, "cards", None) or {}
        if intent.tap_teamwork_creatures:
            total_power = 0
            selected_cards: list[Any] = []
            for ident in decl.identities:
                c = cards_by_id.get(ident.object_id)
                if c is None or getattr(c, "zone", None) != "battlefield" or getattr(c, "controller", None) != actor:
                    raise SemanticNodeError(f"Teamwork creature unavailable: {ident.object_ref}")
                if source_card is not None and c.object_id == source_card.object_id:
                    raise SemanticNodeError("Cannot tap spell source for teamwork")
                if bool(getattr(c, "tapped", False)):
                    raise SemanticNodeError(f"Teamwork creature already tapped: {ident.object_ref}")
                if not _is_creature(sink, c):
                    raise SemanticNodeError(f"Teamwork object is not a creature: {ident.object_ref}")
                total_power += _creature_power(sink, c)
                selected_cards.append(c)
            if total_power < decl.threshold:
                raise SemanticNodeError(
                    f"Insufficient total power for teamwork ({total_power} < {decl.threshold})"
                )
            for c in selected_cards:
                c.tapped = True
                tapped_refs.append(str(getattr(c, "ref", "") or c.object_id))

    drawn_refs: list[str] = []
    library = player.zones.setdefault("library", [])
    hand = player.zones.setdefault("hand", [])
    cards = getattr(state, "cards", None) or {}
    for _ in range(TIMELINE_INQUIRY_DRAW_COUNT):
        if not library:
            break
        oid = library.pop(0)
        card = cards.get(oid)
        if card is not None:
            card.zone = "hand"
            card.controller = actor
            if oid not in hand:
                hand.append(oid)
            drawn_refs.append(str(getattr(card, "ref", "") or oid))

    details = {
        "source_ref": intent.source_ref,
        "used_teamwork": used_teamwork,
        "tapped_teamwork_refs": tapped_refs,
        "drawn_count": len(drawn_refs),
        "drawn_refs": drawn_refs,
        "requires_discard": not used_teamwork,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        TIMELINE_INQUIRY_EVENT,
        (
            f"{TIMELINE_INQUIRY_NAME}: drew {len(drawn_refs)} card(s)"
            + (" (cast using teamwork; no discard)" if used_teamwork else " (must discard 1 card)")
        ),
        details,
    )
    return actor, details


def _execute_timeline_inquiry_discard(
    sink: Any, intent: TimelineInquiryDiscardIntent
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    card = _card_by_object_id_or_ref(sink, intent.discard_ref)
    if card is None or getattr(card, "zone", None) != "hand" or getattr(card, "controller", None) != actor:
        details = {
            "source_ref": intent.source_ref,
            "discard_ref": intent.discard_ref,
            "discarded": False,
            "reason": "card_not_in_hand",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            TIMELINE_INQUIRY_DISCARD_EVENT,
            f"{TIMELINE_INQUIRY_NAME}: no card discarded (not in hand)",
            details,
        )
        return actor, details

    owner = str(getattr(card, "owner", "") or actor)
    _move_card_zone_fallback(sink, card, "graveyard", owner=owner)
    details = {
        "source_ref": intent.source_ref,
        "discard_ref": str(getattr(card, "ref", "") or intent.discard_ref),
        "discard_object_id": str(getattr(card, "object_id", "") or ""),
        "discarded": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        TIMELINE_INQUIRY_DISCARD_EVENT,
        f"{TIMELINE_INQUIRY_NAME}: discarded {getattr(card, 'printed_name', card.ref)}",
        details,
    )
    return actor, details


def execute_p2_b5_24_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ThwipIntent):
        return _execute_thwip(sink, intent)
    if isinstance(intent, TimelineInquiryIntent):
        return _execute_timeline_inquiry(sink, intent)
    if isinstance(intent, TimelineInquiryDiscardIntent):
        return _execute_timeline_inquiry_discard(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_24 intent: {type(intent).__name__}")


__all__ = [
    "CAMP_NAME",
    "CAMP_ORACLE_ID",
    "MR_HOUSE_ACTIVATE_CAPABILITY",
    "MR_HOUSE_ACTIVATE_DEPS",
    "MR_HOUSE_ACTIVATE_HANDLER_ID",
    "MR_HOUSE_ACTIVATE_OP",
    "MR_HOUSE_ACTIVATE_TEMPLATE_ID",
    "MR_HOUSE_NAME",
    "MR_HOUSE_ORACLE_ID",
    "MR_HOUSE_TREASURE_MANA_CONTEXT",
    "MR_HOUSE_TRIGGER_CAPABILITY",
    "MR_HOUSE_TRIGGER_DEPS",
    "MR_HOUSE_TRIGGER_EVENT",
    "MR_HOUSE_TRIGGER_HANDLER_ID",
    "MR_HOUSE_TRIGGER_OP",
    "MR_HOUSE_TRIGGER_TEMPLATE_ID",
    "MrHouseRollDiceHandler",
    "MrHouseRollDiceIntent",
    "MrHouseRollTriggerHandler",
    "MrHouseRollTriggerIntent",
    "P2_B2_01_CAPABILITIES",
    "P2_B2_01_HANDLERS",
    "P2_B2_01_INTENT_TYPES",
    "TAGGERDY_BATTALION_HANDLER_ID",
    "TAGGERDY_BATTALION_OP",
    "TAGGERDY_BATTALION_TEMPLATE_ID",
    "TAGGERDY_CAPABILITY",
    "TAGGERDY_LKI_POWER_CONTEXT",
    "TAGGERDY_NAME",
    "TAGGERDY_ORACLE_ID",
    "TAGGERDY_RUNTIME_DEPS",
    "TaggerdyBattalionEntryIntent",
    "bind_mr_house_roll_dice",
    "bind_mr_house_roll_trigger",
    "bind_taggerdy_battalion",
    "capture_taggerdy_lki_power",
    "count_consumed_treasure_mana",
    "dispatch_numeric_die_results",
    "execute_mr_house_roll_dice_intent",
    "execute_mr_house_roll_trigger_intent",
    "execute_p2_b2_01_intent",
    "execute_taggerdy_battalion_entry_intent",
]
