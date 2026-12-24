"""Consolidated P2 Stage B runtime module: tokens_counters_02_runtime.

Bundles: p2_b2_10_runtime, p2_b2_32_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any, Mapping

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_source_ids_from_item_272b61e2 as _source_ids_from_item


# === p2_b2_10_runtime ===
# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

XOLATOYAC_NAME = "Xolatoyac, the Smiling Flood"
XOLATOYAC_ORACLE_ID = "2c0fc559-857f-4239-97fa-379ced3dfc1f"
XOLATOYAC_FLOOD_TEMPLATE_ID = "p2-b2-10-xolatoyac-flood-land-v1"
XOLATOYAC_FLOOD_CAPABILITY = "trigger.etb_or_attack.flood_counter_add_island"
XOLATOYAC_FLOOD_OP = "p2_b2_10_xolatoyac_flood_land"
XOLATOYAC_FLOOD_HANDLER_ID = "choice.p2_b2_10.xolatoyac-flood-land.v1"
XOLATOYAC_FLOOD_EFFECT_PREFIX = "xolatoyac-flood:"
XOLATOYAC_FLOOD_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.subscription.fixed_multi_event",
    "target.revalidate_resolution",
    "counter.producer.fixed_effect",
    "continuous.resolution.fixed_target_basic_land_type",
    "trigger.event.normalized_zone_change",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)

XOLATOYAC_UNTAP_TEMPLATE_ID = "p2-b2-10-xolatoyac-end-step-untap-with-counters-v1"
XOLATOYAC_UNTAP_CAPABILITY = "trigger.end_step.untap_controlled_permanents_with_counter"
XOLATOYAC_UNTAP_OP = "p2_b2_10_xolatoyac_end_step_untap_with_counters"
XOLATOYAC_UNTAP_HANDLER_ID = "p2.b2_10.xolatoyac-end-step-untap.v1"
XOLATOYAC_UNTAP_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
)

BLINK_NAME = "Blink"
BLINK_ORACLE_ID = "f5fba11b-7669-40a0-97c7-6cb7c13acedd"
BLINK_CH1_TEMPLATE_ID = "p2-b2-10-blink-ch1-shuffle-investigate-v1"
BLINK_CH3_SEMANTIC_KEY = f"{BLINK_ORACLE_ID}:p2-b2-10-blink-ch3-shuffle-investigate-v1"
BLINK_CH13_CAPABILITY = "saga.chapter.target_creature_owner_shuffle_investigate"
BLINK_CH13_OP = "p2_b2_10_blink_shuffle_investigate"
BLINK_CH13_HANDLER_ID = "choice.p2_b2_10.blink-shuffle-investigate.v1"
BLINK_CH13_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "keyword_action.investigate.fixed",
    "trigger.placement.apnap",
)

BLINK_CH2_TEMPLATE_ID = "p2-b2-10-blink-ch2-alien-angel-token-v1"
BLINK_CH4_SEMANTIC_KEY = f"{BLINK_ORACLE_ID}:p2-b2-10-blink-ch4-alien-angel-token-v1"
BLINK_CH24_CAPABILITY = "saga.chapter.create_alien_angel_noncreature_trigger_token"
BLINK_CH24_OP = "p2_b2_10_blink_alien_angel_token"
BLINK_CH24_HANDLER_ID = "p2.b2_10.blink-alien-angel-token.v1"
BLINK_CH24_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "token.creation.fixed_definition",
    "combat.effect.remove_from_combat",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)

BLINK_ANGEL_TRIGGER_OP = "p2_b2_10_blink_angel_lose_creature"
BLINK_ANGEL_TRIGGER_HANDLER_ID = "p2.b2_10.blink-angel-lose-creature.v1"
BLINK_ANGEL_TRIGGER_SEMANTIC_KEY = "p2_b2_10:blink_alien_angel_lose_creature:v1"
BLINK_ANGEL_TRIGGER_ABILITY_ID = "trigger:p2-b2-10:blink-alien-angel-lose-creature"
BLINK_ANGEL_EFFECT_PREFIX = "blink-angel-noncreature:"
BLINK_ANGEL_TRIGGER_TEXT = (
    "Whenever an opponent casts a creature spell, this token isn't a creature until end of turn."
)
BLINK_ANGEL_TOKEN_TEXT = (
    "First strike, vigilance\n"
    "Whenever an opponent casts a creature spell, this token isn't a creature until end of turn."
)
BLINK_ANGEL_TRIGGER_RUNTIME_DEPS: tuple[str, ...] = (
    "combat.effect.remove_from_combat",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)

CRISIS_NAME = "Crisis of Conscience"
CRISIS_ORACLE_ID = "d5862292-9ef9-4bf2-b468-45bfe0d70f7a"
CRISIS_TEMPLATE_ID = "p2-b2-10-crisis-of-conscience-modal-v1"
CRISIS_SEMANTIC_KEY = f"{CRISIS_ORACLE_ID}:spell:front:n1"
CRISIS_CAPABILITY = "spell.modal.destroy_all_tokens_or_nonland_nontoken"
CRISIS_MODE_OP = "p2_b2_10_crisis_of_conscience"
CRISIS_MODE_HANDLER_ID = "choice.p2_b2_10.crisis-of-conscience.v1"
CRISIS_MODE_TOKENS = "destroy_all_tokens"
CRISIS_MODE_NONLAND_NONTOKEN = "destroy_all_nonland_nontoken"
CRISIS_MODES: tuple[str, str] = (CRISIS_MODE_TOKENS, CRISIS_MODE_NONLAND_NONTOKEN)
CRISIS_RUNTIME_DEPS: tuple[str, ...] = (
    "permanent.destroy.fixed_set",
)

P2_B2_10_CAPABILITIES: tuple[str, ...] = (
    XOLATOYAC_FLOOD_CAPABILITY,
    XOLATOYAC_UNTAP_CAPABILITY,
    BLINK_CH13_CAPABILITY,
    BLINK_CH24_CAPABILITY,
    CRISIS_CAPABILITY,
)

P2_B2_10_ORACLE_IDS: dict[str, str] = {
    XOLATOYAC_NAME: XOLATOYAC_ORACLE_ID,
    BLINK_NAME: BLINK_ORACLE_ID,
    CRISIS_NAME: CRISIS_ORACLE_ID,
}

P2_B2_10_OPS: frozenset[str] = frozenset({
    XOLATOYAC_FLOOD_OP,
    XOLATOYAC_UNTAP_OP,
    BLINK_CH13_OP,
    BLINK_CH24_OP,
    BLINK_ANGEL_TRIGGER_OP,
    CRISIS_MODE_OP,
})

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _assert_resolving_stack_item(sink: Any, actor: str, stack_ref: str, label: str) -> Any:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError(f"{label} requires its current resolving stack item")
    return item


def _card_has_type(sink: Any, card: Any, card_type: str) -> bool:
    eff = sink._effective_card_data(card)
    raw_types = eff.get("types")
    if raw_types:
        if card_type.casefold() in {str(t).casefold() for t in raw_types}:
            return True
    type_line = str(eff.get("type_line") or "")
    left = type_line.split("—", 1)[0].split("--", 1)[0]
    return card_type.casefold() in {w.casefold() for w in left.split()}


# ---------------------------------------------------------------------------
# Occurrence binders
# ---------------------------------------------------------------------------


def bind_p2_b2_10_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind resolving stack item facts for ``p2_b2_10`` operations."""
    del host
    op = raw_effect.get("op")
    if op not in P2_B2_10_OPS:
        return None
    if item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a currently resolving stack item")
    if op == CRISIS_MODE_OP:
        if item.kind not in {"spell", "spell_copy"}:
            raise ValueError("Crisis of Conscience requires a resolving spell")
        return {
            "op": CRISIS_MODE_OP,
            "p2_b2_10_version": 1,
            "player": item.controller,
            "modes": list(CRISIS_MODES),
        }
    if item.kind not in {"triggered_ability", "triggered_ability_copy"}:
        raise ValueError(f"{op} requires a resolving triggered ability")
    if op == XOLATOYAC_FLOOD_OP:
        if len(item.targets) != 1 or raw_effect.get("counter") != "flood":
            raise ValueError("Flood placement requires the announced land")
        return {
            "card": item.targets[0],
            "op": XOLATOYAC_FLOOD_OP,
            "p2_b2_10_version": 1,
            "player": item.controller,
            "counter": str(raw_effect.get("counter") or "flood"),
        }
    if op == XOLATOYAC_UNTAP_OP:
        return {
            "op": XOLATOYAC_UNTAP_OP,
            "p2_b2_10_version": 1,
            "player": item.controller,
        }
    if op == BLINK_CH13_OP:
        return {
            "op": BLINK_CH13_OP,
            "p2_b2_10_version": 1,
            "player": item.controller,
        }
    if op == BLINK_CH24_OP:
        return {
            "op": BLINK_CH24_OP,
            "p2_b2_10_version": 1,
            "player": item.controller,
            "quantity": int(raw_effect.get("quantity", 1)),
            "name": str(raw_effect.get("name") or "Alien Angel Token"),
        }
    if op == BLINK_ANGEL_TRIGGER_OP:
        return {
            "op": BLINK_ANGEL_TRIGGER_OP,
            "p2_b2_10_version": 1,
            "player": item.controller,
            "source_object_id": item.source_object_id,
            "source_logical_object_id": item.context.get("source_logical_object_id"),
        }
    return None


# ---------------------------------------------------------------------------
# 1. Xolatoyac, the Smiling Flood
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class XolatoyacFloodLandIntent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    counter: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.target_ref,
                self.expected_logical_object_id,
                self.counter,
                self.reason,
            )
        ):
            raise SemanticNodeError("Xolatoyac flood land intent requires nonempty identities")
        if self.counter != "flood":
            raise SemanticNodeError("Xolatoyac flood land intent requires counter 'flood'")


def execute_xolatoyac_flood_land_intent(sink: Any, intent: XolatoyacFloodLandIntent) -> dict[str, Any]:
    """Put a flood counter on the chosen land and apply Layer 4 Island while it has one."""
    from ..continuous_effect_model import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import commit_continuous_effect
    from ..counter_placement import place_counters_on_refs
    from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec

    item = _assert_resolving_stack_item(sink, intent.actor, intent.stack_ref, "Xolatoyac flood land")
    land = sink._resolve_object(intent.actor, intent.target_ref, zones={"battlefield"})
    if (
        land is None
        or land.zone != "battlefield"
        or land.phased_out
        or land.logical_object_id != intent.expected_logical_object_id
        or not _card_has_type(sink, land, "land")
    ):
        return {"land_ref": None, "flood_counters_after": 0, "effect_committed": False}

    results = place_counters_on_refs(
        sink,
        actor=intent.actor,
        object_refs=(land.ref,),
        counter_name=intent.counter,
        amount=1,
        reason=intent.reason,
        source_ref=item.source_object_id,
    )
    after_count = int(land.counters.get(intent.counter, 0) or 0)
    if results:
        after_count = int(results[0].after)

    # Scryfall 2023-11-10:
    # - Stays an Island until the flood counter is removed, even if Xolatoyac leaves.
    # - Retains any land types and abilities it already had; gains "{T}: Add {U}".
    effect_id = f"{XOLATOYAC_FLOOD_EFFECT_PREFIX}{land.logical_object_id}"
    already_exists = any(
        getattr(eff, "effect_id", None) == effect_id for eff in sink.state.continuous_effects
    )
    committed = False
    if not already_exists:
        effect = ContinuousEffect(
            effect_id=effect_id,
            source_id=item.source_object_id or intent.stack_ref,
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=sink._next_zone_timestamp(),
            operations=(
                ContinuousOperation("add_types", ("Island",), field="subtypes"),
            ),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            applies=ObjectQuerySpec(
                zones=("battlefield",),
                state_predicate=PermanentStatePredicateSpec(
                    counter_name="flood",
                    minimum_counter_count=1,
                ),
            ),
            locked_objects=(ContinuousObjectIdentity(land.object_id, land.logical_object_id),),
        )
        commit_continuous_effect(sink.state, effect)
        committed = True

    return {
        "land_ref": land.ref,
        "flood_counters_after": after_count,
        "effect_committed": committed,
    }


@dataclass(frozen=True, slots=True)
class XolatoyacEndStepUntapIntent:
    actor: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Xolatoyac end-step untap intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class XolatoyacEndStepUntapHandler:
    operation: str = XOLATOYAC_UNTAP_OP
    handler_id: str = XOLATOYAC_UNTAP_HANDLER_ID
    schema_version: int = 1
    family: str = "permanent.tap_state"
    rule_references: tuple[str, ...] = ("122.1", "513.1", "603.2", "701.21")
    capability_dependencies: tuple[str, ...] = XOLATOYAC_UNTAP_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        del effect
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Xolatoyac end-step untap requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        intent = XolatoyacEndStepUntapIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_xolatoyac_end_step_untap_intent(
    sink: Any,
    intent: XolatoyacEndStepUntapIntent,
) -> tuple[str, ...]:
    """Untap each tapped permanent ``intent.actor`` controls that has at least one counter."""
    from ..tap_state import set_permanent_tapped

    _assert_resolving_stack_item(sink, intent.actor, intent.stack_ref, "Xolatoyac end-step untap")
    untapped_refs: list[str] = []
    bf_ids = list(sink.state.players[intent.actor].zones["battlefield"])
    for oid in bf_ids:
        card = sink.state.cards.get(oid)
        if card is None or card.zone != "battlefield" or card.phased_out or card.controller != intent.actor:
            continue
        if not card.tapped:
            continue
        total_counters = sum(v for v in card.counters.values() if type(v) is int and v > 0)
        if total_counters <= 0:
            continue
        changed = set_permanent_tapped(
            sink,
            card.ref,
            actor=intent.actor,
            tapped=False,
            reason=intent.reason,
            logical_object_id=card.logical_object_id,
        )
        if changed:
            untapped_refs.append(card.ref)
    return tuple(untapped_refs)


# ---------------------------------------------------------------------------
# 2. Blink (Chapters I, III and II, IV + Alien Angel token trigger)
# ---------------------------------------------------------------------------


def _existing_blink_hashes(semantics: Any) -> tuple[str | None, str | None]:
    for prog in semantics.programs_for_oracle(BLINK_ORACLE_ID):
        if prog.key in {BLINK_CH3_SEMANTIC_KEY, BLINK_CH4_SEMANTIC_KEY}:
            continue
        prov = prog.provenance or {}
        oh = prov.get("source_oracle_hash")
        rh = prov.get("source_rulings_hash")
        if oh or rh:
            return (str(oh) if oh else None, str(rh) if rh else None)
    return None, None


def _blink_ch3_program(
    *,
    source_oracle_hash: str | None = None,
    source_rulings_hash: str | None = None,
) -> Any:
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram

    caps = BLINK_CH13_RUNTIME_DEPS
    closure = load_default_capability_registry().closure(caps, profile="commander_review").to_dict()
    oracle_hash = source_oracle_hash or hashlib.sha256(
        b"I, III \xe2\x80\x94 Choose target creature. Its owner shuffles it into their library, then investigates."
    ).hexdigest()
    rulings_hash = source_rulings_hash or hashlib.sha256(
        b"2023-10-13: Out-of-order chapters supported; first ability triggers on I and III."
    ).hexdigest()
    return SemanticProgram(
        key=BLINK_CH3_SEMANTIC_KEY,
        label="Blink — Chapter III (shuffle target creature, owner investigates)",
        effects=({"op": BLINK_CH13_OP, "p2_b2_10_version": 1},),
        destination=None,
        requires_arbiter=False,
        oracle_id=BLINK_ORACLE_ID,
        ability_id="front:n1:chapter3",
        active_zone="battlefield",
        event="saga.chapter.3",
        event_condition=None,
        provenance={
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "p2-b2-10",
            "review_status": "tested",
        },
        tests=("tests.test_p2_sb_25.P2Sb25BlinkEngineTests.test_blink_full_chapter_sequence_and_sacrifice_after_iv",),
        coverage=("p2-b2-10", "trigger-event-saga-chapter", "cr-714-2b-multi-chapter"),
        capability_dependencies=caps,
        capability_closure=closure,
        trust_level="trusted",
    )


def _blink_ch4_program(
    *,
    source_oracle_hash: str | None = None,
    source_rulings_hash: str | None = None,
) -> Any:
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram

    caps = BLINK_CH24_RUNTIME_DEPS
    closure = load_default_capability_registry().closure(caps, profile="commander_review").to_dict()
    oracle_hash = source_oracle_hash or hashlib.sha256(
        b"II, IV \xe2\x80\x94 Create a 2/2 black Alien Angel artifact creature token with first strike, vigilance, "
        b"and \"Whenever an opponent casts a creature spell, this token isn't a creature until end of turn.\""
    ).hexdigest()
    rulings_hash = source_rulings_hash or hashlib.sha256(
        b"2023-10-13: Out-of-order chapters supported; last ability triggers on II and IV."
    ).hexdigest()
    return SemanticProgram(
        key=BLINK_CH4_SEMANTIC_KEY,
        label="Blink — Chapter IV (create Alien Angel artifact creature token)",
        effects=({"op": BLINK_CH24_OP, "p2_b2_10_version": 1, "quantity": 1, "name": "Alien Angel Token"},),
        destination=None,
        requires_arbiter=False,
        oracle_id=BLINK_ORACLE_ID,
        ability_id="front:n2:chapter4",
        active_zone="battlefield",
        event="saga.chapter.4",
        event_condition=None,
        provenance={
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "p2-b2-10",
            "review_status": "tested",
        },
        tests=("tests.test_p2_sb_25.P2Sb25BlinkEngineTests.test_blink_full_chapter_sequence_and_sacrifice_after_iv",),
        coverage=("p2-b2-10", "trigger-event-saga-chapter", "cr-714-2b-multi-chapter"),
        capability_dependencies=caps,
        capability_closure=closure,
        trust_level="trusted",
    )


def _blink_angel_trigger_program() -> Any:
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram

    caps = BLINK_ANGEL_TRIGGER_RUNTIME_DEPS
    closure = load_default_capability_registry().closure(caps, profile="commander_review").to_dict()
    oracle_hash = hashlib.sha256(BLINK_ANGEL_TRIGGER_TEXT.encode("utf-8")).hexdigest()
    rulings_hash = hashlib.sha256(
        b"2023-10-13: Token stops being a creature, Alien, and Angel until EOT while remaining an artifact; "
        b"removed from combat if attacking or blocking."
    ).hexdigest()
    return SemanticProgram(
        key=BLINK_ANGEL_TRIGGER_SEMANTIC_KEY,
        label="Alien Angel Token — opponent creature spell removes creature type until EOT",
        effects=({"op": BLINK_ANGEL_TRIGGER_OP, "p2_b2_10_version": 1},),
        destination=None,
        requires_arbiter=False,
        oracle_id="token:p2-b2-10:blink-alien-angel",
        ability_id=BLINK_ANGEL_TRIGGER_ABILITY_ID,
        active_zone="battlefield",
        event="spell.cast",
        event_condition={
            "all": [
                {"field": "controller", "op": "ne", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["creature"]},
            ]
        },
        provenance={
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "p2-b2-10",
            "review_status": "tested",
        },
        tests=(
            "tests.test_p2_sb_25.P2Sb25BlinkEngineTests.test_alien_angel_stops_being_creature_and_is_removed_from_combat",
        ),
        coverage=("p2-b2-10", "cr-205-1a-type-loss", "cr-506-4-combat-removal"),
        capability_dependencies=caps,
        capability_closure=closure,
        trust_level="trusted",
    )


def ensure_blink_programs(semantics: Any) -> tuple[str, str, str]:
    """Idempotently register Blink's chapters III & IV and the Alien Angel token trigger.

    Copies ``source_oracle_hash`` and ``source_rulings_hash`` from the compiled
    Blink chapter I/II programs so ``card_programs_from_semantic_programs`` sees
    one consistent provenance group for ``BLINK_ORACLE_ID``.
    """
    oracle_hash, rulings_hash = _existing_blink_hashes(semantics)
    existing_ch3 = semantics.get(BLINK_CH3_SEMANTIC_KEY)
    if existing_ch3 is None or (
        oracle_hash is not None
        and existing_ch3.provenance.get("source_oracle_hash") != oracle_hash
    ) or (
        rulings_hash is not None
        and existing_ch3.provenance.get("source_rulings_hash") != rulings_hash
    ):
        semantics.put(
            _blink_ch3_program(
                source_oracle_hash=oracle_hash,
                source_rulings_hash=rulings_hash,
            )
        )
    existing_ch4 = semantics.get(BLINK_CH4_SEMANTIC_KEY)
    if existing_ch4 is None or (
        oracle_hash is not None
        and existing_ch4.provenance.get("source_oracle_hash") != oracle_hash
    ) or (
        rulings_hash is not None
        and existing_ch4.provenance.get("source_rulings_hash") != rulings_hash
    ):
        semantics.put(
            _blink_ch4_program(
                source_oracle_hash=oracle_hash,
                source_rulings_hash=rulings_hash,
            )
        )
    if semantics.get(BLINK_ANGEL_TRIGGER_SEMANTIC_KEY) is None:
        semantics.put(_blink_angel_trigger_program())
    return (BLINK_CH3_SEMANTIC_KEY, BLINK_CH4_SEMANTIC_KEY, BLINK_ANGEL_TRIGGER_SEMANTIC_KEY)


def _blink_alien_angel_token_characteristics() -> dict[str, Any]:
    from ..ability_fragments import GrantedTriggeredAbilitySpec, ability_fragment_to_dict

    return {
        "type_line": "Token Artifact Creature — Alien Angel",
        "colors": ["B"],
        "power": "2",
        "toughness": "2",
        "keywords": ["First Strike", "Vigilance"],
        "oracle_text": BLINK_ANGEL_TOKEN_TEXT,
        "ability_fragments": [
            ability_fragment_to_dict(
                GrantedTriggeredAbilitySpec(
                    ability_id=BLINK_ANGEL_TRIGGER_ABILITY_ID,
                    semantic_key=BLINK_ANGEL_TRIGGER_SEMANTIC_KEY,
                    event="spell.cast",
                    label=BLINK_ANGEL_TRIGGER_TEXT,
                )
            )
        ],
    }


@dataclass(frozen=True, slots=True)
class BlinkShuffleInvestigateIntent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.target_ref,
                self.expected_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("Blink shuffle/investigate intent requires nonempty identities")


def execute_blink_shuffle_investigate_intent(
    sink: Any,
    intent: BlinkShuffleInvestigateIntent,
) -> dict[str, Any]:
    """Target creature's owner shuffles it into their library, then investigates."""
    from ..fixed_token_production import clue_token_effect
    from ..token_creation import create_tokens
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    _assert_resolving_stack_item(sink, intent.actor, intent.stack_ref, "Blink chapter I/III")
    card = sink._resolve_object(intent.actor, intent.target_ref, zones={"battlefield"})
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.logical_object_id != intent.expected_logical_object_id
        or not _card_has_type(sink, card, "creature")
    ):
        return {"owner": None, "shuffled": False, "clues_created": ()}

    owner_seat = card.owner
    ZoneTransitionOwner(sink).move_card(
        card.object_id,
        "library",
        reason=intent.reason,
        semantic_events=True,
        transition_kind=ZoneTransitionKind.ORDINARY,
    )
    # Shuffle owner's library (CR 701.20a: even if the creature was a token, owner still shuffles).
    sink.shuffle_library(
        owner_seat,
        reason=intent.reason,
        actor=intent.actor,
        shuffling_player=owner_seat,
    )
    # Reminder text: "(They create a Clue token.)" — the creature's OWNER investigates.
    clue = clue_token_effect(1)
    clues = create_tokens(
        sink,
        owner_seat,
        name=str(clue["name"]),
        quantity=1,
        tapped=False,
        characteristics=dict(clue["characteristics"]),
        reason=intent.reason,
    )
    return {"owner": owner_seat, "shuffled": True, "clues_created": tuple(clues)}


@dataclass(frozen=True, slots=True)
class BlinkAlienAngelTokenIntent:
    actor: str
    stack_ref: str
    quantity: int
    name: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.name, self.reason)):
            raise SemanticNodeError("Blink Alien Angel token intent requires nonempty identities")
        if type(self.quantity) is not int or self.quantity < 1:
            raise SemanticNodeError("Blink Alien Angel token quantity must be a positive integer")


@dataclass(frozen=True, slots=True)
class BlinkAlienAngelTokenHandler:
    operation: str = BLINK_CH24_OP
    handler_id: str = BLINK_CH24_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.1", "205.1a", "506.4", "714.2b")
    capability_dependencies: tuple[str, ...] = BLINK_CH24_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Blink Alien Angel token requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        quantity = effect.get("quantity", 1)
        if type(quantity) is not int or quantity < 1:
            raise SemanticNodeError("Blink Alien Angel token quantity must be a positive integer")
        name = str(effect.get("name") or "Alien Angel Token")
        intent = BlinkAlienAngelTokenIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            quantity=quantity,
            name=name,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_blink_alien_angel_token_intent(
    sink: Any,
    intent: BlinkAlienAngelTokenIntent,
) -> tuple[str, ...]:
    """Create Blink's 2/2 black Alien Angel artifact creature token(s)."""
    from ..token_creation import create_tokens

    _assert_resolving_stack_item(sink, intent.actor, intent.stack_ref, "Blink chapter II/IV")
    ensure_blink_programs(sink.semantics)
    created = create_tokens(
        sink,
        intent.actor,
        name=intent.name,
        quantity=intent.quantity,
        tapped=False,
        characteristics=_blink_alien_angel_token_characteristics(),
        reason=intent.reason,
    )
    return tuple(created)


@dataclass(frozen=True, slots=True)
class BlinkAngelLoseCreatureIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    source_logical_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Blink Alien Angel lose-creature intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class BlinkAngelLoseCreatureHandler:
    operation: str = BLINK_ANGEL_TRIGGER_OP
    handler_id: str = BLINK_ANGEL_TRIGGER_HANDLER_ID
    schema_version: int = 1
    family: str = "continuous.type_removal"
    rule_references: tuple[str, ...] = ("205.1a", "205.3m", "506.4", "613.1d")
    capability_dependencies: tuple[str, ...] = BLINK_ANGEL_TRIGGER_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Blink Alien Angel trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        source_oid = effect.get("source_object_id")
        source_lid = effect.get("source_logical_object_id")
        intent = BlinkAngelLoseCreatureIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=source_oid if isinstance(source_oid, str) and source_oid else None,
            source_logical_object_id=source_lid if isinstance(source_lid, str) and source_lid else None,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_blink_angel_lose_creature_intent(
    sink: Any,
    intent: BlinkAngelLoseCreatureIntent,
) -> bool:
    """Remove Creature card type (and Alien/Angel subtypes) from the token until EOT (CR 205.1a, 506.4)."""
    from ..continuous_effect_model import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import commit_continuous_effect
    from ..object_predicate import ObjectQuerySpec

    _assert_resolving_stack_item(sink, intent.actor, intent.stack_ref, "Blink Alien Angel trigger")
    if not intent.source_object_id:
        return False
    token = sink.state.cards.get(intent.source_object_id)
    if (
        token is None
        or token.zone != "battlefield"
        or token.phased_out
        or (intent.source_logical_object_id and token.logical_object_id != intent.source_logical_object_id)
    ):
        return False

    stamp = sink._next_zone_timestamp()
    effect = ContinuousEffect(
        effect_id=f"{BLINK_ANGEL_EFFECT_PREFIX}{token.logical_object_id}:{stamp}",
        source_id=token.object_id,
        layer=Layer.TYPE,
        sublayer="4",
        timestamp=stamp,
        operations=(ContinuousOperation("remove_creature_card_type"),),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        applies=ObjectQuerySpec(zones=("battlefield",)),
        locked_objects=(ContinuousObjectIdentity(token.object_id, token.logical_object_id),),
    )
    commit_continuous_effect(sink.state, effect)
    # CR 506.4 / Scryfall 2023-10-13: removed from combat if attacking or blocking;
    # creatures it was blocking remain considered blocked.
    sink._remove_object_from_combat(token, reason="stopped being a creature")
    return True


# ---------------------------------------------------------------------------
# 3. Crisis of Conscience
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CrisisOfConscienceDestroyIntent:
    actor: str
    stack_ref: str
    mode: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.mode, self.reason)):
            raise SemanticNodeError("Crisis of Conscience intent requires nonempty identities")
        if self.mode not in CRISIS_MODES:
            raise SemanticNodeError(f"Unsupported Crisis of Conscience mode {self.mode!r}")


def execute_crisis_of_conscience_destroy_intent(
    sink: Any,
    intent: CrisisOfConscienceDestroyIntent,
) -> tuple[str, ...]:
    """Destroy all tokens OR all nonland, nontoken permanents via ``destroy_permanent_refs``."""
    from ..destruction import destroy_permanent_refs

    _assert_resolving_stack_item(sink, intent.actor, intent.stack_ref, "Crisis of Conscience")
    target_refs: list[str] = []
    for seat in sink.seats:
        for oid in list(sink.state.players[seat].zones["battlefield"]):
            card = sink.state.cards.get(oid)
            if card is None or card.zone != "battlefield" or card.phased_out:
                continue
            if intent.mode == CRISIS_MODE_TOKENS:
                if card.is_token:
                    target_refs.append(card.ref)
            elif intent.mode == CRISIS_MODE_NONLAND_NONTOKEN:
                if not card.is_token and not _card_has_type(sink, card, "land"):
                    target_refs.append(card.ref)
    if not target_refs:
        return ()
    destroy_permanent_refs(
        sink,
        target_refs,
        actor=intent.actor,
        reason=intent.reason,
    )
    return tuple(target_refs)


def _crisis_spell_program() -> Any:
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram

    caps = CRISIS_RUNTIME_DEPS
    closure = load_default_capability_registry().closure(caps, profile="commander_review").to_dict()
    oracle_hash = hashlib.sha256(
        b"Choose one \xe2\x80\x94\n\xe2\x80\xa2 Destroy all tokens.\n\xe2\x80\xa2 Destroy all nonland, nontoken permanents."
    ).hexdigest()
    rulings_hash = hashlib.sha256(b"no-rulings").hexdigest()
    return SemanticProgram(
        key=CRISIS_SEMANTIC_KEY,
        label="Crisis of Conscience",
        effects=({
            "op": CRISIS_MODE_OP,
            "p2_b2_10_version": 1,
            "modes": list(CRISIS_MODES),
        },),
        destination="graveyard",
        requires_arbiter=False,
        oracle_id=CRISIS_ORACLE_ID,
        ability_id="front:n1:modal",
        active_zone="stack",
        event="resolve",
        event_condition=None,
        provenance={
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "p2-b2-10",
            "review_status": "tested",
        },
        tests=(
            "tests.test_p2_sb_25.P2Sb25CrisisOfConscienceEngineTests.test_crisis_mode_destroy_all_tokens",
            "tests.test_p2_sb_25.P2Sb25CrisisOfConscienceEngineTests.test_crisis_mode_destroy_all_nonland_nontoken_and_replay",
        ),
        coverage=("p2-b2-10", "modal-spell", "cr-700-2-modal", "cr-701-8-destroy"),
        capability_dependencies=caps,
        capability_closure=closure,
        trust_level="trusted",
    )


def ensure_crisis_program(semantics: Any) -> str:
    """Idempotently register Crisis of Conscience's modal spell program."""
    if semantics.get(CRISIS_SEMANTIC_KEY) is None:
        semantics.put(_crisis_spell_program())
    return CRISIS_SEMANTIC_KEY


# ---------------------------------------------------------------------------
# Registry & dispatcher
# ---------------------------------------------------------------------------

P2_B2_10_HANDLERS = (
    XolatoyacEndStepUntapHandler(),
    BlinkAlienAngelTokenHandler(),
    BlinkAngelLoseCreatureHandler(),
)

P2_B2_10_INTENT_TYPES = (
    XolatoyacFloodLandIntent,
    XolatoyacEndStepUntapIntent,
    BlinkShuffleInvestigateIntent,
    BlinkAlienAngelTokenIntent,
    BlinkAngelLoseCreatureIntent,
    CrisisOfConscienceDestroyIntent,
)


def execute_p2_b2_10_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, XolatoyacFloodLandIntent):
        return intent.actor, execute_xolatoyac_flood_land_intent(sink, intent)
    if isinstance(intent, XolatoyacEndStepUntapIntent):
        return intent.actor, execute_xolatoyac_end_step_untap_intent(sink, intent)
    if isinstance(intent, BlinkShuffleInvestigateIntent):
        return intent.actor, execute_blink_shuffle_investigate_intent(sink, intent)
    if isinstance(intent, BlinkAlienAngelTokenIntent):
        return intent.actor, execute_blink_alien_angel_token_intent(sink, intent)
    if isinstance(intent, BlinkAngelLoseCreatureIntent):
        return intent.actor, execute_blink_angel_lose_creature_intent(sink, intent)
    if isinstance(intent, CrisisOfConscienceDestroyIntent):
        return intent.actor, execute_crisis_of_conscience_destroy_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_10 intent {type(intent).__name__}")


# === p2_b2_32_runtime ===
# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

VAULT_87_NAME = "Vault 87: Forced Evolution"
VAULT_87_ORACLE_ID = "1eb22223-edd4-42bf-a127-e16191cbd1c1"
VAULT_87_CH2_TEMPLATE_ID = "p2-b2-32-vault-87-ch2-v1"
VAULT_87_CH2_CAPABILITY = "saga.vault_87.ch2_counter_and_add_mutant_subtype"
VAULT_87_CH2_OP = "p2_b2_32_vault_87_ch2"
VAULT_87_CH2_HANDLER_ID = "choice.p2_b2_32.vault-87-ch2.v1"
VAULT_87_CH2_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "counter.producer.fixed_effect",
    "counter.placement.quantity_replacement",
    "trigger.placement.apnap",
)

CONNIVE_CONCOCT_NAME = "Connive // Concoct"
CONNIVE_FACE_NAME = "Connive"
CONCOCT_FACE_NAME = "Concoct"
CONNIVE_CONCOCT_ORACLE_ID = "6e07e7ae-1bb7-4831-adb9-a5e71b7d79e3"
CONCOCT_TEMPLATE_ID = "p2-b2-32-concoct-resolve-v1"
CONCOCT_CAPABILITY = "spell.concoct_surveil_3_and_reanimate_creature"
CONCOCT_REANIMATE_OP = "p2_b2_32_concoct_reanimate"
CONCOCT_REANIMATE_HANDLER_ID = "choice.p2_b2_32.concoct-reanimate.v1"
CONCOCT_RUNTIME_DEPS: tuple[str, ...] = (
    "library.surveil.fixed_controller",
    "zone.change.destination_replacement",
)

P2_B2_32_CAPABILITIES: tuple[str, ...] = (
    VAULT_87_CH2_CAPABILITY,
    CONCOCT_CAPABILITY,
)

P2_B2_32_ORACLE_IDS: dict[str, str] = {
    VAULT_87_NAME: VAULT_87_ORACLE_ID,
    CONNIVE_CONCOCT_NAME: CONNIVE_CONCOCT_ORACLE_ID,
}

P2_B2_32_OPS: frozenset[str] = frozenset({
    VAULT_87_CH2_OP,
    CONCOCT_REANIMATE_OP,
})


# ---------------------------------------------------------------------------
# Shared helpers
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




def _is_targetable_by_host(host: Any, card: Any, actor: str) -> bool:
    keywords = {str(k).casefold() for k in host._combat_keywords(card)}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and card.controller != actor:
        return False
    return True


# ---------------------------------------------------------------------------
# Stack-resolution binder (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------


def bind_p2_b2_32_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B2_32_OPS:
        return None
    if op == VAULT_87_CH2_OP:
        if item.kind not in {"triggered_ability", "triggered_ability_copy"}:
            raise ValueError("Vault 87 chapter II requires a triggered ability on the stack")
        src_oid, src_lid = _source_ids_from_item(host, item)
        bound = dict(raw_effect)
        bound["player"] = item.controller
        bound["_source_object_id"] = src_oid
        bound["_source_logical_object_id"] = src_lid
        return bound
    if op == CONCOCT_REANIMATE_OP:
        if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
            raise ValueError("Concoct reanimate requires a resolving spell or spell copy")
        bound = dict(raw_effect)
        bound["player"] = item.controller
        return bound
    return None


# ---------------------------------------------------------------------------
# 1. Vault 87: Forced Evolution — Chapter II intent & executor
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Vault87Ch2Intent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    source_object_id: str
    source_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.target_ref,
                self.expected_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("Vault 87 chapter II intent requires nonempty identities")


def execute_vault_87_ch2_intent(sink: Any, intent: Vault87Ch2Intent) -> str | None:
    """Put a +1/+1 counter on target creature you control; add subtype Mutant (ZONE_OBJECT)."""
    from ..continuous_effect_state import ResolutionEffectSource
    from ..counter_placement import (
        CounterPlacementRequest,
        commit_prepared_counter_placements,
        prepare_counter_placements,
    )
    from ..zone_object_subtype_grants import commit_zone_object_subtype_addition

    item = _require_resolving_item(sink, intent.stack_ref, intent.actor, VAULT_87_NAME)
    card = next((c for c in sink.state.cards.values() if c.ref == intent.target_ref), None)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.controller != intent.actor
        or card.logical_object_id != intent.expected_logical_object_id
    ):
        return None
    types, _, _ = sink._effective_type_parts(card)
    if "creature" not in types or not _is_targetable_by_host(sink, card, intent.actor):
        return None

    source_ref = intent.stack_ref
    if intent.source_object_id:
        src_card = sink.state.cards.get(intent.source_object_id)
        if src_card is not None and src_card.ref:
            source_ref = src_card.ref

    request = CounterPlacementRequest(
        subject_kind="permanent",
        subject_id=card.object_id,
        counter_name="+1/+1",
        amount=1,
        placing_player=intent.actor,
        source_ref=source_ref,
    )
    prepared = prepare_counter_placements(
        sink,
        (request,),
        event_ids=(f"counter.place:{intent.stack_ref}:{card.ref}:vault_87_ch2",),
    )
    commit_prepared_counter_placements(sink, prepared, reason=intent.reason)

    # Re-verify object stayed on battlefield as same incarnation before applying Layer 4 subtype.
    if (
        card.zone == "battlefield"
        and not card.phased_out
        and card.logical_object_id == intent.expected_logical_object_id
    ):
        source = ResolutionEffectSource(
            stack_ref=item.ref,
            object_id=intent.source_object_id or None,
            logical_object_id=intent.source_logical_object_id or None,
        )
        commit_zone_object_subtype_addition(
            sink,
            card=card,
            source=source,
            subtype="mutant",
        )
        sink._log(
            intent.actor,
            "effect.vault_87_ch2",
            f"Put a +1/+1 counter on {card.printed_name}; it became a Mutant in addition to its other types.",
            {"object": card.ref, "subtype": "Mutant", "counter": "+1/+1", "reason": intent.reason},
            importance=2,
            changed_objects=[card.object_id],
        )
    return card.ref


# ---------------------------------------------------------------------------
# 2. Connive // Concoct — Concoct reanimate intent & executor
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConcoctReanimateIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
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
            raise SemanticNodeError("Concoct reanimate intent requires nonempty identities")


def execute_concoct_reanimate_intent(sink: Any, intent: ConcoctReanimateIntent) -> str | None:
    """Return the chosen creature card from your graveyard to the battlefield."""
    from .intents import ZoneMoveIntent

    _require_resolving_item(sink, intent.stack_ref, intent.actor, CONCOCT_FACE_NAME)
    card = next((c for c in sink.state.cards.values() if c.ref == intent.card_ref), None)
    if (
        card is None
        or card.zone != "graveyard"
        or card.owner != intent.actor
        or card.logical_object_id != intent.expected_logical_object_id
    ):
        return None
    types, _, _ = sink._effective_type_parts(card)
    if "creature" not in types:
        return None
    zone_intent = ZoneMoveIntent(
        actor=intent.actor,
        object_ref=intent.card_ref,
        expected_zones=("graveyard",),
        destination="battlefield",
        reason=intent.reason,
        new_controller=intent.actor,
        tapped_policy="untapped",
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
    )
    sink.move_object_intent(zone_intent)
    return intent.card_ref


# ---------------------------------------------------------------------------
# Intent dispatcher (called from creation_execution.py)
# ---------------------------------------------------------------------------

P2_B2_32_INTENT_TYPES: tuple[type, ...] = (
    Vault87Ch2Intent,
    ConcoctReanimateIntent,
)


def execute_p2_b2_32_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, Vault87Ch2Intent):
        return intent.actor, execute_vault_87_ch2_intent(sink, intent)
    if isinstance(intent, ConcoctReanimateIntent):
        return intent.actor, execute_concoct_reanimate_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b2_32 intent {type(intent).__name__}")


__all__ = [
    "BLINK_ANGEL_EFFECT_PREFIX",
    "BLINK_ANGEL_TOKEN_TEXT",
    "BLINK_ANGEL_TRIGGER_ABILITY_ID",
    "BLINK_ANGEL_TRIGGER_HANDLER_ID",
    "BLINK_ANGEL_TRIGGER_OP",
    "BLINK_ANGEL_TRIGGER_RUNTIME_DEPS",
    "BLINK_ANGEL_TRIGGER_SEMANTIC_KEY",
    "BLINK_ANGEL_TRIGGER_TEXT",
    "BLINK_CH13_CAPABILITY",
    "BLINK_CH13_HANDLER_ID",
    "BLINK_CH13_OP",
    "BLINK_CH13_RUNTIME_DEPS",
    "BLINK_CH1_TEMPLATE_ID",
    "BLINK_CH24_CAPABILITY",
    "BLINK_CH24_HANDLER_ID",
    "BLINK_CH24_OP",
    "BLINK_CH24_RUNTIME_DEPS",
    "BLINK_CH2_TEMPLATE_ID",
    "BLINK_CH3_SEMANTIC_KEY",
    "BLINK_CH4_SEMANTIC_KEY",
    "BLINK_NAME",
    "BLINK_ORACLE_ID",
    "BlinkAlienAngelTokenHandler",
    "BlinkAlienAngelTokenIntent",
    "BlinkAngelLoseCreatureHandler",
    "BlinkAngelLoseCreatureIntent",
    "BlinkShuffleInvestigateIntent",
    "CRISIS_CAPABILITY",
    "CRISIS_MODES",
    "CRISIS_MODE_HANDLER_ID",
    "CRISIS_MODE_NONLAND_NONTOKEN",
    "CRISIS_MODE_OP",
    "CRISIS_MODE_TOKENS",
    "CRISIS_NAME",
    "CRISIS_ORACLE_ID",
    "CRISIS_RUNTIME_DEPS",
    "CRISIS_SEMANTIC_KEY",
    "CRISIS_TEMPLATE_ID",
    "CrisisOfConscienceDestroyIntent",
    "P2_B2_10_CAPABILITIES",
    "P2_B2_10_HANDLERS",
    "P2_B2_10_INTENT_TYPES",
    "P2_B2_10_OPS",
    "P2_B2_10_ORACLE_IDS",
    "XOLATOYAC_FLOOD_CAPABILITY",
    "XOLATOYAC_FLOOD_EFFECT_PREFIX",
    "XOLATOYAC_FLOOD_HANDLER_ID",
    "XOLATOYAC_FLOOD_OP",
    "XOLATOYAC_FLOOD_RUNTIME_DEPS",
    "XOLATOYAC_FLOOD_TEMPLATE_ID",
    "XOLATOYAC_NAME",
    "XOLATOYAC_ORACLE_ID",
    "XOLATOYAC_UNTAP_CAPABILITY",
    "XOLATOYAC_UNTAP_HANDLER_ID",
    "XOLATOYAC_UNTAP_OP",
    "XOLATOYAC_UNTAP_RUNTIME_DEPS",
    "XOLATOYAC_UNTAP_TEMPLATE_ID",
    "XolatoyacEndStepUntapHandler",
    "XolatoyacEndStepUntapIntent",
    "XolatoyacFloodLandIntent",
    "bind_p2_b2_10_effect",
    "ensure_blink_programs",
    "ensure_crisis_program",
    "execute_blink_alien_angel_token_intent",
    "execute_blink_angel_lose_creature_intent",
    "execute_blink_shuffle_investigate_intent",
    "execute_crisis_of_conscience_destroy_intent",
    "execute_p2_b2_10_intent",
    "execute_xolatoyac_end_step_untap_intent",
    "execute_xolatoyac_flood_land_intent",
    "CONCOCT_CAPABILITY",
    "CONCOCT_FACE_NAME",
    "CONCOCT_REANIMATE_HANDLER_ID",
    "CONCOCT_REANIMATE_OP",
    "CONCOCT_RUNTIME_DEPS",
    "CONCOCT_TEMPLATE_ID",
    "CONNIVE_CONCOCT_NAME",
    "CONNIVE_CONCOCT_ORACLE_ID",
    "CONNIVE_FACE_NAME",
    "ConcoctReanimateIntent",
    "P2_B2_32_CAPABILITIES",
    "P2_B2_32_INTENT_TYPES",
    "P2_B2_32_OPS",
    "P2_B2_32_ORACLE_IDS",
    "VAULT_87_CH2_CAPABILITY",
    "VAULT_87_CH2_HANDLER_ID",
    "VAULT_87_CH2_OP",
    "VAULT_87_CH2_RUNTIME_DEPS",
    "VAULT_87_CH2_TEMPLATE_ID",
    "VAULT_87_NAME",
    "VAULT_87_ORACLE_ID",
    "Vault87Ch2Intent",
    "bind_p2_b2_32_effect",
    "execute_concoct_reanimate_intent",
    "execute_p2_b2_32_intent",
    "execute_vault_87_ch2_intent",
]
