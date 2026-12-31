"""Original Sphinx Eminence compiler adapter."""
from ..native_rules import native
native_eminence_sphinx_cost_body = native.native_eminence_sphinx_cost_body
native_port_c10_eminence_component = native.native_port_c10_eminence_component

from .eminence_subtype_costs import CAPABILITY, EVENT, EminenceSubtypeCostHandler, runtime_dependencies
from .source_references import SourceReferenceSpec


class EminenceSphinxCostHandler(EminenceSubtypeCostHandler):
    __slots__ = ()

    def __init__(self):
        super().__init__('sphinx')


_HANDLER = EminenceSphinxCostHandler()
HANDLER = _HANDLER.handler_id
TEMPLATE = _HANDLER.template


def descriptor():
    return _HANDLER.descriptor()


def compiler_component(text, *, card_name):
    subject = native_eminence_sphinx_cost_body(' '.join(text.split()))
    return native_port_c10_eminence_component(subject,card_name,'sphinx',SourceReferenceSpec,descriptor)
