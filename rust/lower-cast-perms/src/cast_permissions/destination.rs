//! Schema-v6-gated validator for terminal spell destinations backed by
//! `w8_search_library_ext::parse_spell_destination`.

use np_card_program::artifacts::instruction::Operation;

use np_lowering_input::context::{LoweringContext, LoweringResult, err};

/// Terminal spell destinations accepted by `validate_spell_destination_ext_w8`.
/// Mirrors `np-lowering`'s `search_search_library_ext::SpellTerminalDestination`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SpellTerminalDestination {
    Exile,
    LibraryShuffle,
    LibraryBottom,
}

/// Callback type wrapping `search_search_library_ext::parse_spell_destination`.
pub type ParseSpellDestinationFn<'a> =
    &'a dyn Fn(u32, &str, &str, bool, &str, &str) -> LoweringResult<SpellTerminalDestination>;

/// Schema-v6-gated validator for terminal spell destinations backed by
/// `w8_search_library_ext::parse_spell_destination`.
///
/// Remains fail-closed because `Operation::MoveSourceToOwnerZone` currently
/// executes via `bindings::live_battlefield_source` (skipping resolving stack
/// spells) and `state::objects::LibraryPosition` has no `Shuffle` variant.
#[allow(dead_code)]
pub fn validate_spell_destination_ext_w8(
    ctx: &LoweringContext<'_>,
    active_zone: &str,
    event: &str,
    is_spell_form: bool,
    destination: &str,
    template_id: &str,
    parse_spell_destination: ParseSpellDestinationFn<'_>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("spell_destination_ext requires schema_version >= 6"));
    }
    let destination = parse_spell_destination(
        u32::from(ctx.schema_version),
        active_zone,
        event,
        is_spell_form,
        destination,
        template_id,
    )?;
    match destination {
        SpellTerminalDestination::Exile => Err(err(
            "spell terminal self-exile requires stack-source support on Operation::MoveSourceToOwnerZone (effects/move_library.rs currently requires live_battlefield_source)",
        )),
        SpellTerminalDestination::LibraryShuffle => Err(err(
            "spell terminal self-shuffle requires stack-source MoveSourceToOwnerZone and LibraryPosition::Shuffle",
        )),
        SpellTerminalDestination::LibraryBottom => Err(err(
            "spell terminal self-bottom requires stack-source support on Operation::MoveSourceToOwnerZone (effects/move_library.rs currently requires live_battlefield_source)",
        )),
    }
}

// ---------------------------------------------------------------------------
// Wave 8: `card: { kind: "source_attachment", ... }` descriptor (64 cards)


#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};

    fn make_ability(
        event: &str,
        active_zone: &str,
        coverage: &[&str],
        capabilities: &[&str],
    ) -> AbilityIR {
        serde_json::from_value(json!({
            "ability_id": "ab1",
            "key": "test:ab1",
            "event": event,
            "active_zone": active_zone,
            "coverage": coverage,
            "capability_dependencies": capabilities,
            "effects": []
        }))
        .expect("minimal AbilityIR")
    }

    fn make_record_and_program() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Synthetic Test Card",
            "faces": []
        }))
        .expect("minimal CardRecord");
        let program: CardProgram = serde_json::from_value(json!({
            "faces": [{
                "face_id": "front",
                "name": "Synthetic Test Card",
                "type_line": "Sorcery"
            }],
            "abilities": []
        }))
        .expect("minimal CardProgram");
        (record, program)
    }

    #[test]
    fn wave8m_spell_destination_ext() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("resolve", "stack", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);

        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);

        fn test_parse_destination(
            schema_version: u32,
            active_zone: &str,
            event: &str,
            is_spell_form: bool,
            destination: &str,
            template_id: &str,
        ) -> LoweringResult<SpellTerminalDestination> {
            if schema_version < 6 || !is_spell_form || active_zone != "stack" || event != "resolve" {
                return Err(err("invalid spell destination"));
            }
            match destination {
                "exile" if template_id.contains("terminal-spell-self-exile-v1") => {
                    Ok(SpellTerminalDestination::Exile)
                }
                "library" if template_id.contains("terminal-spell-self-shuffle-v1") => {
                    Ok(SpellTerminalDestination::LibraryShuffle)
                }
                "library" if template_id.contains("terminal-spell-self-bottom-v1") => {
                    Ok(SpellTerminalDestination::LibraryBottom)
                }
                _ => Err(err("unsupported spell terminal destination")),
            }
        }

        // Spell terminal destinations validate strictly and fail closed honestly
        assert!(
            validate_spell_destination_ext_w8(
                &ctx,
                "stack",
                "resolve",
                true,
                "exile",
                "terminal-spell-self-exile-v1",
                &test_parse_destination,
            )
            .unwrap_err()
            .message
            .contains("live_battlefield_source")
        );
        assert!(
            validate_spell_destination_ext_w8(
                &ctx,
                "stack",
                "resolve",
                true,
                "library",
                "terminal-spell-self-shuffle-v1",
                &test_parse_destination,
            )
            .unwrap_err()
            .message
            .contains("LibraryPosition::Shuffle")
        );
        assert!(
            validate_spell_destination_ext_w8(
                &ctx_v5,
                "stack",
                "resolve",
                true,
                "exile",
                "terminal-spell-self-exile-v1",
                &test_parse_destination,
            )
            .is_err()
        );
    }
}
