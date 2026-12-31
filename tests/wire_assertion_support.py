"""Shared assertion helpers for P2 wire tests."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any
import unittest


def dispatch_unclaimed_nodes(face, indices, *, registry, profile):
    """Exercise a wire on unclaimed printed rows independently of production precedence."""
    from dataclasses import replace
    from quorune.compiler.oracle_source_text import without_parenthetical_reminder
    from quorune.compiler.p2_face_registry import dispatch_face_handlers
    from quorune.oracle_ir import _material_residual_node

    wanted = set(indices)
    if not wanted or not wanted <= set(range(len(face.nodes))):
        raise ValueError("Expected existing printed rows for the fallback probe")
    retained = {rid for i, n in enumerate(face.nodes) if i not in wanted for rid in n.residual_ids}
    residuals = [r for r in face.residuals if r.residual_id in retained]
    rows = list(face.nodes)
    for i in sorted(wanted):
        old = rows[i]
        rows[i] = _material_residual_node(
            node_id=old.node_id, line=old.text, span=old.span,
            permanent=old.kind != "spell_ability", residuals=residuals,
        )
    unclaimed = replace(face, nodes=tuple(rows), residuals=tuple(residuals))
    result, = dispatch_face_handlers(
        (unclaimed,), material_line_for=without_parenthetical_reminder,
        capability_registry=registry, capability_profile=profile,
    )
    return result


def assert_blocked_wire_boundary(test, ir, row, template, blocker, *, registry, profile):
    """Verify the blocked production result, then test the fallback in isolation."""
    face, = ir.faces
    node = face.nodes[row]
    test.assertEqual(template, node.template_id)
    test.assertTrue(node.lowerable)
    test.assertFalse(node.exact)
    test.assertEqual("partial", ir.status)
    reasons = {
        reason
        for residual in ir.material_residuals
        if residual.kind == "dependency_contract" and residual.span == node.span
        for reason in residual.blockers
    }
    test.assertTrue(any(blocker in reason for reason in reasons), reasons)
    fallback = dispatch_unclaimed_nodes(face, (row,), registry=registry, profile=profile)
    for i, sibling in enumerate(face.nodes):
        if i != row and sibling.exact:
            test.assertEqual(sibling, fallback.nodes[i])
    return fallback


def assert_p2_handlers_discovered(
    test_case: unittest.TestCase,
    discover_fn: Callable[..., Iterable[Any]],
    source_name: str,
    expected_cards: Iterable[str],
) -> None:
    handlers = discover_fn(refresh=True)
    claimed = {
        name
        for handler in handlers
        if handler.source == source_name
        for name in handler.face_names
    }
    test_case.assertEqual(claimed, set(expected_cards))


def assert_expected_node_capability_dependencies(
    test_case: unittest.TestCase,
    compile_card: Callable[[str, Any], Any],
    registry: Any,
    expected_caps: Mapping[str, tuple[int, Iterable[str]]],
) -> None:
    for name, (node_idx, caps) in expected_caps.items():
        ir = compile_card(name, registry)
        face = ir.faces[0]
        test_case.assertTrue(face.exact, f"{name} should be exact with fragment caps")
        test_case.assertEqual(face.residuals, ())
        node = face.nodes[node_idx]
        test_case.assertTrue(node.exact)
        test_case.assertFalse(node.lowerable)
        test_case.assertEqual(set(node.capability_dependencies), set(caps))


def assert_missing_and_none_registry_fail_closed(
    test_case: unittest.TestCase,
    compile_card: Callable[[str, Any], Any],
    registry_without_cap: Callable[[str], Any],
    checks: Iterable[tuple[str, str]],
) -> None:
    for name, missing_cap in checks:
        ir_missing = compile_card(name, registry_without_cap(missing_cap))
        face_missing = ir_missing.faces[0]
        test_case.assertFalse(
            face_missing.exact,
            f"{name} must fail closed when {missing_cap} is missing",
        )
        blockers = {b for r in face_missing.residuals for b in r.blockers}
        test_case.assertIn(f"capability:missing:{missing_cap}", blockers)

        ir_none = compile_card(name, None)
        face_none = ir_none.faces[0]
        test_case.assertFalse(
            face_none.exact,
            f"{name} must fail closed when registry is None",
        )
        none_blockers = {b for r in face_none.residuals for b in r.blockers}
        test_case.assertIn(f"capability:{missing_cap}", none_blockers)


def assert_generated_programs_is_list(
    test_case: unittest.TestCase,
    db: Any,
    card: Any,
    registry: Any,
    *,
    generated_programs_fn: Callable[..., Any],
    profile: str,
) -> None:
    test_case.assertIsInstance(
        generated_programs_fn(
            db,
            card,
            capability_registry=registry,
            capability_profile=profile,
        ),
        list,
    )


def assert_single_face_exact_indices(
    test_case: unittest.TestCase,
    db: Any,
    card: Any,
    cap_id: str,
    registry: Any,
    *,
    exact_indices: Iterable[int],
    wired_indices: Iterable[int],
    compile_fn: Callable[..., Any],
    generated_programs_fn: Callable[..., Any],
    profile: str,
) -> None:
    ir_exact = compile_fn(
        card,
        capability_registry=registry,
        capability_profile=profile,
    )
    test_case.assertEqual(len(ir_exact.faces), 1)
    face = ir_exact.faces[0]
    test_case.assertEqual(face.residuals, ())
    for idx in exact_indices:
        test_case.assertTrue(face.nodes[idx].exact)
        test_case.assertTrue(face.nodes[idx].lowerable)
    for idx in wired_indices:
        test_case.assertTrue(face.nodes[idx].exact)
        test_case.assertFalse(face.nodes[idx].lowerable)
        test_case.assertIn(cap_id, face.nodes[idx].capability_dependencies)
    assert_generated_programs_is_list(
        test_case,
        db,
        card,
        registry,
        generated_programs_fn=generated_programs_fn,
        profile=profile,
    )


def assert_sa_fail_closed_and_exact(
    test_case: unittest.TestCase,
    db: Any,
    card: Any,
    cap_id: str,
    *,
    promoted_reg: Any,
    base_reg: Any,
    exact_indices: tuple[int, ...],
    wired_indices: tuple[int, ...],
    compile_fn: Callable[..., Any],
    generated_programs_fn: Callable[..., Any],
    registry_without_fn: Callable[[Any, str], Any],
    profile: str,
) -> None:
    test_case.assertIsNotNone(card)
    assert_single_face_exact_indices(
        test_case,
        db,
        card,
        cap_id,
        promoted_reg,
        exact_indices=exact_indices,
        wired_indices=wired_indices,
        compile_fn=compile_fn,
        generated_programs_fn=generated_programs_fn,
        profile=profile,
    )

    reg_missing = registry_without_fn(base_reg, cap_id)
    ir_missing = compile_fn(
        card,
        capability_registry=reg_missing,
        capability_profile=profile,
    )
    test_case.assertTrue(ir_missing.faces[0].residuals)
    blockers = {b for r in ir_missing.faces[0].residuals for b in r.blockers}
    test_case.assertIn(f"capability:missing:{cap_id}", blockers)
    for idx in wired_indices:
        test_case.assertFalse(ir_missing.faces[0].nodes[idx].exact)
        test_case.assertFalse(ir_missing.faces[0].nodes[idx].lowerable)

    ir_none = compile_fn(
        card,
        capability_registry=None,
        capability_profile=profile,
    )
    none_blockers = {b for r in ir_none.faces[0].residuals for b in r.blockers}
    test_case.assertIn(f"capability:{cap_id}", none_blockers)


def lookup_and_assert_exact_face(
    test_case: unittest.TestCase,
    rec: Any,
    reg_with_caps: Any,
    *,
    compile_fn: Callable[..., Any],
    profile: str,
) -> tuple[Any, Any]:
    test_case.assertIsNotNone(rec)

    ir = compile_fn(
        rec,
        capability_registry=reg_with_caps,
        capability_profile=profile,
    )
    test_case.assertEqual("exact", ir.status, f"{rec.name} residuals={ir.material_residuals!r}")
    test_case.assertEqual((), ir.material_residuals)
    test_case.assertTrue(ir.faces[0].exact)
    return rec, ir


def assert_fail_closed_without_capability(
    test_case: unittest.TestCase,
    rec: Any,
    base_registry: Any,
    cap_id: str,
    *,
    registry_without_fn: Callable[[Any, str], Any],
    all_blockers_fn: Callable[[Any], Iterable[str]],
    compile_fn: Callable[..., Any],
    profile: str,
) -> Any:
    reg_without = registry_without_fn(base_registry, cap_id)
    ir_stripped = compile_fn(
        rec,
        capability_registry=reg_without,
        capability_profile=profile,
    )
    test_case.assertNotEqual("exact", ir_stripped.status)
    test_case.assertTrue(ir_stripped.material_residuals)
    test_case.assertIn(f"capability:missing:{cap_id}", all_blockers_fn(ir_stripped))

    ir_none = compile_fn(
        rec,
        capability_registry=None,
        capability_profile=profile,
    )
    test_case.assertNotEqual("exact", ir_none.status)
    test_case.assertTrue(ir_none.material_residuals)
    return ir_none


def assert_card_exact_and_fail_closed(
    test_case: unittest.TestCase,
    db: Any,
    *,
    rec: Any,
    cap_id: str,
    deps: tuple[str, ...],
    expected_node_count: int,
    kept_exact_indices: tuple[tuple[int, str], ...],
    wired_indices: tuple[int, ...],
    expected_program_count: int,
    reg_with_caps: Any,
    base_registry: Any,
    compile_fn: Callable[..., Any],
    generated_programs_fn: Callable[..., Any],
    registry_without_fn: Callable[[Any, str], Any],
    all_blockers_fn: Callable[[Any], Iterable[str]],
    profile: str,
) -> Any:
    rec, ir = lookup_and_assert_exact_face(
        test_case,
        rec,
        reg_with_caps,
        compile_fn=compile_fn,
        profile=profile,
    )
    test_case.assertEqual(expected_node_count, len(ir.faces[0].nodes))

    for idx, template_id in kept_exact_indices:
        test_case.assertTrue(ir.faces[0].nodes[idx].exact)
        test_case.assertEqual(template_id, ir.faces[0].nodes[idx].template_id)

    for idx in wired_indices:
        node = ir.faces[0].nodes[idx]
        test_case.assertTrue(node.exact)
        test_case.assertFalse(node.lowerable)
        test_case.assertEqual(tuple(sorted(deps)), node.capability_dependencies)
        test_case.assertEqual(profile, node.capability_profile)
        test_case.assertTrue(node.capability_closure)

    programs = generated_programs_fn(
        db,
        rec,
        capability_registry=reg_with_caps,
        capability_profile=profile,
    )
    test_case.assertEqual(expected_program_count, len(programs))
    for prog in programs:
        test_case.assertEqual(rec.oracle_id, prog.oracle_id)
        test_case.assertTrue(prog.key)

    return assert_fail_closed_without_capability(
        test_case,
        rec,
        base_registry,
        cap_id,
        registry_without_fn=registry_without_fn,
        all_blockers_fn=all_blockers_fn,
        compile_fn=compile_fn,
        profile=profile,
    )
