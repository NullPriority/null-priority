//! Battlefield activation submodule: `intrinsic_mana`.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

#[allow(unused_imports)]
use crate::game::artifacts::CardDefinitionExt as _;
#[allow(unused_imports)]
use std::collections::BTreeSet;

#[allow(unused_imports)]
use crate::actions::funding::{FundingGroup, FundingStep};
#[allow(unused_imports)]
use crate::actions::payment::{PaymentPlan, PaymentWindow, Price};
#[allow(unused_imports)]
use crate::actions::resources::{SpendContext, SpendScope};
#[allow(unused_imports)]
use crate::actions::{
    ActionOutcome, PaidCostReceipt, PriorityContext, TargetContext, choice_values, definition,
    live_player, reject,
};
#[allow(unused_imports)]
use crate::host::ActionsCastingHost;
#[allow(unused_imports)]
use crate::game::artifacts::action_targets::AffectedSpellController;
#[allow(unused_imports)]
use crate::game::artifacts::activation::{ActivationCost, ActivationSpec};
#[allow(unused_imports)]
use crate::game::artifacts::activation_requirements::{
    ActivationManaAdjustment, ActivationManaScaling, ActivationPriceOption, ActivationRequirements,
    ActivationUseLimit, AttachmentActivation, ManaAdjustmentDirection, PaidActivationPrice,
};
#[allow(unused_imports)]
use crate::game::artifacts::cost::{CostSlotId, PaidObjectCost};
#[allow(unused_imports)]
use crate::game::artifacts::entry::BasicLandType;
#[allow(unused_imports)]
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAbilityScope, ActivationAccess,
    ActivationCostModifier, ActivationResult, ActivationSubjectRelation,
    ActivationTargetCondition, ActivationTargetRelation, ActivationTiming, CardType, Catalog,
    CounterKind, Keyword, ManaBundle, ManaColor, ManaCost, ManaOutput,
};
#[allow(unused_imports)]
use crate::game::effects::static_permissions::{StaticManaSpendingMode, StaticPermissionSource};
#[allow(unused_imports)]
use crate::game::events::{
    CounterDirection, DepartureCause, DepartureDemand, EventKind, PaidCounterRemoval,
    PaidDepartureKind, ResolvedCounterLeg, ZoneProposal, counter_name,
};
#[allow(unused_imports)]
use crate::game::layers::{CharacteristicRead, MatchContext, ReadStage};
#[allow(unused_imports)]
use crate::game::scheduler::{ProgramRef, StackKind, StackObject, Step, turn};
#[allow(unused_imports)]
use crate::game::state::{
    AttachmentTarget, Card, ManaSourceLot, ObjectRef, Player, PlayerCounterName,
    ReversibleManaStamp, SeatId, SpentManaPortion, State, Zone,
};
#[allow(unused_imports)]
use crate::game::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, ManaModeId, Offer, Selection,
};
#[allow(unused_imports)]
use super::*;

pub const OUTPUT_SLOT: &str = "mana_output";
pub(crate) const PRICE_SLOT: &str = "price_option";
pub const CREW_SLOT: &str = "crew_tap";
pub const SADDLE_SLOT: &str = "saddle_tap";
const INTRINSIC_MANA_INFIX: &str = ":static:front:intrinsic-mana-";
pub const CANONICAL_BASIC_LAND_TYPES: [BasicLandType; 5] = [
    BasicLandType::Plains,
    BasicLandType::Island,
    BasicLandType::Swamp,
    BasicLandType::Mountain,
    BasicLandType::Forest,
];

pub fn basic_land_mana_color(basic: BasicLandType) -> ManaColor {
    match basic {
        BasicLandType::Plains => ManaColor::White,
        BasicLandType::Island => ManaColor::Blue,
        BasicLandType::Swamp => ManaColor::Black,
        BasicLandType::Mountain => ManaColor::Red,
        BasicLandType::Forest => ManaColor::Green,
    }
}

pub fn basic_land_mana_bundle(basic: BasicLandType) -> ManaBundle {
    let mut bundle = [0u32; 6];
    bundle[basic_land_mana_color(basic).index()] = 1;
    bundle
}

pub fn intrinsic_mana_ability_id(card_id: &str, basic: BasicLandType) -> String {
    format!("{card_id}{INTRINSIC_MANA_INFIX}{}", basic.as_str())
}

pub fn parse_intrinsic_mana_ability_id(
    card_id: &str,
    ability_id: &str,
) -> Option<BasicLandType> {
    let rest = ability_id.strip_prefix(card_id)?;
    let subtype = rest.strip_prefix(INTRINSIC_MANA_INFIX)?;
    BasicLandType::parse(subtype)
}

pub fn intrinsic_mana_spec(basic: BasicLandType) -> ActivationSpec {
    tap_mana_spec(ManaOutput::FixedBundle(basic_land_mana_bundle(basic)))
}

fn tap_mana_spec(output: ManaOutput) -> ActivationSpec {
    ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
        cost: ActivationCost {
            mana: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            tap_source: true,
            untap_source: false,
            sacrifice_source: false,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Mana(output),
        spend_restriction: None,
        requirements: ActivationRequirements::default(),
    }
}

fn matches_intrinsic_mana_ability(
    ability: &AbilityDefinition,
    card_id: &str,
    basic: BasicLandType,
) -> bool {
    if ability.id == intrinsic_mana_ability_id(card_id, basic) {
        return true;
    }
    let bundle = basic_land_mana_bundle(basic);
    ability.targets.is_empty()
        && ability.instructions.is_empty()
        && ability.costs.is_none()
        && ability.modes.is_empty()
        && ability.target_groups.is_empty()
        && matches!(
            &ability.kind,
            AbilityKind::Activated { activation }
                if activation.access == ActivationAccess::BattlefieldController
                    && activation.timing == ActivationTiming::Priority
                    && activation.cost.tap_source
                    && !activation.cost.sacrifice_source
                    && !activation.cost.exile_source
                    && !activation.cost.discard_source
                    && !activation.cost.costs_mana()
                    && !activation.cost.has_non_mana_payment()
                    && activation.requirements.is_empty()
                    && activation.spend_restriction.is_none()
                    && activation.result
                        == ActivationResult::Mana(ManaOutput::FixedBundle(bundle))
        )
}

const ATTACHED_MANA_SUFFIX: &str = ":static:front:granted-tap-mana";
const TEMP_MANA_ANY_SUFFIX: &str = ":temporary-land-mana:tap-any";
const TEMP_MANA_BLACK_SUFFIX: &str = ":temporary-land-mana:sacrifice-black";

fn temporary_land_mana_abilities(host: &dyn ActionsCastingHost,
    frame: &CharacteristicRead<'_>,
    card: &Card,
) -> Result<Vec<AbilityDefinition>, Error> {
    use crate::game::artifacts::continuous::{GrantedAbility, TemporaryLandMana};
    let active = host.active_granted_abilities(frame, card.reference())?;
    let mut abilities = Vec::new();
    for (grant, suffix, output) in [
        (TemporaryLandMana::TapAnyColor, TEMP_MANA_ANY_SUFFIX,
            ManaOutput::OneFrom(crate::game::artifacts::activation::ManaColorDomain::FixedColors(
                ManaColor::ALL[..5].to_vec(),
            ))),
        (TemporaryLandMana::SacrificeBlack, TEMP_MANA_BLACK_SUFFIX,
            ManaOutput::FixedBundle([0, 0, 1, 0, 0, 0])),
    ] {
        if !active.contains(&GrantedAbility::TemporaryLandMana { grant }) {
            continue;
        }
        let id = format!("{}{suffix}", card.definition);
        if definition(frame.catalog(), card)?.all_face_abilities().any(|ability| ability.id == id) {
            return Err(Error::new(ErrorCode::InvalidArtifact, "reserved temporary mana ability identity"));
        }
        let mut activation = tap_mana_spec(output);
        activation.cost.sacrifice_source = grant == TemporaryLandMana::SacrificeBlack;
        activation.cost.tap_source = !activation.cost.sacrifice_source;
        abilities.push(AbilityDefinition {
            id, kind: AbilityKind::Activated { activation }, targets: Vec::new(),
            instructions: Vec::new(), costs: None, modes: Vec::new(), mode_count: None,
            min_modes: None, max_modes: None, allow_repeat_modes: false, target_groups: Vec::new(),
        });
    }
    Ok(abilities)
}

pub fn is_temporary_black_mana_ability(card: &Card, ability_id: &str) -> bool {
    ability_id.strip_prefix(card.definition.as_str()) == Some(TEMP_MANA_BLACK_SUFFIX)
}

fn replacement_mana_ability(host: &dyn ActionsCastingHost,
    frame: &CharacteristicRead<'_>,
    card: &Card,
) -> Result<Option<AbilityDefinition>, Error> {
    use crate::game::artifacts::continuous::GrantedAbility;
    use crate::game::artifacts::activation::ManaColorDomain;
    if card.attachments.is_empty() { return Ok(None); }
    let Some(facts) = frame.current(card.reference())? else { return Ok(None) };
    let grants = host.active_granted_abilities(frame, card.reference())?;
    let mut activation = if facts.has_type(CardType::Land)
        && grants.contains(&GrantedAbility::ColorlessLandManaTap)
    {
        tap_mana_spec(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))
    } else if facts.has_type(CardType::Artifact)
        && facts.subtypes.iter().any(|s| s.eq_ignore_ascii_case("treasure"))
        && grants.contains(&GrantedAbility::TreasureManaTap)
    {
        tap_mana_spec(ManaOutput::OneFrom(ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec())))
    } else {
        return Ok(None);
    };
    activation.cost.sacrifice_source = matches!(activation.result, ActivationResult::Mana(ManaOutput::OneFrom(_)));
    let id = format!("{}{ATTACHED_MANA_SUFFIX}", card.definition);
    if definition(frame.catalog(), card)?.all_face_abilities().any(|ab| ab.id == id) {
        return Err(Error::new(ErrorCode::InvalidArtifact, "reserved grant identifier in printed program"));
    }
    Ok(Some(AbilityDefinition {
        id, kind: AbilityKind::Activated { activation }, targets: vec![], instructions: vec![],
        costs: None, modes: vec![], mode_count: None, min_modes: None, max_modes: None,
        allow_repeat_modes: false, target_groups: vec![],
    }))
}

/// CR 305.6: Synthesize `{T}: Add {C}` intrinsic mana abilities for a schema-v6
/// battlefield permanent that currently has the Land card type and one or more
/// basic land subtypes (including those gained via `AttachedFormChange::AddBasicLandTypes`
/// from *Stormtide Leviathan*, *Dryad of the Ilysian Grove*, *Prismatic Omen*,
/// *Nylea's Presence*, *Ashaya*, *Swampbenders*, *Khod*, etc.), omitting any
/// basic land type already covered by an active printed intrinsic mana ability
/// and failing closed when the permanent has lost all abilities (Layer 6).
#[allow(dead_code)]
pub fn synthesized_intrinsic_mana_abilities(host: &dyn ActionsCastingHost,
    frame: &CharacteristicRead<'_>,
    card: &Card,
) -> Result<Vec<AbilityDefinition>, Error> {
    if frame.catalog().schema_version() < 6
        || card.zone != Zone::Battlefield
        || card.phased_out
        || card.face_down
        || frame.state().synthetic_token_form(card.reference()).is_some()
    {
        return Ok(Vec::new());
    }
    let mut synthesized: Vec<_> = replacement_mana_ability(host, frame, card)?.into_iter().collect();
    synthesized.extend(temporary_land_mana_abilities(host, frame, card)?);
    let Some((owner, printed_programs)) =
        host.active_source_abilities_for_intrinsic_mana(frame, card.reference())?
    else {
        return Ok(synthesized);
    };
    let Some(facts) = frame.target_facts(card.reference())? else {
        return Ok(synthesized);
    };
    if !facts.has_type(CardType::Land) {
        return Ok(synthesized);
    }
    let mut present = [false; 5];
    for subtype in &facts.subtypes {
        if let Some(basic) = BasicLandType::parse(&subtype.to_ascii_lowercase()) {
            let slot = match basic {
                BasicLandType::Plains => 0,
                BasicLandType::Island => 1,
                BasicLandType::Swamp => 2,
                BasicLandType::Mountain => 3,
                BasicLandType::Forest => 4,
            };
            present[slot] = true;
        }
    }
    let card_id = owner.id.as_str();
    for (slot, &basic) in CANONICAL_BASIC_LAND_TYPES.iter().enumerate() {
        if !present[slot] {
            continue;
        }
        if printed_programs
            .iter()
            .any(|ability| matches_intrinsic_mana_ability(ability, card_id, basic))
        {
            continue;
        }
        synthesized.push(AbilityDefinition {
            id: intrinsic_mana_ability_id(card_id, basic),
            kind: AbilityKind::Activated {
                activation: intrinsic_mana_spec(basic),
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
    }
    Ok(synthesized)
}

pub fn synthesized_intrinsic_mana_ability(host: &dyn ActionsCastingHost,
    frame: &CharacteristicRead<'_>,
    card: &Card,
    ability_id: &str,
) -> Result<Option<AbilityDefinition>, Error> {
    if parse_intrinsic_mana_ability_id(card.definition.as_str(), ability_id).is_none()
        && !matches!(ability_id.strip_prefix(card.definition.as_str()),
            Some(ATTACHED_MANA_SUFFIX | TEMP_MANA_ANY_SUFFIX | TEMP_MANA_BLACK_SUFFIX))
    {
        return Ok(None);
    }
    Ok(synthesized_intrinsic_mana_abilities(host, frame, card)?
        .into_iter()
        .find(|ability| ability.id == ability_id))
}

