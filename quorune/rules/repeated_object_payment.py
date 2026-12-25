"""Version-twelve repeated object prices preserve historical codecs."""

from ..native_rules import native
AffectedSacrificeAlternative = native.AffectedSacrificeAlternative


REPEATED_OBJECT_PAYMENT_VERSION = 12
REPEATED_OBJECT_PAYMENT_CAPABILITY = "cost.object.repeated_resolution"


def validate_repeated_object_payment(spec):
    AffectedSacrificeAlternative.validate_repeated(spec)
