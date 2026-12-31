from __future__ import annotations
from tests.engine_card_fixture_support import bind_witness_methods

"""Pinned CR400/608/303: exact private candidates and selected incarnation."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from common import ROOT
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_qualified_zone_event_queries import query_record
import test_bound_effect_programs as witnesses
from native_database_fixture import native_database_teardown, finish_bound_native_database
import scenario_protocol_fixture as scenario
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


SCOTT = "Chief Montgomery Scott"
SCOTT_ID = "07f9c121-8a12-4f28-ae89-ec71f073b9ba"
DUAL_TYPE = "Orbital Test Craft"


class HandEntryExpansionCompilerTests(unittest.TestCase):
    def test_hand_entry_artifact_historic_and_draw_prefix_preserve_queries(self):
        for text in ('You may put an artifact card from your hand onto the battlefield.',
            '{4}, {T}: You may put a historic permanent card from your hand onto the battlefield.',
            'Draw a card, then you may put a land card from your hand onto the battlefield tapped.'):
            card=replace(query_record(text),type_line='Artifact' if text.startswith('{') else 'Sorcery')
            ir=compile_oracle_card(card,capability_registry=load_default_capability_registry())
            self.assertEqual('exact',ir.status,text)
            effect=ir.faces[0].nodes[0].effects[-1]
            self.assertEqual('put_card_from_hand',effect['op'])
            if 'historic' in text:self.assertEqual('hand_entry_query_union',effect['query']['kind'])
        from quorune.hand_entry_queries import decode_hand_entry_queries,historic_hand_entry_query_descriptor,hand_entry_matches
        from quorune.object_query import ObjectQueryResult
        queries=decode_hand_entry_queries(historic_hand_entry_query_descriptor())
        for index,types,subtypes,supertypes,expected in [
            (1,('artifact','land'),(),(),True),(2,('enchantment',),('saga',),(),True),
            (3,('enchantment',),('aura',),('legendary',),True),(4,('sorcery',),(),('legendary',),False),
            (5,('creature',),('human',),(),False)]:
            row=ObjectQueryResult(object_id=str(index),ref=str(index),printed_name='Historic witness',owner='A',controller='A',
                zone='hand',types=types,subtypes=subtypes,supertypes=supertypes)
            self.assertEqual(expected,hand_entry_matches(row,queries))

    def test_committed_cave_life_compiles_with_independent_life_and_subtype_authority(self):
        from quorune.rules.hand_entry_followup import (
            HAND_ENTRY_SUBTYPE_LIFE_VERSION, HandEntrySubtypeLife, decode_hand_entry_followup,
        )

        body = (
            "Draw a card, then you may put a land card from your hand onto the battlefield. "
            "If you put a Cave onto the battlefield this way, you gain four life."
        )
        registry = load_default_capability_registry()
        record = replace(query_record(body), type_line="Sorcery")
        ir = compile_oracle_card(record, capability_registry=registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        draw, entry = node.effects
        self.assertEqual(("draw", "put_card_from_hand"), (draw["op"], entry["op"]))
        self.assertEqual(HAND_ENTRY_SUBTYPE_LIFE_VERSION, entry["schema_version"])
        self.assertEqual(HandEntrySubtypeLife("cave", 4), decode_hand_entry_followup(entry))
        self.assertTrue({"life.change.effect", "state_query.permanent.public_state_predicate",
                         "zone.move.fixed_private_hand_choice"}.issubset(node.capability_dependencies))
        with self.assertRaises(ValueError):
            decode_hand_entry_followup({**entry, "followup": {"land_subtype": "cave", "amount": True}})
        with self.assertRaises(ValueError):
            decode_hand_entry_followup({**entry, "tapped": True})
        for unsupported in (body.replace("Cave", "Gate"), body.replace("four", "X"),
                            body.replace("battlefield. If", "battlefield tapped. If")):
            bad = compile_oracle_card(replace(record, oracle_text=unsupported), capability_registry=registry)
            self.assertNotEqual("exact", bad.status, unsupported)

    def test_hand_entry_disjunction_schema_and_unsupported_tails_stay_closed(self):
        from quorune.hand_entry_queries import historic_hand_entry_query_descriptor,decode_hand_entry_queries
        descriptor=historic_hand_entry_query_descriptor()
        for change in ({'schema_version':True},{'extra':0},{'alternatives':descriptor['alternatives'][:2]}):
            with self.assertRaises(ValueError):decode_hand_entry_queries({**descriptor,**change})
        for text in ('Each player may put a creature card from their hand onto the battlefield.',
            'You may put a historic card from your hand onto the battlefield.',
            'You may put a creature card from your hand onto the battlefield with a +1/+1 counter on it.',
            'Draw a card, then you may put a land card from your hand onto the battlefield. You win the game.'):
            ir=compile_oracle_card(replace(query_record(text),type_line='Sorcery'),capability_registry=load_default_capability_registry())
            self.assertNotEqual('exact',ir.status,text)


@bind_witness_methods(witnesses.BoundEffectProgramRuntimeTests, "session", "add", "ready", "checkpoint", "resolve", "replay")
class HandEntryExpansionRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'hand.sqlite3'
        from fixture_db_support import write_fixture_card_subset
        from scripts.build_test_database import _card_payload

        fixtures = ROOT / "tests/fixtures"
        folder = Path(cls.temporary.name)
        dual = replace(witnesses.record("", "Artifact Creature — Spacecraft Construct"), name=DUAL_TYPE,
                       oracle_id="00000000-0000-4000-8000-000000287052")
        synthetic = folder / "dual-type.json"
        synthetic.write_text(json.dumps({"schema_version": 1, "cards": [_card_payload(dual)]}), encoding="utf8")
        subsets = [
            write_fixture_card_subset(fixtures, folder, filename, names)
            for filename, names in (
                ("pinned-ci-backfill-part-01-cards.json", {SCOTT, "Containment Priest"}),
                ("shared-card-records.json", {"Fervor", "Suppression Field"}),
                ("private-hand-collection-cards.json", {"Generic Collection Counter", "Generic Collection Watcher"}),
                ("activation-paid-sacrifice-stat-cards.json", {"Stifle"}),
                ("station-symbol-cards.json", {"Galvanizing Sawship"}),
                ("landfall-plains-return-cards.json", {"Strip Mine"}),
                ("draw-discard-replacement-cards.json", {"Island"}),
            )
        ]
        build_fixture_database([fixtures / "bound-effect-program-cards.json", fixtures / "hand-entry-expansion-cards.json",
                                fixtures / "riot-cards.json", synthetic, *subsets], path)
        finish_bound_native_database(cls, path, deck_name='Hand entry witness')
    tearDownClass = native_database_teardown()

    def _deployment_game(self, seed, lands=()):
        game = self.session(seed)
        engine = game.engine
        for oid in tuple(game.state.players["A"].zones["hand"]):
            engine.move_card(oid, "library", log=False)
        source = self.add(engine, SCOTT, ref="crew-chief")
        self.assertEqual(SCOTT_ID, source.oracle_id)
        source.acquired_control_turn_count = -1
        for index, name in enumerate(lands):
            self.add(engine, name, ref=f"controlled-land-{index}")
        return game, source

    def _activate_deployment(self, game, source, *, available=6):
        offer = self.ready(game, source, {"C": available})
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertEqual([offer["id"]], [row["id"] for row in actions
                                        if row["id"].startswith(f"activate:{source.ref}:")])
        self.assertFalse(offer.get("mana_ability"))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
        ability, = game.state.stack
        self.assertEqual(("activated_ability", "A", source.object_id),
                         (ability.kind, ability.controller, ability.source_object_id))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertEqual("priority", game.state.pending_decision.kind)
        return ability

    def _deployment_response(self, game, response, target):
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "pass"})
        legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in legal if row.get("card") == response.ref)
        scenario.accepted_action(self, game.act, "pilot:B",
                                 {"action_id": offer["id"], "pay": "auto", "targets": [target.ref]})

    def _select_entrant(self, game, card, *, first_replacement=None):
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "card": card.ref})
        # Several independent entry effects may require the affected controller's order.
        for _ in range(8):
            pending = game.state.pending_decision
            if pending is None or pending.kind != "replacement.order":
                self.assertIsNone(first_replacement, "Expected an entry replacement order choice")
                return game.state.cards[card.object_id]
            principal, = game.pending_principals()
            self.assertEqual("pilot:A", principal)
            options = game.packet(principal, full=True)["decision"]["ctx"]["options"]
            selected = options[0]["id"]
            if first_replacement is not None:
                self.assertEqual(2, len(options))
                for prefix in ("replacement.zone.self-entry-counter.v1:", "replacement.counter.quantity."):
                    self.assertEqual(1, sum(row["id"].startswith(prefix) for row in options))
                selected, = (row["id"] for row in options if row["id"].startswith(first_replacement))
                first_replacement = None
            scenario.accepted_action(self, game.act, principal,
                                     {"action_id": "choose", "replacement": selected})
        self.fail("Entry replacement choices did not finish")

    def test_private_entry_activation_costs_and_priority(self):
        from common import prepare_fixture_main_phase
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.rules.hand_entry_followup import distinct_land_entry_runtime_dependencies

        from inherited_composition_fixture import InheritedNativeFixture
        from quorune.compiler import activation_paid_sacrifice_results as compiler

        record = self.db.by_oracle_id(SCOTT_ID)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(record, **options).status)
        with patch.object(compiler, "_distinct_land_counter_activation", return_value=None) as omitted:
            missing = compile_oracle_card(record, **options)
            self.assertTrue(omitted.called)
            self.assertNotEqual("exact", missing.status)
            self.assertFalse(any(n.lowerable for f in missing.faces for n in f.nodes))
        self.assertEqual("exact", compile_oracle_card(record, **options).status)
        for authority in (
            "activation.hand_to_battlefield.creature_or_spacecraft_distinct_land_counters",
            "counter.producer.distinct_land_hand_entry", "quantity_expression.distinct_public_names",
            "zone.move.fixed_private_hand_choice", "zone.change.destination_replacement",
            "counter.placement.quantity_replacement", "activation.mana_cost.static_generic",
            "activation.tap_untap_cost.haste",
        ):
            with self.subTest(withdrawn=authority):
                InheritedNativeFixture.assert_shared_capability_required(self, SCOTT_ID, authority)

        # An actual static price modifier changes the live quote, not the printed six.
        # Haste permits the same-turn tap, but cannot waive the additional generic cost.
        for amount in (6, 8):
            with self.subTest(taxed_mana=amount):
                game, source = self._deployment_game(287059)
                source.acquired_control_turn_count = game.state.players["A"].turns_begun
                self.add(game.engine, "Fervor")
                self.add(game.engine, "Suppression Field", seat="B")
                body = self.add(game.engine, "Generic Bound Body", zone="hand")
                if amount == 6:
                    game.state.players["A"].mana_pool["C"] = amount
                    prepare_fixture_main_phase(game, "A")
                    self.checkpoint(game)
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    self.assertFalse([a for a in actions if a["id"].startswith(f"activate:{source.ref}:")])
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:A", {"action_id": f"activate:{source.ref}:ab1", "pay": "auto"},
                    )
                    self.assertFalse(game.state.cards[source.object_id].tapped)
                else:
                    self._activate_deployment(game, source, available=amount)
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    entered = self._select_entrant(game, body)
                    self.assertEqual("battlefield", entered.zone)
                    self.assertFalse(entered.counters)
                self.replay(game, load=True)

        for invalid in ("summoning sickness", "tapped", "short mana"):
            with self.subTest(invalid=invalid):
                game, source = self._deployment_game(287051)
                if invalid == "summoning sickness":
                    source.acquired_control_turn_count = game.state.players["A"].turns_begun
                source.tapped = invalid == "tapped"
                game.state.players["A"].mana_pool["C"] = 5 if invalid == "short mana" else 6
                prepare_fixture_main_phase(game, "A")
                self.checkpoint(game)
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                self.assertFalse([row for row in actions if row["id"].startswith(f"activate:{source.ref}:")])
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:A", {"action_id": f"activate:{source.ref}:ab1", "pay": "auto"},
                )
                self.replay(game, load=True)

        game, source = self._deployment_game(287052)
        candidate = self.add(game.engine, "Generic Bound Body", zone="hand")
        denial = self.add(game.engine, "Stifle", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        program = compile_best_available_card_program(
            self.db, self.db.lookup(SCOTT), semantic_registry=game.engine.semantics,
            capability_registry=self.registry, capability_profile="commander_review",
        )
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(binding["strict_capability_ready"])
        ability, = game.engine.semantics.programs_for_oracle(SCOTT_ID)
        self.assertTrue(distinct_land_entry_runtime_dependencies(ability))
        effect, = ability.effects
        for change in ({"effects": [{**effect, "tapped": True}]}, {"effects": []},
                       {"event": "resolve"}, {"cost_schema": {**ability.cost_schema, "tap_source": False}},
                       {"target_schema": {"count": 1}}, {"handlers": []}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                distinct_land_entry_runtime_dependencies(replace(ability, **change))

        item = self._activate_deployment(game, source)
        self.assertNotIn(candidate.ref, json.dumps(game.packet("pilot:B", full=True)))
        self._deployment_response(game, denial, item)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertEqual("hand", game.state.cards[candidate.object_id].zone)
        self.replay(game, load=True)

    def test_creature_or_spacecraft_entry_is_optional_and_private(self):
        for mode in ("empty", "decline", "removed"):
            with self.subTest(mode=mode):
                game, source = self._deployment_game(287053, ("Forest",))
                if mode != "empty":
                    body = self.add(game.engine, "Generic Bound Body", zone="hand")
                    ship = self.add(game.engine, "Galvanizing Sawship", zone="hand")
                    artifact = self.add(game.engine, "Generic Hand Artifact", zone="hand")
                    foreign = self.add(game.engine, "Generic Bound Body", seat="C", zone="hand", ref="foreign-body")
                if mode == "removed":
                    removal = self.add(game.engine, "Murder", seat="B", zone="hand")
                    game.state.players["B"].mana_pool.update({"B": 2, "C": 1})
                self._activate_deployment(game, source)
                if mode == "removed":
                    self._deployment_response(game, removal, source)
                pending = self.resolve(game)
                if mode == "empty":
                    self.assertIsNone(pending)
                else:
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    own = game.packet("pilot:A", full=True)["decision"]
                    self.assertEqual({body.ref, ship.ref}, {row["id"] for row in own["ctx"]["objects"]})
                    self.assertNotIn(foreign.ref, json.dumps(own))
                    for seat in "BCD":
                        packet = game.packet("pilot:" + seat, full=True)
                        self.assertIsNone(packet["decision"])
                        for card in (body, ship, artifact):
                            self.assertNotIn(card.ref, json.dumps(packet))
                    if mode == "decline":
                        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose"})
                        self.assertTrue(game.state.cards[source.object_id].tapped)
                        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                        self.assertEqual("hand", game.state.cards[body.object_id].zone)
                    else:
                        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                        entered = self._select_entrant(game, body)
                        self.assertEqual(("battlefield", "A", False), (entered.zone, entered.controller, entered.tapped))
                        self.assertEqual(1, entered.counters.get("+1/+1"))
                    self.assertEqual("hand", game.state.cards[ship.object_id].zone)
                    self.assertFalse(game.state.stack)
                self.replay(game, load=True)

    def test_hand_entry_counts_distinct_lands_at_resolution(self):
        observed = set()
        for mode, lands, expected in (("none", (), 0), ("duplicate", ("Forest", "Forest", "Island"), 2),
                                      ("removed", ("Forest", "Forest", "Island"), 1)):
            with self.subTest(mode=mode):
                game, source = self._deployment_game(287054, lands)
                self.add(game.engine, "Generic Bound Plains", seat="B")
                body = self.add(game.engine, "Generic Bound Body", zone="hand")
                if mode == "removed":
                    mine = self.add(game.engine, "Strip Mine", seat="B")
                self._activate_deployment(game, source)
                if mode == "removed":
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "pass"})
                    legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    destroy, = (row for row in legal if row["id"].startswith(f"activate:{mine.ref}:")
                                and row.get("target_schema"))
                    scenario.accepted_action(self, game.act, "pilot:B",
                                             {"action_id": destroy["id"], "targets": ["controlled-land-2"]})
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                entered = self._select_entrant(game, body)
                self.assertEqual("battlefield", entered.zone)
                self.assertEqual(expected, entered.counters.get("+1/+1", 0))
                self.assertNotIn("charge", entered.counters)
                self.replay(game, load=True)
                observed.add((mode, expected))
        self.assertEqual({("none", 0), ("duplicate", 2), ("removed", 1)}, observed)

    def test_creature_enters_with_additional_counters_before_triggers(self):
        observed = set()
        # CR 616.1e-f. Scott supplies two counters. The printed entry effect
        # and the multiplier can then apply in either order, exactly once each.
        printed = "replacement.zone.self-entry-counter.v1:"
        quantity = "replacement.counter.quantity."
        for replacement, first, expected in (
            (None, None, 3),
            ("Generic Bound Counter Doubler", printed, 6),
            ("Generic Bound Counter Doubler", quantity, 5),
            ("Generic Bound Counter Adder", printed, 4),
        ):
            with self.subTest(replacement=replacement, first=first):
                game, source = self._deployment_game(287055, ("Forest", "Island"))
                watcher = self.add(game.engine, "Generic Collection Watcher")
                if replacement:
                    self.add(game.engine, replacement)
                body = self.add(game.engine, "Generic Collection Counter", zone="hand")
                life = game.state.players["A"].life
                self._activate_deployment(game, source)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                # Observe the real dispatch boundary before an ETB trigger can be queued.
                dispatch = type(game.engine)._dispatch_zone_change_events
                arrivals = []

                def observe(engine, card, *args, **kwargs):
                    if card.object_id == body.object_id and card.zone == "battlefield":
                        arrivals.append((card.counters.get("+1/+1", 0), card.counters.get("charge", 0)))
                    return dispatch(engine, card, *args, **kwargs)

                with patch.object(type(game.engine), "_dispatch_zone_change_events", new=observe):
                    entered = self._select_entrant(game, body, first_replacement=first)
                self.assertEqual([(expected, 0)], arrivals)
                self.assertEqual("battlefield", entered.zone)
                self.assertEqual(expected, entered.counters.get("+1/+1"))
                self.assertNotIn("charge", entered.counters)
                trigger, = game.state.stack
                self.assertEqual(("triggered_ability", watcher.object_id), (trigger.kind, trigger.source_object_id))
                self.assertEqual(life, game.state.players["A"].life)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(life + 1, game.state.players["A"].life)
                self.replay(game, load=True)
                observed.add(expected)
        self.assertEqual({3, 4, 5, 6}, observed)

    def test_spacecraft_and_dual_type_receive_distinct_entry_counters(self):
        from quorune.entry_counter_model import EffectEntryCounter, EntryCounterError

        charge = EffectEntryCounter("charge", 2, "A", "entry-source", "614.1c",
                                    required_entry_type="spacecraft", additional=True)
        self.assertEqual(charge, EffectEntryCounter.from_dict(charge.to_dict()))
        for mutation in ({"required_entry_type": "creature"}, {"counter_name": "energy"},
                         {"additional": False}, {"amount": True}):
            with self.subTest(mutation=mutation), self.assertRaises(EntryCounterError):
                EffectEntryCounter.from_dict({**charge.to_dict(), **mutation})

        observed = set()
        for name, count, is_creature, boost in (
            ("Galvanizing Sawship", 2, False, 0),
            ("Galvanizing Sawship", 3, True, 0),
            (DUAL_TYPE, 2, True, 2),
        ):
            with self.subTest(name=name, count=count):
                game, source = self._deployment_game(287056, ("Forest", "Island", "Generic Bound Plains")[:count])
                card = self.add(game.engine, name, zone="hand")
                self._activate_deployment(game, source)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                entered = self._select_entrant(game, card)
                self.assertEqual(("battlefield", "A", False), (entered.zone, entered.controller, entered.tapped))
                self.assertEqual(count, entered.counters.get("charge"))
                self.assertEqual(boost, entered.counters.get("+1/+1", 0))
                self.assertEqual(is_creature, "creature" in game.engine._effective_type_parts(entered)[0])
                self.replay(game, load=True)
                observed.add((name, count))
        self.assertEqual({("Galvanizing Sawship", 2), ("Galvanizing Sawship", 3), (DUAL_TYPE, 2)}, observed)

        # Kill each producer omission through the ordinary activation and replacement
        # tree. Leave the submitted descriptor, selected hand card and program intact.
        from quorune.semantic_runtime import zone_replacements

        produce = zone_replacements.effect_entry_counter_effects
        for kind, name, omitted_pair, restored_pair in (
            ("creature", "Generic Bound Body", (0, 0), (2, 0)),
            ("spacecraft", "Galvanizing Sawship", (0, 0), (0, 2)),
            ("creature", DUAL_TYPE, (0, 2), (2, 2)),
            ("spacecraft", DUAL_TYPE, (2, 0), (2, 2)),
        ):
            with self.subTest(omitted=kind, card=name):
                game, source = self._deployment_game(287060, ("Forest", "Island"))
                target = self.add(game.engine, name, zone="hand")
                self._activate_deployment(game, source)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                restored = self.replay(game, load=True)
                removed = []

                def without_role(*, object_ref, counters):
                    if object_ref == target.ref:
                        removed.extend(c.counter_name for c in counters if c.required_entry_type == kind)
                        counters = tuple(c for c in counters if c.required_entry_type != kind)
                    return produce(object_ref=object_ref, counters=counters)

                with patch.object(zone_replacements, "effect_entry_counter_effects", side_effect=without_role):
                    mutant = self._select_entrant(game, target)
                self.assertEqual({"+1/+1" if kind == "creature" else "charge"}, set(removed))
                self.assertEqual("battlefield", mutant.zone)
                self.assertEqual(omitted_pair, (mutant.counters.get("+1/+1", 0), mutant.counters.get("charge", 0)))
                self.assertIs(zone_replacements.effect_entry_counter_effects, produce)
                live = self._select_entrant(restored, restored.state.cards[target.object_id])
                self.assertEqual("battlefield", live.zone)
                self.assertEqual(restored_pair, (live.counters.get("+1/+1", 0), live.counters.get("charge", 0)))
                self.replay(restored, load=True)

        game, source = self._deployment_game(287057, ("Forest",))
        self.add(game.engine, "Containment Priest", seat="B")
        creature = self.add(game.engine, "Generic Bound Body", zone="hand")
        self._activate_deployment(game, source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        diverted = self._select_entrant(game, creature)
        self.assertEqual("exile", diverted.zone)
        self.assertFalse(diverted.counters)
        self.replay(game, load=True)

    def test_conditional_hand_entry_rejects_stale_and_injected_choices(self):
        game, source = self._deployment_game(287058, ("Island",))
        body = self.add(game.engine, "Zhur-Taa Goblin", zone="hand")
        wrong = self.add(game.engine, "Generic Hand Artifact", zone="hand")
        other = self.add(game.engine, "Galvanizing Sawship", zone="hand")
        enemy = self.add(game.engine, "Generic Bound Body", zone="hand", seat="B")
        self._activate_deployment(game, source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        answer = {"action_id": "choose", "card": body.ref}
        for actor, update in (("B", {}), ("A", {"card": wrong.ref}), ("A", {"card": enemy.ref}),
                              ("A", {"amount": 12}), ("A", {"counters": {"charge": 3}})):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:" + actor, {**answer, **update})

        stale = self.replay(game, load=True)
        stale.engine.move_card(body.object_id, "library", log=False)
        stale.engine.move_card(body.object_id, "hand", log=False)
        self.assertNotEqual(body.logical_object_id, stale.state.cards[body.object_id].logical_object_id)
        assert_rejected_action_preserves_state_hash(self, stale, "pilot:A", answer)

        scenario.accepted_action(self, game.act, "pilot:A", answer)
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertEqual("hand", game.state.cards[body.object_id].zone)
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        choice = next(opt["id"] for opt in options if not opt["id"].startswith("decline:"))
        confirm = {"action_id": "choose", "replacement": choice}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", confirm)
        scenario.accepted_action(self, game.act, "pilot:A", confirm)
        self.assertIsNone(self.resolve(game))
        entrant = game.state.cards[body.object_id]
        self.assertEqual("battlefield", entrant.zone)
        self.assertEqual(2, entrant.counters.get("+1/+1"))
        for seat in "BCD":
            public = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertIn(body.ref, public)
            self.assertNotIn(other.ref, public)
            self.assertNotIn(wrong.ref, public)
        self.replay(game, load=True)

    def test_actual_gateway_offers_only_historic_permanents_and_enters_selected_artifact(self):
        session=self.session(287001);engine=session.engine
        source=self.add(engine,'Thran Temporal Gateway')
        eligible=self.add(engine,'Generic Hand Artifact',zone='hand')
        noneligible=self.add(engine,'Generic Hand Legendary Sorcery',zone='hand')
        private=self.add(engine,'Generic Bound Growth',seat='C',zone='hand',ref='private-entry-c')
        action=self.ready(session,source,{'C':4});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);decision=self.resolve(session);self.assertEqual('semantic.choice',decision.kind)
        packet=session.packet('pilot:A',full=True)['decision'];self.assertIn(eligible.ref,str(packet));self.assertNotIn(noneligible.ref,str(packet))
        self.assertNotIn(eligible.ref,str(session.packet('pilot:B',full=True)))
        self.assertNotIn(private.ref,str(packet))
        before=authoritative_state_hash(session.state)
        wrong=session.act('pilot:B',{'action_id':'choose','card':eligible.ref});self.assertFalse(wrong.ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        wrong=session.act('pilot:A',{'action_id':'choose','card':noneligible.ref});self.assertFalse(wrong.ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:A',{'action_id':'choose','card':eligible.ref});self.assertTrue(result.ok,result.summary)
        self.resolve(session);self.assertEqual('battlefield',session.state.cards[eligible.object_id].zone)
        self.assertFalse(session.state.cards[eligible.object_id].tapped)
        self.replay(session,load=True)

    def test_actual_copper_source_sacrifice_keeps_private_entry_ability(self):
        session=self.session(287002);engine=session.engine
        source=self.add(engine,'Copper Gnomes');candidate=self.add(engine,'Generic Hand Artifact',zone='hand')
        action=self.ready(session,source,{'C':4});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
        self.resolve(session);result=session.act('pilot:A',{'action_id':'choose','card':candidate.ref})
        self.assertTrue(result.ok,result.summary);self.resolve(session)
        self.assertEqual('battlefield',session.state.cards[candidate.object_id].zone);self.replay(session,load=True)

    def test_hand_entry_aura_attachment_pending_save_load_and_replay(self):
        session=self.session(287004);engine=session.engine
        source=self.add(engine,'Thran Temporal Gateway')
        body=self.add(engine,'Generic Bound Body',seat='B')
        aura=self.add(engine,'Generic Hand Legendary Aura',zone='hand')
        action=self.ready(session,source,{'C':4});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session)
        result=session.act('pilot:A',{'action_id':'choose','card':aura.ref});self.assertTrue(result.ok,result.summary)
        self.assertEqual('aura.entry',session.state.pending_decision.kind)
        self.assertEqual('hand',session.state.cards[aura.object_id].zone)
        resumed=self.replay(session,load=True);before=authoritative_state_hash(resumed.state)
        wrong=resumed.act('pilot:B',{'action_id':'choose','target':body.ref})
        self.assertFalse(wrong.ok);self.assertEqual(before,authoritative_state_hash(resumed.state))
        result=resumed.act('pilot:A',{'action_id':'choose','target':body.ref});self.assertTrue(result.ok,result.summary)
        self.resolve(resumed)
        self.assertEqual('battlefield',resumed.state.cards[aura.object_id].zone)
        self.assertEqual(body.object_id,resumed.state.cards[aura.object_id].attached_to)
        self.assertEqual(3,resumed.engine._numeric_stat(body.object_id,'power'))
        self.replay(resumed,load=True)

    def test_hand_entry_stale_new_incarnation_is_rejected_before_mutation(self):
        session=self.session(287003);engine=session.engine
        source=self.add(engine,'Thran Temporal Gateway');candidate=self.add(engine,'Generic Hand Artifact',zone='hand')
        action=self.ready(session,source,{'C':4});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session)
        engine.move_card(candidate.object_id,'graveyard',log=False);engine.move_card(candidate.object_id,'hand',log=False)
        before=authoritative_state_hash(session.state)
        result=session.act('pilot:A',{'action_id':'choose','card':candidate.ref})
        self.assertFalse(result.ok);self.assertEqual(before,authoritative_state_hash(session.state))

    def test_hand_entry_predicate_mutant_is_killed(self):
        from quorune.semantic_choices import object_selection as owner
        with patch.object(owner,'hand_entry_matches',return_value=True):
            with self.assertRaises(AssertionError):self.test_actual_gateway_offers_only_historic_permanents_and_enters_selected_artifact()

    def test_hand_entry_malformed_identity_map_is_rejected_and_decline_is_legal(self):
        session=self.session(287010);engine=session.engine
        source=self.add(engine,'Thran Temporal Gateway')
        candidate=self.add(engine,'Generic Hand Artifact',zone='hand')
        action=self.ready(session,source,{'C':4});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session)
        from quorune.semantic_choices.defaults import default_semantic_choice_registry
        from quorune.semantic_choices.model import SemanticChoiceError
        from quorune.replacement.immutable import FrozenMap
        handler,continuation=default_semantic_choice_registry().decode_continuation(session.state.pending_decision.continuation)
        for identities in ([],{}, {candidate.ref:True}, {candidate.ref:candidate.logical_object_id,'extra':'identity'}):
            malformed=replace(continuation,effect=FrozenMap({**continuation.effect,'_legal_logical_ids':identities}))
            with self.assertRaises(SemanticChoiceError):handler.complete(malformed,{'card':candidate.ref},None)
        before_identity=candidate.logical_object_id
        result=session.act('pilot:A',{'action_id':'choose','card':''});self.assertTrue(result.ok,result.summary)
        self.resolve(session)
        self.assertEqual('hand',session.state.cards[candidate.object_id].zone)
        self.assertEqual(before_identity,session.state.cards[candidate.object_id].logical_object_id)
        self.replay(session,load=True)

    def test_hand_entry_aura_ignores_shroud_and_enforces_protection(self):
        session=self.session(287006);engine=session.engine
        source=self.add(engine,'Thran Temporal Gateway')
        body=self.add(engine,'Generic Hand Shroud Creature',seat='B')
        protected=self.add(engine,'Generic Hand Protected Creature',seat='C')
        aura=self.add(engine,'Generic Hand Legendary Aura',zone='hand')
        action=self.ready(session,source,{'C':4});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session)
        result=session.act('pilot:A',{'action_id':'choose','card':aura.ref});self.assertTrue(result.ok,result.summary)
        self.assertEqual('aura.entry',session.state.pending_decision.kind)
        packet=session.packet('pilot:A',full=True)['decision']
        self.assertIn(body.ref,str(packet))
        self.assertNotIn(protected.ref,str(packet))
        before=authoritative_state_hash(session.state)
        rejected=session.act('pilot:A',{'action_id':'choose','target':protected.ref})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:A',{'action_id':'choose','target':body.ref});self.assertTrue(result.ok,result.summary)
        self.resolve(session)
        self.assertEqual(body.object_id,session.state.cards[aura.object_id].attached_to)
        self.replay(session,load=True)

    def test_hand_entry_aura_with_no_recipient_stays_in_hand(self):
        session=self.session(287007);engine=session.engine
        source=self.add(engine,'Thran Temporal Gateway')
        aura=self.add(engine,'Generic Hand Legendary Aura',zone='hand')
        action=self.ready(session,source,{'C':4});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session)
        result=session.act('pilot:A',{'action_id':'choose','card':aura.ref});self.assertTrue(result.ok,result.summary)
        self.resolve(session)
        self.assertEqual('hand',session.state.cards[aura.object_id].zone)
        self.assertIsNone(session.state.cards[aura.object_id].attached_to)
        self.replay(session,load=True)

    def test_hand_entry_selected_incarnation_is_sealed_through_aura_choice(self):
        session=self.session(287008);engine=session.engine
        source=self.add(engine,'Thran Temporal Gateway')
        body=self.add(engine,'Generic Bound Body',seat='B')
        aura=self.add(engine,'Generic Hand Legendary Aura',zone='hand')
        action=self.ready(session,source,{'C':4});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session)
        result=session.act('pilot:A',{'action_id':'choose','card':aura.ref});self.assertTrue(result.ok,result.summary)
        self.assertEqual('aura.entry',session.state.pending_decision.kind)
        engine.move_card(aura.object_id,'graveyard',log=False);engine.move_card(aura.object_id,'hand',log=False)
        before=authoritative_state_hash(session.state)
        result=session.act('pilot:A',{'action_id':'choose','target':body.ref})
        self.assertFalse(result.ok);self.assertEqual(before,authoritative_state_hash(session.state))

    def test_hand_entry_actual_riot_choice_resumes_selected_move_and_replays(self):
        session=self.session(287009);engine=session.engine
        source=self.add(engine,'Quicksilver Amulet')
        candidate=self.add(engine,'Zhur-Taa Goblin',zone='hand')
        action=self.ready(session,source,{'C':4});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session)
        result=session.act('pilot:A',{'action_id':'choose','card':candidate.ref});self.assertTrue(result.ok,result.summary)
        self.assertEqual('replacement.order',session.state.pending_decision.kind)
        self.assertEqual('hand',session.state.cards[candidate.object_id].zone)
        resumed=self.replay(session,load=True)
        packet=resumed.packet('pilot:A',full=True)['decision']
        option=next(row['id'] for row in packet['ctx']['options'] if not row['id'].startswith('decline:'))
        before=authoritative_state_hash(resumed.state)
        rejected=resumed.act('pilot:B',{'action_id':'choose','choices':{'replacement':option}})
        self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(resumed.state))
        result=resumed.act('pilot:A',{'action_id':'choose','choices':{'replacement':option}});self.assertTrue(result.ok,result.summary)
        self.resolve(resumed)
        self.assertEqual('battlefield',resumed.state.cards[candidate.object_id].zone)
        self.assertEqual(1,resumed.state.cards[candidate.object_id].counters.get('+1/+1',0))
        self.replay(resumed,load=True)

    def test_actual_chulane_draws_once_before_optional_land_entry_and_replays(self):
        session=self.session(287005);engine=session.engine
        source=self.add(engine,'Chulane, Teller of Tales')
        spell=self.add(engine,'Generic Bound Body',zone='hand')
        for object_id in tuple(engine.state.players['A'].zones['hand']):
            if object_id!=spell.object_id:engine.move_card(object_id,'graveyard',log=False)
        library=engine.state.players['A'].zones['library'];drawn=engine.state.cards[library[-1]]
        before_library=len(library);before_plays=engine.state.players['A'].land_plays_remaining
        action=self.ready(session,spell,{'W':1});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);pending=self.resolve(session)
        self.assertEqual('semantic.choice',pending.kind)
        self.assertEqual(before_library-1,len(session.state.players['A'].zones['library']))
        self.assertEqual([drawn.object_id],session.state.players['A'].zones['hand'])
        resumed=self.replay(session,load=True)
        packet=resumed.packet('pilot:A',full=True)['decision'];self.assertIn(drawn.ref,str(packet))
        result=resumed.act('pilot:A',{'action_id':'choose','card':drawn.ref});self.assertTrue(result.ok,result.summary)
        self.resolve(resumed)
        self.assertEqual('battlefield',resumed.state.cards[drawn.object_id].zone)
        self.assertEqual(before_library-1,len(resumed.state.players['A'].zones['library']))
        self.assertEqual(before_plays,resumed.state.players['A'].land_plays_remaining)
        self.replay(resumed,load=True)


@bind_witness_methods(witnesses.BoundEffectProgramRuntimeTests, "session", "add", "ready", "checkpoint", "resolve", "replay")
class SpelunkingRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "spelunking.sqlite3"
        fixtures = ("bound-effect-program-cards.json", "external-entry-tapped-cards.json",
                    "discover-cards.json", "opponent-life-gain-to-loss-cards.json", "fixed-basic-type-setting-cards.json")
        build_fixture_database([ROOT / "tests" / "fixtures" / name for name in fixtures], path)
        finish_bound_native_database(cls, path, deck_name="Spelunking witness")

    tearDownClass = native_database_teardown()

    def act(self, session, action, **fields):
        result = session.act("pilot:A", {"action_id": action, **fields})
        self.assertTrue(result.ok, result.summary)

    def replacement_options(self, session):
        decision = session.state.pending_decision
        self.assertEqual("replacement.order", decision.kind)
        self.assertEqual(["A"], decision.actors)
        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
        return session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]

    def cast_spelunking(self, session, source):
        action = self.ready(session, source, {"C": 2, "G": 1})
        self.checkpoint(session)
        self.act(session, action["id"], pay="auto")
        pending = self.resolve(session)
        self.assertEqual("semantic.choice", pending.kind)
        packet = session.packet("pilot:A", full=True)["decision"]
        self.assertGreater(len(packet["ctx"]["objects"]), 1)
        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])

    def test_cave_life_requires_an_arrival_with_the_effective_cave_subtype(self):
        for decline in (True, False):
            with self.subTest(decline=decline):
                session = self.session(287041 + decline)
                engine = session.engine
                spell = self.add(engine, "Spelunking", zone="hand")
                cave = self.add(engine, "Hidden Nursery", zone="hand")
                self.add(engine, "Blood Moon", seat="B")
                before = session.state.players["A"].life
                self.cast_spelunking(session, spell)
                if decline:
                    self.act(session, "choose")
                else:
                    self.act(session, "choose", card=cave.ref)
                self.resolve(session)
                actual = session.state.cards[cave.object_id]
                self.assertEqual("hand" if decline else "battlefield", actual.zone)
                if not decline:
                    types = engine._effective_card_data(actual)["type_line"].casefold()
                    self.assertIn("mountain", types)
                    self.assertNotIn("cave", types)
                self.assertEqual(before, session.state.players["A"].life)

    def test_copy_cave_then_life_replacement_replays_each_pending_choice(self):
        session = self.session(287040)
        engine = session.engine
        spell = self.add(engine, "Spelunking", zone="hand")
        vesuva = self.add(engine, "Vesuva", zone="hand")
        cave = self.add(engine, "Hidden Nursery", seat="B")
        doubling = self.add(engine, "Boon Reflection")
        self.add(engine, "Tainted Remedy", seat="B")
        before_life = session.state.players["A"].life
        before_draws = len(session.state.players["A"].draw_history)
        before_land_plays = session.state.players["A"].land_plays_remaining
        before_move = vesuva.zone_change_counter

        self.cast_spelunking(session, spell)
        session = self.replay(session, load=True)
        self.act(session, "choose", card=vesuva.ref)
        self.replacement_options(session)
        session = self.replay(session, load=True)
        copied = False
        for _ in range(4):
            options = self.replacement_options(session)
            copy_cave = next((option for option in options if cave.ref in option["id"]), None)
            intrinsic = next((option for option in options if option.get("source") == vesuva.ref
                              and not option.get("decline")), None)
            if copy_cave is not None:
                self.act(session, "choose", replacement=copy_cave["id"])
                copied = True
            elif not copied and intrinsic is not None:
                self.act(session, "choose", replacement=intrinsic["id"])
            else:
                break
        self.assertTrue(copied)
        moved = session.state.cards[vesuva.object_id]
        self.assertEqual(("battlefield", before_move + 1), (moved.zone, moved.zone_change_counter))
        self.assertIn("cave", session.engine._effective_card_data(moved)["type_line"].casefold())
        self.assertEqual(before_life, session.state.players["A"].life)
        self.assertTrue(any(row.get("source") == doubling.ref for row in self.replacement_options(session)))
        session = self.replay(session, load=True)
        double = next(row for row in self.replacement_options(session) if row.get("source") == doubling.ref)
        self.act(session, "choose", replacement=double["id"])
        self.resolve(session)
        self.assertEqual(before_life - 8, session.state.players["A"].life)
        self.assertEqual(before_move + 1, session.state.cards[vesuva.object_id].zone_change_counter)
        self.assertEqual(before_draws + 1, len(session.state.players["A"].draw_history))
        self.assertEqual(before_land_plays, session.state.players["A"].land_plays_remaining)
        self.replay(session)


if __name__=='__main__':unittest.main()
