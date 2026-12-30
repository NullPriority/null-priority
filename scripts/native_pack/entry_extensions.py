"""Closed V3-V6 entry replacement and intrinsic counter descriptors.

``entry.py`` delegates here so envelope checks, counter-kind normalization,
and wire-shape emission live in one module aligned with
``rust/rules-runtime/src/game/artifacts/entry.rs``.
"""

from quorune.characteristic_evaluation import type_parts
from quorune.enchant_spec import AuraEnchantSubject, TypedEnchantSpec
from quorune.entry_counter_model import (
    DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID,
    DynamicEntryCounterCalculation,
    DynamicEntryCounterValueSource,
)
from quorune.kicker import KICKED_ENTRY_CAPABILITY_ID, KICKED_ENTRY_HANDLER_ID
from quorune.object_predicate import ObjectQuerySpec
from quorune.opponent_discard_entry_model import (
    OPPONENT_DISCARD_ENTRY_HANDLER,
    OpponentDiscardEntrySpec,
)
from quorune.semantic_runtime.kicker import FixedKickedEntryHandler
from quorune.semantic_runtime.self_entry_counters import DynamicSelfEntryCounterHandler

from .context import PackError
from .predicates import lower_object_predicate
from . import quantities

_LAND_TYPES = frozenset({"plains", "island", "swamp", "mountain", "forest"})
_MAX_NATIVE_INT = 2**31 - 1

# Exact mirror of CounterKind in rust/rules-runtime/src/game/artifacts/instruction.rs.
_FIXED_COUNTER_KINDS = {
    "+1/+1": "plus_one_plus_one",
    "-1/-1": "minus_one_minus_one",
    "page": "page",
    "shield": "shield",
    "stun": "stun",
    "loyalty": "loyalty",
    "lore": "lore",
    "charge": "charge",
    "fate": "fate",
    "oil": "oil",
    "time": "time",
    "finality": "finality",
    "quest": "quest",
    "age": "age",
    "verse": "verse",
    "storage": "storage",
    "ice": "ice",
    "blaze": "blaze",
    "spore": "spore",
    "level": "level",
    "defense": "defense",
}
_KEYWORD_COUNTER_KINDS = {
    "flying": "flying",
    "first strike": "first_strike",
    "double strike": "double_strike",
    "deathtouch": "deathtouch",
    "haste": "haste",
    "hexproof": "hexproof",
    "indestructible": "indestructible",
    "lifelink": "lifelink",
    "menace": "menace",
    "reach": "reach",
    "trample": "trample",
    "vigilance": "vigilance",
}
# Exact mirror of KickerEntryKeyword in rust/rules-runtime/src/game/artifacts/cost.rs.
_KICKER_ENTRY_KEYWORDS = {
    "flying": "flying",
    "first strike": "first_strike",
    "haste": "haste",
    "trample": "trample",
}
_INTRINSIC_COUNTER_CONTRACTS = {
    "planeswalker": ("loyalty", "306.5b", ("counter.producer.intrinsic_entry",)),
    "battle": ("defense", "310.4b", ("counter.producer.intrinsic_entry",)),
    "saga": ("lore", "714.3a", ("counter.producer.saga_lore", "state_based.saga_final_chapter")),
}
_TYPED_ENCHANT_HANDLER = "ability.static.enchant.typed.v2"
_TYPED_ENCHANT_CAPABILITY = "attachment.aura.typed_restriction"
_TYPED_ENCHANT_COVERAGE = {"generated_oracle_ir", "runtime_static_handler", "enchant"}


def _entry(kind, **operands):
    return {"kind": "entry", "rule": {"kind": kind, **operands}}


def _is_bounded_positive(value):
    return type(value) is int and 0 < value <= _MAX_NATIVE_INT


def _is_bounded_nonnegative(value):
    return type(value) is int and 0 <= value <= _MAX_NATIVE_INT


def _require_capabilities(actual, required, label):
    if actual is None:
        return
    missing = [cap for cap in required if cap not in actual]
    if missing:
        raise PackError(f"{label} lacks required capabilities: {missing!r}")


def lower_counter_kind(counter_name, *, schema_version=6):
    """Map a canonical Oracle counter name to its native ``CounterKind`` serde value."""
    if type(counter_name) is not str:
        return None
    normalized = " ".join(counter_name.casefold().split())
    if normalized in _FIXED_COUNTER_KINDS:
        if normalized == "+1/+1":
            return _FIXED_COUNTER_KINDS[normalized]
        if normalized == "page":
            return _FIXED_COUNTER_KINDS[normalized] if schema_version >= 5 else None
        return _FIXED_COUNTER_KINDS[normalized] if schema_version >= 6 else None
    if normalized in _KEYWORD_COUNTER_KINDS and schema_version >= 6:
        return {"keyword": _KEYWORD_COUNTER_KINDS[normalized]}
    return None


def _lower_entry_state(handler, *, schema_version):
    condition = handler.get("condition")
    instruction = handler.get("instruction")
    if not isinstance(condition, dict) or not isinstance(instruction, dict):
        return None
    types = condition.get("controlled_basic_types_any")
    payment = instruction.get("optional_life")
    subject = handler.get("subject")
    if (
        handler.get("schema_version") != 1
        or handler.get("event") != "zone.change"
        or handler.get("source_relation") != "affected_object"
        or not isinstance(subject, dict)
        or not isinstance(types, list)
        or any(type(subtype) is not str or subtype not in _LAND_TYPES for subtype in types)
        or type(payment) is not int
        or instruction.get("tapped") is not True
        or handler != {
            "handler_id": "replacement.zone.entry-state.v1",
            "schema_version": 1,
            "event": "zone.change",
            "source_relation": "affected_object",
            "subject": subject,
            "condition": {"minimum_opponents": None, "controlled_basic_types_any": types},
            "instruction": {"tapped": True, "optional_life": payment},
        }
    ):
        return None
    if subject == {"types_all": []} and not types and payment == 0:
        return _entry("tapped")
    if schema_version < 5 or subject != {"types_all": ["land"]}:
        return None
    if not types and _is_bounded_positive(payment):
        return _entry("tapped_unless_life_paid", amount=payment)
    if payment == 0 and len(types) == 2 and types[0] != types[1]:
        return _entry("tapped_unless_controlled_basic_type", basic_land_types=types)
    return None


def _lower_fixed_self_entry_counter(handler, *, schema_version):
    amount = handler.get("amount")
    counter_name = handler.get("counter_name")
    if (
        not _is_bounded_positive(amount)
        or handler.get("schema_version") != 1
        or handler.get("optional") is not False
        or handler != {
            "handler_id": "replacement.zone.self-entry-counter.v1",
            "schema_version": 1,
            "event": "zone.change",
            "rule_id": "614.1c",
            "counter_name": counter_name,
            "amount": amount,
            "optional": False,
        }
    ):
        return None
    if counter_name == "+1/+1":
        return _entry("plus_one_counters", amount=amount)
    counter = lower_counter_kind(counter_name, schema_version=schema_version)
    if counter is None:
        return None
    return _entry("counters", counter=counter, amount=amount)


def lower(handler, *, schema_version=5):
    """Lower V3-V6 closed self-entry state, designation, and fixed counter descriptors."""
    if not isinstance(handler, dict) or type(handler.get("schema_version")) is not int:
        return None
    handler_id = handler.get("handler_id")
    if handler_id == "replacement.zone.entry-state.v1":
        return _lower_entry_state(handler, schema_version=schema_version)
    if handler_id == "replacement.zone.self-entry-counter.v1":
        return _lower_fixed_self_entry_counter(handler, schema_version=schema_version)
    if (
        schema_version >= 5
        and handler == {
            "handler_id": "replacement.zone.entry-designation.v1",
            "schema_version": 1,
            "event": "zone.change",
            "designation": "color",
        }
    ):
        return _entry("choose_color")
    return None


def lower_kicked_entry(handler, *, capabilities=None):
    """Validate and lower a closed ``replacement.zone.kicked-entry.v1`` descriptor.

    Emits ``EntryRule::IfKickedCounters { spec: KickerEntryCounterSpec }``.
    """
    if not isinstance(handler, dict) or handler.get("handler_id") != KICKED_ENTRY_HANDLER_ID:
        return None
    _require_capabilities(capabilities, (KICKED_ENTRY_CAPABILITY_ID,), "kicked entry replacement")
    try:
        spec = FixedKickedEntryHandler().validate(handler)
    except (TypeError, ValueError) as error:
        raise PackError(f"invalid kicked-entry descriptor: {error}") from error
    if not _is_bounded_positive(spec.counter_amount):
        raise PackError("kicked-entry counter amount exceeds native bounds")
    spec_wire = {"counter_amount": spec.counter_amount}
    if spec.keyword is not None:
        keyword = _KICKER_ENTRY_KEYWORDS.get(spec.keyword)
        if keyword is None:
            raise PackError(f"kicked-entry keyword {spec.keyword!r} is not represented natively")
        spec_wire["keyword"] = keyword
    return _entry("if_kicked_counters", spec=spec_wire)


def lower_dynamic_self_entry_counter(handler, *, schema_version=6, capabilities=None):
    """Validate and lower a V6 ``replacement.zone.dynamic-self-entry-counter.v1`` descriptor.

    Emits ``EntryRule::DynamicCounters { counter, amount, coefficient, offset }``.
    """
    if not isinstance(handler, dict) or handler.get("handler_id") != DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID:
        return None
    if schema_version < 6:
        raise PackError("dynamic self-entry counter requires schema-v6")
    _require_capabilities(capabilities, ("counter.producer.dynamic_self_entry",), "dynamic self-entry counter")
    try:
        node = DynamicSelfEntryCounterHandler().validate(handler)
    except (TypeError, ValueError) as error:
        raise PackError(f"invalid dynamic self-entry counter descriptor: {error}") from error
    counter = lower_counter_kind(node.counter_name, schema_version=schema_version)
    if node.rule_id != "614.1c" or counter is None:
        raise PackError(f"unsupported dynamic self-entry counter {node.counter_name!r} or rule {node.rule_id!r}")
    spec = node.amount_spec
    if spec.calculation is not DynamicEntryCounterCalculation.MULTIPLY:
        raise PackError(f"unsupported dynamic self-entry counter calculation {spec.calculation.value!r}")
    if spec.value_source is DynamicEntryCounterValueSource.CAST_X:
        amount = {"captured": "announced_x"}
    elif spec.value_source is DynamicEntryCounterValueSource.PUBLIC_QUERY and spec.quantity is not None:
        quantity = quantities.lower_public_query(spec.quantity.to_dict(), schema_version=schema_version)
        if quantity["domain"] != "battlefield" or quantity["predicate"].get("power") is not None:
            raise PackError("dynamic self-entry public query requires an earlier battlefield count")
        amount = {"public_query": {"quantity": quantity, "read": "current"}}
    else:
        raise PackError(f"unsupported dynamic self-entry counter source {spec.value_source.value!r}")
    return _entry(
        "dynamic_counters",
        counter=counter,
        amount=amount,
        coefficient=spec.coefficient,
        offset=spec.offset,
    )


def lower_opponent_discard_entry(handler, *, schema_version=6, capabilities=None):
    """Validate and lower a V6 ``replacement.zone.opponent-discard-entry.v1`` descriptor.

    Emits ``EntryRule::OpponentDiscardToBattlefield { entry_counters }``.
    """
    if not isinstance(handler, dict) or handler.get("handler_id") != OPPONENT_DISCARD_ENTRY_HANDLER:
        return None
    if schema_version < 6:
        raise PackError("opponent-discard entry replacement requires schema-v6")
    try:
        spec = OpponentDiscardEntrySpec.from_descriptor(handler)
    except (TypeError, ValueError) as error:
        raise PackError(f"invalid opponent-discard entry descriptor: {error}") from error
    _require_capabilities(capabilities, spec.dependencies, "opponent-discard entry replacement")
    return _entry("opponent_discard_to_battlefield", entry_counters=spec.entry_counters)


def lower_madness_discard(handler, *, schema_version=6, capabilities=None):
    """Validate and lower a V6 ``replacement.zone.madness-discard.v1`` descriptor.

    Emits ``EntryRule::MadnessDiscard { mana }`` (native runtime currently fails
    closed until ``events/zone.rs`` wires the discard-to-exile lifecycle).
    """
    from quorune.madness import (
        MADNESS_CAPABILITY_ID,
        MADNESS_DISCARD_CAPABILITY_ID,
        MADNESS_REPLACEMENT_HANDLER_ID,
    )
    from quorune.semantic_runtime.madness import MadnessDiscardReplacementHandler

    from .cast_permissions import checked_mana_vector

    if not isinstance(handler, dict) or handler.get("handler_id") != MADNESS_REPLACEMENT_HANDLER_ID:
        return None
    if schema_version < 6:
        raise PackError("madness discard replacement requires schema-v6")
    _require_capabilities(
        capabilities,
        (MADNESS_CAPABILITY_ID, MADNESS_DISCARD_CAPABILITY_ID, "zone.change.destination_replacement"),
        "madness discard replacement",
    )
    try:
        spec = MadnessDiscardReplacementHandler().validate(handler)
    except (TypeError, ValueError) as error:
        raise PackError(f"invalid madness discard descriptor: {error}") from error
    if spec.additional_costs or spec.mana_cost is None:
        raise PackError("only ordinary fixed-mana Madness is representable natively")
    return _entry("madness_discard", mana=checked_mana_vector(dict(spec.mana_cost), allow_zero=False, label="Madness"))


def lower_intrinsic_entry_counter(context, ability):
    """Validate and lower a V6 ``intrinsic_entry`` card-form counter declaration.

    Covers planeswalker starting loyalty (CR 306.5b), battle defense
    (CR 310.4b), saga starting lore (CR 714.3a), and fixed keyword entry
    counter fragments.
    """
    if context.schema_version < 6 or ability.event != "intrinsic_entry":
        return None
    if (
        ability.active_zone != "all"
        or ability.effects
        or ability.handlers
        or ability.destination is not None
        or ability.target_schema is not None
        or ability.cost_schema is not None
        or ability.trigger_limit is not None
        or "intrinsic_entry_counter" not in ability.coverage
        or not isinstance(ability.event_condition, dict)
        or set(ability.event_condition) != {"card_form_rule"}
    ):
        raise PackError("intrinsic entry counter lacks its closed card-form envelope")
    descriptor = ability.event_condition["card_form_rule"]
    if (
        not isinstance(descriptor, dict)
        or set(descriptor) != {"kind", "counter_name", "amount", "required_type", "rule_id"}
        or descriptor.get("kind") != "intrinsic_entry_counter"
        or ability.provenance.get("card_form_descriptor") != descriptor
    ):
        raise PackError("intrinsic entry counter disagrees with its card-form descriptor")
    amount = descriptor["amount"]
    required_type = descriptor["required_type"]
    counter_name = descriptor["counter_name"]
    rule_id = descriptor["rule_id"]
    if not _is_bounded_nonnegative(amount) or type(rule_id) is not str or not rule_id.strip():
        raise PackError("intrinsic entry counter has invalid amount or rule identity")
    counter = lower_counter_kind(counter_name, schema_version=context.schema_version)
    if counter is None:
        raise PackError(f"unsupported intrinsic entry counter {counter_name!r}")
    if required_type is not None:
        contract = _INTRINSIC_COUNTER_CONTRACTS.get(required_type)
        if contract is None:
            raise PackError(f"unsupported intrinsic entry required type {required_type!r}")
        expected_counter, expected_rule, required_caps = contract
        if counter_name != expected_counter or rule_id != expected_rule:
            raise PackError(f"intrinsic entry counter disagrees with CR {expected_rule} contract")
        if required_type == "saga" and amount != 1:
            raise PackError("Saga intrinsic lore entry counter must equal 1 (CR 714.3a)")
        _require_capabilities(ability.capability_dependencies, required_caps, "intrinsic entry counter")
        return _entry("intrinsic_counter", counter=counter, amount=amount, required_type=required_type)
    if amount == 0:
        raise PackError("keyword/untyped intrinsic entry counter amount must be positive")
    _require_capabilities(
        ability.capability_dependencies,
        ("counter.producer.intrinsic_entry",),
        "intrinsic entry counter",
    )
    return _entry("intrinsic_counter", counter=counter, amount=amount)


def lower_enchant_forest(context, ability):
    """Validate a closed V6 ``Enchant Forest`` typed Aura static declaration (e.g. Utopia Sprawl).

    Color choice on entry (``replacement.zone.entry-designation.v1``) is already
    handled by ``lower(handler)`` -> ``_entry("choose_color")``.
    """
    handlers = ability.handlers
    if not any(isinstance(h, dict) and h.get("handler_id") == _TYPED_ENCHANT_HANDLER for h in handlers):
        return None
    if context.schema_version < 6 or context.current_face is None or not context.is_current_face(ability):
        raise PackError("Enchant Forest requires a verified V6 Aura source face")
    types, subtypes, _ = type_parts(context.current_face.type_line)
    if (
        types != {"enchantment"} or "aura" not in subtypes
        or subtypes.intersection({"equipment", "fortification"})
        or ability.provenance.get("template_id") != "printed-keyword-list-v1"
        or ability.event != "continuous" or ability.active_zone != "battlefield"
        or ability.requires_arbiter or ability.trust_level != "trusted"
        or ability.event_condition is not None or ability.trigger_limit is not None
        or ability.cost_schema is not None or ability.destination is not None
        or ability.effects or len(handlers) != 1
        or set(ability.coverage) != _TYPED_ENCHANT_COVERAGE
        or set(ability.capability_dependencies) != {_TYPED_ENCHANT_CAPABILITY}
    ):
        raise PackError("Enchant Forest requires its exact printed Aura static declaration")
    handler = handlers[0]
    fragment = handler.get("fragment")
    raw_value = fragment.get("value") if isinstance(fragment, dict) else None
    if (
        type(handler.get("schema_version")) is not int or handler["schema_version"] != 1
        or handler.get("event") != "continuous"
        or not isinstance(fragment, dict) or set(fragment) != {"kind", "value"}
        or fragment.get("kind") != "enchant_typed"
        or not isinstance(raw_value, dict)
    ):
        raise PackError("Enchant Forest handler contains an unrepresented field")
    try:
        spec = TypedEnchantSpec.from_dict(raw_value)
    except (TypeError, ValueError) as error:
        raise PackError(f"invalid typed Enchant descriptor: {error}") from error
    allowed = (
        TypedEnchantSpec(AuraEnchantSubject.PERMANENT, types_all=("land",), subtypes_any=("forest",)),
        TypedEnchantSpec(AuraEnchantSubject.PERMANENT, subtypes_any=("forest",)),
    )
    if spec not in allowed or spec.to_dict() != raw_value:
        raise PackError("typed Enchant descriptor is outside the closed Enchant Forest domain")
    expected_target = spec.target_schema()
    if ability.target_schema != expected_target or type(ability.target_schema.get("count")) is not int:
        raise PackError("Enchant Forest target schema disagrees with its typed Enchant declaration")
    predicate = lower_object_predicate(
        ObjectQuerySpec(types_all=("land",), subtypes_any=("forest",)).to_dict(),
        zones=["battlefield"],
        controller="any",
        exclude_source=True,
        schema_version=context.schema_version,
    )
    return {"ability": ability.key, "predicate": predicate}


def lower_v6(handler, *, schema_version=6, capabilities=None):
    """Dispatch V3-V5 entry rules, then fail-closed V6 entry extensions."""
    lowered = lower(handler, schema_version=schema_version)
    if lowered is not None or schema_version < 6:
        return lowered
    for helper in (
        lambda h: lower_kicked_entry(h, capabilities=capabilities),
        lambda h: lower_dynamic_self_entry_counter(
            h, schema_version=schema_version, capabilities=capabilities,
        ),
        lambda h: lower_opponent_discard_entry(
            h, schema_version=schema_version, capabilities=capabilities,
        ),
        lambda h: lower_madness_discard(
            h, schema_version=schema_version, capabilities=capabilities,
        ),
    ):
        result = helper(handler)
        if result is not None:
            return result
    return None
