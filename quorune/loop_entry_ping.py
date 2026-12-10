"""Compose a fixed public creature-entry damage effect with a closed loop."""

from dataclasses import dataclass

from .loop_rule_closure import fixed_loop_activation


@dataclass(frozen=True, slots=True)
class EntryPing:
    source: str
    program: str
    amount: int
    opponents: tuple[str, ...]

    def safe_repeats(self, state) -> int:
        return min((state.players[seat].life - 1) // self.amount for seat in self.opponents)

    def matches_program(self, card, program) -> bool:
        return (
            card.ref == self.source and program.key == self.program
            and program.active_zone == "battlefield" and program.event == "creature.enter"
            and program.event_condition == {"field": "controller", "op": "eq", "value": "$source.controller"}
            and not program.handlers and not program.target_schema and program.trigger_limit is None
            and program.effects == [{"op": "damage_each_opponent", "source": "$source", "amount": self.amount}]
        )

    def matches_facts(self, facts, seat, incarnation) -> bool:
        return tuple((fact.kind, fact.actor, fact.target, fact.target_kind, fact.object_incarnation, fact.amount)
                     for fact in facts) == (
            *(("player_lost_life", None, target, "player", None, self.amount) for target in self.opponents),
            *(("player_damaged", seat, target, "player", incarnation, self.amount) for target in self.opponents),
        )


def off_board_programs_are_inert(programs) -> bool:
    """No alternative casting or activation conditions may depend on a life delta."""
    return all(
        (program.event == "intrinsic_ability" and not program.effects and not program.handlers)
        or (program.event in {"resolve", "continuous"} and not program.effects and not program.handlers
            and not program.event_condition)
        for program in programs
    )


def life_independent_activation(program) -> bool:
    if program.event_condition or program.target_schema or not fixed_loop_activation(program):
        return False
    for handler in program.handlers:
        ability = handler.get("ability") or handler.get("move", {}).get("ability", {})
        if ability.get("target_schema") or ability.get("generic_reduction_per_legendary_creature"):
            return False
    return True


def observed_entry_ping(before, after, seat, *, life_gain=None) -> EntryPing | None:
    if before.players.keys() != after.players.keys():
        return None
    events = after.events[len(before.events):]
    hits = [event for event in events if event.code == "effect.damage"]
    if len(hits) != 1 or hits[0].actor != seat or "spectator" not in hits[0].visibility:
        return None
    hit, = hits
    info = hit.details
    opponents = tuple(actor for actor in before.active_seats() if actor != seat)
    amount = info.get("assigned_amount")
    damage = info.get("damage_events")
    if (type(amount) is not int or amount <= 0 or not opponents or info.get("opponents") != list(opponents)
            or info.get("dealt_amount") != amount * len(opponents)
            or not isinstance(damage, list) or any(not isinstance(row, dict) for row in damage)
            or tuple(row.get("target") for row in damage) != opponents):
        return None
    source = damage[0].get("source")
    card = next((card for card in before.cards.values() if card.ref == source), None)
    if (card is None or card.zone != "battlefield" or card.controller != seat or card.face_down or card.phased_out
            or any(
                row.get("source") != source or row.get("source_logical_object_id") != card.logical_object_id
                or row.get("source_keywords") != [] or row.get("target_kind") != "player" or row.get("combat") is not False
                or row.get("amount") != amount or row.get("assigned_amount") != amount
                or row.get("prevented_amount") != 0 or row.get("applied_effects")
                for row in damage
            )
            or any(after.players[target].life != before.players[target].life - amount
                   + (life_gain.amount if life_gain is not None and life_gain.seat == target else 0)
                   or after.players[target].life <= 0 for target in opponents)):
        return None
    match = [event.details for event in events if event.code == "stack.trigger"
             and event.actor == seat and "spectator" in event.visibility
             and event.details.get("source") == source and event.details.get("event") == "creature.enter"]
    if len(match) != 1 or any(type(match[0].get(field)) is not str or not match[0][field]
                              for field in ("semantic_program", "stack")):
        return None
    next_resolution = next((event.details for event in events
                            if event.event_id > hit.event_id and event.code == "stack.resolve"), {})
    if (next_resolution.get("stack") != match[0].get("stack")
            or next_resolution.get("effects") != [{"op": "damage_each_opponent", "source": "$source", "amount": amount}]):
        return None
    return EntryPing(source, match[0]["semantic_program"], amount, opponents)


@dataclass(frozen=True, slots=True)
class OpposingEntryGain:
    source: str
    program: str
    seat: str
    amount: int

    def effect(self):
        return {"op": "life", "player": "$controller", "delta": self.amount}

    def matches_program(self, card, program) -> bool:
        return (
            (card.ref, program.key, card.controller) == (self.source, self.program, self.seat)
            and program.active_zone == "battlefield" and program.event == "creature.enter"
            and program.event_condition == {"field": "card", "op": "ne", "value": "$source.ref"}
            and not program.handlers and not program.target_schema and program.trigger_limit is None
            and program.effects == [self.effect()]
        )

    def matches_stack(self, state, item) -> bool:
        card = state.cards.get(item.source_object_id)
        return (card is not None and item.kind == "triggered_ability" and not item.targets and not item.modes
                and (card.ref, item.semantic_key, item.controller) == (self.source, self.program, self.seat))

    def matches_fact(self, fact) -> bool:
        return (fact.kind, fact.actor, fact.target, fact.target_kind, fact.object_incarnation, fact.amount) == (
            "player_gained_life", None, self.seat, "player", None, self.amount,
        )


def observed_opposing_entry_gain(before, after, seat) -> OpposingEntryGain | None:
    events = after.events[len(before.events):]
    gains = [event for event in events if event.code == "effect.life"]
    if len(gains) != 1:
        return None
    gain, = gains
    actor, details = gain.actor, gain.details
    amount = details.get("delta")
    if (actor == seat or actor not in before.active_seats() or details.get("player") != actor
            or type(amount) is not int or amount < 1 or amount != details.get("requested_delta")
            or details.get("replacement_journal") != [] or "spectator" not in gain.visibility):
        return None
    resolution = next((event for event in events if event.event_id > gain.event_id and event.code == "stack.resolve"), None)
    if resolution is None or resolution.actor != actor or "spectator" not in resolution.visibility:
        return None
    trigger = next((event for event in events if event.event_id < gain.event_id and event.code == "stack.trigger"
                    and event.details.get("stack") == resolution.details.get("stack")), None)
    if (trigger is None or trigger.actor != actor or trigger.details.get("event") != "creature.enter"
            or "spectator" not in trigger.visibility):
        return None
    source, program = trigger.details.get("source"), trigger.details.get("semantic_program")
    if type(source) is not str or not source or type(program) is not str or not program:
        return None
    witness = OpposingEntryGain(source, program, actor, amount)
    if resolution.details.get("effects") != [witness.effect()]:
        return None
    return witness
