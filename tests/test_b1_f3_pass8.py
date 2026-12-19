"""Focused F3 Pass #8 tests for Excava, the Risen Past."""
from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as untap_fixture
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.reanimation_followup import ReturnedFinalitySpirit
from test_controller_creature_keyword_absence import register_card


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        str(ROOT / "local" / "test-data" / "ci.sqlite3"),
    )
)
PROFILE = "commander_review"
EXCAVA = "Excava, the Risen Past"


class F3Pass8CardsTests(InheritedNativeFixture, unittest.TestCase):
    playing = untap_fixture.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = TemporaryDirectory()
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "F3 Pass 8 Fixture",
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

    def test_excava_compiles_strict_and_rejects_mutations(self) -> None:
        record = self.db.lookup(EXCAVA, fuzzy=False)
        compiled = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertEqual((), compiled.material_residuals)

        binding, semantics = register_card(self.db, self.registry, EXCAVA)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertTrue(binding["compatible_ready"], binding["blockers"])

        trig = next(p for p in semantics.programs_for_oracle(record.oracle_id) if p.event == "creature.attacks")
        for cap in (
            "counter.rule.finality",
            "zone.reanimate.entry_counters",
            "continuous.resolution.fixed_keyword_zone_object",
        ):
            reduced = [c for c in trig.capability_dependencies if c != cap]
            closure = self.registry.closure(reduced, profile=PROFILE).to_dict() if reduced else None
            tampered = replace(trig, capability_dependencies=reduced, capability_closure=closure)
            self.assertFalse(
                bind_semantic_program_runtime(tampered, capability_registry=self.registry, profile=PROFILE)["strict"],
                f"Expected dropping {cap} to fail strict binding for Excava",
            )

        for old, new in (
            ("mana value 3 or less", "mana value 4 or less"),
            ("1/1 Spirit creature", "2/2 Spirit creature"),
        ):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
            self.assertNotEqual(
                "exact",
                compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE).status,
            )

        with self.assertRaises(ValueError):
            ReturnedFinalitySpirit.from_dict({**ReturnedFinalitySpirit().to_dict(), "base_stats": [2, 2]})

    def test_excava_reanimates_artifact_as_finality_1_1_flying_spirit_and_exiles_on_death(self) -> None:
        game = self.playing(61610001)
        excava = self.add(game.engine, EXCAVA, seat="A", ref="excava-a")
        excava.entered_battlefield_turn_sequence = 0
        ring = self.add(game.engine, "Sol Ring", seat="A", zone="graveyard", ref="ring-gy-a")
        aura = self.add(game.engine, "Pacifism", seat="A", zone="graveyard", ref="aura-gy-a")
        big = self.add(game.engine, "Solemn Simulacrum", seat="A", zone="graveyard", ref="big-gy-a")
        bolt = self.add(game.engine, "Lightning Bolt", seat="A", zone="hand", ref="bolt-a")
        self.add(game.engine, "Mountain", seat="A", ref="mtn-a")

        self.assert_closed(game, excava)
        self.assert_closed(game, ring)
        self.assert_closed(game, aura)
        self.assert_closed(game, big)
        self.assert_closed(game, bolt)
        self.prepare(game, mana={}, active="A")
        self.checkpoint(game)
        self.advance_to(game, target_player="A", target_step="declare_attackers")

        atk = game.act("pilot:A", {"action_id": "attack", "attacks": {excava.ref: "B"}})
        self.assertTrue(atk.ok, atk.summary)
        decision = game.state.pending_decision
        self.assertEqual("semantic.target", decision.kind)
        legal_refs = decision.to_dict()["payload_by_actor"]["A"]["target_schema"]["legal_refs"]
        self.assertEqual([ring.ref], legal_refs)
        self.assertNotIn(aura.ref, legal_refs)
        self.assertNotIn(big.ref, legal_refs)

        pick = game.act("pilot:A", {"action_id": "choose", "targets": [ring.ref]})
        self.assertTrue(pick.ok, pick.summary)
        self.pass_stack(game)

        returned = game.state.cards[ring.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertEqual("A", returned.controller)
        self.assertEqual(1, returned.counters.get("finality", 0))
        eff = game.engine._effective_card_data(returned)
        types, subtypes, _ = game.engine._type_parts(str(eff.get("type_line") or ""))
        self.assertIn("artifact", types)
        self.assertIn("creature", types)
        self.assertIn("spirit", subtypes)
        self.assertEqual("1", str(eff.get("power")))
        self.assertEqual("1", str(eff.get("toughness")))
        self.assertIn("flying", {str(k).casefold() for k in (eff.get("keywords") or ())})

        # Verify finality counter replaces dying with exile!
        self.priority(game, "A")
        bolt_offer = self.action(game, "A", bolt)
        cast_bolt = game.act(
            "pilot:A",
            {"action_id": bolt_offer["id"], "targets": [returned.ref], "pay": "auto"},
        )
        self.assertTrue(cast_bolt.ok, cast_bolt.summary)
        self.pass_stack(game)
        self.assertEqual("exile", game.state.cards[ring.object_id].zone)
        self.replay(game, load=True)

    def test_excava_zero_targets_resolves_cleanly_and_replays(self) -> None:
        game = self.playing(61610002)
        excava = self.add(game.engine, EXCAVA, seat="A", ref="excava-a-2")
        excava.entered_battlefield_turn_sequence = 0
        self.assert_closed(game, excava)
        self.prepare(game, mana={}, active="A")
        self.checkpoint(game)
        self.advance_to(game, target_player="A", target_step="declare_attackers")

        atk = game.act("pilot:A", {"action_id": "attack", "attacks": {excava.ref: "B"}})
        self.assertTrue(atk.ok, atk.summary)
        if game.state.pending_decision and game.state.pending_decision.kind == "semantic.target":
            pick = game.act("pilot:A", {"action_id": "choose", "targets": []})
            self.assertTrue(pick.ok, pick.summary)
        self.pass_stack(game)
        self.assertEqual("battlefield", game.state.cards[excava.object_id].zone)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
