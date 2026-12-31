"""Private optional subtype slots over the existing library-selection owner."""
from ..native_rules import native
native_three_subtype_private_selection = native.native_three_subtype_private_selection
from ..object_predicate import ObjectQuerySpec


def three_subtype_library_selection(text):
    if not native_three_subtype_private_selection(" ".join(text.split())):
        return None
    from .fixed_library_selection_templates import FixedLibrarySelectionEffectTemplate

    groups = tuple((ObjectQuerySpec(zones=("library",), subtypes_any=(subtype,)).to_dict(),)
                   for subtype in ("angel", "demon", "dragon"))
    return FixedLibrarySelectionEffectTemplate(
        look_count=6, public_reveal=False, selected_reveal=True,
        selection_policy="optional_slots", minimum=0, maximum=3, predicate_groups=groups,
        remainder_destination="library_bottom", remainder_order="random",
    )
