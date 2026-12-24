"""Exercise keyword boundaries through the existing engine fixtures."""

import unittest

import test_aerial_blocking as aerial
import test_aura_targeting_entry as auras
import test_combat_keyword_rules as combat
import test_fixed_planeswalker_equip as equip
from common import pass_current
from quorune.aura.runtime import legal_aura_target_refs
from quorune.compiler.keyword_templates import keyword_mechanics
from quorune.model import CombatState


class KeywordBoundaries(unittest.TestCase):
    def fixture(self, case):
        case.setUpClass()
        self.addCleanup(case.tearDownClass)
        return case()

    def test_keyword_name_versus_parenthetical_mention(self):
        self.assertEqual(("flying",), keyword_mechanics("Flying", ("Flying",)))
        self.assertIsNone(keyword_mechanics("(Flying)", ("Flying",)))

    def test_strike_grants_at_the_first_damage_boundary(self):
        f = self.fixture(combat.CombatKeywordRuleTests)
        for keyword, final_damage in (("Double strike", 4), ("First strike", 2)):
            for copies in (0, 1, 2):
                with self.subTest(keyword=keyword, copies=copies):
                    s = f.make_session(2681801)
                    e = s.engine
                    attacker = f.token(e, "A", "Runner", toughness=6)
                    blocker = f.token(e, "B", "Guard", toughness=6)
                    attacker.temporary_keywords.extend([keyword, keyword])
                    f.set_combat(e, attacker, blocker)
                    del attacker.temporary_keywords[copies:]
                    e._enter_step()
                    self.assertEqual([], s.state.stack)
                    self.assertEqual(bool(copies), s.state.combat.first_strike_step)
                    self.assertEqual(2, blocker.marked_damage)
                    self.assertEqual(0 if copies else 2, attacker.marked_damage)
                    if copies:
                        self.assertIsNotNone(s.next_task())
                        pass_current(s)
                        pass_current(s)
                        self.assertEqual(1, s.state.combat.damage_step_index)
                        self.assertEqual(final_damage, blocker.marked_damage)
                        self.assertEqual(2, attacker.marked_damage)
                    self.assertIsNotNone(s.next_task())
                    pass_current(s)
                    pass_current(s)
                    self.assertEqual("end_combat", s.state.step)

    def test_first_blocker_and_late_strike_changes(self):
        f = self.fixture(combat.CombatKeywordRuleTests)
        for initial, current, total in (
            ("First strike", None, 2),
            ("First strike", "Double strike", 4),
            ("Double strike", None, 2),
            ("Double strike", "Double strike", 4),
        ):
            with self.subTest(initial=initial, current=current):
                s = f.make_session(2681802)
                e = s.engine
                attacker = f.token(e, "A", "Runner", toughness=6)
                blocker = f.token(e, "B", "Guard", toughness=6)
                blocker.temporary_keywords.append(initial)
                f.set_combat(e, attacker, blocker)
                e._enter_step()
                self.assertEqual((2, 0), (attacker.marked_damage, blocker.marked_damage))
                self.assertIsNotNone(s.next_task())
                blocker.temporary_keywords[:] = [current] if current else []
                attacker.temporary_keywords.append("First strike")
                pass_current(s)
                pass_current(s)
                self.assertEqual(1, s.state.combat.damage_step_index)
                self.assertEqual(total, attacker.marked_damage)
                self.assertEqual(2, blocker.marked_damage)

    def test_lethal_first_blocker_prevents_return_damage(self):
        f = self.fixture(combat.CombatKeywordRuleTests)
        s = f.make_session(2681803)
        e = s.engine
        attacker = f.token(e, "A", "Runner")
        blocker = f.token(e, "B", "Guard", keywords=("First strike",))
        f.set_combat(e, attacker, blocker)
        e._enter_step()
        self.assertEqual("outside", attacker.zone)
        self.assertEqual(0, blocker.marked_damage)
        self.assertIsNotNone(s.next_task())
        pass_current(s)
        pass_current(s)
        self.assertEqual(1, s.state.combat.damage_step_index)
        self.assertEqual(0, blocker.marked_damage)

    def test_duplicate_flying_and_loss_before_block_offers(self):
        f = self.fixture(aerial.AerialBlockingIntegrationTests)
        for copies in (2, 1, 0):
            with self.subTest(copies=copies):
                s = f.make_session(2681804)
                e = s.engine
                attacker = f.token(e, "A", "Swift", keywords=("Flying", "Flying"))
                ground = f.token(e, "B", "Guard")
                reach = f.token(e, "B", "Spider", keywords=("Reach",))
                flyer = f.token(e, "B", "Gull", keywords=("Flying",))
                attacker.attacking = "B"
                e.state.combat = CombatState(
                    attackers_declared=True,
                    attackers={attacker.object_id: "B"},
                    defending_players=["B"],
                )
                del attacker.temporary_keywords[copies:]
                e._begin_blocker_decisions()
                offers = s.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
                self.assertEqual([attacker.ref], offers[flyer.ref])
                self.assertEqual([attacker.ref], offers[reach.ref])
                self.assertEqual([] if copies else [attacker.ref], offers.get(ground.ref, []))
                chosen = reach if copies else ground
                result = s.act("pilot:B", {"a": "block", "blk": {chosen.ref: attacker.ref}})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(attacker.object_id, s.state.cards[chosen.object_id].blocking)

    def test_player_enchant_excludes_the_players_creature_at_both_gates(self):
        f = self.fixture(auras.AuraTargetingEntryEngineTests)
        s, aura, creature, records = f.fixture(restriction="player", oracle_text="Enchant player")
        with records:
            spec = s.engine._compiled_enchant_spec(aura)
            self.assertIsNotNone(spec)
            self.assertEqual("B", creature.controller)
            for targeting in (True, False):
                refs = legal_aura_target_refs(s.engine, aura, spec, controller="A", as_target=targeting)
                self.assertEqual({"A", "B"}, set(refs))
                self.assertNotIn(creature.ref, refs)

    def test_creature_enchant_falls_off_a_vehicle(self):
        f = self.fixture(auras.AuraTargetingEntryEngineTests)
        s, aura, creature, records = f.fixture()
        with records:
            e = s.engine
            e.move_card(aura.object_id, "battlefield", controller="A",
                        aura_target_ref=creature.ref, log=False)
            self.assertEqual(creature.object_id, aura.attached_to)
            self.assertTrue(e._attachment_is_legal(aura, subtypes={"aura"}))
            creature.annotations["copy_overrides"] = {"type_line": "Artifact — Vehicle"}
            self.assertFalse(e._attachment_is_legal(aura, subtypes={"aura"}))
            e._stabilize()
            self.assertEqual("graveyard", aura.zone)
            self.assertNotIn(aura.object_id, creature.attachments)

    def test_neither_equip_mode_can_respond_to_equip_with_mana_available(self):
        f = self.fixture(equip.PlaneswalkerEquipTests)
        s = f.session(2681805)
        source = f.add(s.engine, equip.SOURCE)
        walker = f.add(s.engine, equip.WALKER)
        walker.counters["loyalty"] = 4
        body = f.add(s.engine, "Grizzly Bears")
        f.prepare(s, mana={"C": 10})
        f.checkpoint(s)
        ordinary = f.equip_command(s, source, body, planeswalker=False)
        special = f.equip_command(s, source, walker)
        f.submit(s, "A", ordinary)
        self.assertEqual(1, len(s.state.stack))
        self.assertEqual("A", s.state.priority_player)
        self.assertGreaterEqual(s.state.players["A"].mana_pool["C"], 3)
        for command in (ordinary, special):
            self.assertNotIn(command["action_id"], {row["id"] for row in f.action_rows(s, "A")})
            f.submit(s, "A", command, valid=False)
        self.assertIsNone(f.resolve(s))
        self.assertEqual(body.object_id, s.state.cards[source.object_id].attached_to)
        f.submit(s, "A", special)
        self.assertIsNone(f.resolve(s))
        self.assertEqual(walker.object_id, s.state.cards[source.object_id].attached_to)
        f.replay(s, load=True)
