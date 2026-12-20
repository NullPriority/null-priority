"""Project existing scalar receipts with collection or payment semantics as typed UI fields."""

from collections.abc import Mapping


def semantic_form_schema(schema, context):
    """Use only the issued actor payload. Do not alter the persisted decision or its response."""
    if not isinstance(schema, Mapping):
        return schema
    field = schema.get("field")
    if schema == {"field": "life_payment", "type": "int"} and context.get("stage") == "pay_life":
        maximum = context.get("max_payable")
        if type(maximum) is not int or maximum < 0:
            return None
        from .model import ScalarChoice
        return ScalarChoice(field, value_type="integer", minimum=0, maximum=maximum).choice_schema()

    counts = None
    if schema == {"field": "sacrifice", "type": "list", "optional": True} and "life_per_creature" in context:
        refs = context.get("candidates")
    elif schema == {"field": "keep", "type": "list", "optional": True} and "power_limit" in context:
        powers = context.get("creature_powers")
        if not isinstance(powers, Mapping):
            return None
        # The server validates combined power, including negative-power offsets.
        refs = tuple(powers)
    elif field == "tap_refs" and schema.get("type") == "tuple":
        refs = context.get("candidates")
        required = context.get("required_count")
        if (type(required) is not int or required < 1 or not isinstance(refs, (list, tuple))
                or required > len(refs) or schema.get("legal_values") != ["decline", *refs]):
            return None
        counts = (0, required)
    else:
        return schema
    if (not isinstance(refs, (list, tuple)) or not refs or not all(type(ref) is str and ref for ref in refs)
            or len(set(refs)) != len(refs)):
        return None
    from .model import ObjectChoice
    return ObjectChoice(field, tuple(refs), ("battlefield",), minimum=0,
                        maximum=counts[-1] if counts else len(refs), allowed_cardinalities=counts).choice_schema()
