"""Consolidated P2 Stage B runtime module: combat_triggers_12_runtime.

Bundles: p2_b2_07_runtime, p2_b6_25_runtime
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref


# === p2_b2_07_runtime ===
# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

UNEXPLAINED_ABSENCE_NAME = "Unexplained Absence"
UNEXPLAINED_ABSENCE_ORACLE_ID = "71faaee5-70ff-449c-85c8-560eb189a0a7"
UNEXPLAINED_ABSENCE_TEMPLATE_ID = "p2-b2-07-unexplained-absence-exile-cloak-v1"
UNEXPLAINED_ABSENCE_CAPABILITY = "spell.resolve.for_each_player_exile_nonland_cloak"
UNEXPLAINED_ABSENCE_OP = "p2_b2_07_unexplained_absence_exile_cloak"
UNEXPLAINED_ABSENCE_HANDLER_ID = "choice.p2-b2-07.unexplained-absence-exile-cloak.v1"
UNEXPLAINED_ABSENCE_RUNTIME_DEPS: tuple[str, ...] = (
    "keyword_action.cloak.library",
)

WHISPERING_SNITCH_NAME = "Whispering Snitch"
WHISPERING_SNITCH_ORACLE_ID = "b6836023-4475-415e-9671-980d9eb6e762"
WHISPERING_SNITCH_TEMPLATE_ID = "p2-b2-07-whispering-snitch-first-surveil-drain-v1"
WHISPERING_SNITCH_CAPABILITY = "trigger.surveil.first_each_turn_drain_opponents"
WHISPERING_SNITCH_OP = "p2_b2_07_whispering_snitch_first_surveil_drain"
WHISPERING_SNITCH_HANDLER_ID = "trigger.p2-b2-07.whispering-snitch-first-surveil-drain.v1"
WHISPERING_SNITCH_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

NACATL_NAME = "Nacatl War-Pride"
NACATL_ORACLE_ID = "692fdca7-0eff-4d2d-b744-213b6f6e18fb"
NACATL_STATIC_TEMPLATE_ID = "p2-b2-07-nacatl-must-be-blocked-by-one-v1"
NACATL_STATIC_CAPABILITY = "combat.requirement.must_be_blocked_by_exactly_one"
NACATL_STATIC_OP = "p2_b2_07_nacatl_must_be_blocked_by_one"
NACATL_STATIC_RUNTIME_DEPS: tuple[str, ...] = (
    "combat.declaration.typed_components",
)
NACATL_MUST_BLOCK_ONE_LINE = "this creature must be blocked by exactly one creature if able."

NACATL_ATTACK_TEMPLATE_ID = "p2-b2-07-nacatl-attack-copies-exile-end-step-v1"
NACATL_ATTACK_CAPABILITY = "trigger.attack.create_copy_per_defender_creature_exile_end_step"
NACATL_ATTACK_OP = "p2_b2_07_nacatl_attack_copies"
NACATL_ATTACK_HANDLER_ID = "choice.p2-b2-07.nacatl-attack-copies.v1"
NACATL_LKI_SNAPSHOT_CONTEXT = "p2_b2_07_nacatl_lki_snapshot"
NACATL_ATTACK_RUNTIME_DEPS: tuple[str, ...] = (
    "token.creation.fixed_copy",
    "token.creation.fixed_definition_cleanup",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)

P2_B2_07_CAPABILITIES: tuple[str, ...] = (
    UNEXPLAINED_ABSENCE_CAPABILITY,
    WHISPERING_SNITCH_CAPABILITY,
    NACATL_STATIC_CAPABILITY,
    NACATL_ATTACK_CAPABILITY,
)

P2_B2_07_ORACLE_IDS: dict[str, str] = {
    UNEXPLAINED_ABSENCE_NAME: UNEXPLAINED_ABSENCE_ORACLE_ID,
    WHISPERING_SNITCH_NAME: WHISPERING_SNITCH_ORACLE_ID,
    NACATL_NAME: NACATL_ORACLE_ID,
}


# ---------------------------------------------------------------------------
# Shared turn-order & seat helpers
# ---------------------------------------------------------------------------


def apnap_seats(state: Any) -> tuple[str, ...]:
    """Return active in-game seats in APNAP order starting with the active player."""
    seat_order = [
        seat
        for seat in state.turn_order
        if seat in state.players and state.players[seat].in_game
    ]
    if not seat_order:
        return ()
    active = state.active_player
    if active in seat_order:
        idx = seat_order.index(active)
        return tuple(seat_order[idx:] + seat_order[:idx])
    return tuple(seat_order)


def active_opponents_of(host: Any, controller: str) -> tuple[str, ...]:
    """Return active in-game opponents of ``controller`` in APNAP order (2HG-aware)."""
    from ..team import TeamLedger

    ledger = TeamLedger.read(host.state)
    ordered = apnap_seats(host.state)
    return tuple(
        seat for seat in ordered if seat != controller and ledger.are_opponents(controller, seat)
    )


def is_first_surveil_this_turn(host: Any, player: str) -> bool:
    """Return True iff the just-logged ``library.surveil`` event is ``player``'s first this turn.

    Called from ``commit_surveil_arrangement`` immediately after logging
    ``library.surveil``. Because it checks the turn-scoped event log rather than
    a per-permanent trigger flag, surveilling before Whispering Snitch enters
    the battlefield correctly prevents a second surveil that turn from
    triggering it (Scryfall 2018-10-05).
    """
    turn_seq = getattr(host.state, "turn_sequence", None)
    events = getattr(host.state, "events", ())
    count = 0
    for ev in events:
        if (
            ev.code == "library.surveil"
            and ev.turn_sequence == turn_seq
            and ev.details.get("player") == player
        ):
            count += 1
            if count > 1:
                return False
    return count == 1


# ---------------------------------------------------------------------------
# 1. Unexplained Absence
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UnexplainedAbsenceExileCloakIntent:
    actor: str
    stack_ref: str
    targets: tuple[tuple[str, str, str], ...]  # (ref, logical_object_id, controller)
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Unexplained Absence intent requires nonempty identities")
        for entry in self.targets:
            if (
                not isinstance(entry, tuple)
                or len(entry) != 3
                or any(type(field) is not str or not field for field in entry)
            ):
                raise SemanticNodeError("Unexplained Absence target entry must be (ref, logical_id, controller)")


def _effective_types_for_card(sink: Any, card: Any) -> set[str]:
    from ..characteristic_read_frames import read_characteristic_field

    type_line = str(read_characteristic_field(sink, card, "type_line") or "")
    types, _, _ = sink._type_parts(type_line)
    return {str(t).casefold() for t in types}


def execute_unexplained_absence_intent(
    sink: Any,
    intent: UnexplainedAbsenceExileCloakIntent,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Exile chosen nonland permanents simultaneously, then each controller cloaks top card in APNAP."""
    from ..semantic_runtime.zone_move_intent import ZoneMoveIntent
    from ..zone_transitions import ZoneTransitionOwner

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Unexplained Absence requires its current resolving spell")

    if not intent.targets:
        return (), ()

    valid_moves: list[tuple[str, str]] = []
    pre_controllers: dict[str, str] = {}
    for ref, expected_logical, _recorded_controller in intent.targets:
        card = sink._resolve_object(intent.actor, ref, zones={"battlefield"})
        if (
            card is None
            or card.zone != "battlefield"
            or card.phased_out
            or card.logical_object_id != expected_logical
        ):
            continue
        if "land" in _effective_types_for_card(sink, card):
            continue
        if card.object_id in pre_controllers:
            continue
        valid_moves.append((card.object_id, "exile"))
        pre_controllers[card.object_id] = card.controller

    if not valid_moves:
        return (), ()

    moved = ZoneTransitionOwner(sink).move_cards_simultaneously(
        valid_moves,
        reason=intent.reason,
        log=False,
    )

    exiled_refs: list[str] = []
    cloak_controllers: set[str] = set()
    changed_objects: list[str] = []
    for card in moved:
        if card.zone == "exile":
            exiled_refs.append(card.ref)
            changed_objects.append(card.object_id)
            ctrl = pre_controllers.get(card.object_id)
            if ctrl and ctrl in sink.state.players and sink.state.players[ctrl].in_game:
                cloak_controllers.add(ctrl)

    if exiled_refs:
        sink._log(
            intent.actor,
            "permanent.exile",
            f"Unexplained Absence exiled {len(exiled_refs)} nonland permanent(s).",
            {
                "player": intent.actor,
                "objects": list(exiled_refs),
                "reason": intent.reason,
            },
            importance=2,
            changed_objects=changed_objects,
            changed_players=sorted(cloak_controllers | {intent.actor}),
        )

    cloaked_refs: list[str] = []
    for seat in apnap_seats(sink.state):
        if seat not in cloak_controllers:
            continue
        library = sink.state.players[seat].zones["library"]
        if not library:
            continue
        top_card = sink.state.cards[library[-1]]
        move_intent = ZoneMoveIntent(
            actor=seat,
            object_ref=top_card.ref,
            expected_zones=("library",),
            destination="battlefield",
            new_controller=seat,
            reason=intent.reason,
            expected_zone_change_counter=top_card.zone_change_counter,
            cloak_entry=True,
        )
        sink.move_object_intent(move_intent)
        cloaked_refs.append(top_card.ref)

    return tuple(exiled_refs), tuple(cloaked_refs)


# ---------------------------------------------------------------------------
# 2. Whispering Snitch
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WhisperingSnitchSurveilIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    source_ref: str | None
    damage: int
    life: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Whispering Snitch intent requires nonempty identities")
        if type(self.damage) is not int or self.damage < 0:
            raise SemanticNodeError("Whispering Snitch damage must be a nonnegative integer")
        if type(self.life) is not int or self.life < 0:
            raise SemanticNodeError("Whispering Snitch life gain must be a nonnegative integer")


@dataclass(frozen=True, slots=True)
class WhisperingSnitchSurveilHandler:
    operation: str = WHISPERING_SNITCH_OP
    handler_id: str = WHISPERING_SNITCH_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.surveil"
    rule_references: tuple[str, ...] = ("119.3", "120.3", "603.2", "701.25")
    capability_dependencies: tuple[str, ...] = WHISPERING_SNITCH_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Whispering Snitch requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        damage = effect.get("damage", 1)
        life = effect.get("life", 1)
        if type(damage) is not int or damage < 0 or type(life) is not int or life < 0:
            raise SemanticNodeError("Whispering Snitch damage and life must be nonnegative integers")
        intent = WhisperingSnitchSurveilIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=context.source.object_id,
            source_ref=context.source.card_ref,
            damage=damage,
            life=life,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_whispering_snitch_intent(
    sink: Any,
    intent: WhisperingSnitchSurveilIntent,
) -> tuple[tuple[str, ...], int]:
    """Deal 1 damage to each opponent from Whispering Snitch and gain 1 life."""
    from ..damage import DamageSourceSnapshot, damage_proposal, resolve_damage_batch
    from .intents import LifeChangeIntent

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Whispering Snitch requires its current resolving stack trigger")

    opponents = active_opponents_of(sink, intent.actor)
    if opponents and intent.damage > 0:
        live_source = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
        source_ref_for_live = (
            live_source.ref
            if live_source is not None and live_source.zone == "battlefield" and not live_source.phased_out
            else None
        )
        source_override = None
        if source_ref_for_live is None and intent.source_object_id is not None:
            lki_card = sink.state.cards.get(intent.source_object_id)
            source_override = DamageSourceSnapshot(
                ref=intent.source_ref or (lki_card.ref if lki_card is not None else intent.source_object_id),
                object_id=intent.source_object_id,
                logical_object_id=(
                    lki_card.logical_object_id
                    if lki_card is not None
                    else str(item.context.get("source_logical_object_id") or f"{intent.source_object_id}@0")
                ),
                controller=intent.actor,
                owner=lki_card.owner if lki_card is not None else intent.actor,
                zone="battlefield",
                oracle_id=lki_card.oracle_id if lki_card is not None else WHISPERING_SNITCH_ORACLE_ID,
                types=("creature",),
                subtypes=("vampire", "rogue"),
                colors=("B",),
                keywords=(),
            )
        proposals = tuple(
            damage_proposal(
                sink,
                proposal_id=f"{intent.stack_ref}:snitch:{opp}",
                actor=intent.actor,
                source_ref=source_ref_for_live,
                target=opp,
                amount=intent.damage,
                combat=False,
                reason=intent.reason,
                source_override=source_override,
            )
            for opp in opponents
        )
        resolve_damage_batch(sink, proposals)

    gained = 0
    if intent.life > 0 and intent.actor in sink.state.players and sink.state.players[intent.actor].in_game:
        gained = sink.apply_life_change_intent(
            LifeChangeIntent(
                actor=intent.actor,
                player=intent.actor,
                amount=intent.life,
                reason=intent.reason,
                source_ref=intent.source_ref,
            )
        )
    return opponents, int(gained) if type(gained) is int else intent.life


# ---------------------------------------------------------------------------
# 3. Nacatl War-Pride — static requirement + attack token copy trigger
# ---------------------------------------------------------------------------


def nacatl_exact_one_blocker_requirement(host: Any, attacker: Any) -> Any:
    """Return a DeclarationRequirement requiring exactly one blocker if effective text grants it."""
    from ..combat_constraints import DeclarationRequirement

    data = host._effective_card_data(attacker)
    oracle_text = str(data.get("oracle_text") or "")
    if not oracle_text:
        return None
    card_name = str(data.get("name") or "")
    for raw_line in oracle_text.splitlines():
        normalized = " ".join(raw_line.casefold().split())
        if card_name:
            name_low = " ".join(card_name.casefold().split())
            if normalized.startswith(f"{name_low} must be blocked by exactly one creature if able."):
                normalized = NACATL_MUST_BLOCK_ONE_LINE
        if normalized == NACATL_MUST_BLOCK_ONE_LINE:
            return DeclarationRequirement(
                requirement_id=f"block:{attacker.ref}:exact-one",
                kind="option_used_once",
                option=attacker.ref,
                label=f"{host.display_name(attacker.object_id)} must be blocked by exactly one creature if able.",
            )
    return None


def capture_nacatl_copy_snapshot(
    host: Any,
    source: Any,
    program: Any,
    source_characteristics: Any = None,
) -> dict[str, Any]:
    """Capture Nacatl War-Pride's copy snapshot when its attack trigger is placed on the stack."""
    del source_characteristics
    if not any(
        isinstance(effect, Mapping) and effect.get("op") == NACATL_ATTACK_OP
        for effect in program.effects
    ):
        return {}
    if source is None or source.zone != "battlefield" or source.phased_out:
        return {}
    from ..token_creation import token_copy_snapshot

    try:
        snapshot = token_copy_snapshot(host, source)
    except Exception:
        return {}
    return {NACATL_LKI_SNAPSHOT_CONTEXT: thaw_value(FrozenMap(snapshot))}


def bind_nacatl_attack_copies(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Nacatl War-Pride's resolving attack trigger to defending player and LKI snapshot."""
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Nacatl War-Pride attack trigger requires a resolving triggered ability")
    defending_player = item.context.get("defending_player")
    if type(defending_player) is not str or not defending_player:
        raise ValueError("Nacatl War-Pride attack trigger requires a defending player")
    source_oid = item.source_object_id or ""
    source_card = host.state.cards.get(source_oid)
    source_ref = source_card.ref if source_card is not None else str(item.context.get("card") or "")
    source_logical = str(
        item.context.get("source_logical_object_id")
        or (source_card.logical_object_id if source_card is not None else "")
    )
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound["defending_player"] = defending_player
    bound["source_object_id"] = source_oid
    bound["source_ref"] = source_ref
    bound["source_logical_object_id"] = source_logical
    snapshot = item.context.get(NACATL_LKI_SNAPSHOT_CONTEXT)
    if isinstance(snapshot, Mapping):
        bound[NACATL_LKI_SNAPSHOT_CONTEXT] = thaw_value(FrozenMap(snapshot))
    return bound


@dataclass(frozen=True, slots=True)
class NacatlWarPrideAttackIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_ref: str
    source_logical_object_id: str
    defending_player: str
    attacking_assignments: tuple[str, ...]
    copy_snapshot: FrozenMap | None
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.defending_player,
                self.reason,
            )
        ):
            raise SemanticNodeError("Nacatl War-Pride intent requires nonempty identities")
        if any(type(seat) is not str or not seat for seat in self.attacking_assignments):
            raise SemanticNodeError("Nacatl War-Pride attacking assignments must be nonempty seat IDs")


def _count_controlled_creatures(sink: Any, seat: str) -> int:
    if seat not in sink.state.players:
        return 0
    count = 0
    for card in sink.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != seat:
            continue
        if "creature" in _effective_types_for_card(sink, card):
            count += 1
    return count


def execute_nacatl_war_pride_intent(
    sink: Any,
    intent: NacatlWarPrideAttackIntent,
) -> tuple[str, ...]:
    """Create X tapped-and-attacking token copies of Nacatl War-Pride and schedule end-step exile."""
    from ..created_token_cleanup import schedule_created_token_cleanup
    from ..created_token_cleanup_model import CreatedTokenCleanupSpec
    from ..semantic_runtime.context import SemanticSourceContext
    from ..token_creation import create_tokens, token_copy_snapshot

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Nacatl War-Pride requires its current resolving stack trigger")

    if intent.defending_player not in sink.state.players:
        return ()

    count = _count_controlled_creatures(sink, intent.defending_player)
    if count <= 0:
        return ()

    source = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    if (
        source is not None
        and source.zone == "battlefield"
        and not source.phased_out
        and (
            not intent.source_logical_object_id
            or source.logical_object_id == intent.source_logical_object_id
        )
    ):
        snapshot = token_copy_snapshot(sink, source)
    elif intent.copy_snapshot is not None:
        snapshot = thaw_value(intent.copy_snapshot)
    else:
        return ()

    token_name = str(snapshot.get("name") or NACATL_NAME)
    valid_opponents = set(active_opponents_of(sink, intent.actor))
    if (
        intent.attacking_assignments
        and len(intent.attacking_assignments) == count
        and all(seat in valid_opponents for seat in intent.attacking_assignments)
    ):
        grouped = Counter(intent.attacking_assignments)
        ordered_groups = [
            (seat, grouped[seat])
            for seat in apnap_seats(sink.state)
            if seat in grouped
        ]
    else:
        if intent.defending_player not in sink.state.players or not sink.state.players[intent.defending_player].in_game:
            return ()
        ordered_groups = [(intent.defending_player, count)]

    created_refs: list[str] = []
    from ..combat_relationship_state import AttackDeclarationAssignment, _write_attack

    for target_seat, group_qty in ordered_groups:
        refs = create_tokens(
            sink,
            intent.actor,
            name=token_name,
            quantity=group_qty,
            tapped=True,
            attacking=target_seat,
            copy_of=intent.source_ref or None,
            copy_source_zone="battlefield",
            copy_snapshot=snapshot,
            reason=intent.reason,
        )
        for ref in refs:
            tok = sink._resolve_object(intent.actor, ref, zones={"battlefield"})
            if (
                tok is not None
                and tok.zone == "battlefield"
                and not tok.phased_out
                and sink.state.combat is not None
                and tok.object_id not in sink.state.combat.attackers
            ):
                _write_attack(
                    sink.state.combat,
                    sink.state.cards,
                    AttackDeclarationAssignment(
                        attacker_object_id=tok.object_id,
                        target=target_seat,
                        target_kind="player",
                        defending_player=target_seat,
                    ),
                )
        created_refs.extend(refs)

    if created_refs:
        created_cards = [
            card
            for ref in created_refs
            for card in (sink._resolve_object(intent.actor, ref, zones={"battlefield"}),)
            if card is not None and card.zone == "battlefield"
        ]
        if created_cards:
            source_ctx = None
            if intent.source_object_id and intent.source_logical_object_id:
                source_ctx = SemanticSourceContext(
                    stack_ref=intent.stack_ref,
                    object_id=intent.source_object_id,
                    logical_object_id=intent.source_logical_object_id,
                    card_ref=intent.source_ref or None,
                )
            schedule_created_token_cleanup(
                sink,
                intent.actor,
                created_cards,
                CreatedTokenCleanupSpec(action="exile", timing="next_end_step"),
                label="Exile Nacatl War-Pride tokens",
                source=source_ctx,
            )

    return tuple(created_refs)


# ---------------------------------------------------------------------------
# Intent registry dispatch
# ---------------------------------------------------------------------------

P2_B2_07_INTENT_TYPES = (
    UnexplainedAbsenceExileCloakIntent,
    WhisperingSnitchSurveilIntent,
    NacatlWarPrideAttackIntent,
)

P2_B2_07_HANDLERS = (
    WhisperingSnitchSurveilHandler(),
)


def execute_p2_b2_07_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, UnexplainedAbsenceExileCloakIntent):
        return intent.actor, execute_unexplained_absence_intent(sink, intent)
    if isinstance(intent, WhisperingSnitchSurveilIntent):
        return intent.actor, execute_whispering_snitch_intent(sink, intent)
    if isinstance(intent, NacatlWarPrideAttackIntent):
        return intent.actor, execute_nacatl_war_pride_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_07 intent {type(intent).__name__}")


# === p2_b6_25_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TRIBUNE_OF_ROT_ORACLE_ID = "cd1b3ef3-73ac-4f06-8cfb-5f2388481379"
TRIBUNE_OF_ROT_NAME = "Tribune of Rot"
TRIBUNE_OF_ROT_TEMPLATE_ID = "p2-b6-25-tribune-of-rot-v1"
TRIBUNE_OF_ROT_OP = "p2_b6_25_tribune_of_rot"
TRIBUNE_OF_ROT_HANDLER_ID = "choice.p2_b6_25.tribune_of_rot.v1"
TRIBUNE_OF_ROT_CAPABILITY = "trigger.tribune_of_rot.attack_mill_two_saproling_tokens"
TRIBUNE_OF_ROT_EVENT = "p2.b6_25.tribune_of_rot.resolved"
TRIBUNE_OF_ROT_MILL_COUNT = 2
SAPROLING_TOKEN_NAME = "Saproling"
SAPROLING_TOKEN_TYPE_LINE = "Token Creature — Saproling"

BOROS_STRIKE_CAPTAIN_ORACLE_ID = "30b20932-0d9a-447f-b934-1daa8c44a678"
BOROS_STRIKE_CAPTAIN_NAME = "Boros Strike-Captain"
BOROS_STRIKE_CAPTAIN_TEMPLATE_ID = "p2-b6-25-boros-strike-captain-v1"
BOROS_STRIKE_CAPTAIN_OP = "p2_b6_25_boros_strike_captain"
BOROS_STRIKE_CAPTAIN_HANDLER_ID = "choice.p2_b6_25.boros_strike_captain.v1"
BOROS_STRIKE_CAPTAIN_CAPABILITY = "trigger.boros_strike_captain.battalion_exile_play_on_three_attackers"
BOROS_STRIKE_CAPTAIN_EVENT = "p2.b6_25.boros_strike_captain.resolved"
BOROS_STRIKE_CAPTAIN_RIDERS_STATS_KEY = "p2_b6_25_boros_strike_captain_riders"
BOROS_STRIKE_CAPTAIN_ATTACK_COUNTS_STATS_KEY = "p2_b6_25_attack_counts_by_turn"
BOROS_BATTALION_THRESHOLD = 3

P2_B6_25_ORACLE_IDS: dict[str, str] = {
    TRIBUNE_OF_ROT_NAME: TRIBUNE_OF_ROT_ORACLE_ID,
    BOROS_STRIKE_CAPTAIN_NAME: BOROS_STRIKE_CAPTAIN_ORACLE_ID,
}

P2_B6_25_OPS: frozenset[str] = frozenset(
    {
        TRIBUNE_OF_ROT_OP,
        BOROS_STRIKE_CAPTAIN_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------









def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if isinstance(oracle_id, str) and oracle_id:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                rec = by_oid(oracle_id)
                if rec is not None:
                    return rec
            except Exception:
                pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    lookup = getattr(card_db, "lookup", None)
    if callable(lookup):
        try:
            return lookup(name)
        except Exception:
            return None
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _, _ = type_parts(tl)
        if "creature" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        raw_types = ann.get("types")
        if isinstance(raw_types, (list, tuple, set, frozenset)):
            if any(str(t).lower() == "creature" for t in raw_types):
                return True
    return False


def _next_object_id(state: Any, prefix: str = "tok") -> str:
    cards = getattr(state, "cards", None) or {}
    existing = set(cards.keys())
    idx = len(existing) + 1
    while True:
        cand = f"{prefix}-{idx}"
        if cand not in existing:
            return cand
        idx += 1


def _next_card_ref(state: Any, prefix: str = "saproling") -> str:
    cards = getattr(state, "cards", None) or {}
    existing = {str(getattr(c, "ref", "") or "") for c in cards.values()}
    idx = 1
    while True:
        cand = f"{prefix}-{idx}"
        if cand not in existing:
            return cand
        idx += 1


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..entity_models import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=getattr(state, "revision", 0) or 0,
                turn_sequence=_current_turn_sequence(state),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase=str(getattr(state, "phase", "combat") or "combat"),
                step=str(getattr(state, "step", "declare_attackers") or "declare_attackers"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _move_card_to_zone(
    sink: Any,
    card: Any,
    dest_zone: str,
    *,
    owner_seat: str | None = None,
    exiling_controller: str | None = None,
) -> None:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", "") or "")
    target_seat = owner_seat or str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")
    move_fn = getattr(sink, "move_card", None)

    if dest_zone == "exile" and exiling_controller:
        try:
            from ..zone_transitions import ZoneTransitionOwner

            zt_owner = ZoneTransitionOwner(sink)
            zt_owner.move_card(oid, "exile", exiling_controller=exiling_controller)
            return
        except Exception:
            pass

    if callable(move_fn):
        try:
            move_fn(oid, dest_zone)
            return
        except Exception:
            pass

    old_zone = str(getattr(card, "zone", "") or "")
    players = getattr(state, "players", None) or {}
    if old_zone and target_seat in players:
        old_list = players[target_seat].zones.get(old_zone)
        if isinstance(old_list, list) and oid in old_list:
            old_list.remove(oid)
    if target_seat in players:
        dest_list = players[target_seat].zones.setdefault(dest_zone, [])
        if isinstance(dest_list, list) and oid not in dest_list:
            dest_list.append(oid)
    card.zone = dest_zone


def _create_saproling_token(sink: Any, controller: str, source_ref: str) -> Any:
    """Create a 1/1 green Saproling creature token under ``controller``'s control."""
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    create_fn = getattr(sink, "create_token", None)
    if callable(create_fn):
        try:
            tok = create_fn(
                controller=controller,
                name=SAPROLING_TOKEN_NAME,
                type_line=SAPROLING_TOKEN_TYPE_LINE,
                power=1,
                toughness=1,
                colors=("G",),
                subtypes=("Saproling",),
                types=("Creature",),
            )
            if tok is not None:
                return tok
        except Exception:
            pass

    from ..entity_models import CardInstance

    oid = _next_object_id(state, prefix="sap-tok")
    ref = _next_card_ref(state, prefix="saproling")
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id="",
        printed_name=SAPROLING_TOKEN_NAME,
        marked_damage=0,
        annotations={
            "type_line": SAPROLING_TOKEN_TYPE_LINE,
            "types": ["Creature"],
            "subtypes": ["Saproling"],
            "colors": ["G"],
            "power": 1,
            "toughness": 1,
            "is_token": True,
            "created_by_ref": source_ref,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
        entered_battlefield_turn_sequence=turn_seq,
        is_token=True,
    )
    state.cards[oid] = token
    players = getattr(state, "players", None) or {}
    if controller in players:
        bf = players[controller].zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    return token


# ---------------------------------------------------------------------------
# Boros Strike-Captain battalion & CR 400.7 rider helpers
# ---------------------------------------------------------------------------

def _player_stats(host_or_query: Any, seat: str) -> dict[str, Any] | None:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    player = players.get(seat)
    if player is None:
        return None
    stats = getattr(player, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(player, "stats", stats)
    return stats


def record_attack_declaration(
    host_or_query: Any,
    controller: str,
    attacker_refs: list[str] | tuple[str, ...],
    *,
    turn_sequence: int | None = None,
) -> int:
    """Record how many creatures ``controller`` attacked with on the given turn."""
    stats = _player_stats(host_or_query, controller)
    if stats is None:
        return len(attacker_refs)
    turn_seq = _current_turn_sequence(host_or_query) if turn_sequence is None else int(turn_sequence)
    by_turn = stats.setdefault(BOROS_STRIKE_CAPTAIN_ATTACK_COUNTS_STATS_KEY, {})
    key = str(turn_seq)
    count = len(tuple(attacker_refs))
    previous = by_turn.get(key, 0)
    if isinstance(previous, int) and not isinstance(previous, bool):
        count = max(previous, count)
    by_turn[key] = count
    return count


def current_turn_attacker_count(
    host_or_query: Any,
    controller: str,
    *,
    turn_sequence: int | None = None,
    effect: Mapping[str, Any] | None = None,
) -> int:
    """Return the highest known count of creatures ``controller`` attacked with this turn."""
    best = 0
    if isinstance(effect, Mapping):
        for key in ("attacker_count", "attacking_creature_count"):
            raw = effect.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                best = max(best, raw)
        refs = effect.get("attacker_refs")
        if isinstance(refs, (list, tuple, set, frozenset)):
            best = max(best, len(refs))

    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        if isinstance(attackers, Mapping):
            ctrl_attackers = 0
            for aid in attackers.keys():
                card = _card_by_object_id_or_ref(state, str(aid))
                if card is None or str(getattr(card, "controller", "") or "") == controller:
                    ctrl_attackers += 1
            best = max(best, ctrl_attackers)
        elif isinstance(attackers, (list, tuple, set, frozenset)):
            best = max(best, len(attackers))

    stats = _player_stats(host_or_query, controller)
    if stats is not None:
        turn_seq = _current_turn_sequence(host_or_query) if turn_sequence is None else int(turn_sequence)
        by_turn = stats.get(BOROS_STRIKE_CAPTAIN_ATTACK_COUNTS_STATS_KEY)
        if isinstance(by_turn, Mapping):
            recorded = by_turn.get(str(turn_seq))
            if isinstance(recorded, int) and not isinstance(recorded, bool):
                best = max(best, recorded)
    return best


def is_battalion_met(
    host_or_query: Any,
    controller: str,
    *,
    source_ref: str = "",
    effect: Mapping[str, Any] | None = None,
    attacker_count: int | None = None,
) -> bool:
    """Return True if battalion (this creature + at least 2 other creatures) is met."""
    if attacker_count is not None:
        count = int(attacker_count)
    else:
        count = current_turn_attacker_count(host_or_query, controller, effect=effect)
    if count < BOROS_BATTALION_THRESHOLD:
        return False
    if isinstance(effect, Mapping):
        refs = effect.get("attacker_refs")
        if isinstance(refs, (list, tuple, set, frozenset)) and source_ref:
            if source_ref not in refs:
                return False
    return True


def _append_strike_captain_rider(
    sink: Any,
    controller: str,
    rider: dict[str, Any],
) -> None:
    stats = _player_stats(sink, controller)
    if stats is None:
        return
    riders = stats.setdefault(BOROS_STRIKE_CAPTAIN_RIDERS_STATS_KEY, [])
    if isinstance(riders, list):
        riders.append(rider)


def get_strike_captain_riders(host_or_query: Any, controller: str) -> list[dict[str, Any]]:
    stats = _player_stats(host_or_query, controller)
    if stats is None:
        return []
    riders = stats.get(BOROS_STRIKE_CAPTAIN_RIDERS_STATS_KEY)
    if not isinstance(riders, list):
        return []
    return [r for r in riders if isinstance(r, dict)]


def can_play_boros_strike_captain_exiled_card(
    host_or_query: Any,
    controller: str,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
    attacker_count: int | None = None,
) -> bool:
    """Return True iff ``controller`` may currently play ``card_ref`` via a
    Boros Strike-Captain CR 400.7 linked-exile permission.
    """
    if not controller or not card_ref:
        return False
    card = _card_by_ref(host_or_query, card_ref)
    if card is None or str(getattr(card, "zone", "") or "") != "exile":
        return False
    riders = get_strike_captain_riders(host_or_query, controller)
    matching = [
        r
        for r in riders
        if r.get("card_ref") == card_ref
        and r.get("controller") == controller
        and r.get("active", True) is True
        and r.get("played", False) is False
    ]
    if not matching:
        return False
    if attacker_count is not None:
        count = int(attacker_count)
    else:
        count = current_turn_attacker_count(
            host_or_query,
            controller,
            turn_sequence=turn_sequence,
        )
    return count >= BOROS_BATTALION_THRESHOLD


def mark_boros_strike_captain_card_played(
    host_or_query: Any,
    controller: str,
    card_ref: str,
) -> bool:
    """Consume the CR 400.7 play permission rider once the exiled card is played."""
    riders = get_strike_captain_riders(host_or_query, controller)
    updated = False
    for r in riders:
        if r.get("card_ref") == card_ref and r.get("active", True) is True:
            r["played"] = True
            r["active"] = False
            updated = True
    return updated


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TribuneOfRotIntent:
    controller: str
    source_ref: str
    mill_count: int = TRIBUNE_OF_ROT_MILL_COUNT


@dataclass(frozen=True)
class BorosStrikeCaptainIntent:
    controller: str
    source_ref: str
    attacker_count: int | None = None
    attacker_refs: tuple[str, ...] = ()


P2_B6_25_INTENT_TYPES: tuple[type[Any], ...] = (
    TribuneOfRotIntent,
    BorosStrikeCaptainIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def execute_tribune_of_rot_intent(sink: Any, intent: TribuneOfRotIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    controller = intent.controller
    players = getattr(state, "players", None) or {}
    player = players.get(controller)
    if player is None:
        raise SemanticNodeError(f"Unknown controller seat: {controller}")

    library = list(player.zones.get("library", ()))
    to_mill = max(0, min(int(intent.mill_count), len(library)))
    milled_cards: list[Any] = []
    milled_creature_refs: list[str] = []

    for _ in range(to_mill):
        current_lib = player.zones.get("library", [])
        if not current_lib:
            break
        top_oid = current_lib[-1]
        card = state.cards.get(top_oid)
        if card is None:
            current_lib.pop()
            continue
        _move_card_to_zone(sink, card, "graveyard", owner_seat=str(getattr(card, "owner", controller) or controller))
        milled_cards.append(card)
        if _is_creature_card(sink, card):
            milled_creature_refs.append(str(getattr(card, "ref", top_oid) or top_oid))

    token_refs: list[str] = []
    for _ in milled_creature_refs:
        tok = _create_saproling_token(sink, controller, intent.source_ref)
        token_refs.append(str(getattr(tok, "ref", "") or getattr(tok, "object_id", "")))

    result = {
        "milled_refs": [str(getattr(c, "ref", "") or getattr(c, "object_id", "")) for c in milled_cards],
        "milled_creature_refs": milled_creature_refs,
        "saproling_token_refs": token_refs,
        "tokens_created": len(token_refs),
    }
    _log_event(
        sink,
        controller,
        TRIBUNE_OF_ROT_EVENT,
        f"{TRIBUNE_OF_ROT_NAME}: milled {len(milled_cards)} card(s), created {len(token_refs)} Saproling token(s).",
        result,
    )
    return result


def execute_boros_strike_captain_intent(sink: Any, intent: BorosStrikeCaptainIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    controller = intent.controller
    players = getattr(state, "players", None) or {}
    player = players.get(controller)
    if player is None:
        raise SemanticNodeError(f"Unknown controller seat: {controller}")

    effect_hint: dict[str, Any] = {}
    if intent.attacker_count is not None:
        effect_hint["attacker_count"] = intent.attacker_count
    if intent.attacker_refs:
        effect_hint["attacker_refs"] = list(intent.attacker_refs)

    count = current_turn_attacker_count(sink, controller, effect=effect_hint)
    if not is_battalion_met(
        sink,
        controller,
        source_ref=intent.source_ref,
        effect=effect_hint,
        attacker_count=count,
    ):
        result = {
            "battalion_met": False,
            "attacker_count": count,
            "exiled_ref": None,
            "exiled_object_id": None,
            "rider_created": False,
        }
        _log_event(
            sink,
            controller,
            BOROS_STRIKE_CAPTAIN_EVENT,
            f"{BOROS_STRIKE_CAPTAIN_NAME}: battalion condition not met ({count} attacker(s)).",
            result,
        )
        return result

    library = player.zones.get("library", [])
    if not library:
        result = {
            "battalion_met": True,
            "attacker_count": count,
            "exiled_ref": None,
            "exiled_object_id": None,
            "rider_created": False,
        }
        _log_event(
            sink,
            controller,
            BOROS_STRIKE_CAPTAIN_EVENT,
            f"{BOROS_STRIKE_CAPTAIN_NAME}: library empty, nothing exiled.",
            result,
        )
        return result

    top_oid = library[-1]
    card = state.cards.get(top_oid)
    if card is None:
        result = {
            "battalion_met": True,
            "attacker_count": count,
            "exiled_ref": None,
            "exiled_object_id": None,
            "rider_created": False,
        }
        return result

    _move_card_to_zone(
        sink,
        card,
        "exile",
        owner_seat=str(getattr(card, "owner", controller) or controller),
        exiling_controller=controller,
    )
    card_ref = str(getattr(card, "ref", top_oid) or top_oid)
    turn_seq = _current_turn_sequence(sink)
    rider = {
        "card_object_id": str(getattr(card, "object_id", top_oid) or top_oid),
        "card_ref": card_ref,
        "printed_name": str(getattr(card, "printed_name", "") or ""),
        "owner": str(getattr(card, "owner", controller) or controller),
        "controller": controller,
        "exiled_by": controller,
        "source_ref": intent.source_ref,
        "turn_sequence": turn_seq,
        "condition": "attacked_with_three_or_more_creatures",
        "played": False,
        "active": True,
    }
    _append_strike_captain_rider(sink, controller, rider)
    result = {
        "battalion_met": True,
        "attacker_count": count,
        "exiled_ref": card_ref,
        "exiled_object_id": str(getattr(card, "object_id", top_oid) or top_oid),
        "rider_created": True,
        "permission_rider": rider,
    }
    _log_event(
        sink,
        controller,
        BOROS_STRIKE_CAPTAIN_EVENT,
        f"{BOROS_STRIKE_CAPTAIN_NAME}: exiled {card_ref}; playable on turns with 3+ attackers.",
        result,
    )
    return result


def execute_p2_b6_25_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, TribuneOfRotIntent):
        return execute_tribune_of_rot_intent(sink, intent)
    if isinstance(intent, BorosStrikeCaptainIntent):
        return execute_boros_strike_captain_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b6_25 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_25_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_25_OPS:
        return None
    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")

    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "ref", "")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound: dict[str, Any] = {
        **dict(raw_effect),
        "op": op,
        "controller": controller,
        "source_ref": source_ref,
    }
    if op == TRIBUNE_OF_ROT_OP:
        bound.setdefault("mill_count", TRIBUNE_OF_ROT_MILL_COUNT)
        return bound
    if op == BOROS_STRIKE_CAPTAIN_OP:
        count = current_turn_attacker_count(host, controller, effect=raw_effect)
        if count:
            bound.setdefault("attacker_count", count)
        return bound
    return None


__all__ = [
    "NACATL_ATTACK_CAPABILITY",
    "NACATL_ATTACK_HANDLER_ID",
    "NACATL_ATTACK_OP",
    "NACATL_ATTACK_RUNTIME_DEPS",
    "NACATL_ATTACK_TEMPLATE_ID",
    "NACATL_LKI_SNAPSHOT_CONTEXT",
    "NACATL_MUST_BLOCK_ONE_LINE",
    "NACATL_NAME",
    "NACATL_ORACLE_ID",
    "NACATL_STATIC_CAPABILITY",
    "NACATL_STATIC_OP",
    "NACATL_STATIC_RUNTIME_DEPS",
    "NACATL_STATIC_TEMPLATE_ID",
    "NacatlWarPrideAttackIntent",
    "P2_B2_07_CAPABILITIES",
    "P2_B2_07_HANDLERS",
    "P2_B2_07_INTENT_TYPES",
    "P2_B2_07_ORACLE_IDS",
    "UNEXPLAINED_ABSENCE_CAPABILITY",
    "UNEXPLAINED_ABSENCE_HANDLER_ID",
    "UNEXPLAINED_ABSENCE_NAME",
    "UNEXPLAINED_ABSENCE_OP",
    "UNEXPLAINED_ABSENCE_ORACLE_ID",
    "UNEXPLAINED_ABSENCE_RUNTIME_DEPS",
    "UNEXPLAINED_ABSENCE_TEMPLATE_ID",
    "UnexplainedAbsenceExileCloakIntent",
    "WHISPERING_SNITCH_CAPABILITY",
    "WHISPERING_SNITCH_HANDLER_ID",
    "WHISPERING_SNITCH_NAME",
    "WHISPERING_SNITCH_OP",
    "WHISPERING_SNITCH_ORACLE_ID",
    "WHISPERING_SNITCH_RUNTIME_DEPS",
    "WHISPERING_SNITCH_TEMPLATE_ID",
    "WhisperingSnitchSurveilHandler",
    "WhisperingSnitchSurveilIntent",
    "active_opponents_of",
    "apnap_seats",
    "bind_nacatl_attack_copies",
    "capture_nacatl_copy_snapshot",
    "execute_nacatl_war_pride_intent",
    "execute_p2_b2_07_intent",
    "execute_unexplained_absence_intent",
    "execute_whispering_snitch_intent",
    "is_first_surveil_this_turn",
    "nacatl_exact_one_blocker_requirement",
]
