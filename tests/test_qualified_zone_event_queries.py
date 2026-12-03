from __future__ import annotations

"""Independent CR 109.2/603.2/603.6/603.10 qualified zone-event contract.

One committed object triggers each applicable subscription. Entry reads the
post-entry public characteristics; departure reads its previous battlefield
characteristics and controller, even when the observer also leaves. A source
union admits the source independently of the other-object qualifier. Token,
source-exclusion and ownership predicates are not interchangeable. Prevented
or redirected movements cannot manufacture a death. Ordinary APNAP placement,
target selection, continuations and replay remain owned by the existing engine.

The grammar excludes counter quantities, history, relative comparisons, chosen subjects,
one-or-more aggregation, cross-zone card subjects and independent unknown bodies.
"""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
import test_bound_effect_programs as bound_witnesses
import test_self_public_zone_casting as public_zone_witnesses
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.unlock_frontier import analyze_card_unlocks
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects, create_resolution_continuous_effect, ResolutionEffectSource
from quorune.continuous_effect_model import Layer, ContinuousOperation
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from scripts.work_selection_cohort_measurements import _bound_effect_program_measurement


def query_record(text: str) -> CardRecord:
    return CardRecord(
        oracle_id="fixture:qualified-zone-query", name="Generic Query Observer",
        mana_cost="{W}", mana_value=1, type_line="Creature — Human",
        oracle_text=text, power="2", toughness="6", loyalty=None, defense=None,
        colors=("W",), color_identity=("W",), keywords=(), produced_mana=(),
        layout="normal", released_at="2026-01-01", legalities={"commander":"legal"},
        faces=(), raw={},
    )


class GraveyardOriginEntryUnionTests(unittest.TestCase):
    session = bound_witnesses.BoundEffectProgramRuntimeTests.session
    add = bound_witnesses.BoundEffectProgramRuntimeTests.add
    checkpoint = bound_witnesses.BoundEffectProgramRuntimeTests.checkpoint
    replay = bound_witnesses.BoundEffectProgramRuntimeTests.replay
    resolve = bound_witnesses.BoundEffectProgramRuntimeTests.resolve
    observer = "Mire Atlas"
    rule = "When Mire Atlas or another permanent enters from a graveyard, you gain 2 life."

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)

        def row(index, name, kind, mana_cost, mana_value, rule=""):
            card = {
                "oracle_id": f"83a93165-7ce9-4731-8190-b070cfe73{index:03d}",
                "name": name, "type_line": kind, "mana_cost": mana_cost, "cmc": mana_value,
                "oracle_text": rule, "layout": "normal", "legalities": {"commander": "legal"},
            }
            if "Creature" in kind:
                card.update(power="2", toughness="3")
            return card

        cards = [
            row(1, cls.observer, "Creature — Dwarf", "{1}", 1, cls.rule),
            row(2, "Basin Skiff", "Artifact", "{2}", 2),
            row(3, "Reopen the Lock", "Sorcery", "{2}", 2,
                "Return target artifact or creature card from a graveyard to the battlefield under its owner's control."),
            row(4, "Harbor Assessor", "Legendary Creature — Dwarf", "{2}", 2),
            row(5, "Harbor Verge", "Basic Land — Plains", "", 0, "{T}: Add {W}."),
        ]
        fixture = folder / "graveyard-origin-union.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": []}), encoding="utf-8")
        database = folder / "graveyard-origin-union.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Original graveyard arrival", [
            DeckEntry("Harbor Assessor", 1, "commander"), DeckEntry("Harbor Verge", 30),
        ], ["Harbor Assessor"])

    def test_graveyard_origin_qualifier_preserves_mutually_exclusive_source_and_other(self):
        from quorune.compiler.qualified_zone_event_bindings import qualified_public_zone_event_binding_spec

        def parse(rule):
            return qualified_public_zone_event_binding_spec(rule, card_name=self.observer)

        node = parse(self.rule)
        self.assertEqual("permanent.enter", node.event)
        self.assertEqual({"all": [
            {"any": [{"field": "card", "op": "eq", "value": "$source.ref"},
                     {"field": "card", "op": "ne", "value": "$source.ref"}]},
            {"field": "from", "op": "eq", "value": "graveyard"},
        ]}, node.condition)
        own = parse(self.rule.replace("from a graveyard", "from your graveyard"))
        self.assertEqual({"all": [
            {"all": [node.condition["all"][0], {"field": "owner", "op": "eq", "value": "$source.controller"}]},
            node.condition["all"][1],
        ]}, own.condition)
        for invalid in (
            self.rule.replace("Mire Atlas or ", ""),
            self.rule.replace("Mire Atlas", "Foreign Atlas"),
            self.rule.replace("another permanent", "another artifact"),
            self.rule.replace("from a graveyard", "from exile"),
        ):
            with self.subTest(rule=invalid):
                self.assertIsNone(parse(invalid))

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def prepare_cast(self, game, spell, seat):
        engine = game.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = seat
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.players[seat].mana_pool["C"] = 2
        engine._grant_priority(seat)
        engine.pump()
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        return next(action["id"] for action in actions if action.get("card") == spell.ref)

    def test_original_graveyard_arrivals_trigger_once_and_replay(self):
        for index, (arrival, from_graveyard, seat) in enumerate((
            ("source", True, "A"), ("other", True, "A"), ("other", True, "B"),
            ("source", False, "A"), ("other", False, "B"),
        )):
            with self.subTest(arrival=arrival, from_graveyard=from_graveyard, caster=seat):
                game = self.session(283710 + index)
                zone = "graveyard" if from_graveyard else "hand"
                observer = self.add(game.engine, self.observer, zone=zone if arrival == "source" else "battlefield")
                entrant = observer if arrival == "source" else self.add(game.engine, "Basin Skiff", seat=seat, zone=zone)
                spell = self.add(game.engine, "Reopen the Lock", seat=seat, zone="hand") if from_graveyard else entrant
                program, = game.engine.semantics.programs_for_oracle(observer.oracle_id)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
                offered = self.prepare_cast(game, spell, seat)
                self.checkpoint(game)
                life = game.state.players["A"].life
                targets = [entrant.ref] if from_graveyard else []
                result = game.act("pilot:" + seat, {"action_id": offered, "targets": targets, "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                while any(item.kind == "spell" and item.card_object_id == spell.object_id for item in game.state.stack):
                    passed = game.act(game.pending_principals()[0], {"action_id": "pass"})
                    self.assertTrue(passed.ok, passed.summary)
                self.assertEqual("battlefield", game.state.cards[entrant.object_id].zone)
                self.assertEqual(seat, game.state.cards[entrant.object_id].controller)
                matching = [item for item in game.state.stack
                            if item.kind == "triggered_ability" and item.source_object_id == observer.object_id]
                self.assertEqual(int(from_graveyard), len(matching))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(life + (2 if from_graveyard else 0), game.state.players["A"].life)
                self.replay(game, load=True)


def toughness_change() -> ContinuousOperation:
    return ContinuousOperation("modify_power_toughness", [0, 3])


class QualifiedZoneEventCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text, registry=None):
        return compile_oracle_card(query_record(text),
            capability_registry=registry or self.registry, capability_profile="commander_review")

    def test_qualified_zone_event_grammar_preserves_domains(self):
        cases = (
            ("Whenever another legendary artifact you control enters, you gain 1 life.", "permanent.enter"),
            ("Whenever another white creature you control enters, you gain 1 life.", "permanent.enter"),
            ("Whenever Generic Query Observer or another red creature you control enters, you gain 1 life.", "permanent.enter"),
            ("Whenever a creature you control with toughness 4 or greater dies, you gain 1 life.", "creature.dies"),
            ("Whenever a creature with flying dies, you gain 1 life.", "creature.dies"),
            ("Whenever another white creature you control with flying enters, you gain 1 life.", "permanent.enter"),
            ("Whenever another nontoken creature you control with toughness 4 or greater dies, you gain 1 life.", "creature.dies"),
            ("Whenever another creature or planeswalker you control dies, you gain 1 life.", "permanent.graveyard"),
            ("Whenever another artifact or creature you control is put into a graveyard from the battlefield, you gain 1 life.", "permanent.graveyard"),
            ("Whenever a creature token leaves the battlefield, you gain 1 life.", "permanent.leave"),
            ("Whenever another Goblin dies, you gain 1 life.", "creature.dies"),
            ("Whenever another Goblin is put into a graveyard from the battlefield, you gain 1 life.", "permanent.graveyard"),
        )
        for text, event in cases:
            with self.subTest(text=text):
                compiled = self.compile(text)
                self.assertEqual("exact", compiled.status)
                nodes = tuple(n for f in compiled.faces for n in f.nodes)
                self.assertEqual(1, len(nodes))
                self.assertEqual(event, nodes[0].event)
                self.assertEqual(text, nodes[0].text)
                self.assertEqual(1, nodes[0].span.line)


    def test_singular_battlefield_exile_uses_the_committed_destination_and_original_source(self):
        text = "Whenever a creature is exiled from the battlefield, put a +1/+1 counter on this creature."
        ir = self.compile(text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("permanent.leave", node.event)
        self.assertEqual({"all": [{"field": "types", "op": "contains_any", "value": ["creature"]},
                                  {"field": "to", "op": "eq", "value": "exile"}]}, node.event_condition)
        self.assertEqual(({"op": "place_counters", "card": "$source.zone_object",
                           "counter": "+1/+1", "amount": 1, "source": "$source"},), node.effects)
        self.assertIsNone(node.target_schema)
        self.assertIn("trigger.event.qualified_zone_change", node.capability_dependencies)
        self.assertNotIn("one_or_more_event_batch", node.runtime_coverage)
        for changed in (text.replace("battlefield", "graveyard"), text.replace("a creature", "a card"),
                        text.replace("a creature", "one or more creatures")):
            self.assertNotEqual("exact", self.compile(changed).status)
        with patch("quorune.compiler.qualified_zone_event_bindings._BATTLEFIELD_CREATURE_EXILE",
                   new=re.compile(r"(?!)")):
            self.assertNotEqual("exact", self.compile(text).status)

    def test_anywhere_graveyard_arrival_uses_destination_subject_predicate(self):
        text = 'Whenever a creature card is put into your graveyard from anywhere, draw a card.'
        ir = self.compile(text)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        self.assertIn('trigger.event.normalized_anywhere_graveyard', node.capability_dependencies)
        self.assertEqual(1, len(node.effects))
        self.assertEqual('draw', node.effects[0]['op'])
        self.assertTrue(node.effects[0]['private'])
        self.assertIsNotNone(node.event_condition)

    def test_qualified_zone_event_exclusions_remain_residual(self):
        from quorune.compiler.qualified_zone_event_bindings import qualified_public_zone_event_binding_spec
        chosen="Whenever a creature of the chosen type enters, draw a card."
        self.assertIsNone(qualified_public_zone_event_binding_spec(chosen))
        promoted=self.compile(chosen)
        self.assertEqual('exact',promoted.status,promoted.material_residuals)
        self.assertIn('trigger.event.chosen_creature_type',promoted.faces[0].nodes[0].capability_dependencies)
        excluded = (
            "Whenever one or more legendary creatures you control enter, draw a card for each of them.",
            "Whenever a creature with two +1/+1 counters on it dies, draw a card.",
            "Whenever a creature with power greater than this creature's power dies, draw a card.",
            "Whenever a creature card of the chosen type is put into your graveyard from anywhere, draw a card.",
            "Whenever another red creature you control enters, draw a card. This ability triggers only once during your turn.",
            "Whenever another legendary creature you control enters, choose a card at random.",
        )
        for text in excluded:
            with self.subTest(text=text):
                self.assertNotEqual("exact", self.compile(text).status)

    def test_qualified_zone_dependencies_and_parser_mutation_fail_closed(self):
        text = "Whenever another legendary creature you control enters, you gain 1 life."
        self.assertEqual("exact", self.compile(text).status)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        for dependency in ("trigger.event.qualified_zone_change", "trigger.event.normalized_zone_change", "trigger.placement.apnap"):
            mutated = deepcopy(raw)
            row = next(r for r in mutated["capabilities"] if r["id"] == dependency)
            row["status"] = "blocked"
            row["blockers"] = ["constructed missing owner"]
            registry = CapabilityRegistry(mutated)
            self.assertNotEqual("exact", self.compile(text, registry=registry).status)
        with patch("quorune.compiler.fixed_counter_trigger_nodes.qualified_public_zone_event_binding_spec", return_value=None):
            self.assertNotEqual("exact", self.compile(text).status)

    def test_qualified_zone_measurement_requires_real_runtime_closure(self):
        text = "Whenever another legendary creature you control enters, you gain 1 life."
        candidates = (
            replace(query_record(text), oracle_id="fixture:zone-probe-1"),
            replace(query_record("Warp {2}\n"+text), oracle_id="fixture:zone-probe-2"),
        )
        with patch("quorune.compiler.fixed_counter_trigger_nodes.qualified_public_zone_event_binding_spec", return_value=None):
            baseline = [analyze_card_unlocks(
                compile_oracle_card(row, capability_registry=self.registry, capability_profile="commander_review"),
                program=None, program_error=None, capabilities=self.registry, profile="commander_review",
            ) for row in candidates]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"zone-probe.sqlite3"
            build_fixture_database([bound_witnesses.FIXTURE], path)
            with CardDatabase(path) as database:
                measured = _bound_effect_program_measurement(
                    frontier={"cards":baseline}, bundle_id="bundle:qualified-zone-event-queries",
                    probe_id="qualified-zone-event-query-existing-owner-v1",
                    cards_by_oracle_id={r.oracle_id:r for r in candidates},
                    coverage={"minimum_complete_card_gain":50, "minimum_exact_ability_gain":100,
                              "minimum_material_residual_reduction":100},
                    cohort_fingerprint="constructed-current-frontier", database=database,
                )
        self.assertEqual(2, measured["affected_commander_cards"])
        self.assertEqual(1, measured["complete_card_gain"])
        self.assertEqual(2, measured["exact_ability_gain"])
        self.assertFalse(measured["grants_gameplay_trust"])

    def test_qualified_zone_interaction_fixture_descriptors_are_closed(self):
        # Validate fixture descriptors without constructing a full four-seat
        # session, so API/schema wiring mistakes fail before the slow witness.
        self.assertEqual([0, 3], toughness_change().to_dict()["value"])
        self.assertEqual("remove_all_abilities", ContinuousOperation("remove_all_abilities").to_dict()["op"])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"fixture-contract.sqlite3"
            build_fixture_database([ROOT/"tests/fixtures/qualified-zone-event-cards.json"], path)
            with CardDatabase(path) as database:
                for row in database.iter_cards():
                    with self.subTest(card=row.name):
                        compiled = compile_oracle_card(row, capability_registry=self.registry, capability_profile="commander_review")
                        self.assertEqual("exact", compiled.status)

    def test_quoted_token_body_preserves_qualified_subscription_dependency(self):
        text = ('Whenever another legendary artifact you control enters, create a '
                '1/1 colorless Servo artifact creature token with "{T}: Add {C}."')
        compiled = self.compile(text)
        self.assertEqual("exact", compiled.status)
        outer = next(n for f in compiled.faces for n in f.nodes if n.event == "permanent.enter")
        self.assertIn("trigger.event.qualified_zone_change", outer.capability_dependencies)
        raw = json.loads((ROOT/"quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        row = next(r for r in raw["capabilities"] if r["id"] == "trigger.event.qualified_zone_change")
        row.update(status="blocked", blockers=["constructed missing subscription owner"])
        self.assertNotEqual("exact", self.compile(text, registry=CapabilityRegistry(raw)).status)


class OwnedEntryUnionTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = bound_witnesses.BoundEffectProgramRuntimeTests.session
    add = bound_witnesses.BoundEffectProgramRuntimeTests.add
    prepare = public_zone_witnesses.SelfPublicZoneRuntimeTests.prepare
    assert_closed = public_zone_witnesses.SelfPublicZoneRuntimeTests.assert_closed
    cast = public_zone_witnesses.SelfPublicZoneRuntimeTests.cast
    checkpoint = bound_witnesses.BoundEffectProgramRuntimeTests.checkpoint
    resolve = bound_witnesses.BoundEffectProgramRuntimeTests.resolve
    replay = bound_witnesses.BoundEffectProgramRuntimeTests.replay

    observer_name = "Harbor Census Golem"
    artifact_creature_name = "Quayside Automaton"
    vehicle_name = "Saltpan Barge"
    both_name = "Walking Cargo Sled"
    ordinary_artifact_name = "Harbor Bell"
    ordinary_creature_name = "Riverside Watch"
    token_spell_name = "Assemble a Courier"
    trigger_text = (
        "Dock Count — Whenever another nontoken artifact creature or Vehicle enters under your control, "
        "draw a card."
    )

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        directory = Path(cls.temporary.name)
        cards = []
        for index, (name, type_line, text) in enumerate((
            ("Tideway Speaker", "Legendary Creature — Scout", ""),
            ("Cloudwater Span", "Basic Land — Plains", ""),
            (cls.observer_name, "Artifact Creature — Construct", cls.trigger_text),
            (cls.artifact_creature_name, "Artifact Creature — Construct", ""),
            (cls.vehicle_name, "Artifact — Vehicle", ""),
            (cls.both_name, "Artifact Creature — Vehicle", ""),
            (cls.ordinary_artifact_name, "Artifact", ""),
            (cls.ordinary_creature_name, "Creature — Scout", ""),
            (cls.token_spell_name, "Instant", "Create a 1/1 colorless Servo artifact creature token."),
        ), 1):
            card = {
                "oracle_id": f"a84dd3db-d4f8-4a59-ac7e-71c776fb{index:04d}",
                "name": name, "type_line": type_line, "oracle_text": text or None,
                "mana_cost": "" if "Land" in type_line else "{0}", "cmc": 0,
                "layout": "normal", "color_identity": [], "colors": [], "keywords": [],
                "legalities": {"commander": "legal"},
            }
            if "Creature" in type_line or "Vehicle" in type_line:
                card.update(power="2", toughness="2")
            if "Land" in type_line:
                card["produced_mana"] = ["W"]
            cards.append(card)
        source = directory / "original-owned-entry.json"
        source.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": []}), encoding="utf-8")
        database = directory / "original-owned-entry.sqlite3"
        build_fixture_database(source, database)
        cls.db = CardDatabase(database)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Tideway Speaker"
        cls.deck = DeckDefinition("Original owned entry", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Cloudwater Span", 30),
        ], [commander])

    def _resolve_entry_spell(self, session):
        ref = session.state.stack[-1].ref
        for _ in range(20):
            if all(item.ref != ref for item in session.state.stack):
                return
            principal, = session.pending_principals()
            outcome = session.act(principal, {"action_id": "pass"})
            self.assertTrue(outcome.ok, outcome.summary)
        self.fail("The original entry spell did not resolve")

    def _enter(self, name, *, actor="A", matches=False):
        session = self.session(143708023)
        engine = session.engine
        observer_enters = name == self.observer_name
        observer = self.add(engine, self.observer_name, zone="hand" if observer_enters else "battlefield",
                            ref="original-census")
        piece = observer if observer_enters else self.add(engine, name, seat=actor, zone="hand", ref="original-piece")
        self.assert_closed(session, observer)
        session.state.config.semantic_policy = "trusted_only"
        self.prepare(session, actor=actor, active=actor)
        self.checkpoint(session)

        draw_counts = {seat: len(session.state.players[seat].draw_history) for seat in "AB"}
        self.cast(session, actor, piece)
        self._resolve_entry_spell(session)
        if name == self.token_spell_name:
            created, = (card for card in session.state.cards.values() if card.is_token)
            self.assertEqual(("battlefield", "A"), (created.zone, created.controller))
            types, _, _ = engine._type_parts(engine._effective_card_data(created)["type_line"])
            self.assertTrue({"artifact", "creature"} <= set(types))
        else:
            self.assertEqual("battlefield", session.state.cards[piece.object_id].zone)
        triggered = [item for item in session.state.stack if item.source_object_id == observer.object_id]
        self.assertEqual(int(matches), len(triggered),
                         "Each qualifying committed object must place exactly one subscription.")
        if matches:
            item = triggered[0]
            self.assertEqual("permanent.enter", item.context["event"])
            self.assertEqual([], item.targets)
            self.assertEqual("A", item.controller)
            self.assertEqual(engine.state.cards[piece.object_id].ref, item.context["card"])
            session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(draw_counts["A"] + int(matches), len(session.state.players["A"].draw_history))
        self.assertEqual(draw_counts["B"], len(session.state.players["B"].draw_history))
        self.replay(session)

    def test_owned_nontoken_entry_union_counts_each_matching_occurrence_once(self):
        for name in (self.artifact_creature_name, self.vehicle_name, self.both_name):
            with self.subTest(permanent=name):
                self._enter(name, matches=True)

    def test_owned_nontoken_entry_union_excludes_other_players_tokens_and_source(self):
        for name, actor in (
            (self.artifact_creature_name, "B"),
            (self.ordinary_artifact_name, "A"),
            (self.ordinary_creature_name, "A"),
            (self.token_spell_name, "A"),
            (self.observer_name, "A"),
        ):
            with self.subTest(permanent=name, actor=actor):
                self._enter(name, actor=actor)

    def test_owned_nontoken_entry_union_keeps_complete_condition_and_existing_authority(self):
        from quorune.compiler.qualified_zone_event_bindings import (
            QUALIFIED_ZONE_CAPABILITY, _controlled_nontoken_entry_union_spec,
        )

        record = self.db.lookup(self.observer_name)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(QUALIFIED_ZONE_CAPABILITY, node.capability_dependencies)
        self.assertEqual("permanent.enter", node.event)
        self.assertIsNone(node.target_schema)
        condition = _controlled_nontoken_entry_union_spec(self.trigger_text.split(" — ", 1)[1]).condition
        self.assertEqual(condition, node.event_condition)
        original = self.trigger_text
        for changed in (original.replace("nontoken ", ""), original.replace("another ", ""),
                        original.replace("draw a card.", "draw a card and lose 1 life.")):
            without_label = changed.split(" — ", 1)[1]
            self.assertIsNone(_controlled_nontoken_entry_union_spec(without_label))

    def test_owned_nontoken_entry_union_artifact_only_mutant_is_killed(self):
        from quorune.compiler import qualified_zone_event_bindings

        original = qualified_zone_event_bindings._controlled_nontoken_entry_union_spec

        def admit_plain_artifacts(text):
            parsed = original(text)
            if parsed is None:
                return None
            condition = deepcopy(parsed.condition)
            condition["all"][-1]["any"][0]["all"].pop()
            return replace(parsed, condition=condition)

        with patch.object(qualified_zone_event_bindings, "_controlled_nontoken_entry_union_spec", admit_plain_artifacts):
            with self.assertRaisesRegex(AssertionError, "exactly one subscription"):
                self._enter(self.ordinary_artifact_name)


class QualifiedZoneEventRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "qualified-zone.sqlite3"
        build_fixture_database([bound_witnesses.FIXTURE, ROOT / "tests/fixtures/qualified-zone-event-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Generic Query Deck", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 99)
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    session = bound_witnesses.BoundEffectProgramRuntimeTests.session
    add = bound_witnesses.BoundEffectProgramRuntimeTests.add
    checkpoint = bound_witnesses.BoundEffectProgramRuntimeTests.checkpoint
    resolve = bound_witnesses.BoundEffectProgramRuntimeTests.resolve
    replay = bound_witnesses.BoundEffectProgramRuntimeTests.replay

    def ready(self, session, source, mana):
        # An exact generic permanent with no text legitimately has no executable
        # SemanticProgram; its ordinary card declaration supplies cast trust.
        programs = session.engine.semantics.programs_for_oracle(source.oracle_id)
        if programs:
            return bound_witnesses.BoundEffectProgramRuntimeTests.ready(self, session, source, mana)
        engine = session.engine
        self.assertTrue(engine._trusted_generic_spell(engine.card_record(source)))
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.players["A"].mana_pool.update(mana)
        engine._grant_priority("A")
        engine.pump()
        return next(action for action in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"] if action.get("card") == source.ref)

    def cast(self, session, source, mana, targets=()):
        action = self.ready(session, source, mana)
        result = session.act("pilot:A", {"action_id":action["id"], "targets":list(targets), "pay":"auto"})
        self.assertTrue(result.ok, result.summary)
        return result

    def test_trusted_entry_queries_use_current_characteristics_without_targeting(self):
        session = self.session(229001)
        engine = session.engine
        observer = self.add(engine, "Generic Query Entry Observer")
        wing = self.add(engine, "Generic Query Wing", zone="hand")
        action = self.ready(session, wing, {"W":1})
        self.checkpoint(session)
        self.assertTrue(engine.semantic_program_is_current_trusted(engine.semantics.programs_for_oracle(observer.oracle_id)[0]))
        result = session.act("pilot:A", {"action_id":action["id"], "pay":"auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve(session)
        self.assertEqual("battlefield", wing.zone)
        self.assertEqual(41, engine.state.players["A"].life)
        self.assertIn("hexproof", engine._combat_keywords(wing))
        self.assertEqual(0, engine.state.players["A"].mana_pool["W"])
        self.assertTrue(any(event.kind == "permanent_entered" for event in engine.state.turn_history.events))
        self.replay(session, load=True)
        body = self.add(engine, "Generic Bound Body", zone="hand", ref="white-nonflying")
        self.cast(session, body, {"W":1})
        self.resolve(session)
        self.assertEqual(41, engine.state.players["A"].life)

    def test_source_union_and_shared_ability_removal_use_existing_owners(self):
        session = self.session(229002)
        engine = session.engine
        source = self.add(engine, "Generic Query Union Observer", zone="hand")
        self.cast(session, source, {"W":1})
        self.resolve(session)
        self.assertEqual(41, engine.state.players["A"].life)
        # The source is white, so its self branch must not acquire the red qualifier.
        white = self.add(engine, "Generic Query Wing", zone="hand")
        self.cast(session, white, {"W":1})
        self.resolve(session)
        self.assertEqual(41, engine.state.players["A"].life)
        observer = self.add(engine, "Generic Query Entry Observer")
        # This fixture-only layer interaction uses the represented canonical
        # effect owner, not an unimplemented printed removal spell.
        create_resolution_continuous_effect(
            engine, source=ResolutionEffectSource(stack_ref="fixture:layer-6-removal"),
            targets=(observer,), layer=Layer.ABILITY, sublayer="6",
            operations=(ContinuousOperation("remove_all_abilities"),),
        )
        wing = self.add(engine, "Generic Query Wing", zone="hand", ref="muted-wing")
        self.cast(session, wing, {"W":1})
        self.resolve(session)
        self.assertEqual(41, engine.state.players["A"].life)
        expire_end_of_turn_continuous_effects(engine.state)
        next_wing = self.add(engine, "Generic Query Wing", zone="hand", ref="restored-wing")
        action = self.ready(session, next_wing, {"W":1})
        self.checkpoint(session)
        result = session.act("pilot:A", {"action_id":action["id"], "pay":"auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve(session)
        self.assertEqual(42, engine.state.players["A"].life)
        self.replay(session)

    def test_departure_queries_preserve_lki_controller_and_replacement_destinations(self):
        session = self.session(229003)
        engine = session.engine
        observer_a = self.add(engine, "Generic Query Death Observer")
        observer_b = self.add(engine, "Generic Query Death Observer", seat="B", ref="observer-b")
        stolen = self.add(engine, "Generic Query Small Body", ref="stolen")
        create_resolution_continuous_effect(
            engine, source=ResolutionEffectSource(stack_ref="fixture:toughness-change"),
            targets=(stolen,), layer=Layer.POWER_TOUGHNESS, sublayer="7c",
            operations=(toughness_change(),),
        )
        self.assertEqual(4, engine._numeric_stat(stolen.object_id, "toughness"))
        engine.change_control(stolen.object_id, "B", reason="constructed control effect")
        engine.move_card(stolen.object_id, "graveyard", semantic_events=True, log=False)
        engine._stabilize()
        engine._grant_priority("A")
        engine.pump()
        self.resolve(session)
        self.assertEqual(40, engine.state.players["A"].life)
        self.assertEqual(41, engine.state.players["B"].life)
        self.assertEqual(1, engine._numeric_stat(stolen.object_id, "toughness"))
        self.assertIn(stolen.object_id, engine.state.players["A"].zones["graveyard"])
        token = self.add(engine, "Generic Query Wing", ref="token")
        token.is_token = True
        token.object_kind = "token"
        engine.move_card(token.object_id, "graveyard", semantic_events=True, log=False)
        engine._stabilize()
        self.assertFalse(engine.state.stack)
        self.add(engine, "Generic Query Leave Observer")
        self.add(engine, "Generic Query Exiler", seat="B")
        recipient = self.add(engine, "Generic Query Wing", ref="redirected")
        engine.move_card(recipient.object_id, "graveyard", semantic_events=True, log=False)
        engine._stabilize()
        engine._grant_priority("A")
        engine.pump()
        self.resolve(session)
        self.assertEqual("exile", recipient.zone)
        # Its leave occurred, but the competing destination prevented its death.
        self.assertEqual(42, engine.state.players["A"].life)
        self.assertEqual(41, engine.state.players["B"].life)
        self.assertEqual("battlefield", observer_a.zone)
        self.assertEqual("battlefield", observer_b.zone)

    def test_simultaneous_qualified_deaths_keep_apnap_and_full_consequences(self):
        session = self.session(229004)
        engine = session.engine
        sources = {seat:self.add(engine, "Generic Query Death Observer", seat=seat, ref="observer-"+seat) for seat in "AC"}
        victims = {seat:self.add(engine, "Generic Query Small Body", seat=seat, ref="victim-"+seat) for seat in "AC"}
        for seat, victim in victims.items():
            create_resolution_continuous_effect(
                engine, source=ResolutionEffectSource(stack_ref="fixture:toughness-"+seat),
                targets=(victim,), layer=Layer.POWER_TOUGHNESS, sublayer="7c",
                operations=(toughness_change(),),
            )
            self.assertEqual(4, engine._numeric_stat(victim.object_id, "toughness"))
        private = self.add(engine, "Generic Bound Growth", seat="B", zone="hand", ref="private-b-hand")
        wipe = self.add(engine, "Generic Query Wipe", zone="hand")
        action = self.ready(session, wipe, {"W":1})
        self.checkpoint(session)
        result = session.act("pilot:A", {"action_id":action["id"], "pay":"auto"})
        self.assertTrue(result.ok, result.summary)
        # Resolve the wipe but retain the ordinary APNAP triggers for inspection.
        for _ in range(12):
            if not any(item.kind == "spell" for item in engine.state.stack):
                break
            result = session.act(session.pending_principals()[0], {"action_id":"pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual(["A", "C"], [item.controller for item in engine.state.stack])
        self.assertEqual([sources[seat].object_id for seat in "AC"], [item.source_object_id for item in engine.state.stack])
        self.assertTrue(all(item.context["event"] == "creature.dies" for item in engine.state.stack))
        for seat in "AC":
            self.assertEqual("graveyard", sources[seat].zone)
            self.assertEqual("graveyard", victims[seat].zone)
            self.assertEqual(1, engine._numeric_stat(victims[seat].object_id, "toughness"))
            self.assertEqual(40, engine.state.players[seat].life)
        for seat in "ABCD":
            packet = session.packet("pilot:"+seat, full=True)
            self.assertNotIn("library_order", json.dumps(packet))
            if seat != "B":
                self.assertNotIn(private.ref, json.dumps(packet))
        resumed = self.replay(session, load=True)
        self.resolve(resumed)
        self.assertEqual(41, resumed.state.players["A"].life)
        self.assertEqual(41, resumed.state.players["C"].life)
        self.replay(resumed)

    def test_qualified_trigger_targets_share_offer_validation_and_stale_revalidation(self):
        session = self.session(229005)
        engine = session.engine
        observer = self.add(engine, "Generic Query Target Observer")
        legal = self.add(engine, "Generic Bound Body", seat="B", ref="legal-target")
        hexproof = self.add(engine, "Generic Query Wing", seat="B", ref="illegal-hexproof")
        artifact = self.add(engine, "Generic Query Legendary Artifact", zone="hand")
        self.cast(session, artifact, {"C":2})
        pending = self.resolve(session)
        self.assertEqual("semantic.target", pending.kind)
        packet = session.packet("pilot:A", full=True)["decision"]
        schema = packet["ctx"]["target_schema"]
        offered = json.dumps(schema)
        self.assertIn(legal.ref, offered)
        self.assertNotIn(hexproof.ref, offered)
        self.assertNotIn(observer.ref, offered)
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:A", {"action_id":"choose", "targets":[hexproof.ref]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        legal = engine.state.cards[legal.object_id]
        accepted = session.act("pilot:A", {"action_id":"choose", "targets":[legal.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        engine.move_card(legal.object_id, "exile", log=False)
        engine.move_card(legal.object_id, "battlefield", controller="B", log=False)
        engine._stabilize()
        self.resolve(session)
        self.assertFalse(legal.tapped)
