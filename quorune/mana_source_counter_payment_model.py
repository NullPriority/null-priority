"""Versioned domain contracts for mana costs, payment order and committed tap events."""
from collections.abc import Mapping

MANA_SOURCE_COUNTER_PAYMENT_VERSION_FIELD='mana_source_counter_payment_version'
MANA_COST_ORDER_VERSION_FIELD='mana_cost_order_version'
MANA_AUTO_PAYMENT_PREFERENCE_FIELD = "mana_auto_payment_preference_version"
MANA_AUTO_PAYMENT_PREFERENCE_VERSION = 3
SUPPORTED_MANA_AUTO_PAYMENT_PREFERENCE_VERSIONS = (1, 2, MANA_AUTO_PAYMENT_PREFERENCE_VERSION)


def mana_auto_payment_preference_fields(value):
    if value is None:
        return {}
    if type(value) is not int or value not in SUPPORTED_MANA_AUTO_PAYMENT_PREFERENCE_VERSIONS:
        raise ValueError("Unsupported automatic mana payment preference version")
    return {MANA_AUTO_PAYMENT_PREFERENCE_FIELD: value}


def read_mana_auto_payment_preference_version(data: Mapping):
    if MANA_AUTO_PAYMENT_PREFERENCE_FIELD not in data:
        return None
    value = data[MANA_AUTO_PAYMENT_PREFERENCE_FIELD]
    if value is None:
        raise ValueError("Declared automatic mana payment preference version cannot be null")
    return mana_auto_payment_preference_fields(value)[MANA_AUTO_PAYMENT_PREFERENCE_FIELD]


def mana_source_counter_payment_version(value):
    if value is None:return None
    if type(value) is not int or value!=1:raise ValueError('Unsupported mana source-counter payment version')
    return value


def read_mana_source_counter_payment_version(data: Mapping):
    if MANA_SOURCE_COUNTER_PAYMENT_VERSION_FIELD not in data:return None
    value=data[MANA_SOURCE_COUNTER_PAYMENT_VERSION_FIELD]
    if value is None:raise ValueError('Declared mana source-counter payment version cannot be null')
    return mana_source_counter_payment_version(value)


def mana_source_counter_payment_fields(value):
    version=mana_source_counter_payment_version(value)
    return {} if version is None else {MANA_SOURCE_COUNTER_PAYMENT_VERSION_FIELD:version}


def exact_mana_source_counter_payment(state):
    return mana_source_counter_payment_version(getattr(state,MANA_SOURCE_COUNTER_PAYMENT_VERSION_FIELD,None))==1


def mana_cost_order_version(value):
    if value is None:return None
    if type(value) is not int or value!=1:raise ValueError('Unsupported mana cost-order version')
    return value


def read_mana_cost_order_version(data: Mapping):
    if MANA_COST_ORDER_VERSION_FIELD not in data:return None
    value=data[MANA_COST_ORDER_VERSION_FIELD]
    if value is None:raise ValueError('Declared mana cost-order version cannot be null')
    return mana_cost_order_version(value)


def mana_cost_order_fields(value):
    version=mana_cost_order_version(value)
    return {} if version is None else {MANA_COST_ORDER_VERSION_FIELD:version}


def exact_mana_cost_order(state):
    return mana_cost_order_version(getattr(state,MANA_COST_ORDER_VERSION_FIELD,None))==1


def read_mana_payment_state_versions(data: Mapping) -> dict[str, int | None]:
    return {
        MANA_SOURCE_COUNTER_PAYMENT_VERSION_FIELD: read_mana_source_counter_payment_version(data),
        MANA_COST_ORDER_VERSION_FIELD: read_mana_cost_order_version(data),
        MANA_AUTO_PAYMENT_PREFERENCE_FIELD: read_mana_auto_payment_preference_version(data),
    }


LAND_MANA_TAP_VERSION_FIELD = "land_mana_tap_event_version"
LAND_MANA_TAP_VERSION = 1


def land_mana_tap_event_version(value):
    if value is not None and (type(value) is not int or value != LAND_MANA_TAP_VERSION):
        raise ValueError("Unsupported land mana tap occurrence version")
    return value


def land_mana_tap_event_fields(value):
    version = land_mana_tap_event_version(value)
    return {LAND_MANA_TAP_VERSION_FIELD: version} if version is not None else {}


def read_land_mana_tap_event_version(data: Mapping):
    if LAND_MANA_TAP_VERSION_FIELD not in data:
        return None
    version = data[LAND_MANA_TAP_VERSION_FIELD]
    if version is None:
        raise ValueError("Declared land mana tap occurrence version cannot be null")
    return land_mana_tap_event_version(version)
