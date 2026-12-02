"""Versioned completion boundary for bounded characteristic queries."""

PUBLIC_ZONE_FRONT_FACE_VERSION = 2
PRIVATE_HAND_ENTRY_FRONT_FACE_VERSION = 3
BATTLEFIELD_FRONT_FACE_VERSION = 4


def private_hand_entry_front_faces_enabled(value: int | None) -> bool:
    return value in (PRIVATE_HAND_ENTRY_FRONT_FACE_VERSION, BATTLEFIELD_FRONT_FACE_VERSION)


def public_zone_front_faces_enabled(value: int | None) -> bool:
    return value == PUBLIC_ZONE_FRONT_FACE_VERSION or private_hand_entry_front_faces_enabled(value)


def characteristic_query_boundary_version(value):
    if value is not None and (
        type(value) is not int or (value != 1 and not public_zone_front_faces_enabled(value))
    ):
        raise ValueError('Unsupported characteristic query boundary version')
    return value
