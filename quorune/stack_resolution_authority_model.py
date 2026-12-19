"""Version and compiler proof identity for stack resolution authority."""

INTRINSIC_COUNTER_PROHIBITION_TEMPLATE = "intrinsic-spell-counter-prohibition-v1"
INTRINSIC_EMPTY_SPELL_ADMISSION = "intrinsic_empty_spell_admission"
COPIED_SPELL_ENTRY_AUTHORITY_VERSION = 2
PERMANENT_ENTRY_IDENTITY_VERSION = 1


def permanent_entry_identity_version(value: object) -> int | None:
    """An absent marker preserves legacy stack-to-permanent replay."""
    if value is None:
        return None
    if type(value) is not int or value != PERMANENT_ENTRY_IDENTITY_VERSION:
        raise ValueError("Unsupported permanent entry identity version")
    return value


def permanent_entry_counter(stack_counter: int, version: int | None) -> int:
    """Identify only the immediate permanent successor of this spell."""
    return stack_counter if permanent_entry_identity_version(version) is None else stack_counter + 1


def read_permanent_entry_identity(record) -> int | None:
    key = "permanent_entry_identity_version"
    if key in record and record[key] is None:
        raise ValueError("Null permanent entry identity version")
    return permanent_entry_identity_version(record.get(key))


def stack_resolution_authority_version(value):
    if value is not None and (type(value) is not int or value not in {1, COPIED_SPELL_ENTRY_AUTHORITY_VERSION}):
        raise ValueError("Unsupported stack resolution authority version")
    return value


def ward_mana_offer_version(value):
    if value is not None and (type(value) is not int or value != 1):
        raise ValueError("Unsupported Ward mana offer version")
    return value


def ward_discard_order_version(value):
    if value is not None and (type(value) is not int or value != 1):
        raise ValueError("Unsupported Ward discard option order version")
    return value
