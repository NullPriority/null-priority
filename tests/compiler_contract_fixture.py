"""Shared compiler contracts with explicit caller-owned inputs and expectations.

Callers retain database/document reads and stable test/helper entrypoints.
Resolvers keep compiler, registry and binder lookups at their original operation.
"""


def assert_compiled_programs_strict(
    case, record, name, expected_programs, get_compile_card, get_generated_programs, get_bind_program,
):
    ir = get_compile_card()(
        record, capability_registry=case.registry, capability_profile="commander_review",
    )
    case.assertEqual(ir.status, "exact", f"{name}: {[r.text for f in ir.faces for r in f.residuals]}")
    for face in ir.faces:
        case.assertEqual(face.residuals, ())
    programs = get_generated_programs()(
        case.db, record, capability_registry=case.registry, capability_profile="commander_review",
    )
    case.assertEqual(len(programs), expected_programs)
    for prog in programs:
        bound = get_bind_program()(
            prog, capability_registry=case.registry, profile="commander_review",
        )
        case.assertTrue(bound["strict"], f"{name}: {bound}")
        case.assertEqual(bound["blockers"], [])
    return record, ir, programs


def assert_demoted_capability_blocks_card(
    case, raw, record, capability_id, get_registry_type, get_compile_card,
) -> None:
    for entry in raw["capabilities"]:
        if entry["id"] == capability_id:
            entry["status"] = "implemented"
    demoted = get_registry_type()(raw)
    demoted.mark_evidence_verified(case.registry.evidence_fingerprint)
    ir = get_compile_card()(
        record,
        capability_registry=demoted,
        capability_profile="commander_review",
    )
    case.assertNotEqual("exact", ir.status, f"{record.name} should fail closed without {capability_id}")
    case.assertTrue(ir.material_residuals)


def assert_pinned_card_program_closed(
    case, record, name, get_compile_card, get_compile_program, get_semantic_registry, get_bind_program,
) -> None:
    ir = get_compile_card()(
        record, capability_registry=case.registry, capability_profile="commander_review",
    )
    case.assertEqual("exact", ir.status, (name, ir.material_residuals))
    case.assertEqual((), ir.material_residuals, name)
    program = get_compile_program()(
        case.pinned_db, record,
        semantic_registry=get_semantic_registry()(),
        capability_registry=case.registry,
        capability_profile="commander_review",
    )
    case.assertEqual("capability_closed", program.trust_closure.get("trust_basis"), name)
    case.assertEqual([], program.trust_closure.get("blockers"), name)
    bound = get_bind_program()(
        program, capability_registry=case.registry, profile="commander_review",
    )
    case.assertEqual([], bound.get("blockers"), name)
