"""Versioned completion boundary for bounded characteristic queries."""

PUBLIC_ZONE_FRONT_FACE_VERSION = 2
PRIVATE_HAND_ENTRY_FRONT_FACE_VERSION = 3


def public_zone_front_faces_enabled(value: int | None) -> bool:
    return value in (PUBLIC_ZONE_FRONT_FACE_VERSION, PRIVATE_HAND_ENTRY_FRONT_FACE_VERSION)


def characteristic_query_boundary_version(value):
    if value is not None and (
        type(value) is not int or (value != 1 and not public_zone_front_faces_enabled(value))
    ):
        raise ValueError('Unsupported characteristic query boundary version')
    return value
