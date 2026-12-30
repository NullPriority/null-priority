"""Lower source-bound declarations using the compiled stock restriction."""

from quorune.declaration_fragments import (
    DeclarationObjectPredicate,
    DeclarationRestrictionTemplate,
    StatComparison,
)
from quorune.object_predicate import ObjectQuerySpec

from .context import PackError
from .predicates import lower_object_predicate
from .targets import is_creature_target_list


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


def _lower_fixed_blocker_spec(spec, *, schema_version=6):
    if spec.kind == "keyword":
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), keywords_all=(spec.quality,))
        return {
            "kind": "cant_be_blocked_except",
            "allow": lower_object_predicate(query.to_dict(), schema_version=schema_version, allow_keywords=True),
        }
    if spec.kind == "subtype":
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), subtypes_any=(spec.quality,))
        predicate = lower_object_predicate(query.to_dict(), schema_version=schema_version)
        if spec.except_matching:
            return {"kind": "cant_be_blocked_except", "allow": predicate}
        return {"kind": "cant_be_blocked_by", "predicate": predicate}
    if spec.kind == "power_at_most":
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
        return {
            "kind": "cant_be_blocked_by",
            "predicate": lower_object_predicate(
                query.to_dict(), power={"at_most": spec.quality}, schema_version=schema_version,
            ),
        }
    if spec.kind == "color":
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), colors_all=(spec.quality,))
        return {
            "kind": "cant_be_blocked_by",
            "predicate": lower_object_predicate(query.to_dict(), schema_version=schema_version),
        }
    if spec.kind == "artifact_or_color":
        artifact_query = ObjectQuerySpec(zones=("battlefield",), types_all=("artifact", "creature"))
        color_query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), colors_all=(spec.quality,))
        return {
            "kind": "cant_be_blocked_except",
            "any_of": [
                lower_object_predicate(artifact_query.to_dict(), schema_version=schema_version),
                lower_object_predicate(color_query.to_dict(), schema_version=schema_version),
            ],
        }
    raise PackError("unsupported fixed temporary blocker restriction kind")


def lower_grant_declaration_restriction(context, effect, targets):
    """Fail-closed helper for grant_declaration_restriction_until_end_of_turn (incl. Gingerbrute ab2).

    Handles both target-creature binding (``card == "$target.0"``) and source-bound
    activation/trigger (``card == "$source.zone_object"``).
    Uses ``allow`` for ``cant_be_blocked_except`` to match Rust ``DeclarationRestriction``.
    """
    from quorune.fixed_blocker_restrictions import (
        CAPABILITY as BLOCKER_CAPABILITY,
        FixedBlockerRestrictionSpec,
    )

    if (context is None or context.schema_version < 5 or not isinstance(effect, dict)
            or effect.get("op") != "grant_declaration_restriction_until_end_of_turn"):
        return None
    ability = context.current_ability
    if ability is None:
        raise PackError("timed declaration restriction lacks its checked source ability")
    if set(effect) != {"op", "card", "restriction"}:
        raise PackError("timed declaration restriction has unsupported or missing fields")
    card = effect["card"]
    restriction = effect["restriction"]
    source = ability.event, ability.active_zone
    capabilities = set(ability.capability_dependencies)

    if isinstance(restriction, str):
        if (card != "$target.0" or not is_creature_target_list(targets)
                or "continuous.resolution.declaration_rules_until_end_of_turn" not in capabilities):
            raise PackError("timed restriction needs the actual current target creature")
        if restriction == "cant_block" and source == ("permanent.enter.self", "battlefield"):
            kind = "cant_block"
        elif restriction == "unblockable" and source == ("activate", "battlefield"):
            kind = "cant_be_blocked"
        else:
            raise PackError("timed restriction lacks its checked activation or entry source")
        return {"op": "grant_declaration_restriction", "target": 0, "restriction": {"kind": kind}}

    if BLOCKER_CAPABILITY not in capabilities:
        raise PackError("temporary blocker predicate lacks its required closed capability")
    try:
        spec = FixedBlockerRestrictionSpec.from_dict(restriction)
    except (TypeError, ValueError, KeyError) as error:
        raise PackError(f"temporary blocker restriction rejected: {error}") from error
    lowered = _lower_fixed_blocker_spec(spec, schema_version=context.schema_version)
    if card == "$target.0":
        if not is_creature_target_list(targets):
            raise PackError("timed blocker restriction needs the actual current target creature")
        if source not in {
            ("resolve", "stack"),
            ("activate", "battlefield"),
            ("permanent.enter.self", "battlefield"),
            ("creature.attacks", "battlefield"),
        }:
            raise PackError("timed blocker restriction lacks an admitted source frame")
        return {"op": "grant_declaration_restriction", "target": 0, "restriction": lowered}
    if card == "$source.zone_object":
        if targets:
            raise PackError("source-bound timed blocker restriction does not accept targets")
        if source not in {
            ("activate", "battlefield"),
            ("permanent.enter.self", "battlefield"),
            ("creature.attacks", "battlefield"),
        }:
            raise PackError("source-bound timed blocker restriction lacks an admitted battlefield frame")
        return {"op": "grant_declaration_restriction", "subject": "source", "restriction": lowered}
    raise PackError("timed blocker restriction requires $target.0 or $source.zone_object")
