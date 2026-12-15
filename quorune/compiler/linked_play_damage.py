"""Pair an untargeted graveyard exile with its intervening play trigger."""
from dataclasses import replace
from hashlib import sha256

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX
from ..rules import linked_play_damage as rules
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate


def pair_play_damage(nodes, residuals, *, source_name, oracle_id, face_id, capability_registry, capability_profile):
    if not any("shares a card type with the exiled card" in node.text.casefold() for node in nodes):
        return nodes
    source = SourceReferenceSpec(source_name).regex_pattern
    entries = [node for node in nodes if re.fullmatch(
        rf"When (?:{source}|this creature) enters, exile a card from a graveyard\.", node.text, re.I)]
    readers = [node for node in nodes if re.fullmatch(
        rf"Whenever a player plays a land or casts a spell, if it shares a card type with the exiled card, "
        rf"(?:{source}|this creature) deals 2 damage to that player\.", node.text, re.I)]
    if len(entries) != 1 or len(readers) != 1:
        return nodes
    entry, reader = entries[0], readers[0]
    identity = f"{oracle_id}:{face_id}:{entry.span.line}:{reader.span.line}"
    pair = LINKED_ABILITY_BINDING_PREFIX + sha256(identity.encode()).hexdigest()[:24]
    lowered = {}
    for node, needs, event, condition, effect, template, coverage in (
        (entry, rules.PRODUCER, "permanent.enter.self", None, rules.entry_effect(pair), rules.ENTRY, ()),
        (reader, rules.OBSERVER, "land.played", rules.condition(pair), rules.damage(), rules.READER,
         ("fixed_multi_event_subscription", "intervening_condition")),
    ):
        gate = explicit_capabilities_gate(needs, capability_registry=capability_registry,
                                          capability_profile=capability_profile)
        if gate.blockers or not gate.closure:
            return nodes
        lowered[node.node_id] = replace(
            node, kind="triggered_ability", active_zone="battlefield", event=event, event_condition=condition,
            effects=(effect,), template_id=template, exact=True, lowerable=True, residual_ids=(),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, *coverage),
            capability_dependencies=gate.capabilities, capability_closure=gate.closure.reachable,
            capability_profile=gate.closure.profile, capability_fingerprint=gate.closure.fingerprint,
        )
    retired = set(entry.residual_ids).union(reader.residual_ids)
    residuals[:] = [row for row in residuals if row.residual_id not in retired]
    return [lowered.get(node.node_id, node) for node in nodes]
