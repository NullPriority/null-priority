"""Consolidated P2 Stage B runtime module: static_control_06_runtime.

Bundles: p2_b2_26_runtime, p2_b5_18_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from ..connive import (
    CONNIVE_CAPABILITY,
    ConnivingObject,
    FixedConniveSpec,
    connive_effect,
)
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_53d94f30 as _card_type_line
from .semantic_runtime_helpers_03 import shared_is_creature_card_ae813483 as _is_creature_card
from .semantic_runtime_helpers_03 import shared_is_land_card_8c729111 as _is_land_card
from .semantic_runtime_helpers_01 import shared_ensure_counters_dict_dac18e34 as _ensure_counters_dict
from .semantic_runtime_helpers_03 import shared_log_event_cf5fe302 as _log_event
from .semantic_runtime_helpers_02 import shared_remove_from_zone_list_70e942e6 as _remove_from_zone_list


# === p2_b2_26_runtime ===
# ---------------------------------------------------------------------------
# Constants & metadata
# ---------------------------------------------------------------------------

BEAST_NAME = "The Beast, Deathless Prince"
BEAST_ORACLE_ID = "ca187570-3634-4296-92b2-1fcd99d150e3"
BEAST_TEMPLATE_ID = "p2-b2-26-the-beast-combat-damage-owner-v1"
BEAST_CAPABILITY = "trigger.combat_damage_to_owner.untap_source_and_draw"
BEAST_UNTAP_OP = "p2_b2_26_beast_untap_source"
BEAST_UNTAP_HANDLER_ID = "p2.b2_26.beast_untap_source.v1"
BEAST_RUNTIME_DEPS: tuple[str, ...] = (
    "permanent.untap.effect",
    "zone.draw.library_to_hand",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
)

DALEK_NAME = "The Dalek Emperor"
DALEK_ORACLE_ID = "07799012-7051-400e-adde-b54b41b80c70"
DALEK_TEMPLATE_ID = "p2-b2-26-the-dalek-emperor-combat-villainous-choice-v1"
DALEK_CAPABILITY = "trigger.beginning_combat.villainous_choice_sacrifice_or_dalek_token"
DALEK_CHOICE_OP = "p2_b2_26_dalek_emperor_choice"
DALEK_SACRIFICE_OP = "p2_b2_26_dalek_emperor_sacrifice"
DALEK_CHOICE_HANDLER_ID = "choice.p2_b2_26.dalek_emperor_villainous.v1"
DALEK_SACRIFICE_HANDLER_ID = "choice.p2_b2_26.dalek_emperor_sacrifice.v1"
DALEK_TOKEN_NAME = "Dalek"
DALEK_RUNTIME_DEPS: tuple[str, ...] = (
    "choice.affected_player.fixed_sacrifice",
    "token.creation.fixed_definition",
    "zone.change.destination_replacement",
    "trigger.placement.apnap",
)

_DALEK_TOKEN_CHARACTERISTICS = FrozenMap({
    "type_line": "Token Artifact Creature — Dalek",
    "colors": ("B",),
    "power": "3",
    "toughness": "3",
    "keywords": ("Menace",),
})

P2_B2_26_CAPABILITIES: tuple[str, ...] = (
    BEAST_CAPABILITY,
    DALEK_CAPABILITY,
)

P2_B2_26_ORACLE_IDS: dict[str, str] = {
    BEAST_NAME: BEAST_ORACLE_ID,
    DALEK_NAME: DALEK_ORACLE_ID,
}

P2_B2_26_OPS: frozenset[str] = frozenset({
    BEAST_UNTAP_OP,
    DALEK_CHOICE_OP,
    DALEK_SACRIFICE_OP,
})


# ---------------------------------------------------------------------------
# Shared helper
# ---------------------------------------------------------------------------


def _require_resolving_item(sink: Any, stack_ref: str, actor: str, label: str) -> Any:
    item = next(
        (
            entry
            for entry in reversed(sink.state.stack)
            if entry.ref == stack_ref
            and entry.controller == actor
            and entry.context.get("currently_resolving") is True
        ),
        None,
    )
    if item is None:
        raise SemanticNodeError(f"{label} requires its current resolving stack item")
    return item


# ---------------------------------------------------------------------------
# 1. The Beast, Deathless Prince — untap self (honoring stun counters / LKI)
# ---------------------------------------------------------------------------


def bind_beast_untap_source(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind The Beast's untap step to the original resolving trigger incarnation."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("The Beast untap step requires its resolving triggered ability")
    if item.context.get("event") != "damage.dealt" or item.context.get("combat") is not True:
        raise ValueError("The Beast untap step requires a combat damage.dealt occurrence")
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    bound["_source_object_id"] = str(getattr(item, "source_object_id", None) or "")
    bound["_source_logical_object_id"] = str(
        item.context.get("source_logical_object_id") or ""
    )
    bound["_source_ref"] = str(getattr(item, "source_ref", None) or item.context.get("source") or "")
    bound["_stack_ref"] = item.ref
    return bound


@dataclass(frozen=True, slots=True)
class BeastUntapSourceIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("BeastUntapSourceIntent requires nonempty actor, stack_ref, and reason")


@dataclass(frozen=True, slots=True)
class BeastUntapSourceHandler:
    operation: str = BEAST_UNTAP_OP
    handler_id: str = BEAST_UNTAP_HANDLER_ID
    schema_version: int = 1
    family: str = "permanent.tap_state"
    rule_references: tuple[str, ...] = ("122.1d", "603.2", "701.26", "701.26b")
    capability_dependencies: tuple[str, ...] = BEAST_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Beast untap step requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        source_object_id = str(effect.get("_source_object_id") or getattr(context.source, "object_id", None) or "")
        logical_id = str(
            effect.get("_source_logical_object_id")
            or getattr(context.source, "logical_object_id", None)
            or ""
        )
        return IntentPlan(
            self.operation,
            self.handler_id,
            (
                BeastUntapSourceIntent(
                    actor=actor,
                    stack_ref=context.source.stack_ref,
                    source_object_id=source_object_id,
                    expected_logical_object_id=logical_id,
                    reason=context.default_reason,
                ),
            ),
        )


def execute_beast_untap_source_intent(sink: Any, intent: BeastUntapSourceIntent) -> dict[str, Any]:
    """Untap the original battlefield incarnation of The Beast, honoring stun counters.

    If The Beast left the battlefield, phased out, or changed incarnation (e.g., blinked)
    before resolution, this step is a clean no-op so the subsequent ``draw`` still executes
    (CR 608.2c / 609.3).
    """
    from ..tap_state import set_permanent_tapped

    _require_resolving_item(sink, intent.stack_ref, intent.actor, BEAST_NAME)
    if not intent.source_object_id or not intent.expected_logical_object_id:
        return {"untapped": False, "reason": "missing_source_identity"}
    card = sink.state.cards.get(intent.source_object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.logical_object_id != intent.expected_logical_object_id
    ):
        return {"untapped": False, "reason": "source_departed_or_phased_out"}
    before_tapped = bool(card.tapped)
    before_stun = int(card.counters.get("stun", 0))
    set_permanent_tapped(
        sink,
        card.ref,
        actor=intent.actor,
        tapped=False,
        reason=intent.reason,
        logical_object_id=intent.expected_logical_object_id,
        card=card,
    )
    after_tapped = bool(card.tapped)
    after_stun = int(card.counters.get("stun", 0))
    return {
        "card_ref": card.ref,
        "untapped": before_tapped and not after_tapped,
        "stun_removed": before_stun > after_stun,
    }


# ---------------------------------------------------------------------------
# 2. The Dalek Emperor — APNAP villainous choice (sacrifice or 3/3 Dalek)
# ---------------------------------------------------------------------------


def bind_dalek_emperor_choice(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind The Dalek Emperor's villainous choice step to its resolving combat trigger."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("The Dalek Emperor villainous choice requires its resolving triggered ability")
    if (
        raw_effect.get("op") == DALEK_CHOICE_OP
        and "order" not in raw_effect
        and (
            item.context.get("event") != "step.begin"
            or item.context.get("step") != "beginning_combat"
        )
    ):
        raise ValueError("The Dalek Emperor villainous choice requires a beginning_combat trigger")
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    bound["_stack_ref"] = item.ref
    if "order" in raw_effect and "current_player" in raw_effect:
        bound["player"] = raw_effect["current_player"]
    elif raw_effect.get("op") == DALEK_SACRIFICE_OP and raw_effect.get("opponent"):
        bound["player"] = raw_effect["opponent"]
    else:
        bound["player"] = item.controller
    return bound


@dataclass(frozen=True, slots=True)
class DalekEmperorSacrificeIntent:
    actor: str
    opponent: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.opponent,
                self.stack_ref,
                self.card_ref,
                self.expected_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("DalekEmperorSacrificeIntent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class DalekEmperorCreateTokenIntent:
    actor: str
    stack_ref: str
    opponent: str
    name: str
    characteristics: FrozenMap
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.opponent, self.name, self.reason)
        ):
            raise SemanticNodeError("DalekEmperorCreateTokenIntent requires nonempty identities")


def dalek_token_characteristics() -> FrozenMap:
    return _DALEK_TOKEN_CHARACTERISTICS


def execute_dalek_emperor_sacrifice_intent(
    sink: Any,
    intent: DalekEmperorSacrificeIntent,
) -> dict[str, Any]:
    """Sacrifice one chosen creature controlled by ``intent.opponent`` (CR 701.21)."""
    from ..zone_transition_model import sacrifice_transition_is_prohibited
    from ..zone_trigger_events import ZoneTransitionKind
    from .intents import ZoneMoveIntent

    _require_resolving_item(sink, intent.stack_ref, intent.actor, DALEK_NAME)
    if intent.opponent not in sink.active_seats:
        return {"sacrificed": False, "reason": "opponent_departed"}
    card = next(
        (candidate for candidate in sink.state.cards.values() if candidate.ref == intent.card_ref),
        None,
    )
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.controller != intent.opponent
        or card.logical_object_id != intent.expected_logical_object_id
    ):
        return {"sacrificed": False, "reason": "creature_unavailable"}
    if sacrifice_transition_is_prohibited(sink.state, card, ZoneTransitionKind.SACRIFICE):
        return {"sacrificed": False, "reason": "sacrifice_prohibited"}
    sink.move_object_intent(
        ZoneMoveIntent(
            actor=intent.opponent,
            object_ref=card.ref,
            expected_zones=("battlefield",),
            destination="graveyard",
            reason=intent.reason,
            controlled_only=True,
            optional_if_missing=True,
            expected_zone_change_counter=card.zone_change_counter,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
    )
    return {"sacrificed": True, "card_ref": card.ref, "opponent": intent.opponent}


def execute_dalek_emperor_create_token_intent(
    sink: Any,
    intent: DalekEmperorCreateTokenIntent,
) -> tuple[str, ...]:
    """Create a 3/3 black Dalek artifact creature token with menace under ``intent.actor``."""
    from ..token_creation import create_tokens

    _require_resolving_item(sink, intent.stack_ref, intent.actor, DALEK_NAME)
    created = create_tokens(
        sink,
        intent.actor,
        name=intent.name,
        quantity=1,
        tapped=False,
        characteristics=thaw_value(intent.characteristics),
        reason=intent.reason,
    )
    return tuple(created)


# ---------------------------------------------------------------------------
# Registries & dispatchers
# ---------------------------------------------------------------------------

P2_B2_26_HANDLERS: tuple[Any, ...] = (
    BeastUntapSourceHandler(),
)

P2_B2_26_INTENT_TYPES = (
    BeastUntapSourceIntent,
    DalekEmperorSacrificeIntent,
    DalekEmperorCreateTokenIntent,
)


def bind_p2_b2_26_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == BEAST_UNTAP_OP:
        return bind_beast_untap_source(host, item, raw_effect)
    if op in (DALEK_CHOICE_OP, DALEK_SACRIFICE_OP):
        return bind_dalek_emperor_choice(host, item, raw_effect)
    return None


def execute_p2_b2_26_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, BeastUntapSourceIntent):
        return intent.actor, execute_beast_untap_source_intent(sink, intent)
    if isinstance(intent, DalekEmperorSacrificeIntent):
        return intent.actor, execute_dalek_emperor_sacrifice_intent(sink, intent)
    if isinstance(intent, DalekEmperorCreateTokenIntent):
        return intent.actor, execute_dalek_emperor_create_token_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_26 intent {type(intent).__name__}")


# === p2_b5_18_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

UNSTABLE_EXPERIMENT_ORACLE_ID = "5b7bbc76-22cc-482e-8d65-34cff34c93c8"
UNSTABLE_EXPERIMENT_NAME = "Unstable Experiment"
UNSTABLE_EXPERIMENT_CAPABILITY = "spell.unstable_experiment.target_draw_optional_connive"
UNSTABLE_EXPERIMENT_TEMPLATE_ID = "p2-b5-18-unstable-experiment-v1"
UNSTABLE_EXPERIMENT_OP = "p2_b5_18_unstable_experiment"
UNSTABLE_EXPERIMENT_HANDLER_ID = "choice.p2_b5_18.unstable_experiment.v1"
UNSTABLE_EXPERIMENT_EVENT = "p2.b5_18.unstable_experiment.resolved"

WE_SAY_THEE_NAY_ORACLE_ID = "1abe8246-d2f9-407b-8c16-83da0a6b7de3"
WE_SAY_THEE_NAY_NAME = "We Say Thee Nay!"
WE_SAY_THEE_NAY_TEAMWORK_CAPABILITY = "cast.teamwork.tap_creatures_total_power_2"
WE_SAY_THEE_NAY_CAPABILITY = "spell.we_say_thee_nay.counter_unless_pay_2_or_4_teamwork"
WE_SAY_THEE_NAY_TEAMWORK_TEMPLATE_ID = "p2-b5-18-we-say-thee-nay-teamwork-v1"
WE_SAY_THEE_NAY_TEMPLATE_ID = "p2-b5-18-we-say-thee-nay-v1"
WE_SAY_THEE_NAY_OP = "p2_b5_18_we_say_thee_nay"
WE_SAY_THEE_NAY_TEAMWORK_OP = "p2_b5_18_we_say_thee_nay_teamwork"
WE_SAY_THEE_NAY_HANDLER_ID = "choice.p2_b5_18.we_say_thee_nay.v1"
WE_SAY_THEE_NAY_TEAMWORK_HANDLER_ID = "choice.p2_b5_18.we_say_thee_nay_teamwork.v1"
WE_SAY_THEE_NAY_TAX_OP = "p2_b5_18_we_say_thee_nay_tax"
WE_SAY_THEE_NAY_TAX_HANDLER_ID = "choice.p2_b5_18.we_say_thee_nay_tax.v1"
WE_SAY_THEE_NAY_EVENT = "p2.b5_18.we_say_thee_nay.resolved"

WE_SAY_THEE_NAY_TEAMWORK_THRESHOLD = 2
WE_SAY_THEE_NAY_BASE_TAX = 2
WE_SAY_THEE_NAY_TEAMWORK_TAX = 4

P2_B5_18_ORACLE_IDS: dict[str, str] = {
    UNSTABLE_EXPERIMENT_NAME: UNSTABLE_EXPERIMENT_ORACLE_ID,
    WE_SAY_THEE_NAY_NAME: WE_SAY_THEE_NAY_ORACLE_ID,
}

P2_B5_18_OPS: frozenset[str] = frozenset(
    {
        UNSTABLE_EXPERIMENT_OP,
        WE_SAY_THEE_NAY_OP,
        WE_SAY_THEE_NAY_TEAMWORK_OP,
        WE_SAY_THEE_NAY_TAX_OP,
    }
)

# Re-export so downstream code/tests can verify shared connive/teamwork reuse.
P2_B5_18_SHARED_CAPABILITIES: tuple[str, ...] = (CONNIVE_CAPABILITY,)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------













def _on_battlefield(card: Any) -> bool:
    return (
        str(getattr(card, "zone", "") or "").lower() == "battlefield"
        and not bool(getattr(card, "phased_out", False))
    )


















def _move_card_zone_fallback(
    state: Any,
    card: Any,
    destination: str,
    *,
    owner_seat: str | None = None,
) -> bool:
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_owner = _card_owner(card)
    old_ctrl = _card_controller(card)
    for seat_key in (old_owner, old_ctrl):
        pstate = players.get(seat_key)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict) and old_zone in zones and isinstance(zones[old_zone], list):
            _remove_from_zone_list(zones[old_zone], card)

    dst_seat = owner_seat or old_owner
    dst_pstate = players.get(dst_seat) or players.get(old_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.get(destination)
            if isinstance(dst_list, list):
                _remove_from_zone_list(dst_list, card)
                dst_list.append(oid)
    card.zone = destination
    return True


def _move_card_to_zone(sink: Any, card: Any, destination: str) -> bool:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(oid, destination)
        return True
    except Exception:
        pass
    return _move_card_zone_fallback(state, card, destination, owner_seat=_card_owner(card))


def _draw_one_card(sink: Any, seat: str) -> tuple[str | None, bool]:
    """Draw a single card from ``seat``'s library into their hand.

    Returns ``(drawn_ref, empty_library)``.
    """
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None, True
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None, True
    lib = zones.get("library")
    if not isinstance(lib, list) or not lib:
        return None, True
    top_id = str(lib[0])
    card = _card_by_object_id_or_ref(state, top_id)
    if card is None:
        lib.pop(0)
        hand = zones.get("hand")
        if isinstance(hand, list):
            hand.append(top_id)
        return top_id, False
    _move_card_to_zone(sink, card, "hand")
    return str(getattr(card, "ref", "") or top_id), False


def _discard_one_card(
    sink: Any,
    seat: str,
    discard_ref: str | None = None,
) -> tuple[Any | None, bool]:
    """Discard one card from ``seat``'s hand to their graveyard.

    Returns ``(card, is_nonland)``.
    """
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None, False
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None, False
    hand = zones.get("hand")
    if not isinstance(hand, list) or not hand:
        return None, False

    chosen_card = None
    if discard_ref:
        candidate = _card_by_object_id_or_ref(state, discard_ref)
        if candidate is not None:
            cid = str(getattr(candidate, "object_id", "") or "")
            cref = str(getattr(candidate, "ref", "") or "")
            if cid in hand or cref in hand:
                chosen_card = candidate
    if chosen_card is None:
        first_id = str(hand[0])
        chosen_card = _card_by_object_id_or_ref(state, first_id)

    if chosen_card is None:
        return None, False

    is_nonland = not _is_land_card(sink, chosen_card)
    _move_card_to_zone(sink, chosen_card, "graveyard")
    return chosen_card, is_nonland


def _effective_creature_power(host_or_query: Any, card: Any) -> int:
    if hasattr(host_or_query, "_numeric_stat"):
        try:
            return int(host_or_query._numeric_stat(card.object_id, "power"))
        except Exception:
            pass
    for attr in ("power",):
        raw = getattr(card, attr, None)
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return int(raw)
        if isinstance(raw, str) and raw.strip().lstrip("-").isdigit():
            return int(raw.strip())
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        raw = annotations.get("power")
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return int(raw)
        if isinstance(raw, str) and raw.strip().lstrip("-").isdigit():
            return int(raw.strip())
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        raw = getattr(rec, "power", None)
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return int(raw)
        if isinstance(raw, str) and raw.strip().lstrip("-").isdigit():
            return int(raw.strip())
    return 0


def _total_mana_available(pstate: Any) -> int:
    pool = getattr(pstate, "mana_pool", None)
    if isinstance(pool, Mapping):
        total = 0
        for v in pool.values():
            if isinstance(v, int) and not isinstance(v, bool) and v > 0:
                total += v
        return total
    return 0


def _spend_generic_mana(pstate: Any, amount: int) -> bool:
    if amount <= 0:
        return True
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    if _total_mana_available(pstate) < amount:
        return False
    remaining = amount
    # Spend colorless/generic first, then colored mana.
    order = ["C"] + [k for k in pool.keys() if k != "C"]
    for key in order:
        if remaining <= 0:
            break
        available = int(pool.get(key, 0) or 0)
        if available <= 0:
            continue
        take = min(available, remaining)
        pool[key] = available - take
        remaining -= take
    return remaining == 0


def build_teamwork_declaration(
    host_or_query: Any,
    seat: str,
    *,
    declared: bool,
    tap_refs: tuple[str, ...] = (),
    threshold: int = WE_SAY_THEE_NAY_TEAMWORK_THRESHOLD,
) -> Any:
    """Build a ``TeamworkDeclaration`` reusing the existing casting owner."""
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    if not declared:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    identities: list[FixedTapCostCandidate] = []
    for ref in tap_refs:
        card = _card_by_object_id_or_ref(host_or_query, ref)
        if card is None:
            raise SemanticNodeError(f"Teamwork creature not found: {ref}")
        oid = str(getattr(card, "object_id", "") or "")
        cref = str(getattr(card, "ref", "") or ref)
        loid = str(getattr(card, "logical_object_id", "") or oid)
        identities.append(FixedTapCostCandidate(oid, cref, loid))
    return TeamworkDeclaration(
        threshold=threshold,
        declared=True,
        identities=tuple(identities),
    )


def _validate_and_tap_teamwork(
    sink: Any,
    seat: str,
    source_card: Any | None,
    declaration: Any,
) -> tuple[str, ...]:
    if not declaration.declared:
        return ()
    selected = None
    if source_card is not None and hasattr(sink, "_effective_card_data"):
        try:
            selected = declaration.payment(sink, seat, source_card)
        except Exception:
            selected = None
    if selected is None:
        # Fallback validation matching TeamworkDeclaration.payment invariants.
        state = _resolve_state(sink)
        resolved = []
        seen_oids: set[str] = set()
        for ident in declaration.identities:
            card = _card_by_object_id_or_ref(state, ident.object_id)
            if card is None or not _on_battlefield(card):
                raise SemanticNodeError(f"Teamwork creature unavailable: {ident.object_ref}")
            if _card_controller(card) != seat:
                raise SemanticNodeError(f"Teamwork creature not controlled by {seat}: {ident.object_ref}")
            if bool(getattr(card, "tapped", False)):
                raise SemanticNodeError(f"Teamwork creature already tapped: {ident.object_ref}")
            if ident.object_id in seen_oids:
                raise SemanticNodeError(f"Teamwork creature repeated: {ident.object_ref}")
            if not _is_creature_card(sink, card):
                raise SemanticNodeError(f"Teamwork permanent is not a creature: {ident.object_ref}")
            seen_oids.add(ident.object_id)
            resolved.append(card)
        total_power = sum(_effective_creature_power(sink, c) for c in resolved)
        if total_power < declaration.threshold:
            raise SemanticNodeError(
                f"Insufficient total power for teamwork ({total_power} < {declaration.threshold})"
            )
        selected = tuple(resolved)

    tapped_refs: list[str] = []
    for card in selected:
        card.tapped = True
        tapped_refs.append(str(getattr(card, "ref", "") or getattr(card, "object_id", "")))
    return tuple(tapped_refs)


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_players_for_unstable_experiment(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return in-game player seats in APNAP order relative to ``actor``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    ordered = apnap_order(turn_order, actor) if turn_order else tuple(players.keys())
    result: list[str] = []
    for seat in ordered:
        pstate = players.get(seat)
        if pstate is None:
            continue
        if getattr(pstate, "in_game", True):
            result.append(str(seat))
    return tuple(result)


def legal_creatures_for_unstable_experiment(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of phased-in creatures controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_target_spells_on_stack(
    host_or_query: Any,
    *,
    exclude_stack_id: str | None = None,
    exclude_source_ref: str | None = None,
) -> tuple[str, ...]:
    """Return refs (or stack_ids) of spells currently on the stack."""
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or ()
    refs: list[str] = []
    for item in stack:
        kind = str(getattr(item, "kind", "") or "spell").lower()
        if kind and kind != "spell":
            continue
        sid = str(getattr(item, "stack_id", "") or "")
        ref = str(getattr(item, "ref", "") or sid)
        if exclude_stack_id and sid == exclude_stack_id:
            continue
        if exclude_source_ref and ref == exclude_source_ref:
            continue
        if ref:
            refs.append(ref)
    return tuple(refs)


def find_stack_spell_by_ref_or_id(
    host_or_query: Any,
    identifier: str | None,
) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or ()
    for item in stack:
        sid = str(getattr(item, "stack_id", "") or "")
        ref = str(getattr(item, "ref", "") or "")
        if identifier == ref or identifier == sid:
            return item
    return None


def we_say_thee_nay_tax(used_teamwork: bool) -> int:
    """Return {4} if cast using teamwork, else {2}."""
    return WE_SAY_THEE_NAY_TEAMWORK_TAX if used_teamwork else WE_SAY_THEE_NAY_BASE_TAX


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class UnstableExperimentIntent:
    actor: str
    source_ref: str
    target_player: str | None
    target_creature_ref: str | None
    discard_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class WeSayTheeNayTeamworkIntent:
    actor: str
    source_ref: str
    declared: bool
    tap_refs: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class WeSayTheeNayIntent:
    actor: str
    source_ref: str
    target_spell_ref: str | None
    used_teamwork: bool
    tax_paid: bool | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class WeSayTheeNayTaxIntent:
    actor: str
    source_ref: str
    target_spell_ref: str | None
    used_teamwork: bool
    tax_paid: bool
    turn_sequence: int


P2_B5_18_INTENT_TYPES = (
    UnstableExperimentIntent,
    WeSayTheeNayTeamworkIntent,
    WeSayTheeNayIntent,
    WeSayTheeNayTaxIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_18_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_18_OPS:
        return None
    if raw_effect.get("p2_b5_18_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_18_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_oid = str(
        bound.get("_source_object_id")
        or getattr(item, "source_object_id", "")
        or getattr(item, "card_object_id", "")
        or ""
    )
    source_ref = str(bound.get("_source_ref") or "")
    if source_oid and not source_ref:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    if source_ref:
        bound["_source_ref"] = source_ref
    if source_oid:
        bound["_source_object_id"] = source_oid

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == UNSTABLE_EXPERIMENT_OP:
            for key in ("target_player", "target_creature_ref", "discard_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == WE_SAY_THEE_NAY_TEAMWORK_OP:
            for key in ("declared", "tap_refs"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op in (WE_SAY_THEE_NAY_OP, WE_SAY_THEE_NAY_TAX_OP):
            for key in ("target_spell_ref", "used_teamwork", "tax_paid"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    targets = getattr(item, "targets", None)
    if targets:
        first_target = targets[0]
        if op == UNSTABLE_EXPERIMENT_OP and "target_player" not in bound and isinstance(first_target, str):
            bound["target_player"] = first_target
        if op in (WE_SAY_THEE_NAY_OP, WE_SAY_THEE_NAY_TAX_OP) and "target_spell_ref" not in bound and isinstance(first_target, str):
            bound["target_spell_ref"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_unstable_experiment(
    sink: Any,
    intent: UnstableExperimentIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    drawn_ref: str | None = None
    draw_empty = False

    if intent.target_player:
        drawn_ref, draw_empty = _draw_one_card(sink, intent.target_player)

    connived = False
    connive_drawn_ref: str | None = None
    connive_empty_draw = False
    discarded_ref: str | None = None
    discarded_nonland = False
    counter_added = False
    connive_reason: str | None = None
    connive_instruction: dict[str, Any] | None = None

    if not intent.target_creature_ref:
        connive_reason = "no_creature_targeted"
    else:
        creature = _card_by_ref(sink, intent.target_creature_ref)
        if (
            creature is None
            or not _on_battlefield(creature)
            or not _is_creature_card(sink, creature)
            or _card_controller(creature) != actor
        ):
            connive_reason = "illegal_or_missing_creature"
        else:
            spec = FixedConniveSpec(count=1)
            loid = str(getattr(creature, "logical_object_id", "") or getattr(creature, "object_id", ""))
            conniver = ConnivingObject(
                object_id=str(getattr(creature, "object_id", "")),
                logical_object_id=loid,
                ref=str(getattr(creature, "ref", "")),
                controller=actor,
            )
            connive_instruction = connive_effect(
                spec,
                card=conniver.ref,
                player=conniver.controller,
            )
            connived = True
            connive_drawn_ref, connive_empty_draw = _draw_one_card(sink, conniver.controller)
            discarded_card, is_nonland = _discard_one_card(
                sink,
                conniver.controller,
                discard_ref=intent.discard_ref,
            )
            if discarded_card is not None:
                discarded_ref = str(getattr(discarded_card, "ref", "") or "")
                discarded_nonland = is_nonland
                if is_nonland:
                    counters = _ensure_counters_dict(creature)
                    counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
                    counter_added = True

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_player": intent.target_player,
        "drawn_ref": drawn_ref,
        "draw_empty_library": draw_empty,
        "target_creature_ref": intent.target_creature_ref,
        "connived": connived,
        "connive_drawn_ref": connive_drawn_ref,
        "connive_empty_draw": connive_empty_draw,
        "discarded_ref": discarded_ref,
        "discarded_nonland": discarded_nonland,
        "counter_added": counter_added,
        "turn_sequence": intent.turn_sequence,
    }
    if connive_reason is not None:
        details["connive_reason"] = connive_reason
    if connive_instruction is not None:
        details["connive_instruction"] = connive_instruction

    _log_event(
        sink,
        actor,
        UNSTABLE_EXPERIMENT_EVENT,
        (
            f"{UNSTABLE_EXPERIMENT_NAME}: {intent.target_player} drew "
            f"{drawn_ref or 'nothing'}; connived={connived}, counter_added={counter_added}"
        ),
        details,
    )
    return actor, details


def _execute_we_say_thee_nay_teamwork(
    sink: Any,
    intent: WeSayTheeNayTeamworkIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    declaration = build_teamwork_declaration(
        sink,
        actor,
        declared=intent.declared,
        tap_refs=intent.tap_refs,
        threshold=WE_SAY_THEE_NAY_TEAMWORK_THRESHOLD,
    )
    tapped_refs = _validate_and_tap_teamwork(sink, actor, source_card, declaration)
    details = {
        "source_ref": intent.source_ref,
        "declared": declaration.declared,
        "threshold": declaration.threshold,
        "tapped_refs": list(tapped_refs),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        WE_SAY_THEE_NAY_EVENT,
        f"{WE_SAY_THEE_NAY_NAME}: teamwork declared={declaration.declared}, tapped={list(tapped_refs)}",
        details,
    )
    return actor, details


def _resolve_counter_unless_pay(
    sink: Any,
    *,
    actor: str,
    source_ref: str,
    target_spell_ref: str | None,
    used_teamwork: bool,
    tax_paid: bool | None,
    turn_sequence: int,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tax = we_say_thee_nay_tax(used_teamwork)
    target_item = find_stack_spell_by_ref_or_id(state, target_spell_ref)

    if target_item is None:
        details = {
            "source_ref": source_ref,
            "target_spell_ref": target_spell_ref,
            "used_teamwork": used_teamwork,
            "tax": tax,
            "tax_paid": False,
            "countered": False,
            "reason": "illegal_or_missing_spell_target",
            "turn_sequence": turn_sequence,
        }
        _log_event(
            sink,
            actor,
            WE_SAY_THEE_NAY_EVENT,
            f"{WE_SAY_THEE_NAY_NAME}: target spell {target_spell_ref} no longer on stack",
            details,
        )
        return actor, details

    spell_controller = str(getattr(target_item, "controller", "") or "")
    players = getattr(state, "players", None) or {}
    ctrl_pstate = players.get(spell_controller)

    paid = False
    if tax_paid is True:
        if ctrl_pstate is not None and isinstance(getattr(ctrl_pstate, "mana_pool", None), dict):
            paid = _spend_generic_mana(ctrl_pstate, tax)
        else:
            paid = True
    elif tax_paid is False:
        paid = False
    else:
        paid = False

    countered = False
    if not paid:
        stack = getattr(state, "stack", None)
        if isinstance(stack, list):
            try:
                stack.remove(target_item)
            except ValueError:
                target_sid = str(getattr(target_item, "stack_id", "") or "")
                stack[:] = [
                    entry for entry in stack
                    if str(getattr(entry, "stack_id", "") or "") != target_sid
                ]
        card_oid = getattr(target_item, "card_object_id", None) or getattr(target_item, "source_object_id", None)
        if card_oid:
            card = _card_by_object_id_or_ref(state, str(card_oid))
            if card is not None and not bool(getattr(target_item, "is_copy", False)):
                _move_card_to_zone(sink, card, "graveyard")
        countered = True

    details = {
        "source_ref": source_ref,
        "target_spell_ref": target_spell_ref,
        "spell_controller": spell_controller,
        "used_teamwork": used_teamwork,
        "tax": tax,
        "tax_paid": paid,
        "countered": countered,
        "turn_sequence": turn_sequence,
    }
    _log_event(
        sink,
        actor,
        WE_SAY_THEE_NAY_EVENT,
        (
            f"{WE_SAY_THEE_NAY_NAME}: target {target_spell_ref} tax={{{tax}}} "
            f"(teamwork={used_teamwork}), paid={paid}, countered={countered}"
        ),
        details,
    )
    return actor, details


def _execute_we_say_thee_nay(
    sink: Any,
    intent: WeSayTheeNayIntent,
) -> tuple[str, dict[str, Any]]:
    return _resolve_counter_unless_pay(
        sink,
        actor=intent.actor,
        source_ref=intent.source_ref,
        target_spell_ref=intent.target_spell_ref,
        used_teamwork=intent.used_teamwork,
        tax_paid=intent.tax_paid,
        turn_sequence=intent.turn_sequence,
    )


def _execute_we_say_thee_nay_tax(
    sink: Any,
    intent: WeSayTheeNayTaxIntent,
) -> tuple[str, dict[str, Any]]:
    return _resolve_counter_unless_pay(
        sink,
        actor=intent.actor,
        source_ref=intent.source_ref,
        target_spell_ref=intent.target_spell_ref,
        used_teamwork=intent.used_teamwork,
        tax_paid=intent.tax_paid,
        turn_sequence=intent.turn_sequence,
    )


def execute_p2_b5_18_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, UnstableExperimentIntent):
        return _execute_unstable_experiment(sink, intent)
    if isinstance(intent, WeSayTheeNayTeamworkIntent):
        return _execute_we_say_thee_nay_teamwork(sink, intent)
    if isinstance(intent, WeSayTheeNayIntent):
        return _execute_we_say_thee_nay(sink, intent)
    if isinstance(intent, WeSayTheeNayTaxIntent):
        return _execute_we_say_thee_nay_tax(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_18 intent: {type(intent).__name__}")


__all__ = [
    "BEAST_CAPABILITY",
    "BEAST_NAME",
    "BEAST_ORACLE_ID",
    "BEAST_RUNTIME_DEPS",
    "BEAST_TEMPLATE_ID",
    "BEAST_UNTAP_HANDLER_ID",
    "BEAST_UNTAP_OP",
    "BeastUntapSourceHandler",
    "BeastUntapSourceIntent",
    "DALEK_CAPABILITY",
    "DALEK_CHOICE_HANDLER_ID",
    "DALEK_CHOICE_OP",
    "DALEK_NAME",
    "DALEK_ORACLE_ID",
    "DALEK_RUNTIME_DEPS",
    "DALEK_SACRIFICE_HANDLER_ID",
    "DALEK_SACRIFICE_OP",
    "DALEK_TEMPLATE_ID",
    "DALEK_TOKEN_NAME",
    "DalekEmperorCreateTokenIntent",
    "DalekEmperorSacrificeIntent",
    "P2_B2_26_CAPABILITIES",
    "P2_B2_26_HANDLERS",
    "P2_B2_26_INTENT_TYPES",
    "P2_B2_26_OPS",
    "P2_B2_26_ORACLE_IDS",
    "bind_beast_untap_source",
    "bind_dalek_emperor_choice",
    "bind_p2_b2_26_effect",
    "dalek_token_characteristics",
    "execute_beast_untap_source_intent",
    "execute_dalek_emperor_create_token_intent",
    "execute_dalek_emperor_sacrifice_intent",
    "execute_p2_b2_26_intent",
]
