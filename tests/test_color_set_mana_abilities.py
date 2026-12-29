from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT, keep_all, make_session, load_fixture_decks
from common import minimal_card_record
from inherited_composition_fixture import InheritedNativeFixture
from quorune.abilities import parse_activated_abilities
from quorune.carddb import CardDatabase, CardRecord
from quorune.color_set_mana_abilities import (
    COLOR_SET_MANA_HANDLER_ID,
    ColorSetActivatedManaAbilitySpec,
    ColorSetManaAbilityError,
    ColorSetRelation,
    ColorSetSelection,
    compile_color_set_activated_mana_ability,
)
from quorune.model import CardInstance
from quorune.oracle_ir import (
    compile_oracle_card,
    generated_programs,
    register_generated_programs,
)
from quorune.mana import extract_mana_modes
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.rules.capabilities import (
    load_default_capability_registry,
)
from quorune.semantic_runtime.color_set_mana_abilities import (
    color_set_mana_specs_from_descriptors,
)
from scripts.build_test_database import build_fixture_database
from common import assert_saved_fixture_replay
from session_fixture_support import teardown_prepared_rules_cls


MOX_TEXT = (
    "{T}: Add one mana of any color among legendary creatures and "
    "planeswalkers you control."
)
BLOOM_TEXT = (
    "{T}: For each color among permanents you control, add one mana of "
    "that color."
)
PLAZA_TEXT = (
    "{T}: Add one mana of any color among legendary permanents you control."
)
GREY_HAVENS_TEXT = (
    "{T}: Add one mana of any color among legendary creature cards in "
    "your graveyard."
)


def record(oracle_text: str, *, name: str = "Mox Amber") -> CardRecord:
    return minimal_card_record(
        oracle_id="7a43bd27-fdd8-41f0-9bc4-92568f3408f1",
        name=name,
        mana_cost="{0}",
        mana_value=0.0,
        type_line="Legendary Artifact",
        oracle_text=oracle_text,
        color_identity=("W", "U", "B", "R", "G"),
        produced_mana=("W", "U", "B", "R", "G"),
        released_at="2018-04-27",
    )


def compiled_spec(text: str = MOX_TEXT) -> ColorSetActivatedManaAbilitySpec:
    parsed = parse_activated_abilities(
        card_name="Typed Color-Set Source",
        oracle_text=text,
    )[0]
    spec = compile_color_set_activated_mana_ability(parsed)
    if spec is None:
        raise AssertionError("Expected color-set mana descriptor")
    return spec


class ColorSetManaModelTests(unittest.TestCase):
    def test_color_set_descriptor_is_immutable_canonical_and_strict(self):
        spec = compiled_spec()
        payload = spec.to_dict()
        payload["mana_cost"]["GENERIC"] = 9
        payload["query"]["types_any"].append("artifact")

        self.assertEqual(0, spec.mana_cost["GENERIC"])
        self.assertEqual(("creature", "planeswalker"), spec.query.types_any)
        self.assertEqual(
            spec,
            ColorSetActivatedManaAbilitySpec.from_dict(spec.to_dict()),
        )

        malformed = spec.to_dict()
        malformed["unknown"] = True
        with self.assertRaises(ColorSetManaAbilityError):
            ColorSetActivatedManaAbilitySpec.from_dict(malformed)
        malformed = spec.to_dict()
        malformed["query"]["controller"] = "A"
        with self.assertRaises(ColorSetManaAbilityError):
            ColorSetActivatedManaAbilitySpec.from_dict(malformed)


class ColorSetManaCompilerTests(unittest.TestCase):
    def test_legacy_parser_does_not_widen_color_set_output(self):
        self.assertEqual((), extract_mana_modes(record(MOX_TEXT)))

    def test_legacy_commander_output_uses_only_supplied_identity(self):
        base = record("{T}: Add one mana of any color in your commander's color identity.")
        for source_colors in (("W",), ()):
            with self.subTest(source_colors=source_colors):
                source = replace(base, color_identity=source_colors, produced_mana=("G",))
                self.assertEqual((), extract_mana_modes(source))
                self.assertEqual((), extract_mana_modes(source, ()))
                for identity in (("U", "R"), ("R", "U")):
                    modes = extract_mana_modes(source, identity)
                    self.assertCountEqual(
                        [
                            {c: n for c, n in mode.bundle.items() if n}
                            for mode in modes
                        ],
                        [{"U": 1}, {"R": 1}],
                    )

    def test_color_set_compiler_lowers_each_closed_template(self):
        cases = {
            MOX_TEXT: (
                ColorSetRelation.CONTROLLER,
                ColorSetSelection.CHOOSE_ONE,
                ("creature", "planeswalker"),
                ("legendary",),
                ("battlefield",),
            ),
            "{T}: Add one mana of any color among legendary permanents you control.": (
                ColorSetRelation.CONTROLLER,
                ColorSetSelection.CHOOSE_ONE,
                (),
                ("legendary",),
                ("battlefield",),
            ),
            BLOOM_TEXT: (
                ColorSetRelation.CONTROLLER,
                ColorSetSelection.ONE_EACH,
                (),
                (),
                ("battlefield",),
            ),
            (
                "{T}: Add one mana of any color among legendary creature "
                "cards in your graveyard."
            ): (
                ColorSetRelation.OWNER,
                ColorSetSelection.CHOOSE_ONE,
                (),
                ("legendary",),
                ("graveyard",),
            ),
        }
        capabilities = load_default_capability_registry()
        for text, expected in cases.items():
            with self.subTest(text=text):
                card = record(text)
                ir = compile_oracle_card(
                    card,
                    capability_registry=capabilities,
                )
                self.assertEqual("exact", ir.status)
                node = ir.faces[0].nodes[0]
                self.assertEqual("activated-mana-color-set-v1", node.template_id)
                self.assertEqual(
                    ("mana.activated.color_set",),
                    node.capability_dependencies,
                )
                self.assertEqual(1, node.span.line)
                self.assertEqual((0, len(text)), (node.span.start, node.span.end))

                class Rulings:
                    @staticmethod
                    def rulings(_record):
                        return ()

                programs = generated_programs(
                    Rulings(),
                    card,
                    trust_level="trusted",
                    capability_registry=capabilities,
                )
                specs = tuple(
                    spec
                    for program in programs
                    for spec in color_set_mana_specs_from_descriptors(
                        program.handlers
                    )
                )
                self.assertEqual(1, len(specs))
                spec = specs[0]
                relation, selection, types_any, supertypes, zones = expected
                self.assertIs(relation, spec.relation)
                self.assertIs(selection, spec.selection)
                self.assertEqual(types_any, spec.query.types_any)
                self.assertEqual(supertypes, spec.query.supertypes_all)
                self.assertEqual(zones, spec.query.zones)
                self.assertEqual(
                    COLOR_SET_MANA_HANDLER_ID,
                    programs[0].handlers[0]["handler_id"],
                )

    def test_color_set_compiler_leaves_unrepresented_variants_residual(self):
        for text in (
            "{T}: Add one mana of any color among monocolored permanents you control.",
            "{T}: Add one mana of each color among monocolored permanents you control.",
            "{T}: Add one mana of any color among cards exiled with this artifact.",
            "{T}: Add one mana of any color among permanents your opponents control.",
            (
                "{T}: Add one mana of any color among legendary creatures "
                "you control if you attacked this turn."
            ),
        ):
            with self.subTest(text=text):
                ir = compile_oracle_card(
                    record(text),
                    capability_registry=load_default_capability_registry(),
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)
                self.assertFalse(any(node.handlers for node in ir.faces[0].nodes))

    def test_color_set_handler_rejects_malformed_descriptors(self):
        spec = compiled_spec()
        malformed = {
            "handler_id": COLOR_SET_MANA_HANDLER_ID,
            "schema_version": 1,
            "event": "activate",
            "ability": spec.to_dict(),
            "extra": True,
        }
        with self.assertRaises(ValueError):
            color_set_mana_specs_from_descriptors((malformed,))

    def test_color_set_mana_runtime_mutants_are_killed(self):
        parsed = parse_activated_abilities(
            card_name="Mox Amber",
            oracle_text=MOX_TEXT,
        )[0]
        exact = compile_color_set_activated_mana_ability(parsed)
        self.assertIsNotNone(exact)
        assert exact is not None
        self.assertEqual(("legendary",), exact.query.supertypes_all)
        self.assertEqual(("creature", "planeswalker"), exact.query.types_any)
        self.assertIs(ColorSetSelection.CHOOSE_ONE, exact.selection)

        for change in (
            {"query": replace(exact.query, supertypes_all=())},
            {"selection": ColorSetSelection.ONE_EACH},
        ):
            with self.subTest(change=change):
                with self.assertRaises(ColorSetManaAbilityError):
                    replace(exact, **change)
        widened = replace(exact, query=replace(exact.query, types_any=()))
        with self.assertRaises(AssertionError):
            self.assertEqual(
                ("creature", "planeswalker"), widened.query.types_any
            )


class ColorSetManaRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "color-set-mana.sqlite3"
        build_fixture_database(
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            database,
        )
        cls.db = CardDatabase(database)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        teardown_prepared_rules_cls(cls, rules_attr="prepared_rules_by_players", cleanup_temporary=True)

    def session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )
        keep_all(session)
        return session

    @staticmethod
    def _card(engine, name: str, *, owner: str | None = None):
        return next(
            card
            for card in engine.state.cards.values()
            if card.is_card_object
            and card.printed_name == name
            and (owner is None or card.owner == owner)
        )

    @staticmethod
    def _prepare_priority(session, source):
        engine = session.engine
        seat = source.controller
        engine.move_card(
            source.object_id,
            "battlefield",
            controller=seat,
            tapped=False,
            log=False,
        )
        source.acquired_control_turn_count = -1
        engine.state.active_player = seat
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
    def _nonzero_modes(engine, seat, source, ability):
        return [
            {key: amount for key, amount in mode.bundle.items() if amount}
            for mode in engine._mana_modes_for_ability(seat, source, ability)
        ]

    def _typed_source(self, session, *, text: str = MOX_TEXT):
        source = self._card(session.engine, "Sol Ring", owner="A")
        self._prepare_priority(session, source)
        return source, compiled_spec(text).to_activated_ability()

    def _install_actual_mox(self, session):
        engine = session.engine
        mox_record = self.db.lookup("Mox Amber")
        register_generated_programs(
            self.db,
            engine.semantics,
            (mox_record,),
            trust_level="provisional",
            capability_registry=load_default_capability_registry(),
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
        )
        source = CardInstance(
            object_id="fixture-mox-amber",
            ref="A-mox-amber",
            oracle_id=mox_record.oracle_id,
            printed_name=mox_record.name,
            owner="A",
            controller="A",
            zone="hand",
            acquired_control_turn_count=-1,
        )
        engine.state.cards[source.object_id] = source
        engine.state.players["A"].zones["hand"].append(source.object_id)
        self._prepare_priority(session, source)
        ability = next(
            row
            for row in engine._activated_abilities(source)
            if row.color_set_mana_output is not None
        )
        return source, ability

    def test_mox_amber_without_qualifying_legendary_adds_no_mana(self):
        session = self.session(10601)
        source, ability = self._typed_source(session)
        engine = session.engine
        player = engine.state.players[source.controller]
        before = dict(player.mana_pool)

        self.assertEqual(
            [{}],
            self._nonzero_modes(engine, source.controller, source, ability),
        )
        with mock.patch.object(engine, "_activated_abilities", return_value=(ability,)):
            result = session.act(
                f"pilot:{source.controller}",
                {"a": "activate", "source": source.ref, "ability": ability.ability_id},
            )

        self.assertTrue(result.ok, result.summary)
        self.assertTrue(source.tapped)
        self.assertEqual(before, dict(player.mana_pool))

    def test_mox_amber_with_only_a_colorless_legendary_adds_no_mana(self):
        session = self.session(10616)
        source, ability = self._typed_source(session)
        engine = session.engine
        legend = next(
            card
            for card in engine.state.cards.values()
            if card.is_card_object
            and card.owner == source.controller
            and card.object_id != source.object_id
        )
        engine.move_card(
            legend.object_id,
            "battlefield",
            controller=source.controller,
            tapped=False,
            log=False,
        )
        original = engine._effective_card_data

        def colorless_legendary(card, *, ignore_face_down=False, **options):
            value = original(card, ignore_face_down=ignore_face_down, **options)
            if getattr(card, "object_id", card) == legend.object_id:
                value = dict(value)
                value["type_line"] = "Legendary Artifact Creature — Construct"
                value["colors"] = ()
            return value

        player = engine.state.players[source.controller]
        before = dict(player.mana_pool)
        with mock.patch.object(
            engine,
            "_effective_card_data",
            side_effect=colorless_legendary,
        ), mock.patch.object(
            engine,
            "_activated_abilities",
            return_value=(ability,),
        ):
            self.assertEqual(
                [{}],
                self._nonzero_modes(
                    engine,
                    source.controller,
                    source,
                    ability,
                ),
            )
            result = session.act(
                f"pilot:{source.controller}",
                {
                    "a": "activate",
                    "source": source.ref,
                    "ability": ability.ability_id,
                },
            )

        self.assertTrue(result.ok, result.summary)
        self.assertTrue(source.tapped)
        self.assertEqual(before, dict(player.mana_pool))

    def test_actual_mox_amber_program_offers_no_colored_mode_without_legendary(self):
        session = self.session(10611)
        engine = session.engine
        source, ability = self._install_actual_mox(session)
        offer = next(
            action
            for action in engine._priority_action_hints("A")["actions"]
            if action.get("source") == source.ref
            and action.get("ability") == ability.ability_id
        )

        self.assertNotIn("choice_schema", offer)
        self.assertEqual([{}], self._nonzero_modes(engine, "A", source, ability))
        self.assertNotIn(
            source.ref,
            {mana_source.ref for mana_source in engine.available_mana_sources("A")},
        )
        before = dict(engine.state.players["A"].mana_pool)
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"a": "activate", "source": source.ref, "ability": ability.ability_id},
        )
        self.assertTrue(source.tapped)
        self.assertEqual(before, dict(engine.state.players["A"].mana_pool))
        undo = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"a": "undo_mana", "source": source.ref},
        )
        self.assertFalse(source.tapped)
        self.assertEqual(before, dict(engine.state.players["A"].mana_pool))

    def test_actual_mox_amber_auto_mana_uses_only_qualifying_colors(self):
        session = self.session(10612)
        engine = session.engine
        source, _ = self._install_actual_mox(session)
        legend = self._card(engine, "Mishra, Eminent One", owner="A")
        engine.move_card(
            legend.object_id,
            "battlefield",
            controller="A",
            tapped=False,
            log=False,
        )
        mana_source = next(
            row
            for row in engine.available_mana_sources("A")
            if row.ref == source.ref
        )
        self.assertEqual(
            [{"U": 1}, {"B": 1}, {"R": 1}],
            [
                {
                    color: amount
                    for color, amount in mode.bundle.items()
                    if amount
                }
                for mode in mana_source.modes
            ],
        )

    def test_actual_mox_offer_and_command_share_current_color_modes(self):
        session = self.session(10615)
        engine = session.engine
        source, ability = self._install_actual_mox(session)
        legend = self._card(engine, "Mishra, Eminent One", owner="A")
        engine.move_card(
            legend.object_id,
            "battlefield",
            controller="A",
            tapped=False,
            log=False,
        )

        offer = next(
            action
            for action in engine._priority_action_hints("A")["actions"]
            if action.get("source") == source.ref
            and action.get("ability") == ability.ability_id
        )
        self.assertEqual(
            [{"U": 1}, {"B": 1}, {"R": 1}],
            [
                option["value"]
                for option in offer["choice_schema"]["mana_output"]["options"]
            ],
        )

        before = engine.state.players["A"].mana_pool["B"]
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "a": "activate",
                "source": source.ref,
                "ability": ability.ability_id,
                "mana_output": {"B": 1},
            },
        )
        self.assertTrue(source.tapped)
        self.assertEqual(before + 1, engine.state.players["A"].mana_pool["B"])

    def test_mox_amber_advertises_only_current_qualifying_colors(self):
        session = self.session(10602)
        source, ability = self._typed_source(session)
        engine = session.engine
        legend = self._card(engine, "Zimone and Dina", owner="B")
        engine.move_card(
            legend.object_id,
            "battlefield",
            controller=source.controller,
            tapped=False,
            log=False,
        )

        self.assertEqual(
            [{"U": 1}, {"B": 1}, {"G": 1}],
            self._nonzero_modes(engine, source.controller, source, ability),
        )
        before = engine.state.players[source.controller].mana_pool["U"]
        with mock.patch.object(engine, "_activated_abilities", return_value=(ability,)):
            result = session.act(
                f"pilot:{source.controller}",
                {
                    "a": "activate",
                    "source": source.ref,
                    "ability": ability.ability_id,
                    "mana_output": {"U": 1},
                },
            )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(
            before + 1,
            engine.state.players[source.controller].mana_pool["U"],
        )

    def test_mox_amber_uses_current_control_and_effective_colors(self):
        session = self.session(10603)
        source, ability = self._typed_source(session)
        engine = session.engine
        legend = self._card(engine, "Zimone and Dina", owner="B")
        engine.move_card(
            legend.object_id,
            "battlefield",
            controller="B",
            tapped=False,
            log=False,
        )
        self.assertEqual([{}], self._nonzero_modes(engine, "A", source, ability))

        legend.controller = "A"
        original = engine._effective_card_data

        def colored_legendary_artifact(card):
            value = original(card)
            if getattr(card, "object_id", card) == source.object_id:
                value = dict(value)
                value["type_line"] = "Legendary Artifact"
                value["colors"] = ("R",)
            return value

        legend.controller = "B"
        with mock.patch.object(
            engine,
            "_effective_card_data",
            side_effect=colored_legendary_artifact,
        ):
            self.assertEqual([{}], self._nonzero_modes(engine, "A", source, ability))
        legend.controller = "A"

        def red_legend(card):
            value = original(card)
            if getattr(card, "object_id", card) == legend.object_id:
                value = dict(value)
                value["colors"] = ("R",)
            return value

        with mock.patch.object(engine, "_effective_card_data", side_effect=red_legend):
            self.assertEqual(
                [{"R": 1}],
                self._nonzero_modes(engine, "A", source, ability),
            )

        def white_planeswalker(card):
            value = original(card)
            if getattr(card, "object_id", card) == legend.object_id:
                value = dict(value)
                value["type_line"] = "Legendary Planeswalker — Test"
                value["colors"] = ("W",)
            return value

        with mock.patch.object(
            engine,
            "_effective_card_data",
            side_effect=white_planeswalker,
        ):
            self.assertEqual(
                [{"W": 1}],
                self._nonzero_modes(engine, "A", source, ability),
            )

        def colorless_legend(card):
            value = original(card)
            if getattr(card, "object_id", card) == legend.object_id:
                value = dict(value)
                value["colors"] = ()
            return value

        with mock.patch.object(
            engine, "_effective_card_data", side_effect=colorless_legend
        ):
            self.assertEqual([{}], self._nonzero_modes(engine, "A", source, ability))

        legend.phased_out = True
        self.assertEqual([{}], self._nonzero_modes(engine, "A", source, ability))

    def test_legendary_permanent_query_includes_noncreature_permanents(self):
        session = self.session(10613)
        source, ability = self._typed_source(session, text=PLAZA_TEXT)
        engine = session.engine
        scepter_record = self.db.lookup("Loki's Scepter")
        scepter = CardInstance(
            object_id="fixture-colored-legendary-artifact",
            ref="A-colored-legendary-artifact",
            oracle_id=scepter_record.oracle_id,
            printed_name=scepter_record.name,
            owner="A",
            controller="A",
            zone="battlefield",
            acquired_control_turn_count=-1,
        )
        engine.state.cards[scepter.object_id] = scepter
        engine.state.players["A"].zones["battlefield"].append(scepter.object_id)

        self.assertEqual(
            [{"R": 1}],
            self._nonzero_modes(engine, "A", source, ability),
        )

    def test_graveyard_query_uses_owner_and_ignores_other_graveyards(self):
        session = self.session(10614)
        source, ability = self._typed_source(session, text=GREY_HAVENS_TEXT)
        engine = session.engine
        own_legend = self._card(engine, "Mishra, Eminent One", owner="A")
        engine.move_card(own_legend.object_id, "graveyard", log=False)
        other_legend = self._card(engine, "Zimone and Dina", owner="B")
        engine.move_card(
            other_legend.object_id,
            "graveyard",
            controller="A",
            log=False,
        )

        self.assertEqual(
            [{"U": 1}, {"B": 1}, {"R": 1}],
            self._nonzero_modes(engine, "A", source, ability),
        )

    def test_bloom_tender_adds_one_of_each_current_permanent_color(self):
        session = self.session(10604)
        source, ability = self._typed_source(session, text=BLOOM_TEXT)
        engine = session.engine
        legend = self._card(engine, "Zimone and Dina", owner="B")
        engine.move_card(
            legend.object_id,
            "battlefield",
            controller="A",
            tapped=False,
            log=False,
        )
        self.assertEqual(
            [{"U": 1, "B": 1, "G": 1}],
            self._nonzero_modes(engine, "A", source, ability),
        )

    def test_invalid_color_set_choice_rolls_back(self):
        session = self.session(10605)
        source, ability = self._typed_source(session)
        engine = session.engine
        legend = self._card(engine, "Zimone and Dina", owner="B")
        engine.move_card(legend.object_id, "battlefield", controller="A", log=False)
        before_pool = dict(engine.state.players["A"].mana_pool)
        before_events = len(engine.state.events)

        with mock.patch.object(engine, "_activated_abilities", return_value=(ability,)):
            result = session.act(
                "pilot:A",
                {
                    "a": "activate",
                    "source": source.ref,
                    "ability": ability.ability_id,
                    "mana_output": {"R": 1},
                },
            )

        self.assertFalse(result.ok)
        self.assertFalse(session.state.cards[source.object_id].tapped)
        self.assertEqual(before_pool, dict(session.state.players["A"].mana_pool))
        self.assertEqual(before_events, len(session.state.events))

    def test_changed_runtime_oracle_does_not_override_pinned_descriptor(self):
        session = self.session(10606)
        engine = session.engine
        bloom = self._card(engine, "Bloom Tender", owner="B")
        self._prepare_priority(session, bloom)
        expected = engine._activated_abilities(bloom)
        changed = dict(engine._effective_card_data(bloom))
        changed["executable_oracle_text"] = "{T}: Add one mana of any color."

        with mock.patch.object(engine, "_effective_card_data", return_value=changed):
            abilities = engine._activated_abilities(bloom)

        self.assertEqual(expected, abilities)
        self.assertTrue(any(ability.color_set_mana_output for ability in abilities))

    def test_color_set_mana_respects_haste_cost_dependency(self):
        session = self.session(10607)
        engine = session.engine
        creature = self._card(engine, "Elves of Deep Shadow", owner="B")
        engine.move_card(
            creature.object_id,
            "battlefield",
            controller=creature.owner,
            tapped=False,
            log=False,
        )
        ability = compiled_spec(BLOOM_TEXT).to_activated_ability()
        self.assertEqual(
            ("unavailable", "summoning_sickness"),
            engine._ability_availability(creature.owner, creature, ability),
        )
        creature.temporary_keywords.append("haste")
        self.assertEqual(
            ("payable", None),
            engine._ability_availability(creature.owner, creature, ability),
        )

    def test_color_set_mana_is_controller_scoped_in_four_player_game(self):
        session = self.session(10608, players=4)
        source, ability = self._typed_source(session)
        engine = session.engine
        own_legend = self._card(engine, "Zimone and Dina", owner="B")
        engine.move_card(own_legend.object_id, "battlefield", controller="A", log=False)
        opposing_legend = self._card(engine, "Zimone and Dina", owner="D")
        engine.move_card(
            opposing_legend.object_id,
            "battlefield",
            controller="D",
            log=False,
        )

        self.assertEqual(
            [{"U": 1}, {"B": 1}, {"G": 1}],
            self._nonzero_modes(engine, "A", source, ability),
        )

    def test_color_set_mana_projection_exposes_no_hidden_cards(self):
        session = self.session(10609, players=4)
        source, ability = self._typed_source(session)
        engine = session.engine
        hidden = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "D" and card.zone == "hand"
        )
        original = engine._effective_card_data

        def public_only(card, **options):
            if getattr(card, "object_id", card) == hidden.object_id:
                raise AssertionError("Color-set query inspected an opposing hand")
            return original(card, **options)

        with mock.patch.object(
            engine, "_activated_abilities", return_value=(ability,)
        ), mock.patch.object(
            engine, "_effective_card_data", side_effect=public_only
        ):
            packet = json.dumps(session.packet("pilot:A", full=True), sort_keys=True)
        self.assertNotIn(hidden.object_id, packet)
        self.assertIn(source.ref, packet)

    def test_color_set_mana_activation_replays_exactly(self):
        session = self.session(10610)
        engine = session.engine
        bloom = self._card(engine, "Bloom Tender", owner="B")
        self._prepare_priority(session, bloom)
        ability = next(
            row
            for row in engine._activated_abilities(bloom)
            if row.color_set_mana_output is not None
        )
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()

        result = scenario.accepted_action(self, session.act,
            f"pilot:{bloom.controller}",
            {"a": "activate", "source": bloom.ref, "ability": ability.ability_id},
        )

        replay = assert_saved_fixture_replay(self, session, "color-set-mana-replay")




class PublicColorChoiceManaTests(InheritedNativeFixture, unittest.TestCase):
    """CR 106.1, 605.2 and 605.3b. Choose one present color, resolve immediately."""

    @classmethod
    def setUpClass(cls):
        from native_database_fixture import finish_bound_native_database

        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        path = root / "public-colors.sqlite3"
        fixture = root / "public-colors.json"
        crater_id = "ebddf68c-1b22-4313-83e1-13a5c1aec19e"
        stone_id = "4c702b96-3288-435d-9154-5b7454419896"
        shared = {
            "colors": [], "color_identity": [], "keywords": [], "produced_mana": ["B", "G", "R", "U", "W"],
            "layout": "normal", "power": None, "toughness": None, "loyalty": None, "defense": None, "faces": [],
        }
        legalities = {
            "alchemy": "not_legal", "commander": "legal", "duel": "legal", "future": "not_legal",
            "legacy": "legal", "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "not_legal",
            "paupercommander": "not_legal", "penny": "legal", "standard": "not_legal",
            "standardbrawl": "not_legal", "tlr": "legal", "vintage": "legal",
        }
        payload = {
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [
                {
                    **shared, "oracle_id": crater_id, "name": "Meteor Crater", "type_line": "Land",
                    "mana_cost": "", "cmc": 0.0, "released_at": "2001-02-05",
                    "oracle_text": "{T}: Choose a color of a permanent you control. Add one mana of that color.",
                    "legalities": {
                        **legalities, "brawl": "legal", "competitivebrawl": "legal", "gladiator": "legal",
                        "historic": "legal", "modern": "not_legal", "pioneer": "not_legal",
                        "predh": "legal", "premodern": "legal", "timeless": "legal",
                    },
                },
                {
                    **shared, "oracle_id": stone_id, "name": "Corrupted Grafstone", "type_line": "Artifact",
                    "mana_cost": "{2}", "cmc": 2.0, "released_at": "2016-04-08",
                    "oracle_text": "This artifact enters tapped.\n"
                                   "{T}: Choose a color of a card in your graveyard. Add one mana of that color.",
                    "legalities": {
                        **legalities, "brawl": "not_legal", "competitivebrawl": "not_legal", "gladiator": "not_legal",
                        "historic": "not_legal", "modern": "legal", "pioneer": "legal",
                        "predh": "not_legal", "premodern": "not_legal", "timeless": "not_legal",
                    },
                },
            ],
            "rulings": [
                {
                    "oracle_id": crater_id, "published_at": "2004-10-04", "source": "wotc",
                    "comment": "You can’t choose “colorless”. You have to choose one of the five colors.",
                },
                {
                    "oracle_id": stone_id, "published_at": "2016-04-08", "source": "wotc",
                    "comment": "Colorless cards have no color, so you can't add {C} this way.",
                },
                {
                    "oracle_id": stone_id, "published_at": "2016-04-08", "source": "wotc",
                    "comment": "Players can't respond to mana abilities, so no player can take any action to stop you "
                               "from getting the color of mana you expect to produce once you announce the ability.",
                },
            ],
        }
        fixture.write_text(json.dumps(payload), encoding="utf-8")
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        finish_bound_native_database(cls, path, deck_name="Public color choices")

    def test_public_color_query_templates_require_trusted_color_set_mana(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.object_predicate import ObjectQuerySpec
        from quorune.preflight import semantic_preflight

        for name, relation, zone, line in (
            ("Meteor Crater", ColorSetRelation.CONTROLLER, "battlefield", 1),
            ("Corrupted Grafstone", ColorSetRelation.OWNER, "graveyard", 2),
        ):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = self.assert_shared_capability_required(card.oracle_id, "mana.activated.color_set")
                self.assertEqual((), ir.material_residuals)
                node, = (n for n in ir.faces[0].nodes if n.template_id == "activated-mana-color-set-v1")
                self.assertEqual((line, card.oracle_text.index("{T}"), len(card.oracle_text)),
                                 (node.span.line, node.span.start, node.span.end))
                spec, = color_set_mana_specs_from_descriptors(node.handlers)
                self.assertIs(relation, spec.relation)
                self.assertIs(ColorSetSelection.CHOOSE_ONE, spec.selection)
                self.assertEqual(ObjectQuerySpec(zones=(zone,), known_to_actor=True), spec.query)
                with self.assertRaises(ColorSetManaAbilityError):
                    replace(spec, query=replace(spec.query, commander=True))
                row, = semantic_preflight(self.db, DeckDefinition(name, [DeckEntry(name)], []))["cards"]
                self.assertEqual("fully_playable", row["status"], row["unresolved"])
                self.assertTrue(row["card_program_strict_capability_ready"])

    def test_unrepresented_color_sources_and_amounts_stay_residual(self):
        for text in (
            "{T}: Choose a color of a permanent an opponent controls. Add one mana of that color.",
            "{T}: Choose a color of a card in your hand. Add one mana of that color.",
            "{T}: Choose a color of a card in your graveyard. Add two mana of that color.",
        ):
            with self.subTest(text=text):
                ir = compile_oracle_card(record(text), capability_registry=self.registry)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)
                self.assertFalse(any(node.handlers for node in ir.faces[0].nodes))

    def _activate(self, game, source_id, colors, chosen):
        source = game.state.cards[source_id]
        ability, = (a for a in game.engine._activated_abilities(source) if a.color_set_mana_output is not None)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row.get("source") == source.ref and row.get("ability") == ability.ability_id)
        expected = [{color: 1} for color in colors]
        if colors:
            options = offer["choice_schema"]["mana_output"]["options"]
            self.assertEqual(expected, [option["value"] for option in options])
        else:
            self.assertNotIn("choice_schema", offer)
        self.assertCountEqual(expected, [
            {color: amount for color, amount in mode.bundle.items() if amount}
            for mana_source in game.engine.available_mana_sources("A") if mana_source.ref == source.ref
            for mode in mana_source.modes
        ])
        command = {"a": "activate", "source": source.ref, "ability": ability.ability_id}
        before = authoritative_state_hash(game.state)
        illegal = [{color: 1} for color in "WUBRGC" if color not in colors]
        if colors:
            illegal.append(dict.fromkeys(colors, 1))
            command["mana_output"] = {chosen: 1}
        for output in illegal:
            scenario.rejected_action(self, game.act, "pilot:A", {**command, "mana_output": output})
            self.assertEqual(before, authoritative_state_hash(game.state))
        scenario.rejected_action(self, game.act, "pilot:B", command)
        self.assertEqual(before, authoritative_state_hash(game.state))
        pool = dict(game.state.players["A"].mana_pool)
        if chosen:
            pool[chosen] += 1
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertTrue(game.state.cards[source_id].tapped)
        self.assertEqual(pool, game.state.players["A"].mana_pool)
        self.assertFalse(game.state.stack)
        self.assertEqual("A", game.state.priority_player)

    def test_current_control_and_effective_colors_are_distinct_from_graveyard_colors(self):
        from quorune.continuous_effect_model import ContinuousOperation, Layer
        from quorune.continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect

        game = self.session(6053101)
        crater = self.add(game.engine, "Meteor Crater", zone="hand")
        stone = self.add(game.engine, "Corrupted Grafstone")
        hidden = self.add(game.engine, "Unsummon", zone="hand", ref="private-color-card")
        borrowed = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand")
        game.engine.move_card(borrowed.object_id, "battlefield", controller="A", log=False)
        create_resolution_continuous_effect(
            game.engine, source=ResolutionEffectSource("paint"), targets=(game.state.cards[borrowed.object_id],),
            layer=Layer.COLOR, sublayer="5", operations=(ContinuousOperation("set_colors", ("U", "R")),),
        )
        self.add(game.engine, "Generic Bound Body", seat="C")
        self.add(game.engine, "Generic Bound Growth", seat="D", zone="graveyard")
        self.add(game.engine, "Murder", zone="graveyard")
        self.add(game.engine, "Disenchant", zone="graveyard")
        scenario.prepare_checkpoint(self, game, crater, stone)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + crater.ref})
        self._activate(game, crater.object_id, "UR", "R")
        self._activate(game, stone.object_id, "WB", "B")
        loaded = self.replay(game, load=True)
        for seat in "BCD":
            self.assertNotIn(hidden.ref, json.dumps(loaded.packet("pilot:" + seat, full=True)))

    def test_colorless_objects_allow_tapping_but_supply_no_mana(self):
        game = self.session(6053102)
        crater = self.add(game.engine, "Meteor Crater")
        stone = self.add(game.engine, "Corrupted Grafstone")
        self.add(game.engine, "Generic Bound Mentor", zone="graveyard")
        self.add(game.engine, "Grizzly Bears", seat="B")
        self.add(game.engine, "Murder", seat="B", zone="graveyard")
        self.add(game.engine, "Unsummon", zone="hand")
        scenario.prepare_checkpoint(self, game, crater, stone)
        for source in (crater, stone):
            self._activate(game, source.object_id, "", None)
        self.replay(game, load=True)

    def test_cast_artifact_enters_tapped_even_with_a_color_available(self):
        game = self.session(6053103)
        stone = self.add(game.engine, "Corrupted Grafstone", zone="hand")
        lands = [self.add(game.engine, name) for name in ("Forest", "Generic Bound Plains")]
        self.add(game.engine, "Murder", zone="graveyard")
        scenario.prepare_checkpoint(self, game, stone)
        self.cast(game, "A", stone)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        self.assertTrue(all(game.state.cards[land.object_id].tapped for land in lands))
        source = game.state.cards[stone.object_id]
        self.assertEqual("battlefield", source.zone)
        self.assertTrue(source.tapped)
        ability, = game.engine._activated_abilities(source)
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:A", {
            "a": "activate", "source": source.ref, "ability": ability.ability_id, "mana_output": {"B": 1},
        })
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.replay(game, load=True)


class CommanderIdentityManaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "commander-identity.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/precons-wave1-cards.json",
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/commander-identity-mana-cards.json",
            ROOT / "tests/fixtures/tap-for-mana-production-multipliers-cards.json",
            ROOT / "tests/fixtures/attached-characteristic-closure-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Commander identity mana", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def _activation(self, game, source):
        ability = next(row for row in game.engine._activated_abilities(source)
                       if row.color_set_mana_output is not None)
        self.assertTrue(ability.color_set_mana_output.uses_commander_identity)
        actions = game.packet("pilot:" + source.controller, full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row.get("source") == source.ref
                     and row.get("ability") == ability.ability_id)
        return offer, {"a": "activate", "source": source.ref, "ability": ability.ability_id}

    def test_commander_identity_descriptor_requires_its_own_source_authority(self):
        from quorune.color_set_mana_abilities import (
            COMMANDER_IDENTITY_MANA_HANDLER_ID, color_set_mana_handler_descriptor,
        )
        from quorune.semantic_runtime.color_set_mana_abilities import ColorSetActivatedManaAbilityHandler
        from quorune.semantic_runtime.context import SemanticNodeError

        spec = compiled_spec("{T}: Add one mana of any color in your commander's color identity.")
        descriptor = color_set_mana_handler_descriptor(spec)
        self.assertIsNone(spec.query)
        self.assertEqual(COMMANDER_IDENTITY_MANA_HANDLER_ID, descriptor["handler_id"])
        self.assertEqual(spec, ColorSetActivatedManaAbilityHandler(handler_id=descriptor["handler_id"]).validate(descriptor))
        with self.assertRaises(SemanticNodeError):
            ColorSetActivatedManaAbilityHandler().validate({**descriptor, "handler_id": COLOR_SET_MANA_HANDLER_ID})
        for updates in ({"query": compiled_spec().query.to_dict()}, {"tap_source": False}, {"selection": "one_each"}):
            with self.subTest(updates=updates), self.assertRaises(ColorSetManaAbilityError):
                ColorSetActivatedManaAbilitySpec.from_dict({**spec.to_dict(), **updates})
        from types import SimpleNamespace
        from quorune.mana_ability_runtime import _color_set_mana_modes

        identity = mock.Mock(side_effect=lambda seat: {"U", "G"} if seat == "B" else {"W"})
        host = SimpleNamespace(_commander_identity=identity)
        source = SimpleNamespace(ref="commander-identity-mana-source")

        def verify_modes():
            modes = _color_set_mana_modes(host, "B", source, spec.to_activated_ability())
            actual = {color for mode in modes for color, amount in mode.bundle.items() if amount}
            self.assertEqual({"U", "G"}, actual)

        verify_modes()
        identity.assert_called_once_with("B")
        with mock.patch.object(host, "_commander_identity", return_value={"W"}):
            with self.assertRaises(AssertionError):
                verify_modes()

    def test_actual_commander_mana_offer_uses_partner_union_and_replays(self):
        from quorune.record import authoritative_state_hash

        game = self._paired_session(63211801)
        tower = self.add(game.engine, "Command Tower")
        signet = self.add(game.engine, "Arcane Signet")
        hidden = self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand", ref="identity-private")
        scenario.prepare_checkpoint(self, game, tower, signet)
        offer, command = self._activation(game, tower)
        modes = [option["value"] for option in offer["choice_schema"]["mana_output"]["options"]]
        self.assertEqual([{"U": 1}, {"B": 1}, {"R": 1}, {"G": 1}], modes)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {**command, "mana_output": {"U": 1}}).ok)
        self.assertFalse(game.act("pilot:A", {**command, "mana_output": {"W": 1}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        outcome = scenario.accepted_action(self, game.act, "pilot:A", {**command, "mana_output": {"G": 1}})
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertTrue(game.state.cards[tower.object_id].tapped)
        for seat in "ABC":
            self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_actual_colorless_identity_taps_without_mana_and_preserves_sphere_draw(self):
        game = self._identity_session(63211802, ["Ulamog, the Ceaseless Hunger"])
        sphere = self.add(game.engine, "Commander's Sphere")
        scenario.prepare_checkpoint(self, game, sphere)
        before = dict(game.state.players["A"].mana_pool)
        _, command = self._activation(game, sphere)
        accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(before, game.state.players["A"].mana_pool)
        self.assertTrue(game.state.cards[sphere.object_id].tapped)
        hand_size = len(game.state.players["A"].zones["hand"])
        other = next(ability for ability in game.engine._activated_abilities(game.state.cards[sphere.object_id])
                    if ability.sacrifice_source)
        outcome = game.act("pilot:A", {"a": "activate", "source": sphere.ref, "ability": other.ability_id})
        self.assertTrue(outcome.ok, outcome.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[sphere.object_id].zone)
        self.assertEqual(hand_size + 1, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)


    def _paired_session(self, seed):
        return self._identity_session(seed, ["Thrasios, Triton Hero", "Vial Smasher the Fierce"])

    def _identity_session(self, seed, pair):
        from quorune.deck import DeckDefinition, DeckEntry

        deck = DeckDefinition("Path partner witness",
            [*(DeckEntry(name, 1, "commander") for name in pair), DeckEntry("Island", 30)], pair)
        with mock.patch.object(self, "deck", deck):
            return self.session(seed)

    def _path_tap(self, game, path, color=None):
        _, command = self._activation(game, path)
        if color is not None:
            command["mana_output"] = {color: 1}
        outcome = scenario.accepted_action(self, game.act, f"pilot:{path.controller}", command)

    def _resolve_path_scry(self, game, *, reload=False):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.choice", decision.kind)
        self.assertEqual(["A"], decision.actors)
        schema = decision.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        self.assertEqual("ordered_partition", schema["shape"])
        card_ref, = schema["legal_refs"]
        self.assertIn(card_ref, json.dumps(game.packet("pilot:A", full=True)))
        for seat in "BCD":
            self.assertNotIn(card_ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
        if reload:
            game = self.replay(game, load=True)
        command = {"action_id": "choose", "cards": {"top": [], "bottom": [card_ref]}}
        self.assertFalse(game.act("pilot:B", command).ok)
        accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
        library = game.state.players["A"].zones["library"]
        self.assertEqual(card_ref, game.state.cards[library[0]].ref)
        return game

    def _commander_spend_game(self, *, prior=0, wrong_spell=False, from_hand=False):
        from quorune.record import authoritative_state_hash

        game = self._paired_session(818520 + prior + 10 * wrong_spell)
        land = self.add(game.engine, "Study Hall")
        self.assert_closed(game, land)
        commander = next(card for card in game.state.cards.values() if card.owner == "A"
                         and card.is_commander and card.printed_name == "Thrasios, Triton Hero")
        partner = next(card for card in game.state.cards.values() if card.owner == "A"
                       and card.is_commander and card.object_id != commander.object_id)
        game.state.players["A"].commander_casts[partner.oracle_id] = 4
        if from_hand:
            from quorune.replacement.ordering import ReplacementChoiceRequired

            with self.assertRaises(ReplacementChoiceRequired) as pending:
                game.engine.move_card(commander.object_id, "hand")
            redirect, = pending.exception.pending.choice.options
            game.engine.move_card(commander.object_id, "hand", replacement_selections=[f"decline:{redirect}"])
            commander = game.state.cards[commander.object_id]
        if prior:
            game.state.players["A"].commander_casts[commander.oracle_id] = prior
        spell = self.add(game.engine, "Merfolk of the Pearl Trident", zone="hand") if wrong_spell else commander
        self.prepare(game, mana={"C": 1 if from_hand else 1 + 2 * prior, "G": int(not wrong_spell)})
        self.checkpoint(game)
        ability = next(row for row in game.engine._activated_abilities(land)
                       if row.color_set_mana_output is not None)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row["id"] == f"activate:{land.ref}:{ability.ability_id}")
        self.assertEqual([{color: 1} for color in "WUBRG"],
                         [row["value"] for row in offer["choice_schema"]["mana_output"]["options"]])
        command = {"action_id": offer["id"], "pay": "manual", "payment": {"C": 1}, "mana_output": {"U": 1}}
        before = authoritative_state_hash(game.state)
        for actor, invalid in (("B", command), ("A", {**command, "mana_output": {"C": 1}}),
                               ("A", {**command, "payment": {"C": 2}})):
            self.assertFalse(game.act(f"pilot:{actor}", invalid).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertFalse(game.state.stack)
        self.cast_for(game, "A", spell)
        return game

    def test_commander_spend_scry_history(self):
        game = self._commander_spend_game(prior=1)
        self.assertEqual(["spell", "triggered_ability"], [item.kind for item in game.state.stack])
        decision = self.resolve(game)
        self.assertEqual(["A"], decision.actors)
        refs = decision.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertEqual(2, len(refs))
        for seat in "BCD":
            packet = json.dumps(game.packet(f"pilot:{seat}", full=True))
            for ref in refs:
                self.assertNotIn(ref, packet)
        game = self.replay(game, load=True)
        accepted = game.act("pilot:A", {"action_id": "choose", "cards": {"top": refs[:1], "bottom": refs[1:]}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_commander_spend_scry_wrong_spell(self):
        game = self._commander_spend_game(wrong_spell=True)
        self.assertEqual(["spell"], [item.kind for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_commander_spend_scry_replay(self):
        game = self._commander_spend_game()
        self.assertEqual(["spell", "triggered_ability"], [item.kind for item in game.state.stack])
        game = self._resolve_path_scry(game, reload=True)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_commander_spend_scry_from_hand(self):
        for prior in (0, 1):
            with self.subTest(prior=prior):
                game = self._commander_spend_game(prior=prior, from_hand=True)
                self.assertEqual(["spell", "triggered_ability"], [item.kind for item in game.state.stack])
                if prior:
                    game = self._resolve_path_scry(game, reload=True)
                else:
                    self.resolve_top(game)
                    self.assertEqual(["spell"], [item.kind for item in game.state.stack])
                self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)

    def test_commander_spend_count_parity(self):
        from quorune.native_rules import native

        for producer, owner, designated, paid, expected in (
            ("A", "A", True, 2, 2), ("A", "A", True, 0, 0), ("B", "A", True, 1, 0),
            ("A", "B", True, 1, 0), ("A", "A", False, 1, 0),
        ):
            self.assertEqual(expected, native.commander_spend_scry(producer, "A", owner, designated, paid))

    def test_commander_spend_scry_mutation(self):
        from quorune.native_rules import native

        with mock.patch.object(native, "commander_spend_scry", return_value=0):
            with self.assertRaisesRegex(AssertionError, "triggered_ability"):
                self.test_commander_spend_scry_history()

    def test_commander_spend_scry_withdrawal(self):
        from quorune.mana_spend_rules import COMMANDER_SPEND_SCRY_CAPABILITY
        from capability_evidence_support import build_verified_capability_registry

        original = self.db.lookup("Study Hall", fuzzy=False)
        profile = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        compiled = compile_oracle_card(original, **profile)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        for old, new in (("{1}", "{2}"), ("your commander", "a creature"), ("scry X", "scry 1")):
            changed = replace(original, oracle_text=original.oracle_text.replace(old, new))
            self.assertTrue(compile_oracle_card(changed, **profile).material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == COMMANDER_SPEND_SCRY_CAPABILITY).update(
            status="blocked", blockers=["Commander spend Scry withdrawal"])
        withdrawn = build_verified_capability_registry(raw)
        result = compile_oracle_card(original, capability_registry=withdrawn, capability_profile="commander_review")
        self.assertTrue(result.faces[0].nodes[0].exact)
        self.assertTrue(any(f"status:{COMMANDER_SPEND_SCRY_CAPABILITY}:blocked" in blocker
                            for residual in result.material_residuals for blocker in residual.blockers))

    def test_path_scry_closes_only_the_printed_rider_with_trusted_dependencies(self):
        from quorune.color_set_mana_abilities import (
            COMMANDER_IDENTITY_MANA_HANDLER_ID, COMMANDER_TYPE_SCRY_MANA_HANDLER_ID,
        )
        from quorune.mana_spend_rules import COMMANDER_TYPE_SCRY_CAPABILITY
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.semantic_runtime.color_set_mana_abilities import ColorSetActivatedManaAbilityHandler
        from quorune.semantic_runtime.context import SemanticNodeError

        original = self.db.lookup("Path of Ancestry", fuzzy=False)
        compiled = compile_oracle_card(original, capability_registry=self.registry,
                                       capability_profile="commander_review")
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        handler, = (handler for face in compiled.faces for node in face.nodes for handler in node.handlers
                    if handler["handler_id"] == COMMANDER_TYPE_SCRY_MANA_HANDLER_ID)
        self.assertIs(handler["ability"]["commander_type_scry"], True)
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        ready = semantic_preflight(self.db, DeckDefinition("Path admission", [DeckEntry(original.name)], []))
        row, = ready["cards"]
        self.assertEqual("fully_playable", row["status"], row["unresolved"])
        self.assertTrue(row["card_program_strict_capability_ready"])
        ordinary = ColorSetActivatedManaAbilityHandler(handler_id=COMMANDER_IDENTITY_MANA_HANDLER_ID)
        with self.assertRaises(SemanticNodeError):
            ordinary.validate({**handler, "handler_id": COMMANDER_IDENTITY_MANA_HANDLER_ID})
        invalid = compiled_spec().to_dict()
        with self.assertRaises(ColorSetManaAbilityError):
            ColorSetActivatedManaAbilitySpec.from_dict({**invalid, "commander_type_scry": True})
        for changed in ("scry 2.", "draw a card.", "scry 1. Draw a card."):
            with self.subTest(changed=changed):
                raw = original.oracle_text.replace("scry 1.", changed, 1)
                card = replace(original, oracle_text=raw, faces=tuple(
                    {**face, "oracle_text": face["oracle_text"].replace("scry 1.", changed, 1)}
                    for face in original.faces))
                self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=self.registry,
                    capability_profile="commander_review").status)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == COMMANDER_TYPE_SCRY_CAPABILITY).update(
            status="blocked", blockers=["Commander Scry withdrawal witness"])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified("0" * 64)
        self.assertNotEqual("exact", compile_oracle_card(original, capability_registry=withdrawn,
            capability_profile="commander_review").status)
        control = self.db.lookup("Command Tower", fuzzy=False)
        self.assertEqual("exact", compile_oracle_card(control, capability_registry=withdrawn,
            capability_profile="commander_review").status)

    def test_actual_path_enters_tapped_and_colorless_or_absent_commanders_produce_nothing(self):
        from quorune.mana_provenance import mana_provenance_lots

        game = self.session(63212901)
        path = self.add(game.engine, "Path of Ancestry", zone="hand")
        scenario.prepare_checkpoint(self, game, path)
        entered = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": f"play-land:{path.ref}"})
        self.assertTrue(game.state.cards[path.object_id].tapped)
        self.replay(game, load=True)
        for names in ((), ("Ulamog, the Ceaseless Hunger",)):
            with self.subTest(names=names):
                game = self._identity_session(63212902 + len(names), list(names))
                path = self.add(game.engine, "Path of Ancestry")
                scenario.prepare_checkpoint(self, game, path)
                self._path_tap(game, path)
                self.assertTrue(game.state.cards[path.object_id].tapped)
                self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                self.assertFalse(mana_provenance_lots(game.state.players["A"]))
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

    def test_actual_path_compares_both_current_commanders_across_zones(self):
        from quorune.replacement.ordering import ReplacementChoiceRequired

        for index, name, color in ((0, "Merfolk of the Pearl Trident", "U"),
                                   (1, "Putrid Goblin", "B")):
            with self.subTest(card=name):
                game = self._paired_session(63212905 + index)
                path = self.add(game.engine, "Path of Ancestry")
                spell = self.add(game.engine, name, zone="hand")
                commander_id = game.state.commander_oracle_ids["A"][index]
                commander = next(card for card in game.state.cards.values()
                                 if card.owner == "A" and card.oracle_id == commander_id and card.is_commander)
                with self.assertRaises(ReplacementChoiceRequired) as replacement:
                    game.engine.move_card(commander.object_id, "hand")
                redirect, = replacement.exception.pending.choice.options
                game.engine.move_card(commander.object_id, "hand",
                    replacement_selections=[f"decline:{redirect}"])
                self.assertEqual("hand", game.state.cards[commander.object_id].zone)
                scenario.prepare_checkpoint(self, game, path, spell, mana={"C": index})
                offer, _ = self._activation(game, path)
                self.assertEqual([{"U": 1}, {"B": 1}, {"R": 1}, {"G": 1}],
                                 [option["value"] for option in offer["choice_schema"]["mana_output"]["options"]])
                self._path_tap(game, path, color)
                self.cast_for(game, "A", spell)
                self.assertEqual(["spell", "triggered_ability"], [item.kind for item in game.state.stack])
                game = self._resolve_path_scry(game, reload=True)
                self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)

    def test_actual_doubled_path_auto_payment_gives_two_separate_private_scry_actions(self):
        game = self._paired_session(63212907)
        deck_owner = self.add(game.engine, "Path of Ancestry", seat="B")
        game.state.players["B"].zones["battlefield"].remove(deck_owner.object_id)
        game.state.players["A"].zones["battlefield"].append(deck_owner.object_id)
        deck_owner.controller = "A"
        spell = self.add(game.engine, "Putrid Goblin", zone="hand")
        amplifier = self.add(game.engine, "Mana Reflection")
        for card in (deck_owner, spell, amplifier):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game)
        self.cast_for(game, "A", spell)
        self.assertTrue(game.state.cards[deck_owner.object_id].tapped)
        decision = game.state.pending_decision
        self.assertEqual("trigger.order", decision.kind)
        refs = [row["id"] for row in decision.payload_by_actor["A"]["triggers"]]
        self.assertEqual(2, len(refs))
        self.assertEqual(2, len(set(refs)))
        ordered = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": refs})
        self.assertEqual([deck_owner.object_id] * 2,
                         [item.source_object_id for item in game.state.stack if item.kind == "triggered_ability"])
        game = self._resolve_path_scry(game, reload=True)
        game = self._resolve_path_scry(game)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_actual_path_uses_cast_time_types_and_mana_spent_on_an_ability_cannot_trigger(self):
        for index, variant in enumerate(("unrelated", "matching", "spent on equip")):
            with self.subTest(variant=variant):
                game = self._paired_session(63212908 + index)
                path = self.add(game.engine, "Path of Ancestry")
                equipment = self.add(game.engine, "Runed Stalactite")
                bears = self.add(game.engine, "Grizzly Bears", zone="hand")
                commander = next(card for card in game.state.cards.values()
                                 if card.owner == "A" and card.printed_name == "Thrasios, Triton Hero" and card.is_commander)
                game.engine.move_card(commander.object_id, "battlefield")
                for card in (path, equipment, bears):
                    self.assert_closed(game, card)
                scenario.prepare_checkpoint(self, game, mana={"C": 2, "G": 1})
                self._path_tap(game, path, "G")
                if variant != "unrelated":
                    equip = next(ability for ability in game.engine._activated_abilities(equipment)
                                 if not ability.mana_ability)
                    payment = {"C": 1, "G": 1} if variant == "spent on equip" else {"C": 2}
                    result = scenario.accepted_action(self, game.act, "pilot:A", {
                        "a": "activate", "source": equipment.ref, "ability": equip.ability_id,
                        "targets": [commander.ref], "pay": "manual", "payment": payment,
                    })
                    self.assertEqual(1, len(game.state.stack))
                    self.assertIsNone(self.resolve(game))
                self.cast_for(game, "A", bears)
                if variant == "matching":
                    game = self._resolve_path_scry(game)
                self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)

    def test_actual_path_spent_mana_keeps_its_departed_source_incarnation(self):
        game = self._paired_session(63212914)
        path = self.add(game.engine, "Path of Ancestry")
        merfolk = self.add(game.engine, "Merfolk of the Pearl Trident", zone="hand")
        bounce = self.add(game.engine, "Boomerang", seat="B", zone="hand")
        for card in (path, merfolk, bounce):
            self.assert_closed(game, card)
        game.state.players["B"].mana_pool["U"] = 2
        scenario.prepare_checkpoint(self, game)
        original_source = path.logical_object_id
        self._path_tap(game, path, "U")
        self.priority(game, "B")
        self.cast(game, "B", bounce, [path.ref])
        self.assertIsNone(self.resolve(game))
        departed = game.state.cards[path.object_id]
        self.assertEqual("hand", departed.zone)
        self.assertNotEqual(original_source, departed.logical_object_id)
        self.cast_for(game, "A", merfolk)
        trigger, = (item for item in game.state.stack if item.kind == "triggered_ability")
        self.assertEqual(path.object_id, trigger.source_object_id)
        self.assertEqual(original_source, trigger.context["source_logical_object_id"])
        self.assertEqual("A", trigger.controller)
        game = self._resolve_path_scry(game, reload=True)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_path_native_count_mutation_loses_one_required_scry(self):
        from quorune.rules.casting.mana_spend_triggers import spent_mana_cast_triggers

        def collapsed(host, event, payments):
            return spent_mana_cast_triggers(host, event, payments)[:1]

        with mock.patch("quorune.rules.casting.mana_spend_triggers.spent_mana_cast_triggers",
                        side_effect=collapsed), self.assertRaisesRegex(AssertionError, "trigger.order"):
            self.test_actual_doubled_path_auto_payment_gives_two_separate_private_scry_actions()


    def test_actual_hidden_hideout_enters_tapped_and_checks_counters_for_lifelink(self):
        from quorune.record import authoritative_state_hash

        entry = self.session(63211803)
        land = self.add(entry.engine, "Hidden Hideout", zone="hand")
        scenario.prepare_checkpoint(self, entry, land)
        result = scenario.accepted_action(self, entry.act, "pilot:A", {"action_id": "play-land:" + land.ref})
        self.assertEqual("battlefield", entry.state.cards[land.object_id].zone)
        self.assertTrue(entry.state.cards[land.object_id].tapped)
        self.replay(entry, load=True)

        game = self.session(63211804)
        mana_land = self.add(game.engine, "Hidden Hideout", ref="hideout-mana")
        source = self.add(game.engine, "Hidden Hideout", ref="hideout-lifelink")
        creature = self.add(game.engine, "Generic Bound Body", ref="hideout-eligible")
        plain = self.add(game.engine, "Generic Bound Body", ref="hideout-no-counter")
        foreign = self.add(game.engine, "Generic Bound Body", seat="B", ref="hideout-foreign-counter")
        foreign.counters["charge"] = creature.counters["charge"] = 1
        scenario.prepare_checkpoint(self, game, mana={"C": 2})
        _, mana_command = self._activation(game, mana_land)
        added = scenario.accepted_action(self, game.act, "pilot:A", {**mana_command, "mana_output": {"W": 1}})
        self.assertEqual(1, game.state.players["A"].mana_pool["W"])
        activated = next(ability for ability in game.engine._activated_abilities(source) if not ability.mana_ability)
        command = {"a": "activate", "source": source.ref, "ability": activated.ability_id, "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {**command, "targets": [plain.ref]}).ok)
        self.assertFalse(game.act("pilot:A", {**command, "targets": [foreign.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = scenario.accepted_action(self, game.act, "pilot:A", {**command, "targets": [creature.ref]})
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertIn("lifelink", game.engine._combat_keywords(game.state.cards[creature.object_id]))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(1, sum(game.state.players["A"].mana_pool.values()))
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
