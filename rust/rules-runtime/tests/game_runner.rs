#![cfg(feature = "native-game")]

use std::process::Command;

#[test]
fn cli_rejects_partial_roster_instead_of_adding_a_deck() {
    let result = Command::new(env!("CARGO_BIN_EXE_np_native"))
        .args([
            "play",
            "--artifact",
            "unopened.json",
            "--format",
            "duel",
            "--deck",
            "only-one",
        ])
        .output()
        .unwrap();
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
    assert!(
        String::from_utf8(result.stderr)
            .unwrap()
            .contains("exactly 2 --deck")
    );
}

#[test]
fn interactive_session_cannot_receive_a_file_of_privileged_commands() {
    let result = Command::new(env!("CARGO_BIN_EXE_np_native"))
        .args([
            "session",
            "--artifact",
            "unopened.json",
            "--resume",
            "checkpoint.json",
            "--principal",
            "0",
            "--commands",
            "commands.json",
        ])
        .output()
        .unwrap();
    assert_eq!(result.status.code(), Some(2));
    assert!(result.stdout.is_empty());
    assert!(
        String::from_utf8(result.stderr)
            .unwrap()
            .contains("--commands is unavailable")
    );
}
