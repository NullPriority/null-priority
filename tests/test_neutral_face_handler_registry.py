"""Contract tests for the unified neutral face-handler registry."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from capability_registry_support import registry_without_caps

from quorune.compiler import p2_face_registry as reg
from quorune.compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.invasion_of_gobakhan import (
    BACK_NAME as GOBAKHAN_BACK,
    END_STEP_DEPENDENCIES as GOBAKHAN_END_STEP_DEPS,
    ETB_DEPENDENCIES as GOBAKHAN_ETB_DEPS,
    FRONT_NAME as GOBAKHAN_FRONT,
)

PROFILE = "commander_review"

EXPECTED_BUILTIN_FACE_NAMES = frozenset({
    "Bilbo, Thief in the Night",
    "Kellan, the Kid",
    "Memory Vampire",
    "Share the Spoils",
    "Fblthp, Lost on the Range",
    "Invasion of Gobakhan",
    "Lightshield Array",
    "Master Warcraft",
    "Possibility Storm",
})


def _make_face(face_name: str, oracle_text: str = "Test.", *, face_id: str = "front") -> OracleFaceIR:
    return OracleFaceIR(
        face_id=face_id,
        face_name=face_name,
        oracle_text=oracle_text,
        nodes=(),
        residuals=(),
    )


def _make_exact_node(text: str, *, node_id: str = "front:n1") -> OracleNode:
    return OracleNode(
        node_id=node_id,
        kind="static_ability",
        text=text,
        span=SourceSpan(0, len(text), 1),
        active_zone="battlefield",
        event="continuous",
        lowerable=False,
        exact=True,
    )


class NeutralFaceHandlerRegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def setUp(self) -> None:
        reg.clear_manual_p2_face_handlers()
        reg.reset_p2_face_registry_cache()

    def tearDown(self) -> None:
        reg.clear_manual_p2_face_handlers()
        reg.reset_p2_face_registry_cache()

    def test_neutral_api_symbols_alias_canonical_registry(self) -> None:
        self.assertIs(reg.FaceHandler, reg.P2FaceHandler)
        self.assertIs(reg.register_face_handler, reg.register_p2_face_handler)
        self.assertIs(reg.discover_face_handlers, reg.discover_p2_face_handlers)
        self.assertIs(reg.dispatch_face_handlers, reg.dispatch_p2_face_handlers)

        for name in (
            "FaceHandler",
            "register_face_handler",
            "discover_face_handlers",
            "dispatch_face_handlers",
        ):
            self.assertIn(name, reg.__all__)

    def test_p2_wire_helpers_excluded_from_discovery(self) -> None:
        self.assertIn("p2_wire_helpers", reg._EXCLUDED_MODULE_STEMS)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            # Sentinel helper module must never be imported during discovery.
            (tmp_path / "p2_wire_helpers.py").write_text(
                "raise RuntimeError('p2_wire_helpers must not be imported by discovery')\n",
                encoding="utf-8",
            )
            (tmp_path / "p2_wire_alpha.py").write_text(
                "def _compile(faces, **kwargs):\n"
                "    return faces\n"
                "P2_FACE_HANDLERS = (('Alpha Helper Isolation', _compile),)\n",
                encoding="utf-8",
            )

            handlers = reg.discover_face_handlers(tmp_path, refresh=True, include_manual=False)
            self.assertEqual(["p2_wire_alpha"], [h.source for h in handlers])

        default_handlers = reg.discover_face_handlers(refresh=True, include_manual=False)
        self.assertNotIn("p2_wire_helpers", {h.source for h in default_handlers})

    def test_builtin_routines_default_dir_only(self) -> None:
        default_handlers = reg.discover_face_handlers(refresh=True, include_manual=False)
        default_faces: set[str] = set()
        for handler in default_handlers:
            default_faces.update(handler.face_names)
        self.assertTrue(
            EXPECTED_BUILTIN_FACE_NAMES.issubset(default_faces),
            f"Missing builtin face names: {sorted(EXPECTED_BUILTIN_FACE_NAMES - default_faces)}",
        )

        # Custom temporary directory discovery must NOT include builtin handlers.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "p2_wire_alpha.py").write_text(
                "def _compile(faces, **kwargs):\n"
                "    return faces\n"
                "P2_FACE_HANDLERS = (('Face Alpha', _compile),)\n",
                encoding="utf-8",
            )
            (tmp_path / "p2_wire_beta.py").write_text(
                "def _compile(faces, **kwargs):\n"
                "    return faces\n"
                "P2_FACE_HANDLERS = (('Face Beta', _compile),)\n",
                encoding="utf-8",
            )
            tmp_handlers = reg.discover_face_handlers(tmp_path, refresh=True, include_manual=False)
            self.assertEqual(["p2_wire_alpha", "p2_wire_beta"], [h.source for h in tmp_handlers])
            tmp_faces = {name for h in tmp_handlers for name in h.face_names}
            self.assertFalse(tmp_faces & EXPECTED_BUILTIN_FACE_NAMES)

    def test_gobakhan_and_lightshield_are_separate_entries(self) -> None:
        handlers = reg.discover_face_handlers(refresh=True, include_manual=False)
        front_matches = [h for h in handlers if GOBAKHAN_FRONT in h.face_names]
        back_matches = [h for h in handlers if GOBAKHAN_BACK in h.face_names]

        self.assertEqual(1, len(front_matches))
        self.assertEqual(1, len(back_matches))
        front_handler = front_matches[0]
        back_handler = back_matches[0]

        self.assertIsInstance(front_handler, reg.FaceHandler)
        self.assertIsInstance(back_handler, reg.FaceHandler)
        self.assertIsNot(front_handler, back_handler)
        self.assertEqual(frozenset({GOBAKHAN_FRONT}), front_handler.face_names)
        self.assertEqual(frozenset({GOBAKHAN_BACK}), back_handler.face_names)
        self.assertEqual(tuple(GOBAKHAN_ETB_DEPS), front_handler.required_capabilities)
        self.assertEqual(tuple(GOBAKHAN_END_STEP_DEPS), back_handler.required_capabilities)
        self.assertNotEqual(
            set(front_handler.required_capabilities),
            set(back_handler.required_capabilities),
        )

    def test_unmatched_fast_path_preserves_tuple_identity(self) -> None:
        unrelated = (_make_face("Unregistered Synthetic Card Alpha", ""),)

        # Default discovery fast path (no manual handlers, handlers=None).
        result_default = reg.dispatch_face_handlers(
            unrelated,
            material_line_for=lambda s: s,
            capability_registry=self.registry,
            capability_profile=PROFILE,
        )
        self.assertIs(unrelated, result_default)

        # Explicit handler sequence fast path.
        called: list[str] = []

        def _never(faces: tuple[OracleFaceIR, ...], **kwargs: object) -> tuple[OracleFaceIR, ...]:
            called.append("called")
            return faces

        explicit = (reg.FaceHandler(frozenset({"Other Face"}), _never, source="synthetic_other"),)
        result_explicit = reg.dispatch_face_handlers(
            unrelated,
            material_line_for=lambda s: s,
            capability_registry=self.registry,
            capability_profile=PROFILE,
            handlers=explicit,
        )
        self.assertIs(unrelated, result_explicit)
        self.assertEqual([], called)

    def test_collision_rejection_and_deterministic_order(self) -> None:
        # 1. Duplicate face_name across distinct Python modules raises ValueError.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "p2_wire_one.py").write_text(
                "def _compile(faces, **kwargs):\n"
                "    return faces\n"
                "P2_FACE_HANDLERS = (('Shared Collision Face', _compile),)\n",
                encoding="utf-8",
            )
            (tmp_path / "p2_wire_two.py").write_text(
                "def _compile(faces, **kwargs):\n"
                "    return faces\n"
                "P2_FACE_HANDLERS = (('Shared Collision Face', _compile),)\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                reg.discover_face_handlers(tmp_path, refresh=True, include_manual=False)

        # 2. Duplicate face_name between Python module and JSON spec raises ValueError.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "p2_wire_one.py").write_text(
                "def _compile(faces, **kwargs):\n"
                "    return faces\n"
                "P2_FACE_HANDLERS = (('Py Json Collision', _compile),)\n",
                encoding="utf-8",
            )
            specs_dir = tmp_path / "p2_wire_specs"
            specs_dir.mkdir()
            (specs_dir / "dup_spec.json").write_text(
                json.dumps({
                    "schema_version": 1,
                    "handlers": [
                        {
                            "handler_id": "dup_spec_handler",
                            "card_name": "Py Json Collision",
                            "face_name": "Py Json Collision",
                            "nodes": [
                                {
                                    "match": {"exact_material": "Test."},
                                    "kind": "static_ability",
                                    "active_zone": "battlefield",
                                    "event": "continuous",
                                    "lowerable": False,
                                    "template_id": "dup-spec-v1",
                                    "effects": [],
                                    "capability_deps": [],
                                    "reason": "test",
                                }
                            ],
                        }
                    ],
                }),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                reg.discover_face_handlers(tmp_path, refresh=True, include_manual=False)

        # 3. Manual handler colliding with a discovered handler raises ValueError.
        @reg.register_face_handler("Bilbo, Thief in the Night", source="manual_collision_test")
        def _collide_builtin(faces: tuple[OracleFaceIR, ...], **kwargs: object) -> tuple[OracleFaceIR, ...]:
            return faces

        with self.assertRaises(ValueError):
            reg.discover_face_handlers(refresh=True, include_manual=True)

        reg.clear_manual_p2_face_handlers()

        # 4. Deterministic tier ordering:
        #    (a) isolated dir verifies sorted Python modules -> sorted JSON specs -> manual.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for stem, face_name in (("p2_wire_b", "Order B"), ("p2_wire_a", "Order A")):
                (tmp_path / f"{stem}.py").write_text(
                    "def _compile(faces, **kwargs):\n"
                    "    return faces\n"
                    f"P2_FACE_HANDLERS = (({face_name!r}, _compile),)\n",
                    encoding="utf-8",
                )
            specs_dir = tmp_path / "p2_wire_specs"
            specs_dir.mkdir()
            for stem, face_name in (("spec_z", "Order Z"), ("spec_m", "Order M")):
                (specs_dir / f"{stem}.json").write_text(
                    json.dumps({
                        "schema_version": 1,
                        "handlers": [
                            {
                                "handler_id": f"{stem}_h",
                                "card_name": face_name,
                                "face_name": face_name,
                                "nodes": [
                                    {
                                        "match": {"exact_material": "Test."},
                                        "kind": "static_ability",
                                        "active_zone": "battlefield",
                                        "event": "continuous",
                                        "lowerable": False,
                                        "template_id": f"{stem}-v1",
                                        "effects": [],
                                        "capability_deps": ["test.dummy"],
                                        "reason": "test",
                                    }
                                ],
                            }
                        ],
                    }),
                    encoding="utf-8",
                )

            @reg.register_face_handler("Synthetic Manual Tail Face", source="manual_tail_test")
            def _manual_tail(faces: tuple[OracleFaceIR, ...], **kwargs: object) -> tuple[OracleFaceIR, ...]:
                return faces

            ordered_tmp = reg.discover_face_handlers(tmp_path, refresh=True, include_manual=True)
            self.assertEqual(
                [
                    "p2_wire_a",
                    "p2_wire_b",
                    "p2_wire_specs.spec_m:spec_m_h",
                    "p2_wire_specs.spec_z:spec_z_h",
                    "manual_tail_test",
                ],
                [h.source for h in ordered_tmp],
            )

        #    (b) default dir verifies builtins precede all non-builtins and manual comes last.
        ordered = reg.discover_face_handlers(refresh=True, include_manual=True)
        sources = [h.source for h in ordered]
        builtin_indices = [i for i, s in enumerate(sources) if s.startswith("builtin:")]
        self.assertTrue(builtin_indices, "Expected builtin:* handlers in default discovery")
        self.assertEqual(list(range(len(builtin_indices))), builtin_indices)
        self.assertEqual("manual_tail_test", sources[-1])

    def test_fail_closed_capability_gate_blocks_missing_and_partial(self) -> None:
        # Pick one real trusted capability for the partial-coverage case.
        present_cap = GOBAKHAN_ETB_DEPS[0]
        missing_cap = "nonexistent.neutral_registry.cap"

        def _buggy_exact(faces: tuple[OracleFaceIR, ...], **kwargs: object) -> tuple[OracleFaceIR, ...]:
            return tuple(
                OracleFaceIR(
                    face_id=f.face_id,
                    face_name=f.face_name,
                    oracle_text=f.oracle_text,
                    nodes=(_make_exact_node(f.oracle_text),),
                    residuals=(),
                )
                for f in faces
            )

        # Case A: completely missing capability fails closed without mutating input.
        input_face = _make_face("Synthetic Guarded Missing", "Guard me.")
        original_tuple = (input_face,)
        missing_handler = (
            reg.FaceHandler(
                frozenset({"Synthetic Guarded Missing"}),
                _buggy_exact,
                source="synthetic_missing_cap",
                required_capabilities=(missing_cap,),
            ),
        )
        result = reg.dispatch_face_handlers(
            original_tuple,
            material_line_for=lambda s: s,
            capability_registry=self.registry,
            capability_profile=PROFILE,
            handlers=missing_handler,
        )
        self.assertFalse(result[0].exact)
        self.assertTrue(result[0].residuals)
        self.assertEqual("dependency_contract", result[0].residuals[0].kind)
        self.assertIn(f"capability:missing:{missing_cap}", result[0].residuals[0].blockers)
        # Original input object must remain completely untouched.
        self.assertEqual((), input_face.nodes)
        self.assertEqual((), input_face.residuals)

        # Case B: partial capabilities (one present, one removed from registry) still fail closed.
        reduced_registry = registry_without_caps(self.registry, present_cap)
        partial_face = _make_face("Synthetic Guarded Partial", "Partial guard.")
        partial_handler = (
            reg.FaceHandler(
                frozenset({"Synthetic Guarded Partial"}),
                _buggy_exact,
                source="synthetic_partial_cap",
                required_capabilities=(GOBAKHAN_END_STEP_DEPS[0], present_cap),
            ),
        )
        partial_result = reg.dispatch_face_handlers(
            (partial_face,),
            material_line_for=lambda s: s,
            capability_registry=reduced_registry,
            capability_profile=PROFILE,
            handlers=partial_handler,
        )
        self.assertFalse(partial_result[0].exact)
        self.assertTrue(partial_result[0].residuals)
        self.assertIn(
            f"capability:missing:{present_cap}",
            partial_result[0].residuals[0].blockers,
        )
        self.assertEqual((), partial_face.nodes)
        self.assertEqual((), partial_face.residuals)

    def test_clear_manual_and_reset_cache_preserves_decorator_modules_and_fast_path(self) -> None:
        expected_decorator_sources = frozenset({
            "p2_wire_b25_burn_dmg",
            "p2_wire_b27_morph_disguise",
            "p2_wire_b44",
            "p2_wire_kw_beam_partner",
            "p2_wire_sa_24",
            "p2_wire_sa_29",
            "p2_wire_sa_39",
            "p2_wire_sa_77",
        })

        initial = reg.discover_face_handlers(refresh=True)
        self.assertEqual(1639, len(initial))
        self.assertFalse(reg._MANUAL_HANDLERS)
        initial_sources = {h.source for h in initial}
        self.assertTrue(
            expected_decorator_sources.issubset(initial_sources),
            f"Missing decorator sources: {sorted(expected_decorator_sources - initial_sources)}",
        )

        # Registering and clearing a manual handler must never wipe decorator modules.
        @reg.register_face_handler("Synthetic Temp Manual Handler", source="manual_temp_check")
        def _temp_manual(faces: tuple[OracleFaceIR, ...], **kwargs: object) -> tuple[OracleFaceIR, ...]:
            return faces

        self.assertTrue(reg._MANUAL_HANDLERS)
        reg.clear_manual_p2_face_handlers()
        reg.reset_p2_face_registry_cache()
        self.assertFalse(reg._MANUAL_HANDLERS)

        after = reg.discover_face_handlers(refresh=True)
        self.assertEqual(1639, len(after))
        self.assertFalse(reg._MANUAL_HANDLERS)
        after_sources = {h.source for h in after}
        self.assertTrue(
            expected_decorator_sources.issubset(after_sources),
            f"Lost decorator sources after clear+reset: {sorted(expected_decorator_sources - after_sources)}",
        )

        # Verify the face_index fast path remains active (skips discover_p2_face_handlers).
        unrelated = (_make_face("Unregistered Fast Path Check Card", ""),)
        with patch.object(
            reg,
            "discover_p2_face_handlers",
            side_effect=AssertionError("dispatch_face_handlers bypassed face_index fast path"),
        ):
            self.assertIs(
                unrelated,
                reg.dispatch_face_handlers(
                    unrelated,
                    material_line_for=lambda s: s,
                    capability_registry=self.registry,
                    capability_profile=PROFILE,
                ),
            )

        # Synthetic temp-dir decorator modules must not leak into global registries.
        module_keys_before = set(reg._MODULE_DECORATOR_HANDLERS)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "p2_wire_sa_39.py").write_text(
                "from quorune.compiler.p2_face_registry import register_face_handler\n"
                "@register_face_handler('Synthetic Temp Decorator Face', source='p2_wire_sa_39')\n"
                "def _compile(faces, **kwargs):\n"
                "    return faces\n",
                encoding="utf-8",
            )
            tmp_handlers = reg.discover_face_handlers(tmp_path, refresh=True, include_manual=False)
            self.assertEqual(["p2_wire_sa_39"], [h.source for h in tmp_handlers])
            self.assertEqual(frozenset({"Synthetic Temp Decorator Face"}), tmp_handlers[0].face_names)
        self.assertFalse(reg._MANUAL_HANDLERS)
        self.assertEqual(module_keys_before, set(reg._MODULE_DECORATOR_HANDLERS))


if __name__ == "__main__":
    unittest.main()
