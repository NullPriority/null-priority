"""Focused tests for Bolster X scaled by differently named artifact tokens."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from engine_advance_support import reset_session_checkpoint_and_logs
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
import scenario_protocol_fixture as scenario
from quorune.carddb import CardDatabase
from quorune.compiler.bolster_templates import (
    DIFFERENTLY_NAMED_ARTIFACT_TOKENS_AMOUNT,
    FixedBolsterTemplate,
    fixed_bolster_effect_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import StackItem
from quorune.object_query import object_query_result
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.replacement.immutable import FrozenMap
from quorune.semantic_choices.bolster import FixedBolsterChoiceHandler
from quorune.semantic_choices.context import (
    SemanticChoiceContext,
    SnapshotSemanticChoiceQuery,
)
from quorune.semantic_choices.model import (
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoiceFrame,
)
from quorune.semantic_runtime import PlaceCountersIntent, RecordChoiceIntent
from quorune.semantics import SemanticProgram

DYNAMIC_BOLSTER_TEXT = (
    "bolster X, where X is the number of differently named artifact tokens you control."
)
DYNAMIC_BOLSTER_WITH_REMINDER = (
    "Bolster X, where X is the number of differently named artifact tokens you control. "
    "(Choose a creature with the least toughness among creatures you control and put X +1/+1 counters on it.)"
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _query_row(
    ref: str,
    name: str,
    *,
    controller: str = "A",
    is_token: bool = True,
    types: tuple[str, ...] = ("artifact",),
    toughness: str | None = None,
    phased_out: bool = False,
    face_down: bool = False,
    zone: str = "battlefield",
    extra_names: tuple[str, ...] = (),
):
    card = SimpleNamespace(
        object_id=ref,
        logical_object_id=f"lid:{ref}",
        ref=ref,
        zone=zone,
        printed_name=name,
        owner=controller,
        controller=controller,
        is_token=is_token,
        phased_out=phased_out,
        face_down=face_down,
        tapped=False,
        counters={},
        annotations={},
        attacking=None,
        blocking=None,
        monstrous_value=None,
        renowned=False,
    )
    effective: dict[str, object] = {
        "name": name,
        "additional_rules_names": extra_names,
    }
    if toughness is not None:
        effective["power"] = "1"
        effective["toughness"] = toughness
    return object_query_result(
        card,
        effective,
        type_parts=(types, (), ()),
        known_to_actor=True,
        attached_to_ref=None,
    )


class BolsterArtifactNamesTemplateTests(unittest.TestCase):
    def test_template_accepts_canonical_and_reminder_text(self) -> None:
        for text in (
            DYNAMIC_BOLSTER_TEXT,
            DYNAMIC_BOLSTER_TEXT.rstrip("."),
            DYNAMIC_BOLSTER_WITH_REMINDER,
            "  Bolster   X, where X is the number of differently named artifact tokens you control.  ",
        ):
            with self.subTest(text=text):
                tpl = fixed_bolster_effect_template(text)
                self.assertIsNotNone(tpl)
                assert tpl is not None
                self.assertEqual(
                    tpl.template_id,
                    "bolster-differently-named-artifact-tokens-v1",
                )
                self.assertEqual(
                    tpl.effects,
                    (
                        {
                            "op": "fixed_bolster",
                            "player": "$controller",
                            "amount": DIFFERENTLY_NAMED_ARTIFACT_TOKENS_AMOUNT,
                        },
                    ),
                )
                self.assertEqual(tpl.mechanics, ("bolster", "cr-122-counters"))
                self.assertEqual(
                    tpl.compiled(),
                    (
                        "bolster-differently-named-artifact-tokens-v1",
                        tpl.effects,
                        None,
                        ("bolster", "cr-122-counters"),
                    ),
                )

        # Fixed positive bolster remains unchanged.
        fixed = fixed_bolster_effect_template("Bolster 3.")
        self.assertIsNotNone(fixed)
        assert fixed is not None
        self.assertEqual(fixed.template_id, "bolster-fixed-3-v1")
        self.assertEqual(fixed.effects[0]["amount"], 3)

    def test_negative_nearby_wordings_and_invalid_amounts_fail_closed(self) -> None:
        bad_texts = (
            "",
            "Bolster X.",
            "Bolster 0.",
            "Bolster -1.",
            "Bolster 1 twice.",
            "Target creature bolsters X, where X is the number of differently named artifact tokens you control.",
            "Bolster X, where X is the number of differently named tokens you control.",
            "Bolster X, where X is the number of differently named artifacts you control.",
            "Bolster X, where X is the number of differently named artifact tokens an opponent controls.",
            "Bolster X, where X is the number of artifact tokens you control.",
            "Bolster X, where X is the number of differently named creature tokens you control.",
            "Bolster X, where X is the number of tapped creatures you control.",
            "Bolster X, where X is the number of differently named lands you control.",
            "Bolster X, where X is twice the number of differently named artifact tokens you control.",
            "Bolster X, where X is the number of differently named artifact tokens you control, then draw a card.",
            "Bolster X, where X is the number of differently named artifact tokens you control twice.",
            "Bolster X, where X is the number of differently named artifact tokens you control. (Choose any creature.)",
        )
        for text in bad_texts:
            with self.subTest(text=text):
                self.assertIsNone(fixed_bolster_effect_template(text))

        for bad_amount in (0, -2, True, False, "", "differently_named_tokens"):
            with self.subTest(bad_amount=bad_amount):
                with self.assertRaises(ValueError):
                    FixedBolsterTemplate(bad_amount)

    def test_handler_counting_and_continuation_guards_fail_closed(self) -> None:
        handler = FixedBolsterChoiceHandler()
        rows = (
            _query_row("c1", "Bear", is_token=False, types=("creature",), toughness="2"),
            _query_row("t1", "Treasure Token"),
            _query_row("t2", "Treasure Token"),
            _query_row("t3", "Clue Token"),
            _query_row("t4", "Food Token"),
            _query_row("nontok", "Sol Ring", is_token=False),
            _query_row("nonart", "Beast Token", types=("creature",), toughness="4"),
            _query_row("phased", "Map Token", phased_out=True),
            _query_row("facedown", "Powerstone Token", face_down=True),
            _query_row("opp", "Blood Token", controller="B"),
        )
        query = SnapshotSemanticChoiceQuery(("A", "B"), ("A", "B"), object_rows=rows)
        context = SemanticChoiceContext(
            actor="A",
            stack_ref="S1",
            stack_controller="A",
            stack_label="Dynamic Bolster fixture",
            source_ref="src1",
            card_ref="src1",
            semantic_program_id="fixture:bolster-dynamic",
            semantic_program_version=1,
            query=query,
        )
        effect = {
            "op": "fixed_bolster",
            "player": "A",
            "amount": DIFFERENTLY_NAMED_ARTIFACT_TOKENS_AMOUNT,
        }
        prep = handler.prepare(effect, context)
        self.assertIsNotNone(prep.request)
        assert prep.request is not None
        self.assertIn("to bolster 3.", prep.request.prompt)
        self.assertEqual(prep.continuation_effect["amount"], 3)
        self.assertEqual(
            prep.continuation_effect["_amount_source"],
            DIFFERENTLY_NAMED_ARTIFACT_TOKENS_AMOUNT,
        )

        def _cont(stack_ref: str, cont_effect) -> SemanticChoiceContinuation:
            return SemanticChoiceContinuation(
                handler_id=handler.handler_id,
                handler_version=handler.schema_version,
                stack_ref=stack_ref,
                effect=FrozenMap(cont_effect),
                remaining=(),
                destination=None,
                note="",
                semantic_frame=SemanticChoiceFrame(
                    semantic_program_id="fixture:bolster-dynamic",
                    semantic_program_version=1,
                    stack_object=stack_ref,
                    instruction_pointer=0,
                    controller="A",
                ),
            )

        # Complete with valid choice emits PlaceCountersIntent(amount=3) + RecordChoiceIntent.
        cont = _cont("S1", prep.continuation_effect)
        done = handler.complete(cont, {"objects": ["c1"]}, query)
        self.assertEqual(len(done.intents), 2)
        self.assertIsInstance(done.intents[0], PlaceCountersIntent)
        self.assertEqual(done.intents[0].amount, 3)
        self.assertIsInstance(done.intents[1], RecordChoiceIntent)

        # Zero artifact tokens still offers least-toughness choice, emits RecordChoiceIntent only.
        zero_rows = (_query_row("c1", "Bear", is_token=False, types=("creature",), toughness="2"),)
        zero_query = SnapshotSemanticChoiceQuery(("A", "B"), ("A", "B"), object_rows=zero_rows)
        zero_ctx = SemanticChoiceContext(
            actor="A",
            stack_ref="S2",
            stack_controller="A",
            stack_label="Dynamic Bolster zero",
            source_ref="src1",
            card_ref="src1",
            semantic_program_id="fixture:bolster-dynamic",
            semantic_program_version=1,
            query=zero_query,
        )
        zero_prep = handler.prepare(effect, zero_ctx)
        self.assertIsNotNone(zero_prep.request)
        assert zero_prep.request is not None
        self.assertIn("to bolster 0.", zero_prep.request.prompt)
        zero_done = handler.complete(
            _cont("S2", zero_prep.continuation_effect),
            {"objects": ["c1"]},
            zero_query,
        )
        self.assertEqual(len(zero_done.intents), 1)
        self.assertIsInstance(zero_done.intents[0], RecordChoiceIntent)

        # Malformed effects and continuations fail closed.
        for bad_effect in (
            {**effect, "amount": "differently_named_tokens"},
            {**effect, "amount": 0},
            {**effect, "amount": True},
            {**effect, "player": "B"},
        ):
            with self.subTest(bad_effect=bad_effect):
                with self.assertRaises(SemanticChoiceError):
                    handler.prepare(bad_effect, context)

        # Fixed continuation cannot smuggle amount == 0.
        fixed_zero = {
            k: v for k, v in zero_prep.continuation_effect.items() if k != "_amount_source"
        }
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                _cont("S2", fixed_zero),
                {"objects": ["c1"]},
                zero_query,
            )

        # Dynamic continuation rejects tampered _amount_source or negative/bool amount.
        for bad_patch in (
            {"_amount_source": "other"},
            {"amount": -1},
            {"amount": True},
        ):
            with self.subTest(bad_patch=bad_patch):
                with self.assertRaises(SemanticChoiceError):
                    handler.complete(
                        _cont("S2", {**zero_prep.continuation_effect, **bad_patch}),
                        {"objects": ["c1"]},
                        zero_query,
                    )


class BolsterArtifactNamesRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.rules.capabilities import load_default_capability_registry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Bolster artifact names",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _register_and_stack(self, game, *, actor: str = "A") -> None:
        engine = game.engine
        engine.state.stack.clear()
        engine.semantics.put(
            SemanticProgram(
                key="fixture:bolster-artifact-names",
                label="Bolster distinct artifact tokens fixture",
                effects=[
                    {
                        "op": "fixed_bolster",
                        "player": "$controller",
                        "amount": DIFFERENTLY_NAMED_ARTIFACT_TOKENS_AMOUNT,
                    }
                ],
            )
        )
        source = next(
            card
            for card in engine.state.cards.values()
            if card.controller == actor and card.zone == "battlefield"
        )
        ref = engine._next_ref("S")
        engine.state.stack.append(
            StackItem(
                stack_id=engine._stable_runtime_id("stack", ref),
                ref=ref,
                kind="triggered_ability",
                controller=actor,
                label="Bolster distinct artifact tokens fixture",
                source_object_id=source.object_id,
                semantic_key="fixture:bolster-artifact-names",
                visibility=list(engine.seats),
                context={"source_logical_object_id": source.logical_object_id},
            )
        )
        engine._prepare_stack_resolution()

    @staticmethod
    def _choose(game, seat: str, ref: str):
        return game.act(
            f"pilot:{seat}",
            {
                "action_id": "choose",
                "objects": [ref],
                "plan": "BOLSTER",
                "reason": "Choose a creature tied for least toughness.",
            },
        )

    @staticmethod
    def _create_artifact_token(engine, seat: str, name: str, *, subtype: str) -> str:
        (ref,) = engine.create_token(
            seat,
            name=name,
            characteristics={"type_line": f"Token Artifact \u2014 {subtype}"},
            reason="bolster distinct artifact names fixture",
        )
        return ref

    def _find_card_by_ref(self, engine, ref: str):
        return next(c for c in engine.state.cards.values() if c.ref == ref)

    def test_zero_artifact_tokens_places_zero_counters_even_with_scales(self) -> None:
        game = self.session(80507001)
        engine = game.engine
        bear = self.add(engine, "Grizzly Bears", seat="A", ref="zero-bear")
        try:
            self.add(engine, "Sol Ring", seat="A", ref="nontoken-sol-ring")
            self.add(engine, "Hardened Scales", seat="A", ref="zero-scales")
        except KeyError:
            self.skipTest(f"Fixture card missing in {self.db_path.name}")
        self._create_artifact_token(engine, "B", "Treasure Token", subtype="Treasure")
        self.checkpoint(game)

        self._register_and_stack(game, actor="A")
        reset_session_checkpoint_and_logs(game, engine.state, checkpoint_envelope)
        decision = StateProjector(self.db, engine.state)._decision("pilot:A")
        self.assertIsNotNone(decision)
        self.assertIn("to bolster 0.", engine.state.pending_decision.payload_by_actor["A"]["prompt"])
        self.assertEqual([bear.ref], decision["legal_actions"][0]["choice_schema"]["legal_refs"])

        scenario.accepted_action(self, self._choose, game, "A", bear.ref)
        # CR 122.6 / 614.16: Hardened Scales must NOT turn 0 counters into 1.
        self.assertEqual(0, int(engine.state.cards[bear.object_id].counters.get("+1/+1", 0)))
        expected_hash = authoritative_state_hash(engine.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_no_controlled_creatures_auto_continues(self) -> None:
        game = self.session(80507002)
        engine = game.engine
        try:
            self.add(engine, "Sol Ring", seat="A", ref="noncreature-src")
        except KeyError:
            self.skipTest(f"Sol Ring missing in {self.db_path.name}")
        self._create_artifact_token(engine, "A", "Treasure Token", subtype="Treasure")
        opp_bear = self.add(engine, "Grizzly Bears", seat="B", ref="opp-only-bear")
        self.checkpoint(game)

        self._register_and_stack(game, actor="A")
        self.assertIsNone(engine.state.pending_decision)
        self.assertFalse(engine.state.stack)
        self.assertEqual(0, int(opp_bear.counters.get("+1/+1", 0)))

    def test_distinct_names_ties_illegal_rejection_rollback_and_replay(self) -> None:
        game = self.session(80507003)
        engine = game.engine
        bear_a = self.add(engine, "Grizzly Bears", seat="A", ref="tie-bear-a")
        bear_b = self.add(engine, "Grizzly Bears", seat="A", ref="tie-bear-b")
        bigger = self.add(engine, "Grizzly Bears", seat="A", ref="larger-bear")
        bigger.counters["+1/+1"] = 1  # Effective toughness 3 vs 2.
        try:
            self.add(engine, "Sol Ring", seat="A", ref="ignored-nontoken-artifact")
        except KeyError:
            self.skipTest(f"Sol Ring missing in {self.db_path.name}")

        # 2 Treasures + 1 Clue + 1 Food = 3 distinct artifact token names.
        self._create_artifact_token(engine, "A", "Treasure Token", subtype="Treasure")
        self._create_artifact_token(engine, "A", "Treasure Token", subtype="Treasure")
        self._create_artifact_token(engine, "A", "Clue Token", subtype="Clue")
        self._create_artifact_token(engine, "A", "Food Token", subtype="Food")
        # Non-artifact creature token ignored (4/4 so bears remain tied at toughness 2).
        engine.create_token(
            "A",
            name="Beast Token",
            characteristics={"type_line": "Token Creature \u2014 Beast", "power": "4", "toughness": "4"},
            reason="non-artifact ignored",
        )
        # Phased-out artifact token ignored.
        phased_ref = self._create_artifact_token(engine, "A", "Map Token", subtype="Map")
        self._find_card_by_ref(engine, phased_ref).phased_out = True
        # Opponent artifact tokens ignored.
        self._create_artifact_token(engine, "B", "Blood Token", subtype="Blood")
        self._create_artifact_token(engine, "B", "Powerstone Token", subtype="Powerstone")
        self.checkpoint(game)

        self._register_and_stack(game, actor="A")
        reset_session_checkpoint_and_logs(game, engine.state, checkpoint_envelope)
        decision = StateProjector(self.db, engine.state)._decision("pilot:A")
        self.assertIsNotNone(decision)
        self.assertIn("to bolster 3.", engine.state.pending_decision.payload_by_actor["A"]["prompt"])
        legal_refs = decision["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertEqual(sorted([bear_a.ref, bear_b.ref]), sorted(legal_refs))
        self.assertNotIn(bigger.ref, legal_refs)

        # Privacy check: opponent hand cards stay hidden.
        packet_text = json.dumps(
            packet_without_decision_capability(game.packet("pilot:B", full=True))
        )
        for oid in engine.state.players["A"].zones["hand"]:
            self.assertNotIn(engine.state.cards[oid].ref, packet_text)

        # Illegal choice (higher toughness creature) rejected with rollback hash preserved.
        before_reject_hash = authoritative_state_hash(engine.state)
        scenario.rejected_action_without_message(self, self._choose, game, "A", bigger.ref)
        self.assertEqual(before_reject_hash, authoritative_state_hash(engine.state))

        # Valid choice places 3 +1/+1 counters on chosen tied creature only.
        scenario.accepted_action(self, self._choose, game, "A", bear_b.ref)
        self.assertEqual(3, int(engine.state.cards[bear_b.object_id].counters.get("+1/+1", 0)))
        self.assertEqual(0, int(engine.state.cards[bear_a.object_id].counters.get("+1/+1", 0)))
        self.assertEqual(1, int(engine.state.cards[bigger.object_id].counters.get("+1/+1", 0)))

        expected_hash = authoritative_state_hash(engine.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_hardened_scales_replacement_and_replay(self) -> None:
        game = self.session(80507004)
        engine = game.engine
        bear = self.add(engine, "Grizzly Bears", seat="A", ref="scales-bear")
        try:
            self.add(engine, "Hardened Scales", seat="A", ref="scales-ench")
        except KeyError:
            self.skipTest(f"Hardened Scales missing in {self.db_path.name}")
        self._create_artifact_token(engine, "A", "Treasure Token", subtype="Treasure")
        self._create_artifact_token(engine, "A", "Treasure Token", subtype="Treasure")
        self._create_artifact_token(engine, "A", "Clue Token", subtype="Clue")
        self._create_artifact_token(engine, "A", "Food Token", subtype="Food")
        self.checkpoint(game)

        self._register_and_stack(game, actor="A")
        reset_session_checkpoint_and_logs(game, engine.state, checkpoint_envelope)
        scenario.accepted_action(self, self._choose, game, "A", bear.ref)
        # 3 distinct artifact tokens + 1 from Hardened Scales = 4.
        self.assertEqual(4, int(engine.state.cards[bear.object_id].counters.get("+1/+1", 0)))
        expected_hash = authoritative_state_hash(engine.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_toughness_mutation_before_choice_rolls_back(self) -> None:
        game = self.session(80507005)
        engine = game.engine
        bear_a = self.add(engine, "Grizzly Bears", seat="A", ref="snap-bear-a")
        bear_b = self.add(engine, "Grizzly Bears", seat="A", ref="snap-bear-b")
        self._create_artifact_token(engine, "A", "Treasure Token", subtype="Treasure")
        self.checkpoint(game)

        self._register_and_stack(game, actor="A")
        bear_b.counters["+1/+1"] = 1
        before_hash = authoritative_state_hash(engine.state)
        rejected = scenario.rejected_action_without_message(self, self._choose, game, "A", bear_a.ref)
        self.assertIn("effective toughness changed", rejected.summary)
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))
        self.assertEqual(0, int(engine.state.cards[bear_a.object_id].counters.get("+1/+1", 0)))


if __name__ == "__main__":
    unittest.main()
