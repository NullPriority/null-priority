"""Quote the selected spell face only through its active source and exile link."""

from ..zone_action_permissions import compiled_zone_cast_permission
from ...semantic_runtime.linked_graveyard_exile_play import controller_linked_graveyard_exile_permissions
from .library_top_life import validate_zone_life_price, zone_life_cost_options

LINKED_EXILE_LIFE_PRICE_FIELD = "linked_exile_life_price"


def linked_exile_life_cost_options(host, seat, card, response, *, face_down):
    return zone_life_cost_options(
        host,
        seat,
        card,
        response,
        face_down=face_down,
        zone="exile",
        permissions_fn=controller_linked_graveyard_exile_permissions,
        field=LINKED_EXILE_LIFE_PRICE_FIELD,
        label_zone="exile",
    )


def linked_exile_life_variants(host, seat, card, response, build, *, face_down):
    from ..turn_cast_grant_model import TURN_CAST_GRANT_FIELD
    bases = linked_exile_life_cost_options(host, seat, card, response, face_down=face_down)
    return tuple(
        option
        for base in bases
        for option in build(response, minimum_library_x=0, alternative_base=base)
        if TURN_CAST_GRANT_FIELD not in option.to_dict()
    )


def has_separate_exile_cast_authority(host, seat, card):
    if card.zone != "exile":
        return True
    from ...preparation import preparation_cast_permission
    from ...adventure import adventure_cast_permission
    return (
        compiled_zone_cast_permission(host, seat, card, include_linked_exile=False)
        or preparation_cast_permission(host, seat, card)
        or adventure_cast_permission(host, seat, card)
    )


def validate_linked_exile_life_price(host, seat, card, option, response, *, face_down):
    validate_zone_life_price(
        host,
        seat,
        card,
        option,
        response,
        face_down=face_down,
        field=LINKED_EXILE_LIFE_PRICE_FIELD,
        choices_fn=linked_exile_life_cost_options,
        error_message="The quoted linked-exile life price is no longer available",
    )
