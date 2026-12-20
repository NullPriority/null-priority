"""Stage B real runtime handlers, bindings, and intents for P2 Batch 2 ``p2-sb-26`` (``p2-b2-11``).

Cards covered:
1. Cult of Skaro (``1cf40a30-5b42-4dce-ae4f-699bc879e180``, WHO)
   - Whenever Cult of Skaro attacks, choose one at random —
     * Thay — Put a +1/+1 counter on each artifact creature you control.
     * Caan — Draw two cards.
     * Sec — Create a 3/3 black Dalek artifact creature token with menace.
     * Jast — Each opponent loses 4 life.
2. Cyber Conversion (``33761c1a-9848-45bf-b934-123cebab566b``, WHO)
   - Turn target creature face down. It's a 2/2 Cyberman artifact creature.
3. Day of the Moon (``7ec3aaa4-8b6a-4046-b599-654f9844ca6c``, WHO)
   - I, II, III — Choose a creature card name, then goad all creatures with a name
     chosen for this enchantment.
"""

from __future__ import annotations

from dataclasses import dataclass
from random import Random
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..util import normalize_card_name
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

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
    from .p2_b1_14_runtime import CYBERSHIP_EFFECT_PREFIX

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
