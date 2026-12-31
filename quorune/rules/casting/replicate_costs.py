from __future__ import annotations

"""Current admitted Replicate cost and source-correlated immutable cast fact."""

from collections.abc import Mapping
from copy import deepcopy
from ...card_programs.admission import program_has_complete_card_program_admission
from ...replicate_model import (
    ARTIFACT_REPLICATE_HANDLER,
    FixedManaReplicateSpec, REPLICATE_HANDLER, REPLICATE_FIELD, REPLICATE_COUNT_FIELD, validate_replicate_fact,
)
from ...semantic_runtime.cast_costs import default_cast_cost_component_registry
from .repeated_mana_costs import expand_repeated_mana_costs


def _artifact_grants(host, card, seat, cast_type_line):
    """Use current layer-six components, including copied grants, in stable source order."""
    from ...semantic_runtime.battlefield_cascade_grants import current_battlefield_keyword_grants
    from ...semantic_runtime.replicate import ArtifactReplicateGrantHandler
    from .source_placement import prospective_cost_spell_row

    lookup = getattr(host.semantics, 'programs_for_handler', None)
    if lookup is None or not lookup(ARTIFACT_REPLICATE_HANDLER) or getattr(card, 'is_spell_copy', False):
        return ()
    caster = seat if seat is not None else (card.controller if card.zone == 'stack' else card.owner)
    player = host.state.players.get(caster)
    if player is None or not player.in_game:
        return ()
    active = current_battlefield_keyword_grants(host, caster, ArtifactReplicateGrantHandler(), include_copies=True)
    grants = tuple(grant.instance(source, key) for source, key, grant in sorted(
        active, key=lambda row: (row[0].object_id, row[1])))
    if not grants:
        return ()
    spell = prospective_cost_spell_row(host, caster, card, cast_type_line=cast_type_line, face_down_method=None)
    return grants if 'artifact' in spell.types else ()


def compiled_replicate_specs(host, card, *, seat=None, cast_type_line=None):
    from ...compiler.replicate_nodes import printed_replicate_specs
    from .printed_copy_costs import printed_copy_costs

    printed = printed_copy_costs(host, card, REPLICATE_HANDLER, printed_replicate_specs,
                                 default_cast_cost_component_registry(), program_has_complete_card_program_admission)
    from ...semantic_runtime.mana_casting_07_runtime import ian_chesterton_granted_replicate_specs
    granted = ian_chesterton_granted_replicate_specs(host, card, seat=seat)
    return _unique_instances((*printed, *granted, *_artifact_grants(host, card, seat, cast_type_line)))


def _unique_instances(specs):
    if len({spec.instance_id for spec in specs}) != len(specs):
        raise ValueError("Duplicate Replicate instance")
    return tuple(specs)


def _bundle(rows):
    return {"schema_version": 2, "instances": list(rows)}


def _instances(value):
    if not isinstance(value, Mapping) or "instances" not in value:
        return None
    if (set(value) != {"schema_version", "instances"} or type(value["schema_version"]) is not int
            or value["schema_version"] != 2 or not isinstance(value["instances"], (list, tuple))
            or not value["instances"]):
        raise ValueError("Malformed Replicate instance list")
    return value["instances"]


def with_replicate_cost_schema(host, card, schema, *, suppress_source_costs, seat=None, cast_type_line=None):
    result = deepcopy(dict(schema))
    try:
        specs = () if suppress_source_costs else compiled_replicate_specs(
            host, card, seat=seat, cast_type_line=cast_type_line)
    except ValueError:
        return None
    if REPLICATE_FIELD in result:
        return None
    if specs:
        result[REPLICATE_FIELD] = (specs[0].to_dict() if len(specs) == 1
                                   else _bundle(spec.to_dict() for spec in specs))
    return result


def expand_replicate_costs(options, schema, *, response=None, hint=False):
    if any(REPLICATE_FIELD in base for base in options):
        raise ValueError("Replicate payment must originate in the count expansion")
    if any(not isinstance(key, str) or (
            key.startswith(REPLICATE_COUNT_FIELD) and key != REPLICATE_COUNT_FIELD
            and not key.startswith(REPLICATE_COUNT_FIELD + "_")) for key in response or {}):
        return []
    if REPLICATE_FIELD in (response or {}):
        return []
    rows = _instances(schema.get(REPLICATE_FIELD))
    if rows is not None:
        specs = _unique_instances([FixedManaReplicateSpec.from_dict(row) for row in rows])
        if len(specs) < 2:
            raise ValueError("Use the original singleton Replicate schema")
        return _expand_instances(options, specs, response or {}, hint)
    if any(key.startswith(REPLICATE_COUNT_FIELD + "_") for key in response or {}):
        return []
    return expand_repeated_mana_costs(options, schema, spec_type=FixedManaReplicateSpec,
        field=REPLICATE_FIELD, count_field=REPLICATE_COUNT_FIELD, label='Replicate', suffix_name='replicate',
        response=response, hint=hint)


def _expand_instances(options, specs, response, hint):
    # One quote per possible first paid component keeps hints linear in
    # option count. Later instances are optional, each with its own price.
    fields = [f"{REPLICATE_COUNT_FIELD}_{index + 1}" for index in range(len(specs))]
    supplied = {k for k in response if k == REPLICATE_COUNT_FIELD or k.startswith(REPLICATE_COUNT_FIELD + "_")}
    if not supplied.issubset(fields) or any(
        type(response[k]) is not int or response[k] < 0 for k in supplied
    ):
        return []
    counts = [response.get(field, 0) for field in fields]
    selected = response.get("cost_option")
    explicit = bool(supplied) and not hint
    if explicit and not any(counts):
        return options if not selected or any(base["id"] == selected for base in options) else []
    result = [] if explicit else list(options)
    for index, spec in enumerate(specs):
        if explicit and (not counts[index] or any(counts[:index])):
            continue
        quantities = counts if explicit else [int(i == index) for i in range(len(specs))]
        for base in options:
            # Delegate every component to the same fixed-vector expansion as v1.
            option = base
            facts = []
            for i in range(index, len(specs)):
                if quantities[i]:
                    option, = expand_repeated_mana_costs([option], {REPLICATE_FIELD: specs[i].to_dict()},
                        spec_type=FixedManaReplicateSpec, field=REPLICATE_FIELD, count_field=fields[i],
                        label="Replicate", suffix_name="replicate", response={fields[i]: quantities[i]})
                    facts.append(option.pop(REPLICATE_FIELD))
                    if i == index:
                        quote_id = option["id"]
                option["choice_schema"][fields[i]] = {
                    "type": "integer", "label": f"Replicate {i + 1} payments",
                    "minimum": int(i == index), "default": int(i == index), "required": i == index,
                }
            option["id"] = quote_id
            option["label"] = f"{base.get('label') or 'Cast'} with Replicate {index + 1}"
            option[REPLICATE_FIELD] = _bundle(facts)
            if not explicit or not selected or selected == quote_id:
                result.append(option)
    return result


def replicate_cast_context(option):
    if REPLICATE_FIELD not in option:
        return {}
    value = option[REPLICATE_FIELD]
    rows = _instances(value)
    if rows is None:
        return {REPLICATE_FIELD: validate_replicate_fact(value)}
    facts = [validate_replicate_fact(row) for row in rows]
    if len({fact["instance_id"] for fact in facts}) != len(facts):
        raise ValueError("Duplicate Replicate payment")
    return {REPLICATE_FIELD: _bundle(facts)}


def validate_replicate_commit(host, card, option, *, seat=None, cast_type_line=None):
    value = replicate_cast_context(option).get(REPLICATE_FIELD)
    # Spell contexts lack a quote id. Options bind the first selected
    # instance, even if the submitted bundle also pays later siblings.
    pieces = [part for part in str(option.get("id", "")).split("+")
              if part.startswith("replicate:")]
    if value is None:
        if pieces:
            raise ValueError("Replicate declaration lost its payment")
        return ()
    specs = compiled_replicate_specs(host, card, seat=seat, cast_type_line=cast_type_line)
    rows = _instances(value)
    if (rows is None) != (len(specs) == 1):
        raise ValueError("Replicate source multiplicity changed")
    remaining = iter(specs)
    matched = []
    for fact in rows or (value,):
        spec = next((s for s in remaining if s.instance_id == fact["instance_id"]), None)
        if spec is None or fact != spec.payment_fact(fact["count"]):
            raise ValueError("Replicate contract changed before commitment")
        matched.append((spec, fact))
    if "id" in option and pieces != ["replicate:" + matched[0][0].instance_id]:
        raise ValueError("Replicate declaration changed its first paid instance")
    return tuple(matched)
