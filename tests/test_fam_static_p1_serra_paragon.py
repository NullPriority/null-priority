"""P1 #157: Serra Paragon — once-per-turn graveyard land/MV<=3 permanent grant
with incarnation-bound LKI death trigger (exile + gain 2 life).

Fail-closed under the default registry until
`casting.permission.source_once_graveyard_mv3_death_exile_life` is registered;
verified end-to-end under a synthetic registry copy with live land play,
permanent spell cast, shared once-per-turn enforcement, negative filters,
controller-at-departure CR 603.3a, non-graveyard departures, LKI exile skip
with unconditional +2 life gain, and `replay(load=True)`.
"""
import scenario_protocol_fixture as scenario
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
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.casting.turn_cast_grants import current_turn_cast_grants
from quorune.rules.death_exile_life_grant import DEATH_EXILE_LIFE_FIELD
from quorune.rules.source_land_plays import source_land_play_choices
from quorune.rules.turn_cast_grant_model import (
    GRAVEYARD_SPELL_PERMANENT_TYPES,
    TURN_CAST_SERRA_CAPABILITY,
    TURN_CAST_SERRA_HANDLER,
    TurnCastGrantScope,
    TurnCastGrantSpec,
    once_graveyard_mv3_death_exile_life_grant,
)
from quorune.semantic_runtime.cast_costs import default_cast_cost_component_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.turn_cast_grants import death_exile_life_turn_grant_handler
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


def _synthetic_serra_registry(default_registry):
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    template_row = deepcopy(
        next(r for r in raw["capabilities"] if r["id"] == "casting.permission.source_graveyard_permanent_types")
    )
    template_row.update(
        {
            "id": TURN_CAST_SERRA_CAPABILITY,
            "status": "trusted",
            "official_rules": ["113.6", "118.8", "305.1", "305.2", "400.7", "601.2", "603.3a", "603.10a", "707.2"],
            "dependencies": ["casting.permission.source_once_per_turn"],
            "blockers": [],
        }
    )
    raw["capabilities"] = [r for r in raw["capabilities"] if r["id"] != TURN_CAST_SERRA_CAPABILITY]
    raw["capabilities"].append(template_row)
    synth = CapabilityRegistry(raw)
    synth.mark_evidence_verified(default_registry.evidence_fingerprint)
    return synth


@contextmanager
def _with_synth_registry(synth_registry):
    default_cast_cost_component_registry.cache_clear()
    try:
        with (
            patch("quorune.rules.capabilities.load_default_capability_registry", return_value=synth_registry),
            patch("quorune.semantic_runtime.cast_costs.load_default_capability_registry", return_value=synth_registry),
        ):
            default_cast_cost_component_registry.cache_clear()
            yield
    finally:
        default_cast_cost_component_registry.cache_clear()


class FamilyStaticP1SerraParagonTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-static-p1-serra-paragon.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-static-p1-serra-paragon.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.registry = cls.default_registry
        cls.synth_registry = _synthetic_serra_registry(cls.default_registry)
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Family D P1 Serra Paragon fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    tearDownClass = native_database_teardown()

    def _legal_actions(self, game, actor="A"):
        return game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]["legal"]["actions"]

    def _new_serra_game(self, seed):
        game = self.session(seed)
        e = game.engine
        serra_rec = self.db.lookup("Serra Paragon", fuzzy=False)
        for program in generated_programs(
            self.db,
            serra_rec,
            trust_level="trusted",
            capability_registry=self.synth_registry,
            capability_profile="commander_review",
        ):
            e.semantics.put(program)
        serra = self.add(e, "Serra Paragon", seat="A", ref="serra", zone="battlefield")
        return game, e, serra

    def test_fam_static_p1_serra_paragon_default_fail_closed_and_synth_exact(self):
        serra_rec = self.db.lookup("Serra Paragon", fuzzy=False)
        default_ir = compile_oracle_card(
            serra_rec,
            capability_registry=self.default_registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [r for r in raw["capabilities"] if r["id"] != TURN_CAST_SERRA_CAPABILITY]
        stripped_reg = CapabilityRegistry(raw)
        stripped_reg.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        with _with_synth_registry(stripped_reg):
            stripped_ir = compile_oracle_card(
                serra_rec,
                capability_registry=stripped_reg,
                capability_profile="commander_review",
            )
            self.assertNotEqual("exact", stripped_ir.status, "Stripped registry must keep Serra Paragon fail-closed")
            # Provisional registration must never raise Unknown runtime handler ID.
            for program in generated_programs(
                self.db,
                serra_rec,
                capability_registry=stripped_reg,
                capability_profile="commander_review",
            ):
                self.assertNotIn(TURN_CAST_SERRA_HANDLER, {d.get("handler_id") for d in program.handlers})

        with _with_synth_registry(self.synth_registry):
            synth_ir = compile_oracle_card(
                serra_rec,
                capability_registry=self.synth_registry,
                capability_profile="commander_review",
            )
            self.assertEqual("exact", synth_ir.status, synth_ir.material_residuals)
            programs = generated_programs(
                self.db,
                serra_rec,
                capability_registry=self.synth_registry,
                capability_profile="commander_review",
            )
        handlers = {d.get("handler_id") for p in programs for d in p.handlers}
        self.assertIn(TURN_CAST_SERRA_HANDLER, handlers)

    def test_fam_static_p1_serra_paragon_spec_and_handler_mutants(self):
        good = once_graveyard_mv3_death_exile_life_grant()
        self.assertEqual(good.handler_id, TURN_CAST_SERRA_HANDLER)
        self.assertEqual(TurnCastGrantSpec.from_dict(good.to_dict()), good)
        self.assertEqual(good.to_dict()["schema_version"], 10)

        bad_specs = (
            dict(
                origins=("graveyard",),
                predicates_any=(ObjectQuerySpec(zones=("graveyard",), types_any=GRAVEYARD_SPELL_PERMANENT_TYPES, token=False, mana_value_max=4),),
                allow_land_play=True,
                source_scope=TurnCastGrantScope.ONCE_GRAVEYARD_MV3_DEATH_EXILE_LIFE,
            ),
            dict(
                origins=("hand",),
                predicates_any=(ObjectQuerySpec(zones=("graveyard",), types_any=GRAVEYARD_SPELL_PERMANENT_TYPES, token=False, mana_value_max=3),),
                allow_land_play=True,
                source_scope=TurnCastGrantScope.ONCE_GRAVEYARD_MV3_DEATH_EXILE_LIFE,
            ),
            dict(
                origins=("graveyard",),
                predicates_any=(ObjectQuerySpec(zones=("graveyard",), types_any=GRAVEYARD_SPELL_PERMANENT_TYPES, token=False, mana_value_max=3),),
                allow_land_play=False,
                source_scope=TurnCastGrantScope.ONCE_GRAVEYARD_MV3_DEATH_EXILE_LIFE,
            ),
            dict(
                origins=("graveyard",),
                predicates_any=(ObjectQuerySpec(zones=("graveyard",), types_any=GRAVEYARD_SPELL_PERMANENT_TYPES, token=False, mana_value_max=3),),
                allow_land_play=True,
                without_mana_cost=True,
                source_scope=TurnCastGrantScope.ONCE_GRAVEYARD_MV3_DEATH_EXILE_LIFE,
            ),
            dict(
                origins=("graveyard",),
                predicates_any=(ObjectQuerySpec(zones=("graveyard",), types_any=GRAVEYARD_SPELL_PERMANENT_TYPES, token=False, mana_value_max=3),),
                allow_land_play=True,
                cast_rider="graveyard_exile",
                source_scope=TurnCastGrantScope.ONCE_GRAVEYARD_MV3_DEATH_EXILE_LIFE,
            ),
            dict(
                origins=("graveyard",),
                predicates_any=(ObjectQuerySpec(zones=("graveyard",), types_any=GRAVEYARD_SPELL_PERMANENT_TYPES, token=False, mana_value_max=3),),
                allow_land_play=False,
                source_scope=TurnCastGrantScope.ONCE_ON_OWN_TURN,
            ),
        )
        for kwargs in bad_specs:
            with self.assertRaises(ValueError):
                TurnCastGrantSpec(**kwargs)

        raw = good.to_dict()
        for bad_raw in (
            {**raw, "schema_version": True},
            {**raw, "extra": 1},
            {**raw, "schema_version": 5},
        ):
            with self.assertRaises(ValueError):
                TurnCastGrantSpec.from_dict(bad_raw)

        handler = death_exile_life_turn_grant_handler()
        with self.assertRaises(SemanticNodeError):
            handler.validate(
                {
                    "handler_id": "permission.cast.source-once-own-turn.v1",
                    "schema_version": 1,
                    "event": "cast.cost",
                    "requires_complete_card_program": True,
                    "grant": raw,
                }
            )

    def test_fam_static_p1_serra_paragon_land_play_and_death_trigger_replay(self):
        with _with_synth_registry(self.synth_registry):
            game, e, serra = self._new_serra_game(4101)
            plains = self.add(e, "Plains", seat="A", ref="gy-plains", zone="graveyard")
            sol_ring = self.add(e, "Sol Ring", seat="A", ref="gy-sol", zone="graveyard")
            life_before = e.state.players["A"].life
            scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"W": 1})

            # Land play choice from graveyard uses Serra Paragon.
            choices = source_land_play_choices(e, "A", plains)
            self.assertEqual(len(choices), 1)
            self.assertTrue(current_turn_cast_grants(e, "A", sol_ring))

            action = next(
                a for a in self._legal_actions(game)
                if a.get("action") == "play_land" and a.get("card") == plains.ref
            )
            game.act("pilot:A", {"action_id": action["id"]})
            self.assertEqual(plains.zone, "battlefield")
            self.assertEqual(plains.annotations.get(DEATH_EXILE_LIFE_FIELD, {}).get("schema_version"), 2)
            # Replay verifies the land play + persistent Layer-6 death trigger state round-trip.
            self.replay(game, load=True)

            # Shared once-per-turn allowance now blocks casting Sol Ring from graveyard.
            self.assertEqual(current_turn_cast_grants(e, "A", sol_ring), ())

            # Granted trigger persists even after Serra Paragon leaves the battlefield.
            e.move_card(serra.object_id, "graveyard", reason="destroyed")
            e.move_card(plains.object_id, "graveyard", reason="destroyed", semantic_events=True)
            e._stabilize()
            self.resolve(game)
            self.assertEqual(plains.zone, "exile")
            self.assertEqual(e.state.players["A"].life, life_before + 2)

    def test_fam_static_p1_serra_paragon_spell_cast_mv3_and_death_trigger_replay(self):
        with _with_synth_registry(self.synth_registry):
            game, e, _serra = self._new_serra_game(4102)
            bears = self.add(e, "Grizzly Bears", seat="A", ref="gy-bears", zone="graveyard")
            plains = self.add(e, "Plains", seat="A", ref="gy-plains", zone="graveyard")
            life_a_before = e.state.players["A"].life
            life_b_before = e.state.players["B"].life
            scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"G": 2})

            cast_action = next(
                a for a in self._legal_actions(game)
                if a.get("action") in ("cast", "cast_spell") and a.get("card") == bears.ref
            )
            game.act("pilot:A", {"action_id": cast_action["id"], "pay": "auto"})
            self.assertEqual(bears.zone, "stack")
            # Shared once-per-turn allowance blocks graveyard land play immediately.
            self.assertEqual(current_turn_cast_grants(e, "A", plains, for_land=True), ())
            self.resolve(game)
            self.assertEqual(bears.zone, "battlefield")
            self.assertEqual(bears.annotations.get(DEATH_EXILE_LIFE_FIELD, {}).get("schema_version"), 2)
            self.replay(game, load=True)

            # CR 603.3a: controller of the permanent as it dies gains the 2 life.
            bears.controller = "B"
            e.move_card(bears.object_id, "graveyard", reason="destroyed", semantic_events=True)
            e._stabilize()
            self.resolve(game)
            self.assertEqual(bears.zone, "exile")
            self.assertEqual(e.state.players["A"].life, life_a_before)
            self.assertEqual(e.state.players["B"].life, life_b_before + 2)

    def test_fam_static_p1_serra_paragon_negatives_and_non_graveyard_departures(self):
        with _with_synth_registry(self.synth_registry):
            game, e, serra = self._new_serra_game(4103)
            dragon = self.add(e, "Shivan Dragon", seat="A", ref="gy-dragon", zone="graveyard")
            bolt = self.add(e, "Lightning Bolt", seat="A", ref="gy-bolt", zone="graveyard")
            sol_ring = self.add(e, "Sol Ring", seat="A", ref="gy-sol", zone="graveyard")
            bears = self.add(e, "Grizzly Bears", seat="A", ref="gy-bears", zone="graveyard")
            life_before = e.state.players["A"].life
            self.prepare(game, actor="A", active="A", mana={"C": 2, "G": 2})

            # MV > 3 permanent and MV <= 3 non-permanent are rejected.
            self.assertEqual(current_turn_cast_grants(e, "A", dragon), ())
            self.assertEqual(current_turn_cast_grants(e, "A", bolt), ())
            self.assertTrue(current_turn_cast_grants(e, "A", sol_ring))

            # Phased-out Serra Paragon grants nothing.
            serra.phased_out = True
            self.assertEqual(current_turn_cast_grants(e, "A", sol_ring), ())
            serra.phased_out = False

            # Opponent's turn grants nothing.
            e.state.active_player = "B"
            self.assertEqual(current_turn_cast_grants(e, "A", sol_ring), ())
            e.state.active_player = "A"

            # Cast Sol Ring, resolve, bounce to hand -> no death trigger, annotation cleared.
            self.prepare(game, actor="A", active="A", mana={"C": 1})
            sol_action = next(
                a for a in self._legal_actions(game)
                if a.get("action") in ("cast", "cast_spell") and a.get("card") == sol_ring.ref
            )
            game.act("pilot:A", {"action_id": sol_action["id"], "pay": "auto"})
            self.resolve(game)
            self.assertEqual(sol_ring.zone, "battlefield")
            e.move_card(sol_ring.object_id, "hand", reason="bounced", semantic_events=True)
            e._stabilize()
            self.resolve(game)
            self.assertEqual(sol_ring.zone, "hand")
            self.assertNotIn(DEATH_EXILE_LIFE_FIELD, sol_ring.annotations)
            self.assertEqual(e.state.players["A"].life, life_before)

            # Next turn: cast Grizzly Bears, resolve, exile directly -> no death trigger.
            e.state.turn_sequence += 1
            self.prepare(game, actor="A", active="A", mana={"G": 2})
            bears_action = next(
                a for a in self._legal_actions(game)
                if a.get("action") in ("cast", "cast_spell") and a.get("card") == bears.ref
            )
            game.act("pilot:A", {"action_id": bears_action["id"], "pay": "auto"})
            self.resolve(game)
            self.assertEqual(bears.zone, "battlefield")
            e.move_card(bears.object_id, "exile", reason="exiled", semantic_events=True)
            e._stabilize()
            self.resolve(game)
            self.assertEqual(bears.zone, "exile")
            self.assertEqual(e.state.players["A"].life, life_before)

    def test_fam_static_p1_serra_paragon_lki_removed_from_gy_still_gains_life_replay(self):
        with _with_synth_registry(self.synth_registry):
            game, e, _serra = self._new_serra_game(4104)
            bears = self.add(e, "Grizzly Bears", seat="A", ref="gy-bears", zone="graveyard")
            life_before = e.state.players["A"].life
            self.prepare(game, actor="A", active="A", mana={"G": 2})

            cast_action = next(
                a for a in self._legal_actions(game)
                if a.get("action") in ("cast", "cast_spell") and a.get("card") == bears.ref
            )
            game.act("pilot:A", {"action_id": cast_action["id"], "pay": "auto"})
            self.resolve(game)
            self.assertEqual(bears.zone, "battlefield")

            # Die -> trigger placed on stack; move card out of graveyard before resolution.
            e.move_card(bears.object_id, "graveyard", reason="destroyed", semantic_events=True)
            e._stabilize()
            self.assertTrue(
                any(item.context.get("death_exile_life") for item in e.state.stack),
                "Expected Serra Paragon death trigger on stack",
            )
            e.move_card(bears.object_id, "hand", reason="returned to hand")
            self.assertEqual(bears.zone, "hand")
            self.checkpoint(game)

            # Resolve trigger: exile skipped cleanly, +2 life STILL gained.
            self.resolve(game)
            self.assertEqual(bears.zone, "hand")
            self.assertEqual(e.state.players["A"].life, life_before + 2)
            self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
