"""CR 608.2c/h/i, 614.6, 701.8 and 730.3 for actual destruction quantities."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.destruction_result_model import DESTRUCTION_RESULT_CAPABILITY, DestructionFollowup
from quorune.oracle_ir import compile_oracle_card
from quorune.permanent_composition import MergePosition
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.destroyed_creature_toughness_life import DestroyedCreatureToughnessLife
from scripts.build_test_database import build_fixture_database
from test_bound_effect_programs import record
from test_controller_creature_keyword_absence import register_card
import test_bound_effect_programs as bound_actions
import test_composition_commander_departure as composition_controls
import test_state_based_destination_replacements as replacement_controls


class CommittedDestructionFollowupCompilerTests(unittest.TestCase):
    def test_destruction_followup_preserves_source_span_and_typed_scope(self):
        registry = load_default_capability_registry()
        text = "Destroy all creatures. You gain life equal to the number of creatures you controlled that were destroyed this way."
        ir = compile_oracle_card(record(text, "Sorcery"), capability_registry=registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((0, len(text)), (node.span.start, node.span.end))
        self.assertIn(DESTRUCTION_RESULT_CAPABILITY, node.capability_dependencies)
        action, = node.effects
        scope = DestructionFollowup.from_dict(action["followup"]).scope
        self.assertEqual("actor", scope.controller_relation.value)
        self.assertEqual(("creature",), scope.query.types_all)

    def test_destruction_followup_rejects_unbound_and_malformed_results(self):
        registry = load_default_capability_registry()
        for text in (
            "Exile all creatures. Draw a card for each creature destroyed this way.",
            "Destroy target creature. Draw a card for each creature destroyed this way.",
            "Destroy all creatures. Draw a card for each land card destroyed this way.",
        ):
            with self.subTest(text=text):
                ir = compile_oracle_card(record(text, "Sorcery"), capability_registry=registry)
                self.assertNotEqual("exact", ir.status)
        ir = compile_oracle_card(record(
            "Destroy all creatures. Draw a card for each creature destroyed this way.", "Sorcery",
        ), capability_registry=registry)
        descriptor = ir.faces[0].nodes[0].effects[0]["followup"]
        for key, value in (("schema_version", True), ("effect", {"op": "draw", "count": 1}),
                           ("scope", {**descriptor["scope"], "controller_relation": "opponents"})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                DestructionFollowup.from_dict({**descriptor, key: value})

    def test_destruction_followup_withdrawn_capability_keeps_ordinary_destroy(self):
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in raw["capabilities"] if row["id"] == DESTRUCTION_RESULT_CAPABILITY)
        capability.update(status="blocked", blockers=["Committed destruction result withdrawn"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        evidence = build_index(registry_value=raw, declaration_source=declarations,
                               discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(evidence, registry=registry))
        text = "Destroy all creatures. Draw a card for each creature destroyed this way."
        ir = compile_oracle_card(record(text, "Sorcery"), capability_registry=registry)
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(any(DESTRUCTION_RESULT_CAPABILITY in blocker
                            for residual in ir.material_residuals for blocker in residual.blockers))
        ordinary = compile_oracle_card(record("Destroy all creatures.", "Sorcery"), capability_registry=registry)
        self.assertEqual("exact", ordinary.status)

    def test_committed_destruction_quantity_multiplier_mutation_is_killed(self):
        ir = compile_oracle_card(record(
            "Destroy all creatures. You gain 2 life for each creature destroyed this way.", "Sorcery",
        ), capability_registry=load_default_capability_registry())
        spec = DestructionFollowup.from_dict(ir.faces[0].nodes[0].effects[0]["followup"])

        def witness():
            self.assertEqual((), spec.from_committed_count(0).effects)
            self.assertEqual(6, spec.from_committed_count(3).effects[0]["delta"])

        witness()
        original = DestructionFollowup.from_committed_count
        with patch.object(DestructionFollowup, "from_committed_count",
                          lambda current, count: original(current, int(bool(count)))):
            with self.assertRaises(AssertionError):
                witness()


class CommittedDestructionFollowupNativeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = bound_actions.BoundEffectProgramRuntimeTests.session
    add = bound_actions.BoundEffectProgramRuntimeTests.add
    checkpoint = bound_actions.BoundEffectProgramRuntimeTests.checkpoint
    resolve = bound_actions.BoundEffectProgramRuntimeTests.resolve
    replay = bound_actions.BoundEffectProgramRuntimeTests.replay
    priority = composition_controls.CompositionCommanderDepartureTests.priority
    cast = composition_controls.CompositionCommanderDepartureTests.cast
    assert_closed = composition_controls.CompositionCommanderDepartureTests.assert_closed
    composed_fixture = composition_controls.CompositionCommanderDepartureTests.fixture
    order_and_commander_choice = composition_controls.CompositionCommanderDepartureTests.order_and_commander_choice
    choose_destination = replacement_controls.StateBasedDestinationReplacementTests.choose
    replacements = replacement_controls.StateBasedDestinationReplacementTests.replacements

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "committed-destruction-followups.sqlite3"
        fixtures = (
            "bound-effect-program-cards", "activation-view-equivalence-cards",
            "announced-x-activation-cards", "composition-commander-cards",
            "state-based-destination-cards", "umbra-armor-cards", "conditional-exile-cards",
            "committed-destruction-followup-cards",
        )
        build_fixture_database([ROOT / "tests/fixtures" / f"{name}.json" for name in fixtures], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Committed destruction", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_actual_death_begets_life_draws_for_committed_redirected_results(self):
        from quorune.counter_state import CounterChange, apply_counter_changes, plan_counter_changes

        session = self.session(608_270_811)
        engine = session.engine
        spell = self.add(engine, "Death Begets Life", zone="hand")
        protected = self.add(engine, "Grizzly Bears", seat="B", ref="causal-umbra-body")
        aura = self.add(engine, "Hyena Umbra", seat="B")
        redirected = self.add(engine, "Grizzly Bears", ref="causal-finality")
        self.replacements(session)
        indestructible = self.add(engine, "Darksteel Myr")
        token_ref, = engine.create_token("A", name="", copy_of=redirected.ref)
        self.assertTrue(token_ref)
        private = self.add(engine, "Generic Bound Growth", seat="C", zone="hand")
        attach_objects(session.state.cards, aura, protected, source_timestamp=engine._next_zone_timestamp())
        protected.marked_damage = 1
        apply_counter_changes(engine, plan_counter_changes(engine, [
            CounterChange("permanent", redirected.object_id, "finality", 1, "battlefield",
                          redirected.logical_object_id),
        ]))
        self.assert_closed(session, spell)
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime

        (program,) = (program for program in engine.semantics.programs_for_oracle(spell.oracle_id)
                      if any("followup" in effect for effect in program.effects))
        dependencies = tuple(value for value in program.capability_dependencies if value != DESTRUCTION_RESULT_CAPABILITY)
        withheld = replace(program, capability_dependencies=dependencies,
                           capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(withheld, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + DESTRUCTION_RESULT_CAPABILITY, binding["blockers"])
        self.priority(session, "A", {"C": 5, "B": 1, "G": 1, "U": 1})
        self.checkpoint(session)
        before = len(session.state.players["A"].zones["hand"])
        self.cast(session, "A", spell)
        self.assertEqual("replacement.order", self.resolve(session).kind)
        self.assertEqual(before - 1, len(session.state.players["A"].zones["hand"]))
        self.assertEqual(1, session.state.cards[protected.object_id].marked_damage)
        self.assertEqual("battlefield", session.state.cards[aura.object_id].zone)
        session = self.replay(session, load=True)
        self.assertNotIn(private.ref, json.dumps(session.packet("pilot:B", full=True)))
        options = session.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        before_rejection = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:C", {"action_id": "choose", "replacement": options[0]["id"]}).ok)
        self.assertEqual(before_rejection, authoritative_state_hash(session.state))
        self.choose_destination(session, seat="B")
        self.assertIsNone(self.resolve(session))
        self.assertEqual(before - 1 + 5, len(session.state.players["A"].zones["hand"]))
        self.assertEqual("exile", session.state.cards[redirected.object_id].zone)
        self.assertEqual("exile", session.state.cards[aura.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[indestructible.object_id].zone)
        self.assertEqual(0, session.state.cards[protected.object_id].marked_damage)
        drawn = session.state.cards[session.state.players["A"].zones["hand"][-1]].ref
        self.assertIn(drawn, json.dumps(session.packet("pilot:A", full=True)))
        for seat in ("B", "C", "D"):
            self.assertNotIn(drawn, json.dumps(session.packet(f"pilot:{seat}", full=True)))
        self.replay(session)

    def test_actual_ceaseless_conflict_counts_predeparture_controller_and_nontokens(self):
        session = self.session(608_270_812)
        engine = session.engine
        spell = self.add(engine, "Ceaseless Conflict", zone="hand")
        own = self.add(engine, "Grizzly Bears", ref="causal-own-creature")
        borrowed = self.add(engine, "Grizzly Bears", seat="B", ref="causal-borrowed-creature")
        foreign = self.add(engine, "Grizzly Bears", seat="B", ref="causal-foreign-creature")
        engine.change_control(borrowed.object_id, "A", reason="Prepared controller contrast")
        engine.create_token("A", name="", copy_of=own.ref)
        self.assert_closed(session, spell)
        self.priority(session, "A", {"C": 3, "W": 2})
        self.checkpoint(session)
        self.cast(session, "A", spell)
        self.assertIsNone(self.resolve(session))
        spirits = [
            card for card in session.state.cards.values()
            if card.zone == "battlefield" and card.is_token and card.printed_name == "Spirit Token"
        ]
        self.assertEqual(["A", "A"], [card.controller for card in spirits])
        for creature in (own, borrowed, foreign):
            self.assertEqual("graveyard", session.state.cards[creature.object_id].zone)
        self.replay(session)

    def test_actual_rain_of_daggers_loses_life_for_the_selected_opponents_results(self):
        session = self.session(608_270_813)
        engine = session.engine
        spell = self.add(engine, "Rain of Daggers", zone="hand")
        victims = [self.add(engine, "Grizzly Bears", seat="B", ref=f"causal-victim-{index}") for index in range(2)]
        shielded = self.add(engine, "Grizzly Bears", seat="B", ref="causal-shielded")
        shielded.counters["shield"] = 1
        foreign = self.add(engine, "Grizzly Bears", seat="C", ref="causal-other-opponent")
        self.assert_closed(session, spell)
        self.priority(session, "A", {"C": 4, "B": 2})
        self.checkpoint(session)
        before = session.state.players["A"].life
        self.cast(session, "A", spell, targets=("B",))
        self.assertIsNone(self.resolve(session))
        self.assertEqual(before - 4, session.state.players["A"].life)
        for victim in victims:
            self.assertEqual("graveyard", session.state.cards[victim.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[shielded.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[foreign.object_id].zone)
        self.replay(session)

    def test_actual_bane_of_progress_places_counters_from_its_committed_results(self):
        session = self.session(608_270_814)
        engine = session.engine
        spell = self.add(engine, "Bane of Progress", zone="hand")
        artifact = self.add(engine, "Ornithopter", seat="B")
        bearer = self.add(engine, "Grizzly Bears", seat="B")
        aura = self.add(engine, "Hyena Umbra", seat="B")
        attach_objects(session.state.cards, aura, bearer, source_timestamp=engine._next_zone_timestamp())
        self.assert_closed(session, spell)
        self.priority(session, "A", {"C": 4, "G": 2})
        self.checkpoint(session)
        self.cast(session, "A", spell)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(2, session.state.cards[spell.object_id].counters.get("+1/+1"))
        for card in (artifact, aura):
            self.assertEqual("graveyard", session.state.cards[card.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[bearer.object_id].zone)
        self.replay(session)

    def test_actual_counted_destruction_retains_draws_through_conditional_aura_return(self):
        session = self.session(608_270_815)
        engine = session.engine
        source = self.add(engine, "Banishing Light", zone="hand")
        spell = self.add(engine, "Death Begets Life", zone="hand")
        doomed = self.add(engine, "Grizzly Bears", seat="B", ref="causal-return-original-bear")
        held = self.add(engine, "Hyena Umbra", seat="B", ref="causal-return-held-aura")
        survivor = self.add(engine, "Darksteel Myr", seat="B", ref="causal-return-survivor")
        attach_objects(session.state.cards, held, doomed, source_timestamp=engine._next_zone_timestamp())
        self.assert_closed(session, source)
        self.assert_closed(session, spell)
        self.priority(session, "A", {"C": 7, "W": 1, "B": 1, "G": 1, "U": 1})
        self.checkpoint(session)

        self.cast(session, "A", source)
        self.assertEqual("semantic.target", self.resolve(session).kind)
        accepted = session.act("pilot:A", {"action_id": "choose", "targets": [held.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[held.object_id].zone)
        before = len(session.state.players["A"].zones["hand"])
        self.cast(session, "A", spell)
        self.assertEqual("aura.entry", self.resolve(session).kind)
        self.assertEqual(["pilot:B"], list(session.pending_principals()))
        self.assertEqual(before - 1, len(session.state.players["A"].zones["hand"]))
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[doomed.object_id].zone)
        self.assertEqual("exile", session.state.cards[held.object_id].zone)

        session = self.replay(session, load=True)
        command = {"action_id": "choose", "aura_target": survivor.ref}
        before_rejection = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", command).ok)
        self.assertEqual(before_rejection, authoritative_state_hash(session.state))
        accepted = session.act("pilot:B", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(session))
        returned = session.state.cards[held.object_id]
        self.assertEqual(("battlefield", survivor.object_id), (returned.zone, returned.attached_to))
        self.assertEqual(before - 1 + 2, len(session.state.players["A"].zones["hand"]))
        self.replay(session)

    def test_actual_decree_draws_once_after_composed_order_and_save_load(self):
        session, root, commander, _, _control, _shock, _exile = self.composed_fixture(MergePosition.BOTTOM, 959330)
        spell = self.add(session.engine, "Decree of Pain", seat="C", zone="hand")
        self.assert_closed(session, spell)
        self.priority(session, "C", {"C": 6, "B": 2})
        self.checkpoint(session)
        before = len(session.state.players["C"].zones["hand"])
        self.cast(session, "C", spell)
        order = self.resolve(session)
        self.assertEqual(before - 1, len(session.state.players["C"].zones["hand"]))
        session = self.order_and_commander_choice(
            session, root, commander, order, zone="graveyard", ordering_actor="A", action="choose",
        )
        self.assertEqual(before, len(session.state.players["C"].zones["hand"]))
        result = session.act("pilot:A", {"action_id": "remain", "choice": "remain"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.replay(session)

GEARHULK = "Noxious Gearhulk"
PROFILE = "commander_review"


class DestroyedCreatureToughnessLifeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "destruction-toughness-life.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "committed-destruction-followup-cards.json",
            fixtures / "announced-destruction-controller-tokens-cards.json",
            fixtures / "activation-public-state-cards.json",
            fixtures / "backup-cards.json",
            fixtures / "fixed-qualified-stack-copy-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Destroyed creature toughness", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def act_ok(self, game, seat, command):
        result = game.act(f"pilot:{seat}", command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act(f"pilot:{seat}", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def start(self, game, source, *cards):
        game.state.config.semantic_policy = "trusted_only"
        for card in (source, *cards):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 4, "B": 2})
        game.state.players["B"].mana_pool.update({"B": 1, "G": 1, "U": 1, "W": 1})
        self.checkpoint(game)
        self.cast(game, "A", source)

    def announce(self, game, target):
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        self.target(game, "A", [target.ref])
        self.assertEqual([target.ref], list(game.state.stack[-1].targets))

    def optional(self, game, choice):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        action, = (row for row in pending.payload_by_actor["A"]["legal_actions"] if row["id"] == "choose")
        self.assertEqual(["apply", "decline"], list(action["choice_schema"]["legal_values"]))
        command = {"action_id": "choose", "choice": choice}
        self.reject(game, "B", command)
        self.act_ok(game, "A", command)

    def test_gearhulk_complete_oracle_and_exact_optional_single_target_shape(self):
        record = self.db.lookup(GEARHULK, fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual(("exact", ()), (ir.status, ir.material_residuals))
        face, = ir.faces
        self.assertEqual((1, 2), tuple(node.span.line for node in face.nodes))
        self.assertEqual(("Menace",), record.keywords)
        report, registry = register_card(self.db, self.registry, GEARHULK)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = (item for item in registry.programs_for_oracle(report["oracle_id"])
                    if item.event == "permanent.enter.self")
        expected = {"op": "offer_optional_effect", "player": "$controller", "effects": [
            {"op": "destroy", "card": "$target.0",
             "followup": {"kind": "destroyed_creature_toughness_life", "schema_version": 1}},
        ]}
        self.assertEqual([expected], thaw_value(program.effects))
        self.assertTrue(program.target_schema["exclude_source_incarnation"])
        self.assertIn(DESTRUCTION_RESULT_CAPABILITY, program.capability_dependencies)
        self.assertFalse(DestroyedCreatureToughnessLife().committed_result(destroyed=True, toughness=-2).effects)
        for label, variant in (
            ("different actor", replace(program, effects=({**expected, "player": "B"},))),
            ("source not excluded", replace(program, target_schema={
                key: value for key, value in program.target_schema.items() if key != "exclude_source_incarnation"
            })),
            ("different event", replace(program, event="permanent.leave.self")),
            ("unversioned", replace(program, effects=({**expected, "effects": [
                {**expected["effects"][0], "followup": {"kind": "destroyed_creature_toughness_life"}},
            ]},))),
        ):
            with self.subTest(label=label):
                runtime = bind_semantic_program_runtime(variant, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(runtime["strict"])

    def test_gearhulk_uses_modified_toughness_after_source_leaves_and_exile_replacement_replay(self):
        game = self.session(701873301)
        source = self.add(game.engine, GEARHULK, zone="hand")
        victim = self.add(game.engine, "Grizzly Bears", seat="C")
        growth = self.add(game.engine, "Giant Growth", seat="B", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        rest = self.add(game.engine, "Rest in Peace")
        leyline = self.add(game.engine, "Leyline of the Void", seat="B")
        self.start(game, source, growth, bounce, rest, leyline)
        before = {seat: player.life for seat, player in game.state.players.items()}
        self.announce(game, victim)
        self.assertIn("menace", game.engine._combat_keywords(game.state.cards[source.object_id]))

        self.cast(game, "B", growth, [victim.ref])
        self.resolve_top(game)
        self.assertEqual(5, game.engine._numeric_stat(victim.object_id, "toughness"))
        self.cast(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.optional(game, "apply")
        pending = game.state.pending_decision
        self.assertEqual(("replacement.order", ["C"]), (pending.kind, pending.actors))
        self.assertEqual("battlefield", game.state.cards[victim.object_id].zone)
        self.assertEqual(before["A"], game.state.players["A"].life)
        game = self.replay(game, load=True)

        options = game.packet("pilot:C", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        command = {"action_id": "choose", "replacement": options[0]["id"]}
        self.reject(game, "A", command)
        self.act_ok(game, "C", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[victim.object_id].zone)
        self.assertEqual({**before, "A": before["A"] + 5},
                         {seat: player.life for seat, player in game.state.players.items()})
        destroyed, = (event for event in game.state.events
                      if event.code == "permanent.destroyed" and event.details["object"] == victim.ref)
        self.assertEqual("exile", destroyed.details["destination"])
        self.replay(game, load=True)

    def test_gearhulk_decline_indestructible_regeneration_and_unreplaced_destruction_replay(self):
        for offset, (mode, card_type, choice, zone, gain) in enumerate((
            ("decline", "Grizzly Bears", "decline", "battlefield", 0),
            ("indestructible", "Darksteel Myr", "apply", "battlefield", 0),
            ("regeneration", "Drudge Skeletons", "apply", "battlefield", 0),
            ("normal", "Grizzly Bears", "apply", "graveyard", 2),
        )):
            with self.subTest(mode=mode):
                game = self.session(701873310 + offset)
                source = self.add(game.engine, GEARHULK, zone="hand")
                victim = self.add(game.engine, card_type, seat="B")
                self.start(game, source, victim)
                life = game.state.players["A"].life
                self.announce(game, victim)
                if mode == "regeneration":
                    self.priority(game, "B")
                    actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    activate, = (action for action in actions if action["id"].startswith(f"activate:{victim.ref}:"))
                    self.act_ok(game, "B", {"action_id": activate["id"], "pay": "auto"})
                    self.resolve_top(game)
                    self.assertEqual(1, game.state.cards[victim.object_id].regeneration_shields)
                self.optional(game, choice)
                self.assertIsNone(self.resolve(game))
                remaining = game.state.cards[victim.object_id]
                self.assertEqual(zone, remaining.zone)
                self.assertEqual(life + gain, game.state.players["A"].life)
                if mode == "regeneration":
                    self.assertEqual((0, True), (remaining.regeneration_shields, remaining.tapped))
                self.replay(game, load=True)

    def test_gearhulk_announces_another_creature_and_revalidates_its_original_incarnation(self):
        game = self.session(701873320)
        source = self.add(game.engine, GEARHULK, zone="hand")
        victim = self.add(game.engine, "Grizzly Bears", seat="B")
        land = self.add(game.engine, "Plains", seat="C")
        blink = self.add(game.engine, "Ephemerate", seat="B", zone="hand")
        self.start(game, source, blink)
        life = game.state.players["A"].life
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertEqual([victim.ref], list(schema["legal_refs"]))
        for refs in ([], [source.ref], [land.ref]):
            self.reject(game, "A", {"action_id": "choose", "targets": refs})
        self.target(game, "A", [victim.ref])

        identity = game.state.cards[victim.object_id].logical_object_id
        self.cast(game, "B", blink, [victim.ref])
        self.resolve_top(game)
        returned = game.state.cards[victim.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertNotEqual(identity, returned.logical_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[victim.object_id].zone)
        self.assertEqual(life, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_gearhulk_copy_can_target_its_sources_new_battlefield_incarnation(self):
        game = self.session(701873322)
        source = self.add(game.engine, GEARHULK, zone="hand")
        victim = self.add(game.engine, "Grizzly Bears", seat="B")
        blink = self.add(game.engine, "Ephemerate", zone="hand")
        copier = self.add(game.engine, "Strionic Resonator")
        game.state.config.semantic_policy = "trusted_only"
        for card in (source, blink, copier):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 6, "B": 2, "W": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", source, reserve={"C": 2, "W": 1})
        self.announce(game, victim)
        original = game.state.stack[-1]
        old_identity = game.state.cards[source.object_id].logical_object_id

        self.cast_for(game, "A", blink, [source.ref], reserve={"C": 2})
        self.resolve_top(game)
        returned = game.state.cards[source.object_id]
        self.assertNotEqual(old_identity, returned.logical_object_id)
        self.target(game, "A", [victim.ref])

        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = (row for row in actions if row["id"].startswith(f"activate:{copier.ref}:"))
        self.act_ok(game, "A", {"action_id": activation["id"], "targets": [original.ref], "pay": "auto"})
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        game = self.replay(game, load=True)
        self.act_ok(game, "A", {"action_id": "choose", "targets": [source.ref]})
        before = game.state.players["A"].life
        self.optional(game, "apply")
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(before + 4, game.state.players["A"].life)
        self.optional(game, "decline")
        self.optional(game, "decline")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[victim.object_id].zone)
        self.replay(game, load=True)

    def test_gearhulk_has_no_eligible_target_when_it_enters_alone(self):
        game = self.session(701873321)
        source = self.add(game.engine, GEARHULK, zone="hand")
        self.add(game.engine, "Plains", seat="B")
        self.start(game, source)
        life = game.state.players["A"].life
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(life, game.state.players["A"].life)
        self.replay(game, load=True)
