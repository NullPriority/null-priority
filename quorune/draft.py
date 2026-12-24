"""Private sealed-product draft preflight (CR 903.13, 905.1-2).

Only authenticated seat projections may leave the host. Boosters, draft
instructions and effects come from the trusted host, never from a pick.
Each command returns a new snapshot. Replaying the same private commands
and seed yields the same pass order, instruction order and setup.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from random import Random
from typing import TYPE_CHECKING, NamedTuple

from .variant_setup import Card, Kind, Profile, Seat, VariantSetup

if TYPE_CHECKING:
    from .carddb import CardDatabase
    from .model import CardInstance
    from .deck import CommanderColorDeclaration, DeckDefinition, RevealedCommanderColor
    from .commander_pairing import PairingProgramRegistry
    from .conspiracies import ConspiracyTable, ConspiracyPlacement
    from .hidden_agenda import SecretNameCommitment


class Product(Enum):
    COMMANDER_LEGENDS = "cmr"
    COMMANDER_MASTERS = "cmm"
    BALDURS_GATE = "clb"
    CONSPIRACY = "cns"
    TAKE_THE_CROWN = "cn2"


class Instruction(Enum):
    REVEAL = "reveal"
    FACE_UP = "face_up"
    FACE_UP_TRADE = "face_up_trade"
    REVEAL_COLOR = "reveal_color"
    REVEAL_PICK_NUMBER = "reveal_pick_number"


@dataclass(frozen=True, slots=True, repr=False)
class Booster:
    uid: str
    product: Product
    cards: tuple[Card, ...]


@dataclass(frozen=True, slots=True, repr=False)
class Pick:
    actor: str
    pack: str
    step: int
    cards: tuple[str, ...]


def valid_color(value: object) -> bool:
    return type(value) is str and value in {"W", "U", "B", "R", "G"}


class ColorNote(NamedTuple):
    owner: str
    name: str
    color: str


class Note(NamedTuple):
    owner: str
    name: str
    number: int


@dataclass(frozen=True, slots=True, repr=False)
class Build:
    actor: str
    main: tuple[str, ...]
    basics: tuple[str, ...] = ()  # Repeat a basic land Oracle ID for each copy.
    selected: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, repr=False)
class CommanderBuild:
    actor: str
    deck: DeckDefinition
    additions: tuple[str, ...] = ()
    basics: tuple[str, ...] = ()
    preview_declarations: tuple[CommanderColorDeclaration, ...] = ()



@dataclass(frozen=True, slots=True, repr=False)
class DraftColorPlacement:
    """Private review only. Source slots are scoped to the sealed draft and seat."""

    source: tuple[str, str]
    card: CardInstance
    reveal: RevealedCommanderColor


@dataclass(frozen=True, slots=True, repr=False)
class DraftPreparation:
    placement: ConspiracyPlacement
    libraries: tuple[tuple[str, ...], ...]  # English names in seat order
    notes: tuple[Note | ColorNote, ...]

    # Private parallel keys. Public notes never reveal pack or card handles.
    note_sources: tuple[str, ...] = field(default=(), repr=False)

    reserves: tuple[tuple[Card, ...], ...] = field(default=(), repr=False)

    @property
    def setup(self) -> VariantSetup:
        return self.placement.setup

    def seal(self, choices: tuple[SecretNameCommitment, ...]) -> ConspiracyTable:
        from .conspiracies import ConspiracyTable

        if choices is None:
            raise ValueError("Missing draft commitments")
        return ConspiracyTable(self, choices)


@dataclass(frozen=True, slots=True, repr=False)
class DraftRegistration:
    """Organizer-only original slots. Supplied basics have no physical pick."""
    slots: tuple[tuple[str, tuple[Card | None, ...]], ...]

    pools: tuple
    notes: tuple

    def validate(self, setup):
        if (setup.roster != tuple((seat,) for seat, _ in self.slots)
                or tuple(board.pool for board in setup.boards) != self.pools):
            raise ValueError("Changed physical draft registration")

    @classmethod
    def capture(cls, draft, builds, plan, groups):
        slots = []
        for build, pile, reserve in zip(builds, draft.piles, plan.reserves, strict=True):
            picks = {c.uid: c for c in pile}
            slots.append((build.actor, tuple(picks[k] for k in build.main)
                          + (None,) * len(build.basics) + reserve))
        return cls(tuple(slots), tuple(groups[(seat,)][0] for seat, _ in slots),
                   tuple(zip(plan.note_sources, plan.notes, strict=True)))

    def rematch(self, setup, choices, seed):
        from .conspiracies import ConspiracyPlacement

        seats = []
        self.validate(setup)
        if set(choices) != {actor for actor, _ in self.slots}:
            raise ValueError("Expected each draft seat")
        for (actor, cards), group, board in zip(self.slots, setup.roster, setup.boards, strict=True):
            if group != (actor,) or len(cards) != len(board.pool.cards):
                raise ValueError("Changed physical draft roster")
            reserve, = board.sides
            indexes = choices[actor]
            if (type(indexes) is not tuple or len(set(indexes)) != len(indexes)
                    or any(type(i) is not int or not 0 <= i < len(reserve)
                           or cards[reserve[i]] is None for i in indexes)):
                raise ValueError("Expected conspiracy reserve slots")
            seats.append(Seat(actor, sideboard=tuple(cards[i] for i in reserve if cards[i] is not None),
                              selected=tuple(cards[reserve[i]].uid for i in indexes)))
        return ConspiracyPlacement.place(tuple(seats), seed).setup

    def source(self, setup, card):
        self.validate(setup)
        # MatchSetup.review_decks emits one main entry per original slot.
        for (actor, cards), board in zip(self.slots, setup.boards, strict=True):
            if card.owner == actor:
                main, = board.mains
                for index, slot in enumerate(main, 1):
                    if card.ref == f"{actor}{index:02d}":
                        pick = cards[slot]
                        if pick is not None and pick.english_name != card.printed_name:
                            raise ValueError("Draft source identity changed")
                        return None if pick is None else pick.uid
        return None


def _key(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _keys(values: tuple[str, ...]) -> bool:
    return type(values) is tuple and all(map(_key, values)) and len(set(values)) == len(values)


@dataclass(frozen=True, slots=True, repr=False)
class DraftSession:
    profile: Profile
    seats: tuple[str, ...]
    seed: int
    rounds: tuple[tuple[Booster, ...], ...]
    instructions: tuple[tuple[str, Instruction], ...]
    packs: tuple[Booster, ...]
    piles: tuple[tuple[Card, ...], ...]
    round: int = 1
    step: int = 1
    submitted: tuple[Pick, ...] = ()
    revealed: tuple[tuple[str, Card], ...] = ()
    face_up: frozenset[str] = frozenset()
    notes: tuple[Note | ColorNote, ...] = ()
    note_sources: tuple[str, ...] = field(default=(), repr=False)
    after: tuple[tuple[str, str], ...] = ()

    # Private inputs for reproducing final pools from host-owned sealed packs.
    history: tuple[tuple, ...] = field(default=(), compare=False)

    @classmethod
    def open(
        cls, profile: Profile, seats: tuple[str, ...],
        rounds: tuple[tuple[Booster, ...], ...], *, seed: int,
        instructions: tuple[tuple[str, Instruction], ...] = (),
    ) -> DraftSession:
        """Seats are listed to the left. Each column opens its own sealed pack."""
        if profile not in (Profile.COMMANDER, Profile.CONSPIRACY_DRAFT):
            raise ValueError("Unsupported draft")
        if not _keys(seats) or len(seats) < 3 or type(seed) is not int:
            raise ValueError("Expected distinct multiplayer seats and integer seed")
        if type(rounds) is not tuple or len(rounds) != 3:
            raise ValueError("Expected three sealed rounds")
        commander = profile is Profile.COMMANDER
        products = (Product.COMMANDER_LEGENDS, Product.COMMANDER_MASTERS, Product.BALDURS_GATE) if commander else (
            Product.CONSPIRACY, Product.TAKE_THE_CROWN,
        )
        packs: set[str] = set()
        cards: set[str] = set()
        for row in rounds:
            if type(row) is not tuple or len(row) != len(seats):
                raise ValueError("One pack per seat required")
            for pack in row:
                if (
                    type(pack) is not Booster or not _key(pack.uid) or pack.uid in packs
                    or pack.product not in products or type(pack.cards) is not tuple
                    or not pack.cards or len(pack.cards) != len(row[0].cards)
                    or (commander and len(pack.cards) % 2)
                ):
                    raise ValueError("Invalid, incompatible or reused booster")
                packs.add(pack.uid)
                for card in pack.cards:
                    if (
                        type(card) is not Card or card.uid in cards
                        or card.nontraditional or (commander and card.kind is Kind.CONSPIRACY)
                    ):
                        raise ValueError("Invalid or repeated draft card")
                    cards.add(card.uid)
        # Pack handles circulate publicly among drafters. They must never
        # double as private physical card handles, even across rounds.
        if packs & cards:
            raise ValueError("Overlapping pack and card identities")
        if type(instructions) is not tuple:
            raise ValueError("Unsupported draft instructions")
        seen = set()
        for pair in instructions:
            if type(pair) is not tuple or len(pair) != 2:
                raise ValueError("Expected physical card and instruction")
            uid, instruction = pair
            if (
                not _key(uid) or uid not in cards or uid in seen
                or not isinstance(instruction, Instruction)
                or commander != (instruction is Instruction.REVEAL)
            ):
                raise ValueError("Invalid draft instruction")
            seen.add(uid)
        return cls(profile, seats, seed, rounds, instructions, rounds[0], ((),) * len(seats))

    def _index(self, actor: str) -> int:
        if not _key(actor) or actor not in self.seats:
            raise ValueError("Unknown draft seat")
        return self.seats.index(actor)

    def _validate_pick(self, pick: Pick) -> None:
        if type(pick) is not Pick or self.revealed or not self.packs:
            raise ValueError("No open pick")
        index = self._index(pick.actor)
        pack = self.packs[index]
        width = 2 if self.profile is Profile.COMMANDER else 1
        if (
            type(pick.step) is not int or pick.step != self.step
            or not _key(pick.pack) or pick.pack != pack.uid
            or not _keys(pick.cards) or len(pick.cards) != width
            or not set(pick.cards) <= {c.uid for c in pack.cards}
        ):
            raise ValueError("Invalid draft pick")

    def _public_instructions(self) -> dict:
        """Check the physical instruction before publishing any name."""
        instructions = dict(self.instructions)
        revealed = []
        face_up = []
        for owner, card in self.revealed:
            index = self._index(owner)
            expected = ((Instruction.REVEAL,) if self.profile is Profile.COMMANDER
                        else (Instruction.REVEAL_PICK_NUMBER, Instruction.REVEAL_COLOR))
            if instructions.get(card.uid) not in expected or (
                self.profile is Profile.COMMANDER and card not in self.piles[index]
            ):
                raise ValueError("Invalid draft reveal")
            revealed.append((owner, card.english_name))
        for owner, pile in zip(self.seats, self.piles, strict=True):
            for card in pile:
                if card.uid in self.face_up:
                    if instructions.get(card.uid) not in (Instruction.FACE_UP, Instruction.FACE_UP_TRADE):
                        raise ValueError("Invalid face-up instruction")
                    face_up.append((owner, card.english_name))
        if len(face_up) != len(self.face_up):
            raise ValueError("Missing face-up card")
        return {"revealed": tuple(revealed), "face_up": tuple(face_up)}

    def view(self, viewer: str | None = None) -> dict:
        """Spectators see the public instruction window and public notes only."""
        if self.notes or self.note_sources or (self.instructions and self.history):
            self._verify_history()
        public = {
            "round": self.round,
            "step": self.step,
            "complete": not self.packs and not self.after,
            "after": tuple(owner for owner, _ in self.after),
            **self._public_instructions(),
            "notes": self.notes,
        }
        if viewer is None:
            return public
        index = self._index(viewer)
        pending = next((pick for pick in self.submitted if pick.actor == viewer), None)
        if pending is not None:
            self._validate_pick(pending)
        pack = self.packs[index] if self.packs and not pending and not self.revealed else None
        return {
            **public,
            "pack": pack.uid if pack else None,
            "cards": tuple((c.uid, c.english_name) for c in pack.cards) if pack else (),
            "picked": tuple((c.uid, c.english_name) for c in self.piles[index]),
            "submitted": pending.cards if pending else (),
        }

    def pick(self, pick: Pick) -> DraftSession:
        """Commit privately. No pick or instruction is broadcast before the barrier."""
        self._validate_pick(pick)
        if any(item.actor == pick.actor for item in self.submitted):
            raise ValueError("Invalid draft pick")
        submitted = self.submitted + (pick,)
        if len(submitted) < len(self.seats):
            return replace(self, submitted=submitted)
        decisions = {item.actor: item.cards for item in submitted}
        instructions = dict(self.instructions)
        piles = list(self.piles)
        remaining = []
        face_up = set(self.face_up)
        revealed = []
        for i, pack in enumerate(self.packs):
            owner = self.seats[i]
            cards = {c.uid: c for c in pack.cards}
            for uid in decisions[owner]:
                card = cards.pop(uid)
                instruction = instructions.get(uid)
                if instruction is Instruction.REVEAL:
                    # Commander instructions expose only the selected cards.
                    # They remain in their owner's pile, without a public note.
                    revealed.append((owner, card))
                if instruction in (Instruction.REVEAL_PICK_NUMBER, Instruction.REVEAL_COLOR):
                    revealed.append((owner, card))
                    continue
                if instruction in (Instruction.FACE_UP, Instruction.FACE_UP_TRADE):
                    face_up.add(uid)
                piles[i] += (card,)
            remaining.append(replace(pack, cards=tuple(cards.values())))
        result = replace(
            self, history=self.history + (("pick", submitted),), submitted=(), packs=tuple(remaining), piles=tuple(piles),
            face_up=frozenset(face_up), revealed=tuple(revealed),
        )
        return result if revealed else result._advance()

    def _advance(self) -> DraftSession:
        if self.packs[0].cards:
            # Shift the packs, not the seat list. Seat zero receives the last
            # pack when passing left, and the second pack when passing right.
            offset = 1 if self.round == 2 else -1
            packs = self.packs[offset:] + self.packs[:offset]
            return replace(self, packs=packs, step=self.step + 1)
        if self.round == len(self.rounds):
            instructions = dict(self.instructions)
            after = tuple(
                (actor, card.uid)
                for actor, pile in zip(self.seats, self.piles, strict=True)
                for card in pile if card.uid in self.face_up
                and instructions[card.uid] is Instruction.FACE_UP_TRADE
            )
            return replace(self, packs=(), face_up=frozenset(), after=after)
        return replace(
            self, round=self.round + 1, packs=self.rounds[self.round], step=1,
        )

    def settle(self, agreements: tuple[tuple[str, tuple[str, ...]], ...] = (), *,
               face_up_outcomes: tuple[tuple[str, str, bool], ...] = (),
               colors: tuple[tuple[str, str], ...] = (),
               reveal_positions: tuple[tuple[str, int], ...] = ()) -> DraftSession:
        """Use unanimous order from the actors involved, else a seeded permutation.

        Input is a host-collected list of votes. Each vote specifies the entire
        order by owner. No active player, game priority or game RNG is consulted.
        """
        instructions = dict(self.instructions)
        required = {card.uid for _, card in self.revealed
                    if instructions.get(card.uid) is Instruction.REVEAL_COLOR}
        if (type(colors) is not tuple or len(colors) != len(required)
                or any(type(item) is not tuple or len(item) != 2 or not _key(item[0])
                       or not valid_color(item[1]) for item in colors)
                or set(dict(colors)) != required):
            raise ValueError("Expected one color for each revealed color source")
        chosen = dict(colors)
        if not self.revealed or type(agreements) is not tuple or type(face_up_outcomes) is not tuple:
            raise ValueError("No pending reveal or invalid votes")
        if type(reveal_positions) is not tuple:
            raise ValueError("Expected ordered reveal positions")
        if self.profile is Profile.COMMANDER:
            if agreements or face_up_outcomes or reveal_positions:
                raise ValueError("No Conspiracy draft actions")
            return replace(self, revealed=(), history=self.history + (("settle", agreements),))._advance()
        actions = dict(self.revealed)
        effects = self._face_actions(face_up_outcomes) if face_up_outcomes else {}
        # Within each actor's ordered effects, host may place their reveal
        # after N effects. Existing histories put reveals last.
        positions = {}
        for entry in reveal_positions:
            if type(entry) is not tuple or len(entry) != 2:
                raise ValueError("Expected seat and reveal position")
            seat, position = entry
            if (not _key(seat) or seat not in actions or seat not in effects or seat in positions
                    or type(position) is not int or not 0 <= position <= len(effects[seat])):
                raise ValueError("Invalid reveal position")
            positions[seat] = position
        queues = {}
        for actor in self.seats:
            if actor not in actions and actor not in effects:
                continue
            own = effects.get(actor, ())
            split = positions.get(actor, len(own))
            queue = list(own)
            if actor in actions:
                queue.insert(split, (actions[actor].uid, None))
            queues[actor] = queue

        state = self
        for actor, uid, leaves in self._ordered_effects(queues, agreements):
            if leaves is not None:
                state = state.resolve_face_up_effect(actor, uid, leaves_pile=leaves)
                continue
            card = actions[actor]
            piles = list(state.piles)
            piles[self._index(actor)] += (card,)
            note = (ColorNote(actor, card.english_name, chosen[card.uid]) if card.uid in chosen
                    else Note(actor, card.english_name, self.step))
            state = replace(state, piles=tuple(piles), note_sources=state.note_sources + (card.uid,),
                            notes=state.notes + (note,))
        event = ("mixed", agreements, face_up_outcomes) if effects else ("settle", agreements)
        if colors:
            event = ("colors", agreements, face_up_outcomes, colors)
        if positions:
            event = ("ordered", agreements, face_up_outcomes, colors, reveal_positions)
        return replace(state, revealed=(), history=self.history + (event,))._advance()

    def _face_actions(self, outcomes):
        if type(outcomes) is not tuple or not outcomes:
            raise ValueError("Missing face-up outcomes")
        actions = {}
        for item in outcomes:
            if type(item) is not tuple or len(item) != 3:
                raise ValueError("Invalid face-up outcome")
            actor, uid, leaves = item
            self._index(actor)
            if not _key(uid) or type(leaves) is not bool:
                raise ValueError("Malformed face-up action")
            actions.setdefault(actor, []).append((uid, leaves))
        return actions

    def _ordered_effects(self, queues, agreements):
        # A vote may list seats (legacy blocks), or individual physical sources.
        # With no consensus, permute actions, preserving each owner's local order.
        from collections import deque
        pending = {seat: deque(queue) for seat, queue in queues.items()}
        owners = {uid: seat for seat, queue in queues.items() for uid, _ in queue}
        if len(owners) != sum(map(len, queues.values())) or type(agreements) is not tuple:
            raise ValueError("Repeated action or malformed votes")
        votes = {}
        for entry in agreements:
            if type(entry) is not tuple or len(entry) != 2:
                raise ValueError("Malformed vote")
            seat, order = entry
            if not _key(seat) or seat not in queues or seat in votes or not _keys(order):
                raise ValueError("Invalid action order")
            if set(order) == queues.keys() == owners.keys() and any(owners[key] != key for key in order):
                raise ValueError("Ambiguous seat and physical action order")
            if set(order) == queues.keys():
                votes[seat] = tuple(actor for actor in order for _ in queues[actor])
            elif set(order) == owners.keys():
                actors = tuple(owners[uid] for uid in order)
                for actor, queue in queues.items():
                    if [uid for uid in order if owners[uid] == actor] != [uid for uid, _ in queue]:
                        raise ValueError("Changed own action order")
                votes[seat] = actors
            else:
                raise ValueError("Invalid action order")
        if len(votes) == len(queues) and len(set(votes.values())) == 1:
            order = next(iter(votes.values()))
        else:
            order = [actor for actor in self.seats if actor in queues for _ in queues[actor]]
            Random(f"{self.seed}|draft|{self.round}|{self.step}").shuffle(order)
        for actor in order:
            yield actor, *pending[actor].popleft()

    def resolve_face_up_effects(self, outcomes, agreements=()):
        """Host supplies simultaneous (owner, physical card, leaves pile) outcomes."""
        actions = self._face_actions(outcomes)
        state = self
        for actor, uid, leaves in self._ordered_effects(actions, agreements):
            state = state.resolve_face_up_effect(actor, uid, leaves_pile=leaves)
        return state

    def resolve_face_up_effect(self, owner: str, uid: str, *, leaves_pile: bool) -> DraftSession:
        """Trusted effect resolution only. No corresponding player command."""
        index = self._index(owner)
        pile = self.piles[index]
        if (
            type(leaves_pile) is not bool or not _key(uid) or uid not in self.face_up
            or not any(card.uid == uid for card in pile)
        ):
            raise ValueError("Expected own current face-up pick")
        piles = list(self.piles)
        if leaves_pile:
            piles[index] = tuple(card for card in pile if card.uid != uid)
        return replace(self, piles=tuple(piles), face_up=self.face_up - {uid},
                       history=self.history + (("face", owner, uid, leaves_pile),))

    def resolve_trade(
        self, actor: str, source: str, accepted: tuple[str, str, str] | None,
    ) -> DraftSession:
        """Apply one trusted postdraft outcome, including a declined exchange.

        The host collects offers and consent. An accepted result names the
        other seat, actor's outgoing card and the other seat's outgoing card.
        Only the original controller gets to use each source once.
        """
        index = self._index(actor)
        if not _key(source) or (actor, source) not in self.after:
            raise ValueError("No such postdraft action")
        piles = list(self.piles)
        if accepted is not None:
            if type(accepted) is not tuple or len(accepted) != 3 or not all(map(_key, accepted)):
                raise ValueError("Expected a settled exchange")
            other, outgoing, incoming = accepted
            partner = self._index(other)
            ours = {card.uid: card for card in piles[index]}
            theirs = {card.uid: card for card in piles[partner]}
            if actor == other or outgoing not in ours or incoming not in theirs:
                raise ValueError("Invalid postdraft exchange")
            give, take = ours.pop(outgoing), theirs.pop(incoming)
            piles[index] = (*ours.values(), take)
            piles[partner] = (*theirs.values(), give)
        remaining = tuple(pair for pair in self.after if pair != (actor, source))
        return replace(self, piles=tuple(piles), after=remaining,
                       history=self.history + (("trade", actor, source, accepted),))

    def pools(self) -> tuple[tuple[Card, ...], ...]:
        if self.packs or self.after:
            raise ValueError("Draft or draft instructions still pending")
        self._verify_history()
        return self.piles

    def validate_manifest(self, card_db, sealed_rounds, programs=()) -> None:
        """Rebind physical sources to the trusted catalog before session registration."""
        from .rules.variant_setup import prepare_draft

        original = prepare_draft(card_db, self.profile, self.seats, sealed_rounds,
                                 seed=self.seed, programs=programs)
        if (original.rounds, original.instructions) != (self.rounds, self.instructions):
            raise ValueError("Draft differs from sealed manifest")
        # The caller still obtains final pools via pools(), which verifies every event.

    def _verify_history(self):
        replay = DraftSession.open(self.profile, self.seats, self.rounds, seed=self.seed,
                                   instructions=self.instructions)
        for event in self.history:
            match event:
                case ("pick", batch):
                    for pick in batch:
                        replay = replay.pick(pick)
                case ("ordered", votes, effects, colors, positions):
                    replay = replay.settle(votes, face_up_outcomes=effects, colors=colors,
                                           reveal_positions=positions)
                case ("colors", votes, effects, colors):
                    replay = replay.settle(votes, face_up_outcomes=effects, colors=colors)
                case ("mixed", votes, effects):
                    replay = replay.settle(votes, face_up_outcomes=effects)
                case ("settle", votes):
                    replay = replay.settle(votes)
                case ("face", owner, uid, leaves):
                    replay = replay.resolve_face_up_effect(owner, uid, leaves_pile=leaves)
                case ("trade", actor, source, accepted):
                    replay = replay.resolve_trade(actor, source, accepted)
                case _:
                    raise ValueError("Invalid draft history")
        for pick in self.submitted:
            replay = replay.pick(pick)
        if (replay != self or replay.history != self.history
                or any(type(actual) is not type(expected)
                       or any(type(x) is not type(y) for x, y in zip(actual, expected, strict=True))
                       for actual, expected in zip(self.notes, replay.notes, strict=True))):
            raise ValueError("Draft does not match sealed history")

    def prepare_commander(
        self, database: CardDatabase | None = None, builds: tuple[CommanderBuild, ...] | None = None,
        *, registry: PairingProgramRegistry | None = None,
    ) -> VariantSetup:
        """Without builds return the setup preview only. Never authorize admission."""
        pools = self.pools()
        if self.profile is not Profile.COMMANDER:
            raise ValueError("Expected Commander Draft")
        if builds is not None or database is not None or registry is not None:
            if database is None:
                raise ValueError("Expected all Commander Draft builds")
            with database.pinned_reads():
                self._review_builds(database, builds, pools, registry)
        return VariantSetup.resolve(self.profile, tuple(Seat(s) for s in self.seats), self.seed)

    def review_commander_colors(self, database, builds, *, sealed_rounds, programs=(), registry=None):
        """Reconstruct private physical choices from sealed inputs, never admission."""
        return tuple(item.reveal.review for item in self.review_color_placements(
            database, builds, sealed_rounds=sealed_rounds, programs=programs, registry=registry,
        ))

    def review_color_placements(self, database, builds, *, sealed_rounds, programs=(), registry=None):
        """Replay initial placement privately, without issuing a playable state."""
        from collections import defaultdict, deque
        from .commander import _registration_card

        if self.profile is not Profile.COMMANDER:
            raise ValueError("Expected Commander Draft")
        with database.pinned_reads():
            self.validate_manifest(database, sealed_rounds, programs)
            pools = self.pools()
            reviews = self._review_builds(database, builds, pools, registry)
            # Slot numbers repeat between drafts. Scope the private registration
            # to the organizer's sealed physical layout, never to a public ref.
            from hashlib import sha256
            layout = tuple(tuple((pack.uid, pack.product.value, tuple((c.uid, c.english_name, c.kind.value) for c in pack.cards))
                                 for pack in row) for row in self.rounds)
            # Bind the registration even after the final commander slot.
            allocation = tuple((b.actor, b.additions, b.basics,
                                tuple(b.deck.commanders), b.deck.commander_pairing,
                                tuple(e.to_dict() for e in b.deck.entries)) for b in builds)
            scope = sha256(repr((self.seats, self.seed, layout, allocation, tuple(tuple(c.uid for c in pile) for pile in pools))).encode()).hexdigest()
            sources = defaultdict(deque)
            # Reserve commander-only additions first. Identical drafted copies
            # are interchangeable and assigned in sealed pick order.
            for build, pile in zip(builds, pools, strict=True):
                for index, name in enumerate(build.additions):
                    sources[build.actor, name].append(("supplement", str(index)))
                for pick in pile:
                    sources[build.actor, pick.english_name].append(("pick", pick.uid))
            placements = []
            for review in reviews:
                binding = review.declaration.binding
                ordinal = int(binding.designation.rsplit(":", 1)[1])
                seat = review.seat
                build = builds[self.seats.index(seat)]
                slot = int(review.ref[len(seat):])
                for entry in build.deck.entries:
                    slot -= entry.quantity
                    if slot <= 0:
                        break
                else:
                    raise ValueError("Missing physical commander entry")
                record = database.lookup(entry.name, fuzzy=False)
                queue = sources[seat, record.name]
                if not queue:
                    raise ValueError("Missing physical commander source")
                source = queue.popleft()
                card = _registration_card(record, seat, review.ref, f"review:{scope}:{binding.designation}:{source!r}",
                                          self.seats, ordinal, entry.printing)
                reveal = review.reveal(card, record)
                reveal.linked_color(card, record, binding.paragraph)
                placements.append(DraftColorPlacement(source, card, reveal))
            if any(queue and queue[0][0] == "supplement" for queue in sources.values()):
                raise ValueError("Unrevealed draft supplement")
            return tuple(placements)

    def checkpoint_colors(self, database, builds, *, sealed_rounds, programs=(), registry=None):
        """Private canonical placement journal. Keep apart from public game events."""
        placements = self.review_color_placements(
            database, builds, sealed_rounds=sealed_rounds, programs=programs, registry=registry,
        )
        return self._encode_colors(placements)

    def _private_history(self):
        return [(kind, [(p.actor, p.pack, p.step, p.cards) for p in args[0]])
                   if kind == "pick" else (kind, *args) for kind, *args in self.history]

    def _encode_colors(self, placements):
        import json

        events = []
        for item in placements:
            review = item.reveal.review
            binding = review.declaration.binding
            events.append((review.seat, review.ref, item.source, item.reveal.object_id,
                           binding.oracle_id, binding.designation, binding.printed,
                           binding.paragraph, item.reveal.color))
        return json.dumps(["draft-colors-v2", events, self._private_history(),
                           [(key, action.value) for key, action in self.instructions]], separators=(",", ":")).encode()

    def restore_colors(self, checkpoint, database, builds, *, sealed_rounds, programs=(), registry=None):
        """Only the sealed host inputs can recreate choices, never the journal alone."""
        placements = self.review_color_placements(
            database, builds, sealed_rounds=sealed_rounds, programs=programs, registry=registry,
        )
        if type(checkpoint) is not bytes or checkpoint != self._encode_colors(placements):
            raise ValueError("Draft color checkpoint differs from sealed registration")
        return placements

    def _review_builds(self, database, builds, pools, registry):
        from .commander_pairing import preview_draft_build

        policies = self._commander_policies(database, builds, pools)
        return tuple(choice for build in builds for choice in preview_draft_build(
            database, registry, build.deck, policies[build.actor], build.actor,
            declarations=build.preview_declarations,
        ))

    def start_commander_review(self, database: CardDatabase, builds: tuple[CommanderBuild, ...],
                               *, registry: PairingProgramRegistry | None = None,
                               sealed_rounds=None, programs=(), color_checkpoint=None):
        """Replay sealed picks before private multiplayer registration on the same snapshot."""
        from .commander import initial_review_state
        from .model import GameConfig

        if self.profile is not Profile.COMMANDER or len(self.seats) < 3:
            raise ValueError("Expected multiplayer Commander Draft")
        pools = self.pools()
        plan = VariantSetup.resolve(self.profile, tuple(Seat(s) for s in self.seats), self.seed)
        with database.pinned_reads():
            policies = self._commander_policies(database, builds, pools)
            reviews = ()
            if color_checkpoint is not None:
                if sealed_rounds is None:
                    raise ValueError("Expected sealed manifest for color checkpoint")
                placements = self.restore_colors(color_checkpoint, database, builds,
                    sealed_rounds=sealed_rounds, programs=programs, registry=registry)
                reviews = tuple(item.reveal.review for item in placements)
                if not reviews:
                    raise ValueError("Empty color checkpoint")
            elif sealed_rounds is not None:
                self.validate_manifest(database, sealed_rounds, programs)
            if not reviews and any(build.preview_declarations != () for build in builds):
                raise ValueError("Preview declarations require a sealed color checkpoint")
            return initial_review_state(
                database, {build.actor: build.deck for build in builds},
                config=GameConfig(seed=self.seed), first_player=plan.first,
                semantics=registry, draft_pools=policies, _draft_reviews=reviews,
            )

    def _commander_policies(self, database, builds, pools):
        from .commander_pairing import DraftPoolPolicy

        policies = {}
        if database is None or type(builds) is not tuple or len(builds) != len(self.seats):
            raise ValueError("Expected all Commander Draft builds")
        products = frozenset(pack.product.value for row in self.rounds for pack in row)
        names = {}

        def identity(name):
            try:
                record = database.lookup(name, fuzzy=False)
            except KeyError:
                raise ValueError("Unknown draft pick or supplement") from None
            if (record.name != name or not _key(record.oracle_id)
                    or names.setdefault(record.oracle_id, name) != name):
                raise ValueError("Noncanonical draft pick or supplement")
            return record.oracle_id

        with database.pinned_reads():
            for actor, pile, build in zip(self.seats, pools, builds, strict=True):
                if type(build) is not CommanderBuild or not _key(build.actor) or build.actor != actor:
                    raise ValueError("Expected seat-ordered Commander Draft builds")
                picks = [identity(card.english_name) for card in pile]
                picks.extend(record.oracle_id for record in _basic_supply(database, build.basics))
                policy = DraftPoolPolicy(products, tuple(picks), build.additions)
                for supplement in policy.additions:
                    identity(supplement)
                policies[actor] = policy
        return policies

    def prepare_conspiracy(
        self, database: CardDatabase, builds: tuple[Build, ...],
    ) -> DraftPreparation:
        """Build from final physical pools and catalog basics, keeping notes public."""
        from .conspiracies import ConspiracyPlacement

        pools = self.pools()
        if (
            self.profile is not Profile.CONSPIRACY_DRAFT
            or type(builds) is not tuple or len(builds) != len(self.seats)
        ):
            raise ValueError("Expected Conspiracy Draft builds")
        seats = []
        libraries = []
        with database.pinned_reads():
            for actor, pile, build in zip(self.seats, pools, builds, strict=True):
                if (
                    type(build) is not Build or not _key(build.actor) or build.actor != actor
                    or not _keys(build.main) or type(build.basics) is not tuple
                    or not all(map(_key, build.basics))
                    or len(build.main) + len(build.basics) < 40
                ):
                    raise ValueError("Invalid limited deck")
                pool = {card.uid: card for card in pile}
                main = []
                for uid in build.main:
                    if uid not in pool or pool[uid].kind is not Kind.ORDINARY:
                        raise ValueError("Expected own ordinary drafted card")
                    main.append(pool.pop(uid).english_name)
                main.extend(record.name for record in _basic_supply(database, build.basics))
                seats.append(Seat(actor, sideboard=tuple(pool.values()), selected=build.selected))
                libraries.append(tuple(main))
        placement = ConspiracyPlacement.place(tuple(seats), self.seed)
        return DraftPreparation(placement, tuple(libraries), self.notes, self.note_sources,
                                tuple(seat.sideboard for seat in seats))

    def checkpoint_conspiracy(self, database, builds, choices, *, sealed_rounds, programs=()):
        """Private replay witness. Never publish names or recover choices from untrusted bytes."""
        with database.pinned_reads():
            self.validate_manifest(database, sealed_rounds, programs)
            plan = self.prepare_conspiracy(database, builds)
            return self._conspiracy_bytes(plan, builds, choices)

    def _conspiracy_bytes(self, plan, builds, choices):
        import json

        plan.seal(choices)
        packs = [[(p.uid, p.product.value, [(c.uid, c.english_name, c.kind.value, c.hidden_agenda)
                                           for c in p.cards]) for p in row] for row in self.rounds]
        decks = [(b.actor, b.main, b.basics, b.selected) for b in builds]
        agenda = [(c.uid, c.incarnation, c.ability, c.owner, c.names, c.double)
                  for c in sorted(choices, key=lambda c: c.uid)]
        notes = tuple(zip(plan.note_sources, plan.notes, strict=True))
        piles = [[card.uid for card in pile] for pile in self.piles]
        # A final pile cannot distinguish a declined trade from another sequence
        # with the same allocation. Retain all replayed decisions privately.
        history = self._private_history()
        return json.dumps(["draft-conspiracy-v2", self.seed, packs, history, piles, decks, plan.libraries,
                           plan.setup.first, notes, agenda, [(k, a.value) for k, a in self.instructions]],
                          separators=(",", ":")).encode()

    def _check_conspiracy(self, checkpoint, plan, builds, choices):
        if type(checkpoint) is not bytes or checkpoint != self._conspiracy_bytes(plan, builds, choices):
            raise ValueError("Conspiracy checkpoint differs from sealed registration")

    def start_conspiracy_review(self, database, builds, choices, *, shuffle_and_open,
                                checkpoint=None, sealed_rounds=None, programs=()):
        """Seal before calling a trusted detached opener. Never authorize admission."""
        from collections import Counter
        from .model import GameState

        with database.pinned_reads():
            if sealed_rounds is not None:
                self.validate_manifest(database, sealed_rounds, programs)
            elif checkpoint is not None or programs:
                raise ValueError("Expected sealed manifest for Conspiracy replay")
            plan = self.prepare_conspiracy(database, builds)
            if checkpoint is not None:
                self._check_conspiracy(checkpoint, plan, builds, choices)
        setup = plan.setup
        table = plan.seal(choices)

        def checked_open(libraries, sources):
            state = shuffle_and_open(plan, sources)
            if (type(state) is not GameState or type(state.config.seed) is not int
                    or state.config.seed != self.seed
                    or type(state.config.starting_life) is not int
                    or type(state.config.opening_hand_size) is not int
                    or state.config.starting_life != 20 or state.config.opening_hand_size != 7
                    or set(state.players) != set(self.seats)
                    or tuple(state.turn_order) != tuple(setup.turn_order)
                    or not state.started or state.game_over):
                raise ValueError("Invalid draft opening configuration")
            seen = set()
            refs = set()
            for seat, library in zip(self.seats, libraries, strict=True):
                player = state.players[seat]
                if (player.seat != seat or type(player.life) is not int or player.life != 20
                        or len(player.zones.get("hand", ())) != 7):
                    raise ValueError("Expected default draft opening")
                names = Counter()
                for zone in ("hand", "library"):
                    for uid in player.zones.get(zone, ()):
                        card = state.cards.get(uid)
                        if (not _key(uid) or uid in seen or card is None or card.object_id != uid
                                or card.owner != seat or card.zone != zone or card.is_token
                                or not _key(card.ref) or card.ref in refs
                                or card.object_kind != "card" or card.controller != seat
                                or card.revealed_to or set(card.known_to) - {seat}):
                            raise ValueError("Invalid private opening zones")
                        seen.add(uid)
                        refs.add(card.ref)
                        names[card.printed_name] += 1
                if names != Counter(library):
                    raise ValueError("Opening changed a drafted deck")
            if seen != set(state.cards) or any(
                cards for player in state.players.values()
                for zone, cards in player.zones.items() if zone not in ("hand", "library")
            ):
                raise ValueError("Unexpected cards in default draft opening")
            return state

        if setup.shared_turns or not setup.attack_multiple or setup.range_of_influence is not None:
            raise ValueError("Expected multiplayer free-for-all")
        table.start(shuffle_and_open=checked_open)
        return table



def _basic_supply(database, basics):
    from .characteristic_evaluation import type_parts

    if type(basics) is not tuple or not all(map(_key, basics)):
        raise ValueError("Expected basic land identifiers")
    for oracle_id in basics:
        try:
            record = database.by_oracle_id(oracle_id)
        except KeyError:
            raise ValueError("Unknown added land") from None
        types, _, supers = type_parts(record.type_line.split(" // ")[0])
        if record.oracle_id != oracle_id or "basic" not in supers or "land" not in types:
            raise ValueError("Only basic lands may be added")
        yield record
