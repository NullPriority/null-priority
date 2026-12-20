"""Consolidated P2 Stage B runtime module: modal_spells_01_runtime.

Bundles: p2_b2_11_runtime, p2_b3_49_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from random import Random
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..util import normalize_card_name
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from ..entity_models import StackItem
from .context import SemanticNodeError


# === p2_b2_11_runtime ===
# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

CULT_OF_SKARO_NAME = "Cult of Skaro"
CULT_OF_SKARO_ORACLE_ID = "1cf40a30-5b42-4dce-ae4f-699bc879e180"
CULT_OF_SKARO_TEMPLATE_ID = "p2-b2-11-cult-of-skaro-attack-v1"
CULT_OF_SKARO_CAPABILITY = "trigger.attack.choose_one_at_random_dalek_modes"
CULT_OF_SKARO_OP = "p2_b2_11_cult_of_skaro_attack"
CULT_OF_SKARO_HANDLER_ID = "p2.b2_11.cult-of-skaro-attack.v1"
CULT_OF_SKARO_MODES: tuple[str, ...] = ("Thay", "Caan", "Sec", "Jast")
CULT_OF_SKARO_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "zone.draw.library_to_hand",
    "token.creation.fixed_definition",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)

CYBER_CONVERSION_NAME = "Cyber Conversion"
CYBER_CONVERSION_ORACLE_ID = "33761c1a-9848-45bf-b934-123cebab566b"
CYBER_CONVERSION_TEMPLATE_ID = "p2-b2-11-cyber-conversion-v1"
CYBER_CONVERSION_CAPABILITY = "spell.target_creature.turn_face_down_cyberman"
CYBER_CONVERSION_OP = "p2_b2_11_cyber_conversion"
CYBER_CONVERSION_HANDLER_ID = "p2.b2_11.cyber-conversion.v1"
CYBER_CONVERSION_RUNTIME_DEPS: tuple[str, ...] = (
    "target.revalidate_resolution",
)

DAY_OF_THE_MOON_NAME = "Day of the Moon"
DAY_OF_THE_MOON_ORACLE_ID = "7ec3aaa4-8b6a-4046-b599-654f9844ca6c"
DAY_OF_THE_MOON_TEMPLATE_ID = "p2-b2-11-day-of-the-moon-chapter-v1"
DAY_OF_THE_MOON_CAPABILITY = "saga.chapter.choose_creature_name_goad_matching"
DAY_OF_THE_MOON_MECHANIC = "p2-b2-11-day-of-the-moon"
DAY_OF_THE_MOON_OP = "p2_b2_11_day_of_the_moon_chapter"
DAY_OF_THE_MOON_HANDLER_ID = "choice.p2_b2_11.day-of-the-moon-chapter.v1"
DAY_OF_THE_MOON_NAMES_ANNOTATION = "p2_b2_11_day_of_the_moon_chosen_names"
DAY_OF_THE_MOON_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "combat.goad.fixed_instruction",
    "trigger.placement.apnap",
)
DAY_OF_THE_MOON_CHAPTER_BODY = (
    "choose a creature card name, then goad all creatures with a name chosen for this enchantment."
)

P2_B2_11_CAPABILITIES: tuple[str, ...] = (
    CULT_OF_SKARO_CAPABILITY,
    CYBER_CONVERSION_CAPABILITY,
    DAY_OF_THE_MOON_CAPABILITY,
)

P2_B2_11_ORACLE_IDS: dict[str, str] = {
    CULT_OF_SKARO_NAME: CULT_OF_SKARO_ORACLE_ID,
    CYBER_CONVERSION_NAME: CYBER_CONVERSION_ORACLE_ID,
    DAY_OF_THE_MOON_NAME: DAY_OF_THE_MOON_ORACLE_ID,
}

_DALEK_TOKEN_CHARACTERISTICS = FrozenMap({
    "type_line": "Token Artifact Creature — Dalek",
    "colors": ("B",),
    "power": "3",
    "toughness": "3",
    "keywords": ("Menace",),
})


# ---------------------------------------------------------------------------
# Saga chapter template hook (called from quorune/compiler/saga_chapter_nodes.py)
# ---------------------------------------------------------------------------

def day_of_the_moon_chapter_template(body: str):
    """Recognize Day of the Moon's shared I, II, III chapter body."""
    normalized = " ".join(body.strip().casefold().replace("’", "'").split())
    if normalized == DAY_OF_THE_MOON_CHAPTER_BODY:
        return (
            DAY_OF_THE_MOON_TEMPLATE_ID,
            (
                {
                    "op": DAY_OF_THE_MOON_OP,
                    "p2_b2_11_version": 1,
                },
            ),
            None,
            (
                "p2-b2-11",
                DAY_OF_THE_MOON_MECHANIC,
                "cr-714-sagas",
                "cr-701-38-goad",
                "cr-201-3-card-name",
            ),
        )
    return None


# ---------------------------------------------------------------------------
# Stack-effect binding helpers (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def _source_identity_for_item(host: Any, item: Any) -> tuple[str | None, str | None]:
    source_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None)
    if type(source_oid) is not str or not source_oid:
        source_ref = item.context.get("source") if isinstance(item.context, Mapping) else None
        if isinstance(source_ref, str) and source_ref:
            found = next((c for c in host.state.cards.values() if c.ref == source_ref), None)
            if found is not None:
                source_oid = found.object_id
    card = host.state.cards.get(source_oid) if isinstance(source_oid, str) and source_oid else None
    logical = (
        getattr(item, "source_logical_object_id", None)
        or (item.context.get("source_logical_object_id") if isinstance(item.context, Mapping) else None)
        or (card.logical_object_id if card is not None else None)
    )
    return (
        source_oid if isinstance(source_oid, str) and source_oid else None,
        logical if isinstance(logical, str) and logical else None,
    )


def bind_cult_of_skaro_attack(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    if raw_effect.get("p2_b2_11_version") != 1:
        raise ValueError("Cult of Skaro attack effect requires p2_b2_11_version == 1")
    if item.kind != "triggered_ability":
        raise ValueError("Cult of Skaro attack effect requires a resolving triggered ability")
    source_oid, source_logical = _source_identity_for_item(host, item)
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    if source_oid is not None:
        bound["_source_object_id"] = source_oid
    if source_logical is not None:
        bound["_source_logical_object_id"] = source_logical
    return bound


def bind_cyber_conversion(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    if raw_effect.get("p2_b2_11_version") != 1:
        raise ValueError("Cyber Conversion effect requires p2_b2_11_version == 1")
    if item.kind != "spell":
        raise ValueError("Cyber Conversion effect requires a resolving spell")
    target_ref = item.targets[0] if len(item.targets) == 1 and isinstance(item.targets[0], str) else None
    if not target_ref:
        raise ValueError("Cyber Conversion requires exactly one creature target")
    bound = dict(raw_effect)
    bound["_target_ref"] = target_ref
    bound["_controller"] = item.controller
    return bound


def bind_day_of_the_moon_chapter(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    if raw_effect.get("p2_b2_11_version") != 1:
        raise ValueError("Day of the Moon chapter effect requires p2_b2_11_version == 1")
    if item.kind != "triggered_ability":
        raise ValueError("Day of the Moon chapter effect requires a resolving triggered ability")
    source_oid, source_logical = _source_identity_for_item(host, item)
    if not source_oid or not source_logical:
        raise ValueError("Day of the Moon chapter trigger requires source object identity")
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound["_source_object_id"] = source_oid
    bound["_source_logical_object_id"] = source_logical
    return bound


# ---------------------------------------------------------------------------
# 1. Cult of Skaro — Choose one at random on attack
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CultOfSkaroAttackIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Cult of Skaro attack intent requires nonempty identities")
        if self.source_object_id is not None and (
            type(self.source_object_id) is not str or not self.source_object_id
        ):
            raise SemanticNodeError("Cult of Skaro source_object_id must be nonempty string or None")


@dataclass(frozen=True, slots=True)
class CultOfSkaroAttackHandler:
    operation: str = CULT_OF_SKARO_OP
    handler_id: str = CULT_OF_SKARO_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack_modal_random"
    rule_references: tuple[str, ...] = ("111.1", "119.3", "121.1", "122.1a", "508.1", "603.2", "700.2")
    capability_dependencies: tuple[str, ...] = CULT_OF_SKARO_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Cult of Skaro attack trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        source_oid = effect.get("_source_object_id")
        intent = CultOfSkaroAttackIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=source_oid if isinstance(source_oid, str) and source_oid else None,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_cult_of_skaro_attack_intent(sink: Any, intent: CultOfSkaroAttackIntent) -> str:
    """Choose one of Thay/Caan/Sec/Jast uniformly at random (seeded deterministically) and resolve it."""
    from ..counter_placement import place_counters_on_refs
    from ..effect_runtime.life_effects import _apply_lose_life_each_opponent
    from ..token_creation import create_tokens

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Cult of Skaro attack trigger requires its current resolving stack item")

    rng = Random(
        f"{sink.state.config.seed}|p2_b2_11:cult_of_skaro:v1|"
        f"{sink.state.revision}|{sink.state.event_sequence}|{intent.actor}|{intent.stack_ref}"
    )
    mode = rng.choice(CULT_OF_SKARO_MODES)

    sink._log(
        intent.actor,
        "cult_of_skaro.mode_chosen",
        f"Cult of Skaro chose {mode} at random.",
        {
            "mode": mode,
            "source": intent.source_object_id,
            "actor": intent.actor,
            "stack_ref": intent.stack_ref,
            "reason": intent.reason,
        },
        importance=1,
    )

    if mode == "Thay":
        artifact_creature_refs: list[str] = []
        for card in sink.state.cards.values():
            if card.zone != "battlefield" or card.phased_out or card.controller != intent.actor:
                continue
            types, _, _ = sink._type_parts(str(sink._effective_card_data(card).get("type_line") or ""))
            if "artifact" in types and "creature" in types:
                artifact_creature_refs.append(card.ref)
        if artifact_creature_refs:
            place_counters_on_refs(
                sink,
                actor=intent.actor,
                object_refs=sorted(artifact_creature_refs),
                counter_name="+1/+1",
                amount=1,
                reason=intent.reason,
                source_ref=intent.stack_ref,
            )
    elif mode == "Caan":
        sink.draw(intent.actor, 2, reason=intent.reason, private=True)
    elif mode == "Sec":
        create_tokens(
            sink,
            intent.actor,
            name="Dalek",
            quantity=1,
            tapped=False,
            characteristics={
                "type_line": _DALEK_TOKEN_CHARACTERISTICS["type_line"],
                "colors": list(_DALEK_TOKEN_CHARACTERISTICS["colors"]),
                "power": _DALEK_TOKEN_CHARACTERISTICS["power"],
                "toughness": _DALEK_TOKEN_CHARACTERISTICS["toughness"],
                "keywords": list(_DALEK_TOKEN_CHARACTERISTICS["keywords"]),
            },
            reason=intent.reason,
        )
    elif mode == "Jast":
        _apply_lose_life_each_opponent(
            sink,
            {"op": "lose_life_each_opponent", "amount": 4},
            actor=intent.actor,
            operation="lose_life_each_opponent",
            reason=intent.reason,
        )
    return mode


# ---------------------------------------------------------------------------
# 2. Cyber Conversion — Turn target creature face down as 2/2 Cyberman artifact
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CyberConversionIntent:
    actor: str
    stack_ref: str
    target_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.target_ref, self.reason)
        ):
            raise SemanticNodeError("Cyber Conversion intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class CyberConversionHandler:
    operation: str = CYBER_CONVERSION_OP
    handler_id: str = CYBER_CONVERSION_HANDLER_ID
    schema_version: int = 1
    family: str = "permanent.turn_face_down"
    rule_references: tuple[str, ...] = ("708.2a", "708.9", "712.16", "713.7")
    capability_dependencies: tuple[str, ...] = CYBER_CONVERSION_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Cyber Conversion requires a resolving spell on the stack")
        actor = context.query.require_active_seat(context.actor)
        target_ref = effect.get("_target_ref")
        if type(target_ref) is not str or not target_ref:
            raise SemanticNodeError("Cyber Conversion requires a target creature reference")
        intent = CyberConversionIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            target_ref=target_ref,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_cyber_conversion_intent(sink: Any, intent: CyberConversionIntent) -> str | None:
    """Turn target creature face down and grant Layer 4 Artifact + Cyberman until turned face up.

    Double-faced and meld permanents cannot be turned face down (Scryfall 2023-10-13; CR 712.16 / 713.7)
    and do not receive the Cyberman effect. Already face-down creatures are unaffected.
    Reuses ``CYBERSHIP_EFFECT_PREFIX`` so ``commit_face_up_status`` automatically expires the
    Cyberman type-changing effect when the permanent is turned face up.
    """
    from ..composition_face_changes import commit_face_down_status
    from ..continuous_effect_model import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import commit_continuous_effect
    from ..errors import GameRuleError
    from ..manifest import MANIFEST_MARKER
    from ..object_predicate import ObjectQuerySpec
    from ..zone_transitions import ZoneTransitionOwner
    from .bounce_exile_03_runtime import CYBERSHIP_EFFECT_PREFIX

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Cyber Conversion requires its current resolving stack spell")

    try:
        card = sink._resolve_object(intent.actor, intent.target_ref, zones={"battlefield"})
    except GameRuleError:
        return None
    if card is None or card.zone != "battlefield" or card.phased_out:
        return None

    types, _, _ = sink._type_parts(str(sink._effective_card_data(card).get("type_line") or ""))
    if "creature" not in types:
        return None

    owner = ZoneTransitionOwner(sink)
    turned = commit_face_down_status(owner, card)
    if not turned:
        sink._log(
            intent.actor,
            "cyber_conversion.no_effect",
            f"{card.ref} could not be turned face down.",
            {
                "object": card.ref,
                "actor": intent.actor,
                "reason": intent.reason,
            },
            importance=1,
            changed_objects=[card.object_id],
        )
        return None

    # Ensure non-morph cards cannot be turned face up via manifest rules.
    card.annotations.pop(MANIFEST_MARKER, None)
    effect = ContinuousEffect(
        effect_id=f"{CYBERSHIP_EFFECT_PREFIX}{card.logical_object_id}",
        source_id=item.source_object_id or intent.stack_ref,
        layer=Layer.TYPE,
        sublayer="4",
        timestamp=sink._next_zone_timestamp(),
        operations=(
            ContinuousOperation("add_types", ("Artifact",), field="card_types"),
            ContinuousOperation("add_types", ("Cyberman",), field="subtypes"),
        ),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        applies=ObjectQuerySpec(zones=("battlefield",)),
        locked_objects=(ContinuousObjectIdentity(card.object_id, card.logical_object_id),),
    )
    commit_continuous_effect(sink.state, effect)
    sink._log(
        intent.actor,
        "cyber_conversion.converted",
        f"{card.ref} was turned face down as a 2/2 Cyberman artifact creature.",
        {
            "object": card.ref,
            "actor": intent.actor,
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=[card.object_id],
    )
    return card.ref


# ---------------------------------------------------------------------------
# 3. Day of the Moon — Choose creature card name, goad all matching creatures
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DayOfTheMoonChapterIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    chosen_name: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.source_object_id,
                self.source_logical_object_id,
                self.chosen_name,
                self.reason,
            )
        ):
            raise SemanticNodeError("Day of the Moon intent requires nonempty identities")


def day_of_the_moon_chosen_names(card: Any) -> tuple[str, ...]:
    """Return canonical creature card names chosen for this exact Day of the Moon incarnation."""
    raw = card.annotations.get(DAY_OF_THE_MOON_NAMES_ANNOTATION)
    if not isinstance(raw, (list, tuple)):
        return ()
    return tuple(str(name) for name in raw if type(name) is str and name.strip())


def execute_day_of_the_moon_intent(sink: Any, intent: DayOfTheMoonChapterIntent) -> tuple[str, ...]:
    """Validate creature card name, record it on this Saga incarnation, and goad all matching creatures."""
    from ..effect_runtime.state_and_permissions import _apply_goad
    from ..entry_designations import OracleNameChoice
    from ..errors import GameRuleError

    try:
        choice = OracleNameChoice.lookup(sink.card_db, intent.chosen_name)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if "creature" not in choice.type_words:
        raise GameRuleError(f"{choice.name!r} is not a creature card name")
    canonical_name = choice.name

    source_card = sink.state.cards.get(intent.source_object_id)
    same_incarnation = (
        source_card is not None
        and source_card.zone == "battlefield"
        and source_card.logical_object_id == intent.source_logical_object_id
    )

    chosen_names: list[str] = []
    if same_incarnation:
        existing = source_card.annotations.get(DAY_OF_THE_MOON_NAMES_ANNOTATION)
        if isinstance(existing, list):
            chosen_names.extend(str(n) for n in existing if type(n) is str and n.strip())
        elif isinstance(existing, tuple):
            chosen_names.extend(str(n) for n in existing if type(n) is str and n.strip())
        if canonical_name not in chosen_names:
            chosen_names.append(canonical_name)
        source_card.annotations[DAY_OF_THE_MOON_NAMES_ANNOTATION] = list(chosen_names)
    else:
        chosen_names.append(canonical_name)

    normalized_chosen = {normalize_card_name(name) for name in chosen_names}
    goaded_refs: list[str] = []
    for card in sorted(sink.state.cards.values(), key=lambda c: c.ref):
        if card.zone != "battlefield" or card.phased_out or card.face_down:
            continue
        effective = sink._effective_card_data(card)
        types, _, _ = sink._type_parts(str(effective.get("type_line") or ""))
        if "creature" not in types:
            continue
        effective_name = str(effective.get("name") or "").strip()
        if not effective_name:
            continue
        candidate_names = {normalize_card_name(effective_name)}
        if "//" in effective_name:
            for part in effective_name.split("//"):
                part_clean = part.strip()
                if part_clean:
                    candidate_names.add(normalize_card_name(part_clean))
        if candidate_names & normalized_chosen:
            _apply_goad(
                sink,
                {"op": "goad", "card": card.ref},
                actor=intent.actor,
                operation="goad",
                reason=intent.reason,
            )
            goaded_refs.append(card.ref)

    sink._log(
        intent.actor,
        "day_of_the_moon.chapter_resolved",
        f"{intent.actor} chose {canonical_name} and goaded {len(goaded_refs)} matching creature(s).",
        {
            "chosen_name": canonical_name,
            "all_chosen_names": list(chosen_names),
            "goaded": list(goaded_refs),
            "source": intent.source_object_id,
            "actor": intent.actor,
            "reason": intent.reason,
        },
        importance=1,
    )
    return tuple(goaded_refs)


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

P2_B2_11_INTENT_TYPES = (
    CultOfSkaroAttackIntent,
    CyberConversionIntent,
    DayOfTheMoonChapterIntent,
)


def execute_p2_b2_11_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, CultOfSkaroAttackIntent):
        return intent.actor, execute_cult_of_skaro_attack_intent(sink, intent)
    if isinstance(intent, CyberConversionIntent):
        return intent.actor, execute_cyber_conversion_intent(sink, intent)
    if isinstance(intent, DayOfTheMoonChapterIntent):
        return intent.actor, execute_day_of_the_moon_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_11 intent {type(intent).__name__}")


# === p2_b3_49_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

OBSCURA_CHARM_ORACLE_ID = "884eaa3f-b6af-4f0e-b0e7-cd40666986ce"
OBSCURA_CHARM_NAME = "Obscura Charm"
OBSCURA_CHARM_CAPABILITY = "spell.obscura_charm.modal"
OBSCURA_CHARM_TEMPLATE_ID = "p2-b3-49-obscura-charm-v1"
OBSCURA_CHARM_OP = "p2_b3_49_obscura_charm"
OBSCURA_CHARM_HANDLER_ID = "choice.p2_b3_49.obscura_charm.v1"
OBSCURA_CHARM_EVENT = "p2.b3_49.obscura_charm.resolved"

OBSCURA_MODE_RETURN = "return_multicolored_permanent"
OBSCURA_MODE_COUNTER = "counter_instant_or_sorcery"
OBSCURA_MODE_DESTROY = "destroy_creature_or_planeswalker"
OBSCURA_CHARM_MODES: tuple[str, ...] = (
    OBSCURA_MODE_RETURN,
    OBSCURA_MODE_COUNTER,
    OBSCURA_MODE_DESTROY,
)
OBSCURA_CHARM_MAX_MV = 3

PARNESSE_ORACLE_ID = "c6040e8d-dac3-4bed-8d1d-d7d44aa10c86"
PARNESSE_NAME = "Parnesse, the Subtle Brush"
PARNESSE_TAX_CAPABILITY = "trigger.parnesse.target_tax_counter_unless_pay_4_life"
PARNESSE_COPY_CAPABILITY = "trigger.parnesse.copy_spell_share_with_opponent"
PARNESSE_TAX_TEMPLATE_ID = "p2-b3-49-parnesse-tax-trigger-v1"
PARNESSE_COPY_TEMPLATE_ID = "p2-b3-49-parnesse-copy-trigger-v1"
PARNESSE_TAX_OP = "p2_b3_49_parnesse_tax_trigger"
PARNESSE_COPY_OP = "p2_b3_49_parnesse_copy_trigger"
PARNESSE_TAX_HANDLER_ID = "choice.p2_b3_49.parnesse_tax_trigger.v1"
PARNESSE_COPY_HANDLER_ID = "choice.p2_b3_49.parnesse_copy_trigger.v1"
PARNESSE_TAX_EVENT = "p2.b3_49.parnesse.tax_resolved"
PARNESSE_COPY_EVENT = "p2.b3_49.parnesse.copy_shared"
PARNESSE_LIFE_TAX = 4

P2_B3_49_ORACLE_IDS: dict[str, str] = {
    OBSCURA_CHARM_NAME: OBSCURA_CHARM_ORACLE_ID,
    PARNESSE_NAME: PARNESSE_ORACLE_ID,
}

P2_B3_49_OPS: frozenset[str] = frozenset(
    {
        OBSCURA_CHARM_OP,
        PARNESSE_TAX_OP,
        PARNESSE_COPY_OP,
    }
)

P2_B3_49_CAPABILITIES: frozenset[str] = frozenset(
    {
        OBSCURA_CHARM_CAPABILITY,
        PARNESSE_TAX_CAPABILITY,
        PARNESSE_COPY_CAPABILITY,
    }
)

PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)
COLORS_FIVE: frozenset[str] = frozenset({"W", "U", "B", "R", "G"})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _state(obj: Any) -> Any:
    return getattr(obj, "state", obj)


def _player(obj: Any, player_id: str) -> Any | None:
    st = _state(obj)
    players = getattr(st, "players", None)
    if isinstance(players, Mapping):
        return players.get(player_id)
    return None


def _all_player_ids(obj: Any) -> list[str]:
    st = _state(obj)
    players = getattr(st, "players", None)
    if isinstance(players, Mapping):
        return list(players.keys())
    return []


def _card_by_ref(obj: Any, ref: str) -> Any | None:
    st = _state(obj)
    cards = getattr(st, "cards", None)
    if not isinstance(cards, Mapping):
        return None
    for card in cards.values():
        if str(getattr(card, "ref", "")) == str(ref):
            return card
        if str(getattr(card, "object_id", "")) == str(ref):
            return card
    return None


def _card_type_line(card: Any, db: Any | None = None) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        atl = ann.get("type_line")
        if isinstance(atl, str) and atl:
            return atl
    if db is not None:
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name:
            rec = db.lookup(name)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
    return ""


def _card_mana_value(card: Any, db: Any | None = None) -> float:
    for attr in ("mana_value", "cmc"):
        val = getattr(card, attr, None)
        if val is not None:
            try:
                return float(val)
            except (TypeError, ValueError):
                pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("mana_value", "cmc"):
            val = ann.get(key)
            if val is not None:
                try:
                    return float(val)
                except (TypeError, ValueError):
                    pass
    if db is not None:
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name:
            rec = db.lookup(name)
            if rec is not None and getattr(rec, "mana_value", None) is not None:
                return float(rec.mana_value)
    return 0.0


def _card_colors(card: Any, db: Any | None = None) -> set[str]:
    for attr in ("colors",):
        raw = getattr(card, attr, None)
        if raw is not None and len(raw) > 0:
            return {str(c).upper() for c in raw if str(c).upper() in COLORS_FIVE}
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        raw = ann.get("colors")
        if raw is not None:
            return {str(c).upper() for c in raw if str(c).upper() in COLORS_FIVE}
    if db is not None:
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name:
            rec = db.lookup(name)
            if rec is not None and getattr(rec, "colors", None) is not None:
                return {str(c).upper() for c in rec.colors if str(c).upper() in COLORS_FIVE}
    return set()


def _card_has_indestructible(card: Any, db: Any | None = None) -> bool:
    kws = getattr(card, "keywords", None) or ()
    if any(str(k).lower() == "indestructible" for k in kws):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("indestructible"):
            return True
        akws = ann.get("keywords") or ()
        if any(str(k).lower() == "indestructible" for k in akws):
            return True
    if db is not None:
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name:
            rec = db.lookup(name)
            if rec is not None:
                rkws = getattr(rec, "keywords", None) or ()
                if any(str(k).lower() == "indestructible" for k in rkws):
                    return True
    return False


def _is_permanent_card(card: Any, db: Any | None = None) -> bool:
    tl = _card_type_line(card, db)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return bool({str(t).lower() for t in types} & PERMANENT_TYPES)


def _is_multicolored(card: Any, db: Any | None = None) -> bool:
    return len(_card_colors(card, db)) >= 2


def _is_creature_or_planeswalker(card: Any, db: Any | None = None) -> bool:
    tl = _card_type_line(card, db)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    lower_types = {str(t).lower() for t in types}
    return "creature" in lower_types or "planeswalker" in lower_types


def _stack_items(obj: Any) -> list[Any]:
    st = _state(obj)
    stack = getattr(st, "stack", None)
    if isinstance(stack, list):
        return stack
    if isinstance(stack, tuple):
        return list(stack)
    return []


def _stack_item_by_ref(obj: Any, ref: str) -> Any | None:
    for item in _stack_items(obj):
        if str(getattr(item, "ref", "")) == str(ref):
            return item
        if str(getattr(item, "stack_id", "")) == str(ref):
            return item
    return None


def _is_instant_or_sorcery_spell(item: Any, obj: Any) -> bool:
    kind = str(getattr(item, "kind", "")).lower()
    if "ability" in kind:
        return False
    db = getattr(obj, "db", None)
    # Check backing card ref if present
    card_ref = getattr(item, "card_ref", None) or getattr(item, "ref", None)
    card = _card_by_ref(obj, str(card_ref)) if card_ref else None
    if card is not None:
        tl = _card_type_line(card, db)
        if tl:
            types, _, _ = type_parts(tl)
            lower_types = {str(t).lower() for t in types}
            return "instant" in lower_types or "sorcery" in lower_types
    # Fallback to label / annotations / db lookup
    ann = getattr(item, "annotations", None)
    if isinstance(ann, Mapping):
        atl = ann.get("type_line")
        if isinstance(atl, str) and atl:
            types, _, _ = type_parts(atl)
            lower_types = {str(t).lower() for t in types}
            return "instant" in lower_types or "sorcery" in lower_types
    label = getattr(item, "label", None)
    if db is not None and isinstance(label, str) and label:
        rec = db.lookup(label)
        if rec is not None and getattr(rec, "type_line", None):
            types, _, _ = type_parts(str(rec.type_line))
            lower_types = {str(t).lower() for t in types}
            return "instant" in lower_types or "sorcery" in lower_types
    return False


def _remove_card_from_all_zones(obj: Any, card: Any) -> str | None:
    st = _state(obj)
    oid = getattr(card, "object_id", None)
    ref = getattr(card, "ref", None)
    for pid, player in getattr(st, "players", {}).items():
        zones = getattr(player, "zones", None)
        if not isinstance(zones, Mapping):
            continue
        for zname, zlist in zones.items():
            if not isinstance(zlist, list):
                continue
            for idx in range(len(zlist) - 1, -1, -1):
                entry = zlist[idx]
                if entry == oid or entry == ref:
                    zlist.pop(idx)
                    return f"{pid}:{zname}"
    return None


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    changed_players: list[str] | None = None,
    actor: str = "",
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    st = _state(sink)
    annotations = getattr(st, "annotations", None)
    if isinstance(annotations, list):
        annotations.append(
            {
                "code": code,
                "actor": actor,
                "summary": summary,
                "details": dict(details),
            }
        )


def _counter_stack_item(sink: Any, stack_item: Any) -> bool:
    st = _state(sink)
    stack = getattr(st, "stack", None)
    if not isinstance(stack, list):
        return False
    target_id = getattr(stack_item, "stack_id", None)
    target_ref = getattr(stack_item, "ref", None)
    removed_idx: int | None = None
    for idx, entry in enumerate(stack):
        if entry is stack_item:
            removed_idx = idx
            break
        if target_id and getattr(entry, "stack_id", None) == target_id:
            removed_idx = idx
            break
        if target_ref and getattr(entry, "ref", None) == target_ref:
            removed_idx = idx
            break
    if removed_idx is None:
        return False
    removed = stack.pop(removed_idx)

    kind = str(getattr(removed, "kind", "")).lower()
    if "copy" in kind or "ability" in kind:
        return True

    # Move backing card to owner's graveyard if it exists in state.cards
    card_ref = getattr(removed, "card_ref", None) or getattr(removed, "ref", None)
    card = _card_by_ref(sink, str(card_ref)) if card_ref else None
    if card is not None:
        owner = getattr(card, "owner", None) or getattr(removed, "controller", None)
        _remove_card_from_all_zones(sink, card)
        owner_player = _player(sink, str(owner)) if owner else None
        if owner_player is not None:
            gy = owner_player.zones.setdefault("graveyard", [])
            oid = getattr(card, "object_id", None)
            if oid is not None and oid not in gy:
                gy.append(oid)
            setattr(card, "zone", "graveyard")
    return True


def _destroy_permanent(sink: Any, card: Any) -> tuple[bool, str]:
    db = getattr(sink, "db", None)
    if _card_has_indestructible(card, db):
        return False, "indestructible"
    owner = getattr(card, "owner", None) or getattr(card, "controller", None)
    is_token = bool(getattr(card, "is_token", False))
    _remove_card_from_all_zones(sink, card)
    if is_token:
        return True, "token_destroyed"
    owner_player = _player(sink, str(owner)) if owner else None
    if owner_player is not None:
        gy = owner_player.zones.setdefault("graveyard", [])
        oid = getattr(card, "object_id", None)
        if oid is not None and oid not in gy:
            gy.append(oid)
        setattr(card, "zone", "graveyard")
    return True, "destroyed"


# ---------------------------------------------------------------------------
# Legal target collectors (used by choice handlers & tests)
# ---------------------------------------------------------------------------

def collect_obscura_return_targets(obj: Any, actor: str) -> tuple[str, ...]:
    player = _player(obj, actor)
    if player is None:
        return ()
    db = getattr(obj, "db", None)
    gy = player.zones.get("graveyard", [])
    refs: list[str] = []
    for oid in gy:
        card = _card_by_ref(obj, str(oid))
        if card is None:
            continue
        if not _is_permanent_card(card, db):
            continue
        if not _is_multicolored(card, db):
            continue
        if _card_mana_value(card, db) > OBSCURA_CHARM_MAX_MV:
            continue
        refs.append(str(getattr(card, "ref", oid)))
    return tuple(refs)


def collect_obscura_counter_targets(
    obj: Any, *, exclude_ref: str | None = None
) -> tuple[str, ...]:
    refs: list[str] = []
    for item in _stack_items(obj):
        iref = str(getattr(item, "ref", "") or getattr(item, "stack_id", ""))
        if not iref:
            continue
        if exclude_ref and (
            iref == str(exclude_ref)
            or str(getattr(item, "stack_id", "")) == str(exclude_ref)
        ):
            continue
        if _is_instant_or_sorcery_spell(item, obj):
            refs.append(iref)
    return tuple(refs)


def collect_obscura_destroy_targets(obj: Any) -> tuple[str, ...]:
    st = _state(obj)
    db = getattr(obj, "db", None)
    refs: list[str] = []
    for player in getattr(st, "players", {}).values():
        bf = player.zones.get("battlefield", [])
        for oid in bf:
            card = _card_by_ref(obj, str(oid))
            if card is None:
                continue
            if not _is_creature_or_planeswalker(card, db):
                continue
            if _card_mana_value(card, db) > OBSCURA_CHARM_MAX_MV:
                continue
            refs.append(str(getattr(card, "ref", oid)))
    return tuple(refs)


def collect_obscura_legal_modes(
    obj: Any, actor: str, *, exclude_ref: str | None = None
) -> tuple[str, ...]:
    modes: list[str] = []
    if collect_obscura_return_targets(obj, actor):
        modes.append(OBSCURA_MODE_RETURN)
    if collect_obscura_counter_targets(obj, exclude_ref=exclude_ref):
        modes.append(OBSCURA_MODE_COUNTER)
    if collect_obscura_destroy_targets(obj):
        modes.append(OBSCURA_MODE_DESTROY)
    return tuple(modes)


def collect_parnesse_opponents(obj: Any, controller: str) -> tuple[str, ...]:
    return tuple(pid for pid in _all_player_ids(obj) if pid != controller)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ObscuraCharmIntent:
    actor: str
    controller: str
    mode: str
    target_ref: str | None = None
    source_ref: str | None = None
    reason: str = "obscura_charm"


@dataclass(frozen=True, slots=True)
class ParnesseTaxIntent:
    actor: str
    controller: str
    opponent_id: str
    spell_or_ability_ref: str
    paid: bool
    source_ref: str | None = None
    reason: str = "parnesse_tax_trigger"


@dataclass(frozen=True, slots=True)
class ParnesseCopyIntent:
    actor: str
    controller: str
    opponent_id: str | None
    copied_spell_ref: str
    accepted: bool
    new_targets: tuple[str, ...] = ()
    source_ref: str | None = None
    reason: str = "parnesse_copy_trigger"


P2_B3_49_INTENT_TYPES = (
    ObscuraCharmIntent,
    ParnesseTaxIntent,
    ParnesseCopyIntent,
)


# ---------------------------------------------------------------------------
# Execution dispatch
# ---------------------------------------------------------------------------

def execute_p2_b3_49_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, ObscuraCharmIntent):
        return _execute_obscura_charm(sink, intent)
    if isinstance(intent, ParnesseTaxIntent):
        return _execute_parnesse_tax(sink, intent)
    if isinstance(intent, ParnesseCopyIntent):
        return _execute_parnesse_copy(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_49 intent: {type(intent).__name__}")


def _execute_obscura_charm(sink: Any, intent: ObscuraCharmIntent) -> dict[str, Any]:
    db = getattr(sink, "db", None)
    outcome = "fizzled"
    detail: dict[str, Any] = {
        "controller": intent.controller,
        "mode": intent.mode,
        "target_ref": intent.target_ref,
    }

    if intent.mode == OBSCURA_MODE_RETURN and intent.target_ref:
        card = _card_by_ref(sink, intent.target_ref)
        player = _player(sink, intent.controller)
        if (
            card is not None
            and player is not None
            and getattr(card, "object_id", None) in player.zones.get("graveyard", [])
            and _is_permanent_card(card, db)
            and _is_multicolored(card, db)
            and _card_mana_value(card, db) <= OBSCURA_CHARM_MAX_MV
        ):
            _remove_card_from_all_zones(sink, card)
            bf = player.zones.setdefault("battlefield", [])
            oid = getattr(card, "object_id", None)
            if oid is not None and oid not in bf:
                bf.append(oid)
            setattr(card, "zone", "battlefield")
            setattr(card, "controller", intent.controller)
            setattr(card, "tapped", True)
            outcome = "returned_tapped"
            detail["card_name"] = getattr(card, "printed_name", None) or getattr(card, "name", None)

    elif intent.mode == OBSCURA_MODE_COUNTER and intent.target_ref:
        item = _stack_item_by_ref(sink, intent.target_ref)
        if item is not None and _is_instant_or_sorcery_spell(item, sink):
            if _counter_stack_item(sink, item):
                outcome = "countered"
                detail["countered_label"] = getattr(item, "label", None)

    elif intent.mode == OBSCURA_MODE_DESTROY and intent.target_ref:
        card = _card_by_ref(sink, intent.target_ref)
        if (
            card is not None
            and _is_creature_or_planeswalker(card, db)
            and _card_mana_value(card, db) <= OBSCURA_CHARM_MAX_MV
        ):
            destroyed, destroy_reason = _destroy_permanent(sink, card)
            outcome = destroy_reason if destroyed else "protected_indestructible"
            detail["card_name"] = getattr(card, "printed_name", None) or getattr(card, "name", None)

    detail["outcome"] = outcome
    _emit_event(
        sink,
        OBSCURA_CHARM_EVENT,
        f"{OBSCURA_CHARM_NAME} ({intent.mode}) -> {outcome}.",
        detail,
        changed_players=[intent.controller],
        actor=intent.actor,
    )
    return detail


def _execute_parnesse_tax(sink: Any, intent: ParnesseTaxIntent) -> dict[str, Any]:
    opponent = _player(sink, intent.opponent_id)
    item = _stack_item_by_ref(sink, intent.spell_or_ability_ref)
    current_life = int(getattr(opponent, "life", 0)) if opponent is not None else 0

    paid = False
    countered = False
    if intent.paid and opponent is not None and current_life >= PARNESSE_LIFE_TAX:
        opponent.life = current_life - PARNESSE_LIFE_TAX
        paid = True
    elif item is not None:
        countered = _counter_stack_item(sink, item)

    detail = {
        "controller": intent.controller,
        "opponent_id": intent.opponent_id,
        "spell_or_ability_ref": intent.spell_or_ability_ref,
        "paid": paid,
        "countered": countered,
        "life_paid": PARNESSE_LIFE_TAX if paid else 0,
    }
    summary = (
        f"{intent.opponent_id} paid {PARNESSE_LIFE_TAX} life for {PARNESSE_NAME}."
        if paid
        else f"{PARNESSE_NAME} countered {intent.spell_or_ability_ref}."
    )
    _emit_event(
        sink,
        PARNESSE_TAX_EVENT,
        summary,
        detail,
        changed_players=[intent.opponent_id, intent.controller],
        actor=intent.actor,
    )
    return detail


def _execute_parnesse_copy(sink: Any, intent: ParnesseCopyIntent) -> dict[str, Any]:
    st = _state(sink)
    copied = False
    copy_ref: str | None = None

    if intent.opponent_id and intent.accepted and intent.opponent_id != intent.controller:
        orig_item = _stack_item_by_ref(sink, intent.copied_spell_ref)
        stack = getattr(st, "stack", None)
        if isinstance(stack, list) and orig_item is not None:
            seq = len(stack) + 1
            copy_ref = f"copy:{intent.copied_spell_ref}:{intent.opponent_id}:{seq}"
            orig_label = str(getattr(orig_item, "label", "Spell"))
            new_item = StackItem(
                ref=copy_ref,
                stack_id=copy_ref,
                label=f"{orig_label} (Copy)",
                kind="spell_copy",
                controller=intent.opponent_id,
            )
            stack.append(new_item)
            copied = True

    detail = {
        "controller": intent.controller,
        "opponent_id": intent.opponent_id,
        "copied_spell_ref": intent.copied_spell_ref,
        "accepted": bool(intent.accepted),
        "copied": copied,
        "copy_ref": copy_ref,
        "new_targets": tuple(intent.new_targets),
    }
    summary = (
        f"{intent.opponent_id} copied {intent.copied_spell_ref} via {PARNESSE_NAME}."
        if copied
        else f"{PARNESSE_NAME} copy offer declined or skipped."
    )
    _emit_event(
        sink,
        PARNESSE_COPY_EVENT,
        summary,
        detail,
        changed_players=[p for p in (intent.controller, intent.opponent_id) if p],
        actor=intent.actor,
    )
    return detail


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_49_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_49_OPS:
        return None
    if raw_effect.get("p2_b3_49_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_49_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    details = getattr(item, "event_details", None) or getattr(item, "details", None)
    if isinstance(details, Mapping):
        if op == PARNESSE_TAX_OP:
            opp = details.get("opponent_id") or details.get("controller") or details.get("caster")
            if isinstance(opp, str) and opp and not bound.get("_opponent_id"):
                bound["_opponent_id"] = opp
            spell_ref = details.get("spell_or_ability_ref") or details.get("stack_ref") or details.get("source_ref")
            if isinstance(spell_ref, str) and spell_ref and not bound.get("_spell_or_ability_ref"):
                bound["_spell_or_ability_ref"] = spell_ref
        elif op == PARNESSE_COPY_OP:
            copied_ref = details.get("copied_spell_ref") or details.get("spell_ref") or details.get("stack_ref")
            if isinstance(copied_ref, str) and copied_ref and not bound.get("_copied_spell_ref"):
                bound["_copied_spell_ref"] = copied_ref

    return bound


__all__ = [
    "CULT_OF_SKARO_CAPABILITY",
    "CULT_OF_SKARO_HANDLER_ID",
    "CULT_OF_SKARO_MODES",
    "CULT_OF_SKARO_NAME",
    "CULT_OF_SKARO_OP",
    "CULT_OF_SKARO_ORACLE_ID",
    "CULT_OF_SKARO_RUNTIME_DEPS",
    "CULT_OF_SKARO_TEMPLATE_ID",
    "CYBER_CONVERSION_CAPABILITY",
    "CYBER_CONVERSION_HANDLER_ID",
    "CYBER_CONVERSION_NAME",
    "CYBER_CONVERSION_OP",
    "CYBER_CONVERSION_ORACLE_ID",
    "CYBER_CONVERSION_RUNTIME_DEPS",
    "CYBER_CONVERSION_TEMPLATE_ID",
    "CultOfSkaroAttackHandler",
    "CultOfSkaroAttackIntent",
    "CyberConversionHandler",
    "CyberConversionIntent",
    "DAY_OF_THE_MOON_CAPABILITY",
    "DAY_OF_THE_MOON_CHAPTER_BODY",
    "DAY_OF_THE_MOON_HANDLER_ID",
    "DAY_OF_THE_MOON_MECHANIC",
    "DAY_OF_THE_MOON_NAME",
    "DAY_OF_THE_MOON_NAMES_ANNOTATION",
    "DAY_OF_THE_MOON_OP",
    "DAY_OF_THE_MOON_ORACLE_ID",
    "DAY_OF_THE_MOON_RUNTIME_DEPS",
    "DAY_OF_THE_MOON_TEMPLATE_ID",
    "DayOfTheMoonChapterIntent",
    "P2_B2_11_CAPABILITIES",
    "P2_B2_11_INTENT_TYPES",
    "P2_B2_11_ORACLE_IDS",
    "bind_cult_of_skaro_attack",
    "bind_cyber_conversion",
    "bind_day_of_the_moon_chapter",
    "day_of_the_moon_chapter_template",
    "execute_cult_of_skaro_attack_intent",
    "execute_cyber_conversion_intent",
    "execute_day_of_the_moon_intent",
    "execute_p2_b2_11_intent",
]
