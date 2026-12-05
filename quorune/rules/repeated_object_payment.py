"""Version-twelve repeated object prices preserve historical codecs."""

from _quorune_rules_native import AffectedSacrificeAlternative


REPEATED_OBJECT_PAYMENT_VERSION = 12
REPEATED_OBJECT_PAYMENT_CAPABILITY = "cost.object.repeated_resolution"


def validate_repeated_object_payment(spec):
    AffectedSacrificeAlternative.validate_repeated(spec)
