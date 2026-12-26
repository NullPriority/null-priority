"""CR 118.12 distinguishes an optional resolution cost from an optional result."""
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from test_qualified_zone_event_queries import query_record
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_fixed_optional_mana_payment_triggers as payment_native


class OptionalCounterPaymentCompilerTests(unittest.TestCase):
    def test_paid_counter_then_impulse_native_contract(self):
        from types import SimpleNamespace
        from quorune.compiler.fixed_effect_payment_templates import fixed_effect_payment_spec
        from quorune.compiler.impulse_access_templates import fixed_impulse_access_effect_template
        from quorune.object_query import ObjectQueryResult
        from quorune.rules.fixed_effect_payment_shapes import (
            fixed_effect_payment_node_capabilities, fixed_payment_result_capabilities,
        )
        from quorune.semantic_choices.context import SnapshotSemanticChoiceQuery
        from quorune.semantic_choices.defaults import default_semantic_choice_registry
        from quorune.semantic_runtime.values import resolve_semantic_value

        price = fixed_effect_payment_spec("sacrifice another creature")
        self.assertEqual(6, price.schema_version)
        self.assertEqual("$source.zone_object", price.predicate.exclude_ref)
        leaf = fixed_impulse_access_effect_template(
            "Exile the top card of your library. You may play that card this turn."
        )
        self.assertIsNotNone(leaf)
        impulse, = leaf.compiled()[1]
        self.assertEqual({"op": "fixed_impulse_access", "count": 1, "player": "$controller",
                          "duration": "until_end_of_turn"}, impulse)
        counter = {"op": "place_counters", "card": "$source.zone_object", "source": "$source",
                   "amount": 1, "counter": "+1/+1"}
        wrapper = {"op": "offer_optional_mana_payment", "player": "$controller",
                   "schema_version": 2, "payment": price.to_dict(), "effects": [counter, impulse]}
        mechanics = ("fixed-effect-clause-sequence", "cr-122-counters", "fixed-impulse-access")
        children = fixed_payment_result_capabilities(effects=(counter, impulse), target_schema=None,
                                                     mechanic_ids=mechanics)
        required = {"resolution.effect_sequence.fixed_clauses", "counter.producer.fixed_effect",
                    "zone.impulse_access.fixed"}
        self.assertTrue(required <= set(children), children)
        payment = fixed_effect_payment_node_capabilities(
            effects=(wrapper,), target_schema=None, mechanic_ids=("fixed-optional-mana-payment", *mechanics),
        )
        self.assertTrue(required | {"cost.sacrifice.another_fixed_resolution"} <= set(payment), payment)
        owner = default_semantic_choice_registry().handler_for_operation(wrapper["op"])
        actor = ObjectQueryResult("body", "PAY", "Payment", "B", "A", "battlefield",
                                  types=("creature",), logical_object_id="body@1")
        query = SnapshotSemanticChoiceQuery(("A", "B"), ("A", "B"), object_rows=(actor,))
        context = payment_native.payment_context(query=query)
        for zone, identity, recipient in (
            ("battlefield", "source@1", "SOURCE"), ("graveyard", "source@2", None),
            ("battlefield", "source@3", None),
        ):
            with self.subTest(zone=zone, identity=identity):
                source = SimpleNamespace(ref="SOURCE", zone=zone, phased_out=False, logical_object_id=identity)
                host = SimpleNamespace(state=SimpleNamespace(cards={"source": source}),
                                       _stack_source_ref=lambda item: source.ref)
                item = SimpleNamespace(controller="A", source_object_id="source",
                                       context={"source_logical_object_id": "source@1"})
                bound = resolve_semantic_value(host, wrapper, item)
                self.assertEqual(recipient, bound["effects"][0]["card"])
                prepared = owner.prepare(bound, context)
                self.assertEqual(("PAY",), tuple(prepared.request.choice.legal_refs))
                continuation = payment_native.payment_continuation(prepared.continuation_effect)
                declined = owner.complete(continuation, {"cards": []}, query)
                self.assertFalse(declined.intents or declined.prepend_effects)
                paid = owner.complete(continuation, {"cards": ["PAY"]}, query)
                sacrifice, = paid.intents
                self.assertEqual(("PAY",), sacrifice.object_refs)
                self.assertEqual(["place_counters", "fixed_impulse_access"],
                                 [effect["op"] for effect in paid.prepend_effects])
                self.assertEqual(recipient, paid.prepend_effects[0]["card"])
                self.assertEqual("A", paid.prepend_effects[1]["player"])

    def test_cost_clause_stays_whole_and_ordinary_optional_counter_keeps_legacy_shape(self):
        registry = load_default_capability_registry()
        for prefix, operation in (
            ('you may sacrifice another creature. If you do, ', 'offer_optional_mana_payment'),
            ('you may discard a card. If you do, ', 'offer_optional_effect'),
            ('you may pay {1}. If you do, ', 'offer_optional_mana_payment'),
            ('you may ', 'offer_optional_counter_placement'),
        ):
            with self.subTest(prefix=prefix):
                ir = compile_oracle_card(query_record('Whenever this creature attacks, ' + prefix +
                    'put a +1/+1 counter on this creature.'), capability_registry=registry)
                self.assertEqual('exact', ir.status, ir.material_residuals)
                effect = ir.faces[0].nodes[0].effects[0]
                self.assertEqual(operation, effect['op'])
                if prefix.startswith('you may discard'):
                    self.assertEqual('$controller',effect['player'])
                    effect,=effect['effects']
                    self.assertEqual('offer_optional_mana_payment',effect['op'])
                    self.assertEqual(2,effect['schema_version'])
                    self.assertEqual(8,effect['payment']['schema_version'])
                    self.assertEqual('discard',effect['payment']['kind'])
                    self.assertEqual(1,effect['payment']['amount'])
                    self.assertEqual(['hand'],effect['payment']['predicate']['zones'])
                    self.assertEqual('$controller',effect['payment']['predicate']['owner'])
                counter = effect.get('effects', [effect.get('effect')])[0]
                self.assertEqual('place_counters', counter['op'])
                self.assertEqual('$source.zone_object', counter['card'])
                if prefix.startswith('you may sacrifice'):
                    self.assertEqual(6, effect['payment']['schema_version'])
                    self.assertEqual('$source.zone_object', effect['payment']['predicate']['exclude_ref'])
                if prefix.startswith('you may pay'):
                    self.assertNotIn('schema_version', effect)

    def test_unknown_costs_results_and_siblings_remain_residual(self):
        registry = load_default_capability_registry()
        for body in ('You may rewrite history. If you do, put a +1/+1 counter on this creature.',
                     'You may sacrifice another creature with a mystery quality. If you do, put a +1/+1 counter on this creature.',
                     'You may sacrifice another creature. If you do, put a remembered counter on the prophecy.',
                     'You may sacrifice another creature. If you do, put a +1/+1 counter on this creature. Rewrite history.'):
            ir = compile_oracle_card(query_record('Whenever this creature attacks, ' + body), capability_registry=registry)
            self.assertNotEqual('exact', ir.status)
            self.assertTrue(ir.material_residuals)

    def test_restoring_optional_result_misclassification_is_killed(self):
        record = query_record('Whenever this creature attacks, you may sacrifice another creature. '
            'If you do, put a +1/+1 counter on this creature.')
        registry = load_default_capability_registry()
        self.assertEqual('exact', compile_oracle_card(record, capability_registry=registry).status)
        with patch('quorune.compiler.fixed_effect_payment_templates.is_optional_resolution_payment', return_value=False):
            self.assertNotEqual('exact', compile_oracle_card(record, capability_registry=registry).status)

    def test_verified_cost_and_counter_withdrawal_preserve_unrelated_results(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        declaration = read_evidence_document(ROOT/'platform/capability-evidence-declarations.json')
        discovered = set(discover_tests(ROOT).values())
        for omitted in ('cost.sacrifice.another_fixed_resolution', 'counter.placement.quantity_replacement',
                        'variant.monarch.designate'):
            value = deepcopy(raw)
            next(row for row in value['capabilities'] if row['id']==omitted).update(
                status='blocked', blockers=['tested result/payment owner withdrawal'])
            registry = build_verified_capability_registry(value, declaration_source=declaration, discovered_test_ids=discovered)
            text = 'Whenever this creature attacks, you may sacrifice another creature. If you do, put a +1/+1 counter on this creature.'
            ir = compile_oracle_card(query_record(text), capability_registry=registry)
            self.assertEqual(omitted=='variant.monarch.designate', ir.status=='exact')
            control = compile_oracle_card(query_record('Whenever this creature attacks, draw a card.'), capability_registry=registry)
            self.assertEqual('exact', control.status)


class RedcapUpkeepSacrificeTests(InheritedNativeFixture, unittest.TestCase):
    NAME = "Redcap Gutter-Dweller"
    OID = "ada48353-4c86-44d6-83a5-e7e3c703b948"
    PROFILE = "commander_review"

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Upkeep sacrifice", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _scene(self, seed, *, top="Forest", hand=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        redcap = self.add(game.engine, "Redcap Gutter-Dweller", zone="hand" if hand else "battlefield")
        self.assertEqual(self.OID, redcap.oracle_id)
        self.assert_closed(game, redcap)
        card = self.add(game.engine, top, zone="library", ref="upkeep-top")
        card.known_to.clear()
        card.revealed_to.clear()
        return game, redcap, card

    def _upkeep(self, game, source):
        self.enter_owner_upkeep(game)
        item, = game.state.stack
        self.assertEqual(("triggered_ability", source.object_id, "A", "step.begin"),
                         (item.kind, item.source_object_id, item.controller, item.context["event"]))
        self.assertFalse(item.targets)
        self.assertEqual(source.logical_object_id, item.context["source_logical_object_id"])
        self.assertEqual("priority", game.state.pending_decision.kind)

    def _open(self, game):
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual("offer_optional_mana_payment", ctx["operation"])
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertIsNone(game.packet(viewer, full=True)["decision"])
        return set(ctx["legal_actions"][0]["choice_schema"]["legal_refs"])

    def _reject(self, game, actor, command):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + actor, command)

    def _choose(self, game, *cards):
        import scenario_protocol_fixture as scenario

        return scenario.accepted_action(self, game.act, "pilot:A",
                                        {"action_id": "choose", "cards": [card.ref for card in cards]})

    def _exiled(self, game, card):
        current = game.state.cards[card.object_id]
        self.assertEqual("exile", current.zone)
        access = current.annotations["temporary_play_permission"]
        self.assertEqual(("A", "exile", "until_end_of_turn", False),
                         (access["player"], access["zone"], access["duration"], access["without_mana_cost"]))
        self.assertEqual(game.state.turn_sequence, access["turn_sequence"])
        receipts = [e for e in game.state.events if e.code == "library.impulse_access"
                    and card.ref in e.details["objects"]]
        self.assertEqual(1, len(receipts))
        self.assertEqual([card.ref], list(receipts[0].details["objects"]))
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertIn(card.ref, json.dumps(game.packet(viewer, full=True)))

    def _rats(self, game):
        return [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token
                and "rat" in game.engine._effective_type_parts(card)[1]]

    def test_original_menace_and_rat_entries(self):
        import scenario_protocol_fixture as scenario

        for branch in ("menace", "rat blocks", "pay with token"):
            with self.subTest(branch=branch):
                game, source, top = self._scene(319100, hand=True)
                haste = self.add(game.engine, "Fervor")
                first = self.add(game.engine, "Grizzly Bears", seat="B", ref="first-blocker")
                second = self.add(game.engine, "Grizzly Bears", seat="B", ref="second-blocker")
                first.acquired_control_turn_count = second.acquired_control_turn_count = -1
                scenario.prepare_checkpoint(self, game, source, haste, mana={"C": 2, "R": 2})
                self.cast_for(game, "A", source)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.resolve_top(game)
                self.assertEqual("permanent.enter", game.state.stack[-1].context["event"])
                self.assertIsNone(self.resolve(game))
                source = game.state.cards[source.object_id]
                self.assertIn("menace", game.engine._combat_keywords(source))
                rats = self._rats(game)
                self.assertEqual((2, 2), (len(rats), len({card.logical_object_id for card in rats})))
                for rat in rats:
                    self.assertEqual(("A", 1, 1), (rat.controller, game.engine._numeric_stat(rat.object_id, "power"),
                                                  game.engine._numeric_stat(rat.object_id, "toughness")))
                    self.assertEqual({"B"}, set(game.engine._effective_card_data(rat)["colors"]))
                if branch == "pay with token":
                    game = self.replay(game, load=True)
                    self._upkeep(game, game.state.cards[source.object_id])
                    self.assertEqual({card.ref for card in rats}, self._open(game))
                    self._choose(game, rats[0])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual([rats[1].ref], [card.ref for card in self._rats(game)])
                    self._exiled(game, top)
                elif branch == "menace":
                    self.attack(game, [(source, "B")])
                    self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
                    self._reject(game, "B", {"action_id": "block", "blocks": {first.ref: source.ref}})
                    scenario.accepted_action(self, game.act, "pilot:B", {
                        "action_id": "block", "blocks": {first.ref: source.ref, second.ref: source.ref},
                    })
                    self.assertCountEqual((first.object_id, second.object_id), game.state.combat.blockers[source.object_id])
                else:
                    self.attack(game, [(rats[0], "C")])
                    self.until(game, lambda s: s.state.active_player == "B" and s.state.pending_decision.kind == "combat.attackers")
                    scenario.accepted_action(self, game.act, "pilot:B",
                                             {"action_id": "attack", "attackers": {first.ref: "A"}})
                    self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
                    self._reject(game, "A", {"action_id": "block", "blocks": {rats[1].ref: first.ref}})
                    scenario.accepted_action(self, game.act, "pilot:A",
                                             {"action_id": "block", "blocks": {source.ref: first.ref}})
                self.replay(game, load=True)

    def test_controller_upkeep_pay_or_decline(self):
        for pay in (False, True):
            with self.subTest(pay=pay):
                game, source, top = self._scene(319110 + int(pay))
                cost = self.add(game.engine, "Grizzly Bears", ref="price")
                foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="opposing-creature")
                private = self.add(game.engine, "Island", seat="C", zone="hand", ref="undisclosed-hand")
                self.add(game.engine, "Redcap Gutter-Dweller", seat="B", ref="nonactive-source")
                self._upkeep(game, source)
                self.assertEqual({cost.ref}, self._open(game))
                if pay:
                    stale = self.replay(game, load=True)
                    prior = stale.state.cards[cost.object_id].logical_object_id
                    stale.engine.move_card(cost.object_id, "hand", reason="Stale payment")
                    stale.engine.move_card(cost.object_id, "battlefield", reason="New object")
                    self.assertNotEqual(prior, stale.state.cards[cost.object_id].logical_object_id)
                    self._reject(stale, "A", {"action_id": "choose", "cards": [cost.ref]})
                for who, cards in (("B", [cost.ref]), ("A", [foreign.ref]), ("A", [source.ref]),
                                   ("A", [cost.ref, cost.ref]), ("A", ["stale-object"])):
                    self._reject(game, who, {"action_id": "choose", "cards": cards})
                self.assertNotIn(top.ref, json.dumps(game.packet("pilot:B", full=True)))
                game = self.replay(game, load=True)
                self._choose(game, *([cost] if pay else []))
                self.assertIsNone(self.resolve(game))
                self._reject(game, "A", {"action_id": "choose", "cards": [cost.ref]})
                self.assertEqual("graveyard" if pay else "battlefield", game.state.cards[cost.object_id].zone)
                self.assertEqual(int(pay), game.state.cards[source.object_id].counters.get("+1/+1", 0))
                if pay:
                    self._exiled(game, top)
                else:
                    self.assertEqual("library", game.state.cards[top.object_id].zone)
                    self.assertFalse(any(e.code == "library.impulse_access" for e in game.state.events))
                for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                    self.assertNotIn(private.ref, json.dumps(game.packet(viewer, full=True)))
                self.replay(game, load=True)

    def test_another_creature_and_payment_replacement(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.sacrifice_prohibition_model import ResolvedSacrificeProhibition

        for redirect in (False, True):
            with self.subTest(redirect=redirect):
                game, source, top = self._scene(319120 + int(redirect))
                borrowed = self.add(game.engine, "Grizzly Bears", ref="borrowed")
                borrowed.owner = "B"
                protected = self.add(game.engine, "Giant Spider")
                if redirect:
                    self.assert_closed(game, self.add(game.engine, "Rest in Peace"))
                else:
                    self.assert_closed(game, self.add(game.engine, "Syr Konrad, the Grim", seat="B"))
                self._upkeep(game, source)
                commit_continuous_effect(game.state, ResolvedSacrificeProhibition(
                    "protected-price", game.engine._next_zone_timestamp(),
                    ContinuousObjectIdentity(protected.object_id, protected.logical_object_id),
                ))
                self.checkpoint(game)
                self.assertEqual({borrowed.ref}, self._open(game))
                self._reject(game, "A", {"action_id": "choose", "cards": [protected.ref]})
                before = game.state.players["A"].life
                self._choose(game, borrowed)
                self.assertIsNone(self.resolve(game))
                expected = "exile" if redirect else "graveyard"
                self.assertIn(borrowed.object_id, game.state.players["B"].zones[expected])
                self.assertEqual("battlefield", game.state.cards[protected.object_id].zone)
                self.assertEqual(before - int(not redirect), game.state.players["A"].life)
                self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
                self._exiled(game, top)
                self.replay(game, load=True)

    def test_departed_source_and_reentry(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                game, source, top = self._scene(319130 + int(blink))
                original = source.logical_object_id
                cost = self.add(game.engine, "Grizzly Bears")
                response = self.add(game.engine, "Cloudshift" if blink else "Unsummon", zone="hand")
                self.add(game.engine, "Plains" if blink else "Island")
                self._upkeep(game, source)
                self.cast_for(game, "A", response, [source.ref])
                refs = self._open(game)
                self.assertIn(cost.ref, refs)
                returned = game.state.cards[source.object_id]
                self.assertNotEqual(original, returned.logical_object_id)
                self.assertEqual("battlefield" if blink else "hand", returned.zone)
                self.assertEqual(blink, returned.ref in refs)
                game = self.replay(game, load=True)
                self._choose(game, cost)
                self.assertIsNone(self.resolve(game))
                self.assertFalse(game.state.cards[source.object_id].counters)
                self.assertEqual("graveyard", game.state.cards[cost.object_id].zone)
                self._exiled(game, top)
                self.replay(game, load=True)

    def test_counter_and_exile_resume_and_replay(self):
        import scenario_protocol_fixture as scenario

        for replacement, expected in (("Doubling Season", 2), ("Solemnity", 0)):
            with self.subTest(replacement=replacement):
                game, source, top = self._scene(319140 + expected)
                price = self.add(game.engine, "Grizzly Bears")
                self.assert_closed(game, self.add(game.engine, replacement))
                self._upkeep(game, source)
                self._open(game)
                self._choose(game, price)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[price.object_id].zone)
                self.assertEqual(expected, game.state.cards[source.object_id].counters.get("+1/+1", 0))
                self._exiled(game, top)
                self.replay(game, load=True)

        game, source, top = self._scene(319143)
        price = self.add(game.engine, "Grizzly Bears")
        self.add(game.engine, "Doubling Season")
        self.add(game.engine, "Hardened Scales")
        self._upkeep(game, source)
        self._open(game)
        self._choose(game, price)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        self.assertEqual("graveyard", game.state.cards[price.object_id].zone)
        self.assertFalse(game.state.cards[source.object_id].counters)
        self.assertEqual("library", game.state.cards[top.object_id].zone)
        self.assertFalse(any(e.code == "library.impulse_access" for e in game.state.events))
        self.assertNotIn(top.ref, json.dumps(game.packet("pilot:B", full=True)))
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        counts = []
        for option in options:
            resumed = self.replay(game, load=True)
            command = {"action_id": "choose", "replacement": option["id"]}
            self._reject(resumed, "B", command)
            scenario.accepted_action(self, resumed.act, "pilot:A", command)
            self.assertIsNone(self.resolve(resumed))
            self.assertEqual("graveyard", resumed.state.cards[price.object_id].zone)
            counts.append(resumed.state.cards[source.object_id].counters["+1/+1"])
            self._exiled(resumed, top)
            self.replay(resumed, load=True)
        self.assertCountEqual([3, 4], counts)

        with self.subTest(library="changed before resolution"):
            game, source, top = self._scene(319144)
            price = self.add(game.engine, "Grizzly Bears")
            drawn = self.add(game.engine, "Island", zone="library", ref="draw-before-exile")
            anchor = self.add(game.engine, "Giant Spider", zone="graveyard")
            response = self.add(game.engine, "Cremate", zone="hand")
            self.add(game.engine, "Swamp")
            self._upkeep(game, source)
            self.cast_for(game, "A", response, [anchor.ref])
            self._open(game)
            self.assertEqual("hand", game.state.cards[drawn.object_id].zone)
            self._choose(game, price)
            self.assertIsNone(self.resolve(game))
            self._exiled(game, top)
            self.assertNotIn("temporary_play_permission", game.state.cards[drawn.object_id].annotations)
            self.replay(game, load=True)

        with self.subTest(library="empty"):
            game, source, top = self._scene(319145)
            price = self.add(game.engine, "Grizzly Bears")
            for oid in list(game.state.players["A"].zones["library"]):
                game.engine.move_card(oid, "exile", reason="Empty library setup")
            self._upkeep(game, source)
            self._open(game)
            self._choose(game, price)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("graveyard", game.state.cards[price.object_id].zone)
            self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
            self.assertNotIn("temporary_play_permission", game.state.cards[top.object_id].annotations)
            self.replay(game, load=True)

        with self.subTest(library="redirected"):
            from quorune.replacement.model import ReplacementClass, ReplacementEffect
            from quorune.replacement.operations import SetField
            from quorune.semantic_runtime import zone_replacements

            game, source, top = self._scene(319146)
            price = self.add(game.engine, "Grizzly Bears")
            self._upkeep(game, source)
            self._open(game)
            original = zone_replacements.collect_zone_change_replacement_effects
            replacement = ReplacementEffect(
                effect_id="fixture:redirect", source_id="fixture:redirect",
                event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
                conditions={"origin": {"eq": "library"}, "destination": {"eq": "exile"},
                            "logical_object_id": {"eq": top.logical_object_id}},
                operations=(SetField("destination", "graveyard"),),
            )

            def redirect(host, **kwargs):
                return (*original(host, **kwargs), replacement)

            with patch.object(zone_replacements, "collect_zone_change_replacement_effects", redirect):
                self._choose(game, price)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
                self.assertEqual("graveyard", game.state.cards[top.object_id].zone)
                self.assertNotIn("temporary_play_permission", game.state.cards[top.object_id].annotations)
                self.replay(game, load=True)

    def test_one_card_permission_and_expiry(self):
        import scenario_protocol_fixture as scenario

        for index, branch in enumerate(("land", "spell", "new incarnation", "cleanup", "lost target")):
            with self.subTest(access=branch):
                name = "Forest" if branch == "land" else "Lightning Bolt"
                game, source, top = self._scene(319150 + index, top=name)
                price = self.add(game.engine, "Grizzly Bears")
                other = self.add(game.engine, name, zone="exile", ref="unrelated-exile")
                if branch != "land":
                    red = self.add(game.engine, "Mountain")
                if branch == "lost target":
                    target = self.add(game.engine, "Grizzly Bears", seat="B", ref="bolt-target")
                    bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                    self.add(game.engine, "Island", seat="B")
                if branch == "new incarnation":
                    self.add(game.engine, "Plains")
                    self.add(game.engine, "Swamp")
                    pull = self.add(game.engine, "Pull from Eternity", zone="hand")
                    cremate = self.add(game.engine, "Cremate", zone="hand")
                self._upkeep(game, source)
                self._open(game)
                self._choose(game, price)
                self.assertIsNone(self.resolve(game))
                self._exiled(game, top)
                game = self.replay(game, load=True)
                self.assertNotIn("temporary_play_permission", game.state.cards[other.object_id].annotations)
                self.priority(game, "A")
                if branch == "land":
                    play = {"action_id": "play-land:" + top.ref}
                    self._reject(game, "A", play)
                    self.until(game, lambda s: s.state.phase == "precombat_main")
                    self._reject(game, "A", {"action_id": "play-land:" + other.ref})
                    scenario.accepted_action(self, game.act, "pilot:A", play)
                    self.assertEqual("battlefield", game.state.cards[top.object_id].zone)
                    self.assertEqual(0, game.state.players["A"].land_plays_remaining)
                elif branch == "spell":
                    command = {"action_id": "cast:" + top.ref, "pay": "auto", "targets": ["B"]}
                    self._reject(game, "B", command)
                    self._reject(game, "A", {**command, "targets": ["unknown"]})
                    self._reject(game, "A", {**command, "action_id": "cast:" + other.ref})
                    before = game.state.players["B"].life
                    scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertTrue(game.state.cards[red.object_id].tapped)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(before - 3, game.state.players["B"].life)
                elif branch == "lost target":
                    before = game.state.players["B"].life
                    self.cast_for(game, "A", top, [target.ref])
                    self.assertTrue(game.state.cards[red.object_id].tapped)
                    self.assertNotIn("temporary_play_permission", game.state.cards[top.object_id].annotations)
                    self.cast_for(game, "B", bounce, [target.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[target.object_id].zone)
                    self.assertEqual(top.object_id, game.state.stack[-1].card_object_id)
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[top.object_id].zone)
                    self.assertEqual(before, game.state.players["B"].life)
                    self.assertTrue(game.state.cards[red.object_id].tapped)
                    self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                    self._reject(game, "A", {"action_id": "cast:" + top.ref, "pay": "auto", "targets": ["B"]})
                elif branch == "new incarnation":
                    old = game.state.cards[top.object_id].logical_object_id
                    self.cast_for(game, "A", pull, [top.ref])
                    self.assertIsNone(self.resolve(game))
                    self.cast_for(game, "A", cremate, [top.ref])
                    self.assertIsNone(self.resolve(game))
                    current = game.state.cards[top.object_id]
                    self.assertEqual("exile", current.zone)
                    self.assertNotEqual(old, current.logical_object_id)
                    self.priority(game, "A")
                    self._reject(game, "A", {"action_id": "cast:" + top.ref, "pay": "auto", "targets": ["B"]})
                else:
                    # Check end-step access before handling the mandatory cleanup discard.
                    self.until(game, lambda s: s.state.step == "end_step")
                    self._exiled(game, top)
                    self.until(game, lambda s: s.state.pending_decision.kind == "cleanup.discard")
                    self.assertEqual(["pilot:A"], game.pending_principals())
                    choice = game.packet("pilot:A", full=True)["decision"]["ctx"]
                    self.assertGreater(choice["count"], 0)
                    cards = [card["id"] for card in choice["hand"][:choice["count"]]]
                    command = {"action_id": "discard", "cards": cards}
                    self._reject(game, "B", command)
                    scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertEqual(7, len(game.state.players["A"].zones["hand"]))
                    self.until(game, lambda s: s.state.active_player == "B" and s.state.step == "upkeep")
                    self.priority(game, "A")
                    self.assertFalse(game.state.cards[red.object_id].tapped)
                    self._reject(game, "A", {"action_id": "cast:" + top.ref, "pay": "auto", "targets": ["B"]})
                self.assertNotIn("temporary_play_permission", game.state.cards[top.object_id].annotations)
                self.replay(game, load=True)

    def test_exact_shape_denial_and_withdrawal(self):
        from dataclasses import replace
        from capability_evidence_support import build_verified_capability_registry
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.rules.fixed_effect_payment_shapes import UPKEEP_COUNTER_IMPULSE
        from scripts.update_capability_evidence import discover_tests
        from test_controller_creature_keyword_absence import register_card

        record = self.db.lookup(self.NAME, fuzzy=False)
        self.assertEqual(self.OID, record.oracle_id)
        self.assertEqual(2, len(self.db.rulings(record)))
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=self.PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        menace, entry, upkeep = ir.faces[0].nodes
        self.assertTrue(all(n.exact and n.lowerable for n in (menace, entry, upkeep)))
        self.assertEqual(("printed-keyword-list-v1", "create-fixed-creature-token-v2", "fixed-counter-step-trigger-v1"),
                         (menace.template_id, entry.template_id, upkeep.template_id))
        text = record.oracle_text.splitlines()[-1]
        self.assertEqual(text, upkeep.text)
        report, registered = register_card(self.db, self.registry, self.NAME)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        programs = registered.programs_for_oracle(self.OID)
        self.assertEqual({"static:front:n1", "trigger:front:n2", "trigger:front:n3"}, {p.ability_id for p in programs})
        program, = (p for p in programs if p.event == "step.begin")
        self.assertIsNone(program.target_schema)
        self.assertFalse(program.requires_arbiter)
        self.assertEqual({"all": [{"field": "player", "op": "eq", "value": "$source.controller"},
                                  {"field": "step", "op": "eq", "value": "upkeep"}]}, program.event_condition)
        wrapper, = program.effects
        self.assertEqual(("offer_optional_mana_payment", 2, "$controller"),
                         (wrapper["op"], wrapper["schema_version"], wrapper["player"]))
        price = wrapper["payment"]
        self.assertEqual(("sacrifice", 6, "$source.zone_object"),
                         (price["kind"], price["schema_version"], price["predicate"]["exclude_ref"]))
        self.assertEqual([
            {"op": "place_counters", "card": "$source.zone_object", "source": "$source",
             "counter": "+1/+1", "amount": 1},
            {"op": "fixed_impulse_access", "player": "$controller", "count": 1, "duration": "until_end_of_turn"},
        ], wrapper["effects"])
        for prior, replacement in (("your upkeep", "each upkeep"), ("your upkeep", "your end step"),
                                   ("If you do", "When you do"), ("another creature", "a creature"),
                                   ("this turn.", "until the end of your next turn."),
                                   ("this turn.", "this turn. Draw a card.")):
            with self.subTest(changed=replacement):
                ir = compile_oracle_card(query_record(text.replace(prior, replacement)),
                                         capability_registry=self.registry, capability_profile=self.PROFILE)
                self.assertFalse(any(UPKEEP_COUNTER_IMPULSE in n.capability_dependencies for n in ir.faces[0].nodes))

        def bind(value):
            return bind_semantic_program_runtime(value, capability_registry=self.registry, profile=self.PROFILE)

        for mutation in ("cost version", "self", "extra charge", "reverse", "omit", "counter", "owner", "expiry",
                         "quantity", "new source", "extra", "wrapper version", "free"):
            with self.subTest(mutation=mutation):
                altered = deepcopy(wrapper)
                counter, impulse = altered["effects"]
                if mutation == "cost version":
                    altered["payment"]["schema_version"] = 2
                elif mutation == "self":
                    altered["payment"]["predicate"].pop("exclude_ref")
                elif mutation == "extra charge":
                    altered["payment"]["amount"] = 2
                elif mutation == "reverse":
                    altered["effects"].reverse()
                elif mutation == "omit":
                    altered["effects"].pop()
                elif mutation == "counter":
                    counter["amount"] = True
                elif mutation == "owner":
                    impulse["player"] = "B"
                elif mutation == "expiry":
                    impulse["duration"] = "until_end_of_next_turn"
                elif mutation == "quantity":
                    impulse["count"] = 2
                elif mutation == "new source":
                    counter["card"] = "$source"
                elif mutation == "extra":
                    altered["effects"].append(deepcopy(impulse))
                elif mutation == "wrapper version":
                    altered["schema_version"] = True
                else:
                    impulse["without_mana_cost"] = True
                self.assertFalse(bind(replace(program, effects=[altered]))["strict"])
        for field, value in (("active_zone", "graveyard"), ("event", "creature.attacks"),
                             ("event_condition", {"field": "step", "op": "eq", "value": "upkeep"}),
                             ("target_schema", {"count": 1})):
            with self.subTest(changed_field=field):
                self.assertFalse(bind(replace(program, **{field: value}))["strict"])

        required = {UPKEEP_COUNTER_IMPULSE, "cost.sacrifice.another_fixed_resolution",
                    "effect.choice.optional_fixed_mana_payment", "resolution.effect_sequence.fixed_clauses",
                    "counter.producer.fixed_effect", "counter.placement.quantity_replacement",
                    "zone.impulse_access.fixed", "zone.change.destination_replacement", "trigger.placement.apnap"}
        self.assertTrue(required <= set(program.capability_dependencies))
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        document = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        for missing in sorted(required):
            with self.subTest(withdraw=missing):
                retained = [cap for cap in program.capability_dependencies if cap != missing]
                reduced = replace(program, capability_dependencies=retained,
                                  capability_closure=self.registry.closure(retained, profile=self.PROFILE).to_dict())
                denied = bind(reduced)
                self.assertFalse(denied["strict"], denied)
                self.assertIn("capability:undeclared_runtime_dependency:" + missing, denied["blockers"])
                changed = deepcopy(raw)
                next(row for row in changed["capabilities"] if row["id"] == missing).update(
                    status="blocked", blockers=["withdrawn upkeep supplier"],
                )
                without = build_verified_capability_registry(changed, declaration_source=document,
                                                             discovered_test_ids=discovered)
                compile_denied = compile_oracle_card(record, capability_registry=without, capability_profile=self.PROFILE)
                self.assertNotEqual("exact", compile_denied.status)
        self.assertTrue(bind(program)["strict"])
        with patch("quorune.compiler.optional_payment_templates.controller_upkeep_sacrifice_counter_impulse",
                   return_value=None) as removed:
            failed = compile_oracle_card(record, capability_registry=self.registry, capability_profile=self.PROFILE)
            self.assertTrue(removed.called)
            self.assertNotEqual("exact", failed.status)
            self.assertTrue(all(n.lowerable and n.exact for n in failed.faces[0].nodes[:2]))
        self.assertEqual("exact", compile_oracle_card(
            record, capability_registry=self.registry, capability_profile=self.PROFILE,
        ).status)

    def test_ordered_child_omissions_and_restore(self):
        from quorune.rules import impulse_spawn_settlement

        game, source, top = self._scene(319160)
        price = self.add(game.engine, "Grizzly Bears")
        self._upkeep(game, source)
        self._open(game)

        def outcome(s):
            return (s.state.cards[price.object_id].zone,
                    s.state.cards[source.object_id].counters.get("+1/+1", 0),
                    s.state.cards[top.object_id].zone)

        for name, owner, expected in (
            ("move_objects_simultaneously_intent", type(game.engine), "battlefield"),
            ("place_counters_intent", type(game.engine), 0),
            ("resolve_impulse_intent_with_delayed_settlement", impulse_spawn_settlement, "library"),
        ):
            with self.subTest(omission=name):
                changed = self.replay(game, load=True)
                # The impulse dispatcher returns (player, exiled_refs), unlike the two sink methods.
                empty = ("A", ()) if owner is impulse_spawn_settlement else ()
                with patch.object(owner, name, return_value=empty) as removed:
                    self._choose(changed, price)
                    self.assertIsNone(self.resolve(changed))
                self.assertTrue(removed.called)
                actual = outcome(changed)
                self.assertNotEqual(("graveyard", 1, "exile"), actual)
                if name == "move_objects_simultaneously_intent":
                    self.assertEqual(expected, actual[0])
                elif name == "place_counters_intent":
                    self.assertEqual(("graveyard", expected, "exile"), actual)
                else:
                    removed.assert_called_once()
                    intent = removed.call_args.args[1]
                    self.assertEqual(("A", 1), (intent.player, intent.count))
                    self.assertEqual(("graveyard", 1, expected), actual)
                    self.assertFalse(any(e.code == "library.impulse_access" for e in changed.state.events))
                    self.assertNotIn("temporary_play_permission", changed.state.cards[top.object_id].annotations)
        self._choose(game, price)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("graveyard", 1, "exile"), outcome(game))
        self._exiled(game, top)
        self.replay(game, load=True)


class OptionalCounterPaymentRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    begin_attack = payment_native.BoundEventPaymentRuntimeTests.begin_attack
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_text(encoding='utf-8'))
        base['cards'] = [row for row in base['cards'] if row['name'] in {'Generic Bound Commander','Generic Bound Plains'}]
        base['rulings'] = []
        base_path = Path(cls.temporary.name)/'synthetic-deck.json'
        base_path.write_text(json.dumps(base, ensure_ascii=False), encoding='utf-8', newline='\n')
        path = Path(cls.temporary.name)/'optional-counter-costs.sqlite3'
        build_fixture_database([base_path, ROOT/'tests/fixtures/optional-counter-payment-cards.json'], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Optional counter costs', [
            DeckEntry('Sliver Hivelord',1,'commander'), DeckEntry('Generic Bound Plains',30)],
            ['Sliver Hivelord'])

    def pay(self, session, refs, *, rejected=()):
        self.assertEqual('semantic.choice', session.state.pending_decision.kind)
        self.assertEqual(['A'], session.state.pending_decision.actors)
        schema = session.packet('pilot:A', full=True)['decision']['ctx']['legal_actions'][0]['choice_schema']
        for ref in refs:self.assertIn(ref, schema['legal_refs'])
        before = authoritative_state_hash(session.state)
        for actor, cards in (('B',list(refs)), *(('A',[ref]) for ref in rejected)):
            result = session.act('pilot:'+actor, {'action_id':'choose','cards':cards})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        result = session.act('pilot:A', {'action_id':'choose','cards':list(refs)})
        self.assertTrue(result.ok, result.summary)
        return session

    def private_replay(self, session, private):
        for seat in 'ABD':self.assertNotIn(private.ref, json.dumps(session.packet('pilot:'+seat, full=True)))
        return self.replay(session, load=True)

    def test_actual_hunter_sacrifice_counter_and_decline_preserve_order_and_replay(self):
        for offset, pay in enumerate((True,False)):
            with self.subTest(pay=pay):
                s = self.session(984_100+offset)
                source = self.add(s.engine, 'High-Society Hunter', ref='original-hunter')
                borrowed = self.add(s.engine, 'Grizzly Bears', ref='borrowed-cost');borrowed.owner = 'B'
                foreign = self.add(s.engine, 'Grizzly Bears', seat='B', ref='foreign-cost');foreign.owner = 'A'
                private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='counter-cost-private')
                self.assert_closed(s, source)
                source.acquired_control_turn_count = -1
                self.prepare(s);self.checkpoint(s)
                self.attack(s, [(source,'D')]);self.assertEqual('semantic.choice', self.resolve(s).kind)
                self.assertEqual('battlefield', s.state.cards[borrowed.object_id].zone)
                self.assertFalse(s.state.cards[source.object_id].counters)
                before_hand = len(s.state.players['A'].zones['hand'])
                s = self.pay(s, [borrowed.ref] if pay else [], rejected=(source.ref,foreign.ref))
                self.resolve(s)
                self.assertEqual(int(pay), s.state.cards[source.object_id].counters.get('+1/+1',0))
                self.assertEqual('graveyard' if pay else 'battlefield', s.state.cards[borrowed.object_id].zone)
                self.assertEqual(before_hand+int(pay), len(s.state.players['A'].zones['hand']))
                if pay:self.assertIn(borrowed.object_id, s.state.players['B'].zones['graveyard'])
                self.private_replay(s, private)

    def test_actual_merchants_draw_survives_blink_and_another_uses_source_incarnation(self):
        s = self.session(984_200)
        source = self.add(s.engine, 'Beetle-Headed Merchants', ref='original-merchants')
        payment = self.add(s.engine, 'Ornithopter', ref='artifact-cost')
        blink = self.add(s.engine, 'Cloudshift', zone='hand')
        private = self.add(s.engine, 'Counterspell', seat='C', zone='hand', ref='blink-cost-private')
        self.assert_closed(s, source);self.assert_closed(s, blink)
        original_identity = source.logical_object_id
        source.acquired_control_turn_count = -1
        self.begin_attack(s, source, {'W':1})
        self.cast(s, 'A', blink, targets=[source.ref])
        self.assertEqual('semantic.choice', self.resolve(s).kind)
        returned = s.state.cards[source.object_id]
        self.assertNotEqual(original_identity, returned.logical_object_id)
        schema = s.packet('pilot:A', full=True)['decision']['ctx']['legal_actions'][0]['choice_schema']
        self.assertIn(returned.ref, schema['legal_refs'])
        before_hand = len(s.state.players['A'].zones['hand'])
        s = self.pay(s, [payment.ref])
        self.resolve(s)
        self.assertEqual('graveyard', s.state.cards[payment.object_id].zone)
        self.assertEqual(before_hand+1, len(s.state.players['A'].zones['hand']))
        self.assertEqual('battlefield', s.state.cards[source.object_id].zone)
        self.assertFalse(s.state.cards[source.object_id].counters)
        self.private_replay(s, private)
