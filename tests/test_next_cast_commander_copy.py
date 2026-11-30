"""Native delayed next-cast copies with committed multi-commander history."""

from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.commander_cast_counts import controller_commander_cast_count
from quorune.deck import DeckDefinition, DeckEntry
from quorune.event_spell_copy_model import (
    COMMANDER_CAST_COUNT, NEXT_CAST_COMMANDER_COPY_CAPABILITY, NEXT_CAST_COMMANDER_COPY_CONTEXT,
    NEXT_CAST_COPY_FIELD, NextCastCopySpec,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.announced_x_modal import LIFE_MODE
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


NAME = "Thunderclap Drake"
PARTNERS = ("Rograkh, Son of Rohgahh", "Jeska, Thrice Reborn")
PROFILE = "commander_review"


class NextCastCommanderCopyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "next-cast-commander-copy.sqlite3"
        fixture = Path(os.environ.get("QUORUNE_DRAKE_TEST_FIXTURE",
                                      ROOT / "tests/fixtures/next-cast-commander-copy-cards.json"))
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Commander cast and delayed copies",
                                  [*(DeckEntry(name, 1, "commander") for name in PARTNERS), DeckEntry("Mountain", 30)],
                                  list(PARTNERS))

    def commander(self, game, name):
        card, = [game.state.cards[oid] for oid in game.state.players["A"].zones["command"]
                 if game.state.cards[oid].printed_name == name and game.state.cards[oid].is_commander]
        return card

    def act(self, game, seat, command, *, accepted=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def activate(self, game, drake):
        self.priority(game, "A")
        abilities = game.engine._activated_abilities(game.state.cards[drake.object_id])
        ability, = [ability for ability in abilities if ability.sacrifice_source]
        command = {"action_id": f"activate:{drake.ref}:{ability.ability_id}",
                   "pay": "manual", "payment": {"U": 1, "C": 2}}
        self.act(game, "A", {**command, "payment": {"U": 1, "C": 1}}, accepted=False)
        self.assertFalse(self.waiting(game))
        old = game.state.cards[drake.object_id].logical_object_id
        self.act(game, "A", command)
        self.assertEqual("graveyard", game.state.cards[drake.object_id].zone)
        self.assertFalse(self.waiting(game))
        self.assertIsNone(self.resolve(game))
        pending, = self.waiting(game)
        self.assertEqual(("A", old, True), (pending.controller, pending.source_logical_object_id, pending.once))
        self.assertEqual((game.state.turn_sequence, game.state.turn_sequence),
                         (pending.created_turn_sequence, pending.expires_turn_sequence))

    def waiting(self, game):
        return [trigger for trigger in game.state.delayed_triggers if trigger.active and NEXT_CAST_COPY_FIELD in trigger.condition]

    def test_closed_delayed_commander_count_discriminates_fixed_counts_and_original_price(self):
        fixed = {"schema_version": 1, "scope": "instant_or_sorcery", "maximum_mana_value": None, "copies": 1}
        self.assertEqual(fixed, NextCastCopySpec.from_dict(fixed).to_dict())
        variable = {**fixed, "schema_version": 2, "copies": COMMANDER_CAST_COUNT}
        self.assertEqual(variable, NextCastCopySpec.from_dict(variable).to_dict())
        for bad in ({"scope": "any"}, {"copies": 2}, {"maximum_mana_value": 5}, {"schema_version": 1}):
            with self.assertRaises(ValueError):
                NextCastCopySpec.from_dict({**variable, **bad})
        row = self.db.lookup(NAME)
        opts = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(row, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        for old, new in (("you've cast your commander", "an opponent has cast their commander"),
                         ("command zone this game", "command zone this turn"),
                         ("choose new targets", "choose new modes")):
            mutated = replace(row, oracle_text=row.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(mutated, **opts).status)

        game = self.session(207001)
        source = self.add(game.engine, NAME)
        self.assert_closed(game, source)
        cap = NEXT_CAST_COMMANDER_COPY_CAPABILITY
        program, = [program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if cap in program.capability_dependencies]
        deps = tuple(value for value in program.capability_dependencies if value != cap)
        withheld = replace(program, capability_dependencies=deps,
                            capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        binding = bind_semantic_program_runtime(withheld, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(binding["strict"], binding)
        self.assertIn("capability:undeclared_runtime_dependency:" + cap, binding["blockers"])
        changed_price = replace(program, cost_schema={**program.cost_schema, "sacrifice_source": False})
        self.assertFalse(bind_semantic_program_runtime(
            changed_price, capability_registry=self.registry, profile=PROFILE,
        )["strict"])

    def test_native_resolving_partner_count_groups_all_retargeted_modal_x_copies(self):
        game = self.session(207010)
        first, second = (self.commander(game, name) for name in PARTNERS)
        drake = self.add(game.engine, NAME)
        helio = self.add(game.engine, "Heliod's Intervention", zone="hand")
        divination = self.add(game.engine, "Divination", zone="hand")
        ring = self.add(game.engine, "Sol Ring", zone="hand")
        flash = self.add(game.engine, "Vedalken Orrery")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        game.state.config.semantic_policy = "trusted_only"
        for card in (first, second, drake, helio, divination, flash, bounce):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 10, "U": 2, "R": 1, "W": 2})
        self.checkpoint(game)
        self.assertIn("flying", game.engine._combat_keywords(drake))
        offer = self.action(game, "A", divination)
        self.assertTrue(any(row["requirements"].get("GENERIC", 0) == 1 for row in offer["cost_options"]))
        self.cast_for(game, "A", first)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, controller_commander_cast_count(game.state, "A"))
        self.activate(game, drake)
        offer = self.action(game, "A", divination)
        self.assertTrue(any(row["requirements"].get("GENERIC", 0) == 2 for row in offer["cost_options"]))

        self.cast_for(game, "B", bounce, [first.ref])
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        destination, = [row["id"] for row in options if not row["id"].startswith("decline:")]
        self.act(game, "A", {"action_id": "choose", "replacement": destination})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("command", game.state.cards[first.object_id].zone)
        self.assertEqual(1, controller_commander_cast_count(game.state, "A"))
        self.assertEqual(1, len(self.waiting(game)))

        self.priority(game, "A")
        self.act(game, "A", {"action_id": self.action(game, "A", ring)["id"], "pay": "manual",
                            "payment": {"C": 1}})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self.waiting(game)))
        self.priority(game, "A")
        self.act(game, "A", {"action_id": self.action(game, "A", helio)["id"], "x": 3,
                            "modes": [LIFE_MODE], "targets": ["B"], "pay": "manual",
                            "payment": {"W": 2, "C": 3}})
        self.assertFalse(self.waiting(game))
        original, = [item for item in game.state.stack if item.card_object_id == helio.object_id]
        trigger, = [item for item in game.state.stack if NEXT_CAST_COMMANDER_COPY_CONTEXT in item.context]
        self.assertEqual(("A", drake.object_id, original.ref),
                         (trigger.controller, trigger.source_object_id, trigger.context["stack"]))
        self.assertEqual(1, controller_commander_cast_count(game.state, "A"))
        game = self.replay(game, load=True)
        self.priority(game, "A")
        self.act(game, "A", {"action_id": self.action(game, "A", second)["id"], "from": "command",
                            "pay": "manual", "payment": {"C": 2, "R": 1}})
        self.resolve_top(game)
        self.assertEqual(2, controller_commander_cast_count(game.state, "A"))
        self.assertEqual(2, game.state.cards[second.object_id].counters.get("loyalty"))

        pending = self.resolve(game)
        self.assertEqual(("semantic.storm", ["A"]), (pending.kind, pending.actors))
        decision = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual(2, len(decision["copies"]))
        self.assertTrue(all(row["modes"] == [LIFE_MODE] and row["default_targets"] == ["B"]
                            for row in decision["copies"]))
        command = {"action_id": "choose", "copy_targets": [["C"], ["D"]]}
        self.act(game, "B", command, accepted=False)
        self.act(game, "A", {**command, "copy_targets": [["C"], ["not-a-player"]]}, accepted=False)
        game = self.replay(game, load=True)
        cast_total = len(game.engine._current_turn_history("spell_cast"))
        self.act(game, "A", command)
        copied = [item for item in game.state.stack if item.kind == "spell_copy"]
        self.assertEqual([("A", 3, [LIFE_MODE], ["C"]), ("A", 3, [LIFE_MODE], ["D"])],
                         [(item.controller, item.x_value, item.modes, item.targets) for item in copied])
        self.assertEqual(cast_total, len(game.engine._current_turn_history("spell_cast")))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 46, 46, 46], [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_zero_commander_count_consumes_the_cast_without_a_copy_choice(self):
        game = self.session(207020)
        drake = self.add(game.engine, NAME)
        target = self.add(game.engine, "Grizzly Bears")
        grow = self.add(game.engine, "Giant Growth", zone="hand")
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, drake)
        self.prepare(game, mana={"C": 2, "U": 1, "G": 1})
        self.checkpoint(game)
        self.activate(game, drake)
        self.cast_for(game, "A", grow, [target.ref])
        self.assertFalse(self.waiting(game))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, controller_commander_cast_count(game.state, "A"))
        self.assertEqual(5, game.engine._numeric_stat(target.object_id, "power"))
        self.assertFalse(any(item.kind == "spell_copy" for item in game.state.stack))
        self.replay(game, load=True)
