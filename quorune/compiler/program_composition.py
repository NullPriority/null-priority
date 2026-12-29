from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from typing import Any, Callable, Iterable, Mapping, Sequence

from ..card_programs.admission import (
    CARD_PROGRAM_ADMISSION_FIELD,
    CompleteCardProgramAdmission,
    descriptor_requires_complete_card_program,
)
from ..carddb import CardRecord
from ..stack_resolution_authority_model import INTRINSIC_EMPTY_SPELL_ADMISSION
from ..rules.capabilities import CapabilityRegistry
from ..rules.spell_self_exile import terminal_spell_move
from ..semantics import SemanticProgram
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..target_clause_binding import (
    scope_clause_target as _scope_component_target,
    scope_clause_effect as _scoped_component_effect,
    clause_target_roles_are_exact as _component_target_roles_are_exact,
)
from .intrinsic_counter_nodes import intrinsic_empty_spell_admission


COMPOSED_SPELL_EFFECT_SEQUENCE = "composed-spell-effect-sequence-v1"
DISTINCT_CLAUSE_TARGET_COVERAGE = 'target_group_distinct_previous_clause'
_SPAN_START_FIELD = "start"


@dataclass(frozen=True, slots=True)
class _EffectComponentView:
    active_zone: str
    capability_dependencies: list[str]
    cost_schema: dict[str, Any] | None
    coverage: list[str]
    effects: list[dict[str, Any]]
    event: str
    event_condition: dict[str, Any] | None
    provenance: dict[str, str]
    target_schema: dict[str, Any] | None
    handlers: tuple[Mapping[str, Any], ...] = ()


def _copy_mapping(value: Any) -> dict[str, Any] | None:
    return dict(value) if value is not None else None


def _resolution_destination(node, mechanics):
    terminal_move = terminal_spell_move(mechanics)
    if terminal_move is not None:
        return terminal_move.destination
    from ..rules.linked_graveyard_aura import LINKED_GRAVEYARD_AURA_SPELL_TEMPLATE

    if ("fixed-permanent-additional-cost-declaration" in node.runtime_coverage
            or node.template_id == LINKED_GRAVEYARD_AURA_SPELL_TEMPLATE):
        return "battlefield"
    return "graveyard" if node.kind in {"spell_ability", "spell_variant"} else None


def _ordered_unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _fixed_public_single_target_schema(schema: Mapping[str, Any]) -> bool:
    from ..rules.permanent_predicate_capability_shapes import direct_permanent_target_schema_is_closed
    if type(schema.get('count')) is not int or schema.get('count') != 1:
        return False
    if direct_permanent_target_schema_is_closed(schema):
        return True
    if schema.get('zones') == ['player'] and schema.get('categories') == ['player']:
        return set(schema) <= {'zones','categories','count','player_relation'} and schema.get('player_relation','any') in {'any','you','opponent'}
    if schema.get('zones') == ['stack'] and schema.get('categories') == ['spell']:
        from ..rules.node_capability_shapes import fixed_stack_counter_target_schema_is_closed
        return fixed_stack_counter_target_schema_is_closed(schema)
    return False


def _bounded_public_target_set_schema(schema: Mapping[str, Any]) -> bool:
    if schema.get('zones') != ['battlefield'] or schema.get('categories') != ['permanent'] or schema.get('types_any') != ['creature']:
        return False
    if set(schema) - {'zones','categories','types_any','up_to','min','max','support_source_context','source_exclusion','controller_relation'}:
        return False
    if schema.get('controller_relation', 'any') not in ('any', 'you', 'opponent'):
        return False
    if 'up_to' in schema:
        if {'min','max'}&set(schema):return False
        count=schema['up_to']
    else:
        if type(schema.get('min')) is not int or schema['min']!=0:return False
        count=schema.get('max')
    if type(count) is not int or not 1 <= count <= 5:
        return False
    context = schema.get('support_source_context')
    if context not in {None,'spell'} or 'source_exclusion' in schema:
        return False
    return True


def _independent_public_pair(schemas: Sequence[Mapping[str, Any]]) -> bool:
    from ..rules.damage_capability_shapes import _FIXED_DAMAGE_TARGET_SCHEMAS
    from ..rules.graveyard_card_targets import GraveyardCardTargetKind, OwnGraveyardCardTargetSpec

    if len(schemas) != 2:
        return False
    first, second = schemas
    if not _fixed_public_single_target_schema(first):
        return False
    if _player_and_optional_bounce(first, second):
        return True
    if first.get("types_any") == ["land"] and first.get("zones") == ["battlefield"] and "up_to" in second:
        return type(second.get("count")) is int and type(second["up_to"]) is int and second == {
            "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
            "count": 2, "up_to": 2,
        }
    if first.get("types_any") == ["creature"] and first.get("zones") == ["battlefield"] and "up_to" in second:
        graveyard = {"zones": ["graveyard"], "categories": ["card"], "up_to": 1}
        return type(second["up_to"]) is int and second in (
            {**graveyard, "owner_relation": "you", "types_any": ["creature"]},
            {**graveyard, "owner_relation": "any", "types_any": ["instant", "sorcery"]},
        )
    if type(second.get("count")) is not int:
        return False
    if first.get("zones") == ["player"]:
        return second == _FIXED_DAMAGE_TARGET_SCHEMAS["any_target"]
    if first.get("zones") != ["battlefield"]:
        return False
    if second == _FIXED_DAMAGE_TARGET_SCHEMAS["opponent_or_planeswalker"]:
        return first.get("types_any") == ["land"]
    return second == OwnGraveyardCardTargetSpec(GraveyardCardTargetKind.PERMANENT_CARD).to_target_schema()


def _player_and_optional_bounce(first, second):
    return (
        first.get("zones") == ["player"] and first.get("player_relation") == "any"
        and type(second.get("up_to")) is int and second == {
            "zones": ["battlefield"], "categories": ["permanent"], "types_none": ["land"], "up_to": 1,
        }
    )


def _composed_target_schema(schemas: Sequence[Mapping[str, Any]], *, distinct: bool=False) -> dict[str, Any] | None:
    if distinct:
        if len(schemas) != 2 or not _fixed_public_single_target_schema(schemas[0]):
            return None
        if not _fixed_public_single_target_schema(schemas[1]) and not (
            schemas[0].get("types_any") == ["creature"] and schemas[0].get("zones") == ["battlefield"]
            and _bounded_public_target_set_schema(schemas[1]) and schemas[1].get("up_to") == 1
        ):
            return None
    if not schemas:
        return None
    if len(schemas) == 1:
        return dict(schemas[0])
    if not _independent_public_pair(schemas) and (len(schemas) > 4 or any(not (
        _fixed_public_single_target_schema(schema) or _bounded_public_target_set_schema(schema)
    ) for schema in schemas)):
        return None
    from ..targets import target_plan
    bounds=[target_plan(schema).groups[0] for schema in schemas]
    return {'groups': [{**{k:v for k,v in schema.items() if k not in {'count','up_to','min','max'}},
        'id': 'clause_' + str(index), 'min': group.min_targets, 'max': group.max_targets}
        for index,(schema,group) in enumerate(zip(schemas,bounds,strict=True))],
        **({'globally_distinct':True} if distinct else {})}


def _quoted_demon_death_node(parent):
    """Lower the quoted mandatory death instruction before the registry is frozen."""
    from .ir_model import OracleNode, SourceSpan
    from ..semantic_runtime.draw_library_01_runtime import (
        CLAVILENO_DEATH_RUNTIME_DEPS, CLAVILENO_DEATH_TEXT, demon_death_instruction,
    )

    offset = parent.text.index(CLAVILENO_DEATH_TEXT)
    start = parent.span.start + offset
    return OracleNode(
        node_id=parent.node_id + ":quoted-ability:1", kind="granted_triggered_ability",
        text=CLAVILENO_DEATH_TEXT, span=SourceSpan(start, start + len(CLAVILENO_DEATH_TEXT), parent.span.line),
        active_zone="battlefield", event="creature.dies",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        lowerable=True, exact=True, template_id="granted-demon-dies-draw-token-v1",
        effects=(demon_death_instruction(),), mechanics=("cr-603-handling-triggered-abilities",),
        capability_dependencies=tuple(sorted(CLAVILENO_DEATH_RUNTIME_DEPS)),
    )


def _fixed_token_ability_children(parent, capability_registry, capability_profile):
    """Resolve only the quoted abilities of the exact fixed-token recipes."""
    from dataclasses import replace
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .ir_model import OracleNode, SourceSpan

    def quote(text):
        start = parent.span.start + parent.text.index(text)
        return SourceSpan(start, start + len(text), parent.span.line)

    if parent.template_id == "p2-b2-18-girl-chapter-1-human-noble-v1":
        from .vanishing_nodes import vanishing_lifecycle_nodes

        text = "vanishing 3"
        lifecycle = vanishing_lifecycle_nodes(
            node_id=parent.node_id, line=text, span=quote(text), residuals=[],
            capability_registry=capability_registry, capability_profile=capability_profile,
        )
        return tuple(replace(child, kind="granted_triggered_ability",
                             node_id=f"{parent.node_id}:token-ability:{index}")
                     for index, child in enumerate(lifecycle, 1))
    if parent.template_id == "p2-b2-18-girl-chapter-2-horse-horsemanship-v1":
        from ..semantic_runtime.tokens_counters_girl_master_runtime import GIRL_HORSE_TEXT, girl_horse_static_descriptor

        text, handler = GIRL_HORSE_TEXT, girl_horse_static_descriptor()
        capabilities = ("combat.block.horsemanship", "continuous.ability.fixed_query_keyword_grant")
    elif parent.template_id == "p2-b3-01-the-rani-mark-token-v1":
        from ..semantic_runtime.combat_triggers_06_runtime import mark_static_descriptor

        text, handler = "Enchanted creature gets +2/+2 and is goaded.", mark_static_descriptor()
        capabilities = ("continuous.attached.fixed_characteristics",)
    else:
        return ()
    return (OracleNode(
        node_id=parent.node_id + ":token-static:1", kind="granted_static_ability",
        text=text, span=quote(text), active_zone="battlefield", event="characteristics.evaluate",
        lowerable=True, exact=True, template_id=parent.template_id + "-token-static",
        handlers=(handler,), capability_dependencies=capabilities,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
    ),)


def generated_node_groups(
    face: Any,
    *,
    ability_id_for: Callable[[Any], str | None],
    capability_registry=None, capability_profile="commander_review",
) -> tuple[tuple[Any, ...], ...]:
    """Group source nodes that describe one physical spell ability."""

    groups: list[list[Any]] = []
    spell_groups: dict[str, list[Any]] = {}
    for node in face.nodes:
        ability_id = ability_id_for(node)
        if node.kind == "spell_ability" and ability_id is not None:
            group = spell_groups.get(ability_id)
            if group is None:
                group = []
                spell_groups[ability_id] = group
                groups.append(group)
            group.append(node)
        else:
            groups.append([node])
            if (node.template_id == "p2-b2-08-clavileno-attack-bless-vampire-v1"
                    and node.exact and node.lowerable and not node.residual_ids):
                groups.append([_quoted_demon_death_node(node)])
            if (node.template_id in {
                    "p2-b2-18-girl-chapter-1-human-noble-v1", "p2-b2-18-girl-chapter-2-horse-horsemanship-v1",
                    "p2-b3-01-the-rani-mark-token-v1",
            } and node.exact and node.lowerable and not node.residual_ids):
                groups.extend([child] for child in _fixed_token_ability_children(
                    node, capability_registry, capability_profile,
                ))
    return tuple(tuple(group) for group in groups)


def _component_program_is_closed(component,recognizers):
    from .nonleaf_effect_closure import nonleaf_effect_program_is_closed
    return nonleaf_effect_program_is_closed(component) or any(recognizer(component) for recognizer in recognizers)


def is_closed_composed_spell_effect_program(
    program: SemanticProgram,
    *,
    component_recognizers: Sequence[Callable[[Any], bool]],
) -> bool:
    """Validate a printed-order sequence of independently closed clauses."""

    if str(program.provenance.get("template_id") or "") != (
        COMPOSED_SPELL_EFFECT_SEQUENCE
    ):
        return False
    if uses_commander_return_sequence(program) and not _commander_return_components_are_exact(program):
        return False
    components = program.provenance.get("components")
    if not isinstance(components, list) or len(components) < 2:
        return False
    expected_fields = {
        "capability_dependencies",
        "cost_schema",
        "coverage",
        "effect_count",
        "event_condition",
        "source_span",
        "target_schema",
        "template_id",
    }
    offset = 0
    target_offset = 0
    multi_target = sum(isinstance(c, Mapping) and c.get("target_schema") is not None for c in components) > 1
    dependencies: set[str] = set()
    cost_schemas: list[dict[str, Any]] = []
    event_conditions: list[dict[str, Any]] = []
    target_schemas: list[dict[str, Any]] = []
    previous_end = -1
    source_spans = program.provenance.get("source_spans")
    if (
        not isinstance(source_spans, list)
        or len(source_spans) != len(components)
    ):
        return False
    component_spans: list[dict[str, int]] = []
    distinct_roles=[]
    for component in components:
        if (
            not isinstance(component, Mapping)
            or set(component) != expected_fields
        ):
            return False
        template_id = str(component.get("template_id") or "")
        effect_count = component.get("effect_count")
        source_span = component.get("source_span")
        coverage = component.get("coverage")
        component_dependencies = component.get("capability_dependencies")
        cost_schema = component.get("cost_schema")
        event_condition = component.get("event_condition")
        target_schema = component.get("target_schema")
        if (
            not template_id
            or template_id == COMPOSED_SPELL_EFFECT_SEQUENCE
            or type(effect_count) is not int
            or effect_count <= 0
            or not isinstance(source_span, Mapping)
            or set(source_span) != {"end", "line", _SPAN_START_FIELD}
            or any(type(source_span[field]) is not int for field in source_span)
            or source_span[_SPAN_START_FIELD] < previous_end
            or source_span["end"] <= source_span[_SPAN_START_FIELD]
            or source_span["line"] < 1
            or not isinstance(coverage, list)
            or any(not isinstance(value, str) or not value for value in coverage)
            or not isinstance(component_dependencies, list)
            or any(
                not isinstance(value, str) or not value
                for value in component_dependencies
            )
            or component_dependencies != sorted(set(component_dependencies))
            or (
                cost_schema is not None
                and not isinstance(cost_schema, Mapping)
            )
            or (
                event_condition is not None
                and not isinstance(event_condition, Mapping)
            )
            or (
                target_schema is not None
                and not isinstance(target_schema, Mapping)
            )
        ):
            return False
        previous_end = source_span["end"]
        component_spans.append(dict(source_span))
        end = offset + effect_count
        if end > len(program.effects):
            return False
        if cost_schema is not None:
            cost_schemas.append(dict(cost_schema))
        if event_condition is not None:
            event_conditions.append(dict(event_condition))
        if target_schema is not None:
            target_schemas.append(dict(target_schema))
            if DISTINCT_CLAUSE_TARGET_COVERAGE in coverage:distinct_roles.append(len(target_schemas)-1)
        elif DISTINCT_CLAUSE_TARGET_COVERAGE in coverage:return False
        if multi_target and target_schema is not None and not _component_target_roles_are_exact(program.effects[offset:end], target_offset):
            return False
        component_shape = _EffectComponentView(
            active_zone=program.active_zone,
            capability_dependencies=list(component_dependencies),
            cost_schema=(
                dict(cost_schema) if cost_schema is not None else None
            ),
            coverage=list(coverage),
            effects=[_scoped_component_effect(effect, target_offset, restore=True) if multi_target and target_schema is not None
                else dict(effect) for effect in program.effects[offset:end]],
            event=program.event,
            event_condition=(
                dict(event_condition)
                if event_condition is not None
                else None
            ),
            provenance={"template_id": template_id},
            target_schema=(
                dict(target_schema) if target_schema is not None else None
            ),
        )
        if not _component_program_is_closed(component_shape,component_recognizers):
            return False
        dependencies.update(component_dependencies)
        if target_schema is not None:
            target_offset += 1
        offset = end
    expected_source_span = {
        _SPAN_START_FIELD: component_spans[0][_SPAN_START_FIELD],
        "end": component_spans[-1]["end"],
        "line": component_spans[0]["line"],
    }
    return bool(
        offset == len(program.effects)
        and source_spans == component_spans
        and program.provenance.get("source_span") == expected_source_span
        and len(cost_schemas) <= 1
        and (cost_schemas[0] if cost_schemas else None)
        == program.cost_schema
        and len(event_conditions) <= 1
        and (event_conditions[0] if event_conditions else None)
        == program.event_condition
        and (not distinct_roles or distinct_roles==[1] and len(target_schemas)==2)
        and (not multi_target or _composed_target_schema(target_schemas,distinct=bool(distinct_roles)) is not None)
        and _composed_target_schema(target_schemas,distinct=bool(distinct_roles)) == program.target_schema
        and sorted(dependencies) == sorted(program.capability_dependencies)
    )


def composed_spell_family_runtime_dependencies(program, *, capability, mechanic):
    """Respect validated component scopes before inferring a shared family."""
    provenance=getattr(program,'provenance',None)
    if not isinstance(provenance,Mapping) or provenance.get('template_id') != COMPOSED_SPELL_EFFECT_SEQUENCE:
        return None
    from .program_generation import _closed_effect_recognizers
    if not is_closed_composed_spell_effect_program(program,
            component_recognizers=_closed_effect_recognizers()):
        raise ValueError('Composed effect scopes lack their exact component owners and target roles')
    if mechanic in program.coverage and capability not in program.capability_dependencies:
        raise ValueError('Composed effect scope lost its required family owner')
    return (capability,) if capability in program.capability_dependencies else ()


def _validated_group_identity(
    nodes: tuple[Any, ...],
    *,
    trust_level: str,
    ability_id_for: Callable[[Any], str | None],
    is_static_declaration: Callable[[Any], bool],
    is_independently_exact: Callable[[Any], bool],
) -> tuple[Any, bool, str] | None:
    if not nodes:
        return None
    first = nodes[0]
    composed_spell = len(nodes) > 1
    if composed_spell and any(node.kind != "spell_ability" for node in nodes):
        return None
    if trust_level == "trusted" and any(
        not is_independently_exact(node) for node in nodes
    ):
        return None
    def has_effect_payload(node: Any) -> bool:
        if node.effects:
            return True
        schema = node.target_schema
        modes = schema.get("modes") if isinstance(schema, Mapping) else None
        return bool(
            isinstance(modes, Mapping)
            and all(
                isinstance(definition, Mapping)
                and bool(definition.get("effects"))
                for definition in modes.values()
            )
        )

    if any(
        not node.lowerable
        or (
            not has_effect_payload(node)
            and not is_static_declaration(node)
            and not node.handlers
        )
        for node in nodes
    ):
        return None
    ability_id = ability_id_for(first)
    if ability_id is None or any(
        ability_id_for(node) != ability_id for node in nodes
    ):
        return None
    from .cipher_nodes import composed_spell_handlers_are_closed

    if composed_spell and (
        not composed_spell_handlers_are_closed(nodes)
        or len({node.active_zone for node in nodes}) != 1
        or len({node.event for node in nodes}) != 1
        or (sum(node.target_schema is not None for node in nodes) > 1 and _composed_target_schema(
            [node.target_schema for node in nodes if node.target_schema is not None],
            distinct=any(DISTINCT_CLAUSE_TARGET_COVERAGE in node.runtime_coverage for node in nodes)) is None)
        or sum(node.cost is not None for node in nodes) > 1
        or sum(node.event_condition is not None for node in nodes) > 1
    ):
        return None
    return first, composed_spell, ability_id


_COMMAND_RETURN = "Target player returns each commander they control from the battlefield to the command zone."
_COMMAND_TEXT = _COMMAND_RETURN + "\nDraw a card."
_COMMAND_ORACLE_HASH = sha256(_COMMAND_TEXT.encode("utf8")).hexdigest()
_COMMAND_DRAW = {"op": "draw", "player": "$controller", "count": 1, "private": True}


def _commander_return_source(record, face):
    from ..public_zone_moves import target_player_commander_return_spec
    from ..replacement.immutable import immutable_fingerprint
    from .descriptor_template_common import player_target_schema

    if (record.layout != "normal" or record.faces or record.type_line != "Instant"
            or record.mana_cost != "{2}{U}" or record.mana_value != 3
            or tuple(record.colors) != ("U",) or tuple(record.color_identity) != ("U",)
            or record.oracle_text != _COMMAND_TEXT or face.oracle_text != _COMMAND_TEXT
            or face.face_id != "front" or len(face.nodes) != 2 or not face.exact):
        return False
    movement, draw = face.nodes
    spec = target_player_commander_return_spec()
    expected = {"op": "move_public_zone_set", "source": "$source", "set": spec.to_dict()}
    return (
        all(n.kind == "spell_ability" and n.lowerable and n.exact and not n.residual_ids
            and (n.active_zone, n.event) == ("stack", "resolve")
            and not n.handlers and n.event_condition is None and n.cost is None and n.trigger_limit is None
            and n.text == _COMMAND_TEXT[n.span.start:n.span.end] for n in face.nodes)
        and (movement.span.start, movement.span.end, movement.span.line) == (0, len(_COMMAND_RETURN), 1)
        and (draw.span.start, draw.span.end, draw.span.line) == (len(_COMMAND_RETURN) + 1, len(_COMMAND_TEXT), 2)
        and movement.template_id == f"move-fixed-public-set-{spec.fingerprint[:16]}-v1"
        and immutable_fingerprint(movement.effects) == immutable_fingerprint((expected,))
        and immutable_fingerprint(movement.target_schema) == immutable_fingerprint(player_target_schema())
        and draw.template_id == "draw-controller-v1" and draw.target_schema is None
        and immutable_fingerprint(draw.effects) == immutable_fingerprint((_COMMAND_DRAW,))
    )


def require_commander_return_sequence(record, faces):
    """Keep the mandatory return and subsequent draw on one fully supported source."""
    if _COMMAND_RETURN not in (record.oracle_text or "") and not any(
        "return-to-command-zone" in node.mechanics for face in faces for node in face.nodes
    ):
        return faces
    if len(faces) == 1 and _commander_return_source(record, faces[0]):
        return faces
    from .ir_model import SourceSpan, append_residual

    result = []
    for face in faces:
        pending = list(face.residuals)
        rid = append_residual(
            pending, kind="dependency_contract", text=face.oracle_text,
            span=SourceSpan(0, len(face.oracle_text), 1),
            reason="Commander return requires its complete targeted instant and following controller draw",
            blockers=("mechanic:incomplete-commander-return-sequence",),
        )
        nodes = tuple(replace(n, lowerable=False, exact=False, residual_ids=(*n.residual_ids, rid))
                      for n in face.nodes)
        result.append(replace(face, nodes=nodes, residuals=tuple(pending)))
    return tuple(result)


def uses_commander_return_sequence(program):
    """An omitted movement must not turn the original spell into an independent draw."""
    from ..public_zone_moves import TARGET_PLAYER_COMMANDER_RETURN_CAPABILITY, TARGET_PLAYER_COMMANDER_RETURN_VERSION

    source = getattr(program, "provenance", None) or {}
    if not isinstance(source, Mapping):
        source = {}
    if (TARGET_PLAYER_COMMANDER_RETURN_CAPABILITY in program.capability_dependencies
            or "return-to-command-zone" in program.coverage
            or source.get("source_oracle_hash") == _COMMAND_ORACLE_HASH):
        return True
    if any(isinstance(item, Mapping) and TARGET_PLAYER_COMMANDER_RETURN_CAPABILITY in
           (item.get("capability_dependencies") or ()) for item in source.get("components") or ()):
        return True
    return any(row.get("op") == "move_public_zone_set" and isinstance(row.get("set"), Mapping)
               and (row["set"].get("schema_version") == TARGET_PLAYER_COMMANDER_RETURN_VERSION
                    or row["set"].get("destination") == "command") for row in program.effects if isinstance(row, Mapping))


def _commander_return_components_are_exact(program):
    """Require both source spans, full-card admission and the exact ordered payload."""
    from ..card_programs.admission import program_has_declared_complete_source_admission
    from ..public_zone_moves import target_player_commander_return_spec
    from ..replacement.immutable import immutable_fingerprint
    from ..rules.public_zone_move_capability_shapes import public_zone_move_set_payload_dependencies
    from .descriptor_template_common import player_target_schema

    source = program.provenance
    if (not isinstance(source, Mapping) or source.get("template_id") != COMPOSED_SPELL_EFFECT_SEQUENCE
            or source.get("face_id") != "front" or program.ability_id != "spell:front"
            or source.get("source_oracle_hash") != _COMMAND_ORACLE_HASH
            or not program_has_declared_complete_source_admission(program)
            or (program.event, program.active_zone, program.destination) != ("resolve", "stack", "graveyard")
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or program.event_condition is not None
            or (program.trust_level, program.requires_arbiter) not in (("trusted", False), ("provisional", True))):
        return False
    spec = target_player_commander_return_spec()
    expected = {"op": "move_public_zone_set", "source": "$source", "set": spec.to_dict()}
    target = player_target_schema()
    move = sorted({*public_zone_move_set_payload_dependencies(expected), "target.revalidate_resolution"})
    draw = ["zone.draw.library_to_hand"]
    spans = [{"start": 0, "end": len(_COMMAND_RETURN), "line": 1},
             {"start": len(_COMMAND_RETURN) + 1, "end": len(_COMMAND_TEXT), "line": 2}]
    components = source.get("components")
    if not isinstance(components, list) or len(components) != 2:
        return False
    for part, template, schema, deps, span in (
        (components[0], f"move-fixed-public-set-{spec.fingerprint[:16]}-v1", target, move, spans[0]),
        (components[1], "draw-controller-v1", None, draw, spans[1]),
    ):
        if (not isinstance(part, Mapping) or part.get("template_id") != template
                or type(part.get("effect_count")) is not int or part["effect_count"] != 1
                or part.get("capability_dependencies") != deps
                or immutable_fingerprint(part.get("source_span")) != immutable_fingerprint(span)
                or immutable_fingerprint(part.get("target_schema")) != immutable_fingerprint(schema)):
            return False
    if (immutable_fingerprint(program.effects) != immutable_fingerprint([expected, _COMMAND_DRAW])
            or immutable_fingerprint(program.target_schema) != immutable_fingerprint(target)
            or sorted(program.capability_dependencies) != sorted(move + draw)
            or immutable_fingerprint(source.get("source_spans")) != immutable_fingerprint(spans)
            or immutable_fingerprint(source.get("source_span")) != immutable_fingerprint(
                {"start": 0, "end": len(_COMMAND_TEXT), "line": 1})):
        return False
    return True


def commander_return_sequence_is_closed(program):
    from .program_generation import _closed_effect_recognizers

    if program.requires_arbiter or program.trust_level != "trusted":
        return False
    return uses_commander_return_sequence(program) and is_closed_composed_spell_effect_program(
        program, component_recognizers=_closed_effect_recognizers(),
    )


def _source_admission_context(nodes, ir):
    """Read the source requirements shared by complete program producers."""
    from ..stack_spell_copy_model import STACK_SPELL_COPY_MECHANIC
    copy_requires_complete_source = any(STACK_SPELL_COPY_MECHANIC in node.mechanics
        or 'stack.copy.fixed_qualified_target' in node.capability_dependencies for node in nodes)
    from ..face_up_effect_model import FACE_UP_EFFECT_MECHANIC
    face_up_requires_complete_source = any(FACE_UP_EFFECT_MECHANIC in node.mechanics for node in nodes)
    from ..spell_text_variants import SpellTextVariantKind
    from ..rules.fuse_model import FUSE_HANDLER
    fuse_source = next((h['fuse'] for f in ir.faces for n in f.nodes for h in n.handlers if h.get('handler_id')==FUSE_HANDLER),None)
    text_variant_requires_complete_source = fuse_source is not None or any(kind.boundary in node.runtime_coverage for node in nodes for kind in SpellTextVariantKind)
    from ..preparation_model import PREPARATION_RESULT_MECHANIC
    preparation_requires_complete_source = any(PREPARATION_RESULT_MECHANIC in node.mechanics for node in nodes)
    from ..rules.graveyard_self_return import GRAVEYARD_SELF_ENTRY_MECHANIC
    graveyard_entry_requires_complete_source = any(GRAVEYARD_SELF_ENTRY_MECHANIC in node.mechanics for node in nodes)
    from ..paid_alternative_cast_model import PAID_ALTERNATIVE_CAST_MECHANIC
    paid_alternative_requires_complete_source=any(PAID_ALTERNATIVE_CAST_MECHANIC in node.mechanics for node in nodes)
    from ..source_entry_cast_information import PAID_WHITE_ENTRY_TARGET_MECHANIC
    paid_white_requires_complete_source = any(PAID_WHITE_ENTRY_TARGET_MECHANIC in node.mechanics for node in nodes)
    from ..stack_target_change_model import POWER_ADJUSTED_RETARGET_ROLL, STACK_TARGET_CHANGE_FIELDS, is_stack_target_change_payment
    stack_change_requires_complete_source = any(
        POWER_ADJUSTED_RETARGET_ROLL in effect or STACK_TARGET_CHANGE_FIELDS.intersection(effect)
        or is_stack_target_change_payment(effect)
        for node in nodes for effect in node.effects
    )
    from ..target_combat_damage_multiplier_model import turn_multiplier_instruction
    turn_multiplier_requires_complete_source = any(
        effect == turn_multiplier_instruction() for node in nodes for effect in node.effects
    )
    from ..cast_origin_replacement import CAST_REPLACEMENT_VERSIONS
    cast_replacement_requires_complete_source = any(
        effect.get("op") == "apply_if_public_condition"
        and effect.get("schema_version") in CAST_REPLACEMENT_VERSIONS
        for node in nodes for effect in node.effects
    )
    from ..rules.discarded_card_exile import uses_discarded_card_exile
    discard_exile_requires_complete_source = any(
        uses_discarded_card_exile(effect) for node in nodes for effect in node.effects
    )
    from ..rules.enchanted_departure_return import ENCHANTED_DEPARTURE_RETURN_MECHANIC
    from ..rules.attached_death_reattachment import MECHANIC as REATTACHMENT_MECHANIC

    attached_departure_requires_complete_source = any(
        set(node.mechanics).intersection((ENCHANTED_DEPARTURE_RETURN_MECHANIC, REATTACHMENT_MECHANIC))
        for node in nodes
    )
    from ..cast_event_amounts import CAST_LOCKED_TEMPLATE, cast_locked_node_dependencies

    cast_locked = any(node.template_id == CAST_LOCKED_TEMPLATE and cast_locked_node_dependencies(
        effects=node.effects, target_schema=node.target_schema, mechanic_ids=node.mechanics,
    ) for node in nodes)
    from ..rules.prowl_paid_etb import MECHANIC as PROWL_PAID_ETB_MECHANIC
    prowl_paid_etb_requires_complete_source = any(PROWL_PAID_ETB_MECHANIC in node.mechanics for node in nodes)
    commander_return = any("return-to-command-zone" in n.mechanics for n in nodes)
    requires_declared_source = (commander_return or face_up_requires_complete_source or copy_requires_complete_source or cast_locked
                                or discard_exile_requires_complete_source
                                or attached_departure_requires_complete_source
                                or cast_replacement_requires_complete_source
                                or turn_multiplier_requires_complete_source
                                or stack_change_requires_complete_source
                                or text_variant_requires_complete_source or preparation_requires_complete_source
                                or graveyard_entry_requires_complete_source or paid_alternative_requires_complete_source
                                or paid_white_requires_complete_source
                                or prowl_paid_etb_requires_complete_source)
    return fuse_source, requires_declared_source


def _node_group_provenance(
    *,
    face: Any,
    nodes: tuple[Any, ...],
    ir: Any,
    rulings_hash: str,
    authored_by: str,
    trust_level: str,
    capability_closure: Any,
    composed_spell: bool,
) -> dict[str, Any]:
    source_spans = [asdict(node.span) for node in nodes]
    source_span = (
        {
            _SPAN_START_FIELD: source_spans[0][_SPAN_START_FIELD],
            "end": source_spans[-1]["end"],
            "line": source_spans[0]["line"],
        }
        if composed_spell
        else source_spans[0]
    )
    template_id = (
        COMPOSED_SPELL_EFFECT_SEQUENCE
        if composed_spell
        else nodes[0].template_id
    )
    if (composed_spell and len(nodes) == 2
            and _player_and_optional_bounce(nodes[0].target_schema or {}, nodes[1].target_schema or {})):
        from ..rules.spell_self_exile import SELF_EXILE

        # The terminal move belongs to the complete spell even when only
        # the final source span contains the printed self-exile instruction.
        if (terminal_spell_move(nodes[0].mechanics) is None
                and terminal_spell_move(nodes[1].mechanics) is SELF_EXILE
                and nodes[1].template_id.startswith(SELF_EXILE.template + "+")):
            template_id = SELF_EXILE.template + "+" + template_id
    components = [
        {
            "capability_dependencies": sorted(
                node.capability_dependencies
            ),
            "coverage": _ordered_unique(
                (*node.runtime_coverage, *node.mechanics)
            ),
            "cost_schema": _copy_mapping(node.cost),
            "effect_count": len(node.effects),
            "event_condition": _copy_mapping(node.event_condition),
            "source_span": asdict(node.span),
            "target_schema": _copy_mapping(node.target_schema),
            "template_id": node.template_id,
        }
        for node in nodes
    ]
    from .permanent_additional_cost_nodes import PERMANENT_ADDITIONAL_COST_COVERAGE
    fuse_source, requires_declared_source = _source_admission_context(nodes, ir)
    requires_complete_card_program = requires_declared_source or any(PERMANENT_ADDITIONAL_COST_COVERAGE in node.runtime_coverage for node in nodes) or any(
        descriptor_requires_complete_card_program(handler)
        for node in nodes
        for handler in node.handlers
    )
    raw_linked_paragraph = (
        None
        if composed_spell
        else getattr(nodes[0], "linked_static_paragraph", None)
    )
    linked_static_paragraph = (
        raw_linked_paragraph
        if type(raw_linked_paragraph) is str
        and bool(raw_linked_paragraph.strip())
        and raw_linked_paragraph == raw_linked_paragraph.strip()
        else None
    )
    return {
        "source_oracle_hash": ir.oracle_hash,
        **({'fuse_source': fuse_source} if fuse_source is not None else {}),
        **({'requires_complete_card_program': True} if requires_declared_source else {}),
        **(
            {"linked_static_paragraph": linked_static_paragraph}
            if linked_static_paragraph is not None
            else {}
        ),
        "source_rulings_hash": rulings_hash,
        "authored_by": authored_by,
        "review_status": (
            "capability_closure_verified"
            if trust_level == "trusted"
            and capability_closure is not None
            and capability_closure.trusted
            else (
                "legacy_dependency_verified"
                if trust_level == "trusted"
                else "generated_review_required"
            )
        ),
        "template_id": template_id,
        "face_id": face.face_id,
        "source_span": source_span,
        "semantic_hash": ir.semantic_hash,
        "dependency_trust": (
            "capability_closure_verified"
            if capability_closure is not None
            and capability_closure.trusted
            else (
                "pending_mechanic_contracts"
                if trust_level != "trusted"
                else "verified"
            )
        ),
        **(
            {
                CARD_PROGRAM_ADMISSION_FIELD: (
                    CompleteCardProgramAdmission.from_oracle_ir(ir).to_dict()
                )
            }
            if requires_complete_card_program
            else {}
        ),
        **(
            {"source_spans": source_spans, "components": components}
            if composed_spell
            else {}
        ),
        **(
            {
                "capability_registry_fingerprint": (
                    capability_closure.registry_fingerprint
                ),
                "capability_closure_fingerprint": (
                    capability_closure.fingerprint
                ),
                "capability_profile": capability_closure.profile,
            }
            if capability_closure is not None
            else {}
        ),
    }


def program_from_generated_node_group(
    *,
    record: CardRecord,
    face: Any,
    nodes: tuple[Any, ...],
    ir: Any,
    rulings_hash: str,
    authored_by: str,
    trust_level: str,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    ability_id_for: Callable[[Any], str | None],
    is_static_declaration: Callable[[Any], bool],
    is_independently_exact: Callable[[Any], bool],
    represented_mechanics_for: Callable[[Any], Iterable[str]],
    generated_coverage: Callable[..., str],
) -> SemanticProgram | None:
    """Lower one source-ordered node group without losing sibling clauses."""

    identity = _validated_group_identity(
        nodes,
        trust_level=trust_level,
        ability_id_for=ability_id_for,
        is_static_declaration=is_static_declaration,
        is_independently_exact=is_independently_exact,
    )
    if identity is None:
        return None
    first, composed_spell, ability_id = identity
    if any("return-to-command-zone" in node.mechanics for node in nodes):
        if not composed_spell or nodes != face.nodes or not _commander_return_source(record, face):
            return None

    dependencies = (
        _ordered_unique(
            capability
            for node in nodes
            for capability in node.capability_dependencies
        )
        if composed_spell
        else list(first.capability_dependencies)
    )
    capability_closure = (
        capability_registry.closure(
            dependencies,
            profile=capability_profile,
        )
        if capability_registry is not None and dependencies
        else None
    )
    represented_mechanics = _ordered_unique(
        mechanic
        for node in nodes
        for mechanic in represented_mechanics_for(node)
    )
    runtime_handler_declaration = any(node.handlers for node in nodes)
    target_node = next(
        (node for node in nodes if node.target_schema is not None),
        None,
    )
    cost_node = next((node for node in nodes if node.cost is not None), None)
    condition_node = next(
        (node for node in nodes if node.event_condition is not None),
        None,
    )
    target_schemas = [node.target_schema for node in nodes if node.target_schema is not None]
    multi_target = len(target_schemas) > 1
    effects = []
    target_offset = 0
    for node in nodes:
        effects.extend(_scoped_component_effect(effect, target_offset)
            if multi_target and node.target_schema is not None else dict(effect) for effect in node.effects)
        if node.target_schema is not None:
            target_offset += 1
    provenance = _node_group_provenance(
        face=face,
        nodes=nodes,
        ir=ir,
        rulings_hash=rulings_hash,
        authored_by=authored_by,
        trust_level=trust_level,
        capability_closure=capability_closure,
        composed_spell=composed_spell,
    )
    empty_admission = intrinsic_empty_spell_admission(record, ir, first)
    if empty_admission is not None:
        provenance[INTRINSIC_EMPTY_SPELL_ADMISSION] = empty_admission
    if str(first.kind).startswith("granted_"):
        provenance["granted_only"] = True
    program = SemanticProgram(
        key=f"{record.oracle_id}:{ability_id}",
        label=(
            record.name
            if first.kind in {"spell_ability", "spell_variant"}
            else f"{record.name} — {first.text}"
        ),
        effects=effects,
        handlers=[dict(handler) for node in nodes for handler in node.handlers],
        destination=_resolution_destination(first, represented_mechanics),
        requires_arbiter=trust_level != "trusted",
        version=1,
        oracle_id=record.oracle_id,
        ability_id=ability_id,
        active_zone=first.active_zone,
        event=first.event,
        trust_level=trust_level,
        provenance=provenance,
        tests=_ordered_unique(f"oracle_template:{node.template_id}" for node in nodes),
        target_schema=_composed_target_schema(target_schemas,
            distinct=any(DISTINCT_CLAUSE_TARGET_COVERAGE in node.runtime_coverage for node in nodes)),
        cost_schema=(
            _copy_mapping(cost_node.cost) if cost_node is not None else None
        ),
        event_condition=(
            _copy_mapping(condition_node.event_condition)
            if condition_node is not None
            else None
        ),
        trigger_limit=_copy_mapping(first.trigger_limit),
        coverage=_ordered_unique(
            (
                "generated_oracle_ir",
                "static_declaration" if first.event == "combat.declaration.requirement" else generated_coverage(
                    kind=first.kind,
                    runtime_handler=runtime_handler_declaration,
                ),
                *((CURRENT_ABILITY_FRAGMENT_COVERAGE,) if first.kind=='triggered_ability'
                    and first.active_zone=='battlefield' else ()),
                *(
                    coverage
                    for node in nodes
                    for coverage in node.runtime_coverage
                ),
                *represented_mechanics,
            )
        ),
        capability_dependencies=dependencies,
        capability_closure=(
            capability_closure.to_dict()
            if capability_closure is not None
            else None
        ),
    )
    if multi_target:
        from .program_generation import _is_closed_effect_program
        if not _is_closed_effect_program(program):
            return None
    return program


def programs_from_generated_ir(
    *, record: CardRecord, ir: Any, rulings_hash: str, authored_by: str,
    trust_level: str, capability_registry: CapabilityRegistry | None,
    capability_profile: str, generated_ability_id: Callable[..., str | None],
    is_static_declaration: Callable[[Any], bool],
    is_independently_exact: Callable[[Any], bool],
    represented_mechanics_for: Callable[[Any], Iterable[str]],
    generated_coverage: Callable[..., str],
) -> list[SemanticProgram]:
    """Lower all source-ordered groups from the invocation's validated IR."""
    programs = []
    for face in ir.faces:
        ability_id_for = lambda node: generated_ability_id(
            kind=node.kind, face_id=face.face_id, line=node.span.line,
            static_declaration=is_static_declaration(node), node_id=node.node_id,
        )
        for nodes in generated_node_groups(
                face, ability_id_for=ability_id_for, capability_registry=capability_registry,
                capability_profile=capability_profile):
            program = program_from_generated_node_group(
                record=record, face=face, nodes=nodes, ir=ir, rulings_hash=rulings_hash,
                authored_by=authored_by, trust_level=trust_level,
                capability_registry=capability_registry, capability_profile=capability_profile,
                ability_id_for=ability_id_for, is_static_declaration=is_static_declaration,
                is_independently_exact=is_independently_exact,
                represented_mechanics_for=represented_mechanics_for,
                generated_coverage=generated_coverage,
            )
            if program is not None:
                programs.append(program)
    if record.layout in {"transform", "modal_dfc"} and len(ir.faces) > 1:
        from .activated_ability_catalog import qualify_colliding_activation_faces

        programs = qualify_colliding_activation_faces(programs, layout=record.layout)
    from .fuse_programs import with_fused_programs
    return with_fused_programs(programs, capability_registry=capability_registry, capability_profile=capability_profile)


__all__ = [
    "COMPOSED_SPELL_EFFECT_SEQUENCE",
    "generated_node_groups",
    "is_closed_composed_spell_effect_program",
    "program_from_generated_node_group",
    "programs_from_generated_ir",
]
