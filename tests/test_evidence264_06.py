"""Defender isolation, stack completion and source-property regression cases."""

import unittest

import test_aura_targeting_entry as auras
import test_combat_declaration_restrictions as restrictions
import test_damage_prevention_shields as shields
import test_damage_redirection as redirects
import test_exact_artifact_engines as artifacts
import test_resolution_rules as resolution
from quorune.damage import commit_prepared_damage_batch, prepare_damage_batch
from quorune.damage_prevention import ChosenDamageSource
from quorune.record import authoritative_state_hash


class ResolutionAndCombatTests(unittest.TestCase):
    def fixture(self, case):
        class Isolated(case):
            pass

        Isolated.setUpClass()
        self.addCleanup(Isolated.tearDownClass)
        return Isolated()

    def test_previous_defender_cannot_supply_a_companion(self):
        fixture = self.fixture(restrictions.CombatDeclarationRestrictionTests)
        game = fixture.make_combat_session(2640601, players=4)
        engine = game.engine
        first = fixture.creature(engine, "A", "First", keywords=("Haste",))
        second = fixture.creature(engine, "A", "Second", keywords=("Haste",))
        b = fixture.creature(engine, "B", "Solo")
        c = fixture.creature(engine, "C", "Group Blocker",
                             oracle_text="This creature can't block alone.")
        ally = fixture.creature(engine, "C", "Ally")
        fixture.set_block_step(engine, [(second, "C"), (first, "B")])
        engine._begin_blocker_decisions()

        def declare(actor, blocks, expected):
            before = authoritative_state_hash(game.state)
            result = game.act("pilot:" + actor, {"a": "block", "blocks": blocks})
            self.assertEqual(expected, result.ok, result.summary)
            if not expected:
                self.assertEqual(before, authoritative_state_hash(game.state))

        self.assertEqual(["B"], game.state.pending_decision.actors)
        self.assertEqual({b.ref: (first.ref,)}, engine._block_declaration_problem("B").domains)
        pair = {c.ref: second.ref, ally.ref: second.ref}
        declare("C", pair, False)
        declare("B", {ally.ref: first.ref}, False)
        declare("B", {b.ref: second.ref}, False)
        declare("B", {b.ref: first.ref}, True)
        self.assertEqual(["C"], game.state.pending_decision.actors)
        declare("C", {c.ref: second.ref}, False)
        declare("C", pair, True)
        self.assertTrue(game.state.combat.blockers_declared)

    def test_padeem_rechecks_the_greatest_artifact_after_announcement(self):
        fixture = self.fixture(artifacts.ExactArtifactEngineTests)
        for controller, draws in (("A", 1), ("B", 0)):
            with self.subTest(controller=controller):
                engine = fixture.make_session(2640602).engine
                for name in ("Padeem, Consul of Innovation", "Sol Ring"):
                    engine.move_card(fixture.card(engine, "A", name).object_id,
                                     "battlefield", controller="A")
                portal = fixture.card(engine, "A", "Portal to Phyrexia")
                engine.move_card(portal.object_id, "hand")
                engine._dispatch_semantic_event("step.begin", {
                    "phase": "beginning", "step": "upkeep", "player": "A",
                })
                self.assertFalse(engine._stabilize())
                self.assertEqual(1, len(engine.state.stack))
                engine.move_card(portal.object_id, "battlefield", controller=controller)
                zones = engine.state.players["A"].zones
                top = zones["library"][-1]
                before = len(zones["hand"])
                fixture.resolve_top(engine)
                self.assertEqual([], engine.state.stack)
                self.assertEqual(before + draws, len(zones["hand"]))
                self.assertEqual(bool(draws), top in zones["hand"])

    def test_borrowed_instant_finishes_in_owners_graveyard_once(self):
        fixture = self.fixture(resolution.ResolutionRuleTests)
        engine = fixture.make_engine(2640603)
        item = fixture.put_spell_on_stack(engine, "A", "Chaos Warp", ref="S-borrow")
        card = engine.state.cards[item.card_object_id]
        item.controller = card.controller = "B"
        before = engine.state.players["B"].life
        engine._begin_resolve_item(item, [
            {"op": "life", "player": "B", "delta": 2, "reason": "one-shot"},
        ], "graveyard")
        self.assertNotIn(item, engine.state.stack)
        self.assertEqual(1, engine.state.players["A"].zones["graveyard"].count(card.object_id))
        self.assertNotIn(card.object_id, engine.state.players["B"].zones["graveyard"])
        self.assertEqual(before + 2, engine.state.players["B"].life)
        engine._stabilize()
        self.assertEqual(before + 2, engine.state.players["B"].life)

    def test_aura_enters_for_current_spell_controller(self):
        fixture = self.fixture(auras.AuraTargetingEntryEngineTests)
        session, aura, target, records = fixture.fixture()
        engine = session.engine
        engine.state.players["A"].mana_pool["U"] = 1
        with records:
            engine._cast("A", {"card": aura.ref, "targets": [target.ref],
                               "pay": "manual", "payment": {"U": 1}})
            engine.state.stack[-1].controller = aura.controller = "B"
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine.state.priority_player = None
            engine._prepare_stack_resolution()
            self.assertEqual(("A", "B", "battlefield", target.object_id),
                             (aura.owner, aura.controller, aura.zone, aura.attached_to))
            self.assertIn(aura.object_id, target.attachments)
            self.assertIn(aura.object_id, engine.state.players["B"].zones["battlefield"])
            self.assertNotIn(aura.object_id, engine.state.players["A"].zones["battlefield"])

    def test_same_source_loses_then_regains_color_before_damage(self):
        for redirect in (False, True):
            with self.subTest(redirect=redirect):
                fixture = self.fixture(redirects.DamageRedirectionTests if redirect
                                       else shields.DamagePreventionShieldTests)
                engine = fixture.session(2640605, players=4).engine
                source = fixture.add_permanent(
                    engine, seat="A", name="Mishra, Eminent One", ref="chosen")
                identity = source.logical_object_id
                chosen = ChosenDamageSource(ref=source.ref, object_id=source.object_id,
                                            required_colors=("R",))
                if redirect:
                    fixture.redirection(engine, chosen_source=chosen)
                else:
                    fixture.shield(engine, chosen_source=chosen, remaining=2)
                for color in ("U", "R"):
                    source.annotations["copy_overrides"] = {
                        "name": "Changed source", "type_line": "Creature — Human",
                        "mana_cost": "{" + color + "}", "colors": [color],
                        "power": "2", "toughness": "2", "ability_fragments": [],
                    }
                    self.assertEqual(identity, source.logical_object_id)
                    self.assertEqual({color}, set(engine._effective_card_data(source)["colors"]))
                    proposal = fixture.proposal(engine, source=source, target="B", amount=2,
                                                event_id="damage:" + color)
                    commit_prepared_damage_batch(engine, prepare_damage_batch(engine, (proposal,)))
                    self.assertEqual(38, engine.state.players["B"].life)
                    expected_c = 38 if redirect and color == "R" else 40
                    self.assertEqual(expected_c, engine.state.players["C"].life)
                    effects = (engine.state.damage_redirections if redirect else
                               engine.state.damage_prevention_shields)
                    self.assertEqual(int(color == "U"), len(effects))
