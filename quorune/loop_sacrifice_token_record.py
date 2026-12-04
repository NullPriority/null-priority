"""Record and replay a closed, consented sacrifice-token sequence."""

from dataclasses import asdict, dataclass
from typing import Any, Mapping

from .card_programs.binding import deck_component_binding_snapshot
from .characteristic_read_frames import pinned_oracle_program_reads
from .loop_sacrifice_token_closure import certify_sacrifice_token_projection
from .loop_sacrifice_token_projection import project_sacrifice_token_repeats
from .loop_sacrifice_tokens import SacrificeTokenPlan, SacrificeTokenReceipt, replay_sacrifice_token_repeat
from .loop_shortcut import _MAX_PLAN_REPEATS, _RollbackBoundary, _SacrificeTokenCycle
from .mana import MANA_COLORS
from .record_checkpoint import authoritative_state_hash


@dataclass(frozen=True, slots=True)
class SacrificeTokenRecord:
    proposal_id: str
    witness: SacrificeTokenReceipt
    total: int
    ballots: tuple[tuple[str, int], ...]

    @property
    def repeats(self) -> int:
        return min(count for _, count in self.ballots)

    def encode(self) -> dict[str, Any]:
        witness = asdict(self.witness)
        if self.witness.spent_treasure is None:
            del witness["spent_treasure"]
        for member in ("trigger", "pass_order"):
            witness["plan"][member] = list(witness["plan"][member])
        return {"version": 12, "proposal_id": self.proposal_id, "witness": witness, "total": self.total,
                "ballots": [{"seat": seat, "pass_repeats": count} for seat, count in self.ballots]}

    @classmethod
    def decode(cls, value):
        if (not isinstance(value, dict) or set(value) != {"version", "proposal_id", "witness", "total", "ballots"}
                or type(value["version"]) is not int or value["version"] != 12
                or type(value["proposal_id"]) is not str or not value["proposal_id"]
                or type(value["total"]) is not int or not 3 <= value["total"] <= _MAX_PLAN_REPEATS):
            raise ValueError("Malformed compact sacrifice loop")
        witness = value["witness"]
        refs = {"spent", "replacement", "treasure", "added_stack"}
        if isinstance(witness, dict) and "spent_treasure" in witness:
            refs.add("spent_treasure")
        if (not isinstance(witness, dict) or set(witness) != refs | {"plan"}
                or any(type(witness[key]) is not str or not witness[key] for key in refs)):
            raise ValueError("Malformed sacrifice witness")
        plan = witness["plan"]
        keys = {"seat", "source", "ability", "target", "color"}
        if (not isinstance(plan, dict) or set(plan) != keys | {"trigger", "pass_order", "mana_ability"}
                or any(type(plan[key]) is not str or not plan[key] for key in keys)
                or ("spent_treasure" in refs) != (plan["mana_ability"] is None)
                or (plan["mana_ability"] is not None and (type(plan["mana_ability"]) is not str or not plan["mana_ability"]))
                or plan["color"] not in MANA_COLORS
                or not isinstance(plan["trigger"], list) or len(plan["trigger"]) != 2
                or not isinstance(plan["pass_order"], list) or not plan["pass_order"]
                or any(type(ref) is not str or not ref for ref in (*plan["trigger"], *plan["pass_order"]))
                or plan["pass_order"][0] != plan["seat"] or len(set(plan["pass_order"])) != len(plan["pass_order"])):
            raise ValueError("Malformed sacrifice sequence")
        ballot_rows = value["ballots"]
        if not isinstance(ballot_rows, list) or not ballot_rows or any(
            not isinstance(row, dict) or set(row) != {"seat", "pass_repeats"} or type(row["seat"]) is not str
            or type(row["pass_repeats"]) is not int or not 3 <= row["pass_repeats"] <= value["total"] for row in ballot_rows
        ):
            raise ValueError("Malformed sacrifice ballots")
        bound_plan = SacrificeTokenPlan(**{**plan, "trigger": tuple(plan["trigger"]), "pass_order": tuple(plan["pass_order"])})
        return cls(value["proposal_id"], SacrificeTokenReceipt(bound_plan, **{key: witness[key] for key in refs}),
                   value["total"], tuple((row["seat"], row["pass_repeats"]) for row in ballot_rows))


def _apply_sacrifice_token_record(session, record: SacrificeTokenRecord, holds) -> bool:
    witness = record.witness
    consented = frozenset(session.state.active_seats())
    if (record.repeats < 3 or record.repeats > record.total
            or tuple(seat for seat, _ in record.ballots) != tuple(seat for seat in session.state.active_seats()
                                                                 if seat != witness.plan.seat)):
        return False
    initial = _RollbackBoundary.capture(session)
    accepted = False
    try:
        with pinned_oracle_program_reads(session.engine.semantics), deck_component_binding_snapshot():
            first = replay_sacrifice_token_repeat(session, witness, consented=consented)
            if first is None or not certify_sacrifice_token_projection(session.engine, first):
                return False
            projected = project_sacrifice_token_repeats(session, initial.state, first, record.repeats - 2, holds)
            if projected is None:
                return False
            accepted = replay_sacrifice_token_repeat(session, projected, consented=consented) is not None
            return accepted
    except ValueError:
        return False
    finally:
        if not accepted:
            initial.restore(session)


def execute_with_compact_sacrifice_record(session, proposal, holds) -> bool:
    from .loop_replay_command import replace_with_compact_row

    pattern = proposal.pattern
    if (not isinstance(pattern, _SacrificeTokenCycle) or proposal.repeat_count is None or proposal.stage != "executing"
            or set(proposal.responses) != set(proposal.opponents) or not proposal.opponents):
        return False
    record = SacrificeTokenRecord(proposal.id, pattern.witness, proposal.repeat_count,
                                  tuple((seat, proposal.responses[seat]) for seat in proposal.opponents))
    start = len(session.commands)
    if not _apply_sacrifice_token_record(session, record, holds):
        return False
    replace_with_compact_row(session, start, session.commands[start:], payload=record.encode(),
                             targets=[pattern.witness.plan.target], after_hash=authoritative_state_hash(session.state))
    proposal.completed_repeats = record.repeats
    return True


def submit_recorded_sacrifice_token_loop(engine, command: Mapping[str, Any], principal: str, holds):
    from .engine import ActionResult
    from .session import CommanderSession, _state_projector

    record = SacrificeTokenRecord.decode(command.get("payload"))
    pending = engine.state.pending_decision
    seat = record.witness.plan.seat
    if (principal != f"pilot:{seat}" or command.get("actor") != seat or pending is None
            or command.get("decision_id") != pending.decision_id):
        raise ValueError("Compact sacrifice loop lost its original priority boundary")
    session = CommanderSession(engine.card_db, engine, _state_projector(engine.card_db, engine), record_status="in_progress")
    event_count = len(engine.state.events)
    if not _apply_sacrifice_token_record(session, record, holds):
        raise ValueError("Recorded sacrifice loop no longer matches its closed rules scope")
    return ActionResult(True, "Replayed consented sacrifice loop", [event.event_id for event in engine.state.events[event_count:]])
