"""Consolidated P2 Stage B runtime module: tokens_counters_03_runtime.

Bundles: p2_b1_18_runtime, p2_b4_30_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
import re
from typing import Any, Mapping, Sequence

from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_ed11a9b8 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_f35c3c72 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_02 import shared_on_battlefield_19a2d8a1 as _on_battlefield
from .semantic_runtime_helpers_02 import shared_card_controller_62e1619e as _card_controller
from .semantic_runtime_helpers_03 import shared_log_event_b0ad1a91 as _log_event
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_8efb1da7 as _ensure_stats_list
from .semantic_runtime_helpers_02 import shared_ensure_counters_dict_f50d16b0 as _ensure_counters_dict


# === p2_b1_18_runtime ===
# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

BOLTBENDER_NAME = "Boltbender"
BOLTBENDER_ORACLE_ID = "055e1799-8188-48f4-854e-d3e28363084f"
BOLTBENDER_TEMPLATE_ID = "p2-b1-18-boltbender-retarget-any-number-v1"
BOLTBENDER_CAPABILITY = "trigger.turn_face_up.retarget_any_number_other_stack_items"
BOLTBENDER_OP = "p2_b1_18_boltbender_retarget_any_number"
BOLTBENDER_HANDLER_ID = "choice.p2-b1-18.boltbender-retarget-any-number.v1"
BOLTBENDER_RUNTIME_DEPS: tuple[str, ...] = (
    "target.revalidate_resolution",
    "trigger.event.normalized_target_announcement",
    "trigger.placement.apnap",
)

EXPERIMENT_TWELVE_NAME = "Experiment Twelve"
EXPERIMENT_TWELVE_ORACLE_ID = "67a10da3-76f2-4f4a-90d1-e77abb5842fe"
EXPERIMENT_TWELVE_TEMPLATE_ID = "p2-b1-18-experiment-twelve-power-counters-v1"
EXPERIMENT_TWELVE_CAPABILITY = "trigger.turn_face_up.controlled_creature_power_counters"
EXPERIMENT_TWELVE_OP = "p2_b1_18_experiment_twelve_power_counters"
EXPERIMENT_TWELVE_HANDLER_ID = "trigger.p2-b1-18.experiment-twelve-power-counters.v1"
EXPERIMENT_TWELVE_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "trigger.placement.apnap",
)

PRINTLIFTER_OOZE_NAME = "Printlifter Ooze"
PRINTLIFTER_OOZE_ORACLE_ID = "3cbed112-9f2b-46b4-a9c3-bfd8a6856f79"
PRINTLIFTER_OOZE_TEMPLATE_ID = "p2-b1-18-printlifter-ooze-token-v1"
PRINTLIFTER_OOZE_CAPABILITY = "trigger.turn_face_up.controlled_creature_ooze_token_other_creatures"
PRINTLIFTER_OOZE_OP = "p2_b1_18_printlifter_ooze_token"
PRINTLIFTER_OOZE_HANDLER_ID = "trigger.p2-b1-18.printlifter-ooze-token.v1"
PRINTLIFTER_OOZE_RUNTIME_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "counter.producer.fixed_effect",
    "trigger.placement.apnap",
)

P2_B1_18_CAPABILITIES: tuple[str, ...] = (
    BOLTBENDER_CAPABILITY,
    EXPERIMENT_TWELVE_CAPABILITY,
    PRINTLIFTER_OOZE_CAPABILITY,
)

P2_B1_18_ORACLE_IDS: dict[str, str] = {
    BOLTBENDER_NAME: BOLTBENDER_ORACLE_ID,
    EXPERIMENT_TWELVE_NAME: EXPERIMENT_TWELVE_ORACLE_ID,
    PRINTLIFTER_OOZE_NAME: PRINTLIFTER_OOZE_ORACLE_ID,
}

_OOZE_TOKEN_CHARACTERISTICS = FrozenMap({
    "type_line": "Token Creature — Ooze",
    "colors": ("G",),
    "power": "0",
    "toughness": "0",
    "keywords": ("Trample",),
})


# ---------------------------------------------------------------------------
# Occurrence binders (invoked from stack_effect_binding.py)
# ---------------------------------------------------------------------------


def bind_boltbender_retarget(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Boltbender's resolving turned-face-up trigger to its controller."""
    del host, raw_effect
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Boltbender trigger requires a resolving triggered ability")
    if item.context.get("event") != "permanent.turned_face_up":
        raise ValueError("Boltbender trigger requires a permanent.turned_face_up occurrence")
    return {
        "op": BOLTBENDER_OP,
        "p2_b1_18_version": 1,
        "player": item.controller,
    }


def bind_experiment_twelve_power_counters(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Experiment Twelve's resolving trigger to the turned-face-up permanent incarnation."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Experiment Twelve trigger requires a resolving triggered ability")
    if item.context.get("event") != "permanent.turned_face_up":
        raise ValueError("Experiment Twelve trigger requires a permanent.turned_face_up occurrence")
    card_ref = item.context.get("card") or item.context.get("object_ref")
    object_id = item.context.get("object_id")
    logical_id = item.context.get("logical_object_id")
    if any(type(v) is not str or not v for v in (card_ref, object_id, logical_id)):
        raise ValueError("Experiment Twelve trigger lost its turned-face-up permanent incarnation")
    bound = dict(raw_effect)
    bound["_target_card_ref"] = card_ref
    bound["_target_object_id"] = object_id
    bound["_target_logical_object_id"] = logical_id
    bound["_controller"] = item.controller
    return bound


def bind_printlifter_ooze_token(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Printlifter Ooze's resolving turned-face-up trigger to its controller."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Printlifter Ooze trigger requires a resolving triggered ability")
    if item.context.get("event") != "permanent.turned_face_up":
        raise ValueError("Printlifter Ooze trigger requires a permanent.turned_face_up occurrence")
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    return bound


# ---------------------------------------------------------------------------
# Experiment Twelve runtime handler & intent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ExperimentTwelvePowerCountersIntent:
    actor: str
    stack_ref: str
    source_ref: str
    target_card_ref: str
    target_object_id: str
    target_logical_object_id: str
    counter: str
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("stack_ref", self.stack_ref),
            ("source_ref", self.source_ref),
            ("target_card_ref", self.target_card_ref),
            ("target_object_id", self.target_object_id),
            ("target_logical_object_id", self.target_logical_object_id),
            ("counter", self.counter),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"Experiment Twelve intent requires nonempty {label}")


@dataclass(frozen=True, slots=True)
class ExperimentTwelvePowerCountersHandler:
    operation: str = EXPERIMENT_TWELVE_OP
    handler_id: str = EXPERIMENT_TWELVE_HANDLER_ID
    schema_version: int = 1
    family: str = "counter.placement"
    rule_references: tuple[str, ...] = ("122.1a", "603.2", "608.2h", "702.168", "708.8")
    capability_dependencies: tuple[str, ...] = EXPERIMENT_TWELVE_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Experiment Twelve requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        counter = str(effect.get("counter") or "+1/+1")
        if counter != "+1/+1":
            raise SemanticNodeError("Experiment Twelve places +1/+1 counters")
        card_ref = effect.get("_target_card_ref")
        object_id = effect.get("_target_object_id")
        logical_id = effect.get("_target_logical_object_id")
        if any(type(v) is not str or not v for v in (card_ref, object_id, logical_id)):
            raise SemanticNodeError("Experiment Twelve requires a bound turned-face-up permanent")
        source_ref = context.source.card_ref or context.source.stack_ref
        intent = ExperimentTwelvePowerCountersIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_ref=source_ref,
            target_card_ref=card_ref,
            target_object_id=object_id,
            target_logical_object_id=logical_id,
            counter=counter,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_experiment_twelve_power_counters_intent(
    sink: Any,
    intent: ExperimentTwelvePowerCountersIntent,
) -> tuple[str, int] | None:
    """Put +1/+1 counters equal to the turned-face-up creature's live power at resolution."""
    from ..counter_placement import (
        CounterPlacementRequest,
        commit_prepared_counter_placements,
        prepare_counter_placements,
    )

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Experiment Twelve requires its current resolving stack trigger")

    card = sink.state.cards.get(intent.target_object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.ref != intent.target_card_ref
        or card.logical_object_id != intent.target_logical_object_id
    ):
        return None

    power = sink._numeric_stat(card.object_id, "power")
    if type(power) is not int or power <= 0:
        return None

    event_id = f"counter.place:{intent.stack_ref}:{card.ref}:experiment_twelve"
    prepared = prepare_counter_placements(
        sink,
        (
            CounterPlacementRequest(
                subject_kind="permanent",
                subject_id=card.object_id,
                counter_name=intent.counter,
                amount=power,
                placing_player=intent.actor,
                source_ref=intent.source_ref,
            ),
        ),
        event_ids=(event_id,),
    )
    commit_prepared_counter_placements(sink, prepared, reason=intent.reason)
    return card.ref, power


# ---------------------------------------------------------------------------
# Printlifter Ooze runtime handler & intent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PrintlifterOozeTokenIntent:
    actor: str
    stack_ref: str
    quantity: int
    name: str
    counter: str
    characteristics: FrozenMap
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("stack_ref", self.stack_ref),
            ("name", self.name),
            ("counter", self.counter),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"Printlifter Ooze intent requires nonempty {label}")
        if type(self.quantity) is not int or self.quantity < 1:
            raise SemanticNodeError("Printlifter Ooze token quantity must be a positive integer")
        if self.counter != "+1/+1":
            raise SemanticNodeError("Printlifter Ooze places +1/+1 entry counters")


@dataclass(frozen=True, slots=True)
class PrintlifterOozeTokenHandler:
    operation: str = PRINTLIFTER_OOZE_OP
    handler_id: str = PRINTLIFTER_OOZE_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.1", "122.6a", "603.2", "702.168", "708.8")
    capability_dependencies: tuple[str, ...] = PRINTLIFTER_OOZE_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Printlifter Ooze requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        quantity = effect.get("quantity", 1)
        if type(quantity) is not int or quantity < 1:
            raise SemanticNodeError("Printlifter Ooze token quantity must be a positive integer")
        name = str(effect.get("name") or "Ooze Token")
        counter = str(effect.get("counter") or "+1/+1")
        chars = effect.get("characteristics")
        frozen_chars = FrozenMap(thaw_value(chars)) if isinstance(chars, Mapping) else _OOZE_TOKEN_CHARACTERISTICS
        intent = PrintlifterOozeTokenIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            quantity=quantity,
            name=name,
            counter=counter,
            characteristics=frozen_chars,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_printlifter_ooze_token_intent(
    sink: Any,
    intent: PrintlifterOozeTokenIntent,
) -> tuple[str, ...]:
    """Create a 0/0 green Ooze with trample entering with X +1/+1 counters (other creatures you control)."""
    from ..entry_counter_model import EffectEntryCounter
    from ..token_creation import create_tokens

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Printlifter Ooze requires its current resolving stack trigger")

    other_creatures = 0
    for card in sink.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != intent.actor:
            continue
        if "creature" in sink._effective_type_parts(card)[0]:
            other_creatures += 1

    entry_counters = (
        (EffectEntryCounter(intent.counter, other_creatures, intent.actor, intent.stack_ref, "122.6a"),)
        if other_creatures > 0
        else ()
    )
    created_refs = create_tokens(
        sink,
        intent.actor,
        name=intent.name,
        quantity=intent.quantity,
        tapped=False,
        characteristics=thaw_value(intent.characteristics),
        effect_entry_counters=entry_counters,
        reason=intent.reason,
    )
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# Intent dispatch registry hook
# ---------------------------------------------------------------------------

P2_B1_18_INTENT_TYPES = (
    ExperimentTwelvePowerCountersIntent,
    PrintlifterOozeTokenIntent,
)

P2_B1_18_HANDLERS = (
    ExperimentTwelvePowerCountersHandler(),
    PrintlifterOozeTokenHandler(),
)


def execute_p2_b1_18_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, ExperimentTwelvePowerCountersIntent):
        return intent.actor, execute_experiment_twelve_power_counters_intent(sink, intent)
    if isinstance(intent, PrintlifterOozeTokenIntent):
        return intent.actor, execute_printlifter_ooze_token_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b1_18 intent {type(intent).__name__}")


# === p2_b4_30_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TAYAM_ORACLE_ID = "84be8354-0bfa-4df1-868a-13197bd49191"
TAYAM_NAME = "Tayam, Luminous Enigma"

TAYAM_ETB_CAPABILITY = "replacement.etb.tayam_other_creature_vigilance_counter"
TAYAM_ETB_TEMPLATE_ID = "p2-b4-30-tayam-etb-vigilance-counter-v1"
TAYAM_ETB_OP = "p2_b4_30_tayam_etb_vigilance_counter"
TAYAM_ETB_HANDLER_ID = "choice.p2_b4_30.tayam_etb_vigilance_counter.v1"
TAYAM_ETB_EVENT = "p2.b4_30.tayam.etb_vigilance_counter"

TAYAM_ACTIVATE_CAPABILITY = "activated.tayam.remove_three_counters_mill_return_mv3"
TAYAM_ACTIVATE_TEMPLATE_ID = "p2-b4-30-tayam-mill-return-v1"
TAYAM_ACTIVATE_OP = "p2_b4_30_tayam_mill_return"
TAYAM_ACTIVATE_HANDLER_ID = "choice.p2_b4_30.tayam_mill_return.v1"
TAYAM_ACTIVATE_EVENT = "p2.b4_30.tayam.mill_return"
TAYAM_MILL_EVENT = "p2.b4_30.tayam.mill_three"
TAYAM_STATS_KEY = "p2_b4_30_tayam_events"

ZENITH_FLARE_ORACLE_ID = "ae005f00-3817-40ca-b8be-069a4085cfee"
ZENITH_FLARE_NAME = "Zenith Flare"
ZENITH_FLARE_CAPABILITY = "spell.zenith_flare.cycling_count_damage_and_lifegain"
ZENITH_FLARE_TEMPLATE_ID = "p2-b4-30-zenith-flare-v1"
ZENITH_FLARE_OP = "p2_b4_30_zenith_flare"
ZENITH_FLARE_HANDLER_ID = "choice.p2_b4_30.zenith_flare.v1"
ZENITH_FLARE_EVENT = "p2.b4_30.zenith_flare.resolved"
ZENITH_FLARE_FIZZLE_EVENT = "p2.b4_30.zenith_flare.fizzled"
ZENITH_FLARE_STATS_KEY = "p2_b4_30_zenith_flare_events"

P2_B4_30_ORACLE_IDS: dict[str, str] = {
    TAYAM_NAME: TAYAM_ORACLE_ID,
    ZENITH_FLARE_NAME: ZENITH_FLARE_ORACLE_ID,
}

P2_B4_30_OPS: frozenset[str] = frozenset(
    {
        TAYAM_ETB_OP,
        TAYAM_ACTIVATE_OP,
        ZENITH_FLARE_OP,
    }
)

PERMANENT_TYPES: frozenset[str] = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "land",
        "planeswalker",
    }
)

_REMINDER_TEXT_RE = re.compile(r"\([^)]*\)")
_CYCLING_WORD_RE = re.compile(r"\b(?:[a-z]+(?:land)?|basic\s+land)?cycling\b", re.IGNORECASE)
_MANA_TOKEN_RE = re.compile(r"\{([^}]+)\}")


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------









def _effective_data(host_or_query: Any, card: Any) -> Mapping[str, Any]:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            return data
    db = getattr(host_or_query, "db", None)
    if db is not None:
        oid = getattr(card, "oracle_id", None)
        if oid:
            getter = getattr(db, "by_oracle_id", None) or getattr(db, "get_by_oracle_id", None)
            if callable(getter):
                rec = getter(oid)
                if rec is not None:
                    return {
                        "type_line": getattr(rec, "type_line", "") or "",
                        "mana_cost": getattr(rec, "mana_cost", "") or "",
                        "mana_value": getattr(rec, "mana_value", None),
                        "oracle_text": getattr(rec, "oracle_text", "") or "",
                        "keywords": getattr(rec, "keywords", ()) or (),
                    }
    return {}


def _card_type_line(host_or_query: Any, card: Any) -> str:
    data = _effective_data(host_or_query, card)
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


def _card_oracle_text(host_or_query: Any, card: Any) -> str:
    data = _effective_data(host_or_query, card)
    ot = data.get("oracle_text")
    if isinstance(ot, str) and ot.strip():
        return ot
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ot = ann.get("oracle_text")
        if isinstance(ot, str) and ot.strip():
            return ot
    ot = getattr(card, "oracle_text", None)
    if isinstance(ot, str) and ot.strip():
        return ot
    return ""


def _card_keywords(host_or_query: Any, card: Any) -> tuple[str, ...]:
    out: list[str] = []
    data = _effective_data(host_or_query, card)
    kws = data.get("keywords")
    if isinstance(kws, (list, tuple, set, frozenset)):
        out.extend(str(k) for k in kws if k)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kws = ann.get("keywords")
        if isinstance(ann_kws, (list, tuple, set, frozenset)):
            out.extend(str(k) for k in ann_kws if k)
    return tuple(out)


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    """Compute mana value of a card in the graveyard.

    CR 202.3e / Tayam ruling 41807: X in a mana cost is 0 everywhere except
    on the stack.
    """
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if "mana_value" in ann and ann["mana_value"] is not None:
            try:
                return max(0, int(ann["mana_value"]))
            except (TypeError, ValueError):
                pass
        mc = ann.get("mana_cost")
        if isinstance(mc, str) and mc.strip():
            return _mana_value_from_cost(mc)

    data = _effective_data(host_or_query, card)
    mc = data.get("mana_cost")
    if isinstance(mc, str) and mc.strip():
        return _mana_value_from_cost(mc)
    mv = data.get("mana_value")
    if mv is not None:
        try:
            return max(0, int(mv))
        except (TypeError, ValueError):
            pass

    card_mc = getattr(card, "mana_cost", None)
    if isinstance(card_mc, str) and card_mc.strip():
        return _mana_value_from_cost(card_mc)
    return 0


def _mana_value_from_cost(mana_cost: str) -> int:
    total = 0
    for token in _MANA_TOKEN_RE.findall(mana_cost):
        t = token.strip().upper()
        if not t or t in ("X", "Y", "Z"):
            continue
        if t.isdigit():
            total += int(t)
        elif "/" in t:
            parts = [p.strip() for p in t.split("/")]
            numeric = [int(p) for p in parts if p.isdigit()]
            if numeric:
                total += max(numeric)
            else:
                total += 1
        else:
            total += 1
    return total


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _is_permanent_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return bool(PERMANENT_TYPES.intersection(types))


def _is_planeswalker(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "planeswalker" in types


def _is_battle(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "battle" in types






def _strip_reminder_text(text: str) -> str:
    return _REMINDER_TEXT_RE.sub(" ", text)








def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
) -> None:
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        if controller is not None:
            move_fn(card.object_id, destination, controller=controller)
        else:
            move_fn(card.object_id, destination)
        return
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    old_zone = getattr(card, "zone", None)
    old_ctrl = _card_controller(card)
    if old_zone and old_ctrl in players:
        src_list = (getattr(players[old_ctrl], "zones", None) or {}).get(old_zone)
        if isinstance(src_list, list) and card.object_id in src_list:
            src_list.remove(card.object_id)
    target_ctrl = controller if controller is not None else str(getattr(card, "owner", None) or old_ctrl)
    if target_ctrl in players:
        dst_zones = getattr(players[target_ctrl], "zones", None)
        if isinstance(dst_zones, dict):
            dst_list = dst_zones.setdefault(destination, [])
            if card.object_id not in dst_list:
                dst_list.append(card.object_id)
    card.zone = destination
    if destination == "battlefield" and controller is not None:
        card.controller = controller
    else:
        card.controller = getattr(card, "owner", target_ctrl)


# ---------------------------------------------------------------------------
# Tayam, Luminous Enigma — queries & helpers
# ---------------------------------------------------------------------------

def tayam_should_add_vigilance_counter(
    host_or_query: Any,
    source_ref: str,
    entering_ref: str,
) -> bool:
    """Return True if Tayam's static replacement applies to ``entering_ref``."""
    if not source_ref or not entering_ref or source_ref == entering_ref:
        return False
    source = _card_by_ref(host_or_query, source_ref)
    if source is None or not _on_battlefield(source):
        return False
    entering = _card_by_ref(host_or_query, entering_ref)
    if entering is None:
        return False
    if not _is_creature(host_or_query, entering):
        return False
    return _card_controller(source) == _card_controller(entering)


def total_counters_on_controlled_creatures(
    host_or_query: Any,
    controller: str,
) -> int:
    state = _resolve_state(host_or_query)
    total = 0
    for card in state.cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        if not _is_creature(host_or_query, card):
            continue
        counters = getattr(card, "counters", None)
        if isinstance(counters, Mapping):
            total += sum(max(0, int(v)) for v in counters.values() if isinstance(v, (int, float)) and not isinstance(v, bool))
    return total


def normalize_counter_removals(
    raw: Any,
) -> tuple[tuple[str, str, int], ...]:
    """Normalize counter removal specifications to ``((card_ref, counter_type, count), ...)``."""
    out: list[tuple[str, str, int]] = []
    if raw is None:
        return ()
    if isinstance(raw, Mapping):
        for ref, cmap in raw.items():
            if isinstance(cmap, Mapping):
                for ctype, cnt in cmap.items():
                    n = int(cnt)
                    if n > 0:
                        out.append((str(ref), str(ctype), n))
    elif isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
        for entry in raw:
            if isinstance(entry, Mapping):
                ref = str(entry.get("card_ref") or entry.get("ref") or "")
                ctype = str(entry.get("counter_type") or entry.get("type") or "")
                cnt = int(entry.get("count", 1))
                if ref and ctype and cnt > 0:
                    out.append((ref, ctype, cnt))
            elif isinstance(entry, (tuple, list)) and len(entry) == 3:
                ref, ctype, cnt = entry
                n = int(cnt)
                if ref and ctype and n > 0:
                    out.append((str(ref), str(ctype), n))
    return tuple(out)


def _auto_select_three_counters(
    host_or_query: Any,
    controller: str,
) -> tuple[tuple[str, str, int], ...]:
    """Deterministically pick 3 counters from among creatures ``controller`` controls."""
    state = _resolve_state(host_or_query)
    creatures = sorted(
        (
            c
            for c in state.cards.values()
            if _on_battlefield(c)
            and _card_controller(c) == controller
            and _is_creature(host_or_query, c)
        ),
        key=lambda c: str(getattr(c, "ref", "")),
    )
    remaining = 3
    picked: list[tuple[str, str, int]] = []
    for card in creatures:
        counters = getattr(card, "counters", None)
        if not isinstance(counters, Mapping):
            continue
        for ctype in sorted(counters.keys()):
            avail = max(0, int(counters.get(ctype, 0) or 0))
            if avail <= 0:
                continue
            take = min(avail, remaining)
            picked.append((str(card.ref), str(ctype), take))
            remaining -= take
            if remaining == 0:
                return tuple(picked)
    return tuple(picked)


def eligible_tayam_graveyard_cards(
    host_or_query: Any,
    controller: str,
) -> tuple[Any, ...]:
    """Return permanent cards with mana value <= 3 in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    gy_ids: list[str] = []
    if pstate is not None:
        zones = getattr(pstate, "zones", None) or {}
        gy_list = zones.get("graveyard")
        if isinstance(gy_list, (list, tuple)):
            gy_ids = [str(cid) for cid in gy_list]

    eligible: list[Any] = []
    seen: set[str] = set()
    if gy_ids:
        for cid in gy_ids:
            card = _card_by_object_id_or_ref(host_or_query, cid)
            if card is None or card.ref in seen:
                continue
            if getattr(card, "zone", None) != "graveyard":
                continue
            if _is_permanent_card(host_or_query, card) and _card_mana_value(host_or_query, card) <= 3:
                seen.add(card.ref)
                eligible.append(card)
    else:
        for card in state.cards.values():
            if getattr(card, "zone", None) != "graveyard":
                continue
            if str(getattr(card, "owner", None) or _card_controller(card)) != controller:
                continue
            if _is_permanent_card(host_or_query, card) and _card_mana_value(host_or_query, card) <= 3:
                eligible.append(card)
    eligible.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(eligible)


def _mill_cards(sink: Any, controller: str, count: int) -> tuple[str, ...]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None or count <= 0:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return ()
    milled_refs: list[str] = []
    for _ in range(min(count, len(library))):
        cid = library[0]
        card = _card_by_object_id_or_ref(sink, str(cid))
        if card is None:
            library.pop(0)
            continue
        _move_card_to_zone(sink, card, "graveyard", controller=controller)
        milled_refs.append(str(card.ref))
    return tuple(milled_refs)


# ---------------------------------------------------------------------------
# Zenith Flare — queries & helpers
# ---------------------------------------------------------------------------

def card_has_cycling(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has a cycling ability (CR 702.29, incl. typecycling)."""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("has_cycling") is True:
        return True
    for kw in _card_keywords(host_or_query, card):
        if kw.strip().lower().endswith("cycling"):
            return True
    ot = _strip_reminder_text(_card_oracle_text(host_or_query, card))
    if ot and _CYCLING_WORD_RE.search(ot):
        return True
    return False


def count_cycling_cards_in_graveyard(
    host_or_query: Any,
    controller: str,
) -> int:
    """Count cards with a cycling ability in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    count = 0
    if pstate is not None:
        gy = (getattr(pstate, "zones", None) or {}).get("graveyard")
        if isinstance(gy, (list, tuple)):
            seen: set[str] = set()
            for cid in gy:
                card = _card_by_object_id_or_ref(host_or_query, str(cid))
                if card is None or card.ref in seen:
                    continue
                seen.add(card.ref)
                if getattr(card, "zone", None) == "graveyard" and card_has_cycling(host_or_query, card):
                    count += 1
            return count
    for card in state.cards.values():
        if getattr(card, "zone", None) != "graveyard":
            continue
        if str(getattr(card, "owner", None) or _card_controller(card)) != controller:
            continue
        if card_has_cycling(host_or_query, card):
            count += 1
    return count


def legal_zenith_flare_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return legal targets for Zenith Flare ('any target': player in game,
    creature, planeswalker, or battle on the battlefield).
    """
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    players = getattr(state, "players", None) or {}
    for seat in sorted(players.keys()):
        pstate = players[seat]
        if getattr(pstate, "in_game", True):
            targets.append(str(seat))
    card_refs: list[str] = []
    for card in state.cards.values():
        if not _on_battlefield(card):
            continue
        if (
            _is_creature(host_or_query, card)
            or _is_planeswalker(host_or_query, card)
            or _is_battle(host_or_query, card)
        ):
            card_refs.append(str(card.ref))
    card_refs.sort()
    targets.extend(card_refs)
    return tuple(targets)


def _is_legal_zenith_flare_target(host_or_query: Any, target_ref: str) -> bool:
    if not target_ref:
        return False
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    if target_ref in players:
        return bool(getattr(players[target_ref], "in_game", True))
    card = _card_by_ref(host_or_query, target_ref)
    if card is None or not _on_battlefield(card):
        return False
    return (
        _is_creature(host_or_query, card)
        or _is_planeswalker(host_or_query, card)
        or _is_battle(host_or_query, card)
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TayamEtbVigilanceCounterIntent:
    actor: str
    source_ref: str
    entering_ref: str


@dataclass(frozen=True, slots=True)
class TayamPayAndMillIntent:
    actor: str
    source_ref: str
    counter_removals: tuple[tuple[str, str, int], ...] = ()


@dataclass(frozen=True, slots=True)
class TayamReturnPermanentIntent:
    actor: str
    source_ref: str
    return_ref: str = ""


@dataclass(frozen=True, slots=True)
class TayamMillReturnIntent:
    actor: str
    source_ref: str
    counter_removals: tuple[tuple[str, str, int], ...] = ()
    return_ref: str = ""


@dataclass(frozen=True, slots=True)
class ZenithFlareIntent:
    actor: str
    source_ref: str
    target_ref: str


P2_B4_30_INTENT_TYPES: tuple[type, ...] = (
    TayamEtbVigilanceCounterIntent,
    TayamPayAndMillIntent,
    TayamReturnPermanentIntent,
    TayamMillReturnIntent,
    ZenithFlareIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_30_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_30_OPS:
        return None
    if raw_effect.get("p2_b4_30_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_30_version for {op}")

    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", None)
        or ""
    )
    source_ref = str(
        raw_effect.get("_source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", None)
        or ""
    )
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    ctx = getattr(item, "context", None) or {}

    if op == TAYAM_ETB_OP:
        if "entering_ref" not in bound and "entering_ref" in ctx:
            bound["entering_ref"] = str(ctx["entering_ref"])
    elif op == TAYAM_ACTIVATE_OP:
        if "counter_removals" not in bound and "counter_removals" in ctx:
            bound["counter_removals"] = ctx["counter_removals"]
        if "return_ref" not in bound and "return_ref" in ctx:
            bound["return_ref"] = str(ctx["return_ref"])
        if "phase" not in bound and "phase" in ctx:
            bound["phase"] = str(ctx["phase"])
    elif op == ZENITH_FLARE_OP:
        if "target_ref" not in bound and "target_ref" in ctx:
            bound["target_ref"] = str(ctx["target_ref"])
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _apply_counter_removals(
    sink: Any,
    controller: str,
    requested: tuple[tuple[str, str, int], ...],
) -> tuple[bool, list[dict[str, Any]], str]:
    removals = requested if requested else _auto_select_three_counters(sink, controller)
    total = sum(cnt for _ref, _ctype, cnt in removals)
    if total != 3:
        return False, [], f"must remove exactly 3 counters (got {total})"

    resolved_cards: list[tuple[Any, str, int]] = []
    pending_usage: dict[tuple[str, str], int] = {}
    for ref, ctype, cnt in removals:
        card = _card_by_ref(sink, ref)
        if card is None or not _on_battlefield(card):
            return False, [], f"card {ref} is not on the battlefield"
        if _card_controller(card) != controller:
            return False, [], f"card {ref} is not controlled by {controller}"
        if not _is_creature(sink, card):
            return False, [], f"card {ref} is not a creature"
        counters = getattr(card, "counters", None) or {}
        avail = max(0, int(counters.get(ctype, 0) or 0))
        key = (card.ref, ctype)
        used = pending_usage.get(key, 0) + cnt
        if used > avail:
            return False, [], f"insufficient {ctype} counters on {ref} (have {avail}, need {used})"
        pending_usage[key] = used
        resolved_cards.append((card, ctype, cnt))

    applied: list[dict[str, Any]] = []
    for card, ctype, cnt in resolved_cards:
        counters = _ensure_counters_dict(card)
        new_val = max(0, int(counters.get(ctype, 0) or 0) - cnt)
        if new_val == 0:
            counters.pop(ctype, None)
        else:
            counters[ctype] = new_val
        applied.append({"card_ref": str(card.ref), "counter_type": ctype, "removed": cnt})
    return True, applied, ""


def _execute_tayam_etb_vigilance(
    sink: Any,
    intent: TayamEtbVigilanceCounterIntent,
) -> tuple[str, dict[str, Any]]:
    applies = tayam_should_add_vigilance_counter(sink, intent.source_ref, intent.entering_ref)
    added = False
    new_count = 0
    if applies:
        entering = _card_by_ref(sink, intent.entering_ref)
        if entering is not None:
            counters = _ensure_counters_dict(entering)
            new_count = int(counters.get("vigilance", 0) or 0) + 1
            counters["vigilance"] = new_count
            added = True

    details = {
        "source_ref": intent.source_ref,
        "entering_ref": intent.entering_ref,
        "applied": added,
        "vigilance_counters": new_count,
    }
    _log_event(
        sink,
        intent.actor,
        TAYAM_ETB_EVENT,
        f"{TAYAM_NAME}: added vigilance counter to {intent.entering_ref}" if added else f"{TAYAM_NAME}: ETB replacement did not apply to {intent.entering_ref}",
        details,
    )
    return intent.actor, details


def _execute_tayam_pay_and_mill(
    sink: Any,
    intent: TayamPayAndMillIntent,
) -> tuple[str, dict[str, Any]]:
    ok, applied, err = _apply_counter_removals(sink, intent.actor, intent.counter_removals)
    if not ok:
        details = {
            "source_ref": intent.source_ref,
            "paid": False,
            "error": err,
            "milled_refs": (),
        }
        _log_event(sink, intent.actor, TAYAM_MILL_EVENT, f"{TAYAM_NAME}: failed to pay cost ({err})", details)
        return intent.actor, details

    milled_refs = _mill_cards(sink, intent.actor, 3)
    details = {
        "source_ref": intent.source_ref,
        "paid": True,
        "counters_removed": tuple(applied),
        "milled_refs": milled_refs,
    }
    _log_event(
        sink,
        intent.actor,
        TAYAM_MILL_EVENT,
        f"{TAYAM_NAME}: removed 3 counters and milled {len(milled_refs)} card(s)",
        details,
    )
    return intent.actor, details


def _execute_tayam_return(
    sink: Any,
    intent: TayamReturnPermanentIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    returned_ref = ""
    if intent.return_ref:
        eligible = {c.ref: c for c in eligible_tayam_graveyard_cards(sink, intent.actor)}
        card = eligible.get(intent.return_ref)
        if card is not None:
            _move_card_to_zone(sink, card, "battlefield", controller=intent.actor)
            returned_ref = str(card.ref)

    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if player is not None:
        _ensure_stats_list(player, TAYAM_STATS_KEY).append(
            {
                "source_ref": intent.source_ref,
                "returned_ref": returned_ref,
                "turn_sequence": _current_turn_sequence(state),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "returned_ref": returned_ref,
    }
    _log_event(
        sink,
        intent.actor,
        TAYAM_ACTIVATE_EVENT,
        f"{TAYAM_NAME}: returned {returned_ref or 'nothing'} from graveyard to battlefield",
        details,
    )
    return intent.actor, details


def _execute_tayam_mill_return(
    sink: Any,
    intent: TayamMillReturnIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    ok, applied, err = _apply_counter_removals(sink, intent.actor, intent.counter_removals)
    if not ok:
        details = {
            "source_ref": intent.source_ref,
            "paid": False,
            "error": err,
            "milled_refs": (),
            "returned_ref": "",
        }
        _log_event(sink, intent.actor, TAYAM_ACTIVATE_EVENT, f"{TAYAM_NAME}: failed to pay cost ({err})", details)
        return intent.actor, details

    milled_refs = _mill_cards(sink, intent.actor, 3)
    returned_ref = ""
    eligible = {c.ref: c for c in eligible_tayam_graveyard_cards(sink, intent.actor)}
    if intent.return_ref and intent.return_ref in eligible:
        card = eligible[intent.return_ref]
        _move_card_to_zone(sink, card, "battlefield", controller=intent.actor)
        returned_ref = str(card.ref)

    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if player is not None:
        _ensure_stats_list(player, TAYAM_STATS_KEY).append(
            {
                "source_ref": intent.source_ref,
                "counters_removed": applied,
                "milled_refs": list(milled_refs),
                "returned_ref": returned_ref,
                "turn_sequence": _current_turn_sequence(state),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "paid": True,
        "counters_removed": tuple(applied),
        "milled_refs": milled_refs,
        "returned_ref": returned_ref,
    }
    _log_event(
        sink,
        intent.actor,
        TAYAM_ACTIVATE_EVENT,
        f"{TAYAM_NAME}: milled {len(milled_refs)} card(s), returned {returned_ref or 'nothing'}",
        details,
    )
    return intent.actor, details


def _execute_zenith_flare(
    sink: Any,
    intent: ZenithFlareIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    if not _is_legal_zenith_flare_target(sink, intent.target_ref):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "fizzled": True,
            "damage": 0,
            "life_gained": 0,
        }
        _log_event(
            sink,
            intent.actor,
            ZENITH_FLARE_FIZZLE_EVENT,
            f"{ZENITH_FLARE_NAME}: target {intent.target_ref} is illegal; spell fizzled",
            details,
        )
        return intent.actor, details

    x_value = count_cycling_cards_in_graveyard(sink, intent.actor)
    target_kind = "player" if intent.target_ref in players else "permanent"

    if target_kind == "player":
        target_player = players[intent.target_ref]
        target_player.life = int(getattr(target_player, "life", 0)) - x_value
    else:
        card = _card_by_ref(sink, intent.target_ref)
        if card is not None:
            if _is_creature(sink, card):
                card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + x_value
            elif _is_planeswalker(sink, card):
                counters = _ensure_counters_dict(card)
                counters["loyalty"] = max(0, int(counters.get("loyalty", 0) or 0) - x_value)
            elif _is_battle(sink, card):
                counters = _ensure_counters_dict(card)
                counters["defense"] = max(0, int(counters.get("defense", 0) or 0) - x_value)

    controller_player = players.get(intent.actor)
    if controller_player is not None:
        controller_player.life = int(getattr(controller_player, "life", 0)) + x_value
        _ensure_stats_list(controller_player, ZENITH_FLARE_STATS_KEY).append(
            {
                "source_ref": intent.source_ref,
                "target_ref": intent.target_ref,
                "target_kind": target_kind,
                "x_value": x_value,
                "turn_sequence": _current_turn_sequence(state),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "target_kind": target_kind,
        "fizzled": False,
        "damage": x_value,
        "life_gained": x_value,
    }
    _log_event(
        sink,
        intent.actor,
        ZENITH_FLARE_EVENT,
        f"{ZENITH_FLARE_NAME}: dealt {x_value} damage to {intent.target_ref} and gained {x_value} life",
        details,
    )
    return intent.actor, details


def execute_p2_b4_30_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TayamEtbVigilanceCounterIntent):
        return _execute_tayam_etb_vigilance(sink, intent)
    if isinstance(intent, TayamPayAndMillIntent):
        return _execute_tayam_pay_and_mill(sink, intent)
    if isinstance(intent, TayamReturnPermanentIntent):
        return _execute_tayam_return(sink, intent)
    if isinstance(intent, TayamMillReturnIntent):
        return _execute_tayam_mill_return(sink, intent)
    if isinstance(intent, ZenithFlareIntent):
        return _execute_zenith_flare(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_30 intent: {type(intent).__name__}")


__all__ = [
    "BOLTBENDER_CAPABILITY",
    "BOLTBENDER_HANDLER_ID",
    "BOLTBENDER_NAME",
    "BOLTBENDER_OP",
    "BOLTBENDER_ORACLE_ID",
    "BOLTBENDER_RUNTIME_DEPS",
    "BOLTBENDER_TEMPLATE_ID",
    "EXPERIMENT_TWELVE_CAPABILITY",
    "EXPERIMENT_TWELVE_HANDLER_ID",
    "EXPERIMENT_TWELVE_NAME",
    "EXPERIMENT_TWELVE_OP",
    "EXPERIMENT_TWELVE_ORACLE_ID",
    "EXPERIMENT_TWELVE_RUNTIME_DEPS",
    "EXPERIMENT_TWELVE_TEMPLATE_ID",
    "ExperimentTwelvePowerCountersHandler",
    "ExperimentTwelvePowerCountersIntent",
    "P2_B1_18_CAPABILITIES",
    "P2_B1_18_HANDLERS",
    "P2_B1_18_INTENT_TYPES",
    "P2_B1_18_ORACLE_IDS",
    "PRINTLIFTER_OOZE_CAPABILITY",
    "PRINTLIFTER_OOZE_HANDLER_ID",
    "PRINTLIFTER_OOZE_NAME",
    "PRINTLIFTER_OOZE_OP",
    "PRINTLIFTER_OOZE_ORACLE_ID",
    "PRINTLIFTER_OOZE_RUNTIME_DEPS",
    "PRINTLIFTER_OOZE_TEMPLATE_ID",
    "PrintlifterOozeTokenHandler",
    "PrintlifterOozeTokenIntent",
    "bind_boltbender_retarget",
    "bind_experiment_twelve_power_counters",
    "bind_printlifter_ooze_token",
    "execute_experiment_twelve_power_counters_intent",
    "execute_p2_b1_18_intent",
    "execute_printlifter_ooze_token_intent",
]
