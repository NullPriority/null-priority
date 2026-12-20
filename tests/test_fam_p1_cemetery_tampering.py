"""P1 unlock owner tests for Cemetery Tampering (Hideaway 5 + upkeep mill/play)."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.hideaway_model import (
    HIDEAWAY_GRAVEYARD_CAPABILITY,
    HIDEAWAY_GRAVEYARD_MECHANIC,
    HIDEAWAY_GRAVEYARD_TEMPLATE,
    HIDEAWAY_NONLAND_CAPABILITY,
    HIDEAWAY_NUMBERED_CAPABILITY,
    hideaway_graveyard_effect,
    validate_hideaway_play_effect,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.hideaway_play import (
    _GRAVEYARD_MILL_EFFECT,
    _GRAVEYARD_UPKEEP_CONDITION,
    hideaway_play_program_dependencies,
)
from quorune.semantics import SemanticRegistry
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database


def _extended_registry(base: CapabilityRegistry, *, demote: str | None = None) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    hw_base = next(c for c in raw["capabilities"] if c["id"] == "trigger.keyword.hideaway")
    play_base = next(c for c in raw["capabilities"] if c["id"] == "zone.exile.linked_hideaway_play")
    hideaway_ids = {HIDEAWAY_NONLAND_CAPABILITY, HIDEAWAY_NUMBERED_CAPABILITY, HIDEAWAY_GRAVEYARD_CAPABILITY}
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in hideaway_ids]
    for cid, tpl in (
        (HIDEAWAY_NONLAND_CAPABILITY, hw_base),
        (HIDEAWAY_NUMBERED_CAPABILITY, hw_base),
        (HIDEAWAY_GRAVEYARD_CAPABILITY, play_base),
    ):
        raw["capabilities"].append({
            **tpl,
            "id": cid,
            "status": "implemented" if cid == demote else "trusted",
        })
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class FamP1CemeteryTamperingTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-p1-cemetery-tampering.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-p1-cemetery-tampering.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.extended_registry = _extended_registry(cls.default_registry)
        cls.registry = cls.extended_registry
        cls.semantics = SemanticRegistry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "FAM P1 Cemetery Tampering fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Swamp", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _extended_session(self, seed: int):
        game = self.session(seed)
        game.engine.capabilities = self.extended_registry
        game.state.config.semantic_policy = "trusted_only"
        rec = self.db.lookup("Cemetery Tampering", fuzzy=False)
        for program in generated_programs(
            self.db,
            rec,
            capability_registry=self.extended_registry,
            capability_profile="commander_duel",
            trust_level="trusted",
        ):
            game.engine.semantics.put(program)
        return game

    def test_fam_p1_cemetery_tampering_fails_closed_under_default_registry(self):
        rec = self.db.lookup("Cemetery Tampering", fuzzy=False)
        default_ir = compile_oracle_card(
            rec,
            capability_registry=self.default_registry,
            capability_profile="commander_duel",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        hideaway_ids = {HIDEAWAY_NONLAND_CAPABILITY, HIDEAWAY_NUMBERED_CAPABILITY, HIDEAWAY_GRAVEYARD_CAPABILITY}
        to_remove = set(hideaway_ids)
        queue = list(hideaway_ids)
        while queue:
            cur = queue.pop()
            for entry in raw["capabilities"]:
                entry_id = entry["id"]
                if entry_id not in to_remove and cur in entry.get("dependencies", ()):
                    to_remove.add(entry_id)
                    queue.append(entry_id)
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in to_remove]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        ir = compile_oracle_card(
            rec,
            capability_registry=stripped,
            capability_profile="commander_duel",
        )
        self.assertNotEqual("exact", ir.status)
        blockers = {b for r in ir.material_residuals for b in r.blockers}
        for cid in (HIDEAWAY_NONLAND_CAPABILITY, HIDEAWAY_NUMBERED_CAPABILITY, HIDEAWAY_GRAVEYARD_CAPABILITY):
            self.assertIn(f"capability:missing:{cid}", blockers)

    def test_fam_p1_cemetery_tampering_compiles_exact_under_extended_registry_and_demotes(self):
        rec = self.db.lookup("Cemetery Tampering", fuzzy=False)
        ir = compile_oracle_card(
            rec,
            capability_registry=self.extended_registry,
            capability_profile="commander_duel",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        compiled = compile_best_available_card_program(
            self.db, rec, semantic_registry=self.semantics,
            capability_registry=self.extended_registry, capability_profile="commander_duel",
        )
        binding = bind_card_program_runtime(
            compiled, capability_registry=self.extended_registry, profile="commander_duel",
        )
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual([], binding["blockers"])

        for cid in (HIDEAWAY_NONLAND_CAPABILITY, HIDEAWAY_NUMBERED_CAPABILITY, HIDEAWAY_GRAVEYARD_CAPABILITY):
            with self.subTest(demoted=cid):
                demoted = _extended_registry(self.default_registry, demote=cid)
                demoted_ir = compile_oracle_card(
                    rec, capability_registry=demoted, capability_profile="commander_duel",
                )
                self.assertNotEqual("exact", demoted_ir.status)

    def test_fam_p1_cemetery_tampering_negative_guards(self):
        good = hideaway_graveyard_effect("$controller")
        validate_hideaway_play_effect(good, player="$controller")
        for bad in (
            {**good, "minimum_graveyard_cards": 10},
            {**good, "minimum_graveyard_cards": True},
            {**good, "schema_version": 3},
            {**good, "player": "B"},
        ):
            with self.assertRaises(ValueError):
                validate_hideaway_play_effect(bad, player="$controller")

        # Wrong event/template/cost_schema must fail closed.
        base_program = {
            "effects": (_GRAVEYARD_MILL_EFFECT, good),
            "target_schema": None,
            "active_zone": "battlefield",
            "event": "step.begin",
            "event_condition": _GRAVEYARD_UPKEEP_CONDITION,
            "cost_schema": None,
            "handlers": (),
            "trigger_limit": None,
            "coverage": (HIDEAWAY_GRAVEYARD_MECHANIC,),
            "provenance": {"template_id": HIDEAWAY_GRAVEYARD_TEMPLATE},
        }
        self.assertTrue(hideaway_play_program_dependencies(SimpleNamespace(**base_program)))
        for overrides in (
            {"event": "permanent.enter.self"},
            {"active_zone": "graveyard"},
            {"provenance": {"template_id": "wrong-template"}},
            {"cost_schema": {"text": "{2}, {T}"}},
        ):
            with self.assertRaises(ValueError):
                hideaway_play_program_dependencies(SimpleNamespace(**{**base_program, **overrides}))

    def test_fam_p1_cemetery_tampering_hideaway5_upkeep_mill_play_and_replay(self):
        game = self._extended_session(71400301)
        transitions = ZoneTransitionOwner(game.engine)
        for player in game.state.players.values():
            for oid in list(player.zones["hand"])[:2]:
                transitions.move_card(oid, "library", reason="Seed library", semantic_events=False)

        tampering = self.add(game.engine, "Cemetery Tampering", seat="A", zone="hand", ref="cem-tamp")
        hidden_giant = self.add(game.engine, "Hill Giant", seat="A", zone="library", ref="cem-giant")
        for idx in range(4):
            self.add(game.engine, "Swamp", seat="A", zone="library", ref=f"cem-top-{idx}")
        self.prepare(game, actor="A", active="A", mana={"B": 1, "C": 2})
        self.checkpoint(game)

        # Cast Cemetery Tampering -> resolves -> Hideaway 5 private selection.
        cast = game.act("pilot:A", {"action": "cast", "card": tampering.ref})
        self.assertTrue(cast.ok, cast.summary)
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual("fixed_library_selection", ctx["operation"])
        self.assertEqual(5, len(ctx["objects"]))
        # Opponent cannot see any of the 5 looked-at cards.
        opp_dump = json.dumps(game.packet("pilot:B", full=True))
        for obj in ctx["objects"]:
            self.assertNotIn(obj["id"], opp_dump)
        # Wrong seat cannot choose.
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "cards": [hidden_giant.ref]}).ok)
        # Mid-hideaway replay.
        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            game = self.replay(game, load=True)
        # Exile Hill Giant face down.
        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "cards": [hidden_giant.ref]}).ok)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[hidden_giant.object_id].zone)
        self.assertTrue(game.state.cards[hidden_giant.object_id].face_down)
        # Hidden from seat B in exile.
        b_exile = next(row for row in game.packet("pilot:B", full=True)["state"]["players"]["A"]["ex"] if row["id"] == hidden_giant.ref)
        self.assertEqual("?", b_exile["n"])

        # Seed 16 cards in graveyard (< 20 even after milling 3 -> 19 cards).
        for idx in range(16):
            self.add(game.engine, "Swamp", seat="A", zone="graveyard", ref=f"cem-gy-{idx}")
        self.checkpoint(game)

        def advance_to_choice(current_game, target_actor):
            commands = {
                "priority": {"action_id": "pass"},
                "combat.attackers": {"action_id": "attack", "attackers": {}},
                "combat.blockers": {"action_id": "block", "blocks": {}},
            }
            for _ in range(300):
                pending = current_game.state.pending_decision
                if pending is not None and pending.kind == "semantic.choice" and current_game.state.active_player == target_actor:
                    return pending
                self.assertIn(pending.kind, commands)
                res = current_game.act(current_game.pending_principals()[0], commands[pending.kind])
                self.assertTrue(res.ok, res.summary)
            self.fail("Expected upkeep semantic.choice did not arrive")

        # Upkeep trigger fires: offer optional mill 3 -> accept -> 19 cards -> NO play offer.
        pending = advance_to_choice(game, "A")
        self.assertIsNotNone(pending)
        mill_yes = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(mill_yes.ok, mill_yes.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(19, len(game.state.players["A"].zones["graveyard"]))
        self.assertEqual("exile", game.state.cards[hidden_giant.object_id].zone)

        # Next upkeep trigger: mill 3 -> 22 cards (>= 20) -> offers free play -> casts Hill Giant!
        pending = advance_to_choice(game, "A")
        self.assertIsNotNone(pending)
        mill_yes2 = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(mill_yes2.ok, mill_yes2.summary)
        play_pending = self.resolve(game)
        self.assertIsNotNone(play_pending)
        self.assertEqual("semantic.choice", play_pending.kind)
        self.assertEqual(22, len(game.state.players["A"].zones["graveyard"]))
        play_ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual("hideaway_linked_play", play_ctx["operation"])
        # Replay mid-hideaway play offer.
        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            game = self.replay(game, load=True)
        opt_id = play_ctx["cast_options"][0]["id"]
        cast_free = game.act(
            "pilot:A",
            {"action_id": "choose", "choice": "play", "cost_option": opt_id, "card": hidden_giant.ref},
        )
        self.assertTrue(cast_free.ok, cast_free.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[hidden_giant.object_id].zone)
        with mock.patch("quorune.rules.capabilities.load_default_capability_registry", return_value=self.extended_registry):
            self.replay(game, load=True)
