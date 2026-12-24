"""Card types, timing, battlefield entry and Siege state actions."""
import scenario_protocol_fixture as scenario
import unittest

import test_temporary_cast_timing as timing
from quorune.intrinsic_land_abilities import intrinsic_land_mana_abilities
from quorune.record import authoritative_state_hash
from quorune.engine import GameRuleError


def check_main_only(test, engine, spell):
    state = engine.state
    saved = state.active_player, state.priority_player, state.phase, state.step
    try:
        for active, priority, phase, step, reason in (
            ("A", "B", "precombat_main", "main", "does not have priority"),
            ("B", "A", "precombat_main", "main", "requires the active player"),
            ("A", "A", "beginning", "upkeep", "requires a main phase"),
        ):
            with test.subTest(reason=reason):
                state.active_player, state.priority_player = active, priority
                state.phase, state.step = phase, step
                before = authoritative_state_hash(state)
                with test.assertRaisesRegex(GameRuleError, reason):
                    engine._cast("A", {"card": spell.ref, "pay": "auto"})
                test.assertEqual(before, authoritative_state_hash(state))
                test.assertEqual("hand", state.cards[spell.object_id].zone)
    finally:
        state.active_player, state.priority_player, state.phase, state.step = saved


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

    def test_closure_w215_03_OrdinaryCardTypes_land_creature_is_never_a_spell(self):
        w = self.world
        game = w.session(2150301)
        dryad = w.add(game.engine, "Dryad Arbor", zone="hand")
        w.prepare(game, mana={"G": 1, "C": 1})
        w.checkpoint(game)
        self.assertIsNone(w.offer(game, "A", dryad, "cast"))
        self.refused(game, "A", dryad)
        offered = w.offer(game, "A", dryad, "play_land")
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offered["id"]})
        self.assertFalse(game.state.stack)
        self.assertEqual("battlefield", game.state.cards[dryad.object_id].zone)
        self.assertEqual(0, game.state.players["A"].land_plays_remaining)
        w.replay(game, load=True)

    def test_closure_w215_03_OrdinaryCardTypes_main_phase_spells_and_instant_response(self):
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
                check_main_only(self, game.engine, spell)
                before = authoritative_state_hash(game.state)
                with self.assertRaisesRegex(GameRuleError, "does not have priority"):
                    game.engine._cast("B", {"card": bolt.ref, "pay": "auto", "targets": ["D"]})
                self.assertEqual(before, authoritative_state_hash(game.state))
                w.cast_for(game, "A", spell)
                self.assertEqual("stack", game.state.cards[spell.object_id].zone)
                self.assertEqual([(spell.object_id, "A")],
                                 [(x.card_object_id, x.controller) for x in game.state.stack])
                self.assertIsNone(w.offer(game, "A", other, "cast"))
                before = authoritative_state_hash(game.state)
                with self.assertRaisesRegex(GameRuleError, "requires an empty stack"):
                    game.engine._cast("A", {"card": other.ref, "pay": "auto"})
                self.assertEqual(before, authoritative_state_hash(game.state))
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

    def test_closure_w215_03_OrdinaryCardTypes_basic_land_types_supply_exact_mana_without_text(self):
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

    def test_closure_w215_03_OrdinaryCardTypes_subtype_boundaries_and_shared_creature_types(self):
        from quorune.characteristic_evaluation import type_parts

        for line, types, subtypes in (
            ("Legendary Artifact Creature - Human Soldier", {"artifact", "creature"}, {"human", "soldier"}),
            ("Creature - Time Lord Doctor", {"creature"}, {"time lord", "doctor"}),
            ("Kindred Enchantment - Time Lord Doctor", {"kindred", "enchantment"}, {"time lord", "doctor"}),
            ("Land - Island Forest", {"land"}, {"island", "forest"}),
            ("Legendary Planeswalker - Jace Chandra", {"planeswalker"}, {"jace", "chandra"}),
            ("Sorcery - Arcane Lesson", {"sorcery"}, {"arcane", "lesson"}),
            ("Instant - Arcane Lesson", {"instant"}, {"arcane", "lesson"}),
        ):
            with self.subTest(line=line):
                self.assertEqual((types, subtypes), type_parts(line.replace("-", "\u2014"))[:2])
                self.assertEqual(set(), type_parts(line.partition("-")[0])[1])

class WalkerSpells(unittest.TestCase):
    def test_closure_w215_03_WalkerSpells_jace_cast_entry_and_controller(self):
        import test_empty_library_win_draw as fixture

        cases = fixture.EmptyLibraryWinDrawTests
        cases.setUpClass()
        self.addCleanup(cases.tearDownClass)
        w = cases()
        game = w.session(2150306)
        game.state.config.semantic_policy = "trusted_only"
        walker = w.add(game.engine, fixture.JACE, zone="hand")
        other = w.add(game.engine, fixture.JACE, zone="hand", ref="second-jace")
        w.assert_closed(game, walker)
        w.prepare(game, mana={"C": 2, "U": 6})
        w.checkpoint(game)
        check_main_only(self, game.engine, walker)
        w.cast(game, "A", walker)
        item, = game.state.stack
        self.assertEqual(("A", walker.object_id), (item.controller, item.card_object_id))
        self.assertEqual("stack", game.state.cards[walker.object_id].zone)
        w.priority(game, "A")
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "requires an empty stack"):
            game.engine._cast("A", {"card": other.ref, "pay": "auto"})
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertIsNone(w.resolve(game))
        current = game.state.cards[walker.object_id]
        self.assertEqual(("battlefield", "A", 4), (current.zone, current.controller, current.counters["loyalty"]))
        w.replay(game, load=True)


class PinnedCardTypeSections(unittest.TestCase):
    def test_closure_w215_03_PinnedCardTypeSections_section_titles_and_exact_direct_members(self):
        import hashlib
        import json
        from common import ROOT

        index = json.loads((ROOT / "rules/rule-index.json").read_text(encoding="utf-8"))
        self.assertEqual("524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829",
                         index["source_sha256"])
        for number, name, count in (
            ("307", "Sorceries", 5),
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
                descendants = {r["rule_id"] for r in index["rules"]
                               if r["rule_id"].startswith(number + ".")}
                expected = {number + "." + str(i) for i in range(1, count + 1)}
                if number == "307":
                    expected.add("307.5a")
                self.assertEqual(expected, descendants)
                for child in children:
                    self.assertEqual({"id": number, "title": name}, child["section"])
                    self.assertIn(number, child["dependency_ids"])

class EntryAndRepair(unittest.TestCase):
    def fixture(self, suite):
        suite.setUpClass()
        self.addCleanup(suite.tearDownClass)
        return suite()

    def test_missing_protector_and_only_final_damage_triggers(self):
        from quorune.damage import apply_damage_results_to_permanent
        import test_state_based_actions as actions

        w = self.fixture(actions.StateBasedActionEngineTests)
        engine = w.make_engine(2230301)
        ref, = engine.create_token(
            "A", name="Protector repair", battle_protector="B",
            characteristics={"type_line": "Token Battle \u2014 Siege", "defense": "2"},
        )
        siege = w.card(engine, ref)
        self.assertIsNone(engine._repair_battle_protectors())
        siege.battle_protector = None
        self.assertTrue(engine._stabilize())
        decision = engine.state.pending_decision
        self.assertEqual("state.battle_protector", decision.kind)
        self.assertEqual(["B", "C", "D"], decision.payload_by_actor["A"]["protectors"])
        tokens = [cap for cap in engine.state.capabilities.values()
                  if cap.decision_id == decision.decision_id and not cap.consumed]
        self.assertEqual({"pilot:A"}, {cap.principal for cap in tokens})
        result = scenario.accepted_action(self, engine.try_submit, token=tokens[0].token, principal="pilot:A",
                                   action="choose", payload={"protector": "D"})
        siege = w.card(engine, ref)
        self.assertEqual("D", siege.battle_protector)
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        for remaining in (1, 0):
            with self.subTest(remaining=remaining):
                damage = apply_damage_results_to_permanent(engine, siege, 1)
                self.assertEqual(1, damage["defense_removed"])
                engine._stabilize()
                self.assertEqual(remaining, siege.counters.get("defense", 0))
                self.assertEqual("battlefield", siege.zone)
                self.assertEqual([] if remaining else ["builtin:siege-defeated"],
                                 [item.semantic_key for item in engine.state.stack])

    def test_instant_stays_but_artifact_changes_identity_under_other_controller(self):
        import test_zone_general_rules as zones

        w = self.fixture(zones.ZoneGeneralRuleTests)
        engine = w.make_session(2230302).engine
        spell = w.card(engine, "B", "Force of Vigor")
        ring = w.card(engine, "A", "Sol Ring")
        for zone in ("graveyard", "exile", "hand"):
            with self.subTest(zone=zone):
                engine.move_card(spell.object_id, zone, log=False)
                before = authoritative_state_hash(engine.state)
                engine.move_card(spell.object_id, "battlefield", controller="A", log=False)
                self.assertEqual(zone, spell.zone)
                self.assertEqual(before, authoritative_state_hash(engine.state))
                engine.move_card(ring.object_id, zone, log=False)
                identity = ring.logical_object_id
                engine.move_card(ring.object_id, "battlefield", controller="B", log=False)
                self.assertEqual(("battlefield", "A", "B"), (ring.zone, ring.owner, ring.controller))
                self.assertNotEqual(identity, ring.logical_object_id)

    def test_borrowed_walker_survives_one_and_dies_to_owner_at_zero(self):
        from common import change_permanent_counter
        import test_loyalty_abilities as loyalty

        w = self.fixture(loyalty.LoyaltyAbilityRuleTests)
        engine = w.make_engine(2230303)
        walker = w.card(engine, "A", "Daretti, Scrap Savant")
        engine.move_card(walker.object_id, "battlefield", controller="B", log=False)
        self.assertEqual(("A", "B"), (walker.owner, walker.controller))
        self.assertFalse(walker.is_token)
        plus = engine._activated_abilities(walker)[0]
        w.prepare_main(engine, "A")
        self.assertEqual(("unavailable", "loyalty_timing"),
                         engine._ability_availability("B", walker, plus))
        w.prepare_main(engine, "B")
        engine.state.priority_player = "A"
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "does not have priority"):
            engine._activate("B", {"source": walker.ref, "ability": plus.ability_id})
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.state.priority_player = "B"
        engine.state.phase = "postcombat_main"
        self.assertEqual(("payable", None), engine._ability_availability("B", walker, plus))
        change_permanent_counter(engine, walker, "loyalty", 1 - walker.counters["loyalty"])
        engine._stabilize()
        self.assertEqual(1, walker.counters["loyalty"])
        self.assertEqual("battlefield", walker.zone)
        change_permanent_counter(engine, walker, "loyalty", -1)
        engine._stabilize()
        self.assertEqual("graveyard", walker.zone)
        self.assertIn(walker.object_id, engine.state.players["A"].zones["graveyard"])
        self.assertNotIn(walker.object_id, engine.state.players["B"].zones["graveyard"])

    def test_protector_alone_can_commit_block_against_same_attacker(self):
        from quorune.model import DecisionGroup
        import test_state_based_actions as actions

        w = self.fixture(actions.StateBasedActionEngineTests)
        engine = w.make_engine(2230304)
        body = {"type_line": "Token Creature \u2014 Soldier", "power": "1",
                "toughness": "1", "keywords": ["Haste"]}
        attack, guard, outsider = [
            engine.create_token(seat, name="Soldier " + seat, characteristics=dict(body))[0]
            for seat in "ABC"
        ]
        siege, = engine.create_token(
            "A", name="Siege", battle_protector="B",
            characteristics={"type_line": "Token Battle \u2014 Siege", "defense": "3"},
        )
        engine.state.active_player = "A"
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine._complete_attackers(DecisionGroup(
            decision_id="siege-attack", kind="combat.attackers", role="pilot",
            actors=["A"], allowed_actions=["attack"],
            responses={"A": {"attackers": {attack: siege}}},
        ))
        self.assertIn("C", engine.state.combat.defending_players)
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._issue_next_blocker()
        offered = engine.state.pending_decision.payload_by_actor["B"]
        self.assertEqual([attack], offered["legal_blocks"][guard])

        def block(seat, ref):
            engine._complete_blockers(DecisionGroup(
                decision_id="siege-block-" + seat, kind="combat.blockers", role="pilot",
                actors=[seat], allowed_actions=["block"],
                responses={seat: {"blocks": {ref: attack}}},
            ))

        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "is not attacking C"):
            block("C", outsider)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.state.pending_decision = None
        block("B", guard)
        self.assertEqual([w.card(engine, guard).object_id],
                         engine.state.combat.blockers[w.card(engine, attack).object_id])
