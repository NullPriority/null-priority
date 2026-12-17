"""Trusted Attraction instructions. No player-selected card IDs or dice.

Bind once to prepared private piles at setup. Keep the binding alongside the
private setup snapshot. GameState owns membership and incarnation, StackItem
owns the public completion receipt. Execute inside the host action transaction.
"""
from __future__ import annotations

from dataclasses import InitVar, dataclass, field

from ..characteristic_evaluation import type_parts
from ..characteristic_read_frames import read_characteristic_field
from ..compiler.attraction_templates import AttractionAction
from ..model import CardInstance, StackItem
from ..rules.attractions import AttractionPrinting, CommandPile, check_pile_set
from ..rules.night_shift_dice import roll_adjusted_game_die


def _unique_membership(host, oid, seat, zone):
    locations = [(player, name) for player, state in host.state.players.items()
                 for name, ids in state.zones.items() for value in ids if value == oid]
    if (len(locations) != 1 or locations[0][1] != zone
            or (seat is not None and locations[0][0] != seat)):
        raise ValueError("Inconsistent Attraction zone membership")


@dataclass(frozen=True, slots=True)
class _Copy:
    object_id: str
    original: str
    owner: str
    printing: AttractionPrinting

    def current(self, host) -> CardInstance:
        card = host.state.cards.get(self.object_id)
        ref = self.printing.reference
        if (card is None or card.object_id != self.object_id or card.owner != self.owner
                or card.oracle_id != ref.oracle_id or card.printed_name != self.printing.english_name
                or card.printing is None
                or card.printing.scryfall_id != ref.printing_id
                or type(card.zone_change_counter) is not int or card.zone_change_counter < 0
                or card.is_token or card.is_commander or not card.is_card_object):
            raise ValueError("Attraction physical copy no longer matches setup")
        # Every consumer, including restored receipts and turn actions, reads
        # the same private pile membership and committed zone transition.
        if card.logical_object_id == self.original:
            if card.zone != "command" or card.face_down is not True:
                raise ValueError("Stale Attraction deck membership")
        elif (card.zone_change_counter < int(self.original.rpartition("@")[2])
              or card.zone not in ("battlefield", "exile", "command")):
            raise ValueError("Unresolved Attraction movement")
        _unique_membership(host, self.object_id,
                           None if card.zone == "battlefield" else self.owner, card.zone)
        return card


_BOUND = object()


@dataclass(frozen=True, slots=True)
class AttractionTable:
    game_id: str
    copies: tuple[_Copy, ...] = field(repr=False)

    bound: InitVar[object] = None

    def __post_init__(self, bound):
        if type(self.copies) is not tuple or (self.copies and bound is not _BOUND):
            raise ValueError("Use bind for prepared Attraction decks")

    @classmethod
    def bind(cls, host, piles: tuple[CommandPile, ...], ordered_ids: dict[str, tuple[str, ...]] | None = None):
        """Bind prepare_attractions output in bottom-to-top order, including duplicates."""
        check_pile_set(piles)
        printing_ids = {entry.reference.printing_id for pile in piles for entry in pile.cards}
        oracle_ids = {entry.reference.oracle_id for pile in piles for entry in pile.cards}
        # The prepared pile determines order. Physical duplicates are assigned
        # in private command order, never by a public choice or mapping order.
        def printing_id(card):
            return getattr(card.printing, "scryfall_id", None)

        owners = {pile.owner for pile in piles}
        expected = set()
        for oid, card in host.state.cards.items():
            if printing_id(card) not in printing_ids and card.oracle_id not in oracle_ids:
                continue
            if card.zone in ("library", "hand"):
                raise ValueError("Attraction in initial main deck")
            if card.owner in owners and card.zone == "command":
                expected.add(oid)
        if ordered_ids is None:
            ordered_ids = {}
            for pile in piles:
                if pile.owner not in host.state.players:
                    raise ValueError("Unknown Attraction owner")
                buckets = {}
                for oid in reversed(host.state.players[pile.owner].zones["command"]):
                    card = host.state.cards.get(oid)
                    if oid in expected:
                        buckets.setdefault(printing_id(card), []).append(oid)
                ids = []
                for entry in pile.cards:
                    bucket = buckets.get(entry.reference.printing_id)
                    if not bucket:
                        raise ValueError("Missing prepared Attraction printing")
                    ids.append(bucket.pop())
                ordered_ids[pile.owner] = tuple(ids)
        if (len(piles) != len(ordered_ids) or {p.owner for p in piles} != set(ordered_ids)
                or not ordered_ids.keys() <= host.state.players.keys()):
            raise ValueError("Expected exactly one physical pile per registered owner")
        copies = []
        seen = set()
        for pile in piles:
            ids = ordered_ids[pile.owner]
            if (type(ids) is not tuple or not ids or len(ids) != len(pile.cards)):
                raise ValueError("Invalid prepared pile")
            for oid, printing in zip(ids, pile.cards, strict=True):
                card = host.state.cards.get(oid)
                if (type(oid) is not str or not oid or card is None or oid in seen
                        or card.zone != "command" or card.face_down is not True):
                    raise ValueError("Expected distinct face-down command cards")
                copy = _Copy(oid, card.logical_object_id, pile.owner, printing)
                copy.current(host)
                copies.append(copy)
                seen.add(oid)
        if expected != seen:
            raise ValueError("Unexpected extra Attraction copy")
        return cls(host.state.game_id, tuple(copies), _BOUND)

    def _check_receipt(self, host, actor, instruction, result, objects):
        # A public receipt names historical incarnations. A later zone change
        # or change of control must not replay the roll or open another card.
        by_id = {copy.object_id: copy for copy in self.copies}
        seen = set()
        for logical in objects:
            oid, _, suffix = logical.rpartition("@")
            copy = by_id.get(oid)
            if (copy is None or oid in seen or not suffix.isascii() or not suffix.isdigit()
                    or (len(suffix) > 1 and suffix.startswith('0'))):
                raise ValueError("Invalid Attraction receipt identity")
            seen.add(oid)
            original = int(copy.original.rpartition("@")[2])
            if not original < int(suffix) <= copy.current(host).zone_change_counter:
                raise ValueError("Invalid Attraction receipt incarnation")
            if instruction is AttractionAction.OPEN:
                if copy.owner != actor or int(suffix) != original + 1:
                    raise ValueError("Invalid Attraction opening receipt")
            elif result not in copy.printing.lights:
                raise ValueError("Unlit Attraction visit receipt")

    def _top(self, host, actor):
        top = None
        for copy in reversed(self.copies):
            if copy.owner != actor:
                continue
            card = copy.current(host)
            # An Attraction returned to command (including junkyard) is a new object.
            if card.logical_object_id != copy.original:
                continue
            if top is None:
                top = copy
        return top

    def _open(self, host, actor, selections):
        copy = self._top(host, actor)
        if copy is None:
            if selections:
                raise ValueError("No Attraction entry can use replacement selections")
            return None, ()
        card = copy.current(host)
        before = card.zone_change_counter
        moved = host.move_card(
            card.object_id, "battlefield", controller=actor, putting_player=actor,
            semantic_events=True, reason="Open an Attraction",
            replacement_selections=selections,
        )
        if moved is not card or copy.current(host) is not moved:
            raise ValueError("Unexpected Attraction transition identity")
        # Check the remaining private pile after replacement processing too.
        self._top(host, actor)
        if moved.zone != "battlefield":
            # Prevention keeps the original concealed copy. A committed redirect
            # must already have passed the host's replacement loop (CR 718.6).
            if moved.logical_object_id == copy.original:
                if moved.zone != "command" or moved.face_down is not True:
                    raise ValueError("Invalid prevented Attraction transition")
            elif moved.zone not in ("command", "exile") or moved.zone_change_counter != before + 1:
                raise ValueError("Unresolved Attraction replacement")
            return None, ()
        if moved.zone_change_counter != before + 1 or moved.face_down is not False:
            raise ValueError("Unconfirmed Attraction entry")
        _unique_membership(host, moved.object_id, moved.controller, "battlefield")
        entered = moved.logical_object_id
        host._dispatch_semantic_event("attraction.opened", {
            "player": actor, "object_id": moved.object_id,
            "logical_object_id": moved.logical_object_id,
        })
        return None, (entered,)

    def visit_subjects(self, host, actor):
        if (host.state.game_id != self.game_id or actor not in host.state.players
                or not host.state.players[actor].in_game):
            raise ValueError("Invalid Attraction visit actor or table")
        by_id = {c.object_id: c for c in self.copies}
        eligible = []
        seen = set()
        for card in host._semantic_event_sources(zones={"battlefield"}):
            if card.zone != "battlefield" or card.phased_out or card.controller != actor:
                continue
            line = read_characteristic_field(host, card, "type_line")
            if "attraction" not in type_parts(str(line or ""))[1]:
                continue
            copy = by_id.get(card.object_id)
            if card.annotations.get("copy_overrides") is not None:
                raise ValueError("Copied Attraction needs verified light provenance")
            if copy is None or copy.current(host) is not card:
                raise ValueError("Missing verified Attraction lights")
            if card.object_id in seen or card.zone_change_counter <= int(copy.original.rpartition("@")[2]):
                raise ValueError("Duplicate or unopened Attraction source")
            seen.add(card.object_id)
            eligible.append((card, copy.printing.lights))
        # Omission by the event source filter cannot suppress a mandatory roll.
        for copy in self.copies:
            if copy.object_id not in seen:
                copy.current(host)
        for card in host.state.cards.values():
            if card.object_id in seen:
                continue
            if card.zone == "battlefield" and not card.phased_out and card.controller == actor:
                line = read_characteristic_field(host, card, "type_line")
                if "attraction" in type_parts(str(line or ""))[1]:
                    raise ValueError("Incomplete Attraction source enumeration")
        return tuple(eligible)

    def visit_precombat(self, host, item: StackItem, *, trigger_batch: list[StackItem]):
        """CR 703.4g alone conditions the roll on controlling an Attraction."""
        subjects = self.visit_subjects(host, item.controller)
        if subjects:
            return self._roll_visit(host, item, 0, trigger_batch)
        return None

    def _visit(self, host, item, pointer):
        self.visit_subjects(host, item.controller)  # validate provenance before rolling
        return self._roll_visit(host, item, pointer)

    def _roll_visit(self, host, item, pointer, trigger_batch=None):
        actor = item.controller
        occurrence = roll_adjusted_game_die(host, item, sides=6, instruction_pointer=pointer)
        if (type(occurrence.single_result) is not int or occurrence.instruction_key != f"{item.ref}|{pointer}" or occurrence.seat != actor
                or occurrence.sides != 6):
            raise ValueError("Mismatched Attraction die")
        result = occurrence.single_result
        # Roll replacements may change control or remove a source. CR 701.52a
        # checks lights and control after the adjusted result is known.
        matches = tuple(card for card, lights in self.visit_subjects(host, actor) if result in lights)
        identities = tuple(card.logical_object_id for card in matches)
        if matches:
            # One discovery batch, restricted to the visited sources.
            host._dispatch_semantic_event("attraction.visited", {
                "player": actor, "result": result, "stack": item.ref,
                "instruction_pointer": pointer,
            }, sources=matches, **({"trigger_batch": trigger_batch} if trigger_batch is not None else {}))
        return result, identities

    def resolve(self, host, item: StackItem, instruction: AttractionAction, *, pointer: int,
                replacement_selections=()) -> tuple[int | None, tuple[str, ...]]:
        """Trusted instruction only. Repeat delivery returns the original public result."""
        actor = item.controller
        if (host.state.game_id != self.game_id or actor not in host.state.players
                or not host.state.players[actor].in_game or type(pointer) is not int
                or pointer < 0 or not item.ref or type(instruction) is not AttractionAction
                or (instruction is AttractionAction.VISIT and replacement_selections)):
            raise ValueError("Invalid Attraction instruction")
        key = f"attraction_resolution_{pointer}"
        binding = [self.game_id, item.stack_id, item.ref, actor, instruction.value, pointer]
        if key in item.context:
            saved = item.context[key]
            if (type(saved) is not dict or type(saved.get("binding")) is not list
                    or saved["binding"] != binding or type(saved["binding"][-1]) is not int
                    or set(saved) != {"binding", "result", "objects"}
                    or type(saved["objects"]) is not list
                    or any(type(x) is not str or not x for x in saved["objects"])
                    or len(set(saved["objects"])) != len(saved["objects"])
                    or (instruction is AttractionAction.VISIT and type(saved["result"]) is not int)
                    or (instruction is AttractionAction.OPEN and (saved["result"] is not None
                                                   or len(saved["objects"]) > 1))):
                raise ValueError("Stale Attraction receipt")
            self._check_receipt(host, actor, instruction, saved["result"], saved["objects"])
            return saved["result"], tuple(saved["objects"])
        if instruction is AttractionAction.OPEN:
            result, objects = self._open(host, actor, replacement_selections)
        else:
            result, objects = self._visit(host, item, pointer)
        item.context[key] = {"binding": binding, "result": result, "objects": list(objects)}
        return result, objects
