"""Host-controlled table environment selection in an open room."""

from .lobby_lifecycle import lobby_is_active, lobby_time, note_lobby_action
from .store_errors import StoreConflict, StoreForbidden


def write_table_map(connection, room_id: str, guest_id: str, environment: str | None) -> None:
    row = connection.execute(
        "SELECT owner_guest_id, status FROM rooms WHERE room_id = ?", (room_id,),
    ).fetchone()
    if not row or row["owner_guest_id"] != guest_id:
        raise StoreForbidden("Only the host can choose the table map")
    if row["status"] != "open" or not lobby_is_active(connection, room_id, lobby_time()):
        raise StoreConflict("The table map can only change in an open lobby")
    note_lobby_action(connection, room_id, lobby_time())
    if environment is None:
        connection.execute("DELETE FROM room_table_maps WHERE room_id = ?", (room_id,))
    else:
        connection.execute(
            """INSERT INTO room_table_maps (room_id, environment) VALUES (?, ?)
               ON CONFLICT(room_id) DO UPDATE SET environment = excluded.environment""",
            (room_id, environment),
        )
