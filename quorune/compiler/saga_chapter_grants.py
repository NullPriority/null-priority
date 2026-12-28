from __future__ import annotations

"""Lower quoted Saga grants and resolution-time creature cohorts."""

from dataclasses import replace
from ..native_rules import native
native_saga_grant_quote = native.native_saga_grant_quote

from ..read_ahead import saga_chapter_line
from ..rules.saga_chapter_grants import (
    COHORT_CAPABILITY, SAGA_CHAPTER_GRANT_MECHANIC, SAGA_CHAPTER_COMBAT_LOSS_GRANT_VERSION, saga_chapter_grant_effect,
    saga_combat_loss_child_is_closed, saga_cohort_instruction, saga_cohort_dependencies,
)
from . import regex_working_set as re
from .attached_granted_ability_nodes import attached_granted_ability_plan, compile_early_material_nodes
from .ir_model import OracleNode, OracleResidual, SourceSpan, append_residual
from .oracle_source_text import without_ability_word_label
from .saga_chapter_nodes import ordinary_saga_chapter_nodes
from .typed_token_ability_nodes import typed_token_ability_nodes


_TOKEN_QUOTE = re.compile(r"(?P<activation>.+\btoken with) '(?P<ability>[^'\n]+)'", re.IGNORECASE)


def _saga_token_chapter_plan(chapter, values):
    body = chapter.body
    if not body.casefold().startswith("create "):
        body = without_ability_word_label(body) or body
    if len(chapter.chapters) != 1 or not body.casefold().startswith("create ") or '"' not in body:
        return None
    nodes = typed_token_ability_nodes(
        record=values["record"], face_id=values["face_id"], node_id=values["node_id"],
        line=values["line"], material_line=body, span=values["span"],
        source_name=values["source_name"], effect_template=values["effect_template"],
        keywords=values["keywords"], printed_card_types=values["printed_card_types"],
        source_attachment_relation=values["source_attachment_relation"], trusted_mechanics=values["trusted_mechanics"],
        capability_registry=values["capability_registry"], capability_profile=values["capability_profile"],
        compile_inner=values["compile_inner"], trigger_node=values["trigger_node"],
        grant_effect_templates=values["grant_effect_templates"], saga_chapter_body=True,
    )
    if nodes is None:
        return None
    outer, *children = nodes
    return ((outer.template_id, outer.effects, outer.target_schema, outer.mechanics),
            tuple(children), outer.capability_dependencies)


_COHORT_MANA = re.compile(
    r'Until your next turn, creatures you control gain "(?P<activation>\{T\}: Add one mana of any color\.)"'
)
_COHORT_COUNTER = (
    "Put a +1/+1 counter on each creature you control. "
    "Those creatures gain vigilance, trample, and indestructible until end of turn."
)


def _cohort_plan(effect, children=()):
    required = saga_cohort_dependencies(effect)
    dependencies = tuple(sorted({*required, *(key for child in children for key in child.capability_dependencies)}))
    return (("controlled-creature-chapter-grant-v1", (effect,), None, ("cr-611-continuous-effects",)),
            children, dependencies)


def saga_chapter_grant(
    body, *, record, face_id, node_id, line, span, type_line, printed_card_types,
    compile_inner, trigger_node, grant_effect_templates, trusted_mechanics,
    capability_registry, capability_profile, chapters=(), child_denials: list[OracleResidual] | None = None,
):
    if chapters == (3,) and body == (
        "Artifact creatures you control gain deathtouch until end of turn. Put a +1/+1 counter on each of them."
    ):
        from ..rules.saga_chapter_grants import artifact_creature_grant_instruction

        return _cohort_plan(artifact_creature_grant_instruction())
    if chapters == (3,) and body == _COHORT_COUNTER:
        return _cohort_plan(saga_cohort_instruction())
    cohort = _COHORT_MANA.fullmatch(body) if chapters == (1, 2) else None
    parsed = (None, cohort["activation"]) if cohort else native_saga_grant_quote(body, re)
    if parsed is None:
        return None
    version, printed_activation = parsed
    combat_grant = version == SAGA_CHAPTER_COMBAT_LOSS_GRANT_VERSION
    if combat_grant and (len(chapters) != 1 or "creature" not in printed_card_types):
        return None
    activation = printed_activation
    token_quote = _TOKEN_QUOTE.fullmatch(activation)
    if token_quote is not None:
        activation = f'{token_quote["activation"]} "{token_quote["ability"]}".'
    if not combat_grant and re.fullmatch(r'(?:\{[1-9]\d*\}, )?\{T\}: .+', activation) is None:
        return None

    offset = line.find(printed_activation)
    if offset < 0:
        return None
    child_start = span.start + offset
    child_span = SourceSpan(start=child_start, end=child_start + len(printed_activation), line=span.line)
    child_id = node_id + ":granted"
    effect_template, trigger_effect_template = grant_effect_templates(True, printed_card_types, None)
    if token_quote is None:
        residuals = []
        activation_node = compile_inner(
            node_id=child_id, line=activation, material_line=activation, span=child_span,
            card_name=record.name, type_line=type_line, keywords=(),
            trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals,
            effect_template=effect_template, trigger_effect_template=trigger_effect_template,
        )
        if activation_node is None or residuals or (combat_grant and not saga_combat_loss_child_is_closed(activation_node)):
            # A recognized quote can be structurally complete but untrusted.
            # Retain its actual dependency diagnostics, never a runnable grant.
            if (cohort and child_denials is not None and activation_node is not None
                    and activation_node.kind == "mana_ability" and activation_node.lowerable
                    and not activation_node.exact and residuals
                    and all(row.kind == "dependency_contract" and row.material for row in residuals)):
                child_denials.extend(residuals)
            return None
        token_children = ()
    else:
        nodes = typed_token_ability_nodes(
            record=record, face_id=face_id, node_id=child_id, line=printed_activation,
            material_line=activation, span=child_span, source_name=record.name,
            effect_template=effect_template, keywords=(), printed_card_types=printed_card_types,
            source_attachment_relation=None, trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry, capability_profile=capability_profile,
            compile_inner=compile_inner, trigger_node=trigger_node, grant_effect_templates=grant_effect_templates,
        )
        if nodes is None:
            return None
        activation_node, *token_children = nodes

    plan = attached_granted_ability_plan(
        node=activation_node, quoted_text=activation, oracle_id=record.oracle_id,
        face_id=face_id, source_line=span.line, card_name=record.name, keywords=(),
    )
    if plan is None:
        return None
    fragment = plan.fragment
    if token_quote is not None:
        fragment = {
            **fragment,
            "value": {**fragment["value"], "effect_text": printed_activation.partition(": ")[2]},
        }
    try:
        if cohort:
            if plan.node_kind != "granted_mana_ability":
                return None
            child = replace(activation_node, kind=plan.node_kind, text=printed_activation, active_zone="battlefield")
            return _cohort_plan(saga_cohort_instruction(fragment), (child,))
        effect = saga_chapter_grant_effect(fragment, version=version)
    except ValueError:
        return None
    child = replace(activation_node, kind=plan.node_kind, text=printed_activation, active_zone="battlefield")
    template = "fixed-saga-chapter-combat-loss-grant-v3" if combat_grant else "fixed-saga-chapter-activation-grant-v1"
    return (
        (template, (effect,), None, (SAGA_CHAPTER_GRANT_MECHANIC,)),
        (child, *token_children),
        activation_node.capability_dependencies,
    )


_LIBRARY_EXILE_CHAPTERS = (
    r"Search your library for a card, exile it face down, then shuffle[.]",
    r"Turn the exiled card face up[.] If it['’]s a creature card, you lose life equal to its mana value[.]",
    r"You may put the exiled card onto the battlefield if it['’]s a creature card[.] "
    r"If you don['’]t put it onto the battlefield, put it into its owner['’]s hand[.]",
)


def _linked_library_exile_chapter_plan(record, chapter):
    from ..linked_library_imprint_model import LINKED_SAGA_LIBRARY_MECHANIC, linked_saga_library_chapter_effects

    if record.layout not in {"normal", "saga"} or record.faces or len(chapter.chapters) != 1:
        return None
    rows = tuple(parsed for line in record.oracle_text.splitlines() if (parsed := saga_chapter_line(line)) is not None)
    if len(rows) != 3 or any(
        row.chapters != (number,) or re.fullmatch(pattern, row.body, re.I) is None
        for number, (pattern, row) in enumerate(zip(_LIBRARY_EXILE_CHAPTERS, rows), 1)
    ):
        return None
    number, = chapter.chapters
    return (("linked-saga-library-chapter-v1", linked_saga_library_chapter_effects(number), None,
             (LINKED_SAGA_LIBRARY_MECHANIC,)), (), ())


def compile_early_material_nodes_with_saga_grants(*, type_line: str, **values):
    """Route printed Saga self-grants through their bounded source compiler."""
    chapter = saga_chapter_line(values["material_line"]) if values["saga_chapters"] else None
    if (
        chapter is None
        or "saga" not in values["printed_subtypes"]
        or not set(chapter.chapters).issubset(values["saga_chapters"])
    ):
        return compile_early_material_nodes(**values)
    child_denials = []
    grant = _linked_library_exile_chapter_plan(values["record"], chapter) or saga_chapter_grant(
        chapter.body, record=values["record"], face_id=values["face_id"],
        node_id=values["node_id"], line=values["line"], span=values["span"], type_line=type_line,
        printed_card_types=values["printed_card_types"], compile_inner=values["compile_inner"],
        trigger_node=values["trigger_node"], grant_effect_templates=values["grant_effect_templates"],
        trusted_mechanics=values["trusted_mechanics"], capability_registry=values["capability_registry"],
        capability_profile=values["capability_profile"], chapters=chapter.chapters, child_denials=child_denials,
    )
    cohort = grant is not None and grant[0][0] == "controlled-creature-chapter-grant-v1"
    if values["capability_registry"] is None and (cohort or child_denials):
        # Keep a recognized cohort non-executable, including when its quoted mana child was denied.
        append_residual(
            child_denials, kind="dependency_contract", text=values["line"], span=values["span"],
            reason="A creature cohort grant requires its chapter capability.",
            blockers=(f"capability:{COHORT_CAPABILITY}",),
        )
    if child_denials and tuple(values["saga_chapters"]) == (1, 2, 3):
        # The quotation was compiled in isolation. Allocate fresh face-local
        # residual IDs and associate them with the non-executable chapter.
        ids = tuple(append_residual(
            values["residuals"], kind=row.kind, text=row.text, span=row.span,
            reason=row.reason, blockers=row.blockers,
        ) for row in child_denials)
        return (OracleNode(
            node_id=values["node_id"], kind="triggered_ability", text=values["line"], span=values["span"],
            active_zone="battlefield", event="unresolved", lowerable=False, exact=False, residual_ids=ids,
        ),)
    if cohort and tuple(values["saga_chapters"]) != (1, 2, 3):
        grant = None
    if grant is None:
        grant = _saga_token_chapter_plan(chapter, values)
    if grant is None:
        return compile_early_material_nodes(**values)
    return ordinary_saga_chapter_nodes(
        node_id=values["node_id"], line=values["line"], material_line=values["material_line"],
        span=values["span"], card_name=values["source_name"], printed_subtypes=values["printed_subtypes"],
        declared_chapters=values["saga_chapters"], trusted_mechanics=values["trusted_mechanics"],
        capability_registry=values["capability_registry"], capability_profile=values["capability_profile"],
        residuals=values["residuals"], effect_template=values["effect_template"], grant=grant,
    )
