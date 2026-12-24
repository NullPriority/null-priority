"""P1: Winota, Joiner of Forces — non-Human attack trigger, top-6 private look,
optional Human creature entering tapped and attacking (player/planeswalker/battle),
indestructible until end of turn, deterministic random bottom remainder.

Fail-closed under the default registry until
`library.select.top_attacking_indestructible` is registered; verified end-to-end
under a synthetic registry copy with real attack declarations, privacy checks,
Changeling/Human filtering, 4-player recipient choice, planeswalker target,
decline/empty paths, and `replay(load=True)`.
"""
from quorune.rules.capabilities import read_capability_registry_document

from contextlib import contextmanager
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.winota_attack_trigger import (
    WINOTA_CAPABILITY,
    WINOTA_TEMPLATE_ID,
    validate_winota_effect,
    winota_effect,
)
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


def _synthetic_winota_registry(default_registry):
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    template_row = deepcopy(
        next(r for r in raw["capabilities"] if r["id"] == "library.select.creature_up_to_controlled_lands")
    )
    template_row.update(
        {
            "id": WINOTA_CAPABILITY,
            "status": "trusted",
            "official_rules": ["508.4", "603.2", "611.2a", "613.1f", "701.20"],
            "dependencies": [
                "library.select.fixed_controller",
                "library.select.battlefield_controller",
                "combat.entry.selected_card_attacking",
            ],
            "blockers": [],
        }
    )
    raw["capabilities"] = [r for r in raw["capabilities"] if r["id"] != WINOTA_CAPABILITY]
    raw["capabilities"].append(template_row)
    synth = CapabilityRegistry(raw)
    synth.mark_evidence_verified(default_registry.evidence_fingerprint)
    return synth


@contextmanager
def _with_synth_registry(synth_registry):
    with patch("quorune.rules.capabilities.load_default_capability_registry", return_value=synth_registry):
        yield


class FamilyStaticP1WinotaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-static-p1-winota.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-static-p1-winota.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.registry = cls.default_registry
        cls.synth_registry = _synthetic_winota_registry(cls.default_registry)
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Family D P1 Winota fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    tearDownClass = native_database_teardown()

    def _new_winota_game(self, seed):
        game = self.session(seed)
        e = game.engine
        rec = self.db.lookup("Winota, Joiner of Forces", fuzzy=False)
        for program in generated_programs(
            self.db,
            rec,
            trust_level="trusted",
            capability_registry=self.synth_registry,
            capability_profile="commander_review",
        ):
            e.semantics.put(program)
        winota = self.add(e, "Winota, Joiner of Forces", seat="A", ref="winota", zone="battlefield")
        return game, e, winota

    def _stack_top(self, e, seat, cards):
        lib = e.state.players[seat].zones["library"]
        for c in cards:
            if c.object_id in lib:
                lib.remove(c.object_id)
            lib.append(c.object_id)

    def _declare_attack(self, game, e, attacker, defender="B"):
        from quorune.turn_step_owner import TURN_STEPS

        e.permissions.invalidate_current()
        e.state.pending_decision = None
        e.state.active_player = "A"
        e.state.phase = "combat"
        e.state.step = "declare_attackers"
        e.state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        attacker.acquired_control_turn_count = -1
        attacker.tapped = False
        e._enter_step(phase="combat", step="declare_attackers", active="A")
        self.checkpoint(game)
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "combat.attackers")
        result = game.act("pilot:A", {"action_id": "attack", "attackers": {attacker.ref: defender}})
        self.assertTrue(result.ok, result)

    def test_fam_static_p1_winota_default_fail_closed_and_synth_exact(self):
        rec = self.db.lookup("Winota, Joiner of Forces", fuzzy=False)
        registered_ir = compile_oracle_card(
            rec,
            capability_registry=self.default_registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", registered_ir.status, registered_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [r for r in raw["capabilities"] if r["id"] != WINOTA_CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        default_ir = compile_oracle_card(
            rec,
            capability_registry=stripped,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", default_ir.status)
        blockers = [b for r in default_ir.material_residuals for b in r.blockers]
        self.assertTrue(any(WINOTA_CAPABILITY in b for b in blockers), blockers)

        with _with_synth_registry(self.synth_registry):
            synth_ir = compile_oracle_card(
                rec,
                capability_registry=self.synth_registry,
                capability_profile="commander_review",
            )
        self.assertEqual("exact", synth_ir.status, synth_ir.material_residuals)
        self.assertEqual(synth_ir.faces[0].nodes[0].template_id, WINOTA_TEMPLATE_ID)

    def test_fam_static_p1_winota_effect_validation_mutants(self):
        good = winota_effect()
        validate_winota_effect(good)
        for bad in (
            {**good, "look_count": 5},
            {**good, "minimum": 1},
            {**good, "maximum": 2},
            {**good, "entry_tapped": False},
            {**good, "attacking_entry": False},
            {**good, "indestructible_eot": False},
            {**good, "remainder_order": "chosen"},
            {**good, "schema_version": True},
            {**good, "extra": 1},
        ):
            with self.assertRaises(ValueError):
                validate_winota_effect(bad)

    def test_fam_static_p1_winota_nonhuman_attack_selects_human_attacking_indestructible_replay(self):
        with _with_synth_registry(self.synth_registry):
            game, e, _winota = self._new_winota_game(4301)
            dog = self.add(e, "Isamaru, Hound of Konda", seat="A", ref="dog", zone="battlefield")
            vanguard = self.add(e, "Elite Vanguard", seat="A", ref="vanguard", zone="library")
            angel = self.add(e, "Serra Angel", seat="A", ref="angel", zone="library")
            self._stack_top(e, "A", [angel, vanguard])

            self._declare_attack(game, e, dog, defender="B")
            e._stabilize()
            self.assertEqual(len([i for i in e.state.stack if "Winota" in i.label]), 1)

            # Resolve Winota trigger until semantic choice prompts pilot:A.
            self.until(
                game,
                lambda s: s.state.pending_decision is not None
                and s.state.pending_decision.kind != "priority",
            )
            payload_a = e.state.pending_decision.payload_by_actor["A"]
            options = payload_a["legal_actions"][0]["choice_schema"]["legal_values"]
            self.assertIn("decline", options)
            self.assertIn("vanguard@C", options)
            self.assertIn("vanguard@B", options)
            self.assertIn("vanguard@D", options)
            self.assertFalse(any("angel" in opt for opt in options), options)
            # Hidden-info privacy: opponent B cannot see the looked-at cards.
            self.assertNotIn("B", e.state.cards[angel.object_id].revealed_to)
            self.assertNotIn("B", e.state.cards[angel.object_id].known_to)

            # Choose Elite Vanguard attacking seat C (4-player recipient choice).
            result = game.act("pilot:A", {"action_id": "choose", "winota_choice": "vanguard@C"})
            self.assertTrue(result.ok, result)
            self.assertEqual(vanguard.zone, "battlefield")
            self.assertTrue(vanguard.tapped)
            # Verify attacking seat C and Indestructible keyword granted EOT.
            assignment = e.state.combat.attackers.get(vanguard.object_id)
            self.assertEqual(assignment, "C")
            keywords = {k.casefold() for k in (e._effective_card_data(vanguard).get("keywords") or ())}
            self.assertIn("indestructible", keywords)
            # Did not re-trigger Winota!
            self.assertEqual(len([i for i in e.state.stack if "Winota" in i.label]), 0)
            self.replay(game, load=True)

    def test_fam_static_p1_winota_human_and_changeling_do_not_trigger_and_decline(self):
        with _with_synth_registry(self.synth_registry):
            game, e, winota = self._new_winota_game(4302)
            changeling = self.add(e, "Universal Automaton", seat="A", ref="auto-atk", zone="battlefield")
            bears = self.add(e, "Grizzly Bears", seat="A", ref="bears", zone="battlefield")
            vanguard = self.add(e, "Elite Vanguard", seat="A", ref="vanguard", zone="library")
            self._stack_top(e, "A", [vanguard])

            # Attacking with Winota (Human) or Changeling (has Human subtype) does NOT trigger.
            self._declare_attack(game, e, winota, defender="B")
            e._stabilize()
            self.assertEqual(len([i for i in e.state.stack if "Winota" in i.label]), 0)

            self._declare_attack(game, e, changeling, defender="B")
            e._stabilize()
            self.assertEqual(len([i for i in e.state.stack if "Winota" in i.label]), 0)

            # Attacking with Grizzly Bears triggers; declining leaves vanguard in library.
            self._declare_attack(game, e, bears, defender="B")
            e._stabilize()
            self.until(
                game,
                lambda s: s.state.pending_decision is not None
                and s.state.pending_decision.kind != "priority",
            )
            result = game.act("pilot:A", {"action_id": "choose", "winota_choice": "decline"})
            self.assertTrue(result.ok, result)
            self.assertEqual(vanguard.zone, "library")
            self.replay(game, load=True)

    def test_fam_static_p1_winota_no_humans_in_top6_auto_bottoms(self):
        with _with_synth_registry(self.synth_registry):
            game, e, _winota = self._new_winota_game(4303)
            dog = self.add(e, "Isamaru, Hound of Konda", seat="A", ref="dog", zone="battlefield")
            angel = self.add(e, "Serra Angel", seat="A", ref="angel", zone="library")
            self._stack_top(e, "A", [angel])
            lib_before = len(e.state.players["A"].zones["library"])

            self._declare_attack(game, e, dog, defender="B")
            e._stabilize()
            self.resolve(game)
            self.assertEqual(angel.zone, "library")
            self.assertEqual(len(e.state.players["A"].zones["library"]), lib_before)

    def test_fam_static_p1_winota_planeswalker_recipient_and_changeling_pick(self):
        with _with_synth_registry(self.synth_registry):
            game, e, _winota = self._new_winota_game(4304)
            dog = self.add(e, "Isamaru, Hound of Konda", seat="A", ref="dog", zone="battlefield")
            chandra = self.add(e, "Chandra, Torch of Defiance", seat="B", ref="chandra", zone="battlefield")
            chandra.counters["loyalty"] = 4
            changeling = self.add(e, "Universal Automaton", seat="A", ref="auto-lib", zone="library")
            self._stack_top(e, "A", [changeling])

            self._declare_attack(game, e, dog, defender="B")
            e._stabilize()
            self.until(
                game,
                lambda s: s.state.pending_decision is not None
                and s.state.pending_decision.kind != "priority",
            )
            payload_a = e.state.pending_decision.payload_by_actor["A"]
            options = payload_a["legal_actions"][0]["choice_schema"]["legal_values"]
            self.assertIn("auto-lib@chandra", options)
            result = game.act("pilot:A", {"action_id": "choose", "winota_choice": "auto-lib@chandra"})
            self.assertTrue(result.ok, result)
            self.assertEqual(changeling.zone, "battlefield")
            self.assertTrue(changeling.tapped)
            assignment = e.state.combat.attackers.get(changeling.object_id)
            self.assertEqual(assignment, chandra.ref)
            keywords = {k.casefold() for k in (e._effective_card_data(changeling).get("keywords") or ())}
            self.assertIn("indestructible", keywords)


if __name__ == "__main__":
    unittest.main()
