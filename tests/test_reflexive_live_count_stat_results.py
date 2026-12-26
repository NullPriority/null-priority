"""A separate reflexive stat result reads its public count at resolution."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import _reviewed_effect_template, compile_oracle_card
from quorune.query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY, PublicQueryAmountSpec
from quorune.record import authoritative_state_hash
from quorune.reflexive_trigger_model import REFLEXIVE_PAYMENT_CAPABILITY, TOKEN_CREATION_REFLEXIVE_FIELD
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.token_creation_reflexive import token_creation_reflexive_parts
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


FARMER = 'Eastfarthing Farmer'
PROFILE = 'commander_review'
FIXTURES = ROOT / 'tests' / 'fixtures'
ORIGINALS = FIXTURES / 'token-creation-reflexive-results-cards.json'


class ReflexiveLiveCountStatTests(unittest.TestCase):
    def test_complete_farmer_preserves_the_food_and_one_paired_live_count(self):
        reg = load_default_capability_registry()
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'stat-reflexive.sqlite3'
            build_fixture_database([ORIGINALS], path)
            with CardDatabase(path) as db:
                card = db.lookup(FARMER, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=reg, capability_profile=PROFILE)
                self.assertEqual('exact', ir.status, ir.material_residuals)
                entry, = ir.faces[0].nodes
                self.assertEqual('permanent.enter.self', entry.event)
                self.assertIsNone(entry.target_schema)
                self.assertTrue({PUBLIC_QUERY_AMOUNT_CAPABILITY, REFLEXIVE_PAYMENT_CAPABILITY,
                    'token.creation.fixed_definition', 'life.change.effect'} <= set(entry.capability_dependencies))
                creation, child = token_creation_reflexive_parts(entry.effects[0])
                self.assertEqual('Food Token', creation['name'])
                modifier, = child.to_dict()['effects']
                self.assertEqual('modify_stats_until_end_of_turn', modifier['op'])
                self.assertEqual('$target.0', modifier['card'])
                self.assertEqual(modifier['power'], modifier['toughness'])
                amount = PublicQueryAmountSpec.from_dict(modifier['power'])
                self.assertEqual(('food',), amount.quantity.query.subtypes_all)
                self.assertEqual(('battlefield',), amount.quantity.query.zones)
                self.assertEqual('you', child.target_schema['controller_relation'])
                ready, semantics = register_card(db, reg, FARMER)
                self.assertTrue(ready['strict_capability_ready'], ready['blockers'])
                program, = [p for p in semantics.programs_for_oracle(card.oracle_id)
                    if p.event == 'permanent.enter.self']
                changed = {**child.to_dict(), 'effects': [{
                    **modifier, 'toughness': {**modifier['toughness'], 'coefficient': 2},
                }]}
                raw = bind_semantic_program_runtime(replace(program, effects=[
                    {**program.effects[0], TOKEN_CREATION_REFLEXIVE_FIELD: changed},
                ]), capability_registry=reg, profile=PROFILE)
                self.assertFalse(raw['strict'], raw)
                for left, right in (('+1/+1', '+1/+2'), ('each Food you control', 'each Food your opponents control')):
                    altered = replace(card, oracle_text=card.oracle_text.replace(left, right, 1))
                    self.assertNotEqual('exact', compile_oracle_card(altered, capability_registry=reg,
                        capability_profile=PROFILE).status)


class ReflexiveLiveCountStatNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((FIXTURES / 'bound-effect-program-cards.json').read_text(encoding='utf-8'))
        base['cards'] = [card for card in base['cards'] if card['name'] == 'Generic Bound Plains']
        base['rulings'] = []
        basic = folder / 'basic.json'
        basic.write_text(json.dumps(base), encoding='utf-8')
        path = folder / 'stat-reflexive-native.sqlite3'
        build_fixture_database([
            basic, ORIGINALS, FIXTURES / 'targeted-graveyard-exile-cards.json',
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Reflexive live public stat count', [
            DeckEntry('Sliver Hivelord', 1, 'commander'), DeckEntry('Generic Bound Plains', 30),
        ], ['Sliver Hivelord'])

    def paid_parent(self, seed):
        game = self.session(seed)
        provider = self.add(game.engine, FARMER, zone='hand')
        target = self.add(game.engine, 'Grizzly Bears', ref='food-stat-target')
        foreign = self.add(game.engine, 'Grizzly Bears', seat='B', ref='food-stat-foreign')
        private = self.add(game.engine, 'Shock', seat='D', zone='hand', ref='food-stat-private')
        _, recipes, _, _ = _reviewed_effect_template('Create a Food token.', card_name='Fixture')
        recipe, = recipes
        game.engine.create_token('B', name=recipe['name'], characteristics=recipe['characteristics'],
            quantity=recipe['quantity'])
        scenario.prepare_checkpoint(self, game, provider, mana={'C': 4, 'W': 1})
        self.cast(game, 'A', provider)
        self.resolve_top(game)
        parent, = game.state.stack
        self.assertEqual([], parent.targets)
        self.resolve_top(game)
        child, = game.state.stack
        self.assertEqual(parent.ref, child.context['reflexive_parent'])
        food, = [c for c in game.state.cards.values()
            if c.zone == 'battlefield' and c.controller == 'A' and c.is_token and c.printed_name == 'Food Token']
        self.assertEqual('semantic.target', game.state.pending_decision.kind)
        legal = game.packet('pilot:A', full=True)['decision']['ctx']['target_schema']['legal_refs']
        self.assertIn(target.ref, legal)
        self.assertNotIn(foreign.ref, legal)
        return game, food, target, foreign, private

    def select_target(self, game, target):
        result = scenario.accepted_action(self, game.act, 'pilot:A', {'action_id': 'choose', 'targets': [target.ref]})

    def finish_private(self, game, private):
        for seat in 'ABC':
            self.assertNotIn(private.ref, json.dumps(game.packet('pilot:' + seat, full=True)))
        self.replay(game, load=True)

    def test_paid_reflexive_count_excludes_the_opponents_food(self):
        game, _food, target, foreign, private = self.paid_parent(60820710)
        command = {'action_id': 'choose', 'targets': [foreign.ref]}
        state = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:A', command).ok)
        self.assertEqual(state, authoritative_state_hash(game.state))
        self.select_target(game, target)
        self.resolve_top(game)
        self.assertEqual((3, 3), tuple(game.engine._numeric_stat(target.object_id, field)
            for field in ('power', 'toughness')))
        self.finish_private(game, private)

    def test_paid_food_sacrifice_keeps_the_child_and_resolves_with_zero(self):
        game, food, target, _foreign, private = self.paid_parent(60820720)
        self.select_target(game, target)
        self.priority(game, 'A')
        actions = game.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        offered = next(action for action in actions if action['id'].startswith('activate:' + food.ref + ':'))
        activated = scenario.accepted_action(self, game.act, 'pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
        self.resolve_top(game)
        self.assertEqual(43, game.state.players['A'].life)
        self.assertEqual('outside', game.state.cards[food.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((2, 2), tuple(game.engine._numeric_stat(target.object_id, field)
            for field in ('power', 'toughness')))
        self.finish_private(game, private)

    def test_using_the_creation_count_instead_of_the_live_count_breaks_the_paid_witness(self):
        with patch('quorune.semantic_runtime.values.resolve_public_query_amount', return_value=1):
            with self.assertRaisesRegex(AssertionError, 'Tuples differ'):
                self.test_paid_food_sacrifice_keeps_the_child_and_resolves_with_zero()

    def test_verified_live_quantity_and_reflexive_withdrawals_block_the_right_originals(self):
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

        names = (FARMER, 'Faebloom Trick', 'Grizzly Bears')
        baseline = verified(deepcopy(source))
        for name in names:
            ready, _ = register_card(self.db, baseline, name)
            self.assertTrue(ready['strict_capability_ready'], ready['blockers'])
        for cap, blocked in (
            (PUBLIC_QUERY_AMOUNT_CAPABILITY, {FARMER}), (REFLEXIVE_PAYMENT_CAPABILITY, {FARMER, 'Faebloom Trick'}),
        ):
            with self.subTest(withdrawn=cap):
                rows = deepcopy(source)
                next(r for r in rows['capabilities'] if r['id'] == cap).update(
                    status='blocked', blockers=['Exact live stat reflexive dependency withdrawn'])
                registry = verified(rows)
                closure = registry.closure((cap,), profile=PROFILE)
                self.assertIn('status:' + cap + ':blocked', closure.blockers)
                self.assertFalse(any('unverified' in blocker for blocker in closure.blockers))
                for name in names:
                    ready, _ = register_card(self.db, registry, name)
                    self.assertEqual(name not in blocked, ready['strict_capability_ready'], (name, ready['blockers']))


class DefenderDiscardStatTests(InheritedNativeFixture, unittest.TestCase):
    """CR 603.12. A legal attack, payment and targeted child resolve separately."""

    NAME = "Armix, Filigree Thrasher"
    CAPABILITY = "trigger.reflexive.discard_defender_artifact_stat_result"
    reject = assert_rejected_action_preserves_state_hash

    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Defending player", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _source(self, game):
        source = self.add(game.engine, self.NAME, ref="artifact-attacker")
        source.acquired_control_turn_count = -1
        return source

    def _attack(self, game, source, *, defender="B", others=()):
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, defender), *others])
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual(1, self.trigger_count(game, source))
        parent, = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual(("A", "creature.attacks", "B"),
                         (parent.controller, parent.context["event"], parent.context["defending_player"]))
        self.assertFalse(parent.targets)
        self.assertFalse(parent.context.get("trigger_target_selection_pending"))
        return parent.ref

    def _pay(self, game, *cards):
        return scenario.accepted_action(self, game.act, "pilot:A",
                                        {"action_id": "choose", "cards": [card.ref for card in cards]})

    def _target(self, game, target):
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [target.ref]})
        self.assertEqual("priority", game.state.pending_decision.kind)
        child, = game.state.stack
        self.assertEqual((target.ref,), tuple(child.targets))
        return child.ref

    @staticmethod
    def _stats(game, target):
        return tuple(game.engine._numeric_stat(target.object_id, key) for key in ("power", "toughness"))

    def test_armix_complete_source_partner_and_reflexive_capabilities(self):
        from quorune.rules.reflexive_payment_shapes import reflexive_payment_parts

        record = self.db.lookup(self.NAME, fuzzy=False)
        self.assertEqual("a1464164-fbda-43b5-988e-6e1da9bd9eef", record.oracle_id)
        rulings = self.db.rulings(record)
        self.assertEqual(12, len(rulings))
        self.assertTrue(all(r.source == "wotc" and r.published_at == "2020-11-10" for r in rulings))
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual(("exact", ()), (ir.status, ir.material_residuals))
        face, = ir.faces
        attack, partner = face.nodes
        self.assertTrue(attack.exact and attack.lowerable and partner.exact and partner.lowerable)
        self.assertEqual(record.oracle_text.splitlines(), [attack.text, partner.text])
        self.assertEqual((1, 2), (attack.span.line, partner.span.line))
        self.assertEqual(("creature.attacks", "battlefield", None),
                         (attack.event, attack.active_zone, attack.target_schema))
        self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, attack.event_condition)
        self.assertIn("current_ability_fragment_required", attack.runtime_coverage)
        self.assertNotIn("one_or_more_event_batch", attack.runtime_coverage)
        self.assertEqual(("game.setup", "commander-pairing-eligibility-v1"), (partner.event, partner.template_id))
        self.assertIn("format.commander.pairing.partner", partner.capability_dependencies)
        payment, child = reflexive_payment_parts(attack.effects[0])
        self.assertEqual(("discard", 1, False), (payment.kind, payment.amount, payment.mandatory))
        self.assertEqual((("hand",), "$controller"), (payment.predicate.zones, payment.predicate.owner))
        self.assertEqual("$context.defending_player", child.target_schema["controller_seat"])
        self.assertEqual(("creature",), tuple(child.target_schema["types_any"]))
        self.assertEqual(1, child.target_schema["count"])
        modifier, = child.to_dict()["effects"]
        self.assertEqual(("modify_stats_until_end_of_turn", "$target.0"), (modifier["op"], modifier["card"]))
        self.assertEqual(modifier["power"], modifier["toughness"])
        amount = PublicQueryAmountSpec.from_dict(modifier["power"])
        self.assertEqual((-1, "sum_quantities"), (amount.coefficient, amount.quantity.reduction.value))
        self.assertTrue(amount.binding_id)
        live, dead = amount.quantity.terms
        self.assertEqual([("battlefield",), ("graveyard",)], [q.query.zones for q in (live, dead)])
        self.assertTrue(all(q.query.types_all == ("artifact",) for q in (live, dead)))
        self.assertIsNone(live.query.token)
        self.assertIs(dead.query.token, False)
        ready, registry = register_card(self.db, self.registry, self.NAME)
        self.assertTrue(ready["strict_capability_ready"], ready["blockers"])
        self.assertEqual("capability_closed", ready["trust_basis"])
        self.assertEqual(2, len(ready["ability_bindings"]))
        self.assertTrue(all(row["strict"] and not row["blockers"] for row in ready["ability_bindings"]))
        self.assertCountEqual(["creature.attacks", "game.setup"],
                              [p.event for p in registry.programs_for_oracle(record.oracle_id)])

    def test_discard_attack_rejects_malformed_scopes_and_withdrawals(self):
        from copy import deepcopy

        record = self.db.lookup(self.NAME, fuzzy=False)
        ready, registry = register_card(self.db, self.registry, self.NAME)
        self.assertTrue(ready["strict_capability_ready"], ready["blockers"])
        program, = [p for p in registry.programs_for_oracle(record.oracle_id) if p.event == "creature.attacks"]

        def denied(**changes):
            binding = bind_semantic_program_runtime(
                replace(program, **changes), capability_registry=self.registry, profile=PROFILE,
            )
            self.assertFalse(binding["strict"])
            self.assertTrue(binding["blockers"])
            return binding["blockers"]

        for cap in (self.CAPABILITY, "trigger.event.normalized_self_attack", "trigger.effect.fixed_event",
                    REFLEXIVE_PAYMENT_CAPABILITY, "trigger.placement.apnap", "choice.affected_player.fixed_discard",
                    "zone.change.destination_replacement", "zone.discard.typed_cause",
                    "effect.choice.optional_fixed_mana_payment", "target.ability_source.current_or_lki",
                    "target.revalidate_resolution", "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    PUBLIC_QUERY_AMOUNT_CAPABILITY, "quantity_expression.declared_effect_amount"):
            with self.subTest(capability=cap):
                self.assertIn(cap, program.capability_dependencies)
                kept = tuple(x for x in program.capability_dependencies if x != cap)
                blockers = denied(capability_dependencies=kept,
                                  capability_closure=self.registry.closure(kept, profile=PROFILE).to_dict())
                self.assertIn("capability:undeclared_runtime_dependency:" + cap, blockers)
        self.assert_shared_capability_required(record.oracle_id, self.CAPABILITY)
        self.assert_shared_capability_required(record.oracle_id, "format.commander.pairing.partner")
        denied(event_condition={"field": "controller", "op": "eq", "value": "$source.controller"})
        denied(event="permanent.enter")
        denied(active_zone="graveyard")
        denied(effects=[])
        denied(coverage=[*program.coverage, "one_or_more_event_batch"])
        denied(coverage=[c for c in program.coverage if c != "current_ability_fragment_required"])
        for path, value in (
            (("payment", "amount"), 2), (("player",), "$context.defending_player"),
            (("reflexive_program", "target_schema", "controller_seat"), "$controller"),
            (("reflexive_program", "target_schema", "count"), True),
            (("reflexive_program", "effects", 0, "card"), "$target.1"),
            (("reflexive_program", "effects", 0, "power", "coefficient"), 1),
            (("reflexive_program", "effects", 0, "toughness", "binding_id"), "unrelated"),
            (("reflexive_program", "effects", 0, "power", "quantity", "terms", 1, "query", "token"), True),
        ):
            with self.subTest(path=path):
                raw = deepcopy(program.effects[0])
                field = raw
                for key in path[:-1]:
                    field = field[key]
                field[path[-1]] = value
                denied(effects=[raw])
        for old, new in (("Armix attacks", "you attack"), ("a card.", "two cards."),
                         ("When you do", "If you do"), ("defending player", "an opponent"),
                         ("artifact cards", "creature cards"), ("-X/-X", "-X/+X"),
                         ("until end of turn", "until your next turn")):
            with self.subTest(neighbor=new):
                changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
                neighbor = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertFalse(any(self.CAPABILITY in node.capability_dependencies
                                     for face in neighbor.faces for node in face.nodes))
        # The established attacking-creature payment may not inherit this result.
        original = compile_oracle_card(self.db.lookup("Inti, Seneschal of the Sun"),
                                       capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", original.status, original.material_residuals)
        self.assertIn("trigger.reflexive.discard_attacking_creature_result",
                      original.faces[0].nodes[0].capability_dependencies)

    def test_self_attack_private_optional_discard_and_no_target_replay(self):
        # Rulings 51166 and 51173. Target availability does not gate the
        # original attack or the private offer. The payment is never refunded.
        for index, outcome in enumerate(("empty", "decline", "pay")):
            with self.subTest(outcome=outcome):
                game = self.session(6031200 + index)
                source = self._source(game)
                if outcome == "empty":
                    for oid in list(game.state.players["A"].zones["hand"]):
                        game.engine.move_card(oid, "library", log=False)
                else:
                    first = self.add(game.engine, "Swamp", zone="hand", ref="private-land")
                    second = self.add(game.engine, "Grizzly Bears", zone="hand", ref="private-creature")
                foreign = self.add(game.engine, "Island", seat="C", zone="hand", ref="unrelated-hand")
                self._attack(game, source)
                decision = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                self.assertEqual("discard", ctx["payment_kind"])
                self.assertEqual(outcome != "empty", ctx["payable"])
                self.assertNotIn(foreign.ref, json.dumps(ctx))
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = game.packet(viewer, full=True)
                    self.assertIsNone(packet["decision"])
                    self.assertNotIn("private-land", json.dumps(packet))
                    self.assertNotIn("private-creature", json.dumps(packet))
                if outcome != "empty":
                    self.assertIn(first.ref, json.dumps(ctx))
                    self.assertIn(second.ref, json.dumps(ctx))
                    for refs in ([first.ref, second.ref], [second.ref, second.ref], [foreign.ref], [source.ref]):
                        self.reject(game, "pilot:A", {"action_id": "choose", "cards": refs})
                    self.reject(game, "pilot:B", {"action_id": "choose", "cards": [first.ref]})
                game = self.replay(game, load=True)
                self._pay(game, *([first] if outcome == "pay" else []))
                self.assertFalse(game.state.stack)
                if outcome != "empty":
                    self.assertEqual("graveyard" if outcome == "pay" else "hand", game.state.cards[first.object_id].zone)
                    self.assertEqual("hand", game.state.cards[second.object_id].zone)
                removed = [e.details["reason"] for e in game.state.events if e.code == "stack.trigger.removed"]
                self.assertEqual(["no_legal_targets"] if outcome == "pay" else [], removed)
                self.replay(game, load=True)

        for suppressed in (False, True):
            with self.subTest(suppressed=suppressed):
                game = self.session(6031204 + suppressed)
                source = self._source(game)
                other = self.add(game.engine, "Grizzly Bears")
                other.acquired_control_turn_count = -1
                humble = self.add(game.engine, "Humble", zone="hand")
                scenario.prepare_checkpoint(self, game, source, mana={"W": 2})
                if suppressed:
                    self.cast(game, "A", humble, [source.ref])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual((0, 1), self._stats(game, source))
                self.attack(game, [(source if suppressed else other, "B")])
                self.assertFalse(game.state.stack)
                self.assertEqual(0, self.trigger_count(game, source))
                self.replay(game, load=True)

    def test_committed_discard_defender_selection_and_response_window(self):
        # Rulings 51164, 51166 and 51170. Attacking a planeswalker makes its
        # controller the relevant defender, not every player under attack.
        game = self.session(5080501)
        source = self._source(game)
        other = self.add(game.engine, "Grizzly Bears", ref="ally")
        other.acquired_control_turn_count = -1
        walker, = game.engine.create_token("B", name="Guardian", characteristics={
            "type_line": "Token Planeswalker — Guardian", "loyalty": "5",
        })
        target = self.add(game.engine, "Grizzly Bears", seat="B", ref="guard")
        foreign = self.add(game.engine, "Grizzly Bears", seat="C", ref="other-defender")
        discard = self.add(game.engine, "Sol Ring", zone="hand", ref="discarded-ring")
        identity = discard.logical_object_id
        parent = self._attack(game, source, defender=walker, others=((other, "C"),))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._pay(game, discard)
        self.assertEqual("graveyard", game.state.cards[discard.object_id].zone)
        committed, = [event for event in game.state.turn_history.events if event.kind == "card_discarded"]
        self.assertEqual(("A", identity), (committed.actor, committed.object_incarnation))
        child, = game.state.stack
        self.assertNotEqual(parent, child.ref)
        self.assertEqual(("A", parent, "B"), (child.controller, child.context["reflexive_parent"],
                                              child.context["target_schema_override"]["controller_seat"]))
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertEqual([target.ref], schema["legal_refs"])
        for targets in ([], [foreign.ref], [other.ref], [source.ref], [walker], [target.ref, foreign.ref]):
            self.reject(game, "pilot:A", {"action_id": "choose", "targets": targets})
        self.reject(game, "pilot:B", {"action_id": "choose", "targets": [target.ref]})
        game = self.replay(game, load=True)
        self._target(game, target)
        self.assertEqual((2, 2), self._stats(game, target))
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[foreign.object_id].zone)
        self.assertFalse(game.state.cards[target.object_id].marked_damage)
        self.replay(game, load=True)

    def test_live_artifact_sum_locks_both_stats_and_expires(self):
        # Rulings 51167 and 51170. An artifact leaves before resolution and
        # another leaves after it. Only the first change affects X.
        game = self.session(6110204)
        source = self._source(game)
        live = self.add(game.engine, "Ornithopter")
        game.engine.create_token("A", name="Treasure", characteristics={"type_line": "Token Artifact — Treasure"})
        self.add(game.engine, "Memnite", zone="graveyard", ref="existing-graveyard-artifact")
        self.add(game.engine, "Sol Ring", seat="C", ref="another-controller")
        self.add(game.engine, "Ornithopter", seat="D", zone="graveyard", ref="another-graveyard")
        phased = self.add(game.engine, "Sol Ring", ref="phased")
        phased.phased_out = True
        self.add(game.engine, "Grizzly Bears", zone="graveyard")
        target = self.add(game.engine, "Colossal Dreadmaw", seat="B")
        for oid in list(game.state.players["A"].zones["hand"])[:2]:
            game.engine.move_card(oid, "library", log=False)
        discarded = self.add(game.engine, "Sol Ring", zone="hand", ref="payment")
        replies = {}
        for seat in "BC":
            self.add(game.engine, "Island", seat=seat, ref=f"blue-{seat}")
            replies[seat] = self.add(game.engine, "Unsummon", seat=seat, zone="hand", ref=f"reply-{seat}")
        self._attack(game, source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._pay(game, discarded)
        self._target(game, target)
        self.assertEqual((6, 6), self._stats(game, target))
        self.cast(game, "B", replies["B"], [live.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[live.object_id].zone)
        self.assertEqual((6, 6), self._stats(game, target))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        # Armix and Treasure plus the two artifact cards now in our graveyard.
        self.assertEqual((2, 2), self._stats(game, target))
        self.assertFalse(game.state.cards[target.object_id].counters)
        self.cast(game, "C", replies["C"], [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual((2, 2), self._stats(game, target))
        game = self.replay(game, load=True)
        turn = game.state.turn_sequence
        self.until(game, lambda session: session.state.turn_sequence > turn)
        self.assertEqual((6, 6), self._stats(game, target))
        self.replay(game, load=True)

    def test_defender_control_identity_revalidation_and_source_departure(self):
        for index, response in enumerate(("Wrong Turn", "Cloudshift", "Unsummon")):
            with self.subTest(response=response):
                game = self.session(6080200 + index)
                source = self._source(game)
                target = self.add(game.engine, "Rumbling Baloth", seat="B")
                original = target.logical_object_id
                card = self.add(game.engine, "Swamp", zone="hand", ref="discard-land")
                spell = self.add(game.engine, response, zone="hand", seat="B")
                for i in range(3):
                    self.add(game.engine, "Plains" if response == "Cloudshift" else "Island",
                             seat="B", ref=f"response-mana-{i}")
                self._attack(game, source)
                if response == "Unsummon":
                    self.cast(game, "B", spell, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self._pay(game, card)
                self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                child = self._target(game, target)
                if response != "Unsummon":
                    self.cast(game, "B", spell, ["C", target.ref] if response == "Wrong Turn" else [target.ref])
                    self.resolve_top(game)
                    if response == "Wrong Turn":
                        self.assertEqual("C", game.state.cards[target.object_id].controller)
                    else:
                        self.assertNotEqual(original, game.state.cards[target.object_id].logical_object_id)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual((4, 4), self._stats(game, target))
                # Zero artifacts is a legal resolution. A lost target is not.
                self.assertEqual(response != "Unsummon", any(
                    e.code == "stack.counter" and e.details.get("stack") == child for e in game.state.events
                ))
                self.replay(game, load=True)

        # CR 508.5 and 508.7a. Reselecting an attack changes the relevant
        # defender without a second attack trigger or a new target choice.
        for index, timing in enumerate(("before payment", "then blink", "after target", "other attacker")):
            with self.subTest(reselection=timing):
                game = self.session(5080700 + index)
                source = self._source(game)
                original = source.logical_object_id
                ally = self.add(game.engine, "Grizzly Bears")
                ally.acquired_control_turn_count = -1
                defenders = {seat: self.add(game.engine, "Rumbling Baloth", seat=seat, ref=f"guard-{seat}")
                             for seat in "BC"}
                payment = self.add(game.engine, "Sol Ring", zone="hand")
                signpost = self.add(game.engine, "Misleading Signpost", zone="hand", seat="B")
                self.assert_closed(game, signpost)
                for i in range(3):
                    self.add(game.engine, "Island", seat="B", ref=f"signpost-blue-{i}")
                if timing == "then blink":
                    blink = self.add(game.engine, "Cloudshift", zone="hand")
                    self.add(game.engine, "Plains", ref="blink-land")
                parent = self._attack(game, source, others=((ally, "B"),))
                history = game.state.combat.declared_player_attacks
                if timing == "after target":
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    self._pay(game, payment)
                    child = self._target(game, defenders["B"])
                redirected = ally if timing == "other attacker" else source
                self.cast(game, "B", signpost)
                self.assertEqual("semantic.target", self.resolve(game).kind)
                command = {"action_id": "choose", "targets": [redirected.ref]}
                self.reject(game, "pilot:A", command)
                scenario.accepted_action(self, game.act, "pilot:B", command)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                game = self.replay(game, load=True)
                self.reject(game, "pilot:B", {"action_id": "choose", "choice": "A"})
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "choice": "C"})
                self.assertEqual(history, game.state.combat.declared_player_attacks)
                self.assertEqual("C", game.state.combat.attackers[redirected.object_id])
                self.assertEqual("C", game.state.combat.last_attacks[redirected.object_id]["defending_player"])
                self.assertEqual(1, self.trigger_count(game, source))
                waiting, = game.state.stack
                if timing == "after target":
                    self.assertEqual((child, [defenders["B"].ref]), (waiting.ref, list(waiting.targets)))
                    self.assertEqual("B", waiting.context["target_schema_override"]["controller_seat"])
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                    self.assertTrue(any(e.code == "stack.counter" and e.details.get("stack") == child
                                        and e.details.get("reason") == "all targets illegal on resolution"
                                        for e in game.state.events))
                    for guard in defenders.values():
                        self.assertEqual((4, 4), self._stats(game, guard))
                else:
                    self.assertEqual((parent, "B"), (waiting.ref, waiting.context["defending_player"]))
                    if timing == "then blink":
                        self.cast(game, "A", blink, [source.ref])
                        self.resolve_top(game)
                        self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
                        self.assertNotIn(source.object_id, game.state.combat.attackers)
                        self.assertEqual(original, game.state.combat.last_attacks[source.object_id]["attacker"])
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    self._pay(game, payment)
                    self.assertEqual("semantic.target", game.state.pending_decision.kind)
                    seat, excluded = ("B", "C") if timing == "other attacker" else ("C", "B")
                    offer = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
                    self.assertEqual([defenders[seat].ref], offer["legal_refs"])
                    self.assertEqual(original, game.state.stack[-1].context["source_logical_object_id"])
                    self.reject(game, "pilot:A", {"action_id": "choose", "targets": [defenders[excluded].ref]})
                    game = self.replay(game, load=True)
                    self._target(game, defenders[seat])
                    self.resolve_top(game)
                    self.assertEqual((2, 2), self._stats(game, defenders[seat]))
                    self.assertEqual((4, 4), self._stats(game, defenders[excluded]))
                self.assertFalse(game.state.stack)
                self.assertEqual("graveyard", game.state.cards[payment.object_id].zone)
                self.replay(game, load=True)

    def test_discard_replacement_commits_once_before_reflexive_target(self):
        game = self.session(7010901)
        source = self._source(game)
        self.add(game.engine, "Rest in Peace", seat="D")
        self.add(game.engine, "Leyline of the Void", seat="D")
        card = self.add(game.engine, "Sol Ring", zone="hand", ref="redirected-payment")
        paid = card.logical_object_id
        target = self.add(game.engine, "Rumbling Baloth", seat="B")
        parent = self._attack(game, source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._pay(game, card)
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertEqual([parent], [item.ref for item in game.state.stack])
        self.assertEqual("hand", game.state.cards[card.object_id].zone)
        self.assertFalse(any(event.kind == "card_discarded" for event in game.state.turn_history.events))
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        command = {"action_id": "choose", "replacement": options[0]["id"]}
        self.reject(game, "pilot:D", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("exile", game.state.cards[card.object_id].zone)
        committed, = [e for e in game.state.turn_history.events if e.kind == "card_discarded"]
        self.assertEqual(("A", paid), (committed.actor, committed.object_incarnation))
        self._target(game, target)
        self.resolve_top(game)
        self.assertEqual((3, 3), self._stats(game, target))
        self.replay(game, load=True)

    def test_armix_partner_setup_color_union_and_draft_limits(self):
        from quorune.commander import initial_commander_state
        from quorune.commander_pairing import CommanderPairingError, DraftPoolPolicy, validated_commander_counts
        from quorune.deck import CommanderDeckConstraints
        from quorune.model import GameConfig
        from quorune.preflight import semantic_preflight
        from quorune.semantics import SemanticRegistry

        def pair(first, second, lands=98):
            return DeckDefinition("Partners", [
                DeckEntry(first, 1, "commander"), DeckEntry(second, 1, "commander"), DeckEntry("Swamp", lands),
            ], [first, second])

        registry = SemanticRegistry()
        black = "Falthis, Shadowcat Familiar"
        other = "Thrasios, Triton Hero"
        solo = "Isamaru, Hound of Konda"
        semantic_preflight(self.db, DeckDefinition("Printed declarations", [
            DeckEntry(name) for name in (self.NAME, black, other, solo)
        ], []), registry=registry, capability_profile=PROFILE)
        armix = self.db.lookup(self.NAME)
        # 51165, 51171 and 51174. The two commanders count toward 100.
        for mate, colors in ((black, {"B"}), (other, {"B", "G", "U"})):
            deck = pair(self.NAME, mate)
            self.assertEqual({self.NAME: 1, mate: 1}, validated_commander_counts(self.db, registry, deck))
            constraints = CommanderDeckConstraints.from_commanders((armix, self.db.lookup(mate)))
            self.assertEqual(colors, set(constraints.colors))
            self.assertTrue(constraints.permits_size(deck.total_cards()))
            self.assertFalse(constraints.permits_size(99))
            self.assertEqual(mate == other, constraints.permits_identity(self.db.lookup("Island")))
            self.assertFalse(constraints.permits_identity(self.db.lookup("Lightning Bolt")))
            state = initial_commander_state(
                self.db, {seat: deck for seat in "ABCD"}, first_player="A",
                config=GameConfig(seed=7021240), semantics=registry,
            )
            for player in state.players.values():
                self.assertEqual(98, len(player.zones["library"]))
                leaders = [state.cards[oid] for oid in player.zones["command"]]
                self.assertCountEqual([self.NAME, mate], [card.printed_name for card in leaders])
                self.assertEqual(2, len({card.commander_designation_id for card in leaders}))
                self.assertTrue(all(card.is_commander and not card.face_down for card in leaders))
        for bad in (solo, self.NAME):
            with self.assertRaises(CommanderPairingError):
                validated_commander_counts(self.db, registry, pair(self.NAME, bad))

        # 51163 and 51172. Either permanent suffices. Losing abilities during
        # play does not remove the physical commander designation.
        self.deck = pair(self.NAME, black)
        game = self.session(7021241)
        leaders = {game.state.cards[oid].printed_name: game.state.cards[oid]
                   for oid in game.state.players["A"].zones["command"]}
        first, second = leaders[self.NAME], leaders[black]
        designation = first.commander_designation_id
        self.assertFalse(game.engine._controls_commander("A"))
        humble = self.add(game.engine, "Humble", seat="B", zone="hand")
        for index in range(2):
            self.add(game.engine, "Plains", seat="B", ref=f"partner-white-{index}")
        scenario.prepare_checkpoint(self, game, first, mana={"B": 6})
        for card in (first, second):
            self.cast(game, "A", card)
            self.resolve_top(game)
            self.assertTrue(game.engine._controls_commander("A"))
        self.assertEqual(1, game.state.players["A"].commander_casts[first.oracle_id])
        self.assertEqual(1, game.state.players["A"].commander_casts[second.oracle_id])
        self.cast(game, "B", humble, [first.ref])
        self.resolve_top(game)
        self.assertEqual((0, 1), self._stats(game, first))
        self.assertEqual(designation, game.state.cards[first.object_id].commander_designation_id)
        self.assertTrue(game.state.cards[first.object_id].is_commander)
        self.replay(game, load=True)

        # CR 903.13f. Both copies must actually be in the draft pool.
        swamp = self.db.lookup("Swamp").oracle_id
        drafted = pair(self.NAME, self.NAME, lands=58)
        for product in ("cmr", "cmm"):
            pool = DraftPoolPolicy(frozenset({product}), (armix.oracle_id,) * 2 + (swamp,) * 58)
            self.assertEqual({self.NAME: 2}, validated_commander_counts(
                self.db, registry, drafted, draft_pool=pool,
            ))
            with self.assertRaisesRegex(ValueError, "exceeds the drafted pool"):
                validated_commander_counts(self.db, registry, drafted, draft_pool=replace(pool, picks=pool.picks[1:]))
            with self.assertRaisesRegex(ValueError, "at least 60"):
                validated_commander_counts(self.db, registry, pair(self.NAME, self.NAME, 57), draft_pool=pool)
        unpaired = DraftPoolPolicy(frozenset({"cmr"}), (self.db.lookup(solo).oracle_id,) * 2
                                   + (self.db.lookup("Plains").oracle_id,) * 58)
        bad = DeckDefinition("Without Partner", [
            DeckEntry(solo, 2, "commander"), DeckEntry("Plains", 58),
        ], [solo, solo])
        with self.assertRaises(CommanderPairingError):
            validated_commander_counts(self.db, registry, bad, draft_pool=unpaired)
