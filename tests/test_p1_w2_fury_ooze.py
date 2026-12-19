"""P1-7 card tests: Descendants' Fury (#5) and Kinetic Ooze (#6)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY
from quorune.rules.descendants_fury import (
    CAPABILITY as FURY_CAP,
    MARKER_FIELD as FURY_MARKER,
    SACRIFICE_OPERATION as FURY_SAC_OP,
    effect_spec as fury_effect_spec,
    execute_descendants_fury_sacrifice_and_reveal,
    extract_batch_participants,
    prepare_descendants_fury,
    shares_creature_type,
)
from quorune.rules.kinetic_ooze import (
    CAPABILITY as OOZE_CAP,
    MARKER_FIELD as OOZE_MARKER,
    effect_spec as ooze_effect_spec,
    execute_kinetic_ooze_etb,
    resolve_x_value,
)
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.descendants_fury import DescendantsFurySacrificeChoiceHandler
from quorune.semantic_choices.model import (
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoiceFrame,
)
from quorune.semantic_runtime.stack_instruction_preparation import _prepare_source_bound_effect


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(__file__).resolve().parent.parent / "scratch" / "P1_7_capabilities.json"


def _extended_registry() -> CapabilityRegistry:
    raw = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    existing = {row["id"] for row in raw["capabilities"]}
    for entry in frag["capabilities"]:
        if entry["id"] not in existing:
            raw["capabilities"].append(entry)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "caps.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        reg = CapabilityRegistry.from_path(path)
        reg.mark_evidence_verified("0" * 64)
        return reg


def _make_continuation(handler, eff):
    return SemanticChoiceContinuation(
        handler_id=handler.handler_id,
        handler_version=1,
        stack_ref="S:P17",
        effect=eff,
        remaining=(),
        destination=None,
        note="P1-7",
        semantic_frame=SemanticChoiceFrame(
            semantic_program_id="prog:p17",
            semantic_program_version=1,
            stack_object="S:P17",
            instruction_pointer=0,
            controller="A",
        ),
    )


class P1W2FuryOozeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(str(PINNED_DB))
        cls.pinned_db = cls.db
        cls.ext_registry = _extended_registry()
        cls.deck = DeckDefinition("P17", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 59),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def _place_card(
        self,
        engine,
        name: str,
        *,
        seat: str,
        zone: str,
        ref: str,
        counters: dict[str, int] | None = None,
        metadata: dict | None = None,
    ) -> CardInstance:
        rec = self.pinned_db.lookup(name, fuzzy=False)
        assert rec is not None, f"Card not found in pinned DB: {name}"
        oid = f"fixture:{ref}"
        card = CardInstance(
            object_id=oid,
            ref=ref,
            owner=seat,
            controller=seat,
            zone=zone,
            oracle_id=rec.oracle_id,
            printed_name=rec.name,
            counters=dict(counters or {}),
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if zone in ("battlefield", "graveyard", "stack", "exile") else [seat],
            revealed_to=list(engine.seats) if zone in ("battlefield", "graveyard", "stack", "exile") else [seat],
        )
        engine.state.cards[oid] = card
        engine.state.players[seat].zones[zone].append(oid)
        return card

    # --- Compilation & Registry ---

    def test_p1_7_fury_compiles_exact_with_extended_registry(self):
        rec = self.pinned_db.lookup("Descendants' Fury")
        ir = compile_oracle_card(
            rec,
            capability_registry=self.ext_registry,
            capability_profile="commander_duel",
        )
        self.assertEqual("exact", ir.status)
        self.assertEqual(1, len(ir.faces))
        nodes = ir.faces[0].nodes
        self.assertEqual(1, len(nodes))
        self.assertTrue(nodes[0].exact)
        self.assertEqual("triggered_ability", nodes[0].kind)
        self.assertEqual("damage.dealt", nodes[0].event)
        self.assertEqual("descendants-fury-combat-sacrifice-reveal-v1", nodes[0].template_id)
        self.assertIn(FURY_CAP, nodes[0].capability_dependencies)
        self.assertIn("one_or_more_event_batch", nodes[0].runtime_coverage)

    def test_p1_7_ooze_compiles_exact_with_extended_registry(self):
        rec = self.pinned_db.lookup("Kinetic Ooze")
        ir = compile_oracle_card(
            rec,
            capability_registry=self.ext_registry,
            capability_profile="commander_duel",
        )
        self.assertEqual("exact", ir.status)
        nodes = ir.faces[0].nodes
        self.assertEqual(2, len(nodes))
        self.assertTrue(nodes[0].exact)
        self.assertEqual("dynamic-self-entry-counter-v1", nodes[0].template_id)
        self.assertTrue(nodes[1].exact)
        self.assertEqual("triggered_ability", nodes[1].kind)
        self.assertEqual("permanent.enter.self", nodes[1].event)
        self.assertEqual("kinetic-ooze-etb-x-thresholds-v1", nodes[1].template_id)
        self.assertIn(OOZE_CAP, nodes[1].capability_dependencies)

    def test_p1_7_fury_choice_handler_is_registered(self):
        registry = default_semantic_choice_registry()
        handler = registry._by_operation[FURY_SAC_OP]
        self.assertIsInstance(handler, DescendantsFurySacrificeChoiceHandler)

    # --- Descendants' Fury ---

    def test_p1_7_fury_batch_sacrifice_and_shared_type_reveal(self):
        game = self.session(20261701)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            fury = self._place_card(engine, "Descendants' Fury", seat="A", zone="battlefield", ref="DF_SRC")
            # Two Bears dealt combat damage in the same batch.
            b1 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="DF_B1")
            b2 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="DF_B2")
            # Set up library (index -1 is top): Plains, Llanowar Elves, Runeclaw Bear, Forest
            engine.state.players["A"].zones["library"].clear()
            c_bot = self._place_card(engine, "Forest", seat="A", zone="library", ref="DF_L_BOT")
            c_hit = self._place_card(engine, "Runeclaw Bear", seat="A", zone="library", ref="DF_L_HIT")
            c_miss2 = self._place_card(engine, "Llanowar Elves", seat="A", zone="library", ref="DF_L_MISS2")
            c_miss1 = self._place_card(engine, "Plains", seat="A", zone="library", ref="DF_L_MISS1")

            item = StackItem(
                stack_id="df-1",
                ref="S:DF1",
                kind="triggered_ability",
                controller="A",
                label="Descendants' Fury",
                card_object_id=fury.object_id,
                context={
                    "currently_resolving": True,
                    "batch_sources": [b1.ref, b2.ref],
                },
            )
            participants = extract_batch_participants(engine, item)
            self.assertEqual((b1.ref, b2.ref), participants)

            receipt = execute_descendants_fury_sacrifice_and_reveal(
                engine, item, chosen_ref=b1.ref, instruction_pointer=0,
            )
            self.assertEqual(b1.ref, receipt["sacrificed"])
            self.assertEqual("graveyard", b1.zone)
            self.assertEqual("battlefield", b2.zone)  # Only ONE sacrificed
            self.assertEqual(c_hit.ref, receipt["put_onto_battlefield"])
            self.assertEqual("battlefield", c_hit.zone)
            self.assertEqual((c_miss1.ref, c_miss2.ref, c_hit.ref), receipt["revealed"])
            # Missed cards are at the bottom of the library, Forest remains on top.
            lib = engine.state.players["A"].zones["library"]
            self.assertEqual(3, len(lib))
            self.assertEqual(c_bot.object_id, lib[-1])
            self.assertEqual({c_miss1.object_id, c_miss2.object_id}, set(lib[:2]))
        finally:
            engine.card_db = orig_db

    def test_p1_7_fury_decline_does_not_sacrifice_or_reveal(self):
        game = self.session(20261702)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            fury = self._place_card(engine, "Descendants' Fury", seat="A", zone="battlefield", ref="DFD_SRC")
            b1 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="DFD_B1")
            item = StackItem(
                stack_id="df-dec",
                ref="S:DFD",
                kind="triggered_ability",
                controller="A",
                label="Descendants' Fury",
                card_object_id=fury.object_id,
                context={"batch_sources": [b1.ref], "descendants_fury_decline": True},
            )
            prepared = prepare_descendants_fury(engine, item, fury_effect_spec(), instruction_pointer=0)
            self.assertIsNone(prepared["receipt"]["sacrificed"])
            self.assertEqual((), prepared["receipt"]["revealed"])
            self.assertEqual("battlefield", b1.zone)
        finally:
            engine.card_db = orig_db

    def test_p1_7_fury_rejects_non_participant_and_dead_participant(self):
        game = self.session(20261703)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            fury = self._place_card(engine, "Descendants' Fury", seat="A", zone="battlefield", ref="DFN_SRC")
            b1 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="DFN_B1")
            bystander = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="DFN_BY")
            dead = self._place_card(engine, "Llanowar Elves", seat="A", zone="graveyard", ref="DFN_DEAD")

            item = StackItem(
                stack_id="df-neg",
                ref="S:DFN",
                kind="triggered_ability",
                controller="A",
                label="Descendants' Fury",
                card_object_id=fury.object_id,
                context={"batch_sources": [b1.ref, dead.ref]},
            )
            self.assertEqual((b1.ref,), extract_batch_participants(engine, item))
            with self.assertRaises(GameRuleError):
                execute_descendants_fury_sacrifice_and_reveal(engine, item, chosen_ref=bystander.ref)
            with self.assertRaises(GameRuleError):
                execute_descendants_fury_sacrifice_and_reveal(engine, item, chosen_ref=dead.ref)
        finally:
            engine.card_db = orig_db

    def test_p1_7_fury_changeling_matches_typed_creature(self):
        self.assertTrue(shares_creature_type(frozenset(), True, frozenset({"bear"}), False))
        self.assertTrue(shares_creature_type(frozenset({"elf"}), False, frozenset(), True))
        self.assertTrue(shares_creature_type(frozenset(), True, frozenset(), True))
        self.assertFalse(shares_creature_type(frozenset(), False, frozenset({"bear"}), False))
        self.assertFalse(shares_creature_type(frozenset({"elf"}), False, frozenset({"bear"}), False))

    def test_p1_7_fury_typeless_sacrifice_bottoms_entire_library(self):
        game = self.session(20261704)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            fury = self._place_card(engine, "Descendants' Fury", seat="A", zone="battlefield", ref="DFT_SRC")
            # A creature card with no matching creature types in library (no bears in library).
            b1 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="DFT_B1")
            engine.state.players["A"].zones["library"].clear()
            c1 = self._place_card(engine, "Plains", seat="A", zone="library", ref="DFT_L1")
            c2 = self._place_card(engine, "Llanowar Elves", seat="A", zone="library", ref="DFT_L2")
            c3 = self._place_card(engine, "Mountain", seat="A", zone="library", ref="DFT_L3")

            item = StackItem(
                stack_id="df-nohit",
                ref="S:DFNO",
                kind="triggered_ability",
                controller="A",
                label="Descendants' Fury",
                card_object_id=fury.object_id,
                context={"batch_sources": [b1.ref]},
            )
            receipt = execute_descendants_fury_sacrifice_and_reveal(
                engine, item, chosen_ref=b1.ref, instruction_pointer=0,
            )
            self.assertIsNone(receipt["put_onto_battlefield"])
            self.assertEqual((c3.ref, c2.ref, c1.ref), receipt["revealed"])
            self.assertEqual(3, len(engine.state.players["A"].zones["library"]))
            self.assertEqual(3, len(receipt["bottomed"]))
        finally:
            engine.card_db = orig_db

    def test_p1_7_fury_choice_handler_prepare_and_complete(self):
        handler = DescendantsFurySacrificeChoiceHandler()
        objs = {
            "C1": SimpleNamespace(ref="C1", controller="A", types=("creature",)),
            "C2": SimpleNamespace(ref="C2", controller="A", types=("creature",)),
            "DEAD": None,
        }
        query = SimpleNamespace(object=lambda ref, zones=(): objs.get(ref))
        ctx = SemanticChoiceContext(
            actor="A",
            stack_ref="S:P17",
            stack_controller="A",
            stack_label="Descendants' Fury",
            source_ref="C:src",
            card_ref=None,
            semantic_program_id="prog:p17",
            semantic_program_version=1,
            query=query,
        )
        prep = handler.prepare({"op": FURY_SAC_OP, "player": "A", "candidates": ("C1", "C2", "DEAD")}, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(("decline", "C1", "C2"), prep.request.choice.legal_values)

        cont = _make_continuation(handler, prep.continuation_effect)
        done_decline = handler.complete(cont, {"creature": "decline"}, query)
        self.assertEqual((), done_decline.prepend_effects)

        done_pick = handler.complete(cont, {"creature": "C1"}, query)
        self.assertEqual("C1", done_pick.prepend_effects[0]["chosen_ref"])

        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"creature": "NOT_A_CAND"}, query)

    def test_p1_7_fury_random_bottom_order_is_snapshot_deterministic(self):
        game = self.session(20261705)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            fury = self._place_card(engine, "Descendants' Fury", seat="A", zone="battlefield", ref="DFH_SRC")
            b1 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="DFH_B1")
            engine.state.players["A"].zones["library"].clear()
            self._place_card(engine, "Forest", seat="A", zone="library", ref="DFH_L1")
            self._place_card(engine, "Plains", seat="A", zone="library", ref="DFH_L2")
            self._place_card(engine, "Mountain", seat="A", zone="library", ref="DFH_L3")

            baseline = engine.state.transaction_snapshot()
            hashes = []
            for _ in range(2):
                engine.state = baseline.transaction_snapshot()
                item = StackItem(
                    stack_id="df-det",
                    ref="S:DFDET",
                    kind="triggered_ability",
                    controller="A",
                    label="Descendants' Fury",
                    card_object_id=fury.object_id,
                    context={"batch_sources": [b1.ref]},
                )
                execute_descendants_fury_sacrifice_and_reveal(
                    engine, item, chosen_ref=b1.ref, instruction_pointer=0,
                )
                hashes.append(authoritative_state_hash(engine.state))
            self.assertEqual(hashes[0], hashes[1])
        finally:
            engine.card_db = orig_db

    # --- Kinetic Ooze ---

    def test_p1_7_ooze_x2_destroys_only_mv_le_x(self):
        game = self.session(20261710)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            ooze = self._place_card(
                engine, "Kinetic Ooze", seat="A", zone="battlefield", ref="KO2_SRC",
                counters={"+1/+1": 2}, metadata={"chosen_x": 2},
            )
            opp = next(s for s in engine.active_seats if s != "A")
            sol_ring = self._place_card(engine, "Sol Ring", seat=opp, zone="battlefield", ref="KO2_SR")  # MV 1
            hand_before = len(engine.state.players["A"].zones["hand"])

            item = StackItem(
                stack_id="ko-2",
                ref="S:KO2",
                kind="triggered_ability",
                controller="A",
                label="Kinetic Ooze",
                card_object_id=ooze.object_id,
                context={"currently_resolving": True, "chosen_x": 2, "source_object_id": ooze.object_id},
            )
            res = execute_kinetic_ooze_etb(engine, item, {**ooze_effect_spec(), "destroy_target": sol_ring.ref})
            self.assertEqual(2, res["receipt"]["x"])
            self.assertEqual(sol_ring.ref, res["receipt"]["destroyed"])
            self.assertEqual("graveyard", sol_ring.zone)
            self.assertFalse(res["receipt"]["drew_card"])
            self.assertEqual(hand_before, len(engine.state.players["A"].zones["hand"]))
            self.assertEqual({}, res["receipt"]["doubled"])
        finally:
            engine.card_db = orig_db

    def test_p1_7_ooze_x5_destroys_and_draws_without_doubling(self):
        game = self.session(20261711)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            ooze = self._place_card(
                engine, "Kinetic Ooze", seat="A", zone="battlefield", ref="KO5_SRC",
                counters={"+1/+1": 5}, metadata={"chosen_x": 5},
            )
            other = self._place_card(
                engine, "Grizzly Bears", seat="A", zone="battlefield", ref="KO5_BEAR",
                counters={"+1/+1": 3},
            )
            opp = next(s for s in engine.active_seats if s != "A")
            # Ensure player A has a card to draw.
            self._place_card(engine, "Forest", seat="A", zone="library", ref="KO5_LIB")
            hand_before = len(engine.state.players["A"].zones["hand"])

            item = StackItem(
                stack_id="ko-5",
                ref="S:KO5",
                kind="triggered_ability",
                controller="A",
                label="Kinetic Ooze",
                card_object_id=ooze.object_id,
                context={"currently_resolving": True, "chosen_x": 5, "source_object_id": ooze.object_id},
            )
            # No destroy target (up to one), double_targets passed but X=5 < 10 so ignored!
            res = execute_kinetic_ooze_etb(
                engine, item, {**ooze_effect_spec(), "double_targets": [other.ref]},
            )
            self.assertIsNone(res["receipt"]["destroyed"])
            self.assertTrue(res["receipt"]["drew_card"])
            self.assertEqual(hand_before + 1, len(engine.state.players["A"].zones["hand"]))
            self.assertEqual(3, other.counters["+1/+1"])
            self.assertEqual({}, res["receipt"]["doubled"])
        finally:
            engine.card_db = orig_db

    def test_p1_7_ooze_x10_doubles_other_target_creatures(self):
        game = self.session(20261712)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            ooze = self._place_card(
                engine, "Kinetic Ooze", seat="A", zone="battlefield", ref="KO10_SRC",
                counters={"+1/+1": 10}, metadata={"chosen_x": 10},
            )
            b1 = self._place_card(
                engine, "Grizzly Bears", seat="A", zone="battlefield", ref="KO10_B1",
                counters={"+1/+1": 4},
            )
            b2 = self._place_card(
                engine, "Llanowar Elves", seat="A", zone="battlefield", ref="KO10_B2",
                counters={"+1/+1": 0},
            )
            opp = next(s for s in engine.active_seats if s != "A")
            sr = self._place_card(engine, "Sol Ring", seat=opp, zone="battlefield", ref="KO10_SR")
            self._place_card(engine, "Forest", seat="A", zone="library", ref="KO10_LIB")
            hand_before = len(engine.state.players["A"].zones["hand"])

            item = StackItem(
                stack_id="ko-10",
                ref="S:KO10",
                kind="triggered_ability",
                controller="A",
                label="Kinetic Ooze",
                card_object_id=ooze.object_id,
                context={"currently_resolving": True, "chosen_x": 10, "source_object_id": ooze.object_id},
            )
            prepared, result = _prepare_source_bound_effect(
                engine,
                item,
                {**ooze_effect_spec(), "destroy_target": sr.ref, "double_targets": [b1.ref, b2.ref]},
                0,
            )
            self.assertTrue(prepared)
            self.assertEqual(sr.ref, result["receipt"]["destroyed"])
            self.assertTrue(result["receipt"]["drew_card"])
            self.assertEqual(hand_before + 1, len(engine.state.players["A"].zones["hand"]))
            self.assertEqual(8, b1.counters["+1/+1"])
            self.assertEqual(0, b2.counters.get("+1/+1", 0))
            self.assertEqual(10, ooze.counters["+1/+1"])  # Self untouched
        finally:
            engine.card_db = orig_db

    def test_p1_7_ooze_rejects_mv_greater_than_x_and_self_double(self):
        game = self.session(20261713)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            ooze = self._place_card(
                engine, "Kinetic Ooze", seat="A", zone="battlefield", ref="KON_SRC",
                counters={"+1/+1": 10}, metadata={"chosen_x": 10},
            )
            opp = next(s for s in engine.active_seats if s != "A")
            sr = self._place_card(engine, "Sol Ring", seat=opp, zone="battlefield", ref="KON_SR")  # MV 1

            # X = 0 rejects MV 1 target
            item0 = StackItem(
                stack_id="ko-n0",
                ref="S:KON0",
                kind="triggered_ability",
                controller="A",
                label="Kinetic Ooze",
                card_object_id=ooze.object_id,
                context={"chosen_x": 0, "source_object_id": ooze.object_id},
            )
            with self.assertRaises(GameRuleError):
                execute_kinetic_ooze_etb(engine, item0, {**ooze_effect_spec(), "destroy_target": sr.ref})

            # X = 10 rejects doubling self
            item10 = StackItem(
                stack_id="ko-n10",
                ref="S:KON10",
                kind="triggered_ability",
                controller="A",
                label="Kinetic Ooze",
                card_object_id=ooze.object_id,
                context={"chosen_x": 10, "source_object_id": ooze.object_id},
            )
            with self.assertRaises(GameRuleError):
                execute_kinetic_ooze_etb(engine, item10, {**ooze_effect_spec(), "double_targets": [ooze.ref]})
        finally:
            engine.card_db = orig_db

    def test_p1_7_ooze_indestructible_artifact_survives(self):
        game = self.session(20261714)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            ooze = self._place_card(
                engine, "Kinetic Ooze", seat="A", zone="battlefield", ref="KOI_SRC",
                counters={"+1/+1": 3}, metadata={"chosen_x": 3},
            )
            opp = next(s for s in engine.active_seats if s != "A")
            ind = self._place_card(engine, "Darksteel Citadel", seat=opp, zone="battlefield", ref="KOI_DC")  # MV 0, indestructible
            item = StackItem(
                stack_id="ko-ind",
                ref="S:KOI",
                kind="triggered_ability",
                controller="A",
                label="Kinetic Ooze",
                card_object_id=ooze.object_id,
                context={"chosen_x": 3, "source_object_id": ooze.object_id},
            )
            res = execute_kinetic_ooze_etb(engine, item, {**ooze_effect_spec(), "destroy_target": ind.ref})
            self.assertIsNone(res["receipt"]["destroyed"])
            self.assertEqual("battlefield", ind.zone)
        finally:
            engine.card_db = orig_db

    def test_p1_7_ooze_x10_state_hash_determinism(self):
        game = self.session(20261715)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            ooze = self._place_card(
                engine, "Kinetic Ooze", seat="A", zone="battlefield", ref="KOH_SRC",
                counters={"+1/+1": 10}, metadata={"chosen_x": 10},
            )
            b1 = self._place_card(
                engine, "Grizzly Bears", seat="A", zone="battlefield", ref="KOH_B1",
                counters={"+1/+1": 3},
            )
            self._place_card(engine, "Forest", seat="A", zone="library", ref="KOH_LIB")
            baseline = engine.state.transaction_snapshot()
            hashes = []
            for _ in range(2):
                engine.state = baseline.transaction_snapshot()
                item = StackItem(
                    stack_id="ko-det",
                    ref="S:KOH",
                    kind="triggered_ability",
                    controller="A",
                    label="Kinetic Ooze",
                    card_object_id=ooze.object_id,
                    context={"chosen_x": 10, "source_object_id": ooze.object_id},
                )
                execute_kinetic_ooze_etb(engine, item, {**ooze_effect_spec(), "double_targets": [b1.ref]})
                hashes.append(authoritative_state_hash(engine.state))
            self.assertEqual(hashes[0], hashes[1])
        finally:
            engine.card_db = orig_db


if __name__ == "__main__":
    unittest.main()
