"""Public host for semantic choices. Implementations live with their rules domain."""

from .counter_intent_host import CounterIntentMixin
from .permanent_intent_host import PermanentIntentMixin
from .resolution_intent_host import ResolutionIntentMixin
from .zone_intent_host import ZoneIntentMixin


class SemanticChoiceIntentHostMixin(
    PermanentIntentMixin, ZoneIntentMixin, CounterIntentMixin, ResolutionIntentMixin,
):
    """Expose the existing choice operations to the engine and replay hosts."""
