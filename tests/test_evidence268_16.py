"""Turn boundaries, permanent state actions and copy snapshots through engine fixtures."""
import unittest

import test_assurance260_08 as multiplayer
import test_aura_targeting_entry as auras
import test_block_keyword_triggers as blocks
import test_cleanup_step_rules as cleanup
import test_combat_damage_rules as damage
import test_persistent_public_copy as copies
import test_state_based_actions as actions
import test_turn_structure_rules as turns
from test_reconcile261_06 import runtime
from quorune.record import authoritative_state_hash


class BoundaryTests(unittest.TestCase):
    def test_attack_requires_active_principal(self):
        with runtime(multiplayer.CommanderTableTests) as case:
            game = case.session(2681601)
            bear = case.add(game.engine, "Grizzly Bears", ref="ACTIVE-BEAR")
            case.add(game.engine, "Fervor")
            case.prepare(game)
            case.checkpoint(game)
            case.until(game, lambda g: g.state.pending_decision is not None
                       and g.state.pending_decision.kind == "combat.attackers")
            self.assertEqual(["A"], game.state.pending_decision.actors)
            before = authoritative_state_hash(game.state)
            command = {"action_id": "attack", "attackers": {bear.ref: "C"}}
            self.assertFalse(game.act("pilot:B", command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertFalse(game.state.cards[bear.object_id].tapped)
            result = game.act("pilot:A", command)
            self.assertTrue(result.ok, result.summary)
            restored = case.replay(game, load=True)
            self.assertTrue(restored.state.cards[bear.object_id].tapped)
            self.assertEqual({bear.object_id: "C"}, restored.state.combat.attackers)

    def test_unattacked_pilot_cannot_submit_either_block(self):
        with runtime(blocks.BlockKeywordTriggerIntegrationTests) as case:
            game = case.make_session(2681602)
            a, b, x, y = case.prepare_multiplayer_transition(game)
            for seat, blocker, attacker in (("B", x, a), ("C", y, b)):
                self.assertEqual([seat], game.state.pending_decision.actors)
                self.assertEqual("combat.blockers", game.state.pending_decision.kind)
                before = authoritative_state_hash(game.state)
                self.assertFalse(case.submit_block(game, "D", blocker, attacker).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertFalse(game.state.stack)
                self.assertTrue(case.submit_block(game, seat, blocker, attacker).ok)
            self.assertEqual("trigger.order", game.state.pending_decision.kind)
            self.assertEqual(1, sum(e.code == "combat.block_transition" for e in game.state.events))

    def test_two_defenders_reverse_storage_order_and_mutual_lethality(self):
        with runtime(damage.CombatDamageRuleTests) as case:
            game = case.make_session(2681603, players=4)
            engine = game.engine
            pairs = [(case.token(engine, "A", "Attack " + seat, 20),
                      case.token(engine, seat, "Block " + seat, 20)) for seat in "CB"]
            for attacker, blocker in pairs:
                attacker.attacking = blocker.controller
                blocker.blocking = attacker.object_id
            engine.state.combat = damage.CombatState(
                attackers_declared=True, blockers_declared=True,
                attackers={a.object_id: b.controller for a, b in pairs},
                defending_players=["B", "C"],
                blockers={a.object_id: [b.object_id] for a, b in pairs},
            )
            engine._begin_combat_damage()
            announcements = [e.actor for e in engine.state.events if e.code == "combat.damage.assigned"]
            self.assertEqual(["A", "B", "C"], announcements)
            engine._stabilize()
            self.assertEqual(["outside"] * 4, [card.zone for pair in pairs for card in pair])
            self.assertFalse(engine.state.stack)

    def test_mana_survives_partial_pass_round(self):
        with runtime(turns.TurnStructureRuleTests) as case:
            game = case.make_session(2681604, players=4)
            case.enter_precombat_main(game, issue_task=False)
            engine = game.engine
            for index, seat in enumerate("ABCD", 1):
                engine.state.players[seat].mana_pool["U"] = index
            for seat in "ABC":
                engine._pass_priority(seat)
                self.assertEqual([1, 2, 3, 4], [engine.state.players[s].mana_pool["U"] for s in "ABCD"])
            engine._pass_priority("D")
            self.assertEqual("beginning_combat", engine.state.step)
            self.assertFalse(any(any(p.mana_pool.values()) for p in engine.state.players.values()))

    def test_attachment_types_and_toughness_in_one_snapshot(self):
        with runtime(actions.StateBasedActionEngineTests) as case:
            engine = case.make_engine(2681605)

            def make(name, kind, toughness="2"):
                data = {"type_line": "Token " + kind}
                if "Creature" in kind:
                    data.update(power="1", toughness=toughness)
                ref, = engine.create_token("A", name=name, characteristics=data)
                return case.card(engine, ref)

            land = make("Site", "Land")
            host = make("Host", "Creature")
            good = make("Legal", "Artifact \u2014 Fortification")
            bad = make("Misplaced", "Artifact \u2014 Fortification")
            gear = make("Gear", "Artifact \u2014 Equipment")
            living = make("Living", "Artifact Creature \u2014 Equipment")
            other = make("Other", "Artifact")
            doomed = make("Zero", "Creature", "0")
            case.attach(good, land)
            for card in (bad, gear, living, other):
                case.attach(card, host)
            engine._stabilize()
            self.assertEqual("outside", doomed.zone)
            self.assertFalse(engine.state.stack)
            self.assertEqual("battlefield", host.zone)
            self.assertEqual([gear.object_id], host.attachments)
            self.assertEqual([good.object_id], land.attachments)
            self.assertEqual(host.object_id, gear.attached_to)
            self.assertEqual(land.object_id, good.attached_to)
            for card in (bad, living, other):
                self.assertEqual(("battlefield", None), (card.zone, card.attached_to))

    def test_copy_before_and_after_model_replacement(self):
        with runtime(copies.PersistentPublicCopyTests) as case:
            game = case.session(2681606)
            spells = [case.add(game.engine, case.copy_spell, zone="hand", ref="SPELL-" + n)
                      for n in "123"]
            early = case.add(game.engine, case.second_model, ref="EARLY")
            late = case.add(game.engine, case.first_model, ref="LATE")
            model = case.add(game.engine, case.first_model, seat="B", ref="MODEL")
            replacement = case.add(game.engine, case.second_model, seat="C", ref="NEW-MODEL")
            case._begin(game, spells, {"C": 12, "U": 6})
            for spell, target, source in zip(spells, (early, model, late),
                                              (model, replacement, model), strict=True):
                case._cast(game, spell, target, source)
                self.assertIsNone(case.resolve(game))
                self.assertEqual(case.first_model, case._values(game, early)["name"])
            restored = case.replay(game, load=True)
            self.assertEqual([case.first_model, case.second_model, case.second_model],
                             [case._values(restored, c)["name"] for c in (early, model, late)])

    def test_default_limit_and_nonactive_hand(self):
        with runtime(cleanup.CleanupStepRuleTests) as case:
            for size in (7, 9):
                with self.subTest(size=size):
                    game = case.make_session(2681610 + size)
                    for seat, count in (("A", size), ("B", 9)):
                        hand = game.state.players[seat].zones["hand"]
                        for _ in range(len(hand) - count):
                            game.engine.move_card(hand[-1], "library", log=False)
                        if len(hand) < count:
                            game.engine.draw(seat, count=count - len(hand))
                        self.assertEqual(count, len(hand))
                    foreign = set(game.state.players["B"].zones["hand"])
                    case.enter_cleanup(game)
                    if size == 9:
                        pending = game.state.pending_decision
                        self.assertEqual(("cleanup.discard", ["A"]), (pending.kind, pending.actors))
                        context = pending.payload_by_actor["A"]
                        self.assertEqual(2, context["count"])
                        ids = [row["id"] for row in context["hand"][:2]]
                        before = authoritative_state_hash(game.state)
                        self.assertFalse(game.act("pilot:A", {"a": "discard", "cards": ids[:1]}).ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                        self.assertTrue(game.act("pilot:A", {"a": "discard", "cards": ids}).ok)
                    self.assertEqual("B", game.state.active_player)
                    self.assertEqual(7, len(game.state.players["A"].zones["hand"]))
                    self.assertTrue(foreign.issubset(game.state.players["B"].zones["hand"]))

    def test_legal_protector_keeps_role_during_attack(self):
        with runtime(actions.StateBasedActionEngineTests) as case:
            engine = case.make_engine(2681620)
            ref, = engine.create_token("A", name="Held Siege", battle_protector="B",
                                       characteristics={"type_line": "Token Battle \u2014 Siege", "defense": "3"})
            attacker, = engine.create_token("C", name="Visitor", characteristics={
                "type_line": "Token Creature", "power": "2", "toughness": "2"})
            engine.state.combat.attackers[case.card(engine, attacker).object_id] = ref
            self.assertIsNone(engine._repair_battle_protectors())
            self.assertEqual("B", case.card(engine, ref).battle_protector)
            self.assertIsNone(engine.state.pending_decision)

    def test_borrowed_aura_moves_to_owner_after_untap(self):
        with runtime(auras.AuraTargetingEntryEngineTests) as case:
            game, aura, target, records = case.fixture(restriction="tapped creature")
            engine = game.engine
            target.tapped = True
            game.state.players["A"].mana_pool["U"] = 1
            with records:
                engine._cast("A", {"card": aura.ref, "targets": [target.ref],
                                   "pay": "manual", "payment": {"U": 1}})
                engine.permissions.invalidate_current()
                engine.state.pending_decision = None
                engine.state.priority_player = None
                engine._prepare_stack_resolution()
                engine.change_control(aura.object_id, "B", reason="Borrow Aura")
                engine._stabilize()
                self.assertEqual(("A", "B", target.object_id),
                                 (aura.owner, aura.controller, aura.attached_to))
                target.tapped = False
                engine._stabilize()
                self.assertEqual("graveyard", aura.zone)
                self.assertIn(aura.object_id, game.state.players["A"].zones["graveyard"])
                self.assertNotIn(aura.object_id, game.state.players["B"].zones["graveyard"])
                self.assertNotIn(aura.object_id, target.attachments)
