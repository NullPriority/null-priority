"""Independently authored native and replay control for committed receipt history."""
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import NAMESPACE_DNS, uuid5

from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.card_programs.adapters import compile_card_program
from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
from quorune.counter_placement import CounterPlacementRequest, place_counters
from quorune.counter_placement_event_model import (
    FIRST_COUNTER_RECEIPT_CAPABILITY, FIRST_COUNTER_RECEIPT_EVENT, first_counter_receipt_condition,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.public_history_query_model import current_source_counter_receipt_query, matching_public_history_events
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_runtime.counter_replacements import CounterQuantityReplacementV2Handler, CounterReplacementSourceContext
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


LEADER = "Slate Relay Foreman"
SUPPLY = "Slate Relay Flats"
RECIPIENT = "Slate Survey Automaton"
PLACEMENT = "Calibrate the Survey Gear"
GRANTER = "Slate Observatory Relay"
OVERNIGHT = "Survey the Night Station"
DRAW_GRANTER = "Mosaic Signal Keeper"
PREFIX = "Whenever one or more counters are put on this creature for the first time each turn, "
GRANT = 'Artifact creatures you control have "' + PREFIX + 'you gain 3 life."'
PROFILE = "commander_review"


def card(name, types, *, stats=False, mana="", effect=""):
    return {
        "oracle_id": str(uuid5(NAMESPACE_DNS, "rank2184.invalid." + name)),
        "name": name,
        "mana_cost": mana,
        "cmc": 1 if mana else 0,
        "type_line": types,
        "oracle_text": effect,
        "power": "2" if stats else None,
        "toughness": "3" if stats else None,
        "colors": [],
        "color_identity": ["W"] if name == SUPPLY else [],
        "keywords": [],
        "produced_mana": ["W"] if name == SUPPLY else [],
        "layout": "normal",
        "legalities": {"commander": "legal"},
    }


class FirstCounterReceiptTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sandbox = TemporaryDirectory()
        cls.addClassCleanup(cls.sandbox.cleanup)
        local = Path(cls.sandbox.name)
        fixture = local / "synthetic.json"
        fixture.write_text(json.dumps({
            "schema_version": 1,
            "fixture_kind": "compact-ci",
            "cards": [
                card(LEADER, "Legendary Artifact Creature — Golem", stats=True, mana="{1}"),
                card(SUPPLY, "Basic Land — Plains"),
                card(RECIPIENT, "Artifact Creature — Construct", stats=True, mana="{1}"),
                card("Slate Insulated Probe", "Artifact Creature — Drone", stats=True, mana="{1}", effect="Slate Insulated Probe can’t have counters put on it."),
                card("Slate Ingress Automaton", "Artifact Creature — Construct", stats=True, mana="{1}", effect="This creature enters with three +1/+1 counters on it."),
                card(PLACEMENT, "Instant", mana="{1}", effect="Put three +1/+1 counters on target artifact creature."),
                card(GRANTER, "Enchantment", mana="{1}", effect=GRANT),
                card(OVERNIGHT, "Instant", mana="{0}", effect="Put two +1/+1 counters on target artifact creature."),
                card(DRAW_GRANTER, "Creature — Artificer", stats=True, mana="{1}", effect='Other creatures you control have "'
                     + PREFIX + 'draw two cards."'),
            ],
            "rulings": [],
        }), encoding="utf-8")
        output = local / "synthetic.sqlite3"
        build_fixture_database(fixture, output)
        cls.db = CardDatabase(output)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Slate Relay", [DeckEntry(LEADER, 1, "commander"), DeckEntry(SUPPLY, 34)], [LEADER])

    @classmethod
    def tearDownClass(cls):
        # The registered class cleanups own both resources.
        pass

    @staticmethod
    def receipts(game, card):
        return matching_public_history_events(
            game.state, card.controller, current_source_counter_receipt_query(),
            source_incarnation=game.state.cards[card.object_id].logical_object_id,
        )

    def test_granted_first_positive_counter_receipt_replays_original_incarnation(self):
        game = self.session(2186)
        earlier = self.add(game.engine, RECIPIENT, seat="A", ref="receipt-already-seen")
        fresh = self.add(game.engine, RECIPIENT, seat="A", ref="receipt-first-with-relay")
        opponent = self.add(game.engine, RECIPIENT, seat="B", ref="receipt-outside-grant")
        provider = self.add(game.engine, GRANTER, seat="A", zone="hand", ref="relay-enchantment")
        spells = [self.add(game.engine, PLACEMENT, seat="A", zone="hand", ref=f"relay-adjust-{index}") for index in range(4)]
        overnight = [self.add(game.engine, OVERNIGHT, seat="B", zone="hand", ref=f"overnight-{index}") for index in range(2)]
        self.assert_closed(game, provider)
        self.prepare(game, mana={"C": 5})
        self.checkpoint(game)
        starting = {seat: game.state.players[seat].life for seat in ("A", "B")}

        def resolve(spell, *targets):
            self.cast_for(game, "A", spell, list(targets))
            self.assertIsNone(self.resolve(game))

        resolve(spells[0], earlier.ref)
        self.assertEqual(1, len(self.receipts(game, earlier)))
        self.assertEqual(starting["A"], game.state.players["A"].life)
        resolve(provider)
        resolve(spells[1], earlier.ref)
        self.assertEqual(starting["A"], game.state.players["A"].life)
        resolve(spells[2], fresh.ref)
        self.assertEqual(starting["A"] + 3, game.state.players["A"].life)
        resolve(spells[3], opponent.ref)
        self.assertEqual(starting["A"] + 3, game.state.players["A"].life)
        self.assertEqual(starting["B"], game.state.players["B"].life)
        self.assertEqual((1, 1, 1), tuple(len(self.receipts(game, item)) for item in (earlier, fresh, opponent)))
        active_turn = game.state.turn_sequence
        original_incarnation = game.state.cards[fresh.object_id].logical_object_id
        self.until(game, lambda match: (
            match.state.turn_sequence > active_turn
            and match.state.active_player == "B"
            and match.state.phase == "precombat_main"
            and match.state.pending_decision is not None
            and match.state.pending_decision.kind == "priority"
        ))
        self.assertEqual(original_incarnation, game.state.cards[fresh.object_id].logical_object_id)
        self.assertEqual((), self.receipts(game, fresh))
        self.assertEqual(starting["A"] + 3, game.state.players["A"].life)
        for night_spell in overnight:
            self.cast_for(game, "B", night_spell, [fresh.ref])
            self.assertIsNone(self.resolve(game))
            self.assertEqual(starting["A"] + 6, game.state.players["A"].life)
            (receipt,) = self.receipts(game, fresh)
            self.assertEqual(original_incarnation, receipt.object_incarnation)
        self.assertEqual(starting["B"], game.state.players["B"].life)
        self.replay(game, load=True)

    def test_first_counter_receipt_uses_positive_commits_and_incomplete_history(self):
        game = self.session(2185)
        engine = game.engine
        engine.state.players["A"].mana_pool["C"] = 1
        blocked = self.add(engine, "Slate Insulated Probe", seat="A")
        other = self.add(engine, "Slate Survey Automaton", seat="B", ref="remote-survey")
        ingress = self.add(engine, "Slate Ingress Automaton", seat="A", zone="hand")
        place = CounterPlacementRequest

        refused, = place_counters(
            engine, [place("permanent", blocked.object_id, "charge", 3, "B")], reason="blocked probe",
        )
        self.assertEqual((3, 0), (refused.requested, refused.placed))
        self.assertEqual((), self.receipts(game, blocked))

        dampened = self.add(engine, "Slate Survey Automaton", seat="A", ref="dampened-survey")
        handler = CounterQuantityReplacementV2Handler()
        replacement = handler.replacement_effect(
            {
                "schema_version": 2,
                "handler_id": handler.handler_id,
                "event": "counter.place",
                "condition": {
                    "effect_scope": "any",
                    "placing_player_relation": "any",
                    "target_controller_relation": "source_controller",
                    "target_kinds": ["permanent"],
                    "target_types_all": ["creature"],
                    "target_types_any": [],
                    "counter_names": ["-1/-1"],
                },
                "modification": {"multiplier": 1, "additional": -1},
            },
            CounterReplacementSourceContext("slate-dampener", "A"),
        )
        # Inject one typed synthetic replacement source. Resolution and the
        # positive-commit/history authority remain the actual production path.
        with patch("quorune.counter_placement.collect_counter_placement_replacement_effects", return_value=(replacement,)):
            reduced, = place_counters(
                engine, [place("permanent", dampened.object_id, "-1/-1", 1, "B")], reason="dampened probe",
            )
        self.assertEqual((1, 0), (reduced.requested, reduced.placed))
        self.assertEqual((), self.receipts(game, dampened))
        rows = place_counters(engine, [
            place("permanent", other.object_id, "charge", 3, "A"),
            place("permanent", other.object_id, "+1/+1", 2, "A"),
        ], reason="one mixed counter instruction")
        self.assertEqual((3, 2), tuple(row.placed for row in rows))
        (first_receipt,) = self.receipts(game, other)
        original = first_receipt.object_incarnation
        self.assertIsNotNone(rows[0].first_receipt)
        self.assertIsNone(rows[1].first_receipt)
        repeated, = place_counters(engine, [place("permanent", other.object_id, "charge", 1, "A")],
                                   reason="same-turn repeat")
        self.assertIsNone(repeated.first_receipt)

        engine._move_cards_simultaneously([(ingress.object_id, "battlefield")], reason="native ingress")
        self.assertEqual(3, engine.state.cards[ingress.object_id].counters["+1/+1"])
        (entry_receipt,) = self.receipts(game, ingress)
        self.assertEqual(engine.state.cards[ingress.object_id].logical_object_id, entry_receipt.object_incarnation)

        engine._move_cards_simultaneously([(other.object_id, "exile")], reason="native departure")
        engine._move_cards_simultaneously([(other.object_id, "battlefield")], reason="native reentry")
        self.assertNotEqual(original, engine.state.cards[other.object_id].logical_object_id)
        self.assertEqual((), self.receipts(game, other))
        rows = place_counters(engine, [
            place("permanent", other.object_id, "charge", 1, "A"),
        ], reason="new-incarnation instruction")
        self.assertEqual(1, rows[0].placed)
        (new_receipt,) = self.receipts(game, other)
        self.assertNotEqual(original, new_receipt.object_incarnation)


        engine.state.turn_history.permanent_counter_receipt_history_version = None
        engine.state.turn_history.events.clear()
        fresh = self.add(engine, RECIPIENT, ref="markerless-object")
        markerless, = place_counters(engine, [place("permanent", fresh.object_id, "charge", 1, "A")],
                                     reason="markerless placement")
        self.assertEqual(1, markerless.placed)
        self.assertIsNone(markerless.first_receipt)
        self.assertNotIn("permanent_counter_received", {row.kind for row in engine.state.turn_history.events})

    def test_first_counter_receipt_rejects_withheld_authority_and_incomplete_identity(self):
        registry = self.registry
        for name in (GRANTER, DRAW_GRANTER):
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(record, capability_registry=registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                compiled = compile_card_program(
                    self.db, record, capability_registry=registry, capability_profile=PROFILE, trust_level="trusted",
                )
                binding = bind_card_program_runtime(compiled, capability_registry=registry, profile=PROFILE)
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
                child, = (p for p in compiled.abilities if p.event == FIRST_COUNTER_RECEIPT_EVENT)
                parent, = (p for p in compiled.abilities if p.event == "characteristics.evaluate")
                capability = FIRST_COUNTER_RECEIPT_CAPABILITY
                self.assertIn(capability, parent.capability_dependencies)
                self.assertIn(capability, child.capability_dependencies)
                self.assertEqual(first_counter_receipt_condition(), child.event_condition)
                remaining = tuple(item for item in child.capability_dependencies if item != capability)
                self.assertIn("trigger.event.normalized_counter_placement", remaining)
                withheld = replace(child, capability_dependencies=remaining,
                                   capability_closure=registry.closure(remaining, profile=PROFILE).to_dict())
                rejected = bind_semantic_program_runtime(withheld, capability_registry=registry, profile=PROFILE)
                self.assertFalse(rejected["strict"])
                self.assertTrue(any(capability in blocker for blocker in rejected["blockers"]), rejected)
                for malformed in (
                    replace(child, event_condition={"field": "card", "op": "eq", "value": "$source.ref"}),
                    replace(child, coverage=(*child.coverage, "one_or_more_event_batch")),
                    replace(child, effects=[{"op": "draw", "player": "$context.controller", "count": 1, "private": True}]),
                ):
                    self.assertFalse(
                        bind_semantic_program_runtime(malformed, capability_registry=registry, profile=PROFILE)["strict"],
                    )
