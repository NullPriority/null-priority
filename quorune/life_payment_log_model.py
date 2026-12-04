"""Replay version for source-attributed life payments."""


LIFE_PAYMENT_LOG_VERSION = 1


def life_payment_log_version(value: int | None) -> int | None:
    if value is not None and (type(value) is not int or value != LIFE_PAYMENT_LOG_VERSION):
        raise ValueError("Unsupported life-payment log version")
    return value
