"""P1 #38: K'rrik, Son of Yawgmoth — repeatable {B} -> 2 life payment replacement
across spell costs (including instants and multi-{B} costs) and activated ability costs.

Fail-closed under the default registry until `mana.payment.black_to_phyrexian_life`
is registered; verified end-to-end under a synthetic registry copy with live
casting, K'rrik's +1/+1 cast trigger, activated ability payment, negative filters,
life cap enforcement, and `replay(load=True)`.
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
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.casting.optional_life_costs import (
    black_to_phyrexian_life_providers,
    optional_life_cost_variants,
)
from quorune.rules.optional_life_cost_model import (
    BLACK_PHYREXIAN_LIFE_CAPABILITY,
    BLACK_PHYREXIAN_LIFE_HANDLER,
    OPTIONAL_LIFE_COST_FIELD,
    BlackToPhyrexianLifeSpec,
    optional_life_cost_amount,
)
from quorune.semantic_runtime.cast_costs import default_cast_cost_component_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.optional_life_costs import BlackToPhyrexianLifeHandler
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


def _synthetic_krrik_registry(default_registry):
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    template_row = deepcopy(
        next(r for r in raw["capabilities"] if r["id"] == "casting.cost.optional_life_colored_reduction")
    )
    template_row.update(
        {
            "id": BLACK_PHYREXIAN_LIFE_CAPABILITY,
            "status": "trusted",
            "official_rules": ["107.4f", "118.3b", "118.8", "119.4", "119.8", "601.2f", "601.2h", "602.2b"],
            "dependencies": ["casting.additional_cost.fixed_life_payment"],
            "blockers": [],
        }
    )
    raw["capabilities"] = [r for r in raw["capabilities"] if r["id"] != BLACK_PHYREXIAN_LIFE_CAPABILITY]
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


class FamilyStaticP1KrrikTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-static-p1-krrik.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-static-p1-krrik.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.registry = cls.default_registry
        cls.synth_registry = _synthetic_krrik_registry(cls.default_registry)
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Family D P1 Krrik fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    tearDownClass = native_database_teardown()

    def _legal_actions(self, game, actor="A"):
        return game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]["legal"]["actions"]

    def _new_krrik_game(self, seed):
        game = self.session(seed)
        e = game.engine
        krrik_rec = self.db.lookup("K'rrik, Son of Yawgmoth", fuzzy=False)
        for program in generated_programs(
            self.db,
            krrik_rec,
            trust_level="trusted",
            capability_registry=self.synth_registry,
            capability_profile="commander_review",
        ):
            e.semantics.put(program)
        krrik = self.add(e, "K'rrik, Son of Yawgmoth", seat="A", ref="krrik", zone="battlefield")
        return game, e, krrik

    def test_fam_static_p1_krrik_default_fail_closed_and_synth_exact(self):
        rec = self.db.lookup("K'rrik, Son of Yawgmoth", fuzzy=False)
        default_ir = compile_oracle_card(
            rec,
            capability_registry=self.default_registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        excluded = {BLACK_PHYREXIAN_LIFE_CAPABILITY}
        while True:
            added = {
                r["id"]
                for r in raw["capabilities"]
                if r["id"] not in excluded and excluded.intersection(r.get("dependencies", ()))
            }
            if not added:
                break
            excluded |= added
        raw["capabilities"] = [r for r in raw["capabilities"] if r["id"] not in excluded]
        stripped_reg = CapabilityRegistry(raw)
        stripped_reg.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        with _with_synth_registry(stripped_reg):
            stripped_ir = compile_oracle_card(
                rec,
                capability_registry=stripped_reg,
                capability_profile="commander_review",
            )
            self.assertNotEqual("exact", stripped_ir.status, "Stripped registry must keep K'rrik fail-closed")
            for program in generated_programs(
                self.db, rec, capability_registry=stripped_reg, capability_profile="commander_review",
            ):
                self.assertNotIn(BLACK_PHYREXIAN_LIFE_HANDLER, {d.get("handler_id") for d in program.handlers})

        with _with_synth_registry(self.synth_registry):
            synth_ir = compile_oracle_card(
                rec,
                capability_registry=self.synth_registry,
                capability_profile="commander_review",
            )
            self.assertEqual("exact", synth_ir.status, synth_ir.material_residuals)
            programs = generated_programs(
                self.db, rec, capability_registry=self.synth_registry, capability_profile="commander_review",
            )
        self.assertIn(BLACK_PHYREXIAN_LIFE_HANDLER, {d.get("handler_id") for p in programs for d in p.handlers})

    def test_fam_static_p1_krrik_spec_and_handler_mutants(self):
        spec = BlackToPhyrexianLifeSpec()
        raw = spec.to_dict()
        self.assertEqual(BlackToPhyrexianLifeSpec.from_dict(raw), spec)
        for bad_raw in (
            {**raw, "color": "R"},
            {**raw, "repeatable": False},
            {**raw, "life": 1},
            {**raw, "reduction": 2},
            {**raw, "schema_version": 1},
            {**raw, "schema_version": True},
            {**raw, "extra": 1},
        ):
            with self.assertRaises(ValueError):
                BlackToPhyrexianLifeSpec.from_dict(bad_raw)

        # v1 must still reject repeated source; v2 requires a repeatable {B} provider.
        provider_v1 = {"source": "s1", "logical": "s1@1", "program": "p1",
                       "cost": {"schema_version": 1, "color": "B", "life": 2, "reduction": 1}}
        with self.assertRaises(ValueError):
            optional_life_cost_amount({
                "id": "normal+life-reduction:000000000000000000000000",
                OPTIONAL_LIFE_COST_FIELD: {"schema_version": 1, "base_option": "normal", "sources": [provider_v1, provider_v1]},
            })
        with self.assertRaises(ValueError):
            optional_life_cost_amount({
                "id": "normal+life-reduction:000000000000000000000000",
                OPTIONAL_LIFE_COST_FIELD: {"schema_version": 2, "base_option": "normal", "sources": [provider_v1]},
            })

        handler = BlackToPhyrexianLifeHandler()
        with self.assertRaises(SemanticNodeError):
            handler.validate({
                "handler_id": "modification.cast-cost.optional-life-color.v1",
                "schema_version": 1,
                "event": "cast.cost.modify",
                "requires_complete_card_program": True,
                "cost": raw,
            })

    def test_fam_static_p1_krrik_spell_instant_and_multi_b_plus_trigger_replay(self):
        with _with_synth_registry(self.synth_registry):
            game, e, krrik = self._new_krrik_game(4201)
            ritual = self.add(e, "Dark Ritual", seat="A", ref="ritual", zone="hand")
            murder = self.add(e, "Murder", seat="A", ref="murder", zone="hand")
            victim = self.add(e, "Grizzly Bears", seat="B", ref="victim", zone="battlefield")
            life_before = e.state.players["A"].life

            # Cast Dark Ritual ({B} instant!) with 0 mana, paying 2 life via K'rrik.
            scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={})
            ritual_action = next(
                a for a in self._legal_actions(game)
                if a.get("action") in ("cast", "cast_spell") and a.get("card") == ritual.ref
            )
            ritual_opt = next(o for o in ritual_action["cost_options"] if o.get("additional_life") == 2)
            result = game.act("pilot:A", {"action_id": ritual_action["id"], "cost_option": ritual_opt["id"], "pay": "auto"})
            self.assertTrue(result.ok, result)
            self.assertEqual(e.state.players["A"].life, life_before - 2)
            self.resolve(game)
            self.assertEqual(krrik.counters.get("+1/+1"), 1)
            self.assertEqual(e.state.players["A"].mana_pool.get("B"), 3)
            self.replay(game, load=True)

            # Cast Murder ({1}{B}{B} instant!) paying {1} + 4 life (both {B} pips replaced).
            scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={"W": 1})
            murder_action = next(
                a for a in self._legal_actions(game)
                if a.get("action") in ("cast", "cast_spell") and a.get("card") == murder.ref
            )
            murder_opt = next(o for o in murder_action["cost_options"] if o.get("additional_life") == 4)
            result = game.act("pilot:A", {"action_id": murder_action["id"], "cost_option": murder_opt["id"], "targets": [victim.ref], "pay": "auto"})
            self.assertTrue(result.ok, result)
            self.assertEqual(e.state.players["A"].life, life_before - 6)
            self.resolve(game)
            self.assertEqual(victim.zone, "graveyard")
            self.assertEqual(krrik.counters.get("+1/+1"), 2)
            self.replay(game, load=True)

    def test_fam_static_p1_krrik_all_four_b_and_life_cap_replay(self):
        with _with_synth_registry(self.synth_registry):
            game, e, krrik = self._new_krrik_game(4202)
            oblit = self.add(e, "Phyrexian Obliterator", seat="A", ref="oblit", zone="hand")
            life_before = e.state.players["A"].life

            # Life=5 caps replacement to at most 2 {B} pips (4 life), never 6 or 8.
            e.state.players["A"].life = 5
            base = [{"id": "normal", "kind": "mana", "label": "Cast", "requirements": {"GENERIC": 0, "W": 0, "U": 0, "B": 4, "R": 0, "G": 0, "C": 0}}]
            variants = optional_life_cost_variants(e, "A", oblit, base, cast_type_line="Creature — Phyrexian Horror")
            amounts = sorted(optional_life_cost_amount(v) for v in variants)
            self.assertEqual(amounts, [0, 2, 4])

            # With full life, cast Phyrexian Obliterator ({B}{B}{B}{B}) for 0 mana + 8 life.
            e.state.players["A"].life = life_before
            scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={})
            oblit_action = next(
                a for a in self._legal_actions(game)
                if a.get("action") in ("cast", "cast_spell") and a.get("card") == oblit.ref
            )
            oblit_opt = next(o for o in oblit_action["cost_options"] if o.get("additional_life") == 8)
            result = game.act("pilot:A", {"action_id": oblit_action["id"], "cost_option": oblit_opt["id"], "pay": "auto"})
            self.assertTrue(result.ok, result)
            self.assertEqual(e.state.players["A"].life, life_before - 8)
            self.resolve(game)
            self.assertEqual(oblit.zone, "battlefield")
            self.assertEqual(krrik.counters.get("+1/+1"), 1)
            self.replay(game, load=True)

    def test_fam_static_p1_krrik_negatives_and_non_black_spells(self):
        with _with_synth_registry(self.synth_registry):
            game, e, krrik = self._new_krrik_game(4203)
            bears = self.add(e, "Grizzly Bears", seat="A", ref="bears", zone="hand")
            sol = self.add(e, "Sol Ring", seat="A", ref="sol", zone="hand")
            ritual = self.add(e, "Dark Ritual", seat="A", ref="ritual", zone="hand")

            # Non-black spells with 0 {B} pips emit zero life-reduction variants.
            bears_base = [{"id": "normal", "kind": "mana", "label": "Cast", "requirements": {"GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0}}]
            sol_base = [{"id": "normal", "kind": "mana", "label": "Cast", "requirements": {"GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}}]
            self.assertEqual(len(optional_life_cost_variants(e, "A", bears, bears_base, cast_type_line="Creature — Bear")), 1)
            self.assertEqual(len(optional_life_cost_variants(e, "A", sol, sol_base, cast_type_line="Artifact")), 1)

            # Opponent does not benefit from A's K'rrik.
            self.assertEqual(black_to_phyrexian_life_providers(e, "B"), ())

            # Phased-out K'rrik grants nothing.
            krrik.phased_out = True
            self.assertEqual(black_to_phyrexian_life_providers(e, "A"), ())
            krrik.phased_out = False

            # With only 1 life and 0 mana, Dark Ritual cannot be cast.
            e.state.players["A"].life = 1
            self.prepare(game, actor="A", active="A", mana={})
            self.assertFalse(any(
                a.get("action") in ("cast", "cast_spell") and a.get("card") == ritual.ref
                for a in self._legal_actions(game)
            ))

    def test_fam_static_p1_krrik_activated_ability_b_to_life_replay(self):
        with _with_synth_registry(self.synth_registry):
            game, e, _krrik = self._new_krrik_game(4204)
            shade = self.add(e, "Nantuko Shade", seat="A", ref="shade", zone="battlefield")
            life_before = e.state.players["A"].life

            # 0 mana, full life -> activate {B}: +1/+1 until EOT by paying 2 life!
            scenario.prepare_checkpoint(self, game, actor="A", active="A", mana={})
            pump_action = next(
                a for a in self._legal_actions(game)
                if a.get("action") == "activate" and a.get("source") == shade.ref
            )
            result = game.act("pilot:A", {"action_id": pump_action["id"], "cost_option": "black-life:1", "pay": "auto"})
            self.assertTrue(result.ok, result)
            self.assertEqual(e.state.players["A"].life, life_before - 2)
            self.resolve(game)
            chars = e._effective_card_data(shade)
            self.assertEqual((str(chars.get("power")), str(chars.get("toughness"))), ("3", "2"))
            self.replay(game, load=True)

            # With 1 life and 0 mana, activation is unpayable (no legal action offered).
            e.state.players["A"].life = 1
            self.prepare(game, actor="A", active="A", mana={})
            self.assertFalse(any(
                a.get("action") == "activate" and a.get("source") == shade.ref
                for a in self._legal_actions(game)
            ))


if __name__ == "__main__":
    unittest.main()
