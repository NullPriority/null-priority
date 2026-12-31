"""Errors shared by durable store owners."""


class CardSnapshotUnavailable(ValueError):
    """A valid saved fingerprint names a catalog that is no longer installed."""


class StoreConflict(ValueError):
    pass


class RoomJoinNeedsApproval(StoreConflict):
    pass


class StoreNotFound(KeyError):
    pass


class StoreForbidden(PermissionError):
    pass
