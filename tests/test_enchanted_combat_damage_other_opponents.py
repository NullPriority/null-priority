from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.event_damage_source_model import EVENT_DAMAGE_SOURCE_CONTEXT
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_damage_sources import ATTACHED_COMBAT_DAMAGE_CAPABILITY
from scripts.build_test_database import build_fixture_database

CARD = "Super State"
PROFILE = "commander_review"
FIXTURES = [
    "super-state-cards.json",
    "bound-effect-program-cards.json",
    "event-damage-source-cards.json",
    "spree-mode-cost-cards.json",
]


class EnchantedCombatDamageOtherOpponentsTests(InheritedNativeFixture, TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "enchanted-combat-damage.sqlite3"
        build_fixture_database([ROOT / "tests" / "fixtures" / path for path in FIXTURES], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Enchanted creature damage", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def lives(self, game):
        return tuple(game.state.players[seat].life for seat in "ABCD")

    def damage_sets(self, game):
        return [event.details for event in game.state.events if event.code == "effect.damage"]

    def assert_aura(self, game, aura, creature, opposing_creature):
        self.priority(game, "A")
        offer = self.action(game, "A", aura)
        refs = offer["target_schema"]["legal_refs"]
        self.assertIn(creature.ref, refs)
        self.assertNotIn(opposing_creature.ref, refs)
        self.cast_for(game, "A", aura, [creature.ref])
        self.resolve_top(game)
        self.assertEqual(creature.object_id, game.state.cards[aura.object_id].attached_to)
        self.assertEqual((9, 9), tuple(game.engine._numeric_stat(creature.object_id, key)
                                      for key in ("power", "toughness")))
        self.assertTrue({"flying", "first strike", "trample", "haste"} <= game.engine._combat_keywords(creature))

    def test_actual_prevented_amount_uses_original_enchanted_dealer_in_one_noncombat_set(self):
        game = self.session(2020101)
        host = game.engine
        aura = self.add(host, CARD, zone="hand")
        dealer = self.add(host, "Grizzly Bears", ref="super-state-enchanted")
        secondary = self.add(host, "Grizzly Bears", ref="super-state-unenchanted")
        secondary.acquired_control_turn_count = -1
        healer = self.add(host, "Samite Healer", seat="B")
        healer.acquired_control_turn_count = -1
        hidden = self.add(host, "Unsummon", seat="D", zone="hand", ref="super-state-private")
        self.assert_closed(game, aura)
        self.assert_closed(game, healer)
        self.prepare(game, mana={"C": 7})
        self.checkpoint(game)
        self.assert_aura(game, aura, dealer, healer)

        self.attack(game, [(dealer, "B"), (secondary, "C")])
        self.priority(game, "B")
        ability, = game.engine._activated_abilities(game.state.cards[healer.object_id])
        result = game.act("pilot:B", {"action_id": f"activate:{healer.ref}:{ability.ability_id}",
                                      "targets": ["B"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.until(game, lambda current: self.trigger_count(current, aura) == 1)
        occurrence, = game.state.stack
        snapshot = occurrence.context[EVENT_DAMAGE_SOURCE_CONTEXT]
        self.assertEqual((aura.object_id, "A", []),
                         (occurrence.source_object_id, occurrence.controller, occurrence.targets))
        self.assertEqual((9, 1, 8), tuple(occurrence.context[key]
                                         for key in ("assigned_amount", "prevented_amount", "amount")))
        self.assertEqual(("B", 8, dealer.logical_object_id),
                         (snapshot["damaged_player"], snapshot["dealt_amount"],
                          snapshot["source_snapshot"]["logical_object_id"]))
        self.assertEqual((40, 32, 40, 40), self.lives(game))
        for seat in "ABC":
            self.assertNotIn(hidden.ref, str(game.packet("pilot:" + seat, full=True)))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((40, 32, 32, 32), self.lives(game))
        self.assertEqual(0, self.trigger_count(game, aura))
        damage, = self.damage_sets(game)
        self.assertEqual(["C", "D"], damage["opponents"])
        self.assertTrue(all(row["amount"] == 8 and row["source"] == dealer.ref and row["combat"] is False
                            for row in damage["damage_events"]))
        self.until(game, lambda current: current.state.players["C"].life == 30)
        self.assertEqual(0, self.trigger_count(game, aura))
        self.assertEqual(1, len(self.damage_sets(game)))
        self.replay(game, load=True)

    def test_actual_controls_departure_and_copied_trigger_keep_original_player_and_public_dealer(self):
        game = self.session(2020102)
        host = game.engine
        aura = self.add(host, CARD, zone="hand")
        dealer = self.add(host, "Vampire Nighthawk")
        opposing = self.add(host, "Grizzly Bears", seat="D")
        self.add(host, "Vedalken Orrery")
        donate = self.add(host, "Donate", zone="hand")
        bounce = self.add(host, "Unsummon", seat="B", zone="hand")
        favor = self.add(host, "Return the Favor", seat="C", zone="hand")
        for card in (aura, donate, bounce, favor):
            self.assert_closed(game, card)
        for index in range(3):
            self.add(host, "Island", ref=f"super-state-donate-{index}")
            self.add(host, "Mountain", seat="C", ref=f"super-state-copy-{index}")
        self.add(host, "Island", seat="B")
        self.prepare(game, mana={"C": 7})
        self.checkpoint(game)
        self.assert_aura(game, aura, dealer, opposing)

        self.attack(game, [(dealer, "B")])
        self.until(game, lambda current: self.trigger_count(current, aura) == 1)
        original, = game.state.stack
        incarnation = original.context[EVENT_DAMAGE_SOURCE_CONTEXT]["source_snapshot"]["logical_object_id"]
        self.assertEqual((49, 31, 40, 40), self.lives(game))
        self.cast(game, "A", donate, ["C", dealer.ref])
        self.resolve_top(game)
        self.assertEqual("C", game.state.cards[dealer.object_id].controller)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.cast(game, "B", bounce, [dealer.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[dealer.object_id].zone)
        self.assertNotEqual(incarnation, game.state.cards[dealer.object_id].logical_object_id)
        retained, = game.state.stack
        info = deepcopy(retained.context[EVENT_DAMAGE_SOURCE_CONTEXT])
        self.assertEqual((incarnation, "C", "B", 9),
                         (info["source_snapshot"]["logical_object_id"], info["source_snapshot"]["controller"],
                          info["damaged_player"], info["dealt_amount"]))
        self.priority(game, "C")
        copied = game.act("pilot:C", {"action_id": f"cast:{favor.ref}", "modes": ["mode_1"],
                                      "targets": [original.ref], "pay": "auto"})
        self.assertTrue(copied.ok, copied.summary)
        self.resolve_top(game)
        original, copy = game.state.stack
        self.assertEqual(("A", "C", original.ref), (original.controller, copy.controller,
                                                    copy.context["copied_from_stack"]))
        self.assertEqual(info, copy.context[EVENT_DAMAGE_SOURCE_CONTEXT])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual((40, 31, 67, 22), self.lives(game))
        outcomes = self.damage_sets(game)
        self.assertEqual([["A", "D"], ["C", "D"]], [row["opponents"] for row in outcomes])
        self.assertTrue(all(event["source_logical_object_id"] == incarnation
                            and event["source_controller"] == "C" and event["combat"] is False
                            for row in outcomes for event in row["damage_events"]))
        self.assertEqual(0, self.trigger_count(game, aura))
        self.replay(game, load=True)

    def test_exact_scope_keeps_original_attachment_dependency_and_rejects_broader_text(self):
        game = self.session(2020103)
        card = self.add(game.engine, CARD)
        self.assert_closed(game, card)
        record = self.db.by_oracle_id(card.oracle_id)

        def compile_card(candidate):
            return compile_oracle_card(candidate, capability_registry=self.registry, capability_profile=PROFILE)

        ir = compile_card(record)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        self.assertEqual(3, len(face.nodes))
        program, = (item for item in game.engine.semantics.programs_for_oracle(card.oracle_id)
                    if item.event == "damage.dealt")
        self.assertIn(ATTACHED_COMBAT_DAMAGE_CAPABILITY, program.capability_dependencies)
        self.assertIsNone(program.target_schema)
        for old, new in (
            ("enchanted creature deals", "equipped creature deals"),
            ("deals combat damage", "deals damage"),
            ("each other opponent", "each opponent"),
        ):
            with self.subTest(text=new):
                candidate = replace(record, oracle_text=record.oracle_text.replace(old, new))
                self.assertTrue(compile_card(candidate).material_residuals)
        condition = deepcopy(dict(program.event_condition))
        condition["all"] = [row for row in condition["all"] if row.get("field") != "source_attachment_target_ref"]
        for replacement in (
            {"event_condition": condition},
            {"effects": ({**program.effects[0], "exclude_original_damaged_player": False},)},
        ):
            with self.subTest(replacement=replacement):
                verdict = bind_semantic_program_runtime(replace(program, **replacement),
                    capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(verdict["strict"])
        deps = tuple(dep for dep in program.capability_dependencies if dep != ATTACHED_COMBAT_DAMAGE_CAPABILITY)
        omitted = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        verdict = bind_semantic_program_runtime(omitted, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(verdict["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{ATTACHED_COMBAT_DAMAGE_CAPABILITY}",
                      verdict["blockers"])
        with patch("quorune.rules.event_damage_sources._attached_combat_damage_capabilities", return_value=()):
            self.assertTrue(compile_card(record).material_residuals)
