"""Committed public outcomes. Never serialize a receipt, instruction key or random witness wholesale."""

from collections import Counter
from collections.abc import Mapping

from .model import Event
from .rules.secret_number_choices import REVEAL_EVENT

_SEQUENCE = (list, tuple)
_FACES = ("heads", "tails")
_VOTES = {
    "plea_for_power.vote.resolved": ("time", "knowledge"),
    "sail_into_the_west.vote.resolved": ("return", "embark"),
}


def _integer(value):
    return type(value) is int and abs(value) < 2**53


def _die(data):
    sides, result = data.get("sides"), data.get("result")
    if not (_integer(sides) and sides > 0 and _integer(result)):
        return None
    row = {"kind": "die", "sides": sides, "effective": result}
    face, modifier = data.get("natural_result"), data.get("modifier")
    if _integer(face) and 1 <= face <= sides:
        row["natural"] = face
        if _integer(modifier) and face + modifier == result:
            row["modifier"] = modifier
            payment = data.get("paid_adjustment_v1")
            if isinstance(payment, Mapping):
                life, delta = payment.get("life_paid"), payment.get("delta")
                if (_integer(life) and _integer(delta) and life > 0 and abs(delta) <= life
                        and (life - delta) % 2 == 0):
                    row["payment"] = {"life_paid": life, "delta": delta}
    return row


def _coin(data):
    if type(data.get("won")) is bool:
        return {"kind": "coin", "won": data["won"]}
    if data.get("face") not in _FACES:
        return None
    row = {"kind": "coin", "face": data["face"]}
    if data.get("call") in _FACES:
        row["call"] = data["call"]
    for field in ("winner", "loser"):
        seat = data.get(field)
        if isinstance(seat, str) and seat:
            row[field] = seat
    return row


def _pairs(rows):
    return isinstance(rows, _SEQUENCE) and 0 < len(rows) <= 512 and all(
        isinstance(pair, _SEQUENCE) and len(pair) == 2
        and all(isinstance(value, str) and value for value in pair) for pair in rows
    )


def _secret_vote(data):
    ballots, tally, winners = data.get("ballots"), data.get("tally"), data.get("winners")
    if (data.get("voting_finished") is not True or data.get("outcome") not in ("draw_all", "destroy_winners")
            or not isinstance(ballots, _SEQUENCE) or not 0 < len(ballots) <= 512
            or not all(isinstance(pair, _SEQUENCE) and len(pair) == 2 and type(pair[0]) is str and pair[0]
                       and (pair[1] is None or type(pair[1]) is str and pair[1]) for pair in ballots)
            or not isinstance(tally, Mapping) or not isinstance(winners, _SEQUENCE)):
        return None
    refs = {ref for _, ref in ballots if ref is not None}
    if (set(tally) != refs or not all(_integer(count) and count > 0 for count in tally.values())
            or not all(type(ref) is str and ref in refs for ref in winners)):
        return None
    return {"kind": "secret_vote", "ballots": [list(pair) for pair in ballots],
            "tally": dict(tally), "winners": list(winners), "outcome": data["outcome"]}


def _payload(code, data):
    if code == "vault11.votes.revealed":
        return _secret_vote(data)
    if code == "die.roll":
        return _die(data)
    if code == "coin.flip":
        return _coin(data)
    if code == REVEAL_EVENT:
        choices = data.get("display_choices_v1", data.get("choices"))
        if _pairs(choices) and all(value.isascii() and value.isdecimal() for _, value in choices):
            return {"kind": "secret_numbers", "choices": [list(pair) for pair in choices]}
    if code == "planar_vote.result":
        votes = data.get("votes")
        options = ("planeswalk", "chaos")
        if (not isinstance(votes, _SEQUENCE) or not 0 < len(votes) <= 512
                or any(vote not in options for vote in votes) or data.get("choice") not in options):
            return None
        order = data.get("voters_v1", [""] * len(votes))
        if not isinstance(order, _SEQUENCE) or len(order) != len(votes) or not all(isinstance(s, str) for s in order):
            return None
        counts = Counter(votes)
        return {"kind": "public_vote", "ballots": [[s, v] for s, v in zip(order, votes)],
                "tally": {key: counts[key] for key in options}, "outcome": data["choice"]}
    if code in _VOTES:
        options = _VOTES[code]
        ballots = data.get("ballots")
        tally = {key: data.get(key + "_votes") for key in options}
        if (_pairs(ballots) and all(v in options for _, v in ballots) and data.get("outcome") in options
                and all(_integer(count) and count >= 0 for count in tally.values())):
            return {"kind": "public_vote", "ballots": [list(pair) for pair in ballots],
                    "tally": tally, "outcome": data["outcome"]}


def public_outcome(event: Event, projected_code: str) -> dict:
    if event.code != projected_code or not isinstance(event.details, Mapping):
        return {}
    payload = _payload(event.code, event.details)
    if payload is None:
        return {}
    # A legacy singleton cannot safely be joined to another instruction on the same stack.
    group = f"event:{event.event_id}"
    batch = event.details.get("batch_v1")
    if event.code == "die.roll" and _integer(batch) and 0 < batch <= event.event_id:
        group = f"dice:{batch}"
        payload["first_event_id"] = batch
    return {"result_v1": {"event_id": event.event_id, "revision": event.revision,
                          "group": group, "actor": event.actor, "stage": "committed",
                          "audience": "public", **payload}}
