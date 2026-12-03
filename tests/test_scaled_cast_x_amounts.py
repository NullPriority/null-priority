from __future__ import annotations

"""Bounded scalar multiples of announced X: CR 107.3, 608.2c, 707.10."""

import unittest
from types import SimpleNamespace

from quorune.oracle_ir import compile_oracle_card
from quorune.query_effect_amount_model import CastXAmountSpec, PublicQueryAmountError
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.query_effect_amounts import resolve_cast_x_amount
from test_declared_effect_amounts import generic_spell


class ScaledCastXCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def test_scaled_results_use_one_announced_x_without_changing_fixed_siblings(self):
        for text, coefficients in (
            ('You gain twice X life.', [2]),
            ('You gain three times X life.', [3]),
            ('Each opponent loses two times X life. You gain life equal to the life lost this way.', [2]),
            ('You gain twice X life and draw X cards.', [2, 1]),
            ('Target creature gets -X/-X until end of turn. You gain twice X life.', [-1, -1, 2]),
        ):
            with self.subTest(text=text):
                ir = compile_oracle_card(generic_spell(text), capability_registry=self.registry)
                self.assertEqual('exact', ir.status, ir.material_residuals)
                def amounts(value):
                    if isinstance(value, dict):
                        if value.get('kind') == 'cast_x_effect_amount':
                            return [value['coefficient']]
                        return [n for child in value.values() for n in amounts(child)]
                    if isinstance(value, (tuple, list)):
                        return [n for child in value for n in amounts(child)]
                    return []
                self.assertEqual(coefficients, amounts(ir.faces[0].nodes[0].effects))

    def test_unowned_arithmetic_target_counts_and_public_definitions_stay_residual(self):
        for text in (
            'Draw X plus two cards.',
            'You gain four times X life.',
            'Destroy twice X target creatures.',
            'You gain twice X life. Rewrite history.',
            'You gain twice X life, where X is the number of creatures you control.',
        ):
            with self.subTest(text=text):
                self.assertNotEqual('exact', compile_oracle_card(
                    generic_spell(text), capability_registry=self.registry).status)

    def test_versions_keep_legacy_encoding_and_reject_malformed_coefficients(self):
        old = {'kind': 'cast_x_effect_amount', 'schema_version': 1, 'coefficient': 1}
        self.assertEqual(old, CastXAmountSpec().to_dict())
        self.assertEqual(old, CastXAmountSpec.from_dict(old).to_dict())
        for coefficient in (-3, -2, 2, 3):
            spec = CastXAmountSpec(coefficient=coefficient, schema_version=2)
            self.assertEqual(spec, CastXAmountSpec.from_dict(spec.to_dict()))
            for x in (0, 3):
                self.assertEqual(coefficient*x, resolve_cast_x_amount(spec.to_dict(), SimpleNamespace(x_value=x)))
        for version, coefficient in ((1, 2), (2, 1), (2, 0), (2, 4), (2, True), (2, 2.0), (True, 2), (3, 2)):
            with self.subTest(version=version, coefficient=coefficient), self.assertRaises(PublicQueryAmountError):
                CastXAmountSpec.from_dict({**old, 'schema_version': version, 'coefficient': coefficient})
        with self.assertRaises(PublicQueryAmountError):
            CastXAmountSpec.from_dict({**old, 'binding_id': 'x'})

    def test_scaled_owner_withdrawal_and_stripped_dependency_fail_closed(self):
        import json
        from common import ROOT
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests
        from quorune.query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY, cast_x_runtime_dependencies
        raw = json.loads((ROOT/'quorune/rules/capability-registry.json').read_text(encoding="utf-8"))
        next(c for c in raw['capabilities'] if c['id'] == DECLARED_AMOUNT_CAPABILITY).update(
            status='blocked', blockers=['Declared amount authority withdrawn'])
        registry = CapabilityRegistry(raw)
        index = build_index(registry_value=raw,
            declaration_source=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json'),
            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        self.assertNotEqual('exact', compile_oracle_card(generic_spell('You gain twice X life.'),
            capability_registry=registry).status)
        self.assertEqual('exact', compile_oracle_card(generic_spell('You gain 6 life.'),
            capability_registry=registry).status)
        effect = {'op': 'life', 'delta': CastXAmountSpec(coefficient=2, schema_version=2).to_dict()}
        self.assertEqual((DECLARED_AMOUNT_CAPABILITY,), cast_x_runtime_dependencies(effect))

    def test_scaled_multiplication_omission_mutant_is_killed(self):
        import inspect
        import quorune.semantic_runtime.query_effect_amounts as owner
        source = inspect.getsource(owner.resolve_cast_x_amount)
        self.assertEqual(1, source.count('return spec.coefficient * amount'))
        namespace = dict(vars(owner))
        exec(compile(source.replace('return spec.coefficient * amount', 'return amount'),
            '<omitted-scaled-x-multiplication>', 'exec'), namespace)
        spec = CastXAmountSpec(coefficient=2, schema_version=2).to_dict()
        with self.assertRaises(AssertionError):
            self.assertEqual(6, namespace['resolve_cast_x_amount'](spec, SimpleNamespace(x_value=3)))


import json
from pathlib import Path
import tempfile
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database


class ScaledCastXNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name)/'scaled-cast-x.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/scaled-cast-x-cards.json'], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Scaled X', [DeckEntry('Isamaru, Hound of Konda', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 14)], ['Isamaru, Hound of Konda'])

    def reject(self, s, seat, command):
        before = authoritative_state_hash(s.state)
        result = s.act('pilot:'+seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(s.state))

    def cast_x(self, s, spell, x, targets=()):
        self.priority(s, 'A')
        command = {'action_id': 'cast:'+spell.ref, 'x': x, 'targets': list(targets), 'pay': 'auto'}
        self.reject(s, 'B', command)
        result = s.act('pilot:A', command)
        self.assertTrue(result.ok, result.summary)

    def test_actual_debt_zero_and_positive_x_use_original_cost_and_aggregate_loss(self):
        for x in (0, 3):
            with self.subTest(x=x):
                s = self.session(119700610+x)
                spell = self.add(s.engine, 'Debt to the Deathless', zone='hand')
                pride = self.add(s.engine, "Ajani's Pridemate")
                private = self.add(s.engine, 'Counterspell', seat='C', zone='hand')
                self.assert_closed(s, spell)
                self.prepare(s, mana={'W': 2, 'B': 2, 'C': 3})
                self.checkpoint(s)
                self.reject(s, 'A', {'action_id': 'cast:'+spell.ref, 'x': -1, 'pay': 'auto'})
                self.cast_x(s, spell, x)
                self.assertEqual(3-x, sum(s.state.players['A'].mana_pool.values()))
                s = self.replay(s, load=True)
                self.assertIsNone(self.resolve(s))
                self.assertEqual((40+6*x, 40-2*x, 40-2*x, 40-2*x),
                    tuple(s.state.players[p].life for p in 'ABCD'))
                self.assertEqual(int(x>0), s.state.cards[pride.object_id].counters.get('+1/+1', 0))
                for viewer in 'ABD':
                    self.assertNotIn(private.ref, json.dumps(s.packet('pilot:'+viewer, full=True)))
                self.replay(s, load=True)

    def test_actual_copied_debt_keeps_x_and_uses_its_own_controller(self):
        s = self.session(119700620)
        spell = self.add(s.engine, 'Debt to the Deathless', zone='hand')
        copy = self.add(s.engine, 'Reverberate', seat='B', zone='hand')
        s.state.players['B'].mana_pool.update({'R': 2})
        self.assert_closed(s, spell)
        self.assert_closed(s, copy)
        self.prepare(s, mana={'W': 2, 'B': 2, 'C': 3})
        self.checkpoint(s)
        self.cast_x(s, spell, 3)
        self.cast(s, 'B', copy, [s.state.stack[-1].ref])
        self.resolve_top(s)
        self.assertEqual(('spell_copy', 3, 'B'),
            (s.state.stack[-1].kind, s.state.stack[-1].x_value, s.state.stack[-1].controller))
        s = self.replay(s, load=True)
        self.resolve_top(s)
        self.assertEqual((34, 58, 34, 34), tuple(s.state.players[p].life for p in 'ABCD'))
        self.assertIsNone(self.resolve(s))
        self.assertEqual((52, 52, 28, 28), tuple(s.state.players[p].life for p in 'ABCD'))
        self.replay(s, load=True)

    def test_actual_procrastinate_keeps_one_target_and_places_scaled_stun_after_tap(self):
        for x in (0, 3):
            with self.subTest(x=x):
                s = self.session(119700630+x)
                spell = self.add(s.engine, 'Procrastinate', zone='hand')
                target = self.add(s.engine, 'Stone Golem', seat='B')
                self.assert_closed(s, spell)
                self.prepare(s, mana={'U': 1, 'C': 3})
                self.checkpoint(s)
                self.reject(s, 'A', {'action_id': 'cast:'+spell.ref, 'x': x, 'targets': [], 'pay': 'auto'})
                self.cast_x(s, spell, x, [target.ref])
                self.assertEqual(3-x, sum(s.state.players['A'].mana_pool.values()))
                s = self.replay(s, load=True)
                self.assertIsNone(self.resolve(s))
                current = s.state.cards[target.object_id]
                self.assertTrue(current.tapped)
                self.assertEqual(2*x, current.counters.get('stun', 0))
                self.replay(s, load=True)


class AnnouncedCreatureShrinkAndRadTests(InheritedNativeFixture, unittest.TestCase):
    """CR 107.3, 601.2b, 608.2c, 611.2c, 704.4, 704.5f, and 728."""

    NAME = "Calibration Cascade"
    ORACLE_ID = "00000000-0000-4000-8000-000000442581"
    COST = "{X}{1}{B}"
    SHRINK = "Each creature gets three times -X/-X until end of turn."
    RAD = "Each player gets X rad counters."
    TEXT = f"{SHRINK} {RAD}"
    PROFILE = "commander_review"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        folder = Path(cls.temporary.name)
        fixture = folder / "cascade-cards.json"
        common = {"layout": "normal", "legalities": {"commander": "legal"}}
        cards = [
            {"name": cls.NAME, "oracle_id": cls.ORACLE_ID, "type_line": "Sorcery",
             "oracle_text": cls.TEXT, "mana_cost": cls.COST, "cmc": 2,
             "colors": ["B"], "color_identity": ["B"]},
            {"name": "Copper Marker", "oracle_id": "00000000-0000-4000-8000-000000442582",
             "type_line": "Creature - Construct", "power": "5", "toughness": "5",
             "mana_cost": "{1}", "cmc": 1},
            {"name": "Marble Marker", "oracle_id": "00000000-0000-4000-8000-000000442583",
             "type_line": "Creature - Construct", "power": "8", "toughness": "8",
             "mana_cost": "{1}", "cmc": 1},
            {"name": "Evening Marker", "oracle_id": "00000000-0000-4000-8000-000000442584",
             "type_line": "Creature - Construct", "power": "8", "toughness": "8",
             "mana_cost": "{1}", "cmc": 1, "oracle_text": "Flash", "keywords": ["Flash"]},
            {"name": "Brass Calibration Relay", "oracle_id": "00000000-0000-4000-8000-000000442585",
             "type_line": "Artifact Creature - Construct", "power": "1", "toughness": "1",
             "mana_cost": "{3}", "cmc": 3, "oracle_text": "Cascade", "keywords": ["Cascade"]},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [common | card for card in cards],
                                      "rulings": []}), encoding="utf-8")
        path = folder / "cascade.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Cascade witnesses", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def compile_text(self, text, *, cost=COST):
        from dataclasses import replace

        card = replace(generic_spell(text, mana_cost=cost), name=self.NAME, oracle_id=self.ORACLE_ID,
                       colors=("B",), color_identity=("B",), mana_value=2.0)
        return compile_oracle_card(card, capability_registry=self.registry, capability_profile=self.PROFILE)

    def test_both_results_share_announced_x_with_distinct_signed_coefficients(self):
        from quorune.rad_counter_model import RAD_CAPABILITY, RAD_PRODUCER_FIELD, RAD_TRIGGER_VERSION

        ir = self.compile_text(self.TEXT)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(self.TEXT, self.TEXT[node.span.start:node.span.end])
        self.assertIsNone(node.target_schema)
        shrink, rad = node.effects
        self.assertEqual("modify_all_matching_permanents_until_end_of_turn", shrink["op"])
        penalty = CastXAmountSpec(coefficient=-3, schema_version=2).to_dict()
        self.assertEqual((penalty, penalty), (shrink["power"], shrink["toughness"]))
        self.assertEqual(("place_player_counters", "each-player", "rad"),
                         (rad["op"], rad["subjects"], rad["counter"]))
        self.assertEqual(CastXAmountSpec().to_dict(), rad["amount"])
        self.assertEqual(RAD_TRIGGER_VERSION, rad[RAD_PRODUCER_FIELD])
        self.assertIn(RAD_CAPABILITY, node.capability_dependencies)

    def test_unpaid_amount_and_unowned_trailing_clause_stay_material(self):
        for text, cost in (
            (self.TEXT, "{2}{B}"),
            (self.TEXT + " Each player trades their turn.", self.COST),
        ):
            with self.subTest(text=text, cost=cost):
                self.assertNotEqual("exact", self.compile_text(text, cost=cost).status)

    def test_announced_rad_preflight_rejects_unsealed_values_and_noncanonical_pairs(self):
        from quorune.rad_counter_model import RAD_PRODUCER_FIELD, prepare_announced_rad_sweep

        ir = self.compile_text(self.TEXT)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        shrink, rad = ir.faces[0].nodes[0].effects
        effects = [shrink, rad]
        for amount in (None, True, False, -1, 2.0):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                prepare_announced_rad_sweep(SimpleNamespace(kind="spell", x_value=amount), effects)
        item = SimpleNamespace(kind="spell", x_value=0)
        self.assertEqual([], list(prepare_announced_rad_sweep(item, effects)))
        item = SimpleNamespace(kind="spell_copy", x_value=2)
        self.assertEqual(effects, list(prepare_announced_rad_sweep(item, effects)))
        for malformed in (
            [rad],
            [rad, shrink],
            [shrink, rad, {"op": "draw", "count": 1, "player": "$controller"}],
            [shrink, {**rad, "subjects": "each-opponent"}],
            [shrink, {**rad, RAD_PRODUCER_FIELD: True}],
        ):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                prepare_announced_rad_sweep(item, malformed)
        with self.assertRaises(ValueError):
            prepare_announced_rad_sweep(SimpleNamespace(kind="activated_ability", x_value=2), effects)

    def test_positive_x_uses_resolution_creatures_and_adds_rad_before_lethal_sba(self):
        game = self.session(728258101)
        spell = self.add(game.engine, self.NAME, zone="hand")
        copper = self.add(game.engine, "Copper Marker", seat="B")
        marble = self.add(game.engine, "Marble Marker", seat="C")
        evening = self.add(game.engine, "Evening Marker", seat="D", zone="hand")
        land = self.add(game.engine, "Generic Bound Plains", seat="D", ref="cascade-control-land")
        self.assert_closed(game, spell)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"B": 1, "C": 3})
        game.state.players["D"].mana_pool["C"] = 1
        self.checkpoint(game)
        action_id = f"cast:{spell.ref}"
        rejected_baseline = authoritative_state_hash(game.state)
        for fields in ({}, {"x": True}, {"x": -1}, {"x": 3}):
            with self.subTest(rejected=fields):
                rejected = game.act("pilot:A", {"action_id": action_id, "pay": "auto", **fields})
                self.assertFalse(rejected.ok)
                self.assertEqual(rejected_baseline, authoritative_state_hash(game.state))
        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn(action_id, {action["id"] for action in offered})
        result = game.act("pilot:A", {"action_id": action_id, "x": 2, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, game.state.stack[-1].x_value)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.cast(game, "D", evening, [])
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[evening.object_id].zone)
        self.assertEqual((0, 0, 0, 0), self.rad_counts(game))
        self.assertIsNone(self.resolve(game))

        self.assertEqual((2, 2, 2, 2), self.rad_counts(game))
        self.assertEqual("graveyard", game.state.cards[copper.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        for survivor in (marble, evening):
            self.assertEqual("battlefield", game.state.cards[survivor.object_id].zone)
            self.assertEqual((2, 2), self.stats(game, survivor))
        events = game.state.events
        placements = [event for event in events if event.code == "counter.add" and event.details.get("counter") == "rad"]
        self.assertEqual(set("ABCD"), {event.details["player"] for event in placements})
        self.assertEqual([2, 2, 2, 2], [event.details["placed"] for event in placements])
        death, = (event for event in events
                  if event.code == "state.creatures_died" and copper.object_id in event.changed_objects)
        self.assertIn(copper.ref, death.details["put_in_graveyard"])
        self.assertLess(max(event.event_id for event in placements), death.event_id)
        self.replay(game, load=True)

    def test_zero_x_consumes_only_fixed_cost_and_emits_no_rad_placement(self):
        game = self.session(728258102)
        spell = self.add(game.engine, self.NAME, zone="hand")
        copper = self.add(game.engine, "Copper Marker", seat="B")
        self.assert_closed(game, spell)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"B": 1, "C": 1})
        self.checkpoint(game)
        result = game.act("pilot:A", {"action_id": f"cast:{spell.ref}", "x": 0, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual((5, 5), self.stats(game, copper))
        self.assertEqual((0, 0, 0, 0), self.rad_counts(game))
        self.assertFalse(any(event.code == "counter.add" and event.details.get("counter") == "rad"
                             for event in game.state.events))
        self.replay(game, load=True)

    def test_cascade_alternate_price_forces_zero_without_a_declared_amount(self):
        game = self.session(728258103)
        relay = self.add(game.engine, "Brass Calibration Relay", zone="hand")
        spell = self.add(game.engine, self.NAME, zone="library")
        copper = self.add(game.engine, "Copper Marker", seat="B")
        game.engine.move_card(spell.object_id, "library", position="top", log=False)
        self.assert_closed(game, spell)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 4})
        self.checkpoint(game)
        self.cast(game, "A", relay)
        pending = self.resolve(game)
        self.assertEqual(("selection.exile_cast", ["A"]), (pending.kind, pending.actors))
        result = game.act("pilot:A", {"action_id": "cast"})
        self.assertTrue(result.ok, result.summary)
        cast = game.state.stack[-1]
        self.assertEqual((spell.object_id, "without_mana_cost"),
                         (cast.card_object_id, cast.context["cost_option"]))
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual((5, 5), self.stats(game, copper))
        self.assertEqual((0, 0, 0, 0), self.rad_counts(game))
        self.assertFalse(any(event.code == "counter.add" and event.details.get("counter") == "rad"
                             for event in game.state.events))
        self.replay(game, load=True)

    @staticmethod
    def rad_counts(game):
        return tuple(game.state.players[seat].counters.get("rad", 0) for seat in "ABCD")

    @staticmethod
    def stats(game, card):
        return tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))
