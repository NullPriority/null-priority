from __future__ import annotations

import copy
from typing import Any, Mapping, Sequence

from .rules.mana_contribution_draw import MANA_CONTRIBUTION_DRAW_OPERATION


FORM_VERSION = 1


def _title(value: str) -> str:
    return value.replace("_", " ").replace("-", " ").strip().title()


def _rows(value: Any) -> list[Mapping[str, Any]]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return []
    return [item for item in value if isinstance(item, Mapping)]


def optional_draw_presentation(context, actors):
    """Preserve the issued terms of group offers, including offers with no draw."""
    accept = any(row.get("id") == "accept" for row in _rows(context.get("options")))
    for action in _rows(context.get("legal_actions")):
        schema = action.get("choice_schema")
        if isinstance(schema, Mapping) and schema.get("field") == "choice":
            accept |= "accept" in (schema.get("legal_values") or ())
    single = context.get("count") == 1 and context.get("drawer") in actors
    simple_draw = single and "previous_choices" not in context and not accept
    return {
        "title": "Draw a card?" if simple_draw else str(context["prompt"]),
        "accept": "Accept" if accept else "Draw",
    }


def present_pilot_replacement_options(context, continuation, *, state, card_db, actor, public_source):
    """Attach only current public source labels to the actor's own damage choices."""
    present_creature_type_entry_options(context, continuation, state=state, card_db=card_db, actor=actor)
    shields = context.get("prevention_allocations")
    if not shields:
        return
    events = {row["event_id"]: row for row in _rows((continuation.get("replacement_batch") or {}).get("events"))
              if row.get("kind") == "damage" and row.get("event_id")}
    for shield in shields.values():
        for hit in shield["events"]:
            event = events.get(hit["event_id"], {})
            payload = event.get("payload") or {}
            if payload.get("amount") != hit["amount"]:
                continue
            ref = payload.get("source")
            source = public_source(ref) if isinstance(ref, str) else None
            if source is not None and source.zone == "battlefield" and not source.face_down:
                hit["label"] = f"{source.printed_name} · Seat {source.controller}"


def present_creature_type_entry_options(context, continuation, *, state, card_db, actor):
    """Label the legal choices and recommend creature types from the pilot's own cards."""
    from .characteristic_evaluation import type_parts
    from .creature_subtypes import canonical_creature_subtype
    from .entry_designations import EntryDesignationKind

    offered = {row.get("id"): row for row in _rows(context.get("options"))}
    choices = {}
    for effect in _rows(continuation.get("replacement_effects")):
        option_id = effect.get("effect_id")
        if option_id not in offered or effect.get("event_kind") != "zone.change":
            continue
        for operation in _rows(effect.get("operations")):
            if operation.get("op") != "set" or operation.get("field") != EntryDesignationKind.CREATURE_TYPE.event_field:
                continue
            subtype = canonical_creature_subtype(operation.get("value"))
            if subtype is not None:
                choices[option_id] = subtype

    if not choices:
        return
    deck_types = set()
    for oracle_id in {
        card.oracle_id for card in state.cards.values()
        if card.owner == actor and card.is_card_object
    }:
        try:
            record = card_db.by_oracle_id(oracle_id)
        except KeyError:
            continue
        type_lines = [str(face.get("type_line", "")) for face in record.faces] or [record.type_line]
        for type_line in type_lines:
            card_types, subtypes, _ = type_parts(type_line)
            if card_types.intersection({"creature", "kindred", "tribal"}):
                deck_types.update(subtypes)

    if len(choices) == len(offered) and not context.get("event_order_options"):
        context["prompt"] = "Choose a creature type."
    context["entry_creature_types"] = {
        option_id: {"label": subtype.title(), "preferred": subtype in deck_types}
        for option_id, subtype in choices.items()
    }


def _labels(context: Mapping[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    for key in (
        "hand",
        "candidates",
        "objects",
        "search_cards",
        "options",
        "triggers",
        "battle_defenders",
        "planeswalker_defenders",
    ):
        for row in _rows(context.get(key)):
            value = row.get("id")
            if value is None:
                continue
            result[str(value)] = str(
                row.get("label") or row.get("name") or value
            )
    return result


def _options(
    values: Sequence[Any],
    context: Mapping[str, Any],
) -> list[dict[str, Any]]:
    labels = _labels(context)
    return [
        {
            "value": copy.deepcopy(value),
            "label": labels.get(str(value), str(value)),
        }
        for value in values
    ]


def _replacement_fields(fields, context):
    """Restrict the effect list per event and require a split only for the selected shield."""
    by_name = {row["name"]: row for row in fields}
    if "replacement_event" in by_name and "replacement" in by_name and context.get("event_effect_options"):
        by_name["replacement"]["options_by_event"] = copy.deepcopy(context["event_effect_options"])
        event = by_name["replacement_event"]
        fields.remove(event)
        fields.insert(0, event)
    allocation = by_name.get("prevention_allocation")
    if allocation is None:
        return
    branches = {}
    for effect, shield in (context.get("prevention_allocations") or {}).items():
        if not shield.get("required"):
            continue
        options = [
            {"value": row["event_id"], "maximum": row["amount"], "label": row.get("label") or f"Hit {index}"}
            for index, row in enumerate(shield["events"], 1)
            if row["amount"] > 0 and not row["unpreventable"]
        ]
        branches[effect] = {
            "control": "quantity_map", "label": "Divide prevention", "required": True,
            "minimum_each": 1, "options": options,
            "exact_total": min(shield["available"], sum(option["maximum"] for option in options)),
        }
    allocation["by_replacement"] = branches


def _object_map_field(
    name: str,
    value: Mapping[str, Any],
    context: Mapping[str, Any],
) -> dict[str, Any]:
    field: dict[str, Any] = {
        "name": name,
        "label": str(value.get("label") or _title(name)),
        "required": bool(value.get("required", True)),
        "control": "object_map",
        "keys": list(value.get("legal_refs") or []),
        "options": _options(list(value.get("legal_values") or []), context),
    }
    required_count = value.get("required")
    if isinstance(required_count, int) and not isinstance(required_count, bool):
        field["minimum"] = required_count
    return field


def _ordered_partition_field(
    name: str,
    value: Mapping[str, Any],
    context: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "name": name,
        "label": str(value.get("label") or _title(name)),
        "required": bool(value.get("required", True)),
        "control": "ordered_partition",
        "options": _options(list(value.get("legal_refs") or []), context),
        "partitions": copy.deepcopy(dict(value.get("partitions") or {})),
        "complete": bool(value.get("complete", True)),
        "distinct": bool(value.get("distinct", True)),
    }


def _copy_target_form_field(
    value: Mapping[str, Any], context: Mapping[str, Any],
) -> dict[str, Any]:
    if isinstance(value.get("target_schema"), Mapping):
        return {
            "control": "copy_targets", "single_copy": True,
            "copy_count": 1, "may_retain_each_default": True,
            "copies": [{
                "default_targets": copy.deepcopy(value.get("default", [])),
                "default_target_groups": copy.deepcopy(context.get("default_target_groups", {})),
                "target_schema": copy.deepcopy(dict(value["target_schema"])),
            }],
        }
    return {
        "control": "copy_targets",
        "copy_count": int(value.get("copy_count") or 0),
        "may_keep_default": bool(value.get("may_keep_default")),
        **({"may_retain_each_default": True} if value.get("may_retain_each_default") else {}),
        "copies": copy.deepcopy(list(context.get("copies") or [])),
    }


def _select_value_field(field, value, legal_values, context):
    """Render server-scoped choices while keeping opaque values out of labels."""
    field.update({'control': 'select', 'options': _options(list(legal_values), context)})
    labels = value.get('option_labels')
    if isinstance(labels, Mapping):
        for option in field['options']:
            if str(option['value']) in labels:
                option['label'] = str(labels[str(option['value'])])
    if 'default' in value:
        field['default'] = copy.deepcopy(value['default'])
    return field


def _integer_field(field, value, context):
    if value.get("step") == 2:
        legal = range(value["minimum"], value["maximum"] + 1, 2)
        return _select_value_field(field, value, legal, context)
    field["control"] = "integer"
    for key in ("minimum", "maximum", "default"):
        if value.get(key) is not None:
            field[key] = int(value[key])
    return field


def _reference_descriptor(field, value, context, legal_refs):
    name = field["name"]
    shape, value_type = value.get("shape"), value.get("type")
    minimum = value.get("count", value.get("minimum"))
    maximum = value.get("count", value.get("maximum"))
    multiple = (
        shape == "ref_array"
        or value_type == "object_ref_array"
        or minimum is not None
        or maximum is not None
        or name.endswith("s")
    )
    field.update(
        {
            "control": "refs" if multiple else "ref",
            "options": _options(list(legal_refs), context),
        }
    )
    if minimum is not None:
        field["minimum"] = int(minimum)
    if maximum is not None:
        field["maximum"] = int(maximum)
    for constraint in ('subset_maxima','maximal_refs','distinct','count_from','legal_refs_by_target','mana_value_budget'):
        if constraint in value:
            field[constraint] = copy.deepcopy(value[constraint])
    if name == "replacement_objects" and context.get("object_choices"):
        field["by_replacement"] = {
            key: {
                "minimum": spec["minimum"], "maximum": spec["maximum"],
                "required": spec["minimum"] > 0, "ordered": bool(spec.get("ordered")),
                "options": _options(spec["legal_refs"], context),
            }
            for key, spec in context["object_choices"].items()
        }
    counts = value.get("allowed_cardinalities", value.get("allowed_counts"))
    if counts is not None:
        field["allowed_cardinalities"] = list(counts)
        if value.get("distinct") is not None:
            field["distinct"] = bool(value["distinct"])
    if value.get("order") is not None:
        field["ordered"] = True
        field["order"] = str(value["order"])
    return field


def _field(
    name: str,
    descriptor: Any,
    context: Mapping[str, Any],
) -> dict[str, Any] | None:
    if descriptor == "boolean":
        descriptor = {"type": "boolean"}
    if not isinstance(descriptor, Mapping):
        return None
    value = dict(descriptor)
    field: dict[str, Any] = {
        "name": name,
        "label": str(value.get("label") or _title(name)),
        "required": bool(
            value.get("required", not value.get("optional", False))
        ),
    }
    target_schema = value.get("target_schema")
    if isinstance(target_schema, Mapping):
        if value.get("may_retain_each_default"):
            field.update(_copy_target_form_field(value, context))
            return field
        field.update(
            {
                "control": "targets",
                "schema": copy.deepcopy(dict(target_schema)),
            }
        )
        if "default" in value:
            field["default"] = copy.deepcopy(value["default"])
        return field

    shape = str(value.get("shape") or "")
    value_type = str(value.get("type") or "")
    if name == "card_name" and value.get("value_type") == "card_name" and context.get("card_name_choices"):
        value_type = "card_name"
        field["by_replacement"] = {
            key: {"required": True, "label": "Nonland card name" if spec.get("nonland") else "Card name"}
            for key, spec in context["card_name_choices"].items() if not key.startswith("decline:")
        }
    legal_values = value.get("legal_values")
    legal_refs = value.get("legal_refs")
    if shape == "object_map":
        return _object_map_field(name, value, context)
    if shape == "quantity_map":
        field.update({
            "control": "quantity_map",
            "options": _options(list(value.get("legal_refs") or []), context),
            "minimum_each": value.get("minimum_each", 0),
            "maximum_each": value.get("maximum_each"),
        })
        bound = "exact_total" if "exact_total" in value else "maximum_total"
        field[bound] = value[bound]
        # These recipients are counter kinds, not card identities. Only annotate
        # already-issued keys and never reopen the underlying permanent here.
        offered = context.get("available_counter_amounts")
        if name == "counter_amounts" and isinstance(offered, Mapping):
            for option in field["options"]:
                kind = option["value"]
                amount = offered.get(kind)
                if isinstance(kind, str) and type(amount) is int and amount >= 0:
                    option["label"] = kind[:1].upper() + kind[1:]
                    option["maximum"] = amount
        return field
    if shape == "ordered_partition":
        return _ordered_partition_field(name, value, context)
    if name == "copy_targets" and value.get("copy_count") is not None:
        field.update(_copy_target_form_field(value, context))
        return field
    if value_type == "boolean" or (
        isinstance(legal_values, Sequence)
        and not isinstance(legal_values, (str, bytes))
        and legal_values
        and all(isinstance(item, bool) for item in legal_values)
    ):
        field["control"] = "boolean"
        if isinstance(legal_values, Sequence):
            field["legal_values"] = list(legal_values)
        if "default" in value:
            field["default"] = bool(value["default"])
        return field
    if value_type == "mana_bundle":
        options = _rows(value.get("options"))
        if value.get("allowed_colors"):
            if value.get("count_parameter") == "x" and "total" not in value:
                field.update({"control": "mana_modes", "allowed_colors": list(value["allowed_colors"]),
                              "count_parameter": "x", "single_color": bool(value.get("single_color")),
                              "default": {}})
                return field
            field.update({"control": "mana_modes", "allowed_colors": list(value["allowed_colors"]),
                "total": int(value["total"]), "single_color": bool(value.get("single_color")),
                "default": {str(value["allowed_colors"][0]): int(value["total"])}})
            return field
        field.update(
            {
                "control": "mana_modes",
                "options": [
                    {
                        "value": copy.deepcopy(option.get("value", {})),
                        "label": str(option.get("label") or "Add mana"),
                    }
                    for option in options
                ],
            }
        )
        if options:
            field["default"] = copy.deepcopy(
                options[0].get("value", {})
            )
        return field
    if value_type == "integer":
        return _integer_field(field, value, context)
    if (value_type == "string" and isinstance(legal_values, (list, tuple))
            and all(isinstance(option, str) for option in legal_values)):
        return _select_value_field(field, value, legal_values, context)
    if value_type in {"card_name", "creature_type", "string"}:
        field["control"] = "text"
        if value.get("max_length") is not None:
            field["max_length"] = int(value["max_length"])
        return field
    if value_type == "seat":
        seats = list(value.get("legal_seats") or [])
        field.update(
            {
                "control": "select",
                "options": _options(seats, context),
            }
        )
        return field
    if isinstance(legal_refs, Sequence) and not isinstance(
        legal_refs, (str, bytes)
    ):
        return _reference_descriptor(field, value, context, legal_refs)
    if isinstance(legal_values, Sequence) and not isinstance(
        legal_values, (str, bytes)
    ):
        return _select_value_field(field, value, legal_values, context)
    return None


def _schema_fields(
    schema: Any,
    context: Mapping[str, Any],
) -> list[dict[str, Any]]:
    if not isinstance(schema, Mapping):
        return []
    value = dict(schema)
    fields: list[dict[str, Any]] = []
    field_name = value.get("field")
    if isinstance(field_name, str) and field_name:
        parsed = _field(field_name, value, context)
        if parsed is not None:
            fields.append(parsed)
        top_order = value.get("top_order")
        if isinstance(top_order, Mapping):
            order_name = str(top_order.get("field") or "top_order")
            order_field = _field(
                order_name,
                {
                    "type": "object_ref_array",
                    "legal_refs": list(value.get("legal_refs") or []),
                    "minimum": 0,
                    "maximum": len(list(value.get("legal_refs") or [])),
                    "order": top_order.get("order") or "top-first",
                    "required": False,
                },
                context,
            )
            if order_field is not None:
                order_field["options_from_map"] = field_name
                order_field["required_value"] = str(
                    top_order.get("required_when_value") or "top"
                )
                fields.append(order_field)
        if value.get("entry_pay_life") == "boolean":
            fields.append(
                {
                    "name": "entry_pay_life",
                    "label": "Pay 2 life to enter untapped",
                    "control": "boolean",
                    "required": False,
                    "default": False,
                }
            )
        return fields

    # Compatibility for the first fetchland schema. New schemas should use
    # explicit field descriptors, but the adapter remains deterministic for
    # already persisted Game Record decisions.
    candidates = value.get("search_candidates")
    if isinstance(candidates, Sequence) and not isinstance(
        candidates, (str, bytes)
    ):
        parsed = _field(
            "search_card",
            {
                "type": "object_ref",
                "legal_refs": list(candidates),
                "optional": bool(value.get("may_fail_to_find")),
            },
            context,
        )
        if parsed is not None:
            fields.append(parsed)

    for name, descriptor in value.items():
        if name in {
            "search_candidates",
            "may_fail_to_find",
            "example",
            "required",
        }:
            continue
        parsed = _field(str(name), descriptor, context)
        if parsed is not None:
            fields.append(parsed)
    return fields


def _target_field(schema: Any) -> dict[str, Any] | None:
    if not isinstance(schema, Mapping):
        return None
    return {
        "name": "targets",
        "label": "Targets and modes",
        "control": "targets",
        "required": True,
        "schema": copy.deepcopy(dict(schema)),
    }


def _variant_form(
    options: Any,
    context: Mapping[str, Any],
) -> dict[str, Any] | None:
    rows = _rows(options)
    if not rows:
        return None
    variants: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        value = str(row.get("id") or index)
        fields = _schema_fields(row.get("choice_schema"), context)
        target = _target_field(row.get("target_schema"))
        if target is not None:
            if isinstance(row.get('target_costs'),Mapping):target['target_costs']=copy.deepcopy(dict(row['target_costs']))
            fields.append(target)
        variants.append(
            {
                "value": value,
                "label": str(row.get("label") or _title(value)),
                "fields": fields,
            }
        )
    default = next(
        (
            variant["value"]
            for variant in variants
            if variant["value"] == "normal"
        ),
        variants[0]["value"],
    )
    return {
        "field": "cost_option",
        "label": "Casting cost",
        "default": default,
        "required": len(variants) > 1,
        "options": variants,
    }


def _phyrexian_declaration_payment_field(context):
    rows = []
    for cost in _rows(context.get('declaration_costs')):
        if cost.get('kind') != 'phyrexian':
            continue
        color, = cost['mana']
        labels = {'mana': f'Pay {{{color}}}', 'life': f"Pay {cost['life']} life"}
        rows.append({'value': cost['id'], 'label': f"{cost['label']} Defender: {cost['option']}.",
                     'options': [{'value': key, 'label': labels[key]} for key in cost['methods']]})
    return ({'name': 'phyrexian_payments', 'control': 'assignment_map', 'required': False,
             'allow_none': True, 'label': 'Payment for selected Phyrexian attack costs', 'rows': rows}
            if rows else None)


def _ref_field(
    name: str,
    values: Sequence[Any],
    context: Mapping[str, Any],
    *,
    minimum: int,
    maximum: int,
    ordered: bool = False,
) -> dict[str, Any]:
    result = {
        "name": name,
        "label": _title(name),
        "control": (
            "refs"
            if name.endswith("s") or ordered or maximum != 1 or minimum != 1
            else "ref"
        ),
        "required": minimum > 0,
        "minimum": minimum,
        "maximum": maximum,
        "options": _options(list(values), context),
    }
    if ordered:
        result["ordered"] = True
    return result


def _priority_pass_fields(context: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "name": "yield",
            "label": "Pass duration",
            "control": "select",
            "required": False,
            "options": _options(
                [
                    "none",
                    "until_public_change",
                    "until_my_turn",
                    "auto_if_no_response",
                ],
                context,
            ),
            "default": "none",
        },
        {
            "name": "pass_turn_sequence",
            "label": "Current turn",
            "control": "turn_pass_scope",
            "required": False,
        },
        {
            "name": "ignored_activation_ids",
            "label": "Ignored activation stops",
            "control": "turn_pass_ignored_activations",
            "required": False,
        },
    ]


def pile_option_map(context: Mapping[str, Any]) -> dict[str, str]:
    """Bind opaque browser options to the original (possibly private) journal keys."""
    return {f"pile-option-{index}": key
            for index, key in enumerate(context["choice_schema"]["options"], 1)}


def present_land_ownership(context, cards):
    offered = {row["id"] for row in context.get("objects", ())}
    context["land_ownership"] = {
        card.ref: {"owner": card.owner, "controller": card.controller}
        for card in cards if card.zone == "battlefield" and card.ref in offered
    }


def present_exile_options(context, kind, cards, is_public, effective):
    """Expose only public replacement sources or opaque positional pile keys."""
    if kind == "search.exile_replacement":
        sources = {card.ref: card for card in cards
                   if card.zone == "battlefield" and not card.face_down and is_public(card)}
        context["options"] = [
            {"id": row["id"], "label": (
                f"{effective(source)['n']} · Seat {source.controller} · Source {index}"
                if (source := sources.get(row["id"])) else f"Exile source {index}"
            )}
            for index, row in enumerate(context["options"], 1)
        ]
    if kind == "exile.pile_choice":
        aliases = pile_option_map(context)
        context["choice_schema"] = {**context["choice_schema"], "options": list(aliases)}
        context["piles"] = [
            {"option_id": alias, "face_up_count": row["face_up_count"],
             "face_down_count": row["face_down_count"]}
            for alias, row in zip(aliases, context["piles"], strict=True)
        ]


def _combat_fields(action_name, decision_kind, context):
    if decision_kind == "combat.attackers" and action_name == "attack":
        defenders = context.get("defenders") or []
        domains = (context.get("declaration_constraints") or {}).get("domains") or {}
        rows = []
        raw_candidates = context.get("candidates")
        if isinstance(raw_candidates, Sequence) and not isinstance(raw_candidates, (str, bytes)):
            for item in raw_candidates:
                if isinstance(item, Mapping):
                    ref = item.get("id")
                    if not ref:
                        continue
                    row_id = str(ref)
                    label = str(item.get("name") or ref)
                elif isinstance(item, str) and item:
                    row_id = item
                    label = item
                else:
                    continue
                rows.append(
                    {
                        "value": row_id,
                        "label": label,
                        "options": _options(
                            [ref for ref in defenders if ref in domains.get(row_id, defenders)],
                            context,
                        ),
                    }
                )
        fields = [
            {
                "name": "attackers",
                "label": "Attackers and defenders",
                "control": "assignment_map",
                "required": True,
                "allow_none": True,
                "rows": rows,
            }
        ]
        if phyrexian := _phyrexian_declaration_payment_field(context):
            fields.append(phyrexian)
        if context.get('enlist'):
            fields.append({'name':'enlist','label':'Enlist creatures','control':'assignment_map','required':False,'allow_none':True,'rows':copy.deepcopy(context['enlist']),'source_assignment':'attackers','exclude_assigned':True,'distinct_options':True})
        if context.get('exert'):
            fields.append({'name':'exert','label':'Exert attacking creatures','control':'assignment_map','required':False,'allow_none':True,'rows':copy.deepcopy(context['exert']),'source_assignment':'attackers','choice_label':'exert costs'})
        if context.get('banding'):
            fields.append({'name': 'bands', 'label': 'Attacking bands', 'control': 'assignment_map',
                'required': False, 'allow_none': True, 'rows': copy.deepcopy(context['banding']['rows']),
                'source_assignment': 'attackers', 'choice_label': 'band leader'})
        return fields
    if decision_kind == "combat.blockers" and action_name == "block":
        legal = context.get("legal_blocks") or {}
        capacities = (context.get('declaration_constraints') or {}).get('capacities') or {}
        rows = [
            {
                "value": str(ref),
                "label": str(ref),
                **({'maximum':capacities[str(ref)]} if capacities.get(str(ref),1)>1 else {}),
                "options": _options(
                    list(legal.get(str(ref), []))
                    if isinstance(legal, Mapping)
                    else [],
                    context,
                ),
            }
            for ref in list(context.get("blockers") or [])
        ]
        return [
            {
                "name": "blocks",
                "label": "Blockers and attackers",
                "control": "assignment_map",
                "required": True,
                "allow_none": True,
                "rows": rows,
                "minimum_group_sizes": copy.deepcopy(
                    dict(context.get("minimum_blockers") or {})
                ),
            }
        ]
    if decision_kind == "combat.block_entry" and action_name == "choose":
        return [_ref_field("attacker", context["attacker_refs"], context, minimum=1, maximum=1)]
    if decision_kind == 'combat.block_payment' and action_name == 'choose':
        return [{'name':'pay','label':'Pay the selected blocking costs','control':'boolean','required':True}]
    if decision_kind == "combat.damage" and action_name == "assign_damage":
        return [
            {
                "name": "assignments",
                "label": "Combat damage",
                "control": "damage_assignments",
                "required": True,
                "combat": copy.deepcopy(dict(context.get("combat") or {})),
            }
        ]
    return []


def _special_fields(
    action: Mapping[str, Any],
    decision_kind: str,
    context: Mapping[str, Any],
) -> list[dict[str, Any]]:
    action_name = str(action.get("action") or "")
    if action_name == "order" and decision_kind in {
        "graveyard.order", "scheme.bottom", "draw.team_order", "draw.library_bottom",
    }:
        name = "order"
        if decision_kind == "graveyard.order":
            schema = context.get("choice_schema")
            if not isinstance(schema, Mapping) or schema.get("kind") != "order" or schema.get("field") != "cards":
                return []
            name, label, refs = "cards", "Bottom to top", schema.get("options")
        elif decision_kind == "scheme.bottom":
            label, refs = "Nearest the top to bottom", context.get("sources")
        elif decision_kind == "draw.team_order":
            label, refs = "Draw order · first to last", context.get("players")
        else:
            schema = action.get("choice_schema")
            if not isinstance(schema, Mapping):
                return []
            label, refs = "Library · bottom to top", schema.get("order")
        if (not isinstance(refs, (tuple, list)) or not refs
                or not all(isinstance(ref, str) and ref for ref in refs) or len(set(refs)) != len(refs)):
            return []
        field = _ref_field(name, refs, context, minimum=len(refs), maximum=len(refs), ordered=True)
        if decision_kind == "draw.team_order":
            field["options"] = [{"value": seat, "label": f"Seat {seat}"} for seat in refs]
        return [dict(field, label=label)]
    if decision_kind == "search.exile_replacement" and action_name == "choose":
        sources = [row["id"] for row in _rows(context.get("options")) if row.get("id")]
        return [dict(_ref_field("choice", sources, context, minimum=1, maximum=1),
                     label="Exile with")] if sources else []
    if decision_kind == "exile.pile_choice" and action_name == "choose":
        options = [
            {"value": row["option_id"],
             "label": f"Exile pile {i} · {row['face_up_count']} face up · {row['face_down_count']} face down"}
            for i, row in enumerate(_rows(context.get("piles")), 1)
        ]
        if options and [o["value"] for o in options] == list((context.get("choice_schema") or {}).get("options", ())):
            return [{"name": "pile_id", "control": "select", "required": True,
                     "label": "Exile pile", "options": options}]
        return []
    if decision_kind == "mulligan.bottom" and action_name == "bottom":
        count = int(context.get("count") or 0)
        refs = [row["id"] for row in _rows(context.get("hand")) if row.get("id")]
        return [_ref_field("cards", refs, context, minimum=count, maximum=count)]
    if decision_kind == "cleanup.discard" and action_name == "discard":
        count = int(context.get("count") or 0)
        refs = [row["id"] for row in _rows(context.get("hand")) if row.get("id")]
        return [_ref_field("cards", refs, context, minimum=count, maximum=count)]
    if decision_kind == "trigger.order" and action_name == "order":
        refs = [
            row["id"]
            for row in _rows(context.get("triggers"))
            if row.get("id")
        ]
        return [
            _ref_field(
                "triggers",
                refs,
                context,
                minimum=len(refs),
                maximum=len(refs),
                ordered=True,
            )
        ]
    if decision_kind == "choice.apnap" and action_name == "choose":
        refs = list(context.get("options") or [])
        count = int(context.get("count") or 0)
        can_decline = context.get("minimum") == 0 or context.get("declined_life_loss") is not None
        minimum = 0 if can_decline else count
        from .library_order_model import HAND_TOP_FIRST

        field = _ref_field("cards", refs, context, minimum=minimum, maximum=count,
                           ordered=context.get("order") in (HAND_TOP_FIRST, "first_to_last"))
        if context.get("order") == "first_to_last":
            field["label"] = "First to last"
        if context.get("declined_life_loss") is not None and count > 1:
            from .apnap_object_payment import object_payment_cardinalities

            field["allowed_cardinalities"] = list(object_payment_cardinalities(count))
            field["distinct"] = True
        return [field]
    if decision_kind == "state.legend" and action_name == "choose":
        refs = list(context.get("keep_one") or [])
        return [_ref_field("card", refs, context, minimum=1, maximum=1)]
    if decision_kind.startswith("combat."):
        return _combat_fields(action_name, decision_kind, context)
    if action_name == "pass":
        return _priority_pass_fields(context)
    if action_name == "mulligan" and context.get("mulligan_reason_required", True):
        return [
            {
                "name": "override_reason",
                "label": "Post-free mulligan reason (optional)",
                "control": "text",
                "required": False,
                "max_length": 500,
            }
        ]
    return []


def _activation_cost_field(
    action: Mapping[str, Any], context: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Adapt the activation owner's compact price without changing its offer."""
    summary = action.get("cost_summary")
    if action.get("action") != "activate" or not isinstance(summary, Mapping):
        return None
    rows = _rows(summary.get("choose_cost"))
    if len(rows) != 1:
        return None
    cost = rows[0]
    kind = cost.get("k")
    refs = cost.get("legal_refs")
    if not isinstance(refs, (list, tuple)) or any(type(ref) is not str for ref in refs):
        return None

    from .additional_cost_vocabulary import (
        DISCARD_ONE_COST,
        EXILE_ONE_FROM_BATTLEFIELD_COST,
        EXILE_ONE_FROM_GRAVEYARD_COST,
        EXILE_ONE_FROM_HAND_COST,
        RETURN_ONE_TO_OWNER_HAND_COST,
        SACRIFICE_ONE_COST,
    )
    from .combat_entry_activations import FIXED_UNBLOCKED_ATTACKER_RETURN_COST_KIND
    from .rules.activation_costs import FIXED_TAP_ACTIVATION_COST_KIND
    from .rules.selected_untap_price import COST_KIND as SELECTED_CREATURE_UNTAP_COST
    from .station import STATION_COST_KIND

    labels = {
        SACRIFICE_ONE_COST: "Sacrifice",
        DISCARD_ONE_COST: "Discard",
        EXILE_ONE_FROM_GRAVEYARD_COST: "Exile from your graveyard",
        EXILE_ONE_FROM_BATTLEFIELD_COST: "Exile from the battlefield",
        EXILE_ONE_FROM_HAND_COST: "Exile from your hand",
        RETURN_ONE_TO_OWNER_HAND_COST: "Return to owner's hand",
        FIXED_UNBLOCKED_ATTACKER_RETURN_COST_KIND: "Return unblocked attacker to owner's hand",
        FIXED_TAP_ACTIVATION_COST_KIND: "Tap",
        SELECTED_CREATURE_UNTAP_COST: "Untap creatures",
        STATION_COST_KIND: "Tap a creature to station",
    }
    if kind in ("crew", "saddle"):
        label = f"Tap creatures to {kind} ({cost['minimum_total_power']} total power)"
    elif isinstance(kind, str) and kind in labels:
        label = labels[kind]
    else:
        return None
    minimum = cost.get("n", cost.get("minimum"))
    maximum = cost.get("n", cost.get("maximum", len(refs)))
    if type(minimum) is not int or type(maximum) is not int or not 0 <= minimum <= maximum:
        return None
    return {
        **_ref_field("cost_cards", refs, context, minimum=minimum, maximum=maximum),
        "label": label,
        "distinct": True,
    }


def _mana_pool_field(rows):
    from .rules.mana_pool_payment import MANA_POOL_PAYMENT_FIELD

    return {"name": MANA_POOL_PAYMENT_FIELD, "label": "Choose mana from your pool",
            "control": "mana_pool_payment", "required": False, "rows": copy.deepcopy(rows)}


def _cycling_payment_variants(action, context):
    from .rules.cycling_alt_cost import CYCLING_PAYMENT_FIELD, CYCLING_PAYMENT_OPTIONS

    rows = _rows(action.get(CYCLING_PAYMENT_OPTIONS))
    variants = _variant_form(rows, context)
    if variants is None:
        return None
    variants.update(field=CYCLING_PAYMENT_FIELD, label="Cycling price")
    return variants


def _equip_payment_variants(action, context):
    from .rules.activation.equip_permissions import EQUIP_PAYMENT_FIELD, EQUIP_PAYMENT_OPTIONS

    rows = _rows(action.get(EQUIP_PAYMENT_OPTIONS))
    variants = _variant_form(rows, context)
    if variants is None:
        return None
    variants.update(field=EQUIP_PAYMENT_FIELD, label="Equip price")
    pool_rows = context.get("mana_pool_rows")
    for row, option in zip(rows, variants["options"], strict=True):
        cost = _activation_cost_field({**row, "action": "activate"}, context)
        if cost is not None and not any(field["name"] == "cost_cards" for field in option["fields"]):
            option["fields"].append(cost)
        branches = _rows(row.get("cost_options"))
        if branches:
            option["fields"].append({
                "name": "cost_option", "label": "Mana payment", "control": "select",
                "required": True, "default": branches[0]["id"],
                "options": [{"value": branch["id"], "label": branch["label"]} for branch in branches],
            })
        if pool_rows and (branches or row.get("cost_summary", {}).get("m")):
            option["fields"].append(_mana_pool_field(pool_rows))
    return variants


def build_action_form(
    action: Mapping[str, Any],
    *,
    decision_kind: str,
    context: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Normalize one server-issued action into a JSON-only UI form.

    The adapter does not decide legality. It translates already projected,
    principal-scoped metadata into controls and is shared by projection and
    command-field authorization so a displayed field is also an authorized
    field. The engine still revalidates every submitted value.
    """

    schema = action.get("choice_schema")
    if decision_kind == "semantic.choice" and action.get("id") == "choose":
        from .semantic_choices.form_schema import semantic_form_schema
        schema = semantic_form_schema(schema, context)
        # Keep-by-type takes a one-element array even though ObjectChoice
        # omits its default 1..1 bounds. Other role slots may reuse a card.
        if (isinstance(schema, Mapping) and schema.get("field") == "cards"
                and isinstance(context.get("category"), str) and context.get("affected")
                and isinstance(context.get("prior_public_choices"), (list, tuple))
                and "minimum" not in schema and "maximum" not in schema):
            schema = {**schema, "minimum": 1, "maximum": 1}
        if (context.get("operation") == "search_equipment_and_attach" and isinstance(schema, Mapping)
                and schema.get("field") == "objects" and set(schema) == {"field", "legal_refs"}):
            # The mandatory recipient is a singleton list. Leave the saved offer untouched.
            schema = {**schema, "minimum": 1, "maximum": 1}
    if (decision_kind == "semantic.choice" and action.get("id") == "choose"
            and context.get("operation") in ("put_card_from_hand", "choose_own_graveyard_return",
                                             "p2_b1_w02_zara_attack", "search_equipment_and_attach")
            and isinstance(schema, Mapping)
            and schema.get("field") == "card" and schema.get("minimum") == 0
            and schema.get("maximum") == 1 and schema.get("optional") is True):
        # The persisted bounds describe the offer; this continuation takes one
        # scalar reference or an omitted reference when the player declines.
        schema = {"field": "card", "type": "object_ref", "optional": True,
                  "legal_refs": schema.get("legal_refs")}
    fields = _schema_fields(schema, context)
    if decision_kind == "replacement.order":
        _replacement_fields(fields, context)
    if decision_kind == "choice.apnap" and action.get("action") == "choose":
        for field in fields:
            if field["name"] == "fight_pairs" and field["control"] == "object_map" and "minimum" in field:
                field.update(maximum=field["minimum"], distinct_options=True)
    equip_variants = (_equip_payment_variants(action, context) or _cycling_payment_variants(action, context)) if action.get("action") == "activate" else None
    if equip_variants is None and not any(field["name"] == "cost_cards" for field in fields):
        cost_field = _activation_cost_field(action, context)
        if cost_field is not None:
            fields.append(cost_field)
    variants = equip_variants or _variant_form(action.get("cost_options"), context)
    if decision_kind=='choice.apnap' and 'discard_options' in context:
        variants=_variant_form(context['discard_options'],context)
        if variants is not None:variants.update(field='discard_mode',label='Discard option')
    if variants is None and isinstance(action.get("choice_schema"), Mapping):
        variants = _variant_form(
            action["choice_schema"].get("cast_options"), context
        )
    target = _target_field(action.get("target_schema"))
    if target is not None and not (
        variants
        and any(
            any(field.get("control") == "targets" for field in option["fields"])
            for option in variants["options"]
        )
    ):
        if any("legal_refs_by_target" in field for field in fields):
            fields.insert(0, target)
        else:
            fields.append(target)
    if not fields and variants is None:
        fields = _special_fields(action, decision_kind, context)
    pool_rows = context.get("mana_pool_rows")
    activation_price = action.get("cost_summary")
    priority_payment = decision_kind == "priority" and (
        action.get("action") == "cast"
        or action.get("action") == "activate" and (
            action.get("cost_options")
            or isinstance(activation_price, Mapping) and (
                activation_price.get("m") or activation_price.get("announced_x_symbols")
            )
        )
    )
    contribution_payment = (
        decision_kind == "semantic.choice"
        and context.get("operation") == MANA_CONTRIBUTION_DRAW_OPERATION
        and action.get("id") == "choose"
    )
    if pool_rows and (priority_payment and equip_variants is None or contribution_payment):
        fields.append(_mana_pool_field(pool_rows))
    if not fields and variants is None:
        return None
    result: dict[str, Any] = {
        "v": FORM_VERSION,
        "fields": fields,
        "submit_label": str(
            action.get("label") or _title(str(action.get("action") or "submit"))
        ),
    }
    if variants is not None:
        schema = action.get("choice_schema")
        condition = schema.get("cast_options_when") if isinstance(schema, Mapping) else None
        if condition is not None:
            if (not isinstance(condition, Mapping) or set(condition) != {"field", "value"}
                    or any(type(condition[key]) is not str or not condition[key] for key in condition)):
                return None
            variants["when"] = copy.deepcopy(dict(condition))
        result["variants"] = variants
    return result


def delegated_choice_fields(
    action: Mapping[str, Any],
    *,
    decision_kind: str,
    context: Mapping[str, Any],
) -> set[str]:
    from .announced_counter_allocation import COUNTER_ALLOCATION_FIELD
    from .announced_damage import DAMAGE_ALLOCATION_FIELD

    form = build_action_form(
        action,
        decision_kind=decision_kind,
        context=context,
    )
    if form is None:
        return set()
    result: set[str] = set()

    def add_fields(fields: Sequence[Mapping[str, Any]]) -> None:
        for field in fields:
            name = str(field.get("name") or "")
            if name:
                result.add(name)
            if field.get("control") == "targets":
                result.add("modes")
                result.update({DAMAGE_ALLOCATION_FIELD, COUNTER_ALLOCATION_FIELD}.intersection(field.get("schema") or {}))

    add_fields(list(form.get("fields") or []))
    variants = form.get("variants")
    if isinstance(variants, Mapping):
        result.add(str(variants.get("field") or "cost_option"))
        for option in _rows(variants.get("options")):
            add_fields(_rows(option.get("fields")))
    return result
