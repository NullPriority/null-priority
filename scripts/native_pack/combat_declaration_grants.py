"""Lower reviewed source-owned attachment declaration grants."""

from quorune.bound_declaration_model import BoundStaticDeclarationRulesSpec
from quorune.characteristic_evaluation import type_parts
from quorune.declaration_fragments import (
    DeclarationBattlefieldCondition, DeclarationObjectPredicate, DeclarationRestrictionTemplate, StatComparison,
)
from quorune.object_predicate import ObjectQuerySpec

from .attachments import _face_source_node
from .context import PackError
from .continuous import _attachment
from .predicates import lower_object_predicate


_CREATURE = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
_EVENT = "characteristics.evaluate"
_BOUND = "ability.static.bound-declaration-rules.v1"
_COMPONENT = "ability.static.declaration-restriction-component.v1"
_ATTACHED = "continuous.attached.fixed-characteristics.v1"
_EXCEPTION = "static-bound-declaration-rules-v1"
_PAIRED = "static-attached-characteristics-bound-rules-v1"


def _part(handler, kind, fragment, expected):
    return type(handler.get("schema_version")) is int and handler == {
        "handler_id": kind, "schema_version": 1, "event": _EVENT,
        "fragment": {"kind": fragment, "value": expected},
    }


def _predicate(query):
    return lower_object_predicate(query.to_dict())


def lower_attached(context, ability):
    template = ability.provenance.get("template_id")
    if template not in {_EXCEPTION, _PAIRED}:
        return None
    if not _front_scope(context, ability):
        raise PackError("attached declaration rule lacks its verified V5 front source")
    types, subtypes, _ = type_parts(context.current_face.type_line)
    if (
        "artifact" not in types or "equipment" not in subtypes
        or ability.event != _EVENT or ability.active_zone != "battlefield"
        or ability.requires_arbiter or ability.trust_level != "trusted"
        or ability.event_condition is not None or ability.trigger_limit is not None
        or ability.destination is not None or ability.target_schema is not None
        or ability.cost_schema is not None or ability.effects
    ):
        raise PackError("attached declaration rule lacks its complete native source form")

    if template == _EXCEPTION:
        if len(ability.handlers) != 1 or set(ability.capability_dependencies) != {
            "combat.declaration.bound_static_rules", "combat.declaration.typed_components",
        }:
            raise PackError("attached exclusion needs its sole source-owned restriction")
        handler = ability.handlers[0]
        try:
            bound = BoundStaticDeclarationRulesSpec.from_dict(handler["fragment"]["value"])
        except (KeyError, TypeError, ValueError) as error:
            raise PackError("invalid attached blocker exception source fragment") from error
        if len(bound.rules) != 1 or not isinstance(bound.rules[0], DeclarationRestrictionTemplate):
            raise PackError("attached blocker exception lacks one reviewed child")
        subtypes = bound.rules[0].subject.subtypes_none
        if len(subtypes) != 1 or not subtypes[0] or subtypes[0].strip() != subtypes[0]:
            raise PackError("attached blocker exception needs one exact subtype")
        clause = DeclarationRestrictionTemplate(
            "intrinsic-allowed-blocker-filter-v1", ("block",), "source_option",
            subject=DeclarationObjectPredicate(subtypes_none=subtypes),
        )
        expected = BoundStaticDeclarationRulesSpec("attached", _CREATURE, (clause,))
        if bound != expected or not _part(handler, _BOUND, "bound_static_declaration_rules", expected.to_dict()):
            raise PackError("attached blocker exception contains additional conditions or scopes")
        rule = {
            "kind": "cant_be_blocked_except",
            "allow": _predicate(ObjectQuerySpec(
                zones=("battlefield",), types_all=("creature",), subtypes_any=(subtypes[0].lower(),),
            )),
        }
        base = {
            "recipients": {"kind": "attached_object", "predicate": _predicate(_CREATURE)},
            "modifier": {"power": 0, "toughness": 0, "keywords": []},
        }
    else:
        if len(ability.handlers) != 2 or set(ability.capability_dependencies) != {
            "combat.declaration.typed_components", "continuous.attached.fixed_characteristics",
            "target.protection.shroud_permanent",
        }:
            raise PackError("paired attached grant must retain the complete source fragment")
        characteristics, restriction = ability.handlers
        clause = DeclarationRestrictionTemplate("intrinsic-unblockable-v1", ("block",), "attached_option")
        if (
            characteristics.get("handler_id") != _ATTACHED
            or not _part(restriction, _COMPONENT, "declaration_restriction", clause.to_dict())
        ):
            raise PackError("paired attached grant lacks the exact unblockable component")
        continuous = _attachment(context, ability, characteristics)
        if continuous != {
            "kind": "continuous",
            "modifier": {
                "recipients": {"kind": "attached_object", "predicate": _predicate(_CREATURE)},
                "modifier": {"power": 0, "toughness": 0, "keywords": ["shroud"]},
            },
        }:
            raise PackError("paired restriction requires the independently checked Shroud component")
        base = continuous["modifier"]
        rule = {"kind": "cant_be_blocked"}

    return {
        "kind": "qualified_continuous",
        "modifier": {"base": base, "declaration_rules": [rule]},
    }


def _front_scope(context, ability):
    return (context.schema_version in {5, 6} and context.current_face is not None
            and context.current_face.face_id == "front" and context.is_current_face(ability))


_PARTICIPATION_HANDLER = "ability.static.declaration-restriction.v1"
_PARTICIPATION_TEMPLATE = "intrinsic-controller-battlefield-attack-block-unless-v1"
_PARTICIPATION_CREATURE = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).to_dict()
_PARTICIPATION_COVERAGE = {
    "generated_oracle_ir", "runtime_static_handler",
    "cr-508-declare-attackers-step", "cr-509-declare-blockers-step",
}


def lower_conditional_participation(context, ability):
    if ability.provenance.get("template_id") != _PARTICIPATION_TEMPLATE:
        return None
    if (
        context.schema_version != 6 or not _face_source_node(context, ability, "static")
        or "creature" not in type_parts(context.current_face.type_line)[0]
        or ability.active_zone != "battlefield" or ability.event != "combat.declaration"
        or ability.requires_arbiter or ability.trust_level != "trusted"
        or ability.event_condition is not None or ability.trigger_limit is not None
        or ability.target_schema is not None or ability.cost_schema is not None
        or ability.destination is not None or ability.effects or len(ability.handlers) != 1
        or set(ability.coverage) != _PARTICIPATION_COVERAGE
        or set(ability.capability_dependencies) != {"combat.declaration.typed_components"}
    ):
        raise PackError("conditional participation rule requires the verified V6 source creature")
    handler = ability.handlers[0]
    try:
        original = DeclarationRestrictionTemplate.from_dict(handler["fragment"]["value"])
    except (KeyError, TypeError, ValueError) as error:
        raise PackError("malformed battlefield declaration condition") from error
    condition = original.condition
    if (
        not isinstance(condition, DeclarationBattlefieldCondition)
        or len(condition.predicates_any) != 1
        or condition.predicates_any[0].stat is None
        or type(condition.predicates_any[0].stat.value) is not int
    ):
        raise PackError("participation rule requires one fixed creature power threshold")
    threshold = condition.predicates_any[0].stat.value
    expected = DeclarationRestrictionTemplate(
        _PARTICIPATION_TEMPLATE, ("attack", "block"), "self", applies_when_condition=False,
        condition=DeclarationBattlefieldCondition(
            player="source_controller", exclude_source=True,
            predicates_any=(
                DeclarationObjectPredicate(
                    types_any=("Creature",), stat=StatComparison("power", "ge", "fixed", threshold),
                ),
            ),
        ),
    )
    if (
        original != expected or type(handler.get("schema_version")) is not int
        or handler != {
            "handler_id": _PARTICIPATION_HANDLER, "schema_version": 1, "event": "combat.declaration",
            "fragment": {"kind": "declaration_restriction", "value": expected.to_dict()},
        }
    ):
        raise PackError("participation restriction has a different condition or affected domain")
    other_creatures = lower_object_predicate(
        ObjectQuerySpec(zones=("battlefield",), types_any=("creature",)).to_dict(),
        controller="context_controller", exclude_source=True, power={"at_least": threshold},
    )
    return {
        "kind": "qualified_continuous",
        "modifier": {
            "base": {
                "recipients": {"kind": "source_object", "predicate": lower_object_predicate(_PARTICIPATION_CREATURE)},
                "modifier": {"power": 0, "toughness": 0, "keywords": []},
            },
            "declaration_rules": [{
                "kind": "cant_attack_or_block_unless",
                "other_creatures": {"domain": "battlefield", "reduction": "count", "predicate": other_creatures},
                "minimum": 1,
            }],
        },
    }
