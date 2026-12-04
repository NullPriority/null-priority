from __future__ import annotations

"""Operator-pinned local native ending for one exact consent boundary."""

from copy import deepcopy
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from typing import Any, Mapping

from quorune.loop_native_forecast import NativeForecastBoundary, NativeLoopForecast
from quorune.loop_shortcut import _Proposal
from quorune.record import authoritative_state_hash
from quorune.session import CommanderSession
from quorune.turn_priority_model import PRIORITY_WINDOW_HOLDS_FIELD, PriorityWindowHolds


REFERENCE_FILES = (
    "manifest.json", "semantics.json", "initial-checkpoint.json.gz", "checkpoint.json",
    "commands.jsonl", "decisions.jsonl", "events.jsonl", "plans.json", "opportunities.jsonl",
)
_DIGEST = re.compile(r"[a-f0-9]{64}")
_BRIDGE_FIELDS = (
    "decision_id", "principal", "actor", "action", "payload", "normalized_payload",
    "before_state_hash", "after_state_hash", PRIORITY_WINDOW_HOLDS_FIELD, "shortcut_priority",
)


@dataclass(frozen=True, slots=True)
class LocalPreparedLoop:
    directory: Path
    game_id: str
    revision: int
    endpoint_revision: int
    initial_hash: str
    endpoint_hash: str
    parts: tuple[tuple[str, int], ...]
    files: tuple[tuple[str, str], ...]

    @classmethod
    def load(cls, filename: str, expected_digest: str) -> LocalPreparedLoop:
        path = Path(filename).resolve(strict=True)
        encoded = path.read_bytes()
        if not _DIGEST.fullmatch(expected_digest) or sha256(encoded).hexdigest() != expected_digest:
            raise ValueError("The local prepared loop receipt does not match its operator pin.")
        data = json.loads(encoded)
        required = {"version", "game_id", "revision", "endpoint_revision", "initial_hash",
                    "endpoint_hash", "parts", "files"}
        if (not isinstance(data, dict) or set(data) != required or type(data["version"]) is not int or data["version"] != 1
                or type(data["game_id"]) is not str or not data["game_id"]
                or type(data["revision"]) is not int or data["revision"] < 1
                or type(data["endpoint_revision"]) is not int
                or any(type(data[key]) is not str or not _DIGEST.fullmatch(data[key])
                       for key in ("initial_hash", "endpoint_hash"))
                or not isinstance(data["files"], dict) or set(data["files"]) != set(REFERENCE_FILES)
                or any(type(value) is not str or not _DIGEST.fullmatch(value) for value in data["files"].values())
                or not isinstance(data["parts"], list) or not data["parts"]):
            raise ValueError("The local prepared loop receipt has an unsupported format.")
        parts: list[tuple[str, int]] = []
        for item in data["parts"]:
            if (not isinstance(item, list) or len(item) != 2 or type(item[0]) is not str or not item[0]
                    or type(item[1]) is not int or item[1] < 1):
                raise ValueError("The local prepared loop receipt has an unsupported target sequence.")
            parts.append((item[0], item[1]))
        if len({seat for seat, _ in parts}) != len(parts) or sum(number for _, number in parts) > 200:
            raise ValueError("The local prepared loop receipt has an invalid target bound.")
        return cls(path.parent, data["game_id"], data["revision"], data["endpoint_revision"],
                   data["initial_hash"], data["endpoint_hash"], tuple(parts), tuple(data["files"].items()))

    def preferred_targets(self, session: CommanderSession, view: Mapping[str, Any]) -> tuple[str, ...]:
        if session.state.game_id != self.game_id or session.state.revision != self.revision:
            return ()
        targets = tuple(seat for seat, _ in self.parts)
        if view.get("stage") != "offer" or set(view.get("eligible_targets", ())) != set(targets):
            return ()
        return targets

    def forecast_for(
        self, session: CommanderSession, proposal: _Proposal, holds: Mapping[str, PriorityWindowHolds],
    ) -> NativeLoopForecast | None:
        if (session.state.game_id != self.game_id or session.state.revision != self.revision
                or proposal.stage != "executing" or proposal.wants_hold
                or tuple((part.target, part.repeats) for part in proposal.segments) != self.parts):
            return None
        count = sum(number for _, number in self.parts)
        if (set(proposal.responses) != set(proposal.opponents) or not proposal.opponents
                or any(vote != count for vote in proposal.responses.values())):
            return None
        boundary = NativeForecastBoundary.capture(session, proposal)
        if boundary.state_hash != self.initial_hash or self.endpoint_revision != self.revision + 2 * count:
            raise ValueError("The live loop boundary differs from its prepared reference.")

        with TemporaryDirectory(prefix="quorune-verified-loop-") as directory:
            destination = Path(directory)
            for name, digest in self.files:
                payload = (self.directory / name).read_bytes()
                if sha256(payload).hexdigest() != digest:
                    raise ValueError("A prepared loop record file changed after verification.")
                (destination / name).write_bytes(payload)
            reference = CommanderSession.load(session.card_db, destination, verify_rules=True)

        start = boundary.command_length
        bridge_index = start - 1
        if (bridge_index < 0 or len(reference.commands) != start + 2 * count
                or session.commands[:bridge_index] != reference.commands[:bridge_index]
                or reference.state.game_id != self.game_id or reference.state.revision != self.endpoint_revision
                or reference.record_status != "complete" or not reference.state.game_over
                or reference.state.winner != proposal.pattern.proposer
                or tuple(reference.state.eliminated_players[-len(self.parts):]) != tuple(seat for seat, _ in self.parts)
                or authoritative_state_hash(reference.state) != self.endpoint_hash):
            raise ValueError("The prepared native reference no longer matches the real match prefix or endpoint.")
        live_bridge, recorded_bridge = session.commands[bridge_index], reference.commands[bridge_index]
        if (recorded_bridge.get("action") != "pass"
                or any(live_bridge.get(key) != recorded_bridge.get(key) for key in _BRIDGE_FIELDS)
                or live_bridge.get("after_state_hash") != self.initial_hash):
            raise ValueError("The live priority pass differs from the native reference bridge.")
        recorded_holds = {key: value.to_dict() for key, value in holds.items()}
        if any(row.get(PRIORITY_WINDOW_HOLDS_FIELD, {}) != recorded_holds for row in reference.commands[start:]):
            raise ValueError("The live priority holds differ from the prepared native results.")

        decision_index = len(reference.decisions) - 2 * count
        if decision_index < 1 or boundary.decision_length < decision_index:
            raise ValueError("The prepared native decision journal is incomplete.")
        earlier = decision_index - 1
        reference_bridge = reference.decisions[earlier]
        if (session.decisions[:earlier] != reference.decisions[:earlier]
                or not session.decisions[-1].get("accepted")
                or any(session.decisions[-1].get(key) != reference_bridge.get(key)
                       for key in ("decision_id", "principal", "actor", "action", "payload",
                                   "before_state_hash", "after_state_hash"))):
            raise ValueError("The live priority decision is not the native bridge.")
        # Keep the real transport and provider audit for the bridge, including
        # any intervening rejected attempts. Only the accepted loop tail moves.
        tail = reference.decisions[decision_index:]
        if any(not row.get("accepted") or row.get("actor") != proposal.pattern.proposer
               or row.get("action") != "activate" for row in tail):
            raise ValueError("The prepared native decision tail has non-loop entries.")
        reference.decisions = [
            *session.decisions,
            *(dict(row, sequence=boundary.decision_length + index) for index, row in enumerate(tail, 1)),
        ]
        reference_proposal = replace(proposal, stage="finished", completed_repeats=count)
        forecast = NativeLoopForecast.capture(boundary, reference_proposal, reference)
        return replace(forecast, plans=deepcopy(session.plans))
