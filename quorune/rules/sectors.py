"""Space sculptor (CR 702.158 and 704.5u)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ..characteristic_read_frames import read_characteristic_fields
from ..errors import GameRuleError
from ..keyword_abilities import normalized_characteristic_keywords
from ..model import CardInstance
from ..semantic_choices.model import ScalarChoice


class Sector(StrEnum):
    ALPHA = "alpha"
    BETA = "beta"
    GAMMA = "gamma"


_FIELD = "sector_designation"
SCULPTOR_KEYWORD = "space sculptor"


def _parse(value: object) -> Sector:
    if type(value) is not str:
        raise GameRuleError("Expected a sector name")
    try:
        return Sector(value)
    except ValueError as exc:
        raise GameRuleError("Unknown sector") from exc


def designation(card: CardInstance) -> Sector | None:
    if card.zone != "battlefield" or card.phased_out or _FIELD not in card.annotations:
        return None
    row = card.annotations[_FIELD]
    if (type(row) is not dict or set(row) != {"subject", "sector"}
            or type(row["subject"]) is not str):
        raise GameRuleError("Malformed sector designation")
    if row["subject"] != card.logical_object_id:
        return None
    return _parse(row["sector"])


def _matches_sector(left: Sector | None, right: Sector | None) -> bool:
    return left is not None and left == right


def same_sector(first: CardInstance, second: CardInstance) -> bool:
    return _matches_sector(designation(first), designation(second))


@dataclass(frozen=True, slots=True)
class _Permanent:
    card: CardInstance
    creature: bool
    sculptor: bool
    sector: Sector | None


def _battlefield(host, *, marked=None):
    seen = set()
    for seat in host.active_seats:
        for key in host.state.players[seat].zones["battlefield"]:
            if key in seen:
                raise GameRuleError("Duplicate sector battlefield member")
            seen.add(key)
            card = host.state.cards.get(key)
            if card is None or card.object_id != key:
                raise GameRuleError("Inconsistent sector battlefield identity")
            if card.zone != "battlefield":
                continue
            # Remember existing durations only. Phased-out permanents cannot
            # count as holders, receive choices, or participate in comparisons.
            if marked is not None and _FIELD in card.annotations:
                marked.append(card)
            if card.phased_out:
                continue
            data = read_characteristic_fields(host, card, ("type_line", "keywords"))
            types, _, _ = host._type_parts(str(data.get("type_line") or ""))
            yield _Permanent(card, "creature" in types,
                             SCULPTOR_KEYWORD in normalized_characteristic_keywords(data),
                             designation(card))


def creatures_in_sector(host, choice: str) -> tuple[str, ...]:
    sector = _parse(choice)
    return tuple(row.card.object_id for row in _battlefield(host)
                 if row.creature and _matches_sector(row.sector, sector))


class SectorInstruction(StrEnum):
    """Closed set of untargeted instructions using sector designations."""

    BLOCK = "sector_block_this_turn"
    COUNTER = "sector_put_plus_one"
    DESTROY = "sector_destroy_creatures"

    def effect(self) -> dict[str, str]:
        return {"op": self.value}


def sector_choice() -> ScalarChoice:
    return ScalarChoice("choice", legal_values=tuple(item.value for item in Sector))


def sector_members(host, choice: str) -> frozenset[tuple[str, str, str]]:
    """Snapshot current battlefield identities, never client-supplied recipients."""
    members = []
    for key in creatures_in_sector(host, choice):
        card = host.state.cards.get(key)
        if (card is None or card.object_id != key or designation(card) != choice
                or any(type(part) is not str or not part for part in
                       (key, card.logical_object_id, card.ref))):
            raise GameRuleError("Stale sector member")
        members.append((key, card.logical_object_id, card.ref))
    if any(len({row[i] for row in members}) != len(members) for i in range(3)):
        raise GameRuleError("Ambiguous sector member")
    return frozenset(members)


SCULPTOR_LKI = "space_sculptor_lki"
_ABILITY_KINDS = {"activated_ability", "activated_ability_copy", "triggered_ability", "triggered_ability_copy"}


def _ability_source(source_id, context):
    from ..damage_source import DamageSourceSnapshot
    from .stack_damage_sources import SOURCE_DAMAGE_CONTEXT

    identity = context.get("source_logical_object_id")
    facts = None
    if SOURCE_DAMAGE_CONTEXT in context:
        facts = DamageSourceSnapshot.from_dict(context[SOURCE_DAMAGE_CONTEXT])
        if (facts.object_id != source_id or
                context.get("source_logical_object_id", facts.logical_object_id) != facts.logical_object_id):
            raise GameRuleError("Sector ability source changed")
        identity = facts.logical_object_id
    if SCULPTOR_LKI in context:
        marker = context[SCULPTOR_LKI]
        if (type(marker) is not list or len(marker) != 3 or type(marker[2]) is not bool
                or type(source_id) is not str or not source_id
                or type(identity) is not str or not identity
                or marker[:2] != [source_id, identity]):
            raise GameRuleError("Malformed space sculptor source identity")
    return identity, facts


def sculptor_departures(host, frames, departing):
    """Seal only the public keyword and its source incarnation."""
    updates = {}
    for frame in frames:
        if frame.get("kind") not in _ABILITY_KINDS:
            continue
        context = frame.get("context", {})
        source_id = frame.get("source_object_id")
        identity, facts = _ability_source(source_id, context)
        key = (source_id, identity)
        card = departing.get(key)
        if card is None or getattr(card, "zone", None) != "battlefield":
            continue
        data = read_characteristic_fields(host, card, ("keywords",))
        present = SCULPTOR_KEYWORD in normalized_characteristic_keywords(data)
        if present or SCULPTOR_LKI in context or (facts and SCULPTOR_KEYWORD in facts.keywords):
            updates[frame["ref"]] = [*key, present]
    return updates


def _ability_retains(host) -> bool:
    # Reuse represented source LKI. An ability keeps existing designations,
    # but can never create new ones or move its controller into the last group.
    retains = False
    for item in host.state.stack:
        if (item.kind not in _ABILITY_KINDS
                or item.controller not in host.active_seats):
            continue
        identity, facts = _ability_source(item.source_object_id, item.context)
        source = host.state.cards.get(item.source_object_id)
        if source is not None and source.logical_object_id == identity and not source.phased_out:
            if source.zone == "battlefield":
                # Already evaluated by _battlefield.
                continue
            if facts is not None:
                data = read_characteristic_fields(host, source, ("keywords",))
                retains |= SCULPTOR_KEYWORD in normalized_characteristic_keywords(data)
            elif SCULPTOR_LKI in item.context:
                retains |= item.context[SCULPTOR_LKI][2]
        elif SCULPTOR_LKI in item.context:
            retains |= item.context[SCULPTOR_LKI][2]
        elif facts is not None:
            retains |= SCULPTOR_KEYWORD in facts.keywords
    return retains


@dataclass(frozen=True, slots=True)
class _Prompt:
    actor: str
    card: CardInstance
    frame: dict

    def payload(self):
        choices = tuple(item.value for item in Sector)
        schema = sector_choice().choice_schema()
        return {self.actor: {
            "prompt": f"Choose a sector for {self.card.ref}.",
            "card": self.card.ref,
            "options": [{"id": key, "label": key.title()} for key in choices],
            "legal_actions": [{"id": "choose", "action": "choose",
                               "label": "Choose a sector", "choice_schema": schema}],
        }}


def _next(host, rows: tuple[_Permanent, ...], holders: set[str]) -> _Prompt | None:
    order = tuple(host.apnap_order())
    if (len(set(order)) != len(order) or len(order) != len(host.active_seats) or set(order) != set(host.active_seats)
            or any(row.card.controller not in order for row in rows if row.creature or row.sculptor)):
        raise GameRuleError("Incomplete sector choice order")
    for holder in (False, True):
        for actor in order:
            if (actor in holders) != holder:
                continue
            for row in rows:
                if row.card.controller == actor and row.creature and row.sector is None:
                    return _Prompt(actor, row.card, {
                        "order": list(order), "priority": host.state.priority_player,
                        "permanents": [[r.card.logical_object_id, r.card.controller, r.creature,
                                        r.sculptor, r.sector.value if r.sector else None] for r in rows],
                    })
    return None


def coordinate_sectors(host) -> bool:
    marked = []
    rows = tuple(_battlefield(host, marked=marked))
    holders = {row.card.controller for row in rows if row.sculptor}
    if not holders:
        if marked and not _ability_retains(host):
            for card in marked:
                card.annotations.pop(_FIELD, None)
        return False
    prompt = _next(host, rows, holders)
    if prompt is None:
        return False
    host.permissions.issue(kind="state.sector", role="pilot", actors=[prompt.actor],
                           allowed_actions=["choose"], payload_by_actor=prompt.payload(),
                           continuation={"sector": prompt.frame})
    return True


def _matches_frame(value, expected):
    # Python normally compares a forged 1 equal to True in nested lists.
    if type(value) is not type(expected):
        return False
    if isinstance(expected, dict):
        return value.keys() == expected.keys() and all(
            _matches_frame(value[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return len(value) == len(expected) and all(
            _matches_frame(a, b) for a, b in zip(value, expected))
    return value == expected


def complete_sector(host, decision):
    rows = tuple(_battlefield(host))
    holders = {row.card.controller for row in rows if row.sculptor}
    prompt = _next(host, rows, holders) if holders else None
    if (prompt is None or decision.kind != "state.sector" or decision.role != "pilot"
            or decision.actors != [prompt.actor] or decision.allowed_actions != ["choose"]
            or decision.simultaneous or set(decision.responses) != {prompt.actor}
            or not _matches_frame(decision.continuation, {"sector": prompt.frame})
            or not _matches_frame(decision.payload_by_actor, prompt.payload())):
        raise GameRuleError("Sector choice is stale")
    response = decision.responses[prompt.actor]
    legal, = prompt.payload()[prompt.actor]["legal_actions"]
    if (not isinstance(response, dict) or response.get("action") != "choose"
            or set(response) - {"action", "choice", "choice_schema", "label"}
            or any(not _matches_frame(response.get(k, legal[k]), legal[k]) for k in ("choice_schema", "label"))):
        raise GameRuleError("Malformed sector response")
    sector = _parse(response.get("choice"))
    card = prompt.card
    card.annotations[_FIELD] = {"subject": card.logical_object_id, "sector": sector.value}
    host._log(prompt.actor, "state.sector", f"{card.ref} is in {sector.value} sector.",
              {"card": card.ref, "sector": sector.value}, changed_objects=[card.object_id], importance=2)
    if not host._stabilize():
        host._grant_priority(host.state.priority_player or host.state.active_player)
