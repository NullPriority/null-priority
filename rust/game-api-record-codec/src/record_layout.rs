// Generated from the Game Record save and checkpoint owners.
pub const PERSISTENCE_SHA256: &str =
    "b64af83fdee86b36c81170d4b05b235325f7c82a41ff7d6ffbe263f53e87649d";
pub const CHECKPOINT_SHA256: &str =
    "3094b2b8d5d181a05871143adb1fb3737e592f9d6027e134f6202388a8936e1b";
pub const RECORD_SCHEMA_VERSION: u32 = 3;
pub const GAME_ID_LENGTH: (usize, usize) = (8, 128);
pub const RECOVERY_DIRECTORY: &str = ".record-save-pending";
pub const JOURNAL_PREFIX_SIZES: &str = "journal-prefix-sizes.json";
pub const RECORD_JOURNALS: [&str; 4] = [
    "commands.jsonl",
    "events.jsonl",
    "decisions.jsonl",
    "opportunities.jsonl",
];
pub const REPLACED_RECORD_FILES: [&str; 13] = [
    "manifest.json",
    "checkpoint.json",
    "initial-checkpoint.json.gz",
    "commands.jsonl",
    "events.jsonl",
    "decisions.jsonl",
    "opportunities.jsonl",
    "semantics.json",
    "call-benchmark.json",
    "hidden-information-audit.json",
    "review.json",
    "review.md",
    "pending-terminal-review.json",
];
pub const IN_PLACE_RECORD_FILES: [&str; 3] = ["cursors.json", "pilot-profiles.json", "plans.json"];
