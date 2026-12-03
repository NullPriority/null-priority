from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from inherited_composition_fixture import InheritedNativeFixture
from quorune.deck import DeckDefinition, DeckEntry
from quorune.mana_restriction_model import (
    ROOM_CAST_UNLOCK_MANA_CAPABILITY,
    ROOM_CAST_UNLOCK_MANA_RESTRICTION,
    canonical_mana_spend_restriction,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.shared_type_doors import SharedTypeDoors
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card
import test_room_door_count_token as token_cases


class RoomRestrictedManaTests(InheritedNativeFixture, unittest.TestCase):
    cast_room_half = token_cases.RoomDoorCountTokenTests.cast_room_half
    room_unlock_offer = token_cases.RoomDoorCountTokenTests.room_unlock_offer
    resolve_room_abilities = token_cases.RoomDoorCountTokenTests.resolve_room_abilities
    new_tokens = token_cases.RoomDoorCountTokenTests.new_tokens
    room = "Kiln Alcove // Rook Loft"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "room-restricted-mana.sqlite"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "room-restricted-mana-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Room mana witness", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_first_main_mana_pays_for_room_cast_and_unlock_and_replays(self):
        game = self.session(70962701)
        room = self.add(game.engine, self.room, ref="installed-room")
        room.shared_type_doors = SharedTypeDoors(("Kiln Alcove","Rook Loft"), ("Kiln Alcove",))
        other = self.add(game.engine, self.room, zone="hand", ref="fresh-room")
        bolt = self.add(game.engine, "Pinprick Bolt", zone="hand")
        hidden = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand", ref="private-room-ability-card")
        for card in (room, bolt):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.phase_index = 2
        game.state.phase, game.state.step = "beginning", "draw"
        game.state.priority_player = "A"
        game.engine.pump()
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual(("beginning", "draw"), (game.state.phase, game.state.step))
        self.checkpoint(game)
        self.until(game, lambda value: value.state.phase=="precombat_main" and bool(value.state.stack))
        parent, = game.state.stack
        self.assertEqual(("A", room.object_id), (parent.controller, parent.source_object_id))
        self.assertEqual(0, game.state.players["A"].mana_pool["R"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.players["A"].mana_pool["R"])
        self.assertIn(ROOM_CAST_UNLOCK_MANA_RESTRICTION, json.dumps(game.state.players["A"].stats))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:D", full=True)))
        game = self.replay(game, load=True)

        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row.get("card")==bolt.ref for row in actions))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id":"cast", "card":bolt.ref, "targets":["B"], "pay":"auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_room_half(game, other, "Kiln Alcove")
        self.assertEqual(1, game.state.players["A"].mana_pool["R"])

        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offers = [row for row in actions if row.get("card")==room.ref and row.get("door")=="Rook Loft"]
        self.assertEqual(1,len(offers),"the restricted unit pays the real door action")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": offers[0]["id"],"pay":"auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": offers[0]["id"],"pay":"auto"})
        self.assertTrue(result.ok,result.summary)
        self.assertEqual(0, game.state.players["A"].mana_pool["R"])
        self.resolve_room_abilities(game,"pilot:A")
        token, = self.new_tokens(game)
        self.assertEqual((3,3),tuple(game.engine._numeric_stat(token.object_id,key) for key in ("power","toughness")))
        self.replay(game,load=True)

    def test_room_mana_cannot_drop_the_spending_capability(self):
        report, semantics = register_card(self.db,self.registry,self.room)
        self.assertTrue(report["strict_capability_ready"],report["blockers"])
        card=self.db.lookup(self.room,fuzzy=False)
        program, = (p for p in semantics.programs_for_oracle(card.oracle_id)
                    if ROOM_CAST_UNLOCK_MANA_CAPABILITY in p.capability_dependencies)
        deps=tuple(cap for cap in program.capability_dependencies if cap!=ROOM_CAST_UNLOCK_MANA_CAPABILITY)
        changed=replace(program,capability_dependencies=deps,
                        capability_closure=self.registry.closure(deps,profile="commander_review").to_dict())
        checked=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile="commander_review")
        self.assertFalse(checked["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:"+ROOM_CAST_UNLOCK_MANA_CAPABILITY,checked["blockers"])
        with self.assertRaises(ValueError):
            canonical_mana_spend_restriction((("room_unlock","any",()),("spell","subtypes_any",("arcane",))))

    def test_removing_the_unlock_context_breaks_the_ordinary_offer(self):
        from quorune.rules import room_unlock

        test = type(self)("test_first_main_mana_pays_for_room_cast_and_unlock_and_replays")
        result = unittest.TestResult()
        with patch.object(room_unlock,"ROOM_UNLOCK_MANA_SPEND_CONTEXT",None):
            test.run(result)
        self.assertFalse(result.errors)
        self.assertEqual(1,len(result.failures))
        self.assertIn("the restricted unit pays the real door action",result.failures[0][1])


class RoomUnlockCostReductionTests(InheritedNativeFixture, unittest.TestCase):
    room = "Dovetail Archive // Glass Index"
    doors = ("Dovetail Archive", "Glass Index")
    reducer = "Ledger Architect"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        path = folder / "room-unlock-reduction-synthetic.json"
        room_type = "Enchantment — Room"
        costs = ("{1}{U}", "{3}{W}")
        colors = ("U", "W")
        faces = [
            {"name": door, "type_line": room_type, "mana_cost": cost, "colors": [color],
             "oracle_text": "Unlock costs you pay cost {1} less." if door == cls.doors[1] else ""}
            for door, cost, color in zip(cls.doors, costs, colors, strict=True)
        ]
        records = [{
            "oracle_id": "00000000-0000-4000-8000-000000231000", "name": cls.room, "type_line": room_type,
            "layout": "split", "mana_cost": " // ".join(costs), "cmc": 6,
            "colors": list(colors), "color_identity": list(colors), "card_faces": faces,
            "legalities": {"commander": "legal"},
        }]
        definitions = (
            (cls.reducer, "Enchantment Creature — Scout", "{2}", 2,
             "Artifact spells you cast cost {1} less to cast.\nUnlock costs you pay cost {2} less."),
            ("Ordinary Cage", "Artifact", "{4}", 4, ""),
            ("Tapless Atlas", "Artifact", "{0}", 0, "{2}: Draw a card."),
            ("Fold the Ledger", "Instant", "{0}", 0, "Return target creature to its owner's hand."),
        )
        for index, (name, type_line, cost, value, text) in enumerate(definitions, 1):
            row = {"name": name, "type_line": type_line, "mana_cost": cost, "cmc": value,
                   "oracle_text": text, "oracle_id": f"00000000-0000-4000-8000-0000002310{index:02}",
                   "legalities": {"commander": "legal"}}
            if "Creature" in type_line:
                row.update(power="1", toughness="3")
            records.append(row)
        path.write_text(json.dumps({"schema_version": 1, "cards": records}), encoding="utf-8")
        db_path = folder / "room-unlock-reduction.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Synthetic unlock costs",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"])

    def find_offer(self, game, room):
        actions = self.actions(game)
        return next((row for row in actions if row.get("card") == room.ref and row.get("action") == "unlock_room"), None)

    def actions(self, game):
        return game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]

    def install_room(self, game):
        room = self.add(game.engine, self.room, ref="installed-test-room")
        room.shared_type_doors = SharedTypeDoors(self.doors, (self.doors[0],))
        return room

    def test_room_unlock_generic_reduction_keeps_its_exact_static_scope(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.room_unlock import ROOM_UNLOCK_COST_CAPABILITY, ROOM_UNLOCK_COST_EVENT

        card = self.db.lookup(self.reducer, fuzzy=False)
        compiled = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        cast, reduction = compiled.faces[0].nodes
        self.assertNotEqual(cast.event, reduction.event)
        self.assertEqual(ROOM_UNLOCK_COST_EVENT, reduction.event)
        self.assertEqual(2, reduction.handlers[0]["amount"])
        self.assertNotIn(ROOM_UNLOCK_COST_CAPABILITY, cast.capability_dependencies)
        for bad in ("{W}", "{X}", "{0}", "{21}"):
            unsupported = replace(card, oracle_text=card.oracle_text.replace("cost {2} less", f"cost {bad} less"))
            result = compile_oracle_card(unsupported, capability_registry=self.registry,
                                         capability_profile="commander_review")
            self.assertNotEqual("exact", result.status)
        report, registry = register_card(self.db, self.registry, self.reducer)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = (row for row in registry.programs_for_oracle(card.oracle_id) if row.event == ROOM_UNLOCK_COST_EVENT)
        kept = tuple(dep for dep in program.capability_dependencies if dep != ROOM_UNLOCK_COST_CAPABILITY)
        stripped = replace(program, capability_dependencies=kept,
            capability_closure=self.registry.closure(kept, profile="commander_review").to_dict() if kept else None)
        denied = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(denied["strict"], denied)
        self.assertIn("capability:undeclared_runtime_dependency:" + ROOM_UNLOCK_COST_CAPABILITY, denied["blockers"])

    def test_room_unlock_generic_reductions_stack_to_floor_and_preserve_colored_payment(self):
        game = self.session(2310_831)
        room = self.install_room(game)
        provider = self.add(game.engine, self.reducer, ref="own-architect-one")
        self.add(game.engine, self.reducer, ref="own-architect-two")
        self.add(game.engine, self.reducer, seat="B", ref="foreign-architect")
        ordinary = self.add(game.engine, "Ordinary Cage", zone="hand", ref="ordinary-cast")
        activation = self.add(game.engine, "Tapless Atlas", ref="ordinary-activation")
        for card in (room, provider, ordinary, activation):
            self.assert_closed(game, card)
        self.prepare(game)
        self.assertIsNone(self.find_offer(game, room), "Generic reductions must never erase the white pip")
        game.state.players["A"].mana_pool["W"] = 1
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.engine.pump()
        self.checkpoint(game)

        # The unlock owner can pay {W}; the other cast and activation cost owners cannot.
        offer = self.find_offer(game, room)
        self.assertIsNotNone(offer, "Two current reducers must make the exact Room unlock affordable")
        self.assertEqual(("{W}", 0, 1), (offer["cost"], offer["requirements"]["GENERIC"], offer["requirements"]["W"]))
        actions = self.actions(game)
        self.assertFalse(any(row.get("card") == ordinary.ref for row in actions))
        self.assertFalse(any(row["id"].startswith(f"activate:{activation.ref}:") for row in actions))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": offer["id"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, game.state.players["A"].mana_pool["W"])
        self.assertEqual(self.doors, game.state.cards[room.object_id].shared_type_doors.unlocked)
        payment, = [row for row in game.state.events if row.code == "room.unlock_payment"]
        self.assertEqual({"W": 1}, payment.details["payment"])
        self.replay(game, load=True)

    def test_room_unlock_rebuild_rejects_a_stale_reduction_quote_after_provider_leaves(self):
        from quorune.errors import GameRuleError
        from quorune.rules.room_unlock import build_room_unlock_offers, commit_room_unlock

        game = self.session(2310_832)
        room = self.install_room(game)
        provider = self.add(game.engine, self.reducer, ref="expiring-architect")
        self.add(game.engine, self.reducer, seat="B", ref="opposing-architect")
        phased = self.add(game.engine, self.reducer, ref="phased-architect")
        phased.phased_out = True
        bounce = self.add(game.engine, "Fold the Ledger", zone="hand", ref="remove-reducer")
        self.assert_closed(game, provider)
        self.assert_closed(game, bounce)
        self.prepare(game, mana={"C": 5, "W": 1})
        self.checkpoint(game)
        reduced, = build_room_unlock_offers(game.engine, "A", room)
        self.assertEqual(1, reduced.to_dict()["requirements"]["GENERIC"])
        self.cast(game, "A", bounce, [provider.ref])
        self.resolve_top(game)
        self.priority(game, "A")
        self.assertEqual("hand", game.state.cards[provider.object_id].zone)
        rebuilt, = build_room_unlock_offers(game.engine, "A", game.state.cards[room.object_id])
        self.assertEqual(3, rebuilt.to_dict()["requirements"]["GENERIC"])

        stale = replace(reduced, expiry_revision=rebuilt.expiry_revision).to_dict()
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "advertised Room unlock is stale"):
            with game.engine.transaction():
                commit_room_unlock(game.engine, seat="A", response={**stale, "pay": "auto"})
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual((self.doors[0],), game.state.cards[room.object_id].shared_type_doors.unlocked)
        result = game.act("pilot:A", {"action_id": rebuilt.action_id, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual((2, 0), (game.state.players["A"].mana_pool["C"], game.state.players["A"].mana_pool["W"]))
        self.replay(game, load=True)

    def test_room_unlock_reduction_omission_is_killed(self):
        with patch("quorune.rules.room_unlock._current_unlock_generic_reduction", return_value=0):
            result = unittest.TestResult()
            self.__class__("test_room_unlock_generic_reductions_stack_to_floor_and_preserve_colored_payment").run(result)
        self.assertFalse(result.errors, result.errors)
        self.assertEqual(1, len(result.failures))
        self.assertIn("Two current reducers must make the exact Room unlock affordable", result.failures[0][1])
