"""Focused F3 Pass #6 tests for Samwise the Stouthearted, Terror of Towashi, and Uba Mask."""
from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as untap_fixture
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.drawing.model import DrawEventRequest, prepare_draw_event
from quorune.drawing.transaction import commit_prepared_draw_result
from quorune.oracle_ir import compile_oracle_card
from quorune.ring_state import current_ring_state
from quorune.ring_model import RING_TEMPTATION_CAPABILITY
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.graveyard_card_targets import (
    same_turn_own_permanent_up_to_one_return_schema,
    targeted_own_graveyard_return_node_capabilities,
)
from quorune.rules.linked_exile_play import LinkedExilePlaySpec
from quorune.rules.reanimation_entry_subtype import CAPABILITY as ENTRY_SUBTYPE_CAPABILITY
from quorune.semantic_runtime import draw_replacements
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.draw_exile_play import (
    LINKED_DRAW_EXILE_PLAY_CAPABILITY,
    LinkedDrawExilePlayReplacementHandler,
    linked_draw_exile_play_descriptor,
)
from quorune.semantic_runtime.linked_exile_play import controller_linked_exile_play_permissions
from test_controller_creature_keyword_absence import register_card


PINNED_DB = resolve_pinned_card_db()
PROFILE = "commander_review"
REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"


def _uba_mask_test_registry(default_reg: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(REGISTRY_PATH)
    base = dict(
        next(row for row in raw["capabilities"] if row["id"] == "zone.draw.replacement.exile_top_turn_play")
    )
    base["id"] = LINKED_DRAW_EXILE_PLAY_CAPABILITY
    base["applicability"] = {
        "summary": "Replace any player draw with face-up linked exile playable by that player this turn.",
        "inputs": ["One permitted draw for any player", "Active battlefield source with linked draw-exile pair"],
        "outputs": ["Face-up linked exile movement", "Same-turn normal play for the exiling player only", "No actual draw event"],
        "exclusions": ["Cards exiled by other sources or on prior turns", "Free casts or cross-player play permissions"],
    }
    base["dependencies"] = [
        "zone.draw.result_generated_ordering",
        "zone.exile.linked_ability_pair",
        "zone.exile.linked_landfall_play",
        "zone.change.destination_replacement",
    ]
    base["implementation_components"] = [
        "quorune.compiler.linked_exile_play_templates.paired_linked_exile_play",
        "quorune.semantic_runtime.draw_exile_play.LinkedDrawExilePlayReplacementHandler",
        "quorune.replacement.application._apply_draw_operation",
        "quorune.drawing.transaction.commit_prepared_draw_result",
        "quorune.semantic_runtime.linked_exile_play.controller_linked_exile_play_permissions",
    ]
    base["official_rules"] = ["121.2", "121.7", "400.7", "601.2", "607.2a", "614.1a", "614.6", "616.1"]
    raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] != LINKED_DRAW_EXILE_PLAY_CAPABILITY]
    raw["capabilities"].append(base)
    registry = CapabilityRegistry(raw)
    registry.mark_evidence_verified(default_reg.evidence_fingerprint)
    return registry


class F3Pass6CardsTests(InheritedNativeFixture, unittest.TestCase):
    playing = untap_fixture.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = TemporaryDirectory()
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.uba_registry = _uba_mask_test_registry(cls.registry)
        cls.deck = DeckDefinition(
            "F3 Pass 6 Fixture",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    def pass_stack(self, game) -> None:
        for _ in range(40):
            if not game.state.stack:
                return
            decision = game.state.pending_decision
            if decision is None or decision.kind != "priority":
                return
            seat = decision.actors[0]
            result = game.act(f"pilot:{seat}", {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        raise AssertionError("Stack did not empty within 40 passes")

    def advance_to(self, game, *, target_player: str, target_step: str) -> None:
        for _ in range(400):
            if game.state.active_player == target_player and game.state.step == target_step:
                return
            decision = game.state.pending_decision
            seat = decision.actors[0]
            if decision.kind == "priority":
                result = game.act(f"pilot:{seat}", {"action_id": "pass"})
            elif decision.kind == "combat.attackers":
                result = game.act(f"pilot:{seat}", {"action_id": "attack", "attacks": {}})
            elif decision.kind == "combat.blockers":
                result = game.act(f"pilot:{seat}", {"action_id": "block", "blocks": {}})
            else:
                raise AssertionError(f"Unexpected decision: {decision.kind}")
            self.assertTrue(result.ok, result.summary)
        raise AssertionError(f"Did not reach {target_player}/{target_step}")

    def test_samwise_compiles_strict_and_rejects_mutations(self) -> None:
        record = self.db.lookup("Samwise the Stouthearted", fuzzy=False)
        compiled = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertEqual((), compiled.material_residuals)

        binding, semantics = register_card(self.db, self.registry, "Samwise the Stouthearted")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertTrue(binding["compatible_ready"], binding["blockers"])

        etb = next(p for p in semantics.programs_for_oracle(record.oracle_id) if p.event == "permanent.enter.self")
        reduced = [c for c in etb.capability_dependencies if c != RING_TEMPTATION_CAPABILITY]
        closure = self.registry.closure(reduced, profile=PROFILE).to_dict() if reduced else None
        tampered = replace(etb, capability_dependencies=reduced, capability_closure=closure)
        self.assertFalse(
            bind_semantic_program_runtime(tampered, capability_registry=self.registry, profile=PROFILE)["strict"],
        )

        for old, new in (
            ("choose up to one target permanent card", "choose up to one target nonland permanent card"),
            ("that was put there from the battlefield this turn. ", ""),
        ):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
            self.assertNotEqual(
                "exact",
                compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE).status,
            )

        self.assertEqual(
            (),
            targeted_own_graveyard_return_node_capabilities(
                effects=({"op": "return_graveyard_card_to_owner_hand", "card": "$target.0"},),
                target_schema=same_turn_own_permanent_up_to_one_return_schema(),
                mechanic_ids=("return-to-owner-hand", "cr-115-targets"),
            ),
        )

    def _drive_decisions(self, game, *, targets: list[str] | None = None, accept: bool = True) -> None:
        for _ in range(25):
            decision = game.state.pending_decision
            if decision is None or (decision.kind == "priority" and not game.state.stack):
                return
            seat = decision.actors[0]
            if decision.kind == "priority":
                res = game.act(f"pilot:{seat}", {"action_id": "pass"})
            elif decision.kind in {"semantic.target", "trigger.targets", "targets"}:
                chosen = [] if targets is None else targets
                res = game.act(f"pilot:{seat}", {"action_id": "choose", "targets": chosen})
            elif decision.kind == "semantic.choice":
                payload_info = decision.to_dict().get("payload_by_actor", {}).get(seat, {})
                legal = payload_info.get("legal_actions") or []
                schema = legal[0].get("choice_schema", {}) if legal else {}
                if schema.get("field") == "pay":
                    res = game.act(f"pilot:{seat}", {"action_id": "choose", "pay": bool(accept)})
                elif payload_info.get("operation") == "tempt_with_the_ring":
                    legal_refs = schema.get("legal_refs") or []
                    res = game.act(
                        f"pilot:{seat}",
                        {"action_id": "choose", "objects": legal_refs[:1] if legal_refs else []},
                    )
                else:
                    legal_refs = payload_info.get("legal_refs") or (targets or [])
                    res = game.act(f"pilot:{seat}", {"action_id": "choose", "objects": legal_refs[:1]})
            else:
                raise AssertionError(f"Unexpected decision kind={decision.kind!r}: {decision.to_dict()}")
            self.assertTrue(res.ok, f"{decision.kind}: {res.summary} ({decision.to_dict()})")
        raise AssertionError("Decisions did not settle within 25 steps")

    def test_samwise_zero_targets_tempts_ring_and_one_target_returns_card(self) -> None:
        game = self.playing(61608001)
        samwise = self.add(game.engine, "Samwise the Stouthearted", seat="A", zone="hand", ref="sam-a")
        self.add(game.engine, "Plains", seat="A", ref="plains-a-0")
        self.add(game.engine, "Plains", seat="A", ref="plains-a-1")
        bears = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bears-a")
        bolt = self.add(game.engine, "Lightning Bolt", seat="A", zone="hand", ref="bolt-a")
        self.add(game.engine, "Mountain", seat="A", ref="mtn-a")
        self.assert_closed(game, samwise)
        self.assert_closed(game, bears)
        self.assert_closed(game, bolt)
        self.prepare(game, mana={}, active="A")
        self.checkpoint(game)
        self.priority(game, "A")

        # Put Grizzly Bears into A's graveyard from the battlefield this turn via Lightning Bolt.
        bolt_offer = self.action(game, "A", bolt)
        cast_bolt = game.act(
            "pilot:A",
            {"action_id": bolt_offer["id"], "targets": [bears.ref], "pay": "auto"},
        )
        self.assertTrue(cast_bolt.ok, cast_bolt.summary)
        self.pass_stack(game)
        self.assertEqual("graveyard", bears.zone)

        # Cast Samwise; when ETB trigger prompts for targets, pick Grizzly Bears.
        self.priority(game, "A")
        sam_offer = self.action(game, "A", samwise)
        cast_sam = game.act("pilot:A", {"action_id": sam_offer["id"], "pay": "auto"})
        self.assertTrue(cast_sam.ok, cast_sam.summary)
        self._drive_decisions(game, targets=[bears.ref], accept=True)
        self.assertEqual("hand", bears.zone)
        ring1 = current_ring_state(game.engine, "A")
        self.assertEqual(1, ring1.temptation_count)
        self.assertEqual(samwise.object_id, ring1.bearer.identity.object_id)
        self.replay(game, load=True)

        # Second game: 0 targets chosen still tempts the Ring cleanly and replays.
        game2 = self.playing(61608002)
        sam2 = self.add(game2.engine, "Samwise the Stouthearted", seat="A", zone="hand", ref="sam-a-2")
        self.add(game2.engine, "Plains", seat="A", ref="plains-a2-0")
        self.add(game2.engine, "Plains", seat="A", ref="plains-a2-1")
        self.assert_closed(game2, sam2)
        self.prepare(game2, mana={}, active="A")
        self.checkpoint(game2)
        self.priority(game2, "A")
        sam2_offer = self.action(game2, "A", sam2)
        cast2 = game2.act("pilot:A", {"action_id": sam2_offer["id"], "pay": "auto"})
        self.assertTrue(cast2.ok, cast2.summary)
        self._drive_decisions(game2, targets=[], accept=True)
        self.assertEqual("battlefield", sam2.zone)
        ring2 = current_ring_state(game2.engine, "A")
        self.assertEqual(1, ring2.temptation_count)
        self.assertEqual(sam2.object_id, ring2.bearer.identity.object_id)
        self.replay(game2, load=True)

    def test_terror_of_towashi_compiles_strict_and_reanimates_as_phyrexian(self) -> None:
        record = self.db.lookup("Terror of Towashi", fuzzy=False)
        compiled = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertEqual((), compiled.material_residuals)

        binding, semantics = register_card(self.db, self.registry, "Terror of Towashi")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertTrue(binding["compatible_ready"], binding["blockers"])

        trig = next(p for p in semantics.programs_for_oracle(record.oracle_id) if p.event == "creature.attacks")
        reduced = [c for c in trig.capability_dependencies if c != ENTRY_SUBTYPE_CAPABILITY]
        closure = self.registry.closure(reduced, profile=PROFILE).to_dict() if reduced else None
        tampered = replace(trig, capability_dependencies=reduced, capability_closure=closure)
        self.assertFalse(
            bind_semantic_program_runtime(tampered, capability_registry=self.registry, profile=PROFILE)["strict"],
        )

        changed = replace(record, oracle_text=record.oracle_text.replace("your graveyard", "a graveyard", 1))
        self.assertNotEqual(
            "exact",
            compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE).status,
        )

        game = self.playing(61608003)
        terror = self.add(game.engine, "Terror of Towashi", seat="A", ref="terror-a")
        terror.entered_battlefield_turn_sequence = 0
        bears = self.add(game.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="bears-gy-a")
        for i in range(4):
            self.add(game.engine, "Swamp", seat="A", ref=f"swamp-a-{i}")
        self.assert_closed(game, terror)
        self.assert_closed(game, bears)
        self.prepare(game, mana={}, active="A")
        self.checkpoint(game)
        self.advance_to(game, target_player="A", target_step="declare_attackers")
        atk = game.act("pilot:A", {"action_id": "attack", "attacks": {terror.ref: "B"}})
        self.assertTrue(atk.ok, atk.summary)
        self.pass_stack(game)

        # Accept the optional {3}{B} payment and target Grizzly Bears on the reflexive trigger.
        self._drive_decisions(game, targets=[bears.ref], accept=True)
        self.assertEqual("battlefield", bears.zone)
        self.assertEqual("A", bears.controller)
        types, subtypes, _ = game.engine._type_parts(str(game.engine._effective_card_data(bears).get("type_line") or ""))
        self.assertIn("creature", types)
        self.assertIn("phyrexian", subtypes)
        self.replay(game, load=True)

    def test_uba_mask_fail_closed_default_and_scoped_per_player_with_test_registry(self) -> None:
        record = self.db.lookup("Uba Mask", fuzzy=False)

        # Exact under the registered default registry; fail-closed if the capability is removed.
        registered_ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", registered_ir.status, registered_ir.material_residuals)
        stripped_raw = read_capability_registry_document(REGISTRY_PATH)
        dropped = {LINKED_DRAW_EXILE_PLAY_CAPABILITY}
        changed = True
        while changed:
            changed = False
            for row in stripped_raw["capabilities"]:
                cid = row["id"]
                if cid not in dropped and dropped.intersection(row.get("dependencies", ())):
                    dropped.add(cid)
                    changed = True
        stripped_raw["capabilities"] = [row for row in stripped_raw["capabilities"] if row["id"] not in dropped]
        stripped_reg = CapabilityRegistry(stripped_raw)
        stripped_reg.mark_evidence_verified(self.registry.evidence_fingerprint)
        default_ir = compile_oracle_card(record, capability_registry=stripped_reg, capability_profile=PROFILE)
        self.assertEqual("unresolved", default_ir.status)
        self.assertEqual(2, len(default_ir.material_residuals))

        # Validation rejects mutated descriptors.
        handler = LinkedDrawExilePlayReplacementHandler()
        valid_desc = linked_draw_exile_play_descriptor("ability-exile:" + "a" * 24)
        with self.assertRaises(SemanticNodeError):
            handler.validate({**valid_desc, "condition": {"affected_player_relation": "source_controller"}})
        with self.assertRaises(ValueError):
            LinkedExilePlaySpec.from_descriptor(
                {**LinkedExilePlaySpec("ability-exile:" + "a" * 24, per_player_same_turn=True).descriptor(), "extra": 1}
            )

        with patch.object(draw_replacements, "load_default_capability_registry", return_value=self.uba_registry):
            draw_replacements.default_draw_replacement_registry.cache_clear()
            try:
                compiled = compile_oracle_card(record, capability_registry=self.uba_registry, capability_profile=PROFILE)
                self.assertEqual("exact", compiled.status, compiled.material_residuals)
                self.assertEqual((), compiled.material_residuals)
                binding, _ = register_card(self.db, self.uba_registry, "Uba Mask")
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])

                # Tampering capability dependency fails strict binding.
                _, sem = register_card(self.db, self.uba_registry, "Uba Mask")
                reader = next(p for p in sem.programs_for_oracle(record.oracle_id) if p.event == "action.permission")
                reduced = [c for c in reader.capability_dependencies if c != LINKED_DRAW_EXILE_PLAY_CAPABILITY]
                closure = self.uba_registry.closure(reduced, profile=PROFILE).to_dict() if reduced else None
                tampered = replace(reader, capability_dependencies=reduced, capability_closure=closure)
                self.assertFalse(
                    bind_semantic_program_runtime(tampered, capability_registry=self.uba_registry, profile=PROFILE)["strict"],
                )

                # Runtime draw replacement scoping test (per-player, turn expiry, source departure, empty library).
                game = self.playing(61608004)
                mask = self.add(game.engine, "Uba Mask", seat="A", ref="uba-a")
                card_a = self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="bears-lib-a")
                card_b = self.add(game.engine, "Mountain", seat="B", zone="library", ref="mtn-lib-b")
                # Register Uba Mask inside this game's semantics for draw replacement evaluation.
                from quorune.oracle_ir import register_generated_programs

                register_generated_programs(
                    self.db,
                    game.engine.semantics,
                    (record,),
                    capability_registry=self.uba_registry,
                    capability_profile=PROFILE,
                    promote_exact_runtime_handlers=True,
                    promote_exact_trigger_programs=True,
                    promote_exact_effect_programs=True,
                    promote_exact_capability_declarations=True,
                )
                game.engine.state.active_player = "A"

                def draw_one(seat: str, event_id: str):
                    effects = draw_replacements.collect_draw_replacement_effects(game.engine, seat)
                    req = DrawEventRequest(
                        event_id=event_id,
                        player=seat,
                        library_size=len(game.state.players[seat].zones["library"]),
                        reason="test_draw",
                        private=True,
                    )
                    prepared = prepare_draw_event(req, apnap_order=game.engine.apnap_order(), effects=effects)
                    return commit_prepared_draw_result(game.engine, prepared)

                res_a = draw_one("A", "uba-draw-a")
                self.assertEqual("linked_exile_for_turn_play", res_a.kind)
                self.assertEqual("exile", card_a.zone)
                self.assertFalse(card_a.face_down)
                self.assertNotIn(card_a.object_id, game.state.players["A"].zones["hand"])

                res_b = draw_one("B", "uba-draw-b")
                self.assertEqual("linked_exile_for_turn_play", res_b.kind)
                self.assertEqual("exile", card_b.zone)
                self.assertFalse(card_b.face_down)
                self.assertNotIn(card_b.object_id, game.state.players["B"].zones["hand"])

                # Strict per-player scoping.
                self.assertTrue(controller_linked_exile_play_permissions(game.engine, "A", card_a))
                self.assertFalse(controller_linked_exile_play_permissions(game.engine, "B", card_a))
                self.assertTrue(controller_linked_exile_play_permissions(game.engine, "B", card_b))
                self.assertFalse(controller_linked_exile_play_permissions(game.engine, "A", card_b))

                # Empty library draw exiles nothing and does not lose.
                game.state.players["A"].zones["library"].clear()
                res_empty = draw_one("A", "uba-draw-empty")
                self.assertEqual("linked_exile_for_turn_play", res_empty.kind)
                self.assertEqual((), res_empty.moved_object_ids)
                self.assertTrue(game.state.players["A"].in_game)

                # Turn expiry revokes play permission even while Uba Mask remains.
                saved_turn = game.state.turn_sequence
                game.state.turn_sequence = saved_turn + 1
                self.assertFalse(controller_linked_exile_play_permissions(game.engine, "A", card_a))
                self.assertFalse(controller_linked_exile_play_permissions(game.engine, "B", card_b))

                # Source departure revokes play permission on the original turn.
                game.state.turn_sequence = saved_turn
                self.assertTrue(controller_linked_exile_play_permissions(game.engine, "A", card_a))
                game.engine.move_card(mask.object_id, "graveyard", reason="destroy_uba")
                self.assertFalse(controller_linked_exile_play_permissions(game.engine, "A", card_a))
                self.assertFalse(controller_linked_exile_play_permissions(game.engine, "B", card_b))
            finally:
                draw_replacements.default_draw_replacement_registry.cache_clear()


if __name__ == "__main__":
    unittest.main()
