"""Load the verified native rules surface (hard-required, zero missing-native fallbacks)."""
import _quorune_rules_native as native

_EXPECTED = {
    "COMBAT_CAST_WINDOW_ABI": 1,
    "GRAVEYARD_ARRIVAL_BATCH_ABI": 2,
    "STATE_BASED_ABI": 1,
    "LOCKED_EFFECTS_ABI": 1,
    "SCOPED_LAYER_CACHE_ABI": 3,
    "CONVOKE_SEARCH_ABI": 3,
    "MANA_SEARCH_ABI": 3,
    "MANA_SOLVER_ABI": 1,
    "MANA_FUNDING_BUNDLES_ABI": 1,
    "ORDINARY_MANA_PAYMENT_ABI": 1,
    "ORDERED_FIXED_MANA_ABI": 1,
    "UNIT_MANA_QUOTE_ABI": 1,
    "TRIGGERED_MANA_CHOICE_ABI": 1,
    "TARGET_ASSIGNMENT_ABI": 1,
    "LINKED_TARGET_PAIR_ABI": 1,
    "COMMAND_WIRE_ABI": 1,
    "GENERATED_RULES_ABI": 2,
    "GENERATED_WIRE_ABI": 1,
    "GENERATED_DECODERS_ABI": 1,
    "CHARACTERISTIC_READ_COPY_ABI": 2,
    "FROZEN_SLOT_SNAPSHOT_ABI": 1,
    "SELECTIVE_CHARACTERISTIC_ABI": 2,
    "ORACLE_PROGRAM_SELECTION_ABI": 2,
    "TRANSACTION_SNAPSHOT_ABI": 1,
    "EMPTY_TRANSACTION_CARD_FIELDS_ABI": 1,
    "CATALOG_READ_ABI": 1,
    "CANONICAL_WIRE_ABI": 1,
    "CANONICAL_BYTES_ABI": 1,
    "CANONICAL_SEALED_ABI": 1,
    "ACTIVATION_DESCRIPTOR_ABI": 1,
    "RULES_DESCRIPTOR_CACHE_ABI": 1,
    "STATIC_COMPONENT_PRESENCE_ABI": 2,
    "OBJECT_QUERY_ABI": 8,
    "AFFECTED_PERMANENTS_ABI": 1,
    "EFFECTIVE_CARD_CACHE_ABI": 1,
    "OBSERVER_INTEREST_ABI": 1,
    "PROJECTION_DELTA_ABI": 1,
    "CAPABILITY_CLOSURE_ABI": 1,
    "SEMANTIC_INTENT_ABI": 1,
    "PUBLIC_POWER_TOTALS_ABI": 2,
    "THAW_FROZEN_VALUE_ABI": 2,
    "FREEZE_RULES_VALUE_ABI": 1,
    "ABILITY_FRAGMENT_ORDER_ABI": 3,
    "TIME_TRAVEL_ABI": 1,
}
incompatible = tuple(name for name, version in _EXPECTED.items() if getattr(native, name, None) != version)
if incompatible:
    raise ImportError("Incompatible native rules bindings " + ", ".join(incompatible))


_native_same_ordered_objects = native.same_ordered_objects


def same_ordered_objects(current, snapshot):
    """Check membership and order by identity, retaining custom sequence hooks."""
    matches = _native_same_ordered_objects(current, snapshot)
    if matches is not None:
        return matches
    return len(current) == len(snapshot) and all(
        entry is previous for entry, previous in zip(current, snapshot)
    )


def translated_wire(name, owner):
    """Invoke a required generated wire codec export on the native module."""
    return getattr(native, name)(owner)


OBJECT_QUERY_PLAN_FIELDS = (
    "zones",
    ("types_all", "types_any", "excluded_types"),
    ("subtypes_all", "subtypes_any", "excluded_subtypes"),
    ("supertypes_all", "excluded_supertypes"),
    ("colors_all", "colors_any", "colors_none"),
    "colorless",
    "include_phased_out",
)


def packed_object_query(spec):
    return tuple(
        getattr(spec, field) if isinstance(field, str) else tuple(getattr(spec, part) for part in field)
        for field in OBJECT_QUERY_PLAN_FIELDS
    )
