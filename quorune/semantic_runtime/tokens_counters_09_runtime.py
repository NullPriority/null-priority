"""Consolidated P2 Stage B runtime module: tokens_counters_09_runtime.

Bundles: p2_b1_17_runtime, p2_b5_32_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import (
    ReadOnlyHandlerContext,
    SemanticNodeError,
    shared_bind_versioned_actor_source,
    shared_resolve_state_cards,
)

def _bind_actor_source_optional_ids(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Copy an effect and conditionally bind ``_source_ref`` and ``_source_object_id``."""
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
    return bound

from .intents import IntentPlan, PlacePlayerCountersIntent, ZoneMoveIntent
from .context import SemanticNodeError
from .state_access import resolve_state as _resolve_state
from .state_access import current_turn_sequence as _current_turn_sequence
from .card_lookup import card_by_ref as _card_by_ref
from .card_lookup import card_by_object_id_or_ref as _card_by_object_id_or_ref
from .state_access import card_controller as _card_controller
from .state_access import card_owner as _card_owner
from .state_access import on_battlefield as _on_battlefield
from .card_type_queries import is_creature_card_or_flag as _is_creature_card
from .state_mutators import ensure_annotations_list as _ensure_annotations_list
from .state_mutators import ensure_stats_list as _ensure_stats_list
def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    counters = {}
    setattr(card, "counters", counters)
    return counters
from .event_logging import log_event_raw_active as _log_event
from .stack_item_queries import require_current_resolving_item as _require_current_resolving_item
from .zone_move_intent import shared_move_card_to_zone


# === p2_b1_17_runtime ===
# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

NUKA_NUKE_ORACLE_ID = "7fb88a5d-9b72-4da9-ade4-d09cadd7e1cb"
NUKA_NUKE_NAME = "Nuka-Nuke Launcher"
from ..rad_counter_model import (
    ARM_CAST_RAD as NUKA_NUKE_ARM_OP,
    CAST_RAD_DEPENDENCIES as NUKA_NUKE_RUNTIME_DEPS,
    EQUIPPED_CAST_RAD as NUKA_NUKE_CAPABILITY,
    GRANT_CAST_RAD as NUKA_NUKE_GRANT_OP,
)

NUKA_NUKE_ARM_HANDLER_ID = "p2.b1.17.nuka-nuke-arm-rad-watch.v1"
NUKA_NUKE_ARM_TEMPLATE_ID = "p2-b1-17-nuka-nuke-arm-rad-watch-v1"
NUKA_NUKE_GRANT_HANDLER_ID = "p2.b1.17.nuka-nuke-grant-rad.v1"
NUKA_RAD_WATCH_FIELD = "p2_b1_17_nuka_rad_watch"
NUKA_RAD_WATCH_LABEL = "Defending player gets two rad counters whenever they cast a spell"

PRE_WAR_ORACLE_ID = "c5782f70-05c6-4df9-812d-7ecbe2dbaaff"
PRE_WAR_NAME = "Pre-War Formalwear"
PRE_WAR_CAPABILITY = "trigger.etb.reanimate_creature_mv3_and_attach_self"
PRE_WAR_ETB_OP = "p2_b1_17_pre_war_etb_reanimate_attach"
PRE_WAR_ETB_HANDLER_ID = "p2.b1.17.pre-war-etb-reanimate-attach.v1"
PRE_WAR_ETB_TEMPLATE_ID = "p2-b1-17-pre-war-etb-reanimate-attach-v1"
PRE_WAR_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
)

T45_ORACLE_ID = "370aced9-d8bc-4abe-b648-4c62b5aee5ba"
T45_NAME = "T-45 Power Armor"
from ..rules.attachment_action_capability_shapes import (
    EQUIPPED_UPKEEP_DEPENDENCIES as T45_RUNTIME_DEPS,
    EQUIPPED_UPKEEP_PAYMENT as T45_CAPABILITY,
    PAY_ENERGY_TO_UNTAP as T45_UPKEEP_OP,
)

T45_UPKEEP_HANDLER_ID = "choice.p2-b1-17.t45-upkeep-pay-energy.v1"
T45_UPKEEP_TEMPLATE_ID = "p2-b1-17-t45-upkeep-pay-energy-v1"
T45_KEYWORD_CHOICES: tuple[str, ...] = ("menace", "trample", "lifelink")

P2_B1_17_CAPABILITIES: tuple[str, ...] = (
    NUKA_NUKE_CAPABILITY,
    PRE_WAR_CAPABILITY,
    T45_CAPABILITY,
)

P2_B1_17_OPS: frozenset[str] = frozenset(
    {
        NUKA_NUKE_ARM_OP,
        NUKA_NUKE_GRANT_OP,
        PRE_WAR_ETB_OP,
        T45_UPKEEP_OP,
    }
)


def _mana_value_as_float(raw: Any) -> float | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    return None


def _require_resolving_trigger(item: Any, *, label: str) -> None:
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError(f"{label} requires a resolving triggered ability")


# ---------------------------------------------------------------------------
# Occurrence binders (invoked from stack_effect_binding.py)
# ---------------------------------------------------------------------------


def equipped_attack_defender(host, item):
    """Follow the attacker's own current or last combat edge (CR 508.5, 508.7)."""
    from ..attachment_references import AttachmentReferenceKind, SourceAttachmentSnapshot
    from ..combat_relationship_state import consistent_attack_recipient, current_attacker, sealed_attack_recipient

    context = item.context
    snapshot = SourceAttachmentSnapshot.from_dict(context.get("source_attachment_snapshot"))
    attacker = snapshot.attached_object
    if (snapshot.relation is not AttachmentReferenceKind.EQUIPPED
            or snapshot.source.object_id != item.source_object_id
            or snapshot.source.logical_object_id != context.get("source_logical_object_id")
            or attacker is None or attacker.reference != context.get("card")):
        raise ValueError("Attack trigger lost its original equipment or attacker identity")
    combat = host.state.combat
    oid = attacker.object_id
    card = host.state.cards.get(oid)
    previous = combat.last_attacks.get(oid)
    if card is not None and card.logical_object_id == attacker.logical_object_id and current_attacker(combat, card):
        edge = combat.attack_target_context.get(oid)
        if not sealed_attack_recipient(host, oid, card.attacking, edge):
            raise ValueError("Current attack recipient is inconsistent")
        player = edge["defending_player"]
    elif previous is not None and previous.get("attacker") == attacker.logical_object_id:
        if not consistent_attack_recipient(oid, previous.get("target"), previous):
            raise ValueError("Last attack recipient is inconsistent")
        player = previous["defending_player"]
    else:
        # Combat may have ended. Never adopt a new incarnation's assignment.
        player = context.get("defending_player")
    if type(player) is not str or player not in host.state.players:
        raise ValueError("Unknown defending player")
    return player


def bind_nuka_nuke_arm(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Nuka-Nuke Launcher's resolving attack trigger to the defending player."""
    _require_resolving_trigger(item, label="Nuka-Nuke Launcher attack trigger")
    if item.context.get("event") != "creature.attacks":
        raise ValueError("Nuka-Nuke Launcher trigger requires a creature.attacks occurrence")
    defending_player = equipped_attack_defender(host, item)
    rad_amount = raw_effect.get("rad_amount")
    if type(rad_amount) is not int or rad_amount != 2:
        raise ValueError("Nuka-Nuke Launcher rad_amount must be 2")
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    bound["_defending_player"] = defending_player.strip()
    bound["_source_object_id"] = item.source_object_id
    bound["_source_logical_object_id"] = item.context.get("source_logical_object_id")
    bound["rad_amount"] = rad_amount
    return bound


def bind_nuka_nuke_grant(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Nuka-Nuke Launcher's delayed spell.cast rad trigger resolution."""
    del host
    _require_resolving_trigger(item, label="Nuka-Nuke Launcher delayed rad trigger")
    watched_player = raw_effect.get("_watched_player")
    rad_amount = raw_effect.get("rad_amount")
    if (item.context.get("event") != "spell.cast" or not item.context.get("delayed_trigger_ref")
            or not item.source_object_id or not item.context.get("source_logical_object_id")
            or watched_player != item.context.get("watched_cast_controller")
            or type(raw_effect.get("p2_b1_17_version")) is not int or raw_effect["p2_b1_17_version"] != 1):
        raise ValueError("Rad grant requires its original delayed spell-cast occurrence")
    if not isinstance(watched_player, str) or not watched_player.strip():
        raise ValueError("Nuka-Nuke Launcher delayed rad trigger requires a watched player")
    if type(rad_amount) is not int or rad_amount != 2:
        raise ValueError("Nuka-Nuke Launcher delayed rad trigger requires rad_amount == 2")
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    bound["_watched_player"] = watched_player.strip()
    bound["rad_amount"] = rad_amount
    return bound


def bind_pre_war_etb(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Pre-War Formalwear's ETB trigger to its source Equipment and targeted graveyard card."""
    _require_resolving_trigger(item, label="Pre-War Formalwear ETB trigger")
    if item.context.get("event") != "permanent.enter.self":
        raise ValueError("Pre-War Formalwear trigger requires a permanent.enter.self occurrence")
    source_object_id = item.source_object_id
    source_logical_object_id = item.context.get("source_logical_object_id")
    if not isinstance(source_logical_object_id, str) or not source_logical_object_id:
        source_card = host.state.cards.get(source_object_id) if isinstance(source_object_id, str) else None
        if source_card is not None:
            source_logical_object_id = source_card.logical_object_id
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    bound["_source_object_id"] = source_object_id if isinstance(source_object_id, str) else ""
    bound["_source_logical_object_id"] = (
        source_logical_object_id if isinstance(source_logical_object_id, str) else ""
    )
    target_ref = item.targets[0] if item.targets else None
    bound["_target_ref"] = target_ref if isinstance(target_ref, str) and target_ref else None
    target_object_id = None
    target_logical_object_id = None
    if bound["_target_ref"] is not None:
        target_card = next(
            (card for card in host.state.cards.values() if card.ref == bound["_target_ref"]),
            None,
        )
        if target_card is not None:
            target_object_id = target_card.object_id
            target_logical_object_id = target_card.logical_object_id
    bound["_target_object_id"] = target_object_id
    bound["_target_logical_object_id"] = target_logical_object_id
    return bound


def _equipped_recipient(host, item):
    from ..attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec
    from .value_references import _resolve_attachment_reference

    spec = AttachmentReferenceSpec(AttachmentReferenceKind.EQUIPPED, "creature", schema_version=2)
    return _resolve_attachment_reference(host, spec.to_dict(), item)


def bind_t45_upkeep(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Lock the live or last equipped creature only as payment is offered."""
    _require_resolving_trigger(item, label="T-45 Power Armor upkeep trigger")
    if (item.context.get("event") != "step.begin" or item.context.get("step") != "upkeep"
            or item.context.get("player") != item.controller):
        raise ValueError("Payment requires the Equipment controller's upkeep")
    return {
        "op": T45_UPKEEP_OP,
        "p2_b1_17_version": 1,
        "player": item.controller,
        "source_object_id": item.source_object_id,
        "source_logical_object_id": item.context.get("source_logical_object_id"),
        "equipped_ref": _equipped_recipient(host, item),
    }

# ---------------------------------------------------------------------------
# 1. Nuka-Nuke Launcher — delayed spell.cast rad trigger & expiry
# ---------------------------------------------------------------------------


def validate_nuka_rad_watch_trigger(trigger: Any) -> None:
    cond = trigger.condition
    if (
        trigger.event_kind != "spell.cast"
        or trigger.once is not False
        or not isinstance(cond, Mapping)
        or set(cond) != {NUKA_RAD_WATCH_FIELD, "watched_player", "rad_amount", "armed_turn_sequence"}
        or type(cond.get(NUKA_RAD_WATCH_FIELD)) is not int
        or cond[NUKA_RAD_WATCH_FIELD] != 1
        or type(cond.get("rad_amount")) is not int
        or cond["rad_amount"] != 2
        or type(cond.get("watched_player")) is not str
        or not cond["watched_player"]
        or type(cond.get("armed_turn_sequence")) is not int
        or cond["armed_turn_sequence"] < 0
    ):
        raise ValueError("Nuka-Nuke Launcher delayed rad trigger has an invalid scope")


def nuka_rad_watch_matches(trigger: Any, context: Mapping[str, Any]) -> bool:
    from ..rules.spell_cast_events import SpellCastEvent

    validate_nuka_rad_watch_trigger(trigger)
    cast = SpellCastEvent.from_context(context)
    return cast.controller == trigger.condition["watched_player"]


def bind_nuka_rad_watch_occurrence(host: Any, trigger: Any, item: Any, context: Mapping[str, Any]) -> None:
    del host
    if not nuka_rad_watch_matches(trigger, context):
        raise ValueError("Nuka-Nuke Launcher delayed rad trigger requires a spell cast by the watched player")
    item.context["watched_cast_controller"] = trigger.condition["watched_player"]
    item.context["dynamic_effects"] = [
        {
            "op": NUKA_NUKE_GRANT_OP,
            "p2_b1_17_version": 1,
            "_watched_player": trigger.condition["watched_player"],
            "rad_amount": trigger.condition["rad_amount"],
        }
    ]


def expire_nuka_nuke_rad_triggers(host: Any, *, active_player: str) -> None:
    """Expire Nuka-Nuke Launcher watches at the end of the defending player's next turn."""
    from ..rules.team_combat import TeamCombat

    for trigger in host.state.delayed_triggers:
        if not trigger.active or trigger.event_kind != "spell.cast":
            continue
        cond = trigger.condition
        if not isinstance(cond, Mapping) or cond.get(NUKA_RAD_WATCH_FIELD) != 1:
            continue
        validate_nuka_rad_watch_trigger(trigger)
        if (host.state.turn_sequence > cond["armed_turn_sequence"]
                and cond["watched_player"] in TeamCombat.turn_members(host.state, active_player)):
            trigger.active = False


@dataclass(frozen=True, slots=True)
class NukaNukeArmRadWatchIntent:
    actor: str
    stack_ref: str
    defending_player: str
    rad_amount: int
    source_object_id: str | None
    source_logical_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("stack_ref", self.stack_ref),
            ("defending_player", self.defending_player),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"Nuka-Nuke arm intent requires nonempty {label}")
        if type(self.rad_amount) is not int or self.rad_amount != 2:
            raise SemanticNodeError("Nuka-Nuke arm intent requires rad_amount == 2")


@dataclass(frozen=True, slots=True)
class NukaNukeArmRadWatchHandler:
    operation: str = NUKA_NUKE_ARM_OP
    handler_id: str = NUKA_NUKE_ARM_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.delayed"
    rule_references: tuple[str, ...] = ("122.1", "508.5", "508.7a", "603.7", "729.1")
    capability_dependencies: tuple[str, ...] = NUKA_NUKE_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Nuka-Nuke Launcher requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        defending_player = effect.get("_defending_player")
        rad_amount = effect.get("rad_amount", 2)
        if type(defending_player) is not str or not defending_player:
            raise SemanticNodeError("Nuka-Nuke Launcher requires a bound defending player")
        if type(rad_amount) is not int or rad_amount != 2:
            raise SemanticNodeError("Nuka-Nuke Launcher requires rad_amount == 2")
        source_obj = effect.get("_source_object_id")
        source_lid = effect.get("_source_logical_object_id")
        intent = NukaNukeArmRadWatchIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            defending_player=defending_player,
            rad_amount=rad_amount,
            source_object_id=source_obj if isinstance(source_obj, str) and source_obj else None,
            source_logical_object_id=source_lid if isinstance(source_lid, str) and source_lid else None,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_nuka_nuke_arm_intent(sink: Any, intent: NukaNukeArmRadWatchIntent) -> str | None:
    from ..trigger_processing import schedule_delayed_trigger

    item = _require_current_resolving_item(
        sink, intent, 'Nuka-Nuke Launcher requires its current resolving stack trigger'
    )
    if intent.defending_player not in sink.active_seats:
        return None
    source_obj = intent.source_object_id
    source_lid = intent.source_logical_object_id
    if (not source_obj or not source_lid or item.source_object_id != source_obj
            or item.context.get("source_logical_object_id") != source_lid):
        raise SemanticNodeError("Attachment watch lost its original source identity")
    trigger = schedule_delayed_trigger(
        sink,
        controller=intent.actor,
        label=NUKA_RAD_WATCH_LABEL,
        event_kind="spell.cast",
        condition={
            NUKA_RAD_WATCH_FIELD: 1,
            "watched_player": intent.defending_player,
            "rad_amount": intent.rad_amount,
            "armed_turn_sequence": sink.state.turn_sequence,
        },
        stack_template={},
        source_object_id=source_obj,
        source_logical_object_id=source_lid,
        once=False,
        expires_turn_sequence=None,
    )
    return trigger.ref


@dataclass(frozen=True, slots=True)
class NukaNukeGrantRadIntent:
    actor: str
    stack_ref: str
    watched_player: str
    rad_amount: int
    reason: str
    replacement_selections: tuple = ()

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("stack_ref", self.stack_ref),
            ("watched_player", self.watched_player),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"Nuka-Nuke grant rad intent requires nonempty {label}")
        if type(self.rad_amount) is not int or self.rad_amount != 2:
            raise SemanticNodeError("Nuka-Nuke grant rad intent requires rad_amount == 2")


@dataclass(frozen=True, slots=True)
class NukaNukeGrantRadHandler:
    operation: str = NUKA_NUKE_GRANT_OP
    handler_id: str = NUKA_NUKE_GRANT_HANDLER_ID
    schema_version: int = 1
    family: str = "counter.player"
    rule_references: tuple[str, ...] = ("122.1", "603.7", "729.1")
    capability_dependencies: tuple[str, ...] = NUKA_NUKE_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Nuka-Nuke delayed rad trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        watched_player = effect.get("_watched_player")
        rad_amount = effect.get("rad_amount", 2)
        if type(watched_player) is not str or not watched_player:
            raise SemanticNodeError("Nuka-Nuke delayed rad trigger requires a watched player")
        if type(rad_amount) is not int or rad_amount != 2:
            raise SemanticNodeError("Nuka-Nuke delayed rad trigger requires rad_amount == 2")
        intent = NukaNukeGrantRadIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            watched_player=watched_player,
            rad_amount=rad_amount,
            reason=context.default_reason,
            replacement_selections=tuple(effect.get("_replacement_selections", ())),
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_nuka_nuke_grant_intent(sink: Any, intent: NukaNukeGrantRadIntent) -> dict[str, Any] | None:
    item = _require_current_resolving_item(
        sink, intent, 'Nuka-Nuke delayed rad trigger requires its current resolving stack item'
    )
    player = sink.state.players.get(intent.watched_player)
    if player is None or not getattr(player, "in_game", True):
        return None
    sink.place_player_counters_intent(
        PlacePlayerCountersIntent(
            actor=intent.actor,
            player_ids=(intent.watched_player,),
            counter_name="rad",
            amount=intent.rad_amount,
            reason=intent.reason,
            source_ref=intent.stack_ref,
            replacement_selections=intent.replacement_selections,
        )
    )
    return {"player": intent.watched_player, "rad_gained": intent.rad_amount}


# ---------------------------------------------------------------------------
# 2. Pre-War Formalwear — ETB reanimate MV<=3 creature + attach self
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PreWarFormalwearEtbIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    target_ref: str | None
    target_object_id: str | None
    target_logical_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("stack_ref", self.stack_ref),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"Pre-War Formalwear intent requires nonempty {label}")


@dataclass(frozen=True, slots=True)
class PreWarFormalwearEtbHandler:
    operation: str = PRE_WAR_ETB_OP
    handler_id: str = PRE_WAR_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "attachment.equip"
    rule_references: tuple[str, ...] = ("301.5", "603.2", "608.2b", "701.3b")
    capability_dependencies: tuple[str, ...] = PRE_WAR_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Pre-War Formalwear requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        intent = PreWarFormalwearEtbIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            target_ref=effect.get("_target_ref") if isinstance(effect.get("_target_ref"), str) else None,
            target_object_id=(
                effect.get("_target_object_id") if isinstance(effect.get("_target_object_id"), str) else None
            ),
            target_logical_object_id=(
                effect.get("_target_logical_object_id")
                if isinstance(effect.get("_target_logical_object_id"), str)
                else None
            ),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_pre_war_etb_intent(sink: Any, intent: PreWarFormalwearEtbIntent) -> dict[str, Any] | None:
    """Reanimate targeted MV<=3 creature from controller's graveyard and attach this Equipment if legal."""
    from ..attachments import (
        artifact_recipient_types,
        attach_objects,
        attachment_source_allowed,
        renew_attachment_stickers,
    )
    from ..aura.runtime import _protection_allows_attachment

    item = _require_current_resolving_item(
        sink, intent, 'Pre-War Formalwear requires its current resolving stack trigger'
    )

    if not intent.target_ref or not intent.target_object_id or not intent.target_logical_object_id:
        return None
    card = sink.state.cards.get(intent.target_object_id)
    if (
        card is None
        or card.zone != "graveyard"
        or card.owner != intent.actor
        or card.ref != intent.target_ref
        or card.logical_object_id != intent.target_logical_object_id
    ):
        return None
    card_data = sink._effective_card_data(card)
    card_types, _, _ = sink._type_parts(str(card_data.get("type_line") or ""))
    mv = _mana_value_as_float(card_data.get("mana_value"))
    if "creature" not in card_types or mv is None or mv > 3.0:
        return None

    zone_intent = ZoneMoveIntent(
        actor=intent.actor,
        object_ref=card.ref,
        expected_zones=("graveyard",),
        destination="battlefield",
        reason=intent.reason,
        new_controller=intent.actor,
        tapped_policy="untapped",
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
    )
    sink.move_object_intent(zone_intent)

    returned = sink.state.cards.get(intent.target_object_id)
    if returned is None or returned.zone != "battlefield":
        returned = next(
            (
                candidate
                for candidate in sink.state.cards.values()
                if candidate.zone == "battlefield" and candidate.ref == intent.target_ref
            ),
            None,
        )
    if returned is None:
        return {"reanimated": None, "attached": False}

    attached = False
    source = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    if (
        source is not None
        and source.zone == "battlefield"
        and not source.phased_out
        and (
            not intent.source_logical_object_id
            or source.logical_object_id == intent.source_logical_object_id
        )
        and not returned.phased_out
        and source.object_id != returned.object_id
    ):
        source_types, source_subtypes, _ = sink._type_parts(
            str(sink._effective_card_data(source).get("type_line") or "")
        )
        returned_types, _, _ = sink._type_parts(
            str(sink._effective_card_data(returned).get("type_line") or "")
        )
        # Scryfall 2024-03-08: if Pre-War Formalwear can't be attached to the
        # returned permanent (e.g. not currently a creature), it remains unattached.
        if (
            attachment_source_allowed(source_types, source_subtypes, enchanting=False)
            and "creature" in returned_types
            and artifact_recipient_types(source_subtypes).issubset(returned_types)
            and _protection_allows_attachment(sink, source, returned, controller=source.controller)
        ):
            transition = attach_objects(
                sink.state.cards,
                source,
                returned,
                source_timestamp=sink._next_zone_timestamp(),
                players=sink.state.players,
            )
            renew_attachment_stickers(sink, source, transition)
            attached = True
    return {"reanimated": returned.ref, "attached": attached}


# ---------------------------------------------------------------------------
# 3. T-45 Power Armor — upkeep optional pay {E}, untap equipped, keyword counter
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class T45UpkeepPayAndCounterIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    counter_kind: str
    equipped_ref: str | None
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("stack_ref", self.stack_ref),
            ("source_object_id", self.source_object_id),
            ("source_logical_object_id", self.source_logical_object_id),
            ("counter_kind", self.counter_kind),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"T-45 Power Armor intent requires nonempty {label}")
        if self.counter_kind not in T45_KEYWORD_CHOICES:
            raise SemanticNodeError(f"T-45 Power Armor counter must be one of {T45_KEYWORD_CHOICES}")


def execute_t45_upkeep_intent(sink: Any, intent: T45UpkeepPayAndCounterIntent) -> dict[str, Any] | None:
    """Pay and untap once. The counter follows through ordinary stack resolution."""
    from ..energy_payment import execute_energy_payment
    from ..tap_state import set_permanent_tapped
    from .energy_payment import PayEnergyIntent

    item = _require_current_resolving_item(
        sink, intent, 'T-45 Power Armor requires its current resolving stack trigger'
    )
    if (item.source_object_id != intent.source_object_id
            or item.context.get("source_logical_object_id") != intent.source_logical_object_id
            or _equipped_recipient(sink, item) != intent.equipped_ref):
        raise SemanticNodeError("Equipment payment has a stale source or recipient")
    player = sink.state.players.get(intent.actor)
    if player is None or player.energy < 1:
        raise SemanticNodeError("Insufficient energy for the chosen Equipment effect")
    execute_energy_payment(
        sink,
        PayEnergyIntent(
            actor=intent.actor,
            player=intent.actor,
            amount=1,
            reason=intent.reason,
        ),
    )

    if intent.equipped_ref is not None:
        set_permanent_tapped(
            sink, intent.equipped_ref, actor=intent.actor, tapped=False, reason=intent.reason,
        )
    return {"paid": 1, "equipped": intent.equipped_ref}


# ---------------------------------------------------------------------------
# Exports for semantic_runtime/__init__.py & creation_execution.py
# ---------------------------------------------------------------------------

P2_B1_17_HANDLERS = (
    NukaNukeArmRadWatchHandler(),
    NukaNukeGrantRadHandler(),
    PreWarFormalwearEtbHandler(),
)

P2_B1_17_INTENT_TYPES = (
    NukaNukeArmRadWatchIntent,
    NukaNukeGrantRadIntent,
    PreWarFormalwearEtbIntent,
    T45UpkeepPayAndCounterIntent,
)


def execute_p2_b1_17_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, NukaNukeArmRadWatchIntent):
        return intent.actor, execute_nuka_nuke_arm_intent(sink, intent)
    if isinstance(intent, NukaNukeGrantRadIntent):
        return intent.actor, execute_nuka_nuke_grant_intent(sink, intent)
    if isinstance(intent, PreWarFormalwearEtbIntent):
        return intent.actor, execute_pre_war_etb_intent(sink, intent)
    if isinstance(intent, T45UpkeepPayAndCounterIntent):
        return intent.actor, execute_t45_upkeep_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b1_17 intent {type(intent).__name__}")


# === p2_b5_32_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ROBOT_DOMINATION_ORACLE_ID = "4f69d2f9-c16a-4752-9026-794a29d73af8"
ROBOT_DOMINATION_NAME = "Robot Domination"
ROBOT_DOMINATION_GRAVEYARD_CAPABILITY = (
    "trigger.graveyard.robot_domination_draw_lose_plan_counter"
)
ROBOT_DOMINATION_THIRD_PLAN_CAPABILITY = (
    "trigger.counter.robot_domination_third_plan_sacrifice_robots"
)
ROBOT_DOMINATION_GRAVEYARD_TEMPLATE_ID = "p2-b5-32-robot-domination-graveyard-v1"
ROBOT_DOMINATION_THIRD_PLAN_TEMPLATE_ID = "p2-b5-32-robot-domination-third-plan-v1"
ROBOT_DOMINATION_GRAVEYARD_OP = "p2_b5_32_robot_domination_graveyard"
ROBOT_DOMINATION_THIRD_PLAN_OP = "p2_b5_32_robot_domination_third_plan"
ROBOT_DOMINATION_GRAVEYARD_HANDLER_ID = "choice.p2_b5_32.robot_domination_graveyard.v1"
ROBOT_DOMINATION_THIRD_PLAN_HANDLER_ID = "choice.p2_b5_32.robot_domination_third_plan.v1"
ROBOT_DOMINATION_GRAVEYARD_EVENT = "p2.b5_32.robot_domination.graveyard_resolved"
ROBOT_DOMINATION_THIRD_PLAN_EVENT = "p2.b5_32.robot_domination.third_plan_resolved"
ROBOT_DOMINATION_STATS_KEY = "p2_b5_32_robot_domination_riders"
PLAN_COUNTER_KEY = "plan"
THIRD_PLAN_THRESHOLD = 3
ROBOT_TOKEN_COUNT = 3
ROBOT_TOKEN_ORACLE_ID = "token-robot-villain-2-2"
ROBOT_TOKEN_NAME = "Robot Villain"
ROBOT_TOKEN_TYPE_LINE = "Artifact Creature — Robot Villain"

STRATEGIC_INTERVENTION_ORACLE_ID = "b8d019fa-3893-453e-a46d-aa53fc3f2f0e"
STRATEGIC_INTERVENTION_NAME = "Strategic Intervention"
STRATEGIC_INTERVENTION_CAPABILITY = (
    "trigger.attacks_alone.strategic_intervention_pump_tap"
)
STRATEGIC_INTERVENTION_TEMPLATE_ID = "p2-b5-32-strategic-intervention-v1"
STRATEGIC_INTERVENTION_OP = "p2_b5_32_strategic_intervention"
STRATEGIC_INTERVENTION_HANDLER_ID = "choice.p2_b5_32.strategic_intervention.v1"
STRATEGIC_INTERVENTION_EVENT = "p2.b5_32.strategic_intervention.resolved"
STRATEGIC_INTERVENTION_STATS_KEY = "p2_b5_32_strategic_intervention_riders"
STRATEGIC_INTERVENTION_PUMP_ANNOTATION = "p2_b5_32_strategic_intervention_pump"

P2_B5_32_ORACLE_IDS: dict[str, str] = {
    ROBOT_DOMINATION_NAME: ROBOT_DOMINATION_ORACLE_ID,
    STRATEGIC_INTERVENTION_NAME: STRATEGIC_INTERVENTION_ORACLE_ID,
}

P2_B5_32_OPS: frozenset[str] = frozenset(
    {
        ROBOT_DOMINATION_GRAVEYARD_OP,
        ROBOT_DOMINATION_THIRD_PLAN_OP,
        STRATEGIC_INTERVENTION_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------































def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
) -> bool:
    target_ctrl = (controller or _card_owner(card)) if destination == "battlefield" else controller
    return shared_move_card_to_zone(sink, card, destination, controller=target_ctrl)


def _draw_one_card(sink: Any, seat: str) -> str | None:
    """Draw a single card from ``seat``'s library into their hand."""
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None
    lib = zones.get("library")
    if not isinstance(lib, list) or not lib:
        return None
    top_id = str(lib[0])
    card = _card_by_object_id_or_ref(state, top_id)
    if card is None:
        lib.pop(0)
        return top_id
    _move_card_to_zone(sink, card, "hand")
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or top_id)


def _create_robot_villain_token(sink: Any, controller: str, source_ref: str) -> Any:
    """Create a 2/2 colorless Robot Villain artifact creature token."""
    from ..entity_models import CardInstance

    state = _resolve_state(sink)
    cards = getattr(state, "cards", None)
    if not isinstance(cards, dict):
        cards = {}
        setattr(state, "cards", cards)

    seq = len(cards) + 1
    while f"tok_robot_villain_{seq}" in cards:
        seq += 1
    token_oid = f"tok_robot_villain_{seq}"
    token_ref = f"robot_villain:{seq}"
    token = CardInstance(
        object_id=token_oid,
        ref=token_ref,
        oracle_id=ROBOT_TOKEN_ORACLE_ID,
        printed_name=ROBOT_TOKEN_NAME,
        marked_damage=0,
        annotations={
            "is_token": True,
            "is_creature": True,
            "is_artifact": True,
            "token_type": ROBOT_TOKEN_NAME,
            "type_line": ROBOT_TOKEN_TYPE_LINE,
            "power": "2",
            "toughness": "2",
            "colors": [],
            "created_by_ref": source_ref,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    token.tapped = False
    cards[token_oid] = token

    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.get("battlefield")
            if isinstance(bf, list):
                bf.append(token_oid)
    return token


def legal_defending_creatures(
    host_or_query: Any,
    controller: str,
    defending_player: str = "",
) -> tuple[str, ...]:
    """Return sorted refs of creatures controlled by ``defending_player`` (or any opponent)."""
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ctrl = _card_controller(card)
        if defending_player:
            if ctrl != defending_player:
                continue
        elif ctrl == controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RobotDominationGraveyardIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class RobotDominationThirdPlanIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class StrategicInterventionIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    attacker_ref: str | None
    defending_player: str
    target_ref: str | None
    turn_sequence: int


P2_B5_32_INTENT_TYPES = (
    RobotDominationGraveyardIntent,
    RobotDominationThirdPlanIntent,
    StrategicInterventionIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

from .op_guarded_effect_binder import (
    ContextField,
    OpBindRule,
    TargetFallback,
    from_versioned_actor_source,
    make_declarative_op_effect_binder,
)

bind_p2_b5_32_effect = make_declarative_op_effect_binder(
    P2_B5_32_OPS,
    from_versioned_actor_source("p2_b5_32_version", _bind_actor_source_optional_ids),
    rules={
        STRATEGIC_INTERVENTION_OP: OpBindRule(
            context_fields=(
                ContextField("attacker_ref", when="not_none"),
                ContextField("defending_player", when="not_none"),
                ContextField("target_ref", when="not_none"),
                ContextField("legal_target_refs", when="not_none"),
            ),
            target_fallback=TargetFallback("target_ref", accept="str_only", guard="missing"),
        ),
    },
    coerce_op_str=True,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_robot_domination_graveyard(
    sink: Any,
    intent: RobotDominationGraveyardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)

    drawn_ref = _draw_one_card(sink, actor)
    drew_card = drawn_ref is not None
    empty_library = drawn_ref is None

    life_before: int | None = None
    life_after: int | None = None
    if pstate is not None:
        life_before = int(getattr(pstate, "life", 0) or 0)
        life_after = life_before - 1
        pstate.life = life_after

    source = None
    if intent.source_object_id:
        source = _card_by_object_id_or_ref(state, intent.source_object_id)
    if source is None and intent.source_ref:
        source = _card_by_ref(state, intent.source_ref)

    plan_before: int | None = None
    plan_after: int | None = None
    third_plan_triggered = False

    if source is not None and _on_battlefield(source):
        src_counters = _ensure_counters_dict(source)
        plan_before = int(src_counters.get(PLAN_COUNTER_KEY, 0) or 0)
        plan_after = plan_before + 1
        src_counters[PLAN_COUNTER_KEY] = plan_after
        if plan_before < THIRD_PLAN_THRESHOLD <= plan_after:
            third_plan_triggered = True

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "drew_card": drew_card,
        "drawn_ref": drawn_ref,
        "empty_library": empty_library,
        "life_before": life_before,
        "life_after": life_after,
        "plan_counters_before": plan_before,
        "plan_counters_after": plan_after,
        "third_plan_triggered": third_plan_triggered,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        ROBOT_DOMINATION_GRAVEYARD_EVENT,
        (
            f"{ROBOT_DOMINATION_NAME}: drew={drew_card}, life {life_before} -> {life_after}, "
            f"plan counters {plan_before} -> {plan_after}"
        ),
        details,
    )
    return actor, details


def _execute_robot_domination_third_plan(
    sink: Any,
    intent: RobotDominationThirdPlanIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor

    source = None
    if intent.source_object_id:
        source = _card_by_object_id_or_ref(state, intent.source_object_id)
    if source is None and intent.source_ref:
        source = _card_by_ref(state, intent.source_ref)

    sacrificed = False
    if source is not None and _on_battlefield(source) and _card_controller(source) == actor:
        sacrificed = _move_card_to_zone(sink, source, "graveyard")

    # Oracle text says "sacrifice it and create three 2/2 colorless Robot Villain
    # artifact creature tokens" (no intervening "when you do" / "if you do").
    token_refs: list[str] = []
    token_oids: list[str] = []
    for _ in range(ROBOT_TOKEN_COUNT):
        tok = _create_robot_villain_token(sink, actor, intent.source_ref)
        token_oids.append(str(getattr(tok, "object_id", "") or ""))
        token_refs.append(str(getattr(tok, "ref", "") or ""))

    rider = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "actor": actor,
        "sacrificed": sacrificed,
        "tokens_created": len(token_oids),
        "token_refs": token_refs,
        "token_object_ids": token_oids,
        "turn_sequence": intent.turn_sequence,
    }
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, ROBOT_DOMINATION_STATS_KEY).append(rider)

    details: dict[str, Any] = dict(rider)
    _log_event(
        sink,
        actor,
        ROBOT_DOMINATION_THIRD_PLAN_EVENT,
        (
            f"{ROBOT_DOMINATION_NAME}: sacrificed={sacrificed}, "
            f"created {len(token_oids)} Robot Villain token(s)"
        ),
        details,
    )
    return actor, details


def _execute_strategic_intervention(
    sink: Any,
    intent: StrategicInterventionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor

    pumped = False
    attacker_ref = intent.attacker_ref
    if attacker_ref:
        attacker = _card_by_object_id_or_ref(state, attacker_ref)
        if attacker is not None and _on_battlefield(attacker) and _is_creature_card(sink, attacker):
            pump_rider = {
                "kind": STRATEGIC_INTERVENTION_PUMP_ANNOTATION,
                "source_ref": intent.source_ref,
                "controller": actor,
                "target_object_id": str(getattr(attacker, "object_id", "") or ""),
                "target_ref": str(getattr(attacker, "ref", "") or attacker_ref),
                "power_delta": 1,
                "toughness_delta": 1,
                "expires": "end_of_turn",
                "turn_sequence": intent.turn_sequence,
            }
            _ensure_annotations_list(state).append(pump_rider)
            pumped = True

    tapped = False
    tap_reason: str | None = None
    target_ref = intent.target_ref
    if target_ref:
        target = _card_by_object_id_or_ref(state, target_ref)
        if (
            target is None
            or not _on_battlefield(target)
            or not _is_creature_card(sink, target)
        ):
            tap_reason = "illegal_or_missing_target"
        elif intent.defending_player and _card_controller(target) != intent.defending_player:
            tap_reason = "not_controlled_by_defending_player"
        elif not intent.defending_player and _card_controller(target) == actor:
            tap_reason = "not_controlled_by_opponent"
        else:
            target.tapped = True
            tapped = True
    else:
        tap_reason = "no_target_chosen"

    rider = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "actor": actor,
        "attacker_ref": attacker_ref,
        "pumped": pumped,
        "power_delta": 1 if pumped else 0,
        "toughness_delta": 1 if pumped else 0,
        "defending_player": intent.defending_player,
        "target_ref": target_ref,
        "tapped": tapped,
        "turn_sequence": intent.turn_sequence,
    }
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, STRATEGIC_INTERVENTION_STATS_KEY).append(rider)

    details: dict[str, Any] = dict(rider)
    if tap_reason is not None:
        details["tap_reason"] = tap_reason

    _log_event(
        sink,
        actor,
        STRATEGIC_INTERVENTION_EVENT,
        (
            f"{STRATEGIC_INTERVENTION_NAME}: pumped={pumped} ({attacker_ref}), "
            f"tapped={tapped} ({target_ref})"
        ),
        details,
    )
    return actor, details


def execute_p2_b5_32_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, RobotDominationGraveyardIntent):
        return _execute_robot_domination_graveyard(sink, intent)
    if isinstance(intent, RobotDominationThirdPlanIntent):
        return _execute_robot_domination_third_plan(sink, intent)
    if isinstance(intent, StrategicInterventionIntent):
        return _execute_strategic_intervention(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_32 intent: {type(intent).__name__}")


__all__ = [
    "NUKA_NUKE_ARM_HANDLER_ID",
    "NUKA_NUKE_ARM_OP",
    "NUKA_NUKE_ARM_TEMPLATE_ID",
    "NUKA_NUKE_CAPABILITY",
    "NUKA_NUKE_GRANT_HANDLER_ID",
    "NUKA_NUKE_GRANT_OP",
    "NUKA_NUKE_NAME",
    "NUKA_NUKE_ORACLE_ID",
    "NUKA_NUKE_RUNTIME_DEPS",
    "NUKA_RAD_WATCH_FIELD",
    "NUKA_RAD_WATCH_LABEL",
    "NukaNukeArmRadWatchHandler",
    "NukaNukeArmRadWatchIntent",
    "NukaNukeGrantRadHandler",
    "NukaNukeGrantRadIntent",
    "P2_B1_17_CAPABILITIES",
    "P2_B1_17_HANDLERS",
    "P2_B1_17_INTENT_TYPES",
    "P2_B1_17_OPS",
    "PRE_WAR_CAPABILITY",
    "PRE_WAR_ETB_HANDLER_ID",
    "PRE_WAR_ETB_OP",
    "PRE_WAR_ETB_TEMPLATE_ID",
    "PRE_WAR_NAME",
    "PRE_WAR_ORACLE_ID",
    "PRE_WAR_RUNTIME_DEPS",
    "PreWarFormalwearEtbHandler",
    "PreWarFormalwearEtbIntent",
    "T45_CAPABILITY",
    "T45_KEYWORD_CHOICES",
    "T45_NAME",
    "T45_ORACLE_ID",
    "T45_RUNTIME_DEPS",
    "T45_UPKEEP_HANDLER_ID",
    "T45_UPKEEP_OP",
    "T45_UPKEEP_TEMPLATE_ID",
    "T45UpkeepPayAndCounterIntent",
    "bind_nuka_nuke_arm",
    "bind_nuka_nuke_grant",
    "bind_nuka_rad_watch_occurrence",
    "bind_pre_war_etb",
    "bind_t45_upkeep",
    "execute_nuka_nuke_arm_intent",
    "execute_nuka_nuke_grant_intent",
    "execute_p2_b1_17_intent",
    "execute_pre_war_etb_intent",
    "execute_t45_upkeep_intent",
    "expire_nuka_nuke_rad_triggers",
    "nuka_rad_watch_matches",
    "validate_nuka_rad_watch_trigger",
]
