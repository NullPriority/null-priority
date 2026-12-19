import unittest

import test_aura_targeting_entry as auras
from quorune.errors import GameRuleError
from test_public_library_piles import PublicLibraryPileFixture
import test_regeneration_rules as regeneration
from quorune.regeneration import create_regeneration_shield


class ConcurrentDestructionTests(unittest.TestCase):
    def test_lethal_and_deathtouch_replace_once_without_using_stack(self):
        case = regeneration.RegenerationRuntimeTests
        case.setUpClass()
        self.addCleanup(case.tearDownClass)
        driver = case()
        for lethal, touch in ((True, False), (False, True), (True, True)):
            with self.subTest(lethal=lethal, touch=touch):
                session = driver.session(704073, players=4)
                engine = session.engine
                saved = driver.add_skeleton(session)
                lost = driver.add_skeleton(session, ref="B-doomed", owner="B")
                safe = driver.add_skeleton(session, ref="C-safe", owner="C")
                for _ in range(2):
                    create_regeneration_shield(
                        engine, saved.ref, actor="A", reason="simultaneous destruction",
                        logical_object_id=saved.logical_object_id,
                    )
                for card in (saved, lost):
                    card.annotations["copy_overrides"] = {
                        "name": card.printed_name, "type_line": "Creature — Skeleton",
                        "power": "1", "toughness": "2",
                    }
                    self.assertEqual(2, engine._numeric_stat(card.object_id, "toughness"))
                    card.marked_damage = 2 if lethal else 1
                    card.deathtouch_damage = touch
                self.assertFalse(engine.state.stack)
                engine._stabilize()
                self.assertFalse(engine.state.stack)
                self.assertIsNone(engine.state.pending_decision)
                self.assertEqual("battlefield", saved.zone)
                self.assertEqual(1, saved.regeneration_shields)
                self.assertTrue(saved.tapped)
                self.assertEqual(0, saved.marked_damage)
                self.assertFalse(saved.deathtouch_damage)
                self.assertIn(lost.object_id, engine.state.players["B"].zones["graveyard"])
                self.assertEqual("battlefield", safe.zone)
                engine._stabilize()
                self.assertEqual(1, saved.regeneration_shields)


class PileIdentityTests(PublicLibraryPileFixture, unittest.TestCase):
    def test_partition_labels_never_acquire_object_identity(self):
        game, spell, cards, _, _ = self.scene(7000302, seats="AB", count=3)
        self.announce(game, spell, cards)
        self.assertIsNotNone(self.resolve(game))
        self.stage(game, "B", "divide", "piles")
        identities = {c.object_id: (c.ref, c.logical_object_id) for c in game.state.cards.values()}
        first, second = [cards[0].ref], [cards[1].ref, cards[2].ref]
        self.submit(game, "B", piles={"first": first, "second": second})
        for reload in (False, True):
            if reload:
                game = self.replay(game, load=True)
            choice = self.stage(game, "A", "choose_pile", "pile")
            self.assertEqual({"first", "second"}, set(choice["legal_values"]))
            self.assertEqual(identities, {
                c.object_id: (c.ref, c.logical_object_id) for c in game.state.cards.values()
            })
            for card in cards:
                self.assertEqual("library", game.state.cards[card.object_id].zone)
                resolved = game.engine._resolve_object("A", card.ref)
                self.assertEqual(card.object_id, resolved.object_id)
            for label in ("first", "second"):
                with self.assertRaisesRegex(GameRuleError, "Could not find"):
                    game.engine._resolve_object("A", label)
            self.assertTrue(set(choice["legal_values"]).isdisjoint(
                c.ref for c in game.state.cards.values()
            ))
        self.submit(game, "A", pile="first")
        order = self.stage(game, "A", "order_graveyard", "graveyard_order")
        self.assertEqual(set(second), set(order["legal_refs"]))
        for label in ("first", "second"):
            self.reject(game, "A", {"action_id": "choose", "graveyard_order": [label, second[1]]})
        self.submit(game, "A", graveyard_order=second)
        self.assertIsNone(self.resolve(game))
        self.assert_destinations_and_replay(game, spell, cards, cards[:1], cards[1:])


class AuraDestinationTests(unittest.TestCase):
    def test_illegal_aura_uses_owner_graveyard_after_control_change(self):
        case = auras.AuraTargetingEntryEngineTests
        case.setUpClass()
        self.addCleanup(case.tearDownClass)
        session, aura, _, records = case().fixture(restriction="player", oracle_text="Enchant player")
        engine = session.engine
        with records:
            player = session.state.players["B"]
            engine.move_card(
                aura.object_id, "battlefield", controller="A", aura_target_ref="B", log=False
            )
            engine.change_control(aura.object_id, "B")
            engine._stabilize()
            self.assertEqual(("A", "B", "battlefield", "player:B"),
                             (aura.owner, aura.controller, aura.zone, aura.attached_to))
            player.stats["protection_from_everything_until_next_turn"] = True
            engine._stabilize()
            self.assertEqual("graveyard", aura.zone)
            self.assertIn(aura.object_id, session.state.players["A"].zones["graveyard"])
            self.assertNotIn(aura.object_id, session.state.players["B"].zones["graveyard"])
            self.assertNotIn(aura.object_id, player.attachments)
            self.assertIsNone(aura.attached_to)
