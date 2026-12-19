"""Direct CR 300-307 witnesses using the ordinary four-seat action interface."""
import unittest

import test_temporary_cast_timing as timing
from quorune.intrinsic_land_abilities import intrinsic_land_mana_abilities
from quorune.record import authoritative_state_hash


class OrdinaryCardTypes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = timing.TemporaryCastTimingTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.world = fixture()

    def refused(self, game, seat, card, targets=()):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, {"action_id": "cast:" + card.ref, "pay": "auto", "targets": list(targets)})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_land_creature_is_never_a_spell(self):
        w = self.world
        game = w.session(2150301)
        dryad = w.add(game.engine, "Dryad Arbor", zone="hand")
        w.prepare(game, mana={"G": 1, "C": 1})
        w.checkpoint(game)
        self.assertIsNone(w.offer(game, "A", dryad, "cast"))
        self.refused(game, "A", dryad)
        offered = w.offer(game, "A", dryad, "play_land")
        result = game.act("pilot:A", {"action_id": offered["id"]})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.stack)
        self.assertEqual("battlefield", game.state.cards[dryad.object_id].zone)
        self.assertEqual(0, game.state.players["A"].land_plays_remaining)
        w.replay(game, load=True)

    def test_main_phase_spells_and_instant_response(self):
        w = self.world
        for seed, name in enumerate(("Grizzly Bears", "Divination"), 2150302):
            with self.subTest(name=name):
                game = w.session(seed)
                spell = w.add(game.engine, name, zone="hand")
                other = w.add(game.engine, name, zone="hand", ref="second-main")
                bolt = w.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
                game.state.players["B"].mana_pool["R"] = 1
                w.prepare(game, mana={"G": 2, "U": 2, "C": 6})
                w.checkpoint(game)
                w.priority(game, "A")
                self.refused(game, "B", bolt, ["D"])
                w.cast_for(game, "A", spell)
                self.assertEqual("stack", game.state.cards[spell.object_id].zone)
                self.assertEqual([(spell.object_id, "A")],
                                 [(x.card_object_id, x.controller) for x in game.state.stack])
                self.assertIsNone(w.offer(game, "A", other, "cast"))
                self.refused(game, "A", other)
                w.priority(game, "B")
                life = game.state.players["D"].life
                hand = len(game.state.players["A"].zones["hand"])
                w.cast_for(game, "B", bolt, ["D"])
                self.assertEqual([spell.object_id, bolt.object_id],
                                 [x.card_object_id for x in game.state.stack])
                self.assertEqual(life, game.state.players["D"].life)
                self.assertIsNone(w.resolve(game))
                self.assertEqual(life - 3, game.state.players["D"].life)
                self.assertIn(bolt.object_id, game.state.players["B"].zones["graveyard"])
                current = game.state.cards[spell.object_id]
                if name == "Divination":
                    self.assertEqual(hand + 2, len(game.state.players["A"].zones["hand"]))
                    self.assertIn(spell.object_id, game.state.players["A"].zones["graveyard"])
                else:
                    self.assertEqual(("battlefield", "A"), (current.zone, current.controller))
                w.replay(game, load=True)

    def test_basic_land_types_supply_exact_mana_without_text(self):
        expected = dict(plains="W", island="U", swamp="B", mountain="R", forest="G")
        for kind, symbol in expected.items():
            ability, = intrinsic_land_mana_abilities(["land"], [kind])
            self.assertTrue(ability.tap_source and ability.mana_ability)
            mode, = ability.fixed_mana_outputs
            self.assertEqual({symbol: 1}, {k: n for k, n in mode.bundle.items() if n})
            self.assertFalse(intrinsic_land_mana_abilities(["creature"], [kind]))
        self.assertFalse(intrinsic_land_mana_abilities(["land"], ["gate"]))
        both = intrinsic_land_mana_abilities(["land", "artifact"], ["island", "forest"])
        self.assertEqual({"intrinsic_island", "intrinsic_forest"}, {a.ability_id for a in both})

    def test_zero_loyalty_goes_to_owner_before_token_cleanup(self):
        from common import change_permanent_counter
        from quorune.state_based_execution import (
            commit_state_based_zone_and_attachment_changes, prepare_state_based_pass,
        )

        game = self.world.session(2150304)
        engine = game.engine
        engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_passes = []
        ref, = engine.create_token("A", name="Borrowed walker", characteristics={
            "type_line": "Token Planeswalker", "loyalty": "2",
        })
        walker = engine._resolve_object("A", ref, zones={"battlefield"})
        walker.owner = "B"
        change_permanent_counter(engine, walker, "loyalty", -1)
        healthy, _ = prepare_state_based_pass(engine)
        self.assertNotIn(walker.object_id, healthy.put_in_graveyard)
        change_permanent_counter(engine, walker, "loyalty", -1)
        batch, plan = prepare_state_based_pass(engine)
        self.assertEqual((walker.object_id,), batch.put_in_graveyard)
        commit_state_based_zone_and_attachment_changes(engine, plan, batch.detach)
        for seat, player in game.state.players.items():
            self.assertEqual(seat == "B", walker.object_id in player.zones["graveyard"])
        self.assertEqual("graveyard", walker.zone)

    def test_subtype_boundaries_and_shared_creature_types(self):
        from quorune.characteristic_evaluation import type_parts

        for line, types, subtypes in (
            ("Legendary Artifact Creature - Human Soldier", {"artifact", "creature"}, {"human", "soldier"}),
            ("Creature - Time Lord Doctor", {"creature"}, {"time lord", "doctor"}),
            ("Kindred Enchantment - Time Lord Doctor", {"kindred", "enchantment"}, {"time lord", "doctor"}),
            ("Land - Island Forest", {"land"}, {"island", "forest"}),
            ("Planeswalker - Jace Chandra", {"planeswalker"}, {"jace", "chandra"}),
            ("Sorcery - Arcane Lesson", {"sorcery"}, {"arcane", "lesson"}),
            ("Instant - Arcane Lesson", {"instant"}, {"arcane", "lesson"}),
        ):
            with self.subTest(line=line):
                self.assertEqual((types, subtypes), type_parts(line.replace("-", "\u2014"))[:2])
                self.assertEqual(set(), type_parts(line.partition("-")[0])[1])

    def test_only_protector_can_block_siege_attack(self):
        from quorune.model import CombatState

        game = self.world.session(2150305)
        engine = game.engine
        def body(seat):
            return engine.create_token(seat, name="Soldier " + seat, characteristics={
                "type_line": "Token Creature - Soldier", "power": "1", "toughness": "1",
            })[0]
        attack, own, guardian, other = map(body, "ABCD")
        target, = engine.create_token("B", name="Besieged", battle_protector="C",
                                      characteristics={"type_line": "Token Battle \u2014 Siege", "defense": "3"})
        attacker = engine._resolve_object("A", attack, zones={"battlefield"})
        attacker.attacking = target
        game.state.active_player = "A"
        game.state.phase = "combat"
        game.state.step = "declare_blockers"
        game.state.combat = CombatState(attackers_declared=True, attackers={attacker.object_id: target},
                                        defending_players=["B", "C", "D"])
        for seat, blocker in zip("BCD", (own, guardian, other)):
            domains = engine._block_declaration_problem(seat).domains
            self.assertEqual(seat == "C", attack in domains.get(blocker, ()))


class WalkerSpells(unittest.TestCase):
    def test_jace_cast_entry_and_controller(self):
        import test_empty_library_win_draw as fixture

        cases = fixture.EmptyLibraryWinDrawTests
        cases.setUpClass()
        self.addCleanup(cases.tearDownClass)
        w = cases()
        game = w.session(2150306)
        game.state.config.semantic_policy = "trusted_only"
        walker = w.add(game.engine, fixture.JACE, zone="hand")
        w.assert_closed(game, walker)
        w.prepare(game, mana={"C": 1, "U": 3})
        w.checkpoint(game)
        w.cast(game, "A", walker)
        item, = game.state.stack
        self.assertEqual(("A", walker.object_id), (item.controller, item.card_object_id))
        self.assertEqual("stack", game.state.cards[walker.object_id].zone)
        self.assertIsNone(w.resolve(game))
        current = game.state.cards[walker.object_id]
        self.assertEqual(("battlefield", "A", 4), (current.zone, current.controller, current.counters["loyalty"]))
        w.replay(game, load=True)


class PinnedCardTypeSections(unittest.TestCase):
    def test_section_titles_and_exact_direct_members(self):
        import hashlib
        import json
        from common import ROOT

        index = json.loads((ROOT / "rules/rule-index.json").read_text(encoding="utf-8"))
        self.assertEqual("524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829",
                         index["source_sha256"])
        for number, name, count in (
            ("300", "General", 2), ("302", "Creatures", 7), ("304", "Instants", 5),
            ("305", "Lands", 9), ("306", "Planeswalkers", 9), ("307", "Sorceries", 5),
            ("308", "Kindreds", 3), ("311", "Planes", 7),
        ):
            with self.subTest(number=number):
                heading, = (r for r in index["rules"] if r["rule_id"] == number)
                self.assertEqual(name, heading["heading"])
                self.assertEqual(hashlib.sha256(name.encode()).hexdigest(), heading["text_sha256"])
                self.assertEqual(index["source_sha256"], heading["source_sha256"])
                self.assertIsNone(heading["parent_rule_id"])
                children = [r for r in index["rules"] if r["parent_rule_id"] == number]
                self.assertCountEqual([number + "." + str(i) for i in range(1, count + 1)],
                                      [r["rule_id"] for r in children])
                for child in children:
                    self.assertEqual({"id": number, "title": name}, child["section"])
                    self.assertIn(number, child["dependency_ids"])
