"""Lower source-bound declarations using the compiled stock restriction."""

from quorune.declaration_fragments import (
    DeclarationObjectPredicate,
    DeclarationRestrictionTemplate,
    StatComparison,
)
from quorune.object_predicate import ObjectQuerySpec

from .context import PackError
from .predicates import lower_object_predicate


_HANDLER = "ability.static.declaration-restriction.v1"
_CAPABILITY = "combat.declaration.typed_components"
_TEMPLATE = "intrinsic-blocker-stat-evasion-v1"
_EVENT = "combat.declaration"
_COVERAGE = {"generated_oracle_ir", "runtime_static_handler", "cr-509-declare-blockers-step"}


def lower(context, ability):
    if not any(handler.get("handler_id") == _HANDLER for handler in ability.handlers):
        return None

    prefix = f"{context.record.oracle_id}:static:front:n"
    number = ability.key.removeprefix(prefix)
    if (
        context.schema_version not in {4, 5, 6}
        or not ability.key.startswith(prefix)
        or not number.isascii()
        or not number.isdecimal()
        or number[0] == "0"
        or len(number) > 10
        or int(number) > 2**32 - 1
        or ability.provenance.get("face_id") != "front"
        or ability.provenance.get("template_id") != _TEMPLATE
        or ability.event != _EVENT
        or ability.active_zone != "battlefield"
        or ability.requires_arbiter
        or ability.trust_level != "trusted"
        or ability.event_condition is not None
        or ability.trigger_limit is not None
        or ability.target_schema is not None
        or ability.cost_schema is not None
        or ability.destination is not None
        or ability.effects
        or len(ability.handlers) != 1
        or set(ability.coverage) != _COVERAGE
        or set(ability.capability_dependencies) != {_CAPABILITY}
    ):
        raise PackError("unsupported source-bound blocker restriction")

    handler = ability.handlers[0]
    fragment = handler.get("fragment")
    try:
        restriction = DeclarationRestrictionTemplate.from_dict(fragment["value"])
    except (KeyError, TypeError, ValueError) as error:
        raise PackError("invalid blocker restriction fragment") from error
    bound = restriction.subject.stat
    if bound is None or bound.value is None:
        raise PackError("blocker restriction lacks a fixed power ceiling")
    expected = DeclarationRestrictionTemplate(
        template_id=_TEMPLATE,
        declarations=("block",),
        scope="source_option",
        subject=DeclarationObjectPredicate(stat=StatComparison("power", "le", "fixed", bound.value)),
    )
    if (
        type(handler.get("schema_version")) is not int
        or restriction != expected
        or handler != {
            "handler_id": _HANDLER,
            "schema_version": 1,
            "event": _EVENT,
            "fragment": {"kind": "declaration_restriction", "value": expected.to_dict()},
        }
    ):
        raise PackError("only a source-bound blocker power ceiling is supported")

    predicate = lower_object_predicate(
        ObjectQuerySpec(types_all=("creature",)).to_dict(),
        zones=["battlefield"],
        power={"at_most": bound.value},
    )
    return {"kind": "blocker_restriction", "restriction": {"predicate": predicate}}
