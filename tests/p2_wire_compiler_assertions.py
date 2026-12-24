"""Shared assertion workflows for the explicit P2 wire compiler tests.

Callers keep their own card loops, database lookups, and subtests. Resolver
callbacks retain the original module's late lookup of compiler and registry
functions, including a second compiler lookup after a failed-capability check.
"""


def assert_wire_card_exact(case, record, get_compile_card, get_generated_programs) -> None:
    ir = get_compile_card()(
        record,
        capability_registry=case.reg_with_caps,
        capability_profile="commander_review",
    )
    case.assertEqual(ir.status, "exact")
    case.assertEqual(ir.material_residuals, ())
    programs = get_generated_programs()(
        case.db,
        record,
        capability_registry=case.reg_with_caps,
        capability_profile="commander_review",
    )
    case.assertIsInstance(programs, list)
    for prog in programs:
        case.assertTrue(prog.key)
        case.assertTrue(prog.oracle_id)
    for face in ir.faces:
        for node in face.nodes:
            case.assertTrue(node.exact)
            case.assertEqual(
                node.capability_dependencies,
                tuple(sorted(node.capability_dependencies)),
            )


def assert_wire_card_complete(case, record, get_compile_card, get_generated_programs) -> None:
    ir = get_compile_card()(
        record,
        capability_registry=case.reg_with_caps,
        capability_profile="commander_review",
    )
    case.assertEqual(ir.status, "exact")
    case.assertEqual(ir.material_residuals, ())
    programs = get_generated_programs()(
        case.db,
        record,
        capability_registry=case.reg_with_caps,
        capability_profile="commander_review",
    )
    case.assertIsInstance(programs, list)
    for prog in programs:
        case.assertTrue(prog.key)
        case.assertTrue(prog.label)
        case.assertTrue(prog.oracle_id)
        case.assertTrue(prog.ability_id)
        case.assertTrue(prog.active_zone)
        case.assertTrue(prog.event)
    for face in ir.faces:
        for node in face.nodes:
            case.assertTrue(node.exact)
            case.assertEqual(
                node.capability_dependencies,
                tuple(sorted(node.capability_dependencies)),
            )


def assert_wire_card_missing_capability(
    case, record, cap_id, get_compile_card, get_registry_without_cap,
) -> None:
    ir_missing = get_compile_card()(
        record,
        capability_registry=get_registry_without_cap()(cap_id),
        capability_profile="commander_review",
    )
    case.assertNotEqual(ir_missing.status, "exact")
    blockers_missing = {
        b for res in ir_missing.material_residuals for b in res.blockers
    }
    case.assertIn(f"capability:missing:{cap_id}", blockers_missing)

    ir_none = get_compile_card()(
        record,
        capability_registry=None,
        capability_profile="commander_review",
    )
    case.assertNotEqual(ir_none.status, "exact")
    blockers_none = {
        b for res in ir_none.material_residuals for b in res.blockers
    }
    case.assertIn(f"capability:{cap_id}", blockers_none)
