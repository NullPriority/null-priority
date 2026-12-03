"""Closed alternatives share one counted search and its private choice."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
import inherited_composition_fixture as actions
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.library_search_templates import fixed_counted_library_search_effect_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.library_search_model import (
    DISJUNCTIVE_LIBRARY_SEARCH_CAPABILITY_ID,
    FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID,
    FixedCountedLibrarySearchTemplate,
    counted_search_bound_dependencies,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


_DISTINCT_LAND_TEXT = (
    "Search your library for up to two basic land cards or Gate cards with distinct names. "
    "Put those cards onto the battlefield tapped, then shuffle."
)
_DISTINCT_LAND_CAPABILITY = "library.search.distinct_named_land_union_tapped"
_VEY_LEVEE_ID = "00000000-0000-4000-8000-000000003494"


class DistinctNamedLandSearchModelTests(unittest.TestCase):
    def test_distinct_named_land_union_is_strictly_scoped(self):
        template = fixed_counted_library_search_effect_template(_DISTINCT_LAND_TEXT)
        self.assertIsNotNone(template)
        effect = template.effect()
        self.assertEqual(3, effect["schema_version"])
        self.assertEqual({"minimum": 0, "maximum": 2}, effect["count"])
        self.assertEqual({"alternatives": [
            {"types": ["land"], "supertypes": ["basic"]},
            {"types": ["land"], "subtypes_any": ["gate"]},
        ]}, effect["selector"])
        self.assertEqual(("library", "battlefield", False, True, True, True), (
            effect["zone"], effect["destination"], effect["reveal"], effect["shuffle_after"],
            effect["enters_tapped_override"], effect.get("different_names"),
        ))
        self.assertEqual(template, FixedCountedLibrarySearchTemplate.from_effect(effect))
        self.assertEqual((
            FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID,
            DISJUNCTIVE_LIBRARY_SEARCH_CAPABILITY_ID,
            _DISTINCT_LAND_CAPABILITY,
        ), counted_search_bound_dependencies(effect))
        for changes in (
            {"count": {"minimum": 0, "maximum": 3}},
            {"count": {"minimum": 2, "maximum": 2}},
            {"selector": {"alternatives": [effect["selector"]["alternatives"][0], {"types": ["artifact"]}]}},
            {"enters_tapped_override": False},
            {"destination": "hand"},
            {"zone": "graveyard"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                counted_search_bound_dependencies({**effect, **changes})

    def test_distinct_named_land_union_requires_its_runtime_capability(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import generated_programs

        registry = load_default_capability_registry()
        record = CardRecord(
            oracle_id=_VEY_LEVEE_ID, name="Vey Levee Survey", mana_cost="{2}{W}", mana_value=3.0,
            type_line="Sorcery", oracle_text=_DISTINCT_LAND_TEXT, power=None, toughness=None,
            loyalty=None, defense=None, colors=("W",), color_identity=("W",), keywords=(),
            produced_mana=(), layout="normal", released_at="2024-01-01",
            legalities={"commander": "legal"}, faces=(), raw={},
        )
        profile = "commander_review"
        programs = generated_programs(
            SimpleNamespace(rulings=lambda _: ()), record, trust_level="trusted",
            capability_registry=registry, capability_profile=profile,
        )
        program, = (row for row in programs if _DISTINCT_LAND_CAPABILITY in row.capability_dependencies)
        self.assertTrue(bind_semantic_program_runtime(program, capability_registry=registry, profile=profile)["strict"])
        dependencies = tuple(cap for cap in program.capability_dependencies if cap != _DISTINCT_LAND_CAPABILITY)
        changed = replace(program, capability_dependencies=dependencies,
                          capability_closure=registry.closure(dependencies, profile=profile).to_dict())
        result = bind_semantic_program_runtime(changed, capability_registry=registry, profile=profile)
        self.assertFalse(result["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + _DISTINCT_LAND_CAPABILITY, result["blockers"])

    def test_omitting_name_filter_is_detected(self):
        from quorune.library_search_model import distinct_named_land_union_tapped_search

        def omit_names(subtype):
            return replace(distinct_named_land_union_tapped_search(subtype), different_names=False)

        with patch("quorune.library_search_model.distinct_named_land_union_tapped_search", side_effect=omit_names):
            mutant = fixed_counted_library_search_effect_template(_DISTINCT_LAND_TEXT)
            self.assertIsNotNone(mutant)
            self.assertNotIn("different_names", mutant.effect())
            self.assertNotIn(_DISTINCT_LAND_CAPABILITY, counted_search_bound_dependencies(mutant.effect()))
            with self.assertRaises(AssertionError):
                self.test_distinct_named_land_union_is_strictly_scoped()


class DistinctNamedLandSearchTests(actions.InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        fixtures = directory / "original-search-cards.json"
        cards = []
        for suffix, name, type_line, text, mana in (
            (3494, "Vey Levee Survey", "Sorcery", _DISTINCT_LAND_TEXT, "{2}{W}"),
            (3495, "Inkfen Shelf", "Basic Land — Island", "", ""),
            (3496, "Ironsill Landing", "Land — Gate", "", ""),
            (3500, "Mosslatch Wharf", "Land — Gate", "", ""),
            (3497, "Stippled Postern", "Basic Land — Gate", "", ""),
            (3498, "Ashglass Crossing", "Land — Desert", "", ""),
            (3499, "Surveyor's Dial", "Artifact", "", "{1}"),
        ):
            cards.append({
                "oracle_id": f"00000000-0000-4000-8000-{suffix:012d}", "name": name, "type_line": type_line,
                "oracle_text": text, "mana_cost": mana, "cmc": 3 if suffix == 3494 else (1 if mana else 0),
                "colors": ["W"] if suffix == 3494 else [], "color_identity": ["W"] if suffix == 3494 else [],
                "layout": "normal", "released_at": "2024-01-01", "legalities": {"commander": "legal"},
            })
        fixtures.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        path = directory / "original-search.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixtures], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Private survey", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_distinct_named_land_union_shuffles_and_replays_private_selection(self):
        for count in (0, 1, 2):
            with self.subTest(count=count):
                game = self.session(3494811 + count)
                spell = self.add(game.engine, "Vey Levee Survey", zone="hand")
                first = self.add(game.engine, "Inkfen Shelf", zone="library", ref="survey-basic-first")
                duplicate = self.add(game.engine, "Inkfen Shelf", zone="library", ref="survey-basic-second")
                gate = self.add(game.engine, "Ironsill Landing", zone="library", ref="survey-private-gate")
                overlap = self.add(game.engine, "Stippled Postern", zone="library", ref="survey-private-overlap")
                off_type = self.add(game.engine, "Ashglass Crossing", zone="library", ref="survey-desert")
                nonland = self.add(game.engine, "Surveyor's Dial", zone="library", ref="survey-nonland")
                foreign = self.add(game.engine, "Mosslatch Wharf", seat="B", zone="library", ref="survey-foreign-gate")
                self.assert_closed(game, spell)
                game.state.config.semantic_policy = "trusted_only"
                self.prepare(game, mana={"C": 2, "W": 1})
                shuffles = game.state.players["A"].stats.get("shuffle_count", 0)
                self.checkpoint(game)
                self.cast(game, "A", spell)
                self.assertEqual("semantic.search", self.resolve(game).kind)
                schema = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
                refs = schema["legal_refs"]
                self.assertTrue({first.ref, duplicate.ref, gate.ref, overlap.ref}.issubset(refs))
                self.assertEqual(1, refs.count(overlap.ref))
                self.assertTrue({off_type.ref, nonland.ref, foreign.ref}.isdisjoint(refs))
                for viewer in ("pilot:B", "pilot:C", "pilot:D"):
                    visible = json.dumps(game.packet(viewer, full=True))
                    for card in (first, duplicate, gate, overlap):
                        self.assertNotIn(card.ref, visible)
                        self.assertNotIn(card.printed_name, visible)
                if count == 2:
                    before = authoritative_state_hash(game.state)
                    for principal, cards in (
                        ("pilot:B", [gate.ref]), ("pilot:A", [off_type.ref]),
                        ("pilot:A", [first.ref, gate.ref, overlap.ref]),
                    ):
                        decision = game.act(principal, {"action_id": "choose", "search_cards": cards})
                        self.assertFalse(decision.ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    decision = game.act("pilot:A", {
                        "action_id": "choose", "search_cards": [first.ref, duplicate.ref],
                    })
                    self.assertFalse(decision.ok)
                    self.assertIn("Choose land cards with different names", decision.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                selected = (gate, first)[:count]
                decision = game.act("pilot:A", {"action_id": "choose", "search_cards": [card.ref for card in selected]})
                self.assertTrue(decision.ok, decision.summary)
                self.settle(game)
                self.assertEqual(shuffles + 1, game.state.players["A"].stats["shuffle_count"])
                selected_ids = {card.object_id for card in selected}
                for card in (first, duplicate, gate, overlap, off_type, nonland, foreign):
                    live = game.state.cards[card.object_id]
                    if card.object_id in selected_ids:
                        self.assertEqual(("battlefield", "A", True), (live.zone, live.controller, live.tapped))
                    else:
                        self.assertEqual("library", live.zone)
                if count == 2:
                    self.assertEqual(game.state.cards[gate.object_id].zone_timestamp,
                                     game.state.cards[first.object_id].zone_timestamp)
                self.replay(game, load=True)


class DisjunctiveLibrarySearchModelTests(unittest.TestCase):
    text = (
        "Search your library for a basic Plains card or a creature card with mana value 1 or less, "
        "reveal it, put it into your hand, then shuffle."
    )

    def test_disjunctive_search_codec_binds_qualifiers_and_one_shared_count(self):
        template = fixed_counted_library_search_effect_template(self.text)
        self.assertIsNotNone(template)
        effect = template.effect()
        self.assertEqual(3, effect["schema_version"])
        self.assertEqual({"minimum": 1, "maximum": 1}, effect["count"])
        self.assertEqual([
            {"types": ["land"], "subtypes_any": ["plains"], "supertypes": ["basic"]},
            {"types": ["creature"], "mana_value": {"maximum": 1}},
        ], effect["selector"]["alternatives"])
        self.assertEqual(template, FixedCountedLibrarySearchTemplate.from_effect(effect))
        self.assertEqual(
            (FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, DISJUNCTIVE_LIBRARY_SEARCH_CAPABILITY_ID),
            counted_search_bound_dependencies(effect),
        )
        for malformed in (
            {**effect, "schema_version": 2},
            {**effect, "selector": {"alternatives": [effect["selector"], {"types": ["land"]}]}},
            {**effect, "selector": {"alternatives": [{"types": ["land"]}, {"types": ["land"]}]}},
            {**effect, "selector": {"alternatives": [{}, {"types": ["land"]}]}},
            {**effect, "selector": {**effect["selector"], "names": ["Other Card"]}},
        ):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                counted_search_bound_dependencies(malformed)
        for unsupported in (
            self.text.replace("or a creature", "and/or a creature"),
            self.text.replace("basic Plains card or a creature card with mana value 1 or less", "legendary artifact or creature card"),
        ):
            self.assertIsNone(fixed_counted_library_search_effect_template(unsupported))

    def test_shared_type_and_color_words_qualify_the_whole_list(self):
        types = fixed_counted_library_search_effect_template(
            "Search your library for up to two artifact, creature, and/or enchantment cards with mana value 1 or less, "
            "reveal them, put them into your hand, then shuffle."
        )
        colors = fixed_counted_library_search_effect_template(
            "Search your library for a blue or black creature card, reveal it, put it into your hand, then shuffle."
        )
        self.assertEqual(2, types.effect()["schema_version"])
        self.assertEqual(
            {"types_any": ["artifact", "creature", "enchantment"], "mana_value": {"maximum": 1}},
            types.effect()["selector"],
        )
        self.assertEqual({"types": ["creature"], "colors_any": ["B", "U"]}, colors.effect()["selector"])

    def test_omitting_the_alternative_parser_is_detected(self):
        with patch("quorune.compiler.library_search_templates._disjunctive_selector", return_value=None):
            with self.assertRaises(AssertionError):
                self.test_disjunctive_search_codec_binds_qualifiers_and_one_shared_count()


class DisjunctiveLibrarySearchRuntimeTests(actions.InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "disjunctive-library-search.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/qualified-entry-state-cards.json",
            ROOT / "tests/fixtures/intrinsic-mana-ability-loss-cards.json",
            ROOT / "tests/fixtures/kicked-entry-triggers.json",
            ROOT / "tests/fixtures/public-self-replacement-cards.json",
            ROOT / "tests/fixtures/disjunctive-library-search-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Disjunctive counted search", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def prepare(self, session, **kwargs):
        session.state.config.semantic_policy = "trusted_only"
        super().prepare(session, **kwargs)

    def shuffles(self, session):
        return session.state.players["A"].stats.get("shuffle_count", 0)

    def choose(self, session, **fields):
        result = session.act("pilot:A", {"action_id": "choose", **fields})
        self.assertTrue(result.ok, result.summary)

    def legal_search_refs(self, session):
        self.assertEqual("semantic.search", self.resolve(session).kind)
        return session.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]["legal_refs"]

    def test_original_vine_decline_then_private_basic_or_gate_choice(self):
        session = self.session(7012301)
        first = self.add(session.engine, "Gatecreeper Vine", zone="hand", ref="declined-vine")
        second = self.add(session.engine, "Gatecreeper Vine", zone="hand", ref="accepted-vine")
        gate = self.add(session.engine, "Azorius Guildgate", zone="library", ref="private-search-gate")
        off_type = self.add(session.engine, "Dryad Arbor", zone="library", ref="private-nonbasic-land")
        self.assert_closed(session, first)
        self.prepare(session, mana={"C": 2, "G": 2})
        count = self.shuffles(session)
        self.checkpoint(session)

        self.cast(session, "A", first)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.choose(session, choice="decline")
        self.settle(session)
        self.assertEqual(count, self.shuffles(session))
        self.cast(session, "A", second)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.choose(session, choice="apply")
        legal = self.legal_search_refs(session)
        self.assertIn(gate.ref, legal)
        self.assertNotIn(off_type.ref, legal)
        self.assertGreater(len(legal), 1)
        for viewer in "BCD":
            self.assertNotIn(gate.ref, json.dumps(session.packet("pilot:" + viewer, full=True)))
        before = authoritative_state_hash(session.state)
        for principal, ref in (("pilot:B", gate.ref), ("pilot:A", off_type.ref)):
            self.assertFalse(session.act(principal, {"action_id": "choose", "search_cards": [ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        self.choose(session, search_cards=[gate.ref])
        self.settle(session)
        self.assertEqual("hand", session.state.cards[gate.object_id].zone)
        self.assertEqual(count + 1, self.shuffles(session))
        self.replay(session, load=True)

    def test_original_map_moves_two_deserts_tapped_from_one_branch(self):
        session = self.session(7012302)
        spell = self.add(session.engine, "Map the Frontier", zone="hand")
        lands = [self.add(session.engine, "Desert", zone="library", ref=f"search-desert-{index}") for index in range(2)]
        self.assert_closed(session, spell)
        self.prepare(session, mana={"C": 3, "G": 1})
        count = self.shuffles(session)
        self.checkpoint(session)
        self.cast(session, "A", spell)
        self.assertTrue({card.ref for card in lands}.issubset(self.legal_search_refs(session)))
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {"action_id": "choose", "search_cards": [lands[0].ref] * 2}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        self.choose(session, search_cards=[card.ref for card in lands])
        self.settle(session)
        for land in lands:
            actual = session.state.cards[land.object_id]
            self.assertEqual(("battlefield", True), (actual.zone, actual.tapped))
        self.assertEqual(count + 1, self.shuffles(session))
        self.replay(session, load=True)

    def test_original_gearhulk_offers_overlapping_type_once_with_one_bound(self):
        session = self.session(7012303)
        spell = self.add(session.engine, "Brightglass Gearhulk", zone="hand")
        both = self.add(session.engine, "Memnite", zone="library")
        creature = self.add(session.engine, "Llanowar Elves", zone="library")
        instant = self.add(session.engine, "Generic Bound Growth", zone="library")
        expensive = self.add(session.engine, "Generic Bound Mentor", zone="library")
        self.assert_closed(session, spell)
        self.prepare(session, mana={"G": 2, "W": 2})
        count = self.shuffles(session)
        self.checkpoint(session)
        self.cast(session, "A", spell)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.choose(session, choice="apply")
        legal = self.legal_search_refs(session)
        self.assertEqual(1, legal.count(both.ref))
        self.assertIn(creature.ref, legal)
        self.assertNotIn(instant.ref, legal)
        self.assertNotIn(expensive.ref, legal)
        self.choose(session, search_cards=[both.ref, creature.ref])
        self.settle(session)
        for card in (both, creature):
            self.assertEqual("hand", session.state.cards[card.object_id].zone)
        self.assertEqual(count + 1, self.shuffles(session))
        self.replay(session, load=True)



class SharedLandTypeSearchRuntimeTests(actions.InheritedNativeFixture, unittest.TestCase):
    def prepare(self, game, **kwargs):
        game.state.config.semantic_policy = "trusted_only"
        super().prepare(game, **kwargs)

    shuffles = DisjunctiveLibrarySearchRuntimeTests.shuffles
    choose = DisjunctiveLibrarySearchRuntimeTests.choose
    legal_search_refs = DisjunctiveLibrarySearchRuntimeTests.legal_search_refs
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "shared-basic-land-search.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/library-search-rules-cards.json",
            ROOT / "tests/fixtures/library-search-dispatch-cards.json",
            ROOT / "tests/fixtures/fixed-basic-type-setting-cards.json",
            ROOT / "tests/fixtures/fixed-qualified-stack-copy-cards.json",
            ROOT / "tests/fixtures/shared-land-type-search-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Shared basic lands", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def activate_search(self, game, source):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = (action for action in actions if action["id"] == f"activate:{source.ref}:ab3")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", {"action_id": activation["id"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": activation["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))

    def selected_state(self, game, card):
        current = game.state.cards[card.object_id]
        return current.zone, current.tapped

    def test_actual_landscape_places_same_subtype_basic_lands_tapped_from_a_private_choice(self):
        game = self.session(70123021)
        source = self.add(game.engine, "Myriad Landscape")
        island = self.add(game.engine, "Island", zone="library", ref="shared-island")
        snow = self.add(game.engine, "Snow-Covered Island", zone="library", ref="shared-snow-island")
        mountain = self.add(game.engine, "Mountain", zone="library", ref="shared-mountain")
        wastes = [self.add(game.engine, "Wastes", zone="library", ref=f"shared-wastes-{i}") for i in range(2)]
        dual = self.add(game.engine, "Volcanic Island", zone="library", ref="shared-nonbasic")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2})
        baseline = self.shuffles(game)
        self.checkpoint(game)
        self.activate_search(game, source)
        legal = self.legal_search_refs(game)
        self.assertTrue({island.ref, snow.ref, mountain.ref, *(card.ref for card in wastes)} <= set(legal))
        self.assertNotIn(dual.ref, legal)
        decision = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
        members = decision["pair_constraint"]["land_types"]
        self.assertEqual((0, 2), (decision["minimum"], decision["maximum"]))
        self.assertEqual(["island"], members[island.ref])
        self.assertEqual(["island"], members[snow.ref])
        self.assertEqual([], members[wastes[0].ref])
        for seat in "BCD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(island.ref, packet)
            self.assertNotIn(snow.ref, packet)
        before = authoritative_state_hash(game.state)
        for seat, refs in (
            ("B", [island.ref, snow.ref]), ("A", [island.ref, mountain.ref]),
            ("A", [card.ref for card in wastes]), ("A", [island.ref, dual.ref]),
            ("A", [snow.ref, snow.ref]),
        ):
            result = game.act("pilot:" + seat, {"action_id": "choose", "search_cards": refs})
            self.assertFalse(result.ok, result.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.choose(game, search_cards=[snow.ref, island.ref])
        self.settle(game)
        for card in (island, snow):
            self.assertEqual(("battlefield", True), self.selected_state(game, card))
        for card in (mountain, *wastes, dual):
            self.assertEqual("library", game.state.cards[card.object_id].zone)
        self.assertEqual(baseline + 1, self.shuffles(game))
        self.replay(game, load=True)

    def test_actual_landscape_zero_or_one_and_prohibited_search_still_shuffle(self):
        for mode in ("zero", "single", "prohibited"):
            with self.subTest(mode=mode):
                game = self.session(70123022 + ("zero", "single", "prohibited").index(mode))
                source = self.add(game.engine, "Myriad Landscape")
                wastes = self.add(game.engine, "Wastes", zone="library", ref="shared-one-wastes")
                if mode == "prohibited":
                    obstacle = self.add(game.engine, "Mindlock Orb", seat="B")
                    self.assert_closed(game, obstacle)
                self.prepare(game, mana={"C": 2})
                baseline = self.shuffles(game)
                self.checkpoint(game)
                self.activate_search(game, source)
                if mode != "prohibited":
                    self.assertIn(wastes.ref, self.legal_search_refs(game))
                    self.choose(game, search_cards=[wastes.ref] if mode == "single" else [])
                else:
                    self.assertIsNone(self.resolve(game))
                self.settle(game)
                self.assertEqual(baseline + 1, self.shuffles(game))
                self.assertEqual(("battlefield", True) if mode == "single" else ("library", False),
                                 self.selected_state(game, wastes))
                self.replay(game, load=True)

    def test_actual_landscape_keeps_tapped_entry_and_ordinary_colorless_mana(self):
        game = self.session(70123025)
        source = self.add(game.engine, "Myriad Landscape", zone="hand")
        untap = self.add(game.engine, "Twiddle", seat="B", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game)
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        play = game.act("pilot:A", {"action_id": "play-land:" + source.ref})
        self.assertTrue(play.ok, play.summary)
        self.assertEqual(("battlefield", True), self.selected_state(game, source))
        self.cast(game, "B", untap, [source.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        choice = game.act("pilot:B", {"action_id": "choose", "choice": "untap"})
        self.assertTrue(choice.ok, choice.summary)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn("activate:" + source.ref + ":ab2", [action["id"] for action in actions])
        mana = game.act("pilot:A", {"action_id": "activate:" + source.ref + ":ab2"})
        self.assertTrue(mana.ok, mana.summary)
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self.assertEqual(("battlefield", True), self.selected_state(game, source))
        self.replay(game, load=True)

    def test_shared_land_type_requires_its_exact_descriptor_and_independent_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.library_search_model import SHARED_LAND_TYPE_SEARCH_CAPABILITY as CAP, SHARED_LAND_TYPE_SEARCH_FIELD

        game = self.session(70123026)
        card = self.add(game.engine, "Myriad Landscape")
        self.assert_closed(game, card)
        (program,) = [value for value in game.engine.semantics.programs_for_oracle(card.oracle_id, event="activate")
                      if any(effect.get("op") == "search" for effect in value.effects)]
        (effect,) = program.effects
        self.assertTrue(effect[SHARED_LAND_TYPE_SEARCH_FIELD])
        for changed in (
            {**effect, SHARED_LAND_TYPE_SEARCH_FIELD: False},
            {**effect, "enters_tapped_override": False},
            {**effect, "selector": {"types": ["land"]}},
            {**effect, "count": {"minimum": 0, "maximum": 3}},
        ):
            with self.assertRaises(ValueError):
                counted_search_bound_dependencies(changed)
        deps = tuple(value for value in program.capability_dependencies if value != CAP)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertIn("capability:undeclared_runtime_dependency:" + CAP, bound["blockers"])

class MagdaArtifactOrDragonSearchTests(actions.InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "magda-artifact-or-dragon.sqlite3"
        fixture = ROOT / "tests/fixtures/artifact-or-dragon-library-search-cards.json"
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Artifact or Dragon", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def position(self, seed):
        from quorune.fixed_token_production import TREASURE_TOKEN_CHARACTERISTICS

        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Magda, Brazen Outlaw")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        finds = []
        for index, name in enumerate(("Sol Ring", "Shivan Dragon", "Changeling Outcast", "Nameless Inversion")):
            card = self.add(game.engine, name, zone="library", ref=f"magda-hidden-find-{index}")
            card.known_to = []
            card.revealed_to = []
            finds.append(card)
        wrong = self.add(game.engine, "Worn Powerstone", ref="magda-nontreasure-artifact")
        foreign = self.add(game.engine, "Sol Ring", seat="B", zone="library", ref="magda-foreign-library")
        for _ in range(5):
            game.engine.create_token("A", name="Treasure Token", characteristics=TREASURE_TOKEN_CHARACTERISTICS)
        treasures = sorted(
            (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"),
            key=lambda card: card.ref,
        )
        self.prepare(game)
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = (row for row in actions if row["id"].startswith("activate:" + source.ref + ":"))
        cost, = activation["cost_summary"]["choose_cost"]
        self.assertEqual(5, cost["n"])
        self.assertEqual({card.ref for card in treasures}, set(cost["legal_refs"]))
        response = {"action_id": activation["id"], "cost_cards": [card.ref for card in treasures]}
        for invalid in ([*treasures[:4], wrong], [treasures[0]] * 5, treasures[:4]):
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", {**response, "cost_cards": [card.ref for card in invalid]}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", response)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertFalse(set(card.object_id for card in treasures) & set(game.state.players["A"].zones["battlefield"]))
        self.assertEqual("semantic.search", self.resolve(game).kind)
        decision = game.packet("pilot:A", full=True)["decision"]
        action, = decision["legal_actions"]
        self.assertEqual({card.ref for card in finds}, set(action["choice_schema"]["legal_refs"]))
        self.assertNotIn(foreign.ref, json.dumps(decision))
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        for seat in "BCD":
            visible = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertTrue(all(card.ref not in visible for card in finds))
        return game, source, finds

    def choose(self, game, card=None):
        shuffled = game.state.players["A"].stats.get("shuffle_count", 0)
        result = game.act("pilot:A", {"action_id": "choose", "search_cards": [] if card is None else [card.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(shuffled + 1, game.state.players["A"].stats["shuffle_count"])
        public, = (event for event in game.state.events if event.code == "library.search")
        return public.details

    def test_magda_finds_artifacts_true_dragons_and_changelings_and_retains_its_tap_trigger(self):
        game, source, (artifact, dragon, changeling, instant) = self.position(104007301)
        second = self.replay(game, load=True)
        for session, found in ((game, artifact), (second, changeling)):
            details = self.choose(session, found)
            self.assertEqual(([found.ref], 1), (details["objects"], details["count"]))
            self.assertEqual("battlefield", session.state.cards[found.object_id].zone)
            self.assertEqual("A", session.state.cards[found.object_id].controller)
            self.assertEqual("library", session.state.cards[dragon.object_id].zone)
            self.assertNotIn(instant.ref, json.dumps(session.packet("pilot:B", full=True)))
        live = second.state.cards[changeling.object_id]
        data = second.engine._effective_card_data(live)
        self.assertIn("dwarf", second.engine._type_parts(data["type_line"])[1])
        self.assertEqual(2, second.engine._numeric_stat(live.object_id, "power"))
        self.attack(second, [(source, "B")])
        self.assertEqual(1, self.trigger_count(second, source))
        self.assertIsNone(self.resolve(second))
        treasure, = (card for card in second.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertIn("treasure", second.engine._type_parts(second.engine._effective_card_data(treasure)["type_line"])[1])
        self.replay(game, load=True)
        self.replay(second, load=True)

    def test_magda_keeps_a_selected_kindred_instant_private_and_allows_failing_to_find(self):
        game, _, finds = self.position(104007302)
        instant = finds[-1]
        original = instant.logical_object_id
        empty = self.replay(game, load=True)
        for session, selection in ((game, instant), (empty, None)):
            details = self.choose(session, selection)
            self.assertEqual(([], 0), (details["objects"], details["count"]))
            card = session.state.cards[instant.object_id]
            self.assertEqual(("library", original), (card.zone, card.logical_object_id))
            for seat in "BCD":
                view = json.dumps(session.packet("pilot:" + seat, full=True))
                self.assertNotIn(instant.ref, view)
                self.assertNotIn(instant.printed_name, view)
            self.replay(session, load=True)

    def test_magda_a_true_dragon_enters_publicly_without_a_separate_reveal(self):
        game, _, finds = self.position(104007303)
        dragon = finds[1]
        original = dragon.logical_object_id
        game = self.replay(game, load=True)
        details = self.choose(game, dragon)
        self.assertEqual(([dragon.ref], 1, False), (details["objects"], details["count"], details["revealed"]))
        live = game.state.cards[dragon.object_id]
        self.assertEqual(("battlefield", "A"), (live.zone, live.controller))
        self.assertNotEqual(original, live.logical_object_id)
        self.replay(game, load=True)

    def test_magda_requires_the_exact_untapped_nonrevealing_disjunction_and_capability(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.library_search_model import ARTIFACT_OR_DRAGON_SEARCH_CAPABILITY
        from quorune.oracle_ir import compile_oracle_card

        game = self.session(104007304)
        source = self.add(game.engine, "Magda, Brazen Outlaw")
        self.assert_closed(game, source)
        program, = (row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if ARTIFACT_OR_DRAGON_SEARCH_CAPABILITY in row.capability_dependencies)
        effect, = program.effects
        deps = [cap for cap in program.capability_dependencies if cap != ARTIFACT_OR_DRAGON_SEARCH_CAPABILITY]
        for change in (
            replace(program, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile="commander_review").to_dict()),
            replace(program, effects=[{**effect, "reveal": True}]),
            replace(program, effects=[{**effect, "enters_tapped_override": True}]),
        ):
            self.assertFalse(bind_semantic_program_runtime(change, capability_registry=self.registry,
                                                         profile="commander_review")["strict"])
        card = self.db.lookup(source.printed_name)
        mutation = replace(card, oracle_text=card.oracle_text.replace("artifact or Dragon card", "artifact and Dragon card"))
        self.assertTrue(compile_oracle_card(mutation, capability_registry=self.registry).material_residuals)
