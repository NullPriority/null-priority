"""P1-13 card tests: Lazav, Dimir Mastermind (#39) and Thousand Moons Smithy // Barracks of the Thousand (#176)."""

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
from quorune.rules.lazav_dimir_mastermind import (
    CAPABILITY as LAZAV_CAP,
    COPY_OPERATION as LAZAV_COPY_OP,
    LAZAV_NAME,
    LAZAV_TRIGGER_TEXT,
    apply_lazav_copy,
    effect_spec as lazav_effect_spec,
)
from quorune.rules.thousand_moons_smithy import (
    BACK_FACE,
    CAPABILITY_FRONT as SMITHY_CAP,
    FRONT_FACE,
    GNOME_TOKEN_NAME,
    TRANSFORM_OPERATION as SMITHY_TRANSFORM_OP,
    count_artifacts_and_or_creatures,
    create_gnome_soldier_token,
    etb_effect_spec as smithy_etb_effect_spec,
    execute_smithy_tap_five_transform,
    gnome_soldier_power_toughness,
    main_phase_effect_spec as smithy_main_effect_spec,
    refresh_gnome_soldier_tokens,
)
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.lazav_dimir_mastermind import LazavCopyChoiceHandler
from quorune.semantic_choices.model import (
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoiceFrame,
)
from quorune.semantic_choices.thousand_moons_smithy import ThousandMoonsSmithyTransformChoiceHandler
from quorune.semantic_runtime.stack_instruction_preparation import _prepare_source_bound_effect


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(__file__).resolve().parent.parent / "scratch" / "P1_13_capabilities.json"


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
        stack_ref="S:P113",
        effect=eff,
        remaining=(),
        destination=None,
        note="P1-13",
        semantic_frame=SemanticChoiceFrame(
            semantic_program_id="prog:p113",
            semantic_program_version=1,
            stack_object="S:P113",
            instruction_pointer=0,
            controller="A",
        ),
    )


def _make_context(query, *, actor="A", source_ref="C:1", stack_label="P1-13"):
    return SemanticChoiceContext(
        actor=actor,
        stack_ref="S:P113",
        stack_controller=actor,
        stack_label=stack_label,
        source_ref=source_ref,
        card_ref=source_ref,
        semantic_program_id="prog:p113",
        semantic_program_version=1,
        query=query,
    )


class P1W2LazavSmithyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(str(PINNED_DB))
        cls.pinned_db = cls.db
        cls.ext_registry = _extended_registry()
        cls.deck = DeckDefinition(
            "P113",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 59),
            ],
            ["Isamaru, Hound of Konda"],
        )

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
        tapped: bool = False,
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
            tapped=tapped,
            active_face=(rec.faces[0]["name"] if rec.faces else None),
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if zone in ("battlefield", "graveyard", "stack", "exile") else [seat],
            revealed_to=list(engine.seats) if zone in ("battlefield", "graveyard", "stack", "exile") else [seat],
        )
        engine.state.cards[oid] = card
        engine.state.players[seat].zones[zone].append(oid)
        return card

    # ------------------------------------------------------------------
    # Lazav, Dimir Mastermind (#39)
    # ------------------------------------------------------------------

    def test_p1_13_lazav_compiles_exact_with_extended_registry(self):
        rec = self.pinned_db.lookup("Lazav, Dimir Mastermind", fuzzy=False)
        self.assertIsNotNone(rec)
        ir = compile_oracle_card(
            rec,
            capability_registry=self.ext_registry,
            capability_profile="commander_duel",
        )
        self.assertEqual(len(ir.faces), 1)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 2)
        copy_node = face.nodes[1]
        self.assertEqual(copy_node.template_id, "lazav-dimir-mastermind-graveyard-copy-v1")
        self.assertTrue(copy_node.lowerable)
        self.assertTrue(copy_node.exact)
        self.assertEqual(copy_node.event, "card.enter_graveyard")
        self.assertIn(LAZAV_CAP, copy_node.capability_dependencies)
        self.assertEqual(copy_node.residual_ids, ())

    def test_p1_13_lazav_copies_opponent_graveyard_creature_with_exceptions(self):
        game = self.session(20261301)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            lazav = self._place_card(engine, "Lazav, Dimir Mastermind", seat="A", zone="battlefield", ref="LZ_SRC")
            opp_creature = self._place_card(engine, "Serra Angel", seat="B", zone="graveyard", ref="LZ_SA")

            receipt = apply_lazav_copy(engine, lazav, opp_creature, accept=True)
            self.assertTrue(receipt["copied"])
            self.assertEqual(receipt["name"], LAZAV_NAME)
            self.assertIn("Legendary", receipt["type_line"])
            self.assertIn("Creature", receipt["type_line"])
            self.assertIn("Angel", receipt["type_line"])
            self.assertIn("Hexproof", receipt["keywords"])
            self.assertIn("Flying", receipt["keywords"])
            self.assertTrue(receipt["retained_ability"])

            effective = engine._effective_card_data(lazav)
            self.assertEqual(effective["name"], LAZAV_NAME)
            self.assertIn("Legendary", effective["type_line"])
            self.assertIn("Angel", effective["type_line"])
            kws = {str(k).casefold() for k in (effective.get("keywords") or ())}
            self.assertIn("hexproof", kws)
            self.assertIn("flying", kws)
            self.assertEqual(str(effective.get("power")), "4")
            self.assertEqual(str(effective.get("toughness")), "4")
            self.assertIn(LAZAV_TRIGGER_TEXT, effective.get("oracle_text", ""))
        finally:
            engine.card_db = orig_db

    def test_p1_13_lazav_retains_ability_and_can_copy_again(self):
        game = self.session(20261302)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            lazav = self._place_card(engine, "Lazav, Dimir Mastermind", seat="A", zone="battlefield", ref="LZ2_SRC")
            first = self._place_card(engine, "Serra Angel", seat="B", zone="graveyard", ref="LZ2_SA")
            second = self._place_card(engine, "Grizzly Bears", seat="B", zone="graveyard", ref="LZ2_GB")

            r1 = apply_lazav_copy(engine, lazav, first, accept=True)
            self.assertTrue(r1["copied"])
            self.assertEqual(lazav.annotations["lazav_copy_count"], 1)

            r2 = apply_lazav_copy(engine, lazav, second, accept=True)
            self.assertTrue(r2["copied"])
            self.assertEqual(lazav.annotations["lazav_copy_count"], 2)
            effective = engine._effective_card_data(lazav)
            self.assertEqual(effective["name"], LAZAV_NAME)
            self.assertIn("Bear", effective["type_line"])
            self.assertIn("Legendary", effective["type_line"])
            self.assertEqual(str(effective.get("power")), "2")
            self.assertEqual(str(effective.get("toughness")), "2")
            kws = {str(k).casefold() for k in (effective.get("keywords") or ())}
            self.assertIn("hexproof", kws)
            self.assertNotIn("flying", kws)
        finally:
            engine.card_db = orig_db

    def test_p1_13_lazav_rejects_own_graveyard_and_non_creature(self):
        game = self.session(20261303)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            lazav = self._place_card(engine, "Lazav, Dimir Mastermind", seat="A", zone="battlefield", ref="LZ3_SRC")
            own_creature = self._place_card(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="LZ3_OWN")
            opp_land = self._place_card(engine, "Plains", seat="B", zone="graveyard", ref="LZ3_LAND")

            with self.assertRaises(GameRuleError):
                apply_lazav_copy(engine, lazav, own_creature, accept=True)

            receipt = apply_lazav_copy(engine, lazav, opp_land, accept=True)
            self.assertFalse(receipt["copied"])
            self.assertEqual(receipt["reason"], "not_a_creature_card")
        finally:
            engine.card_db = orig_db

    def test_p1_13_lazav_decline_leaves_original_characteristics(self):
        game = self.session(20261304)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            lazav = self._place_card(engine, "Lazav, Dimir Mastermind", seat="A", zone="battlefield", ref="LZ4_SRC")
            opp_creature = self._place_card(engine, "Serra Angel", seat="B", zone="graveyard", ref="LZ4_SA")

            receipt = apply_lazav_copy(engine, lazav, opp_creature, accept=False)
            self.assertFalse(receipt["copied"])
            self.assertEqual(receipt["reason"], "declined")
            self.assertNotIn("copy_overrides", lazav.annotations or {})
        finally:
            engine.card_db = orig_db

    def test_p1_13_lazav_prepare_dispatch_roundtrip(self):
        game = self.session(20261305)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            lazav = self._place_card(engine, "Lazav, Dimir Mastermind", seat="A", zone="battlefield", ref="LZ5_SRC")
            opp_creature = self._place_card(engine, "Grizzly Bears", seat="B", zone="graveyard", ref="LZ5_GB")
            item = StackItem(
                stack_id="lz-prep",
                ref="S:LAZAV1",
                kind="triggered_ability",
                controller="A",
                label="Lazav, Dimir Mastermind",
                card_object_id=lazav.object_id,
                context={
                    "source_object_id": lazav.object_id,
                    "card_object_id": opp_creature.object_id,
                },
            )
            handled, out = _prepare_source_bound_effect(engine, item, lazav_effect_spec(), 0)
            self.assertTrue(handled)
            self.assertEqual(out["op"], LAZAV_COPY_OP)
            self.assertEqual(out["copied_ref"], opp_creature.ref)

            handled2, out2 = _prepare_source_bound_effect(
                engine, item, {**lazav_effect_spec(), "accept": True}, 0
            )
            self.assertTrue(handled2)
            self.assertTrue(out2["receipt"]["copied"])
            self.assertEqual(out2["receipt"]["name"], LAZAV_NAME)
        finally:
            engine.card_db = orig_db

    def test_p1_13_lazav_choice_handler_prepare_and_complete(self):
        registry = default_semantic_choice_registry()
        handler = registry._by_operation[LAZAV_COPY_OP]
        self.assertIsInstance(handler, LazavCopyChoiceHandler)

        context = _make_context(None, stack_label="Lazav, Dimir Mastermind")
        prep = handler.prepare(
            {"op": LAZAV_COPY_OP, "player": "A", "source_ref": "C:1", "copied_ref": "C:2", "copied_name": "Serra Angel"},
            context,
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, ("copy", "decline"))

        cont = _make_continuation(handler, prep.continuation_effect)
        done_copy = handler.complete(cont, {"decision": "copy"}, None)
        self.assertTrue(done_copy.prepend_effects[0]["accept"])
        done_decline = handler.complete(cont, {"decision": "decline"}, None)
        self.assertFalse(done_decline.prepend_effects[0]["accept"])
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"decision": "invalid"}, None)

    def test_p1_13_lazav_state_hash_deterministic_after_copy(self):
        game = self.session(20261306)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            lazav = self._place_card(engine, "Lazav, Dimir Mastermind", seat="A", zone="battlefield", ref="LZH_SRC")
            opp = self._place_card(engine, "Serra Angel", seat="B", zone="graveyard", ref="LZH_SA")
            baseline = engine.state.transaction_snapshot()
            hashes = []
            for _ in range(2):
                engine.state = baseline.transaction_snapshot()
                l_card = engine.state.cards[lazav.object_id]
                o_card = engine.state.cards[opp.object_id]
                apply_lazav_copy(engine, l_card, o_card, accept=True)
                hashes.append(authoritative_state_hash(engine.state))
        finally:
            engine.card_db = orig_db
        self.assertEqual(hashes[0], hashes[1])

    # ------------------------------------------------------------------
    # Thousand Moons Smithy // Barracks of the Thousand (#176)
    # ------------------------------------------------------------------

    def test_p1_13_smithy_front_compiles_exact_back_trigger_deferred(self):
        rec = self.pinned_db.lookup("Thousand Moons Smithy // Barracks of the Thousand", fuzzy=False)
        self.assertIsNotNone(rec)
        ir = compile_oracle_card(
            rec,
            capability_registry=self.ext_registry,
            capability_profile="commander_duel",
        )
        self.assertEqual(len(ir.faces), 2)
        front = ir.faces[0]
        self.assertEqual(front.face_name, FRONT_FACE)
        self.assertEqual(len(front.nodes), 2)
        self.assertEqual(front.nodes[0].template_id, "thousand-moons-smithy-etb-gnome-v1")
        self.assertTrue(front.nodes[0].exact)
        self.assertEqual(front.nodes[1].template_id, "thousand-moons-smithy-main-transform-v1")
        self.assertTrue(front.nodes[1].exact)
        self.assertEqual(front.residuals, ())
        self.assertIn(SMITHY_CAP, front.nodes[0].capability_dependencies)

        back = ir.faces[1]
        self.assertEqual(back.face_name, BACK_FACE)
        self.assertEqual(back.nodes[1].event, "unresolved")
        self.assertFalse(back.nodes[1].exact)

    def test_p1_13_smithy_etb_creates_gnome_soldier_with_cda(self):
        game = self.session(20261307)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            smithy = self._place_card(
                engine, "Thousand Moons Smithy // Barracks of the Thousand", seat="A", zone="battlefield", ref="SM_SRC"
            )
            item = StackItem(
                stack_id="sm-etb",
                ref="S:SMITHY_ETB",
                kind="triggered_ability",
                controller="A",
                label=FRONT_FACE,
                card_object_id=smithy.object_id,
                context={"source_object_id": smithy.object_id},
            )
            handled, out = _prepare_source_bound_effect(engine, item, smithy_etb_effect_spec(), 0)
            self.assertTrue(handled)
            created_ids = out["receipt"]["created_ids"]
            self.assertEqual(len(created_ids), 1)
            token = next(c for c in engine.state.cards.values() if c.ref == created_ids[0])
            self.assertTrue(token.is_token)
            self.assertEqual(token.printed_name, GNOME_TOKEN_NAME)
            self.assertEqual(gnome_soldier_power_toughness(engine, token), (2, 2))
            self.assertEqual(out["receipt"]["power"], 2)
            self.assertEqual(out["receipt"]["toughness"], 2)

            self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="SM_BEAR")
            refresh_gnome_soldier_tokens(engine, "A")
            self.assertEqual(gnome_soldier_power_toughness(engine, token), (3, 3))
        finally:
            engine.card_db = orig_db

    def test_p1_13_smithy_artifact_creature_counted_once(self):
        game = self.session(20261308)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            self._place_card(
                engine, "Thousand Moons Smithy // Barracks of the Thousand", seat="A", zone="battlefield", ref="SM2_SRC"
            )
            created = create_gnome_soldier_token(engine, "A")
            self.assertEqual(len(created), 1)
            self.assertEqual(count_artifacts_and_or_creatures(engine, "A"), 2)
            self._place_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="SM2_OPP")
            self.assertEqual(count_artifacts_and_or_creatures(engine, "A"), 2)
            self._place_card(engine, "Plains", seat="A", zone="battlefield", ref="SM2_LAND")
            self.assertEqual(count_artifacts_and_or_creatures(engine, "A"), 2)
        finally:
            engine.card_db = orig_db

    def test_p1_13_smithy_tap_five_transforms_to_barracks(self):
        game = self.session(20261309)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            smithy = self._place_card(
                engine, "Thousand Moons Smithy // Barracks of the Thousand", seat="A", zone="battlefield", ref="SM3_SRC"
            )
            c1 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="SM3_C1")
            c2 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="SM3_C2")
            c3 = self._place_card(engine, "Sol Ring", seat="A", zone="battlefield", ref="SM3_C3")
            c4 = self._place_card(engine, "Sol Ring", seat="A", zone="battlefield", ref="SM3_C4")
            tap_refs = [smithy.ref, c1.ref, c2.ref, c3.ref, c4.ref]

            item = StackItem(
                stack_id="sm-main",
                ref="S:SMITHY_MAIN",
                kind="triggered_ability",
                controller="A",
                label=FRONT_FACE,
                card_object_id=smithy.object_id,
                context={"source_object_id": smithy.object_id},
            )
            handled, out = _prepare_source_bound_effect(
                engine, item, {**smithy_main_effect_spec(), "tap_refs": tap_refs}, 0
            )
            self.assertTrue(handled)
            self.assertTrue(out["receipt"]["transformed"])
            self.assertEqual(smithy.active_face, BACK_FACE)
            for card in (smithy, c1, c2, c3, c4):
                self.assertTrue(card.tapped)
        finally:
            engine.card_db = orig_db

    def test_p1_13_smithy_rejects_wrong_count_tapped_or_duplicate(self):
        game = self.session(20261310)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            smithy = self._place_card(
                engine, "Thousand Moons Smithy // Barracks of the Thousand", seat="A", zone="battlefield", ref="SM4_SRC"
            )
            c1 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="SM4_C1")
            c2 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="SM4_C2")
            c3 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="SM4_C3")
            c4 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="SM4_C4")
            tapped_card = self._place_card(engine, "Sol Ring", seat="A", zone="battlefield", ref="SM4_TAP", tapped=True)
            item = StackItem(
                stack_id="sm-bad",
                ref="S:SMITHY_BAD",
                kind="triggered_ability",
                controller="A",
                label=FRONT_FACE,
                card_object_id=smithy.object_id,
                context={"source_object_id": smithy.object_id},
            )
            with self.assertRaises(GameRuleError):
                execute_smithy_tap_five_transform(
                    engine, item, {**smithy_main_effect_spec(), "tap_refs": [c1.ref, c2.ref, c3.ref, c4.ref]}
                )
            with self.assertRaises(GameRuleError):
                execute_smithy_tap_five_transform(
                    engine, item, {**smithy_main_effect_spec(), "tap_refs": [c1.ref, c1.ref, c2.ref, c3.ref, c4.ref]}
                )
            with self.assertRaises(GameRuleError):
                execute_smithy_tap_five_transform(
                    engine, item, {**smithy_main_effect_spec(), "tap_refs": [c1.ref, c2.ref, c3.ref, c4.ref, tapped_card.ref]}
                )
        finally:
            engine.card_db = orig_db

    def test_p1_13_smithy_rejects_opponent_permanent_tap(self):
        game = self.session(20261311)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            smithy = self._place_card(
                engine, "Thousand Moons Smithy // Barracks of the Thousand", seat="A", zone="battlefield", ref="SM5_SRC"
            )
            c1 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="SM5_C1")
            c2 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="SM5_C2")
            c3 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="SM5_C3")
            opp = self._place_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="SM5_OPP")
            item = StackItem(
                stack_id="sm-opp",
                ref="S:SMITHY_OPP",
                kind="triggered_ability",
                controller="A",
                label=FRONT_FACE,
                card_object_id=smithy.object_id,
                context={"source_object_id": smithy.object_id},
            )
            with self.assertRaises(GameRuleError):
                execute_smithy_tap_five_transform(
                    engine, item, {**smithy_main_effect_spec(), "tap_refs": [smithy.ref, c1.ref, c2.ref, c3.ref, opp.ref]}
                )
        finally:
            engine.card_db = orig_db

    def test_p1_13_smithy_insufficient_permanents_does_not_transform(self):
        game = self.session(20261312)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            smithy = self._place_card(
                engine, "Thousand Moons Smithy // Barracks of the Thousand", seat="A", zone="battlefield", ref="SM6_SRC"
            )
            item = StackItem(
                stack_id="sm-few",
                ref="S:SMITHY_FEW",
                kind="triggered_ability",
                controller="A",
                label=FRONT_FACE,
                card_object_id=smithy.object_id,
                context={"source_object_id": smithy.object_id},
            )
            out = execute_smithy_tap_five_transform(engine, item, smithy_main_effect_spec())
            self.assertFalse(out["receipt"]["transformed"])
            self.assertEqual(out["receipt"]["reason"], "insufficient_untapped_permanents")
            self.assertEqual(smithy.active_face, FRONT_FACE)
        finally:
            engine.card_db = orig_db

    def test_p1_13_smithy_choice_handler_prepare_and_complete(self):
        registry = default_semantic_choice_registry()
        handler = registry._by_operation[SMITHY_TRANSFORM_OP]
        self.assertIsInstance(handler, ThousandMoonsSmithyTransformChoiceHandler)

        objs = {
            f"C:{i}": SimpleNamespace(controller="A", tapped=False, types=("artifact",))
            for i in range(1, 6)
        }
        query = SimpleNamespace(object=lambda ref, zones=(): objs.get(ref))
        candidates = tuple(sorted(objs))
        context = _make_context(query, stack_label=FRONT_FACE)
        prep = handler.prepare(
            {"op": SMITHY_TRANSFORM_OP, "player": "A", "source_ref": "C:1", "candidates": candidates},
            context,
        )
        self.assertIsNotNone(prep.request)
        cont = _make_continuation(handler, prep.continuation_effect)
        done = handler.complete(cont, {"tap_refs": list(candidates)}, query)
        self.assertEqual(done.prepend_effects[0]["tap_refs"], candidates)
        declined = handler.complete(cont, {"tap_refs": "decline"}, query)
        self.assertEqual(declined.prepend_effects, ())
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"tap_refs": list(candidates[:4])}, query)

    def test_p1_13_smithy_state_hash_deterministic_after_transform(self):
        game = self.session(20261313)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            smithy = self._place_card(
                engine, "Thousand Moons Smithy // Barracks of the Thousand", seat="A", zone="battlefield", ref="SMH_SRC"
            )
            others = [
                self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref=f"SMH_C{i}")
                for i in range(4)
            ]
            baseline = engine.state.transaction_snapshot()
            hashes = []
            for _ in range(2):
                engine.state = baseline.transaction_snapshot()
                item = StackItem(
                    stack_id="sm-hash",
                    ref="S:SMITHY_HASH",
                    kind="triggered_ability",
                    controller="A",
                    label=FRONT_FACE,
                    card_object_id=smithy.object_id,
                    context={"source_object_id": smithy.object_id},
                )
                execute_smithy_tap_five_transform(
                    engine, item, {**smithy_main_effect_spec(), "tap_refs": [smithy.ref, *(c.ref for c in others)]}
                )
                hashes.append(authoritative_state_hash(engine.state))
        finally:
            engine.card_db = orig_db
        self.assertEqual(hashes[0], hashes[1])


if __name__ == "__main__":
    unittest.main()
