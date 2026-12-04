// Generated from the Game Record save and checkpoint owners.
pub const PERSISTENCE_SHA256: &str =
    "b15fa9f3032a286a66b9c100e5d548c4ae2c67ba0cca89b6ead55026ef9fa470";
pub const CHECKPOINT_SHA256: &str =
    "0a47060c65f952fd47908b41b71db4ee71c99b38670284a5609284a6bf9e76b2";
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
