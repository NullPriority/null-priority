"""Shared read-only review of current server rows. Never certifies gameplay."""
from dataclasses import asdict

from quorune.card_programs.validation import program_source_is_current
from quorune.intrinsic_basic_land_mana import intrinsic_basic_land_mana_specs
from quorune.oracle_ir import compile_oracle_card
from server.deck_readiness import _trusted_row


def intrinsic_owner(node, face, owners, type_line):
    # CR 305.6 is executed from the type line. The printed reminder has no effect of its own.
    if (node.template_id != "intrinsic-basic-land-mana-reminder-v1" or not node.exact
            or node.kind != "reminder_text" or node.effects or node.handlers):
        return False
    expected = {spec.basic_land_type for spec in intrinsic_basic_land_mana_specs(type_line)}
    actual = {p["card_form_descriptor"]["basic_land_type"] for p in owners
              if p.get("face_id") == face.face_id and p.get("source_kind") == "type_line"
              and p.get("template_id") == "intrinsic_basic_land_mana"
              and (p.get("card_form_descriptor") or {}).get("basic_land_type")}
    return bool(expected) and actual == expected


def owns_clause(ability, face_id, node):
    """A combined spell owns only the components actually represented in its source map."""
    source = ability.provenance
    if source.get("face_id") != face_id:
        return False
    span = asdict(node.span)
    if "components" not in source:
        return source.get("source_span") == span and source.get("template_id") == node.template_id
    components = source["components"] or ()
    spans = source.get("source_spans") or ()
    if not components or len(components) != len(spans):
        return False
    if any(c.get("source_span") != expected or type(c.get("effect_count")) is not int
           or c["effect_count"] < 0 for c, expected in zip(components, spans)):
        return False
    if sum(c["effect_count"] for c in components) != len(ability.effects):
        return False
    offset = 0
    for component in components:
        end = offset + component["effect_count"]
        if component.get("template_id") == node.template_id and component["source_span"] == span:
            return (component["effect_count"] > 0
                    and tuple(ability.effects[offset:end]) == tuple(node.effects))
        offset = end
    return False


def clause_review(ir, program, type_line=""):
    """Match each clause to its own source, even on cards with other working abilities."""
    owners = [ability.provenance for ability in program.abilities] if program else []
    deferred, unmatched = [], []
    for face in ir.faces:
        for node in face.nodes:
            key = [face.face_id, node.node_id, node.template_id]
            if not node.lowerable and (node.effects or node.handlers):
                deferred.append(key)
            if not node.text.strip():
                continue
            if len(ir.faces) == 1 and intrinsic_owner(node, face, owners, type_line):
                continue
            if not program or not any(owns_clause(a, face.face_id, node) for a in program.abilities):
                unmatched.append(key)
    return deferred, unmatched


def inspect_card(db, card, row, program, registry):
    ir = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
    exact = ir.status == "exact" and not ir.material_residuals
    deferred, unmatched = clause_review(ir, program, card.type_line)
    binding = row.get("card_program_runtime_binding") or {}
    strict = binding.get("strict_capability_ready") is True
    bound = binding.get("ability_bindings") or []
    problems = []
    if not exact:
        problems.append("compiler")
    if not _trusted_row(row) or row.get("unresolved"):
        problems.append("preflight")
    if not strict or binding.get("blockers"):
        problems.append("strict_binding")
    if not program or program.oracle_id != card.oracle_id or program.residuals:
        problems.append("incomplete_program")
    if program:
        if any(not program_source_is_current(db, a) for a in program.abilities):
            problems.append("stale_source")
        if (len(program.abilities) != len(bound)
                or {a.ability_id for a in program.abilities} != {b.get("ability_id") for b in bound}):
            problems.append("binding_mismatch")
    if not problems and not deferred and not unmatched and bound:
        return None
    return dict(oracle_id=card.oracle_id, name=card.name, exact=exact, strict=strict,
                preflight=row.get("status"), reasons=row.get("unresolved", []),
                bindings=len(bound), check_native_or_missing=deferred, unmatched=unmatched,
                failures=problems, disposition="blocked" if problems else "review_owner")


def assess_commander_list(db, deck):
    """Keep entry legality, commander eligibility, card rules and format admission independent."""
    from quorune.commander_pairing import validated_commander_counts
    from quorune.deck import DeckLoader
    from quorune.semantics import SemanticRegistry
    from server.deck_readiness import assess_deck, programs_ready

    registry = SemanticRegistry()
    programs = {}
    report = assess_deck(db, deck, registry=registry, checked_card_programs=programs)
    try:
        validated_commander_counts(db, registry, deck, strict_profile="commander_review",
                                   registration_seat="A", mainboard_only=True)
        registered = True
    except ValueError:
        registered = False
    return report, programs, dict(
        format_issues=DeckLoader(db).validate_commander_deck(deck),
        registration_ready=registered,
        programs_ready=programs_ready(report),
        card_rules_ready=report.get("card_rules_ready") is True,
        trusted_only_ready=report.get("trusted_only_ready") is True,
    )
