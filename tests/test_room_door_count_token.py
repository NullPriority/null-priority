from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.shared_type_doors import ROOM_DOOR_AMOUNT_CAPABILITY
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card
import test_nonmodal_face_mana_value as room_cases


class RoomDoorCountTokenTests(InheritedNativeFixture, unittest.TestCase):
    cast_room_half = room_cases.NonmodalFaceManaValueRuntimeTests.cast_room_half
    room_unlock_offer = room_cases.NonmodalFaceManaValueRuntimeTests.room_unlock_offer
    resolve_room_abilities = room_cases.NonmodalFaceManaValueRuntimeTests.resolve_room_abilities
    room = "Archive Corridor // Lantern Court"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "room-token-size.sqlite"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "room-door-count-token-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Door count token witness", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def new_tokens(self, game):
        return [card for card in game.state.cards.values() if card.object_kind == "token" and card.zone == "battlefield"]

    def test_paid_second_door_sets_one_token_size_and_replays(self):
        game = self.session(70962601)
        room = self.add(game.engine, self.room, zone="hand")
        hidden = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand", ref="room-token-private-card")
        self.assert_closed(game, room)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 3, "W": 2})
        self.checkpoint(game)
        self.cast_room_half(game, room, "Archive Corridor", reserve={"C":2,"W":1})
        self.assertEqual([], self.new_tokens(game))
        room = game.state.cards[room.object_id]
        offer = self.room_unlock_offer(game, room, "Lantern Court")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id":offer["id"],"pay":"auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id":offer["id"],"pay":"auto"})
        self.assertTrue(result.ok, result.summary)
        game = self.replay(game, load=True)
        self.resolve_room_abilities(game, "pilot:A")
        token, = self.new_tokens(game)
        self.assertEqual("A", token.controller)
        self.assertEqual((2,2), tuple(game.engine._numeric_stat(token.object_id,key)
                                     for key in ("power","toughness")), "both doors set the token size")
        self.assertIn("flying", game.engine._combat_keywords(token))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:D", full=True)))
        self.replay(game, load=True)

    def test_token_statistics_require_the_typed_door_quantity(self):
        report, semantics = register_card(self.db, self.registry, self.room)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        card = self.db.lookup(self.room, fuzzy=False)
        program, = (p for p in semantics.programs_for_oracle(card.oracle_id)
                    if ROOM_DOOR_AMOUNT_CAPABILITY in p.capability_dependencies)
        dependencies = tuple(cap for cap in program.capability_dependencies
                             if cap != ROOM_DOOR_AMOUNT_CAPABILITY)
        changed = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        checked = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(checked["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:"+ROOM_DOOR_AMOUNT_CAPABILITY, checked["blockers"])

    def test_counting_one_per_room_fails_the_native_token_witness(self):
        from quorune import card_program_faces

        original = card_program_faces.controlled_unlocked_room_door_count
        def at_most_one(*args, **kwargs):
            count = original(*args, **kwargs)
            return min(count, 1) if count is not None else None
        test = type(self)("test_paid_second_door_sets_one_token_size_and_replays")
        result = unittest.TestResult()
        with patch.object(card_program_faces, "controlled_unlocked_room_door_count", side_effect=at_most_one):
            test.run(result)
        self.assertFalse(result.errors)
        self.assertEqual(1, len(result.failures))
        self.assertIn("both doors set the token size", result.failures[0][1])


class EntryEnchantmentOrRoomChoiceTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = False
    profile = "commander_review"
    steward = "Aster Bridge Steward"
    land = "Aster Bridge Approach"
    entrant = "Aster Hall Attendant"
    enchantment = "Aster Glass Seal"
    nonenchantment = "Aster Brass Marker"
    hidden_marker = "Aster Private Dispatch"
    first_door = "Aster Map Depository"
    second_door = "Aster Lantern Hall"
    room = first_door + " // " + second_door
    recall = "Aster Hall Recall"
    capability = "resolution.choice.entry_enchantment_return_or_room_unlock"
    entrant_rules = (
        "Vigilance\nWhen this creature enters the battlefield, return an enchantment card "
        "from your graveyard to your hand or unlock a locked door of a Room you control."
    )
    cast_room_half = room_cases.NonmodalFaceManaValueRuntimeTests.cast_room_half
    room_unlock_offer = room_cases.NonmodalFaceManaValueRuntimeTests.room_unlock_offer
    resolve_room_abilities = room_cases.NonmodalFaceManaValueRuntimeTests.resolve_room_abilities

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        root = Path(cls.temporary.name)
        common = (
            (cls.steward, "Legendary Creature — Advisor", "{1}", "", "1", "4"),
            (cls.land, "Basic Land — Plains", "", "", None, None),
            (cls.entrant, "Creature — Scout", "{1}", cls.entrant_rules, "2", "3"),
            (cls.enchantment, "Enchantment", "{1}", "", None, None),
            (cls.nonenchantment, "Artifact", "{1}", "", None, None),
            (cls.hidden_marker, "Instant", "{1}", "", None, None),
            (cls.recall, "Instant", "{1}", "", None, None),
        )
        rows = [{
            "oracle_id": f"868af63e-ad1e-4914-a0ee-3eabbb5005f{index}",
            "name": name, "type_line": kind, "mana_cost": cost, "cmc": 1 if cost else 0,
            "oracle_text": rules, "layout": "normal", "colors": [], "color_identity": ["W"],
            "legalities": {"commander": "legal"},
            **({"power": power, "toughness": toughness} if power is not None else {}),
            **({"keywords": ["Vigilance"]} if name == cls.entrant else {}),
        } for index, (name, kind, cost, rules, power, toughness) in enumerate(common)]
        rows.append({
            "oracle_id": "868af63e-ad1e-4914-a0ee-3eabbb5005f9",
            "name": cls.room, "layout": "split", "cmc": 5, "mana_cost": "{1} // {4}",
            "type_line": "Enchantment — Room // Enchantment — Room", "colors": [],
            "color_identity": ["W"], "legalities": {"commander": "legal"},
            "card_faces": [
                {"name": cls.first_door, "type_line": "Enchantment — Room", "mana_cost": "{1}", "colors": [],
                 "oracle_text": "When you unlock this door, you gain 2 life."},
                {"name": cls.second_door, "type_line": "Enchantment — Room", "mana_cost": "{4}", "colors": [],
                 "oracle_text": "When you unlock this door, you gain 3 life."},
            ],
        })
        fixture = root / "aster-room-choice.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": rows}), encoding="utf-8")
        path = root / "aster-room-choice.sqlite3"
        build_fixture_database(fixture, path)
        cls.db = CardDatabase(path)
        from quorune.rules.capabilities import CapabilityRegistry

        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        if not any(row["id"] == cls.capability for row in raw["capabilities"]):
            donor = next(row for row in raw["capabilities"] if row["id"] == ROOM_DOOR_AMOUNT_CAPABILITY)
            raw["capabilities"].append({**donor, "id": cls.capability})
        cls.registry = CapabilityRegistry(raw)
        cls.registry.mark_evidence_verified("0" * 64)
        cls.deck = DeckDefinition("Synthetic Aster Hall", [
            DeckEntry(cls.steward, 1, "commander"), DeckEntry(cls.land, 30),
        ], [cls.steward])

    def _original_room(self, game, seat, *, ref):
        from quorune.shared_type_doors import SharedTypeDoors

        room = self.add(game.engine, self.room, seat=seat, ref=ref)
        room.active_face = self.first_door
        room.shared_type_doors = SharedTypeDoors((self.first_door, self.second_door), (self.first_door,))
        return room

    def _reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        accepted = len(game.commands)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(accepted, len(game.commands))

    def _state_card(self, game, card):
        return game.state.cards[card.object_id]

    def _program(self, game=None):
        binding, semantics = register_card(self.db, self.registry, self.entrant)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        record = self.db.lookup(self.entrant, fuzzy=False)
        programs = semantics.programs_for_oracle(record.oracle_id)
        entry, = [program for program in programs if self.capability in program.capability_dependencies]
        if game is not None:
            for program in programs:
                game.engine.semantics.put(program)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        return entry

    def _enter(self, game, entrant, program):
        self.cast(game, "A", entrant)
        self.resolve_top(game)
        self.assertEqual("battlefield", self._state_card(game, entrant).zone)
        self.assertIn("vigilance", game.engine._combat_keywords(self._state_card(game, entrant)))
        item, = [item for item in game.state.stack if item.semantic_key == program.key]
        self.assertEqual("A", item.controller)
        self.assertFalse(item.targets)
        self.assertFalse(item.modes)
        return item

    def _open(self, game, hidden, expected):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        offered = game.packet("pilot:A", full=True)["decision"]
        action, = offered["legal_actions"]
        self.assertEqual("choice", action["choice_schema"]["field"])
        self.assertEqual(set(expected), set(action["choice_schema"]["legal_values"]))
        self.assertTrue(hidden.ref not in json.dumps(offered))
        self.assertTrue(hidden.printed_name not in json.dumps(offered))
        for observer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertIsNone(game.packet(observer, full=True)["decision"])

    def _select(self, game, choice):
        answer = game.act("pilot:A", {"action_id": "choose", "choice": choice})
        self.assertTrue(answer.ok, answer.summary)

    def _install_recall(self, game):
        from quorune.semantics import SemanticProgram

        card = self.db.lookup(self.recall, fuzzy=False)
        game.engine.semantics.put(SemanticProgram(
            key=f"{card.oracle_id}:spell:front", label="Synthetic Aster recall",
            oracle_id=card.oracle_id, ability_id="spell:front",
            target_schema={"zones": ["battlefield"], "categories": ["permanent"], "count": 1},
            effects=[{"op": "bounce", "card": "$target.0"}],
        ))

    def test_entry_choice_unlocks_exact_controlled_door_without_payment_and_replays(self):
        game = self.session(34742601)
        entrant = self.add(game.engine, self.entrant, zone="hand")
        room = self._original_room(game, "B", ref="aster-borrowed-room")
        foreign = self._original_room(game, "C", ref="aster-foreign-room")
        seal = self.add(game.engine, self.enchantment, zone="graveyard", ref="aster-own-seal")
        hidden = self.add(game.engine, self.hidden_marker, seat="D", zone="hand")
        game.engine.change_control(room.object_id, "A")
        entry = self._program(game)
        self.prepare(game, mana={"C": 1})
        self.checkpoint(game)
        self._enter(game, entrant, entry)
        answer = f"unlock:{room.ref}:{self.second_door}"
        self._open(game, hidden, [answer, "return:" + seal.ref])
        for actor, rejected in (("B", answer), ("A", "decline"), ("A", f"unlock:{room.ref}:{self.first_door}"),
                                ("A", f"unlock:{foreign.ref}:{self.second_door}")):
            self._reject(game, actor, {"action_id": "choose", "choice": rejected})
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))

        stale = self.replay(game, load=True)
        old_id = self._state_card(stale, room).logical_object_id
        stale.engine.move_card(room.object_id, "hand", log=False, semantic_events=False)
        stale.engine.move_card(room.object_id, "battlefield", controller="A", log=False, semantic_events=False)
        reentered = self._state_card(stale, room)
        self.assertNotEqual(old_id, reentered.logical_object_id)
        unchanged = reentered.shared_type_doors
        stale_cutoff = stale.state.event_sequence
        self._select(stale, answer)
        self.assertIsNone(self.resolve(stale))
        self.assertEqual(unchanged, self._state_card(stale, room).shared_type_doors)
        self.assertFalse(any(event.event_id > stale_cutoff and event.code.startswith("room.")
                             for event in stale.state.events))

        from quorune.rules import room_unlock

        altered = self.replay(game, load=True)
        cut = altered.state.event_sequence
        with patch.object(room_unlock, "collect_room_unlock_events", return_value=None):
            self._select(altered, answer)
        self.assertEqual((self.first_door, self.second_door),
                         self._state_card(altered, room).shared_type_doors.unlocked)
        self.assertFalse(any(event.event_id > cut and event.code.startswith("room.") for event in altered.state.events))
        self.assertIsNone(self.resolve(altered))
        self.assertEqual(40, altered.state.players["A"].life)

        game = self.replay(game, load=True)
        before = game.state.event_sequence
        self._select(game, answer)
        live = self._state_card(game, room)
        self.assertEqual(("B", "A", (self.first_door, self.second_door)),
                         (live.owner, live.controller, live.shared_type_doors.unlocked))
        self.assertEqual((self.first_door,), self._state_card(game, foreign).shared_type_doors.unlocked)
        self.assertEqual("graveyard", self._state_card(game, seal).zone)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        published = [event for event in game.state.events if event.event_id > before and event.code.startswith("room.")]
        self.assertEqual(["room.door_unlocked", "room.fully_unlocked"], [event.code for event in published])
        self.assertEqual((room.ref, self.second_door, live.logical_object_id),
                         (published[0].details["card"], published[0].details["door"],
                          published[0].details["logical_object_id"]))
        self.assertEqual(live.logical_object_id, published[1].details["logical_object_id"])
        self.resolve_room_abilities(game, "pilot:A")
        self.assertEqual(43, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_return_branch_filters_graveyard_and_skips_stale_room(self):
        game = self.session(34742602)
        entrant = self.add(game.engine, self.entrant, zone="hand")
        room = self._original_room(game, "A", ref="aster-room-before-recall")
        legal = self.add(game.engine, self.enchantment, zone="graveyard", ref="aster-return-eligible")
        foreign = self.add(game.engine, self.enchantment, seat="B", zone="graveyard", ref="aster-return-foreign")
        wrong_type = self.add(game.engine, self.nonenchantment, zone="graveyard", ref="aster-return-wrong-type")
        relay = self.add(game.engine, self.recall, seat="B", zone="hand")
        hidden = self.add(game.engine, self.hidden_marker, seat="D", zone="hand")
        entry = self._program(game)
        self._install_recall(game)
        self.prepare(game, mana={"C": 1})
        game.state.players["B"].mana_pool["C"] = 1
        self.checkpoint(game)
        self._enter(game, entrant, entry)
        self.cast(game, "B", relay, [room.ref])
        self.resolve_top(game)
        self.assertEqual("hand", self._state_card(game, room).zone)

        answer = "return:" + legal.ref
        self._open(game, hidden, [answer])
        for invalid in ("return:" + foreign.ref, "return:" + wrong_type.ref,
                        f"unlock:{room.ref}:{self.second_door}", "decline"):
            self._reject(game, "A", {"action_id": "choose", "choice": invalid})
        game = self.replay(game, load=True)
        self._select(game, answer)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", self._state_card(game, legal).zone)
        self.assertEqual(("graveyard", "graveyard"), (self._state_card(game, foreign).zone,
                                                    self._state_card(game, wrong_type).zone))
        self.replay(game, load=True)

    def test_no_legal_branch_emits_no_resolution_choice(self):
        game = self.session(34742603)
        entrant = self.add(game.engine, self.entrant, zone="hand")
        self._original_room(game, "B", ref="aster-only-foreign-room")
        self.add(game.engine, self.enchantment, seat="B", zone="graveyard", ref="aster-only-foreign-seal")
        self.add(game.engine, self.nonenchantment, zone="graveyard", ref="aster-only-wrong-type")
        entry = self._program(game)
        self.prepare(game, mana={"C": 1})
        self.checkpoint(game)
        self._enter(game, entrant, entry)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        self.assertEqual(40, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_complete_entry_branch_scope_rejects_malformed_carriers(self):
        from quorune.replacement.immutable import thaw_value

        entry = self._program()
        self.assertIsNone(entry.target_schema)
        effect, = thaw_value(entry.effects)
        self.assertEqual("choose_option", effect["op"])
        self.assertIn("entry_reclaim_or_unlock", effect)
        for modified in (
            replace(entry, event="activate"),
            replace(entry, target_schema={"zones": ["graveyard"], "categories": ["card"], "count": 1}),
            replace(entry, effects=[effect, effect]),
            replace(entry, effects=[{**effect, "unexpected": True}]),
            replace(entry, effects=[{**effect, "entry_reclaim_or_unlock": True}]),
        ):
            with self.subTest(event=modified.event, target=modified.target_schema, count=len(modified.effects)):
                bound = bind_semantic_program_runtime(modified, capability_registry=self.registry, profile=self.profile)
                self.assertFalse(bound["strict"])



if __name__ == "__main__":
    unittest.main()
