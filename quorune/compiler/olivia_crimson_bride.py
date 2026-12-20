"""Lower Olivia, Crimson Bride's tapped-and-attacking GY return + granted legendary Vampire exile."""

from __future__ import annotations

from ..ability_fragments import (
    CURRENT_ABILITY_FRAGMENT_COVERAGE, GrantedTriggeredAbilitySpec, ability_fragment_to_dict,
)
from ..rules.attacking_card_entry import (
    ATTACKING_CARD_ENTRY_CAPABILITY, GRANT_VAMPIRE_EXILE_FIELD, attacking_entry_choice,
)
from ..rules.source_references import SourceReferenceSpec
from ..rules.state_triggers import source_counter_state_exile_effect
from ..state_trigger_model import (
    NO_LEGENDARY_VAMPIRE_EXILE_VERSION, PublicStateTriggerSpec, STATE_TRIGGER_EVENT,
    no_legendary_vampire_condition,
)
from . import regex_working_set as re
from .attached_granted_ability_nodes import GRANTED_TRIGGERED_ABILITY_KIND, attached_granted_program_ability_id
from .ir_model import OracleNode
from .reanimation_templates import fixed_target_reanimation_effect_template


TEMPLATE = "attack-reanimate-attacking-grant-no-legendary-vampire-exile-v1"
GRANTED_TEMPLATE = "granted-no-legendary-vampire-exile-v1"
GRANTED_LABEL = "When you don't control a legendary Vampire, exile this creature."

_PATTERN = re.compile(
    r"Whenever (?P<source>.+?) attacks, return target creature card from your graveyard to the battlefield "
    r"tapped and attacking\. It gains [\"“](?P<granted>When you don['’]t control a legendary Vampire, "
    r"exile this creature\.)[\"”]",
    re.I,
)


def olivia_crimson_bride_nodes(*, record, face_id, node_id, line, material_line, span, source_name, registry, profile):
    match = _PATTERN.fullmatch(material_line.strip())
    if match is None or registry is None or not SourceReferenceSpec(source_name).matches(match.group("source")):
        return None
    reanimation = fixed_target_reanimation_effect_template(
        "Return target creature card from your graveyard to the battlefield tapped."
    )
    if reanimation is None:
        return None
    template, effects, schema, mechanics = reanimation.compiled()
    del template
    state_spec = PublicStateTriggerSpec(no_legendary_vampire_condition(), NO_LEGENDARY_VAMPIRE_EXILE_VERSION)
    dependencies = tuple(sorted({
        ATTACKING_CARD_ENTRY_CAPABILITY,
        "target.revalidate_resolution",
        "trigger.event.normalized_public_action",
        "zone.change.destination_replacement",
        "zone.reanimate.fixed_target",
        "permanent.exile.effect",
        *state_spec.capabilities,
    }))
    closure = registry.closure(dependencies, profile=profile)
    if not closure.trusted or closure.blockers:
        return None
    child_id = f"{node_id}:granted-state:1"
    ability_id = attached_granted_program_ability_id(
        kind=GRANTED_TRIGGERED_ABILITY_KIND, face_id=face_id, line=span.line, node_id=child_id,
    )
    fragment = ability_fragment_to_dict(GrantedTriggeredAbilitySpec(
        ability_id, f"{record.oracle_id}:{ability_id}", STATE_TRIGGER_EVENT, GRANTED_LABEL,
    ))
    move = {
        **effects[0],
        "op": "move",
        "from": "graveyard",
        "destination": "battlefield",
        GRANT_VAMPIRE_EXILE_FIELD: fragment,
    }
    state_deps = tuple(sorted({*state_spec.capabilities, "permanent.exile.effect"}))
    state_closure = registry.closure(state_deps, profile=profile)
    if not state_closure.trusted or state_closure.blockers:
        return None
    return (
        OracleNode(
            node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
            event="creature.attacks", event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
            target_schema=schema, effects=(attacking_entry_choice(move),),
            lowerable=True, exact=True, template_id=TEMPLATE,
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            mechanics=(*mechanics, "cr-603-handling-triggered-abilities"),
            capability_dependencies=dependencies, capability_closure=closure.reachable,
            capability_profile=closure.profile, capability_fingerprint=closure.fingerprint,
        ),
        OracleNode(
            node_id=child_id, kind=GRANTED_TRIGGERED_ABILITY_KIND, text=GRANTED_LABEL, span=span,
            active_zone="battlefield", event=STATE_TRIGGER_EVENT,
            event_condition=state_spec.event_condition(),
            effects=(source_counter_state_exile_effect(),),
            lowerable=True, exact=True, template_id=GRANTED_TEMPLATE,
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            mechanics=("cr-603-handling-triggered-abilities", "fixed-public-state-trigger", "exile"),
            capability_dependencies=state_deps, capability_closure=state_closure.reachable,
            capability_profile=state_closure.profile, capability_fingerprint=state_closure.fingerprint,
        ),
    )
