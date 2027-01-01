//! Follow the two exact live attachments behind an Aura-granted Equipment ability.

use super::forms::early_facts;
use crate::game::artifacts::{CardType, Catalog};
use crate::game::attachments::current_object_attachment;
use crate::game::state::{Card, ObjectRef, State};
use crate::game::wire::Error;

/// A loss of abilities after the Aura attached suppresses the Equipment's
/// granted ability. A later equipment attachment updates the resulting
/// continuous effect's timestamp without restoring a removed ability.
pub(super) fn bearer(
    state: &State,
    catalog: &Catalog,
    aura: &Card,
) -> Result<Option<(ObjectRef, u64)>, Error> {
    let Some(enchantment) = current_object_attachment(state, aura.reference())? else {
        return Ok(None);
    };
    let equipment = state.object(enchantment.recipient)?;
    let facts = early_facts(state, catalog, equipment)?;
    let grant_timestamp = enchantment.timestamp.unwrap_or(aura.timestamp);
    if !facts.has_type(CardType::Artifact)
        || !facts
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case("equipment"))
        || facts
            .ability_loss_at
            .is_some_and(|loss| loss > grant_timestamp)
    {
        return Ok(None);
    }
    Ok(
        current_object_attachment(state, equipment.reference())?.map(|link| {
            let timestamp = link
                .timestamp
                .unwrap_or(equipment.timestamp)
                .max(grant_timestamp);
            (link.recipient, timestamp)
        }),
    )
}
