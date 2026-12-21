"""Conditional results of battlefield activations that depend on committed actions."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .context import SemanticNodeError
from .intents import IntentPlan

FREE_CAST = "active_opponent_free_cast_copy_or_draw"
ARTIFACT_REVEAL = "optional_top_artifact_draw_or_source_counters"
ENTRY_COUNTERS = "entered_this_turn_counters_draw"
CAST_DEPS = ("activation.target_active_opponent_free_hand_cast_copy_or_draw",
             "casting.permission.one_shot_exile_without_mana",
             "stack.copy.cast_event_spell", "zone.draw.library_to_hand")
REVEAL_DEPS = ("activation.surveil_two_optional_reveal_artifact_draw_or_counters",
               "library.surveil.fixed_controller", "counter.producer.fixed_effect",
               "zone.draw.library_to_hand")
ENTRY_DEPS = ("activation.counters.entered_this_turn_threshold_draw",
              "counter.placement.mixed_controlled_recipients_plus_one", "zone.draw.library_to_hand")
CONDITIONAL_ACTIVATION_OPS = frozenset((FREE_CAST, ARTIFACT_REVEAL, ENTRY_COUNTERS))


def _require_activation(host, item, op):
    from ..stack_resolution import require_live_resolution_item

    require_live_resolution_item(host, item)
    program = host.semantics.get(item.semantic_key)
    if (item.kind not in {"activated_ability", "activated_ability_copy"}
            or not item.context.get("currently_resolving") or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not program.effects or dict(program.effects[-1]) != {"op": op}):
        raise SemanticNodeError("Expected the original resolving battlefield activation")


def bind_conditional_activation_effect(host, item, raw_effect):
    op = raw_effect["op"]
    if op == ENTRY_COUNTERS and set(raw_effect) == {"op", "player", "_replacement_selections"}:
        _require_activation(host, item, op)
        if raw_effect["player"] != item.controller:
            raise SemanticNodeError("The counter placement controller changed")
        return dict(raw_effect)
    if set(raw_effect) != {"op"} or op not in CONDITIONAL_ACTIVATION_OPS:
        raise SemanticNodeError("Malformed conditional activation")
    _require_activation(host, item, op)
    bound = {"op": op, "player": item.controller}
    if op == FREE_CAST:
        active = host.state.active_player
        if active == item.controller or list(item.targets) != [active] or active not in host.active_seats:
            raise SemanticNodeError("The target must be the active opponent")
        bound.update(player=active, beneficiary=item.controller)
    elif op == ARTIFACT_REVEAL:
        bound.update(source_id=item.source_object_id,
                     incarnation=item.context.get("source_logical_object_id"))
    return bound


@dataclass(frozen=True, slots=True)
class HandCastIntent:
    actor: str
    stack_ref: str
    options_fingerprint: str
    response: FrozenMap
    replacement_selections: tuple = ()

    def __post_init__(self):
        if (not all(type(value) is str and value for value in (self.actor, self.stack_ref))
                or type(self.options_fingerprint) is not str or len(self.options_fingerprint) != 64
                or not set(self.options_fingerprint) <= set("0123456789abcdef")
                or not isinstance(self.response, FrozenMap) or not isinstance(self.replacement_selections, tuple)):
            raise ValueError("Malformed resolving hand cast")

    def identity(self):
        return {"actor": self.actor, "stack_ref": self.stack_ref,
                "options_fingerprint": self.options_fingerprint, "response": thaw_value(self.response)}


def validate_active_hand_cast_identity(value):
    if (not isinstance(value, Mapping) or set(value) != {"actor", "stack_ref", "options_fingerprint", "response"}
            or not isinstance(value["response"], Mapping)):
        raise ValueError("The resolving hand cast identity is malformed")
    return HandCastIntent(value["actor"], value["stack_ref"], value["options_fingerprint"],
                          FrozenMap(value["response"])).identity()


@dataclass(frozen=True, slots=True)
class RevealTopIntent:
    actor: str
    top_identity: str


@dataclass(frozen=True, slots=True)
class EntryCountersIntent:
    actor: str
    source_ref: str | None
    reason: str
    replacement_selections: tuple = ()


@dataclass(frozen=True, slots=True)
class EntryCountersHandler:
    operation: str = ENTRY_COUNTERS
    handler_id: str = "activation.entered-this-turn-counters-draw.v1"
    schema_version: int = 1
    family: str = "counter.placement"
    rule_references: tuple = ("122.1", "121.1", "608.2c")
    capability_dependencies: tuple = ENTRY_DEPS

    def lower(self, effect, context):
        payload = dict(effect)
        selections = payload.pop("_replacement_selections", ())
        if context.source is None or payload != {"op": self.operation, "player": context.actor}:
            raise SemanticNodeError("Expected an activated counter placement")
        if not isinstance(selections, (tuple, list)) or any(
                not isinstance(value, (Mapping, str)) for value in selections):
            raise SemanticNodeError("Malformed counter replacement selections")
        frozen = tuple(FrozenMap(value) if isinstance(value, Mapping) else value for value in selections)
        return IntentPlan(self.operation, self.handler_id, (
            EntryCountersIntent(context.actor, context.source.card_ref, context.default_reason, frozen),
        ))


def _hand_pairs(host, item, actor):
    from ..drawing.captured_hand_casting import _hand_cast_pairs
    from ..discover_model import discover_options_fingerprint

    _require_activation(host, item, FREE_CAST)
    if (actor != host.state.active_player
            or actor == item.controller or list(item.targets) != [actor] or actor not in host.active_seats):
        raise GameRuleError("The active opponent's cast permission expired")
    pairs = []
    for oid in host.state.players[actor].zones["hand"]:
        card = host.state.cards[oid]
        if card.owner != actor or card.zone != "hand":
            raise GameRuleError("The offered card left its owner's hand")
        for public, canonical, source in _hand_cast_pairs(host, actor, card):
            # Invalidate old offers even if the same physical card left and returned.
            binding = {"stack": item.ref, "actor": actor, "incarnation": card.logical_object_id,
                       "option": public["id"]}
            option = {**public, "id": "hand-cast:" + discover_options_fingerprint((binding,))}
            pairs.append((option, canonical, source))
    return tuple(pairs)


def active_hand_cast_options(host, *, item, actor, effect):
    if effect.get("player") != actor or item is None or effect.get("beneficiary") != item.controller:
        raise GameRuleError("The casting player changed")
    return tuple(public for public, _, _ in _hand_pairs(host, item, actor))


def _cast(host, intent):
    from ..discover_model import discover_options_fingerprint
    from ..drawing.captured_hand_casting import _commit_selected_cast

    item = next((item for item in host.state.stack if item.ref == intent.stack_ref), None)
    pairs = _hand_pairs(host, item, intent.actor)
    if discover_options_fingerprint(tuple(public for public, _, _ in pairs)) != intent.options_fingerprint:
        raise GameRuleError("The offered hand spells changed")
    _commit_selected_cast(host, item, intent, pairs)


def _reveal(host, intent):
    from ..rules.murmurs_from_beyond import reveal_top_cards

    library = host.state.players[intent.actor].zones["library"]
    if not library or host.state.cards[library[-1]].logical_object_id != intent.top_identity:
        raise GameRuleError("The top card changed before being revealed")
    top = host.state.cards[library[-1]]
    reveal_top_cards(host, controller=intent.actor, count=1)
    host._log(intent.actor, "library.reveal", f"{intent.actor} revealed {top.printed_name}.",
              {"objects": [top.ref], "names": [top.printed_name]}, importance=2,
              changed_objects=[top.object_id], changed_players=[intent.actor])


def _entry_counters(host, intent):
    from ..counter_placement import CounterPlacementRequest, place_counters
    from ..rules.committed_quantity_followups import CommittedQuantityFollowup

    requests = []
    # A restored checkpoint may rebuild the cards mapping in a different
    # insertion order. Keep placement receipts in the same order on replay.
    for card in sorted(host.state.cards.values(), key=lambda card: card.object_id):
        if (card.zone != "battlefield" or card.controller != intent.actor or card.phased_out
                or not card.entered_battlefield_turn_sequence
                or card.entered_battlefield_turn_sequence != host.state.turn_sequence):
            continue
        types, _, _ = host._type_parts(host._effective_card_data(card)["type_line"])
        if "creature" in {t.casefold() for t in types}:
            requests.append(CounterPlacementRequest("permanent", card.object_id, "+1/+1", 1,
                                                    intent.actor, intent.source_ref))
    results = place_counters(host, tuple(requests), reason=intent.reason,
                             selections=intent.replacement_selections) if requests else ()
    count = sum(row.placed for row in results if row.counter_name == "+1/+1")
    draw = FrozenMap({"op": "draw", "player": intent.actor, "count": 1})
    return CommittedQuantityFollowup((draw,) if count >= 2 else ())


def execute_conditional_activation_intent(sink, intent):
    if isinstance(intent, HandCastIntent):
        return intent.actor, _cast(sink, intent)
    if isinstance(intent, RevealTopIntent):
        return intent.actor, _reveal(sink, intent)
    if isinstance(intent, EntryCountersIntent):
        return intent.actor, _entry_counters(sink, intent)
    raise TypeError("Unknown conditional activation intent")


CONDITIONAL_ACTIVATION_INTENT_TYPES = (HandCastIntent, RevealTopIntent, EntryCountersIntent)
CONDITIONAL_ACTIVATION_HANDLERS = (EntryCountersHandler(),)
