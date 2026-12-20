from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest import mock

from common import ROOT, keep_all, make_session, load_fixture_decks
from inherited_composition_fixture import InheritedNativeFixture
from quorune import CommandEnvelope, GameService, PROTOCOL_VERSION
from quorune.abilities import CostChoice, parse_activated_abilities
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.activated_ability_catalog import (
    compile_activated_ability_catalog,
)
from quorune.compiler import activated_mana_nodes
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.replacement.immutable import FrozenMap
from quorune.rules.activation.commit import (
    ActivationProposalError,
    _commit_source_cost,
)
from quorune.rules.activation_costs import activation_choice_candidates
from quorune.rules.capabilities import CapabilityRegistry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
FIXTURE_PATH = (
    ROOT / "tests" / "fixtures" / "fixed-activated-zone-change-costs.json"
)
PREDICATE_FIXTURE_PATH = (
    ROOT
    / "tests"
    / "fixtures"
    / "fixed-activated-zone-change-predicate-fixtures.json"
)
SELECTED_COST_CAPABILITY = "activation.selected_zone_change.fixed"
SOURCE_COST_CAPABILITY = "activation.source_zone_change.fixed"


def trusted_registry() -> CapabilityRegistry:
    registry = CapabilityRegistry.from_path(REGISTRY_PATH)
    registry.mark_evidence_verified("0" * 64)
    return registry


def fixture_card(
    name: str,
    oracle_text: str,
    *,
    type_line: str = "Artifact",
) -> CardRecord:
    return CardRecord(
        oracle_id=f"fixture:{name.casefold().replace(' ', '-')}",
        name=name,
        mana_cost="{0}",
        mana_value=0.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power="2" if "Creature" in type_line else None,
        toughness="2" if "Creature" in type_line else None,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=("W", "U", "B", "R", "G"),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def focused_card_database(directory: str) -> CardDatabase:
    database = Path(directory) / "fixed-activated-zone-change-costs.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "counter-replacement-cards.json",
            ROOT
            / "tests"
            / "fixtures"
            / "fixed-counter-keyword-activations.json",
            FIXTURE_PATH,
            PREDICATE_FIXTURE_PATH,
        ],
        database,
    )
    return CardDatabase(database)


class ActivationCostChoiceWireTests(unittest.TestCase):
    def test_expanded_and_compact_emit_ordered_detached_values(self):
        from quorune import activation_cost_choice as wire
        from quorune.compiler.activated_tap_costs import fixed_tap_activation_cost_choice

        large = CostChoice("discard", count=2**95, zone="hand", card_type="creature", another=True)
        tap = fixed_tap_activation_cost_choice("Tap an untapped legendary creature you control")
        with mock.patch.object(wire, "_NATIVE_COST_CHOICE_WIRE", None):
            expected = [(value.to_dict(), value.compact()) for value in (large, tap)]
        actual = [(value.to_dict(), value.compact()) for value in (large, tap)]
        self.assertEqual(json.dumps(expected), json.dumps(actual))
        self.assertEqual(["kind", "count", "zone", "card_type", "another"], list(actual[0][0]))
        self.assertEqual(["k", "n", "z", "t", "other"], list(actual[0][1]))
        self.assertEqual(2**95, actual[0][1]["n"])
        self.assertEqual(["k", "n", "z", "q", "tap_schema_version"], list(actual[1][1]))
        actual[1][0]["predicate"]["types_all"].append("artifact")
        self.assertEqual(expected[1][0], tap.to_dict())
        self.assertEqual(expected[1][1], actual[1][1])

    def test_custom_mapping_and_subclass_access_remain_authoritative(self):
        from collections import UserDict

        reads = []

        class Input(UserDict):
            def __getitem__(self, name):
                reads.append(name)
                return super().__getitem__(name)

        properties = []

        class Choice(CostChoice):
            def __getattribute__(self, name):
                if name in {"card_type", "another"}:
                    properties.append(name)
                return super().__getattribute__(name)

        value = Choice.from_dict(Input(kind="discard", count=2, zone="hand", card_type="land", another=True))
        self.assertIsInstance(value, Choice)
        self.assertEqual(["kind", "count", "zone", "card_type", "another"], reads[:5])
        properties.clear()
        self.assertEqual({"k":"discard", "n":2, "z":"hand", "t":"land", "other":1}, value.compact())
        self.assertEqual(["card_type", "card_type", "another"], properties)

    def test_second_nested_value_resolves_the_live_thaw_owner(self):
        from quorune import activation_cost_choice as wire
        from quorune.sacrifice_union_model import (
            colored_or_artifact_creature_sacrifice, controlled_permanent_predicate,
        )

        choice = CostChoice(
            "sacrifice_one",
            predicate=FrozenMap(controlled_permanent_predicate().to_dict()),
            predicate_union=FrozenMap(colored_or_artifact_creature_sacrifice("U").to_dict()),
        )
        original = wire.thaw_value
        calls = []

        def union(value):
            calls.append("union")
            return original(value)

        def predicate(value):
            calls.append("predicate")
            wire.thaw_value = union
            return original(value)

        expected = choice.to_dict()
        with mock.patch.object(wire, "thaw_value", predicate):
            self.assertEqual(expected, choice.to_dict())
        self.assertEqual(["predicate", "union"], calls)


class FixedActivatedZoneChangeCostCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.registry_value = read_capability_registry_document(REGISTRY_PATH)
        cls.capabilities = trusted_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def compile(self, record: CardRecord):
        return compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_fixed_selected_zone_change_costs_compile_source_spanned(self):
        examples = (
            (
                self.db.lookup("Goblin Turncoat"),
                "sacrifice_one",
                "battlefield",
                "subtypes_all",
                ["goblin"],
            ),
            (
                fixture_card(
                    "Union Sacrifice Fixture",
                    "{2}, Sacrifice an artifact or creature: Draw a card.",
                ),
                "sacrifice_one",
                "battlefield",
                "types_any",
                ["artifact", "creature"],
            ),
            (
                fixture_card(
                    "Single Type Sacrifice Fixture",
                    "{2}, Sacrifice a land: Draw a card.",
                ),
                "sacrifice_one",
                "battlefield",
                "types_any",
                ["land"],
            ),
            (
                fixture_card(
                    "Graveyard Exile Fixture",
                    "{1}{G}, Exile a creature card from your graveyard: "
                    "Create a 1/1 green Saproling creature token.",
                    type_line="Enchantment",
                ),
                "exile_one_from_graveyard",
                "graveyard",
                "types_all",
                ["creature"],
            ),
            (
                fixture_card(
                    "Battlefield Exile Fixture",
                    "Exile an artifact you control: Draw a card.",
                ),
                "exile_one_from_battlefield",
                "battlefield",
                "types_all",
                ["artifact"],
            ),
            (
                fixture_card(
                    "Hand Discard Fixture",
                    "Discard a red or green card: Draw a card.",
                ),
                "discard_one",
                "hand",
                "colors_any",
                ["G", "R"],
            ),
            (
                fixture_card(
                    "Battlefield Return Fixture",
                    "Return a land you control to its owner's hand: "
                    "Draw a card.",
                ),
                "return_one_to_owner_hand",
                "battlefield",
                "types_all",
                ["land"],
            ),
        )
        for record, operation, zone, predicate_field, predicate_value in examples:
            with self.subTest(record=record.name):
                ir = self.compile(record)
                node = next(
                    item
                    for item in ir.faces[0].nodes
                    if item.kind == "activated_ability"
                )
                self.assertTrue(node.exact, ir.to_dict())
                self.assertEqual(
                    node.text,
                    record.oracle_text[node.span.start : node.span.end],
                )
                self.assertEqual([], node.cost["uncompiled_costs"])
                self.assertEqual(1, len(node.cost["choices"]))
                choice = node.cost["choices"][0]
                self.assertEqual(operation, choice["k"])
                self.assertEqual(zone, choice["z"])
                self.assertEqual(predicate_value, choice["q"][predicate_field])
                self.assertIn(
                    SELECTED_COST_CAPABILITY,
                    node.capability_dependencies,
                )
                catalog = compile_activated_ability_catalog(record)["front"]
                lowered = next(
                    ability
                    for ability in catalog
                    if ability.line_index == node.span.line - 1
                )
                self.assertIsNotNone(lowered.choices[0].predicate)
                self.assertFalse(lowered.uncompiled_costs)

    def test_fixed_source_sacrifice_cost_compiles_source_spanned(self):
        record = self.db.lookup("Font of Fortunes")
        ir = self.compile(record)
        node = ir.faces[0].nodes[0]

        self.assertEqual("exact", ir.status, ir.to_dict())
        self.assertTrue(node.cost["sacrifice_source"])
        self.assertIn(SOURCE_COST_CAPABILITY, node.capability_dependencies)

    def test_fixed_selected_sacrifice_predicates_compile_closed_queries(self):
        examples = (
            (
                "{1}, Sacrifice another creature or artifact",
                {"types_any": ["artifact", "creature"]},
                True,
            ),
            (
                "Sacrifice an Eldrazi Scion",
                {"subtypes_all": ["eldrazi", "scion"]},
                False,
            ),
            (
                "Sacrifice a Caribou token",
                {"subtypes_all": ["caribou"], "token": True},
                False,
            ),
            (
                "Sacrifice another black creature",
                {"colors_all": ["B"], "types_all": ["creature"]},
                True,
            ),
            (
                "Sacrifice another Vampire or Zombie",
                {"subtypes_any": ["vampire", "zombie"]},
                True,
            ),
            (
                "Sacrifice a Forest or Plains",
                {"subtypes_any": ["forest", "plains"]},
                False,
            ),
            (
                "Sacrifice a snow Mountain",
                {
                    "subtypes_all": ["mountain"],
                    "supertypes_all": ["snow"],
                },
                False,
            ),
            (
                "Sacrifice a nonland permanent",
                {"excluded_types": ["land"]},
                False,
            ),
            (
                "Sacrifice a noncreature artifact",
                {
                    "types_all": ["artifact"],
                    "excluded_types": ["creature"],
                },
                False,
            ),
            (
                "Sacrifice an artifact creature",
                {"types_all": ["artifact", "creature"]},
                False,
            ),
            (
                "Sacrifice a Goblin you control",
                {"subtypes_all": ["goblin"]},
                False,
            ),
            (
                "Exile a card from your graveyard",
                {"owner": "$actor", "types_all": [], "types_any": []},
                False,
            ),
        )
        for index, (cost, expected, another) in enumerate(examples):
            with self.subTest(cost=cost):
                record = fixture_card(
                    f"Fixed Predicate Cost {index}",
                    f"{cost}: Draw a card.",
                )
                ir = self.compile(record)
                node = ir.faces[0].nodes[0]
                self.assertTrue(node.exact, ir.to_dict())
                choice = node.cost["choices"][0]
                self.assertEqual(another, choice.get("other") == 1)
                for field, value in expected.items():
                    self.assertEqual(value, choice["q"][field])

                catalog_choice = compile_activated_ability_catalog(record)[
                    "front"
                ][0].choices[0]
                self.assertEqual(
                    catalog_choice,
                    CostChoice.from_dict(catalog_choice.to_dict()),
                )
                self.assertEqual(another, catalog_choice.another)

    def test_zone_change_cost_grammar_rejects_unbounded_variants(self):
        unsupported = (
            "Sacrifice any number of Goblins",
            "Sacrifice eleven Goblins",
            "Exile a card from each graveyard",
            "Sacrifice a Goblin and an artifact",
            "Sacrifice another creature or a Clue",
            "Sacrifice a land or another creature",
            "Sacrifice another creature or creature token",
            "Sacrifice another creature or tapped Vehicle",
            "Sacrifice a creature with defender or flying",
            "Sacrifice a modified creature",
        )
        for index, cost in enumerate(unsupported):
            with self.subTest(cost=cost):
                record = fixture_card(
                    f"Unsupported Zone Cost {index}",
                    f"{cost}: Draw a card.",
                )
                ir = self.compile(record)
                node = ir.faces[0].nodes[0]
                self.assertFalse(node.exact)
                self.assertEqual([cost], node.cost["uncompiled_costs"])
                self.assertTrue(node.residual_ids)

        predicate = FrozenMap(
            {
                "zones": ["battlefield"],
                "owner": None,
                "controller": "$actor",
                "types_all": ["creature"],
                "types_any": [],
                "excluded_types": [],
                "subtypes_all": [],
                "supertypes_all": [],
                "colors_all": [],
                "colors_any": [],
                "keywords_all": [],
                "token": None,
                "tapped": None,
                "include_phased_out": False,
                "known_to_actor": True,
                "exclude_ref": None,
            }
        )
        with self.assertRaisesRegex(ValueError, "origin is inconsistent"):
            CostChoice(
                kind="sacrifice_one",
                zone="graveyard",
                predicate=predicate,
            )
        with self.assertRaisesRegex(ValueError, "one exact query"):
            CostChoice(
                kind="sacrifice_one",
                count=11,
                predicate=predicate,
            )
        hand_predicate = FrozenMap(
            {
                **dict(predicate),
                "zones": ["hand"],
                "owner": "$actor",
                "controller": None,
                "types_all": [],
            }
        )
        with self.assertRaisesRegex(
            ValueError, "another is supported only for typed sacrifice and graveyard exile costs"
        ):
            CostChoice(
                kind="discard_one",
                zone="hand",
                another=True,
                predicate=hand_predicate,
            )
        graveyard_predicate = FrozenMap(
            {
                **dict(predicate),
                "zones": ["graveyard"],
                "owner": "$actor",
                "controller": None,
                "types_all": ["creature"],
            }
        )
        exile_other = CostChoice(
            kind="exile_one_from_graveyard",
            zone="graveyard",
            another=True,
            predicate=graveyard_predicate,
        )
        self.assertEqual(exile_other, CostChoice.from_dict(exile_other.to_dict()))
        legacy = CostChoice(kind="sacrifice", card_type="creature")
        with self.assertRaisesRegex(ValueError, "nonnull objects"):
            CostChoice.from_dict({**legacy.to_dict(), "predicate": None})

    def test_subtype_hand_discard_activation(self):
        from quorune.object_predicate import ObjectQuerySpec

        def compile_cost(clause):
            ability, = parse_activated_abilities(
                card_name="Subtype fixture",
                oracle_text=(
                    "{T}, " + clause + ": Target creature gets -X/-X until end of turn, "
                    "where X is the number of Elves you control."
                ),
            )
            return activated_mana_nodes.fixed_activated_zone_change_cost(ability)

        for clause, subtype in (("Discard an Elf card", "elf"), ("Discard a Goblin card", "goblin")):
            ability = compile_cost(clause)
            self.assertTrue(ability.tap_source)
            self.assertFalse(ability.uncompiled_costs)
            choice, = ability.choices
            self.assertEqual(("discard_one", "hand", 1), (choice.kind, choice.zone, choice.count))
            self.assertEqual(
                ObjectQuerySpec(zones=("hand",), owner="$actor", known_to_actor=True,
                                subtypes_all=(subtype,)),
                ObjectQuerySpec.from_dict(choice.predicate),
            )
        for clause in ("Discard an Elf creature card", "Discard an Imaginarytype card"):
            self.assertTrue(compile_cost(clause).uncompiled_costs)

    def test_activation_zone_change_costs_exclude_mana_abilities(self):
        ability = parse_activated_abilities(
            card_name="Mana Cost Fixture",
            oracle_text="Sacrifice a Goblin: Add {R}.",
        )[0]

        self.assertTrue(ability.mana_ability)
        self.assertTrue(ability.uncompiled_costs)
        compiled = activated_mana_nodes.fixed_activated_zone_change_cost(ability)
        self.assertFalse(compiled.uncompiled_costs)
        self.assertEqual("sacrifice_one", compiled.choices[0].kind)
        self.assertEqual(1, compiled.choices[0].count)
        self.assertEqual(("goblin",), compiled.choices[0].predicate["subtypes_all"])
        unrepresented = parse_activated_abilities(
            card_name="Mana Cost Fixture", oracle_text="Sacrifice two Goblins: Add {R}.",
        )[0]
        parsed_unrepresented = activated_mana_nodes.fixed_activated_zone_change_cost(unrepresented)
        self.assertEqual(2, parsed_unrepresented.choices[0].count)
        self.assertIsNone(
            activated_mana_nodes.compile_fixed_activated_mana_ability(parsed_unrepresented)
        )
        source_ir = self.compile(
            fixture_card(
                "Source Mana Cost Fixture",
                "Sacrifice this artifact: Add {C}.",
            )
        )
        source_node = source_ir.faces[0].nodes[0]
        self.assertNotIn(
            SOURCE_COST_CAPABILITY,
            source_node.capability_dependencies,
        )

    def test_source_zone_cost_rejects_inconsistent_descriptor(self):
        ability = parse_activated_abilities(
            card_name="Font of Fortunes",
            oracle_text=(
                "{1}{U}, Sacrifice this enchantment: Draw two cards."
            ),
        )[0]
        source = SimpleNamespace(zone="hand", object_id="source", ref="S")
        host = SimpleNamespace(state=SimpleNamespace(continuous_effects=()))
        with self.assertRaisesRegex(
            ActivationProposalError,
            "requires the source on the battlefield",
        ):
            _commit_source_cost(host, source, ability, {})

    def test_selected_zone_cost_dependencies_fail_closed(self):
        record = self.db.lookup("Goblin Turncoat")
        for blocked in (
            SELECTED_COST_CAPABILITY,
            "trigger.event.normalized_zone_change",
            "zone.change.destination_replacement",
        ):
            with self.subTest(blocked=blocked):
                value = deepcopy(self.registry_value)
                dependency = next(
                    row
                    for row in value["capabilities"]
                    if row["id"] == blocked
                )
                dependency["status"] = "blocked"
                dependency["blockers"] = ["focused mutation witness"]
                registry = CapabilityRegistry(value)
                registry.mark_evidence_verified("0" * 64)
                ir = compile_oracle_card(
                    record,
                    capability_registry=registry,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_selected_zone_cost_compiler_mutant_is_killed(self):
        record = self.db.lookup("Goblin Turncoat")

        def assert_exact() -> None:
            ir = self.compile(record)
            self.assertEqual("exact", ir.status)
            choice = ir.faces[0].nodes[0].cost["choices"][0]
            self.assertEqual("sacrifice_one", choice["k"])
            self.assertIn("q", choice)

        assert_exact()
        with mock.patch.object(
            activated_mana_nodes,
            "fixed_activated_zone_change_cost",
            side_effect=lambda ability: ability,
        ):
            with self.assertRaises(AssertionError):
                assert_exact()


class SourceRelativeSacrificeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "sacrifice-alternatives.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", fixtures / "scoped-sacrifice-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Scoped sacrifices", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_activation_pair_requires_its_own_source_and_exact_second_subject(self):
        from dataclasses import replace
        from quorune.sacrifice_union_model import another_creature_or, SacrificePredicateUnion

        for quality in ("treasure", "artifact", "enchantment", "token", "vehicle"):
            with self.subTest(quality=quality):
                pair = another_creature_or(quality)
                self.assertEqual(pair, SacrificePredicateUnion.from_dict(pair.to_dict()))
                with self.assertRaises(ValueError):
                    pair.bound_predicates("A")
                first, second = pair.bound_predicates("A", activation_source_ref="A7")
                self.assertEqual("A7", first.exclude_ref)
                self.assertEqual("A7" if quality in ("token", "vehicle") else None, second.exclude_ref)
                for changed in (tuple(reversed(pair.predicates)),
                                (replace(pair.predicates[0], exclude_ref=None), pair.predicates[1])):
                    with self.assertRaises(ValueError):
                        replace(pair, predicates=changed)
                with self.assertRaises(ValueError):
                    replace(pair, schema_version=2)

    def select_action(self, game, source):
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next(row for row in rows if row["id"].startswith("activate:" + source.ref + ":ab1"))

    def test_real_payments_preserve_both_branches_and_the_exact_activated_result(self):
        for i, (name, alternative, mana, result) in enumerate((
            ("Skullport Merchant", "Glittering Stockpile", {"C": 1, "B": 1}, "draw"),
            ("Slaughter-Priest of Mogis", "Mana Flare", {"C": 2}, "first strike"),
            ("Malevolent Noble", "Sol Ring", {"C": 2}, "counter"),
            ("Mold Folk", "Sol Ring", {"C": 1}, "counter"),
            ("Skophos Warleader", "Mana Flare", {"R": 1}, "menace"),
            ("Elite Headhunter", "Sol Ring", {"R": 3}, "damage"),
            ("Gas Guzzler", "Sky Skiff", {"B": 1}, "draw"),
            ("Ice Cream Kitty", "Grizzly Bears", {"C": 2}, "draw"),
        )):
            for creature in (True, False):
                with self.subTest(name=name, creature=creature):
                    game = self.session(7011700 + i*2 + creature)
                    source = self.add(game.engine, name)
                    self.assert_closed(game, source)
                    body = self.add(game.engine, "Grizzly Bears", ref="payer-body")
                    other = self.add(game.engine, alternative, ref="payer-other")
                    invalid = self.add(game.engine, "Swamp")
                    victim = self.add(game.engine, "Grizzly Bears", seat="B", ref="opponent")
                    if name == "Gas Guzzler":
                        game.state.players["A"].stats["speed"] = 4
                    self.prepare(game, mana=mana)
                    self.checkpoint(game)
                    ability, = [a for a in game.engine._activated_abilities(source)
                                if a.choices and a.choices[0].predicate_union is not None]
                    aid = "activate:" + source.ref + ":" + ability.ability_id
                    row = next(r for r in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                               if r["id"] == aid)
                    command = {"action_id": aid, "pay": "auto"}
                    if result == "damage":
                        command["targets"] = [victim.ref]
                        command["cost_option"] = next(opt["id"] for opt in row["cost_options"]
                                                      if opt["requirements"].get("R") == 3)
                    before = authoritative_state_hash(game.state)
                    for wrong in (invalid, victim, source):
                        denied = game.act("pilot:A", {**command, "cost_objects": [wrong.ref]})
                        self.assertFalse(denied.ok, denied.summary)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    hand = len(game.state.players["A"].zones["hand"])
                    payer, spare = (body, other) if creature else (other, body)
                    paid = game.act("pilot:A", {**command, "cost_objects": [payer.ref]})
                    self.assertTrue(paid.ok, paid.summary)
                    self.assertEqual("graveyard", game.state.cards[payer.object_id].zone)
                    self.assertEqual("battlefield", game.state.cards[spare.object_id].zone)
                    self.assertIsNone(self.resolve(game))
                    current = game.state.cards[source.object_id]
                    if result == "draw":
                        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
                    elif result == "counter":
                        self.assertEqual(1, current.counters["+1/+1"])
                    elif result == "damage":
                        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
                    else:
                        self.assertIn(result, game.engine._combat_keywords(current))
                    self.replay(game, load=True)

    def test_artifact_branch_can_sacrifice_the_source_only_after_it_becomes_an_artifact(self):
        game = self.session(7011751)
        source = self.add(game.engine, "Malevolent Noble")
        coating = self.add(game.engine, "Liquimetal Coating")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        before = authoritative_state_hash(game.state)
        action = self.select_action(game, source)
        denied = game.act("pilot:A", {"action_id": action["id"], "cost_cards": [source.ref], "pay": "auto"})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": self.select_action(game, coating)["id"],
                          "targets": [source.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        accepted = game.act("pilot:A", {"action_id": self.select_action(game, source)["id"],
                            "cost_cards": [source.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual({}, game.state.cards[source.object_id].counters)
        self.replay(game, load=True)

class FixedActivatedZoneChangeCostRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = trusted_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine.state.priority_player = None
        session.engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    def add_card(
        self,
        session,
        *,
        seat: str,
        name: str,
        ref: str,
        zone: str,
        controller: str | None = None,
        register: bool = True,
    ) -> CardInstance:
        engine = session.engine
        record = self.db.lookup(name)
        public = zone not in {"hand", "library"}
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=controller or seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            acquired_control_turn_count=-1,
            known_to=list(engine.seats) if public else [seat],
            revealed_to=list(engine.seats) if public else [],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        if register:
            register_generated_programs(
                self.db,
                engine.semantics,
                (record,),
                trust_level="provisional",
                capability_registry=self.capabilities,
                capability_profile=engine.state.config.review_profile,
                promote_exact_runtime_handlers=True,
                promote_exact_effect_programs=True,
            )
        return card

    @staticmethod
    def prepare_priority(session, *, seat: str = "A", mana: int = 8):
        engine = session.engine
        for symbol in ("B", "C", "G", "R", "U", "W"):
            engine.state.players[seat].mana_pool[symbol] = mana
        engine.state.active_player = seat
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.permissions.invalidate_current()
        engine._grant_priority(seat)
        engine.pump()

    @staticmethod
    def pass_until(session, predicate, *, limit: int = 48):
        for _ in range(limit):
            if predicate():
                return
            principals = session.pending_principals()
            if not principals:
                raise AssertionError("Resolution stopped without a decision")
            result = session.act(principals[0], {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Resolution did not converge")

    @staticmethod
    def choose_replacements(session, *, limit: int = 8):
        for _ in range(limit):
            decision = session.state.pending_decision
            if decision is None or decision.kind != "replacement.order":
                return
            seat = decision.actors[0]
            packet = StateProjector(
                session.engine.card_db,
                session.state,
            )._decision(f"pilot:{seat}")
            assert packet is not None
            result = session.act(
                f"pilot:{seat}",
                {
                    "a": "choose",
                    "replacement": packet["ctx"]["options"][0]["id"],
                },
            )
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Replacement sequence did not converge")

    @staticmethod
    def action(session, action_id: str, *, seat: str = "A"):
        return next(
            row
            for row in session.packet(f"pilot:{seat}", full=True)["decision"][
                "ctx"
            ]["legal"]["actions"]
            if row["id"] == action_id
        )

    def ability(self, session, source: CardInstance):
        return next(
            ability
            for ability in session.engine._activated_abilities(source)
            if source.zone in ability.zones
        )

    def install_competing_graveyard_replacements(self, session) -> None:
        engine = session.engine
        voidwalker = self.add_card(
            session,
            seat="B",
            name="Dauthi Voidwalker",
            ref="B-voidwalker",
            zone="battlefield",
            controller="B",
        )
        engine.create_token(
            "B",
            name="",
            copy_of=voidwalker.ref,
            reason="activation zone-cost ordering witness",
        )

    def assert_private_replacement_choice(self, session) -> None:
        self.assertEqual(
            "replacement.order",
            session.state.pending_decision.kind,
        )
        projector = StateProjector(self.db, session.state)
        self.assertIsNotNone(projector._decision("pilot:A"))
        for seat in session.engine.seats[1:]:
            self.assertIsNone(projector._decision(f"pilot:{seat}"))

    def test_fixed_source_sacrifice_cost_compiles_and_resolves(self):
        session = self.session(7031301)
        engine = session.engine
        source = self.add_card(
            session,
            seat="A",
            name="Font of Fortunes",
            ref="A-font",
            zone="battlefield",
        )
        self.prepare_priority(session)
        ability = self.ability(session, source)
        action_id = f"activate:{source.ref}:{ability.ability_id}"
        self.action(session, action_id)
        hand_before = len(engine.state.players["A"].zones["hand"])
        source_logical_object_id = source.logical_object_id
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = session.act("pilot:A", {"action_id": action_id})

        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", source.zone)
        self.assertEqual(1, len(engine.state.stack))
        self.assertEqual(
            source_logical_object_id,
            engine.state.stack[-1].context["source_logical_object_id"],
        )
        self.assertNotEqual(source_logical_object_id, source.logical_object_id)
        self.pass_until(session, lambda: not engine.state.stack)
        self.assertEqual(
            hand_before + 2,
            len(engine.state.players["A"].zones["hand"]),
        )

    def test_fixed_selected_graveyard_exile_cost_resolves(self):
        session = self.session(7031302)
        engine = session.engine
        source = self.add_card(
            session,
            seat="A",
            name="Fungal Plots",
            ref="A-plots",
            zone="battlefield",
        )
        creature = self.add_card(
            session,
            seat="A",
            name="Beastbreaker of Bala Ged",
            ref="A-grave-creature",
            zone="graveyard",
        )
        noncreature = self.add_card(
            session,
            seat="A",
            name="Font of Fortunes",
            ref="A-grave-enchantment",
            zone="graveyard",
            register=False,
        )
        self.prepare_priority(session)
        ability = next(
            item
            for item in engine._activated_abilities(source)
            if item.choices and item.choices[0].zone == "graveyard"
        )
        action_id = f"activate:{source.ref}:{ability.ability_id}"
        action = self.action(session, action_id)
        self.assertEqual(
            [creature.ref],
            action["cost_summary"]["choose_cost"][0]["legal_refs"],
        )

        result = session.act(
            "pilot:A",
            {"action_id": action_id, "cost_cards": [creature.ref]},
        )

        self.assertTrue(result.ok, result.summary)
        self.assertEqual("exile", creature.zone)
        self.assertEqual("graveyard", noncreature.zone)
        self.assertTrue(engine.state.stack)
        self.pass_until(session, lambda: not engine.state.stack)
        self.assertTrue(
            any(
                card.is_token
                and card.printed_name == "Saproling Token"
                and card.controller == "A"
                and card.zone == "battlefield"
                for card in engine.state.cards.values()
            )
        )

    def test_selected_zone_cost_offer_and_command_share_candidates(self):
        # CR 601.2h, 602.2, 701.21a. The controller commits the offered
        # permanent as a cost before opponents can respond. Failed payment
        # leaves the same board, stack, and priority available for a retry.
        session = self.session(7031303)
        engine = session.engine
        source = self.add_card(
            session,
            seat="A",
            name="Fixed Another Sacrifice Source",
            ref="A-another-source",
            zone="battlefield",
        )
        fodder = self.add_card(
            session,
            seat="A",
            name="Fixed Goblin Cost Fodder",
            ref="A-goblin-fodder",
            zone="battlefield",
            register=False,
        )
        phased = self.add_card(
            session,
            seat="A",
            name="Fixed Goblin Cost Fodder",
            ref="A-phased-goblin",
            zone="battlefield",
            register=False,
        )
        phased.phased_out = True
        opposing = self.add_card(
            session,
            seat="B",
            name="Fixed Goblin Cost Fodder",
            ref="B-goblin",
            zone="battlefield",
            controller="B",
            register=False,
        )
        self.prepare_priority(session)
        ability = self.ability(session, source)
        action_id = f"activate:{source.ref}:{ability.ability_id}"
        action = self.action(session, action_id)
        self.assertEqual(
            [fodder.ref],
            action["cost_summary"]["choose_cost"][0]["legal_refs"],
        )
        before = authoritative_state_hash(engine.state)
        service = GameService(session)
        packet = service.observe("pilot:A", full=True)
        decision = packet["decision"]
        offered = next(row for row in decision["legal_actions"] if row["id"] == action_id)
        field = next(row for row in offered["form"]["fields"] if row["name"] == "cost_cards")
        from quorune.choice_forms import delegated_choice_fields

        typed_cost, = ability.choices
        compact_cost, = offered["cost_summary"]["choose_cost"]
        for key, value in typed_cost.compact().items():
            self.assertEqual(value, compact_cost[key])
        self.assertEqual(typed_cost.compact()["n"], field["minimum"])
        self.assertEqual(typed_cost.compact()["n"], field["maximum"])
        self.assertTrue(field["required"])
        self.assertIn("cost_cards", delegated_choice_fields(
            action, decision_kind=decision["kind"], context=decision["ctx"],
        ))
        self.assertEqual("Sacrifice", field["label"])
        self.assertEqual((1, 1), (field["minimum"], field["maximum"]))
        self.assertEqual([fodder.ref], [row["value"] for row in field["options"]])
        self.assertIsNone(service.observe("pilot:B", full=True)["decision"])
        session.initial_checkpoint = checkpoint_envelope(engine.state)

        def submit(command_id, choices):
            return service.command(
                CommandEnvelope(
                    protocol_version=PROTOCOL_VERSION,
                    game_id=session.state.game_id,
                    command_id=command_id,
                    decision_id=decision["id"],
                    action_id=action_id,
                    capability=decision["cap"],
                    expected_view_revision=packet["view_revision"],
                    choices=choices,
                ),
                principal="pilot:A",
            )

        unsupported = (
            ("missing", {}, "action_rejected"),
            ("wrong_type", {"cost_cards": {fodder.ref: True}}, "invalid_choices"),
            ("excluded_source", {"cost_cards": [source.ref]}, "action_rejected"),
            ("other_controller", {"cost_cards": [opposing.ref]}, "action_rejected"),
            ("stale_object", {"cost_cards": ["A-stale-ref"]}, "action_rejected"),
            ("duplicate", {"cost_cards": [fodder.ref, fodder.ref]}, "action_rejected"),
        )
        for name, choices, code in unsupported:
            with self.subTest(name=name):
                self.assertEqual(code, submit(name, choices).code)
                self.assertEqual(before, authoritative_state_hash(engine.state))
        accepted = submit("valid", {"cost_cards": [fodder.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(
            "graveyard",
            engine.state.cards[fodder.object_id].zone,
        )
        self.assertEqual("battlefield", source.zone)
        self.assertTrue(engine.state.stack)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "selected-object-cost"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])

    def test_selected_zone_cost_uses_current_effective_characteristics(self):
        session = self.session(7031306)
        engine = session.engine
        source = self.add_card(
            session,
            seat="A",
            name="Fixed Another Sacrifice Source",
            ref="A-effective-source",
            zone="battlefield",
        )
        fodder = self.add_card(
            session,
            seat="A",
            name="Fixed Artifact Cost Fodder",
            ref="A-effective-fodder",
            zone="battlefield",
            register=False,
        )
        ability = self.ability(session, source)
        original = engine._effective_card_data

        self.assertEqual(
            (),
            activation_choice_candidates(
                engine, "A", source, ability.choices[0]
            ),
        )

        def effective(card, *args, **kwargs):
            result = dict(original(card, *args, **kwargs))
            object_id = card if isinstance(card, str) else card.object_id
            if object_id == fodder.object_id:
                result["type_line"] = "Creature — Goblin"
            return result

        with mock.patch.object(
            engine, "_effective_card_data", side_effect=effective
        ):
            self.assertEqual(
                (fodder.ref,),
                activation_choice_candidates(
                    engine, "A", source, ability.choices[0]
                ),
            )

    def test_nontoken_cost_excludes_matching_token(self):
        session = self.session(7031307)
        engine = session.engine
        source = self.add_card(
            session,
            seat="A",
            name="Fixed Nontoken Sacrifice Source",
            ref="A-nontoken-source",
            zone="battlefield",
        )
        fodder = self.add_card(
            session,
            seat="A",
            name="Fixed Artifact Cost Fodder",
            ref="A-nontoken-fodder",
            zone="battlefield",
            register=False,
        )
        token_ref = engine.create_token(
            "A",
            name="Fixed Artifact Token",
            characteristics={"type_line": "Artifact"},
            reason="fixed nontoken activation-cost witness",
        )[0]
        self.prepare_priority(session)
        ability = self.ability(session, source)
        action_id = f"activate:{source.ref}:{ability.ability_id}"
        action = self.action(session, action_id)

        self.assertEqual(
            {source.ref, fodder.ref},
            set(action["cost_summary"]["choose_cost"][0]["legal_refs"]),
        )
        self.assertNotIn(
            token_ref,
            action["cost_summary"]["choose_cost"][0]["legal_refs"],
        )
        result = session.act(
            "pilot:A",
            {"action_id": action_id, "cost_cards": [fodder.ref]},
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", fodder.zone)

    def test_unqualified_graveyard_exile_uses_owner(self):
        session = self.session(7031308)
        engine = session.engine
        source = self.add_card(
            session,
            seat="A",
            name="Fixed Graveyard Exile Source",
            ref="A-graveyard-source",
            zone="battlefield",
        )
        owned = self.add_card(
            session,
            seat="A",
            name="Fixed Graveyard Cost Fodder",
            ref="A-owned-graveyard-card",
            zone="graveyard",
            controller="B",
            register=False,
        )
        opposing = self.add_card(
            session,
            seat="B",
            name="Fixed Graveyard Cost Fodder",
            ref="B-owned-graveyard-card",
            zone="graveyard",
            controller="A",
            register=False,
        )
        self.prepare_priority(session)
        ability = self.ability(session, source)
        action_id = f"activate:{source.ref}:{ability.ability_id}"
        action = self.action(session, action_id)

        self.assertEqual(
            [owned.ref],
            action["cost_summary"]["choose_cost"][0]["legal_refs"],
        )
        self.assertNotIn(
            opposing.ref,
            action["cost_summary"]["choose_cost"][0]["legal_refs"],
        )
        result = session.act(
            "pilot:A",
            {"action_id": action_id, "cost_cards": [owned.ref]},
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("exile", owned.zone)
        self.assertEqual("graveyard", opposing.zone)

    def test_source_sacrifice_replacement_is_private_and_replays(self):
        session = self.session(7031304, players=4)
        engine = session.engine
        source = self.add_card(
            session,
            seat="A",
            name="Font of Fortunes",
            ref="A-font-replacement",
            zone="battlefield",
        )
        self.install_competing_graveyard_replacements(session)
        self.prepare_priority(session)
        ability = self.ability(session, source)
        action_id = f"activate:{source.ref}:{ability.ability_id}"
        self.action(session, action_id)
        mana_before = dict(engine.state.players["A"].mana_pool)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = session.act("pilot:A", {"action_id": action_id})

        self.assertTrue(result.ok, result.summary)
        self.assert_private_replacement_choice(session)
        self.assertEqual("battlefield", source.zone)
        self.assertFalse(engine.state.stack)
        self.assertEqual(mana_before, engine.state.players["A"].mana_pool)
        self.choose_replacements(session)
        self.assertEqual(
            "exile",
            engine.state.cards[source.object_id].zone,
        )
        self.assertTrue(engine.state.stack)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "source-sacrifice-replacement"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_selected_zone_cost_replacement_is_private_and_replays(self):
        session = self.session(7031305, players=4)
        engine = session.engine
        source = self.add_card(
            session,
            seat="A",
            name="Fixed Another Sacrifice Source",
            ref="A-another-replacement",
            zone="battlefield",
        )
        fodder = self.add_card(
            session,
            seat="A",
            name="Fixed Goblin Cost Fodder",
            ref="A-goblin-replacement",
            zone="battlefield",
            register=False,
        )
        self.install_competing_graveyard_replacements(session)
        self.prepare_priority(session)
        ability = self.ability(session, source)
        action_id = f"activate:{source.ref}:{ability.ability_id}"
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = session.act(
            "pilot:A",
            {"action_id": action_id, "cost_cards": [fodder.ref]},
        )

        self.assertTrue(result.ok, result.summary)
        self.assert_private_replacement_choice(session)
        self.assertEqual("battlefield", fodder.zone)
        self.assertFalse(engine.state.stack)
        self.choose_replacements(session)
        self.assertEqual(
            "exile",
            engine.state.cards[fodder.object_id].zone,
        )
        self.assertTrue(engine.state.stack)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "selected-sacrifice-replacement"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_b9w7_scrapheap_scrounger_exile_another_graveyard_creature_and_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        scrounger_record = {
            "oracle_id": "d309e1e9-26e6-4a10-a3f4-352c7ba3f2ff",
            "name": "Scrapheap Scrounger",
            "mana_cost": "{2}",
            "cmc": 2.0,
            "type_line": "Artifact Creature \u2014 Construct",
            "oracle_text": (
                "This creature can't block.\n"
                "{1}{B}, Exile another creature card from your graveyard: "
                "Return this card from your graveyard to the battlefield."
            ),
            "power": "3", "toughness": "2", "loyalty": None, "defense": None,
            "colors": [], "color_identity": ["B"], "keywords": [], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2016-09-30",
        }
        fodder_record = {
            "oracle_id": "00000000-0000-4000-8000-00000000b907",
            "name": "Fixture Graveyard Creature",
            "mana_cost": "{1}{B}",
            "cmc": 2.0,
            "type_line": "Creature \u2014 Zombie",
            "oracle_text": "",
            "power": "2", "toughness": "2", "loyalty": None, "defense": None,
            "colors": ["B"], "color_identity": ["B"], "keywords": [], "produced_mana": [],
            "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2016-09-30",
        }
        registry = load_default_capability_registry()
        with tempfile.TemporaryDirectory() as tmp:
            fixture_json = Path(tmp) / "scrapheap-scrounger.json"
            fixture_json.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data",
                "schema_version": 1,
                "cards": [scrounger_record, fodder_record],
                "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "scrapheap-scrounger.sqlite3"
            build_fixture_database([
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                FIXTURE_PATH,
                PREDICATE_FIXTURE_PATH,
                fixture_json,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                rec = local_db.lookup("Scrapheap Scrounger")
                ir = compile_oracle_card(rec, capability_registry=registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(
                    local_db, rec, semantic_registry=SemanticRegistry(),
                    capability_registry=registry, capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(prog, capability_registry=registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                self.assertEqual([], binding["blockers"])

                with mock.patch.object(self, "db", local_db):
                    session = self.session(7039071, players=4)
                    engine = session.engine
                    scrounger = self.add_card(
                        session, seat="A", name="Scrapheap Scrounger",
                        ref="A-scrapheap", zone="graveyard",
                    )
                    engine.state.players["A"].mana_pool.update({"C": 1, "B": 1})
                    self.prepare_priority(session)
                    ability = self.ability(session, scrounger)
                    action_id = f"activate:{scrounger.ref}:{ability.ability_id}"
                    self.assertTrue(ability.choices[0].another)

                    # Negative: cannot exile itself when it is the only creature card in your graveyard.
                    before = authoritative_state_hash(engine.state)
                    denied = session.act("pilot:A", {
                        "action_id": action_id, "cost_cards": [scrounger.ref],
                        "pay": "manual", "payment": {"C": 1, "B": 1},
                    })
                    self.assertFalse(denied.ok)
                    self.assertEqual(before, authoritative_state_hash(engine.state))
                    self.assertNotIn(action_id, {
                        row.get("id") for row in engine._priority_action_hints("A")["actions"]
                    })

                    # Positive: with another creature card in graveyard, exiles only the other and returns Scrounger.
                    fodder = self.add_card(
                        session, seat="A", name="Fixture Graveyard Creature",
                        ref="A-scrapheap-fodder", zone="graveyard", register=False,
                    )
                    self.prepare_priority(session)
                    hints = engine._priority_action_hints("A")["actions"]
                    offered = next(
                        (row for row in hints if row.get("id") == action_id),
                        None,
                    )
                    self.assertIsNotNone(offered, [row.get("id") for row in hints])
                    legal_refs = offered["cost_summary"]["choose_cost"][0]["legal_refs"]
                    self.assertNotIn(scrounger.ref, legal_refs)
                    self.assertIn(fodder.ref, legal_refs)
                    session.initial_checkpoint = checkpoint_envelope(engine.state)
                    session.commands.clear()
                    session.decisions.clear()
                    accepted = session.act("pilot:A", {
                        "action_id": action_id, "cost_cards": [fodder.ref],
                        "pay": "manual", "payment": {"C": 1, "B": 1},
                    })
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.assertEqual("exile", engine.state.cards[fodder.object_id].zone)
                    self.assertEqual("graveyard", engine.state.cards[scrounger.object_id].zone)
                    for _ in range(12):
                        if not engine.state.stack:
                            break
                        step = session.act(session.pending_principals()[0], {"action_id": "pass"})
                        self.assertTrue(step.ok, step.summary)
                    self.assertEqual("battlefield", engine.state.cards[scrounger.object_id].zone)
                    self.assertEqual("exile", engine.state.cards[fodder.object_id].zone)
                    expected_hash = authoritative_state_hash(engine.state)
                    game_dir = Path(tmp) / "scrapheap-replay"
                    session.save(game_dir)
                    replay = replay_record(game_dir, local_db, verify=True)
                    self.assertTrue(replay["ok"], replay)
                    self.assertEqual(expected_hash, replay["final_state_hash"])
            finally:
                local_db.close()


if __name__ == "__main__":
    unittest.main()
