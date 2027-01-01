// Generated from schemas/command-envelope.schema.json.
pub const COMMAND_SCHEMA_SHA256: &str = "ea0fc90dafc61c9024f7977350774068e2f833cb220728a42a40a78f2cb450ea";
pub const VERSION: &str = "3.0";
pub const FIELD_COUNT: usize = 8;
pub const ENVELOPE_FIELDS: [&str; FIELD_COUNT] = ["action_id", "capability", "choices", "command_id", "decision_id", "expected_view_revision", "game_id", "protocol_version"];
pub const GAME_COMMAND_PATH: &str = "/api/v1/games/{game_id}/commands";
pub const COMMAND_ID_MAX_LENGTH: usize = 128;
pub const GAME_ID: (usize, usize) = (1, 128);
pub const DECISION_ID: (usize, usize) = (1, 128);
pub const ACTION_ID: (usize, usize) = (1, 256);
pub const CAPABILITY: (usize, usize) = (32, 256);
