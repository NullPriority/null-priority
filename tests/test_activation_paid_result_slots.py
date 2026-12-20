"""A sealed paid creature fact feeds only represented fixed result slots."""
from quorune.rules.capabilities import read_capability_registry_document
import unittest
from pathlib import Path
import json
import tempfile
from unittest.mock import patch

from common import ROOT
import test_activation_paid_sacrifice_stats as paid_actions
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardRecord, CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.card_programs.adapters import _compile_best_available_card_program_from_ir
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.scalar_effect_amount_model import ScalarAmountOrigin, scalar_amount_specs
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database


class ActivationPaidResultSlotCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.registry = load_default_capability_registry()

    def card(self, body):
        return CardRecord(oracle_id='fixture:activation-paid-slots', name='Paid Slot Witness',
            mana_cost='{2}', mana_value=2, type_line='Artifact',
            oracle_text='{T}, Sacrifice a creature: ' + body, power=None, toughness=None,
            loyalty=None, defense=None, colors=(), color_identity=(), keywords=(),
            produced_mana=(), layout='normal', released_at=None,
            legalities={'commander': 'legal'}, faces=(), raw={})

    def compile(self, body):
        return compile_oracle_card(self.card(body), capability_registry=self.registry,
            capability_profile='commander_review')

    def test_closed_paid_result_slots_keep_one_fixed_price_and_each_primitive_owner(self):
        bodies = (
            "Draw cards equal to the sacrificed creature's power.",
            "Create X 2/2 black Zombie creature tokens, where X is the sacrificed creature's power.",
            "Create an X/X blue Zombie creature token, where X is the sacrificed creature's toughness.",
            "Put a number of +1/+1 counters on this artifact equal to the sacrificed creature's toughness.",
            "Paid Slot Witness gets +X/+0 until end of turn, where X is the sacrificed creature's power.",
            "This artifact deals damage equal to the sacrificed creature's power to any target.",
            "Target player mills cards equal to the sacrificed creature's power.",
            "You gain life equal to the sacrificed creature's toughness. Draw a card.",
            "Draw cards equal to the sacrificed creature's power, then discard three cards.",
            "You gain X life and put X +1/+1 counters on target creature you control, where X is the sacrificed creature's power.",
        )
        class NoRulings:
            def rulings(self, card): return ()
        for body in bodies:
            with self.subTest(body=body):
                card = self.card(body); ir = self.compile(body)
                self.assertEqual('exact', ir.status, ir.material_residuals)
                program = _compile_best_available_card_program_from_ir(NoRulings(), card, ir,
                    semantic_registry=SemanticRegistry(), capability_registry=self.registry,
                    capability_profile='commander_review')
                result = bind_card_program_runtime(program, capability_registry=self.registry,
                    profile='commander_review')
                self.assertTrue(result['strict_capability_ready'], result['blockers'])
                specs = scalar_amount_specs([a.effects for a in program.abilities])
                self.assertTrue(specs)
                self.assertTrue(all(s.origin is ScalarAmountOrigin.PAID_ACTIVATION_CREATURE for s in specs))

    def test_variable_target_domains_mana_and_unconsumed_siblings_stay_material(self):
        for body in (
            "Destroy target creature with toughness less than the sacrificed creature's toughness.",
            "Add an amount of {B} equal to the sacrificed creature's power.",
            "Draw cards equal to the sacrificed creature's power. Invent an unknown result.",
            "Create X 2/2 black Zombie creature tokens, where X is the sacrificed creature's power. Then secretly change an opponent's hand.",
        ):
            with self.subTest(body=body):
                self.assertNotEqual('exact', self.compile(body).status)

    def test_paid_quantity_cannot_replace_its_actual_token_result_owner(self):
        import json
        from copy import deepcopy
        from quorune.rules.capabilities import CapabilityRegistry
        body = "Create X 2/2 black Zombie creature tokens, where X is the sacrificed creature's power."
        ir = self.compile(body)
        self.assertEqual('exact', ir.status)
        node, = ir.faces[0].nodes
        owners = [c for c in node.capability_dependencies if c.startswith('token.creation.')]
        self.assertTrue(owners)
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        for owner in owners:
            changed = deepcopy(raw)
            next(r for r in changed['capabilities'] if r['id'] == owner).update(
                status='blocked', blockers=['Withheld actual token result owner'])
            blocked = compile_oracle_card(self.card(body), capability_registry=CapabilityRegistry(changed),
                capability_profile='commander_review')
            self.assertNotEqual('exact', blocked.status)


class ActivationPaidResultSlotNativeTests(InheritedNativeFixture, unittest.TestCase):
    reject = paid_actions.ActivationPaidSacrificeStatNativeTests.reject
    finish = paid_actions.ActivationPaidSacrificeStatNativeTests.finish

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'paid-slots.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/activation-paid-result-slot-cards.json'], path)
        cls.db = CardDatabase(path); cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Paid result slots',
            [DeckEntry('Generic Bound Commander', 1, 'commander'), DeckEntry('Generic Bound Plains', 30)],
            ['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls): cls.db.close(); cls.temporary.cleanup()

    def scene(self, name, *, zero_power=False):
        s = self.session(602300 + len(name))
        source = self.add(s.engine, name)
        self.add(s.engine, 'Vedalken Orrery')
        if name == 'Scourge of Skola Vale': source.counters['+1/+1'] = 2
        body = self.add(s.engine, 'Spined Wurm', ref='paid-slot-body')
        # Current battlefield stats deliberately differ from the graveyard
        # base and distinguish power from toughness without copying counters.
        body.counters['+1/+1'] = 1
        if zero_power:
            body = self.add(s.engine, 'Darksteel Myr', ref='paid-zero-body')
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand')
        bounce = self.add(s.engine, 'Boomerang', seat='B', zone='hand')
        copy = self.add(s.engine, 'Cackling Counterpart', zone='hand')
        self.assert_closed(s, source)
        s.state.config.semantic_policy = 'trusted_only'
        s.engine.permissions.invalidate_current(); s.state.pending_decision = None
        s.state.started = True; s.state.active_player = 'A'
        s.state.phase = 'precombat_main'; s.state.step = 'main'; s.state.phase_index = 3
        s.state.players['A'].mana_pool.update({'C': 30, **{c: 8 for c in 'WUBRG'}})
        s.state.players['B'].mana_pool['U'] = 4
        source.acquired_control_turn_count = body.acquired_control_turn_count = -1
        s.engine._grant_priority('A'); s.engine.pump(); self.checkpoint(s)
        return s, source, body, private, bounce, copy

    def activate(self, s, source, body, *, targets=()):
        self.priority(s, 'A')
        current = s.state.cards[source.object_id]
        ability = next(a for a in s.engine._activated_abilities(current)
            if a.choices and a.choices[0].fixed_zone_change_cost() is not None
            and a.choices[0].fixed_zone_change_cost().operation == 'sacrifice_one')
        action_id = 'activate:' + current.ref + ':' + ability.ability_id
        actions = s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        self.assertTrue(any(a['id'] == action_id for a in actions))
        command = {'action_id': action_id, 'cost_objects': [body.ref], 'targets': list(targets), 'pay': 'auto'}
        self.reject(s, 'D', command)
        accepted = s.act('pilot:A', command); self.assertTrue(accepted.ok, accepted.summary)

    def test_actual_token_results_keep_quantity_and_characteristics_in_their_own_slots(self):
        for name, count, stats in (('Ghoulcaller Gisa', 6, (2, 2)),
                ('Korozda Guildmage', 5, (1, 1)), ('Geralf, Visionary Stitcher', 1, (5, 5))):
            with self.subTest(name=name):
                s, source, body, private, bounce, copy = self.scene(name)
                self.activate(s, source, body); s = self.replay(s, load=True)
                self.assertIsNone(self.resolve(s))
                tokens = [c for c in s.state.cards.values() if c.is_token and c.zone == 'battlefield']
                self.assertEqual(count, len(tokens))
                self.assertTrue(all(tuple(s.engine._numeric_stat(c.object_id, k)
                    for k in ('power', 'toughness')) == stats for c in tokens))
                if name == 'Geralf, Visionary Stitcher':
                    self.assertIn('flying', s.engine._combat_keywords(tokens[0]))
                self.finish(s, private)

    def test_actual_source_counter_and_modifier_results_do_not_follow_a_new_source_incarnation(self):
        for name in ('Scourge of Skola Vale', 'Dina, Soul Steeper'):
            for departed in (False, True):
                with self.subTest(name=name, departed=departed):
                    s, source, body, private, bounce, copy = self.scene(name)
                    self.activate(s, source, body)
                    if departed:
                        self.cast(s, 'B', bounce, [source.ref]); self.resolve_top(s)
                        self.cast(s, 'A', source); self.resolve_top(s)
                    s = self.replay(s, load=True); self.assertIsNone(self.resolve(s))
                    if name == 'Scourge of Skola Vale':
                        self.assertEqual(2 if departed else 7, s.state.cards[source.object_id].counters.get('+1/+1', 0))
                    else:
                        self.assertEqual(1 if departed else 7, s.engine._numeric_stat(source.object_id, 'power'))
                    self.finish(s, private)

    def test_actual_paid_damage_keeps_target_legality_and_lifelink_dealt_amount(self):
        for name in ('Bloodshot Cyclops', 'Brion Stoutarm'):
            with self.subTest(name=name):
                s, source, body, private, bounce, copy = self.scene(name)
                self.activate(s, source, body, targets=['B'])
                self.cast(s, 'B', bounce, [source.ref]); self.resolve_top(s)
                s = self.replay(s, load=True); self.assertIsNone(self.resolve(s))
                self.assertEqual(34, s.state.players['B'].life)
                self.assertEqual(46 if name == 'Brion Stoutarm' else 40, s.state.players['A'].life)
                self.finish(s, private)

    def test_actual_mill_reads_paid_power_and_zero_still_pays_without_milling(self):
        for zero in (False, True):
            with self.subTest(zero=zero):
                self.paid_mill(zero)

    def paid_mill(self, zero):
        s, source, body, private, bounce, copy = self.scene('Altar of Dementia', zero_power=zero)
        library = len(s.state.players['B'].zones['library'])
        self.activate(s, source, body, targets=['B'])
        s = self.replay(s, load=True); self.assertIsNone(self.resolve(s))
        self.assertEqual(library - (0 if zero else 6), len(s.state.players['B'].zones['library']))
        self.assertEqual('graveyard', s.state.cards[body.object_id].zone)
        self.finish(s, private)

    def test_wrong_paid_stat_is_killed_by_actual_mill_consequences(self):
        from quorune.activation_paid_characteristic_model import resolve_activation_paid_creature_stat
        def wrong_stat(item, characteristic):
            return resolve_activation_paid_creature_stat(item, 'toughness')
        with patch('quorune.activation_paid_characteristic_model.resolve_activation_paid_creature_stat', wrong_stat):
            with self.assertRaises(AssertionError): self.paid_mill(False)

    def test_zero_power_still_pays_but_does_not_create_any_token(self):
        s, source, body, private, bounce, copy = self.scene('Ghoulcaller Gisa', zero_power=True)
        self.activate(s, source, body)
        s = self.replay(s, load=True); self.assertIsNone(self.resolve(s))
        self.assertFalse(any(c.is_token and c.zone == 'battlefield' for c in s.state.cards.values()))
        self.assertEqual('graveyard', s.state.cards[body.object_id].zone)
        self.finish(s, private)

    def test_actual_ordered_life_draw_and_draw_discard_keep_all_consequences_private(self):
        for name in ('Bushmeat Poacher', 'Greater Good'):
            with self.subTest(name=name):
                s, source, body, private, bounce, copy = self.scene(name)
                hand = len(s.state.players['A'].zones['hand'])
                self.activate(s, source, body)
                s = self.replay(s, load=True); decision = self.resolve(s)
                if name == 'Greater Good':
                    self.assertIsNotNone(decision)
                    self.assertEqual(hand + 6, len(s.state.players['A'].zones['hand']))
                    refs = [s.state.cards[c].ref for c in s.state.players['A'].zones['hand'][:3]]
                    command = {'action_id': 'choose', 'cards': refs}
                    self.reject(s, 'C', command)
                    result = s.act('pilot:A', command); self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual(hand + 3, len(s.state.players['A'].zones['hand']))
                else:
                    self.assertIsNone(decision)
                    self.assertEqual((45, hand + 1), (s.state.players['A'].life, len(s.state.players['A'].zones['hand'])))
                self.finish(s, private)

    def test_actual_dina_mixed_results_use_one_paid_value_and_illegal_target_does_not_refund(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                s, source, body, private, bounce, copy = self.scene('Dina, Essence Brewer')
                # This trigger draws for the paid sacrifice, independently of
                # the resolving life/counter instructions on the activation.
                self.activate(s, source, body, targets=[source.ref])
                if blink:
                    self.cast(s, 'B', bounce, [source.ref]); self.resolve_top(s)
                    self.cast(s, 'A', source); self.resolve_top(s)
                s = self.replay(s, load=True); self.assertIsNone(self.resolve(s))
                self.assertEqual(40 if blink else 46, s.state.players['A'].life)
                self.assertEqual(0 if blink else 6, s.state.cards[source.object_id].counters.get('+1/+1', 0))
                self.assertEqual('graveyard', s.state.cards[body.object_id].zone)
                self.finish(s, private)

    def test_actual_life_chisel_is_phase_gated_and_resolves_paid_toughness_during_upkeep(self):
        from quorune.model import TurnEntry
        s, source, body, private, bounce, copy = self.scene('Life Chisel')
        ability = next(a for a in s.engine._activated_abilities(source) if a.choices)
        command = {'action_id': 'activate:' + source.ref + ':' + ability.ability_id,
            'cost_objects': [body.ref], 'targets': [], 'pay': 'auto'}
        actions = s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(a['id'] == command['action_id'] for a in actions))
        self.reject(s, 'A', command)
        s.engine._begin_turn(TurnEntry(turn_id='chisel-upkeep-' + str(s.state.turn_sequence + 1),
            player='A', created_sequence=s.state.turn_sequence))
        s.engine.permissions.invalidate_current(); s.state.pending_decision = None
        s.engine.pump(); self.checkpoint(s)
        self.activate(s, source, body)
        s = self.replay(s, load=True); self.assertIsNone(self.resolve(s))
        self.assertEqual(45, s.state.players['A'].life)
        self.finish(s, private)


if __name__ == '__main__': unittest.main()

_PAIR = "Sacrifice a Swamp and a Forest: Return this card from your graveyard to your hand."
_DRAIN = "{1}{B}{G}, Sacrifice another creature: Each opponent loses life equal to the sacrificed creature's power."
_PAIR_CAPABILITY = "activation.selected_zone_change.land_subtype_pair"


class LandSubtypePairCompilerTests(unittest.TestCase):
    def compile(self, text, registry=None):
        from dataclasses import replace
        from test_fixed_activated_zone_change_costs import fixture_card

        card = replace(fixture_card("Grave Grove Witness", text, type_line="Creature — Elf"), power="2", toughness="2")
        return compile_oracle_card(card, capability_registry=registry or load_default_capability_registry(),
                                   capability_profile="commander_review")

    def test_pair_cost_closes_only_the_two_distinct_basic_types(self):
        for text in (_PAIR, _PAIR.replace("a Swamp and a Forest", "an Island and a Plains")):
            result = self.compile(text)
            self.assertFalse(result.material_residuals, result.material_residuals)
            node, = (item for item in result.faces[0].nodes if item.event == "activate")
            self.assertIn(_PAIR_CAPABILITY, node.capability_dependencies)
            choice, = node.cost["choices"]
            self.assertEqual(2, choice["n"])
            self.assertEqual(2, len(choice["q"]["subtypes_any"]))
        for text in (
            _PAIR.replace("a Forest", "a Swamp"),
            _PAIR.replace("a Forest", "a Desert"),
            _PAIR.replace("and a Forest", "and a Forest and a Plains"),
        ):
            with self.subTest(text=text):
                self.assertTrue(self.compile(text).material_residuals)

    def test_pair_cost_fails_closed_when_its_production_or_capability_is_removed(self):
        import re
        from quorune.rules.capabilities import CapabilityRegistry

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in raw["capabilities"] if row["id"] == _PAIR_CAPABILITY)
        capability.update(status="blocked", blockers=["Test withdraws the subtype pair authority"])
        blocked = CapabilityRegistry(raw)
        blocked.mark_evidence_verified("0" * 64)
        self.assertFalse(self.compile(_PAIR).material_residuals)
        self.assertTrue(self.compile(_PAIR, blocked).material_residuals)
        with patch("quorune.compiler.activated_zone_change_costs._LAND_SUBTYPE_PAIR", re.compile(r"(?!)")):
            self.assertTrue(self.compile(_PAIR).material_residuals)

    def test_scalar_life_loss_does_not_admit_unknown_costs_or_results(self):
        result = self.compile(_DRAIN)
        self.assertFalse(result.material_residuals, result.material_residuals)
        for text in (
            _DRAIN.replace("another creature", "an artifact"),
            _DRAIN.replace("creature's power", "creature's marked damage"),
            _DRAIN + " Change an unrepresented zone.",
        ):
            with self.subTest(text=text):
                self.assertTrue(self.compile(text).material_residuals)


class LandSubtypePairNativeTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Grave Grove Witness"
    dual_name = "Test Marsh Wood"
    weak_name = "Test Weak Creature"
    reject = paid_actions.ActivationPaidSacrificeStatNativeTests.reject

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "land-pair-fixture.json"
        def record(oid, name, type_line, oracle_text, *, mana="", power=None, toughness=None):
            return {
                "oracle_id": oid, "name": name, "type_line": type_line, "mana_cost": mana,
                "oracle_text": oracle_text, "cmc": 4 if mana else 0, "layout": "normal",
                "power": power, "toughness": toughness, "legalities": {"commander": "legal"},
                "color_identity": ["B", "G"], "colors": ["B", "G"] if mana else [],
            }
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [
            record("fixture:grave-grove-witness", cls.source_name, "Legendary Creature — Elf",
                   "This creature gets +1/+1 for each creature card in your graveyard.\n" + _DRAIN + "\n" + _PAIR,
                   mana="{2}{B}{G}", power="2", toughness="2"),
            record("fixture:test-marsh-wood", cls.dual_name, "Land — Swamp Forest",
                   "({T}: Add {B} or {G}.)"),
            record("fixture:test-weak-creature", cls.weak_name, "Creature — Elf", "", power="-2", toughness="3"),
        ], "rulings": []}), encoding="utf-8")
        db = folder / "land-pair.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "activation-paid-result-slot-cards.json",
            fixture,
        ], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Subtype witness", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def offered(self, session, source):
        current = session.state.cards[source.object_id]
        return next((row for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                     if row["id"].startswith("activate:" + current.ref + ":")), None)

    def test_paid_creature_power_is_locked_for_each_opponent_and_never_targets(self):
        session = self.session(107130)
        source = self.add(session.engine, self.source_name)
        body = self.add(session.engine, "Spined Wurm")
        body.counters["+1/+1"] = 1
        friendly_dead = self.add(session.engine, "Spined Wurm", zone="graveyard", ref="paid-defender-friendly")
        self.add(session.engine, "Spined Wurm", seat="D", zone="graveyard", ref="paid-defender-unrelated")
        bounce = self.add(session.engine, "Boomerang", seat="B", zone="hand")
        session.state.players["B"].mana_pool["U"] = 2
        self.assert_closed(session, source)
        self.prepare(session, mana={"C": 1, "B": 1, "G": 1})
        session.state.players["B"].mana_pool["U"] = 2
        self.assertEqual(3, session.engine._numeric_stat(source.object_id, "power"))
        self.assertEqual("graveyard", friendly_dead.zone)
        self.checkpoint(session)
        action = self.offered(session, source)
        self.assertIsNotNone(action)
        rejected = {"action_id": action["id"], "cost_objects": [source.ref], "pay": "auto"}
        self.reject(session, "A", rejected)
        before = {seat: player.life for seat, player in session.state.players.items()}
        command = {"action_id": action["id"], "cost_objects": [body.ref], "pay": "auto"}
        self.reject(session, "D", command)
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", session.state.cards[body.object_id].zone)
        self.assertEqual(4, session.engine._numeric_stat(source.object_id, "power"))
        self.cast(session, "B", bounce, [source.ref])
        self.resolve_top(session)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[source.object_id].zone)
        self.assertEqual(before["A"], session.state.players["A"].life)
        for seat in "BCD":
            self.assertEqual(before[seat] - 6, session.state.players[seat].life)
        self.replay(session, load=True)

    def test_negative_creature_power_pays_the_cost_and_causes_zero_life_loss(self):
        session = self.session(107131)
        source = self.add(session.engine, self.source_name)
        body = self.add(session.engine, self.weak_name)
        self.prepare(session, mana={"C": 1, "B": 1, "G": 1})
        self.checkpoint(session)
        action = self.offered(session, source)
        before = {seat: player.life for seat, player in session.state.players.items()}
        result = session.act("pilot:A", {"action_id": action["id"], "cost_objects": [body.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[body.object_id].zone)
        self.assertEqual(before, {seat: player.life for seat, player in session.state.players.items()})
        self.replay(session, load=True)

    def test_subtype_offer_requires_a_distinct_payable_pair(self):
        for names in (("Swamp", "Swamp"), (self.dual_name,)):
            with self.subTest(names=names):
                session = self.session(30560 + len(names))
                source = self.add(session.engine, self.source_name, zone="graveyard")
                for index, name in enumerate(names):
                    self.add(session.engine, name, ref=f"eligible-land-{index}")
                self.add(session.engine, "Forest", seat="B", ref="opponent-forest")
                self.prepare(session)
                self.assertIsNone(self.offered(session, source))

    def test_dual_or_mixed_land_pair_pays_atomically_and_returns_the_original_card(self):
        for names in ((self.dual_name, self.dual_name), ("Forest", "Swamp")):
            with self.subTest(names=names):
                session = self.session(305602)
                source = self.add(session.engine, self.source_name, zone="graveyard")
                paid = [self.add(session.engine, name, ref=f"pay-dual-{i}") for i, name in enumerate(names)]
                swamps = [self.add(session.engine, "Swamp", ref=f"invalid-two-{i}") for i in range(2)]
                foreign = self.add(session.engine, "Forest", seat="C", ref="wrong-control-forest")
                secret = self.add(session.engine, "Boomerang", seat="D", zone="hand", ref="private-pair-control")
                self.assert_closed(session, source)
                self.prepare(session)
                self.checkpoint(session)
                action = self.offered(session, source)
                self.assertIsNotNone(action)
                for refs in ([paid[0].ref, paid[0].ref], [card.ref for card in swamps], [paid[1].ref, foreign.ref]):
                    self.reject(session, "A", {"action_id": action["id"], "cost_objects": refs})
                result = session.act("pilot:A", {"action_id": action["id"], "cost_objects": [card.ref for card in paid]})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(["graveyard", "graveyard"], [session.state.cards[card.object_id].zone for card in paid])
                self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual("hand", session.state.cards[source.object_id].zone)
                self.assertEqual(["battlefield", "battlefield"], [session.state.cards[card.object_id].zone for card in swamps])
                self.assertNotIn(secret.ref, json.dumps(session.packet("pilot:C", full=True)))
                self.replay(session, load=True)


class SusurSecundiLifePaymentStationTests(InheritedNativeFixture, unittest.TestCase):
    """Verify Susur Secundi's 12+ station gate, 2-life sacrifice cost, LKI draw, and guards."""

    SUSUR_NAME = "Susur Secundi, Void Altar"
    ELEMENTAL_NAME = "Test Paid Power Creature"

    def _build_env(self, tmp):
        fixture = Path(tmp) / "susur.json"
        fixture.write_text(json.dumps({
            "schema_version": 1,
            "source": "Pinned Susur Secundi witness",
            "cards": [
                {
                    "oracle_id": "50d6cadc-07e4-479e-90f4-e3a20f769bab",
                    "name": self.SUSUR_NAME,
                    "mana_cost": "",
                    "cmc": 0.0,
                    "type_line": "Land — Planet",
                    "oracle_text": (
                        "This land enters tapped.\n"
                        "{T}: Add {B}.\n"
                        "Station (Tap another creature you control: Put charge counters equal to its power on this Planet. Station only as a sorcery.)\n"
                        "12+ | {1}{B}, {T}, Pay 2 life, Sacrifice a creature: Draw cards equal to the sacrificed creature's power. Activate only as a sorcery."
                    ),
                    "power": None, "toughness": None, "loyalty": None, "defense": None,
                    "colors": [], "color_identity": ["B"], "keywords": ["Station"],
                    "produced_mana": ["B"], "layout": "normal", "legalities": {"commander": "legal"},
                    "released_at": "2025-08-01",
                },
                {
                    "oracle_id": "fixture:susur-power-four",
                    "name": self.ELEMENTAL_NAME,
                    "mana_cost": "{3}{B}", "cmc": 4.0, "type_line": "Creature — Horror",
                    "oracle_text": "", "power": "4", "toughness": "2",
                    "loyalty": None, "defense": None, "colors": ["B"], "color_identity": ["B"],
                    "keywords": [], "produced_mana": [], "layout": "normal",
                    "legalities": {"commander": "legal"}, "released_at": "2025-08-01",
                },
                {
                    "oracle_id": "fixture:susur-bounce-permanent",
                    "name": "Test Bounce Permanent",
                    "mana_cost": "{U}", "cmc": 1.0, "type_line": "Instant",
                    "oracle_text": "Return target permanent to its owner's hand.",
                    "power": None, "toughness": None,
                    "loyalty": None, "defense": None, "colors": ["U"], "color_identity": ["U"],
                    "keywords": [], "produced_mana": [], "layout": "normal",
                    "legalities": {"commander": "legal"}, "released_at": "2025-08-01",
                },
            ],
        }), encoding="utf-8")
        db_path = Path(tmp) / "susur.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], db_path)
        db = CardDatabase(db_path)
        registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        deck = DeckDefinition("Susur Secundi witness", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])
        return db, registry, deck

    def test_life_payment_guards_stay_closed_for_default_and_granted_paths(self):
        from dataclasses import replace
        from quorune.rules.activation.paid_characteristic_price import activation_creature_sacrifice_choice
        from quorune.rules.activation.paid_characteristic_results import (
            _activation_price_matches, _granted_paid_toughness_is_closed,
        )
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

        with tempfile.TemporaryDirectory() as tmp:
            db, registry, _deck = self._build_env(tmp)
            try:
                record = db.lookup(self.SUSUR_NAME, fuzzy=False)
                ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                class NoRulings:
                    def rulings(self, card): return ()
                program = _compile_best_available_card_program_from_ir(
                    NoRulings(), record, ir, semantic_registry=SemanticRegistry(),
                    capability_registry=registry, capability_profile="commander_review",
                )
                result = bind_card_program_runtime(program, capability_registry=registry, profile="commander_review")
                self.assertTrue(result["strict_capability_ready"], result["blockers"])
                ab4, = (a for a in program.abilities if a.ability_id == "ability:ab4")
                self.assertEqual(2, ab4.cost_schema["life_payment"])
                # Default caller rejects life payment; explicit opt-in accepts it.
                self.assertIsNone(activation_creature_sacrifice_choice(ab4.cost_schema))
                choice = activation_creature_sacrifice_choice(ab4.cost_schema, allow_life_payment=True)
                self.assertIsNotNone(choice)
                for bad in (-1, True, "2"):
                    mutated = {**dict(ab4.cost_schema), "life_payment": bad}
                    self.assertIsNone(activation_creature_sacrifice_choice(mutated, allow_life_payment=True))
                ability = ActivatedAbilityCatalogHandler().validate(ab4.handlers[0])
                self.assertTrue(_activation_price_matches(ability, ab4, choice, allow_life_payment=True))
                self.assertFalse(_activation_price_matches(replace(ability, life_payment=0), ab4, choice, allow_life_payment=True))
                self.assertFalse(_activation_price_matches(replace(ability, life_payment=3), ab4, choice, allow_life_payment=True))
                self.assertFalse(_granted_paid_toughness_is_closed(ab4, choice))
            finally:
                db.close()

    def test_susur_secundi_station_gate_pays_life_draws_sacrificed_power_and_replays(self):
        with tempfile.TemporaryDirectory() as tmp:
            db, registry, deck = self._build_env(tmp)
            try:
                self.db, self.registry, self.deck = db, registry, deck
                game = self.session(94827112)
                source = self.add(game.engine, self.SUSUR_NAME, ref="susur-altar")
                paid = self.add(game.engine, self.ELEMENTAL_NAME, ref="susur-body")
                foreign = self.add(game.engine, self.ELEMENTAL_NAME, seat="B", ref="susur-foreign")
                bounce = self.add(game.engine, "Test Bounce Permanent", seat="B", zone="hand")
                game.state.players["B"].mana_pool["U"] = 1
                for i in range(4):
                    self.add(game.engine, "Generic Bound Plains", zone="library", ref=f"susur-draw-{i}")
                source.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                # Below 12 charge counters: ab4 is NOT legal/offered.
                source.counters["charge"] = 11
                self.prepare(game, mana={"C": 1, "B": 1})
                rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                self.assertFalse(any(row["id"] == f"activate:{source.ref}:ab4" for row in rows))
                # At 12 charge counters: ab4 becomes active, rejects foreign creature,
                # pays 2 life + {1}{B} + tap + sac, and draws 4 cards even after source leaves.
                source.counters["charge"] = 12
                self.prepare(game, mana={"C": 1, "B": 1})
                self.checkpoint(game)
                rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action, = (row for row in rows if row["id"] == f"activate:{source.ref}:ab4")
                base = authoritative_state_hash(game.state)
                bad = game.act("pilot:A", {"action_id": action["id"], "cost_objects": [foreign.ref], "pay": "auto"})
                self.assertFalse(bad.ok)
                self.assertEqual(base, authoritative_state_hash(game.state))
                before_life = game.state.players["A"].life
                before_hand = len(game.state.players["A"].zones["hand"])
                ok = game.act("pilot:A", {"action_id": action["id"], "cost_objects": [paid.ref], "pay": "auto"})
                self.assertTrue(ok.ok, ok.summary)
                self.assertEqual(before_life - 2, game.state.players["A"].life)
                self.assertEqual("graveyard", game.state.cards[paid.object_id].zone)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.cast_for(game, "B", bounce, [source.ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[source.object_id].zone)
                after_bounce_hand = len(game.state.players["A"].zones["hand"])
                self.assertEqual(before_hand + 1, after_bounce_hand)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(after_bounce_hand + 4, len(game.state.players["A"].zones["hand"]))
                self.replay(game, load=True)
            finally:
                db.close()
