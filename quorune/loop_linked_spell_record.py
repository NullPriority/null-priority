"""Record and replay a bounded linked-spell shortcut."""

from dataclasses import asdict, dataclass
from typing import Any, Mapping

from .card_programs.binding import deck_component_binding_snapshot
from .characteristic_read_frames import pinned_oracle_program_reads
from .loop_linked_spell import LinkedSpellCycle, replay_linked_spell_cycle
from .loop_linked_spell_closure import certify_linked_spell_projection
from .loop_linked_spell_projection import project_linked_spell_repeats
from .loop_shortcut import _MAX_PLAN_REPEATS, _LinkedSpellCycle, _RollbackBoundary
from .mana import MANA_COLORS
from .record_checkpoint import authoritative_state_hash


def _bundle(value):
    if (not isinstance(value, list) or not value or any(
        not isinstance(entry, list) or len(entry) != 2 or entry[0] not in MANA_COLORS
        or type(entry[1]) is not int or entry[1] <= 0 for entry in value
    ) or len({entry[0] for entry in value}) != len(value)):
        raise ValueError("Malformed linked spell mana bundle")
    return tuple(tuple(entry) for entry in value)


@dataclass(frozen=True, slots=True)
class LinkedSpellRecord:
    proposal_id: str
    plan: LinkedSpellCycle
    total: int
    ballots: tuple[tuple[str, int], ...]

    @property
    def repeats(self) -> int:
        return min(count for _, count in self.ballots)

    def encode(self):
        plan = asdict(self.plan)
        plan["pass_order"] = list(self.plan.pass_order)
        plan["gain"] = [list(entry) for entry in self.plan.gain]
        if self.plan.next_gain is None:
            del plan["next_gain"]
        else:
            plan["next_gain"] = [list(entry) for entry in self.plan.next_gain]
        plan["mana_actions"] = [[ref, ability, [list(entry) for entry in bundle]] for ref, ability, bundle in self.plan.mana_actions]
        return {"version": 13, "proposal_id": self.proposal_id, "plan": plan, "total": self.total,
                "ballots": [{"seat": seat, "pass_repeats": count} for seat, count in self.ballots]}

    @classmethod
    def decode(cls, value):
        if (not isinstance(value, dict) or set(value) != {"version", "proposal_id", "plan", "total", "ballots"}
                or type(value["version"]) is not int or value["version"] != 13
                or type(value["proposal_id"]) is not str or not value["proposal_id"]
                or type(value["total"]) is not int or not 3 <= value["total"] <= _MAX_PLAN_REPEATS):
            raise ValueError("Malformed compact linked spell loop")
        plan = value["plan"]
        refs = {"seat", "source", "ability", "original", "original_incarnation"}
        required = refs | {"mana_actions", "gain", "pass_order"}
        if (not isinstance(plan, dict) or not required <= set(plan) <= required | {"next_gain"}
                or any(type(plan[key]) is not str or not plan[key] for key in refs)
                or not isinstance(plan["pass_order"], list) or not plan["pass_order"]
                or any(type(actor) is not str or not actor for actor in plan["pass_order"])
                or plan["pass_order"][0] != plan["seat"] or len(set(plan["pass_order"])) != len(plan["pass_order"])):
            raise ValueError("Malformed compact linked spell plan")
        mana = plan["mana_actions"]
        if not isinstance(mana, list) or not 1 <= len(mana) <= 8 or any(
            not isinstance(entry, list) or len(entry) != 3 or any(type(ref) is not str or not ref for ref in entry[:2])
            for entry in mana
        ) or len({entry[0] for entry in mana}) != len(mana) or any(entry[0] == plan["source"] for entry in mana):
            raise ValueError("Malformed compact linked mana actions")
        ballots = value["ballots"]
        if not isinstance(ballots, list) or not ballots or any(
            not isinstance(row, dict) or set(row) != {"seat", "pass_repeats"} or type(row["seat"]) is not str
            or type(row["pass_repeats"]) is not int or not 3 <= row["pass_repeats"] <= value["total"] for row in ballots
        ):
            raise ValueError("Malformed compact linked spell ballots")
        parsed = LinkedSpellCycle(**{**plan, "pass_order": tuple(plan["pass_order"]), "gain": _bundle(plan["gain"]),
                                     "next_gain": _bundle(plan["next_gain"]) if "next_gain" in plan else None,
                                     "mana_actions": tuple((ref, ability, _bundle(bundle)) for ref, ability, bundle in mana)})
        return cls(value["proposal_id"], parsed, value["total"], tuple((row["seat"], row["pass_repeats"]) for row in ballots))


def _apply_linked_spell_record(session, record: LinkedSpellRecord, holds) -> bool:
    plan = record.plan
    consented = frozenset(session.state.active_seats())
    if (record.repeats < 3 or record.repeats > record.total or tuple(seat for seat, _ in record.ballots)
            != tuple(seat for seat in session.state.active_seats() if seat != plan.seat)):
        return False
    initial = _RollbackBoundary.capture(session)
    accepted = False
    try:
        with pinned_oracle_program_reads(session.engine.semantics), deck_component_binding_snapshot():
            if not replay_linked_spell_cycle(session, plan, consented=consented):
                return False
            if not certify_linked_spell_projection(session.engine, plan):
                return False
            if not project_linked_spell_repeats(session, initial.state, plan, record.repeats - 2, holds):
                return False
            accepted = replay_linked_spell_cycle(session, plan, consented=consented)
            return accepted
    except ValueError:
        return False
    finally:
        if not accepted:
            initial.restore(session)


def execute_with_compact_linked_spell_record(session, proposal, holds) -> bool:
    from .loop_replay_command import replace_with_compact_row

    pattern = proposal.pattern
    if (not isinstance(pattern, _LinkedSpellCycle) or proposal.repeat_count is None or proposal.stage != "executing"
            or set(proposal.responses) != set(proposal.opponents) or not proposal.opponents):
        return False
    record = LinkedSpellRecord(proposal.id, pattern.plan, proposal.repeat_count,
                              tuple((seat, proposal.responses[seat]) for seat in proposal.opponents))
    start = len(session.commands)
    if not _apply_linked_spell_record(session, record, holds):
        return False
    replace_with_compact_row(session, start, session.commands[start:], payload=record.encode(), targets=[],
                             after_hash=authoritative_state_hash(session.state))
    proposal.completed_repeats = record.repeats
    return True


def submit_recorded_linked_spell_loop(engine, command: Mapping[str, Any], principal: str, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = LinkedSpellRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    seat = record.plan.seat
    if (principal != f"pilot:{seat}" or command.get("actor") != seat or pending is None
            or command.get("decision_id") != pending.decision_id):
        raise ValueError("Compact linked spell loop lost its original priority boundary")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    event_count = len(engine.state.events)
    if not _apply_linked_spell_record(session, record, holds):
        raise ValueError("Recorded linked spell loop no longer matches its closed rules scope")
    return ActionResult(True, "Replayed consented linked spell loop", [event.event_id for event in engine.state.events[event_count:]])
