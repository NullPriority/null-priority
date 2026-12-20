"""Stage B real runtime handlers, binders, delayed triggers, and intents for P2 Batch 1 ``p2-sb-12`` (``p2-b1-17``).

Covers ``attachment.equip`` Equipment cards:
1. Nuka-Nuke Launcher (``7fb88a5d-9b72-4da9-ade4-d09cadd7e1cb``, PIP)
   - Node 1: Whenever equipped creature attacks, until the end of defending player's
     next turn, that player gets two rad counters whenever they cast a spell.
     Uses a delayed ``spell.cast`` trigger expiring at cleanup of the defending player's
     next turn (works across 2-player and multiplayer Commander turn order).
2. Pre-War Formalwear (``c5782f70-05c6-4df9-812d-7ecbe2dbaaff``, PIP)
   - Node 0: When this Equipment enters, return target creature card with mana value 3
     or less from your graveyard to the battlefield and attach this Equipment to it.
     Revalidates target (CR 608.2b), moves via ``ZoneMoveIntent``, then attaches via
     ``attach_objects`` only if still legal (CR 701.3b; Scryfall 2024-03-08 ruling).
3. T-45 Power Armor (``370aced9-d8bc-4abe-b648-4c62b5aee5ba``, PIP)
   - Node 2: At the beginning of your upkeep, you may pay ``{E}``. If you do, untap
     equipped creature, then put your choice of a menace, trample, or lifelink counter
     on it. Choice handler lives in ``quorune.semantic_choices.p2_b1_17_choices`` to
     avoid circular imports.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan, PlacePlayerCountersIntent, ZoneMoveIntent

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

NUKA_NUKE_ORACLE_ID = "7fb88a5d-9b72-4da9-ade4-d09cadd7e1cb"
NUKA_NUKE_NAME = "Nuka-Nuke Launcher"
NUKA_NUKE_CAPABILITY = "trigger.attack.equipped_defending_player_cast_rad"
NUKA_NUKE_ARM_OP = "p2_b1_17_nuka_nuke_arm_rad_watch"
NUKA_NUKE_ARM_HANDLER_ID = "p2.b1.17.nuka-nuke-arm-rad-watch.v1"
NUKA_NUKE_ARM_TEMPLATE_ID = "p2-b1-17-nuka-nuke-arm-rad-watch-v1"
NUKA_NUKE_GRANT_OP = "p2_b1_17_nuka_nuke_grant_rad"
NUKA_NUKE_GRANT_HANDLER_ID = "p2.b1.17.nuka-nuke-grant-rad.v1"
NUKA_RAD_WATCH_FIELD = "p2_b1_17_nuka_rad_watch"
NUKA_RAD_WATCH_LABEL = "Defending player gets two rad counters whenever they cast a spell"
NUKA_NUKE_RUNTIME_DEPS: tuple[str, ...] = (
    "variant.rad.inherent_resolution",
    "counter.producer.fixed_player_effect",
    "trigger.placement.apnap",
)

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
T45_CAPABILITY = "trigger.upkeep.pay_energy_untap_equipped_keyword_counter"
T45_UPKEEP_OP = "p2_b1_17_t45_upkeep_pay_energy"
T45_UPKEEP_HANDLER_ID = "choice.p2-b1-17.t45-upkeep-pay-energy.v1"
T45_UPKEEP_TEMPLATE_ID = "p2-b1-17-t45-upkeep-pay-energy-v1"
T45_KEYWORD_CHOICES: tuple[str, ...] = ("menace", "trample", "lifelink")
T45_RUNTIME_DEPS: tuple[str, ...] = (
    "activation.energy.fixed_payment",
    "counter.producer.fixed_effect",
    "trigger.placement.apnap",
)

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


def bind_nuka_nuke_arm(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Nuka-Nuke Launcher's resolving attack trigger to the defending player."""
    _require_resolving_trigger(item, label="Nuka-Nuke Launcher attack trigger")
    if item.context.get("event") != "creature.attacks":
        raise ValueError("Nuka-Nuke Launcher trigger requires a creature.attacks occurrence")
    defending_player = item.context.get("defending_player")
    if not isinstance(defending_player, str) or not defending_player.strip():
        attacker_id = item.context.get("object_id")
        if not isinstance(attacker_id, str) or not attacker_id:
            card_ref = item.context.get("card")
            if isinstance(card_ref, str) and card_ref:
                attacker_card = next(
                    (c for c in host.state.cards.values() if c.ref == card_ref),
                    None,
                )
                attacker_id = attacker_card.object_id if attacker_card is not None else None
        if isinstance(attacker_id, str) and attacker_id and hasattr(host, "_defending_player_for_attacker"):
            attack_target = host.state.combat.attackers.get(attacker_id)
            if isinstance(attack_target, str) and attack_target:
                defending_player = host._defending_player_for_attacker(attacker_id, attack_target)
    if not isinstance(defending_player, str) or not defending_player.strip():
        raise ValueError("Nuka-Nuke Launcher attack trigger requires a defending_player")
    rad_amount = raw_effect.get("rad_amount", 2)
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
    rad_amount = raw_effect.get("rad_amount", 2)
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


def bind_t45_upkeep(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind T-45 Power Armor's upkeep trigger to its controller and source Equipment incarnation."""
    del raw_effect
    _require_resolving_trigger(item, label="T-45 Power Armor upkeep trigger")
    if item.context.get("event") != "step.begin":
        raise ValueError("T-45 Power Armor trigger requires a step.begin occurrence")
    source_object_id = item.source_object_id
    source_logical_object_id = item.context.get("source_logical_object_id")
    if not isinstance(source_logical_object_id, str) or not source_logical_object_id:
        source_card = host.state.cards.get(source_object_id) if isinstance(source_object_id, str) else None
        if source_card is not None:
            source_logical_object_id = source_card.logical_object_id
    if (
        not isinstance(source_object_id, str)
        or not source_object_id
        or not isinstance(source_logical_object_id, str)
        or not source_logical_object_id
    ):
        raise ValueError("T-45 Power Armor upkeep trigger lost its source Equipment identity")
    return {
        "op": T45_UPKEEP_OP,
        "p2_b1_17_version": 1,
        "player": item.controller,
        "source_object_id": source_object_id,
        "source_logical_object_id": source_logical_object_id,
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
        or cond.get(NUKA_RAD_WATCH_FIELD) != 1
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
    for trigger in host.state.delayed_triggers:
        if not trigger.active or trigger.event_kind != "spell.cast":
            continue
        cond = trigger.condition
        if not isinstance(cond, Mapping) or cond.get(NUKA_RAD_WATCH_FIELD) != 1:
            continue
        if (
            cond.get("watched_player") == active_player
            and host.state.turn_sequence > int(cond.get("armed_turn_sequence", 0))
        ):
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
    rule_references: tuple[str, ...] = ("122.1", "508.1", "603.7", "725.1")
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

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Nuka-Nuke Launcher requires its current resolving stack trigger")
    if intent.defending_player not in sink.state.players:
        return None
    source_obj = intent.source_object_id
    source_lid = intent.source_logical_object_id
    if source_obj and not source_lid:
        source_card = sink.state.cards.get(source_obj)
        source_lid = source_card.logical_object_id if source_card is not None else None
    if source_lid and not source_obj:
        source_lid = None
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
    rule_references: tuple[str, ...] = ("122.1", "603.7", "725.1")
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
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_nuka_nuke_grant_intent(sink: Any, intent: NukaNukeGrantRadIntent) -> dict[str, Any] | None:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Nuka-Nuke delayed rad trigger requires its current resolving stack item")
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

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Pre-War Formalwear requires its current resolving stack trigger")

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
    """Atomically pay {E}, untap equipped creature, and place the chosen keyword counter."""
    from ..attachments import current_attached_object_ref
    from ..counter_placement import (
        CounterPlacementRequest,
        commit_prepared_counter_placements,
        prepare_counter_placements,
    )
    from ..energy_payment import execute_energy_payment
    from ..tap_state import set_permanent_tapped
    from .energy_payment import PayEnergyIntent

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("T-45 Power Armor requires its current resolving stack trigger")

    player = sink.state.players.get(intent.actor)
    if player is None or player.energy < 1:
        return None

    execute_energy_payment(
        sink,
        PayEnergyIntent(
            actor=intent.actor,
            player=intent.actor,
            amount=1,
            reason=intent.reason,
        ),
    )

    source = sink.state.cards.get(intent.source_object_id)
    if (
        source is None
        or source.zone != "battlefield"
        or source.phased_out
        or source.logical_object_id != intent.source_logical_object_id
    ):
        return {"paid": 1, "equipped": None, "counter": None}

    equipped_ref = current_attached_object_ref(sink.state.cards, source)
    if not equipped_ref:
        return {"paid": 1, "equipped": None, "counter": None}

    equipped = next(
        (
            card
            for card in sink.state.cards.values()
            if card.ref == equipped_ref and card.zone == "battlefield" and not card.phased_out
        ),
        None,
    )
    if equipped is None:
        return {"paid": 1, "equipped": None, "counter": None}

    set_permanent_tapped(
        sink,
        equipped.ref,
        actor=intent.actor,
        tapped=False,
        reason=intent.reason,
        logical_object_id=equipped.logical_object_id,
    )
    event_id = f"counter.place:{intent.stack_ref}:{equipped.ref}:t45_power_armor:{intent.counter_kind}"
    prepared = prepare_counter_placements(
        sink,
        (
            CounterPlacementRequest(
                subject_kind="permanent",
                subject_id=equipped.object_id,
                counter_name=intent.counter_kind,
                amount=1,
                placing_player=intent.actor,
                source_ref=source.ref,
            ),
        ),
        event_ids=(event_id,),
    )
    commit_prepared_counter_placements(sink, prepared, reason=intent.reason)
    return {"paid": 1, "equipped": equipped.ref, "counter": intent.counter_kind}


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
