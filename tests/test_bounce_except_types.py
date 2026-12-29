"""Neutral permanent-bounce exceptions (Cyclone Summoner)."""

from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.public_zone_move_templates import public_zone_move_effect_template
from quorune.compiler.qualified_destruction_queries import qualified_destruction_query
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.public_zone_moves import (
    PublicZoneDestination,
    PublicZoneOrigin,
    PublicZoneSeatRelation,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.entry_cast_information import source_entry_cast_value
from quorune.semantics import SemanticRegistry
from quorune.source_entry_cast_information import (
    CastSpellReceipt,
    EntryCastInformation,
    SOURCE_ENTRY_CAST_CONDITION,
    SOURCE_ENTRY_CAST_HAND_CAPABILITY,
    SOURCE_ENTRY_CAST_HAND_COVERAGE,
    SOURCE_ENTRY_CAST_INFORMATION_FIELD,
)
from scripts.build_test_database import build_fixture_database
import scenario_protocol_fixture as scenario


NAME = "Cyclone Summoner"
ORACLE_ID = "2088e791-9ce5-4e97-a4ce-f51adaa3f42b"
ORACLE_TEXT = (
    "When this creature enters, if you cast it from your hand, "
    "return all permanents to their owners' hands except for Giants, Wizards, and lands."
)
PROFILE = "commander_review"


def _card(
    *,
    name: str,
    oracle_id: str,
    mana_cost: str,
    cmc: float,
    type_line: str,
    oracle_text: str = "",
    power: str | None = None,
    toughness: str | None = None,
    loyalty: str | None = None,
    colors: list[str] | None = None,
    keywords: list[str] | None = None,
    produced_mana: list[str] | None = None,
) -> dict[str, object]:
    return {
        "cmc": cmc,
        "color_identity": list(colors or []),
        "colors": list(colors or []),
        "defense": None,
        "keywords": list(keywords or []),
        "layout": "normal",
        "legalities": {"commander": "legal"},
        "loyalty": loyalty,
        "mana_cost": mana_cost,
        "name": name,
        "oracle_id": oracle_id,
        "oracle_text": oracle_text,
        "power": power,
        "produced_mana": list(produced_mana or []),
        "released_at": "2021-02-05",
        "toughness": toughness,
        "type_line": type_line,
    }


_EXTRA_CARDS = {
    "schema_version": 1,
    "fixture_kind": "public_exact-list_card_data",
    "source": "Synthetic offline subset matching pinned Oracle fields",
    "cards": [
        _card(
            name=NAME,
            oracle_id=ORACLE_ID,
            mana_cost="{5}{U}{U}",
            cmc=7.0,
            type_line="Creature — Giant Wizard",
            oracle_text=ORACLE_TEXT,
            power="7",
            toughness="7",
            colors=["U"],
        ),
        _card(
            name="Test Giant",
            oracle_id="00000000-0000-4000-8000-000028000401",
            mana_cost="{3}{R}",
            cmc=4.0,
            type_line="Creature — Giant",
            power="4",
            toughness="4",
            colors=["R"],
        ),
        _card(
            name="Test Wizard",
            oracle_id="00000000-0000-4000-8000-000028000402",
            mana_cost="{1}{U}",
            cmc=2.0,
            type_line="Creature — Human Wizard",
            power="2",
            toughness="2",
            colors=["U"],
        ),
        _card(
            name="Test Changeling",
            oracle_id="00000000-0000-4000-8000-000028000403",
            mana_cost="{1}",
            cmc=1.0,
            type_line="Artifact Creature — Shapeshifter",
            oracle_text="Changeling (This card is every creature type.)",
            power="1",
            toughness="1",
            keywords=["Changeling"],
        ),
        _card(
            name="Test Bear",
            oracle_id="00000000-0000-4000-8000-000028000404",
            mana_cost="{1}{G}",
            cmc=2.0,
            type_line="Creature — Bear",
            power="2",
            toughness="2",
            colors=["G"],
        ),
        _card(
            name="Test Relic",
            oracle_id="00000000-0000-4000-8000-000028000405",
            mana_cost="{2}",
            cmc=2.0,
            type_line="Artifact",
        ),
        _card(
            name="Test Ward",
            oracle_id="00000000-0000-4000-8000-000028000406",
            mana_cost="{1}{W}",
            cmc=2.0,
            type_line="Enchantment",
            colors=["W"],
        ),
        _card(
            name="Test Walker",
            oracle_id="00000000-0000-4000-8000-000028000407",
            mana_cost="{3}{B}",
            cmc=4.0,
            type_line="Legendary Planeswalker — Test",
            loyalty="3",
            colors=["B"],
        ),
        _card(
            name="Test Island",
            oracle_id="00000000-0000-4000-8000-000028000408",
            mana_cost="",
            cmc=0.0,
            type_line="Basic Land — Island",
            oracle_text="({T}: Add {U}.)",
            produced_mana=["U"],
        ),
    ],
    "rulings": [],
}


class BounceExceptTypesCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        extra_path = Path(cls.temporary.name) / "extra.json"
        extra_path.write_text(json.dumps(_EXTRA_CARDS), encoding="utf-8")
        db_path = Path(cls.temporary.name) / "bounce-except.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                extra_path,
            ],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.semantics = SemanticRegistry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_cyclone_summoner_compiles_exact_closed(self) -> None:
        card = self.db.lookup(NAME, fuzzy=False)
        self.assertEqual(ORACLE_ID, card.oracle_id)
        self.assertEqual(ORACLE_TEXT, card.oracle_text)

        env_db_path = os.environ.get("MTG_CARD_DB")
        if env_db_path and Path(env_db_path).exists():
            with CardDatabase(env_db_path) as env_db:
                try:
                    env_card = env_db.by_oracle_id(ORACLE_ID)
                except Exception:
                    env_card = None
                if env_card is not None:
                    self.assertEqual(NAME, env_card.name)
                    self.assertEqual(ORACLE_TEXT, env_card.oracle_text)

        ir = compile_oracle_card(
            card, capability_registry=self.registry, capability_profile=PROFILE,
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertTrue(node.lowerable)
        self.assertEqual("permanent.enter.self", node.event)
        self.assertEqual(
            {
                "field": SOURCE_ENTRY_CAST_CONDITION,
                "op": "eq",
                "value": True,
                "origin": "hand",
            },
            node.event_condition,
        )
        self.assertIn(SOURCE_ENTRY_CAST_HAND_COVERAGE, node.runtime_coverage)
        self.assertIn(SOURCE_ENTRY_CAST_HAND_CAPABILITY, node.capability_dependencies)

        program = compile_best_available_card_program(
            self.db,
            card,
            semantic_registry=self.semantics,
            capability_registry=self.registry,
            capability_profile=PROFILE,
        )
        self.assertEqual((), program.residuals)
        bound = bind_card_program_runtime(
            program, capability_registry=self.registry, profile=PROFILE,
        )
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        self.assertEqual("capability_closed", bound["trust_basis"])
        self.assertEqual([], bound["blockers"])

        ability, = program.abilities
        self.assertEqual("permanent.enter.self", ability.event)
        effect, = ability.effects
        self.assertEqual("move_public_zone_set", effect["op"])
        self.assertEqual("$source", effect["source"])
        move_set = effect["set"]
        self.assertEqual("battlefield", move_set["origin"])
        self.assertEqual("hand", move_set["destination"])
        self.assertEqual("any", move_set["seat_relation"])
        self.assertIs(False, move_set["exclude_source"])
        query = move_set["query"]
        self.assertEqual(["battlefield"], query["zones"])
        self.assertEqual([], query["types_all"])
        self.assertEqual([], query["types_any"])
        self.assertEqual(["land"], query["excluded_types"])
        self.assertEqual(["giant", "wizard"], query["excluded_subtypes"])

    def test_neutral_permanent_and_creature_exception_templates(self) -> None:
        valid = (
            (
                "Return all permanents to their owners' hands except for Giants, Wizards, and lands.",
                (),
                ("land",),
                ("giant", "wizard"),
            ),
            (
                "Return all permanents to their owners’ hands except for Giants, Wizards and lands.",
                (),
                ("land",),
                ("giant", "wizard"),
            ),
            (
                "Return all permanents to their owners' hands except for artifacts and lands.",
                (),
                ("artifact", "land"),
                (),
            ),
            (
                "Return all permanents to their owners' hands except for lands.",
                (),
                ("land",),
                (),
            ),
            (
                "Return all permanents to their owners' hands except for Wolves and planeswalkers.",
                (),
                ("planeswalker",),
                ("wolf",),
            ),
            (
                "Return all creatures to their owners' hands except for Krakens, Leviathans, Octopuses, and Serpents.",
                ("creature",),
                (),
                ("kraken", "leviathan", "octopus", "serpent"),
            ),
        )
        for text, types_all, excluded_types, excluded_subtypes in valid:
            with self.subTest(text=text):
                template = public_zone_move_effect_template(text)
                self.assertIsNotNone(template)
                assert template is not None
                spec = template.spec
                self.assertIs(PublicZoneOrigin.BATTLEFIELD, spec.origin)
                self.assertIs(PublicZoneDestination.OWNER_HAND, spec.destination)
                self.assertIs(PublicZoneSeatRelation.ANY, spec.seat_relation)
                self.assertIs(False, spec.exclude_source)
                self.assertEqual(types_all, spec.query.types_all)
                self.assertEqual(excluded_types, spec.query.excluded_types)
                self.assertEqual(excluded_subtypes, spec.query.excluded_subtypes)

        self.assertEqual(
            ("artifact", "land"),
            qualified_destruction_query(
                "permanents except artifacts and lands", parse_base=lambda _: None
            ).excluded_types,
        )

    def test_unknown_tokens_and_malformed_wording_stay_residual(self) -> None:
        rejected_phrases = (
            "permanents except for foozles",
            "permanents except for giants, foozles, and lands",
            "permanents except for lands and tokens",
            "permanents except for lands or tokens",
            "permanents except for giants, wizards, and lands you control",
            "permanents except for nonbasic lands",
            "permanents except for commanders",
            "permanents except for giants, , and lands",
            "permanents except for artifacts, and lands",
            "permanents except for giants, wizards, lands",
            "permanents except for giants and wizards and lands",
            "permanents except for giants and giants",
            "permanents except for giant and giants",
            "permanents except for giants, wizards, and lands.",
            "permanents except for ",
        )
        for phrase in rejected_phrases:
            with self.subTest(phrase=phrase):
                self.assertIsNone(
                    qualified_destruction_query(phrase, parse_base=lambda _: None)
                )

        rejected_clauses = (
            "Return all permanents to their owners' hands except for Foozles, Wizards, and lands.",
            "Return all permanents to their owners' hands except for Giants, Wizards, and tokens.",
            "Return all permanents to their owners' hands except for Giants, Wizards, and lands you control.",
            "Return all permanents to their owners' hands except for Giants, Wizards, and lands. Draw a card.",
            "Return all permanents to their owners' hands except for lands or tokens.",
        )
        for text in rejected_clauses:
            with self.subTest(clause=text):
                self.assertIsNone(public_zone_move_effect_template(text))

        card = self.db.lookup(NAME, fuzzy=False)
        for mutated_text in (
            ORACLE_TEXT.replace("Wizards", "Foozles"),
            ORACLE_TEXT.replace("lands.", "lands. Perform an unknown action."),
            ORACLE_TEXT.replace("lands.", "lands you control."),
            ORACLE_TEXT.replace("from your hand,", "from exile,"),
        ):
            with self.subTest(mutated=mutated_text):
                ir = compile_oracle_card(
                    replace(card, oracle_text=mutated_text),
                    capability_registry=self.registry,
                    capability_profile=PROFILE,
                )
                self.assertNotEqual("exact", ir.status)


class BounceExceptTypesRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        extra_path = Path(cls.temporary.name) / "extra.json"
        extra_path.write_text(json.dumps(_EXTRA_CARDS), encoding="utf-8")
        db_path = Path(cls.temporary.name) / "bounce-except-runtime.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/inherited-rule-composition-cards.json",
                extra_path,
            ],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Bounce except types",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Test Island", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    def card(self, game, original):
        return game.state.cards[original.object_id]

    def test_cast_from_hand_bounces_by_owner_spares_exceptions_and_replays(self) -> None:
        game = self.session(28004001)
        summoner = self.add(game.engine, NAME, seat="A", zone="hand", ref="summoner-hand")

        # Seat A permanents
        a_bear = self.add(game.engine, "Test Bear", seat="A", ref="a-bear")
        a_relic = self.add(game.engine, "Test Relic", seat="A", ref="a-relic")
        a_ward = self.add(game.engine, "Test Ward", seat="A", ref="a-ward")
        a_walker = self.add(game.engine, "Test Walker", seat="A", ref="a-walker")
        a_walker.counters["loyalty"] = 3
        a_giant = self.add(game.engine, "Test Giant", seat="A", ref="a-giant")
        a_wizard = self.add(game.engine, "Test Wizard", seat="A", ref="a-wizard")
        a_changeling = self.add(game.engine, "Test Changeling", seat="A", ref="a-changeling")
        a_land = self.add(game.engine, "Test Island", seat="A", ref="a-land")

        # Seat B permanents (including an artifact owned by B but controlled by A)
        b_bear = self.add(game.engine, "Test Bear", seat="B", ref="b-bear")
        b_stolen_relic = self.add(game.engine, "Test Relic", seat="B", ref="b-stolen-relic")
        game.engine.change_control(b_stolen_relic.object_id, "A", reason="fixture steal")
        b_giant = self.add(game.engine, "Test Giant", seat="B", ref="b-giant")
        b_land = self.add(game.engine, "Test Island", seat="B", ref="b-land")

        # Seat C permanents (including a non-Giant/non-Wizard token that must vanish)
        c_ward = self.add(game.engine, "Test Ward", seat="C", ref="c-ward")
        c_walker = self.add(game.engine, "Test Walker", seat="C", ref="c-walker")
        c_walker.counters["loyalty"] = 3
        c_wizard = self.add(game.engine, "Test Wizard", seat="C", ref="c-wizard")
        c_token_ref, = game.engine.create_token(
            "C",
            name="Beast Token",
            characteristics={
                "type_line": "Token Creature — Beast",
                "power": "3",
                "toughness": "3",
            },
            reason="fixture token",
        )
        c_token_id = game.engine._resolve_object("C", c_token_ref, zones={"battlefield"}).object_id

        self.assert_closed(game, summoner)
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"U": 2, "C": 5})

        # Rollback check: illegal foreign-seat action leaves authoritative state hash unchanged.
        before_hash = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "invalid:action"}).ok)
        self.assertEqual(before_hash, authoritative_state_hash(game.state))

        self.checkpoint(game)

        # Cast Cyclone Summoner from hand, resolve spell, and resolve its ETB trigger.
        self.cast(game, "A", summoner)
        self.settle(game)

        # Cyclone Summoner itself, Giants, Wizards, Changeling, and lands stay on battlefield.
        for spared in (
            summoner,
            a_giant,
            a_wizard,
            a_changeling,
            a_land,
            b_giant,
            b_land,
            c_wizard,
        ):
            self.assertEqual("battlefield", self.card(game, spared).zone, spared.ref)

        # Seat A non-excepted permanents returned to A's hand.
        for bounced_a in (a_bear, a_relic, a_ward, a_walker):
            card_state = self.card(game, bounced_a)
            self.assertEqual("hand", card_state.zone, bounced_a.ref)
            self.assertEqual("A", card_state.owner, bounced_a.ref)
            self.assertIn(bounced_a.object_id, game.state.players["A"].zones["hand"])

        # Seat B permanents (including the one stolen by A) returned to B's hand, not A's.
        for bounced_b in (b_bear, b_stolen_relic):
            card_state = self.card(game, bounced_b)
            self.assertEqual("hand", card_state.zone, bounced_b.ref)
            self.assertEqual("B", card_state.owner, bounced_b.ref)
            self.assertIn(bounced_b.object_id, game.state.players["B"].zones["hand"])
            self.assertNotIn(bounced_b.object_id, game.state.players["A"].zones["hand"])

        # Seat C non-excepted permanents returned to C's hand.
        for bounced_c in (c_ward, c_walker):
            card_state = self.card(game, bounced_c)
            self.assertEqual("hand", card_state.zone, bounced_c.ref)
            self.assertEqual("C", card_state.owner, bounced_c.ref)
            self.assertIn(bounced_c.object_id, game.state.players["C"].zones["hand"])

        # Token vanished from the battlefield and did not persist in C's hand.
        self.assertNotIn(c_token_id, game.state.players["C"].zones["hand"])
        self.assertNotIn(c_token_id, game.state.players["C"].zones["battlefield"])
        if c_token_id in game.state.cards:
            self.assertNotIn(game.state.cards[c_token_id].zone, ("battlefield", "hand"))

        # Replay(load=True) verifies deterministic state hash.
        self.replay(game, load=True)

    def test_not_cast_from_hand_does_not_trigger(self) -> None:
        game = self.session(28004002)
        a_bear = self.add(game.engine, "Test Bear", seat="A", ref="a-bear")
        a_relic = self.add(game.engine, "Test Relic", seat="A", ref="a-relic")
        summoner = self.add(game.engine, NAME, seat="A", zone="graveyard", ref="summoner-gy")
        self.assert_closed(game, summoner)
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={})

        # Move directly from graveyard to battlefield (not cast from hand).
        game.engine.move_card(summoner.object_id, "battlefield", reason="fixture reanimate")
        game.engine.pump()
        self.settle(game)

        self.assertEqual("battlefield", self.card(game, summoner).zone)
        self.assertEqual("battlefield", self.card(game, a_bear).zone)
        self.assertEqual("battlefield", self.card(game, a_relic).zone)

        # Direct cast-origin guard rejects non-hand cast receipts and missing cast receipts.
        source = ContinuousObjectIdentity(summoner.object_id, f"{summoner.object_id}@2")
        for receipt in (
            None,
            CastSpellReceipt(
                caster="A",
                origin="graveyard",
                origin_owner="A",
                stack_ref="stack-summoner",
                stack_logical_object_id=f"{summoner.object_id}@1",
            ),
            CastSpellReceipt(
                caster="A",
                origin="exile",
                origin_owner="A",
                stack_ref="stack-summoner",
                stack_logical_object_id=f"{summoner.object_id}@1",
            ),
            CastSpellReceipt(
                caster="B",
                origin="hand",
                origin_owner="B",
                stack_ref="stack-summoner",
                stack_logical_object_id=f"{summoner.object_id}@1",
            ),
        ):
            info = EntryCastInformation(source=source, cast=receipt)
            self.assertFalse(
                source_entry_cast_value(
                    game.engine,
                    {SOURCE_ENTRY_CAST_INFORMATION_FIELD: info.to_dict()},
                    controller="A",
                    source=source,
                    origin="hand",
                )
            )
