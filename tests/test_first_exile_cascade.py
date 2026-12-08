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
from quorune.impulse_access import grant_temporary_cast_permission
from quorune.impulse_access_model import ImpulseAccessDuration, TemporaryCastPermissionGrant
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.battlefield_cascade_grants import FIRST_EXILE_CASCADE_CAPABILITY
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card

CARD_NAME = "Wild-Magic Sorcerer"
PROFILE = "commander_review"


class FirstExileCascadeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "first-exile-cascade.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/wild-magic-sorcerer-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("First exile Cascade", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def cascade_items(self, game):
        return [item for item in game.state.stack if item.semantic_key == "builtin:cascade"]

    def available_from_exile(self, game, card, *, later=False):
        duration = ImpulseAccessDuration.UNTIL_USED if later else ImpulseAccessDuration.END_OF_TURN
        grant_temporary_cast_permission(
            game.engine, card=card,
            grant=TemporaryCastPermissionGrant(
                "A", duration, game.state.turn_sequence + 1 if later else None, False, "fixture:first-exile",
            ),
            reason="Prepared exact normal-cost exile permission",
        )

    def has_cascade(self, game, card):
        current = game.state.cards[card.object_id]
        return "cascade" in {value.casefold() for value in game.engine._effective_card_data(current)["keywords"]}

    def test_first_paid_exile_spell_keeps_its_ordinal_while_the_second_resolves_and_replays(self):
        game = self.session(702850901)
        host = game.engine
        source = self.add(host, CARD_NAME)
        self.assert_closed(game, source)
        first = self.add(host, "Axebane Stag", zone="exile", ref="ordinal-first-exile")
        second = self.add(host, "Lightning Bolt", zone="exile", ref="ordinal-second-exile")
        ordinary = self.add(host, "Lightning Bolt", zone="hand", ref="ordinal-hand-spell")
        receiver = self.add(host, CARD_NAME, zone="library", ref="ordinal-second-source")
        host.move_card(receiver.object_id, "library", position="top", log=False)
        receiver.known_to.clear()
        receiver.revealed_to.clear()
        self.prepare(game, mana={"C": 7, "G": 1, "R": 3})
        for card in (first, second):
            self.available_from_exile(game, card)
        self.checkpoint(game)
        self.cast_for(game, "A", ordinary, ["C"])
        self.assertEqual([], self.cascade_items(game))
        self.resolve_top(game)
        self.cast_for(game, "A", first)
        occurrence, = self.cascade_items(game)
        self.assertEqual(first.object_id, occurrence.source_object_id)
        self.assertTrue(self.has_cascade(game, first))
        self.cast_for(game, "A", second, ["C"])
        self.assertEqual([occurrence.ref], [item.ref for item in self.cascade_items(game)])
        self.assertFalse(self.has_cascade(game, second))
        self.assertTrue(self.has_cascade(game, first))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(34, game.state.players["C"].life)
        self.until(game, lambda current: current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "selection.exile_cast")
        self.assertEqual("exile", game.state.cards[receiver.object_id].zone)
        game = self.replay(game, load=True)
        cast = game.act("pilot:A", {"action_id": "cast"})
        self.assertTrue(cast.ok, cast.summary)
        self.assertEqual([], self.cascade_items(game))
        self.assertFalse(self.has_cascade(game, receiver))
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[receiver.object_id].zone)
        self.assertEqual([], self.cascade_items(game))
        self.assertTrue(self.has_cascade(game, first))
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
        self.replay(game, load=True)

    def test_earlier_exile_cast_before_the_source_enforces_the_boundary_until_turn_reset(self):
        game = self.session(702850902)
        host = game.engine
        for player in game.state.players.values():
            for object_id in tuple(player.zones["hand"])[4:]:
                host.move_card(object_id, "library", log=False)
        source = self.add(host, CARD_NAME, zone="hand")
        self.assert_closed(game, source)
        early = self.add(host, "Lightning Bolt", zone="exile", ref="ordinal-before-source")
        later = self.add(host, "Lightning Bolt", zone="exile", ref="ordinal-after-source")
        following = self.add(host, "Lightning Bolt", zone="exile", ref="ordinal-following-turn")
        self.add(host, "Mountain", ref="ordinal-next-turn-mana")
        self.add(host, "Mountain", ref="ordinal-backup-mana")
        self.available_from_exile(game, early)
        self.available_from_exile(game, later)
        self.available_from_exile(game, following, later=True)
        self.prepare(game, mana={"C": 3, "R": 4})
        self.checkpoint(game)
        self.cast_for(game, "A", early, ["B"])
        self.assertEqual([], self.cascade_items(game))
        self.resolve_top(game)
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.cast_for(game, "A", later, ["B"])
        self.assertEqual([], self.cascade_items(game))
        self.assertFalse(self.has_cascade(game, later))
        self.resolve_top(game)
        start = game.state.turn_sequence
        self.until(game, lambda current: current.state.active_player == "B"
                   and current.state.turn_sequence > start)
        self.cast_for(game, "A", following, ["B"])
        occurrence, = self.cascade_items(game)
        self.assertEqual(following.object_id, occurrence.source_object_id)
        self.replay(game, load=True)

    def test_first_exile_codec_and_current_history_dependency_fail_closed(self):
        original = self.db.lookup(CARD_NAME, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        self.assertEqual("exact", compile_oracle_card(original, **options).status)
        report, semantics = register_card(self.db, self.registry, CARD_NAME)
        self.assertTrue(report["strict_capability_ready"], report)
        program, = semantics.programs_for_oracle(original.oracle_id)
        descriptor, = program.handlers
        for grant in (
            {**descriptor["grant"], "first_exile_cast": 1},
            {**descriptor["grant"], "origin": "hand"},
            {**descriptor["grant"], "instances": 2},
        ):
            with self.assertRaises(ValueError):
                replace(program, handlers=({**descriptor, "grant": grant},))
        deps = tuple(owner for owner in program.capability_dependencies if owner != FIRST_EXILE_CASCADE_CAPABILITY)
        withdrawn = replace(program, capability_dependencies=deps,
                            capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        report = bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile=PROFILE)
        self.assertIn("capability:undeclared_runtime_dependency:" + FIRST_EXILE_CASCADE_CAPABILITY, report["blockers"])
        mutation = replace(original, oracle_text=original.oracle_text.replace("first spell", "second spell"))
        self.assertNotEqual("exact", compile_oracle_card(mutation, **options).status)
        with patch("quorune.compiler.battlefield_cascade_grants.battlefield_cascade_grant_handler",
                   return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(original, **options).status)


from inherited_composition_fixture import InheritedNativeFixture


class FirstControllerCastCascadeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        specs = [
            ("The Heralding Arch", "Enchantment", "{1}", 1, "The first spell you cast each turn has cascade."),
            ("Distant Bluejay", "Instant", "{0}", 0, "Draw a card."),
        ]
        data = {"schema_version": 1, "fixture_kind": "public_exact-list_card_data",
                "source": "Original per-controller ordinary first spell fixtures", "rulings": [],
                "cards": [
            {"oracle_id": f"00000000-0000-4000-8000-{124801 + i:012d}", "name": name, "mana_cost": mana,
             "cmc": value, "type_line": type_line, "oracle_text": oracle_text, "colors": [], "color_identity": [],
             "layout": "normal", "keywords": [], "legalities": {"commander": "legal"}}
            for i, (name, type_line, mana, value, oracle_text) in enumerate(specs)]}
        fixture = folder / "first-controller-cascade.json"
        fixture.write_text(json.dumps(data), encoding="utf-8")
        path = folder / "first-controller-cascade.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original first spell per turn", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _ordinal(self):
        game = self.session(124800)
        game.state.config.semantic_policy = "trusted_only"
        provider = self.add(game.engine, "The Heralding Arch")
        self.add(game.engine, "The Heralding Arch", ref="second-active-arch")
        first, second = [self.add(game.engine, "Distant Bluejay", zone="hand", ref=f"own-bird-{i}") for i in range(2)]
        foreign = self.add(game.engine, "Distant Bluejay", seat="B", zone="hand", ref="foreign-first-bird")
        for card in (provider, first, second, foreign):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        self.cast_for(game, "B", foreign)
        self.assertEqual(0, self.trigger_count(game, foreign))
        self.resolve_top(game)
        self.cast_for(game, "A", first)
        if game.state.pending_decision.kind == "trigger.order":
            packet = game.packet("pilot:A", full=True)["decision"]["ctx"]
            entries = [row["id"] for row in packet["triggers"]]
            self.assertEqual(2, len(entries))
            result = game.act("pilot:A", {"action_id": "order", "triggers": entries})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, self.trigger_count(game, first))
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", second)
        self.assertEqual(0, self.trigger_count(game, second))
        self.resolve_top(game)
        self.replay(game, load=True)

    def test_only_the_original_controllers_first_spell_has_each_current_cascade_instance(self):
        self._ordinal()

    def test_omitting_postpayment_cascade_is_detected_by_real_cast_and_replay(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.semantic_runtime.battlefield_cascade_grants import FIRST_CAST_CASCADE_CAPABILITY

        self._ordinal()
        game = self.session(124805)
        card = self.add(game.engine, "The Heralding Arch")
        original, = game.engine.semantics.programs_for_oracle(card.oracle_id)
        retained = tuple(cap for cap in original.capability_dependencies if cap != FIRST_CAST_CASCADE_CAPABILITY)
        omitted = replace(original, capability_dependencies=retained,
            capability_closure=self.registry.closure(retained, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            omitted, capability_registry=self.registry, profile="commander_review")["strict"])
        with patch("quorune.cascade.first_controller_cast_cascade_specs_after_payment", return_value=()):
            with self.assertRaises(AssertionError):
                self._ordinal()


class OriginalLegendaryHandRevealTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        specs = [
            ("Ancestral Assembly Bell", "Enchantment", "{2}", 2, None, None,
             "Whenever you cast a legendary spell from your hand, exile cards from the top of your library "
             "until you exile a legendary nonland card with lesser mana value. "
             "You may cast that card without paying its mana cost. "
             "Put the rest on the bottom of your library in a random order."),
            ("Amber Roadkeeper", "Legendary Creature — Human", "{3}", 3, "2", "3", ""),
            ("Loose Brass Key", "Artifact", "{0}", 0, None, None, ""),
            ("Waystation Herald // Scatter the Maps", "Legendary Creature — Human // Sorcery", "", 1, None, None, ""),
        ]
        data = {"schema_version": 1, "fixture_kind": "public_exact-list_card_data",
                "source": "Original legendary eligible front and independent legal spell faces", "rulings": [],
                "cards": [
            {"oracle_id": f"00000000-0000-4000-8000-{125601 + i:012d}", "name": name, "mana_cost": mana, "cmc": mana_value,
             "type_line": type_line, "oracle_text": oracle_text, "colors": [], "color_identity": [],
             "power": power, "toughness": toughness, "layout": "normal", "keywords": [], "legalities": {"commander": "legal"}}
            for i, (name, type_line, mana, mana_value, power, toughness, oracle_text) in enumerate(specs)]}
        data["cards"][-1].update(layout="modal_dfc", card_faces=[
            {"name": "Waystation Herald", "mana_cost": "{1}", "type_line": "Legendary Creature — Human",
             "oracle_text": "", "colors": [], "power": "2", "toughness": "2"},
            {"name": "Scatter the Maps", "mana_cost": "{6}", "type_line": "Sorcery", "oracle_text": "Draw a card.",
             "colors": [], "power": None, "toughness": None},
        ])
        fixture = folder / "legendary-exile-prefix.json"
        fixture.write_text(json.dumps(data), encoding="utf-8")
        path = folder / "legendary-exile-prefix.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original legendary hand reveal", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _selection(self):
        game = self.session(125600)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Ancestral Assembly Bell")
        original = self.add(game.engine, "Amber Roadkeeper", zone="hand")
        chosen = self.add(game.engine, "Waystation Herald // Scatter the Maps", zone="library", ref="original-legendary-face")
        skipped = self.add(game.engine, "Loose Brass Key", zone="library", ref="cheap-but-not-legendary")
        for row in (source, original, chosen):
            self.assert_closed(game, row)
        self.prepare(game, mana={"C": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", original)
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("selection.exile_cast", ["A"]), (pending.kind, pending.actors))
        self.assertEqual(("exile", "exile"), (game.state.cards[chosen.object_id].zone, game.state.cards[skipped.object_id].zone))
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]
        self.assertEqual({"Waystation Herald", "Scatter the Maps"}, {row["face"] for row in choices})
        return game, chosen, skipped, choices

    def test_declined_legend_stays_exiled_and_its_higher_value_back_face_can_cast(self):
        for cast in (False, True):
            with self.subTest(cast=cast):
                game, chosen, skipped, choices = self._selection()
                game = self.replay(game, load=True)
                command = {"action_id": "cast" if cast else "decline"}
                if cast:
                    selected, = [row for row in choices if row["face"] == "Scatter the Maps"]
                    command.update(face=selected["face"], cost_option=selected["id"])
                self.assertFalse(game.act("pilot:B", command).ok)
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("stack" if cast else "exile", game.state.cards[chosen.object_id].zone)
                self.assertEqual(skipped.object_id, game.state.players["A"].zones["library"][0])
                self.replay(game, load=True)

    def test_nonlegendary_stop_mutation_changes_the_original_exiled_choice(self):
        from unittest.mock import patch
        from quorune.rules.legendary_hand_reveal import native

        self._selection()
        with patch.object(native, "original_legendary_reveal_candidate",
                          side_effect=lambda types, supers, value, upper: "land" not in types and value < upper):
            with self.assertRaises(AssertionError):
                self._selection()

    def test_legendary_hand_reveal_scope_requires_independent_authority(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime

        specifications = [('Ancestral Assembly Bell', 'casting.resolution.legendary_hand_cast_revealed_prefix')]
        for index, (name, capability) in enumerate(specifications):
            with self.subTest(name=name):
                game = self.session(125890 + index)
                source = self.add(game.engine, name, zone="hand")
                self.assert_closed(game, source)
                program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                            if capability in p.capability_dependencies]
                retained = tuple(c for c in program.capability_dependencies if c != capability)
                without = replace(program, capability_dependencies=retained,
                    capability_closure=self.registry.closure(retained, profile="commander_review").to_dict())
                self.assertFalse(bind_semantic_program_runtime(
                    without, capability_registry=self.registry, profile="commander_review")["strict"])
