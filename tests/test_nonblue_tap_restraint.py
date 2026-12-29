"""Neutral untargeted controller-untap snapshot restraint (Breaching Leviathan)."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.affected_permanents import (
    AffectedPermanentSetError,
    AffectedPermanentSetSpec,
    PermanentControllerRelation,
    TARGET_OPPONENT_NONLAND_UNTAP_SNAPSHOT_FIELD,
    TARGET_PLAYER_CREATURE_UNTAP_SNAPSHOT_FIELD,
    TARGET_UNSPENT_MANA_FIELD,
    UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD,
    decode_untargeted_controller_untap_snapshot,
    target_opponent_nonland_snapshot_spec,
    target_player_creature_snapshot_spec,
    untargeted_controller_untap_snapshot_noun,
    untargeted_controller_untap_snapshot_spec_valid,
)
from quorune.carddb import CardDatabase
from quorune.compiler.public_tap_state_set_templates import (
    FIXED_PUBLIC_TAP_STATE_SET_MECHANIC,
    FixedPublicTapStateSetTemplate,
    fixed_public_tap_state_set_effect_template,
)
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card
from quorune.public_tap_state_sets import (
    PublicTapStateSetError,
    SetPublicPermanentsTappedIntent,
    resolve_public_tap_state_set,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.entry_cast_information import source_entry_cast_value
from quorune.semantic_runtime.context import (
    ReadOnlyHandlerContext,
    SemanticNodeError,
    SemanticSourceContext,
)
from quorune.semantic_runtime.tap_state_handlers import SetPublicTapStateSetHandler
from quorune.source_entry_cast_information import (
    CastSpellReceipt,
    EntryCastInformation,
    SOURCE_ENTRY_CAST_CONDITION,
    SOURCE_ENTRY_CAST_HAND_CAPABILITY,
    SOURCE_ENTRY_CAST_HAND_COVERAGE,
    SOURCE_ENTRY_CAST_INFORMATION_FIELD,
)
from quorune.tap_state import NEXT_UNTAP_PROHIBITION_ANNOTATION
from scripts.build_test_database import build_fixture_database
import test_next_player_untap_restrictions as untap_fixture


NAME = "Breaching Leviathan"
ORACLE_ID = "7d249b16-33ef-463e-9e5d-0b84d434f093"
ORACLE_TEXT = (
    "When this creature enters, if you cast it from your hand, "
    "tap all nonblue creatures. "
    "Those creatures don't untap during their controllers' next untap steps."
)
PROFILE = "commander_review"

_EXTRA_CARDS = {
    "schema_version": 1,
    "fixture_kind": "public_exact-list_card_data",
    "source": "Synthetic offline subset matching pinned Oracle fields",
    "cards": [
        {
            "cmc": 9.0,
            "color_identity": ["U"],
            "colors": ["U"],
            "defense": None,
            "keywords": [],
            "layout": "normal",
            "legalities": {"commander": "legal"},
            "loyalty": None,
            "mana_cost": "{7}{U}{U}",
            "name": NAME,
            "oracle_id": ORACLE_ID,
            "oracle_text": ORACLE_TEXT,
            "power": "9",
            "produced_mana": [],
            "released_at": "2014-11-07",
            "toughness": "9",
            "type_line": "Creature — Leviathan",
        },
        {
            "cmc": 2.0,
            "color_identity": ["U"],
            "colors": ["U"],
            "defense": None,
            "keywords": [],
            "layout": "normal",
            "legalities": {"commander": "legal"},
            "loyalty": None,
            "mana_cost": "{1}{U}",
            "name": "Azure Sentinel Test",
            "oracle_id": "11111111-1111-4111-8111-111111111101",
            "oracle_text": "",
            "power": "2",
            "produced_mana": [],
            "released_at": "2020-01-01",
            "toughness": "2",
            "type_line": "Creature — Elemental",
        },
        {
            "cmc": 2.0,
            "color_identity": ["G", "U"],
            "colors": ["G", "U"],
            "defense": None,
            "keywords": [],
            "layout": "normal",
            "legalities": {"commander": "legal"},
            "loyalty": None,
            "mana_cost": "{G}{U}",
            "name": "Simic Sentinel Test",
            "oracle_id": "11111111-1111-4111-8111-111111111102",
            "oracle_text": "",
            "power": "2",
            "produced_mana": [],
            "released_at": "2020-01-01",
            "toughness": "2",
            "type_line": "Creature — Frog",
        },
        {
            "cmc": 2.0,
            "color_identity": [],
            "colors": [],
            "defense": None,
            "keywords": [],
            "layout": "normal",
            "legalities": {"commander": "legal"},
            "loyalty": None,
            "mana_cost": "{2}",
            "name": "Brass Relic Test",
            "oracle_id": "11111111-1111-4111-8111-111111111103",
            "oracle_text": "",
            "power": None,
            "produced_mana": [],
            "released_at": "2020-01-01",
            "toughness": None,
            "type_line": "Artifact",
        },
    ],
    "rulings": [],
}


def _nonblue_creature_spec() -> AffectedPermanentSetSpec:
    return AffectedPermanentSetSpec(
        query=ObjectQuerySpec(
            zones=("battlefield",),
            types_all=("creature",),
            colors_none=("U",),
        ),
        controller_relation=PermanentControllerRelation.ANY,
    )


def _dummy_context(*, source_ref: str | None = "src-1") -> ReadOnlyHandlerContext:
    return ReadOnlyHandlerContext.from_sequences(
        actor="A",
        default_reason="trigger.breaching_leviathan",
        seats=("A", "B", "C", "D"),
        active_seats=("A", "B", "C", "D"),
        apnap_order=("A", "B", "C", "D"),
        source=(
            SemanticSourceContext(
                stack_ref="stack-1",
                object_id="obj-src",
                logical_object_id="obj-src@1",
                card_ref=source_ref,
            )
            if source_ref is not None
            else None
        ),
    )


class NonblueTapRestraintTests(InheritedNativeFixture, unittest.TestCase):
    activate = untap_fixture.NextPlayerUntapRestrictionTests.activate

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        temp_dir = Path(cls.temporary.name)
        extra_json = temp_dir / "nonblue-tap-restraint-extra.json"
        extra_json.write_text(json.dumps(_EXTRA_CARDS), encoding="utf-8")
        db_path = temp_dir / "nonblue-tap-restraint.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/tapped-creature-player-untap-snapshot-cards.json",
                ROOT / "tests/fixtures/same-entrant-land-advantage-cards.json",
                ROOT / "tests/fixtures/kiora-sea-god-untap-cards.json",
                extra_json,
            ],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Nonblue Tap Restraint",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Island", 30)],
            ["Isamaru, Hound of Konda"],
        )

    def card(self, game, original):
        return game.state.cards[original.object_id]

    def upkeep(self, game, seat: str, *, after: int = -1) -> None:
        self.until(
            game,
            lambda current: (
                current.state.active_player == seat
                and current.state.step == "upkeep"
                and current.state.turn_sequence > after
            ),
        )

    def test_template_compiles_neutral_two_sentence_pattern_and_rejects_mismatches(self) -> None:
        for text in (
            "Tap all nonblue creatures. Those creatures don't untap during their controllers' next untap steps.",
            "tap all nonblue creatures. those creatures don’t untap during their controllers’ next untap steps.",
        ):
            tpl = fixed_public_tap_state_set_effect_template(text)
            self.assertIsNotNone(tpl, text)
            self.assertTrue(tpl.tapped)
            self.assertIsNone(tpl.target_schema)
            self.assertTrue(tpl.restrain_snapshot_on_controller_untap)
            self.assertFalse(tpl.restrain_snapshot_on_player_untap)
            self.assertFalse(tpl.lose_unspent_mana)
            self.assertEqual(_nonblue_creature_spec(), tpl.spec)
            self.assertTrue(tpl.template_id.endswith("-v5"), tpl.template_id)
            self.assertEqual(("tap-and-untap", FIXED_PUBLIC_TAP_STATE_SET_MECHANIC), tpl.mechanics)
            effect, = tpl.effects
            self.assertEqual(
                {
                    "op": "set_public_tap_state",
                    "source": "$source",
                    "set": _nonblue_creature_spec().to_dict(),
                    "tapped": True,
                    UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD: 1,
                },
                effect,
            )
            self.assertEqual(_nonblue_creature_spec(), decode_untargeted_controller_untap_snapshot(effect))

        # Neutral generality for another single permanent type
        artifact_tpl = fixed_public_tap_state_set_effect_template(
            "Tap all artifacts. Those artifacts don't untap during their controllers' next untap steps."
        )
        self.assertIsNotNone(artifact_tpl)
        self.assertEqual(("artifact",), artifact_tpl.spec.query.types_all)
        self.assertTrue(artifact_tpl.restrain_snapshot_on_controller_untap)

        # Negative wording must fail closed
        for bad in (
            "Tap all nonblue creatures. Those lands don't untap during their controllers' next untap steps.",
            "Tap all nonblue creatures. Those artifacts don't untap during their controllers' next untap steps.",
            "Tap all nonblue creatures. They don't untap during their controllers' next untap steps.",
            "Tap all nonblue creatures. Those creatures don't untap during their controller's next untap step.",
            "Tap all nonblue creatures. Those creatures don't untap during that player's next untap step.",
            "Tap all nonblue creatures. Those creatures don't untap during their controllers' next untap steps. Draw a card.",
            "Tap all nonblue creatures you control. Those creatures don't untap during their controllers' next untap steps.",
            "Tap all creatures target player controls. Those creatures don't untap during their controllers' next untap steps.",
            "Tap all other nonblue creatures. Those creatures don't untap during their controllers' next untap steps.",
            "Untap all nonblue creatures. Those creatures don't untap during their controllers' next untap steps.",
            "Tap all nonland permanents. Those creatures don't untap during their controllers' next untap steps.",
            "Tap all nonland permanents. Those permanents don't untap during their controllers' next untap steps.",
        ):
            self.assertIsNone(fixed_public_tap_state_set_effect_template(bad), bad)

    def test_template_decoder_intent_and_handler_reject_malformed_shapes(self) -> None:
        spec = _nonblue_creature_spec()
        with self.assertRaises(ValueError):
            FixedPublicTapStateSetTemplate(
                spec=spec, tapped=False, restrain_snapshot_on_controller_untap=True,
            )
        with self.assertRaises(ValueError):
            FixedPublicTapStateSetTemplate(
                spec=AffectedPermanentSetSpec(
                    query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
                    controller_relation=PermanentControllerRelation.ACTOR,
                ),
                tapped=True,
                restrain_snapshot_on_controller_untap=True,
            )
        with self.assertRaises(ValueError):
            FixedPublicTapStateSetTemplate(
                spec=AffectedPermanentSetSpec(
                    query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
                    controller_relation=PermanentControllerRelation.ANY,
                    exclude_source=True,
                ),
                tapped=True,
                restrain_snapshot_on_controller_untap=True,
            )
        with self.assertRaises(ValueError):
            FixedPublicTapStateSetTemplate(
                spec=AffectedPermanentSetSpec(
                    query=ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",)),
                    controller_relation=PermanentControllerRelation.ANY,
                ),
                tapped=True,
                restrain_snapshot_on_controller_untap=True,
            )

        self.assertIsNone(
            untargeted_controller_untap_snapshot_noun(
                ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",))
            )
        )
        self.assertFalse(
            untargeted_controller_untap_snapshot_spec_valid(target_opponent_nonland_snapshot_spec("C"))
        )

        # Decoder rejects bad source / version / extra keys / wrong tapped flag / set mismatch
        valid_effect = {
            "op": "set_public_tap_state",
            "source": "$source",
            "set": spec.to_dict(),
            "tapped": True,
            UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD: 1,
        }
        self.assertEqual(spec, decode_untargeted_controller_untap_snapshot(valid_effect))
        resolved_effect = {**valid_effect, "source": "card-1"}
        self.assertEqual(spec, decode_untargeted_controller_untap_snapshot(resolved_effect, resolved=True))
        self.assertEqual(
            spec,
            decode_untargeted_controller_untap_snapshot({**valid_effect, "source": None}, resolved=True),
        )
        for bad_effect, is_resolved in (
            ({**valid_effect, "tapped": False}, False),
            ({**valid_effect, UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD: True}, False),
            ({**valid_effect, UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD: 2}, False),
            ({**valid_effect, "extra": 1}, False),
            ({**valid_effect, "source": "card-1"}, False),
            ({**valid_effect, "source": "$source"}, True),
            ({**valid_effect, "set": target_player_creature_snapshot_spec("B").to_dict()}, False),
        ):
            with self.assertRaises(AffectedPermanentSetError, msg=repr(bad_effect)):
                decode_untargeted_controller_untap_snapshot(bad_effect, resolved=is_resolved)

        # Handler rejects combining multiple riders
        handler = SetPublicTapStateSetHandler()
        plan = handler.lower(resolved_effect, _dummy_context(source_ref="card-1"))
        self.assertEqual(1, len(plan.intents))
        intent = plan.intents[0]
        self.assertIsInstance(intent, SetPublicPermanentsTappedIntent)
        self.assertTrue(intent.restrain_snapshot_on_controller_untap)
        self.assertFalse(intent.restrain_snapshot_on_player_untap)
        self.assertFalse(intent.lose_unspent_mana)
        for extra_field in (
            TARGET_UNSPENT_MANA_FIELD,
            TARGET_PLAYER_CREATURE_UNTAP_SNAPSHOT_FIELD,
            TARGET_OPPONENT_NONLAND_UNTAP_SNAPSHOT_FIELD,
        ):
            with self.assertRaises(SemanticNodeError):
                handler.lower({**resolved_effect, extra_field: 1}, _dummy_context(source_ref="card-1"))

        # Intent rejects invalid controller relations / self-target / wrong flags
        for kwargs in (
            dict(actor="A", spec=target_opponent_nonland_snapshot_spec("A"), tapped=True,
                 reason="r", restrain_snapshot_on_controller_untap=True),
            dict(actor="A", spec=spec, tapped=False, reason="r",
                 restrain_snapshot_on_controller_untap=True),
            dict(actor="A", spec=spec, tapped=True, reason="r", lose_unspent_mana=True,
                 restrain_snapshot_on_controller_untap=True),
            dict(actor="A", spec=AffectedPermanentSetSpec(
                query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
                controller_relation=PermanentControllerRelation.OPPONENTS,
            ), tapped=True, reason="r", restrain_snapshot_on_controller_untap=True),
        ):
            with self.assertRaises((ValueError, PublicTapStateSetError)):
                SetPublicPermanentsTappedIntent(**kwargs)

        # Existing targeted opponent nonland restraint remains valid
        kiora_intent = SetPublicPermanentsTappedIntent(
            actor="A",
            spec=target_opponent_nonland_snapshot_spec("C"),
            tapped=True,
            reason="kiora",
            restrain_snapshot_on_controller_untap=True,
        )
        self.assertTrue(kiora_intent.restrain_snapshot_on_controller_untap)

    def test_breaching_leviathan_compile_contract_and_entry_cast_guard(self) -> None:
        card = self.db.lookup(NAME, fuzzy=False)
        self.assertEqual(ORACLE_ID, card.oracle_id)
        self.assertEqual(ORACLE_TEXT, card.oracle_text)

        # Cross-check against active MTG_CARD_DB when Breaching Leviathan is present (pinned-bulk.sqlite3)
        env_db_path = os.environ.get("MTG_CARD_DB")
        if env_db_path and Path(env_db_path).exists():
            env_db = CardDatabase(env_db_path)
            try:
                env_card = env_db.lookup(NAME, fuzzy=False)
            except Exception:
                env_card = None
            try:
                if env_card is not None:
                    self.assertEqual(env_card.oracle_id, card.oracle_id)
                    self.assertEqual(env_card.oracle_text, card.oracle_text)
            finally:
                env_db.close()

        compiled = compile_oracle_card(
            card, capability_registry=self.registry, capability_profile=PROFILE,
        )
        node, = compiled.faces[0].nodes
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
        self.assertEqual(
            (
                {
                    "op": "set_public_tap_state",
                    "source": "$source",
                    "set": _nonblue_creature_spec().to_dict(),
                    "tapped": True,
                    UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD: 1,
                },
            ),
            node.effects,
        )

        # Changed wording must fail closed (not exact)
        changed = replace(card, oracle_text=card.oracle_text.replace("their controllers' next untap steps", "that player's next untap step"))
        self.assertNotEqual(
            "exact",
            compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE).status,
        )

        # Entry cast guard: cast from hand triggers; non-hand / non-cast do NOT
        source = ContinuousObjectIdentity("obj-lev", "obj-lev@1")
        hand_info = EntryCastInformation(
            source=source,
            cast=CastSpellReceipt(
                caster="A", origin="hand", origin_owner="A",
                stack_ref="stack-lev", stack_logical_object_id="obj-lev@0",
            ),
        )
        grave_info = EntryCastInformation(
            source=source,
            cast=CastSpellReceipt(
                caster="A", origin="graveyard", origin_owner="A",
                stack_ref="stack-lev", stack_logical_object_id="obj-lev@0",
            ),
        )
        reanimate_info = EntryCastInformation(source=source, cast=None)
        game = self.session(71234001)
        self.assertTrue(
            source_entry_cast_value(
                game.engine,
                {SOURCE_ENTRY_CAST_INFORMATION_FIELD: hand_info.to_dict()},
                controller="A", source=source, origin="hand",
            )
        )
        self.assertFalse(
            source_entry_cast_value(
                game.engine,
                {SOURCE_ENTRY_CAST_INFORMATION_FIELD: grave_info.to_dict()},
                controller="A", source=source, origin="hand",
            )
        )
        self.assertFalse(
            source_entry_cast_value(
                game.engine,
                {SOURCE_ENTRY_CAST_INFORMATION_FIELD: reanimate_info.to_dict()},
                controller="A", source=source, origin="hand",
            )
        )

    def test_actual_snapshot_taps_and_restrains_nonblue_creatures_across_four_seats(self) -> None:
        game = self.session(71234002)
        leviathan = self.add(game.engine, NAME, seat="A", ref="lev-src")
        own_blue = self.add(game.engine, "Azure Sentinel Test", seat="A", ref="own-blue")
        own_multi = self.add(game.engine, "Simic Sentinel Test", seat="A", ref="own-multi-blue")
        own_nonblue = self.add(game.engine, "Grizzly Bears", seat="A", ref="own-nonblue")
        seat_b_bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-bear")
        seat_c_elf = self.add(game.engine, "Llanowar Elves", seat="C", ref="c-tapped-elf")
        seat_c_transfer = self.add(game.engine, "Grizzly Bears", seat="C", ref="c-transfer-bear")
        seat_d_bear = self.add(game.engine, "Grizzly Bears", seat="D", ref="d-bear")
        seat_b_blue = self.add(game.engine, "Azure Sentinel Test", seat="B", ref="b-blue")
        seat_b_artifact = self.add(game.engine, "Brass Relic Test", seat="B", ref="b-artifact")
        seat_b_forest = self.add(game.engine, "Forest", seat="B", ref="b-forest")
        swap = self.add(game.engine, "Switcheroo", zone="hand", seat="A", ref="swap-spell")
        seat_c_elf.acquired_control_turn_count = -1

        self.assert_closed(game, swap)
        needed = {swap.object_id}
        for player in game.state.players.values():
            for object_id in tuple(player.zones["hand"]):
                if object_id not in needed:
                    game.engine.move_card(object_id, "library", semantic_events=False, log=False)
        scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"U": 1, "C": 4})

        # Pre-tap C's elf before resolution — it must STILL be restrained!
        self.activate(game, "C", seat_c_elf)
        self.assertTrue(self.card(game, seat_c_elf).tapped)

        # Resolve through the exact handler + resolver pipeline
        resolved_effect = {
            "op": "set_public_tap_state",
            "source": leviathan.ref,
            "set": _nonblue_creature_spec().to_dict(),
            "tapped": True,
            UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD: 1,
        }
        plan = SetPublicTapStateSetHandler().lower(
            resolved_effect, _dummy_context(source_ref=leviathan.ref),
        )
        intent = plan.intents[0]
        self.assertEqual(1, len(plan.intents))
        resolve_public_tap_state_set(
            game.engine,
            actor=intent.actor,
            spec=intent.spec,
            tapped=intent.tapped,
            reason=intent.reason,
            source_ref=intent.source_ref,
            untap_restraint=intent.untap_restraint,
            lose_unspent_mana=intent.lose_unspent_mana,
            restrain_snapshot_on_player_untap=intent.restrain_snapshot_on_player_untap,
            restrain_snapshot_on_controller_untap=intent.restrain_snapshot_on_controller_untap,
        )

        marker = NEXT_UNTAP_PROHIBITION_ANNOTATION
        # Nonblue creatures (including actor A's own and already-tapped C elf) are tapped & restrained
        for victim in (own_nonblue, seat_b_bear, seat_c_elf, seat_c_transfer, seat_d_bear):
            self.assertTrue(self.card(game, victim).tapped, victim.ref)
            self.assertIs(True, self.card(game, victim).annotations.get(marker), victim.ref)
        # Blue creatures (including multicolored blue and Leviathan itself) and noncreatures stay untouched
        for safe in (leviathan, own_blue, own_multi, seat_b_blue, seat_b_artifact, seat_b_forest):
            self.assertFalse(self.card(game, safe).tapped, safe.ref)
            self.assertNotIn(marker, self.card(game, safe).annotations, safe.ref)

        # A creature entering AFTER resolution is NOT tapped and NOT restrained
        latecomer = self.add(game.engine, "Grizzly Bears", seat="B", ref="late-b-bear")
        self.assertFalse(self.card(game, latecomer).tapped)
        self.assertNotIn(marker, self.card(game, latecomer).annotations)

        # Verify source departure before untap steps keeps restrictions active
        game.engine.move_card(leviathan.object_id, "graveyard", semantic_events=False, log=False)
        self.assertEqual("graveyard", self.card(game, leviathan).zone)

        # Checkpoint post-resolution state for deterministic replay across control swap and untap steps
        self.checkpoint(game)

        # Unauthorized foreign seat action is rejected atomically (rollback hash unchanged)
        before_hash = authoritative_state_hash(game.state)
        self.assertFalse(
            game.act("pilot:C", {"action_id": "choose", "targets": [seat_c_transfer.ref, latecomer.ref]}).ok
        )
        self.assertEqual(before_hash, authoritative_state_hash(game.state))

        # Swap control of C's restrained bear with B's unrestrained latecomer
        self.cast(game, "A", swap, [seat_c_transfer.ref, latecomer.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(
            ("B", "C"),
            (self.card(game, seat_c_transfer).controller, self.card(game, latecomer).controller),
        )

        # Step through B's untap: seat_b_bear and transferred seat_c_transfer stay tapped & consume marker
        start_turn = game.state.turn_sequence
        self.upkeep(game, "B", after=start_turn)
        self.assertTrue(self.card(game, seat_b_bear).tapped)
        self.assertNotIn(marker, self.card(game, seat_b_bear).annotations)
        self.assertTrue(self.card(game, seat_c_transfer).tapped)
        self.assertNotIn(marker, self.card(game, seat_c_transfer).annotations)

        # Step through C's untap: already-tapped elf stays tapped & consumes marker; latecomer is untapped
        self.upkeep(game, "C", after=game.state.turn_sequence)
        self.assertTrue(self.card(game, seat_c_elf).tapped)
        self.assertNotIn(marker, self.card(game, seat_c_elf).annotations)
        self.assertFalse(self.card(game, latecomer).tapped)

        # Step through D's untap: d-bear stays tapped & consumes marker
        self.upkeep(game, "D", after=game.state.turn_sequence)
        self.assertTrue(self.card(game, seat_d_bear).tapped)
        self.assertNotIn(marker, self.card(game, seat_d_bear).annotations)

        # Step through A's untap: own_nonblue stays tapped & consumes marker
        self.upkeep(game, "A", after=game.state.turn_sequence)
        self.assertTrue(self.card(game, own_nonblue).tapped)
        self.assertNotIn(marker, self.card(game, own_nonblue).annotations)

        # Following cycle: B's creatures untap normally!
        self.upkeep(game, "B", after=game.state.turn_sequence)
        self.assertFalse(self.card(game, seat_b_bear).tapped)
        self.assertFalse(self.card(game, seat_c_transfer).tapped)

        # Replay(load=True) verifies deterministic state hash
        self.replay(game, load=True)

    def test_mutation_missing_controller_restraint_is_detected(self) -> None:
        with patch("quorune.public_tap_state_sets.prohibit_next_untap", return_value=None):
            with self.assertRaisesRegex(AssertionError, "True is not None"):
                self.test_actual_snapshot_taps_and_restrains_nonblue_creatures_across_four_seats()
