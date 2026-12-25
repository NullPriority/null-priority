"""Original Dragon Eminence compiler adapter."""
from ..native_rules import native
native_eminence_dragon_source = native.native_eminence_dragon_source
native_port_c10_eminence_component = native.native_port_c10_eminence_component

from .eminence_subtype_costs import EminenceSubtypeCostHandler
from .source_references import SourceReferenceSpec


class EminenceDragonCostHandler(EminenceSubtypeCostHandler):
    __slots__ = ()

    def __init__(self):
        super().__init__('dragon')


_HANDLER = EminenceDragonCostHandler()
HANDLER = _HANDLER.handler_id
TEMPLATE = _HANDLER.template


def descriptor():
    return _HANDLER.descriptor()


def compiler_component(text, *, card_name):
    subject = native_eminence_dragon_source(' '.join(text.split()))
    return native_port_c10_eminence_component(subject,card_name,'dragon',SourceReferenceSpec,descriptor)
