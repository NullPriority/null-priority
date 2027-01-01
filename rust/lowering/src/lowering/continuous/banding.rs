//! Layer-six grants of bands with other legendary creatures.

use serde_json::{Map, Value};

use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::continuous::RecipientBinding;
use _np_rules_native::game::artifacts::{
    AbilityKind, CardType, ControllerRelation, ManaColor, ObjectPredicate,
};
use _np_rules_native::game::combat::BandQuality;
use _np_rules_native::game::state::Zone;

use super::common::{RecipientKind, has_exact_keys, require_capabilities};
use super::query::lower_receivers;

pub(super) fn lower_legendary_banding_grant(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Map<String, Value>,
    recipient_kind: RecipientKind,
) -> LoweringResult<AbilityKind> {
    let unsupported = || LoweringError::native("unsupported legendary banding grant scope");
    if ctx.schema_version < 6
        || ability.active_zone != "battlefield"
        || !matches!(recipient_kind, RecipientKind::Battlefield)
    {
        return Err(unsupported());
    }
    require_capabilities(
        ability,
        &[super::CAP_KEYWORD_GRANT, "combat.banding.with_legendary"],
    )?;
    let modifier = has_exact_keys(
        &handler["modifier"],
        &["add_abilities"],
        "legendary banding modifier",
    )?;
    if !matches!(modifier["add_abilities"].as_array().map(Vec::as_slice), Some([keyword])
        if keyword.as_str().is_some_and(|keyword| keyword.eq_ignore_ascii_case("bands with other legendary creatures")))
    {
        return Err(unsupported());
    }
    let (recipients, guard) = lower_receivers(
        ctx,
        &handler["condition"],
        recipient_kind,
        false,
        false,
        false,
    )?;
    let RecipientBinding::Battlefield { predicate } = &recipients else {
        return Err(unsupported());
    };
    if guard.is_some()
        || !matches!(predicate.colors_all.as_slice(), [color] if *color != ManaColor::Colorless)
        || predicate
            != &(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                colors_all: predicate.colors_all.clone(),
                legendary: Some(true),
                ..ObjectPredicate::default()
            })
    {
        return Err(unsupported());
    }
    Ok(AbilityKind::BandsWithOther {
        recipients,
        quality: BandQuality::Legendary,
    })
}
