//! Closed activation prerequisites and authenticated counter payment data.

use super::quantity::{PublicCondition, QueryQuantity};
use super::{CounterKind, ManaCost};
use np_game_types::error::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationRequirements {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub condition: Option<PublicCondition>,
    /// Completed source power is checked only when proposing a stack activation.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub minimum_source_power: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_counter: Option<SourceCounterCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub limit: Option<ActivationUseLimit>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub extra_limits: Vec<ActivationUseLimit>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub price_options: Vec<ActivationPriceOption>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attachment: Option<AttachmentActivation>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_life_gain: Option<ManaLifeGain>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_aftermath: Option<ManaAftermath>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_self_damage: Option<u32>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub skip_actor_untap: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub class_level_equals: Option<u8>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub local_mana_adjustment: Option<ActivationManaAdjustment>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub forecast: bool,
    /// Printed Boast, distinct from another once-per-turn attack-gated ability.
    #[serde(default, skip_serializing_if = "is_false")]
    pub boast: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub saddle_threshold: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_payment: Option<ActivationSourcePayment>,
    /// Generic portion payable by tapping controlled creatures and artifacts.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub waterbend: Option<u16>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub pay_mana_of_source_chosen_color: bool,
}

/// Ordered effects that happen after the mana has been produced.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaAftermath {
    /// The source is exerted as a paid part of its mana activation.
    ExertSource,
    PlaceCounter(CounterKind),
    SacrificeWhenCounterEmpty(CounterKind),
    EachPlayerLosesOneLife,
}

impl ManaAftermath {
    pub fn matches_output(self, output: &super::activation::ManaOutput) -> bool {
        use super::ManaColor;
        use super::activation::{ManaColorDomain, ManaOutput};
        let any_color = matches!(output, ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
            if colors.as_slice() == &ManaColor::ALL[..5]);
        match self {
            Self::ExertSource => matches!(output, ManaOutput::FixedBundle([0, 0, 0, 2, 0, 0])),
            Self::PlaceCounter(CounterKind::Nest | CounterKind::Pressure)
            | Self::SacrificeWhenCounterEmpty(CounterKind::Mining)
            | Self::EachPlayerLosesOneLife => any_color,
            Self::PlaceCounter(CounterKind::Stash | CounterKind::Charge) => {
                matches!(output, ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0]))
            }
            Self::PlaceCounter(CounterKind::Point) => {
                matches!(output, ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))
            }
            Self::SacrificeWhenCounterEmpty(CounterKind::Depletion) => matches!(
                output, ManaOutput::FixedBundle(bundle)
                    if bundle[5] == 0 && bundle.iter().filter(|n| **n == 2).count() == 1
                        && bundle.iter().all(|n| matches!(n, 0 | 2))
            ),
            _ => false,
        }
    }
}

/// Tap-mana life gains with a closed amount, condition and output pairing.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaLifeGain {
    One,
    Two,
    TwoAfterSourceSacrifice,
    AnotherMutant,
    NissaPlaneswalker,
}

impl ManaLifeGain {
    pub fn matches_output(self, output: &super::activation::ManaOutput) -> bool {
        use super::ManaColor;
        use super::activation::{ManaColorDomain, ManaOutput};
        match (self, output) {
            (Self::One, ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))
            | (Self::Two, ManaOutput::FixedBundle([0, 0, 0, 0, 2, 0]))
            | (Self::AnotherMutant, ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0])) => true,
            (
                Self::TwoAfterSourceSacrifice,
                ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)),
            ) => colors.as_slice() == [ManaColor::Red, ManaColor::Green],
            (
                Self::NissaPlaneswalker,
                ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)),
            ) => colors.as_slice() == [ManaColor::Blue, ManaColor::Green],
            _ => false,
        }
    }
}

/// Additional mandatory price of an ordinary battlefield stack activation.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ActivationSourcePayment {
    ReturnToOwnerHand,
    Exert,
    /// Place exactly one -1/-1 counter on this source as an activation cost.
    PlaceMinusOneMinusOne,
    DiscardHand,
    MillOne,
    HalfLifeUp,
    CommanderIdentityLife,
}

impl ActivationSourcePayment {
    pub fn half_life_up(life: i32) -> u32 {
        life.max(0).unsigned_abs().div_ceil(2)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaAdjustmentDirection {
    Reduce,
    Increase,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ActivationManaScaling {
    PublicCondition { condition: PublicCondition },
    QueryQuantity { quantity: QueryQuantity },
    SourceCounter { counter: CounterKind },
    DistinctBasicLandTypes,
    DistinctPublicNames,
    MaxCreaturePower,
    ControllerModifiedCreatures,
    ControllerRadCounters,
    TargetCreaturePower,
    TargetCreaturePowerAtMost { maximum: i32 },
    AnyOpponentNonbasicLandThreshold { minimum: u16 },
}

impl ActivationManaScaling {
    pub fn is_target_creature_power(&self) -> bool {
        matches!(
            self,
            Self::TargetCreaturePower | Self::TargetCreaturePowerAtMost { .. }
        )
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationManaAdjustment {
    pub direction: ManaAdjustmentDirection,
    pub mana: ManaCost,
    pub scaling: ActivationManaScaling,
}

impl ActivationManaAdjustment {
    pub fn validate(&self) -> Result<(), Error> {
        if self.mana.generic == 0 && self.mana.colored == [0; 6] {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Activation mana adjustment must modify at least one mana",
            ));
        }
        match &self.scaling {
            ActivationManaScaling::PublicCondition { condition } => condition.validate()?,
            ActivationManaScaling::QueryQuantity { quantity } => quantity.validate()?,
            ActivationManaScaling::TargetCreaturePower
            | ActivationManaScaling::TargetCreaturePowerAtMost { .. } => {
                if self.direction != ManaAdjustmentDirection::Reduce
                    || self.mana.generic != 1
                    || self.mana.colored != [0; 6]
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "target power adjusts only generic mana by the declared unit reduction",
                    ));
                }
            }
            ActivationManaScaling::AnyOpponentNonbasicLandThreshold { minimum } => {
                if *minimum == 0
                    || self.direction != ManaAdjustmentDirection::Reduce
                    || self.mana.colored != [0; 6]
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "nonbasic land threshold requires a positive count and generic-only reduction",
                    ));
                }
            }
            ActivationManaScaling::SourceCounter { .. }
            | ActivationManaScaling::DistinctBasicLandTypes
            | ActivationManaScaling::DistinctPublicNames
            | ActivationManaScaling::MaxCreaturePower
            | ActivationManaScaling::ControllerModifiedCreatures
            | ActivationManaScaling::ControllerRadCounters => {}
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ActivationUseLimit {
    OncePerTurn,
    TwicePerTurn,
    YourTurnOnly,
    CombatOnly,
    SorceryTiming,
    YourTurnBeforeAttackers,
    YourUpkeepOnly,
    ExhaustOnce,
    OncePerObject,
    PowerUpOnce,
}

/// Maximum damage admitted for `mana_self_damage`, matching runtime i32 bounds.
const MAX_MANA_SELF_DAMAGE: u32 = i32::MAX as u32;

/// Canonical alias matching activation-limit naming in runtime and lowering code.
pub type ActivationLimit = ActivationUseLimit;

impl ActivationUseLimit {
    pub const ALL: [Self; 10] = [
        Self::OncePerTurn,
        Self::TwicePerTurn,
        Self::YourTurnOnly,
        Self::CombatOnly,
        Self::SorceryTiming,
        Self::YourTurnBeforeAttackers,
        Self::YourUpkeepOnly,
        Self::ExhaustOnce,
        Self::OncePerObject,
        Self::PowerUpOnce,
    ];

    pub const fn max_per_turn(self) -> Option<u32> {
        match self {
            Self::OncePerTurn => Some(1),
            Self::TwicePerTurn => Some(2),
            Self::YourTurnOnly
            | Self::CombatOnly
            | Self::SorceryTiming
            | Self::YourTurnBeforeAttackers
            | Self::YourUpkeepOnly
            | Self::ExhaustOnce
            | Self::OncePerObject
            | Self::PowerUpOnce => None,
        }
    }

    pub const fn is_usage_cap(self) -> bool {
        matches!(self, Self::OncePerTurn | Self::TwicePerTurn)
    }

    pub const fn restricts_timing(self) -> bool {
        matches!(
            self,
            Self::YourTurnOnly
                | Self::CombatOnly
                | Self::SorceryTiming
                | Self::YourTurnBeforeAttackers
                | Self::YourUpkeepOnly
        )
    }

    pub const fn is_compatible_with(self, other: Self) -> bool {
        if self as u8 == other as u8 {
            return false;
        }
        if self.is_usage_cap() && other.is_usage_cap() {
            return false;
        }
        !matches!(
            (self, other),
            (Self::CombatOnly, Self::SorceryTiming)
                | (Self::SorceryTiming, Self::CombatOnly)
                | (Self::YourUpkeepOnly, Self::CombatOnly)
                | (Self::CombatOnly, Self::YourUpkeepOnly)
                | (Self::YourUpkeepOnly, Self::SorceryTiming)
                | (Self::SorceryTiming, Self::YourUpkeepOnly)
        )
    }

    /// Note: for `ExhaustOnce`, `OncePerObject`, and `PowerUpOnce`, `uses_this_turn` alone does
    /// not reflect `Card::PACKED_EXHAUST_USED` (per-object exhaust persists across
    /// turns). Callers must also gate via `state.activation_exhausted`.
    pub const fn permits(
        self,
        uses_this_turn: u32,
        your_turn: bool,
        in_combat: bool,
        sorcery_timing: bool,
    ) -> bool {
        match self {
            Self::OncePerTurn | Self::ExhaustOnce | Self::OncePerObject | Self::PowerUpOnce => {
                uses_this_turn == 0
            }
            Self::TwicePerTurn => uses_this_turn < 2,
            Self::YourTurnOnly => your_turn,
            Self::CombatOnly => in_combat,
            Self::SorceryTiming => sorcery_timing,
            Self::YourTurnBeforeAttackers => your_turn && !in_combat,
            Self::YourUpkeepOnly => your_turn && !in_combat && !sorcery_timing,
        }
    }

    pub const fn requires_v6(self) -> bool {
        true
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::OncePerTurn => "once_per_turn",
            Self::TwicePerTurn => "twice_per_turn",
            Self::YourTurnOnly => "your_turn_only",
            Self::CombatOnly => "combat_only",
            Self::SorceryTiming => "sorcery_timing",
            Self::YourTurnBeforeAttackers => "your_turn_before_attackers",
            Self::YourUpkeepOnly => "your_upkeep_only",
            Self::ExhaustOnce => "exhaust_once",
            Self::OncePerObject => "once_per_object",
            Self::PowerUpOnce => "power_up_once",
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachmentActivation {
    Equip,
    ReconfigureAttach,
    ReconfigureUnattach,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(transparent)]
pub struct PriceOptionId(pub u16);

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationPriceOption {
    pub id: PriceOptionId,
    pub mana: ManaCost,
    pub life: u32,
    pub snow: u16,
}

fn is_false(value: &bool) -> bool {
    !*value
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceCounterCost {
    pub counter: CounterKind,
    pub amount: u32,
    #[serde(default, skip_serializing_if = "is_false")]
    pub any_kind: bool,
}

impl ActivationRequirements {
    /// Activation legality is evaluated outside the characteristic layers.
    /// Reuse the serialized threshold without admitting completed reads in
    /// continuous conditions, static mana multipliers or nested conditions.
    pub fn activation_flyer_query(condition: &PublicCondition) -> Option<&QueryQuantity> {
        use super::quantity::{ConditionSubject, QueryDomain, QueryReduction};
        use super::{CardType, ControllerRelation, Keyword, ObjectPredicate};
        use np_game_types::object::Zone;
        let PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity,
            minimum: 1,
        } = condition
        else {
            return None;
        };
        if quantity.domain != QueryDomain::Battlefield
            || quantity.reduction != QueryReduction::Count
            || !matches!(
                quantity.predicate.controller,
                ControllerRelation::Opponent | ControllerRelation::ContextController
            )
            || quantity.predicate
                != (ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: quantity.predicate.controller,
                    types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::Flying],
                    ..ObjectPredicate::default()
                })
        {
            return None;
        }
        Some(quantity)
    }

    pub fn is_empty(&self) -> bool {
        self.condition.is_none() && self.source_counter.is_none() && !self.requires_v6()
    }

    pub fn requires_v6(&self) -> bool {
        self.boast
            || self.minimum_source_power.is_some()
            || self.limit.is_some()
            || !self.extra_limits.is_empty()
            || !self.price_options.is_empty()
            || self.attachment.is_some()
            || self.mana_self_damage.is_some()
            || self.mana_life_gain.is_some()
            || self.mana_aftermath.is_some()
            || self.skip_actor_untap
            || self.class_level_equals.is_some()
            || self.local_mana_adjustment.is_some()
            || self.forecast
            || self.saddle_threshold.is_some()
            || self.source_payment.is_some()
            || self.waterbend.is_some()
            || self.pay_mana_of_source_chosen_color
            || self
                .condition
                .as_ref()
                .and_then(Self::activation_flyer_query)
                .is_some()
            || self
                .condition
                .as_ref()
                .is_some_and(PublicCondition::requires_v6)
    }

    /// Iterate over all declared activation limits (`limit` followed by `extra_limits`).
    pub fn all_limits(&self) -> impl Iterator<Item = ActivationUseLimit> + '_ {
        self.limit.iter().chain(self.extra_limits.iter()).copied()
    }

    pub fn has_limits(&self) -> bool {
        self.limit.is_some() || !self.extra_limits.is_empty()
    }

    pub fn usage_cap(&self) -> Option<u32> {
        self.all_limits().find_map(ActivationUseLimit::max_per_turn)
    }

    pub fn requires_your_turn(&self) -> bool {
        self.all_limits()
            .any(|limit| limit == ActivationUseLimit::YourTurnOnly)
    }

    pub fn requires_combat(&self) -> bool {
        self.all_limits()
            .any(|limit| limit == ActivationUseLimit::CombatOnly)
    }

    pub fn requires_sorcery_timing(&self) -> bool {
        self.all_limits()
            .any(|limit| limit == ActivationUseLimit::SorceryTiming)
    }

    pub fn limits_permit(
        &self,
        uses_this_turn: u32,
        your_turn: bool,
        in_combat: bool,
        sorcery_timing: bool,
    ) -> bool {
        self.all_limits()
            .all(|limit| limit.permits(uses_this_turn, your_turn, in_combat, sorcery_timing))
    }

    /// True when the sole requirement is a positive `mana_self_damage` amount.
    pub fn has_only_mana_self_damage(&self) -> bool {
        self.mana_self_damage
            .is_some_and(|amount| amount > 0 && amount <= MAX_MANA_SELF_DAMAGE)
            && self.condition.is_none()
            && self.minimum_source_power.is_none()
            && self.source_counter.is_none()
            && !self.has_limits()
            && self.price_options.is_empty()
            && !self.skip_actor_untap
            && self.attachment.is_none()
            && self.class_level_equals.is_none()
            && self.local_mana_adjustment.is_none()
            && !self.forecast
            && self.saddle_threshold.is_none()
            && self.source_payment.is_none()
            && self.waterbend.is_none()
    }

    /// True when the sole requirement is `skip_actor_untap: true`.
    pub fn has_only_skip_actor_untap(&self) -> bool {
        self.skip_actor_untap
            && self.mana_self_damage.is_none()
            && self.condition.is_none()
            && self.minimum_source_power.is_none()
            && self.source_counter.is_none()
            && !self.has_limits()
            && self.price_options.is_empty()
            && self.attachment.is_none()
            && self.class_level_equals.is_none()
            && self.local_mana_adjustment.is_none()
            && !self.forecast
            && self.saddle_threshold.is_none()
            && self.source_payment.is_none()
            && self.waterbend.is_none()
    }

    pub fn validate_source_counter(&self) -> Result<(), Error> {
        if self.source_counter.is_some_and(|cost| cost.amount == 0) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Source counter cost amount must be positive",
            ));
        }
        Ok(())
    }

    pub fn validate_mana_self_damage(&self) -> Result<(), Error> {
        if let Some(amount) = self.mana_self_damage {
            if amount == 0 {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "Invalid source counter, mana result or alternate price ordinal",
                ));
            }
            if amount > MAX_MANA_SELF_DAMAGE {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "Mana self-damage amount exceeds i32 range",
                ));
            }
        }
        Ok(())
    }

    pub fn validate_limits(&self) -> Result<(), Error> {
        let mut seen: Vec<ActivationUseLimit> = Vec::new();
        for limit in self.all_limits() {
            if seen.contains(&limit) {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "Duplicate activation limit",
                ));
            }
            if let Some(&prior) = seen.iter().find(|&&prev| !prev.is_compatible_with(limit)) {
                let message = if prior.is_usage_cap() && limit.is_usage_cap() {
                    "Contradictory activation usage caps"
                } else {
                    "Contradictory activation timing limits"
                };
                return Err(Error::new(ErrorCode::InvalidArtifact, message));
            }
            seen.push(limit);
        }
        Ok(())
    }

    pub fn validate_price_options(&self) -> Result<(), Error> {
        if self
            .price_options
            .iter()
            .enumerate()
            .any(|(ordinal, option)| ordinal != usize::from(option.id.0))
            || self.price_options.iter().any(|option| {
                option.mana.colored == [0; 6]
                    && option.mana.generic == 0
                    && option.life == 0
                    && option.snow == 0
            })
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Invalid source counter, mana result or alternate price ordinal",
            ));
        }
        for (index, left) in self.price_options.iter().enumerate() {
            if self.price_options[index + 1..].iter().any(|right| {
                left.mana == right.mana && left.life == right.life && left.snow == right.snow
            }) {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "Duplicate activation price option",
                ));
            }
        }
        Ok(())
    }

    pub fn validate_attachment(&self) -> Result<(), Error> {
        if self.attachment.is_some() && self.mana_self_damage.is_some() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Attachment activation cannot deal mana self-damage",
            ));
        }
        if matches!(
            self.attachment,
            Some(
                AttachmentActivation::ReconfigureAttach | AttachmentActivation::ReconfigureUnattach
            )
        ) && (!self.price_options.is_empty() || self.source_counter.is_some())
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Reconfigure activation does not accept alternate prices or source counter costs",
            ));
        }
        Ok(())
    }

    pub fn validate(&self) -> Result<(), Error> {
        if let Some(condition) = &self.condition {
            if let Some(query) = Self::activation_flyer_query(condition) {
                query.validate()?;
            } else {
                condition.validate()?;
            }
        }
        if let Some(minimum) = self.minimum_source_power
            && (!matches!(minimum, 3 | 4)
                || self
                    != &(Self {
                        minimum_source_power: Some(minimum),
                        ..Self::default()
                    }))
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Source power requires one isolated activation threshold",
            ));
        }
        if self.mana_life_gain.is_some()
            && self
                != &(Self {
                    mana_life_gain: self.mana_life_gain,
                    ..Self::default()
                })
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "mana life gain cannot combine with other riders",
            ));
        }
        if let Some(rider) = self.mana_aftermath {
            let source_counter = match rider {
                ManaAftermath::SacrificeWhenCounterEmpty(
                    counter @ (CounterKind::Mining | CounterKind::Depletion),
                ) => Some(SourceCounterCost {
                    counter,
                    amount: 1,
                    any_kind: false,
                }),
                ManaAftermath::SacrificeWhenCounterEmpty(_) => {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "unsupported mana depletion counter",
                    ));
                }
                _ => None,
            };
            if self
                != &(Self {
                    mana_aftermath: Some(rider),
                    source_counter,
                    ..Self::default()
                })
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "mana aftermath requires its isolated exact price",
                ));
            }
        }
        self.validate_source_counter()?;
        self.validate_mana_self_damage()?;
        self.validate_limits()?;
        self.validate_price_options()?;
        self.validate_attachment()?;
        if self.class_level_equals == Some(0) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Class level requirement must be positive",
            ));
        }
        if self.saddle_threshold == Some(0) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Saddle threshold must be positive",
            ));
        }
        if let Some(adjustment) = &self.local_mana_adjustment {
            adjustment.validate()?;
        }
        if self.forecast {
            let has_upkeep = self
                .all_limits()
                .any(|limit| limit == ActivationUseLimit::YourUpkeepOnly);
            let has_once = self
                .all_limits()
                .any(|limit| limit == ActivationUseLimit::OncePerTurn);
            if !has_upkeep || !has_once {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "Forecast activation requires your_upkeep_only and once_per_turn limits",
                ));
            }
        }
        // Catalog also validates the shared PublicCondition ingredients and
        // admits only the observed condition or source-cost profiles.
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn zero_mana() -> ManaCost {
        ManaCost {
            generic: 0,
            colored: [0; 6],
        }
    }

    #[test]
    fn activation_limits_validate_combine_and_round_trip() {
        for (limit, expected_cap, expected_timing, label) in [
            (
                ActivationUseLimit::OncePerTurn,
                Some(1),
                false,
                "once_per_turn",
            ),
            (
                ActivationUseLimit::TwicePerTurn,
                Some(2),
                false,
                "twice_per_turn",
            ),
            (
                ActivationUseLimit::YourTurnOnly,
                None,
                true,
                "your_turn_only",
            ),
            (ActivationUseLimit::CombatOnly, None, true, "combat_only"),
            (
                ActivationUseLimit::SorceryTiming,
                None,
                true,
                "sorcery_timing",
            ),
            (
                ActivationUseLimit::YourTurnBeforeAttackers,
                None,
                true,
                "your_turn_before_attackers",
            ),
            (
                ActivationUseLimit::YourUpkeepOnly,
                None,
                true,
                "your_upkeep_only",
            ),
            (ActivationUseLimit::ExhaustOnce, None, false, "exhaust_once"),
            (
                ActivationUseLimit::OncePerObject,
                None,
                false,
                "once_per_object",
            ),
            (
                ActivationUseLimit::PowerUpOnce,
                None,
                false,
                "power_up_once",
            ),
        ] {
            assert_eq!(limit.max_per_turn(), expected_cap);
            assert_eq!(limit.restricts_timing(), expected_timing);
            assert_eq!(limit.as_str(), label);
            assert!(limit.requires_v6());
            let encoded = serde_json::to_string(&limit).expect("serialize limit");
            let decoded: ActivationLimit =
                serde_json::from_str(&encoded).expect("deserialize limit");
            assert_eq!(decoded, limit);
        }

        let combined = ActivationRequirements {
            limit: Some(ActivationUseLimit::OncePerTurn),
            extra_limits: vec![
                ActivationUseLimit::YourTurnOnly,
                ActivationUseLimit::CombatOnly,
            ],
            ..ActivationRequirements::default()
        };
        assert!(combined.validate().is_ok());
        assert!(combined.requires_v6());
        assert!(!combined.is_empty());
        assert!(combined.has_limits());
        assert_eq!(combined.usage_cap(), Some(1));
        assert!(combined.requires_your_turn());
        assert!(combined.requires_combat());
        assert!(!combined.requires_sorcery_timing());
        assert!(combined.limits_permit(0, true, true, false));
        assert!(!combined.limits_permit(1, true, true, false));
        assert!(!combined.limits_permit(0, false, true, false));
        assert!(!combined.limits_permit(0, true, false, false));
        assert_eq!(combined.all_limits().count(), 3);

        let duplicate = ActivationRequirements {
            limit: Some(ActivationUseLimit::YourTurnOnly),
            extra_limits: vec![ActivationUseLimit::YourTurnOnly],
            ..ActivationRequirements::default()
        };
        assert!(duplicate.validate().is_err());

        let contradictory = ActivationRequirements {
            limit: Some(ActivationUseLimit::OncePerTurn),
            extra_limits: vec![ActivationUseLimit::TwicePerTurn],
            ..ActivationRequirements::default()
        };
        assert!(contradictory.validate().is_err());

        let timing_conflict = ActivationRequirements {
            limit: Some(ActivationUseLimit::CombatOnly),
            extra_limits: vec![ActivationUseLimit::SorceryTiming],
            ..ActivationRequirements::default()
        };
        assert!(timing_conflict.validate().is_err());

        let upkeep_combat_conflict = ActivationRequirements {
            limit: Some(ActivationUseLimit::YourUpkeepOnly),
            extra_limits: vec![ActivationUseLimit::CombatOnly],
            ..ActivationRequirements::default()
        };
        assert!(upkeep_combat_conflict.validate().is_err());

        let once_per_object_your_turn = ActivationRequirements {
            limit: Some(ActivationUseLimit::OncePerObject),
            extra_limits: vec![ActivationUseLimit::YourTurnOnly],
            ..ActivationRequirements::default()
        };
        assert!(once_per_object_your_turn.validate().is_ok());
        assert!(once_per_object_your_turn.requires_v6());
        assert!(once_per_object_your_turn.has_limits());
        assert_eq!(once_per_object_your_turn.usage_cap(), None);
        assert!(once_per_object_your_turn.requires_your_turn());
        assert!(once_per_object_your_turn.limits_permit(0, true, false, false));
        assert!(!once_per_object_your_turn.limits_permit(0, false, false, false));
        assert!(!once_per_object_your_turn.limits_permit(1, true, false, false));
        assert!(
            ActivationRequirements {
                limit: Some(ActivationUseLimit::OncePerObject),
                extra_limits: vec![ActivationUseLimit::OncePerObject],
                ..ActivationRequirements::default()
            }
            .validate()
            .is_err()
        );

        let self_damage_only = ActivationRequirements {
            mana_self_damage: Some(1),
            ..ActivationRequirements::default()
        };
        assert!(self_damage_only.has_only_mana_self_damage());
        assert!(self_damage_only.validate().is_ok());

        let skip_untap_only = ActivationRequirements {
            skip_actor_untap: true,
            ..ActivationRequirements::default()
        };
        assert!(skip_untap_only.requires_v6());
        assert!(!skip_untap_only.is_empty());
        assert!(skip_untap_only.has_only_skip_actor_untap());
        assert!(!skip_untap_only.has_only_mana_self_damage());
        assert!(skip_untap_only.validate().is_ok());

        let skip_untap_with_damage = ActivationRequirements {
            mana_self_damage: Some(1),
            skip_actor_untap: true,
            ..ActivationRequirements::default()
        };
        assert!(!skip_untap_with_damage.has_only_skip_actor_untap());
        assert!(!skip_untap_with_damage.has_only_mana_self_damage());

        let self_damage_with_limit = ActivationRequirements {
            limit: Some(ActivationUseLimit::OncePerTurn),
            mana_self_damage: Some(1),
            ..ActivationRequirements::default()
        };
        assert!(!self_damage_with_limit.has_only_mana_self_damage());

        let overflow_damage = ActivationRequirements {
            mana_self_damage: Some((i32::MAX as u32) + 1),
            ..ActivationRequirements::default()
        };
        assert!(overflow_damage.validate().is_err());
        assert!(!overflow_damage.has_only_mana_self_damage());

        // Legacy JSON missing `extra_limits` still deserializes cleanly.
        let legacy: ActivationRequirements =
            serde_json::from_str(r#"{"limit":"once_per_turn"}"#).expect("legacy deserialize");
        assert_eq!(legacy.limit, Some(ActivationUseLimit::OncePerTurn));
        assert!(legacy.extra_limits.is_empty());
        assert!(legacy.validate().is_ok());
    }

    #[test]
    fn consolidated_requirement_validators_reject_invalid_shapes() {
        let bad_counter = ActivationRequirements {
            source_counter: Some(SourceCounterCost {
                counter: CounterKind::Charge,
                amount: 0,
                any_kind: false,
            }),
            ..ActivationRequirements::default()
        };
        assert!(bad_counter.validate().is_err());

        let legacy_counter: SourceCounterCost =
            serde_json::from_str(r#"{"counter":"charge","amount":1}"#)
                .expect("legacy source counter deserialize");
        assert!(!legacy_counter.any_kind);
        assert_eq!(
            serde_json::to_string(&legacy_counter).expect("serialize fixed source counter"),
            r#"{"counter":"charge","amount":1}"#
        );

        let any_kind_counter = SourceCounterCost {
            counter: CounterKind::Charge,
            amount: 1,
            any_kind: true,
        };
        let encoded_any =
            serde_json::to_string(&any_kind_counter).expect("serialize any_kind source counter");
        let decoded_any: SourceCounterCost =
            serde_json::from_str(&encoded_any).expect("deserialize any_kind source counter");
        assert_eq!(decoded_any, any_kind_counter);
        assert!(decoded_any.any_kind);

        let bad_damage = ActivationRequirements {
            mana_self_damage: Some(0),
            ..ActivationRequirements::default()
        };
        assert!(bad_damage.validate().is_err());

        let bad_ordinal = ActivationRequirements {
            price_options: vec![ActivationPriceOption {
                id: PriceOptionId(1),
                mana: zero_mana(),
                life: 1,
                snow: 0,
            }],
            ..ActivationRequirements::default()
        };
        assert!(bad_ordinal.validate().is_err());

        let empty_option = ActivationRequirements {
            price_options: vec![ActivationPriceOption {
                id: PriceOptionId(0),
                mana: zero_mana(),
                life: 0,
                snow: 0,
            }],
            ..ActivationRequirements::default()
        };
        assert!(empty_option.validate().is_err());

        let dup_option = ActivationRequirements {
            price_options: vec![
                ActivationPriceOption {
                    id: PriceOptionId(0),
                    mana: zero_mana(),
                    life: 2,
                    snow: 0,
                },
                ActivationPriceOption {
                    id: PriceOptionId(1),
                    mana: zero_mana(),
                    life: 2,
                    snow: 0,
                },
            ],
            ..ActivationRequirements::default()
        };
        assert!(dup_option.validate().is_err());

        let attach_damage = ActivationRequirements {
            attachment: Some(AttachmentActivation::Equip),
            mana_self_damage: Some(1),
            ..ActivationRequirements::default()
        };
        assert!(attach_damage.validate().is_err());

        let reconf_price = ActivationRequirements {
            attachment: Some(AttachmentActivation::ReconfigureAttach),
            price_options: vec![ActivationPriceOption {
                id: PriceOptionId(0),
                mana: zero_mana(),
                life: 1,
                snow: 0,
            }],
            ..ActivationRequirements::default()
        };
        assert!(reconf_price.validate().is_err());
    }

    #[test]
    fn local_mana_adjustment_round_trips_and_validates() {
        let valid = ActivationRequirements {
            local_mana_adjustment: Some(ActivationManaAdjustment {
                direction: ManaAdjustmentDirection::Reduce,
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                scaling: ActivationManaScaling::SourceCounter {
                    counter: CounterKind::Charge,
                },
            }),
            ..ActivationRequirements::default()
        };
        assert!(valid.validate().is_ok());
        assert!(valid.requires_v6());
        assert!(!valid.is_empty());
        assert!(!valid.has_only_mana_self_damage());
        let encoded = serde_json::to_string(&valid).expect("serialize adjustment");
        let decoded: ActivationRequirements =
            serde_json::from_str(&encoded).expect("deserialize adjustment");
        assert_eq!(decoded, valid);

        for scaling in [
            ActivationManaScaling::DistinctBasicLandTypes,
            ActivationManaScaling::DistinctPublicNames,
            ActivationManaScaling::MaxCreaturePower,
            ActivationManaScaling::ControllerModifiedCreatures,
            ActivationManaScaling::ControllerRadCounters,
        ] {
            let req = ActivationRequirements {
                local_mana_adjustment: Some(ActivationManaAdjustment {
                    direction: ManaAdjustmentDirection::Increase,
                    mana: ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    },
                    scaling,
                }),
                ..ActivationRequirements::default()
            };
            assert!(req.validate().is_ok());
            assert!(req.requires_v6());
        }

        let zero = ActivationRequirements {
            local_mana_adjustment: Some(ActivationManaAdjustment {
                direction: ManaAdjustmentDirection::Reduce,
                mana: zero_mana(),
                scaling: ActivationManaScaling::DistinctBasicLandTypes,
            }),
            ..ActivationRequirements::default()
        };
        assert!(zero.validate().is_err());
    }

    #[test]
    fn saddle_threshold_requirement_requires_v6_and_positive_value() {
        let valid = ActivationRequirements {
            saddle_threshold: Some(3),
            ..ActivationRequirements::default()
        };
        assert!(!valid.is_empty());
        assert!(valid.requires_v6());
        assert!(valid.validate().is_ok());
        let saved = serde_json::to_vec(&valid).unwrap();
        assert_eq!(
            serde_json::from_slice::<ActivationRequirements>(&saved).unwrap(),
            valid
        );

        let zero = ActivationRequirements {
            saddle_threshold: Some(0),
            ..ActivationRequirements::default()
        };
        assert!(zero.validate().is_err());
    }
}
