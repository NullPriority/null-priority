//! Pure object helpers: packed activation uses and commander permission checks.

use np_card_program::artifacts::{AbilityKind, CardDefinition, CommanderPairingKind, CommanderPermission};

use crate::core::StateError;

pub use np_game_types::object::LibraryPosition;

// Backwards-compatible packed `(turn, count)` encoding inside `Card.activation_uses: BTreeMap<AbilityId, u64>`.
// Single-use entries (`count == 1`) store bare `turn` (byte-for-byte identical to legacy snapshots).
// Multi-use entries (`count >= 2`) set bit 63, store `count` in bits 48..62, and `turn` in bits 0..47.
// Exhaust-once entries (CR 702.177) use `PACKED_EXHAUST_USED` (`u64::MAX`, reserved sentinel).
pub const PACKED_ACTIVATION_USE_TAG: u64 = 1u64 << 63;
pub const PACKED_ACTIVATION_COUNT_SHIFT: u32 = 48;
pub const PACKED_ACTIVATION_COUNT_MASK: u64 = 0x7FFF;
pub const PACKED_ACTIVATION_TURN_MASK: u64 = (1u64 << 48) - 1;

/// Sentinel value stored in `Card.activation_uses` for an `ExhaustOnce` ability
/// that has been activated on this permanent incarnation (CR 702.177).
pub const PACKED_EXHAUST_USED: u64 = u64::MAX;

pub fn encode_activation_use(turn: u64, count: u32) -> Result<u64, StateError> {
    if turn == 0 || turn > PACKED_ACTIVATION_TURN_MASK || count == 0 {
        return Err(StateError::Limit("activation use turn"));
    }
    if count == 1 {
        return Ok(turn);
    }
    if u64::from(count) > PACKED_ACTIVATION_COUNT_MASK {
        return Err(StateError::Limit("activation use count"));
    }
    let encoded =
        PACKED_ACTIVATION_USE_TAG | (u64::from(count) << PACKED_ACTIVATION_COUNT_SHIFT) | turn;
    if encoded == PACKED_EXHAUST_USED {
        return Err(StateError::Limit("activation use count"));
    }
    Ok(encoded)
}

pub fn decode_activation_use(encoded: u64) -> Option<(u64, u32)> {
    if encoded == PACKED_EXHAUST_USED {
        return None;
    }
    if encoded & PACKED_ACTIVATION_USE_TAG == 0 {
        (encoded > 0 && encoded <= PACKED_ACTIVATION_TURN_MASK).then_some((encoded, 1))
    } else {
        let turn = encoded & PACKED_ACTIVATION_TURN_MASK;
        let count =
            ((encoded >> PACKED_ACTIVATION_COUNT_SHIFT) & PACKED_ACTIVATION_COUNT_MASK) as u32;
        (turn > 0 && count >= 2).then_some((turn, count))
    }
}

pub fn card_commander_permissions(
    card: &CardDefinition,
) -> impl Iterator<Item = &CommanderPermission> {
    card.abilities.iter().filter_map(|ability| match &ability.kind {
        AbilityKind::CommanderPermission { permission } => Some(permission),
        _ => None,
    })
}

pub fn has_may_be_commander(card: &CardDefinition) -> bool {
    card_commander_permissions(card)
        .any(|permission| *permission == CommanderPermission::MayBeCommander)
}

pub fn commander_permission_valid(permission: &CommanderPermission, card: &CardDefinition) -> bool {
    card.legendary
        && !card.token
        && match permission {
            CommanderPermission::MayBeCommander => true,
            CommanderPermission::Pairing {
                pairing,
                partner_name,
            } => match (pairing, partner_name) {
                (CommanderPairingKind::PartnerWith, Some(name)) => !name.trim().is_empty(),
                _ => partner_name.is_none(),
            },
        }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn activation_use_packing_roundtrips_and_distinguishes_exhaust_sentinel() {
        assert_eq!(encode_activation_use(5, 1).unwrap(), 5);
        assert_eq!(decode_activation_use(5), Some((5, 1)));

        let multi = encode_activation_use(12, 3).unwrap();
        assert_ne!(multi, PACKED_EXHAUST_USED);
        assert_eq!(decode_activation_use(multi), Some((12, 3)));

        assert_eq!(decode_activation_use(PACKED_EXHAUST_USED), None);
        assert_eq!(decode_activation_use(0), None);
        assert!(encode_activation_use(0, 1).is_err());
        assert!(encode_activation_use(1, 0).is_err());
    }
}
