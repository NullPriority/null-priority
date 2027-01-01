use super::{CardType, ControllerRelation, CounterKind, ManaColor, ObjectPredicate};
use np_game_types::error::{Error, ErrorCode};
use np_game_types::identity::SeatId;
use np_game_types::object::Zone;
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DamageRule {
    AddProviderCounterToOpponentDamage {
        counter: CounterKind,
    },
    DoubleControlledChosenTypeDamage,
    PreventLinked {
        scope: LinkedPrevention,
    },
    /// Prevent damage to battlefield incarnations selected by a live object query.
    PreventMatchingPermanent {
        source: ObjectPredicate,
        recipient: ObjectPredicate,
        combat: Option<bool>,
        /// None prevents all damage. A fixed amount applies once per damage event.
        amount: Option<u32>,
    },
    /// Additive damage replacement (e.g. Torbran, Ojer Axonil, City/Solphim-style
    /// flat bonuses across any color, type, controller, recipient, or combat scope).
    AddAmount {
        source: ObjectPredicate,
        recipient: DamageRecipientPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
        amount: u32,
    },
    /// Multiplicative damage replacement (e.g. Furnace of Rath `2x`,
    /// Fiery Emancipation `3x`, City on Fire `3x`).
    Multiply {
        factor: u32,
        source: ObjectPredicate,
        recipient: DamageRecipientPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
    },
    /// Fixed-amount static damage prevention (e.g. "prevent 1 of that damage",
    /// colored source prevention, untapped creature combat prevention).
    PreventAmount {
        amount: u32,
        source: ObjectPredicate,
        recipient: DamageRecipientPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
        #[serde(default)]
        source_untapped: bool,
    },
    /// Prevent all matching damage (e.g. static all-combat prevention or
    /// scoped all-damage prevention).
    PreventAll {
        source: ObjectPredicate,
        recipient: DamageRecipientPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
        #[serde(default)]
        source_controller_turn_only: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        application_group: Option<String>,
    },
    /// Static prevention of half the matching damage, rounded up (e.g.
    /// Gisela, Blade of Goldnight).
    PreventHalfRoundedUp {
        source: ObjectPredicate,
        recipient: DamageRecipientPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
    },
    /// Static prevention that removes one counter of `counter_name` when the
    /// prevention effect applies (CR 615/616, e.g. Phantom cycle: "If damage
    /// would be dealt to CARDNAME, prevent that damage. Remove a +1/+1 counter
    /// from CARDNAME.").
    PreventAndRemoveCounter {
        source: ObjectPredicate,
        recipient: DamageRecipientPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
        counter_name: String,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        amount: Option<u32>,
        #[serde(default)]
        require_counter: bool,
    },
    /// Static damage redirection to the rule's own permanent (e.g. "All damage
    /// that would be dealt to you is dealt to CARDNAME instead", optionally
    /// requiring the redirector to be untapped or the source to be unblocked).
    RedirectToSource {
        source: ObjectPredicate,
        recipient: DamageRecipientPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
        #[serde(default)]
        redirector_untapped: bool,
        #[serde(default)]
        source_unblocked: bool,
    },
    /// Static damage redirection to the permanent this Aura/Equipment is
    /// attached to when that host matches `required_type` (e.g. Pariah,
    /// Pariah's Shield).
    RedirectToAttached {
        source: ObjectPredicate,
        recipient: DamageRecipientPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
        required_type: CardType,
    },
    /// Static prevention leaving at most `remaining` damage (e.g. "prevent all
    /// but 1 of that damage", Temple Altisaur, Hyperion).
    PreventAllBut {
        remaining: u32,
        source: ObjectPredicate,
        recipient: DamageRecipientPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        recipient_subtype: Option<String>,
        #[serde(default)]
        recipient_exclude_self: bool,
        #[serde(default)]
        include_controller: bool,
    },
    /// Static prevention of all matching damage when the instance is at most
    /// `max_amount` (e.g. "If a source would deal 3 or less damage to this
    /// creature, prevent that damage", Callous Giant).
    PreventIfAtMost {
        max_amount: u32,
        source: ObjectPredicate,
        recipient: DamageRecipientPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
    },
    /// Static prevention of all matching damage with a tied aftermath effect
    /// (e.g. Purity life gain, Angel of Suffering double mill, The Mindskinner
    /// opponents mill, Vigor +1/+1 counters on prevented damage).
    PreventAllWithAftermath {
        source: ObjectPredicate,
        recipient: DamageRecipientPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
        #[serde(default)]
        recipient_exclude_self: bool,
        #[serde(default)]
        source_controller_turn_only: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        application_group: Option<String>,
        aftermath: DamagePreventionAftermath,
    },
    /// True replacement effect (NOT prevention; immune to prevention
    /// prohibitions) replacing damage with counters on the source and mill on
    /// the recipient player (e.g. Szadek, Lord of Secrets).
    ReplaceWithCountersAndMill {
        source_is_self: bool,
        recipient: DamageRecipientPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
        counter_name: String,
        counter_per_damage: u32,
        mill_factor: u32,
    },
    /// Closed battlefield-controller-creatures prevention prohibition (CR 615.12,
    /// Questing Beast). Kept verbatim for existing `events/damage.rs` and
    /// `events/modifiers.rs` callers.
    ProhibitPrevention(PreventionProhibition),
    /// Widened static prevention prohibition supporting `global`, `all_combat`,
    /// `self`, `controller_creatures`, and general predicate scopes.
    ProhibitPreventionScoped {
        scope: PreventionProhibitionScope,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        source: Option<ObjectPredicate>,
        #[serde(default)]
        combat_only: bool,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DamagePreventionAftermath {
    /// Controller of the rule gains life equal to the prevented damage (Purity).
    GainLifeToController,
    /// Recipient player mills `factor * prevented` cards (Angel of Suffering).
    MillRecipient { factor: u32 },
    /// Each opponent of the rule's controller mills `factor * prevented` cards (The Mindskinner).
    MillOpponents { factor: u32 },
    /// Recipient permanent receives `per_damage * prevented` counters of `counter_name` (Vigor).
    PutCountersOnRecipient {
        counter_name: String,
        per_damage: u32,
    },
}

impl DamagePreventionAftermath {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::GainLifeToController => Ok(()),
            Self::MillRecipient { factor } | Self::MillOpponents { factor } => {
                if *factor == 0 {
                    return Err(invalid_rule(
                        "damage prevention mill factor must be positive",
                    ));
                }
                Ok(())
            }
            Self::PutCountersOnRecipient {
                counter_name,
                per_damage,
            } => {
                if counter_name.trim().is_empty() || CounterKind::for_name(counter_name).is_none() {
                    return Err(invalid_rule(
                        "damage prevention aftermath counter_name has no native CounterKind",
                    ));
                }
                if *per_damage == 0 {
                    return Err(invalid_rule(
                        "damage prevention aftermath per_damage must be positive",
                    ));
                }
                Ok(())
            }
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DamageRecipientPredicate {
    Any,
    AnyPlayer,
    AnyPermanent,
    AnyPermanentOfType {
        card_type: CardType,
    },
    Opponent,
    OpponentPermanent,
    OpponentOrOpponentPermanent,
    Controller,
    ControllerPermanent,
    ControllerPermanentOfType {
        card_type: CardType,
    },
    ControllerOrControllerPermanent,
    SelfSource,
    SourceAttachedObject,
    SourceAttachedObjectOfType {
        card_type: CardType,
    },
    /// Player designated on entry via `state.chosen_player(provider)` or a
    /// permanent they control (Sawhorn Nemesis).
    ChosenPlayerOrControlledPermanent,
}

impl DamageRecipientPredicate {
    pub const fn is_narrow_opponent_scope(self) -> bool {
        matches!(self, Self::OpponentOrOpponentPermanent)
    }

    pub fn matches_recipient(
        self,
        rule_controller: SeatId,
        target_controller: SeatId,
        target_is_player: bool,
        target_types: &[CardType],
    ) -> bool {
        let is_controller = target_controller == rule_controller;
        let is_opponent = !is_controller;
        match self {
            Self::Any => true,
            Self::AnyPlayer => target_is_player,
            Self::AnyPermanent => !target_is_player,
            Self::AnyPermanentOfType { card_type } => {
                !target_is_player && target_types.contains(&card_type)
            }
            Self::Opponent => target_is_player && is_opponent,
            Self::OpponentPermanent => !target_is_player && is_opponent,
            Self::OpponentOrOpponentPermanent => is_opponent,
            Self::Controller => target_is_player && is_controller,
            Self::ControllerPermanent => !target_is_player && is_controller,
            Self::ControllerPermanentOfType { card_type } => {
                !target_is_player && is_controller && target_types.contains(&card_type)
            }
            Self::ControllerOrControllerPermanent => is_controller,
            Self::SelfSource
            | Self::SourceAttachedObject
            | Self::SourceAttachedObjectOfType { .. }
            | Self::ChosenPlayerOrControlledPermanent => false,
        }
    }

    #[allow(clippy::too_many_arguments)]
    pub fn matches_recipient_with_refs(
        self,
        rule_controller: SeatId,
        provider: Option<np_game_types::identity::ObjectRef>,
        attached_object: Option<np_game_types::identity::ObjectRef>,
        target_object: Option<np_game_types::identity::ObjectRef>,
        target_controller: SeatId,
        target_is_player: bool,
        target_types: &[CardType],
    ) -> bool {
        match self {
            Self::SelfSource => {
                !target_is_player && provider.is_some() && target_object == provider
            }
            Self::SourceAttachedObject => {
                !target_is_player && attached_object.is_some() && target_object == attached_object
            }
            Self::SourceAttachedObjectOfType { card_type } => {
                !target_is_player
                    && attached_object.is_some()
                    && target_object == attached_object
                    && target_types.contains(&card_type)
            }
            other => other.matches_recipient(
                rule_controller,
                target_controller,
                target_is_player,
                target_types,
            ),
        }
    }
}

/// One static effect per ability. In particular, a to-and-by clause must
/// never generate two applications when a source deals damage to itself.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LinkedPrevention {
    ByAttached { combat_only: bool },
    ToOrByAttached { combat_only: bool },
    CombatToOrBySelf,
    CombatToOrByControlledCreature,
    NoncombatToControllerOrCreatures,
    NoncombatToControllerOrOtherPermanents,
    BySelfToSnowCreature,
    ToControlledAttacker { combat_only: bool },
    CombatToControlledArtifactAttacker,
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct LinkedDamageFacts {
    pub source_is_attached: bool,
    pub source_is_controlled_creature: bool,
    pub target_is_attached: bool,
    pub target_is_self: bool,
    pub target_is_snow: bool,
    pub target_is_attacking: bool,
    pub target_matches_predicate: bool,
}

impl LinkedPrevention {
    pub const fn requires_attacking_recipient(self) -> bool {
        matches!(
            self,
            Self::ToControlledAttacker { .. } | Self::CombatToControlledArtifactAttacker
        )
    }

    pub fn matches(self, ctx: DamageRuleContext<'_>) -> bool {
        let controlled = ctx.target_controller == ctx.rule_controller;
        let creature = !ctx.target_is_player && ctx.target_types.contains(&CardType::Creature);
        let facts = ctx.linked;
        match self {
            Self::ByAttached { combat_only } => {
                (!combat_only || ctx.is_combat) && facts.source_is_attached
            }
            Self::ToOrByAttached { combat_only } => {
                (!combat_only || ctx.is_combat)
                    && (facts.source_is_attached
                        || (!ctx.target_is_player && facts.target_is_attached))
            }
            Self::CombatToOrBySelf => {
                ctx.is_combat
                    && (ctx.source_is_self || (!ctx.target_is_player && facts.target_is_self))
            }
            Self::CombatToOrByControlledCreature => {
                ctx.is_combat && (facts.source_is_controlled_creature || (controlled && creature))
            }
            Self::NoncombatToControllerOrCreatures => {
                !ctx.is_combat && controlled && (ctx.target_is_player || creature)
            }
            Self::NoncombatToControllerOrOtherPermanents => {
                !ctx.is_combat && controlled && (ctx.target_is_player || !facts.target_is_self)
            }
            Self::BySelfToSnowCreature => ctx.source_is_self && creature && facts.target_is_snow,
            Self::ToControlledAttacker { combat_only } => {
                controlled
                    && creature
                    && facts.target_is_attacking
                    && (!combat_only || ctx.is_combat)
            }
            Self::CombatToControlledArtifactAttacker => {
                controlled
                    && creature
                    && facts.target_is_attacking
                    && ctx.is_combat
                    && ctx.target_types.contains(&CardType::Artifact)
            }
        }
    }
}

/// Caller-evaluated event facts used by `DamageRule::applies_to` and `eval_*`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DamageRuleContext<'a> {
    pub linked: LinkedDamageFacts,
    pub rule_controller: SeatId,
    pub target_controller: SeatId,
    pub target_is_player: bool,
    pub target_types: &'a [CardType],
    pub is_combat: bool,
    pub source_matches_predicate: bool,
    pub source_is_self: bool,
    pub source_untapped: bool,
    pub is_rule_controller_turn: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PreventionProhibitionScope {
    /// Battlefield creatures controlled by the rule's controller.
    ControllerCreatures,
    /// All damage from any source (e.g. "Damage can't be prevented").
    Global,
    /// Only combat damage from any source (e.g. "Combat damage can't be prevented").
    AllCombat,
    /// Damage from the rule's own source object.
    SelfSource,
    /// General damage-source predicate scope.
    Predicate,
}

fn is_closed_controller_creatures(source: &ObjectPredicate) -> bool {
    let represented = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    source == &represented
}

/// Validate a damage-source predicate, permitting an empty `zones` list to mean
/// "any zone" (as used by existing `AddAmount` rules).
fn validate_damage_source_predicate(predicate: &ObjectPredicate) -> Result<(), Error> {
    if predicate.zones.is_empty() {
        if predicate.counter_absence.is_some() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "counter absence in damage source predicate requires explicit battlefield zone",
            ));
        }
        let mut with_zone = predicate.clone();
        with_zone.zones.push(Zone::Battlefield);
        return with_zone.validate();
    }
    predicate.validate()
}

pub fn prevention_reads_departed_source(predicate: &ObjectPredicate) -> bool {
    use super::{Keyword, ObjectStatePredicate};
    if predicate.subtypes_any.len() == 1
        && *predicate
            == (ObjectPredicate {
                zones: vec![Zone::Battlefield],
                subtypes_any: predicate.subtypes_any.clone(),
                ..ObjectPredicate::default()
            })
    {
        return true;
    }
    let creature = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..Default::default()
    };
    *predicate
        == (ObjectPredicate {
            keywords_all: vec![Keyword::FirstStrike],
            ..creature.clone()
        })
        || *predicate
            == (ObjectPredicate {
                state_predicate: Some(ObjectStatePredicate {
                    enchanted: Some(true),
                    ..Default::default()
                }),
                ..creature
            })
}

fn invalid_rule(message: &str) -> Error {
    Error::new(ErrorCode::InvalidArtifact, message)
}

impl DamageRule {
    pub fn is_unconditional_self_prevention(&self) -> bool {
        matches!(self, Self::PreventAll {
            source, recipient: DamageRecipientPredicate::SelfSource, combat: None,
            source_controller_turn_only: false, application_group: None
        } if *source == ObjectPredicate::default())
    }

    pub fn reads_departed_source_characteristics(&self) -> bool {
        matches!(self, Self::DoubleControlledChosenTypeDamage)
            || matches!(self, Self::PreventAll { source, recipient: DamageRecipientPredicate::SelfSource, .. }
                if prevention_reads_departed_source(source))
    }

    pub fn requires_v6(&self) -> bool {
        match self {
            Self::AddAmount { .. } => self.closed_addition().is_none(),
            Self::AddProviderCounterToOpponentDamage { .. }
            | Self::DoubleControlledChosenTypeDamage => true,
            Self::Multiply { .. }
            | Self::PreventAmount { .. }
            | Self::PreventMatchingPermanent { .. }
            | Self::PreventLinked { .. }
            | Self::PreventAll { .. }
            | Self::PreventHalfRoundedUp { .. }
            | Self::PreventAndRemoveCounter { .. }
            | Self::RedirectToSource { .. }
            | Self::RedirectToAttached { .. }
            | Self::PreventAllBut { .. }
            | Self::PreventIfAtMost { .. }
            | Self::PreventAllWithAftermath { .. }
            | Self::ReplaceWithCountersAndMill { .. }
            | Self::ProhibitPrevention(_)
            | Self::ProhibitPreventionScoped { .. } => true,
        }
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::AddProviderCounterToOpponentDamage {
                counter: CounterKind::Fire,
            }
            | Self::DoubleControlledChosenTypeDamage => Ok(()),
            Self::AddProviderCounterToOpponentDamage { .. } => Err(invalid_rule(
                "provider-counter damage addition needs its validated counter",
            )),
            Self::PreventLinked { .. } => Ok(()),
            Self::PreventMatchingPermanent {
                source,
                recipient,
                amount,
                ..
            } => {
                validate_damage_source_predicate(source)?;
                recipient.validate()?;
                if recipient.zones != [Zone::Battlefield]
                    || recipient.include_phased_out
                    || *amount == Some(0)
                {
                    return Err(invalid_rule("invalid filtered permanent damage prevention"));
                }
                Ok(())
            }
            Self::AddAmount { source, amount, .. } => {
                if *amount == 0 {
                    return Err(invalid_rule("additive damage amount must be positive"));
                }
                validate_damage_source_predicate(source)
            }
            Self::Multiply { factor, source, .. } => {
                if *factor < 2 {
                    return Err(invalid_rule("damage multiplier factor must be at least 2"));
                }
                validate_damage_source_predicate(source)
            }
            Self::PreventAmount { amount, source, .. } => {
                if *amount == 0 {
                    return Err(invalid_rule(
                        "fixed damage prevention amount must be positive",
                    ));
                }
                validate_damage_source_predicate(source)
            }
            Self::PreventAll {
                source,
                application_group,
                ..
            } => {
                if application_group
                    .as_deref()
                    .is_some_and(|group| group.trim().is_empty())
                {
                    return Err(invalid_rule(
                        "damage prevention application group must be non-empty",
                    ));
                }
                if source
                    .state_predicate
                    .as_ref()
                    .is_some_and(|state| state.enchanted.is_some())
                    && !prevention_reads_departed_source(source)
                {
                    return Err(invalid_rule(
                        "enchanted damage source requires the exact creature predicate",
                    ));
                }
                validate_damage_source_predicate(source)
            }
            Self::PreventHalfRoundedUp { source, .. } => validate_damage_source_predicate(source),
            Self::PreventAndRemoveCounter {
                source,
                counter_name,
                amount,
                ..
            } => {
                if counter_name.trim().is_empty() {
                    return Err(invalid_rule(
                        "counter removal prevention requires a non-empty counter_name",
                    ));
                }
                if *amount == Some(0) {
                    return Err(invalid_rule(
                        "counter removal prevention amount must be positive when specified",
                    ));
                }
                validate_damage_source_predicate(source)
            }
            Self::RedirectToSource { source, .. } | Self::RedirectToAttached { source, .. } => {
                validate_damage_source_predicate(source)
            }
            Self::PreventAllBut {
                remaining,
                source,
                recipient_subtype,
                ..
            } => {
                if *remaining == 0 {
                    return Err(invalid_rule(
                        "prevent-all-but remaining damage must be positive",
                    ));
                }
                if recipient_subtype
                    .as_deref()
                    .is_some_and(|st| st.trim().is_empty())
                {
                    return Err(invalid_rule(
                        "prevent-all-but recipient_subtype must be non-empty",
                    ));
                }
                validate_damage_source_predicate(source)
            }
            Self::PreventIfAtMost {
                max_amount, source, ..
            } => {
                if *max_amount == 0 {
                    return Err(invalid_rule(
                        "threshold damage prevention max_amount must be positive",
                    ));
                }
                validate_damage_source_predicate(source)
            }
            Self::PreventAllWithAftermath {
                source,
                application_group,
                aftermath,
                ..
            } => {
                if application_group
                    .as_deref()
                    .is_some_and(|group| group.trim().is_empty())
                {
                    return Err(invalid_rule(
                        "damage prevention application group must be non-empty",
                    ));
                }
                aftermath.validate()?;
                validate_damage_source_predicate(source)
            }
            Self::ReplaceWithCountersAndMill {
                source_is_self,
                counter_name,
                counter_per_damage,
                mill_factor,
                ..
            } => {
                if !*source_is_self {
                    return Err(invalid_rule(
                        "counters-and-mill damage replacement requires source_is_self",
                    ));
                }
                if counter_name.trim().is_empty() || CounterKind::for_name(counter_name).is_none() {
                    return Err(invalid_rule(
                        "counters-and-mill damage replacement counter_name has no native CounterKind",
                    ));
                }
                if *counter_per_damage == 0 {
                    return Err(invalid_rule(
                        "counters-and-mill damage replacement counter_per_damage must be positive",
                    ));
                }
                if *mill_factor == 0 {
                    return Err(invalid_rule(
                        "counters-and-mill damage replacement mill_factor must be positive",
                    ));
                }
                Ok(())
            }
            Self::ProhibitPrevention(prohibition) => {
                if !prohibition.is_valid() {
                    return Err(invalid_rule("unsupported damage prevention prohibition"));
                }
                Ok(())
            }
            Self::ProhibitPreventionScoped {
                scope,
                source,
                combat_only,
            } => match scope {
                PreventionProhibitionScope::Global => {
                    if source.is_some() || *combat_only {
                        return Err(invalid_rule(
                            "global prevention prohibition cannot restrict source or combat",
                        ));
                    }
                    Ok(())
                }
                PreventionProhibitionScope::AllCombat => {
                    if source.is_some() || !*combat_only {
                        return Err(invalid_rule(
                            "all_combat prevention prohibition requires combat_only without source predicate",
                        ));
                    }
                    Ok(())
                }
                PreventionProhibitionScope::SelfSource => {
                    if source.is_some() || *combat_only {
                        return Err(invalid_rule(
                            "self prevention prohibition cannot carry a separate source predicate",
                        ));
                    }
                    Ok(())
                }
                PreventionProhibitionScope::ControllerCreatures => {
                    let Some(pred) = source else {
                        return Err(invalid_rule(
                            "controller_creatures prevention prohibition requires source predicate",
                        ));
                    };
                    if pred.validate().is_err() || !is_closed_controller_creatures(pred) {
                        return Err(invalid_rule(
                            "controller_creatures prevention prohibition must use closed creature predicate",
                        ));
                    }
                    Ok(())
                }
                PreventionProhibitionScope::Predicate => {
                    let Some(pred) = source else {
                        return Err(invalid_rule(
                            "predicate prevention prohibition requires source predicate",
                        ));
                    };
                    validate_damage_source_predicate(pred)
                }
            },
        }
    }

    pub fn validate_for_version(&self, schema_version: u16) -> Result<(), Error> {
        if schema_version < 6 && self.requires_v6() {
            return Err(invalid_rule("damage rule requires schema-v6"));
        }
        self.validate()
    }

    /// The current static carrier reads only color and relative controller
    /// from a sealed damage source. Reject predicates that need broader facts.
    pub fn closed_addition(&self) -> Option<(ManaColor, u32)> {
        let Self::AddAmount {
            source,
            recipient: DamageRecipientPredicate::OpponentOrOpponentPermanent,
            combat: None,
            amount,
        } = self
        else {
            return None;
        };
        let [color] = source.colors_all.as_slice() else {
            return None;
        };
        let represented = ObjectPredicate {
            controller: ControllerRelation::ContextController,
            colors_all: vec![*color],
            ..ObjectPredicate::default()
        };
        (*amount > 0 && *color != ManaColor::Colorless && source == &represented)
            .then_some((*color, *amount))
    }

    pub fn prevention_prohibition(&self) -> Option<&PreventionProhibition> {
        match self {
            Self::ProhibitPrevention(rule) => Some(rule),
            Self::AddProviderCounterToOpponentDamage { .. }
            | Self::DoubleControlledChosenTypeDamage
            | Self::AddAmount { .. }
            | Self::Multiply { .. }
            | Self::PreventAmount { .. }
            | Self::PreventMatchingPermanent { .. }
            | Self::PreventLinked { .. }
            | Self::PreventAll { .. }
            | Self::PreventHalfRoundedUp { .. }
            | Self::PreventAndRemoveCounter { .. }
            | Self::RedirectToSource { .. }
            | Self::RedirectToAttached { .. }
            | Self::PreventAllBut { .. }
            | Self::PreventIfAtMost { .. }
            | Self::PreventAllWithAftermath { .. }
            | Self::ReplaceWithCountersAndMill { .. }
            | Self::ProhibitPreventionScoped { .. } => None,
        }
    }

    pub fn scoped_prevention_prohibition(
        &self,
    ) -> Option<(PreventionProhibitionScope, Option<&ObjectPredicate>, bool)> {
        match self {
            Self::ProhibitPreventionScoped {
                scope,
                source,
                combat_only,
            } => Some((*scope, source.as_ref(), *combat_only)),
            _ => None,
        }
    }

    pub fn source_predicate(&self) -> Option<&ObjectPredicate> {
        match self {
            Self::AddAmount { source, .. }
            | Self::Multiply { source, .. }
            | Self::PreventAmount { source, .. }
            | Self::PreventMatchingPermanent { source, .. }
            | Self::PreventAll { source, .. }
            | Self::PreventHalfRoundedUp { source, .. }
            | Self::PreventAndRemoveCounter { source, .. }
            | Self::RedirectToSource { source, .. }
            | Self::RedirectToAttached { source, .. }
            | Self::PreventAllBut { source, .. }
            | Self::PreventIfAtMost { source, .. }
            | Self::PreventAllWithAftermath { source, .. } => Some(source),
            Self::PreventLinked { .. }
            | Self::ReplaceWithCountersAndMill { .. }
            | Self::AddProviderCounterToOpponentDamage { .. }
            | Self::DoubleControlledChosenTypeDamage => None,
            Self::ProhibitPrevention(rule) => Some(&rule.source),
            Self::ProhibitPreventionScoped { source, .. } => source.as_ref(),
        }
    }

    pub fn recipient_predicate(&self) -> Option<DamageRecipientPredicate> {
        match self {
            Self::AddAmount { recipient, .. }
            | Self::Multiply { recipient, .. }
            | Self::PreventAmount { recipient, .. }
            | Self::PreventAll { recipient, .. }
            | Self::PreventHalfRoundedUp { recipient, .. }
            | Self::PreventAndRemoveCounter { recipient, .. }
            | Self::RedirectToSource { recipient, .. }
            | Self::RedirectToAttached { recipient, .. }
            | Self::PreventAllBut { recipient, .. }
            | Self::PreventIfAtMost { recipient, .. }
            | Self::PreventAllWithAftermath { recipient, .. }
            | Self::ReplaceWithCountersAndMill { recipient, .. } => Some(*recipient),
            Self::AddProviderCounterToOpponentDamage { .. } => {
                Some(DamageRecipientPredicate::OpponentOrOpponentPermanent)
            }
            Self::DoubleControlledChosenTypeDamage => Some(DamageRecipientPredicate::Any),
            Self::PreventMatchingPermanent { .. }
            | Self::PreventLinked { .. }
            | Self::ProhibitPrevention(_)
            | Self::ProhibitPreventionScoped { .. } => None,
        }
    }

    pub fn applies_to(&self, ctx: DamageRuleContext<'_>) -> bool {
        let recipient_matches = |recipient: DamageRecipientPredicate| {
            recipient.matches_recipient(
                ctx.rule_controller,
                ctx.target_controller,
                ctx.target_is_player,
                ctx.target_types,
            )
        };
        let combat_matches =
            |combat: Option<bool>| combat.is_none_or(|expected| expected == ctx.is_combat);
        match self {
            Self::AddProviderCounterToOpponentDamage { .. } => {
                ctx.source_matches_predicate
                    && recipient_matches(DamageRecipientPredicate::OpponentOrOpponentPermanent)
            }
            Self::DoubleControlledChosenTypeDamage => ctx.source_matches_predicate,
            Self::PreventLinked { scope } => scope.matches(ctx),
            Self::PreventMatchingPermanent { combat, .. } => {
                combat_matches(*combat)
                    && ctx.source_matches_predicate
                    && !ctx.target_is_player
                    && ctx.linked.target_matches_predicate
            }
            Self::AddAmount {
                recipient, combat, ..
            }
            | Self::Multiply {
                recipient, combat, ..
            }
            | Self::PreventHalfRoundedUp {
                recipient, combat, ..
            }
            | Self::PreventAndRemoveCounter {
                recipient, combat, ..
            }
            | Self::RedirectToSource {
                recipient, combat, ..
            }
            | Self::RedirectToAttached {
                recipient, combat, ..
            }
            | Self::PreventAllBut {
                recipient, combat, ..
            }
            | Self::PreventIfAtMost {
                recipient, combat, ..
            } => {
                combat_matches(*combat)
                    && ctx.source_matches_predicate
                    && recipient_matches(*recipient)
            }
            Self::ReplaceWithCountersAndMill {
                source_is_self,
                recipient,
                combat,
                ..
            } => {
                combat_matches(*combat)
                    && (!*source_is_self || ctx.source_is_self)
                    && recipient_matches(*recipient)
            }
            Self::PreventAllWithAftermath {
                recipient,
                combat,
                source_controller_turn_only,
                ..
            } => {
                combat_matches(*combat)
                    && ctx.source_matches_predicate
                    && (!*source_controller_turn_only || ctx.is_rule_controller_turn)
                    && recipient_matches(*recipient)
            }
            Self::PreventAmount {
                recipient,
                combat,
                source_untapped,
                ..
            } => {
                combat_matches(*combat)
                    && ctx.source_matches_predicate
                    && (!*source_untapped || ctx.source_untapped)
                    && recipient_matches(*recipient)
            }
            Self::PreventAll {
                recipient,
                combat,
                source_controller_turn_only,
                ..
            } => {
                combat_matches(*combat)
                    && ctx.source_matches_predicate
                    && (!*source_controller_turn_only || ctx.is_rule_controller_turn)
                    && recipient_matches(*recipient)
            }
            Self::ProhibitPrevention(rule) => {
                (!rule.combat_only || ctx.is_combat) && ctx.source_matches_predicate
            }
            Self::ProhibitPreventionScoped {
                scope, combat_only, ..
            } => {
                (!*combat_only || ctx.is_combat)
                    && match scope {
                        PreventionProhibitionScope::Global
                        | PreventionProhibitionScope::AllCombat => true,
                        PreventionProhibitionScope::SelfSource => ctx.source_is_self,
                        PreventionProhibitionScope::ControllerCreatures
                        | PreventionProhibitionScope::Predicate => ctx.source_matches_predicate,
                    }
            }
        }
    }

    /// Apply this rule's replacement/prevention delta to `amount` when `applies_to(ctx)`.
    pub fn eval_amount(&self, amount: u32, ctx: DamageRuleContext<'_>) -> u32 {
        if amount == 0 || !self.applies_to(ctx) {
            return amount;
        }
        match self {
            Self::AddAmount { amount: bonus, .. } => amount.saturating_add(*bonus),
            // A live provider counter is captured by the Events damage owner.
            Self::AddProviderCounterToOpponentDamage { .. } => amount,
            Self::DoubleControlledChosenTypeDamage => amount.saturating_mul(2),
            Self::Multiply { factor, .. } => amount.saturating_mul(*factor),
            Self::PreventAmount {
                amount: prevented, ..
            } => amount.saturating_sub(*prevented),
            Self::PreventMatchingPermanent { amount: limit, .. } => {
                limit.map_or(0, |prevented| amount.saturating_sub(prevented))
            }
            Self::PreventLinked { .. }
            | Self::PreventAll { .. }
            | Self::PreventAllWithAftermath { .. } => 0,
            Self::PreventAllBut { remaining, .. } => amount.min(*remaining),
            Self::PreventIfAtMost { max_amount, .. } => {
                if amount <= *max_amount {
                    0
                } else {
                    amount
                }
            }
            Self::ReplaceWithCountersAndMill { .. } => 0,
            Self::PreventHalfRoundedUp { .. } => amount.saturating_sub(amount.div_ceil(2)),
            Self::PreventAndRemoveCounter { amount: limit, .. } => match limit {
                None => 0,
                Some(prevented) => amount.saturating_sub(*prevented),
            },
            Self::RedirectToSource { .. }
            | Self::RedirectToAttached { .. }
            | Self::ProhibitPrevention(_)
            | Self::ProhibitPreventionScoped { .. } => amount,
        }
    }

    /// Return true when this rule prohibits preventing the damage described by `ctx`.
    pub fn eval_prevention_prohibition(&self, ctx: DamageRuleContext<'_>) -> bool {
        matches!(
            self,
            Self::ProhibitPrevention(_) | Self::ProhibitPreventionScoped { .. }
        ) && self.applies_to(ctx)
    }
}

/// Static rule prohibiting damage prevention for matching sources (CR 615.12).
/// Wired into `DamageRule::ProhibitPrevention`; Wave R11 (`events/modifiers.rs`)
/// and Wave R10 (`artifacts/validation.rs`) consume it.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PreventionProhibition {
    pub source: ObjectPredicate,
    pub combat_only: bool,
}

impl PreventionProhibition {
    /// True when `source` is strictly the closed battlefield predicate for
    /// creatures controlled by the rule's controller.
    pub fn closed_controller_creatures(&self) -> bool {
        is_closed_controller_creatures(&self.source)
    }

    pub fn is_valid(&self) -> bool {
        self.source.validate().is_ok() && self.closed_controller_creatures()
    }

    pub fn prohibits(
        &self,
        rule_controller: SeatId,
        source_controller: SeatId,
        source_is_creature: bool,
        combat: bool,
    ) -> bool {
        (!self.combat_only || combat)
            && self.closed_controller_creatures()
            && source_controller == rule_controller
            && source_is_creature
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn controller_creatures() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }
    }

    #[test]
    fn prevention_prohibition_scopes_combat_controller_and_creature() {
        let combat_rule = PreventionProhibition {
            source: controller_creatures(),
            combat_only: true,
        };
        assert!(combat_rule.is_valid());
        assert!(combat_rule.prohibits(SeatId(0), SeatId(0), true, true));
        assert!(!combat_rule.prohibits(SeatId(0), SeatId(0), true, false));
        assert!(!combat_rule.prohibits(SeatId(0), SeatId(1), true, true));
        assert!(!combat_rule.prohibits(SeatId(0), SeatId(0), false, true));

        let any_rule = PreventionProhibition {
            source: controller_creatures(),
            combat_only: false,
        };
        assert!(any_rule.prohibits(SeatId(0), SeatId(0), true, false));

        let unrepresented = PreventionProhibition {
            source: ObjectPredicate {
                colors_all: vec![ManaColor::Green],
                ..controller_creatures()
            },
            combat_only: true,
        };
        assert!(!unrepresented.is_valid());
        assert!(!unrepresented.prohibits(SeatId(0), SeatId(0), true, true));
    }

    #[test]
    fn damage_rule_prohibit_prevention_variant_round_trips() {
        let prohibition = PreventionProhibition {
            source: controller_creatures(),
            combat_only: true,
        };
        let rule = DamageRule::ProhibitPrevention(prohibition.clone());
        assert!(rule.requires_v6());
        assert!(rule.validate_for_version(5).is_err());
        assert!(rule.validate_for_version(6).is_ok());
        assert_eq!(rule.closed_addition(), None);
        assert_eq!(rule.prevention_prohibition(), Some(&prohibition));
        assert_eq!(rule.scoped_prevention_prohibition(), None);
        let json = serde_json::to_value(&rule).unwrap();
        assert_eq!(json["kind"], "prohibit_prevention");
        assert_eq!(serde_json::from_value::<DamageRule>(json).unwrap(), rule);
    }

    #[test]
    fn add_amount_narrow_vs_widened_version_and_serde() {
        let narrow = DamageRule::AddAmount {
            source: ObjectPredicate {
                controller: ControllerRelation::ContextController,
                colors_all: vec![ManaColor::Red],
                ..ObjectPredicate::default()
            },
            recipient: DamageRecipientPredicate::OpponentOrOpponentPermanent,
            combat: None,
            amount: 2,
        };
        assert!(!narrow.requires_v6());
        assert_eq!(narrow.closed_addition(), Some((ManaColor::Red, 2)));
        assert!(narrow.validate_for_version(4).is_ok());
        let narrow_json = serde_json::to_value(&narrow).unwrap();
        assert!(narrow_json.get("combat").is_none());
        assert_eq!(
            serde_json::from_value::<DamageRule>(narrow_json).unwrap(),
            narrow
        );

        let widened = DamageRule::AddAmount {
            source: ObjectPredicate {
                controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Instant, CardType::Sorcery],
                ..ObjectPredicate::default()
            },
            recipient: DamageRecipientPredicate::Opponent,
            combat: Some(false),
            amount: 2,
        };
        assert!(widened.requires_v6());
        assert_eq!(widened.closed_addition(), None);
        assert!(widened.validate_for_version(5).is_err());
        assert!(widened.validate_for_version(6).is_ok());
        let widened_json = serde_json::to_value(&widened).unwrap();
        assert_eq!(widened_json["combat"], false);
        assert_eq!(
            serde_json::from_value::<DamageRule>(widened_json).unwrap(),
            widened
        );

        let zero = DamageRule::AddAmount {
            source: ObjectPredicate {
                controller: ControllerRelation::ContextController,
                colors_all: vec![ManaColor::Red],
                ..ObjectPredicate::default()
            },
            recipient: DamageRecipientPredicate::OpponentOrOpponentPermanent,
            combat: None,
            amount: 0,
        };
        assert!(zero.validate().is_err());
    }

    #[test]
    fn multiply_prevent_amount_and_prevent_all_validate_and_round_trip() {
        let furnace = DamageRule::Multiply {
            factor: 2,
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::Any,
            combat: None,
        };
        assert!(furnace.requires_v6());
        assert!(furnace.validate_for_version(6).is_ok());
        let furnace_json = serde_json::to_value(&furnace).unwrap();
        assert_eq!(furnace_json["kind"], "multiply");
        assert_eq!(
            serde_json::from_value::<DamageRule>(furnace_json).unwrap(),
            furnace
        );

        let bad_factor = DamageRule::Multiply {
            factor: 1,
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::Any,
            combat: None,
        };
        assert!(bad_factor.validate().is_err());

        let prevent_fixed = DamageRule::PreventAmount {
            amount: 1,
            source: ObjectPredicate {
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            recipient: DamageRecipientPredicate::Controller,
            combat: Some(true),
            source_untapped: true,
        };
        assert!(prevent_fixed.requires_v6());
        assert!(prevent_fixed.validate_for_version(6).is_ok());
        let fixed_json = serde_json::to_value(&prevent_fixed).unwrap();
        assert_eq!(fixed_json["kind"], "prevent_amount");
        assert_eq!(
            serde_json::from_value::<DamageRule>(fixed_json).unwrap(),
            prevent_fixed
        );
        assert!(
            DamageRule::PreventAmount {
                amount: 0,
                source: ObjectPredicate {
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                recipient: DamageRecipientPredicate::Controller,
                combat: Some(true),
                source_untapped: true,
            }
            .validate()
            .is_err()
        );

        let prevent_all = DamageRule::PreventAll {
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::ControllerOrControllerPermanent,
            combat: Some(true),
            source_controller_turn_only: true,
            application_group: Some("fog-static".into()),
        };
        assert!(prevent_all.requires_v6());
        assert!(prevent_all.validate_for_version(6).is_ok());
        let all_json = serde_json::to_value(&prevent_all).unwrap();
        assert_eq!(all_json["kind"], "prevent_all");
        assert_eq!(
            serde_json::from_value::<DamageRule>(all_json).unwrap(),
            prevent_all
        );
        assert!(
            DamageRule::PreventAll {
                source: ObjectPredicate::default(),
                recipient: DamageRecipientPredicate::ControllerOrControllerPermanent,
                combat: Some(true),
                source_controller_turn_only: true,
                application_group: Some("  ".into()),
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn scoped_prevention_prohibition_validates_all_scopes() {
        let global = DamageRule::ProhibitPreventionScoped {
            scope: PreventionProhibitionScope::Global,
            source: None,
            combat_only: false,
        };
        assert!(global.validate_for_version(6).is_ok());
        assert_eq!(
            global.scoped_prevention_prohibition(),
            Some((PreventionProhibitionScope::Global, None, false))
        );
        let json = serde_json::to_value(&global).unwrap();
        assert_eq!(serde_json::from_value::<DamageRule>(json).unwrap(), global);

        let all_combat = DamageRule::ProhibitPreventionScoped {
            scope: PreventionProhibitionScope::AllCombat,
            source: None,
            combat_only: true,
        };
        assert!(all_combat.validate().is_ok());
        assert!(
            DamageRule::ProhibitPreventionScoped {
                scope: PreventionProhibitionScope::AllCombat,
                source: None,
                combat_only: false,
            }
            .validate()
            .is_err()
        );

        let self_rule = DamageRule::ProhibitPreventionScoped {
            scope: PreventionProhibitionScope::SelfSource,
            source: None,
            combat_only: false,
        };
        assert!(self_rule.validate().is_ok());

        let pred_rule = DamageRule::ProhibitPreventionScoped {
            scope: PreventionProhibitionScope::Predicate,
            source: Some(ObjectPredicate {
                colors_all: vec![ManaColor::Red],
                ..ObjectPredicate::default()
            }),
            combat_only: false,
        };
        assert!(pred_rule.validate().is_ok());

        assert!(
            DamageRule::ProhibitPreventionScoped {
                scope: PreventionProhibitionScope::ControllerCreatures,
                source: Some(controller_creatures()),
                combat_only: true,
            }
            .validate()
            .is_ok()
        );
        assert!(
            DamageRule::ProhibitPreventionScoped {
                scope: PreventionProhibitionScope::ControllerCreatures,
                source: None,
                combat_only: true,
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn damage_recipient_predicate_matching_and_serde() {
        let p0 = SeatId(0);
        let p1 = SeatId(1);
        assert!(DamageRecipientPredicate::Any.matches_recipient(p0, p1, true, &[]));
        assert!(DamageRecipientPredicate::AnyPlayer.matches_recipient(p0, p1, true, &[]));
        assert!(!DamageRecipientPredicate::AnyPlayer.matches_recipient(
            p0,
            p1,
            false,
            &[CardType::Creature]
        ));
        assert!(
            DamageRecipientPredicate::AnyPermanentOfType {
                card_type: CardType::Creature
            }
            .matches_recipient(p0, p1, false, &[CardType::Creature])
        );
        assert!(DamageRecipientPredicate::Opponent.matches_recipient(p0, p1, true, &[]));
        assert!(!DamageRecipientPredicate::Opponent.matches_recipient(p0, p0, true, &[]));
        assert!(
            DamageRecipientPredicate::ControllerPermanentOfType {
                card_type: CardType::Planeswalker
            }
            .matches_recipient(p0, p0, false, &[CardType::Planeswalker])
        );
        assert!(DamageRecipientPredicate::OpponentOrOpponentPermanent.is_narrow_opponent_scope());
        assert!(!DamageRecipientPredicate::Opponent.is_narrow_opponent_scope());

        let typed = DamageRecipientPredicate::AnyPermanentOfType {
            card_type: CardType::Creature,
        };
        let json = serde_json::to_value(typed).unwrap();
        assert_eq!(
            serde_json::from_value::<DamageRecipientPredicate>(json).unwrap(),
            typed
        );
    }

    #[test]
    fn damage_source_predicate_rejects_counter_absence_without_zone() {
        let invalid = DamageRule::Multiply {
            factor: 2,
            source: ObjectPredicate {
                counter_absence: Some("shield".into()),
                ..ObjectPredicate::default()
            },
            recipient: DamageRecipientPredicate::Any,
            combat: None,
        };
        assert!(invalid.validate().is_err());
    }

    #[test]
    fn damage_rule_applies_to_and_eval_helpers() {
        let base_ctx = DamageRuleContext {
            rule_controller: SeatId(0),
            target_controller: SeatId(1),
            target_is_player: true,
            target_types: &[],
            is_combat: true,
            linked: Default::default(),
            source_matches_predicate: true,
            source_is_self: false,
            source_untapped: true,
            is_rule_controller_turn: true,
        };
        let add = DamageRule::AddAmount {
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::Opponent,
            combat: Some(true),
            amount: 2,
        };
        assert_eq!(add.eval_amount(3, base_ctx), 5);
        assert_eq!(add.eval_amount(0, base_ctx), 0);

        let mult = DamageRule::Multiply {
            factor: 3,
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::Any,
            combat: None,
        };
        assert_eq!(mult.eval_amount(4, base_ctx), 12);

        let prevent = DamageRule::PreventAmount {
            amount: 2,
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::Opponent,
            combat: Some(true),
            source_untapped: true,
        };
        assert_eq!(prevent.eval_amount(5, base_ctx), 3);
        let tapped_ctx = DamageRuleContext {
            source_untapped: false,
            ..base_ctx
        };
        assert_eq!(prevent.eval_amount(5, tapped_ctx), 5);

        let prevent_all = DamageRule::PreventAll {
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::Opponent,
            combat: Some(true),
            source_controller_turn_only: true,
            application_group: None,
        };
        assert_eq!(prevent_all.eval_amount(5, base_ctx), 0);
        let opp_turn_ctx = DamageRuleContext {
            is_rule_controller_turn: false,
            ..base_ctx
        };
        assert_eq!(prevent_all.eval_amount(5, opp_turn_ctx), 5);

        let prohibit_self = DamageRule::ProhibitPreventionScoped {
            scope: PreventionProhibitionScope::SelfSource,
            source: None,
            combat_only: false,
        };
        assert!(!prohibit_self.eval_prevention_prohibition(base_ctx));
        assert!(
            prohibit_self.eval_prevention_prohibition(DamageRuleContext {
                source_is_self: true,
                ..base_ctx
            })
        );
    }

    #[test]
    fn prevent_half_rounded_up_validates_round_trips_and_evals() {
        let gisela_prevent = DamageRule::PreventHalfRoundedUp {
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::ControllerOrControllerPermanent,
            combat: None,
        };
        assert!(gisela_prevent.requires_v6());
        assert!(gisela_prevent.validate_for_version(5).is_err());
        assert!(gisela_prevent.validate_for_version(6).is_ok());
        assert_eq!(gisela_prevent.closed_addition(), None);
        assert_eq!(gisela_prevent.prevention_prohibition(), None);
        assert_eq!(gisela_prevent.scoped_prevention_prohibition(), None);
        assert_eq!(
            gisela_prevent.source_predicate(),
            Some(&ObjectPredicate::default())
        );
        assert_eq!(
            gisela_prevent.recipient_predicate(),
            Some(DamageRecipientPredicate::ControllerOrControllerPermanent)
        );
        let json = serde_json::to_value(&gisela_prevent).unwrap();
        assert_eq!(json["kind"], "prevent_half_rounded_up");
        assert!(json.get("combat").is_none());
        assert_eq!(
            serde_json::from_value::<DamageRule>(json).unwrap(),
            gisela_prevent
        );

        let combat_only = DamageRule::PreventHalfRoundedUp {
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::Controller,
            combat: Some(true),
        };
        let combat_json = serde_json::to_value(&combat_only).unwrap();
        assert_eq!(combat_json["kind"], "prevent_half_rounded_up");
        assert_eq!(combat_json["combat"], true);
        assert_eq!(
            serde_json::from_value::<DamageRule>(combat_json).unwrap(),
            combat_only
        );

        let invalid = DamageRule::PreventHalfRoundedUp {
            source: ObjectPredicate {
                counter_absence: Some("shield".into()),
                ..ObjectPredicate::default()
            },
            recipient: DamageRecipientPredicate::ControllerOrControllerPermanent,
            combat: None,
        };
        assert!(invalid.validate().is_err());

        let controller_ctx = DamageRuleContext {
            rule_controller: SeatId(0),
            target_controller: SeatId(0),
            target_is_player: true,
            target_types: &[],
            is_combat: true,
            linked: Default::default(),
            source_matches_predicate: true,
            source_is_self: false,
            source_untapped: true,
            is_rule_controller_turn: true,
        };
        assert_eq!(gisela_prevent.eval_amount(0, controller_ctx), 0);
        assert_eq!(gisela_prevent.eval_amount(1, controller_ctx), 0);
        assert_eq!(gisela_prevent.eval_amount(2, controller_ctx), 1);
        assert_eq!(gisela_prevent.eval_amount(3, controller_ctx), 1);
        assert_eq!(gisela_prevent.eval_amount(4, controller_ctx), 2);
        assert_eq!(gisela_prevent.eval_amount(5, controller_ctx), 2);

        let opponent_ctx = DamageRuleContext {
            target_controller: SeatId(1),
            ..controller_ctx
        };
        assert_eq!(gisela_prevent.eval_amount(5, opponent_ctx), 5);

        let noncombat_ctx = DamageRuleContext {
            is_combat: false,
            ..controller_ctx
        };
        assert_eq!(combat_only.eval_amount(5, noncombat_ctx), 5);
        assert_eq!(combat_only.eval_amount(5, controller_ctx), 2);
    }

    #[test]
    fn source_attached_object_of_type_matches_only_attached_matching_type() {
        use np_game_types::identity::ObjectId;
        use np_game_types::identity::ObjectRef;

        let p0 = SeatId(0);
        let p1 = SeatId(1);
        let equip = ObjectRef {
            id: ObjectId(1),
            incarnation: 1,
        };
        let host = ObjectRef {
            id: ObjectId(2),
            incarnation: 1,
        };
        let other = ObjectRef {
            id: ObjectId(3),
            incarnation: 1,
        };
        let pred = DamageRecipientPredicate::SourceAttachedObjectOfType {
            card_type: CardType::Creature,
        };

        assert!(!pred.matches_recipient(p0, p0, false, &[CardType::Creature]));
        assert!(pred.matches_recipient_with_refs(
            p0,
            Some(equip),
            Some(host),
            Some(host),
            p0,
            false,
            &[CardType::Creature],
        ));
        assert!(!pred.matches_recipient_with_refs(
            p0,
            Some(equip),
            Some(host),
            Some(host),
            p0,
            false,
            &[CardType::Artifact],
        ));
        assert!(!pred.matches_recipient_with_refs(
            p0,
            Some(equip),
            Some(host),
            Some(other),
            p1,
            false,
            &[CardType::Creature],
        ));
        assert!(!pred.matches_recipient_with_refs(
            p0,
            Some(equip),
            Some(host),
            None,
            p0,
            true,
            &[],
        ));
        let json = serde_json::to_value(pred).unwrap();
        assert_eq!(
            serde_json::from_value::<DamageRecipientPredicate>(json).unwrap(),
            pred
        );
    }

    #[test]
    fn prevent_and_remove_counter_validates_round_trips_and_evals() {
        let phantom_all = DamageRule::PreventAndRemoveCounter {
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::SelfSource,
            combat: None,
            counter_name: "+1/+1".into(),
            amount: None,
            require_counter: true,
        };
        assert!(phantom_all.requires_v6());
        assert!(phantom_all.validate_for_version(5).is_err());
        assert!(phantom_all.validate_for_version(6).is_ok());
        assert_eq!(phantom_all.closed_addition(), None);
        assert_eq!(phantom_all.prevention_prohibition(), None);
        assert_eq!(
            phantom_all.source_predicate(),
            Some(&ObjectPredicate::default())
        );
        assert_eq!(
            phantom_all.recipient_predicate(),
            Some(DamageRecipientPredicate::SelfSource)
        );
        let json = serde_json::to_value(&phantom_all).unwrap();
        assert_eq!(json["kind"], "prevent_and_remove_counter");
        assert!(json.get("amount").is_none());
        assert_eq!(
            serde_json::from_value::<DamageRule>(json).unwrap(),
            phantom_all
        );

        let phantom_fixed = DamageRule::PreventAndRemoveCounter {
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::Any,
            combat: Some(true),
            counter_name: "+1/+1".into(),
            amount: Some(3),
            require_counter: false,
        };
        assert!(phantom_fixed.validate_for_version(6).is_ok());
        let ctx = DamageRuleContext {
            rule_controller: SeatId(0),
            target_controller: SeatId(0),
            target_is_player: false,
            target_types: &[CardType::Creature],
            is_combat: true,
            linked: Default::default(),
            source_matches_predicate: true,
            source_is_self: false,
            source_untapped: true,
            is_rule_controller_turn: true,
        };
        assert_eq!(phantom_fixed.eval_amount(5, ctx), 2);
        assert_eq!(phantom_fixed.eval_amount(2, ctx), 0);

        assert!(
            DamageRule::PreventAndRemoveCounter {
                source: ObjectPredicate::default(),
                recipient: DamageRecipientPredicate::Any,
                combat: None,
                counter_name: "  ".into(),
                amount: None,
                require_counter: true,
            }
            .validate()
            .is_err()
        );
        assert!(
            DamageRule::PreventAndRemoveCounter {
                source: ObjectPredicate::default(),
                recipient: DamageRecipientPredicate::Any,
                combat: None,
                counter_name: "+1/+1".into(),
                amount: Some(0),
                require_counter: true,
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn redirect_to_source_validates_round_trips_and_evals() {
        let redirect = DamageRule::RedirectToSource {
            source: ObjectPredicate {
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            recipient: DamageRecipientPredicate::Controller,
            combat: Some(true),
            redirector_untapped: true,
            source_unblocked: true,
        };
        assert!(redirect.requires_v6());
        assert!(redirect.validate_for_version(5).is_err());
        assert!(redirect.validate_for_version(6).is_ok());
        assert_eq!(redirect.closed_addition(), None);
        assert_eq!(redirect.prevention_prohibition(), None);
        assert_eq!(
            redirect.recipient_predicate(),
            Some(DamageRecipientPredicate::Controller)
        );
        assert!(redirect.source_predicate().is_some());

        let json = serde_json::to_value(&redirect).unwrap();
        assert_eq!(json["kind"], "redirect_to_source");
        assert_eq!(json["redirector_untapped"], true);
        assert_eq!(json["source_unblocked"], true);
        assert_eq!(
            serde_json::from_value::<DamageRule>(json).unwrap(),
            redirect
        );

        let ctx = DamageRuleContext {
            rule_controller: SeatId(0),
            target_controller: SeatId(0),
            target_is_player: true,
            target_types: &[],
            is_combat: true,
            linked: Default::default(),
            source_matches_predicate: true,
            source_is_self: false,
            source_untapped: true,
            is_rule_controller_turn: false,
        };
        assert_eq!(redirect.eval_amount(5, ctx), 5);
        assert!(!redirect.eval_prevention_prohibition(ctx));
    }

    #[test]
    fn wave6_damage_rule_variants_validate_round_trip_and_eval() {
        let base_ctx = DamageRuleContext {
            rule_controller: SeatId(0),
            target_controller: SeatId(0),
            target_is_player: true,
            target_types: &[],
            is_combat: false,
            linked: Default::default(),
            source_matches_predicate: true,
            source_is_self: false,
            source_untapped: true,
            is_rule_controller_turn: true,
        };

        // PreventAllBut (Temple Altisaur / Hyperion)
        let altisaur = DamageRule::PreventAllBut {
            remaining: 1,
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::ControllerPermanent,
            combat: None,
            recipient_subtype: Some("dinosaur".into()),
            recipient_exclude_self: true,
            include_controller: false,
        };
        assert!(altisaur.requires_v6());
        assert!(altisaur.validate_for_version(5).is_err());
        assert!(altisaur.validate_for_version(6).is_ok());
        let json = serde_json::to_value(&altisaur).unwrap();
        assert_eq!(json["kind"], "prevent_all_but");
        assert_eq!(
            serde_json::from_value::<DamageRule>(json).unwrap(),
            altisaur
        );
        let perm_ctx = DamageRuleContext {
            target_is_player: false,
            target_types: &[CardType::Creature],
            ..base_ctx
        };
        assert_eq!(altisaur.eval_amount(5, perm_ctx), 1);
        assert_eq!(altisaur.eval_amount(1, perm_ctx), 1);
        assert!(
            DamageRule::PreventAllBut {
                remaining: 0,
                source: ObjectPredicate::default(),
                recipient: DamageRecipientPredicate::ControllerPermanent,
                combat: None,
                recipient_subtype: Some("dinosaur".into()),
                recipient_exclude_self: true,
                include_controller: false,
            }
            .validate()
            .is_err()
        );
        assert!(
            DamageRule::PreventAllBut {
                remaining: 1,
                source: ObjectPredicate::default(),
                recipient: DamageRecipientPredicate::ControllerPermanent,
                combat: None,
                recipient_subtype: Some("  ".into()),
                recipient_exclude_self: true,
                include_controller: false,
            }
            .validate()
            .is_err()
        );

        // PreventIfAtMost (Callous Giant)
        let threshold = DamageRule::PreventIfAtMost {
            max_amount: 3,
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::Controller,
            combat: None,
        };
        assert!(threshold.requires_v6());
        assert!(threshold.validate_for_version(6).is_ok());
        let tjson = serde_json::to_value(&threshold).unwrap();
        assert_eq!(tjson["kind"], "prevent_if_at_most");
        assert_eq!(
            serde_json::from_value::<DamageRule>(tjson).unwrap(),
            threshold
        );
        assert_eq!(threshold.eval_amount(3, base_ctx), 0);
        assert_eq!(threshold.eval_amount(4, base_ctx), 4);
        assert!(
            DamageRule::PreventIfAtMost {
                max_amount: 0,
                source: ObjectPredicate::default(),
                recipient: DamageRecipientPredicate::Controller,
                combat: None,
            }
            .validate()
            .is_err()
        );

        // RedirectToAttached (Pariah / Pariah's Shield)
        let redirect_att = DamageRule::RedirectToAttached {
            source: ObjectPredicate::default(),
            recipient: DamageRecipientPredicate::Controller,
            combat: None,
            required_type: CardType::Creature,
        };
        assert!(redirect_att.requires_v6());
        assert!(redirect_att.validate_for_version(6).is_ok());
        let rjson = serde_json::to_value(&redirect_att).unwrap();
        assert_eq!(rjson["kind"], "redirect_to_attached");
        assert_eq!(
            serde_json::from_value::<DamageRule>(rjson).unwrap(),
            redirect_att
        );
        assert_eq!(redirect_att.eval_amount(5, base_ctx), 5);

        // PreventAllWithAftermath (Purity / Angel of Suffering / Mindskinner / Vigor)
        for aftermath in [
            DamagePreventionAftermath::GainLifeToController,
            DamagePreventionAftermath::MillRecipient { factor: 2 },
            DamagePreventionAftermath::MillOpponents { factor: 1 },
            DamagePreventionAftermath::PutCountersOnRecipient {
                counter_name: "+1/+1".into(),
                per_damage: 1,
            },
        ] {
            let rule = DamageRule::PreventAllWithAftermath {
                source: ObjectPredicate::default(),
                recipient: DamageRecipientPredicate::Controller,
                combat: Some(false),
                recipient_exclude_self: false,
                source_controller_turn_only: false,
                application_group: None,
                aftermath,
            };
            assert!(rule.validate_for_version(6).is_ok());
            let ajson = serde_json::to_value(&rule).unwrap();
            assert_eq!(serde_json::from_value::<DamageRule>(ajson).unwrap(), rule);
            assert_eq!(rule.eval_amount(4, base_ctx), 0);
        }
        assert!(
            DamagePreventionAftermath::MillRecipient { factor: 0 }
                .validate()
                .is_err()
        );
        assert!(
            DamagePreventionAftermath::PutCountersOnRecipient {
                counter_name: "bogus".into(),
                per_damage: 1,
            }
            .validate()
            .is_err()
        );
        assert!(
            DamagePreventionAftermath::PutCountersOnRecipient {
                counter_name: "+1/+1".into(),
                per_damage: 0,
            }
            .validate()
            .is_err()
        );

        // ReplaceWithCountersAndMill (Szadek)
        let szadek = DamageRule::ReplaceWithCountersAndMill {
            source_is_self: true,
            recipient: DamageRecipientPredicate::AnyPlayer,
            combat: Some(true),
            counter_name: "+1/+1".into(),
            counter_per_damage: 1,
            mill_factor: 1,
        };
        assert!(szadek.validate_for_version(6).is_ok());
        let sjson = serde_json::to_value(&szadek).unwrap();
        assert_eq!(sjson["kind"], "replace_with_counters_and_mill");
        assert_eq!(serde_json::from_value::<DamageRule>(sjson).unwrap(), szadek);
        let self_combat_ctx = DamageRuleContext {
            source_is_self: true,
            is_combat: true,
            ..base_ctx
        };
        assert_eq!(szadek.eval_amount(5, self_combat_ctx), 0);
        assert_eq!(szadek.eval_amount(5, base_ctx), 5);
        assert!(
            DamageRule::ReplaceWithCountersAndMill {
                source_is_self: false,
                recipient: DamageRecipientPredicate::AnyPlayer,
                combat: Some(true),
                counter_name: "+1/+1".into(),
                counter_per_damage: 1,
                mill_factor: 1,
            }
            .validate()
            .is_err()
        );

        // ChosenPlayerOrControlledPermanent
        let cp = DamageRecipientPredicate::ChosenPlayerOrControlledPermanent;
        assert!(!cp.matches_recipient(SeatId(0), SeatId(1), true, &[]));
        let cp_json = serde_json::to_value(cp).unwrap();
        assert_eq!(
            serde_json::from_value::<DamageRecipientPredicate>(cp_json).unwrap(),
            cp
        );
    }
}
