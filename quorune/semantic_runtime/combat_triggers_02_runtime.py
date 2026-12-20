"""Consolidated P2 Stage B runtime module: combat_triggers_02_runtime.

Bundles: p2_b2_04_runtime, p2_b5_35_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import card_has_semantic_capability, ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_effective_card_data_0d486ff2 as _effective_card_data
from .semantic_runtime_helpers_01 import shared_log_event_94dfe0c7 as _log_event


# === p2_b2_04_runtime ===
# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

IMMORTAL_OBLIGATION_NAME = "Immortal Obligation"
IMMORTAL_OBLIGATION_ORACLE_ID = "b34080fe-69d1-4cc9-9feb-c37762f26a23"
IMMORTAL_OBLIGATION_TEMPLATE_ID = "p2-b2-04-immortal-obligation-reanimate-v1"
IMMORTAL_OBLIGATION_CAPABILITY = "spell.reanimate.opponent_graveyard_duty_goad_and_restrict"
IMMORTAL_OBLIGATION_OP = "p2_b2_04_immortal_obligation_reanimate"
IMMORTAL_OBLIGATION_HANDLER_ID = "spell.p2-b2-04.immortal-obligation-reanimate.v1"
IMMORTAL_OBLIGATION_ANNOTATION = "p2_b2_04_immortal_obligation"
IMMORTAL_OBLIGATION_RUNTIME_DEPS: tuple[str, ...] = (
    "zone.reanimate.entry_counters",
    "counter.producer.fixed_effect",
    "combat.goad.fixed_instruction",
    "combat.attack.restriction.counter_bound_creature",
    "combat.declaration.typed_components",
    "target.revalidate_resolution",
)

INNOCUOUS_RESEARCHER_NAME = "Innocuous Researcher"
INNOCUOUS_RESEARCHER_ORACLE_ID = "ef764497-800e-4cbd-805e-7635919a983c"
INNOCUOUS_PARLEY_TEMPLATE_ID = "p2-b2-04-innocuous-researcher-parley-v1"
INNOCUOUS_PARLEY_CAPABILITY = "trigger.attack.parley_investigate_per_nonland_then_draw"
INNOCUOUS_PARLEY_OP = "p2_b2_04_innocuous_researcher_parley"
INNOCUOUS_PARLEY_HANDLER_ID = "trigger.p2-b2-04.innocuous-researcher-parley.v1"
INNOCUOUS_PARLEY_RUNTIME_DEPS: tuple[str, ...] = (
    "library.top.reveal_each_player_result",
    "keyword_action.investigate.fixed",
    "token.creation.fixed_definition",
    "zone.draw.library_to_hand",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)

INNOCUOUS_END_STEP_TEMPLATE_ID = "p2-b2-04-innocuous-researcher-end-step-v1"
INNOCUOUS_END_STEP_CAPABILITY = "trigger.end_step.optional_untap_lands_cant_cast_until_next_turn"
INNOCUOUS_END_STEP_OP = "p2_b2_04_innocuous_researcher_end_step"
INNOCUOUS_END_STEP_HANDLER_ID = "choice.p2-b2-04.innocuous-researcher-end-step.v1"
INNOCUOUS_END_STEP_RUNTIME_DEPS: tuple[str, ...] = (
    "permanent.untap.effect",
    "casting.prohibition.resolution_until_end_of_turn",
    "trigger.placement.apnap",
)

KAUST_NAME = "Kaust, Eyes of the Glade"
KAUST_ORACLE_ID = "af78c13f-67f8-42bf-b012-482a48af4f31"
KAUST_DAMAGE_TEMPLATE_ID = "p2-b2-04-kaust-combat-damage-draw-v1"
KAUST_DAMAGE_CAPABILITY = "trigger.combat_damage.creature_turned_face_up_this_turn_draw"
KAUST_DAMAGE_OP = "p2_b2_04_kaust_combat_damage_draw"
KAUST_DAMAGE_HANDLER_ID = "trigger.p2-b2-04.kaust-combat-damage-draw.v1"
KAUST_DAMAGE_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)

KAUST_TURN_UP_TEMPLATE_ID = "p2-b2-04-kaust-turn-face-up-v1"
KAUST_TURN_UP_CAPABILITY = "activated.tap.turn_target_face_down_attacking_creature_face_up"
KAUST_TURN_UP_OP = "p2_b2_04_kaust_turn_face_up"
KAUST_TURN_UP_HANDLER_ID = "activated.p2-b2-04.kaust-turn-face-up.v1"
KAUST_TURN_UP_RUNTIME_DEPS: tuple[str, ...] = (
    "permanent.face_up.effect",
    "target.revalidate_resolution",
)

P2_B2_04_CAPABILITIES: tuple[str, ...] = (
    IMMORTAL_OBLIGATION_CAPABILITY,
    INNOCUOUS_PARLEY_CAPABILITY,
    INNOCUOUS_END_STEP_CAPABILITY,
    KAUST_DAMAGE_CAPABILITY,
    KAUST_TURN_UP_CAPABILITY,
)

P2_B2_04_ORACLE_IDS: dict[str, str] = {
    IMMORTAL_OBLIGATION_NAME: IMMORTAL_OBLIGATION_ORACLE_ID,
    INNOCUOUS_RESEARCHER_NAME: INNOCUOUS_RESEARCHER_ORACLE_ID,
    KAUST_NAME: KAUST_ORACLE_ID,
}

P2_B2_04_OPS: frozenset[str] = frozenset({
    IMMORTAL_OBLIGATION_OP,
    INNOCUOUS_PARLEY_OP,
    INNOCUOUS_END_STEP_OP,
    KAUST_DAMAGE_OP,
    KAUST_TURN_UP_OP,
})


# ---------------------------------------------------------------------------
# Shared helpers (duty counter block restriction, expiry, face-up history)
# ---------------------------------------------------------------------------


def immortal_obligation_block_prohibits(state: Any, attacker: Any, blocker: Any) -> bool:
    """Return True if ``blocker`` has a duty counter from Immortal Obligation forbidding blocking ``attacker``."""
    del state
    if blocker is None or attacker is None or blocker.zone != "battlefield" or blocker.phased_out:
        return False
    if blocker.counters.get("duty", 0) <= 0:
        return False
    raw = blocker.annotations.get(IMMORTAL_OBLIGATION_ANNOTATION)
    if not isinstance(raw, list) or not raw:
        return False
    for entry in raw:
        if (
            isinstance(entry, Mapping)
            and entry.get("object_id") == blocker.object_id
            and entry.get("logical_object_id") == blocker.logical_object_id
            and entry.get("obligor") == attacker.controller
        ):
            return True
    return False


def expire_immortal_obligation_on_counter_loss(state: Any, card: Any, counter_name: str | None = None) -> None:
    """Remove Immortal Obligation goad & annotation when a creature's duty counter is gone."""
    del state
    if counter_name is not None and counter_name != "duty":
        return
    if card.counters.get("duty", 0) > 0 and counter_name is not None:
        return
    raw = card.annotations.get(IMMORTAL_OBLIGATION_ANNOTATION)
    if not isinstance(raw, list) or not raw:
        return
    obligors = {
        str(entry.get("obligor"))
        for entry in raw
        if isinstance(entry, Mapping)
        and entry.get("object_id") == card.object_id
        and entry.get("logical_object_id") == card.logical_object_id
        and entry.get("obligor")
    }
    if obligors:
        card.goaded_by = [d for d in card.goaded_by if d.player not in obligors]
    card.annotations.pop(IMMORTAL_OBLIGATION_ANNOTATION, None)


def source_was_turned_face_up_this_turn(
    host: Any,
    source_object_id: str | None,
    *,
    turn_sequence: int | None = None,
    before_event_id: int | None = None,
) -> bool:
    """Return True if ``source_object_id`` was turned face up on ``turn_sequence`` (before ``before_event_id``)."""
    if type(source_object_id) is not str or not source_object_id:
        return False
    target_turn = host.state.turn_sequence if turn_sequence is None else turn_sequence
    for ev in reversed(host.state.events):
        if ev.turn_sequence < target_turn:
            break
        if ev.turn_sequence != target_turn:
            continue
        if before_event_id is not None and ev.event_id >= before_event_id:
            continue
        if ev.code == "permanent.turn_face_up" and source_object_id in ev.changed_objects:
            return True
    return False


def _apnap_active_seats(host: Any) -> tuple[str, ...]:
    seats = list(host.active_seats)
    if not seats:
        return ()
    active = host.state.active_player
    if active in seats:
        idx = seats.index(active)
        return tuple(seats[idx:] + seats[:idx])
    return tuple(seats)


# ---------------------------------------------------------------------------
# Occurrence binders (invoked from stack_effect_binding.py)
# ---------------------------------------------------------------------------


def bind_p2_b2_04_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == IMMORTAL_OBLIGATION_OP:
        return bind_immortal_obligation(host, item, raw_effect)
    if op == INNOCUOUS_PARLEY_OP:
        return bind_innocuous_researcher_parley(host, item, raw_effect)
    if op == INNOCUOUS_END_STEP_OP:
        return bind_innocuous_researcher_end_step(host, item, raw_effect)
    if op == KAUST_DAMAGE_OP:
        return bind_kaust_combat_damage_draw(host, item, raw_effect)
    if op == KAUST_TURN_UP_OP:
        return bind_kaust_turn_face_up(host, item, raw_effect)
    return None


def bind_immortal_obligation(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    del host
    if item.context.get("currently_resolving") is not True:
        raise ValueError("Immortal Obligation requires a resolving spell")
    target = raw_effect.get("target")
    if type(target) is not str or not target or target.startswith("$"):
        targets = getattr(item, "targets", None) or ()
        if not targets:
            context_targets = item.context.get("targets") or ()
            targets = context_targets
        if not targets:
            raise ValueError("Immortal Obligation requires a bound target creature card")
        target = str(targets[0])
    return {
        "op": IMMORTAL_OBLIGATION_OP,
        "p2_b2_04_version": 1,
        "counter": str(raw_effect.get("counter") or "duty"),
        "target": target,
    }


def bind_innocuous_researcher_parley(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    del host, raw_effect
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Innocuous Researcher parley requires a resolving triggered ability")
    if item.context.get("event") != "creature.attacks":
        raise ValueError("Innocuous Researcher parley requires a creature.attacks occurrence")
    return {
        "op": INNOCUOUS_PARLEY_OP,
        "p2_b2_04_version": 1,
        "_controller": item.controller,
    }


def bind_innocuous_researcher_end_step(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    del host, raw_effect
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Innocuous Researcher end-step trigger requires a resolving triggered ability")
    return {
        "op": INNOCUOUS_END_STEP_OP,
        "p2_b2_04_version": 1,
        "player": item.controller,
        "optional": True,
    }


def bind_kaust_combat_damage_draw(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Kaust combat damage trigger requires a resolving triggered ability")
    if item.context.get("event") != "damage.dealt":
        raise ValueError("Kaust combat damage trigger requires a damage.dealt occurrence")
    source_types = {str(t).casefold() for t in (item.context.get("source_types") or ())}
    source_object_id = item.context.get("source_object_id")
    eligible = (
        item.context.get("combat") is True
        and item.context.get("target_kind") == "player"
        and item.context.get("source_controller") == item.controller
        and "creature" in source_types
        and source_was_turned_face_up_this_turn(
            host,
            source_object_id if isinstance(source_object_id, str) else None,
            before_event_id=(
                item.context.get("damage_event_sequence")
                if type(item.context.get("damage_event_sequence")) is int
                else None
            ),
        )
    )
    return {
        "op": KAUST_DAMAGE_OP,
        "p2_b2_04_version": 1,
        "draw": int(raw_effect.get("draw", 1)),
        "_eligible": eligible,
        "_controller": item.controller,
    }


def bind_kaust_turn_face_up(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    del host
    if item.context.get("currently_resolving") is not True:
        raise ValueError("Kaust turn-face-up ability requires a resolving stack item")
    target = raw_effect.get("target")
    if type(target) is not str or not target or target.startswith("$"):
        targets = getattr(item, "targets", None) or item.context.get("targets") or ()
        if not targets:
            raise ValueError("Kaust turn-face-up ability requires a bound target creature")
        target = str(targets[0])
    return {
        "op": KAUST_TURN_UP_OP,
        "p2_b2_04_version": 1,
        "target": target,
    }


# ---------------------------------------------------------------------------
# 1. Immortal Obligation
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ImmortalObligationIntent:
    actor: str
    stack_ref: str
    target_ref: str
    counter: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.target_ref, self.counter, self.reason)
        ):
            raise SemanticNodeError("Immortal Obligation intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class ImmortalObligationHandler:
    operation: str = IMMORTAL_OBLIGATION_OP
    handler_id: str = IMMORTAL_OBLIGATION_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.reanimate"
    rule_references: tuple[str, ...] = ("115.1", "122.6a", "400.7", "611.2b", "701.38")
    capability_dependencies: tuple[str, ...] = IMMORTAL_OBLIGATION_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Immortal Obligation requires a resolving stack spell")
        actor = context.query.require_active_seat(context.actor)
        target_ref = effect.get("target")
        counter = str(effect.get("counter") or "duty")
        if type(target_ref) is not str or not target_ref or counter != "duty":
            raise SemanticNodeError("Immortal Obligation effect is malformed")
        intent = ImmortalObligationIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            target_ref=target_ref,
            counter=counter,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_immortal_obligation_intent(sink: Any, intent: ImmortalObligationIntent) -> dict[str, Any]:
    """Return opponent's graveyard creature under their control with a duty counter, goad, and restrictions."""
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..continuous_effect_state import commit_continuous_effect
    from ..counter_bound_attack_model import ResolvedCounterBoundAttackRestriction
    from ..entry_counter_model import EffectEntryCounter
    from ..entity_models import GoadDesignation
    from .intents import ZoneMoveIntent
    from .permanent_goad_control import PERMANENT_GOAD_EXPIRES_AT_TURNS_BEGUN

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Immortal Obligation requires its current resolving stack spell")

    card = sink._resolve_object(intent.actor, intent.target_ref, zones={"graveyard"})
    if card is None or card.zone != "graveyard" or card.owner == intent.actor:
        return {"reanimated": None, "duty_counter": 0, "goaded": False}
    card_types, _, _ = sink._type_parts(str(sink._effective_card_data(card).get("type_line") or ""))
    if "creature" not in card_types:
        return {"reanimated": None, "duty_counter": 0, "goaded": False}

    owner = card.owner
    old_object_id = card.object_id
    old_zcc = card.zone_change_counter
    zone_intent = ZoneMoveIntent(
        actor=intent.actor,
        object_ref=card.ref,
        expected_zones=("graveyard",),
        destination="battlefield",
        reason=intent.reason,
        new_controller=owner,
        owned_only=False,
        tapped_policy="untapped",
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
        effect_entry_counters=(
            EffectEntryCounter(intent.counter, 1, intent.actor, intent.stack_ref, "122.6a"),
        ),
    )
    sink.move_object_intent(zone_intent)

    entered = next(
        (
            c for c in sink.state.cards.values()
            if c.zone == "battlefield"
            and c.logical_object_id == card.logical_object_id
            and (c.object_id != old_object_id or c.zone_change_counter > old_zcc)
        ),
        None,
    )
    if entered is None:
        return {"reanimated": None, "duty_counter": 0, "goaded": False}

    duty_count = entered.counters.get("duty", 0)
    if duty_count <= 0:
        # Replacement effect (e.g. Solemnity) prevented the duty counter; obligation never applies.
        return {"reanimated": entered.ref, "duty_counter": 0, "goaded": False}

    # Record obligation annotation for block restriction & counter-loss cleanup.
    entries = list(entered.annotations.get(IMMORTAL_OBLIGATION_ANNOTATION) or ())
    entries = [
        e for e in entries
        if not (isinstance(e, Mapping) and e.get("obligor") == intent.actor and e.get("object_id") == entered.object_id)
    ]
    entries.append({
        "obligor": intent.actor,
        "object_id": entered.object_id,
        "logical_object_id": entered.logical_object_id,
    })
    entered.annotations[IMMORTAL_OBLIGATION_ANNOTATION] = entries

    # Attack restriction via canonical counter-bound attack journal entry (expires on counter loss or LTB).
    identity = ContinuousObjectIdentity(entered.object_id, entered.logical_object_id)
    attack_rule = ResolvedCounterBoundAttackRestriction(
        sink._next_ref("CE"),
        intent.stack_ref,
        sink._next_zone_timestamp(),
        identity,
        intent.actor,
        "duty",
    )
    commit_continuous_effect(sink.state, attack_rule)

    # Goad while the creature has a duty counter (unless a goad prohibition prevents it).
    goaded = False
    entered_types, _, _ = sink._type_parts(str(sink._effective_card_data(entered).get("type_line") or ""))
    if "creature" in entered_types and sink._goad_prohibition_source(entered) is None:
        entered.goaded_by = [d for d in entered.goaded_by if d.player != intent.actor]
        entered.goaded_by.append(
            GoadDesignation(
                player=intent.actor,
                expires_at_turns_begun=PERMANENT_GOAD_EXPIRES_AT_TURNS_BEGUN,
                created_turn_sequence=sink.state.turn_sequence,
            )
        )
        goaded = True

    sink._log(
        intent.actor,
        "permanent.immortal_obligation",
        f"{entered.printed_name} returned under {owner}'s control with a duty counter.",
        {
            "object": entered.ref,
            "owner": owner,
            "obligor": intent.actor,
            "duty_counters": duty_count,
            "goaded": goaded,
            "attack_restriction_id": attack_rule.effect_id,
        },
        importance=2,
        changed_objects=[entered.object_id],
        changed_players=[owner, intent.actor],
    )
    return {"reanimated": entered.ref, "duty_counter": duty_count, "goaded": goaded}


# ---------------------------------------------------------------------------
# 2. Innocuous Researcher (Parley + End-Step Untap/Cast Lock)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class InnocuousResearcherParleyIntent:
    actor: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Innocuous Researcher parley intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class InnocuousResearcherParleyHandler:
    operation: str = INNOCUOUS_PARLEY_OP
    handler_id: str = INNOCUOUS_PARLEY_HANDLER_ID
    schema_version: int = 1
    family: str = "library.parley"
    rule_references: tuple[str, ...] = ("508.1", "603.2", "701.16a", "701.20")
    capability_dependencies: tuple[str, ...] = INNOCUOUS_PARLEY_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        del effect
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Innocuous Researcher parley requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        intent = InnocuousResearcherParleyIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_innocuous_researcher_parley_intent(
    sink: Any,
    intent: InnocuousResearcherParleyIntent,
) -> dict[str, Any]:
    """Parley: each player reveals top card, controller investigates per nonland, then each draws."""
    from ..fixed_token_production import clue_token_effect
    from ..token_creation import create_tokens

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Innocuous Researcher parley requires its current resolving stack trigger")

    seats = _apnap_active_seats(sink)
    revealed: list[dict[str, Any]] = []
    nonland_count = 0

    for seat in seats:
        library = sink.state.players[seat].zones.get("library", [])
        if not library:
            continue
        top_card = sink.state.cards.get(library[-1])
        if top_card is None:
            continue
        for viewer in sink.seats:
            if viewer not in top_card.revealed_to:
                top_card.revealed_to.append(viewer)
            if viewer not in top_card.known_to:
                top_card.known_to.append(viewer)
        data = sink._effective_card_data(top_card)
        types, _, _ = sink._type_parts(str(data.get("type_line") or ""))
        is_land = "land" in types
        if not is_land:
            nonland_count += 1
        revealed.append({
            "player": seat,
            "card": top_card.ref,
            "name": top_card.printed_name,
            "oracle_id": top_card.oracle_id,
            "is_land": is_land,
        })
        sink._log(
            seat,
            "library.reveal_top",
            f"{seat} revealed {top_card.printed_name} from the top of their library.",
            {"player": seat, "card": top_card.ref, "name": top_card.printed_name, "is_land": is_land},
            importance=1,
            changed_objects=[top_card.object_id],
            changed_players=[seat],
        )

    clues_created: list[str] = []
    if nonland_count > 0:
        clue = clue_token_effect(1)
        for _ in range(nonland_count):
            created = create_tokens(
                sink,
                intent.actor,
                name=str(clue["name"]),
                quantity=1,
                tapped=False,
                characteristics=dict(clue["characteristics"]),
                reason=f"{intent.reason} (parley investigate)",
            )
            clues_created.extend(created)

    drawn_players: list[str] = []
    for seat in seats:
        if sink.state.players[seat].in_game:
            sink.draw(seat, 1, reason=f"{intent.reason} (parley)")
            drawn_players.append(seat)

    return {
        "revealed": tuple(revealed),
        "nonland_count": nonland_count,
        "clues_created": tuple(clues_created),
        "drawn_players": tuple(drawn_players),
    }


@dataclass(frozen=True, slots=True)
class InnocuousResearcherEndStepIntent:
    actor: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Innocuous Researcher end-step intent requires nonempty identities")


def execute_innocuous_researcher_end_step_intent(
    sink: Any,
    intent: InnocuousResearcherEndStepIntent,
) -> dict[str, Any]:
    """Atomically untap all lands controller controls and prohibit them from casting spells until next turn."""
    from ..rules.temporary_cast_restrictions import apply_temporary_cast_restriction
    from ..temporary_cast_rule_model import TemporaryCastRestrictionSpec

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Innocuous Researcher end-step requires its current resolving stack trigger")

    untapped: list[str] = []
    for card in sink.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != intent.actor or not card.tapped:
            continue
        types, _, _ = sink._type_parts(str(sink._effective_card_data(card).get("type_line") or ""))
        if "land" not in types:
            continue
        card.tapped = False
        untapped.append(card.ref)
        sink._log(
            intent.actor,
            "permanent.untap",
            f"{card.printed_name} untapped.",
            {"object": card.ref, "controller": intent.actor, "reason": intent.reason},
            importance=1,
            changed_objects=[card.object_id],
        )

    restriction = TemporaryCastRestrictionSpec("target", "any", schema_version=4)
    effect_id = apply_temporary_cast_restriction(
        sink,
        actor=intent.actor,
        restriction=restriction,
        target_player=intent.actor,
        source_id=intent.stack_ref,
    )
    return {"untapped_lands": tuple(untapped), "cast_restriction_id": effect_id}


# ---------------------------------------------------------------------------
# 3. Kaust, Eyes of the Glade
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class KaustCombatDamageDrawIntent:
    actor: str
    stack_ref: str
    draw: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Kaust combat damage draw intent requires nonempty identities")
        if type(self.draw) is not int or self.draw < 0:
            raise SemanticNodeError("Kaust draw count must be a nonnegative integer")


@dataclass(frozen=True, slots=True)
class KaustCombatDamageDrawHandler:
    operation: str = KAUST_DAMAGE_OP
    handler_id: str = KAUST_DAMAGE_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.draw"
    rule_references: tuple[str, ...] = ("510.1", "603.2", "708.8")
    capability_dependencies: tuple[str, ...] = KAUST_DAMAGE_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Kaust combat damage draw requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        eligible = bool(effect.get("_eligible", False))
        draw = int(effect.get("draw", 1)) if eligible else 0
        if draw < 0:
            raise SemanticNodeError("Kaust draw count must be nonnegative")
        intent = KaustCombatDamageDrawIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            draw=draw,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_kaust_combat_damage_draw_intent(
    sink: Any,
    intent: KaustCombatDamageDrawIntent,
) -> int:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Kaust combat damage draw requires its current resolving stack trigger")
    if intent.draw <= 0:
        return 0
    sink.draw(intent.actor, intent.draw, reason=intent.reason)
    return intent.draw


@dataclass(frozen=True, slots=True)
class KaustTurnFaceUpIntent:
    actor: str
    stack_ref: str
    target_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.target_ref, self.reason)):
            raise SemanticNodeError("Kaust turn-face-up intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class KaustTurnFaceUpHandler:
    operation: str = KAUST_TURN_UP_OP
    handler_id: str = KAUST_TURN_UP_HANDLER_ID
    schema_version: int = 1
    family: str = "permanent.face_up"
    rule_references: tuple[str, ...] = ("115.1", "508.1", "602.2", "708.8")
    capability_dependencies: tuple[str, ...] = KAUST_TURN_UP_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Kaust turn-face-up requires a resolving stack ability")
        actor = context.query.require_active_seat(context.actor)
        target_ref = effect.get("target")
        if type(target_ref) is not str or not target_ref:
            raise SemanticNodeError("Kaust turn-face-up target is malformed")
        intent = KaustTurnFaceUpIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            target_ref=target_ref,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_kaust_turn_face_up_intent(sink: Any, intent: KaustTurnFaceUpIntent) -> str | None:
    """Turn target face-down attacking creature controlled by ``intent.actor`` face up."""
    from ..combat_relationship_state import current_attacker
    from ..rules.morph_actions import dispatch_permanent_turn_face_up
    from ..zone_transitions import ZoneTransitionOwner

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Kaust turn-face-up requires its current resolving stack ability")

    card = sink._resolve_object(intent.actor, intent.target_ref, zones={"battlefield"})
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.controller != intent.actor
        or not card.face_down
        or not current_attacker(sink.state.combat, card)
    ):
        return None
    card_types, _, _ = sink._type_parts(str(sink._effective_card_data(card).get("type_line") or ""))
    if "creature" not in card_types:
        return None

    if not ZoneTransitionOwner(sink).turn_face_up(card, viewers=tuple(sink.seats)):
        return card.ref
    sink._log(
        intent.actor,
        "permanent.turn_face_up",
        f"{intent.actor} turned {card.ref} {card.printed_name} face up.",
        {"object": card.ref, "actor": intent.actor, "controller": card.controller, "reason": intent.reason},
        changed_objects=[card.object_id],
        changed_players=[card.controller],
        importance=1,
    )
    dispatch_permanent_turn_face_up(sink, card, intent.actor)
    return card.ref


# ---------------------------------------------------------------------------
# Bundle registration exports
# ---------------------------------------------------------------------------

P2_B2_04_HANDLERS = (
    ImmortalObligationHandler(),
    InnocuousResearcherParleyHandler(),
    KaustCombatDamageDrawHandler(),
    KaustTurnFaceUpHandler(),
)

P2_B2_04_INTENT_TYPES = (
    ImmortalObligationIntent,
    InnocuousResearcherParleyIntent,
    InnocuousResearcherEndStepIntent,
    KaustCombatDamageDrawIntent,
    KaustTurnFaceUpIntent,
)


def execute_p2_b2_04_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, ImmortalObligationIntent):
        return intent.actor, execute_immortal_obligation_intent(sink, intent)
    if isinstance(intent, InnocuousResearcherParleyIntent):
        return intent.actor, execute_innocuous_researcher_parley_intent(sink, intent)
    if isinstance(intent, InnocuousResearcherEndStepIntent):
        return intent.actor, execute_innocuous_researcher_end_step_intent(sink, intent)
    if isinstance(intent, KaustCombatDamageDrawIntent):
        return intent.actor, execute_kaust_combat_damage_draw_intent(sink, intent)
    if isinstance(intent, KaustTurnFaceUpIntent):
        return intent.actor, execute_kaust_turn_face_up_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_04 intent {type(intent).__name__}")


# === p2_b5_35_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

WISECRACK_ORACLE_ID = "e9c9a445-4386-4616-ad00-f08064d73dcd"
WISECRACK_NAME = "Wisecrack"
WISECRACK_TEMPLATE_ID = "p2-b5-35-wisecrack-v1"
WISECRACK_OP = "p2_b5_35_wisecrack"
WISECRACK_HANDLER_ID = "choice.p2_b5_35.wisecrack.v1"
WISECRACK_CAPABILITY = "spell.wisecrack.target_creature_deals_power_to_self_attacking_2_to_controller"
WISECRACK_EVENT = "p2.b5_35.wisecrack.resolved"
WISECRACK_ATTACKING_DAMAGE = 2

X23_DEADLY_WEAPON_ORACLE_ID = "2b4dd121-b477-42ff-9dd1-5d0f957a509d"
X23_DEADLY_WEAPON_NAME = "X-23, Deadly Weapon"
X23_DEADLY_WEAPON_TEMPLATE_ID = "p2-b5-35-x23-deadly-weapon-v1"
X23_DEADLY_WEAPON_OP = "p2_b5_35_x23_deadly_weapon"
X23_DEADLY_WEAPON_HANDLER_ID = "choice.p2_b5_35.x23_deadly_weapon.v1"
X23_DEADLY_WEAPON_CAPABILITY = "trigger.etb.x23_other_mutant_counters_both"
X23_DEADLY_WEAPON_EVENT = "p2.b5_35.x23_deadly_weapon.resolved"

P2_B5_35_ORACLE_IDS: dict[str, str] = {
    WISECRACK_NAME: WISECRACK_ORACLE_ID,
    X23_DEADLY_WEAPON_NAME: X23_DEADLY_WEAPON_ORACLE_ID,
}

P2_B5_35_OPS: frozenset[str] = frozenset(
    {
        WISECRACK_OP,
        X23_DEADLY_WEAPON_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------











def _card_has_type(host_or_query: Any, card: Any, card_type: str) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    types, _subtypes, _supertypes = type_parts(type_line)
    return card_type.lower() in types


def _card_has_subtype(host_or_query: Any, card: Any, subtype: str) -> bool:
    if card is None:
        return False
    data = _effective_card_data(host_or_query, card)
    type_line = str(data.get("type_line") or getattr(card, "type_line", "") or "")
    _types, subtypes, _supertypes = type_parts(type_line)
    return subtype.lower() in subtypes


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "creature")


def _card_is_mutant(host_or_query: Any, card: Any) -> bool:
    return _card_has_subtype(host_or_query, card, "mutant")


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    return _card_is_creature(host_or_query, card)


def _numeric_power(host_or_query: Any, card: Any) -> int:
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        try:
            return int(stat_fn(card.object_id, "power"))
        except Exception:
            pass
    data = _effective_card_data(host_or_query, card)
    raw = data.get("power")
    base = 0
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        base = int(raw)
    elif isinstance(raw, str):
        stripped = raw.strip()
        if stripped.lstrip("-").isdigit():
            base = int(stripped)
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def _is_creature_attacking(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is currently declared as an attacking creature."""
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    if bool(getattr(card, "attacking", False)):
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and bool(annotations.get("attacking")):
        return True
    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    if combat is None:
        return False
    attackers = getattr(combat, "attackers", None)
    if isinstance(attackers, Mapping):
        return (oid and oid in attackers) or (ref and ref in attackers)
    if isinstance(attackers, (list, tuple, set, frozenset)):
        return (oid and oid in attackers) or (ref and ref in attackers)
    return False


def _add_plus_one_counter(card: Any, count: int = 1) -> int:
    """Add ``count`` +1/+1 counters to ``card`` and return the new total."""
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters) if isinstance(counters, Mapping) else {}
        card.counters = counters
    new_val = int(counters.get("+1/+1", 0) or 0) + count
    counters["+1/+1"] = new_val
    return new_val




# ---------------------------------------------------------------------------
# Public query & trigger helpers
# ---------------------------------------------------------------------------

def legal_creatures_on_battlefield(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures currently on any battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and _card_is_creature(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def is_other_mutant_entered_for_x23(
    host_or_query: Any,
    source_card: Any,
    entering_card: Any,
) -> bool:
    """Return True if ``entering_card`` triggers ``X-23, Deadly Weapon``."""
    if source_card is None or entering_card is None:
        return False
    if getattr(source_card, "zone", None) != "battlefield":
        return False
    if getattr(entering_card, "zone", None) != "battlefield":
        return False
    if str(getattr(entering_card, "object_id", "")) == str(getattr(source_card, "object_id", "")):
        return False
    source_controller = str(getattr(source_card, "controller", "") or "")
    entering_controller = str(getattr(entering_card, "controller", "") or "")
    if not source_controller or source_controller != entering_controller:
        return False
    return _card_is_mutant(host_or_query, entering_card)


def collect_x23_deadly_weapon_triggers(
    host_or_query: Any,
    entering_card: Any,
) -> list[dict[str, Any]]:
    """Collect trigger dicts for every ``X-23, Deadly Weapon`` on the
    battlefield that sees ``entering_card`` enter."""
    if entering_card is None:
        return []
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    turn_seq = _current_turn_sequence(host_or_query)
    triggers: list[dict[str, Any]] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is None:
                continue
            if not card_has_semantic_capability(card, X23_DEADLY_WEAPON_CAPABILITY, host=host_or_query):
                continue
            if is_other_mutant_entered_for_x23(host_or_query, card, entering_card):
                triggers.append(
                    {
                        "op": X23_DEADLY_WEAPON_OP,
                        "p2_b5_35_version": 1,
                        "controller": str(card.controller),
                        "source_ref": str(card.ref),
                        "source_object_id": str(card.object_id),
                        "entering_ref": str(entering_card.ref),
                        "entering_object_id": str(entering_card.object_id),
                        "turn_sequence": turn_seq,
                    }
                )
    return triggers


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WisecrackIntent:
    source_ref: str
    controller: str
    target_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class X23DeadlyWeaponIntent:
    source_ref: str
    controller: str
    entering_ref: str
    turn_sequence: int = 0


P2_B5_35_INTENT_TYPES = (
    WisecrackIntent,
    X23DeadlyWeaponIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_35_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_35_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid)
    turn_seq = _current_turn_sequence(host)

    if op == WISECRACK_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "legal_creature_refs": list(legal_creatures_on_battlefield(host)),
            "turn_sequence": turn_seq,
        }

    ctx = getattr(item, "context", None)
    entering_ref = str(raw_effect.get("entering_ref") or "")
    if not entering_ref and isinstance(ctx, Mapping):
        entering_ref = str(ctx.get("entering_ref") or "")
    return {
        **dict(raw_effect),
        "op": op,
        "source_ref": source_ref,
        "controller": controller,
        "entering_ref": entering_ref,
        "turn_sequence": turn_seq,
    }


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_wisecrack(
    sink: Any,
    intent: WisecrackIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)

    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "target_controller": "",
            "self_damage": 0,
            "was_attacking": False,
            "controller_damage": 0,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            WISECRACK_EVENT,
            f"{WISECRACK_NAME}: fizzled (target {intent.target_ref} is not a legal creature)",
            details,
        )
        return actor, details

    target_controller = str(getattr(target, "controller", "") or "")
    power = _numeric_power(sink, target)
    self_damage = max(0, power)
    if self_damage > 0:
        current_marked = int(getattr(target, "marked_damage", 0) or 0)
        target.marked_damage = current_marked + self_damage

    was_attacking = _is_creature_attacking(sink, target)
    controller_damage = 0
    if was_attacking and target_controller:
        players = getattr(state, "players", {}) or {}
        target_player = players.get(target_controller)
        if target_player is not None:
            current_life = int(getattr(target_player, "life", 0) or 0)
            target_player.life = current_life - WISECRACK_ATTACKING_DAMAGE
            controller_damage = WISECRACK_ATTACKING_DAMAGE

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_controller": target_controller,
        "self_damage": self_damage,
        "was_attacking": was_attacking,
        "controller_damage": controller_damage,
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{WISECRACK_NAME}: {target.ref} dealt {self_damage} damage to itself"
        + (
            f" and {WISECRACK_NAME} dealt {controller_damage} damage to {target_controller}"
            if controller_damage
            else ""
        )
    )
    _log_event(sink, actor, WISECRACK_EVENT, summary, details)
    return actor, details


def _execute_x23_deadly_weapon(
    sink: Any,
    intent: X23DeadlyWeaponIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    entering_card = _card_by_object_id_or_ref(sink, intent.entering_ref)

    if entering_card is None:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "entering_ref": intent.entering_ref,
            "entering_got_counter": False,
            "self_got_counter": False,
            "applied": False,
            "reason": "entering_card_not_found",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            X23_DEADLY_WEAPON_EVENT,
            f"{X23_DEADLY_WEAPON_NAME}: entering card {intent.entering_ref} not found",
            details,
        )
        return actor, details

    if (
        source_card is not None
        and str(getattr(entering_card, "object_id", "")) == str(getattr(source_card, "object_id", ""))
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "entering_ref": str(entering_card.ref),
            "entering_got_counter": False,
            "self_got_counter": False,
            "applied": False,
            "reason": "self_entry_ignored",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            X23_DEADLY_WEAPON_EVENT,
            f"{X23_DEADLY_WEAPON_NAME}: ignored self entry",
            details,
        )
        return actor, details

    entering_controller = str(getattr(entering_card, "controller", "") or "")
    if actor and entering_controller and entering_controller != actor:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "entering_ref": str(entering_card.ref),
            "entering_got_counter": False,
            "self_got_counter": False,
            "applied": False,
            "reason": "not_controlled_by_trigger_controller",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            X23_DEADLY_WEAPON_EVENT,
            f"{X23_DEADLY_WEAPON_NAME}: ignored opponent's permanent {entering_card.ref}",
            details,
        )
        return actor, details

    if not _card_is_mutant(sink, entering_card):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "entering_ref": str(entering_card.ref),
            "entering_got_counter": False,
            "self_got_counter": False,
            "applied": False,
            "reason": "not_a_mutant",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            X23_DEADLY_WEAPON_EVENT,
            f"{X23_DEADLY_WEAPON_NAME}: ignored non-Mutant {entering_card.ref}",
            details,
        )
        return actor, details

    entering_got_counter = False
    if getattr(entering_card, "zone", None) == "battlefield":
        _add_plus_one_counter(entering_card, 1)
        entering_got_counter = True

    self_got_counter = False
    if source_card is not None and getattr(source_card, "zone", None) == "battlefield":
        _add_plus_one_counter(source_card, 1)
        self_got_counter = True

    applied = entering_got_counter or self_got_counter
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "entering_ref": str(entering_card.ref),
        "entering_got_counter": entering_got_counter,
        "self_got_counter": self_got_counter,
        "applied": applied,
        "reason": "ok" if applied else "both_left_battlefield",
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        X23_DEADLY_WEAPON_EVENT,
        (
            f"{X23_DEADLY_WEAPON_NAME}: put +1/+1 counter on "
            f"entering={entering_got_counter}, self={self_got_counter}"
        ),
        details,
    )
    return actor, details


def execute_p2_b5_35_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WisecrackIntent):
        return _execute_wisecrack(sink, intent)
    if isinstance(intent, X23DeadlyWeaponIntent):
        return _execute_x23_deadly_weapon(sink, intent)
    raise TypeError(f"Unsupported p2_b5_35 intent: {type(intent).__name__}")


__all__ = [
    "IMMORTAL_OBLIGATION_ANNOTATION",
    "IMMORTAL_OBLIGATION_CAPABILITY",
    "IMMORTAL_OBLIGATION_HANDLER_ID",
    "IMMORTAL_OBLIGATION_NAME",
    "IMMORTAL_OBLIGATION_OP",
    "IMMORTAL_OBLIGATION_ORACLE_ID",
    "IMMORTAL_OBLIGATION_RUNTIME_DEPS",
    "IMMORTAL_OBLIGATION_TEMPLATE_ID",
    "INNOCUOUS_END_STEP_CAPABILITY",
    "INNOCUOUS_END_STEP_HANDLER_ID",
    "INNOCUOUS_END_STEP_OP",
    "INNOCUOUS_END_STEP_RUNTIME_DEPS",
    "INNOCUOUS_END_STEP_TEMPLATE_ID",
    "INNOCUOUS_PARLEY_CAPABILITY",
    "INNOCUOUS_PARLEY_HANDLER_ID",
    "INNOCUOUS_PARLEY_OP",
    "INNOCUOUS_PARLEY_RUNTIME_DEPS",
    "INNOCUOUS_PARLEY_TEMPLATE_ID",
    "INNOCUOUS_RESEARCHER_NAME",
    "INNOCUOUS_RESEARCHER_ORACLE_ID",
    "KAUST_DAMAGE_CAPABILITY",
    "KAUST_DAMAGE_HANDLER_ID",
    "KAUST_DAMAGE_OP",
    "KAUST_DAMAGE_RUNTIME_DEPS",
    "KAUST_DAMAGE_TEMPLATE_ID",
    "KAUST_NAME",
    "KAUST_ORACLE_ID",
    "KAUST_TURN_UP_CAPABILITY",
    "KAUST_TURN_UP_HANDLER_ID",
    "KAUST_TURN_UP_OP",
    "KAUST_TURN_UP_RUNTIME_DEPS",
    "KAUST_TURN_UP_TEMPLATE_ID",
    "ImmortalObligationHandler",
    "ImmortalObligationIntent",
    "InnocuousResearcherEndStepIntent",
    "InnocuousResearcherParleyHandler",
    "InnocuousResearcherParleyIntent",
    "KaustCombatDamageDrawHandler",
    "KaustCombatDamageDrawIntent",
    "KaustTurnFaceUpHandler",
    "KaustTurnFaceUpIntent",
    "P2_B2_04_CAPABILITIES",
    "P2_B2_04_HANDLERS",
    "P2_B2_04_INTENT_TYPES",
    "P2_B2_04_OPS",
    "P2_B2_04_ORACLE_IDS",
    "bind_immortal_obligation",
    "bind_innocuous_researcher_end_step",
    "bind_innocuous_researcher_parley",
    "bind_kaust_combat_damage_draw",
    "bind_kaust_turn_face_up",
    "bind_p2_b2_04_effect",
    "execute_immortal_obligation_intent",
    "execute_innocuous_researcher_end_step_intent",
    "execute_innocuous_researcher_parley_intent",
    "execute_kaust_combat_damage_draw_intent",
    "execute_kaust_turn_face_up_intent",
    "execute_p2_b2_04_intent",
    "expire_immortal_obligation_on_counter_loss",
    "immortal_obligation_block_prohibits",
    "source_was_turned_face_up_this_turn",
]
