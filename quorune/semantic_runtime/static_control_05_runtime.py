"""Consolidated P2 Stage B runtime module: static_control_05_runtime.

Bundles: p2_b2_02_runtime, p2_b6_33_runtime
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan, PayManaCostIntent, ZoneMoveIntent
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_record_for_1d70c5ca as _card_record_for
from .semantic_runtime_helpers_02 import shared_card_type_line_fc3b17f2 as _card_type_line
from .semantic_runtime_helpers_03 import shared_is_battlefield_creature_2713b122 as _is_battlefield_creature
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_09d7b894 as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event
def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    dest_controller: str,
) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or dest_controller)

    if callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(
            oid, destination, controller=dest_controller
        )
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(dest_controller)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault(destination, [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = destination
    card.controller = dest_controller
    card.tapped = False
from .semantic_runtime_helpers_03 import shared_bind_controller_source_fields as _bind_source_fields


# === p2_b2_02_runtime ===
# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

MED_KIT_NAME = "Survivor's Med Kit"
MED_KIT_ORACLE_ID = "fa08400f-b7ca-4c5c-b7ca-a6583b783878"
MED_KIT_TEMPLATE_ID = "p2-b2-02-survivors-med-kit-modal-v1"
MED_KIT_CAPABILITY = "activation.modal.survivors_med_kit_unchosen_modes"
MED_KIT_ACTIVATE_OP = "p2_b2_02_med_kit_activate"
MED_KIT_RADAWAY_TARGET_OP = "p2_b2_02_med_kit_radaway_target"
MED_KIT_ACTIVATE_HANDLER_ID = "choice.p2_b2_02.med-kit-mode.v1"
MED_KIT_RADAWAY_TARGET_HANDLER_ID = "choice.p2_b2_02.med-kit-radaway-target.v1"
MED_KIT_RUNTIME_DEPS: tuple[str, ...] = (
    "zone.draw.library_to_hand",
    "token.creation.fixed_definition",
    "variant.rad.inherent_resolution",
)
MED_KIT_MODES: tuple[str, ...] = ("stimpak", "fancy_lads_snack_cakes", "radaway")
MED_KIT_MODE_LABELS: dict[str, str] = {
    "stimpak": "Stimpak — Draw a card.",
    "fancy_lads_snack_cakes": "Fancy Lads Snack Cakes — Create a Food token.",
    "radaway": "RadAway — Target player loses all rad counters. Sacrifice this artifact.",
}
MED_KIT_CHOSEN_MODES_ANNOTATION = "p2_b2_02_med_kit_chosen_modes"

NIPTON_LOTTERY_NAME = "The Nipton Lottery"
NIPTON_LOTTERY_ORACLE_ID = "8af798a9-2198-4f39-aa6d-5420a0f1203c"
NIPTON_LOTTERY_TEMPLATE_ID = "p2-b2-02-nipton-lottery-v1"
NIPTON_LOTTERY_CAPABILITY = "spell.random.nipton_lottery_steal_untap_haste_wipe"
NIPTON_LOTTERY_OP = "p2_b2_02_nipton_lottery"
NIPTON_LOTTERY_HANDLER_ID = "p2.b2_02.nipton-lottery.v1"
NIPTON_LOTTERY_RUNTIME_DEPS: tuple[str, ...] = (
    "permanent.destroy.effect",
    "permanent.untap.effect",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
)

THREE_DOG_NAME = "Three Dog, Galaxy News DJ"
THREE_DOG_ORACLE_ID = "cc504f00-f177-4def-956d-92a2217438bb"
THREE_DOG_TEMPLATE_ID = "p2-b2-02-three-dog-attack-aura-copy-v1"
THREE_DOG_CAPABILITY = "trigger.attack.three_dog_sacrifice_aura_copy_to_attackers"
THREE_DOG_ATTACK_OP = "p2_b2_02_three_dog_attack"
THREE_DOG_REFLEXIVE_RESOLVE_OP = "p2_b2_02_three_dog_reflexive_resolve"
THREE_DOG_ATTACK_HANDLER_ID = "choice.p2_b2_02.three-dog-attack.v1"
THREE_DOG_REFLEXIVE_RESOLVE_HANDLER_ID = "p2.b2_02.three-dog-reflexive-resolve.v1"
THREE_DOG_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
    "token.creation.fixed_copy",
)
THREE_DOG_COPY_SNAPSHOT_CONTEXT = "p2_b2_02_aura_copy_snapshot"

P2_B2_02_OPS: frozenset[str] = frozenset(
    {
        MED_KIT_ACTIVATE_OP,
        MED_KIT_RADAWAY_TARGET_OP,
        NIPTON_LOTTERY_OP,
        THREE_DOG_ATTACK_OP,
        THREE_DOG_REFLEXIVE_RESOLVE_OP,
    }
)

P2_B2_02_CAPABILITIES: tuple[str, ...] = (
    MED_KIT_CAPABILITY,
    NIPTON_LOTTERY_CAPABILITY,
    THREE_DOG_CAPABILITY,
)

P2_B2_02_ORACLE_IDS: dict[str, str] = {
    MED_KIT_NAME: MED_KIT_ORACLE_ID,
    NIPTON_LOTTERY_NAME: NIPTON_LOTTERY_ORACLE_ID,
    THREE_DOG_NAME: THREE_DOG_ORACLE_ID,
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _stack_source_ids(host: Any, item: Any) -> tuple[str | None, str | None]:
    src_oid = item.source_object_id
    src_lid = item.context.get("source_logical_object_id") if isinstance(item.context, Mapping) else None
    if not src_lid and src_oid:
        card = host.state.cards.get(src_oid)
        if card is not None:
            src_lid = card.logical_object_id
    return (
        src_oid if isinstance(src_oid, str) and src_oid else None,
        src_lid if isinstance(src_lid, str) and src_lid else None,
    )


def _require_current_resolving_stack_item(sink: Any, stack_ref: str, actor: str) -> Any:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("p2-b2-02 runtime requires its current resolving stack item")
    return item


def med_kit_chosen_modes(card: Any) -> tuple[str, ...]:
    """Return modes already chosen for this specific Survivor's Med Kit incarnation (CR 700.2j)."""
    raw = card.annotations.get(MED_KIT_CHOSEN_MODES_ANNOTATION)
    if not isinstance(raw, Mapping):
        return ()
    if raw.get("logical_object_id") != card.logical_object_id:
        return ()
    modes = raw.get("modes")
    if not isinstance(modes, (list, tuple)):
        return ()
    return tuple(m for m in modes if isinstance(m, str) and m in MED_KIT_MODES)


def med_kit_unchosen_modes(card: Any) -> tuple[str, ...]:
    chosen = set(med_kit_chosen_modes(card))
    return tuple(m for m in MED_KIT_MODES if m not in chosen)


def record_med_kit_mode(card: Any, mode: str) -> None:
    if mode not in MED_KIT_MODES:
        raise SemanticNodeError(f"Unknown Survivor's Med Kit mode: {mode!r}")
    existing = list(med_kit_chosen_modes(card))
    if mode in existing:
        raise SemanticNodeError(f"Survivor's Med Kit mode {mode!r} has already been chosen")
    existing.append(mode)
    card.annotations[MED_KIT_CHOSEN_MODES_ANNOTATION] = {
        "logical_object_id": card.logical_object_id,
        "modes": existing,
    }


def _eligible_three_dog_auras(host: Any, actor: str, three_dog_card: Any) -> dict[str, str]:
    """Return {aura_ref: aura_logical_object_id} for sackable Auras controlled by ``actor`` attached to Three Dog."""
    from ..zone_transition_model import sacrifice_transition_is_prohibited
    from ..zone_trigger_events import ZoneTransitionKind

    if (
        three_dog_card is None
        or three_dog_card.zone != "battlefield"
        or three_dog_card.phased_out
    ):
        return {}
    result: dict[str, str] = {}
    for card in sorted(host.state.cards.values(), key=lambda c: (c.zone_timestamp, c.object_id)):
        if (
            card.zone != "battlefield"
            or card.phased_out
            or card.controller != actor
            or card.attached_to != three_dog_card.object_id
        ):
            continue
        _types, subtypes, _supertypes = host._effective_type_parts(card)
        if "aura" not in subtypes:
            continue
        if sacrifice_transition_is_prohibited(host.state, card, ZoneTransitionKind.SACRIFICE):
            continue
        result[card.ref] = card.logical_object_id
    return result


def _actor_can_pay_two_generic(host: Any, actor: str) -> bool:
    try:
        requirements = host._mana_vector({"GENERIC": 2})
        return bool(host._cost_is_affordable(actor, requirements))
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Stack-effect binding hook (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------


def bind_p2_b2_02_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B2_02_OPS:
        return None
    if raw_effect.get("p2_b2_02_version") != 1:
        raise ValueError(f"{op} requires p2_b2_02_version == 1")
    if item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a currently resolving stack item")

    if op == MED_KIT_ACTIVATE_OP:
        src_oid, src_lid = _stack_source_ids(host, item)
        source_card = host.state.cards.get(src_oid) if src_oid else None
        if (
            source_card is not None
            and source_card.zone == "battlefield"
            and source_card.logical_object_id == src_lid
        ):
            unchosen = med_kit_unchosen_modes(source_card)
        else:
            unchosen = MED_KIT_MODES
        return {
            **dict(raw_effect),
            "player": item.controller,
            "_source_object_id": src_oid or "",
            "_source_logical_object_id": src_lid or "",
            "_unchosen_modes": list(unchosen),
        }

    if op == MED_KIT_RADAWAY_TARGET_OP:
        return {
            **dict(raw_effect),
            "player": item.controller,
            "_source_object_id": str(raw_effect.get("_source_object_id") or ""),
            "_source_logical_object_id": str(raw_effect.get("_source_logical_object_id") or ""),
        }

    if op == NIPTON_LOTTERY_OP:
        if item.kind not in {"spell", "spell_copy"}:
            raise ValueError("The Nipton Lottery requires a resolving spell")
        return {
            **dict(raw_effect),
            "_actor": item.controller,
        }

    if op == THREE_DOG_ATTACK_OP:
        if item.kind != "triggered_ability":
            raise ValueError("Three Dog trigger requires a resolving triggered ability")
        if item.context.get("event") not in ("player.attacks", "creature.attacks"):
            raise ValueError("Three Dog trigger requires a player.attacks occurrence")
        src_oid, src_lid = _stack_source_ids(host, item)
        source_card = host.state.cards.get(src_oid) if src_oid else None
        if (
            source_card is not None
            and source_card.zone == "battlefield"
            and not source_card.phased_out
            and source_card.logical_object_id == src_lid
        ):
            candidates = _eligible_three_dog_auras(host, item.controller, source_card)
        else:
            candidates = {}
        can_pay = bool(candidates) and _actor_can_pay_two_generic(host, item.controller)
        return {
            **dict(raw_effect),
            "player": item.controller,
            "_three_dog_object_id": src_oid or "",
            "_three_dog_logical_object_id": src_lid or "",
            "_aura_candidates": candidates,
            "_can_pay_two": can_pay,
        }

    if op == THREE_DOG_REFLEXIVE_RESOLVE_OP:
        if item.kind != "triggered_ability" or item.context.get("event") != "trigger.reflexive":
            raise ValueError("Three Dog reflexive resolve requires a resolving reflexive trigger")
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_aura_ref": str(raw_effect.get("_aura_ref") or ""),
            "_three_dog_object_id": str(raw_effect.get("_three_dog_object_id") or ""),
            "_three_dog_logical_object_id": str(raw_effect.get("_three_dog_logical_object_id") or ""),
        }

    return None


# ---------------------------------------------------------------------------
# 1. Survivor's Med Kit
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MedKitResolveIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    mode: str
    target_player: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.mode, self.reason)):
            raise SemanticNodeError("Med Kit intent requires nonempty actor, stack_ref, mode, and reason")
        if self.mode not in MED_KIT_MODES:
            raise SemanticNodeError(f"Unsupported Med Kit mode {self.mode!r}")
        if self.mode == "radaway":
            if type(self.target_player) is not str or not self.target_player:
                raise SemanticNodeError("RadAway requires a target player")
        elif self.target_player is not None:
            raise SemanticNodeError(f"Med Kit mode {self.mode!r} does not take a target player")


def execute_med_kit_resolve_intent(sink: Any, intent: MedKitResolveIntent) -> dict[str, Any]:
    """Execute one unchosen mode of Survivor's Med Kit (CR 700.2j)."""
    from ..counter_state import (
        CounterChange,
        commit_counter_changes,
        plan_counter_changes,
        player_counter_snapshot,
    )
    from ..fixed_token_production import FOOD_TOKEN_CHARACTERISTICS
    from ..rad_counter_model import RAD_COUNTER
    from ..token_creation import create_tokens
    from ..zone_transition_model import sacrifice_transition_is_prohibited
    from ..zone_trigger_events import ZoneTransitionKind

    _require_current_resolving_stack_item(sink, intent.stack_ref, intent.actor)
    source_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    same_incarnation = (
        source_card is not None
        and source_card.zone == "battlefield"
        and source_card.logical_object_id == intent.source_logical_object_id
    )
    if same_incarnation:
        record_med_kit_mode(source_card, intent.mode)

    result: dict[str, Any] = {"mode": intent.mode}

    if intent.mode == "stimpak":
        drawn = sink.draw(intent.actor, 1, reason=intent.reason)
        result["drawn"] = len(drawn)
        return result

    if intent.mode == "fancy_lads_snack_cakes":
        created = create_tokens(
            sink,
            intent.actor,
            name="Food",
            quantity=1,
            tapped=False,
            characteristics=dict(FOOD_TOKEN_CHARACTERISTICS),
            reason=intent.reason,
        )
        result["tokens"] = list(created)
        return result

    # Mode 3: RadAway — Target player loses all rad counters. Sacrifice this artifact.
    target_player = intent.target_player
    assert target_player is not None
    if target_player not in sink.active_seats:
        # Target player became illegal before resolution (CR 608.2b): fizzle without sacrificing.
        result["fizzled"] = True
        return result
    current_rad = int(player_counter_snapshot(sink.state.players[target_player]).get(RAD_COUNTER, 0))
    removed = 0
    if current_rad > 0:
        plan = plan_counter_changes(
            sink,
            (CounterChange("player", target_player, RAD_COUNTER, -current_rad),),
        )
        (transition,) = commit_counter_changes(sink, plan)
        removed = int(-transition.applied_delta)
        sink._log(
            intent.actor,
            "player.counter",
            f"{target_player} lost {removed} rad counter(s) from {MED_KIT_NAME}.",
            {
                "player": target_player,
                "counter": RAD_COUNTER,
                "delta": transition.applied_delta,
                "before": transition.before,
                "after": transition.after,
                "reason": intent.reason,
            },
            changed_players=list(plan.changed_players),
        )
    result["target_player"] = target_player
    result["rad_removed"] = removed

    sacrificed = False
    if (
        same_incarnation
        and source_card is not None
        and not source_card.phased_out
        and source_card.controller == intent.actor
        and not sacrifice_transition_is_prohibited(sink.state, source_card, ZoneTransitionKind.SACRIFICE)
    ):
        sink.move_object_intent(
            ZoneMoveIntent(
                actor=intent.actor,
                object_ref=source_card.ref,
                expected_zones=("battlefield",),
                destination="graveyard",
                reason=intent.reason,
                controlled_only=True,
                optional_if_missing=True,
                expected_zone_change_counter=source_card.zone_change_counter,
                transition_kind=ZoneTransitionKind.SACRIFICE,
            )
        )
        sacrificed = True
    result["sacrificed"] = sacrificed
    return result


# ---------------------------------------------------------------------------
# 2. The Nipton Lottery
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NiptonLotteryIntent:
    actor: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("The Nipton Lottery intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class NiptonLotteryHandler:
    operation: str = NIPTON_LOTTERY_OP
    handler_id: str = NIPTON_LOTTERY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.random_control_and_wipe"
    rule_references: tuple[str, ...] = ("608.2c", "611.2c", "613.1b", "613.1f", "701.8")
    capability_dependencies: tuple[str, ...] = NIPTON_LOTTERY_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Nipton Lottery requires a resolving spell stack item")
        actor = context.query.require_active_seat(context.actor)
        intent = NiptonLotteryIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_nipton_lottery_intent(sink: Any, intent: NiptonLotteryIntent) -> dict[str, Any]:
    """Choose a creature at random (untargeted), steal + untap + haste EOT, destroy all other creatures."""
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
    from ..control_effects import gain_control_of_refs
    from ..destruction import destroy_permanent_refs
    from ..rules.random_selection import sample_identity_rows
    from ..tap_state import set_permanent_tapped

    item = _require_current_resolving_stack_item(sink, intent.stack_ref, intent.actor)
    if item.kind not in {"spell", "spell_copy"}:
        raise SemanticNodeError("The Nipton Lottery requires a resolving spell")

    creatures = []
    for card in sink.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        card_types, _subtypes, _supertypes = sink._effective_type_parts(card)
        if "creature" in card_types:
            creatures.append(card)
    if not creatures:
        return {"chosen": None, "destroyed": []}

    picked = sample_identity_rows(
        [{"object_id": c.object_id, "ref": c.ref} for c in creatures],
        1,
        seed=sink.state.config.seed,
        instruction_key=item.ref,
        namespace="p2-b2-02-nipton-lottery",
        seat=intent.actor,
    )
    chosen_id = picked[0]["object_id"]
    chosen = sink.state.cards[chosen_id]
    sink._log(
        intent.actor,
        "permanent.random_choice",
        f"{NIPTON_LOTTERY_NAME} chose {chosen.ref} at random.",
        {"object": chosen.ref, "stack": item.ref},
        importance=2,
    )

    source = ResolutionEffectSource(stack_ref=item.ref)

    # 1. Gain control of that creature until end of turn (Layer 2).
    gain_control_of_refs(
        sink,
        actor=intent.actor,
        object_refs=(chosen.ref,),
        controller=intent.actor,
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        source=source,
        reason=intent.reason,
    )

    # 2. Untap it.
    if chosen.zone == "battlefield" and not chosen.phased_out:
        set_permanent_tapped(
            sink,
            chosen.ref,
            actor=intent.actor,
            tapped=False,
            reason=intent.reason,
            logical_object_id=chosen.logical_object_id,
        )

    # 3. It gains haste until end of turn (Layer 6).
    if chosen.zone == "battlefield" and not chosen.phased_out:
        create_resolution_continuous_effect(
            sink,
            source=source,
            targets=(chosen,),
            layer=Layer.ABILITY,
            sublayer="6",
            operations=(ContinuousOperation("add_ability", "Haste"),),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        sink._log(
            intent.actor,
            "effect.modify",
            f"{chosen.ref} gained haste until end of turn.",
            {"object": chosen.ref, "keywords": ["Haste"], "reason": intent.reason},
            importance=1,
            changed_objects=[chosen.object_id],
        )

    # 4. Then destroy all other creatures (respects indestructible / regeneration shields).
    other_refs = sorted(
        card.ref
        for card in creatures
        if card.object_id != chosen.object_id
        and card.zone == "battlefield"
        and not card.phased_out
    )
    destroyed_refs: list[str] = []
    if other_refs:
        destruction = destroy_permanent_refs(
            sink,
            other_refs,
            actor=intent.actor,
            reason=intent.reason,
        )
        destroyed_refs = [
            sink.state.cards[oid].ref
            for oid in destruction.destroyed_object_ids
            if oid in sink.state.cards
        ]
    return {"chosen": chosen.ref, "destroyed": destroyed_refs}


# ---------------------------------------------------------------------------
# 3. Three Dog, Galaxy News DJ
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ThreeDogPayAndQueueReflexiveIntent:
    actor: str
    stack_ref: str
    aura_ref: str
    expected_aura_logical_id: str
    three_dog_object_id: str
    three_dog_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.aura_ref,
                self.expected_aura_logical_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("Three Dog pay intent requires nonempty identities")


def execute_three_dog_pay_and_queue_reflexive_intent(
    sink: Any,
    intent: ThreeDogPayAndQueueReflexiveIntent,
) -> str | None:
    """Pay {2}, snapshot & sacrifice the chosen Aura attached to Three Dog, enqueue CR 603.12 reflexive trigger."""
    from ..entity_models import StackItem
    from ..token_creation import token_copy_snapshot
    from ..trigger_processing import enqueue_trigger_batch
    from ..zone_transition_model import sacrifice_transition_is_prohibited
    from ..zone_trigger_events import ZoneTransitionKind

    _require_current_resolving_stack_item(sink, intent.stack_ref, intent.actor)
    three_dog = sink.state.cards.get(intent.three_dog_object_id) if intent.three_dog_object_id else None
    if (
        three_dog is None
        or three_dog.zone != "battlefield"
        or three_dog.phased_out
        or three_dog.logical_object_id != intent.three_dog_logical_object_id
    ):
        return None

    aura = sink._resolve_object(intent.actor, intent.aura_ref, zones={"battlefield"})
    if (
        aura is None
        or aura.phased_out
        or aura.controller != intent.actor
        or aura.logical_object_id != intent.expected_aura_logical_id
        or aura.attached_to != three_dog.object_id
    ):
        return None
    _types, subtypes, _supertypes = sink._effective_type_parts(aura)
    if "aura" not in subtypes:
        return None
    if sacrifice_transition_is_prohibited(sink.state, aura, ZoneTransitionKind.SACRIFICE):
        return None
    if not _actor_can_pay_two_generic(sink, intent.actor):
        return None

    # Capture CR 707.2 copiable values BEFORE sacrificing the Aura.
    # Printed/copiable values never carry stack x_value (so X is 0 per Scryfall 2024-03-08),
    # nor counters, tapped state, attached Auras, or non-copy modifications.
    copy_snapshot = copy.deepcopy(token_copy_snapshot(sink, aura))
    aura_ref = aura.ref

    # Pay {2} generic mana atomically.
    requirements = FrozenMap(sink._mana_vector({"GENERIC": 2}))
    sink.pay_mana_cost_intent(
        PayManaCostIntent(
            actor=intent.actor,
            player=intent.actor,
            requirements=requirements,
            reason=intent.reason,
            event_code="mana.pay",
            message=f"{intent.actor} paid {{2}} for {THREE_DOG_NAME}.",
            details=FrozenMap({"source": three_dog.ref, "cost": "{2}", "reason": intent.reason}),
            changed_object_ref=three_dog.ref,
        )
    )

    # Sacrifice the Aura attached to Three Dog.
    sink.move_object_intent(
        ZoneMoveIntent(
            actor=intent.actor,
            object_ref=aura.ref,
            expected_zones=("battlefield",),
            destination="graveyard",
            reason=intent.reason,
            controlled_only=True,
            expected_zone_change_counter=aura.zone_change_counter,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
    )

    # Enqueue CR 603.12 reflexive triggered ability onto the stack.
    ref = sink._next_ref("S")
    item = StackItem(
        stack_id=sink._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=intent.actor,
        label=f"{THREE_DOG_NAME} — reflexive",
        source_object_id=three_dog.object_id,
        visibility=list(sink.seats),
        context={
            "event": "trigger.reflexive",
            "reflexive_parent": intent.stack_ref,
            "source_logical_object_id": intent.three_dog_logical_object_id,
            THREE_DOG_COPY_SNAPSHOT_CONTEXT: copy_snapshot,
            "dynamic_effects": [
                {
                    "op": THREE_DOG_REFLEXIVE_RESOLVE_OP,
                    "p2_b2_02_version": 1,
                    "_aura_ref": aura_ref,
                    "_three_dog_object_id": intent.three_dog_object_id,
                    "_three_dog_logical_object_id": intent.three_dog_logical_object_id,
                }
            ],
        },
    )
    enqueue_trigger_batch(sink, [item])
    return ref


@dataclass(frozen=True, slots=True)
class ThreeDogReflexiveResolveIntent:
    actor: str
    stack_ref: str
    aura_ref: str
    three_dog_object_id: str
    three_dog_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Three Dog reflexive resolve intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class ThreeDogReflexiveResolveHandler:
    operation: str = THREE_DOG_REFLEXIVE_RESOLVE_OP
    handler_id: str = THREE_DOG_REFLEXIVE_RESOLVE_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("303.4g", "508.3c", "603.12", "707.2")
    capability_dependencies: tuple[str, ...] = THREE_DOG_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Three Dog reflexive resolve requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        intent = ThreeDogReflexiveResolveIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            aura_ref=str(effect.get("_aura_ref") or ""),
            three_dog_object_id=str(effect.get("_three_dog_object_id") or ""),
            three_dog_logical_object_id=str(effect.get("_three_dog_logical_object_id") or ""),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_three_dog_reflexive_resolve_intent(
    sink: Any,
    intent: ThreeDogReflexiveResolveIntent,
) -> tuple[str, ...]:
    """Create a token copy of the sacrificed Aura attached to each other attacking creature you control."""
    from ..combat_relationship_state import current_attacker
    from ..token_creation import TokenCreationError, create_tokens

    item = _require_current_resolving_stack_item(sink, intent.stack_ref, intent.actor)
    raw_snapshot = item.context.get(THREE_DOG_COPY_SNAPSHOT_CONTEXT)
    if not isinstance(raw_snapshot, Mapping):
        raise SemanticNodeError("Three Dog reflexive trigger is missing its Aura copy snapshot")

    attackers = []
    for card in sorted(sink.state.cards.values(), key=lambda c: (c.zone_timestamp, c.object_id)):
        if (
            card.zone != "battlefield"
            or card.phased_out
            or card.controller != intent.actor
            or not current_attacker(sink.state.combat, card)
        ):
            continue
        if (
            intent.three_dog_object_id
            and card.object_id == intent.three_dog_object_id
            and card.logical_object_id == intent.three_dog_logical_object_id
        ):
            continue
        card_types, _subtypes, _supertypes = sink._effective_type_parts(card)
        if "creature" in card_types:
            attackers.append(card)

    created_all: list[str] = []
    for attacker in attackers:
        try:
            # Non-targeting entry (resolving_as_spell=False): shroud/hexproof are allowed;
            # protection / illegal Enchant restrictions drop the token per CR 303.4g.
            created = create_tokens(
                sink,
                intent.actor,
                name="",
                quantity=1,
                tapped=False,
                copy_of=intent.aura_ref or None,
                copy_source_zone="graveyard",
                copy_snapshot=copy.deepcopy(dict(raw_snapshot)),
                aura_target_ref=attacker.ref,
                reason=intent.reason,
            )
            created_all.extend(created)
        except TokenCreationError:
            continue
    return tuple(created_all)


# ---------------------------------------------------------------------------
# Registration tuples & dispatcher
# ---------------------------------------------------------------------------

P2_B2_02_HANDLERS = (
    NiptonLotteryHandler(),
    ThreeDogReflexiveResolveHandler(),
)

P2_B2_02_INTENT_TYPES = (
    MedKitResolveIntent,
    NiptonLotteryIntent,
    ThreeDogPayAndQueueReflexiveIntent,
    ThreeDogReflexiveResolveIntent,
)


def execute_p2_b2_02_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, MedKitResolveIntent):
        return intent.actor, execute_med_kit_resolve_intent(sink, intent)
    if isinstance(intent, NiptonLotteryIntent):
        return intent.actor, execute_nipton_lottery_intent(sink, intent)
    if isinstance(intent, ThreeDogPayAndQueueReflexiveIntent):
        return intent.actor, execute_three_dog_pay_and_queue_reflexive_intent(sink, intent)
    if isinstance(intent, ThreeDogReflexiveResolveIntent):
        return intent.actor, execute_three_dog_reflexive_resolve_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_02 intent {type(intent).__name__}")


# === p2_b6_33_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

UGLUK_NAME = "Uglúk of the White Hand"
UGLUK_TEMPLATE_ID = "p2-b6-33-ugluk-of-the-white-hand-v1"
UGLUK_OP = "p2_b6_33_ugluk_dies"
UGLUK_HANDLER_ID = "choice.p2_b6_33.ugluk_dies.v1"
UGLUK_CAPABILITY = "trigger.dies.ugluk_another_creature_counters_goblin_orc"
UGLUK_EVENT = "p2.b6_33.ugluk_of_the_white_hand.resolved"
UGLUK_STATS_KEY = "p2_b6_33_ugluk_records"

YOU_CANNOT_PASS_NAME = "You Cannot Pass!"
YOU_CANNOT_PASS_TEMPLATE_ID = "p2-b6-33-you-cannot-pass-v1"
YOU_CANNOT_PASS_OP = "p2_b6_33_you_cannot_pass"
YOU_CANNOT_PASS_HANDLER_ID = "choice.p2_b6_33.you_cannot_pass.v1"
YOU_CANNOT_PASS_CAPABILITY = "spell.you_cannot_pass.destroy_blocked_by_legendary"
YOU_CANNOT_PASS_EVENT = "p2.b6_33.you_cannot_pass.resolved"
YOU_CANNOT_PASS_STATS_KEY = "p2_b6_33_you_cannot_pass_records"
YOU_CANNOT_PASS_COMBAT_KEY = "p2_b6_33_block_events"

P2_B6_33_OPS: frozenset[str] = frozenset(
    {
        UGLUK_OP,
        YOU_CANNOT_PASS_OP,
    }
)

_BONUS_SUBTYPES: frozenset[str] = frozenset({"goblin", "orc"})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------















def _is_legendary_creature_type_line(type_line: str) -> bool:
    if not type_line:
        return False
    types, _, supertypes = type_parts(type_line)
    return "creature" in types and "legendary" in supertypes


def _is_legendary_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    return _is_legendary_creature_type_line(_card_type_line(host_or_query, card))


def _is_goblin_or_orc_type_line(type_line: str) -> bool:
    if not type_line:
        return False
    _, subtypes, _ = type_parts(type_line)
    return bool(_BONUS_SUBTYPES.intersection(subtypes))


def _has_keyword(host_or_query: Any, card: Any, keyword: str) -> bool:
    if card is None:
        return False
    target = str(keyword).strip().lower()
    if not target:
        return False
    raw = getattr(card, "temporary_keywords", None)
    if isinstance(raw, (list, tuple, set, frozenset)) and any(str(k).strip().lower() == target for k in raw):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get(target) is True:
            return True
        vals = ann.get("keywords")
        if (isinstance(vals, str) and vals.strip().lower() == target) or (
            isinstance(vals, (list, tuple, set, frozenset)) and any(str(k).strip().lower() == target for k in vals)
        ):
            return True
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rk = getattr(rec, "keywords", None)
        if isinstance(rk, (list, tuple, set, frozenset)) and any(str(k).strip().lower() == target for k in rk):
            return True
    return False








def _add_plus_one_counters(card: Any, count: int) -> int:
    if count <= 0:
        return int((getattr(card, "counters", None) or {}).get("+1/+1", 0))
    if card is None:
        return 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        new_total = int(counters.get("+1/+1", 0) or 0) + count
        counters["+1/+1"] = new_total
        return new_total
    new_counters = {"+1/+1": count}
    card.counters = new_counters
    return count


# ---------------------------------------------------------------------------
# Combat pairing helpers for You Cannot Pass!
# ---------------------------------------------------------------------------

def record_block_event(
    host_or_state: Any,
    blocker_ref: str,
    attacker_ref: str,
    *,
    blocker_is_legendary: bool | None = None,
    attacker_is_legendary: bool | None = None,
    turn_sequence: int | None = None,
) -> dict[str, Any]:
    """Record a block pairing for the current turn so You Cannot Pass! can
    determine whether a creature blocked or was blocked by a legendary creature
    this turn (CR 509.1, even if either creature later left combat).
    """
    state = _resolve_state(host_or_state)
    seq = _current_turn_sequence(host_or_state) if turn_sequence is None else int(turn_sequence)
    blocker = _card_by_object_id_or_ref(host_or_state, blocker_ref)
    attacker = _card_by_object_id_or_ref(host_or_state, attacker_ref)
    if blocker_is_legendary is None:
        blocker_is_legendary = _is_legendary_creature_card(host_or_state, blocker)
    if attacker_is_legendary is None:
        attacker_is_legendary = _is_legendary_creature_card(host_or_state, attacker)

    record = {
        "turn_sequence": seq,
        "blocker_ref": str(getattr(blocker, "ref", None) or blocker_ref),
        "blocker_object_id": str(getattr(blocker, "object_id", None) or ""),
        "attacker_ref": str(getattr(attacker, "ref", None) or attacker_ref),
        "attacker_object_id": str(getattr(attacker, "object_id", None) or ""),
        "blocker_is_legendary": bool(blocker_is_legendary),
        "attacker_is_legendary": bool(attacker_is_legendary),
    }

    players = getattr(state, "players", {}) or {}
    if players:
        seat = (
            getattr(blocker, "controller", None)
            or getattr(attacker, "controller", None)
            or next(iter(players.keys()))
        )
        pstate = players.get(seat) or next(iter(players.values()))
        _ensure_stats_list(pstate, YOU_CANNOT_PASS_COMBAT_KEY).append(dict(record))
    return record


def _iter_block_records_for_turn(host_or_query: Any, turn_sequence: int) -> list[Mapping[str, Any]]:
    state = _resolve_state(host_or_query)
    records: list[Mapping[str, Any]] = []
    players = getattr(state, "players", {}) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None) or {}
        bucket = stats.get(YOU_CANNOT_PASS_COMBAT_KEY)
        if not isinstance(bucket, (list, tuple)):
            continue
        for rec in bucket:
            if isinstance(rec, Mapping) and rec.get("turn_sequence") == turn_sequence:
                records.append(rec)
    return records


def _card_blocked_or_blocked_by_legendary_this_turn(
    host_or_query: Any,
    card: Any,
    turn_sequence: int | None = None,
) -> bool:
    if card is None:
        return False
    seq = _current_turn_sequence(host_or_query) if turn_sequence is None else int(turn_sequence)
    ref = str(getattr(card, "ref", "") or "")
    oid = str(getattr(card, "object_id", "") or "")

    # 1. Explicit stats records for this turn (survives leaving combat / LKI).
    for rec in _iter_block_records_for_turn(host_or_query, seq):
        b_ref = str(rec.get("blocker_ref") or "")
        b_oid = str(rec.get("blocker_object_id") or "")
        a_ref = str(rec.get("attacker_ref") or "")
        a_oid = str(rec.get("attacker_object_id") or "")
        is_blocker = (ref and ref == b_ref) or (oid and oid == b_oid)
        is_attacker = (ref and ref == a_ref) or (oid and oid == a_oid)
        if is_blocker and rec.get("attacker_is_legendary") is True:
            return True
        if is_attacker and rec.get("blocker_is_legendary") is True:
            return True

    # 2. Direct annotations stamped for the current turn.
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in (
            "blocked_legendary_turn",
            "blocked_by_legendary_turn",
            "blocked_or_blocked_by_legendary_turn",
        ):
            if ann.get(key) == seq:
                return True

    # 3. Live combat state pairings (if present).
    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    if combat is not None:
        blockers_map = getattr(combat, "blockers", None)
        if isinstance(blockers_map, Mapping):
            for attacker_id, blocker_ids in blockers_map.items():
                attacker_card = _card_by_object_id_or_ref(host_or_query, str(attacker_id))
                attacker_leg = _is_legendary_creature_card(host_or_query, attacker_card)
                blocker_list = blocker_ids if isinstance(blocker_ids, (list, tuple, set)) else (blocker_ids,)
                is_att = (oid and oid == str(attacker_id)) or (ref and ref == str(attacker_id))
                for bid in blocker_list:
                    b_card = _card_by_object_id_or_ref(host_or_query, str(bid))
                    b_leg = _is_legendary_creature_card(host_or_query, b_card)
                    is_blk = (oid and oid == str(bid)) or (ref and ref == str(bid))
                    if is_blk and attacker_leg:
                        return True
                    if is_att and b_leg:
                        return True

    return False


# ---------------------------------------------------------------------------
# Public legality helpers
# ---------------------------------------------------------------------------

def legal_you_cannot_pass_targets(
    host_or_query: Any,
    turn_sequence: int | None = None,
) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures that blocked or were blocked
    by a legendary creature this turn.
    """
    state = _resolve_state(host_or_query)
    seq = _current_turn_sequence(host_or_query) if turn_sequence is None else int(turn_sequence)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_battlefield_creature(host_or_query, card)
        and _card_blocked_or_blocked_by_legendary_this_turn(host_or_query, card, seq)
    ]
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class UglukDiesIntent:
    controller: str
    source_ref: str
    dying_ref: str
    dying_type_line: str = ""
    dying_controller: str = ""
    counter_count: int = 1
    capability: str = UGLUK_CAPABILITY


@dataclass(frozen=True)
class YouCannotPassIntent:
    controller: str
    source_ref: str
    target_ref: str
    turn_sequence: int = 0
    capability: str = YOU_CANNOT_PASS_CAPABILITY


P2_B6_33_INTENT_TYPES = (
    UglukDiesIntent,
    YouCannotPassIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_ugluk_dies(
    sink: Any,
    intent: UglukDiesIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    dying_card = _card_by_object_id_or_ref(sink, intent.dying_ref)

    # Guard: must be ANOTHER creature controlled by Uglúk's controller.
    dying_controller = intent.dying_controller or (
        str(getattr(dying_card, "controller", "") or "") if dying_card is not None else ""
    )
    is_self = False
    if intent.dying_ref and intent.source_ref and intent.dying_ref == intent.source_ref:
        is_self = True
    if (
        source_card is not None
        and dying_card is not None
        and str(getattr(source_card, "object_id", "")) == str(getattr(dying_card, "object_id", ""))
    ):
        is_self = True

    dying_tl = intent.dying_type_line or (
        _card_type_line(sink, dying_card) if dying_card is not None else ""
    )
    is_bonus = _is_goblin_or_orc_type_line(dying_tl)
    expected_counters = 2 if is_bonus else 1

    if is_self:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "dying_ref": intent.dying_ref,
            "applied": False,
            "reason": "self_death_does_not_trigger",
            "counters_added": 0,
            "is_goblin_or_orc": is_bonus,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, UGLUK_STATS_KEY).append(dict(details))
        _log_event(sink, actor, UGLUK_EVENT, f"{UGLUK_NAME}: ignored self death", details)
        return actor, details

    if dying_controller and dying_controller != actor:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "dying_ref": intent.dying_ref,
            "dying_controller": dying_controller,
            "applied": False,
            "reason": "not_controlled_by_source_controller",
            "counters_added": 0,
            "is_goblin_or_orc": is_bonus,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, UGLUK_STATS_KEY).append(dict(details))
        _log_event(sink, actor, UGLUK_EVENT, f"{UGLUK_NAME}: ignored opponent creature death", details)
        return actor, details

    if (
        source_card is None
        or getattr(source_card, "zone", None) != "battlefield"
        or getattr(source_card, "phased_out", False)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "dying_ref": intent.dying_ref,
            "applied": False,
            "reason": "source_not_on_battlefield",
            "counters_added": 0,
            "is_goblin_or_orc": is_bonus,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, UGLUK_STATS_KEY).append(dict(details))
        _log_event(sink, actor, UGLUK_EVENT, f"{UGLUK_NAME}: source left battlefield before resolution", details)
        return actor, details

    new_total = _add_plus_one_counters(source_card, expected_counters)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "dying_ref": intent.dying_ref,
        "dying_type_line": dying_tl,
        "applied": True,
        "is_goblin_or_orc": is_bonus,
        "counters_added": expected_counters,
        "total_plus_one_counters": new_total,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, UGLUK_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        UGLUK_EVENT,
        f"{UGLUK_NAME}: added {expected_counters} +1/+1 counter(s) (total {new_total})",
        details,
    )
    return actor, details


def _execute_you_cannot_pass(
    sink: Any,
    intent: YouCannotPassIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    target_card = _card_by_object_id_or_ref(sink, intent.target_ref)

    if not _is_battlefield_creature(sink, target_card):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "destroyed": False,
            "reason": "target_not_battlefield_creature",
            "turn_sequence": turn_seq,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, YOU_CANNOT_PASS_STATS_KEY).append(dict(details))
        _log_event(sink, actor, YOU_CANNOT_PASS_EVENT, f"{YOU_CANNOT_PASS_NAME}: target illegal (not a battlefield creature)", details)
        return actor, details

    if not _card_blocked_or_blocked_by_legendary_this_turn(sink, target_card, turn_seq):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "destroyed": False,
            "reason": "target_did_not_block_or_was_not_blocked_by_legendary",
            "turn_sequence": turn_seq,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, YOU_CANNOT_PASS_STATS_KEY).append(dict(details))
        _log_event(sink, actor, YOU_CANNOT_PASS_EVENT, f"{YOU_CANNOT_PASS_NAME}: target illegal (no legendary block this turn)", details)
        return actor, details

    if _has_keyword(sink, target_card, "indestructible"):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": str(target_card.ref),
            "destroyed": False,
            "reason": "indestructible",
            "turn_sequence": turn_seq,
        }
        pstate = getattr(state, "players", {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, YOU_CANNOT_PASS_STATS_KEY).append(dict(details))
        _log_event(sink, actor, YOU_CANNOT_PASS_EVENT, f"{YOU_CANNOT_PASS_NAME}: target is indestructible", details)
        return actor, details

    owner = str(getattr(target_card, "owner", None) or getattr(target_card, "controller", actor))
    _move_card_to_zone(sink, target_card, "graveyard", owner)
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target_card.ref),
        "target_owner": owner,
        "destroyed": True,
        "turn_sequence": turn_seq,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, YOU_CANNOT_PASS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        YOU_CANNOT_PASS_EVENT,
        f"{YOU_CANNOT_PASS_NAME}: destroyed {target_card.ref}",
        details,
    )
    return actor, details


def execute_p2_b6_33_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, UglukDiesIntent):
        return _execute_ugluk_dies(sink, intent)
    if isinstance(intent, YouCannotPassIntent):
        return _execute_you_cannot_pass(sink, intent)
    raise TypeError(f"Unsupported p2_b6_33 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_33_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_33_OPS:
        return None
    controller, source_ref, bound = _bind_source_fields(item, raw_effect, op)
    if op == UGLUK_OP:
        ctx = getattr(item, "context", None) or {}
        if not bound.get("dying_ref") and ctx.get("dying_ref"):
            bound["dying_ref"] = str(ctx["dying_ref"])
        if not bound.get("dying_type_line") and ctx.get("dying_type_line"):
            bound["dying_type_line"] = str(ctx["dying_type_line"])
        if not bound.get("dying_controller") and ctx.get("dying_controller"):
            bound["dying_controller"] = str(ctx["dying_controller"])
    return bound


__all__ = [
    "MED_KIT_ACTIVATE_HANDLER_ID",
    "MED_KIT_ACTIVATE_OP",
    "MED_KIT_CAPABILITY",
    "MED_KIT_CHOSEN_MODES_ANNOTATION",
    "MED_KIT_MODES",
    "MED_KIT_MODE_LABELS",
    "MED_KIT_NAME",
    "MED_KIT_ORACLE_ID",
    "MED_KIT_RADAWAY_TARGET_HANDLER_ID",
    "MED_KIT_RADAWAY_TARGET_OP",
    "MED_KIT_RUNTIME_DEPS",
    "MED_KIT_TEMPLATE_ID",
    "MedKitResolveIntent",
    "NIPTON_LOTTERY_CAPABILITY",
    "NIPTON_LOTTERY_HANDLER_ID",
    "NIPTON_LOTTERY_NAME",
    "NIPTON_LOTTERY_OP",
    "NIPTON_LOTTERY_ORACLE_ID",
    "NIPTON_LOTTERY_RUNTIME_DEPS",
    "NIPTON_LOTTERY_TEMPLATE_ID",
    "NiptonLotteryHandler",
    "NiptonLotteryIntent",
    "P2_B2_02_CAPABILITIES",
    "P2_B2_02_HANDLERS",
    "P2_B2_02_INTENT_TYPES",
    "P2_B2_02_OPS",
    "P2_B2_02_ORACLE_IDS",
    "THREE_DOG_ATTACK_HANDLER_ID",
    "THREE_DOG_ATTACK_OP",
    "THREE_DOG_CAPABILITY",
    "THREE_DOG_COPY_SNAPSHOT_CONTEXT",
    "THREE_DOG_NAME",
    "THREE_DOG_ORACLE_ID",
    "THREE_DOG_REFLEXIVE_RESOLVE_HANDLER_ID",
    "THREE_DOG_REFLEXIVE_RESOLVE_OP",
    "THREE_DOG_RUNTIME_DEPS",
    "THREE_DOG_TEMPLATE_ID",
    "ThreeDogPayAndQueueReflexiveIntent",
    "ThreeDogReflexiveResolveHandler",
    "ThreeDogReflexiveResolveIntent",
    "bind_p2_b2_02_effect",
    "execute_med_kit_resolve_intent",
    "execute_nipton_lottery_intent",
    "execute_p2_b2_02_intent",
    "execute_three_dog_pay_and_queue_reflexive_intent",
    "execute_three_dog_reflexive_resolve_intent",
    "med_kit_chosen_modes",
    "med_kit_unchosen_modes",
    "record_med_kit_mode",
]
