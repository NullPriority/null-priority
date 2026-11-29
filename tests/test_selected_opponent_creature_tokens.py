"""Strive announces distinct opponents, then counts their live creatures once."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.selected_opponent_creature_tokens import CAPABILITY
from scripts.build_test_database import build_fixture_database


SOURCE = "Call the Coppercoats"
PROFILE = "commander_review"


class SelectedOpponentCreatureTokenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "opponent-creatures.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/selected-opponent-creature-token-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Selected opponent creature tokens", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def ready(self, game, spell, **mana):
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, spell)
        self.prepare(game, mana=mana)
        self.checkpoint(game)

    def reject(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act(f"pilot:{actor}", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def accept(self, game, actor, command):
        accepted = game.act(f"pilot:{actor}", command)
        self.assertTrue(accepted.ok, accepted.summary)

    def tokens(self, game, seat, *, name="Human Soldier", power=1, color="W"):
        tokens = [card for card in game.state.cards.values()
                  if card.is_token and card.zone == "battlefield" and card.controller == seat]
        for token in tokens:
            self.assertEqual((f"{name} Token", seat, False), (token.printed_name, token.owner, token.tapped))
            self.assertEqual(power, game.engine._numeric_stat(token.object_id, "power"))
            self.assertEqual(power, game.engine._numeric_stat(token.object_id, "toughness"))
            effective = game.engine._effective_card_data(token)
            self.assertEqual({color}, set(effective["colors"]))
            # Creature types and Artifact status come from the canonical token definition.
            types, subtypes, _ = game.engine._type_parts(effective["type_line"])
            self.assertEqual({"creature"}, types)
            self.assertEqual(set(name.lower().split()), subtypes)
        return tokens

    def test_closed_result_rejects_changed_oracle_or_borrowed_target_scope(self):
        row = self.db.lookup(SOURCE)
        def compile_row(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)

        ir = compile_row(row)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        for original, mutated in (
            ("target opponents", "target players"),
            ("those opponents control", "you control"),
            ("the number of creatures", "the greatest number of creatures"),
        ):
            self.assertNotEqual("exact", compile_row(replace(
                row, oracle_text=row.oracle_text.replace(original, mutated),
            )).status)
        with patch("quorune.compiler.any_number_target_sets._opponent_creature_token_template", return_value=None):
            self.assertNotEqual("exact", compile_row(row).status)

        game = self.session(132001)
        spell = self.add(game.engine, SOURCE, zone="hand")
        self.assert_closed(game, spell)
        program, = [p for p in game.engine.semantics.programs_for_oracle(spell.oracle_id) if p.event == "resolve"]
        self.assertIn(CAPABILITY, program.capability_dependencies)
        deps = tuple(c for c in program.capability_dependencies if c != CAPABILITY)
        for altered in (
            replace(program, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict()),
            replace(program, target_schema={**program.target_schema, "player_relation": "any"}),
            replace(program, effects=({**program.effects[0], "quantity": {"kind": "selected_opponent_creature_count",
                                                                         "schema_version": True}},)),
        ):
            binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(binding["strict"], binding)

    def test_actual_prices_and_one_live_token_group_with_current_creatures(self):
        game = self.session(132002)
        spell = self.add(game.engine, SOURCE, zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        create = self.add(game.engine, "Raise the Alarm", seat="C", zone="hand")
        leaving = self.add(game.engine, "Generic Bound Body", seat="B", ref="leaving-b")
        for seat in "CAD":
            self.add(game.engine, "Generic Bound Body", seat=seat, ref=f"live-{seat}")
        self.add(game.engine, "Generic Bound Plains", seat="C")
        game.state.players["B"].mana_pool.update({"U": 1})
        game.state.players["C"].mana_pool.update({"C": 1, "W": 1})
        self.ready(game, spell, C=3, W=2)
        offer = self.action(game, "A", spell)
        self.assertEqual({"B", "C", "D"}, set(offer["target_schema"]["legal_refs"]))
        prices = offer["cost_options"][0]["target_costs"]["prices"]
        self.assertEqual({0, 1, 2}, {row["target_count"] for row in prices})
        for targets in (["B", "B"], ["A", "C"], ["B", "C", "D"]):
            self.reject(game, "A", {"action_id": offer["id"], "targets": targets, "pay": "auto"})
        self.cast(game, "A", spell, ["B", "C"])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.cast(game, "B", bounce, [leaving.ref])
        self.resolve_top(game)
        self.cast(game, "C", create)
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        tokens = self.tokens(game, "A")
        self.assertEqual(3, len(tokens))
        self.assertEqual(1, len({card.zone_timestamp for card in tokens}))
        self.assertEqual("hand", game.state.cards[leaving.object_id].zone)
        self.replay(game, load=True)

    def test_zero_and_lost_opponent_slots_use_their_distinct_resolution_paths(self):
        for targets, expected in (((), 0), (("B",), 0), (("B", "C"), 2)):
            with self.subTest(targets=targets):
                game = self.session(132010 + len(targets))
                spell = self.add(game.engine, SOURCE, zone="hand")
                aegis = self.add(game.engine, "Aegis of the Gods", seat="B", zone="hand")
                self.add(game.engine, "Vedalken Orrery", seat="B")
                self.add(game.engine, "Generic Bound Body", seat="B", ref="protected-body")
                for index in range(2):
                    self.add(game.engine, "Generic Bound Body", seat="C", ref=f"surviving-{index}")
                game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
                self.ready(game, spell, C=2 + int(len(targets) == 2), W=1 + int(len(targets) == 2))
                self.cast(game, "A", spell, list(targets))
                stack_ref = game.state.stack[-1].ref
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.cast(game, "B", aegis)
                self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, len(self.tokens(game, "A")))
                illegal = [event for event in game.state.events if event.code == "target.illegal"]
                self.assertEqual(1 if targets else 0, len(illegal))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertNotIn(stack_ref, {item.ref for item in game.state.stack})
                self.replay(game, load=True)

    def test_copy_has_unchanged_cardinality_and_uses_its_own_opponents(self):
        game = self.session(132020)
        spell = self.add(game.engine, SOURCE, zone="hand")
        copy = self.add(game.engine, "Reverberate", seat="B", zone="hand")
        for index, seat in enumerate("ABCCD"):
            self.add(game.engine, "Generic Bound Body", seat=seat, ref=f"copy-count-{index}")
        game.state.players["B"].mana_pool.update({"R": 2})
        self.ready(game, spell, C=3, W=2)
        self.cast(game, "A", spell, ["B", "C"])
        self.cast(game, "B", copy, [game.state.stack[-1].ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
        for bad in (["A", "C", "D"], ["A", "A"], [{"ref": "B"}, "A"]):
            with self.subTest(rejected_copy_targets=bad):
                self.reject(game, "B", {"action_id": "choose", "targets": bad})
        game = self.replay(game, load=True)
        # An unchanged target can be retained even if it is illegal for the copy.
        self.accept(game, "B", {"action_id": "choose", "targets": [{"retain": 0}, "A"]})
        copied = game.state.stack[-1]
        self.assertEqual(("B", ["B", "A"]), (copied.controller, copied.targets))
        self.assertEqual(0, sum(game.state.players["B"].mana_pool.values()))
        self.resolve_top(game)
        self.assertEqual(1, len(self.tokens(game, "B")))
        self.assertFalse(self.tokens(game, "A"))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        # B is still a legal target for A; B's just-created token counts.
        self.assertEqual(4, len(self.tokens(game, "A")))
        self.assertEqual(1, len(self.tokens(game, "B")))
        self.replay(game, load=True)

    def test_cascade_preserves_strive_and_one_token_replacement_continuation(self):
        game = self.session(132030)
        party = self.add(game.engine, "Boarding Party", zone="hand")
        spell = self.add(game.engine, SOURCE, zone="library")
        library = game.state.players["A"].zones["library"]
        library.remove(spell.object_id)
        library.insert(0, spell.object_id)
        for seat in "BC":
            self.add(game.engine, "Generic Bound Body", seat=seat, ref=f"cascade-count-{seat}")
        self.add(game.engine, "Parallel Lives")
        self.add(game.engine, "Anointed Procession")
        self.ready(game, spell, C=6, R=1, W=1)
        self.cast(game, "A", party)
        pending = self.resolve(game)
        self.assertEqual(("selection.exile_cast", ["A"]), (pending.kind, pending.actors))
        self.reject(game, "A", {"action_id": "cast", "targets": ["B", "C", "D"], "pay": "auto"})
        self.accept(game, "A", {"action_id": "cast", "targets": ["B", "C"], "pay": "auto"})
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        self.assertFalse(self.tokens(game, "A"))
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        self.reject(game, "B", {"action_id": "choose", "replacement": options[0]["id"]})
        self.accept(game, "A", {"action_id": "choose", "replacement": options[0]["id"]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(8, len(self.tokens(game, "A")))
        self.replay(game, load=True)
