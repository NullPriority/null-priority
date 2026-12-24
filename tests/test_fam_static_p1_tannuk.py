"""P1 #171: Tannuk, Steadfast Second — hand-zone Warp keyword grant (CR 702.185a).
Fail-closed under the default registry until `continuous.ability.hand_warp_grant`
is registered; tested end-to-end under a synthetic registry copy including live
compiled_fixed_cast_lifecycle_specs and lifecycle_costs alternate-cost generation.
"""
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.cast_lifecycles import FixedCastLifecycleKind
from quorune.compiled_cast_lifecycles import compiled_fixed_cast_lifecycle_specs
from quorune.compiler.hand_warp_grants import compile_hand_warp_nodes
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.casting.lifecycle_costs import with_fixed_cast_lifecycle_costs
from quorune.semantic_runtime.hand_warp_grants import (
    HAND_WARP_GRANT_CAPABILITY,
    HAND_WARP_GRANT_HANDLER,
    HandWarpGrantHandler,
)
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


def _synthetic_warp_registry(default_registry):
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    template_row = deepcopy(
        next(r for r in raw["capabilities"] if r["id"] == "continuous.ability.hand_ninjutsu_grant")
    )
    template_row.update(
        {
            "id": HAND_WARP_GRANT_CAPABILITY,
            "status": "trusted",
            "official_rules": ["611.3a", "611.3b", "613.1f", "702.185a"],
            "dependencies": ["casting.lifecycle.fixed_public"],
            "blockers": [],
        }
    )
    raw["capabilities"] = [r for r in raw["capabilities"] if r["id"] != HAND_WARP_GRANT_CAPABILITY]
    raw["capabilities"].append(template_row)
    synth = CapabilityRegistry(raw)
    synth.mark_evidence_verified(default_registry.evidence_fingerprint)
    return synth


class FamilyStaticP1TannukTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-static-p1-tannuk.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-static-p1-tannuk.json"], path)
        cls.db = CardDatabase(path)
        cls.default_registry = load_default_capability_registry()
        cls.registry = cls.default_registry
        cls.synth_registry = _synthetic_warp_registry(cls.default_registry)
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Family D P1 Tannuk fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    tearDownClass = native_database_teardown()

    def test_fam_static_p1_tannuk_fail_closed_default_and_exact_with_cap(self):
        tannuk = self.db.lookup("Tannuk, Steadfast Second", fuzzy=False)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [r for r in raw["capabilities"] if r["id"] != HAND_WARP_GRANT_CAPABILITY]
        stripped_registry = CapabilityRegistry(raw)
        stripped_registry.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        stripped_ir = compile_oracle_card(
            tannuk,
            capability_registry=stripped_registry,
            capability_profile="commander_review",
        )
        # When the capability is stripped, stays cleanly partial without emitting an unregistered handler descriptor.
        self.assertNotEqual("exact", stripped_ir.status)
        default_ir = compile_oracle_card(
            tannuk,
            capability_registry=self.default_registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        synth_ir = compile_oracle_card(
            tannuk,
            capability_registry=self.synth_registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", synth_ir.status, synth_ir.material_residuals)

        # Bonus sibling: Sliver Weftwinder warp grant compiles cleanly (conjure line stays residual).
        weft = self.db.lookup("Sliver Weftwinder", fuzzy=False)
        weft_stripped = compile_oracle_card(
            weft,
            capability_registry=stripped_registry,
            capability_profile="commander_review",
        )
        self.assertEqual(2, len(weft_stripped.material_residuals))
        weft_def = compile_oracle_card(
            weft,
            capability_registry=self.default_registry,
            capability_profile="commander_review",
        )
        self.assertEqual(1, len(weft_def.material_residuals))
        weft_syn = compile_oracle_card(
            weft,
            capability_registry=self.synth_registry,
            capability_profile="commander_review",
        )
        self.assertEqual(1, len(weft_syn.material_residuals))
        self.assertIn("conjure", weft_syn.material_residuals[0].text.casefold())

    def test_fam_static_p1_tannuk_negative_schema_and_cost_mutants(self):
        tannuk = self.db.lookup("Tannuk, Steadfast Second", fuzzy=False)
        ir = compile_oracle_card(
            tannuk,
            capability_registry=self.synth_registry,
            capability_profile="commander_review",
        )
        handler = HandWarpGrantHandler()
        descriptor = next(
            n.handlers[0]
            for n in ir.faces[0].nodes
            if n.handlers and n.handlers[0].get("handler_id") == HAND_WARP_GRANT_HANDLER
        )
        handler.validate(descriptor)
        for mutate in (
            lambda d: d.update(schema_version=True),
            lambda d: d.update(extra=1),
            lambda d: d.update(event="activate"),
            lambda d: d.update(cost_text=""),
            lambda d: d.update(cost_text="{X}"),
            lambda d: d.update(predicates_any=[]),
            lambda d: d["predicates_any"][0].update(zones=["graveyard"]),
            lambda d: d["predicates_any"][0].update(subtypes_all=["goblin"]),
        ):
            bad = deepcopy(descriptor)
            mutate(bad)
            with self.assertRaises(ValueError):
                handler.validate(bad)
        self.assertIsNone(
            compile_hand_warp_nodes(
                node_id="n1",
                line=1,
                material_line="Artifact cards in your hand have warp {2}{R}.",
                span=None,
                capability_registry=self.synth_registry,
                capability_profile="commander_review",
                residuals=[],
            )
        )

    def test_fam_static_p1_tannuk_live_granted_warp_filtering_and_cost_option(self):
        tannuk = self.db.lookup("Tannuk, Steadfast Second", fuzzy=False)
        ir = compile_oracle_card(
            tannuk,
            capability_registry=self.synth_registry,
            capability_profile="commander_review",
        )
        descriptor = next(
            n.handlers[0]
            for n in ir.faces[0].nodes
            if n.handlers and n.handlers[0].get("handler_id") == HAND_WARP_GRANT_HANDLER
        )
        game = self.session(71670101)
        e = game.engine
        from quorune.semantic_runtime import continuous_registry as cr

        cr.default_continuous_effect_component_registry.cache_clear()
        try:
            with patch.object(cr, "load_default_capability_registry", return_value=self.synth_registry):
                tannuk_card = self.add(e, "Tannuk, Steadfast Second", seat="A", ref="tannuk")
                lotus = self.add(e, "Gilded Lotus", seat="A", ref="lotus", zone="hand")
                dragon = self.add(e, "Shivan Dragon", seat="A", ref="dragon", zone="hand")
                bears = self.add(e, "Grizzly Bears", seat="A", ref="bears", zone="hand")
                opp_lotus = self.add(e, "Gilded Lotus", seat="B", ref="opp-lotus", zone="hand")
                bf_lotus = self.add(e, "Gilded Lotus", seat="A", ref="bf-lotus", zone="battlefield")
                gy_lotus = self.add(e, "Gilded Lotus", seat="A", ref="gy-lotus", zone="graveyard")

                warp_program = next(
                    p
                    for p in generated_programs(
                        self.db,
                        tannuk,
                        capability_registry=self.synth_registry,
                        capability_profile="commander_review",
                        trust_level="trusted",
                    )
                    if p.handlers and p.handlers[0].get("handler_id") == HAND_WARP_GRANT_HANDLER
                )
                warp_key = warp_program.key
                e.semantics.put(warp_program)
                orig_keys = e._effective_static_component_keys
                orig_trusted = e.semantic_program_is_current_trusted
                with (
                    patch.object(
                        e,
                        "_effective_static_component_keys",
                        side_effect=lambda c: (*orig_keys(c), warp_key) if c.object_id == tannuk_card.object_id else orig_keys(c),
                    ),
                    patch.object(
                        e,
                        "semantic_program_is_current_trusted",
                        side_effect=lambda p: True if p.key == warp_key else orig_trusted(p),
                    ),
                ):
                    # Positive 1: own artifact in hand gains warp {2}{R}.
                    lotus_specs = compiled_fixed_cast_lifecycle_specs(e, lotus)
                    self.assertEqual(1, len(lotus_specs))
                    self.assertIs(FixedCastLifecycleKind.WARP, lotus_specs[0].kind)
                    self.assertEqual("{2}{R}", lotus_specs[0].cost_text)

                    # Verify lifecycle_costs emits a real alternate cast option for Gilded Lotus.
                    updated_schema = with_fixed_cast_lifecycle_costs(
                        e,
                        lotus,
                        {"base_mana": {"GENERIC": 5}, "optional_costs": [], "alternate_costs": []},
                        suppress_source_costs=False,
                        actor="A",
                    )
                    self.assertIsNotNone(updated_schema)
                    alt = updated_schema["alternate_costs"]
                    self.assertEqual(1, len(alt))
                    self.assertEqual("warp", alt[0]["id"])
                    self.assertEqual("hand", alt[0]["source_zone"])
                    self.assertEqual(2, alt[0]["requirements"]["GENERIC"])
                    self.assertEqual(1, alt[0]["requirements"]["R"])

                    # Positive 2: own red creature in hand gains warp {2}{R}.
                    dragon_specs = compiled_fixed_cast_lifecycle_specs(e, dragon)
                    self.assertEqual(1, len(dragon_specs))
                    self.assertIs(FixedCastLifecycleKind.WARP, dragon_specs[0].kind)
                    self.assertEqual("{2}{R}", dragon_specs[0].cost_text)

                    # Negative 1: non-artifact non-red creature in own hand does NOT gain warp.
                    self.assertEqual((), compiled_fixed_cast_lifecycle_specs(e, bears))
                    # Negative 2: opponent's artifact in opponent's hand does NOT gain warp.
                    self.assertEqual((), compiled_fixed_cast_lifecycle_specs(e, opp_lotus))
                    # Negative 3: own artifact on battlefield or in graveyard does NOT gain warp.
                    self.assertEqual((), compiled_fixed_cast_lifecycle_specs(e, bf_lotus))
                    self.assertEqual((), compiled_fixed_cast_lifecycle_specs(e, gy_lotus))
                    # Negative 4: phased-out Tannuk does NOT grant warp.
                    tannuk_card.phased_out = True
                    self.assertEqual((), compiled_fixed_cast_lifecycle_specs(e, lotus))
        finally:
            cr.default_continuous_effect_component_registry.cache_clear()
