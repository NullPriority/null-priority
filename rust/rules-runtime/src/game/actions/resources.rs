//! Detached resources for one scoped mana quote or an ordered funding prefix.

use crate::game::artifacts::{CardType, ManaBundle, ManaColor, ManaSpendRestriction};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};
use crate::mana_search::Pool;
use crate::mana_solver::SolverDemand;

/// Compact `u16` bit for a `CardType` (9 closed variants including `Kindred`).
pub(super) const fn card_type_bit(kind: CardType) -> u16 {
    match kind {
        CardType::Land => 1 << 0,
        CardType::Creature => 1 << 1,
        CardType::Artifact => 1 << 2,
        CardType::Enchantment => 1 << 3,
        CardType::Instant => 1 << 4,
        CardType::Sorcery => 1 << 5,
        CardType::Planeswalker => 1 << 6,
        CardType::Battle => 1 << 7,
        CardType::Kindred => 1 << 8,
    }
}

/// Compact `u8` bit for a WUBRG+C `ManaColor` (indices 0..=5).
pub(super) const fn mana_color_bit(color: ManaColor) -> u8 {
    1 << match color {
        ManaColor::White => 0,
        ManaColor::Blue => 1,
        ManaColor::Black => 2,
        ManaColor::Red => 3,
        ManaColor::Green => 4,
        ManaColor::Colorless => 5,
    }
}

/// Compact `u8` bit for a `Zone` (8 closed variants).
pub(super) const fn zone_bit(zone: Zone) -> u8 {
    match zone {
        Zone::Library => 1 << 0,
        Zone::Hand => 1 << 1,
        Zone::Battlefield => 1 << 2,
        Zone::Graveyard => 1 << 3,
        Zone::Exile => 1 << 4,
        Zone::Command => 1 << 5,
        Zone::Stack => 1 << 6,
        Zone::Outside => 1 << 7,
    }
}

#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
pub(super) enum SpendPurpose {
    Spell,
    ActivatedAbility,
    ResolutionPayment,
}

const MAX_SPELL_SUBTYPES: usize = 8;

/// Deterministic 64-bit FNV-1a hash of a trimmed ASCII-lowercased subtype name.
fn normalized_subtype_hash(subtype: &str) -> u64 {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for byte in subtype.trim().bytes() {
        hash ^= u64::from(byte.to_ascii_lowercase());
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    }
    hash
}

/// Complete spend context used to evaluate general mana spend restrictions
/// (spell type, color, cast origin zone, activated ability, snow, kicked, and subtypes).
#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
pub(super) struct SpendContext {
    pub purpose: SpendPurpose,
    pub card_types: u16,
    pub colors: u8,
    pub origin_zone: Option<u8>,
    pub requires_snow: bool,
    pub is_kicked: bool,
    pub subtype_count: u8,
    pub subtype_hashes: [u64; MAX_SPELL_SUBTYPES],
}

impl SpendContext {
    pub(super) const CREATURE_SPELL: Self = Self {
        purpose: SpendPurpose::Spell,
        card_types: card_type_bit(CardType::Creature),
        colors: 0,
        origin_zone: None,
        requires_snow: false,
        is_kicked: false,
        subtype_count: 0,
        subtype_hashes: [0; MAX_SPELL_SUBTYPES],
    };

    pub(super) const OTHER: Self = Self {
        purpose: SpendPurpose::ActivatedAbility,
        card_types: 0,
        colors: 0,
        origin_zone: None,
        requires_snow: false,
        is_kicked: false,
        subtype_count: 0,
        subtype_hashes: [0; MAX_SPELL_SUBTYPES],
    };

    pub(super) const RESOLUTION: Self = Self {
        purpose: SpendPurpose::ResolutionPayment,
        card_types: 0,
        colors: 0,
        origin_zone: None,
        requires_snow: false,
        is_kicked: false,
        subtype_count: 0,
        subtype_hashes: [0; MAX_SPELL_SUBTYPES],
    };

    pub(super) fn spell(
        types: impl IntoIterator<Item = CardType>,
        colors: impl IntoIterator<Item = ManaColor>,
        origin: Zone,
        requires_snow: bool,
    ) -> Self {
        let card_types = types.into_iter().fold(0u16, |acc, kind| acc | card_type_bit(kind));
        let colors = colors.into_iter().fold(0u8, |acc, color| acc | mana_color_bit(color));
        Self {
            purpose: SpendPurpose::Spell,
            card_types,
            colors,
            origin_zone: Some(zone_bit(origin)),
            requires_snow,
            is_kicked: false,
            subtype_count: 0,
            subtype_hashes: [0; MAX_SPELL_SUBTYPES],
        }
    }

    pub(super) fn activated_ability(types: impl IntoIterator<Item = CardType>) -> Self {
        let card_types = types
            .into_iter()
            .fold(0u16, |acc, kind| acc | card_type_bit(kind));
        Self {
            purpose: SpendPurpose::ActivatedAbility,
            card_types,
            colors: 0,
            origin_zone: None,
            requires_snow: false,
            is_kicked: false,
            subtype_count: 0,
            subtype_hashes: [0; MAX_SPELL_SUBTYPES],
        }
    }

    pub(super) const fn with_kicked(mut self, is_kicked: bool) -> Self {
        self.is_kicked = is_kicked;
        self
    }

    pub(super) fn with_subtypes<'a>(
        mut self,
        subtypes: impl IntoIterator<Item = &'a str>,
    ) -> Self {
        let mut count = 0usize;
        let mut hashes = [0u64; MAX_SPELL_SUBTYPES];
        for subtype in subtypes {
            if subtype.trim().is_empty() {
                continue;
            }
            let hash = normalized_subtype_hash(subtype);
            if hashes[..count].contains(&hash) {
                continue;
            }
            if count == MAX_SPELL_SUBTYPES {
                break;
            }
            hashes[count] = hash;
            count += 1;
        }
        hashes[..count].sort_unstable();
        self.subtype_count = count as u8;
        self.subtype_hashes = hashes;
        self
    }

    pub(super) const fn allows_creature_only(self) -> bool {
        matches!(self.purpose, SpendPurpose::Spell)
            && (self.card_types & card_type_bit(CardType::Creature)) != 0
    }

    pub(super) const fn allows_nonartifact_prohibited(self) -> bool {
        !matches!(self.purpose, SpendPurpose::Spell)
            || (self.card_types & card_type_bit(CardType::Artifact)) != 0
    }

    pub(super) const fn allows_kicked_only(self) -> bool {
        matches!(self.purpose, SpendPurpose::Spell) && self.is_kicked
    }

    fn matches_any_subtype(self, subtypes: &[String]) -> bool {
        if self.subtype_count == 0 || subtypes.is_empty() {
            return false;
        }
        let count = usize::from(self.subtype_count).min(MAX_SPELL_SUBTYPES);
        let hashes = &self.subtype_hashes[..count];
        subtypes.iter().any(|required| {
            !required.trim().is_empty() && hashes.contains(&normalized_subtype_hash(required))
        })
    }

    pub(super) fn allows_spell_subtypes_any(self, subtypes: &[String]) -> bool {
        matches!(self.purpose, SpendPurpose::Spell) && self.matches_any_subtype(subtypes)
    }

    pub(super) fn allows_ability_subtypes_any(self, subtypes: &[String]) -> bool {
        matches!(self.purpose, SpendPurpose::ActivatedAbility)
            && self.matches_any_subtype(subtypes)
    }

    pub(super) fn permits_restriction(&self, restriction: &ManaSpendRestriction) -> bool {
        match restriction {
            ManaSpendRestriction::CreatureSpellOnly => self.allows_creature_only(),
            ManaSpendRestriction::NonartifactSpellProhibited => {
                self.allows_nonartifact_prohibited()
            }
            ManaSpendRestriction::SpellTypesAny(types) => {
                let mask = types
                    .iter()
                    .copied()
                    .fold(0u16, |acc, kind| acc | card_type_bit(kind));
                self.permits(ManaSpendRule::SpellTypesAny(mask))
            }
            ManaSpendRestriction::AbilityAny => {
                self.permits(ManaSpendRule::ActivatedAbilityOnly)
            }
            ManaSpendRestriction::AbilityTypesAny(types) => {
                if !matches!(self.purpose, SpendPurpose::ActivatedAbility) || types.is_empty() {
                    return false;
                }
                let mask = types
                    .iter()
                    .copied()
                    .fold(0u16, |acc, kind| acc | card_type_bit(kind));
                (self.card_types & mask) != 0
            }
            ManaSpendRestriction::KickedSpellOnly => self.allows_kicked_only(),
            ManaSpendRestriction::SpellSubtypesAny(subtypes) => {
                self.allows_spell_subtypes_any(subtypes)
            }
            ManaSpendRestriction::AbilitySubtypesAny(subtypes) => {
                self.allows_ability_subtypes_any(subtypes)
            }
            ManaSpendRestriction::ChosenMonocoloredSpell => false,
            ManaSpendRestriction::MonocoloredSpellOfColor(color) => {
                matches!(self.purpose, SpendPurpose::Spell)
                    && *color != ManaColor::Colorless
                    && self.colors == mana_color_bit(*color)
            }
            ManaSpendRestriction::AnyOf(restrictions) => {
                restrictions.iter().any(|item| self.permits_restriction(item))
            }
        }
    }

    pub(super) const fn permits(self, rule: ManaSpendRule) -> bool {
        match rule {
            ManaSpendRule::CreatureSpellOnly => self.allows_creature_only(),
            ManaSpendRule::NonartifactSpellProhibited => self.allows_nonartifact_prohibited(),
            ManaSpendRule::SpellTypesAny(mask) => {
                matches!(self.purpose, SpendPurpose::Spell) && (self.card_types & mask) != 0
            }
            ManaSpendRule::SpellColorsAny(mask) => {
                matches!(self.purpose, SpendPurpose::Spell) && (self.colors & mask) != 0
            }
            ManaSpendRule::CastFromZonesAny(mask) => {
                matches!(self.purpose, SpendPurpose::Spell)
                    && matches!(self.origin_zone, Some(origin) if (origin & mask) != 0)
            }
            ManaSpendRule::ActivatedAbilityOnly => {
                matches!(self.purpose, SpendPurpose::ActivatedAbility)
            }
            ManaSpendRule::SnowOnly => self.requires_snow,
        }
    }
}

/// Closed rule set for generalized mana spend restrictions.
#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
pub(super) enum ManaSpendRule {
    CreatureSpellOnly,
    NonartifactSpellProhibited,
    SpellTypesAny(u16),
    SpellColorsAny(u8),
    CastFromZonesAny(u8),
    ActivatedAbilityOnly,
    SnowOnly,
}

impl TryFrom<&ManaSpendRestriction> for ManaSpendRule {
    type Error = &'static str;

    fn try_from(value: &ManaSpendRestriction) -> Result<Self, Self::Error> {
        match value {
            ManaSpendRestriction::CreatureSpellOnly => Ok(Self::CreatureSpellOnly),
            ManaSpendRestriction::NonartifactSpellProhibited => {
                Ok(Self::NonartifactSpellProhibited)
            }
            ManaSpendRestriction::SpellTypesAny(types) => Ok(Self::SpellTypesAny(
                types
                    .iter()
                    .copied()
                    .fold(0u16, |acc, kind| acc | card_type_bit(kind)),
            )),
            ManaSpendRestriction::AbilityAny => Ok(Self::ActivatedAbilityOnly),
            ManaSpendRestriction::AbilityTypesAny(_) => Err(
                "AbilityTypesAny mana restriction is not representable in Copy ManaSpendRule",
            ),
            ManaSpendRestriction::KickedSpellOnly => Err(
                "KickedSpellOnly mana restriction is not representable in Copy ManaSpendRule",
            ),
            ManaSpendRestriction::SpellSubtypesAny(_) => Err(
                "SpellSubtypesAny mana restriction is not representable in Copy ManaSpendRule",
            ),
            ManaSpendRestriction::AbilitySubtypesAny(_) => Err(
                "AbilitySubtypesAny mana restriction is not representable in Copy ManaSpendRule",
            ),
            ManaSpendRestriction::ChosenMonocoloredSpell => Err(
                "ChosenMonocoloredSpell mana restriction is not representable in Copy ManaSpendRule",
            ),
            ManaSpendRestriction::MonocoloredSpellOfColor(_) => Err(
                "MonocoloredSpellOfColor mana restriction is not representable in Copy ManaSpendRule",
            ),
            ManaSpendRestriction::AnyOf(_) => {
                Err("AnyOf mana restriction is not representable in Copy ManaSpendRule")
            }
        }
    }
}

impl TryFrom<ManaSpendRestriction> for ManaSpendRule {
    type Error = &'static str;

    fn try_from(value: ManaSpendRestriction) -> Result<Self, Self::Error> {
        Self::try_from(&value)
    }
}

#[derive(Clone, Copy, Debug, Eq, Hash, PartialEq)]
pub(super) enum SpendScope {
    CreatureSpell,
    Other,
    Context(SpendContext),
    ExiledSpellAnyColor(SpendContext),
}

impl SpendScope {
    pub(super) const fn context(self) -> SpendContext {
        match self {
            Self::CreatureSpell => SpendContext::CREATURE_SPELL,
            Self::Other => SpendContext::OTHER,
            Self::Context(ctx) | Self::ExiledSpellAnyColor(ctx) => ctx,
        }
    }

    pub(super) const fn allows_restricted(self) -> bool {
        self.context().allows_creature_only()
    }

    pub(super) const fn permits_rule(self, rule: ManaSpendRule) -> bool {
        self.context().permits(rule)
    }

    pub(super) fn permits_restriction(self, restriction: &ManaSpendRestriction) -> bool {
        self.context().permits_restriction(restriction)
    }
}

/// Quote-only projection of the one State pool and its attributed restricted
/// and snow units. Snow tiers are tracked separately per restriction class so
/// snow+restricted intersections stay exact without double-counting.
#[derive(Clone, Copy, Debug, Eq, Hash, PartialEq)]
pub(super) struct Funds {
    // A payment window has one purpose. Its eligible restricted units share
    // a selectable tier, while unmatched lots can only satisfy reserve.
    bound_scope: Option<SpendScope>,
    unavailable: Pool,
    total: Pool,
    creature_only: Pool,
    snow_unrestricted: Pool,
    snow_creature_only: Pool,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct ScopedSpend {
    pub total: ManaBundle,
    pub creature_only: ManaBundle,
}

impl Funds {
    pub(super) fn ordinary(total: Pool) -> Self {
        Self {
            total,
            bound_scope: None,
            unavailable: [0; 6],
            creature_only: [0; 6],
            snow_unrestricted: [0; 6],
            snow_creature_only: [0; 6],
        }
    }

    pub(super) fn from_pool(total: ManaBundle, creature_only: ManaBundle) -> Result<Self, Error> {
        Self::from_pool_with_snow(total, creature_only, [0; 6], [0; 6])
    }

    pub(super) fn from_pool_with_snow(
        total: ManaBundle,
        creature_only: ManaBundle,
        snow_unrestricted: ManaBundle,
        snow_creature_only: ManaBundle,
    ) -> Result<Self, Error> {
        for color in 0..6 {
            let total_c = total[color];
            let restricted_c = creature_only[color];
            if restricted_c > total_c {
                return Err(Error::new(
                    ErrorCode::InvalidState,
                    "Restricted mana exceeds the actual pool",
                ));
            }
            if snow_creature_only[color] > restricted_c
                || snow_unrestricted[color] > total_c - restricted_c
            {
                return Err(Error::new(
                    ErrorCode::InvalidState,
                    "Snow mana attribution exceeds its corresponding pool tier",
                ));
            }
        }
        Ok(Self {
            total: total.map(i64::from),
            bound_scope: None,
            unavailable: [0; 6],
            creature_only: creature_only.map(i64::from),
            snow_unrestricted: snow_unrestricted.map(i64::from),
            snow_creature_only: snow_creature_only.map(i64::from),
        })
    }

    pub(super) fn bind_scope(
        mut self,
        scope: SpendScope,
        eligible: ManaBundle,
    ) -> Result<Self, Error> {
        for (color, units) in eligible.into_iter().enumerate() {
            let units = i64::from(units);
            if units > self.creature_only[color] || self.snow_creature_only[color] > units {
                return Err(Error::new(ErrorCode::InvalidState, "Invalid eligible mana tier"));
            }
            self.unavailable[color] = self.creature_only[color] - units;
            self.creature_only[color] = units;
        }
        self.bound_scope = Some(scope);
        Ok(self)
    }

    fn allows_tier(self, scope: SpendScope) -> bool {
        self.bound_scope.map_or_else(|| scope.allows_restricted(), |bound| bound == scope)
    }

    pub(super) fn has_eligible_restricted(self, scope: SpendScope) -> bool {
        self.allows_tier(scope) && self.creature_only != [0; 6]
    }

    pub(super) fn total(self) -> Pool {
        self.total
    }

    pub(super) fn has_restricted(self) -> bool {
        self.creature_only != [0; 6] || self.unavailable != [0; 6]
    }

    pub(super) fn snow_total(self) -> Pool {
        std::array::from_fn(|c| self.snow_unrestricted[c] + self.snow_creature_only[c])
    }

    pub(super) fn snow_spendable(self, scope: SpendScope, reserve: Pool) -> Option<Pool> {
        let allow_restricted = self.allows_tier(scope);
        let mut spendable = [0; 6];
        for (color, amount) in spendable.iter_mut().enumerate() {
            let reserve = reserve[color];
            if reserve < 0 || self.total[color] < reserve {
                return None;
            }
            let eligible = if allow_restricted {
                self.snow_unrestricted[color] + self.snow_creature_only[color]
            } else {
                self.snow_unrestricted[color]
            };
            *amount = eligible.min(self.total[color] - reserve);
        }
        Some(spendable)
    }

    fn unrestricted(self, color: usize) -> i64 {
        self.total[color] - self.creature_only[color] - self.unavailable[color]
    }

    /// Add only output actually computed by the shared mana production owner.
    /// The input is paid under the producer activation scope before its output.
    pub(super) fn after(
        self,
        input: Option<ManaColor>,
        lots: impl IntoIterator<Item = (ManaBundle, Option<ManaSpendRestriction>)>,
    ) -> Option<Self> {
        self.after_lots(
            input,
            lots.into_iter()
                .map(|(bundle, restriction)| (bundle, restriction, false)),
        )
    }

    pub(super) fn after_lots(
        mut self,
        input: Option<ManaColor>,
        lots: impl IntoIterator<Item = (ManaBundle, Option<ManaSpendRestriction>, bool)>,
    ) -> Option<Self> {
        if let Some(color) = input {
            let color = color.index();
            let unrestricted = self.unrestricted(color);
            if unrestricted == 0 {
                return None;
            }
            // Prefer consuming non-snow unrestricted units before snow unrestricted
            // units so snow provenance stays preserved whenever feasible.
            if self.snow_unrestricted[color] == unrestricted {
                self.snow_unrestricted[color] -= 1;
            }
            self.total[color] -= 1;
        }
        for (units, restriction, snow) in lots {
            let denied = restriction.as_ref().is_some_and(|rule| {
                self.bound_scope.map_or_else(
                    || *rule != ManaSpendRestriction::CreatureSpellOnly,
                    |scope| !scope.permits_restriction(rule),
                )
            });
            for (color, amount) in units.into_iter().enumerate() {
                let amount = i64::from(amount);
                self.total[color] = self.total[color].checked_add(amount)?;
                if self.total[color] > i64::from(u32::MAX) {
                    return None;
                }
                if denied {
                    self.unavailable[color] += amount;
                } else if restriction.is_some() {
                    self.creature_only[color] += amount;
                    if snow {
                        self.snow_creature_only[color] += amount;
                    }
                } else if snow {
                    self.snow_unrestricted[color] += amount;
                }
            }
        }
        Some(self)
    }

    /// Reserve is an exact aggregate to keep. An ineligible lot may be left
    /// to meet reserve, but it cannot contribute to the cost itself.
    pub(super) fn spendable(self, scope: SpendScope, reserve: Pool) -> Option<Pool> {
        let ctx = scope.context();
        let allow_restricted = self.allows_tier(scope);
        let mut spendable = [0; 6];
        for (color, amount) in spendable.iter_mut().enumerate() {
            let reserve = reserve[color];
            if reserve < 0 || self.total[color] < reserve {
                return None;
            }
            let eligible = if ctx.requires_snow {
                if allow_restricted {
                    self.snow_unrestricted[color] + self.snow_creature_only[color]
                } else {
                    self.snow_unrestricted[color]
                }
            } else if allow_restricted {
                self.total[color] - self.unavailable[color]
            } else {
                self.unrestricted(color)
            };
            *amount = eligible.min(self.total[color] - reserve);
        }
        Some(spendable)
    }

    /// Evaluate spendable units for an explicit general mana spend rule
    /// layered on top of the active `SpendScope`.
    pub(super) fn spendable_for_rule(
        self,
        scope: SpendScope,
        rule: ManaSpendRule,
        reserve: Pool,
    ) -> Option<Pool> {
        if !scope.permits_rule(rule) {
            return Some([0; 6]);
        }
        self.spendable(scope, reserve)
    }

    pub(super) fn satisfies(self, scope: SpendScope, demand: SolverDemand) -> bool {
        self.spendable(scope, demand.reserve).is_some_and(|pool| {
            SolverDemand {
                reserve: [0; 6],
                ..demand
            }
            .satisfied_by(pool)
        })
    }

    pub(super) fn satisfies_with_snow(
        self,
        scope: SpendScope,
        demand: SolverDemand,
        snow_required: i64,
    ) -> bool {
        if snow_required < 0 {
            return false;
        }
        if snow_required == 0 {
            return self.satisfies(scope, demand);
        }
        let Some(pool) = self.spendable(scope, demand.reserve) else {
            return false;
        };
        let Some(snow_pool) = self.snow_spendable(scope, demand.reserve) else {
            return false;
        };
        SolverDemand {
            reserve: [0; 6],
            ..demand
        }
        .satisfied_by_with_snow(pool, snow_pool, snow_required)
    }

    /// Allocate exact authenticated snow units from the surplus above `fixed`
    /// colored requirements without stealing from fixed colored pips.
    pub(super) fn allocate_snow(
        self,
        scope: SpendScope,
        spent: Pool,
        reserve: Pool,
        chosen: [Option<u32>; 6],
        fixed: Pool,
        snow_required: i64,
    ) -> Option<(ScopedSpend, ManaBundle, ManaBundle)> {
        if snow_required < 0 {
            return None;
        }
        let allocation = self.allocate(scope, spent, reserve, chosen)?;
        if scope.context().requires_snow {
            let total_spent: i128 = allocation.total.into_iter().map(i128::from).sum();
            if total_spent < i128::from(snow_required) {
                return None;
            }
            let snow_restricted = allocation.creature_only;
            let snow_ordinary = std::array::from_fn(|c| {
                allocation.total[c].saturating_sub(snow_restricted[c])
            });
            return Some((allocation, snow_ordinary, snow_restricted));
        }
        if snow_required == 0 {
            return Some((allocation, [0; 6], [0; 6]));
        }
        let mut extra_rem = [0i64; 6];
        for color in 0..6 {
            let extra = spent[color].checked_sub(fixed[color])?;
            if extra < 0 {
                return None;
            }
            extra_rem[color] = extra;
        }
        let mut remaining = snow_required;
        let mut snow_ordinary = [0u32; 6];
        let mut snow_restricted = [0u32; 6];
        // Prefer drawing snow units from unrestricted spent surplus first,
        // preserving restricted snow provenance when feasible.
        for color in [5, 0, 1, 2, 3, 4] {
            if remaining == 0 {
                break;
            }
            let ord_spent =
                i64::from(allocation.total[color].saturating_sub(allocation.creature_only[color]));
            let cap = ord_spent
                .min(self.snow_unrestricted[color])
                .min(extra_rem[color]);
            let take = remaining.min(cap);
            snow_ordinary[color] = u32::try_from(take).ok()?;
            extra_rem[color] -= take;
            remaining -= take;
        }
        for color in [5, 0, 1, 2, 3, 4] {
            if remaining == 0 {
                break;
            }
            let res_spent = i64::from(allocation.creature_only[color]);
            let cap = res_spent
                .min(self.snow_creature_only[color])
                .min(extra_rem[color]);
            let take = remaining.min(cap);
            snow_restricted[color] = u32::try_from(take).ok()?;
            extra_rem[color] -= take;
            remaining -= take;
        }
        if remaining != 0 {
            return None;
        }
        Some((allocation, snow_ordinary, snow_restricted))
    }

    pub(super) fn restricted_range(
        self,
        scope: SpendScope,
        color: usize,
        spent: i64,
    ) -> Option<(u32, u32)> {
        if spent < 0 {
            return None;
        }
        let ctx = scope.context();
        let (unrestricted, ceiling) = if ctx.requires_snow {
            (
                self.snow_unrestricted[color],
                if self.allows_tier(scope) {
                    self.snow_creature_only[color]
                } else {
                    0
                },
            )
        } else {
            (
                self.unrestricted(color),
                if self.allows_tier(scope) {
                    self.creature_only[color]
                } else {
                    0
                },
            )
        };
        let min = (spent - unrestricted).max(0);
        let max = spent.min(ceiling);
        if min > max {
            return None;
        }
        Some((u32::try_from(min).ok()?, u32::try_from(max).ok()?))
    }

    /// Leave the authoritative retirement of eligible lots to State.
    /// Default to spending eligible restricted units first, while explicit
    /// class counts preserve either spendable tier when the proof allows it.
    pub(super) fn allocate(
        self,
        scope: SpendScope,
        spent: Pool,
        reserve: Pool,
        chosen: [Option<u32>; 6],
    ) -> Option<ScopedSpend> {
        let allowed = self.spendable(scope, reserve)?;
        let mut total = [0; 6];
        let mut creature_only = [0; 6];
        for color in 0..6 {
            let amount = spent[color];
            if amount < 0 || amount > allowed[color] {
                return None;
            }
            let (min, max) = self.restricted_range(scope, color, amount)?;
            let restricted = chosen[color].unwrap_or(max);
            if !(min..=max).contains(&restricted) {
                return None;
            }
            total[color] = u32::try_from(amount).ok()?;
            creature_only[color] = restricted;
        }
        Some(ScopedSpend {
            total,
            creature_only,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const GREEN: usize = 4;
    const GREEN_UNIT: ManaBundle = [0, 0, 0, 0, 1, 0];
    const GREEN_I64: Pool = [0, 0, 0, 0, 1, 0];
    const SIMIC: ManaBundle = [0, 1, 0, 0, 1, 0];

    #[test]
    fn same_color_mana_preserves_scope_snow_and_reserve_for_funding_steps() {
        let rule = ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::SpellSubtypesAny(vec!["dragon".into()]),
            ManaSpendRestriction::AbilitySubtypesAny(vec!["dragon".into()]),
        ]);
        let spell = SpendContext::spell([CardType::Creature], [], Zone::Hand, false);
        let ability = SpendContext::activated_ability([CardType::Creature]);
        for (context, legal) in [
            (spell.with_subtypes(["dragon"]), true),
            (spell.with_subtypes(["elf"]), false),
            (ability.with_subtypes(["dragon"]), true),
            (ability.with_subtypes(["elf"]), false),
            (SpendContext::RESOLUTION, false),
        ] {
            let scope = SpendScope::Context(context);
            let funds = Funds::ordinary(GREEN_I64).bind_scope(scope, [0; 6]).unwrap()
                .after_lots(None, [(GREEN_UNIT, Some(rule.clone()), true)]).unwrap();
            assert_eq!(funds.total()[GREEN], 2);
            assert_eq!(funds.spendable(scope, [0; 6]).unwrap()[GREEN], if legal { 2 } else { 1 });
            assert_eq!(funds.snow_spendable(scope, [0; 6]).unwrap()[GREEN], i64::from(legal));
            assert_eq!(funds.spendable(scope, GREEN_I64).unwrap()[GREEN], 1);
            let mut explicit = [None; 6];
            explicit[GREEN] = Some(1);
            assert_eq!(funds.allocate(scope, GREEN_I64, [0; 6], explicit).is_some(), legal);
        }
    }

    #[test]
    fn creature_only_output_is_not_the_seed_of_a_paid_mana_activation() {
        let funds = Funds::from_pool(GREEN_UNIT, GREEN_UNIT).unwrap();
        let demand = SolverDemand {
            fixed: GREEN_I64,
            generic: 0,
            reserve: [0; 6],
        };
        assert!(funds.satisfies(SpendScope::CreatureSpell, demand));
        assert!(!funds.satisfies(SpendScope::Other, demand));
        assert!(
            funds
                .after(Some(ManaColor::Green), [(SIMIC, None)])
                .is_none()
        );
        let funded = funds.after(None, [(GREEN_UNIT, None)]).unwrap();
        let filtered = funded
            .after(Some(ManaColor::Green), [(SIMIC, None)])
            .unwrap();
        assert_eq!(
            filtered.spendable(SpendScope::Other, [0; 6]),
            Some(SIMIC.map(i64::from))
        );
        assert!(filtered.has_restricted());
    }

    #[test]
    fn choose_exact_tier_preserves_the_other_mana_without_changing_total_spend() {
        let funds = Funds::from_pool([0, 0, 0, 0, 2, 0], GREEN_UNIT).unwrap();
        let auto = funds
            .allocate(SpendScope::CreatureSpell, GREEN_I64, GREEN_I64, [None; 6])
            .unwrap();
        assert_eq!(auto.creature_only, GREEN_UNIT);
        let mut manual = [None; 6];
        manual[GREEN] = Some(0);
        let paid = funds
            .allocate(SpendScope::CreatureSpell, GREEN_I64, GREEN_I64, manual)
            .unwrap();
        assert_eq!(paid.total, auto.total);
        assert_eq!(paid.creature_only, [0; 6]);
        manual[GREEN] = Some(1);
        assert!(
            funds
                .allocate(SpendScope::Other, GREEN_I64, GREEN_I64, manual)
                .is_none()
        );
    }

    #[test]
    fn spend_context_evaluates_type_color_origin_ability_and_snow_rules() {
        let red_graveyard_creature = SpendScope::Context(SpendContext::spell(
            [CardType::Creature],
            [ManaColor::Red],
            Zone::Graveyard,
            false,
        ));
        assert!(red_graveyard_creature.allows_restricted());
        assert!(red_graveyard_creature.permits_rule(ManaSpendRule::CreatureSpellOnly));
        assert!(
            red_graveyard_creature
                .permits_rule(ManaSpendRule::SpellTypesAny(card_type_bit(CardType::Creature)))
        );
        assert!(
            !red_graveyard_creature
                .permits_rule(ManaSpendRule::SpellTypesAny(card_type_bit(CardType::Instant)))
        );
        assert!(
            red_graveyard_creature
                .permits_rule(ManaSpendRule::SpellColorsAny(mana_color_bit(ManaColor::Red)))
        );
        assert!(
            !red_graveyard_creature
                .permits_rule(ManaSpendRule::SpellColorsAny(mana_color_bit(ManaColor::Blue)))
        );
        assert!(
            red_graveyard_creature
                .permits_rule(ManaSpendRule::CastFromZonesAny(zone_bit(Zone::Graveyard)))
        );
        assert!(
            !red_graveyard_creature
                .permits_rule(ManaSpendRule::CastFromZonesAny(zone_bit(Zone::Hand)))
        );
        assert!(!red_graveyard_creature.permits_rule(ManaSpendRule::ActivatedAbilityOnly));
        assert!(!red_graveyard_creature.permits_rule(ManaSpendRule::SnowOnly));

        let ability_scope = SpendScope::Context(SpendContext::OTHER);
        assert!(ability_scope.permits_rule(ManaSpendRule::ActivatedAbilityOnly));
        assert!(!ability_scope.permits_rule(ManaSpendRule::CreatureSpellOnly));
        assert!(!ability_scope.permits_rule(ManaSpendRule::SpellColorsAny(0xff)));
    }

    #[test]
    fn snow_and_creature_only_tiers_stay_exact_under_intersection() {
        let funds =
            Funds::from_pool_with_snow([0, 0, 0, 0, 2, 0], GREEN_UNIT, [0; 6], GREEN_UNIT).unwrap();
        let snow_creature = SpendScope::Context(SpendContext::spell(
            [CardType::Creature],
            [ManaColor::Green],
            Zone::Hand,
            true,
        ));
        let snow_sorcery = SpendScope::Context(SpendContext::spell(
            [CardType::Sorcery],
            [ManaColor::Green],
            Zone::Hand,
            true,
        ));
        assert_eq!(funds.spendable(snow_creature, [0; 6]), Some(GREEN_I64));
        assert_eq!(funds.spendable(snow_sorcery, [0; 6]), Some([0; 6]));
        assert_eq!(
            funds.restricted_range(snow_creature, GREEN, 1),
            Some((1, 1))
        );
        assert!(
            funds
                .spendable_for_rule(
                    snow_creature,
                    ManaSpendRule::SpellTypesAny(card_type_bit(CardType::Creature)),
                    [0; 6],
                )
                .is_some_and(|pool| pool == GREEN_I64)
        );
        assert_eq!(
            funds.spendable_for_rule(
                snow_creature,
                ManaSpendRule::SpellTypesAny(card_type_bit(CardType::Artifact)),
                [0; 6],
            ),
            Some([0; 6])
        );
        // Producing a non-snow unrestricted unit lets a paid mana input consume
        // the non-snow unit without destroying snow attribution.
        let with_non_snow = Funds::from_pool_with_snow(
            [0, 0, 0, 0, 2, 0],
            [0; 6],
            GREEN_UNIT,
            [0; 6],
        )
        .unwrap();
        let after = with_non_snow
            .after_lots(Some(ManaColor::Green), [(SIMIC, None, false)])
            .unwrap();
        assert_eq!(after.snow_total(), GREEN_I64);
    }

    #[test]
    fn spell_types_any_restriction_matches_geosurge_and_paintmage() {
        let geosurge =
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact, CardType::Creature]);
        let paintmage =
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Instant, CardType::Sorcery]);

        let artifact = SpendScope::Context(SpendContext::spell(
            [CardType::Artifact],
            [],
            Zone::Hand,
            false,
        ));
        let creature = SpendScope::Context(SpendContext::spell(
            [CardType::Creature],
            [ManaColor::Red],
            Zone::Hand,
            false,
        ));
        let instant = SpendScope::Context(SpendContext::spell(
            [CardType::Instant],
            [ManaColor::Blue],
            Zone::Hand,
            false,
        ));
        let sorcery = SpendScope::Context(SpendContext::spell(
            [CardType::Sorcery],
            [ManaColor::Red],
            Zone::Hand,
            false,
        ));
        let enchantment = SpendScope::Context(SpendContext::spell(
            [CardType::Enchantment],
            [],
            Zone::Hand,
            false,
        ));
        let ability = SpendScope::Context(SpendContext::OTHER);

        assert!(artifact.permits_restriction(&geosurge));
        assert!(creature.permits_restriction(&geosurge));
        assert!(!instant.permits_restriction(&geosurge));
        assert!(!sorcery.permits_restriction(&geosurge));
        assert!(!enchantment.permits_restriction(&geosurge));
        assert!(!ability.permits_restriction(&geosurge));

        assert!(instant.permits_restriction(&paintmage));
        assert!(sorcery.permits_restriction(&paintmage));
        assert!(!artifact.permits_restriction(&paintmage));
        assert!(!creature.permits_restriction(&paintmage));
        assert!(!enchantment.permits_restriction(&paintmage));
        assert!(!ability.permits_restriction(&paintmage));

        assert_eq!(
            ManaSpendRule::try_from(geosurge),
            Ok(ManaSpendRule::SpellTypesAny(
                card_type_bit(CardType::Artifact) | card_type_bit(CardType::Creature)
            ))
        );
        assert_eq!(
            ManaSpendRule::try_from(paintmage),
            Ok(ManaSpendRule::SpellTypesAny(
                card_type_bit(CardType::Instant) | card_type_bit(CardType::Sorcery)
            ))
        );
    }

    #[test]
    fn any_of_and_new_leaf_restrictions_evaluate_safely() {
        let ability_or_creature = ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::CreatureSpellOnly,
            ManaSpendRestriction::AbilityAny,
        ]);
        let creature = SpendContext::spell([CardType::Creature], [], Zone::Hand, false);
        let instant = SpendContext::spell([CardType::Instant], [], Zone::Hand, false);
        let ability = SpendContext::OTHER;

        assert!(creature.permits_restriction(&ability_or_creature));
        assert!(ability.permits_restriction(&ability_or_creature));
        assert!(!instant.permits_restriction(&ability_or_creature));

        assert!(ability.permits_restriction(&ManaSpendRestriction::AbilityAny));
        assert!(!creature.permits_restriction(&ManaSpendRestriction::AbilityAny));

        assert!(!creature.permits_restriction(&ManaSpendRestriction::KickedSpellOnly));
        assert!(
            !creature.permits_restriction(&ManaSpendRestriction::SpellSubtypesAny(vec![
                "elf".to_string()
            ]))
        );

        let kicked_elf = creature.with_kicked(true).with_subtypes(["Elf", "Druid"]);
        let kicked_ability = ability.with_kicked(true).with_subtypes(["elf"]);
        assert!(kicked_elf.permits_restriction(&ManaSpendRestriction::KickedSpellOnly));
        assert!(!kicked_ability.permits_restriction(&ManaSpendRestriction::KickedSpellOnly));
        assert!(kicked_elf.permits_restriction(&ManaSpendRestriction::SpellSubtypesAny(vec![
            "elf".to_string()
        ])));
        assert!(!kicked_elf.permits_restriction(&ManaSpendRestriction::SpellSubtypesAny(vec![
            "goblin".to_string()
        ])));
        assert!(!kicked_ability.permits_restriction(&ManaSpendRestriction::SpellSubtypesAny(vec![
            "elf".to_string()
        ])));

        assert_eq!(
            ManaSpendRule::try_from(ManaSpendRestriction::AbilityAny),
            Ok(ManaSpendRule::ActivatedAbilityOnly)
        );
        assert!(ManaSpendRule::try_from(ManaSpendRestriction::KickedSpellOnly).is_err());
        assert!(
            ManaSpendRule::try_from(ManaSpendRestriction::SpellSubtypesAny(vec![
                "elf".to_string()
            ]))
            .is_err()
        );
        assert!(ManaSpendRule::try_from(ability_or_creature).is_err());
    }

    #[test]
    fn ability_types_any_and_artifact_union_evaluate_strictly() {
        let ability_artifact = ManaSpendRestriction::AbilityTypesAny(vec![CardType::Artifact]);
        let cargo_ship = ManaSpendRestriction::AnyOf(vec![
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact]),
            ManaSpendRestriction::AbilityTypesAny(vec![CardType::Artifact]),
        ]);

        let artifact_spell = SpendContext::spell([CardType::Artifact], [], Zone::Hand, false);
        let creature_spell = SpendContext::spell([CardType::Creature], [], Zone::Hand, false);
        let artifact_ability = SpendContext::activated_ability([CardType::Artifact]);
        let artifact_creature_ability =
            SpendContext::activated_ability([CardType::Artifact, CardType::Creature]);
        let creature_ability = SpendContext::activated_ability([CardType::Creature]);
        let unknown_ability = SpendContext::OTHER;
        let resolution = SpendContext::RESOLUTION;

        // AbilityTypesAny([Artifact]) accepts only activated abilities of artifact sources.
        assert!(artifact_ability.permits_restriction(&ability_artifact));
        assert!(artifact_creature_ability.permits_restriction(&ability_artifact));
        assert!(!creature_ability.permits_restriction(&ability_artifact));
        assert!(!unknown_ability.permits_restriction(&ability_artifact));
        assert!(!artifact_spell.permits_restriction(&ability_artifact));
        assert!(!creature_spell.permits_restriction(&ability_artifact));
        assert!(!resolution.permits_restriction(&ability_artifact));

        // Cargo Ship / Oaken Siren union: artifact spell OR ability of an artifact.
        assert!(artifact_spell.permits_restriction(&cargo_ship));
        assert!(artifact_ability.permits_restriction(&cargo_ship));
        assert!(artifact_creature_ability.permits_restriction(&cargo_ship));
        assert!(!creature_spell.permits_restriction(&cargo_ship));
        assert!(!creature_ability.permits_restriction(&cargo_ship));
        assert!(!unknown_ability.permits_restriction(&cargo_ship));
        assert!(!resolution.permits_restriction(&cargo_ship));

        assert!(ManaSpendRule::try_from(ability_artifact).is_err());
        assert!(ManaSpendRule::try_from(cargo_ship).is_err());
    }

    #[test]
    fn ability_subtypes_any_and_subtype_union_evaluate_strictly() {
        let ability_dragon = ManaSpendRestriction::AbilitySubtypesAny(vec!["dragon".to_string()]);
        let union = ManaSpendRestriction::AnyOf(vec![
            ability_dragon.clone(),
            ManaSpendRestriction::SpellSubtypesAny(vec!["dragon".to_string()]),
        ]);

        let dragon_spell = SpendContext::spell([CardType::Creature], [], Zone::Hand, false)
            .with_subtypes(["Dragon"]);
        let elf_spell = SpendContext::spell([CardType::Creature], [], Zone::Hand, false)
            .with_subtypes(["Elf"]);
        let dragon_ability =
            SpendContext::activated_ability([CardType::Creature]).with_subtypes(["Dragon"]);
        let elf_ability =
            SpendContext::activated_ability([CardType::Creature]).with_subtypes(["Elf"]);

        assert!(dragon_ability.permits_restriction(&ability_dragon));
        assert!(!elf_ability.permits_restriction(&ability_dragon));
        assert!(!dragon_spell.permits_restriction(&ability_dragon));

        assert!(dragon_spell.permits_restriction(&union));
        assert!(dragon_ability.permits_restriction(&union));
        assert!(!elf_spell.permits_restriction(&union));
        assert!(!elf_ability.permits_restriction(&union));
        assert!(!SpendContext::OTHER.permits_restriction(&union));
        assert!(ManaSpendRule::try_from(ability_dragon).is_err());
        assert!(ManaSpendRule::try_from(union).is_err());
    }

    #[test]
    fn monocolored_spell_of_color_restriction_enforces_exact_single_color() {
        let unbound = ManaSpendRestriction::ChosenMonocoloredSpell;
        let red_only = ManaSpendRestriction::MonocoloredSpellOfColor(ManaColor::Red);

        let mono_red = SpendContext::spell(
            [CardType::Creature],
            [ManaColor::Red],
            Zone::Hand,
            false,
        );
        let mono_blue = SpendContext::spell(
            [CardType::Instant],
            [ManaColor::Blue],
            Zone::Hand,
            false,
        );
        let gruul = SpendContext::spell(
            [CardType::Creature],
            [ManaColor::Red, ManaColor::Green],
            Zone::Hand,
            false,
        );
        let colorless = SpendContext::spell([CardType::Artifact], [], Zone::Hand, false);
        let ability = SpendContext::activated_ability([CardType::Artifact]);

        assert!(mono_red.permits_restriction(&red_only));
        assert!(!mono_blue.permits_restriction(&red_only));
        assert!(!gruul.permits_restriction(&red_only));
        assert!(!colorless.permits_restriction(&red_only));
        assert!(!ability.permits_restriction(&red_only));
        assert!(!mono_red.permits_restriction(&unbound));
        assert!(ManaSpendRule::try_from(unbound).is_err());
        assert!(ManaSpendRule::try_from(red_only).is_err());
    }
}
