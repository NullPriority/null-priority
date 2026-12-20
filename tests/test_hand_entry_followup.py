from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
import test_fixed_reveal_additional_costs as reveal
from test_granted_skulk import record
import test_reanimation_followup as linked
import test_self_public_zone_casting as actions
import test_splice as splice

from raw_semantic_program import raw_semantic_program
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.hand_entry_followup import (
    HAND_ENTRY_FOLLOWUP_CAPABILITY, decode_hand_entry_followup, hand_entry_followup_runtime_dependencies,
)
from quorune.turn_step_owner import TURN_STEPS
from scripts.build_test_database import build_fixture_database


ENTRY = "You may put a creature card from your hand onto the battlefield."
LINKED = ENTRY + " That creature gains haste. Sacrifice that creature at the beginning of the next end step."


class HandEntryFollowupCompilerTests(unittest.TestCase):
    def test_linked_hand_entry_closes_only_the_complete_receiver_and_rider(self):
        registry = load_default_capability_registry()
        text = LINKED.replace("a creature card", "an Elemental creature card")
        ir = compile_oracle_card(record(text, "Instant"), capability_registry=registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        effect, = node.effects
        self.assertEqual(text, node.text)
        self.assertIsNone(node.target_schema)
        self.assertEqual(["elemental"], effect["query"]["subtypes_all"])
        self.assertEqual("sacrifice", decode_hand_entry_followup(effect).departure)
        self.assertIn(HAND_ENTRY_FOLLOWUP_CAPABILITY, node.capability_dependencies)
        self.assertIn(HAND_ENTRY_FOLLOWUP_CAPABILITY, hand_entry_followup_runtime_dependencies(
            raw_semantic_program(effects=({"nested": [effect]},), target_schema=None)))
        for text in (LINKED.replace("That creature gains", "That artifact gains"),
            LINKED.replace("Sacrifice that creature", "Its controller sacrifices it"),
            LINKED.replace("the next end step", "your next end step"),
            LINKED + " If you do, return this card to the battlefield."):
            with self.subTest(text=text):
                other = compile_oracle_card(record(text, "Instant"), capability_registry=registry)
                self.assertNotEqual("exact", other.status)
        for altered in ({**effect, "schema_version": True}, {**effect, "followup": {**effect["followup"], "power_boost": 2}},
            {key: value for key, value in effect.items() if key != "followup"}):
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                hand_entry_followup_runtime_dependencies(raw_semantic_program(effects=(altered,), target_schema=None))

    def test_withdrawing_delayed_authority_preserves_ordinary_private_entry(self):
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(row for row in raw["capabilities"] if row["id"] == "trigger.delayed.fixed_object_action")
        row.update(status="blocked", blockers=["withdrawn for the dependency witness"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        evidence = build_index(registry_value=raw, declaration_source=declarations,
            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(evidence, registry=registry))
        self.assertNotEqual("exact", compile_oracle_card(record(LINKED, "Instant"), capability_registry=registry).status)
        self.assertEqual("exact", compile_oracle_card(record(ENTRY, "Instant"), capability_registry=registry).status)

    def test_omitting_the_hand_entry_followup_leaves_material_residuals(self):
        registry = load_default_capability_registry()
        card = record(LINKED, "Instant")
        self.assertEqual("exact", compile_oracle_card(card, capability_registry=registry).status)
        with patch("quorune.compiler.resolution_effect_templates.fixed_private_hand_entry_followup_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=registry).status)


class HandEntryFollowupNativeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = reveal.FixedRevealCostRuntimeTests.session
    add = reveal.FixedRevealCostRuntimeTests.add
    checkpoint = reveal.FixedRevealCostRuntimeTests.checkpoint
    resolve = reveal.FixedRevealCostRuntimeTests.resolve
    replay = reveal.FixedRevealCostRuntimeTests.replay
    prepare = actions.SelfPublicZoneRuntimeTests.prepare
    cast = actions.SelfPublicZoneRuntimeTests.cast
    assert_closed = actions.SelfPublicZoneRuntimeTests.assert_closed
    native_until = linked.ReanimationFollowupNativeTests.native_until
    until = linked.ReanimationFollowupNativeTests.until
    has_haste = staticmethod(linked.ReanimationFollowupNativeTests.has_haste)
    start_splice = splice.SpliceRuntimeTests.start_splice
    splice_actions = splice.SpliceRuntimeTests.splice_actions
    add_splice = splice.SpliceRuntimeTests.add_splice

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "hand-entry-followup.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/hand-entry-followup-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Linked hand entry witness", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def activate_entry(self, session, source):
        actions_now = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions_now if row["id"].startswith(f"activate:{source.ref}:"))
        accepted = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("semantic.choice", self.resolve(session).kind)

    def offered_refs(self, session):
        context = session.packet("pilot:A", full=True)["decision"]["ctx"]
        return {row["id"] for row in context["objects"]}

    def choose(self, session, card):
        accepted = session.act("pilot:A", {"action_id": "choose", **({"card": card.ref} if card else {})})
        self.assertTrue(accepted.ok, accepted.summary)

    def test_sneak_attack_keeps_declined_cards_private_and_resumes_the_selected_entry(self):
        session = self.session(400701)
        engine = session.engine
        source = self.add(engine, "Sneak Attack")
        clone = self.add(engine, "Clone", zone="hand", ref="private-selected-clone")
        copy_source = self.add(engine, "Generic Bound Body", seat="B", ref="public-clone-subject")
        self.assert_closed(session, source)
        self.prepare(session, mana={"R": 2})
        self.checkpoint(session)
        self.activate_entry(session, source)
        self.assertEqual({clone.ref}, self.offered_refs(session))
        self.assertNotIn(clone.ref, json.dumps(session.packet("pilot:D", full=True)))
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:D", {"action_id": "choose", "card": clone.ref}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.choose(session, None)
        self.assertEqual("hand", session.state.cards[clone.object_id].zone)
        self.assertFalse(session.state.delayed_triggers)

        self.activate_entry(session, source)
        session = self.replay(session, load=True)
        self.choose(session, clone)
        self.assertEqual("replacement.order", session.state.pending_decision.kind)
        self.assertEqual("hand", session.state.cards[clone.object_id].zone)
        self.assertFalse(session.state.delayed_triggers)
        session = self.replay(session, load=True)
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        copy_choice = next(option["id"] for option in options if copy_source.ref in option["id"])
        accepted = session.act("pilot:A", {"action_id": "choose", "replacement": copy_choice})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("Generic Bound Body", session.engine.display_name(clone.object_id))
        self.assertTrue(self.has_haste(session, clone))
        trigger, = session.state.delayed_triggers
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.until(session, lambda game: game.state.step == "end_step" and bool(game.state.stack))
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[clone.object_id].zone)
        self.replay(session, load=True)

    def test_soulstoke_requires_an_elemental_creature_and_temporary_haste_expires_first(self):
        session = self.session(400702)
        engine = session.engine
        source = self.add(engine, "Incandescent Soulstoke")
        creature = self.add(engine, "Changeling Outcast", zone="hand")
        kindred = self.add(engine, "Nameless Inversion", zone="hand")
        self.assert_closed(session, source)
        self.prepare(session, mana={"C": 1, "R": 1})
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.phase, engine.state.step = "ending", "end_step"
        engine.state.phase_index = TURN_STEPS.index(("ending", "end_step"))
        engine._grant_priority("A")
        engine.pump()
        self.checkpoint(session)
        self.activate_entry(session, source)
        self.assertEqual({creature.ref}, self.offered_refs(session))
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {"action_id": "choose", "card": kindred.ref}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.choose(session, creature)
        self.assertTrue(self.has_haste(session, creature))
        self.until(session, lambda game: game.state.active_player == "B" and game.state.step == "upkeep")
        self.assertEqual("battlefield", session.state.cards[creature.object_id].zone)
        self.assertFalse(self.has_haste(session, creature))
        self.until(session, lambda game: game.state.step == "end_step" and bool(game.state.stack))
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[creature.object_id].zone)
        self.replay(session, load=True)

    def test_arms_race_admits_an_artifact_without_making_it_a_creature(self):
        session = self.session(400703)
        source = self.add(session.engine, "Arms Race")
        vehicle = self.add(session.engine, "Sky Skiff", zone="hand")
        self.add(session.engine, "Generic Bound Body", zone="hand")
        self.assert_closed(session, source)
        self.prepare(session, mana={"C": 3, "R": 1})
        self.checkpoint(session)
        self.activate_entry(session, source)
        self.assertEqual({vehicle.ref}, self.offered_refs(session))
        self.choose(session, vehicle)
        self.assertTrue(self.has_haste(session, vehicle))
        self.assertNotIn("Creature", session.engine._effective_card_data(vehicle)["type_line"])
        self.until(session, lambda game: game.state.step == "end_step" and bool(game.state.stack))
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[vehicle.object_id].zone)
        self.replay(session, load=True)

    def test_spliced_through_the_breach_keeps_the_private_choice_and_host_source(self):
        session = self.session(400704)
        engine = session.engine
        host_spell = self.add(engine, "Reach Through Mists", zone="hand")
        donor = self.add(engine, "Through the Breach", zone="hand")
        creature = self.add(engine, "Generic Bound Body", zone="hand", ref="private-spliced-entry")
        self.assert_closed(session, donor)
        self.prepare(session, mana={"U": 1, "C": 2, "R": 2})
        self.checkpoint(session)
        self.start_splice(session, host_spell)
        self.add_splice(session, donor)
        accepted = session.act("pilot:A", {"action_id": "cast", "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual({creature.ref}, self.offered_refs(session))
        self.assertNotIn(creature.ref, json.dumps(session.packet("pilot:C", full=True)))
        self.choose(session, creature)
        self.assertTrue(self.has_haste(session, creature))
        trigger, = session.state.delayed_triggers
        self.assertEqual(host_spell.object_id, trigger.source_object_id)
        self.assertEqual("hand", session.state.cards[donor.object_id].zone)
        self.replay(session, load=True)

    def test_quinjet_announces_its_mode_before_the_private_hero_choice(self):
        session = self.session(400705)
        source = self.add(session.engine, "Avengers Quinjet", zone="hand")
        hero = self.add(session.engine, "Changeling Outcast", zone="hand", ref="private-hero")
        graveyard_hero = self.add(session.engine, "Changeling Outcast", zone="graveyard", ref="graveyard-hero")
        self.add(session.engine, "Goblin Piker", zone="hand")
        self.assert_closed(session, source)
        self.prepare(session, mana={"C": 5})
        self.checkpoint(session)
        self.cast(session, "A", source)
        self.until(session, lambda game: game.state.pending_decision.kind == "semantic.target")
        self.assertNotIn(hero.ref, json.dumps(session.packet("pilot:D", full=True)))
        accepted = session.act("pilot:A", {"action_id": "choose", "modes": ["mode_1"], "targets": []})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual({hero.ref}, self.offered_refs(session))
        self.assertNotIn(hero.ref, json.dumps(session.packet("pilot:D", full=True)))
        self.choose(session, hero)
        self.assertEqual("battlefield", session.state.cards[hero.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[graveyard_hero.object_id].zone)
        self.assertFalse(self.has_haste(session, hero))
        self.assertFalse(session.state.delayed_triggers)
        self.replay(session, load=True)

    def test_warren_offers_a_fresh_private_goblin_choice_after_each_hit(self):
        session = self.session(400706)
        source = self.add(session.engine, "Warren Instigator")
        source.acquired_control_turn_count = -1
        goblin = self.add(session.engine, "Goblin Piker", zone="hand", ref="private-first-hit-goblin")
        changeling = self.add(session.engine, "Changeling Outcast", zone="hand", ref="private-second-hit-goblin")
        self.add(session.engine, "Generic Bound Body", zone="hand")
        self.assert_closed(session, source)
        self.prepare(session)
        self.checkpoint(session)
        self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
        accepted = session.act("pilot:A", {"action_id": "attack", "attackers": {source.ref: "B"}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.until(session, lambda game: game.state.pending_decision.kind == "semantic.choice")
        self.assertEqual(39, session.state.players["B"].life)
        self.assertEqual({goblin.ref, changeling.ref}, self.offered_refs(session))
        self.choose(session, goblin)
        self.until(session, lambda game: game.state.pending_decision.kind == "semantic.choice")
        self.assertEqual(38, session.state.players["B"].life)
        self.assertEqual({changeling.ref}, self.offered_refs(session))
        self.assertNotIn(changeling.ref, json.dumps(session.packet("pilot:D", full=True)))
        self.choose(session, changeling)
        for card in (goblin, changeling):
            self.assertEqual("battlefield", session.state.cards[card.object_id].zone)
            self.assertNotIn(card.object_id, session.state.combat.attackers)
            self.assertFalse(self.has_haste(session, card))
        self.assertFalse(session.state.delayed_triggers)
        self.replay(session, load=True)


from inherited_composition_fixture import InheritedNativeFixture


class AnticausalVestigeNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from os import environ

        cls.temporary = tempfile.TemporaryDirectory()
        fixtures = ROOT / 'tests/fixtures'
        path = Path(cls.temporary.name) / 'anticausal-vestige.sqlite3'
        build_fixture_database([
            fixtures / 'bound-effect-program-cards.json', fixtures / 'dealt-damage-recipient-cards.json',
            Path(environ.get('QUORUNE_VESTIGE_TEST_FIXTURE', fixtures / 'anticausal-vestige-cards.json')),
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Departure draw and private permanent entry', [
            DeckEntry('Isamaru, Hound of Konda', 1, 'commander'), DeckEntry('Generic Bound Plains', 30),
        ], ['Isamaru, Hound of Konda'])

    def session(self, seed):
        game = super().session(seed)
        game.state.config.semantic_policy = 'trusted_only'
        return game

    def advance(self, game, predicate):
        for _ in range(400):
            game.engine.pump()
            if predicate(game):
                return
            decision = game.state.pending_decision
            self.assertIsNotNone(decision)
            principal = game.pending_principals()[0]
            if decision.kind == 'priority':
                command = {'action_id': 'pass'}
            elif decision.kind == 'combat.attackers':
                command = {'action_id': 'attack', 'attackers': {}}
            elif decision.kind == 'combat.blockers':
                command = {'action_id': 'block', 'blocks': {}}
            elif decision.kind == 'cleanup.discard':
                payload = game.packet(principal, full=True)['decision']['ctx']
                command = {'action_id': 'discard', 'cards': [row['id'] for row in payload['hand'][:payload['count']]]}
            else:
                self.fail('Unexpected Vestige decision ' + decision.kind)
            result = game.act(principal, command)
            self.assertTrue(result.ok, result.summary)
        self.fail('Vestige fixture did not reach the expected turn and step')

    def actions(self, game, seat='A'):
        return game.packet('pilot:' + seat, full=True)['decision']['ctx']['legal']['actions']

    def warp_cast(self, game, card):
        row = next(row for row in self.actions(game) if row['id'] == 'cast:' + card.ref)
        self.assertIn('warp', [option['id'] for option in row['cost_options']])
        result = game.act('pilot:A', {'action_id': row['id'], 'cost_option': 'warp', 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertEqual('battlefield', game.state.cards[card.object_id].zone)

    def offered_refs(self, game):
        self.assertEqual('semantic.choice', game.state.pending_decision.kind)
        self.assertEqual(['pilot:A'], list(game.pending_principals()))
        ctx = game.packet('pilot:A', full=True)['decision']['ctx']
        return {row['id'] for row in ctx['objects']}

    def reject_choice(self, game, seat, card):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:' + seat, {'action_id': 'choose', 'card': card.ref}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def choose(self, game, card=None):
        command = {'action_id': 'choose', **({'card': card.ref} if card else {})}
        result = game.act('pilot:A', command)
        self.assertTrue(result.ok, result.summary)

    def test_actual_vestige_warp_exile_draw_then_tapped_later_cast_and_privacy(self):
        game = self.session(70218501)
        source = self.add(game.engine, 'Anticausal Vestige', zone='hand')
        big = self.add(game.engine, 'Colossal Dreadmaw', zone='hand', ref='overbound-dreadmaw')
        spell = self.add(game.engine, 'Counterspell', zone='hand', ref='nonpermanent-spell')
        other = self.add(game.engine, 'Mind Stone', seat='D', zone='hand', ref='fourth-seat-private-stone')
        commander, = (card for card in game.state.cards.values() if card.owner == 'A' and card.is_commander)
        lands = [self.add(game.engine, 'Mountain', ref=f'vestige-original-land-{index}') for index in range(5)]
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)

        turn = game.state.turn_sequence
        self.warp_cast(game, source)
        self.assertEqual(4, sum(game.state.cards[card.object_id].tapped for card in lands))
        self.advance(game, lambda current: current.state.step == 'end_step' and bool(current.state.stack)
                     and current.state.pending_decision.kind == 'priority')
        self.resolve_top(game)
        self.assertEqual('exile', game.state.cards[source.object_id].zone)
        self.assertEqual('until_used', game.state.cards[source.object_id].annotations['temporary_play_permission']['duration'])
        leave, = game.state.stack
        self.assertEqual(('A', source.object_id, []), (leave.controller, leave.source_object_id, leave.targets))
        hand_before = set(game.state.players['A'].zones['hand'])
        self.resolve_top_until_entry_choice(game)
        new, = set(game.state.players['A'].zones['hand']) - hand_before
        drawn = game.state.cards[new]
        offered = self.offered_refs(game)
        self.assertIn(drawn.ref, offered)
        self.assertTrue(offered.isdisjoint({big.ref, spell.ref, other.ref, commander.ref, source.ref}))
        for seat in 'BCD':
            token = json.dumps(game.packet('pilot:' + seat, full=True))
            self.assertNotIn(drawn.ref, token)
            self.assertNotIn(big.ref, token)
        for seat in 'ABC':
            self.assertNotIn(other.ref, json.dumps(game.packet('pilot:' + seat, full=True)))
        self.reject_choice(game, 'D', drawn)
        for rejected in (commander, other, spell, big):
            self.reject_choice(game, 'A', rejected)
        game = self.replay(game, load=True)
        land_plays = game.state.players['A'].land_plays_remaining
        self.choose(game, drawn)
        landed = game.state.cards[drawn.object_id]
        self.assertEqual(('battlefield', 'A', True), (landed.zone, landed.controller, landed.tapped))
        self.assertEqual(land_plays, game.state.players['A'].land_plays_remaining)
        self.advance(game, lambda current: current.state.turn_sequence > turn and current.state.active_player == 'A'
                     and current.state.phase == 'precombat_main' and current.state.pending_decision.kind == 'priority')
        row = next(row for row in self.actions(game) if row.get('card') == source.ref)
        self.assertNotIn('warp', [option['id'] for option in row.get('cost_options', ())])
        self.cast(game, 'A', source)
        self.resolve_top(game)
        self.assertEqual('battlefield', game.state.cards[source.object_id].zone)
        self.assertEqual(6, sum(game.state.cards[card.object_id].tapped for card in (*lands, drawn)))
        self.assertNotIn('temporary_play_permission', game.state.cards[source.object_id].annotations)
        self.replay(game, load=True)

    def resolve_top_until_entry_choice(self, game):
        self.advance(game, lambda current: current.state.pending_decision.kind == 'semantic.choice')

    def test_actual_vestige_borrowed_departure_reads_fewer_lands_at_resolution_and_can_decline(self):
        game = self.session(70218502)
        source = self.add(game.engine, 'Anticausal Vestige', seat='B')
        steal = self.add(game.engine, 'Act of Treason', zone='hand')
        kill = self.add(game.engine, 'Murder', seat='B', zone='hand')
        bounce = self.add(game.engine, 'Boomerang', seat='C', zone='hand')
        first = self.add(game.engine, 'Mountain', ref='only-remaining-vestige-land')
        second = self.add(game.engine, 'Mountain', ref='land-removed-before-vestige-count')
        strong = self.add(game.engine, 'Mind Stone', zone='hand', ref='not-affordable-after-removal')
        eligible = self.add(game.engine, 'Sol Ring', zone='hand', ref='affordable-with-one-land')
        for index in range(3):
            self.add(game.engine, 'Mountain', seat='B', ref=f'owner-cannot-contribute-land-{index}')
        for card in (source, steal, kill, bounce):
            self.assert_closed(game, card)
        self.prepare(game, mana={'C': 2, 'R': 1})
        game.state.players['B'].mana_pool.update({'C': 1, 'B': 2})
        game.state.players['C'].mana_pool.update({'U': 2})
        self.checkpoint(game)
        self.cast(game, 'A', steal, [source.ref])
        self.resolve_top(game)
        self.assertEqual('A', game.state.cards[source.object_id].controller)
        self.cast(game, 'B', kill, [source.ref])
        self.resolve_top(game)
        self.assertIn(source.object_id, game.state.players['B'].zones['graveyard'])
        leave, = game.state.stack
        self.assertEqual('A', leave.controller)
        self.cast(game, 'C', bounce, [second.ref])
        self.resolve_top(game)
        self.assertEqual('hand', game.state.cards[second.object_id].zone)
        self.assertEqual('battlefield', game.state.cards[first.object_id].zone)
        counts = {seat: len(game.state.players[seat].zones['hand']) for seat in 'ABCD'}
        self.resolve_top_until_entry_choice(game)
        self.assertEqual({**counts, 'A': counts['A'] + 1},
                         {seat: len(game.state.players[seat].zones['hand']) for seat in 'ABCD'})
        offered = self.offered_refs(game)
        self.assertNotIn(strong.ref, offered)
        self.assertIn(eligible.ref, offered)
        self.assertIn(second.ref, offered)
        self.reject_choice(game, 'A', strong)
        game = self.replay(game, load=True)
        self.choose(game)
        self.assertEqual('hand', game.state.cards[eligible.object_id].zone)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_actual_zero_land_x_is_zero_and_nonwarp_exile_never_creates_permission(self):
        game = self.session(70218503)
        source = self.add(game.engine, 'Anticausal Vestige', zone='hand')
        x_card = self.add(game.engine, 'Endless One', zone='hand', ref='zero-land-eligible-x-card')
        large = self.add(game.engine, 'Sol Ring', zone='hand', ref='zero-land-overbound-sol-ring')
        exile = self.add(game.engine, 'Swords to Plowshares', seat='C', zone='hand')
        self.assert_closed(game, source)
        self.assert_closed(game, exile)
        self.prepare(game, mana={'C': 4})
        game.state.players['C'].mana_pool.update({'W': 1})
        self.checkpoint(game)
        self.warp_cast(game, source)
        self.cast(game, 'C', exile, [source.ref])
        self.resolve_top(game)
        self.assertEqual('exile', game.state.cards[source.object_id].zone)
        self.assertNotIn('temporary_play_permission', game.state.cards[source.object_id].annotations)
        self.resolve_top_until_entry_choice(game)
        self.assertIn(x_card.ref, self.offered_refs(game))
        self.assertNotIn(large.ref, self.offered_refs(game))
        self.choose(game, x_card)
        self.assertEqual('graveyard', game.state.cards[x_card.object_id].zone)
        self.assertFalse(game.state.cards[x_card.object_id].counters)
        self.advance(game, lambda current: current.state.active_player == 'B'
                     and current.state.step == 'upkeep' and current.state.pending_decision.kind == 'priority')
        self.assertNotIn('temporary_play_permission', game.state.cards[source.object_id].annotations)
        self.assertEqual('exile', game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_source_departure_land_bounded_choice_rejects_mutated_programs_and_limits(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.hand_entry_queries import (
            LAND_COUNT_PERMANENT_HAND_CAPABILITY, decode_hand_entry_queries, land_count_permanent_hand_query,
        )
        from quorune.rules.hand_entry_followup import departure_draw_land_bounded_hand_runtime_dependencies

        row = self.db.lookup('Anticausal Vestige')
        ir = compile_oracle_card(row, capability_registry=self.registry)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = (candidate for candidate in ir.faces[0].nodes if LAND_COUNT_PERMANENT_HAND_CAPABILITY in candidate.capability_dependencies)
        payload = dict(event=node.event, active_zone=node.active_zone, event_condition=None, target_schema=None,
                       cost_schema=None, handlers=(), effects=node.effects, capability_dependencies=node.capability_dependencies)
        self.assertIn(LAND_COUNT_PERMANENT_HAND_CAPABILITY,
                      departure_draw_land_bounded_hand_runtime_dependencies(SimpleNamespace(**payload)))
        for mutation in ({'event': 'permanent.enter.self'}, {'effects': tuple(reversed(node.effects))},
                         {'effects': (node.effects[0], {**node.effects[1], 'tapped': False})}):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                departure_draw_land_bounded_hand_runtime_dependencies(SimpleNamespace(**{**payload, **mutation}))
        descriptor = land_count_permanent_hand_query()
        self.assertTrue(decode_hand_entry_queries({**descriptor, 'limit': 0}, resolved=True))
        for wrong in (descriptor, {**descriptor, 'limit': True}, {**descriptor, 'limit': -1}):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                decode_hand_entry_queries(wrong, resolved=True)
        for text in (row.oracle_text.replace('lands you control', 'lands an opponent controls'),
                     row.oracle_text.replace('leaves the battlefield', 'enters'),
                     row.oracle_text.replace('battlefield tapped.', 'battlefield.')):
            other = compile_oracle_card(replace(row, oracle_text=text), capability_registry=self.registry)
            self.assertFalse(any(LAND_COUNT_PERMANENT_HAND_CAPABILITY in expr.capability_dependencies
                                 for face in other.faces for expr in face.nodes))
        with patch('quorune.compiler.hand_entry_templates.source_departure_land_bounded_hand_node', return_value=None):
            self.assertNotEqual('exact', compile_oracle_card(row, capability_registry=self.registry).status)
