"""Stage B real runtime handlers, bindings, and intents for P2 Batch 2 ``p2-sb-22`` (``p2-b2-07``).

Cards covered:
1. Unexplained Absence (``71faaee5-70ff-449c-85c8-560eb189a0a7``, MKC)
   - For each player, exile up to one target nonland permanent that player controls.
     For each permanent exiled this way, its controller cloaks the top card of their library.
     (CR 701.58, CR 708, CR 101.4; Scryfall 2024-02-02).
2. Whispering Snitch (``b6836023-4475-415e-9671-980d9eb6e762``, MKC)
   - Whenever you surveil for the first time each turn, this creature deals 1 damage to each
     opponent and you gain 1 life. (CR 701.25, CR 603.2; Scryfall 2018-10-05, 2024-01-12).
3. Nacatl War-Pride (``692fdca7-0eff-4d2d-b744-213b6f6e18fb``, FUT)
   - Static: This creature must be blocked by exactly one creature if able. (CR 509.1c).
   - Trigger: Whenever this creature attacks, create X tokens that are copies of it and that
     are tapped and attacking, where X is the number of creatures defending player controls.
     Exile the tokens at the beginning of the next end step.
     (CR 508.4, CR 707, CR 603.7, CR 608.2h; Scryfall 2007-05-01).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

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
