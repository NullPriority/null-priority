"""Native Zenos and Shinryu choices, linked occurrences, and exact replay."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


ZENOS = "Zenos yae Galvus // Shinryu, Transcendent Rival"
FRONT = "Zenos yae Galvus"
BACK = "Shinryu, Transcendent Rival"


class ZenosLinkedCardTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        local = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        base = json.loads((fixtures / "bound-effect-program-cards.json").read_bytes())
        basic_names = {"Generic Bound Commander", "Generic Bound Plains"}
        base["cards"] = [row for row in base["cards"] if row["name"] in basic_names]
        base["rulings"] = []
        basic = local / "basic.json"
        basic.write_text(json.dumps(base), encoding="utf-8")
        database = local / "zenos-linked.sqlite3"
        build_fixture_database([basic, fixtures / "zenos-linked-card-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Zenos linked choices", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def accept(self, game, actor, command):
        result = game.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)

    def deny(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + actor, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    @staticmethod
    def current(game, card):
        return game.state.cards[card.object_id]

    @staticmethod
    def triggers(game, source):
        return [item for item in game.state.stack
                if item.source_object_id == source.object_id and item.kind == "triggered_ability"]

    def cast_paid(self, game, actor, card, payment, targets=(), *, modes=()):
        self.priority(game, actor)
        command = {"action_id": "cast:" + self.current(game, card).ref,
                   "pay": "manual", "payment": payment}
        if targets:
            command["targets"] = list(targets)
        if modes:
            command["modes"] = list(modes)
        self.accept(game, actor, command)

    def pick_creature(self, game, actor, card, *, illegal=None):
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.choice", [actor]), (pending.kind, pending.actors))
        decision = game.packet("pilot:" + actor, full=True)["decision"]
        schemas = [action["choice_schema"] for action in decision["ctx"]["legal_actions"]
                   if action.get("choice_schema", {}).get("field") == "objects"]
        schema, = schemas
        self.assertIn(card.ref, schema["legal_refs"])
        if illegal is not None:
            self.assertNotIn(illegal.ref, schema["legal_refs"])
            self.deny(game, actor, {"action_id": "choose", "objects": [illegal.ref]})
        for other in game.engine.active_seats:
            if other != actor:
                self.assertIsNone(game.packet("pilot:" + other, full=True)["decision"])
        command = {"action_id": "choose", "objects": [card.ref]}
        foreign = next(seat for seat in game.engine.active_seats if seat != actor)
        self.deny(game, foreign, command)
        game = self.replay(game, load=True)
        self.accept(game, actor, command)
        return game

    def pick_opponent(self, game, actor, source, choice):
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("permanent.transform_opponent", [actor]), (pending.kind, pending.actors))
        current = self.current(game, source)
        identity = current.logical_object_id
        self.assertNotEqual(BACK, current.active_face)
        self.assertEqual(0, current.transform_count)
        decision = game.packet("pilot:" + actor, full=True)["decision"]
        self.assertEqual(source.ref, decision["ctx"]["card"])
        for other in game.engine.active_seats:
            if other != actor:
                self.assertIsNone(game.packet("pilot:" + other, full=True)["decision"])
        self.deny(game, actor, {"action_id": "choose", "choice": actor})
        game = self.replay(game, load=True)
        self.accept(game, actor, {"action_id": "choose", "choice": choice})
        current = self.current(game, source)
        self.assertEqual((BACK, identity, 1), (current.active_face, current.logical_object_id, current.transform_count))
        from quorune.rules.transform_opponent_designation import current_transform_opponent

        self.assertEqual(choice, current_transform_opponent(current))
        return game

    def power_and_toughness(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, name) for name in ("power", "toughness"))

    def concede(self, game, actor):
        self.priority(game, actor)
        self.accept(game, actor, {"action_id": "concede", "choices": {"confirm_concede": True}})

    def advance_without_attackers(self, game, predicate):
        for _ in range(96):
            if predicate(game):
                return
            pending = game.state.pending_decision
            self.assertIsNotNone(pending)
            actor, = pending.actors
            if pending.kind == "priority":
                command = {"action_id": "pass"}
            elif pending.kind == "combat.attackers":
                command = {"action_id": "attack", "attackers": {}}
            else:
                self.fail(f"Unexpected decision before the next main phase: {pending.kind}")
            self.accept(game, actor, command)
        self.fail("The next main phase did not begin")

    def test_both_printed_faces_compile_and_bind_strictly(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.semantics import SemanticRegistry

        card = self.db.lookup(ZENOS, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        self.assertEqual((FRONT, BACK), tuple(face.face_name for face in ir.faces))
        self.assertEqual((2, 3), tuple(len(face.nodes) for face in ir.faces))
        self.assertTrue(all(node.exact for face in ir.faces for node in face.nodes))
        self.assertEqual(10, len(self.db.rulings(card)))
        for overlays in (False, True):
            with self.subTest(builtin_packs=overlays):
                program = compile_best_available_card_program(
                    self.db, card, semantic_registry=SemanticRegistry(include_builtin_packs=overlays), **options,
                )
                binding = bind_card_program_runtime(
                    program, capability_registry=self.registry, profile="commander_review",
                )
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])

    def test_actual_copy_keeps_source_and_creates_its_own_resolution_cohort(self):
        game = self.session(607021470)
        source = self.add(game.engine, ZENOS, zone="hand")
        first_choice = self.add(game.engine, "Ancient Brontodon", ref="zenos-copy-choice")
        hexproof = self.add(game.engine, "Plated Crusher", seat="B")
        shared_cohort = self.add(game.engine, "Ancient Brontodon", seat="C", ref="zenos-both-cohorts")
        copying_spell = self.add(game.engine, "Return the Favor", seat="C", zone="hand")
        between = self.add(game.engine, "Hullbreaker Horror", seat="B", zone="hand", ref="zenos-between")
        later = self.add(game.engine, "Hullbreaker Horror", seat="D", zone="hand", ref="zenos-later")
        for card in (source, copying_spell, between, later):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "B": 2})
        game.state.players["C"].mana_pool.update({"R": 2, "C": 1})
        for seat in ("B", "D"):
            game.state.players[seat].mana_pool.update({"U": 2, "C": 5})
        self.checkpoint(game)
        self.cast_paid(game, "A", source, {"C": 3, "B": 2})
        self.resolve_top(game)
        original, = self.triggers(game, source)
        original_identity = self.current(game, source).logical_object_id
        self.assertFalse(original.targets)
        self.cast_paid(game, "C", copying_spell, {"R": 2, "C": 1}, [original.ref], modes=("mode_1",))
        self.resolve_top(game)
        old, copied = self.triggers(game, source)
        self.assertEqual((original.ref, "C", original.ref), (old.ref, copied.controller, copied.context["copied_from_stack"]))
        self.assertFalse(copied.targets)
        game = self.pick_creature(game, "C", first_choice, illegal=shared_cohort)
        self.assertEqual((9, 9), self.power_and_toughness(game, first_choice))
        self.assertEqual((5, 4), self.power_and_toughness(game, hexproof))
        self.assertEqual((7, 7), self.power_and_toughness(game, shared_cohort))
        self.cast_paid(game, "B", between, {"U": 2, "C": 5})
        self.resolve_top(game)
        self.assertEqual((7, 8), self.power_and_toughness(game, between))
        self.assertIn("hexproof", game.engine._combat_keywords(self.current(game, hexproof)))
        game = self.pick_creature(game, "A", hexproof, illegal=first_choice)
        self.assertEqual((4, 4), self.power_and_toughness(game, source))
        self.assertEqual((7, 7), self.power_and_toughness(game, first_choice))
        self.assertEqual((5, 4), self.power_and_toughness(game, hexproof))
        self.assertEqual((5, 5), self.power_and_toughness(game, shared_cohort))
        self.assertEqual((5, 6), self.power_and_toughness(game, between))
        links = self.current(game, source).annotations["chosen_creature_departure_v1"]
        self.assertEqual({original_identity}, {row["source"]["logical_object_id"] for row in links})
        self.assertEqual({first_choice.logical_object_id, hexproof.logical_object_id},
                         {row["selected"]["logical_object_id"] for row in links})
        self.cast_paid(game, "D", later, {"U": 2, "C": 5})
        self.assertIsNone(self.resolve(game))
        self.assertEqual((7, 8), self.power_and_toughness(game, later))
        self.replay(game, load=True)

    def test_actual_empty_opponent_set_still_shrinks_the_current_other_creatures(self):
        game = self.session(607021471)
        source = self.add(game.engine, ZENOS, zone="hand")
        ally = self.add(game.engine, "Ancient Brontodon")
        later = self.add(game.engine, "Hullbreaker Horror", seat="D", zone="hand")
        for card in (source, later):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "B": 2})
        game.state.players["D"].mana_pool.update({"U": 2, "C": 5})
        self.checkpoint(game)
        self.cast_paid(game, "A", source, {"C": 3, "B": 2})
        self.assertIsNone(self.resolve(game))
        self.assertEqual((7, 7), self.power_and_toughness(game, ally))
        self.assertEqual((4, 4), self.power_and_toughness(game, source))
        self.assertFalse(self.current(game, source).annotations.get("chosen_creature_departure_v1"))
        self.cast_paid(game, "D", later, {"U": 2, "C": 5})
        self.assertIsNone(self.resolve(game))
        self.assertEqual((7, 8), self.power_and_toughness(game, later))
        self.replay(game, load=True)

    def test_actual_phasing_preserves_the_link_and_phased_in_owner_departure_transforms(self):
        game = self.session(603061472)
        source = self.add(game.engine, ZENOS, zone="hand")
        chosen = self.add(game.engine, "Plated Crusher", seat="B")
        phase = self.add(game.engine, "Slip Out the Back", seat="B", zone="hand")
        for card in (source, phase):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "B": 2})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.cast_paid(game, "A", source, {"C": 3, "B": 2})
        game = self.pick_creature(game, "A", chosen)
        identity = self.current(game, chosen).logical_object_id
        self.cast_paid(game, "B", phase, {"U": 1}, [chosen.ref])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(self.current(game, chosen).phased_out)
        self.assertEqual(identity, self.current(game, chosen).logical_object_id)
        self.assertFalse(self.triggers(game, source))
        game = self.replay(game, load=True)
        self.advance_without_attackers(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        self.assertFalse(self.current(game, chosen).phased_out)
        self.assertEqual(identity, self.current(game, chosen).logical_object_id)
        self.concede(game, "B")
        self.assertEqual("outside", self.current(game, chosen).zone)
        pending, = self.triggers(game, source)
        self.assertEqual(identity, pending.context["card_object_identity"])
        game = self.pick_opponent(game, "A", source, "D")
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_actual_chosen_departure_uses_old_incarnation_and_cannot_transform_reentered_source(self):
        game = self.session(400071473)
        source = self.add(game.engine, ZENOS, zone="hand")
        selected = self.add(game.engine, "Plated Crusher", seat="B")
        source_blink = self.add(game.engine, "Flicker of Fate", zone="hand", ref="zenos-source-blink")
        selected_blink = self.add(game.engine, "Flicker of Fate", seat="B", zone="hand", ref="zenos-chosen-blink")
        for card in (source, source_blink, selected_blink):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 4, "B": 2, "W": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(game)
        self.cast_paid(game, "A", source, {"C": 3, "B": 2})
        game = self.pick_creature(game, "A", selected)
        source_identity = self.current(game, source).logical_object_id
        selected_identity = self.current(game, selected).logical_object_id
        self.cast_paid(game, "B", selected_blink, {"C": 1, "W": 1}, [selected.ref])
        self.resolve_top(game)
        pending, = self.triggers(game, source)
        self.assertEqual(selected_identity, pending.context["card_object_identity"])
        self.assertNotEqual(selected_identity, self.current(game, selected).logical_object_id)
        game = self.replay(game, load=True)
        self.cast_paid(game, "A", source_blink, {"C": 1, "W": 1}, [source.ref])
        self.resolve_top(game)
        self.assertNotEqual(source_identity, self.current(game, source).logical_object_id)
        game = self.pick_creature(game, "A", self.current(game, selected))
        self.assertIsNone(self.resolve(game))
        current = self.current(game, source)
        self.assertNotEqual(BACK, current.active_face)
        self.assertEqual(0, current.transform_count)
        links = current.annotations["chosen_creature_departure_v1"]
        self.assertEqual({self.current(game, selected).logical_object_id},
                         {row["selected"]["logical_object_id"] for row in links})
        self.replay(game, load=True)

    def test_actual_moonmist_chooses_for_current_controller_and_only_committed_selected_loss_wins(self):
        game = self.session(104021474)
        source = self.add(game.engine, ZENOS)
        source.active_face = FRONT
        theft = self.add(game.engine, "Act of Treason", seat="B", zone="hand")
        moonmist = self.add(game.engine, "Moonmist", seat="B", zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        disenchant = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        murder = self.add(game.engine, "Murder", zone="hand")
        protection = self.add(game.engine, "Platinum Angel", seat="D")
        for spell in (source, theft, moonmist, bolt, disenchant, murder, protection):
            self.assert_closed(game, spell)
        game.state.players["D"].life = 2
        self.prepare(game, actor="B", active="B", mana={"C": 4, "R": 2, "G": 1, "W": 1})
        game.state.players["A"].mana_pool.update({"C": 1, "B": 2})
        self.checkpoint(game)
        self.cast_paid(game, "B", theft, {"C": 2, "R": 1}, [source.ref])
        self.assertIsNone(self.resolve(game))
        current = self.current(game, source)
        self.assertEqual(("A", "B"), (current.owner, current.controller))
        self.cast_paid(game, "B", moonmist, {"C": 1, "G": 1})
        game = self.pick_opponent(game, "B", source, "D")
        self.assertIsNone(self.resolve(game))
        self.assertIn("flying", game.engine._combat_keywords(self.current(game, source)))
        self.concede(game, "C")
        self.assertFalse(game.state.players["C"].in_game)
        self.assertFalse(self.triggers(game, source))
        self.assertIsNone(game.state.winner)
        self.cast_paid(game, "B", bolt, {"R": 1}, ["D"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(-1, game.state.players["D"].life)
        self.assertTrue(game.state.players["D"].in_game)
        self.assertFalse(self.triggers(game, source))
        self.assertIsNone(game.state.winner)
        self.cast_paid(game, "B", disenchant, {"C": 1, "W": 1}, [protection.ref])
        self.resolve_top(game)
        self.assertFalse(game.state.players["D"].in_game)
        win, = self.triggers(game, source)
        self.assertEqual(("B", "player.lost_game", "D"), (win.controller, win.context["event"], win.context["player"]))
        self.assertIsNone(game.state.winner)
        game = self.replay(game, load=True)
        self.cast_paid(game, "A", murder, {"C": 1, "B": 2}, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, source).zone)
        self.assertEqual([win.ref], [item.ref for item in self.triggers(game, source)])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.winner)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
