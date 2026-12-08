"""Original target, colorless source facts, DEBT and replay witnesses."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import ProtectionQualityKind, ability_fragment_to_dict, parse_protection_line, protection_specs
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.protection import ProtectionSource, ProtectionVerdict, protection_verdict
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.replacement.immutable import freeze_value, thaw_value
from scripts.build_test_database import build_fixture_database


class ColorlessProtectionWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "chroma-ward.json"
        common = {"mana_cost": "{W}", "cmc": 1, "colors": ["W"], "color_identity": ["W"],
                  "layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "type_line": "Creature — Scout", "power": "1", "toughness": "2"}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000901108", "name": "Spectrum Sentinel",
             "oracle_text": "{T}: Another target creature you control gains protection from colorless or the color of your choice until end of turn."},
            {"oracle_id": "00000000-0000-4000-8000-000000901109", "name": "Larkspur Escort", "oracle_text": ""},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        path = folder / "chroma-ward.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Spectrum Sentinel", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _begin(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Spectrum Sentinel")
        recipient = self.add(game.engine, "Larkspur Escort", ref="WARD-OWN")
        opponent = self.add(game.engine, "Larkspur Escort", seat="C", ref="WARD-OTHER")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [row for row in offers if row["id"].startswith(f"activate:{source.ref}:")]
        self.assertEqual({recipient.ref}, set(action["target_schema"]["legal_refs"]))
        command = {"action_id": action["id"], "targets": [recipient.ref], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        for invalid in (source.ref, opponent.ref):
            result = game.act("pilot:A", {**command, "targets": [invalid]})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        schema = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
        self.assertEqual({"W", "U", "B", "R", "G", "colorless"}, set(schema["legal_values"]))
        return game, source, recipient, schema["field"]

    def test_known_zero_color_facts_are_distinct_from_missing_facts(self):
        fragment, = parse_protection_line("Protection from colorless")
        self.assertEqual(ProtectionQualityKind.PREDICATE, fragment.quality_kind)
        self.assertEqual("colorless", fragment.source_predicate.color_count)
        protected = {"ability_fragments": [ability_fragment_to_dict(fragment)]}
        for info, outcome in (
            ({"type_line": "Artifact", "colors": []}, ProtectionVerdict.BLOCKED),
            ({"type_line": "Artifact Creature", "colors": ["R", "U"]}, ProtectionVerdict.ALLOWED),
            ({"type_line": "Artifact"}, ProtectionVerdict.UNRESOLVED),
            ({"type_line": "Artifact", "colors": ["C"]}, ProtectionVerdict.UNRESOLVED),
        ):
            with self.subTest(source=info):
                self.assertIs(outcome, protection_verdict(protected, ProtectionSource.from_characteristics(info)))
        self.assertIs(ProtectionVerdict.UNRESOLVED, protection_verdict(protected, None))

    def test_exact_scope_and_chosen_branch_round_trip_through_active_game(self):
        for selection, expected in (("colorless", ProtectionQualityKind.PREDICATE), ("R", ProtectionQualityKind.COLOR)):
            with self.subTest(selection=selection):
                game, source, target, field = self._begin(901108 + int(selection == "R"))
                program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
                descriptor, = program.effects
                malformed = thaw_value(freeze_value(descriptor))
                malformed["then_by_choice"]["colorless"] = malformed["then_by_choice"]["W"]
                for changed in (replace(program, effects=(malformed,)), replace(program, cost_schema=None)):
                    binding = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
                    self.assertFalse(binding["strict"])
                game = self.replay(game, load=True)
                command = {"action_id": "choose", field: selection}
                before = authoritative_state_hash(game.state)
                for actor, response in (("C", command), ("A", {**command, field: "C"})):
                    denied = game.act("pilot:" + actor, response)
                    self.assertFalse(denied.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                current, = protection_specs(game.engine._effective_ability_fragments(game.state.cards[target.object_id]))
                self.assertIs(expected, current.quality_kind)
                protected = game.engine._effective_card_data(game.state.cards[target.object_id])
                allowed, blocked = (ProtectionSource(colors=frozenset({"R"})), ProtectionSource()) if selection == "colorless" else (ProtectionSource(), ProtectionSource(colors=frozenset({"R"})))
                self.assertIs(ProtectionVerdict.ALLOWED, protection_verdict(protected, allowed))
                self.assertIs(ProtectionVerdict.BLOCKED, protection_verdict(protected, blocked))
                self.replay(game, load=True)

    def test_stale_target_or_changed_controller_cannot_receive_the_grant(self):
        for mutate in ("incarnation", "controller"):
            with self.subTest(mutation=mutate):
                game, _, target, field = self._begin(901111 + int(mutate == "incarnation"))
                current = game.state.cards[target.object_id]
                if mutate == "incarnation":
                    current.zone_change_counter += 1
                else:
                    game.state.players["A"].zones["battlefield"].remove(current.object_id)
                    game.state.players["C"].zones["battlefield"].append(current.object_id)
                    current.controller = "C"
                result = game.act("pilot:A", {"action_id": "choose", field: "colorless"})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((), protection_specs(game.engine._effective_ability_fragments(game.state.cards[target.object_id])))

    def test_mutation_dropping_selected_colorless_effect_leaves_no_protection(self):
        game, _, target, field = self._begin(901419)
        with patch("quorune.semantic_choices.scalar.chosen_card_type_protection_target_result",
                   return_value=()) as changed:
            result = game.act("pilot:A", {"action_id": "choose", field: "colorless"})
        self.assertTrue(result.ok, result.summary)
        changed.assert_called_once()
        self.assertIsNone(self.resolve(game))
        self.assertEqual((), protection_specs(game.engine._effective_ability_fragments(game.state.cards[target.object_id])))
