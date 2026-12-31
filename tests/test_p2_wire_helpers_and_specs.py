"""Unit tests for ``quorune.compiler.p2_wire_helpers`` and declarative JSON specs."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from quorune.compiler.ir_model import OracleFaceIR, OracleNode, OracleResidual, SourceSpan
from quorune.compiler.p2_face_registry import (
    discover_p2_face_handlers,
    dispatch_p2_face_handlers,
    reset_p2_face_registry_cache,
)
from quorune.compiler.p2_wire_helpers import (
    NodeWireSpec,
    build_face_handler,
    normalize_line,
    rewrite_residual_nodes,
)
from quorune.compiler.p2_wire_specs import (
    SPEC_SCHEMA_VERSION,
    load_p2_wire_spec_handlers,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry

PROFILE = "commander_review"
TRUSTED_CAP_A = "trigger.event.normalized_self_attack"
TRUSTED_CAP_B = "trigger.placement.apnap"
MISSING_CAP = "test.p2wh.definitely_missing_capability"


def _material_line_for(text: str) -> str:
    """Simple reminder-text stripper matching oracle_ir's helper shape."""
    import re

    return " ".join(re.sub(r"\([^)]*\)", "", text).split())


def _make_registry() -> CapabilityRegistry:
    return load_default_capability_registry()


def _make_face(
    face_name: str,
    lines: list[tuple[str, bool, str]],
) -> OracleFaceIR:
    """Build a synthetic ``OracleFaceIR`` from ``(text, exact, event)`` tuples."""
    parts: list[str] = []
    nodes: list[OracleNode] = []
    residuals: list[OracleResidual] = []
    offset = 0
    for idx, (line_text, exact, event) in enumerate(lines, start=1):
        start = offset
        end = start + len(line_text)
        parts.append(line_text)
        offset = end + 1
        span = SourceSpan(start=start, end=end, line=idx)
        res_ids: tuple[str, ...] = ()
        if not exact:
            rid = f"r{len(residuals) + 1}"
            residuals.append(
                OracleResidual(
                    residual_id=rid,
                    kind="unparsed_text",
                    text=line_text,
                    span=span,
                    material=True,
                    reason="baseline residual",
                    blockers=("unparsed",),
                )
            )
            res_ids = (rid,)
        nodes.append(
            OracleNode(
                node_id=f"front:n{idx}",
                kind="keyword" if exact else "residual",
                text=line_text,
                span=span,
                active_zone="battlefield",
                event=event,
                lowerable=False,
                exact=exact,
                template_id="exact-kw-v1" if exact else None,
                cost={"mana": "{1}"} if idx == 2 else None,
                target_schema={"max_targets": 1} if idx == 2 else None,
                event_condition={"actor": "self"} if idx == 2 else None,
                handlers=({"h": 1},) if idx == 2 else (),
                trigger_limit={"per_turn": 1} if idx == 2 else None,
                runtime_coverage=("cov-a",) if idx == 2 else (),
                mechanics=("mech-a",) if idx == 2 else (),
                residual_ids=res_ids,
                linked_static_paragraph="para-1" if idx == 2 else None,
            )
        )
    return OracleFaceIR(
        face_id="front",
        face_name=face_name,
        oracle_text="\n".join(parts),
        nodes=tuple(nodes),
        residuals=tuple(residuals),
    )


def _minimal_handler_payload(
    *,
    handler_id: str = "h-1",
    card_name: str = "Sample Card",
    face_name: str = "Sample Card",
    match: dict | None = None,
    capability_deps: list[str] | None = None,
    extra_handler: dict | None = None,
    extra_node: dict | None = None,
) -> dict:
    node: dict = {
        "match": {"startswith": "Whenever Sample Card attacks"} if match is None else match,
        "kind": "triggered_ability",
        "active_zone": "battlefield",
        "event": "creature.attacks",
        "template_id": "p2-sample-card-v1",
        "effects": [{"op": "p2_sample_card_attack", "version": 1}],
        "capability_deps": [TRUSTED_CAP_A] if capability_deps is None else capability_deps,
        "reason": "Sample Card requires trusted attack trigger capability.",
    }
    if extra_node:
        node.update(extra_node)
    handler: dict = {
        "handler_id": handler_id,
        "card_name": card_name,
        "face_name": face_name,
        "nodes": [node],
    }
    if extra_handler:
        handler.update(extra_handler)
    return {"schema_version": SPEC_SCHEMA_VERSION, "handlers": [handler]}


def _write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


class TestP2WireHelpersAndSpecs(unittest.TestCase):
    def tearDown(self) -> None:
        reset_p2_face_registry_cache()

    def test_p2wh_normalize_line(self) -> None:
        self.assertEqual(
            normalize_line("  Whenever   THIS\n\tCreature  Attacks.  "),
            "whenever this creature attacks.",
        )

    def test_p2wh_node_wire_spec_validation_rejects_invalid_inputs(self) -> None:
        base = dict(
            kind="triggered_ability",
            active_zone="battlefield",
            event="creature.attacks",
            template_id="t-1",
            effects=({"op": "x"},),
            capability_deps=(TRUSTED_CAP_A,),
            reason="needs cap",
            startswith="Whenever",
        )
        # lowerable defaults to False
        self.assertFalse(NodeWireSpec(**base).lowerable)

        with self.assertRaises(ValueError):
            NodeWireSpec(**{**base, "capability_deps": ()})
        with self.assertRaises(ValueError):
            NodeWireSpec(**{**base, "capability_deps": ("  ",)})
        self.assertEqual(NodeWireSpec(**{**base, "effects": ()}).effects, ())
        with self.assertRaises(TypeError):
            NodeWireSpec(**{**base, "lowerable": "false"})  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            NodeWireSpec(**{**base, "startswith": None})
        with self.assertRaises(ValueError):
            NodeWireSpec(**{**base, "regex": "[unclosed"})
        with self.assertRaises(ValueError):
            NodeWireSpec(**{**base, "preserve_fields": frozenset({"bogus_field"})})
        with self.assertRaises(ValueError):
            NodeWireSpec(**{**base, "node_index": -1})

    def test_p2wh_node_wire_spec_matchers(self) -> None:
        face = _make_face(
            "Matcher Card",
            [
                ("Whenever Matcher Card attacks (reminder text), draw a card.", False, "creature.attacks"),
            ],
        )
        node = face.nodes[0]
        base = dict(
            kind="triggered_ability",
            active_zone="battlefield",
            event="creature.attacks",
            template_id="t-m",
            effects=({"op": "x"},),
            capability_deps=(TRUSTED_CAP_A,),
            reason="needs cap",
        )

        s_exact_text = NodeWireSpec(
            **base,
            exact_text="Whenever Matcher Card attacks (reminder text), draw a card.",
        )
        self.assertTrue(s_exact_text.matches(node, _material_line_for, index=0))

        s_exact_mat = NodeWireSpec(
            **base,
            exact_material="Whenever Matcher Card attacks , draw a card.",
        )
        self.assertTrue(s_exact_mat.matches(node, _material_line_for, index=0))
        s_exact_mat_fail = NodeWireSpec(
            **base,
            exact_material="Whenever Matcher Card attacks (reminder text), draw a card.",
        )
        self.assertFalse(s_exact_mat_fail.matches(node, _material_line_for, index=0))

        s_starts = NodeWireSpec(**base, startswith="whenever matcher card attacks")
        self.assertTrue(s_starts.matches(node, _material_line_for, index=0))

        s_contains = NodeWireSpec(**base, contains="draw a card")
        self.assertTrue(s_contains.matches(node, _material_line_for, index=0))

        s_regex = NodeWireSpec(**base, regex=r"attacks.*draw a card")
        self.assertTrue(s_regex.matches(node, _material_line_for, index=0))

        s_event_ok = NodeWireSpec(**base, startswith="Whenever", expected_event="creature.attacks")
        s_event_bad = NodeWireSpec(**base, startswith="Whenever", expected_event="permanent.enter")
        self.assertTrue(s_event_ok.matches(node, _material_line_for, index=0))
        self.assertFalse(s_event_bad.matches(node, _material_line_for, index=0))

        s_callable = NodeWireSpec(**base, matcher=lambda n, ml: "draw" in ml(n.text))
        self.assertTrue(s_callable.matches(node, _material_line_for, index=0))

        s_idx_mismatch = NodeWireSpec(**base, startswith="Whenever", node_index=2)
        self.assertFalse(s_idx_mismatch.matches(node, _material_line_for, index=0))

        s_id = NodeWireSpec(**base, node_id="front:n1")
        self.assertTrue(s_id.matches(node, _material_line_for, index=0))

    def test_p2wh_rewrite_preserves_exact_nodes_and_preserve_fields(self) -> None:
        reg = _make_registry()
        face = _make_face(
            "Sample Card",
            [
                ("Vigilance", True, "static"),
                ("Whenever Sample Card attacks, draw a card.", False, "creature.attacks"),
            ],
        )
        spec = NodeWireSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="creature.attacks",
            template_id="p2-sample-v1",
            effects=({"op": "sample_op", "v": 1},),
            capability_deps=(TRUSTED_CAP_A, TRUSTED_CAP_B),
            reason="Sample Card needs trusted caps.",
            startswith="Whenever Sample Card attacks",
            preserve_fields=frozenset(
                {
                    "cost",
                    "target_schema",
                    "event_condition",
                    "handlers",
                    "trigger_limit",
                    "runtime_coverage",
                    "mechanics",
                    "linked_static_paragraph",
                }
            ),
        )
        (out,) = rewrite_residual_nodes(
            (face,),
            face_name="Sample Card",
            node_specs=(spec,),
            material_line_for=_material_line_for,
            capability_registry=reg,
            capability_profile=PROFILE,
            expected_node_count=2,
            require_siblings_exact=True,
        )
        self.assertTrue(out.exact)
        self.assertIs(out.nodes[0], face.nodes[0])
        wired = out.nodes[1]
        self.assertTrue(wired.exact)
        self.assertFalse(wired.lowerable)
        self.assertEqual(wired.template_id, "p2-sample-v1")
        self.assertEqual(wired.cost, {"mana": "{1}"})
        self.assertEqual(wired.target_schema, {"max_targets": 1})
        self.assertEqual(wired.event_condition, {"actor": "self"})
        self.assertEqual(wired.handlers, ({"h": 1},))
        self.assertEqual(wired.trigger_limit, {"per_turn": 1})
        self.assertEqual(wired.runtime_coverage, ("cov-a", "requires_effect_lowering"))
        self.assertEqual(wired.mechanics, ("mech-a",))
        self.assertEqual(wired.linked_static_paragraph, "para-1")
        self.assertEqual(wired.capability_dependencies, (TRUSTED_CAP_A, TRUSTED_CAP_B))
        self.assertEqual(wired.capability_profile, PROFILE)
        self.assertIsNotNone(wired.capability_fingerprint)
        # Mutating output effect mapping must not leak into the spec.
        wired.effects[0]["mutated"] = True  # type: ignore[index]
        self.assertNotIn("mutated", spec.effects[0])

    def test_p2wh_rewrite_fail_closed_missing_and_none_registry(self) -> None:
        reg = _make_registry()
        face = _make_face(
            "Sample Card",
            [("Whenever Sample Card attacks, draw a card.", False, "creature.attacks")],
        )
        spec_missing = NodeWireSpec(
            kind="triggered_ability",
            active_zone="battlefield",
            event="creature.attacks",
            template_id="p2-sample-missing-v1",
            effects=({"op": "sample_missing"},),
            capability_deps=(MISSING_CAP,),
            reason="Requires missing cap.",
            startswith="Whenever Sample Card attacks",
        )
        (out_missing,) = rewrite_residual_nodes(
            (face,),
            face_name="Sample Card",
            node_specs=(spec_missing,),
            material_line_for=_material_line_for,
            capability_registry=reg,
            capability_profile=PROFILE,
        )
        self.assertFalse(out_missing.exact)
        self.assertFalse(out_missing.nodes[0].exact)
        self.assertIn(f"capability:missing:{MISSING_CAP}", out_missing.residuals[0].blockers)

        (out_none,) = rewrite_residual_nodes(
            (face,),
            face_name="Sample Card",
            node_specs=(spec_missing,),
            material_line_for=_material_line_for,
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertFalse(out_none.exact)
        self.assertFalse(out_none.nodes[0].exact)
        self.assertEqual(out_none.residuals[0].blockers, (f"capability:{MISSING_CAP}",))

    def test_p2wh_rewrite_partial_sibling_residuals_no_id_collision(self) -> None:
        face = _make_face(
            "Two Residual Card",
            [
                ("First residual line.", False, "static"),
                ("Second residual line.", False, "static"),
            ],
        )
        spec = NodeWireSpec(
            kind="static_ability",
            active_zone="battlefield",
            event="continuous",
            template_id="p2-two-res-v1",
            effects=({"op": "first_op"},),
            capability_deps=(MISSING_CAP,),
            reason="Blocked first line.",
            startswith="First residual",
        )
        # require_siblings_exact=True leaves face untouched.
        (unchanged,) = rewrite_residual_nodes(
            (face,),
            face_name="Two Residual Card",
            node_specs=(spec,),
            material_line_for=_material_line_for,
            capability_registry=None,
            capability_profile=PROFILE,
            require_siblings_exact=True,
        )
        self.assertIs(unchanged, face)

        # require_siblings_exact=False preserves second node's residual with unique IDs.
        (out,) = rewrite_residual_nodes(
            (face,),
            face_name="Two Residual Card",
            node_specs=(spec,),
            material_line_for=_material_line_for,
            capability_registry=None,
            capability_profile=PROFILE,
            require_siblings_exact=False,
        )
        res_ids = [r.residual_id for r in out.residuals]
        self.assertEqual(len(res_ids), len(set(res_ids)))
        self.assertEqual(res_ids, ["r2", "r1"])
        self.assertIs(out.nodes[1], face.nodes[1])

    def test_p2wh_build_face_handler_dispatch_and_cap_union(self) -> None:
        reg = _make_registry()
        face = _make_face(
            "Sample Card",
            [
                ("Flying", True, "static"),
                ("Whenever Sample Card attacks, draw a card.", False, "creature.attacks"),
            ],
        )
        handler = build_face_handler(
            "Sample Card",
            (
                NodeWireSpec(
                    kind="triggered_ability",
                    active_zone="battlefield",
                    event="creature.attacks",
                    template_id="p2-sample-v1",
                    effects=({"op": "sample_op"},),
                    capability_deps=(TRUSTED_CAP_A,),
                    reason="needs cap",
                    startswith="Whenever Sample Card attacks",
                ),
            ),
            source="test_p2wh",
            required_capabilities=(TRUSTED_CAP_B,),
        )
        self.assertEqual(handler.required_capabilities, (TRUSTED_CAP_A, TRUSTED_CAP_B))
        (out,) = dispatch_p2_face_handlers(
            (face,),
            material_line_for=_material_line_for,
            capability_registry=reg,
            capability_profile=PROFILE,
            handlers=(handler,),
        )
        self.assertTrue(out.exact)
        self.assertIs(out.nodes[0], face.nodes[0])
        self.assertTrue(out.nodes[1].exact)

    def test_p2wh_json_spec_loader_positive_and_exact_preservation(self) -> None:
        reg = _make_registry()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_json(
                root / "p2_wire_specs" / "batch_a.json",
                _minimal_handler_payload(
                    handler_id="sample-1",
                    card_name="Sample Card",
                    face_name="Sample Card",
                    match={"regex": r"^Whenever Sample Card attacks"},
                    capability_deps=[TRUSTED_CAP_A, TRUSTED_CAP_B],
                    extra_handler={"expected_node_count": 2, "require_siblings_exact": True},
                    extra_node={"node_index": 1, "mechanics": ["cr-508-1"]},
                ),
            )
            handlers = discover_p2_face_handlers(
                search_dir=root, refresh=True, include_manual=False
            )
            self.assertEqual(len(handlers), 1)
            self.assertEqual(handlers[0].source, "p2_wire_specs.batch_a:sample-1")

            face = _make_face(
                "Sample Card",
                [
                    ("Flying", True, "static"),
                    ("Whenever Sample Card attacks, draw a card.", False, "creature.attacks"),
                ],
            )
            (out_ok,) = dispatch_p2_face_handlers(
                (face,),
                material_line_for=_material_line_for,
                capability_registry=reg,
                capability_profile=PROFILE,
                handlers=handlers,
            )
            self.assertTrue(out_ok.exact)
            self.assertIs(out_ok.nodes[0], face.nodes[0])
            self.assertFalse(out_ok.nodes[1].lowerable)
            self.assertEqual(out_ok.nodes[1].mechanics, ("cr-508-1",))

            # None registry fails closed with capability:<id>.
            (out_none,) = dispatch_p2_face_handlers(
                (face,),
                material_line_for=_material_line_for,
                capability_registry=None,
                capability_profile=PROFILE,
                handlers=handlers,
            )
            self.assertFalse(out_none.exact)
            self.assertIn(f"capability:{TRUSTED_CAP_A}", out_none.residuals[0].blockers)

    def test_p2wh_json_spec_loader_schema_rejections(self) -> None:
        cases: list[tuple[str, dict]] = [
            (
                "unknown_top_key",
                {**_minimal_handler_payload(), "extra": 1},
            ),
            (
                "bad_schema_version",
                {**_minimal_handler_payload(), "schema_version": 2},
            ),
            (
                "bool_schema_version",
                {**_minimal_handler_payload(), "schema_version": True},
            ),
            (
                "empty_handlers",
                {"schema_version": 1, "handlers": []},
            ),
            (
                "recognition_without_profiles",
                _minimal_handler_payload(extra_handler={"recognition_profiles": []}),
            ),
            (
                "recognition_bad_profile",
                _minimal_handler_payload(extra_handler={"recognition_profiles": ["commander_review"]}),
            ),
            (
                "recognition_duplicate",
                _minimal_handler_payload(extra_handler={"recognition_profiles": ["traditional", "traditional"]}),
            ),
            (
                "recognition_executable_effect",
                _minimal_handler_payload(extra_handler={"recognition_profiles": ["traditional", "commander_duel"]},
                                         extra_node={"lowerable": True}),
            ),
            (
                "unknown_handler_key",
                _minimal_handler_payload(extra_handler={"unexpected": True}),
            ),
            (
                "unknown_node_key",
                _minimal_handler_payload(extra_node={"unexpected": True}),
            ),
            (
                "unknown_match_key",
                _minimal_handler_payload(match={"fuzzy": "nope"}),
            ),
            (
                "empty_match",
                _minimal_handler_payload(match={}),
            ),
            (
                "empty_capability_deps",
                _minimal_handler_payload(capability_deps=[]),
            ),
            (
                "missing_capability_deps",
                {
                    "schema_version": 1,
                    "handlers": [
                        {
                            "handler_id": "missing-deps",
                            "card_name": "Missing Deps",
                            "face_name": "Missing Deps",
                            "nodes": [
                                {
                                    "match": {"contains": "draw"},
                                    "kind": "spell_ability",
                                    "active_zone": "stack",
                                    "template_id": "t-1",
                                    "effects": [{"op": "x"}],
                                    "reason": "oops",
                                }
                            ],
                        }
                    ],
                },
            ),
            (
                "invalid_regex",
                _minimal_handler_payload(match={"regex": "(unclosed"}),
            ),
            (
                "non_bool_lowerable",
                _minimal_handler_payload(extra_node={"lowerable": "no"}),
            ),
        ]
        for label, payload in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                specs_dir = Path(tmp)
                _write_json(specs_dir / f"{label}.json", payload)
                with self.assertRaises(ValueError):
                    load_p2_wire_spec_handlers(specs_dir)

        # A recognition-only node must neither supply handlers nor inherit them from its input.
        for label, extra_node in (
            ("recognition_explicit_handlers", {"handlers": [{"handler_id": "sample.attack"}]}),
            ("recognition_preserved_handlers", {"preserve_fields": ["handlers"]}),
        ):
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                specs_dir = Path(tmp)
                path = specs_dir / f"{label}.json"
                payload = _minimal_handler_payload(extra_node=extra_node)
                _write_json(path, payload)
                self.assertEqual(len(load_p2_wire_spec_handlers(specs_dir)), 1)

                payload["handlers"][0]["recognition_profiles"] = ["traditional", "commander_duel"]
                _write_json(path, payload)
                with self.assertRaisesRegex(ValueError, "profile-limited recognition requires nonlowerable effects"):
                    load_p2_wire_spec_handlers(specs_dir)

    def test_p2wh_json_spec_loader_rejects_duplicates_and_python_collisions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            specs_dir = Path(tmp)
            _write_json(
                specs_dir / "a.json",
                _minimal_handler_payload(
                    handler_id="dup-id", card_name="Card A", face_name="Card A"
                ),
            )
            _write_json(
                specs_dir / "b.json",
                _minimal_handler_payload(
                    handler_id="dup-id", card_name="Card B", face_name="Card B"
                ),
            )
            with self.assertRaises(ValueError):
                load_p2_wire_spec_handlers(specs_dir)

        with tempfile.TemporaryDirectory() as tmp:
            specs_dir = Path(tmp)
            _write_json(
                specs_dir / "a.json",
                _minimal_handler_payload(
                    handler_id="h-a", card_name="Same Card", face_name="Face A"
                ),
            )
            _write_json(
                specs_dir / "b.json",
                _minimal_handler_payload(
                    handler_id="h-b", card_name="Same Card", face_name="Face B"
                ),
            )
            with self.assertRaises(ValueError):
                load_p2_wire_spec_handlers(specs_dir)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            py_mod = root / "p2_wire_fake.py"
            py_mod.write_text(
                "from quorune.compiler.p2_face_registry import P2FaceHandler\n"
                "def _noop(faces, **kw): return tuple(faces)\n"
                "P2_FACE_HANDLERS = (P2FaceHandler(frozenset({'Colliding Card'}), _noop),)\n",
                encoding="utf-8",
            )
            _write_json(
                root / "p2_wire_specs" / "collide.json",
                _minimal_handler_payload(
                    handler_id="h-col",
                    card_name="Colliding Card",
                    face_name="Colliding Card",
                ),
            )
            with self.assertRaises(ValueError):
                discover_p2_face_handlers(search_dir=root, refresh=True, include_manual=False)

    def test_p2wh_json_spec_untrusted_cap_fails_closed(self) -> None:
        reg = _make_registry()
        with tempfile.TemporaryDirectory() as tmp:
            specs_dir = Path(tmp)
            _write_json(
                specs_dir / "missing.json",
                _minimal_handler_payload(
                    handler_id="h-miss",
                    card_name="Sample Card",
                    face_name="Sample Card",
                    capability_deps=[MISSING_CAP],
                ),
            )
            handlers = load_p2_wire_spec_handlers(specs_dir)
            face = _make_face(
                "Sample Card",
                [("Whenever Sample Card attacks, draw a card.", False, "creature.attacks")],
            )
            (out,) = dispatch_p2_face_handlers(
                (face,),
                material_line_for=_material_line_for,
                capability_registry=reg,
                capability_profile=PROFILE,
                handlers=handlers,
            )
            self.assertFalse(out.exact)
            self.assertIn(f"capability:missing:{MISSING_CAP}", out.residuals[0].blockers)

    def test_p2wh_existing_registry_discovery_unaffected(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True, include_manual=False)
        self.assertGreater(len(handlers), 100)
        sources = {h.source for h in handlers}
        self.assertTrue(any(s.startswith("p2_wire_specs.sa_01_14:sa-01") for s in sources))
        self.assertTrue(any(s.startswith("p2_wire_specs.sa_43_56:sa-46") for s in sources))
        self.assertIn("p2_wire_sa_61", sources)
        self.assertTrue(any(s.startswith("p2_wire_specs.sa_71_80:sa-75") for s in sources))
        self.assertIn("p2_wire_linked_zone_etb", sources)
        self.assertIn("p2_wire_zone_cast", sources)


if __name__ == "__main__":
    unittest.main()
