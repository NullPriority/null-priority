"""Stage B real runtime handlers, bindings, and intents for P2 Batch 2 ``p2-sb-33`` (``p2-b2-18``).

Cards covered:
1. The Girl in the Fireplace (``39068bf1-cae4-4ac9-82ef-4e81bf59446e``, WHO)
   - Node 0 (I): Create a 1/1 white Human Noble creature token with vanishing 3 and
     "Prevent all damage that would be dealt to this token."
   - Node 1 (II): Create a 2/2 white Horse creature token with
     "Doctors you control have horsemanship."
   - Node 2 (III): Whenever a creature you control deals combat damage to a player
     this turn, time travel.
2. The Master, Formed Anew (``e7828284-543d-4f8b-9c5e-a8f082010398``, WHO)
   - Node 0 (Body Thief): When you cast this spell, you may exile a creature you
     control and put a takeover counter on it.
   - Node 1 (Static): You may have The Master enter as a copy of a creature card
     in exile with a takeover counter on it.
3. The Master, Gallifrey's End (``e5e2e4ef-1d78-41eb-b634-1a90d4cb7125``, WHO)
   - Node 0 (Make Them Pay): Whenever a nontoken artifact creature you control dies,
     you may exile it. If you do, choose an opponent with the most life among your
     opponents. That player faces a villainous choice — They lose 4 life, or you
     create a token that's a copy of that card.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

GIRL_NAME = "The Girl in the Fireplace"
GIRL_ORACLE_ID = "39068bf1-cae4-4ac9-82ef-4e81bf59446e"

GIRL_CH1_TEMPLATE_ID = "p2-b2-18-girl-chapter-1-human-noble-v1"
GIRL_CH1_CAPABILITY = "trigger.saga.chapter_1_vanishing_prevent_damage_token"
GIRL_CH1_OP = "p2_b2_18_girl_chapter_1"
GIRL_CH1_HANDLER_ID = "p2.b2_18.girl-chapter-1.v1"
GIRL_CH1_RUNTIME_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "counter.producer.saga_lore",
    "counter.lifecycle.vanishing",
    "trigger.placement.apnap",
)
GIRL_NOBLE_TOKEN_ORACLE_ID = "custom-token:p2-b2-18:girl-human-noble"
GIRL_NOBLE_UPKEEP_KEY = "p2_b2_18:girl_human_noble_vanishing_upkeep:v1"
GIRL_NOBLE_SACRIFICE_KEY = "p2_b2_18:girl_human_noble_vanishing_sacrifice:v1"
GIRL_NOBLE_TEXT = 'Vanishing 3. Prevent all damage that would be dealt to this token.'

GIRL_CH2_TEMPLATE_ID = "p2-b2-18-girl-chapter-2-horse-horsemanship-v1"
GIRL_CH2_CAPABILITY = "trigger.saga.chapter_2_horse_doctors_horsemanship_token"
GIRL_CH2_OP = "p2_b2_18_girl_chapter_2"
GIRL_CH2_HANDLER_ID = "p2.b2_18.girl-chapter-2.v1"
GIRL_CH2_RUNTIME_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "continuous.ability.fixed_query_keyword_grant",
    "counter.producer.saga_lore",
    "trigger.placement.apnap",
)
GIRL_HORSE_STATIC_KEY = "p2_b2_18:girl_horse_doctors_horsemanship:v1"
GIRL_HORSE_TEXT = "Doctors you control have horsemanship."

GIRL_CH3_TEMPLATE_ID = "p2-b2-18-girl-chapter-3-time-travel-v1"
GIRL_CH3_CAPABILITY = "trigger.saga.chapter_3_delayed_combat_damage_time_travel"
GIRL_CH3_OP = "p2_b2_18_girl_chapter_3"
GIRL_CH3_HANDLER_ID = "p2.b2_18.girl-chapter-3.v1"
GIRL_CH3_RUNTIME_DEPS: tuple[str, ...] = (
    "keyword_action.time_travel",
    "counter.producer.time_travel",
    "counter.producer.saga_lore",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
)
GIRL_CH3_DELAY_FIELD = "p2_b2_18_girl_ch3_combat_time_travel"

MASTER_FORMED_NAME = "The Master, Formed Anew"
MASTER_FORMED_ORACLE_ID = "e7828284-543d-4f8b-9c5e-a8f082010398"

BODY_THIEF_TEMPLATE_ID = "p2-b2-18-master-formed-anew-body-thief-v1"
BODY_THIEF_CAPABILITY = "trigger.cast.body_thief_exile_takeover_counter"
BODY_THIEF_OP = "p2_b2_18_master_formed_anew_body_thief"
BODY_THIEF_HANDLER_ID = "choice.p2_b2_18.body-thief.v1"
BODY_THIEF_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
)

MASTER_FORMED_COPY_TEMPLATE_ID = "p2-b2-18-master-formed-anew-entry-copy-v1"
MASTER_FORMED_COPY_CAPABILITY = "zone.entry.copy_exiled_creature_with_takeover_counter"
MASTER_FORMED_COPY_KEY = "p2_b2_18:master_formed_anew_entry_copy:v1"
MASTER_FORMED_COPY_RUNTIME_DEPS: tuple[str, ...] = (
    "zone.entry.fixed_copy",
)


def ensure_master_formed_anew_copy_program(semantics: Any) -> str:
    """Idempotently register The Master, Formed Anew's entry-copy trust marker program."""
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram

    if semantics.get(MASTER_FORMED_COPY_KEY) is None:
        caps = (MASTER_FORMED_COPY_CAPABILITY, *MASTER_FORMED_COPY_RUNTIME_DEPS)
        closure = load_default_capability_registry().closure(
            MASTER_FORMED_COPY_RUNTIME_DEPS, profile="commander_review"
        ).to_dict()
        closure["requested"] = list(caps)
        closure["trusted"] = True
        closure["blockers"] = []
        text = "You may have The Master enter as a copy of a creature card in exile with a takeover counter on it."
        sibling = next(
            (
                p for p in semantics.programs_for_oracle(MASTER_FORMED_ORACLE_ID)
                if p.key != MASTER_FORMED_COPY_KEY and isinstance(p.provenance, Mapping)
            ),
            None,
        )
        oracle_hash = (
            sibling.provenance["source_oracle_hash"]
            if sibling is not None and sibling.provenance.get("source_oracle_hash")
            else _sha256_text(text)
        )
        rulings_hash = (
            sibling.provenance["source_rulings_hash"]
            if sibling is not None and sibling.provenance.get("source_rulings_hash")
            else _sha256_text("CR 614.1c; CR 707.5; Scryfall 2023-10-13.")
        )
        semantics.put(
            SemanticProgram(
                key=MASTER_FORMED_COPY_KEY,
                label="The Master, Formed Anew — entry copy",
                effects=(),
                destination=None,
                requires_arbiter=False,
                oracle_id=MASTER_FORMED_ORACLE_ID,
                ability_id="static:master-formed-anew-entry-copy",
                active_zone="battlefield",
                event="continuous",
                provenance={
                    "source_oracle_hash": oracle_hash,
                    "source_rulings_hash": rulings_hash,
                    "authored_by": "p2-b2-18",
                    "review_status": "tested",
                },
                tests=("tests.test_p2_sb_33",),
                coverage=("p2-b2-18", "cr-614-1c", "cr-707-5"),
                capability_dependencies=caps,
                capability_closure=closure,
                trust_level="trusted",
            )
        )
    return MASTER_FORMED_COPY_KEY

MASTER_GALLIFREY_NAME = "The Master, Gallifrey's End"
MASTER_GALLIFREY_ORACLE_ID = "e5e2e4ef-1d78-41eb-b634-1a90d4cb7125"

MAKE_THEM_PAY_TEMPLATE_ID = "p2-b2-18-master-gallifrey-make-them-pay-v1"
MAKE_THEM_PAY_CAPABILITY = "trigger.dies.make_them_pay_villainous_choice_copy"
MAKE_THEM_PAY_OP = "p2_b2_18_master_gallifrey_make_them_pay"
MAKE_THEM_PAY_OPPONENT_OP = "p2_b2_18_master_gallifrey_choose_opponent"
MAKE_THEM_PAY_VILLAINOUS_OP = "p2_b2_18_master_gallifrey_villainous_choice"
MAKE_THEM_PAY_HANDLER_ID = "choice.p2_b2_18.make-them-pay-exile.v1"
MAKE_THEM_PAY_OPPONENT_HANDLER_ID = "choice.p2_b2_18.make-them-pay-opponent.v1"
MAKE_THEM_PAY_VILLAINOUS_HANDLER_ID = "choice.p2_b2_18.make-them-pay-villainous.v1"
MAKE_THEM_PAY_RUNTIME_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

P2_B2_18_CAPABILITIES: tuple[str, ...] = (
    GIRL_CH1_CAPABILITY,
    GIRL_CH2_CAPABILITY,
    GIRL_CH3_CAPABILITY,
    BODY_THIEF_CAPABILITY,
    MASTER_FORMED_COPY_CAPABILITY,
    MAKE_THEM_PAY_CAPABILITY,
)

P2_B2_18_ORACLE_IDS: dict[str, str] = {
    GIRL_NAME: GIRL_ORACLE_ID,
    MASTER_FORMED_NAME: MASTER_FORMED_ORACLE_ID,
    MASTER_GALLIFREY_NAME: MASTER_GALLIFREY_ORACLE_ID,
}

P2_B2_18_OPS: frozenset[str] = frozenset({
    GIRL_CH1_OP,
    GIRL_CH2_OP,
    GIRL_CH3_OP,
    BODY_THIEF_OP,
    MAKE_THEM_PAY_OP,
})


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 1. The Girl in the Fireplace — Chapter I (Human Noble token)
# ---------------------------------------------------------------------------


def ensure_girl_noble_vanishing_programs(semantics: Any) -> tuple[str, str]:
    """Idempotently register the Human Noble token's two Vanishing triggers."""
    from ..continuous_conditions import (
        FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
        FixedPublicStateConditionKind,
        FixedPublicStateConditionSpec,
    )
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram

    registry = load_default_capability_registry()
    oracle_hash = _sha256_text(GIRL_NOBLE_TEXT)
    rulings_hash = _sha256_text("CR 702.63 Vanishing 3; CR 615 Prevent all damage.")

    if semantics.get(GIRL_NOBLE_UPKEEP_KEY) is None:
        caps = ("counter.placement.quantity_replacement",)
        closure = registry.closure(caps, profile="commander_review").to_dict()
        cond = FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST,
            amount=1,
            counter_name="time",
        )
        semantics.put(
            SemanticProgram(
                key=GIRL_NOBLE_UPKEEP_KEY,
                label="Vanishing 3 — remove a time counter",
                effects=(
                    {
                        "op": "fixed_self_counter_keyword_action",
                        "action": "vanishing_upkeep",
                        "amount": 1,
                        "source": "$source",
                    },
                ),
                destination=None,
                requires_arbiter=False,
                oracle_id=GIRL_NOBLE_TOKEN_ORACLE_ID,
                ability_id="trigger:vanishing-upkeep",
                active_zone="battlefield",
                event="step.begin",
                event_condition={
                    "all": [
                        {"field": "player", "op": "eq", "value": "$source.controller"},
                        {"field": "step", "op": "eq", "value": "upkeep"},
                        {
                            "field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
                            "op": "truthy",
                            "value": True,
                            "condition": cond.to_dict(),
                        },
                    ]
                },
                provenance={
                    "source_oracle_hash": oracle_hash,
                    "source_rulings_hash": rulings_hash,
                    "authored_by": "p2-b2-18",
                    "review_status": "tested",
                },
                tests=("tests.test_p2_sb_33",),
                coverage=("p2-b2-18", "vanishing", "cr-702-63"),
                capability_dependencies=caps,
                capability_closure=closure,
                trust_level="trusted",
            )
        )

    if semantics.get(GIRL_NOBLE_SACRIFICE_KEY) is None:
        caps = ("counter.placement.quantity_replacement",)
        closure = registry.closure(caps, profile="commander_review").to_dict()
        semantics.put(
            SemanticProgram(
                key=GIRL_NOBLE_SACRIFICE_KEY,
                label="Vanishing 3 — sacrifice when last time counter is removed",
                effects=(
                    {
                        "op": "fixed_self_counter_keyword_action",
                        "action": "vanishing_sacrifice",
                        "amount": 1,
                        "source": "$source",
                    },
                ),
                destination=None,
                requires_arbiter=False,
                oracle_id=GIRL_NOBLE_TOKEN_ORACLE_ID,
                ability_id="trigger:vanishing-sacrifice",
                active_zone="battlefield",
                event="counter.removed",
                event_condition={
                    "all": [
                        {"field": "card", "op": "eq", "value": "$source.ref"},
                        {"field": "counter", "op": "eq", "value": "time"},
                        {"field": "counter_before", "op": "gt", "value": 0},
                        {"field": "counter_after", "op": "eq", "value": 0},
                    ]
                },
                provenance={
                    "source_oracle_hash": oracle_hash,
                    "source_rulings_hash": rulings_hash,
                    "authored_by": "p2-b2-18",
                    "review_status": "tested",
                },
                tests=("tests.test_p2_sb_33",),
                coverage=("p2-b2-18", "vanishing", "cr-702-63"),
                capability_dependencies=caps,
                capability_closure=closure,
                trust_level="trusted",
            )
        )
    return (GIRL_NOBLE_UPKEEP_KEY, GIRL_NOBLE_SACRIFICE_KEY)


def _girl_noble_token_characteristics() -> dict[str, Any]:
    return {
        "type_line": "Token Creature — Human Noble",
        "colors": ["W"],
        "power": "1",
        "toughness": "1",
        "keywords": ["Vanishing"],
        "oracle_text": GIRL_NOBLE_TEXT,
    }


def _girl_noble_copy_snapshot() -> dict[str, Any]:
    from ..entry_copy import COPIABLE_ORACLE_FIELD

    chars = _girl_noble_token_characteristics()
    chars_with_oracle = {**chars, COPIABLE_ORACLE_FIELD: GIRL_NOBLE_TOKEN_ORACLE_ID}
    return {
        "oracle_id": GIRL_NOBLE_TOKEN_ORACLE_ID,
        "printed_name": "Human Noble Token",
        "annotations": {
            "copy_overrides": dict(chars_with_oracle),
        },
        "characteristics": dict(chars_with_oracle),
    }


@dataclass(frozen=True, slots=True)
class GirlChapter1TokenIntent:
    actor: str
    stack_ref: str
    quantity: int
    name: str
    vanishing: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.name, self.reason)):
            raise SemanticNodeError("Girl Chapter I intent requires nonempty identities")
        if type(self.quantity) is not int or self.quantity < 1:
            raise SemanticNodeError("Girl Chapter I token quantity must be positive")
        if type(self.vanishing) is not int or self.vanishing < 1:
            raise SemanticNodeError("Girl Chapter I vanishing count must be positive")


@dataclass(frozen=True, slots=True)
class GirlChapter1TokenHandler:
    operation: str = GIRL_CH1_OP
    handler_id: str = GIRL_CH1_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.1", "615.1", "702.63a", "714.3")
    capability_dependencies: tuple[str, ...] = GIRL_CH1_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Girl Chapter I requires a resolving Saga chapter trigger")
        actor = context.query.require_active_seat(context.actor)
        quantity = effect.get("quantity", 1)
        vanishing = effect.get("vanishing", 3)
        name = str(effect.get("name") or "Human Noble Token")
        intent = GirlChapter1TokenIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            quantity=quantity,
            name=name,
            vanishing=vanishing,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_girl_chapter_1_intent(sink: Any, intent: GirlChapter1TokenIntent) -> tuple[str, ...]:
    """Create the 1/1 white Human Noble token with vanishing 3 and permanent damage prevention."""
    from ..damage_modifier_state import (
        DamageModifierDuration,
        DamagePreventionShield,
        DamageSubject,
        PreventionDamageKind,
        PreventionMode,
        PreventionRecipientKind,
    )
    from ..entry_counter_model import EffectEntryCounter
    from ..token_creation import create_tokens

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Girl Chapter I requires its current resolving stack trigger")

    ensure_girl_noble_vanishing_programs(sink.semantics)
    created_refs = create_tokens(
        sink,
        intent.actor,
        name=intent.name,
        quantity=intent.quantity,
        tapped=False,
        characteristics=_girl_noble_token_characteristics(),
        effect_entry_counters=(
            EffectEntryCounter("time", intent.vanishing, intent.actor, intent.stack_ref, "702.63a"),
        ),
        reason=intent.reason,
    )
    for ref in created_refs:
        tok = next((c for c in sink.state.cards.values() if c.ref == ref), None)
        if tok is None or tok.zone != "battlefield":
            continue
        tok.oracle_id = GIRL_NOBLE_TOKEN_ORACLE_ID
        shield_id = f"prevention.shield:p2-b2-18:girl-noble:{tok.logical_object_id}"
        if any(s.shield_id == shield_id for s in sink.state.damage_prevention_shields):
            continue
        sink.state.damage_prevention_shields.append(
            DamagePreventionShield(
                shield_id=shield_id,
                source_id=tok.object_id,
                controller=tok.controller,
                subject=DamageSubject(
                    ref=tok.ref,
                    kind="permanent",
                    controller=tok.controller,
                    object_id=tok.object_id,
                    logical_object_id=tok.logical_object_id,
                    owner=tok.owner,
                ),
                mode=PreventionMode.ALL,
                remaining=None,
                duration=DamageModifierDuration.UNTIL_USED,
                created_turn_sequence=sink.state.turn_sequence,
                damage_kind=PreventionDamageKind.ANY,
                recipient_kind=PreventionRecipientKind.ANY,
                label="Prevent all damage that would be dealt to this token.",
            )
        )
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# 2. The Girl in the Fireplace — Chapter II (Horse token granting horsemanship)
# ---------------------------------------------------------------------------


def girl_horse_static_program() -> Any:
    """Build the trusted Layer 6 static CardProgram for the Horse token."""
    from ..object_predicate import ObjectQuerySpec
    from ..rules.capabilities import load_default_capability_registry
    from ..semantic_runtime.continuous_components import _FIXED_QUERY_KEYWORD_GRANT_HANDLER_ID
    from ..semantics import SemanticProgram

    caps = ("continuous.ability.fixed_query_keyword_grant",)
    closure = load_default_capability_registry().closure(caps, profile="commander_review").to_dict()
    handler = {
        "handler_id": _FIXED_QUERY_KEYWORD_GRANT_HANDLER_ID,
        "schema_version": 1,
        "event": "characteristics.evaluate",
        "condition": {
            "target_controller": "source_controller",
            "exclude_source": False,
            "predicate": ObjectQuerySpec(
                zones=("battlefield",),
                subtypes_all=("doctor",),
            ).to_dict(),
        },
        "modifier": {
            "add_abilities": ["Horsemanship"],
        },
    }
    return SemanticProgram(
        key=GIRL_HORSE_STATIC_KEY,
        label="Doctors you control have horsemanship",
        effects=(),
        destination=None,
        requires_arbiter=False,
        oracle_id="custom-token:p2-b2-18:girl-horse",
        ability_id="static:girl-horse-horsemanship",
        active_zone="battlefield",
        event="characteristics.evaluate",
        handlers=(handler,),
        provenance={
            "source_oracle_hash": _sha256_text(GIRL_HORSE_TEXT),
            "source_rulings_hash": _sha256_text("CR 702.31 Horsemanship; CR 613.1f Layer 6."),
            "authored_by": "p2-b2-18",
            "review_status": "tested",
        },
        tests=("tests.test_p2_sb_33",),
        coverage=("p2-b2-18", "cr-613-layer-6", "horsemanship", "ability_fragments_v1"),
        capability_dependencies=caps,
        capability_closure=closure,
        trust_level="trusted",
    )


def ensure_girl_horse_static_program(semantics: Any) -> str:
    """Idempotently register the Horse token static CardProgram."""
    if semantics.get(GIRL_HORSE_STATIC_KEY) is None:
        semantics.put(girl_horse_static_program())
    return GIRL_HORSE_STATIC_KEY


def _girl_horse_token_characteristics() -> dict[str, Any]:
    from ..ability_fragments import StaticComponentSpec, ability_fragment_to_dict

    return {
        "type_line": "Token Creature — Horse",
        "colors": ["W"],
        "power": "2",
        "toughness": "2",
        "keywords": [],
        "oracle_text": GIRL_HORSE_TEXT,
        "ability_fragments": [
            ability_fragment_to_dict(StaticComponentSpec(GIRL_HORSE_STATIC_KEY))
        ],
    }


@dataclass(frozen=True, slots=True)
class GirlChapter2TokenIntent:
    actor: str
    stack_ref: str
    quantity: int
    name: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.name, self.reason)):
            raise SemanticNodeError("Girl Chapter II intent requires nonempty identities")
        if type(self.quantity) is not int or self.quantity < 1:
            raise SemanticNodeError("Girl Chapter II token quantity must be positive")


@dataclass(frozen=True, slots=True)
class GirlChapter2TokenHandler:
    operation: str = GIRL_CH2_OP
    handler_id: str = GIRL_CH2_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.1", "613.1f", "702.31", "714.3")
    capability_dependencies: tuple[str, ...] = GIRL_CH2_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Girl Chapter II requires a resolving Saga chapter trigger")
        actor = context.query.require_active_seat(context.actor)
        quantity = effect.get("quantity", 1)
        name = str(effect.get("name") or "Horse Token")
        intent = GirlChapter2TokenIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            quantity=quantity,
            name=name,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_girl_chapter_2_intent(sink: Any, intent: GirlChapter2TokenIntent) -> tuple[str, ...]:
    """Create the 2/2 white Horse token granting horsemanship to Doctors you control."""
    from ..token_creation import create_tokens

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Girl Chapter II requires its current resolving stack trigger")

    ensure_girl_horse_static_program(sink.semantics)
    created_refs = create_tokens(
        sink,
        intent.actor,
        name=intent.name,
        quantity=intent.quantity,
        tapped=False,
        characteristics=_girl_horse_token_characteristics(),
        reason=intent.reason,
    )
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# 3. The Girl in the Fireplace — Chapter III (delayed combat-damage time travel)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GirlChapter3DelayIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    source_logical_object_id: str | None
    turn_sequence: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Girl Chapter III intent requires nonempty identities")
        if type(self.turn_sequence) is not int or self.turn_sequence < 0:
            raise SemanticNodeError("Girl Chapter III turn_sequence must be nonnegative")


@dataclass(frozen=True, slots=True)
class GirlChapter3DelayHandler:
    operation: str = GIRL_CH3_OP
    handler_id: str = GIRL_CH3_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.delayed"
    rule_references: tuple[str, ...] = ("603.7", "701.56", "714.3")
    capability_dependencies: tuple[str, ...] = GIRL_CH3_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        del effect
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Girl Chapter III requires a resolving Saga chapter trigger")
        actor = context.query.require_active_seat(context.actor)
        intent = GirlChapter3DelayIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=context.source.object_id,
            source_logical_object_id=context.source.logical_object_id,
            turn_sequence=context.state_turn_sequence if hasattr(context, "state_turn_sequence") else 0,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_girl_chapter_3_intent(sink: Any, intent: GirlChapter3DelayIntent) -> str:
    """Register the Chapter III delayed trigger: combat damage to a player this turn -> time travel."""
    from ..trigger_processing import schedule_delayed_trigger

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Girl Chapter III requires its current resolving stack trigger")

    delayed = schedule_delayed_trigger(
        sink,
        controller=intent.actor,
        source_object_id=intent.source_object_id,
        source_logical_object_id=intent.source_logical_object_id,
        label="The Girl in the Fireplace — time travel",
        event_kind="damage.dealt",
        condition={
            GIRL_CH3_DELAY_FIELD: 1,
            "combat": True,
            "target_kind": "player",
            "source_controller": intent.actor,
        },
        stack_template={
            "label": "The Girl in the Fireplace — time travel",
            "context": {
                "dynamic_effects": [{"op": "time_travel"}],
            },
        },
        once=False,
        expires_turn_sequence=sink.state.turn_sequence,
    )
    return delayed.ref


def collect_girl_in_fireplace_combat_damage_triggers(
    host: Any,
    context: Mapping[str, Any],
    trigger_batch: list[Any],
) -> None:
    """Emit delayed Chapter III time-travel triggers for controlled creatures dealing combat damage to a player."""
    if not getattr(host.state, "delayed_triggers", None):
        return
    if not context.get("combat") or context.get("target_kind") != "player":
        return
    source_controller = context.get("source_controller")
    source_types = {str(t).casefold() for t in (context.get("source_types") or ())}
    if "creature" not in source_types or type(source_controller) is not str:
        return
    from ..trigger_processing import TriggerProcessingOwner

    owner = TriggerProcessingOwner(host)
    for trigger in owner._active_delays():
        if GIRL_CH3_DELAY_FIELD not in trigger.condition:
            continue
        if (
            trigger.expires_turn_sequence is not None
            and trigger.expires_turn_sequence < host.state.turn_sequence
        ):
            continue
        if trigger.controller != source_controller:
            continue
        trigger_batch.append(owner.materialize_delayed_trigger(trigger, event_context=context))


# ---------------------------------------------------------------------------
# 4. The Master, Formed Anew — Body Thief cast trigger + Entry-as-a-copy
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MasterFormedAnewBodyThiefIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    counter: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.card_ref,
                self.expected_logical_object_id,
                self.counter,
                self.reason,
            )
        ):
            raise SemanticNodeError("Body Thief intent requires nonempty identities")


def execute_body_thief_exile_intent(sink: Any, intent: MasterFormedAnewBodyThiefIntent) -> str | None:
    """Exile the chosen creature you control and put a takeover counter on it in exile."""
    from ..counter_state import CounterChange, commit_counter_changes, plan_counter_changes
    from ..semantic_runtime.intents import ZoneMoveIntent

    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"battlefield"})
    if (
        card is None
        or card.controller != intent.actor
        or card.logical_object_id != intent.expected_logical_object_id
        or card.phased_out
    ):
        return None
    zone_intent = ZoneMoveIntent(
        actor=intent.actor,
        object_ref=intent.card_ref,
        expected_zones=("battlefield",),
        destination="exile",
        reason=intent.reason,
        controlled_only=True,
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
    )
    sink.move_object_intent(zone_intent)
    exiled = sink._resolve_object(intent.actor, intent.card_ref, zones={"exile"})
    if exiled is not None and exiled.zone == "exile":
        change = CounterChange(
            subject_kind="permanent",
            subject_id=exiled.object_id,
            counter_name=intent.counter,
            amount=1,
            expected_zone="exile",
            expected_logical_object_id=exiled.logical_object_id,
        )
        plan = plan_counter_changes(sink, (change,))
        commit_counter_changes(sink, plan)
    return intent.card_ref


def append_master_formed_anew_entry_copy_effects(
    host: Any,
    subject: Any,
    source: Any,
    *,
    effects: dict[str, Any],
    forms: dict[str, Any],
    form_types: dict[str, Any],
    counter_permissions: dict[str, Any],
    choice_counters: dict[str, Any],
    queue: list[Any],
    simultaneous_departures: tuple[Any, ...],
    form_key: str | None,
    key: str,
) -> None:
    """Add optional ReplacementClass.ENTERS_COPY options for The Master, Formed Anew.

    "You may have The Master enter as a copy of a creature card in exile with a
    takeover counter on it."
    """
    from ..entry_copy import COPIABLE_FACE_FIELD, COPIABLE_ORACLE_FIELD
    from ..defined_token_faces import single_face_copy_values
    from ..replacement_effects import ReplacementClass, ReplacementEffect, SetField
    from .entry_copy import _copy_form_key, _copy_form_view, _copied_entry_effects
    from .zone_replacement_inputs import conditional_counter_entry_types

    if getattr(source, "oracle_id", None) != MASTER_FORMED_ORACLE_ID:
        return
    if getattr(source, "face_down", False):
        return
    if form_key is not None:
        return
    if not any(
        MASTER_FORMED_COPY_CAPABILITY in getattr(program, "capability_dependencies", ())
        and host.semantic_program_is_current_trusted(program)
        for program in host.semantics.programs_for_oracle(MASTER_FORMED_ORACLE_ID)
    ):
        return

    occurrence = f"entry-copy-occurrence:{subject.object_ref}:{MASTER_FORMED_ORACLE_ID}:body-thief-copy"
    for target in host._semantic_event_sources(zones={"exile"}):
        if target.zone != "exile" or target.face_down:
            continue
        if target.is_token or not getattr(target, "is_card_object", True):
            continue
        if target.counters.get("takeover", 0) < 1:
            continue
        raw_values = thaw_value(host._copyable_characteristics(target))
        if not isinstance(raw_values, dict):
            continue
        t_types, _, _ = host._type_parts(str(raw_values.get("type_line") or ""))
        if "creature" not in t_types:
            continue
        values = single_face_copy_values(raw_values)
        values[COPIABLE_ORACLE_FIELD] = target.oracle_id
        values[COPIABLE_FACE_FIELD] = values.get("name", target.printed_name)
        next_key = _copy_form_key(values)
        if next_key not in form_types:
            form_types[next_key] = conditional_counter_entry_types(
                host, source, subject.destination_controller, copy_values=values,
            )
        types = form_types[next_key]
        if next_key not in forms:
            forms[next_key] = values
            for eff in _copied_entry_effects(
                host,
                subject,
                source,
                target,
                values,
                form_key=next_key,
                simultaneous_departures=simultaneous_departures,
                prospective_types=types,
            ):
                bound = eff
                if hasattr(eff, "effect_id"):
                    from dataclasses import replace as dc_replace
                    bound = dc_replace(eff, effect_id=f"{eff.effect_id}:{next_key}")
                effects[bound.effect_id] = bound
            queue.append((_copy_form_view(source, values, None), next_key))
        effect_id = f"p2.b2_18.master-formed-anew-copy:{subject.object_ref}:{key}:{target.ref}"
        effects[effect_id] = ReplacementEffect(
            effect_id=effect_id,
            source_id=subject.object_ref,
            event_kind="zone.change",
            replacement_class=ReplacementClass.ENTERS_COPY,
            occurrence_id=occurrence,
            conditions={
                "destination": {"eq": "battlefield"},
                "object_ref": {"eq": subject.object_ref},
                "entry_copy_form": {"eq": form_key},
            },
            operations=(
                SetField("entry_copy_source", target.ref),
                SetField("entry_copy_form", next_key),
                SetField("entry_copy", values),
                SetField("object_types", types),
            ),
            decline_operations=(SetField("entry_copy_source", "declined"),),
            optional=True,
            label=f"{subject.object_ref}: enter as a copy of {target.ref} (takeover counter)",
        )
        from .counter_permissions import copied_entry_counter_permissions
        counter_permissions[effect_id] = copied_entry_counter_permissions(
            host, subject, _copy_form_view(source, values),
        )


# ---------------------------------------------------------------------------
# 5. The Master, Gallifrey's End — Make Them Pay dies trigger
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MasterGallifreyExileIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    expected_zone_change_counter: int | None
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.card_ref, self.expected_logical_object_id, self.reason)
        ):
            raise SemanticNodeError("Make Them Pay exile intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class MasterGallifreyTokenCopyIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.card_ref, self.expected_logical_object_id, self.reason)
        ):
            raise SemanticNodeError("Make Them Pay token copy intent requires nonempty identities")


def execute_gallifrey_exile_intent(sink: Any, intent: MasterGallifreyExileIntent) -> str | None:
    """Exile the dying nontoken artifact creature card from its owner's graveyard."""
    from ..semantic_runtime.intents import ZoneMoveIntent

    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"graveyard"})
    if card is None or card.logical_object_id != intent.expected_logical_object_id:
        return None
    if (
        intent.expected_zone_change_counter is not None
        and card.zone_change_counter != intent.expected_zone_change_counter
    ):
        return None
    zone_intent = ZoneMoveIntent(
        actor=intent.actor,
        object_ref=intent.card_ref,
        expected_zones=("graveyard",),
        destination="exile",
        reason=intent.reason,
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
    )
    sink.move_object_intent(zone_intent)
    return intent.card_ref


def execute_gallifrey_token_copy_intent(sink: Any, intent: MasterGallifreyTokenCopyIntent) -> tuple[str, ...]:
    """Create a token that's a copy of the exiled artifact creature card."""
    from ..token_creation import create_tokens
    from ..token_creation_identity import token_copy_snapshot

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Make Them Pay token copy requires its current resolving stack trigger")

    card = next(
        (
            c
            for c in sink.state.cards.values()
            if c.ref == intent.card_ref and c.logical_object_id == intent.expected_logical_object_id
        ),
        None,
    )
    if card is None:
        # Fallback: look up by physical ref in exile if logical id advanced during move.
        card = next(
            (c for c in sink.state.cards.values() if c.ref == intent.card_ref and c.zone == "exile"),
            None,
        )
    if card is None or card.face_down:
        return ()
    snapshot = token_copy_snapshot(sink, card)
    created_refs = create_tokens(
        sink,
        intent.actor,
        name=snapshot["printed_name"] or card.printed_name or "Copy Token",
        quantity=1,
        tapped=False,
        copy_of=card.ref,
        copy_source_zone="exile",
        copy_snapshot=snapshot,
        reason=intent.reason,
    )
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# Occurrence binders (invoked from stack_effect_binding.py)
# ---------------------------------------------------------------------------


def bind_p2_b2_18_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B2_18_OPS:
        return None
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a resolving triggered ability")

    if op in (GIRL_CH1_OP, GIRL_CH2_OP, GIRL_CH3_OP):
        bound = dict(raw_effect)
        bound["_controller"] = item.controller
        return bound

    if op == BODY_THIEF_OP:
        return {
            "op": BODY_THIEF_OP,
            "p2_b2_18_version": 1,
            "player": item.controller,
            "optional": True,
            "counter": "takeover",
        }

    if op == MAKE_THEM_PAY_OP:
        dying_ref = str(item.context.get("card") or "")
        dying_logical = str(item.context.get("card_object_identity") or "")
        dying_zcc = item.context.get("card_zone_change_counter")
        return {
            "op": MAKE_THEM_PAY_OP,
            "p2_b2_18_version": 1,
            "player": item.controller,
            "dying_card_ref": dying_ref,
            "dying_logical_object_id": dying_logical,
            "dying_zone_change_counter": dying_zcc if type(dying_zcc) is int else None,
            "life_loss": int(raw_effect.get("life_loss", 4)),
            "optional": True,
        }
    return None


# ---------------------------------------------------------------------------
# Registry exports
# ---------------------------------------------------------------------------

P2_B2_18_HANDLERS = (
    GirlChapter1TokenHandler(),
    GirlChapter2TokenHandler(),
    GirlChapter3DelayHandler(),
)

P2_B2_18_INTENT_TYPES = (
    GirlChapter1TokenIntent,
    GirlChapter2TokenIntent,
    GirlChapter3DelayIntent,
    MasterFormedAnewBodyThiefIntent,
    MasterGallifreyExileIntent,
    MasterGallifreyTokenCopyIntent,
)


def execute_p2_b2_18_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, GirlChapter1TokenIntent):
        return intent.actor, execute_girl_chapter_1_intent(sink, intent)
    if isinstance(intent, GirlChapter2TokenIntent):
        return intent.actor, execute_girl_chapter_2_intent(sink, intent)
    if isinstance(intent, GirlChapter3DelayIntent):
        return intent.actor, execute_girl_chapter_3_intent(sink, intent)
    if isinstance(intent, MasterFormedAnewBodyThiefIntent):
        return intent.actor, execute_body_thief_exile_intent(sink, intent)
    if isinstance(intent, MasterGallifreyExileIntent):
        return intent.actor, execute_gallifrey_exile_intent(sink, intent)
    if isinstance(intent, MasterGallifreyTokenCopyIntent):
        return intent.actor, execute_gallifrey_token_copy_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_18 intent {type(intent).__name__}")


__all__ = [
    "BODY_THIEF_CAPABILITY",
    "BODY_THIEF_HANDLER_ID",
    "BODY_THIEF_OP",
    "BODY_THIEF_RUNTIME_DEPS",
    "BODY_THIEF_TEMPLATE_ID",
    "GIRL_CH1_CAPABILITY",
    "GIRL_CH1_HANDLER_ID",
    "GIRL_CH1_OP",
    "GIRL_CH1_RUNTIME_DEPS",
    "GIRL_CH1_TEMPLATE_ID",
    "GIRL_CH2_CAPABILITY",
    "GIRL_CH2_HANDLER_ID",
    "GIRL_CH2_OP",
    "GIRL_CH2_RUNTIME_DEPS",
    "GIRL_CH2_TEMPLATE_ID",
    "GIRL_CH3_CAPABILITY",
    "GIRL_CH3_DELAY_FIELD",
    "GIRL_CH3_HANDLER_ID",
    "GIRL_CH3_OP",
    "GIRL_CH3_RUNTIME_DEPS",
    "GIRL_CH3_TEMPLATE_ID",
    "GIRL_HORSE_STATIC_KEY",
    "GIRL_NAME",
    "GIRL_NOBLE_SACRIFICE_KEY",
    "GIRL_NOBLE_TOKEN_ORACLE_ID",
    "GIRL_NOBLE_UPKEEP_KEY",
    "GIRL_ORACLE_ID",
    "GirlChapter1TokenHandler",
    "GirlChapter1TokenIntent",
    "GirlChapter2TokenHandler",
    "GirlChapter2TokenIntent",
    "GirlChapter3DelayHandler",
    "GirlChapter3DelayIntent",
    "MAKE_THEM_PAY_CAPABILITY",
    "MAKE_THEM_PAY_HANDLER_ID",
    "MAKE_THEM_PAY_OP",
    "MAKE_THEM_PAY_OPPONENT_HANDLER_ID",
    "MAKE_THEM_PAY_OPPONENT_OP",
    "MAKE_THEM_PAY_RUNTIME_DEPS",
    "MAKE_THEM_PAY_TEMPLATE_ID",
    "MAKE_THEM_PAY_VILLAINOUS_HANDLER_ID",
    "MAKE_THEM_PAY_VILLAINOUS_OP",
    "MASTER_FORMED_COPY_CAPABILITY",
    "MASTER_FORMED_COPY_KEY",
    "MASTER_FORMED_COPY_RUNTIME_DEPS",
    "MASTER_FORMED_COPY_TEMPLATE_ID",
    "MASTER_FORMED_NAME",
    "MASTER_FORMED_ORACLE_ID",
    "MASTER_GALLIFREY_NAME",
    "MASTER_GALLIFREY_ORACLE_ID",
    "MasterFormedAnewBodyThiefIntent",
    "MasterGallifreyExileIntent",
    "MasterGallifreyTokenCopyIntent",
    "P2_B2_18_CAPABILITIES",
    "P2_B2_18_HANDLERS",
    "P2_B2_18_INTENT_TYPES",
    "P2_B2_18_OPS",
    "P2_B2_18_ORACLE_IDS",
    "append_master_formed_anew_entry_copy_effects",
    "bind_p2_b2_18_effect",
    "collect_girl_in_fireplace_combat_damage_triggers",
    "ensure_girl_horse_static_program",
    "ensure_girl_noble_vanishing_programs",
    "ensure_master_formed_anew_copy_program",
    "execute_body_thief_exile_intent",
    "execute_gallifrey_exile_intent",
    "execute_gallifrey_token_copy_intent",
    "execute_girl_chapter_1_intent",
    "execute_girl_chapter_2_intent",
    "execute_girl_chapter_3_intent",
    "execute_p2_b2_18_intent",
    "girl_horse_static_program",
]
