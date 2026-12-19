from __future__ import annotations

"""Apply source-wide ability and designation scopes after exact face lowering."""

from .backup_nodes import compile_backup_faces
from .declared_effect_amounts import scope_declared_card_faces
from .entry_designation_templates import scope_entry_designation_faces


def finalize_card_faces(record,faces,*,material_line_for,capability_registry,capability_profile):
    from .sticker_nodes import compile_sticker_sheet_faces
    if record.type_line and " ".join(record.type_line.casefold().split()) == "stickers":
        return compile_sticker_sheet_faces(record, faces)
    faces=compile_backup_faces(record,faces,material_line_for=material_line_for,capability_registry=capability_registry,capability_profile=capability_profile)
    from .fuse_faces import compile_fuse_faces
    faces=compile_fuse_faces(record,faces,material_line_for=material_line_for,capability_registry=capability_registry,capability_profile=capability_profile)
    from .adventure_faces import compile_adventure_faces
    faces=compile_adventure_faces(record,faces,capability_registry=capability_registry,capability_profile=capability_profile)
    from .linked_clue_copy_nodes import compile_linked_clue_copy_faces
    faces = compile_linked_clue_copy_faces(
        faces, material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    from .linked_exile_activation_nodes import compile_linked_exile_activation_faces

    faces = compile_linked_exile_activation_faces(
        faces, layout=record.layout, material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    from .linked_exile_counter_reanimate import compile_linked_exile_counter_reanimate_faces

    faces = compile_linked_exile_counter_reanimate_faces(
        faces, material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    from .linked_graveyard_aura_nodes import compile_linked_graveyard_aura_faces

    faces = compile_linked_graveyard_aura_faces(
        record, faces, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    from .linked_enchantment_entry_nodes import compile_linked_enchantment_entry_faces

    faces = compile_linked_enchantment_entry_faces(
        record, faces, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    from .linked_loyalty_emblem_nodes import compile_linked_loyalty_emblem_faces

    faces = compile_linked_loyalty_emblem_faces(
        record, faces, material_line_for=material_line_for, capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    from .linked_exile_return_templates import scope_repeated_blink_slots
    from .balor import compile_balor_faces
    from .floating_shield import compile_floating_shield_faces
    from .quakebringer import compile_quakebringer_faces
    from .mishra_claimed_by_gix import compile_mishra_claimed_by_gix_faces
    from .redoubled_stormsinger import compile_redoubled_stormsinger_faces
    from .wand_of_wonder import compile_wand_of_wonder_faces
    from .descendants_fury import compile_descendants_fury_faces
    from .kinetic_ooze import compile_kinetic_ooze_faces
    from .lazav_dimir_mastermind import compile_lazav_dimir_mastermind_faces
    from .thousand_moons_smithy import compile_thousand_moons_smithy_faces

    faces = compile_balor_faces(
        faces, material_line_for=material_line_for,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    faces = compile_mishra_claimed_by_gix_faces(
        faces, material_line_for=material_line_for,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    faces = compile_redoubled_stormsinger_faces(
        faces, material_line_for=material_line_for,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    faces = compile_wand_of_wonder_faces(
        faces, material_line_for=material_line_for,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    faces = compile_quakebringer_faces(
        faces, material_line_for=material_line_for,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    faces = compile_floating_shield_faces(
        faces, material_line_for=material_line_for,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    faces = compile_descendants_fury_faces(
        faces, material_line_for=material_line_for,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    faces = compile_kinetic_ooze_faces(
        faces, material_line_for=material_line_for,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    faces = compile_lazav_dimir_mastermind_faces(
        faces, material_line_for=material_line_for,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    faces = compile_thousand_moons_smithy_faces(
        faces, material_line_for=material_line_for,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    faces = scope_declared_card_faces(scope_entry_designation_faces(faces))
    return tuple(scope_repeated_blink_slots(face) for face in faces)
