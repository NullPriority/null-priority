"""Original end-step poison-qualified private exile ingress."""
from ..native_rules import native
native_poison_private_exile_body = native.native_poison_private_exile_body
from ..controller_creature_keyword_absence import is_controller_end_step_schedule
from ..rules.poison_private_exile import MECHANIC, effect


def poison_private_exile_result(binding, body):
    if ((binding.event.value, binding.active_zone) != ('step.begin','battlefield') or body != binding.body
            or not is_controller_end_step_schedule(binding.event_condition)
            or not native_poison_private_exile_body(' '.join(body.split()))):
        return None
    return ('end-step-poison-private-exile-v1', (effect(),), None, (MECHANIC,)), False
