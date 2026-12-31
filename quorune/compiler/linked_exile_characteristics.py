from dataclasses import replace
from hashlib import sha256

from ..linked_exile_characteristic_model import CAPABILITY
from ..linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX, LINKED_ABILITY_TIMING
from ..linked_exile_return_model import LINKED_EXILE_RETURN_MECHANIC, LINKED_EXILE_RETURN_OPERATION, LinkedExileReturnSpec
from ..rules.linked_exile_characteristics import descriptor_for_link
from ..rules.linked_exile_return_shapes import linked_ability_exile_node_capabilities
from .dependency_gate import explicit_capabilities_gate
from .linked_exile_play_templates import _normalize as _normalized


_ENTRY = "when this creature enters, you may exile target nontoken creature."
_STATIC = ("as long as a card exiled with this creature is a creature card, this creature has the power, toughness, "
           "and creature types of the last creature card exiled with it. it's still a shapeshifter.")


_STATS = "this creature gets +x/+y, where x is the exiled creature card's power and y is its toughness."
_EQUIPPED = "equipped creature has menace and gets +x/+0, where x is the exiled card's power."


def _modifier_scope(nodes, source_name):
    from ..linked_exile_characteristic_model import EQUIP_LINE, EQUIPPED_POWER, SELF_STATS
    from ..rules.source_references import SourceReferenceSpec
    from .oracle_source_text import without_ability_word_label

    if len(nodes) not in (2, 3):
        return None
    entry, setting = nodes[:2]
    text = _normalized(without_ability_word_label(setting.text) or "")
    if text not in (_STATS, _EQUIPPED):
        return None
    if (entry.kind != "triggered_ability" or entry.event != "permanent.enter.self"
            or entry.event_condition is not None or entry.active_zone != "battlefield"
            or not entry.exact or not entry.lowerable or entry.cost is not None or entry.handlers
            or entry.trigger_limit is not None or setting.kind != "static_ability"
            or setting.event != "continuous" or setting.exact or setting.handlers or setting.effects
            or setting.cost is not None or setting.target_schema is not None
            or tuple(node.span.line for node in nodes) != tuple(range(1, len(nodes) + 1))):
        return None
    producer = _normalized(without_ability_word_label(entry.text) or "")
    if text == _STATS:
        if len(nodes) == 2 and producer == _ENTRY:
            return SELF_STATS
        return None
    source, found, tail = producer.removeprefix("when ").partition(" enters, ")
    if (len(nodes) != 3 or not producer.startswith("when ") or not found
            or not SourceReferenceSpec(source_name).matches(source)
            or tail != "exile up to one target creature."):
        return None
    equip = nodes[2]
    if (equip.text != EQUIP_LINE or equip.kind != "keyword_ability" or equip.event != "continuous"
            or not equip.exact or not equip.lowerable or equip.template_id != "printed-keyword-list-v1"
            or tuple(equip.mechanics) != ("equip",)
            or "attachment.equip.fixed_mana" not in equip.capability_dependencies):
        return None
    return EQUIPPED_POWER


def _paired_modifier(nodes, residuals, scope, *, oracle_id, face, capability_registry, capability_profile):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..linked_exile_characteristic_model import (
        ENTRY_TEMPLATE, SELF_STATS, STATIC_TEMPLATE,
    )
    from ..replacement.immutable import immutable_fingerprint
    from ..rules.linked_exile_characteristics import (
        modifier_descriptor, modifier_entry_effect, modifier_entry_requirements, modifier_pair,
        modifier_static_requirements, modifier_target,
    )
    from .ir_model import append_residual

    entry, setting, *remaining = nodes
    if scope == SELF_STATS:
        original = {"op": "offer_optional_effect", "player": "$controller",
                    "effects": [{"op": "exile_permanent", "card": "$target.0"}]}
    else:
        original = {"op": "exile_permanent_targets", "cards": "$targets", "maximum_targets": 1}
    if (immutable_fingerprint(entry.effects) != immutable_fingerprint([original])
            or immutable_fingerprint(entry.target_schema) != immutable_fingerprint(modifier_target(scope))):
        return nodes
    pair = modifier_pair(oracle_id, face, scope)
    mechanics = (*entry.mechanics, LINKED_EXILE_RETURN_MECHANIC)
    required = modifier_entry_requirements(pair, scope, mechanics)
    settings = modifier_static_requirements(scope)
    options = {"capability_registry": capability_registry, "capability_profile": capability_profile}
    entry_gate = explicit_capabilities_gate((*entry.capability_dependencies, *required), **options)
    static_gate = explicit_capabilities_gate(settings, **options)
    if entry_gate.blockers or static_gate.blockers or entry_gate.closure is None or static_gate.closure is None:
        reason = append_residual(residuals, kind="dependency_contract", text=entry.text, span=entry.span,
                                 reason="An additive exile requires the entire movement and modifier pair",
                                 blockers=tuple(sorted(set(entry_gate.blockers + static_gate.blockers))))
        return [replace(entry, exact=False, lowerable=False, residual_ids=(*entry.residual_ids, reason)),
                setting, *remaining]
    residuals[:] = [r for r in residuals if r.residual_id not in setting.residual_ids]
    return [
        replace(entry, template_id=ENTRY_TEMPLATE, mechanics=mechanics,
                effects=(modifier_entry_effect(pair, scope),), **entry_gate.node_capabilities()),
        replace(setting, template_id=STATIC_TEMPLATE, event="characteristics.evaluate", active_zone="battlefield",
                exact=True, lowerable=True, residual_ids=(), handlers=(modifier_descriptor(pair, scope),),
                runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), **static_gate.node_capabilities()),
        *remaining,
    ]


def paired_linked_exile_characteristics(nodes, residuals, *, source_name, face, capability_registry, capability_profile,
                                         oracle_id=None):
    if scope := _modifier_scope(nodes, source_name):
        if oracle_id is None:
            return nodes
        return _paired_modifier(nodes, residuals, scope, oracle_id=oracle_id, face=face,
                                capability_registry=capability_registry, capability_profile=capability_profile)
    if len(nodes) != 2:
        return nodes
    entry, setting = nodes
    if (_normalized(entry.text).removeprefix("imprint — ") != _ENTRY or _normalized(setting.text) != _STATIC
            or entry.event != "permanent.enter.self" or entry.event_condition is not None or not entry.exact
            or setting.event != "continuous" or entry.target_schema is None):
        return nodes
    if tuple(entry.effects) != ({"op": "offer_optional_effect", "player": "$controller",
                                  "effects": [{"op": "exile_permanent", "card": "$target.0"}]},):
        return nodes
    identity = f"{source_name}:{face}:{entry.span.line}:{setting.span.line}"
    binding = LINKED_ABILITY_BINDING_PREFIX + sha256(identity.encode("utf-8")).hexdigest()[:24]
    exile = {"op": LINKED_EXILE_RETURN_OPERATION, "phase": "exile", "binding_id": binding, "cards": "$targets",
             "spec": LinkedExileReturnSpec(schema_version=3, timing=LINKED_ABILITY_TIMING).to_dict()}
    mechanics = (*entry.mechanics, LINKED_EXILE_RETURN_MECHANIC)
    required = linked_ability_exile_node_capabilities(effects=(exile,), target_schema=entry.target_schema, mechanic_ids=mechanics)
    if not required:
        return nodes
    entry_gate = explicit_capabilities_gate((*entry.capability_dependencies, *required),
        capability_registry=capability_registry, capability_profile=capability_profile)
    setting_gate = explicit_capabilities_gate((CAPABILITY,), capability_registry=capability_registry,
                                            capability_profile=capability_profile)
    if entry_gate.blockers or setting_gate.blockers or entry_gate.closure is None or setting_gate.closure is None:
        return nodes
    residuals[:] = [residual for residual in residuals if residual.residual_id not in setting.residual_ids]
    return [replace(entry, effects=({"op": "offer_optional_effect", "player": "$controller", "effects": [exile]},),
                    template_id="linked-characteristic-exile-v1", mechanics=mechanics,
                    **entry_gate.node_capabilities(closure_is_not_none=True)),
            replace(setting, event="characteristics.evaluate", lowerable=True, exact=True,
                    template_id="linked-exile-static-characteristics-v1",
                    handlers=(descriptor_for_link(binding),), residual_ids=(),
                    **setting_gate.node_capabilities(closure_is_not_none=True))]
