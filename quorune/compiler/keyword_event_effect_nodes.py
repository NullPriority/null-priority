from __future__ import annotations

"""Closed keyword triggers over normalized public event owners."""

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping, Sequence

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.capabilities import CapabilityRegistry
from ..rules.graveyard_card_targets import OwnGraveyardCardTargetSpec
from ..rules.counter_scaled_annihilator import (
    COUNTER_SCALED_ANNIHILATOR_MECHANIC, annihilator_sacrifice_effect,
    counter_scaled_annihilator_dependencies, counter_scaled_annihilator_effect,
)
from ..rules.source_references import SourceReferenceSpec, matches_source_power_reference
from ..rules.source_power_firebending import (
    DEPENDENCIES as POWER_FIREBENDING_DEPENDENCIES, MECHANIC as POWER_FIREBENDING_MECHANIC,
    source_power_firebending_effect, EXPERIENCE_FIREBENDING_MECHANIC,
    EXPERIENCE_FIREBENDING_DEPENDENCIES, experience_firebending_effect,
)
from .dependency_gate import explicit_capability_gate,explicit_capabilities_gate
from .ir_model import OracleNode, OracleResidual, SourceSpan, append_residual


FIXED_KEYWORD_EVENT_EFFECT_MECHANIC = "fixed-keyword-event-effect"
_KEYWORDS = {
    "frenzy",
    "poisonous",
    "afflict",
    "annihilator",
    "firebending",
    "ingest",
    "mobilize",
    "soulshift",
    "exploit",
    "provoke",
}
_PARAMETERIZED = re.compile(
    r"^(?P<keyword>Frenzy|Poisonous|Afflict|Annihilator|Firebending|Mobilize|Soulshift) "
    r"(?P<amount>[1-9]\d*)\.?$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class _CompletionListener:
    event: str
    event_condition: Mapping[str, Any] | None
    template_id: str


def _self_incarnation_condition() -> dict[str, Any]:
    return {
        "all": [
            {"field": "card", "op": "eq", "value": "$source.ref"},
            {
                "field": "card_object_identity",
                "op": "eq",
                "value": "$source.logical_object_id",
            },
        ]
    }


def _completion_listener(text: str) -> _CompletionListener | None:
    # Discovery and lowering must agree even without printed keyword metadata.
    clause = " ".join(text.strip().split()).casefold()
    if clause == "whenever a creature mentors another creature, draw a card.":
        from ..mentor import MENTOR_RESOLVED_EVENT
        return _CompletionListener(
            event=MENTOR_RESOLVED_EVENT,
            event_condition=None,
            template_id=f"{MENTOR_RESOLVED_EVENT}-draw-v1",
        )
    if clause in {
        "when this creature mentors, draw a card.",
        "whenever this creature mentors, draw a card.",
        "when this creature mentors a creature, draw a card.",
        "whenever this creature mentors a creature, draw a card.",
        "when this creature mentors another creature, draw a card.",
        "whenever this creature mentors another creature, draw a card.",
    }:
        from ..mentor import MENTOR_RESOLVED_EVENT
        return _CompletionListener(
            event=MENTOR_RESOLVED_EVENT,
            event_condition=_self_incarnation_condition(),
            template_id=f"{MENTOR_RESOLVED_EVENT}-self-draw-v1",
        )
    if clause == "whenever a creature trains, draw a card.":
        from ..attack_counter_triggers import TRAINING_RESOLVED_EVENT
        return _CompletionListener(
            event=TRAINING_RESOLVED_EVENT,
            event_condition=None,
            template_id=f"{TRAINING_RESOLVED_EVENT}-draw-v1",
        )
    if clause in {
        "when this creature trains, draw a card.",
        "whenever this creature trains, draw a card.",
    }:
        from ..attack_counter_triggers import (
            TRAINING_RESOLVED_EVENT,
            training_self_listener_condition,
        )
        return _CompletionListener(
            event=TRAINING_RESOLVED_EVENT,
            event_condition=training_self_listener_condition(),
            template_id=f"{TRAINING_RESOLVED_EVENT}-self-draw-v1",
        )
    if clause == "whenever you firebend, draw a card.":
        from ..stack_resolution import FIREBENDING_RESOLVED_EVENT
        return _CompletionListener(
            event=FIREBENDING_RESOLVED_EVENT,
            event_condition={"field": "player", "op": "eq", "value": "$controller"},
            template_id=f"{FIREBENDING_RESOLVED_EVENT}-draw-v1",
        )
    return None


def _completion_event(text: str) -> str | None:
    listener = _completion_listener(text)
    return listener.event if listener is not None else None


def fixed_keyword_event_effect_mechanics(
    material_line: str,
    keywords: Sequence[str],
) -> tuple[str, ...] | None:
    """Recover closed keyword mechanics before generic fallback lowering."""

    if re.match(
        r"^Cycling(?:\s+\{|[\-\u2013\u2014])",
        material_line,
        re.IGNORECASE,
    ):
        return ("cycling",)
    if event := _completion_event(material_line):
        return ("trigger.event." + event,)
    keyword_values = {str(keyword).casefold() for keyword in keywords}
    from .repeated_keyword_event_nodes import mixed_numeric_keyword_mechanics, numeric_keyword_clause_parts
    repeated = numeric_keyword_clause_parts(material_line)
    if repeated is not None and all(spec.keyword in keyword_values for _, _, _, spec in repeated):
        return tuple(spec.keyword for _, _, _, spec in repeated)
    mixed = mixed_numeric_keyword_mechanics(material_line, keywords)
    if mixed is not None:
        return mixed
    event_effect = fixed_keyword_event_effect_spec(material_line)
    if event_effect is not None and event_effect.keyword in keyword_values:
        return (event_effect.keyword,)
    for mechanic in ("cascade", "storm"):
        if mechanic in keyword_values and re.match(
            rf"^{mechanic}\b",
            material_line,
            re.IGNORECASE,
        ):
            return (mechanic,)
    return None


@dataclass(frozen=True, slots=True)
class FixedKeywordEventEffectSpec:
    keyword: str
    amount: int = 1

    def __post_init__(self) -> None:
        if self.keyword not in _KEYWORDS:
            raise ValueError("Keyword event-effect kind is unsupported")
        if type(self.amount) is not int or not 1 <= self.amount <= 20:
            raise ValueError("Keyword event-effect amount is unsupported")
        if self.keyword in {"ingest", "exploit", "provoke"} and self.amount != 1:
            raise ValueError(f"{self.keyword.title()} has no numeric parameter")

    @property
    def capability_id(self) -> str:
        if self.keyword=='exploit':return 'trigger.keyword.exploit.creature_sacrifice'
        return f"trigger.keyword.{self.keyword}.fixed"

    @property
    def event(self) -> str:
        from ..unblocked_attacker_model import UNBLOCKED_ATTACKER_EVENT
        return {
            "frenzy": UNBLOCKED_ATTACKER_EVENT,
            "poisonous": "damage.dealt.self",
            "provoke":"creature.attacks",
            "afflict": "creature.becomes_blocked",
            "annihilator": "creature.attacks",
            "firebending": "creature.attacks",
            "ingest": "damage.dealt.self",
            "mobilize": "creature.attacks",
            "soulshift": "permanent.graveyard.self",
            "exploit": "permanent.enter.self",
        }[self.keyword]

    @property
    def event_condition(self) -> Mapping[str, Any] | None:
        if self.keyword == "frenzy":
            from ..unblocked_attacker_model import intrinsic_unblocked_condition
            return intrinsic_unblocked_condition()
        if self.keyword in {"annihilator", "provoke", "firebending", "mobilize"}:
            from ..rules.counter_scaled_annihilator import ANNIHILATOR_ATTACK_CONDITION
            return dict(ANNIHILATOR_ATTACK_CONDITION)
        if self.keyword in {"ingest", "poisonous"}:
            return {
                "all": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "combat", "op": "truthy", "value": True},
                ]
            }
        if self.keyword == "afflict":
            return {"field": "card", "op": "eq", "value": "$source.ref"}
        return None

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        if self.keyword=='provoke':
            from .optional_effect_templates import OPTIONAL_EFFECT_OPERATION
            return ({'op':OPTIONAL_EFFECT_OPERATION,'player':'$controller','effects':[
                {'op':'require_blocking_this_combat','attacker':'$source.zone_object','blocker':'$target.0','untap_blocker':True}]},)
        if self.keyword=='exploit':return ({'op':'exploit','player':'$controller','source':'$source'},)
        if self.keyword == "frenzy":
            return ({"op": "modify_stats_until_end_of_turn", "card": "$source.zone_object",
                     "power": self.amount, "toughness": 0},)
        if self.keyword == "poisonous":
            return ({"op": "place_player_counters", "subjects": "target", "counter": "poison",
                     "amount": self.amount, "source": "$source", "target": "$context.target"},)
        if self.keyword == "afflict":
            return (
                {
                    "op": "lose_life",
                    "player": "$context.defending_player",
                    "amount": self.amount,
                },
            )
        if self.keyword == "annihilator":
            return (annihilator_sacrifice_effect(self.amount),)
        if self.keyword == "firebending":
            return (
                {
                    "op": "mana",
                    "player": "$controller",
                    "color": "R",
                    "amount": self.amount,
                    "retain_until": "end_of_combat",
                    "source": "$source",
                },
            )
        if self.keyword == "ingest":
            return (
                {
                    "op": "exile_top_library_card",
                    "player": "$context.target",
                },
            )
        if self.keyword == "mobilize":
            return (
                {
                    "op": "choose_attacking_token_destinations",
                    "player": "$controller",
                    "quantity": self.amount,
                    "name": "Warrior",
                    "characteristics": {
                        "type_line": "Creature — Warrior",
                        "power": "1",
                        "toughness": "1",
                        "colors": ["R"],
                    },
                },
            )
        return (
            {
                "op": "offer_optional_effect",
                "player": "$controller",
                "effects": [
                    {
                        "op": "return_graveyard_card_to_owner_hand",
                        "card": "$target.0",
                    }
                ],
            },
        )

    @property
    def target_schema(self) -> Mapping[str, Any] | None:
        if self.keyword=='provoke':
            return {'zones':['battlefield'],'categories':['permanent'],'types_any':['creature'],'count':1,
                'controller_seat':'$context.defending_player'}
        if self.keyword != "soulshift":
            return None
        return OwnGraveyardCardTargetSpec(
            None,
            subtypes_any=("spirit",),
            mana_value_max=self.amount,
        ).to_target_schema()


def fixed_keyword_event_effect_spec(
    material_line: str,
) -> FixedKeywordEventEffectSpec | None:
    normalized = " ".join(material_line.strip().split())
    if re.fullmatch(r"(?:Ingest|Exploit|Provoke)\.?", normalized, re.IGNORECASE):
        return FixedKeywordEventEffectSpec(normalized.rstrip('.').casefold())
    match = _PARAMETERIZED.fullmatch(normalized)
    if match is None:
        return None
    try:
        return FixedKeywordEventEffectSpec(
            match.group("keyword").casefold(),
            int(match.group("amount")),
        )
    except ValueError:
        return None


def source_scaled_keyword_event_mechanics(material_line: str, source_name: str) -> tuple[str, ...] | None:
    from ..rules.graveyard_mobilize import MECHANIC as GRAVEYARD_MOBILIZE_MECHANIC

    from _quorune_rules_native import native_graveyard_scaled_mobilize_text

    if native_graveyard_scaled_mobilize_text(material_line):
        return (GRAVEYARD_MOBILIZE_MECHANIC,)
    if re.fullmatch(r"Firebending X, where X is the number of experience counters you have[.]?",
                    " ".join(material_line.split()), re.IGNORECASE):
        return (EXPERIENCE_FIREBENDING_MECHANIC,)
    firebending = re.fullmatch(r"Firebending X, where X is (?P<source>.+?)['’]s power\.?$",
                              " ".join(material_line.split()), re.IGNORECASE)
    if firebending is not None and matches_source_power_reference(firebending["source"], source_name):
        return (POWER_FIREBENDING_MECHANIC,)
    match = re.fullmatch(
        r"(?P<source>.+?) has annihilator X, where X is the number of \+1/\+1 counters on it\.",
        " ".join(material_line.split()), re.IGNORECASE,
    )
    if match is None:
        return None
    if match["source"].casefold() == "this creature" or SourceReferenceSpec(source_name).matches(match["source"]):
        return (COUNTER_SCALED_ANNIHILATOR_MECHANIC,)
    return None


def fixed_keyword_event_effect_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    mechanics: tuple[str, ...],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
) -> OracleNode | None:
    """Lower one exact public keyword trigger through existing event owners."""

    from ..rules import graveyard_mobilize

    if listener := _completion_listener(material_line):
        capability = "trigger.event." + listener.event
        gate = explicit_capabilities_gate(
            (capability, "trigger.placement.apnap", "zone.draw.library_to_hand"),
            capability_registry=capability_registry, capability_profile=capability_profile,
        )
        closure = gate.closure
        residual_ids = (append_residual(
            residuals, kind="dependency_contract", text=line, span=span,
            reason="Keyword completion observer requires reviewed event ownership",
            blockers=gate.blockers,
        ),) if gate.blockers else ()
        return OracleNode(
            node_id=node_id, kind="triggered_ability", text=line, span=span,
            active_zone="battlefield", event=listener.event,
            event_condition=listener.event_condition,
            lowerable=True, exact=not residual_ids, template_id=listener.template_id,
            effects=({"op": "draw", "player": "$controller", "count": 1, "private": True},),
            target_schema=None, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            mechanics=(capability, "cr-603-handling-triggered-abilities"),
            residual_ids=residual_ids, capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

    mobilize_scaled = mechanics == (graveyard_mobilize.MECHANIC,)
    counter_scaled = mechanics == (COUNTER_SCALED_ANNIHILATOR_MECHANIC,)
    power_scaled = mechanics == (POWER_FIREBENDING_MECHANIC,)
    experience_scaled = mechanics == (EXPERIENCE_FIREBENDING_MECHANIC,)
    firebending_scaled = power_scaled or experience_scaled
    spec = (FixedKeywordEventEffectSpec("mobilize") if mobilize_scaled
            else FixedKeywordEventEffectSpec("annihilator") if counter_scaled
            else FixedKeywordEventEffectSpec("firebending") if firebending_scaled
            else fixed_keyword_event_effect_spec(material_line))
    if spec is None or not (mobilize_scaled or counter_scaled or firebending_scaled) and mechanics != (spec.keyword,):
        return None
    if mobilize_scaled:
        gate = explicit_capabilities_gate(graveyard_mobilize.closure(graveyard_mobilize.effect())[0],
            capability_registry=capability_registry, capability_profile=capability_profile)
    elif power_scaled:
        gate = explicit_capabilities_gate(
            POWER_FIREBENDING_DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
        )
    elif experience_scaled:
        gate = explicit_capabilities_gate(
            EXPERIENCE_FIREBENDING_DEPENDENCIES, capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
    elif counter_scaled:
        gate = explicit_capabilities_gate(counter_scaled_annihilator_dependencies(),
            capability_registry=capability_registry, capability_profile=capability_profile)
    elif spec.keyword in {"poisonous", "frenzy"}:
        required = ("trigger.event.unblocked_attacker",) if spec.keyword == "frenzy" else (
            "trigger.event.normalized_damage", "damage.amount.positive",
            "counter.producer.fixed_player_effect", "counter.producer.fixed_event_trigger",
        )
        gate = explicit_capabilities_gate(
            (spec.capability_id, "trigger.placement.apnap", *required),
            capability_registry=capability_registry, capability_profile=capability_profile,
        )
    elif spec.keyword == "provoke":
        gate=explicit_capabilities_gate((spec.capability_id,'combat.block.requirement_this_combat','effect.choice.optional_fixed',
            'permanent.untap.effect','target.revalidate_resolution'),capability_registry=capability_registry,capability_profile=capability_profile)
    else:
        gate = explicit_capability_gate(spec.capability_id,
            capability_registry=capability_registry, capability_profile=capability_profile)
    residual_ids = (
        (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=line,
                span=span,
                reason=(
                    f"{spec.keyword.title()} depends on its typed public "
                    "event-effect owner"
                ),
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )
    closure = gate.closure
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event=spec.event,
        event_condition=spec.event_condition,
        lowerable=True,
        exact=not residual_ids,
        template_id=(graveyard_mobilize.TEMPLATE if mobilize_scaled
                     else "counter-scaled-annihilator-v1" if counter_scaled else "source-power-firebending-v1" if power_scaled
                     else "controller-experience-firebending-v1" if experience_scaled
                     else f"fixed-keyword-{spec.keyword}-event-effect-v1"),
        effects=((graveyard_mobilize.effect(),) if mobilize_scaled
                 else (counter_scaled_annihilator_effect(),) if counter_scaled
                 else (source_power_firebending_effect(),) if power_scaled
                 else (experience_firebending_effect(),) if experience_scaled else spec.effects),
        target_schema=spec.target_schema,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=(
            spec.keyword,
            mechanics[0] if mobilize_scaled or counter_scaled or firebending_scaled else FIXED_KEYWORD_EVENT_EFFECT_MECHANIC,
            "cr-603-handling-triggered-abilities",
        ),
        residual_ids=residual_ids,
        capability_dependencies=gate.capabilities,
        capability_closure=(closure.reachable if closure is not None else ()),
        capability_profile=(closure.profile if closure is not None else None),
        capability_fingerprint=(
            closure.fingerprint if closure is not None else None
        ),
    )


__all__ = [
    "FIXED_KEYWORD_EVENT_EFFECT_MECHANIC",
    "FixedKeywordEventEffectSpec",
    "fixed_keyword_event_effect_mechanics",
    "fixed_keyword_event_effect_node",
    "fixed_keyword_event_effect_spec",
]
