from __future__ import annotations

"""Corpus assurance for the closed fixed-target effect grammars."""

from collections import Counter, defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import inspect
from . import regex_working_set as re
from typing import Any, Iterable, Mapping, Sequence, TYPE_CHECKING

from ..abilities import parse_activated_abilities
from ..carddb import CardRecord
from ..rules.node_capability_shapes import (
    fixed_target_characteristics_node_capabilities,
    fixed_target_effect_sequence_node_capabilities,
)
from ..util import stable_json
from ..spell_text_variants import SpellTextVariantKind, spell_body_fingerprint
from ..util import mana_cost_to_vector
from ..rules.spell_text_variant_shapes import variant_spec
from .cleave_spell_faces import cleave_bodies
from .attached_granted_ability_nodes import (
    GRANTED_ACTIVATED_ABILITY_KIND,
    GRANTED_TRIGGERED_ABILITY_KIND,
)
from .activated_mana_nodes import _activated_effect_material
from .activation_x_costs import announced_x_activation_cost, announced_x_activation_effect
from ..activation_x import activation_x_capabilities, activation_x_symbols
from ..activation_x_discard import activation_x_discard_count, validate_activation_x_discard
from ..colored_hand_reveal_model import (
    VARIABLE_COLORED_REVEAL_CAPABILITY, VariableColoredRevealPrice, validate_variable_colored_reveal_cost,
)
from .fixed_counter_trigger_nodes import (
    FIXED_COUNTER_EVENT_TRIGGER_TEMPLATE_IDS,
    FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS,
)
from .direct_target import (
    DIRECT_NONCREATURE_SUBTYPES,
    DirectPermanentTargetSpec,
    direct_permanent_target_spec,
    _nontoken_subject_body, _closed_direct_characteristic_fields, _validate_direct_target_flags,
)
from .fixed_target_effect_sequences import (
    FIXED_TARGET_CHARACTERISTIC_KEYWORDS,
    FixedTargetCharacteristicsTemplate,
    FixedTargetEffectSequenceTemplate,
    fixed_target_characteristics_effect_template,
    fixed_target_effect_sequence_template,
)
from .program_composition import DISTINCT_CLAUSE_TARGET_COVERAGE

if TYPE_CHECKING:
    from .ir_model import OracleCardIR, OracleNode
    from ..rules.capabilities import CapabilityRegistry


ASSURANCE_SCHEMA_VERSION = 1
from ..rules.retained_die_roll import CLASS_DICE_TARGET_TEMPLATE


ASSURANCE_ALGORITHM_VERSION = "fixed-target-corpus-assurance-v17"
STANDALONE_TEMPLATE_ID = (
    "fixed-target-characteristics-until-end-of-turn-v1"
)
SEQUENCE_TEMPLATE_ID = (
    "fixed-target-counter-characteristics-sequence-v1"
)
TARGET_TEMPLATE_IDS = frozenset(
    {STANDALONE_TEMPLATE_ID, SEQUENCE_TEMPLATE_ID}
)
TRANSFORM_COMPOSING_TEMPLATE_IDS = frozenset(
    f"fixed-{role}-{form}-trigger-v1"
    for role in ("counter", "typed-effect")
    for form in ("source-transform-pair", "source-transforms-into", "controlled-transforms-into")
)
COMPOSING_TEMPLATE_IDS = frozenset(
    FIXED_COUNTER_EVENT_TRIGGER_TEMPLATE_IDS
    | FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS
    | TRANSFORM_COMPOSING_TEMPLATE_IDS
    | {CLASS_DICE_TARGET_TEMPLATE, "fixed-source-exploit-result-v1", "fixed-expend-trigger-v1", "public-query-characteristic-amount-v1", "linked-attack-exert-result-v1"}
)
SUPPORTED_CONTEXTS = (
    "activated_ability",
    "spell_ability",
    "triggered_ability",
)
REJECTION_CATEGORIES = (
    "compound",
    "modal",
    "multi_target",
    "optional",
    "repeated",
    "variable",
)
_ABILITY_WORD = re.compile(
    r"^(?P<word>[A-Za-z][A-Za-z ']+)\s+[—-]\s+(?P<body>.+)$"
)
class TargetEffectAssuranceError(ValueError):
    """The promoted fixed-target compiler corpus is not closed."""


@dataclass(frozen=True, slots=True)
class AcceptedTargetEffectContract:
    category: str
    body: str
    template_id: str
    controller_relation: str
    target_predicate: str
    source_exclusion: bool
    clause_count: int
    operation_order: str


@dataclass(frozen=True, slots=True)
class RejectedTargetEffectContract:
    category: str
    body: str


@dataclass(frozen=True, slots=True)
class TargetEffectObservation:
    identity: str
    oracle_id: str
    face_id: str
    node_id: str
    template_id: str
    context: str
    clause_count: int
    effect_count: int
    operation_order: tuple[str, ...]
    controller_relation: str
    target_predicate: str
    source_exclusion: bool
    keywords: tuple[str, ...]
    node_exact: bool
    card_exact: bool
    source_sha256: str

    @property
    def shape_payload(self) -> dict[str, Any]:
        return {
            "template_id": self.template_id,
            "context": self.context,
            "clause_count": self.clause_count,
            "effect_count": self.effect_count,
            "operation_order": list(self.operation_order),
            "controller_relation": self.controller_relation,
            "target_predicate": self.target_predicate,
            "source_exclusion": self.source_exclusion,
            "keywords": list(self.keywords),
            "node_exact": self.node_exact,
        }


def _sha256(value: Mapping[str, Any] | Sequence[Any] | str) -> str:
    text = value if isinstance(value, str) else stable_json(value)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical_relation_text(relation: str) -> str:
    return {
        "any": "",
        "you": " you control",
        "opponent": " an opponent controls",
    }[relation]


def accepted_target_effect_contracts() -> tuple[
    AcceptedTargetEffectContract, ...
]:
    """Return algorithmic contracts for every closed grammar dimension."""

    contracts: list[AcceptedTargetEffectContract] = []
    for keyword in sorted(FIXED_TARGET_CHARACTERISTIC_KEYWORDS):
        contracts.append(
            AcceptedTargetEffectContract(
                category=f"keyword:{keyword}",
                body=(
                    f"Target creature gains {keyword} until end of turn."
                ),
                template_id=STANDALONE_TEMPLATE_ID,
                controller_relation="any",
                target_predicate="creature",
                source_exclusion=False,
                clause_count=1,
                operation_order="target_only",
            )
        )
    for relation in ("any", "you", "opponent"):
        relation_text = _canonical_relation_text(relation)
        contracts.append(
            AcceptedTargetEffectContract(
                category=f"standalone_relation:{relation}",
                body=(
                    f"Target creature{relation_text} gets +2/-1 until end "
                    "of turn."
                ),
                template_id=STANDALONE_TEMPLATE_ID,
                controller_relation=relation,
                target_predicate="creature",
                source_exclusion=False,
                clause_count=1,
                operation_order="target_only",
            )
        )
        for clause_count in (2, 3):
            target_first = (
                f"Target creature{relation_text} gets +1/+1 until end of "
                "turn. Put a +1/+1 counter on it."
            )
            counter_first = (
                f"Put a +1/+1 counter on target creature{relation_text}. "
                "It gets +1/+1 until end of turn."
            )
            if clause_count == 3:
                target_first += " It gains flying until end of turn."
                counter_first += " It gains flying until end of turn."
            for order, body in (
                ("target_first", target_first),
                ("counter_first", counter_first),
            ):
                contracts.append(
                    AcceptedTargetEffectContract(
                        category=(
                            f"sequence:{relation}:{clause_count}:{order}"
                        ),
                        body=body,
                        template_id=SEQUENCE_TEMPLATE_ID,
                        controller_relation=relation,
                        target_predicate="creature",
                        source_exclusion=False,
                        clause_count=clause_count,
                        operation_order=order,
                    )
                )
    predicate_contracts = (
        (
            "artifact-or-creature",
            "target artifact or creature",
            "artifact-or-creature",
        ),
        (
            "enchantment-creature",
            "target enchantment creature",
            "creature-enchantment",
        ),
        (
            "creature-with-flying",
            "target creature with flying",
            "creature-with-flying",
        ),
        (
            "creature-subtype-disjunction",
            "target Bird or Cat",
            "bird-or-cat",
        ),
        (
            "source-exclusion",
            "another target creature",
            "creature",
        ),
    )
    for category, subject, target_predicate in predicate_contracts:
        source_exclusion = subject.startswith("another target ")
        contracts.append(
            AcceptedTargetEffectContract(
                category=f"sequence_predicate:{category}",
                body=(
                    f"Put a +1/+1 counter on {subject}. "
                    "It gains trample until end of turn."
                ),
                template_id=SEQUENCE_TEMPLATE_ID,
                controller_relation="any",
                target_predicate=target_predicate,
                source_exclusion=source_exclusion,
                clause_count=2,
                operation_order="counter_first",
            )
        )
    for subtype in sorted(DIRECT_NONCREATURE_SUBTYPES):
        contracts.append(
            AcceptedTargetEffectContract(
                category=(
                    "sequence_predicate:reviewed-noncreature-subtype:"
                    f"{subtype}"
                ),
                body=(
                    f"Put a +1/+1 counter on target {subtype.title()}. "
                    "It gains trample until end of turn."
                ),
                template_id=SEQUENCE_TEMPLATE_ID,
                controller_relation="any",
                target_predicate=DirectPermanentTargetSpec(
                    subtypes_any=(subtype,)
                ).characteristic_slug,
                source_exclusion=False,
                clause_count=2,
                operation_order="counter_first",
            )
        )
    return tuple(contracts)


def rejected_target_effect_contracts() -> tuple[
    RejectedTargetEffectContract, ...
]:
    """Return text-adjacent forms that the closed grammar must reject."""

    return (
        RejectedTargetEffectContract(
            "optional",
            "Up to one target creature gets +1/+1 until end of turn. "
            "Put a +1/+1 counter on it.",
        ),
        RejectedTargetEffectContract(
            "modal",
            "Choose one — Target creature gets +1/+1 until end of turn; "
            "or put a +1/+1 counter on target creature.",
        ),
        RejectedTargetEffectContract(
            "variable",
            "Target creature gets +X/+X until end of turn. "
            "Put a +1/+1 counter on it.",
        ),
        RejectedTargetEffectContract(
            "compound",
            "Target creature gains flying or reach until end of turn. "
            "Put a +1/+1 counter on it.",
        ),
        RejectedTargetEffectContract(
            "repeated",
            "Target creature gains flying and flying until end of turn. "
            "Put a +1/+1 counter on it.",
        ),
        RejectedTargetEffectContract(
            "multi_target",
            "Target creature gets +1/+1 until end of turn. "
            "Another target creature gets -1/-1 until end of turn. "
            "Another target creature gains flying until end of turn.",
        ),
    )


def _contract_record(text: str, context: str) -> CardRecord:
    if context == "spell_ability":
        oracle_text, type_line = text, "Instant"
    elif context == "triggered_ability":
        oracle_text = f"When this creature enters, {text}"
        type_line = "Creature — Fixture"
    elif context == "activated_ability":
        oracle_text = f"{{1}}: {text}"
        type_line = "Creature — Fixture"
    else:
        raise TargetEffectAssuranceError(
            f"unsupported target-effect context: {context}"
        )
    return CardRecord(
        oracle_id=_sha256(f"{context}:{text}"),
        name="Target Effect Contract Fixture",
        mana_cost="{1}",
        mana_value=1.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power="1" if "Creature" in type_line else None,
        toughness="1" if "Creature" in type_line else None,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2000-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def synthetic_target_effect_contract(
    capability_registry: CapabilityRegistry,
    *,
    capability_profile: str,
) -> dict[str, Any]:
    """Compile every grammar dimension without pinning corpus card names."""

    from ..oracle_ir import compile_oracle_card

    accepted = accepted_target_effect_contracts()
    rejected = rejected_target_effect_contracts()
    accepted_context_counts: Counter[str] = Counter()
    template_counts: Counter[str] = Counter()
    for contract in accepted:
        for context in SUPPORTED_CONTEXTS:
            ir = compile_oracle_card(
                _contract_record(contract.body, context),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            nodes = tuple(
                node
                for face in ir.faces
                for node in face.nodes
                if node.template_id in TARGET_TEMPLATE_IDS
            )
            if len(nodes) != 1 or nodes[0].template_id != contract.template_id:
                raise TargetEffectAssuranceError(
                    "accepted target-effect contract did not lower through "
                    f"{context}: {contract.category}"
                )
            if _target_predicate(nodes[0].target_schema) != contract.target_predicate:
                raise TargetEffectAssuranceError(
                    "accepted target-effect contract lowered the wrong target "
                    f"predicate through {context}: {contract.category}"
                )
            if (
                _target_source_exclusion(nodes[0].target_schema)
                is not contract.source_exclusion
            ):
                raise TargetEffectAssuranceError(
                    "accepted target-effect contract lowered the wrong source "
                    f"exclusion through {context}: {contract.category}"
                )
            accepted_context_counts[context] += 1
            template_counts[contract.template_id] += 1
    for contract in rejected:
        for context in SUPPORTED_CONTEXTS:
            ir = compile_oracle_card(
                _contract_record(contract.body, context),
                capability_registry=capability_registry,
                capability_profile=capability_profile,
            )
            if any(
                node.template_id in TARGET_TEMPLATE_IDS
                for face in ir.faces
                for node in face.nodes
            ):
                raise TargetEffectAssuranceError(
                    "adjacent target-effect form was promoted: "
                    f"{contract.category} in {context}"
                )
    payload = {
        "accepted_case_count": len(accepted) * len(SUPPORTED_CONTEXTS),
        "accepted_context_counts": dict(sorted(accepted_context_counts.items())),
        "accepted_template_counts": dict(sorted(template_counts.items())),
        "clause_counts": sorted({value.clause_count for value in accepted}),
        "contexts": list(SUPPORTED_CONTEXTS),
        "controller_relations": sorted(
            {value.controller_relation for value in accepted}
        ),
        "operation_orders": sorted(
            {value.operation_order for value in accepted}
        ),
        "target_predicates": sorted(
            {value.target_predicate for value in accepted}
        ),
        "source_exclusion_values": sorted(
            {value.source_exclusion for value in accepted}
        ),
        "rejected_case_count": len(rejected) * len(SUPPORTED_CONTEXTS),
        "rejection_categories": sorted(
            {value.category for value in rejected}
        ),
        "supported_keywords": sorted(
            FIXED_TARGET_CHARACTERISTIC_KEYWORDS
        ),
        "contract_source_fingerprint": _sha256(
            {
                "accepted": [
                    {
                        "category": value.category,
                        "body_sha256": _sha256(value.body),
                        "template_id": value.template_id,
                        "relation": value.controller_relation,
                        "target_predicate": value.target_predicate,
                        "source_exclusion": value.source_exclusion,
                        "clause_count": value.clause_count,
                        "operation_order": value.operation_order,
                    }
                    for value in accepted
                ],
                "rejected": [
                    {
                        "category": value.category,
                        "body_sha256": _sha256(value.body),
                    }
                    for value in rejected
                ],
            }
        ),
    }
    return {**payload, "fingerprint": _sha256(payload)}


def grammar_source_fingerprint() -> str:
    """Fingerprint the exact parser and capability-shape implementation."""

    from .counter_templates import is_intrinsically_uncounterable_spell
    from .oracle_source_text import source_lines
    from .current_life_effect_amounts import current_life_effect_amount_template
    from ..current_life_effect_amount_model import CurrentLifeEffectAmountSpec
    from ..rules.current_life_effect_amounts import (
        _fixed_life_results, _fixed_result_ownership, current_life_node_capabilities,
        current_life_value_dependencies,
    )
    from .declared_effect_amounts import declared_effect_amount_template
    from .scalar_effect_amounts import scalar_effect_amount_template
    from .public_query_effect_amounts import AMOUNT_MECHANIC_CAPABILITIES
    from .public_query_effect_amounts import public_query_effect_amount_template
    from .independent_target_rows import independent_target_source_rows
    from .oracle_source_text import material_source_lines
    from .exert_nodes import exert_attack_nodes
    from .awaken_spell_faces import awaken_resolution_body,compile_fixed_awaken_face
    from ..awaken_model import FixedManaAwakenSpec
    from ..rules.awaken_shapes import ordinary_awaken_body,awaken_node_capabilities,awaken_result_effects
    from ..resolution_characteristic_model import IndefiniteTargetLandAnimationSpec
    from ..target_clause_binding import scope_clause_target,scope_clause_effect,clause_target_roles_are_exact
    from .mana_value_destruction import mana_value_destruction_template
    from .destruction_templates import _singular_set_subject
    from .declared_effect_amounts import _result_slot
    from ..mana_value_filter import ManaValueFilter
    from .target_set_result_sequences import target_set_result_sequence_template,_characteristic_prefix_sequence
    from ..rules.target_set_result_sequences import target_set_result_sequence_capabilities,_characteristic_tail_capabilities
    from .prevention_templates import _all_combat_damage
    from ..rules.target_controller_prevention import (player_target_schema,targeted_controller_prevention_effect,
        bound_prevention_player,targeted_controller_prevention_dependencies,targeted_controller_prevention_capabilities)
    values: Iterable[Any] = (
        FixedTargetCharacteristicsTemplate.__post_init__,
        FixedTargetCharacteristicsTemplate.compiled,
        FixedTargetEffectSequenceTemplate.compiled,
        DirectPermanentTargetSpec.__post_init__,
        DirectPermanentTargetSpec.from_target_schema,
        DirectPermanentTargetSpec.to_target_schema,
        direct_permanent_target_spec,
        _nontoken_subject_body, _closed_direct_characteristic_fields, _validate_direct_target_flags,
        fixed_target_characteristics_effect_template,
        fixed_target_effect_sequence_template,
        fixed_target_characteristics_node_capabilities,
        fixed_target_effect_sequence_node_capabilities,
        accepted_target_effect_contracts,
        rejected_target_effect_contracts,
        _without_parenthetical_reminder,
        cleave_bodies,
        awaken_resolution_body,compile_fixed_awaken_face,ordinary_awaken_body,awaken_node_capabilities,
        awaken_result_effects,FixedManaAwakenSpec.__post_init__,FixedManaAwakenSpec.from_dict,
        IndefiniteTargetLandAnimationSpec.__post_init__,IndefiniteTargetLandAnimationSpec.from_dict,
        scope_clause_target,scope_clause_effect,clause_target_roles_are_exact,
        mana_value_destruction_template,_singular_set_subject,_result_slot,
        ManaValueFilter.__post_init__,ManaValueFilter.from_dict,ManaValueFilter.matches,
        target_set_result_sequence_template,_characteristic_prefix_sequence,
        target_set_result_sequence_capabilities,_characteristic_tail_capabilities,
        _all_combat_damage,player_target_schema,targeted_controller_prevention_effect,bound_prevention_player,
        targeted_controller_prevention_dependencies,targeted_controller_prevention_capabilities,
        spell_body_fingerprint,
        variant_spec,
        _overload_pair_start, source_lines, is_intrinsically_uncounterable_spell,
        _paired_spell_resolution_body,
        _resolution_body,
        _independent_target_resolution_body,
        _compiled_template,
        _compiled_source_template,
        current_life_effect_amount_template,
        current_life_node_capabilities,
        current_life_value_dependencies,
        CurrentLifeEffectAmountSpec.__post_init__,
        CurrentLifeEffectAmountSpec.from_dict,
        _fixed_life_results,
        _fixed_result_ownership,
        declared_effect_amount_template,
        scalar_effect_amount_template,
        public_query_effect_amount_template,
        independent_target_source_rows,
        material_source_lines,
        announced_x_activation_cost,
        announced_x_activation_effect,
        activation_x_symbols,
        activation_x_capabilities,
        activation_x_discard_count, validate_activation_x_discard,
        VariableColoredRevealPrice.from_dict,
        VariableColoredRevealPrice.matches_mana,
        validate_variable_colored_reveal_cost,
        _required_capabilities,
        _composing_event_capabilities,
        _direct_player_attack_composition_capabilities,
        _transform_composition_capabilities,
        _exert_composition_capabilities,
        exert_attack_nodes,
    )
    payload = {
        "algorithm_version": ASSURANCE_ALGORITHM_VERSION,
        "keywords": sorted(FIXED_TARGET_CHARACTERISTIC_KEYWORDS),
        "amount_mechanic_capabilities": AMOUNT_MECHANIC_CAPABILITIES,
        "distinct_clause_target_coverage": DISTINCT_CLAUSE_TARGET_COVERAGE,
        "composing_templates": sorted(COMPOSING_TEMPLATE_IDS),
        "transform_composing_templates": sorted(TRANSFORM_COMPOSING_TEMPLATE_IDS),
        "sources": [inspect.getsource(value) for value in values],
    }
    return _sha256(payload)


def _face_keywords(record: CardRecord, face_index: int) -> tuple[str, ...]:
    if not record.faces:
        return record.keywords
    raw = record.faces[face_index]
    return tuple(raw.get("keywords") or record.keywords)


def _without_parenthetical_reminder(text: str) -> str:
    result: list[str] = []
    depth = 0
    for character in text:
        if character == "(":
            depth += 1
            continue
        if character == ")" and depth:
            depth -= 1
            continue
        if depth == 0:
            result.append(character)
    return "".join(result).strip()


def _overload_pair_start(text: str, nodes: tuple[OracleNode, ...]) -> int:
    """Only a separately represented intrinsic prohibition may precede the pair."""
    from ..stack_resolution_authority_model import INTRINSIC_COUNTER_PROHIBITION_TEMPLATE
    from .counter_templates import is_intrinsically_uncounterable_spell
    from .oracle_source_text import source_lines

    lines = tuple(source_lines(text))
    if not lines or not is_intrinsically_uncounterable_spell(_without_parenthetical_reminder(lines[0][0])):
        return 0
    if len(lines) != 3 or len(nodes) != 3:
        raise TargetEffectAssuranceError("Missing intrinsic prohibition or Overload pair")
    prefix, normal, paid = nodes
    line, span = lines[0]
    if (span.start != 0 or prefix.text != line or prefix.span != span
            or prefix.kind != "static_ability" or prefix.active_zone != "stack" or prefix.event != "continuous"
            or prefix.template_id != INTRINSIC_COUNTER_PROHIBITION_TEMPLATE or not prefix.exact
            or not prefix.lowerable or "stack.counter.prohibition.intrinsic" not in prefix.capability_dependencies
            or normal.kind != "spell_ability" or paid.kind != "spell_variant"
            or normal.span != paid.span or normal.span.line != lines[1][1].line
            or any(SpellTextVariantKind.OVERLOAD.boundary not in n.runtime_coverage for n in (normal, paid))):
        raise TargetEffectAssuranceError("Unbound intrinsic prohibition before Overload")
    return lines[1][1].start


def _paired_spell_resolution_body(record: CardRecord, node: OracleNode, face_nodes: tuple[OracleNode, ...]) -> str | None:
    """Recover a paid leaf from printed source, validating its role and price."""
    kinds = [kind for kind in SpellTextVariantKind if kind.boundary in node.runtime_coverage
        or isinstance(node.cost, Mapping) and kind.value in node.cost]
    if not kinds and node.kind != 'spell_variant':
        return None
    start = _overload_pair_start(record.oracle_text, face_nodes) if kinds == [SpellTextVariantKind.OVERLOAD] else 0
    if (len(kinds) != 1 or record.layout != 'normal' or record.faces
            or node.text != record.oracle_text or node.span.start != start or node.span.end != len(node.text)):
        raise TargetEffectAssuranceError('Paid spell audit requires one complete printed source')
    kind = kinds[0]
    if kind is SpellTextVariantKind.AWAKEN:
        from .awaken_spell_faces import awaken_resolution_body
        try:return awaken_resolution_body(record,node)
        except (KeyError,TypeError,ValueError) as exc:raise TargetEffectAssuranceError(str(exc)) from exc
    roles = set(node.runtime_coverage).intersection({kind.normal_role, kind.paid_role})
    paid = roles == {kind.paid_role}
    if (kind.boundary not in node.runtime_coverage or roles not in ({kind.normal_role}, {kind.paid_role})
            or node.kind != ('spell_variant' if paid else 'spell_ability')
            or not isinstance(node.cost, Mapping) or set(node.cost) != {kind.value}):
        raise TargetEffectAssuranceError('Paid spell audit has a malformed source role')
    pattern = re.compile(rf'{kind.value} (?P<cost>(?:\{{(?:0|[1-9]\d*|[WUBRGC])\}})+)\.?', re.I)
    rows = [(index, _without_parenthetical_reminder(line).strip()) for index,line in enumerate(node.text.splitlines(),1)]
    rows = [(index,line) for index,line in rows if line]
    if start:
        rows = rows[1:]  # Keep printed line numbers for the price identity.
    costs = [(index,pattern.fullmatch(line)) for index,line in rows if pattern.fullmatch(line)]
    if len(costs) != 1 or len(rows) < 2 or kind is SpellTextVariantKind.OVERLOAD and len(rows) != 2:
        raise TargetEffectAssuranceError('Paid spell audit has no closed printed price')
    try:
        spec = variant_spec(kind, node.cost[kind.value])
        price, symbols = mana_cost_to_vector(costs[0][1]['cost'].upper())
        if (symbols or dict(spec.requirements) != price
                or spec.instance_id != f'front:{kind.value}:line:{costs[0][0]}'):
            raise ValueError('Printed price and paired declaration differ')
    except (KeyError, TypeError, ValueError) as exc:
        raise TargetEffectAssuranceError(str(exc)) from exc
    body = ' '.join(line for index,line in rows if index != costs[0][0])
    if kind is SpellTextVariantKind.CLEAVE:
        bodies = cleave_bodies(body)
        if bodies is None:
            raise TargetEffectAssuranceError('Paid spell audit has malformed brackets')
        body = bodies[int(paid)]
    elif paid:
        body = re.sub(r'\btarget\b', 'each', body, flags=re.I)
    expected = getattr(spec,kind.paid_fingerprint_field) if paid else spec.normal_fingerprint
    if spell_body_fingerprint(node.effects, node.target_schema) != expected:
        raise TargetEffectAssuranceError('Paid spell audit lost its declared body fingerprint')
    return body


def _independent_target_resolution_body(record, node, *, face_index, face_name):
    """Recover a previous-clause reference only from its complete printed owner."""
    from .independent_target_rows import independent_target_source_rows
    from .oracle_source_text import material_source_lines
    from ..characteristic_evaluation import type_parts
    from ..oracle_ir import _reviewed_effect_template
    raw=record.faces[face_index] if record.faces else {}
    oracle_text=raw.get('oracle_text',record.oracle_text)
    type_line=raw.get('type_line',record.type_line)
    kinds=type_parts(type_line)[0]
    if node.kind!='spell_ability' or not {'instant','sorcery'}.intersection(kinds):
        raise TargetEffectAssuranceError('Previous-clause target context requires a printed spell source')
    rows=list(material_source_lines(oracle_text,layout=record.layout,type_line=type_line))
    expanded,distinct=independent_target_source_rows(rows,source_name=face_name or record.name,
        compile_effect=lambda text,card_name:_reviewed_effect_template(text,card_name=card_name,
            source_is_permanent=False,source_card_types=tuple(sorted(kinds)),
            cast_x_available='{X}' in (raw.get('mana_cost',record.mana_cost) or '')))
    key=(node.span.start,node.span.end)
    matches=[material for line,material,span in expanded if (span.start,span.end)==key and line==node.text]
    if key not in distinct or len(matches)!=1:
        raise TargetEffectAssuranceError('Previous-clause target marker does not match its complete printed source')
    return ' '.join(matches[0].split())


def _resolution_body(
    record: CardRecord,
    node: OracleNode,
    *,
    face_index: int,
    face_name: str,
    face_nodes: tuple[OracleNode, ...],
) -> str | None:
    paired_body = _paired_spell_resolution_body(record, node, face_nodes)
    if paired_body is not None:
        return paired_body
    text = " ".join(
        _without_parenthetical_reminder(node.text).strip().split()
    )
    if node.kind == "spell_ability":
        if DISTINCT_CLAUSE_TARGET_COVERAGE in node.runtime_coverage:
            return _independent_target_resolution_body(record,node,face_index=face_index,face_name=face_name)
        ability_word = _ABILITY_WORD.fullmatch(text)
        return ability_word.group("body") if ability_word else text
    if node.kind in {
        "triggered_ability",
        GRANTED_TRIGGERED_ABILITY_KIND,
    }:
        if node.event == "unresolved" or ", " not in text:
            return None
        if node.event == "saga.chapter.3":
            from ..read_ahead import saga_chapter_line
            from .saga_chapter_nodes import _same_turn_noncreature_keyword

            chapter = saga_chapter_line(text)
            if chapter is not None and chapter.chapters == (3,):
                installer = _same_turn_noncreature_keyword(chapter.body)
                if installer is not None:
                    # The chapter installs a trigger. Its later cast imposes the target.
                    if node.exact and (stable_json(node.effects) != stable_json(installer[1])
                                       or node.target_schema is not None):
                        raise TargetEffectAssuranceError(
                            f"delayed Saga installer differs from source lowering: {record.oracle_id}:{node.node_id}"
                        )
                    return chapter.body
        return text.split(", ", 1)[1]
    if node.kind in {
        "activated_ability",
        GRANTED_ACTIVATED_ABILITY_KIND,
    }:
        from ..activation_condition_model import PUBLIC_ACTIVATION_FIELD, public_activation_descriptor
        from .activated_costs import parse_compiled_activation_line

        source_name = face_name or record.name
        keywords = _face_keywords(record, face_index)
        abilities, timing = parse_compiled_activation_line(text, card_name=source_name, keywords=keywords)
        permission = public_activation_descriptor(timing) if timing is not None else None
        if (node.cost or {}).get(PUBLIC_ACTIVATION_FIELD) != permission:
            return None
        if len(abilities) != 1:
            return None
        return _activated_effect_material(abilities[0],source_name=face_name or record.name)
    return None


def _compiled_template(
    body: str,
    *,
    card_name: str,
) -> tuple[
    str,
    tuple[Mapping[str, Any], ...],
    Mapping[str, Any] | None,
    tuple[str, ...],
] | None:
    standalone = fixed_target_characteristics_effect_template(body)
    if standalone is not None:
        return standalone.compiled()
    sequence = fixed_target_effect_sequence_template(
        body,
        card_name=card_name,
    )
    if sequence is not None:
        return sequence.compiled()
    from .public_query_effect_amounts import public_query_effect_amount_template
    base_template=[]
    def compile_fixed(text):
        compiled=_compiled_template(text,card_name=card_name)
        if compiled is not None and compiled[0] in TARGET_TEMPLATE_IDS:base_template.append(compiled[0])
        return compiled or (None,(),None,())
    from .current_life_effect_amounts import current_life_effect_amount_template

    current_life = current_life_effect_amount_template(
        body, source_name=card_name, compile_fixed=compile_fixed,
    )
    if current_life is not None:
        return current_life
    public=public_query_effect_amount_template(body,source_name=card_name,compile_fixed=compile_fixed)
    if public is not None and base_template:
        return base_template[-1],public[1],public[2],public[3]
    from .scalar_effect_amounts import scalar_effect_amount_template
    scalar=scalar_effect_amount_template(body,source_name=card_name,compile_fixed=compile_fixed)
    if scalar is not None:return scalar
    from .declared_effect_amounts import declared_effect_amount_template
    return declared_effect_amount_template(body,source_name=card_name,compile_fixed=compile_fixed)


def _compiled_source_template(body, *, record, node, face_index, face_name):
    """Recover declared activation X from its complete printed cost owner."""
    compiled = _compiled_template(body, card_name=face_name or record.name)
    if node.kind != "activated_ability":
        return compiled, ()
    abilities = parse_activated_abilities(card_name=face_name or record.name,
        oracle_text=_without_parenthetical_reminder(node.text),
        keywords=_face_keywords(record, face_index))
    if len(abilities) != 1:
        return compiled, ()
    ability = announced_x_activation_cost(abilities[0])
    if not ability.chooses_activation_x:
        return compiled, ()
    declared = announced_x_activation_effect(ability, source_name=face_name or record.name,
        text=body, compile_fixed=lambda text: _compiled_template(text, card_name=face_name or record.name)
        or (None, (), None, ()))
    from ..activation_x import DESERT_COPY_COST, has_controlled_land_return_x_price

    from ..rules.announced_artifact_copy import paid_graveyard_copy_ability

    cost_capabilities = activation_x_capabilities(symbols=ability.announced_x_symbols,
        sacrifice_source=ability.sacrifice_source,
        discard_cards=bool(ability.choices) and ability.cost_text != DESERT_COPY_COST
        and not has_controlled_land_return_x_price(ability)
        and not paid_graveyard_copy_ability(ability),
        discard_source=ability.discard_source)
    if ability.variable_colored_reveal_price is not None:
        try:
            price = validate_variable_colored_reveal_cost(node.cost or {}, event=node.event, active_zone=node.active_zone)
        except ValueError as exc:
            raise TargetEffectAssuranceError(
                f"promoted target-effect changed the closed colored reveal cost: {record.oracle_id}:{node.node_id}"
            ) from exc
        if price != ability.variable_colored_reveal_price:
            raise TargetEffectAssuranceError(
                f"promoted target-effect lost its printed colored reveal price: {record.oracle_id}:{node.node_id}"
            )
        cost_capabilities = (*cost_capabilities, VARIABLE_COLORED_REVEAL_CAPABILITY)
    return declared or compiled, cost_capabilities


def _clause_count(body: str, template_id: str) -> int:
    if template_id == STANDALONE_TEMPLATE_ID:
        return 1
    normalized = " ".join(body.strip().split()).rstrip(".")
    return len(tuple(value for value in re.split(r"\.\s+", normalized) if value))


def _relation(target_schema: Mapping[str, Any] | None) -> str:
    relation = str((target_schema or {}).get("controller_relation") or "any")
    if relation not in {"any", "you", "opponent"}:
        raise TargetEffectAssuranceError(
            f"unsupported target controller relation: {relation}"
        )
    return relation


def _target_predicate(target_schema: Mapping[str, Any] | None) -> str:
    try:
        return DirectPermanentTargetSpec.from_target_schema(
            target_schema  # type: ignore[arg-type]
        ).characteristic_slug
    except (TypeError, ValueError) as exc:
        raise TargetEffectAssuranceError(
            "target-effect assurance requires one closed direct target"
        ) from exc


def _target_source_exclusion(
    target_schema: Mapping[str, Any] | None,
) -> bool:
    try:
        return DirectPermanentTargetSpec.from_target_schema(
            target_schema  # type: ignore[arg-type]
        ).source_exclusion
    except (TypeError, ValueError) as exc:
        raise TargetEffectAssuranceError(
            "target-effect assurance requires one closed direct target"
        ) from exc


def _required_capabilities(
    node: OracleNode,
    *,
    target_template_id: str,
) -> tuple[str, ...]:
    resolver = (
        fixed_target_characteristics_node_capabilities
        if target_template_id == STANDALONE_TEMPLATE_ID
        else fixed_target_effect_sequence_node_capabilities
    )
    from .public_query_effect_amounts import public_query_amount_shape_context, declared_amount_dependencies, AMOUNT_MECHANIC_CAPABILITIES
    variants = tuple(kind for kind in SpellTextVariantKind if kind.boundary in node.runtime_coverage)
    from ..current_life_effect_amount_model import CURRENT_LIFE_AMOUNT_MECHANIC
    from ..rules.current_life_effect_amounts import current_life_node_capabilities

    if CURRENT_LIFE_AMOUNT_MECHANIC in node.mechanics:
        required = current_life_node_capabilities(
            effects=node.effects, target_schema=node.target_schema,
            mechanic_ids=node.mechanics, cost_schema=node.cost,
        )
        if not required:
            return ()
        return tuple(sorted(set(required) | {kind.capability for kind in variants}))
    context = public_query_amount_shape_context(node.effects, set(node.mechanics) - {kind.value for kind in variants})
    if context is None:
        return ()
    fixed_effects, fixed_mechanics = context
    fixed = resolver(
        effects=fixed_effects,
        target_schema=node.target_schema,
        mechanic_ids=fixed_mechanics,
    )
    amounts={cap for mechanic,caps in AMOUNT_MECHANIC_CAPABILITIES.items() if mechanic in node.mechanics for cap in caps}
    return tuple(sorted(set(fixed) | declared_amount_dependencies(set(node.mechanics)) | amounts
        | {kind.capability for kind in variants})) if fixed else ()


def _exert_composition_capabilities(node, *, record, face_id, face_index, face_name):
    from .exert_nodes import exert_attack_nodes
    from .oracle_source_text import material_source_lines
    from ..characteristic_evaluation import type_parts
    from ..oracle_ir import _reviewed_effect_template
    from ..rules.capabilities import load_default_capability_registry
    raw=record.faces[face_index] if record.faces else {}
    kinds=type_parts(raw.get('type_line',record.type_line))[0]
    rows=material_source_lines(raw.get('oracle_text',record.oracle_text),layout=record.layout,
        type_line=raw.get('type_line',record.type_line))
    if (not node.node_id.endswith(':exert-result') or not any(line==node.text and span==node.span for line,_material,span in rows)):
        raise TargetEffectAssuranceError('Composed Exert target effect lost its complete printed source')
    rebuilt=exert_attack_nodes(record=record,face_id=face_id,node_id=node.node_id.removesuffix(':exert-result'),
        line=node.text,material_line=_without_parenthetical_reminder(node.text),span=node.span,source_name=face_name or record.name,
        effect_template=lambda text,card_name:_reviewed_effect_template(text,card_name=card_name,
            source_is_permanent=not {'instant','sorcery'}.intersection(kinds),source_card_types=tuple(sorted(kinds))),
        capability_registry=load_default_capability_registry(),capability_profile=node.capability_profile or 'commander_review',residuals=[])
    if rebuilt is None:
        raise TargetEffectAssuranceError('Composed Exert target effect has no closed printed binding')
    expected=rebuilt[1]
    if (node.kind!=expected.kind or node.event!=expected.event or node.active_zone!=expected.active_zone
            or stable_json(node.event_condition)!=stable_json(expected.event_condition)
            or not set(expected.runtime_coverage).issubset(node.runtime_coverage)):
        raise TargetEffectAssuranceError('Composed Exert target effect lost its printed event binding')
    return expected.capability_dependencies


def _transform_composition_capabilities(node: OracleNode, *, source_name: str) -> tuple[str, ...]:
    from .fixed_counter_trigger_nodes import (
        FIXED_COUNTER_EVENT_TRIGGER_MECHANIC, FIXED_TYPED_EVENT_EFFECT_TRIGGER_MECHANIC,
        fixed_counter_trigger_binding,
    )
    from ..rules.capabilities import MECHANIC_CAPABILITY_DEPENDENCIES
    from ..transform_timestamp_model import TRANSFORM_EVENT

    binding = fixed_counter_trigger_binding(_without_parenthetical_reminder(node.text), card_name=source_name)
    if (binding is None or node.kind != "triggered_ability" or node.event != TRANSFORM_EVENT
            or node.event != binding.event.value or node.active_zone != binding.active_zone
            or node.template_id not in {binding.template_id, binding.typed_effect_template_id}
            or stable_json(node.event_condition) != stable_json(binding.event_condition)):
        raise TargetEffectAssuranceError("Composed transform target effect lost its printed event binding")
    mechanic = (FIXED_TYPED_EVENT_EFFECT_TRIGGER_MECHANIC
                if node.template_id == binding.typed_effect_template_id else FIXED_COUNTER_EVENT_TRIGGER_MECHANIC)
    if mechanic not in node.mechanics:
        raise TargetEffectAssuranceError("Composed transform target effect lost its trigger mechanic")
    mechanics = ("cr-603-handling-triggered-abilities", mechanic, *binding.event_mechanics)
    return tuple(sorted({*binding.explicit_capabilities,
        *(cap for owner in mechanics for cap in MECHANIC_CAPABILITY_DEPENDENCIES.get(owner, ()))}))


def _direct_player_attack_composition_capabilities(node: OracleNode, *, source_name: str) -> tuple[str, ...]:
    from .fixed_counter_trigger_nodes import (
        FIXED_COUNTER_EVENT_TRIGGER_MECHANIC, FIXED_TYPED_EVENT_EFFECT_TRIGGER_MECHANIC,
        fixed_counter_trigger_binding,
    )
    from ..attack_batch_model import DIRECT_PLAYER_ATTACK_EVENT
    from ..rules.capabilities import MECHANIC_CAPABILITY_DEPENDENCIES

    binding = fixed_counter_trigger_binding(_without_parenthetical_reminder(node.text), card_name=source_name)
    if (binding is None or node.kind not in {"triggered_ability", GRANTED_TRIGGERED_ABILITY_KIND}
            or node.event != DIRECT_PLAYER_ATTACK_EVENT or node.event != binding.event.value
            or node.active_zone != binding.active_zone or node.cost is not None
            or node.template_id not in {binding.template_id, binding.typed_effect_template_id}
            or stable_json(node.event_condition) != stable_json(binding.event_condition)):
        raise TargetEffectAssuranceError("Composed direct-player target effect lost its printed event binding")
    mechanic = (FIXED_TYPED_EVENT_EFFECT_TRIGGER_MECHANIC
                if node.template_id == binding.typed_effect_template_id else FIXED_COUNTER_EVENT_TRIGGER_MECHANIC)
    mechanics = ("cr-603-handling-triggered-abilities", mechanic, *binding.event_mechanics)
    if not set(mechanics).issubset(node.mechanics):
        raise TargetEffectAssuranceError("Composed direct-player target effect lost its trigger mechanics")
    return tuple(sorted({*binding.explicit_capabilities, "trigger.placement.apnap",
        *(cap for owner in mechanics for cap in MECHANIC_CAPABILITY_DEPENDENCIES.get(owner, ()))}))


def _composing_event_capabilities(node: OracleNode, *, record, face_id, face_index, face_name) -> tuple[str, ...]:
    """Known wrappers must preserve their complete printed event binding."""
    from .fixed_public_action_event_bindings import direct_player_attack_binding_spec

    direct_player = node.template_id in {"fixed-counter-direct-player-attack-v1", "fixed-typed-effect-direct-player-attack-v1"}
    if not direct_player and node.kind in {"triggered_ability", GRANTED_TRIGGERED_ABILITY_KIND}:
        direct_player = direct_player_attack_binding_spec(_without_parenthetical_reminder(node.text)) is not None
    if direct_player:
        return _direct_player_attack_composition_capabilities(node, source_name=face_name or record.name)
    if node.template_id in TRANSFORM_COMPOSING_TEMPLATE_IDS:
        return _transform_composition_capabilities(node, source_name=face_name or record.name)
    if node.template_id=='linked-attack-exert-result-v1':
        return _exert_composition_capabilities(node,record=record,face_id=face_id,face_index=face_index,face_name=face_name)
    if node.template_id == CLASS_DICE_TARGET_TEMPLATE:
        from ..native_rules import native
        from ..rules.retained_die_roll import RETAINED_EVENT, class_dice_target_dependencies, source_counter_condition

        if (not native.native_class_dice_target_menace_text(_without_parenthetical_reminder(node.text))
                or node.kind != "triggered_ability" or node.active_zone != "battlefield"
                or node.event != RETAINED_EVENT
                or stable_json(node.event_condition) != stable_json(source_counter_condition())):
            raise TargetEffectAssuranceError("Class target effect lost its printed retained dice trigger")
        return (*class_dice_target_dependencies(), "permanent.class.fixed_lifecycle")
    if node.template_id != 'fixed-expend-trigger-v1':
        return ()
    from .fixed_public_action_event_bindings import fixed_public_action_event_binding_spec
    binding = fixed_public_action_event_binding_spec(_without_parenthetical_reminder(node.text))
    if (binding is None or binding.template_id != node.template_id
            or node.event != getattr(binding.event, 'value', binding.event)
            or stable_json(node.event_condition) != stable_json(binding.condition)):
        raise TargetEffectAssuranceError('Composed Expend target effect lost its printed event binding')
    return tuple(binding.capabilities)


def _observation(
    record: CardRecord,
    ir: OracleCardIR,
    node: OracleNode,
    *,
    face_index: int,
    face_id: str,
    face_name: str,
    body: str,
    compiled,
    cost_capabilities,
) -> TargetEffectObservation:
    if compiled is None or (
        compiled[0] != node.template_id
        and node.template_id not in COMPOSING_TEMPLATE_IDS
    ):
        raise TargetEffectAssuranceError(
            "promoted target-effect node is outside the exact source grammar: "
            f"{record.oracle_id}:{face_id}:{node.node_id}"
        )
    template_id, effects, target_schema, mechanics = compiled
    from ..query_effect_amount_model import scope_declared_amount_bindings
    effects = scope_declared_amount_bindings(effects, f"{face_id}:{node.node_id}")
    if stable_json(effects) != stable_json(node.effects) or stable_json(
        target_schema
    ) != stable_json(node.target_schema):
        raise TargetEffectAssuranceError(
            "promoted target-effect node differs from source lowering: "
            f"{record.oracle_id}:{face_id}:{node.node_id}"
        )
    if not set(mechanics).issubset(node.mechanics):
        raise TargetEffectAssuranceError(
            "promoted target-effect node lost grammar mechanics: "
            f"{record.oracle_id}:{face_id}:{node.node_id}"
        )
    required = _required_capabilities(
        node,
        target_template_id=template_id,
    )
    if not required:
        raise TargetEffectAssuranceError(
            "promoted target-effect node is outside the closed capability shape: "
            f"{record.oracle_id}:{face_id}:{node.node_id}"
        )
    required = tuple(sorted({*required, *cost_capabilities}))
    required = tuple(sorted({*required, *_composing_event_capabilities(node,record=record,
        face_id=face_id,face_index=face_index,face_name=face_name)}))
    missing = sorted(set(required) - set(node.capability_dependencies))
    if missing:
        raise TargetEffectAssuranceError(
            "promoted target-effect node lost required capabilities "
            f"{missing}: {record.oracle_id}:{face_id}:{node.node_id}"
        )
    if node.exact and not set(node.capability_dependencies).issubset(
        node.capability_closure
    ):
        raise TargetEffectAssuranceError(
            "exact target-effect node has an incomplete capability closure: "
            f"{record.oracle_id}:{face_id}:{node.node_id}"
        )
    operations = tuple(str(value.get("op") or "") for value in node.effects)
    keywords = tuple(
        sorted(
            str(value["keyword"]).casefold()
            for value in node.effects
            if value.get("op") == "grant_keyword_until_end_of_turn"
        )
    )
    identity_payload = {
        "oracle_id": record.oracle_id,
        "face_id": face_id,
        "node_id": node.node_id,
        "template_id": template_id,
        "source_sha256": _sha256(node.text),
        "effects": [dict(value) for value in node.effects],
        "target_schema": node.target_schema,
        "capability_dependencies": list(node.capability_dependencies),
    }
    return TargetEffectObservation(
        identity=_sha256(identity_payload),
        oracle_id=record.oracle_id,
        face_id=face_id,
        node_id=node.node_id,
        template_id=template_id,
        context=(
            "spell_ability"
            if node.kind == 'spell_variant'
            else
            "activated_ability"
            if node.kind == GRANTED_ACTIVATED_ABILITY_KIND
            else "triggered_ability"
            if node.kind == GRANTED_TRIGGERED_ABILITY_KIND
            else node.kind
        ),
        clause_count=_clause_count(body, template_id),
        effect_count=len(node.effects),
        operation_order=operations,
        controller_relation=_relation(node.target_schema),
        target_predicate=_target_predicate(node.target_schema),
        source_exclusion=_target_source_exclusion(node.target_schema),
        keywords=keywords,
        node_exact=node.exact,
        card_exact=ir.status == "exact",
        source_sha256=_sha256(node.text),
    )


_CONTRACT_SCOPE = ContextVar("target_effect_contract_scope", default=None)


@contextmanager
def _paired_target_contracts():
    """A single synchronous report pair or validation pair. Never span both phases."""
    token = _CONTRACT_SCOPE.set({})
    try:
        yield
    finally:
        _CONTRACT_SCOPE.reset(token)


def _current_contract(registry, profile, compiler, grammar):
    scope = _CONTRACT_SCOPE.get()
    if scope is None:
        return synthetic_target_effect_contract(registry, capability_profile=profile)
    key = (id(registry), profile, compiler, grammar, registry.fingerprint, registry.evidence_fingerprint)
    if key not in scope:
        scope[key] = (registry, synthetic_target_effect_contract(registry, capability_profile=profile))
    return deepcopy(scope[key][1])


class TargetEffectCorpusCollector:
    """Collect and independently validate promoted target-effect nodes."""

    def __init__(self) -> None:
        self._observations: list[TargetEffectObservation] = []

    def observe(self, record: CardRecord, ir: OracleCardIR, *, also: TargetEffectCorpusCollector | None = None) -> None:
        """Share only this observation of the same record and IR, never a prior card's result."""
        start = len(self._observations)
        for face_index, face in enumerate(ir.faces):
            for node in face.nodes:
                body = _resolution_body(
                    record,
                    node,
                    face_index=face_index,
                    face_name=face.face_name,
                    face_nodes=face.nodes,
                )
                compiled, costs = (
                    _compiled_source_template(body, record=record, node=node,
                        face_index=face_index, face_name=face.face_name)
                    if body is not None
                    else (None, ())
                )
                expected_template = compiled[0] if compiled is not None else None
                if expected_template in TARGET_TEMPLATE_IDS and (
                    node.template_id != expected_template
                    and node.template_id not in COMPOSING_TEMPLATE_IDS
                ):
                    raise TargetEffectAssuranceError(
                        "accepted target-effect source was routed to a different "
                        f"template: {record.oracle_id}:{face.face_id}:{node.node_id}"
                    )
                if (
                    node.template_id not in TARGET_TEMPLATE_IDS
                    and not (
                        expected_template in TARGET_TEMPLATE_IDS
                        and node.template_id in COMPOSING_TEMPLATE_IDS
                    )
                ):
                    continue
                if body is None:
                    raise TargetEffectAssuranceError(
                        "promoted target-effect node has no closed resolution body: "
                        f"{record.oracle_id}:{face.face_id}:{node.node_id}"
                    )
                self._observations.append(
                    _observation(
                        record,
                        ir,
                        node,
                        face_index=face_index,
                        face_id=face.face_id,
                        face_name=face.face_name,
                        body=body,
                        compiled=compiled,
                        cost_capabilities=costs,
                    )
                )
        if also is not None and len(self._observations) > start:
            also._observations.extend(self._observations[start:])

    def report(
        self,
        *,
        compiler_version: str,
        capability_registry: CapabilityRegistry,
        capability_profile: str,
        card_data_snapshot: Mapping[str, Any],
        commander_legal_only: bool,
    ) -> dict[str, Any]:
        observations = tuple(
            sorted(
                self._observations,
                key=lambda value: (
                    value.oracle_id,
                    value.face_id,
                    value.node_id,
                    value.identity,
                ),
            )
        )
        grouped: defaultdict[str, list[TargetEffectObservation]] = defaultdict(list)
        shape_payloads: dict[str, Mapping[str, Any]] = {}
        for value in observations:
            shape_id = _sha256(value.shape_payload)
            grouped[shape_id].append(value)
            shape_payloads[shape_id] = value.shape_payload
        shapes = []
        for shape_id in sorted(grouped):
            values = grouped[shape_id]
            shapes.append(
                {
                    "shape_id": shape_id,
                    **shape_payloads[shape_id],
                    "count": len(values),
                    "representative_identities": [
                        {
                            "identity": value.identity,
                            "oracle_id": value.oracle_id,
                            "face_id": value.face_id,
                            "node_id": value.node_id,
                            "source_sha256": value.source_sha256,
                        }
                        for value in values[:3]
                    ],
                }
            )
        dimensions: dict[str, Counter[Any]] = {
            "clause_counts": Counter(value.clause_count for value in observations),
            "contexts": Counter(value.context for value in observations),
            "controller_relations": Counter(
                value.controller_relation for value in observations
            ),
            "target_predicates": Counter(
                value.target_predicate for value in observations
            ),
            "source_exclusion": Counter(
                value.source_exclusion for value in observations
            ),
            "effect_counts": Counter(value.effect_count for value in observations),
            "keywords": Counter(
                keyword for value in observations for keyword in value.keywords
            ),
            "operation_orders": Counter(
                ",".join(value.operation_order) for value in observations
            ),
            "templates": Counter(value.template_id for value in observations),
        }
        grammar = grammar_source_fingerprint()
        contract = _current_contract(capability_registry, capability_profile, compiler_version, grammar)
        payload = {
            "schema_version": ASSURANCE_SCHEMA_VERSION,
            "algorithm_version": ASSURANCE_ALGORITHM_VERSION,
            "compiler_version": compiler_version,
            "grammar_source_fingerprint": grammar,
            "capability_profile": capability_profile,
            "capability_registry_fingerprint": capability_registry.fingerprint,
            "capability_evidence_fingerprint": (
                capability_registry.evidence_fingerprint
            ),
            "card_data_snapshot": dict(card_data_snapshot),
            "commander_legal_only": commander_legal_only,
            "content_boundary": (
                "Public Oracle IDs, generated node identities, source hashes, "
                "semantic categories, and aggregate counts only; no Oracle prose."
            ),
            "total_nodes": len(observations),
            "total_cards": len({value.oracle_id for value in observations}),
            "exact_nodes": sum(value.node_exact for value in observations),
            "exact_cards_with_template": len(
                {value.oracle_id for value in observations if value.card_exact}
            ),
            "identity_fingerprint": _sha256(
                [value.identity for value in observations]
            ),
            "shape_count": len(shapes),
            "shapes": shapes,
            "dimensions": {
                name: {
                    str(key): count
                    for key, count in sorted(values.items(), key=lambda item: str(item[0]))
                }
                for name, values in sorted(dimensions.items())
            },
            "synthetic_contract": contract,
        }
        return {**payload, "fingerprint": _sha256(payload)}


def validate_target_effect_assurance(
    value: Mapping[str, Any],
    *,
    compiler_version: str,
    capability_registry: CapabilityRegistry,
    capability_profile: str,
    card_data_snapshot: Mapping[str, Any],
    commander_legal_only: bool,
) -> None:
    """Validate one persisted assurance report without trusting its claims."""

    fingerprint = value.get("fingerprint")
    payload = {key: item for key, item in value.items() if key != "fingerprint"}
    if fingerprint != _sha256(payload):
        raise TargetEffectAssuranceError(
            "target-effect corpus assurance fingerprint is stale"
        )
    expected = {
        "schema_version": ASSURANCE_SCHEMA_VERSION,
        "algorithm_version": ASSURANCE_ALGORITHM_VERSION,
        "compiler_version": compiler_version,
        "grammar_source_fingerprint": grammar_source_fingerprint(),
        "capability_profile": capability_profile,
        "capability_registry_fingerprint": capability_registry.fingerprint,
        "capability_evidence_fingerprint": capability_registry.evidence_fingerprint,
        "card_data_snapshot": dict(card_data_snapshot),
        "commander_legal_only": commander_legal_only,
    }
    for field, expected_value in expected.items():
        if value.get(field) != expected_value:
            raise TargetEffectAssuranceError(
                f"target-effect corpus assurance {field} is stale"
            )
    contract = _current_contract(
        capability_registry, capability_profile, compiler_version, expected["grammar_source_fingerprint"],
    )
    if value.get("synthetic_contract") != contract:
        raise TargetEffectAssuranceError(
            "target-effect corpus assurance contract is stale"
        )
    shapes = value.get("shapes")
    if not isinstance(shapes, list) or value.get("shape_count") != len(shapes):
        raise TargetEffectAssuranceError(
            "target-effect corpus assurance shapes are malformed"
        )
    if any(not isinstance(item, Mapping) for item in shapes):
        raise TargetEffectAssuranceError(
            "target-effect corpus assurance shape must be an object"
        )
    total = sum(int(item.get("count") or 0) for item in shapes)
    if total != value.get("total_nodes"):
        raise TargetEffectAssuranceError(
            "target-effect corpus assurance node totals disagree"
        )
    dimensions = value.get("dimensions")
    if not isinstance(dimensions, Mapping):
        raise TargetEffectAssuranceError(
            "target-effect corpus assurance dimensions are malformed"
        )
    template_counts = dimensions.get("templates")
    if not isinstance(template_counts, Mapping) or sum(
        int(item) for item in template_counts.values()
    ) != value.get("total_nodes"):
        raise TargetEffectAssuranceError(
            "target-effect corpus assurance template totals disagree"
        )


__all__ = [
    "ASSURANCE_ALGORITHM_VERSION",
    "ASSURANCE_SCHEMA_VERSION",
    "REJECTION_CATEGORIES",
    "SEQUENCE_TEMPLATE_ID",
    "STANDALONE_TEMPLATE_ID",
    "SUPPORTED_CONTEXTS",
    "TARGET_TEMPLATE_IDS",
    "TargetEffectAssuranceError",
    "TargetEffectCorpusCollector",
    "accepted_target_effect_contracts",
    "grammar_source_fingerprint",
    "rejected_target_effect_contracts",
    "synthetic_target_effect_contract",
    "validate_target_effect_assurance",
]
