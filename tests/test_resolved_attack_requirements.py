"""Resolved attack-if-able requirements apply to each combat of this turn."""
from common import fixture_card_named

import json
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from inherited_composition_fixture import InheritedNativeFixture
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from unittest.mock import patch
import test_recipient_control as seat_actions

ORIGINALS = ('Into the Fray', 'Basandra, Battle Seraph', 'Heckling Fiends',
    "Imps' Taunt", 'Rage Nimbus', 'Boiling Blood')


class ResolvedAttackRequirementCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'resolved-attacks.sqlite3'
        build_fixture_database(ROOT / 'tests/fixtures/resolved-attack-requirement-cards.json', path)
        cls.db = CardDatabase(path); cls.registry = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls): cls.db.close(); cls.temporary.cleanup()

    def compile(self, record):
        return compile_oracle_card(record, capability_registry=self.registry,
            capability_profile='commander_review')

    def test_six_originals_compile_the_complete_this_turn_requirement(self):
        for name in ORIGINALS:
            with self.subTest(name=name):
                ir = self.compile(self.db.lookup(name))
                self.assertEqual('exact', ir.status, ir.material_residuals)
                self.assertTrue(any('Target creature attacks this turn if able.' in node.text
                    and (node.effects or node.handlers) for face in ir.faces for node in face.nodes))

    def test_unrepresented_duration_recipient_and_extra_demand_remain_material(self):
        record = self.db.lookup('Boiling Blood')
        for text in ('Target creature attacks next turn if able.',
                'Target creature attacks this turn if able and attacks an opponent other than you if able.',
                'All creatures attack this turn if able.',
                'Target creature attacks this turn if able unless its controller pays {1}.'):
            with self.subTest(text=text):
                self.assertNotEqual('exact', self.compile(replace(record, oracle_text=text)).status)


class ResolvedAttackRequirementNativeTests(InheritedNativeFixture, unittest.TestCase):
    reject = seat_actions.RecipientControlNativeTests.reject
    finish = seat_actions.RecipientControlNativeTests.finish

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(); path = Path(cls.temporary.name) / 'attack-native.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/resolved-attack-requirement-cards.json'], path)
        cls.db = CardDatabase(path); cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Resolved attack requirements',
            [DeckEntry('Generic Bound Commander', 1, 'commander'), DeckEntry('Generic Bound Plains', 30)],
            ['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls): cls.db.close(); cls.temporary.cleanup()

    def scene(self, name='Boiling Blood', *, tax=False, pacifism=False, haste=False, splice=False):
        s = self.session(508611 + len(name) + tax + pacifism)
        activated = name in ('Basandra, Battle Seraph', 'Heckling Fiends', 'Rage Nimbus')
        source = self.add(s.engine, name, seat='B', zone='battlefield' if activated else 'hand')
        target = self.add(s.engine, 'Grizzly Bears', ref='required-attacker')
        target.acquired_control_turn_count = -1
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand')
        bounce = self.add(s.engine, 'Unsummon', zone='hand')
        blink = self.add(s.engine, 'Cloudshift', zone='hand')
        assault = self.add(s.engine, 'Relentless Assault', zone='hand')
        pacify = self.add(s.engine, 'Pacifism', zone='hand')
        if splice: self.add(s.engine, 'Reach Through Mists', seat='B', zone='hand', ref='arcane-host')
        for seat in 'AB':
            for index, land in enumerate(('Mountain',)*6 + ('Island', 'Plains', 'Swamp', 'Forest', 'Forest')):
                self.add(s.engine, land, seat=seat, ref=seat+'-requirement-mana-'+str(index))
        if tax:
            for seat in 'BCD': self.add(s.engine, 'Ghostly Prison', seat=seat, ref='prison-'+seat)
        if haste: self.add(s.engine, 'Fervor')
        self.assert_closed(s, source); s.state.config.semantic_policy = 'trusted_only'
        s.engine.permissions.invalidate_current(); s.state.pending_decision = None
        s.state.active_player = 'A'; s.state.started = True
        s.state.phase = 'precombat_main'; s.state.step = 'main'; s.state.phase_index = 3
        s.engine._grant_priority('A'); s.engine.pump(); self.checkpoint(s)
        return s, source, target, private, bounce, blink, assault, pacify

    def impose(self, s, source, target):
        if source.zone == 'hand': self.cast(s, 'B', source, [target.ref])
        else:
            self.priority(s, 'B')
            action = next(a for a in s.packet('pilot:B', full=True)['decision']['ctx']['legal']['actions']
                if a['id'].startswith('activate:'+source.ref+':'))
            command = {'action_id': action['id'], 'targets': [target.ref], 'pay': 'auto'}
            self.reject(s, 'D', command)
            result = s.act('pilot:B', command); self.assertTrue(result.ok, result.summary)

    def declaration(self, s):
        self.until(s, lambda current: current.state.pending_decision is not None
            and (current.state.pending_decision.kind == 'combat.attackers'
                or current.state.phase == 'combat' and current.state.step == 'declare_attackers'
                and current.state.combat.attackers_declared))

    def omit(self, s, *, allowed):
        self.declaration(s); command = {'action_id': 'attack', 'attackers': {}}
        if s.state.combat.attackers_declared:
            self.assertTrue(allowed, 'A required legal attacker must not be automatically omitted')
            self.assertFalse(s.state.combat.attackers)
            return
        before = authoritative_state_hash(s.state)
        self.reject(s, 'D', command)
        result = s.act('pilot:A', command); self.assertEqual(allowed, result.ok, result.summary)
        if not allowed: self.assertEqual(before, authoritative_state_hash(s.state))

    def original(self, name):
        s, source, target, private, *_ = self.scene(name)
        hand = len(s.state.players['B'].zones['hand']); self.impose(s, source, target)
        s = self.replay(s, load=True); self.assertIsNone(self.resolve(s))
        if name == 'Boiling Blood': self.assertEqual(hand, len(s.state.players['B'].zones['hand']))
        self.omit(s, allowed=False)
        # The effect's controller is a legal defender: this instruction is not goad.
        self.attack(s, [(target, 'B')])
        self.assertEqual('B', s.state.combat.attackers[target.object_id]); self.finish(s, private)

    def test_all_six_original_spells_and_activations_require_an_attack_without_forcing_a_defender(self):
        for name in ORIGINALS:
            with self.subTest(name=name): self.original(name)

    def test_fresh_original_witness_requires_the_runtime_requirement_owner(self):
        self.original('Boiling Blood')

    def test_actual_arcane_splice_preserves_the_requirement_and_selected_source_in_hand(self):
        s, source, target, private, *_ = self.scene('Into the Fray', splice=True)
        host = next(c for c in s.state.cards.values() if c.ref == 'arcane-host')
        self.assert_closed(s, host); self.priority(s, 'B')
        offer = next(a for a in s.packet('pilot:B', full=True)['decision']['ctx']['legal']['actions']
            if a['id'] == 'cast:'+host.ref)
        self.assertIn('prepare_splice', offer['choice_schema'])
        result = s.act('pilot:B', {'action_id': offer['id'], 'prepare_splice': True})
        self.assertTrue(result.ok, result.summary); self.assertEqual('selection.splice_cast', s.state.pending_decision.kind)
        self.reject(s, 'D', {'action_id': 'add:'+source.ref})
        result = s.act('pilot:B', {'action_id': 'add:'+source.ref}); self.assertTrue(result.ok, result.summary)
        result = s.act('pilot:B', {'action_id': 'cast', 'targets': [target.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual('hand', s.state.cards[source.object_id].zone)
        self.assertEqual(['draw', 'grant_declaration_restriction_until_end_of_turn'],
            [effect['op'] for effect in s.state.stack[-1].context['cast_option_effects']])
        s = self.replay(s, load=True); self.assertIsNone(self.resolve(s))
        self.omit(s, allowed=False); self.attack(s, [(target, 'B')]); self.finish(s, private)

    def test_resolution_owner_omission_mutant_is_killed(self):
        method = 'test_fresh_original_witness_requires_the_runtime_requirement_owner'
        with patch('quorune.continuous_effect_state.active_resolution_declaration_rule_effects', return_value=()):
            with self.assertRaises(AssertionError): getattr(type(self)(method), method)()

    def test_runtime_minimum_owners_and_compiler_producer_cannot_be_withheld(self):
        from quorune.temporary_attack_requirement_model import TEMPORARY_ATTACK_REQUIREMENT_CAPABILITY
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.card_programs.binding import bind_semantic_program_runtime
        s = self.session(508614); source = self.add(s.engine, 'Boiling Blood', seat='B', zone='hand')
        self.assert_closed(s, source)
        program, = [p for p in s.engine.semantics.programs_for_oracle(source.oracle_id)
            if p.event == 'resolve']
        broadened = replace(program, target_schema={**program.target_schema, 'types_any': ['creature', 'artifact']})
        self.assertFalse(bind_semantic_program_runtime(broadened, capability_registry=self.registry,
            profile='commander_review')['strict'])
        for cap in (TEMPORARY_ATTACK_REQUIREMENT_CAPABILITY, 'combat.declaration.typed_components',
                'continuous.resolution.declaration_rules_until_end_of_turn', 'target.revalidate_resolution'):
            with self.subTest(cap=cap):
                deps = tuple(c for c in program.capability_dependencies if c != cap)
                changed = replace(program, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile='commander_review').to_dict())
                bound = bind_semantic_program_runtime(changed, capability_registry=self.registry,
                    profile='commander_review')
                self.assertFalse(bound['strict']); self.assertIn('capability:undeclared_runtime_dependency:'+cap, bound['blockers'])
                raw = json.loads((ROOT/'quorune/rules/capability-registry.json').read_text(encoding='utf-8'))
                next(row for row in raw['capabilities'] if row['id'] == cap).update(status='blocked', blockers=['withdrawn attack requirement owner'])
                self.assertNotEqual('exact', compile_oracle_card(self.db.lookup('Boiling Blood'),
                    capability_registry=CapabilityRegistry(raw), capability_profile='commander_review').status)
        with patch('quorune.compiler.temporary_declaration_templates.temporary_attack_requirement_template', return_value=None):
            self.assertNotEqual('exact', compile_oracle_card(self.db.lookup('Boiling Blood'),
                capability_registry=self.registry, capability_profile='commander_review').status)

    def test_optional_attack_costs_are_not_forced_and_attack_prohibitions_win(self):
        for tax in (True, False):
            with self.subTest(tax=tax):
                s, source, target, private, bounce, blink, assault, pacify = self.scene(tax=tax)
                self.impose(s, source, target); self.assertIsNone(self.resolve(s))
                if not tax: self.cast(s, 'A', pacify, [target.ref]); self.assertIsNone(self.resolve(s))
                self.omit(s, allowed=True); self.finish(s, private)

    def test_a_blinked_creature_is_a_new_incarnation_even_when_it_can_attack(self):
        s, source, target, private, bounce, blink, assault, pacify = self.scene(haste=True)
        self.impose(s, source, target); self.assertIsNone(self.resolve(s)); old = target.logical_object_id
        self.cast(s, 'A', blink, [target.ref]); self.assertIsNone(self.resolve(s))
        self.assertNotEqual(old, s.state.cards[target.object_id].logical_object_id)
        self.assertIn('haste', s.engine._combat_keywords(s.state.cards[target.object_id]))
        self.omit(s, allowed=True); self.finish(s, private)

    def test_illegal_sole_target_creates_no_requirement_on_a_recast_creature(self):
        s, source, target, private, bounce, blink, assault, pacify = self.scene(haste=True)
        self.impose(s, source, target); self.cast(s, 'A', bounce, [target.ref]); self.resolve_top(s)
        self.assertIsNone(self.resolve(s)); self.assertEqual('hand', s.state.cards[target.object_id].zone)
        self.cast(s, 'A', s.state.cards[target.object_id]); self.assertIsNone(self.resolve(s))
        self.omit(s, allowed=True); self.finish(s, private)

    def test_same_turn_additional_combat_requires_another_attack_then_requirement_expires(self):
        s, source, target, private, bounce, blink, assault, pacify = self.scene()
        self.impose(s, source, target); self.assertIsNone(self.resolve(s)); self.attack(s, [(target, 'B')])
        self.until(s, lambda current: current.state.phase == 'postcombat_main'
            and current.state.pending_decision is not None and current.state.pending_decision.kind == 'priority')
        s = self.replay(s, load=True)
        # Prepared public owner boundary: extra-combat card production is outside
        # this family. Keep the same physical turn and the actual resolved rule,
        # then exercise real offers/commands from a fresh combat checkpoint.
        from quorune.model import CombatState
        from quorune.tap_state import untap_permanent
        untap_permanent(s.engine, s.state.cards[target.object_id], actor='A', reason='Prepared second-combat fixture')
        s.engine.permissions.invalidate_current(); s.state.pending_decision = None
        s.state.priority_player = None; s.state.priority_passes = []
        s.state.phase_index = 5; s.state.phase = 'combat'; s.state.step = 'declare_attackers'
        s.state.combat = CombatState(); s.engine.pump(); self.checkpoint(s)
        self.assertFalse(s.state.cards[target.object_id].tapped); self.omit(s, allowed=False)
        self.attack(s, [(s.state.cards[target.object_id], 'C')])
        self.assertEqual(('C',), s.state.combat.declared_player_attacks.players)
        self.finish_current_turn(s)
        from quorune.declaration_rule_effects import ResolutionDeclarationRuleEffect
        self.assertFalse(any(isinstance(effect, ResolutionDeclarationRuleEffect)
            and getattr(effect.restriction, 'kind', None) == 'attack_each_combat'
            for effect in s.state.continuous_effects or ()))
        self.finish(s, private)

    def finish_current_turn(self, s):
        turn = s.state.turn_sequence
        for _ in range(100):
            s.engine.pump()
            if s.state.turn_sequence > turn: return
            decision = s.state.pending_decision; principal = s.pending_principals()[0]
            if decision.kind == 'cleanup.discard':
                ctx = s.packet(principal, full=True)['decision']['ctx']
                command = {'action_id': 'discard', 'cards': [row['id'] for row in ctx['hand'][:ctx['count']]]}
            elif decision.kind == 'priority': command = {'action_id': 'pass'}
            elif decision.kind == 'combat.blockers': command = {'action_id': 'block', 'blocks': {}}
            else: self.fail('Unexpected prepared-combat ending decision '+decision.kind)
            result = s.act(principal, command); self.assertTrue(result.ok, result.summary)
        self.fail('Prepared combat turn did not complete')


class ResolvedAttackRequirementModelTests(unittest.TestCase):
    def test_closed_versioned_spec_and_existing_journal_round_trip(self):
        from quorune.temporary_attack_requirement_model import TemporaryAttackRequirementSpec
        from quorune.declaration_rule_effects import ResolutionDeclarationRuleEffect
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        spec = TemporaryAttackRequirementSpec(); self.assertEqual(spec, type(spec).from_dict(spec.to_dict()))
        effect = ResolutionDeclarationRuleEffect('E1', 'S1', 1, spec.to_requirement(), (ContinuousObjectIdentity('C1', 'C1@1'),))
        self.assertEqual(effect.to_dict(), type(effect).from_dict(effect.to_dict()).to_dict())
        self.assertEqual('attack_each_combat', effect.restriction.kind)
        for changed in ({**spec.to_dict(), 'schema_version': True}, {**spec.to_dict(), 'kind': 'goad'},
                {**spec.to_dict(), 'extra': 1}):
            with self.assertRaises(ValueError): type(spec).from_dict(changed)


class ChosenAttackTurnTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Chosen Attack Test Advisor"

    @classmethod
    def source_fixture(cls):
        return {"cards": [{
            "name": cls.source_name, "oracle_id": "c30099a9-8efa-4dbf-aee7-f4e18ba01edf",
            "type_line": "Creature — Advisor", "mana_cost": "{1}{W}", "cmc": 2,
            "color_identity": ["W"], "power": "1", "toughness": "1",
            "oracle_text": "{T}: Target opponent chooses any number of creatures they control. During that player's "
                           "next turn, the chosen creatures attack if able, and other creatures can't attack. "
                           "At the beginning of that turn's end step, destroy each of the chosen creatures "
                           "that didn't attack this turn. Activate only during your turn.",
        }]}

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "chosen-attack-turn.sqlite3"
        fixture = path.with_suffix(".json")
        payload = {**cls.source_fixture(), "schema_version": 1}
        payload["cards"].append({
            "name": "Chosen Attack Test Defender", "oracle_id": "66321018-5ef9-4961-a785-0d1255da3379",
            "type_line": "Creature — Wall", "power": "0", "toughness": "6",
            "oracle_text": "Defender", "keywords": ["Defender"],
        })
        fixture.write_text(json.dumps(payload), encoding="utf-8")
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "resolved-attack-requirement-cards.json",
            fixtures / "own-combat-entwine-cards.json",
            fixture,
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Chosen attack turn", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def assert_rejected(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + actor, command)
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_chosen_attack_turn_whole_activation_is_closed_and_guarded(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.chosen_attack_turn_model import CHOOSE, COMMIT, DESTROY
        from quorune.errors import GameRuleError
        from quorune.stack_resolution import arbiter_resolution_effects

        game = self.session(603710)
        source = self.add(game.engine, self.source_name)
        self.assert_closed(game, source)
        record = self.db.lookup(self.source_name)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        effect, = program.effects
        for invalid in (
            replace(program, target_schema={**program.target_schema, "player_relation": "any"}),
            replace(program, effects=({**effect, "player": "$controller"},)),
            replace(program, cost_schema={**program.cost_schema, "tap_source": False}),
        ):
            result = bind_semantic_program_runtime(invalid, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)
        for op in (CHOOSE, COMMIT, DESTROY):
            with self.assertRaises(GameRuleError):
                arbiter_resolution_effects([{"op": op}])

    def test_chosen_attack_turn_replays_choice_and_exact_delayed_destruction(self):
        from quorune.chosen_attack_turn_model import DELAYED_FIELD, ResolvedChosenAttackTurn

        game = self.session(603711)
        for seat in "ABCD":
            for object_id in game.state.players[seat].zones["hand"][:3]:
                game.engine.move_card(object_id, "library", log=False, reason="Initial hand fixture")
        source = self.add(game.engine, self.source_name, ref="attack-selection-source")
        spare = self.add(game.engine, self.source_name, ref="attack-selection-spare")
        ready = self.add(game.engine, "Generic Bound Body", seat="C", ref="chosen-ready")
        wall = self.add(game.engine, "Chosen Attack Test Defender", seat="C", ref="chosen-defender")
        blinking = self.add(game.engine, "Grizzly Bears", seat="C", ref="chosen-to-blink")
        omitted = self.add(game.engine, "Grizzly Bears", seat="C", ref="unchosen")
        blink = self.add(game.engine, "Cloudshift", seat="C", zone="hand")
        beating = self.add(game.engine, "Savage Beating", seat="C", zone="hand")
        secret = self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand", ref="selection-private-card")
        for index, name in enumerate(("Plains", "Mountain", "Mountain", "Mountain", "Mountain")):
            self.add(game.engine, name, seat="C", ref=f"choice-mana-{index}")
        for card in (source, spare, ready, wall, blinking, omitted):
            card.acquired_control_turn_count = -1
        self.prepare(game)
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        command = {"action_id": action["id"], "targets": ["C"], "pay": "auto"}
        self.assert_rejected(game, "B", command)
        self.assert_rejected(game, "A", {**command, "targets": ["A"]})
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["C"]), (choice.kind, choice.actors))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertIsNone(game.packet("pilot:A", full=True)["decision"])
        self.assertNotIn(secret.ref, json.dumps(game.packet("pilot:C", full=True)))
        self.assertIn(secret.ref, json.dumps(game.packet("pilot:D", full=True)))
        self.assert_rejected(game, "A", {"action_id": "choose", "cards": [ready.ref]})
        self.assert_rejected(game, "C", {"action_id": "choose", "cards": [ready.ref, ready.ref]})
        self.assert_rejected(game, "C", {"action_id": "choose", "cards": [source.ref]})
        game = self.replay(game, load=True)
        result = game.act("pilot:C", {"action_id": "choose", "cards": [ready.ref, wall.ref, blinking.ref]})
        self.assertTrue(result.ok, result.summary)
        restriction, = [effect for effect in game.state.continuous_effects if isinstance(effect, ResolvedChosenAttackTurn)]
        self.assertEqual(("C", 3), (restriction.turn.player, len(restriction.turn.selected)))
        before_blink = game.state.cards[blinking.object_id].logical_object_id
        self.cast_for(game, "C", blink, [blinking.ref])
        self.resolve_top(game)
        self.assertNotEqual(before_blink, game.state.cards[blinking.object_id].logical_object_id)

        self.until(game, lambda current: current.state.active_player == "B" and current.state.step == "upkeep")
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row["id"].startswith(f"activate:{spare.ref}:") for row in actions))
        self.until(game, lambda current: current.state.active_player == "B" and current.state.step == "end_step")
        self.assertEqual("battlefield", game.state.cards[wall.object_id].zone)
        self.assertFalse(any(DELAYED_FIELD in item.context for item in game.state.stack))

        for combat in range(2):
            self.until(game, lambda current: current.state.active_player == "C"
                       and current.state.pending_decision.kind == "combat.attackers")
            packet = game.packet("pilot:C", full=True)["decision"]
            domains = packet["ctx"]["declaration_constraints"]["domains"]
            self.assertEqual({ready.ref}, set(domains))
            self.assert_rejected(game, "C", {"action_id": "attack", "attackers": {}})
            self.assert_rejected(game, "C", {"action_id": "attack", "attackers": {omitted.ref: "B"}})
            attack = game.act("pilot:C", {"action_id": "attack", "attackers": {ready.ref: "B"}})
            self.assertTrue(attack.ok, attack.summary)
            if combat == 0:
                self.priority(game, "C")
                result = game.act("pilot:C", {"action_id": "cast:" + beating.ref,
                                            "modes": ["mode_2"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.resolve_top(game)
        self.until(game, lambda current: any(DELAYED_FIELD in item.context for item in current.state.stack))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[wall.object_id].zone)
        self.assertEqual(["battlefield"] * 3,
                         [game.state.cards[card.object_id].zone for card in (ready, blinking, omitted)])
        self.replay(game)

    def test_chosen_attack_turn_destruction_mutation_is_killed(self):
        with patch("quorune.rules.chosen_attack_turn.resolve_chosen_nonattackers", return_value=None):
            with self.assertRaisesRegex(AssertionError, "graveyard.*battlefield"):
                self.test_chosen_attack_turn_replays_choice_and_exact_delayed_destruction()

    def test_chosen_attack_turn_zero_choices_forbid_all_without_destruction(self):
        from quorune.chosen_attack_turn_model import DELAYED_FIELD, ResolvedChosenAttackTurn

        game = self.session(603712)
        for seat in "ABCD":
            for object_id in game.state.players[seat].zones["hand"][:3]:
                game.engine.move_card(object_id, "library", log=False, reason="Initial hand fixture")
        source = self.add(game.engine, self.source_name)
        creature = self.add(game.engine, "Generic Bound Body", seat="B", ref="empty-selection-creature")
        source.acquired_control_turn_count = creature.acquired_control_turn_count = -1
        self.prepare(game)
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        result = game.act("pilot:A", {"action_id": action["id"], "targets": ["B"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        result = game.act("pilot:B", {"action_id": "choose", "cards": []})
        self.assertTrue(result.ok, result.summary)
        restriction, = [effect for effect in game.state.continuous_effects if isinstance(effect, ResolvedChosenAttackTurn)]
        self.assertEqual((), restriction.turn.selected)
        self.until(game, lambda current: current.state.active_player == "B" and
                   current.state.step == "declare_attackers" and current.state.combat.attackers_declared)
        self.assertEqual({}, game.state.combat.attackers)
        self.until(game, lambda current: any(DELAYED_FIELD in item.context for item in current.state.stack))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[creature.object_id].zone)
        self.replay(game)


if __name__ == '__main__': unittest.main()


class LegionWarbossNativeTests(InheritedNativeFixture, unittest.TestCase):
    finish_current_turn = ResolvedAttackRequirementNativeTests.finish_current_turn

    @classmethod
    def setUpClass(cls):
        from os import environ

        cls.temporary = tempfile.TemporaryDirectory()
        fixtures = ROOT / 'tests/fixtures'
        path = Path(cls.temporary.name) / 'legion-warboss.sqlite3'
        build_fixture_database([
            fixtures / 'bound-effect-program-cards.json', fixtures / 'dealt-damage-recipient-cards.json',
            Path(environ.get('QUORUNE_WARBOSS_TEST_FIXTURE', fixtures / 'legion-warboss-cards.json')),
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Beginning of combat token', [
            DeckEntry('Isamaru, Hound of Konda', 1, 'commander'), DeckEntry('Generic Bound Plains', 30),
        ], ['Isamaru, Hound of Konda'])

    def session(self, seed):
        game = super().session(seed)
        game.state.config.semantic_policy = 'trusted_only'
        return game

    def trigger(self, game, source):
        self.until(game, lambda current: current.state.pending_decision.kind == 'priority'
                   and any(item.source_object_id == source.object_id for item in current.state.stack)
                   and current.state.step == 'beginning_combat')
        trigger, = game.state.stack
        self.assertEqual(('A', source.object_id, []), (trigger.controller, trigger.source_object_id, trigger.targets))
        self.assertFalse(game.state.combat.attack_requirements)
        return trigger

    def goblins(self, game):
        return [card for card in game.state.cards.values()
                if card.is_token and card.zone == 'battlefield' and card.printed_name == 'Goblin Token']

    def assert_requirement_subjects(self, game, expected):
        self.assertEqual({(card.object_id, card.logical_object_id) for card in expected},
                         {(row.object_id, row.logical_object_id) for row in game.state.combat.attack_requirements})

    def reject_attacks(self, game, attackers):
        command = {'action_id': 'attack', 'attackers': attackers}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:D', command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(game.act('pilot:A', command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_warboss_new_goblins_attack_only_their_creation_combat(self):
        game = self.session(50899101)
        boss = self.add(game.engine, 'Legion Warboss', zone='hand')
        old = self.add(game.engine, 'Goblin Piker', ref='warboss-previous-goblin')
        old.acquired_control_turn_count = -1
        assault = self.add(game.engine, 'Relentless Assault', zone='hand')
        hidden = self.add(game.engine, 'Counterspell', seat='D', zone='hand', ref='warboss-fourth-seat-private')
        for index in range(8):
            self.add(game.engine, 'Mountain', ref=f'warboss-attack-mountain-{index}')
        self.assert_closed(game, boss)
        self.assert_closed(game, assault)
        self.prepare(game)
        self.checkpoint(game)

        self.cast(game, 'A', boss)
        self.resolve_top(game)
        mana_spent = sum(game.state.cards[object_id].tapped for object_id in game.state.players['A'].zones['battlefield']
                         if game.state.cards[object_id].printed_name == 'Mountain')
        self.assertEqual(3, mana_spent)
        self.trigger(game, boss)
        self.resolve_top(game)
        first, = self.goblins(game)
        self.assertEqual(('A', False, None), (first.controller, first.tapped, first.attacking))
        data = game.engine._effective_card_data(first)
        self.assertEqual(['R'], data['colors'])
        self.assertIn('goblin', game.engine._type_parts(data['type_line'])[1])
        self.assertEqual((1, 1), tuple(game.engine._numeric_stat(first.object_id, stat) for stat in ('power', 'toughness')))
        self.assertIn('haste', game.engine._combat_keywords(first))
        self.assert_requirement_subjects(game, [first])
        game = self.replay(game, load=True)
        self.until(game, lambda current: current.state.pending_decision.kind == 'combat.attackers')
        self.reject_attacks(game, {old.ref: 'B'})
        self.attack(game, [(first, 'B')])
        self.until(game, lambda current: current.state.phase == 'postcombat_main'
                   and current.state.pending_decision.kind == 'priority')
        self.assertFalse(game.state.combat.attack_requirements)
        self.assertEqual(39, game.state.players['B'].life)

        self.cast(game, 'A', assault)
        self.resolve_top(game)
        self.assertFalse(game.state.cards[first.object_id].tapped)
        self.assertIn('haste', game.engine._combat_keywords(game.state.cards[first.object_id]))
        self.trigger(game, boss)
        self.resolve_top(game)
        second, = (card for card in self.goblins(game) if card.object_id != first.object_id)
        self.assert_requirement_subjects(game, [second])
        self.until(game, lambda current: current.state.pending_decision.kind == 'combat.attackers')
        self.reject_attacks(game, {first.ref: 'C'})
        self.attack(game, [(second, 'C')])
        self.assertEqual({second.object_id: 'C'}, game.state.combat.attackers)
        self.finish_current_turn(game)
        for token in (first, second):
            self.assertNotIn('haste', game.engine._combat_keywords(game.state.cards[token.object_id]))
        self.until(game, lambda current: current.state.active_player == 'B'
                   and current.state.step == 'beginning_combat'
                   and current.state.pending_decision.kind == 'priority')
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.combat.attack_requirements)
        self.assertEqual(2, len(self.goblins(game)))
        for seat in 'ABC':
            self.assertNotIn(hidden.ref, json.dumps(game.packet('pilot:' + seat, full=True)))
        self.replay(game, load=True)

    def test_warboss_goblin_may_skip_unpaid_or_unavailable_attacks(self):
        for protection in ('tax', 'tapped'):
            with self.subTest(protection=protection):
                game = self.session(50899108 + len(protection))
                boss = self.add(game.engine, 'Legion Warboss')
                mana = [self.add(game.engine, 'Mountain', ref=f'warboss-optional-cost-{i}') for i in range(2)]
                blocker = None
                if protection == 'tax':
                    for seat in 'BCD':
                        self.add(game.engine, 'Ghostly Prison', seat=seat, ref=f'warboss-tax-{seat}')
                else:
                    blocker = self.add(game.engine, 'Blinding Mage', seat='B')
                    blocker.acquired_control_turn_count = -1
                    self.add(game.engine, 'Plains', seat='B')
                self.prepare(game)
                self.checkpoint(game)
                self.trigger(game, boss)
                self.resolve_top(game)
                token, = self.goblins(game)
                self.assert_requirement_subjects(game, [token])
                if blocker is not None:
                    self.priority(game, 'B')
                    offer = next(row for row in game.packet('pilot:B', full=True)['decision']['ctx']['legal']['actions']
                                 if row['id'].startswith('activate:' + blocker.ref + ':'))
                    result = game.act('pilot:B', {'action_id': offer['id'], 'targets': [token.ref], 'pay': 'auto'})
                    self.assertTrue(result.ok, result.summary)
                    self.resolve_top(game)
                    self.assertTrue(game.state.cards[token.object_id].tapped)
                self.until(game, lambda current: current.state.pending_decision.kind == 'combat.attackers'
                           or current.state.step == 'declare_attackers' and current.state.combat.attackers_declared)
                if not game.state.combat.attackers_declared:
                    result = game.act('pilot:A', {'action_id': 'attack', 'attackers': {}})
                    self.assertTrue(result.ok, result.summary)
                self.assertFalse(game.state.combat.attackers)
                self.assertTrue(all(not game.state.cards[land.object_id].tapped for land in mana))
                self.replay(game, load=True)

    def test_warboss_mentor_checks_announcement_resolution_and_departure_power(self):
        for mode in ('growth', 'departure'):
            with self.subTest(mode=mode):
                game = self.session(50899120 + len(mode))
                boss = self.add(game.engine, 'Legion Warboss')
                peer = self.add(game.engine, 'Grizzly Bears')
                boss.acquired_control_turn_count = -1
                peer.acquired_control_turn_count = -1
                bounce = self.add(game.engine, 'Unsummon', seat='B', zone='hand')
                self.add(game.engine, 'Island', seat='B')
                growth_seat = 'A' if mode == 'departure' else 'C'
                growth = self.add(game.engine, 'Giant Growth', seat=growth_seat, zone='hand')
                self.add(game.engine, 'Forest', seat=growth_seat)
                self.prepare(game)
                self.checkpoint(game)
                self.trigger(game, boss)
                self.resolve_top(game)
                token, = self.goblins(game)
                if mode == 'departure':
                    self.cast(game, 'A', growth, [boss.ref])
                    self.resolve_top(game)
                    self.assertEqual(5, game.engine._numeric_stat(boss.object_id, 'power'))
                self.attack(game, [(boss, 'B'), (token, 'C'), (peer, 'B')])
                self.assertEqual('semantic.target', game.state.pending_decision.kind)
                group, = game.packet('pilot:A', full=True)['decision']['ctx']['target_schema']['groups']
                self.assertEqual({token.ref, peer.ref} if mode == 'departure' else {token.ref}, set(group['legal_refs']))
                target_card = peer if mode == 'departure' else token
                self.target(game, 'A', [target_card.ref])
                if mode == 'departure':
                    self.cast(game, 'B', bounce, [boss.ref])
                else:
                    self.cast(game, 'C', growth, [token.ref])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(1 if mode == 'departure' else 0,
                                 game.state.cards[target_card.object_id].counters.get('+1/+1', 0))
                self.replay(game, load=True)

    def test_warboss_trigger_survives_source_loss_and_requires_only_committed_copies(self):
        game = self.session(50899129)
        boss = self.add(game.engine, 'Legion Warboss')
        self.add(game.engine, 'Parallel Lives')
        bounce = self.add(game.engine, 'Unsummon', seat='B', zone='hand')
        self.add(game.engine, 'Island', seat='B')
        self.prepare(game)
        self.checkpoint(game)
        self.trigger(game, boss)
        self.cast(game, 'B', bounce, [boss.ref])
        self.resolve_top(game)
        self.assertEqual('hand', game.state.cards[boss.object_id].zone)
        self.resolve_top(game)
        tokens = self.goblins(game)
        self.assertEqual(2, len(tokens))
        self.assert_requirement_subjects(game, tokens)
        self.until(game, lambda current: current.state.pending_decision.kind == 'combat.attackers')
        self.reject_attacks(game, {tokens[0].ref: 'B'})
        self.attack(game, [(tokens[0], 'B'), (tokens[1], 'D')])
        self.replay(game, load=True)

    def test_created_combat_attack_requires_closed_program_and_rejects_corrupt_identities(self):
        from types import SimpleNamespace
        from quorune.model import CombatState
        from quorune.rules.temporary_attack_requirements import created_token_combat_attack_program_dependencies
        from quorune.temporary_attack_requirement_model import CREATED_TOKEN_COMBAT_ATTACK_CAPABILITY, CREATED_TOKEN_COMBAT_ATTACK_FIELD

        record = self.db.lookup('Legion Warboss')
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if CREATED_TOKEN_COMBAT_ATTACK_CAPABILITY in node.capability_dependencies)
        program = dict(event=node.event, active_zone=node.active_zone, effects=node.effects, handlers=(),
                       target_schema=None, cost_schema=None, event_condition=node.event_condition,
                       capability_dependencies=node.capability_dependencies, provenance={'template_id': node.template_id})
        self.assertIn(CREATED_TOKEN_COMBAT_ATTACK_CAPABILITY, created_token_combat_attack_program_dependencies(SimpleNamespace(**program)))
        for altered in (
            {'event': 'permanent.enter.self'}, {'event_condition': None},
            {'effects': ({**node.effects[0], CREATED_TOKEN_COMBAT_ATTACK_FIELD: True},)},
        ):
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                created_token_combat_attack_program_dependencies(SimpleNamespace(**{**program, **altered}))
        for variant in (
            record.oracle_text.replace('on your turn', 'on each turn'),
            record.oracle_text.replace('this combat', 'each combat this turn'),
            record.oracle_text.replace('That token', 'Those tokens'),
        ):
            candidate = compile_oracle_card(replace(record, oracle_text=variant), capability_registry=self.registry)
            self.assertFalse(any(CREATED_TOKEN_COMBAT_ATTACK_CAPABILITY in item.capability_dependencies
                                 for face in candidate.faces for item in face.nodes))
        raw = {'attack_requirements': [{'object_id': 'old', 'logical_object_id': 'old@1'}]}
        decoded = CombatState.from_dict(raw)
        self.assertEqual(raw['attack_requirements'], decoded.to_dict()['attack_requirements'])
        self.assertNotIn('attack_requirements', decoded.fresh().to_dict())
        with self.assertRaises(ValueError):
            CombatState.from_dict({'attack_requirements': raw['attack_requirements'] * 2})

    def test_created_combat_attack_capability_withdrawal_and_projection_omission_mutation(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.temporary_attack_requirement_model import CREATED_TOKEN_COMBAT_ATTACK_CAPABILITY
        from scripts.update_capability_evidence import build_index, discover_tests

        source = json.loads((ROOT / 'quorune/rules/capability-registry.json').read_bytes())
        cap = next(row for row in source['capabilities'] if row['id'] == CREATED_TOKEN_COMBAT_ATTACK_CAPABILITY)
        cap.update(status='blocked', blockers=['current-combat authority withdrawn'])
        registry = CapabilityRegistry(source)
        index = build_index(registry_value=source, declaration_source=read_evidence_document(
            ROOT / 'platform/capability-evidence-declarations.json'), discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        self.assertNotEqual('exact', compile_oracle_card(self.db.lookup('Legion Warboss'), capability_registry=registry).status)

        game = self.session(50899133)
        boss = self.add(game.engine, 'Legion Warboss')
        self.prepare(game)
        self.checkpoint(game)
        self.trigger(game, boss)
        self.resolve_top(game)
        token, = self.goblins(game)
        from quorune.rules import temporary_attack_requirements as owner
        self.assertIsNotNone(owner.current_combat_token_attack_requirement(game.engine, token))
        with patch.object(owner, 'current_combat_token_attack_requirement', return_value=None):
            self.until(game, lambda current: current.state.pending_decision.kind == 'combat.attackers'
                       or current.state.step == 'declare_attackers' and current.state.combat.attackers_declared)
            if not game.state.combat.attackers_declared:
                result = game.act('pilot:A', {'action_id': 'attack', 'attackers': {}})
                self.assertTrue(result.ok, result.summary)
            self.assertFalse(game.state.combat.attackers)


class CurrentCombatTokenVersionTests(unittest.TestCase):
    def test_current_combat_versions_keep_the_haste_dependency_separate(self):
        from quorune.compiler.token_templates import fixed_token_creation_effect_template
        from quorune.fixed_token_production import CREATED_TOKEN_HASTE_CAPABILITY, CREATED_TOKEN_HASTE_FIELD
        from quorune.rules.token_creation_capability_shapes import created_token_haste_closure
        from quorune.temporary_attack_requirement_model import (
            CREATED_TOKEN_COMBAT_ATTACK_CAPABILITY, CREATED_TOKEN_COMBAT_ATTACK_FIELD,
        )

        template = fixed_token_creation_effect_template("Create a 1/2 blue Bird creature token.")
        self.assertIsNotNone(template)
        legacy = {
            **template.effect,
            CREATED_TOKEN_COMBAT_ATTACK_FIELD: 1,
            CREATED_TOKEN_HASTE_FIELD: 1,
        }
        current = {**template.effect, CREATED_TOKEN_COMBAT_ATTACK_FIELD: 2}
        old_required, _ = created_token_haste_closure(legacy)
        new_required, _ = created_token_haste_closure(current)
        self.assertIn(CREATED_TOKEN_COMBAT_ATTACK_CAPABILITY, new_required)
        self.assertIn(CREATED_TOKEN_HASTE_CAPABILITY, old_required)
        self.assertNotIn(CREATED_TOKEN_HASTE_CAPABILITY, new_required)
        self.assertNotIn("continuous.resolution.fixed_keyword_zone_object", new_required)
        self.assertIn("token.creation.fixed_definition", new_required)
        for malformed in (
            {**current, CREATED_TOKEN_HASTE_FIELD: 1},
            {**current, CREATED_TOKEN_HASTE_FIELD: None},
            {**current, CREATED_TOKEN_COMBAT_ATTACK_FIELD: 1},
            {**current, CREATED_TOKEN_COMBAT_ATTACK_FIELD: True},
            {**current, "quantity": 2},
        ):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                created_token_haste_closure(malformed)


class OriginalCurrentCombatTokenTests(unittest.TestCase):
    profile = "commander_review"
    source_name = "Copperwind Relay"
    haste_name = "Farfield Signal"
    old_name = "Bentwood Surveyor"
    legacy_name = "Cerulean Bellframe"

    def test_current_combat_token_requires_attack_only_when_independently_eligible_and_replays(self):
        from quorune.card_programs.adapters import compile_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.compiler.program_generation import register_generated_programs
        from quorune.fixed_token_production import CREATED_TOKEN_HASTE_FIELD
        from quorune.semantics import SemanticRegistry
        from quorune.temporary_attack_requirement_model import CREATED_TOKEN_COMBAT_ATTACK_FIELD

        original_records = (
            (self.source_name, "Artifact",
             "At the beginning of combat on your turn, create a 2/3 green Badger creature token. "
             "That token attacks this combat if able."),
            (self.haste_name, "Enchantment", "Creatures you control have haste."),
            (self.old_name, "Creature - Elk", ""),
            (self.legacy_name, "Artifact",
             "At the beginning of combat on your turn, create a 1/4 blue Bird creature token. "
             "That token gains haste until end of turn and attacks this combat if able."),
        )
        cards = [
            {"oracle_id": f"d72d39eb-df6f-4852-a5ac-6bd7642c8ee{index}", "name": name,
             "type_line": types, "oracle_text": body, "mana_cost": "{2}", "cmc": 2,
             "power": "1" if "Creature" in types else None,
             "toughness": "2" if "Creature" in types else None,
             "legalities": {"commander": "legal"}, "layout": "normal"}
            for index, (name, types, body) in enumerate(original_records)
        ]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fixture = root / "original-current-combat.json"
            fixture.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": []}), encoding="utf-8")
            path = root / "original-current-combat.sqlite3"
            build_fixture_database(fixture, path)
            with CardDatabase(path) as db:
                registry = load_default_capability_registry()
                for name, version in ((self.source_name, 2), (self.legacy_name, 1), (self.haste_name, None)):
                    record = fixture_card_named(db, name)
                    ir = compile_oracle_card(record, capability_registry=registry, capability_profile=self.profile)
                    self.assertEqual("exact", ir.status, ir.material_residuals)
                    program = compile_card_program(db, record, capability_registry=registry,
                                                   capability_profile=self.profile, trust_level="trusted")
                    runtime = bind_card_program_runtime(program, capability_registry=registry, profile=self.profile)
                    self.assertTrue(runtime["strict_capability_ready"], runtime["blockers"])
                    if version is not None:
                        effect, = (effect for ability in program.abilities for effect in ability.effects
                                   if CREATED_TOKEN_COMBAT_ATTACK_FIELD in effect)
                        self.assertEqual(version, effect[CREATED_TOKEN_COMBAT_ATTACK_FIELD])
                        self.assertEqual(version == 1, CREATED_TOKEN_HASTE_FIELD in effect)
                semantics = SemanticRegistry(include_builtin_packs=False)
                register_generated_programs(
                    db, semantics, tuple(db.iter_cards()), trust_level="provisional",
                    capability_registry=registry, capability_profile=self.profile,
                    promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                    promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
                )
                for with_haste in (False, True):
                    with self.subTest(with_haste=with_haste):
                        self.verify_combat_branch(root, db, semantics, with_haste=with_haste)

    def verify_combat_branch(self, root, db, semantics, *, with_haste):
        from quorune.engine import CommanderEngine, TURN_STEPS
        from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
        from quorune.record import checkpoint_envelope, replay_record
        from quorune.session import CommanderSession, _state_projector

        label = "external-haste" if with_haste else "no-haste"
        initial = ("precombat_main", "main")
        state = GameState(
            game_id="copperwind-" + label,
            config=GameConfig(auto_draw=False, auto_pass_empty_priority=False, semantic_policy="trusted_only"),
            players={seat: PlayerState(seat, seat) for seat in "AB"},
            cards={}, deck_names={}, commander_oracle_ids={}, turn_order=["A", "B"], turn_sequence=12,
            last_normal_turn_player="A", active_player="A", current_turn=TurnEntry("copperwind-twelve", "A", False),
            started=True, phase=initial[0], step=initial[1], phase_index=TURN_STEPS.index(initial),
        )
        engine = CommanderEngine(db, state, semantics)

        fixture_cards = {record.name: record for record in db.iter_cards()}

        def add(name, ref):
            record = fixture_cards[name]
            card = CardInstance(
                object_id=ref + ":physical", ref=ref, oracle_id=record.oracle_id, printed_name=name,
                owner="A", controller="A", zone="battlefield", acquired_control_turn_count=-1,
                zone_timestamp=engine._next_zone_timestamp(), known_to=["A", "B"], revealed_to=["A", "B"],
            )
            state.cards[card.object_id] = card
            state.players["A"].zones["battlefield"].append(card.object_id)
            return card

        source = add(self.source_name, "copperwind-relay")
        old = add(self.old_name, "older-surveyor")
        if with_haste:
            add(self.haste_name, "external-signal")
        self.assertFalse(state.combat.attack_requirements)
        engine._grant_priority("A")
        engine.pump()
        session = CommanderSession(db, engine, _state_projector(db, engine),
                                   initial_checkpoint=checkpoint_envelope(engine.state))

        def advance(until, *, allow_block=False):
            for _ in range(60):
                if until():
                    return
                pending = session.state.pending_decision
                self.assertIsNotNone(pending)
                principal, = session.pending_principals()
                if pending.kind == "priority":
                    command = {"action_id": "pass"}
                elif allow_block and pending.kind == "combat.blockers":
                    command = {"action_id": "block", "blocks": {}}
                else:
                    self.fail(f"Unexpected declaration: {pending.kind}")
                result = session.act(principal, command)
                self.assertTrue(result.ok, result.summary)
            self.fail("The original current-combat witness did not reach its next declaration")

        advance(lambda: session.state.step == "beginning_combat"
                and any(item.source_object_id == source.object_id for item in session.state.stack))
        advance(lambda: session.state.pending_decision.kind == "combat.attackers")
        token, = (card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertEqual({(token.object_id, token.logical_object_id)},
                         {(row.object_id, row.logical_object_id) for row in session.state.combat.attack_requirements})
        self.assertEqual(with_haste, "haste" in engine._combat_keywords(token))

        observer = session.packet("pilot:B", full=True)
        self.assertIsNone(observer["decision"])
        self.assertIn(token.ref, json.dumps(observer))
        self.assertEqual(["pilot:A"], list(session.pending_principals()))
        frozen = authoritative_state_hash(session.state)
        invalid = old if with_haste else token
        attempted = {"action_id": "attack", "attackers": {invalid.ref: "B"}}
        for principal in ("pilot:B", "pilot:A"):
            self.assertFalse(session.act(principal, attempted).ok)
            self.assertEqual(frozen, authoritative_state_hash(session.state))

        eligible = token if with_haste else old
        result = session.act("pilot:A", {"action_id": "attack", "attackers": {eligible.ref: "B"}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual({eligible.object_id: "B"}, dict(session.state.combat.attackers))
        advance(lambda: session.state.phase == "postcombat_main"
                and session.state.pending_decision.kind == "priority", allow_block=True)
        self.assertFalse(session.state.combat.attack_requirements)
        tape = root / ("original-current-combat-" + label)
        session.save(tape, include_review=False)
        replay = replay_record(tape, db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])
        self.assertFalse(json.loads((tape / "semantics.json").read_bytes())["include_builtin_packs"])
