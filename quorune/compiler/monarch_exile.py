"""CR 610.3 duration ending on an opposing monarch transition."""

from .direct_target import direct_permanent_target_spec
from ..linked_exile_return_model import (
    LINKED_EXILE_RETURN_MECHANIC, LinkedExileReturnSpec, OPPONENT_MONARCH_VERSION,
)


def monarch_exile_pair():
    schema = direct_permanent_target_spec("target creature an opponent controls").to_target_schema()
    spec = LinkedExileReturnSpec(schema_version=OPPONENT_MONARCH_VERSION, timing="opponent_monarch")
    common = {"op": "linked_exile_return", "binding_id": "blink:opponent-monarch", "spec": spec.to_dict()}
    return "conditional-opponent-monarch-exile-v1", (
        dict(common, phase="exile", cards="$targets"),
        dict(common, phase="return"),
    ), schema, (LINKED_EXILE_RETURN_MECHANIC, "cr-115-targets")
