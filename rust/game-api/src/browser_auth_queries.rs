// Generated from server/store.py's session and game-access queries.
pub(super) const PRIMARY_SESSION: &str = r#"
SELECT g.guest_id, g.display_name, g.expires_at, g.revoked_at
FROM guest_sessions g WHERE g.token_hash = ? AND NOT EXISTS (
    SELECT 1 FROM guest_discord_identities linked WHERE linked.guest_id = g.guest_id
)
"#;
pub(super) const EXTRA_SESSION: &str = r#"
SELECT g.guest_id, g.display_name, s.expires_at, g.revoked_at
FROM guest_extra_sessions s JOIN guest_sessions g ON g.guest_id = s.guest_id
WHERE s.token_hash = ?
"#;
pub(super) const GAME_SEAT: &str = r#"
SELECT g.room_id, s.seat
FROM games g
JOIN room_seats s ON s.room_id = g.room_id
WHERE g.game_id = ? AND s.guest_id = ?
"#;
