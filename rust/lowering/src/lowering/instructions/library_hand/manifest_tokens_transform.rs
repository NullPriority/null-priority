//! `manifest_card` residual classifier (CR 701.34 / CR 701.58).

use serde_json::{Map, Value};

use crate::lowering::context::str_field;

/// Structured classification of a `manifest_card` JSON instruction outside the
/// closed `Operation::ManifestTop` contract (`mode: "top"`, `player: "$controller"`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum ManifestCardResidual {
    /// Already expressible on `Operation::ManifestTop`.
    PlainTop,
    /// CR 701.58 manifest dread (`mode: "dread"`, 28 occ).
    ManifestDread,
    /// `mode: "death_counter_count"` with `count: "$context.death_counter_total"` (1 occ).
    DeathCounterCount,
    /// `mode: "shuffled_exile_pile"` (1 occ).
    ShuffledExilePile,
    /// `mode: "top_two"` (1 occ).
    TopTwo,
    /// `mode: "hand"` (1 occ).
    FromHand,
    /// Rider `manifest_result_counters` (5 occ).
    WithResultCounters,
    /// Rider `manifest_attachment_version` (4 occ).
    WithAttachmentRider,
    /// Rider `manifest_aura_version` (3 occ).
    WithAuraRider,
    /// Unknown or malformed shape.
    Unsupported,
}

/// Classify a `manifest_card` instruction map strictly.
pub(crate) fn classify_manifest_card_residual(map: &Map<String, Value>) -> ManifestCardResidual {
    if map.contains_key("manifest_attachment_version") {
        return ManifestCardResidual::WithAttachmentRider;
    }
    if map.contains_key("manifest_aura_version") {
        return ManifestCardResidual::WithAuraRider;
    }
    if map.contains_key("manifest_result_counters") {
        return ManifestCardResidual::WithResultCounters;
    }
    match str_field(map, "mode") {
        Some("top") => {
            if map.len() == 3
                && str_field(map, "op") == Some("manifest_card")
                && str_field(map, "player") == Some("$controller")
            {
                ManifestCardResidual::PlainTop
            } else {
                ManifestCardResidual::Unsupported
            }
        }
        Some("dread") => ManifestCardResidual::ManifestDread,
        Some("death_counter_count") => ManifestCardResidual::DeathCounterCount,
        Some("shuffled_exile_pile") => ManifestCardResidual::ShuffledExilePile,
        Some("top_two") => ManifestCardResidual::TopTwo,
        Some("hand") => ManifestCardResidual::FromHand,
        _ => ManifestCardResidual::Unsupported,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::transform_layouts::meld::is_meld_result_needing_catalog_admission;
    use serde_json::json;

    #[test]
    fn manifest_residual_and_meld_gate_classify_strictly() {
        assert_eq!(
            classify_manifest_card_residual(
                json!({ "op": "manifest_card", "mode": "top", "player": "$controller" })
                    .as_object()
                    .unwrap()
            ),
            ManifestCardResidual::PlainTop
        );
        assert_eq!(
            classify_manifest_card_residual(
                json!({ "op": "manifest_card", "mode": "dread", "player": "$controller" })
                    .as_object()
                    .unwrap()
            ),
            ManifestCardResidual::ManifestDread
        );
        assert_eq!(
            classify_manifest_card_residual(
                json!({ "op": "manifest_card", "mode": "top", "player": "$target.0" })
                    .as_object()
                    .unwrap()
            ),
            ManifestCardResidual::Unsupported
        );
        assert_eq!(
            classify_manifest_card_residual(
                json!({ "op": "manifest_card", "mode": "top", "player": "$controller", "manifest_result_counters": {} })
                    .as_object()
                    .unwrap()
            ),
            ManifestCardResidual::WithResultCounters
        );

        assert!(is_meld_result_needing_catalog_admission("meld", false, ""));
        assert!(!is_meld_result_needing_catalog_admission("meld", true, ""));
        assert!(!is_meld_result_needing_catalog_admission(
            "meld", false, "{2}{W}"
        ));
        assert!(!is_meld_result_needing_catalog_admission(
            "normal", false, ""
        ));
    }
}
