"""CR 701.30. Keep identities internal and resolve a single simultaneous round."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import Enum
from math import isfinite

from ..carddb_characteristics import library_reveal_printed_identity
from ..errors import GameRuleError
from ..team import TeamLedger
from .library_partition import commit_ordered_library_partition, validated_library_search_results
from .library_selection import LibrarySelectionObjectIdentity


CLASH_CAPABILITY = "trigger.attack.marvo_clash_and_win_free_cast"
CLASH_MECHANIC = "cr-701-30-clash"
CLASH_WIN_CONDITION = {"field": "player", "op": "eq", "value": "$source.controller"}
CLASH_ATTACK_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}


ENTRY_CLASH_CAPABILITY = "trigger.entry.opponent_clash_self_counter"
ENTRY_CLASH_DEPENDENCIES = (
    ENTRY_CLASH_CAPABILITY, "counter.producer.fixed_effect", "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def entry_clash_effect():
    return {"op": "choose_cards_apnap", "entry_clash": 1, "player": "$controller",
            "if_win": "source_counter"}


def entry_clash_instructions():
    # The second instruction is dispatched only by the resolving round's winner check.
    return (entry_clash_effect(),
            {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1",
             "amount": 1, "source": "$source"})


def validate_entry_clash(effect, *, actor=None):
    expected = entry_clash_effect()
    if actor is not None:
        if type(actor) is not str or not actor.strip() or actor.startswith("$"):
            raise ValueError("Expected a resolved clash controller")
        expected["player"] = actor
    if (not isinstance(effect, Mapping) or type(effect.get("entry_clash")) is not int
            or dict(effect) != expected):
        raise ValueError("Expected one opponent clash with a conditional source counter")


def defender_clash_effect():
    return {"op": "choose_cards_apnap", "defender_clash": 1, "player": "$controller",
            "defender": "$context.defending_player"}


def validate_defender_clash(effect, *, actor=None, defender=None):
    expected = defender_clash_effect()
    for field, value in (("player", actor), ("defender", defender)):
        if value is not None:
            if type(value) is not str or not value.strip() or value.startswith("$"):
                raise ValueError("Expected a resolved clash seat")
            expected[field] = value
    if (not isinstance(effect, Mapping) or type(effect.get("defender_clash")) is not int
            or dict(effect) != expected or actor is not None and actor == defender):
        raise ValueError("Expected one clash with the declared defender")


def declared_clash_defender(item) -> str:
    """Use the original assignment even after combat or the source has changed."""
    from .attacker_mana_payment import _original_attack

    participant, assignment = _original_attack(item.context)
    if (item.context.get("event") != "creature.attacks" or item.source_object_id != participant.object_id
            or item.targets):
        raise ValueError("Clash lost its source attack assignment")
    return assignment.recipient.defending_player


def clash_win_instructions():
    from ..bounded_hand_cast_model import BoundedHandCastSpec
    from ..mana_value_limit import ManaValueLimitSpec

    return ({"op": "draw", "player": "$controller", "count": 1, "private": True},
            BoundedHandCastSpec(ManaValueLimitSpec(8)).effect())


def clash_runtime_dependencies(program):
    """Infer clash obligations from the event, instruction or declared ownership."""
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..bounded_hand_cast_model import BOUNDED_HAND_CAST_CAPABILITY, BOUNDED_HAND_CAST_MECHANIC
    from ..replacement.immutable import immutable_fingerprint
    from .effect_shape_walkers import nested_effects

    if (program.event != "clash.won" and CLASH_MECHANIC not in program.coverage
            and ENTRY_CLASH_CAPABILITY not in program.capability_dependencies
            and not any("defender_clash" in effect or "entry_clash" in effect
                        for effect in nested_effects(program.effects))):
        return ()
    if (program.active_zone != "battlefield" or program.target_schema is not None
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or not {CLASH_MECHANIC, CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)):
        raise ValueError("Expected an unconditional untargeted battlefield clash trigger")
    common = (CLASH_CAPABILITY, "trigger.event.normalized_public_action",
              "trigger.effect.fixed_event", "trigger.placement.apnap")
    if program.event == "permanent.enter.self":
        expected = entry_clash_instructions()
        condition = {}
        required = ENTRY_CLASH_DEPENDENCIES
    elif program.event == "creature.attacks":
        expected = (defender_clash_effect(),)
        condition = CLASH_ATTACK_CONDITION
        required = common
    elif program.event == "clash.won" and BOUNDED_HAND_CAST_MECHANIC in program.coverage:
        expected = clash_win_instructions()
        condition = CLASH_WIN_CONDITION
        required = (*common, "zone.draw.library_to_hand", BOUNDED_HAND_CAST_CAPABILITY)
    else:
        raise ValueError("Unknown clash trigger")
    if (immutable_fingerprint(program.effects) != immutable_fingerprint(expected)
            or dict(program.event_condition or {}) != condition):
        raise ValueError("Clash requires its original event and complete ordered instructions")
    return required


class ClashInstruction(Enum):
    SOLO = "Clash."
    WITH_OPPONENT = "Clash with an opponent."
    WITH_DEFENDER = "Clash with defending player."


@dataclass(frozen=True, slots=True)
class ClashReveal:
    player: str
    ref: str
    name: str
    mana_value: int | float


@dataclass(frozen=True, slots=True)
class ClashOutcome:
    actor: str
    participants: tuple[str, ...]
    revealed: tuple[ClashReveal, ...]
    placements: tuple[tuple[str, bool], ...]

    def validate(self):
        if (type(self.actor) is not str or type(self.participants) is not tuple
                or len(self.participants) not in (1, 2)
                or any(type(s) is not str or not s.strip() for s in self.participants)
                or self.actor not in self.participants or len(set(self.participants)) != len(self.participants)
                or type(self.revealed) is not tuple or type(self.placements) is not tuple
                or any(type(row) is not ClashReveal
                       or any(type(x) is not str or not x.strip() for x in (row.player, row.ref, row.name))
                       or type(row.mana_value) not in (int, float) or row.mana_value < 0
                       or type(row.mana_value) is float and not isfinite(row.mana_value)
                       for row in self.revealed)
                or any(type(p) is not tuple or len(p) != 2 or type(p[0]) is not str
                       or type(p[1]) is not bool for p in self.placements)):
            raise GameRuleError("Malformed clash replay")
        seats = tuple(row.player for row in self.revealed)
        if (seats != tuple(s for s in self.participants if s in seats)
                or len(set(row.ref for row in self.revealed)) != len(seats)
                or tuple(s for s, _ in self.placements) != seats):
            raise GameRuleError("Incomplete or unordered clash replay")

    def record(self) -> dict:
        return {"actor": self.actor, "participants": list(self.participants),
                "revealed": [[r.player, r.ref, r.name, r.mana_value] for r in self.revealed],
                "placements": [list(p) for p in self.placements]}

    @classmethod
    def restore(cls, data: dict) -> ClashOutcome:
        if (type(data) is not dict or set(data) != {"actor", "participants", "revealed", "placements"}
                or any(type(data[k]) is not list for k in ("participants", "revealed", "placements"))
                or any(type(r) is not list or len(r) != 4 for r in data["revealed"])
                or any(type(p) is not list or len(p) != 2 for p in data["placements"])):
            raise GameRuleError("Malformed recorded clash")
        result = cls(data["actor"], tuple(data["participants"]),
                   tuple(ClashReveal(*r) for r in data["revealed"]),
                   tuple(tuple(p) for p in data["placements"]))

        result.validate()
        return result

    @property
    def winner(self) -> str | None:
        return next((
            row.player for row in self.revealed
            if all(row.mana_value > other.mana_value for other in self.revealed
                   if other.player != row.player)
        ), None)


def clash_opponents(host, actor: str) -> tuple[str, ...]:
    """Order active opposition independently of any caller-imposed restrictions."""
    order = tuple(host.apnap_order())
    if actor not in order or len(order) != len(set(order)):
        raise GameRuleError("Clash requires an active actor and unique APNAP seats")
    try:
        ledger = TeamLedger.read(host.state)
        from .influence import ChoiceKind, InfluenceChoice
        from .influence_snapshot import influence_snapshot

        ring = influence_snapshot(host.state)
        choice = InfluenceChoice(actor, actor, ChoiceKind.PLAYER)
        return tuple(seat for seat in order if seat != actor
                     and ledger.are_opponents(actor, seat) and choice.authorize(ring, seat))
    except ValueError as exc:
        raise GameRuleError("Invalid clash team configuration") from exc


def _current_tops(host, participants):
    identities = []
    for seat in participants:
        library = host.state.players[seat].zones["library"]
        if library:
            card, = validated_library_search_results(
                host.state, seat, library[-1:], public=True, expected_zone="library", announce=True,
            )
            if card.object_id != library[-1] or library.count(card.object_id) != 1:
                raise GameRuleError("Clash requires a unique library top")
            identities.append((seat, LibrarySelectionObjectIdentity(
                card.object_id, card.logical_object_id, card.ref,
            )))
    return tuple(identities)


def _reveal(host, seat, identity):
    card = host.state.cards[identity.object_id]
    record = host.card_record(card)
    if record is None or card.is_token:
        raise GameRuleError("Clash requires library card characteristics")
    name, _ = library_reveal_printed_identity(record)
    # Select the same face as the public reveal. Split cards retain combined values.
    if record.faces and name == record.faces[0]["name"]:
        card = replace(card, active_face=name)
    value = host._effective_card_data(card).get("mana_value")
    if type(value) not in (int, float) or value < 0 or (type(value) is float and not isfinite(value)):
        raise GameRuleError("Clash requires a valid mana value")
    return ClashReveal(seat, identity.ref, name, value)


@dataclass(frozen=True, slots=True)
class ClashRound:
    actor: str
    participants: tuple[str, ...]
    tops: tuple[tuple[str, LibrarySelectionObjectIdentity], ...]
    revealed: tuple[ClashReveal, ...]
    placements: tuple[tuple[str, bool], ...] = ()

    def __post_init__(self):
        seats = tuple(seat for seat, _ in self.tops)
        if (len(self.participants) not in (1, 2)
                or self.actor not in self.participants
                or len(set(self.participants)) != len(self.participants)
                or seats != tuple(s for s in self.participants if s in seats)
                or tuple((row.player, row.ref) for row in self.revealed)
                != tuple((s, identity.ref) for s, identity in self.tops)
                or tuple(s for s, _ in self.placements) != seats[:len(self.placements)]
                or any(type(choice) is not bool for _, choice in self.placements)):
            raise GameRuleError("Invalid clash round")

    @classmethod
    def begin(cls, host, actor, opponent=None) -> ClashRound:
        if opponent is not None and opponent not in clash_opponents(host, actor):
            raise GameRuleError("Clash requires an active opponent")
        selected = (actor,) if opponent is None else (actor, opponent)
        participants = tuple(seat for seat in host.apnap_order() if seat in selected)
        if len(participants) != len(selected) or set(participants) != set(selected):
            raise GameRuleError("Clash participants must be distinct active players")
        tops = _current_tops(host, participants)
        revealed = tuple(_reveal(host, seat, identity) for seat, identity in tops)
        return cls(actor, participants, tops, revealed)

    @classmethod
    def with_defender(cls, host, actor: str, defending_player: str) -> ClashRound:
        """Resolve a declaration-bound pair. A departed defender is never replaced."""
        if (type(defending_player) is not str or defending_player not in host.state.players
                or defending_player == actor):
            raise GameRuleError("Expected the declared defending player")
        # CR 609.3. A player no longer in the game cannot reveal or place a card.
        opponent = defending_player if defending_player in host.active_seats else None
        return cls.begin(host, actor, opponent)

    @property
    def chooser(self) -> str | None:
        index = len(self.placements)
        return self.revealed[index].player if index < len(self.revealed) else None

    def decide(self, seat: str, bottom: bool) -> ClashRound:
        if self.chooser is None or seat != self.chooser or type(bottom) is not bool:
            raise GameRuleError("Expected the next clashing player's top or bottom choice")
        return replace(self, placements=(*self.placements, (seat, bottom)))

    def require_current(self, host):
        rival = next((s for s in self.participants if s != self.actor), None)
        if (tuple(s for s in host.apnap_order() if s in self.participants) != self.participants
                or (rival is not None and rival not in clash_opponents(host, self.actor))
                or _current_tops(host, self.participants) != self.tops):
            raise GameRuleError("Clash participants or library tops changed")
        if tuple(_reveal(host, seat, identity) for seat, identity in self.tops) != self.revealed:
            raise GameRuleError("Clash reveal characteristics changed")

    def checkpoint(self) -> dict:
        """Private host state. Never include library identities in the prompt."""
        return {
            "actor": self.actor, "participants": list(self.participants),
            "tops": [[s, i.object_id, i.logical_object_id, i.ref] for s, i in self.tops],
            "revealed": [[r.player, r.ref, r.name, r.mana_value] for r in self.revealed],
            "placements": [list(p) for p in self.placements],
        }

    def resume(self, saved) -> ClashRound:
        # Compare to a new live snapshot before accepting even the first decision.
        snapshot = self.checkpoint()
        if (type(saved) is not dict or set(saved) != set(snapshot)
                or type(saved["placements"]) is not list or self.placements
                or len(saved["placements"]) >= len(self.revealed)
                or any(saved[k] != snapshot[k] for k in snapshot if k != "placements")
                or any(type(row[-1]) not in (int, float) for row in saved["revealed"])):
            raise GameRuleError("Stale or malformed pending clash")
        current = self
        for pair in saved["placements"]:
            if type(pair) is not list or len(pair) != 2:
                raise GameRuleError("Malformed pending placement")
            current = current.decide(*pair)
        return current

    def commit(self, host) -> ClashOutcome:
        self.require_current(host)
        if self.chooser is not None:
            raise GameRuleError("Incomplete clash placements")
        # Compute all orders on copies before touching any live library.
        pending = []
        for (seat, identity), (_, bottom) in zip(self.tops, self.placements, strict=True):
            if bottom:
                library = host.state.players[seat].zones["library"]
                order = library.copy()
                commit_ordered_library_partition(
                    order, top_top_first=(), bottom_bottom_first=(identity.object_id,),
                )
                pending.append((library, order))
        for library, order in pending:
            library[:] = order
        return ClashOutcome(self.actor, self.participants, self.revealed, self.placements)
