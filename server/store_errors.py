"""Errors shared by durable store owners."""


class StoreConflict(ValueError):
    pass


class RoomJoinNeedsApproval(StoreConflict):
    pass


class StoreNotFound(KeyError):
    pass


class StoreForbidden(PermissionError):
    pass
