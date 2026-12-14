"""CR 502.3 choose a permanent type before applying simultaneous untap limits."""

from dataclasses import dataclass, replace

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, immutable_fingerprint, thaw_value
from ..semantic_runtime.context import SemanticNodeError
from ..untap_selection import _snapshot, begin_limited_untap_choice

TYPES = ("artifact", "creature", "land")
HANDLER = "participation.untap-step.choose-type.v1"


def descriptor():
    return {"handler_id": HANDLER, "schema_version": 1, "event": "untap.step",
            "source_state": "untapped", "choose_types": list(TYPES)}


@dataclass(frozen=True, slots=True)
class UntapTypeChoiceHandler:
    handler_id: str = HANDLER
    family: str = "participation.untap_step.choose_type"
    schema_version: int = 1
    event: str = "untap.step"
    capability_dependencies: tuple = ("untap.step.fixed_selection_limit",)
    rule_references: tuple = ("502.3",)

    def validate(self, value):
        if immutable_fingerprint(value) != immutable_fingerprint(descriptor()):
            raise SemanticNodeError("Untap type restriction requires the complete choice set")
        return TYPES

    def lower(self, value, context):
        # A type choice must precede the numeric and optional untap decisions.
        self.validate(value)
        return ()


def _sources(host):
    from ..semantic_runtime.untap_steps import _active_step_programs
    return sorted(source.ref for source, program in _active_step_programs(host, "untap.step")
                  if not source.tapped for rule in program.handlers
                  if rule.get("handler_id") == HANDLER and UntapTypeChoiceHandler().validate(rule))


def _frame(host, sources, waiting):
    return {"sources": sources, "turn": host.state.turn_sequence, "actor": host.state.active_player,
            "snapshot": [thaw_value(v) for v in _snapshot(host)], "waiting": [v.to_dict() for v in waiting]}


def begin_type_choices(host, waiting):
    sources = _sources(host)
    if not sources:
        return False
    actor = host.state.active_player
    host.state.priority_player = None
    fields = {f"type_{i}": {"type": "enum", "required": True, "legal_values": list(TYPES),
                            "label": f"Permanent type ({ref})"} for i, ref in enumerate(sources)}
    host.permissions.issue(kind="untap.optional_source", role="pilot", actors=[actor],
        allowed_actions=["choose"], payload_by_actor={actor: {
            "prompt": "Choose which permanent type can untap.",
            "legal_actions": [{"id": "choose", "action": "choose", "label": "Choose type",
                               "choice_schema": fields}]}},
        continuation={"untap_types": _frame(host, sources, waiting)})
    return True


def constrain_plan(host, plan, choices):
    from ..object_query import object_query_result
    sources = _sources(host)
    if (not sources or not isinstance(choices, dict)
            or set(choices) != {f"type_{i}" for i in range(len(sources))}
            or any(value not in TYPES for value in choices.values())):
        raise GameRuleError("Choose one legal permanent type for each restriction")
    prohibited = set(plan.prohibited_object_ids)
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != plan.active_player:
            continue
        data = host._effective_card_data(card)
        row = object_query_result(card, data, type_parts=host._type_parts(str(data.get("type_line") or "")),
                                  known_to_actor=True, attached_to_ref=None)
        if not set(choices.values()).issubset(row.types):
            prohibited.add(card.object_id)
    return replace(plan, prohibited_object_ids=tuple(sorted(prohibited)),
                   optional_object_ids=tuple(v for v in plan.optional_object_ids if v not in prohibited))


def complete_type_choices(host, decision):
    from ..optional_untap import _held_trigger
    from ..semantic_runtime.untap_steps import current_untap_step_plan
    actor = host.state.active_player
    frame = decision.continuation["untap_types"]
    if (decision.actors != [actor] or host.state.step != "untap" or not isinstance(frame, dict)
            or not isinstance(frame.get("waiting"), list)):
        raise GameRuleError("Untap type choice no longer available")
    waiting = [_held_trigger(FrozenMap(v)) for v in frame["waiting"]]
    if immutable_fingerprint(frame) != immutable_fingerprint(_frame(host, _sources(host), waiting)):
        raise GameRuleError("Untap type sources or subjects changed")
    choices = {k:v for k,v in decision.responses.get(actor, {}).items() if k.startswith('type_')}
    plan = constrain_plan(host, current_untap_step_plan(host, actor), choices)
    begin_limited_untap_choice(host, plan, waiting, chosen_types=choices)
