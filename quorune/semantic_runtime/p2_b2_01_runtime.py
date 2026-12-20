"""Stage B real runtime handlers, intents, and binders for P2 Batch 2 ``p2-sb-16`` (``p2-b2-01``).

Cards covered:
1. C.A.M.P. (``9bf498ce-6d6d-462f-9ec3-b36a2184aff7``)
   - Already ``status=exact`` (2/2 nodes, 0 residuals) under ``quorune/compiler/p2_wire_sa_77.py``
     (verified in ``tests/test_p2_wire_sa_77.py``). Left untouched to avoid duplicate handler
     registration in ``p2_face_registry.py``.
2. Mr. House, President and CEO (``d4e54b48-956f-4467-8485-a5fdb44779fd``)
   - Node 0: ``MrHouseRollTriggerHandler`` / ``MrHouseRollTriggerIntent``
     Triggered via ``random.dice.result`` emitted by ``publish_roll_event`` for each numeric
     die roll result (d4/d6/d8/d10/d12/d20, never ``PlanarRoll``). On 4–5 creates a 3/3
     colorless Robot artifact creature token; on 6+ instead creates that token and a Treasure token.
   - Node 1: ``MrHouseRollDiceHandler`` / ``MrHouseRollDiceIntent``
     ``{4}, {T}`` activated ability rolling ``1 + treasure_mana_spent`` six-sided dice via
     ``plan_replaced_game_die`` / ``publish_replaced_game_die``, where ``treasure_mana_spent`` is
     captured via ``diff_consumed_lots`` during ``commit_activation``.
3. Paladin Elizabeth Taggerdy (``3cfea32e-6b52-441b-90aa-d8a137997297``)
   - Node 0: ``draw`` (1 card) followed by ``TaggerdyBattalionEntryChoiceHandler``
     (in ``quorune.semantic_choices.p2_b2_01_choices``) emitting ``TaggerdyBattalionEntryIntent``.
     Uses live battlefield power or LKI power snapshot (CR 608.2h; Scryfall 2024-03-08) and
     moves the chosen creature card from hand onto the battlefield tapped and attacking a chosen
     player, planeswalker, or battle via ``ZoneTransitionOwner.move_cards_simultaneously``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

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
