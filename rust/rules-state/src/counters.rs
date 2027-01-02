//! Check exact counter transitions before applying the whole final batch.

use crate::ext_prelude::*;
use std::collections::{BTreeMap, BTreeSet};

use super::{Card, CounterTimestampSemantics, ObjectRef, State, StateError, Zone};
use crate::host::CounterAmountUpdate;
use np_rules_state_data::artifacts::CounterKind;

fn counter_name(kind: CounterKind) -> &'static str {
    kind.name()
}

struct CounterLane {
    amount: u32,
    last_placement: Option<usize>,
}

pub trait StateCountersExt: Sized {
    fn time_counter_cohort(&self, actor: Option<crate::SeatId>) -> Vec<ObjectRef>;
}

impl StateCountersExt for State {
    fn time_counter_cohort(&self, actor: Option<crate::SeatId>) -> Vec<ObjectRef> {
        let mut subjects = self.cards().filter(|card| {
            card.counters.get(CounterKind::Time.name()).is_some_and(|&count| count > 0)
                && match card.zone {
                    Zone::Battlefield => !card.phased_out && actor.is_none_or(|seat| card.controller == seat),
                    Zone::Exile => !card.face_down && actor.is_none_or(|seat| card.owner == seat)
                        && self.has_live_suspended(card.owner, card.reference()),
                    _ => false,
                }
        }).map(|card| card.reference()).collect::<Vec<_>>();
        subjects.sort_unstable();
        subjects
    }
}

pub trait StateCountersExt2: Sized {
    fn counter_subject_is_live(&self, card: &Card, counter: CounterKind) -> bool;
    fn supports_counter_kind(&self, counter: CounterKind) -> bool;
    fn counter_timestamp(&self, object: ObjectRef, counter: CounterKind) -> Result<Option<u64>, StateError>;
    fn has_counter(&self, object: ObjectRef, name: &str) -> bool;
    fn has_stun_counter(&self, object: ObjectRef) -> bool;
    fn has_finality_counter(&self, object: ObjectRef) -> bool;
    fn has_shield_counter(&self, object: ObjectRef) -> bool;
    fn has_age_counter(&self, object: ObjectRef) -> bool;
    fn has_plus_one_counter(&self, object: ObjectRef) -> bool;
    fn has_minus_one_counter(&self, object: ObjectRef) -> bool;
    fn has_time_counter(&self, object: ObjectRef) -> bool;
    fn has_lore_counter(&self, object: ObjectRef) -> bool;
    fn has_loyalty_counter(&self, object: ObjectRef) -> bool;
    fn has_charge_counter(&self, object: ObjectRef) -> bool;
    fn has_fate_counter(&self, object: ObjectRef) -> bool;
    fn has_oil_counter(&self, object: ObjectRef) -> bool;
    fn has_any_counter(&self, object: ObjectRef) -> bool;
    fn has_defense_counter(&self, object: ObjectRef) -> bool;
    fn has_page_counter(&self, object: ObjectRef) -> bool;
    fn has_quest_counter(&self, object: ObjectRef) -> bool;
    fn has_verse_counter(&self, object: ObjectRef) -> bool;
    fn has_storage_counter(&self, object: ObjectRef) -> bool;
    fn has_ice_counter(&self, object: ObjectRef) -> bool;
    fn has_blaze_counter(&self, object: ObjectRef) -> bool;
    fn has_spore_counter(&self, object: ObjectRef) -> bool;
    fn has_level_counter(&self, object: ObjectRef) -> bool;
    fn has_brick_counter(&self, object: ObjectRef) -> bool;
    fn is_monstrous(&self, object: ObjectRef) -> bool;
    fn is_renowned(&self, object: ObjectRef) -> bool;
    fn is_saddled(&self, object: ObjectRef) -> bool;
    fn monstrous_value(&self, object: ObjectRef) -> Result<Option<u32>, StateError>;
    fn has_keyword_counter(&self, object: ObjectRef, keyword: np_rules_state_data::artifacts::instruction::CounterKeyword) -> bool;
    fn has_keyword_counter_for(&self, object: ObjectRef, keyword: np_rules_state_data::artifacts::Keyword) -> bool;
    fn remove_all_counters(&mut self, object: ObjectRef) -> Result<BTreeMap<String, u32>, StateError>;
    fn remove_counters_of_name(&mut self, object: ObjectRef, name: &str, max_amount: u32) -> Result<u32, StateError>;
    fn move_counters(&mut self, source: ObjectRef, destination: ObjectRef, name: &str, amount: u32) -> Result<u32, StateError>;
    fn move_all_counters(&mut self, source: ObjectRef, destination: ObjectRef) -> Result<BTreeMap<String, u32>, StateError>;
    fn commit_counter_amounts(&mut self, updates: &[CounterAmountUpdate]) -> Result<(), StateError>;
    fn commit_ordered_counter_amounts(&mut self, updates: &[CounterAmountUpdate]) -> Result<(), StateError>;
    fn validate_permanent_counter_timestamps(&self, card: &Card) -> Result<(), StateError>;
}

impl StateCountersExt2 for State {
    fn counter_subject_is_live(&self, card: &Card, counter: CounterKind) -> bool {
        if card.zone == Zone::Battlefield {
            return !card.phased_out;
        }
        counter == CounterKind::Time
            && card.zone == Zone::Exile
            && self.has_live_suspended(card.owner, card.reference())
            && self.exile_designation(card.reference()).is_some_and(|row| row.action_event.is_some())
    }
    fn supports_counter_kind(&self, counter: CounterKind) -> bool {
        match counter {
            CounterKind::PlusOnePlusOne
            | CounterKind::MinusOneMinusOne
            | CounterKind::Page
            | CounterKind::Stun
            | CounterKind::Loyalty
            | CounterKind::Lore
            | CounterKind::Charge
            | CounterKind::Fate
            | CounterKind::Oil
            | CounterKind::Time
            | CounterKind::Finality
            | CounterKind::Quest
            | CounterKind::Age
            | CounterKind::Verse
            | CounterKind::Storage
            | CounterKind::Ice
            | CounterKind::Blaze
            | CounterKind::Spore
            | CounterKind::Level
            | CounterKind::Defense
            | CounterKind::Intervention
            | CounterKind::Hour
            | CounterKind::Doom
            | CounterKind::Resonance
            | CounterKind::Omen
            | CounterKind::Ore
            | CounterKind::Task
            | CounterKind::Reprieve
            | CounterKind::Soul
            | CounterKind::Mining
            | CounterKind::Film
            | CounterKind::Javelin
            | CounterKind::Growth
            | CounterKind::Polyp
            | CounterKind::Brick
            | CounterKind::Arrowhead
            | CounterKind::Sleight
            | CounterKind::Shell
            | CounterKind::Credit
            | CounterKind::Net
            | CounterKind::Cage
            | CounterKind::Dream
            | CounterKind::Wish
            | CounterKind::Healing
            | CounterKind::Tide
            | CounterKind::Fade
            | CounterKind::Depletion
            | CounterKind::Slumber
            | CounterKind::Coin
            | CounterKind::Bounty
            | CounterKind::Slime
            | CounterKind::Divinity
            | CounterKind::PlusTwoPlusTwo
            | CounterKind::Corpse
            | CounterKind::PlusOnePlusZero
            | CounterKind::Fire
            | CounterKind::Strife
            | CounterKind::Feather
            | CounterKind::Ki
            | CounterKind::Book
            | CounterKind::PlusZeroPlusOne
            | CounterKind::MinusZeroMinusOne
            | CounterKind::Hoofprint
            | CounterKind::Suspect
            | CounterKind::Unity
            | CounterKind::Petal
            | CounterKind::Burden
            | CounterKind::Rev
            | CounterKind::Acorn
            | CounterKind::Incubation
            | CounterKind::Vitality
            | CounterKind::Foreshadow
            | CounterKind::Carrion
            | CounterKind::Stash
            | CounterKind::Nest
            | CounterKind::Blessing
            | CounterKind::Crystal
            | CounterKind::Pressure
            | CounterKind::Gold
            | CounterKind::Devotion
            | CounterKind::Fuse
            | CounterKind::Palliation
            | CounterKind::Gem
            | CounterKind::Feeding
            | CounterKind::Scream
            | CounterKind::Study
            | CounterKind::Enlightened
            | CounterKind::MinusTwoMinusTwo
            | CounterKind::Supply
            | CounterKind::Story
            | CounterKind::Blight
            | CounterKind::Point
            | CounterKind::Revival
            | CounterKind::Loot
            | CounterKind::Fellowship
            | CounterKind::Plague
            | CounterKind::Tower
            | CounterKind::Soot
            | CounterKind::Landmark
            | CounterKind::Descent
            | CounterKind::Ribbon
            | CounterKind::Night
            | CounterKind::Invitation
            | CounterKind::PlusOnePlusTwo
            | CounterKind::Chorus
            | CounterKind::Muster
            | CounterKind::Shadow
            | CounterKind::Knowledge
            | CounterKind::Rally
            | CounterKind::Exalted
            | CounterKind::Hone
            | CounterKind::MinusZeroMinusTwo
            | CounterKind::Decayed => true,
            CounterKind::Shield => {
                self.rules_profile().edition() == super::RulesEdition::StateAuthority
            }
            CounterKind::Keyword(_) => {
                self.rules_profile().edition() == super::RulesEdition::StateAuthority
                    || self.rules_profile().state_modes().counter_timestamps
                        == CounterTimestampSemantics::KeywordOnly
            }
        }
    }
    fn counter_timestamp(&self, object: ObjectRef, counter: CounterKind) -> Result<Option<u64>, StateError> {
        Ok(self
            .object(object)?
            .counter_timestamps
            .get(counter_name(counter))
            .copied())
    }
    fn has_counter(&self, object: ObjectRef, name: &str) -> bool {
        self.counter_count(object, name)
            .is_ok_and(|count| count > 0)
    }
    fn has_stun_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "stun")
    }
    fn has_finality_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "finality")
    }
    fn has_shield_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "shield")
    }
    fn has_age_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "age")
    }
    fn has_plus_one_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "+1/+1")
    }
    fn has_minus_one_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "-1/-1")
    }
    fn has_time_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "time")
    }
    fn has_lore_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "lore")
    }
    fn has_loyalty_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "loyalty")
    }
    fn has_charge_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "charge")
    }
    fn has_fate_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "fate")
    }
    fn has_oil_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "oil")
    }
    fn has_any_counter(&self, object: ObjectRef) -> bool {
        self.object(object)
            .is_ok_and(|card| card.counters.values().any(|&count| count > 0))
    }
    fn has_defense_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "defense")
    }
    fn has_page_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "page")
    }
    fn has_quest_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "quest")
    }
    fn has_verse_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "verse")
    }
    fn has_storage_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "storage")
    }
    fn has_ice_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "ice")
    }
    fn has_blaze_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "blaze")
    }
    fn has_spore_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "spore")
    }
    fn has_level_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, "level")
    }
    fn has_brick_counter(&self, object: ObjectRef) -> bool {
        self.has_counter(object, CounterKind::Brick.name())
    }
    fn is_monstrous(&self, object: ObjectRef) -> bool {
        self.object(object)
            .is_ok_and(|card| card.permanent_statuses().monstrous_value.is_some())
    }
    fn is_renowned(&self, object: ObjectRef) -> bool {
        self.object(object)
            .is_ok_and(|card| card.permanent_statuses().renowned)
    }
    fn is_saddled(&self, object: ObjectRef) -> bool {
        self.object(object)
            .is_ok_and(|card| card.permanent_statuses().saddled)
    }
    fn monstrous_value(&self, object: ObjectRef) -> Result<Option<u32>, StateError> {
        Ok(self.object(object)?.permanent_statuses().monstrous_value)
    }
    fn has_keyword_counter(&self, object: ObjectRef, keyword: np_rules_state_data::artifacts::instruction::CounterKeyword) -> bool {
        self.has_counter(object, keyword.name())
    }
    fn has_keyword_counter_for(&self, object: ObjectRef, keyword: np_rules_state_data::artifacts::Keyword) -> bool {
        use np_rules_state_data::artifacts::Keyword;
        use np_rules_state_data::artifacts::instruction::CounterKeyword;

        let counter_keyword = match keyword {
            Keyword::Flying => Some(CounterKeyword::Flying),
            Keyword::FirstStrike => Some(CounterKeyword::FirstStrike),
            Keyword::DoubleStrike => Some(CounterKeyword::DoubleStrike),
            Keyword::Deathtouch => Some(CounterKeyword::Deathtouch),
            Keyword::Haste => Some(CounterKeyword::Haste),
            Keyword::Hexproof => Some(CounterKeyword::Hexproof),
            Keyword::Indestructible => Some(CounterKeyword::Indestructible),
            Keyword::Lifelink => Some(CounterKeyword::Lifelink),
            Keyword::Menace => Some(CounterKeyword::Menace),
            Keyword::Reach => Some(CounterKeyword::Reach),
            Keyword::Trample => Some(CounterKeyword::Trample),
            Keyword::Vigilance => Some(CounterKeyword::Vigilance),
            Keyword::Defender
            | Keyword::Shroud
            | Keyword::Phasing
            | Keyword::Banding
            | Keyword::Annihilator
            | Keyword::BattleCry
            | Keyword::Cascade
            | Keyword::Changeling
            | Keyword::Convoke
            | Keyword::Decayed
            | Keyword::Delve
            | Keyword::Dethrone
            | Keyword::Devoid
            | Keyword::Exalted
            | Keyword::Extort
            | Keyword::Fear
            | Keyword::Flanking
            | Keyword::Flash
            | Keyword::Forestwalk
            | Keyword::Horsemanship
            | Keyword::Infect
            | Keyword::Intimidate
            | Keyword::Islandwalk
            | Keyword::ArtifactLandwalk
            | Keyword::LegendaryLandwalk
            | Keyword::Desertwalk
            | Keyword::NonbasicLandwalk
            | Keyword::SnowForestwalk
            | Keyword::SnowLandwalk
            | Keyword::SnowSwampwalk
            | Keyword::Melee
            | Keyword::Modular
            | Keyword::Mountainwalk
            | Keyword::Myriad
            | Keyword::Persist
            | Keyword::Plainswalk
            | Keyword::Protection
            | Keyword::Prowess
            | Keyword::Rebound
            | Keyword::Riot
            | Keyword::Shadow
            | Keyword::Skulk
            | Keyword::SplitSecond
            | Keyword::Storm
            | Keyword::Sunburst
            | Keyword::Swampwalk
            | Keyword::Toxic
            | Keyword::Training
            | Keyword::Undying
            | Keyword::Ward
            | Keyword::Wither => None,
        };
        counter_keyword.is_some_and(|kw| self.has_keyword_counter(object, kw))
    }
    fn remove_all_counters(&mut self, object: ObjectRef) -> Result<BTreeMap<String, u32>, StateError> {
        let card = self.object(object)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(StateError::InvalidMutation("counter subject is not a present permanent"));
        }
        let card = self.object_mut(object).expect("checked counter subject");
        card.counter_timestamps.clear();
        Ok(std::mem::take(&mut card.counters))
    }
    fn remove_counters_of_name(&mut self, object: ObjectRef, name: &str, max_amount: u32) -> Result<u32, StateError> {
        let canonical = validated_counter_name(name)?;
        let card = self.object(object)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(StateError::InvalidMutation("counter subject is not a present permanent"));
        }
        let before = card.counters.get(&canonical).copied().unwrap_or(0);
        let removed = before.min(max_amount);
        if removed == 0 {
            return Ok(0);
        }
        let after = before - removed;
        let card = self.object_mut(object).expect("checked counter subject");
        if after == 0 {
            card.counters.remove(&canonical);
            card.counter_timestamps.remove(&canonical);
        } else {
            card.counters.insert(canonical, after);
        }
        Ok(removed)
    }
    fn move_counters(&mut self, source: ObjectRef, destination: ObjectRef, name: &str, amount: u32) -> Result<u32, StateError> {
        let canonical = validated_counter_name(name)?;
        let src = self.object(source)?;
        let dst = self.object(destination)?;
        if src.zone != Zone::Battlefield
            || src.phased_out
            || dst.zone != Zone::Battlefield
            || dst.phased_out
        {
            return Err(StateError::InvalidMutation("counter transfer subjects must be present permanents"));
        }
        if amount == 0 {
            return Ok(0);
        }
        if let Some(kind) = CounterKind::for_name(&canonical) {
            if !self.supports_counter_kind(kind) {
                return Err(StateError::Unsupported("this counter has no owner under the current rules profile"));
            }
            let src_before = self
                .object(source)?
                .counters
                .get(counter_name(kind))
                .copied()
                .unwrap_or(0);
            if src_before < amount {
                return Err(StateError::InvalidMutation("insufficient counters to move"));
            }
            if source == destination {
                let mid = src_before - amount;
                self.commit_ordered_counter_amounts(&[
                    CounterAmountUpdate {
                        object: source,
                        counter: kind,
                        before: src_before,
                        after: mid,
                    },
                    CounterAmountUpdate {
                        object: source,
                        counter: kind,
                        before: mid,
                        after: src_before,
                    },
                ])?;
            } else {
                let dst_before = self
                    .object(destination)?
                    .counters
                    .get(counter_name(kind))
                    .copied()
                    .unwrap_or(0);
                let dst_after = dst_before
                    .checked_add(amount)
                    .ok_or(StateError::Limit("counters"))?;
                self.commit_counter_amounts(&[
                    CounterAmountUpdate {
                        object: source,
                        counter: kind,
                        before: src_before,
                        after: src_before - amount,
                    },
                    CounterAmountUpdate {
                        object: destination,
                        counter: kind,
                        before: dst_before,
                        after: dst_after,
                    },
                ])?;
            }
            return Ok(amount);
        }
        if is_player_counter_name(&canonical) {
            return Err(StateError::Unsupported("player counters cannot be moved between permanents"));
        }
        Err(StateError::Unsupported(
            "this counter has no native transfer owner",
        ))
    }
    fn move_all_counters(&mut self, source: ObjectRef, destination: ObjectRef) -> Result<BTreeMap<String, u32>, StateError> {
        let src = self.object(source)?;
        let dst = self.object(destination)?;
        if src.zone != Zone::Battlefield
            || src.phased_out
            || dst.zone != Zone::Battlefield
            || dst.phased_out
        {
            return Err(StateError::InvalidMutation("counter transfer subjects must be present permanents"));
        }
        let snapshot = src.counters.clone();
        if snapshot.is_empty() {
            return Ok(BTreeMap::new());
        }
        let semantics = self.rules_profile().state_modes().counter_timestamps;
        let mut stamped_keys = Vec::new();
        for (name, &amount) in &snapshot {
            if amount == 0 {
                return Err(StateError::InvalidSnapshot("zero counter count on source"));
            }
            let kind = CounterKind::for_name(name).ok_or(StateError::Unsupported(
                "this counter has no native transfer owner",
            ))?;
            if !self.supports_counter_kind(kind) {
                return Err(StateError::Unsupported("this counter has no owner under the current rules profile"));
            }
            if source != destination {
                dst.counters
                    .get(name)
                    .copied()
                    .unwrap_or(0)
                    .checked_add(amount)
                    .ok_or(StateError::Limit("counters"))?;
            }
            if stamps_counter(semantics, kind) {
                stamped_keys.push(name.clone());
            }
        }
        self.check_zone_timestamps(stamped_keys.len())?;
        let mut stamps = BTreeMap::new();
        for name in stamped_keys {
            let stamp = self.next_timestamp().expect("reserved counter timestamp");
            stamps.insert(name, stamp);
        }
        if source == destination {
            let card = self.object_mut(source).expect("checked counter subject");
            for (name, stamp) in stamps {
                card.counter_timestamps.insert(name, stamp);
            }
            return Ok(snapshot);
        }
        let src = self.object_mut(source).expect("checked counter source");
        src.counters.clear();
        src.counter_timestamps.clear();
        let dst = self
            .object_mut(destination)
            .expect("checked counter destination");
        for (name, amount) in &snapshot {
            let next = dst.counters.get(name).copied().unwrap_or(0) + *amount;
            dst.counters.insert(name.clone(), next);
            if let Some(&stamp) = stamps.get(name) {
                dst.counter_timestamps.insert(name.clone(), stamp);
            }
        }
        Ok(snapshot)
    }
    fn commit_counter_amounts(&mut self, updates: &[CounterAmountUpdate]) -> Result<(), StateError> {
        let mut seen = BTreeSet::new();
        for update in updates {
            if !seen.insert((update.object, counter_name(update.counter))) {
                return Err(StateError::InvalidMutation("counter batch repeats a final subject and kind"));
            }
        }
        self.commit_ordered_counter_amounts(updates)
    }
    fn commit_ordered_counter_amounts(&mut self, updates: &[CounterAmountUpdate]) -> Result<(), StateError> {
        let semantics = self.rules_profile().state_modes().counter_timestamps;
        let mut lanes: BTreeMap<_, CounterLane> = BTreeMap::new();
        for (index, update) in updates.iter().enumerate() {
            let subject = self.object(update.object)?;
            let name = counter_name(update.counter);
            if !self.supports_counter_kind(update.counter) {
                return Err(StateError::Unsupported("this counter has no owner under the current rules profile"));
            }
            if !self.counter_subject_is_live(subject, update.counter) {
                return Err(StateError::InvalidMutation("counter subject is not a present permanent"));
            }
            let lane = (update.object, name);
            let initial = subject.counters.get(name).copied().unwrap_or(0);
            if lanes.get(&lane).map_or(initial, |lane| lane.amount) != update.before {
                return Err(StateError::InvalidMutation("counter amount changed before commit"));
            }
            if update.before == update.after {
                continue;
            }
            let lane = lanes.entry(lane).or_insert(CounterLane {
                amount: initial,
                last_placement: None,
            });
            lane.amount = update.after;
            if update.after == 0 {
                lane.last_placement = None;
            } else if subject.zone == Zone::Battlefield
                && update.after > update.before && stamps_counter(semantics, update.counter)
            {
                lane.last_placement = Some(index);
            }
        }

        let mut ordered: Vec<_> = lanes
            .iter()
            .filter_map(|(&key, lane)| lane.last_placement.map(|index| (index, key)))
            .collect();
        ordered.sort_unstable_by_key(|&(index, _)| index);
        self.check_zone_timestamps(ordered.len())?;
        let stamps: BTreeMap<_, _> = ordered
            .into_iter()
            .map(|(_, key)| {
                (
                    key,
                    self.next_timestamp().expect("reserved counter timestamp"),
                )
            })
            .collect();

        for ((object, name), lane) in lanes {
            let card = self.object_mut(object).expect("checked counter subject");
            if lane.amount == 0 {
                card.counters.remove(name);
                card.counter_timestamps.remove(name);
            } else {
                card.counters.insert(name.into(), lane.amount);
                if let Some(&stamp) = stamps.get(&(object, name)) {
                    card.counter_timestamps.insert(name.into(), stamp);
                }
            }
        }
        Ok(())
    }
    fn validate_permanent_counter_timestamps(&self, card: &Card) -> Result<(), StateError> {
        let semantics = self.rules_profile().state_modes().counter_timestamps;
        if !card.counter_timestamps.is_empty()
            && (card.zone != Zone::Battlefield
                || card.counter_timestamps.iter().any(|(name, stamp)| {
                    let allowed = semantics == CounterTimestampSemantics::AllCounters
                        || CounterKind::for_name(name)
                            .is_some_and(|kind| stamps_counter(semantics, kind));
                    !allowed
                        || *stamp == 0
                        || *stamp > self.timestamp
                        || !card.counters.contains_key(name)
                }))
        {
            return Err(StateError::InvalidSnapshot("invalid permanent counter timestamp"));
        }
        Ok(())
    }
}

pub(super) fn canonical_counter_name(name: &str) -> String {
    let normalized = name
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase();
    let stem = normalized
        .strip_suffix(" counters")
        .or_else(|| normalized.strip_suffix(" counter"))
        .filter(|prefix| !prefix.is_empty())
        .unwrap_or(&normalized);
    match stem {
        "first_strike" | "first-strike" => "first strike".to_owned(),
        "double_strike" | "double-strike" => "double strike".to_owned(),
        "plus_one_plus_one" => "+1/+1".to_owned(),
        "minus_one_minus_one" => "-1/-1".to_owned(),
        _ => stem.to_owned(),
    }
}

pub fn is_player_counter_name(name: &str) -> bool {
    use super::PlayerCounterName;
    matches!(
        canonical_counter_name(name).as_str(),
        PlayerCounterName::POISON
            | PlayerCounterName::ENERGY
            | PlayerCounterName::RAD
            | PlayerCounterName::EXPERIENCE
            | PlayerCounterName::TICKET
            | PlayerCounterName::ACORN
    )
}

fn validated_counter_name(name: &str) -> Result<String, StateError> {
    if name.chars().any(char::is_control) {
        return Err(StateError::InvalidMutation("counter name contains control characters"));
    }
    let canonical = canonical_counter_name(name);
    if canonical.is_empty() {
        return Err(StateError::InvalidMutation("counter name is empty"));
    }
    Ok(canonical)
}

fn stamps_counter(semantics: CounterTimestampSemantics, counter: CounterKind) -> bool {
    match semantics {
        CounterTimestampSemantics::Unstamped => false,
        CounterTimestampSemantics::KeywordOnly => matches!(counter, CounterKind::Keyword(_)),
        CounterTimestampSemantics::AllCounters => true,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_rules_state_data::artifacts::instruction::CounterKeyword;
    use crate::{FixtureCard, ObjectKind, SeatId};

    fn permanent(state: &mut State, owner: SeatId) -> ObjectRef {
        state
            .insert_card(
                FixtureCard {
                    definition: "fixture-definition".into(),
                    owner,
                    controller: owner,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap()
    }

    #[test]
    fn counter_remove_and_move_preserve_bounds_and_timestamps() {
        let mut state = super::super::tests::match_state(501, 2);
        let alice = SeatId(0);
        let a = permanent(&mut state, alice);
        let b = permanent(&mut state, alice);

        state.add_counters(a, " +1/+1 ", 3).unwrap();
        assert!(state.has_plus_one_counter(a));
        assert_eq!(state.counter_count(a, "+1/+1").unwrap(), 3);
        assert_eq!(state.remove_counters_of_name(a, "+1/+1", 1).unwrap(), 1);
        assert_eq!(state.counter_count(a, "+1/+1").unwrap(), 2);

        state.move_counters(a, b, "+1/+1", 2).unwrap();
        assert_eq!(state.counter_count(a, "+1/+1").unwrap(), 0);
        assert_eq!(state.counter_count(b, "+1/+1").unwrap(), 2);
        assert!(state.move_counters(a, b, "+1/+1", 1).is_err());

        state.add_counters(b, "stun", 1).unwrap();
        state.add_counters(b, "finality", 1).unwrap();
        state.add_counters(b, "loyalty", 2).unwrap();
        state.add_counters(b, "defense", 4).unwrap();
        state.add_counters(b, "lore", 1).unwrap();
        assert!(state.has_stun_counter(b));
        assert!(state.has_finality_counter(b));
        assert!(state.has_loyalty_counter(b));
        assert!(state.has_defense_counter(b));
        assert!(state.has_lore_counter(b));
        assert!(!state.has_keyword_counter(b, CounterKeyword::Flying));

        let moved = state.move_all_counters(b, a).unwrap();
        assert_eq!(moved.get("defense").copied(), Some(4));
        assert_eq!(state.counter_count(b, "defense").unwrap(), 0);
        assert_eq!(state.counter_count(a, "defense").unwrap(), 4);

        let cleared = state.remove_all_counters(a).unwrap();
        assert_eq!(cleared.get("loyalty").copied(), Some(2));
        assert!(!state.has_defense_counter(a));
        assert!(!state.has_stun_counter(a));
        assert!(!state.has_any_counter(a));
    }

    #[test]
    fn canonicalizes_keyword_permanent_and_player_counter_names() {
        use np_rules_state_data::artifacts::Keyword;
        use np_rules_state_data::rules_profile::RulesProfile;

        assert_eq!(canonical_counter_name("  First_Strike counter "), "first strike");
        assert_eq!(canonical_counter_name("double-strike counters"), "double strike");
        assert_eq!(canonical_counter_name("PLUS_ONE_PLUS_ONE"), "+1/+1");
        assert_eq!(canonical_counter_name("minus_one_minus_one"), "-1/-1");
        assert_eq!(canonical_counter_name("  Lore Counter "), "lore");
        assert_eq!(canonical_counter_name("Finality"), "finality");
        assert_eq!(canonical_counter_name("Stun counters"), "stun");
        assert_eq!(canonical_counter_name("Defense"), "defense");
        assert_eq!(canonical_counter_name("Shield"), "shield");
        assert_eq!(canonical_counter_name("Oil"), "oil");
        assert_eq!(canonical_counter_name("Time"), "time");
        assert_eq!(canonical_counter_name("Level"), "level");
        assert_eq!(canonical_counter_name("Brick"), "brick");
        assert_eq!(canonical_counter_name("Energy"), "energy");
        assert_eq!(canonical_counter_name("Poison"), "poison");
        assert_eq!(canonical_counter_name("Rad"), "rad");
        assert_eq!(canonical_counter_name("counter"), "counter");
        assert!(is_player_counter_name("energy"));
        assert!(is_player_counter_name("Poison counter"));
        assert!(is_player_counter_name("RAD counters"));
        assert!(!is_player_counter_name("lore"));
        assert!(!is_player_counter_name("brick"));

        let mut state = super::super::tests::match_state(502, 2);
        state.config.rules_profile = RulesProfile::for_catalog_schema(6);
        let alice = SeatId(0);
        let a = permanent(&mut state, alice);
        let b = permanent(&mut state, alice);

        assert!(state.counter_count(a, "bad\nname").is_err());
        assert!(state.counter_count(a, "   ").is_err());
        assert!(state.move_counters(a, b, "rad", 1).is_err());

        for name in [
            "shield",
            "oil",
            "time",
            "level",
            "quest",
            "verse",
            "storage",
            "ice",
            "blaze",
            "spore",
            "first_strike counter",
        ] {
            state.add_counters(a, name, 1).unwrap();
        }
        assert!(state.has_shield_counter(a));
        assert!(state.has_oil_counter(a));
        assert!(state.has_time_counter(a));
        assert!(state.has_level_counter(a));
        assert!(state.has_quest_counter(a));
        assert!(state.has_verse_counter(a));
        assert!(state.has_storage_counter(a));
        assert!(state.has_ice_counter(a));
        assert!(state.has_blaze_counter(a));
        assert!(state.has_spore_counter(a));
        assert!(!state.has_brick_counter(a));
        assert!(state.has_keyword_counter(a, CounterKeyword::FirstStrike));
        assert!(state.has_keyword_counter_for(a, Keyword::FirstStrike));
        assert!(!state.has_keyword_counter_for(a, Keyword::Flying));
        assert!(!state.has_keyword_counter_for(a, Keyword::Defender));
        assert!(state.has_any_counter(a));
    }

    #[test]
    fn supports_all_v6_named_counter_kinds() {
        let state = super::super::tests::match_state(503, 2);
        for kind in [
            CounterKind::Intervention,
            CounterKind::Hour,
            CounterKind::Doom,
            CounterKind::Resonance,
            CounterKind::Omen,
            CounterKind::Ore,
            CounterKind::Task,
            CounterKind::Reprieve,
            CounterKind::Soul,
            CounterKind::Mining,
            CounterKind::Film,
            CounterKind::Javelin,
            CounterKind::Growth,
            CounterKind::Polyp,
            CounterKind::Brick,
            CounterKind::Arrowhead,
            CounterKind::Sleight,
            CounterKind::Shell,
            CounterKind::Credit,
            CounterKind::Net,
            CounterKind::Cage,
            CounterKind::Dream,
            CounterKind::Wish,
            CounterKind::Healing,
            CounterKind::Tide,
            CounterKind::Fade,
            CounterKind::Depletion,
            CounterKind::Slumber,
            CounterKind::Coin,
            CounterKind::Bounty,
            CounterKind::Slime,
        ] {
            assert!(
                state.supports_counter_kind(kind),
                "{kind:?} should be supported"
            );
        }
    }

    #[test]
    fn monstrous_designation_persists_across_counter_removal_and_is_once_only() {
        use crate::host::PermanentStatusChange;
        use np_rules_state_data::rules_profile::RulesProfile;

        let mut state = super::super::tests::match_state(504, 2);
        state.config.rules_profile = RulesProfile::for_catalog_schema(6);
        let alice = SeatId(0);
        let creature = permanent(&mut state, alice);

        assert!(!state.is_monstrous(creature));
        assert_eq!(state.monstrous_value(creature).unwrap(), None);

        // CR 701.31a: become monstrous with 3 +1/+1 counters.
        state.add_counters(creature, "+1/+1", 3).unwrap();
        state
            .commit_permanent_status_change(creature, PermanentStatusChange::BecomeMonstrous(3))
            .unwrap();
        assert!(state.is_monstrous(creature));
        assert_eq!(state.monstrous_value(creature).unwrap(), Some(3));

        // Removing all +1/+1 counters does NOT clear the monstrous designation.
        state.remove_counters_of_name(creature, "+1/+1", 3).unwrap();
        assert_eq!(state.counter_count(creature, "+1/+1").unwrap(), 0);
        assert!(state.is_monstrous(creature));
        assert_eq!(state.monstrous_value(creature).unwrap(), Some(3));

        // Once monstrous, applying BecomeMonstrous again keeps the original value.
        state
            .commit_permanent_status_change(creature, PermanentStatusChange::BecomeMonstrous(5))
            .unwrap();
        assert_eq!(state.monstrous_value(creature).unwrap(), Some(3));
    }
}
