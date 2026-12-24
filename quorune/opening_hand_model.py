from __future__ import annotations

"""Versioned immutable identity and visibility frames for CR 103.6."""

from dataclasses import dataclass,asdict
from typing import Mapping
from .errors import GameRuleError


def starting_size(state, seat: str) -> int:
    player = state.players[seat]
    if state.config.format_name.strip().casefold() == "vanguard":
        size = player.stats.get("vanguard_starting_size", 7)
        if type(size) is not int or size < 0:
            raise GameRuleError("Invalid Vanguard starting hand size")
        return size
    size = state.config.opening_hand_size
    if type(size) is not int or size < 0:
        raise GameRuleError("Invalid starting hand size")
    return size


@dataclass(frozen=True, slots=True)
class OpeningOrder:
    """CR 103.6c. Preserve team order while partners choose their own order."""

    blocks: tuple[tuple[str, ...], ...]

    @classmethod
    def read(cls, state) -> OpeningOrder:
        order = tuple(state.turn_order)
        # Checked by _open_initialized_game before the first private draw.
        if (not order or any(type(s) is not str or not s.strip() for s in order)
                or len(set(order)) != len(order) or set(order) != set(state.players)):
            raise GameRuleError("Invalid opening turn order")
        from .team import TeamLedger

        try:
            ledger = TeamLedger.read(state)
            # Individual-turn alliances never share a declaration block.
            if not ledger.pairs and ledger.archenemy is None:
                return cls(tuple((seat,) for seat in order))
            if ledger.archenemy is not None and order[0] != ledger.archenemy:
                raise GameRuleError("Archenemy must start the opening round")
            blocks = ledger.opposition_groups(order)
            if ledger.pairs and getattr(state.config, "giant_order", None) is not None:
                # First-turn selection chooses the side, not its internal seating.
                blocks = tuple(ledger.members(block[0]) for block in blocks)
            return cls(blocks)
        except ValueError as exc:
            raise GameRuleError("Invalid opening team configuration") from exc

    def validate_declaration(self, state, decision, seat):
        """Check the entire retained round before consuming a private grant."""
        self.validate_round(state, decision.continuation, decision.actors, seat)

    def validate_round(self, state, data, pilots, seat):
        if not isinstance(data, Mapping) or getattr(state, "started", False):
            raise GameRuleError("Invalid mulligan continuation")
        actors = data.get("actors")
        declared = data.get("mulliganers")
        index = data.get("index")
        if (type(data.get("round")) is not int or data["round"] != state.mulligan_round
                or type(index) is not int or not isinstance(actors, list)
                or not isinstance(declared, list) or not 0 <= index < len(actors)
                or actors[index] != seat or pilots != [seat]
                or any(type(s) is not str or s not in state.players for s in actors)
                or len(set(actors)) != len(actors)):
            raise GameRuleError("Invalid mulligan round")
        # Earlier keepers may have left the round before it started. Only
        # declared redraws and the unasked suffix are still eligible.
        if (set(self.seats) != set(state.players)
                or any(type(player.kept_hand) is not bool
                       or getattr(player, "in_game", True) is not True
                       or (player.kept_hand and getattr(player, "mulligan_status", "kept") != "kept")
                       for player in state.players.values())):
            raise GameRuleError("Invalid mulligan roster or keeper")
        pending = tuple(s for s in self.seats if not state.players[s].kept_hand)
        if any(getattr(state.players[s], "mulligan_status", "pending") != "pending"
               for s in pending):
            raise GameRuleError("Unfinished or invalid mulligan round")
        if (tuple(declared + actors[index:]) != pending
                or declared != [s for s in actors[:index] if not state.players[s].kept_hand]
                or tuple(actors) != tuple(s for s in self.seats if s in actors)):
            raise GameRuleError("Mulligan declarations changed")

    def order_pilot(self, frame, partners: tuple[str, ...]) -> str:
        """The first live seat records agreement before anyone reorders this suffix."""
        remaining = self.remaining(frame)
        if (len(partners) < 2 or tuple(s for s in remaining if s in partners) != partners
                or tuple(s for s in self.seats if s in remaining) != remaining):
            raise GameRuleError('Opening team order changed')
        return partners[0]

    @property
    def seats(self) -> tuple[str, ...]:
        return tuple(seat for block in self.blocks for seat in block)

    @property
    def shared(self) -> bool:
        return any(len(block) > 1 for block in self.blocks)

    def validate(self, seats: tuple[str, ...], index: int) -> None:
        offset = 0
        for block in self.blocks:
            end = offset + len(block)
            if set(seats[offset:end]) != set(block):
                raise GameRuleError("Opening actions cannot cross team boundaries")
            if offset > index and seats[offset:end] != block:
                raise GameRuleError("A later team has not chosen its opening order")
            offset = end
        if offset != len(seats):
            raise GameRuleError("Unexpected opening seats")

    @staticmethod
    def first_choice(seat: str) -> str:
        return 'first:' + seat

    def select(self, frame: OpeningHandFrame, partners: tuple[str, ...], selected: str) -> tuple[str, ...]:
        i = frame.index
        remaining = self.remaining(frame)
        self.order_pilot(frame, partners)
        for member in partners:
            if type(selected) is str and selected == self.first_choice(member):
                rest = tuple(s for s in remaining if s != member)
                return frame.seats[:i] + (member,) + rest + frame.seats[i+len(remaining):]
        raise GameRuleError('Choose a member of the current team')

    def remaining(self, frame):
        offset = 0
        for block in self.blocks:
            offset += len(block)
            if frame.index < offset:
                return frame.seats[frame.index:offset]
        return ()

    def starting_block(self, index: int) -> tuple[str, ...]:
        offset = 0
        for block in self.blocks:
            if index == offset:
                return block
            offset += len(block)
        return ()


@dataclass(frozen=True,slots=True)
class OpeningHandSubject:
    object_id: str
    logical_object_id: str
    ref: str
    player: str
    action_kind: str='battlefield'
    semantic_key: str=''

    def __post_init__(self):
        if (any(type(v) is not str or not v for v in (self.object_id,self.logical_object_id,self.ref,self.player))
                or self.action_kind not in {'battlefield','reveal','luck'} or type(self.semantic_key) is not str
                or self.action_kind != 'battlefield' and not self.semantic_key):
            raise GameRuleError('Opening-hand source identity is malformed')

    def to_dict(self,version=1):
        value=asdict(self)
        if version==1:
            value.pop('action_kind');value.pop('semantic_key')
        return value

    @classmethod
    def from_dict(cls,value,version=1):
        fields={'object_id','logical_object_id','ref','player'}|({'action_kind','semantic_key'} if version==2 else set())
        if not isinstance(value,Mapping) or set(value)!=fields:raise GameRuleError('Opening-hand subject fields changed')
        return cls(**value)


@dataclass(frozen=True,slots=True)
class OpeningHandRevealed:
    subject: OpeningHandSubject
    prior_revealed_to: tuple[str,...]

    def __post_init__(self):
        if (not isinstance(self.subject,OpeningHandSubject) or self.subject.action_kind!='reveal'
                or type(self.prior_revealed_to) is not tuple or len(set(self.prior_revealed_to))!=len(self.prior_revealed_to)
                or any(type(v) is not str or not v for v in self.prior_revealed_to)):
            raise GameRuleError('Opening-hand revealed identity is malformed')

    def to_dict(self):return {'subject':self.subject.to_dict(2),'prior_revealed_to':list(self.prior_revealed_to)}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,Mapping) or set(value)!={'subject','prior_revealed_to'} or type(value['prior_revealed_to']) is not list:
            raise GameRuleError('Opening-hand revealed fields changed')
        return cls(OpeningHandSubject.from_dict(value['subject'],2),tuple(value['prior_revealed_to']))


@dataclass(frozen=True,slots=True)
class OpeningHandFrame:
    seats: tuple[str,...]
    subjects: tuple[OpeningHandSubject,...]
    index: int=0
    version: int=1
    revealed: tuple[OpeningHandRevealed,...]=()

    def __post_init__(self):
        if (type(self.version) is not int or self.version not in {1,2} or type(self.seats) is not tuple or not self.seats
                or len(set(self.seats))!=len(self.seats) or any(type(v) is not str or not v for v in self.seats)
                or type(self.index) is not int or not 0<=self.index<=len(self.seats)
                or type(self.subjects) is not tuple or any(not isinstance(v,OpeningHandSubject) for v in self.subjects)
                or any(v.player not in self.seats[self.index:] for v in self.subjects)
                or len({(v.object_id,v.action_kind,v.semantic_key) for v in self.subjects})!=len(self.subjects)
                or len({(v.ref,v.action_kind,v.semantic_key) for v in self.subjects})!=len(self.subjects)
                or len({(v.logical_object_id,v.action_kind,v.semantic_key) for v in self.subjects})!=len(self.subjects)
                or type(self.revealed) is not tuple or any(not isinstance(v,OpeningHandRevealed) for v in self.revealed)
                or len({(v.subject.object_id,v.subject.logical_object_id) for v in self.revealed})!=len(self.revealed)
                or any(v.subject.player not in self.seats for v in self.revealed)
                or self.version==1 and (self.revealed or any(s.action_kind!='battlefield' or s.semantic_key for s in self.subjects))):
            raise GameRuleError('Opening-hand continuation is malformed')

    def to_dict(self):
        value={'schema_version':self.version,'seats':list(self.seats),'subjects':[s.to_dict(self.version) for s in self.subjects],'index':self.index}
        if self.version==2:value['revealed']=[v.to_dict() for v in self.revealed]
        return value

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,Mapping):raise GameRuleError('Opening-hand continuation must be an object')
        version=value.get('schema_version')
        fields={'schema_version','seats','subjects','index'}|({'revealed'} if version==2 else set())
        if (type(version) is not int or version not in {1,2} or set(value)!=fields
                or type(value['seats']) is not list or type(value['subjects']) is not list
                or version==2 and type(value['revealed']) is not list):
            raise GameRuleError('Opening-hand continuation fields changed')
        return cls(tuple(value['seats']),tuple(OpeningHandSubject.from_dict(s,version) for s in value['subjects']),
            value['index'],version,tuple(OpeningHandRevealed.from_dict(v) for v in value.get('revealed',())))

    def validate_state(self,host):
        state=host.state
        order = OpeningOrder.read(state)
        order.validate(self.seats, self.index)
        if order.shared and self.version != 2:
            raise GameRuleError('Shared opening actions require explicit choices')
        if (state.started or state.current_turn is not None or state.turn_sequence!=0
                or state.phase!='setup' or state.step!='mulligan' or state.phase_index!=0
                or state.priority_player is not None or state.stack
                or not all(p.kept_hand for p in state.players.values())):
            raise GameRuleError('Opening-hand actions require the completed mulligan window')
        return order
