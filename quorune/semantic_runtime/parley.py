"""Parley shares the public reveal and draw sequence, with printed ordering."""

from dataclasses import dataclass
from typing import Any

from .context import SemanticNodeError
from .intents import IntentPlan

COUNTER_OP = "p2_vigilance_ambassador_parley"
COUNTER_CAPABILITY = "trigger.vigilance.parley_beginning_combat_counters"


def reveal_top_cards(sink):
    from .combat_triggers_02_runtime import _apnap_active_seats

    seats = _apnap_active_seats(sink)
    revealed: list[dict[str, Any]] = []
    nonland_count = 0

    for seat in seats:
        library = sink.state.players[seat].zones.get("library", [])
        if not library:
            continue
        top_card = sink.state.cards.get(library[-1])
        if top_card is None:
            continue
        for viewer in sink.seats:
            if viewer not in top_card.revealed_to:
                top_card.revealed_to.append(viewer)
            if viewer not in top_card.known_to:
                top_card.known_to.append(viewer)
        data = sink._effective_card_data(top_card)
        types, _, _ = sink._type_parts(str(data.get("type_line") or ""))
        is_land = "land" in types
        if not is_land:
            nonland_count += 1
        revealed.append({
            "player": seat,
            "card": top_card.ref,
            "name": top_card.printed_name,
            "oracle_id": top_card.oracle_id,
            "is_land": is_land,
        })
        sink._log(
            seat,
            "library.reveal_top",
            f"{seat} revealed {top_card.printed_name} from the top of their library.",
            {"player": seat, "card": top_card.ref, "name": top_card.printed_name, "is_land": is_land},
            importance=1,
            changed_objects=[top_card.object_id],
            changed_players=[seat],
        )

    return seats, revealed, nonland_count


def draw_for_players(sink, seats, reason):
    drawn_players: list[str] = []
    for seat in seats:
        if sink.state.players[seat].in_game:
            sink.draw(seat, 1, reason=f"{reason} (parley)")
            drawn_players.append(seat)

    return drawn_players


def bind_counter_trigger(item, raw):
    if (set(raw) != {"op", "p2_vigilance_util_version"} or raw.get("op") != COUNTER_OP
            or type(raw.get("p2_vigilance_util_version")) is not int or raw["p2_vigilance_util_version"] != 1
            or item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True
            or item.context.get("event") != "step.begin" or item.context.get("step") != "beginning_combat"
            or not item.source_object_id or not item.context.get("source_logical_object_id")):
        raise SemanticNodeError("Parley requires a bound beginning-of-combat trigger")
    return dict(raw)


@dataclass(frozen=True, slots=True)
class CounterParleyIntent:
    actor: str
    stack_ref: str
    reason: str


@dataclass(frozen=True, slots=True)
class CounterParleyHandler:
    operation: str = COUNTER_OP
    handler_id: str = "trigger.parley.combat-counters.v1"
    schema_version: int = 1
    family: str = "library.parley"
    rule_references: tuple[str, ...] = ("507.1", "603.2", "121.1", "122.1")
    capability_dependencies: tuple[str, ...] = (
        COUNTER_CAPABILITY, "library.top.reveal_each_player_result", "zone.draw.library_to_hand",
        "counter.producer.fixed_effect", "trigger.placement.apnap",
    )

    def lower(self, effect, context):
        if (context.source is None or not context.source.stack_ref
                or type(effect.get("p2_vigilance_util_version")) is not int
                or effect["p2_vigilance_util_version"] != 1 or effect.get("op") != self.operation):
            raise SemanticNodeError("Expected a current Parley trigger")
        actor = context.query.require_active_seat(context.actor)
        intent = CounterParleyIntent(actor, context.source.stack_ref, context.default_reason)
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_counter_trigger(sink, intent):
    from ..counter_placement import CounterPlacementRequest, place_counters

    item = sink.state.stack[-1] if sink.state.stack else None
    if item is None or item.ref != intent.stack_ref or item.controller != intent.actor:
        raise SemanticNodeError("Parley lost its resolving stack item")
    bind_counter_trigger(item, {"op": COUNTER_OP, "p2_vigilance_util_version": 1})
    seats, revealed, count = reveal_top_cards(sink)
    drawn = draw_for_players(sink, seats, intent.reason)
    source = sink.state.cards.get(item.source_object_id)
    if (count and source is not None and source.zone == "battlefield" and not source.phased_out
            and source.logical_object_id == item.context["source_logical_object_id"]):
        place_counters(sink, (CounterPlacementRequest(
            subject_kind="permanent", subject_id=source.object_id, counter_name="+1/+1",
            amount=count, placing_player=intent.actor, source_ref=source.ref,
        ),), reason=intent.reason)
    return {"revealed": tuple(revealed), "nonland_count": count, "drawn_players": tuple(drawn)}
