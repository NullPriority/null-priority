"""Independent controlled and defending attack power thresholds on a complete original."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.qualified_attack_model import (
    ATTACK_FACT_PREFIX, ATTACK_RECIPIENT_KIND_FIELD, QUALIFIED_ATTACK_CAPABILITY, qualified_player_defense_condition,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.target_controller_information import occurrence_controller_reference
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card
from native_database_fixture import finish_bound_native_database, native_database_setup


MACCREADY = 'MacCready, Lamplight Mayor'
PROFILE = 'commander_review'
FIXTURES = ROOT / 'tests' / 'fixtures'
ORIGINAL = FIXTURES / 'declared-attacker-equal-stats-cards.json'


class FixedPowerQualifiedAttackTests(unittest.TestCase):
    def test_whole_original_binds_both_attacks_and_rejects_forged_defenders(self):
        registry = load_default_capability_registry()
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'power-attacks.sqlite3'
            build_fixture_database([ORIGINAL], path)
            with CardDatabase(path) as db:
                card = db.lookup(MACCREADY, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=registry, capability_profile=PROFILE)
                self.assertEqual('exact', ir.status, ir.material_residuals)
                offense, defense = ir.faces[0].nodes
                self.assertEqual(('creature.attacks', 'creature.attacks'), (offense.event, defense.event))
                self.assertEqual(card.oracle_text.splitlines(),
                    [card.oracle_text[n.span.start:n.span.end] for n in (offense, defense)])
                self.assertIsNone(offense.target_schema)
                self.assertIsNone(defense.target_schema)
                self.assertIn({'field': ATTACK_FACT_PREFIX + 'power', 'op': 'lte', 'value': 2},
                    offense.event_condition['all'])
                self.assertEqual((['Skulk'], '$event.permanent_object'),
                    (offense.effects[0]['keywords'], offense.effects[0]['card']))
                self.assertEqual(qualified_player_defense_condition(4), defense.event_condition)
                self.assertEqual((
                    {'op': 'lose_life', 'player': occurrence_controller_reference(), 'amount': 2},
                    {'op': 'life', 'player': '$controller', 'delta': 2},
                ), defense.effects)
                ready, semantics = register_card(db, registry, MACCREADY)
                self.assertTrue(ready['strict_capability_ready'], ready['blockers'])
                program, = [p for p in semantics.programs_for_oracle(card.oracle_id)
                    if p.effects and p.effects[0]['op'] == 'lose_life']
                clauses = program.event_condition['all']
                for altered in (
                    [c for c in clauses if c['field'] != ATTACK_RECIPIENT_KIND_FIELD],
                    [{**c, 'value': 'planeswalker'} if c['field'] == ATTACK_RECIPIENT_KIND_FIELD else c for c in clauses],
                    [{**c, 'value': '$source.owner'} if c['field'] == 'defending_player' else c for c in clauses],
                    [{**c, 'value': True} if c['field'] == ATTACK_FACT_PREFIX + 'power' else c for c in clauses],
                ):
                    with self.subTest(altered=altered):
                        raw = bind_semantic_program_runtime(replace(program, event_condition={'all': altered}),
                            capability_registry=registry, profile=PROFILE)
                        self.assertFalse(raw['strict'], raw)
                for old, excluded in (
                    ('attacks you,', 'attacks you or a planeswalker you control,'),
                    ('power 4 or greater', 'toughness 4 or greater'),
                    ('power 2 or less', 'power X or less'),
                ):
                    with self.subTest(excluded=excluded):
                        altered = replace(card, oracle_text=card.oracle_text.replace(old, excluded, 1))
                        self.assertNotEqual('exact', compile_oracle_card(altered,
                            capability_registry=registry, capability_profile=PROFILE).status)


class FixedPowerQualifiedAttackNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((FIXTURES / 'bound-effect-program-cards.json').read_text(encoding='utf-8'))
        base['cards'] = [card for card in base['cards'] if card['name'] == 'Generic Bound Plains']
        base['rulings'] = []
        basic = folder / 'basic.json'
        basic.write_text(json.dumps(base), encoding='utf-8')
        path = folder / 'power-attacks-native.sqlite3'
        build_fixture_database([
            basic, ORIGINAL, FIXTURES / 'targeted-graveyard-exile-cards.json',
            FIXTURES / 'source-attack-alone-cards.json', FIXTURES / 'recipient-control-cards.json',
            FIXTURES / 'announced-x-source-discard-cards.json',
            FIXTURES / 'controller-creature-keyword-absence-cards.json',
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Qualified attacking power', [
            DeckEntry('Sliver Hivelord', 1, 'commander'), DeckEntry('Generic Bound Plains', 30),
        ], ['Sliver Hivelord'])

    def finish_private(self, game, hidden):
        for seat in game.engine.active_seats:
            if seat != hidden.owner:
                self.assertNotIn(hidden.ref, json.dumps(game.packet('pilot:' + seat, full=True)))
        self.replay(game, load=True)

    def test_paid_skulk_uses_declared_power_then_current_blocking_power(self):
        game = self.session(508300201)
        source = self.add(game.engine, MACCREADY, zone='hand')
        eligible = self.add(game.engine, 'Grizzly Bears', ref='skulk-eligible-attacker')
        excluded = self.add(game.engine, 'Hill Giant', ref='skulk-ineligible-attacker')
        big = self.add(game.engine, 'Colossal Dreadmaw', seat='B')
        small = self.add(game.engine, 'Grizzly Bears', seat='B', ref='skulk-small-blocker')
        boost = self.add(game.engine, 'Giant Growth', zone='hand')
        self.add(game.engine, 'Forest')
        hidden = self.add(game.engine, 'Shock', seat='D', zone='hand', ref='skulk-hidden')
        for card in (eligible, excluded):
            card.acquired_control_turn_count = -1
        for card in (source, eligible, excluded, big, small, boost):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={'W': 1, 'B': 1})
        self.cast(game, 'A', source)
        self.assertIsNone(self.resolve(game))

        self.attack(game, [(eligible, 'B'), (excluded, 'C')])
        self.assertEqual(1, self.trigger_count(game, source))
        trigger, = game.state.stack
        self.assertEqual(2, trigger.context[ATTACK_FACT_PREFIX + 'power'])
        self.cast(game, 'A', boost, [eligible.ref])
        self.resolve_top(game)
        self.assertEqual(5, game.engine._numeric_stat(eligible.object_id, 'power'))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertIn('skulk', game.engine._combat_keywords(game.state.cards[eligible.object_id]))
        self.assertNotIn('skulk', game.engine._combat_keywords(game.state.cards[excluded.object_id]))
        self.until(game, lambda state: state.state.pending_decision.kind == 'combat.blockers')
        schema = game.packet('pilot:B', full=True)['decision']['ctx']['legal_blocks']
        self.assertIn(eligible.ref, schema[small.ref])
        self.assertNotIn(eligible.ref, schema.get(big.ref, []))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B', {'action_id': 'block', 'blocks': {big.ref: eligible.ref}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act('pilot:B', {'action_id': 'block', 'blocks': {small.ref: eligible.ref}})
        self.assertTrue(result.ok, result.summary)
        self.finish_private(game, hidden)

    def test_paid_defense_locks_the_player_attack_and_reads_the_attackers_current_or_departure_controller(self):
        for leaves in (False, True):
            with self.subTest(leaves=leaves):
                game = self.session(508300220 + leaves)
                source = self.add(game.engine, MACCREADY, zone='hand')
                eligible = self.add(game.engine, 'Rumbling Baloth', seat='B', ref='defense-eligible')
                low = self.add(game.engine, 'Hill Giant', seat='B', ref='defense-below-power')
                wrong = self.add(game.engine, 'Colossal Dreadmaw', seat='B', ref='defense-wrong-seat')
                planeswalker = self.add(game.engine, 'Jace Beleren')
                planeswalker.counters['loyalty'] = 3
                attacks_walker = self.add(game.engine, 'Rumbling Baloth', seat='B', ref='defense-wrong-kind')
                transfer = self.add(game.engine, 'Act of Treason', seat='C', zone='hand')
                response = self.add(game.engine, 'Unsummon' if leaves else 'Humble', seat='B', zone='hand')
                hidden = self.add(game.engine, 'Shock', seat='D', zone='hand', ref='defense-private')
                self.add(game.engine, 'Vedalken Orrery', ref='defense-source-timing')
                self.add(game.engine, 'Vedalken Orrery', seat='C', ref='defense-transfer-timing')
                self.add(game.engine, 'Mountain', seat='C')
                self.add(game.engine, 'Plains', seat='C', ref='defense-transfer-first')
                self.add(game.engine, 'Plains', seat='C', ref='defense-transfer-second')
                if leaves:
                    self.add(game.engine, 'Island', seat='B')
                else:
                    for index in range(2):
                        self.add(game.engine, 'Plains', seat='B', ref=f'defense-humble-{index}')
                for card in (eligible, low, wrong, attacks_walker):
                    card.acquired_control_turn_count = -1
                for card in (source, eligible, low, wrong, planeswalker, transfer, response):
                    self.assert_closed(game, card)
                scenario.prepare_checkpoint(self, game, actor='A', active='B', mana={'W': 1, 'B': 1})
                self.cast(game, 'A', source)
                self.assertIsNone(self.resolve(game))

                self.until(game, lambda state: state.state.pending_decision.kind == 'combat.attackers')
                command = {'action_id': 'attack', 'attackers': {
                    eligible.ref: 'A', low.ref: 'A', wrong.ref: 'C', attacks_walker.ref: planeswalker.ref,
                }}
                attacked = scenario.accepted_action(self, game.act, 'pilot:B', command)
                trigger, = game.state.stack
                self.assertEqual(source.object_id, trigger.source_object_id)
                self.assertEqual(('A', 'player', eligible.object_id, 4), (
                    trigger.context['defending_player'], trigger.context[ATTACK_RECIPIENT_KIND_FIELD],
                    trigger.context['card_object_id'], trigger.context[ATTACK_FACT_PREFIX + 'power'],
                ))
                self.cast(game, 'C', transfer, [eligible.ref])
                self.resolve_top(game)
                self.assertEqual('C', game.state.cards[eligible.object_id].controller)
                self.cast(game, 'B', response, [eligible.ref])
                self.resolve_top(game)
                if leaves:
                    self.assertEqual('hand', game.state.cards[eligible.object_id].zone)
                else:
                    self.assertEqual(0, game.engine._numeric_stat(eligible.object_id, 'power'))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual((42, 40, 38, 40), tuple(game.state.players[seat].life for seat in 'ABCD'))
                self.finish_private(game, hidden)

    def test_omitting_the_paid_skulk_result_breaks_actual_combat(self):
        from quorune.effect_runtime.objects_stack_and_tokens import HANDLERS

        operation = 'apply_source_characteristics_until_end_of_turn'
        original = HANDLERS[operation]
        removed = []

        def omit_skulk(host, effect, **context):
            if effect.get('keywords') == ['Skulk']:
                removed.append(effect['card'])
                return None
            return original(host, effect, **context)

        with patch.dict(HANDLERS, {operation: omit_skulk}):
            with self.assertRaisesRegex(AssertionError, 'skulk'):
                self.test_paid_skulk_uses_declared_power_then_current_blocking_power()
        self.assertEqual(1, len(removed))

    def test_verified_attack_skulk_and_controller_withdrawals_block_complete_maccready(self):
        from copy import deepcopy

        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        source = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        declarations = read_evidence_document(ROOT / 'platform/capability-evidence-declarations.json')
        known = set(discover_tests(ROOT).values())

        def verified(rows):
            registry = build_verified_capability_registry(rows, declaration_source=declarations, discovered_test_ids=known)
            return registry

        baseline = verified(deepcopy(source))
        names = (MACCREADY, 'Grizzly Bears')
        for name in names:
            ready, _ = register_card(self.db, baseline, name)
            self.assertTrue(ready['strict_capability_ready'], ready['blockers'])
        for cap in (QUALIFIED_ATTACK_CAPABILITY, 'combat.block.skulk', 'resolution.target_controller_information'):
            with self.subTest(withdrawn=cap):
                rows = deepcopy(source)
                next(r for r in rows['capabilities'] if r['id'] == cap).update(
                    status='blocked', blockers=['Exact qualified attack family dependency withdrawn'])
                registry = verified(rows)
                closure = registry.closure((cap,), profile=PROFILE)
                self.assertIn('status:' + cap + ':blocked', closure.blockers)
                self.assertFalse(any('unverified' in blocker for blocker in closure.blockers))
                for name in names:
                    ready, _ = register_card(self.db, registry, name)
                    self.assertEqual(name != MACCREADY, ready['strict_capability_ready'], (name, ready['blockers']))


class SourceAttackMenaceTests(SelectedCatalogFixture, unittest.TestCase):
    name = "Courageous Goblin"
    setUpClass = native_database_setup(
        filename="source-attack-menace.sqlite3", sources=("declared-attacker-equal-stats-cards.json",),
    )

    def setUp(self):
        self.use_selected_catalog()

    def test_power_and_menace_are_one_exact_source_effect(self):
        from quorune.native_rules import native

        card = self.db.lookup(self.name, fuzzy=False)
        self.assertEqual("c107e271-5741-4a84-bfc4-3bc322972d0d", card.oracle_id)
        ir = compile_oracle_card(card, capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        ready, semantics = register_card(self.db, self.registry, self.name)
        self.assertTrue(ready["strict_capability_ready"], ready)
        program, = semantics.programs_for_oracle(card.oracle_id)
        self.assertEqual(("creature.attacks", "battlefield", None),
                         (program.event, program.active_zone, program.target_schema))
        effect, = program.effects
        self.assertEqual(("$source.zone_object", 1, 0, ["Menace"]),
                         (effect["card"], effect["power"], effect["toughness"], list(effect["keywords"])))
        self.assertTrue(native.source_attack_power_stat_is_closed(program.effects))
        for fields in ({"keywords": ["Flying"]}, {"keywords": ["Menace", "Menace"]},
                       {"keywords": []}, {"base_power": 1}, {"card": "$target.0"},
                       {"power": True}, {"set_colors": ["R"]}, {"unknown": None}):
            malformed = ({**effect, **fields},)
            self.assertFalse(native.source_attack_power_stat_is_closed(malformed))
            denied = bind_semantic_program_runtime(
                replace(program, effects=malformed), capability_registry=self.registry, profile=PROFILE,
            )
            self.assertFalse(denied["strict"], denied)
        for old, new in (("attacks while", "attacks after"), ("this creature gets", "another creature gets"),
                         ("gains menace", "gains menace and draws a card")):
            altered = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(altered, capability_registry=self.registry).status)

    def board(self, seed, *, qualifying=True):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.name, zone="hand")
        haste = self.add(game.engine, "Fervor")
        helper = self.add(game.engine, "Rumbling Baloth", seat="A" if qualifying else "C")
        self.add(game.engine, "Centaur Courser")
        self.add(game.engine, "Island", seat="B")
        response = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        for ref in ("left-guard", "right-guard"):
            self.add(game.engine, "Grizzly Bears", seat="B", ref=ref)
        hidden = self.add(game.engine, "Counterspell", seat="D", zone="hand", ref="private-goblin-control")
        scenario.prepare_checkpoint(self, game, source, haste, response, mana={"C": 1, "R": 1})
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.check_bonus(game, source, False)
        return game, game.state.cards[source.object_id], helper, response, hidden

    def check_bonus(self, game, card, active):
        current = game.state.cards[card.object_id]
        self.assertEqual((3 if active else 2, 2), tuple(
            game.engine._numeric_stat(current.object_id, stat) for stat in ("power", "toughness")
        ))
        self.assertEqual(active, "menace" in game.engine._combat_keywords(current))

    def test_removed_qualifier_does_not_cancel_menace_and_only_two_can_block(self):
        game, source, helper, response, hidden = self.board(122481)
        self.attack(game, [(source, "B")])
        self.assertEqual(1, self.trigger_count(game, source))
        self.check_bonus(game, source, False)
        self.cast_for(game, "B", response, [helper.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[helper.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.check_bonus(game, source, True)
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        one = {"action_id": "block", "blocks": {"left-guard": source.ref}}
        both = {"action_id": "block", "blocks": {"left-guard": source.ref, "right-guard": source.ref}}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", one)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", both)
        scenario.accepted_action(self, game.act, "pilot:B", both)
        self.assertEqual(2, len(game.state.combat.blockers[source.object_id]))
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(viewer, full=True)))
        self.replay(game, load=True)

    def test_three_power_and_opponents_four_are_insufficient(self):
        game, source, *_ = self.board(122482, qualifying=False)
        self.attack(game, [(source, "B")])
        self.assertEqual(0, self.trigger_count(game, source))
        self.check_bonus(game, source, False)
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {"left-guard": source.ref}})
        self.replay(game, load=True)

    def test_attack_bonus_expires_and_a_departed_source_is_not_modified(self):
        for index, bounce in enumerate((False, True)):
            with self.subTest(bounce=bounce):
                game, source, _, response, _ = self.board(122483 + index)
                self.attack(game, [(source, "B")])
                self.assertEqual(1, self.trigger_count(game, source))
                if bounce:
                    self.cast_for(game, "B", response, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                self.resolve_top(game)
                if not bounce:
                    self.check_bonus(game, source, True)
                    turn = game.state.turn_sequence
                    self.until(game, lambda s: s.state.turn_sequence > turn)
                    self.assertEqual(37, game.state.players["B"].life)
                self.check_bonus(game, source, False)
                self.replay(game, load=True)

    def test_another_declared_attacker_does_not_trigger_the_source(self):
        game, source, helper, *_ = self.board(122485)
        self.attack(game, [(helper, "B")])
        self.assertEqual(0, self.trigger_count(game, source))
        self.check_bonus(game, source, False)
        self.replay(game, load=True)


class SourceAttackPublicPowerOccurrenceTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.compact_ci_dependencies import read_card_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        original = FIXTURES / "bound-effect-program-cards.json"
        base = read_card_fixture(original)
        body = next(card for card in base["cards"] if card["name"] == "Generic Bound Body")
        cards = [
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012246", "name": "Gale Sentry", "power": "2",
             "toughness": "2", "oracle_text": "When Gale Sentry attacks while you control a creature with power 5 or greater, this creature gets +1/+3 until end of turn."},
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012247", "name": "Cliff Signal", "power": "5",
             "toughness": "3", "oracle_text": ""},
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012248", "name": "Breakwater Strike", "type_line": "Instant",
             "mana_cost": "{0}", "cmc": 0, "power": None, "toughness": None, "colors": ["B"],
             "color_identity": ["B"], "oracle_text": "Destroy target creature."},
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012249", "name": "Slate Favor", "type_line": "Instant",
             "mana_cost": "{0}", "cmc": 0, "power": None, "toughness": None, "colors": ["G"],
             "color_identity": ["G"], "oracle_text": "Target creature gets +4/+4 until end of turn."},
        ]
        fixture = folder / "source-attack-power-original.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        database = folder / "source-attack-power.sqlite3"
        build_fixture_database([original, fixture], database)
        finish_bound_native_database(cls, database, deck_name="Original power attack threshold")

    def _power_attack_game(self, *, borrowed=False):
        game = self.session(122461 + borrowed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Gale Sentry")
        helper = self.add(game.engine, "Cliff Signal", seat="B" if borrowed else "A")
        destroy = self.add(game.engine, "Breakwater Strike", seat="B", zone="hand")
        boost = self.add(game.engine, "Slate Favor", zone="hand")
        source.acquired_control_turn_count = -1
        for card in (source, destroy, boost):
            self.assert_closed(game, card)
        self.prepare(game, mana={"G": 1})
        game.state.players["B"].mana_pool.update({"B": 1})
        self.checkpoint(game)
        return game, source, helper, destroy, boost

    def test_source_attack_power_is_checked_at_declaration_and_not_again(self):
        game, source, helper, destroy, _ = self._power_attack_game()
        self.attack(game, [(source, "C")])
        trigger, = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual([], trigger.targets)
        self.cast(game, "B", destroy, [helper.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[helper.object_id].zone)
        self.assertIn(trigger.ref, [item.ref for item in game.state.stack])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((3, 5), tuple(game.engine._numeric_stat(source.object_id, name) for name in ("power", "toughness")))
        self.replay(game, load=True)

    def test_opponent_and_late_qualifiers_do_not_create_a_source_attack_trigger(self):
        game, source, _, _, boost = self._power_attack_game(borrowed=True)
        self.attack(game, [(source, "C")])
        self.assertEqual(0, self.trigger_count(game, source), "A foreign high-power creature wrongly qualified the original attack")
        self.cast(game, "A", boost, [source.ref])
        self.resolve_top(game)
        self.assertEqual(6, game.engine._numeric_stat(source.object_id, "power"))
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_source_attack_occurrence_denies_intervening_or_unscoped_payload(self):
        from quorune.rules.qualified_attacks import SOURCE_ATTACK_POWER_STATS_CAPABILITY

        source = self.db.lookup("Gale Sentry", fuzzy=False)
        admitted, semantics = register_card(self.db, self.registry, source.name)
        self.assertTrue(admitted["strict_capability_ready"], admitted)
        program, = semantics.programs_for_oracle(source.oracle_id)
        self.assertIn(SOURCE_ATTACK_POWER_STATS_CAPABILITY, program.capability_dependencies)
        for altered in (replace(program, coverage=(*program.coverage, "intervening_condition")),
                        replace(program, event_condition={"field": "card", "op": "eq", "value": "$source.ref"}),
                        replace(program, effects=({**program.effects[0], "card": "$target.0"},))):
            binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(binding["strict"], binding)

    def test_source_attack_foreign_qualification_mutation_is_killed(self):
        from quorune.native_rules import native

        self.test_opponent_and_late_qualifiers_do_not_create_a_source_attack_trigger()
        original = native.parse_source_attack_power_stats

        def remove_power_minimum(text):
            plan = original(text)
            if plan is None:
                return None
            source, result, _, power, toughness = plan
            return source, result, 0, power, toughness

        with patch.object(native, "parse_source_attack_power_stats", side_effect=remove_power_minimum):
            with self.assertRaisesRegex(AssertionError, "wrongly qualified the original attack"):
                self.test_opponent_and_late_qualifiers_do_not_create_a_source_attack_trigger()
