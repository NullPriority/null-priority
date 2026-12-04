"""Lower one complete linked-entry-emblem and three original loyalty lines."""

from dataclasses import replace

from ..replacement.immutable import thaw_value
from ..rules.linked_loyalty_emblem import (
    ENTRY_DEPENDENCIES, ENTRY_TEMPLATE, TARGET, activation_template, entry_descriptor,
    loyalty_exile_dependencies, loyalty_exile_instructions, loyalty_exile_price_is_closed,
)
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate


_ENTRY = re.compile(
    r'As (?P<enter>.+?) enters, you get an emblem with "You may play cards exiled with (?P<link>.+?), '
    r'and you may spend mana as though it were mana of any color to cast those spells\."',
    re.IGNORECASE,
)
_ROLES = (
    ("library_tops", "+2: exile the top card of each player's library."),
    ("target", "-3: exile target artifact or creature."),
    ("graveyards", "-8: exile all graveyards. add {r}{r}{r}."),
)


def _closed_face_scope(face, type_line, material_line_for):
    if "planeswalker" not in type_line.split("—", 1)[0].casefold().split() or len(face.nodes) != 4:
        return False
    lines = tuple(" ".join(material_line_for(node.text).replace("’", "'").split()) for node in face.nodes)
    first, *loyalties = face.nodes
    marker = _ENTRY.fullmatch(lines[0])
    if marker is None or first.kind != "replacement_effect":
        return False
    references = SourceReferenceSpec(face.face_name)
    enters_as_source = (references.matches(marker['enter'])
                        or source_self_permanent_type(marker['enter']) == 'planeswalker')
    if not enters_as_source or not references.matches(marker['link']):
        return False
    return all(
        node.kind == "activated_ability" and loyalty_exile_price_is_closed(node.cost, role)
        and line.casefold().replace("−", "-") == expected
        for node, line, (role, expected) in zip(loyalties, lines[1:], _ROLES, strict=True)
    )


def _authority(gate):
    closure = gate.closure
    return dict(
        lowerable=True, exact=True, residual_ids=(),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None,
    )


def _compile_face(face, *, capability_registry, capability_profile):
    dependencies = (ENTRY_DEPENDENCIES, *(loyalty_exile_dependencies(role) for role, _ in _ROLES))
    gates = tuple(explicit_capabilities_gate(
        required, capability_registry=capability_registry, capability_profile=capability_profile,
    ) for required in dependencies)
    if any(gate.blockers for gate in gates):
        return face
    marker, *loyalties = face.nodes
    compiled_entry = replace(
        marker, event="zone.change", active_zone="battlefield", handlers=(entry_descriptor(),),
        template_id=ENTRY_TEMPLATE, effects=(), target_schema=None, event_condition=None,
        mechanics=("cr-614-replacement-effects",), **_authority(gates[0]),
    )
    compiled_activations = tuple(
        replace(
            node, event="activate", active_zone="battlefield", template_id=activation_template(role),
            effects=loyalty_exile_instructions(role), target_schema=thaw_value(TARGET) if role == "target" else None,
            mechanics=("cr-115-targets",) if role == "target" else (), **_authority(gate),
        )
        for node, gate, (role, _) in zip(loyalties, gates[1:], _ROLES, strict=True)
    )
    replaced = {residual for node in face.nodes for residual in node.residual_ids}
    return replace(face, nodes=(compiled_entry, *compiled_activations),
                   residuals=tuple(row for row in face.residuals if row.residual_id not in replaced))


def compile_linked_loyalty_emblem_faces(record, faces, *, material_line_for, capability_registry, capability_profile):
    card_faces = {item.get("name"): str(item.get("type_line") or "") for item in record.faces}
    return tuple(
        _compile_face(face, capability_registry=capability_registry, capability_profile=capability_profile)
        if _closed_face_scope(face, card_faces.get(face.face_name, record.type_line), material_line_for)
        else face for face in faces
    )
