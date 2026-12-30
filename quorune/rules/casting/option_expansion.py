from __future__ import annotations

"""Assemble represented optional mana and resource prices in their fixed order."""

import copy
from collections.abc import Mapping

from ...kicker import POSITIVE_GENERIC_KICKER_X


def has_positive_generic_kicker_cost(schema):
    return any(raw.get(POSITIVE_GENERIC_KICKER_X) is True for raw in schema.get("optional_costs", ()))


def expand_optional_mana_costs(host, card, base, schema, *, seat=None, program=None, response=None, hint=False):
    submission = response or {}
    announced_x = submission.get("x")
    if has_positive_generic_kicker_cost(schema):
        if not hint and announced_x is not None and type(announced_x) is not int:
            return []
        base = [{**option, "x_value_policy": "zero"} for option in base]
    from ...opponent_library_exile import LEGACY_FREE_EXILE_CAST_FIELD

    expanded = list(base)
    for raw in schema.get("optional_costs", []):
        additional = dict(raw)
        if (
            additional.get("source_zone") is not None
            and str(additional["source_zone"]) != card.zone
        ):
            continue
        additional_vector = host._mana_vector(additional.get("requirements"))
        if additional.get(POSITIVE_GENERIC_KICKER_X) is True:
            paid_x = 1 if hint else announced_x
            if type(paid_x) is not int or paid_x < 1:
                continue
            additional[POSITIVE_GENERIC_KICKER_X] = paid_x
            additional["x_value_policy"] = None
            additional_vector["GENERIC"] += paid_x
        if additional.get("variable_mana_kicker") is True:
            from ..variable_kicker_effects import (
                COLORED_UNIQUE_X_SPENT_FIELD,
                VARIABLE_KICKER_FACT_FIELD,
            )
            if hint:
                additional["x_value_policy"] = None
                additional[VARIABLE_KICKER_FACT_FIELD] = {
                    "schema_version": 1,
                    "ability_id": additional.get("ability_id", "kicker:0"),
                    "kicker_fingerprint": additional["kicker_fingerprint"],
                    "kicked": True,
                    "chosen_x": 0,
                    "mana_spent_on_x": {} if additional.get("colored_unique_x_only") else None,
                }
            else:
                if submission.get("cost_option") != str(additional["id"]):
                    continue
                paid_x = 0 if announced_x is None else announced_x
                if type(paid_x) is not int or paid_x < 0:
                    continue
                if not additional.get("allow_zero_x", True) and paid_x == 0:
                    continue
                mana_spent = None
                if additional.get("colored_unique_x_only"):
                    raw_spent = submission.get(COLORED_UNIQUE_X_SPENT_FIELD)
                    if not isinstance(raw_spent, Mapping) or paid_x > 5:
                        continue
                    valid_colors = {"W", "U", "B", "R", "G"}
                    bad = False
                    total = 0
                    norm_spent = {}
                    for k, v in raw_spent.items():
                        if type(v) is not int or v < 0:
                            bad = True
                            break
                        if v == 0:
                            continue
                        if k not in valid_colors or v > 1:
                            bad = True
                            break
                        norm_spent[k] = v
                        total += v
                        additional_vector[k] += v
                    if bad or total != paid_x:
                        continue
                    mana_spent = norm_spent
                else:
                    additional_vector["GENERIC"] += paid_x
                additional["x_value_policy"] = None
                additional[VARIABLE_KICKER_FACT_FIELD] = {
                    "schema_version": 1,
                    "ability_id": additional.get("ability_id", "kicker:0"),
                    "kicker_fingerprint": additional["kicker_fingerprint"],
                    "kicked": True,
                    "chosen_x": paid_x,
                    "mana_spent_on_x": mana_spent,
                }
        for base_option in base:
            combined = host._mana_vector(base_option["requirements"])
            for symbol, amount in additional_vector.items():
                combined[symbol] += amount
            metadata = {key: copy.deepcopy(value) for key, value in additional.items() if key not in {'requirements', 'id'}}
            if base_option.get('_additional_option_costs') and additional.get('_additional_option_costs'):
                metadata['_additional_option_costs'] = [*copy.deepcopy(base_option['_additional_option_costs']),
                    *copy.deepcopy(additional['_additional_option_costs'])]
            explicit_base = base_option.get('battlefield_alternative_cost') or base_option.get(LEGACY_FREE_EXILE_CAST_FIELD)
            option_id = (
                str(base_option["id"]) + "+" + str(additional["id"])
                if explicit_base
                else str(additional["id"])
            )
            if POSITIVE_GENERIC_KICKER_X in additional and not hint and submission.get("cost_option") != option_id:
                continue
            expanded.append(
                {
                    **base_option,
                    **metadata,
                    **({'label': str(base_option.get('label') or '')+' + '+str(additional.get('label') or additional['id'])}
                       if explicit_base else {}),
                    "id": option_id,
                    "kind": str(
                        additional.get("kind") or "optional_additional"
                    ),
                    "requirements": combined,
                    "base_cost_option": base_option["id"],
                }
            )
    from .paid_entry_copy_costs import expand_paid_entry_copy_costs
    from .multikicker_costs import expand_multikicker_options
    expanded = expand_paid_entry_copy_costs(expanded, schema, response=response, hint=hint, host=host, seat=seat)
    expanded = expand_multikicker_options(host, seat, card, program, expanded, schema, response=response, hint=hint)
    from .replicate_costs import expand_replicate_costs
    return expand_replicate_costs(expanded, schema, response=response, hint=hint)


def expand_optional_resource_costs(host, seat, card, expanded, *, suppress_source_costs, mechanics, mandatory,
                                   cast_type_line=None, declared_schema=None):
    """Existing price owners retain their own selection and composition guards."""
    from .additional_zone_costs import expand_discard_sacrifice_orders
    if not suppress_source_costs:
        from ..fixed_payment_groups import FIXED_DISCARD_SACRIFICE_FIELD, WHOLE_DISCARD_SACRIFICE_VERSION
        from .whole_zone_costs import whole_zone_sacrifice_payable

        if (isinstance(declared_schema, Mapping)
                and declared_schema.get(FIXED_DISCARD_SACRIFICE_FIELD) == WHOLE_DISCARD_SACRIFICE_VERSION
                and not whole_zone_sacrifice_payable(host, seat)):
            return []
        try:
            expanded = expand_discard_sacrifice_orders(expanded, declared_schema)
            from ..paid_sacrifice_copy import expand_paid_sacrifice_copy_options
            from .optional_creature_payments import expand_sacrifice_credit_options
            from ..rottenmouth_viper import expand_nonland_sacrifice_credit_options
            expanded = expand_paid_sacrifice_copy_options(host, seat, card, expanded, declared_schema)
            expanded = expand_sacrifice_credit_options(host, seat, card, expanded, declared_schema)
            expanded = expand_nonland_sacrifice_credit_options(host, seat, card, expanded, declared_schema)
        except ValueError:
            return []
    from ...semantic_runtime.spell_payment_grants import (
        SPELL_PAYMENT_GRANT_EVENT, SPELL_PAYMENT_GRANT_FIELD, active_spell_payment_grants, granted_payment_mechanics,
        matching_spell_payment_kinds,
    )
    from .source_placement import cast_payment_read_host

    grants = ()
    if host.semantics.programs_for_event(SPELL_PAYMENT_GRANT_EVENT):
        payment_host = cast_payment_read_host(host, seat)
        grants = active_spell_payment_grants(payment_host, seat)
    if not grants:
        return _expand_resource_costs(host, seat, card, expanded, suppress_source_costs=suppress_source_costs,
                                      mechanics=mechanics, mandatory=mandatory)
    intrinsic = {str(value.get("kind") or "").casefold() for value in mechanics}
    matches = {}
    result = []
    for option in expanded:
        type_line = option.get("cast_type_line") or cast_type_line
        if type_line not in matches:
            kinds = matching_spell_payment_kinds(payment_host, seat, card, grants, origin=card.zone,
                cast_type_line=type_line, face_down=suppress_source_costs)
            matches[type_line] = [kind for kind in kinds if kind not in intrinsic]
        added = matches[type_line]
        priced = _expand_resource_costs(host, seat, card, [option], suppress_source_costs=suppress_source_costs,
            mechanics=[*mechanics, *granted_payment_mechanics(added)], mandatory=mandatory)
        if added:
            priced = [{**value, SPELL_PAYMENT_GRANT_FIELD: added} for value in priced]
        result.extend(priced)
    return result


def _expand_resource_costs(host, seat, card, expanded, *, suppress_source_costs, mechanics, mandatory):
    from .conspire_costs import expand_conspire_options
    expanded = expand_conspire_options(host, seat, card, expanded, suppress_source_costs=suppress_source_costs,
        mechanics=mechanics, mandatory=mandatory)
    from .casualty_costs import expand_casualty_options
    expanded = expand_casualty_options(host, seat, card, expanded, suppress_source_costs=suppress_source_costs, mechanics=mechanics, mandatory=mandatory)
    from .bargain_costs import expand_bargain_options
    expanded = expand_bargain_options(host, seat, card, expanded, suppress_source_costs=suppress_source_costs, mechanics=mechanics, mandatory=mandatory)
    return expanded


def bind_granted_payment_mechanics(option, mechanics, response, *, hint):
    from ...semantic_runtime.spell_payment_grants import SPELL_PAYMENT_GRANT_FIELD, granted_payment_mechanics

    granted = option.pop(SPELL_PAYMENT_GRANT_FIELD, ())
    if not granted:
        return mechanics
    used = {kind: response[f"{kind}_cards"] for kind in granted if not hint and response.get(f"{kind}_cards")}
    if used:
        option[SPELL_PAYMENT_GRANT_FIELD] = used
    return [*mechanics, *granted_payment_mechanics(granted)]


def attach_cast_context(host, card, expanded, schema, temporary_permission, *, exclude_loyalty):
    """Carry casting permissions and riders on every expanded cost option."""
    from .aftermath import with_aftermath_stack_context
    from .assist_costs import ASSIST_OPTION_FIELD
    if schema.get("compiled_assist") is True:
        expanded = [{**option, ASSIST_OPTION_FIELD: 1} for option in expanded]
    from ..loyalty_graveyard_cast import mark_loyalty_graveyard_cast_options

    expanded = mark_loyalty_graveyard_cast_options(
        with_aftermath_stack_context(host,card,expanded), temporary_permission,
        excluded=exclude_loyalty,
    )
    from ..opponents_graveyards_exile_cast import RIDER
    if temporary_permission and RIDER in temporary_permission:
        expanded = [{**option, RIDER: temporary_permission[RIDER]} for option in expanded]
    from ..equipped_combat_damage_effects import mark_damaged_player_gy_cast_options
    return mark_damaged_player_gy_cast_options(expanded, temporary_permission)
