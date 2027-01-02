//! Revision-and-stamp-keyed side-table cache for effective card evaluations.
//!
//! Two fail-closed tiers:
//! - Tier A: Plain off-battlefield non-stack unlayered `CardInstance` snapshots.
//!   Valid across read frames and revisions because every input to the pure
//!   evaluation is either part of `TierAKey` or verified directly on the call
//!   (plain card fields, empty annotations/counters/keywords/attachments, zero
//!   active off-battlefield continuous effects, stock function/code pointers,
//!   `catalog_version`, and `semantics._oracle_lookup_identity`).
//! - Tier B: Battlefield permanent snapshots keyed by `TierBKey` plus an exact
//!   canonical byte-for-byte `board_bytes` snapshot of `state.revision`,
//!   `state.continuous_effects`, state version/turn/player/zone fields, and
//!   every battlefield/command permanent's exact fields. Any mutation—even an
//!   in-place mutation without bumping `state.revision`—invalidates Tier B
//!   immediately and fails closed on unsupported or oversized values.

use std::collections::HashMap;

pub const MAX_TIER_A_ENTRIES: usize = 4096;
pub const MAX_TIER_B_ENTRIES: usize = 256;

/// Schema, pack, capability profile, and registry identity epoch.
/// Any change to any field invalidates both Tier A and Tier B immediately.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct CacheEpoch {
    pub schema_version: Option<i64>,
    pub pack_fingerprint: Option<String>,
    pub profile: Option<String>,
    pub catalog_version_bytes: Option<Vec<u8>>,
    pub semantics_identity: Option<usize>,
}

#[derive(Clone, Debug, Eq, Hash, PartialEq)]
pub struct TierAKey {
    pub oracle_id: String,
    pub zone: String,
    pub default_front: bool,
    pub printed_entry_characteristics: bool,
    pub ignore_face_down: bool,
    pub maximum_layer: i8,
    pub include_base_power: bool,
    pub enforce_static_components: bool,
    pub retain_unlayered_library: bool,
    pub retain_activated_models: bool,
    pub include_display: bool,
    pub compat: bool,
    pub boundary_version: Option<i64>,
    pub continuous_dependency_order_version: Option<i64>,
    pub cast_face_offers_version: Option<i64>,
    pub split_permanent_face_values_version: Option<i64>,
    pub control_history_version: Option<i64>,
    pub keyword_counter_timestamp_version: Option<i64>,
    pub face_down_characteristics_version: Option<i64>,
    pub saga_intrinsic_ability_version: Option<i64>,
    pub ledger_flags: u8,
}

#[derive(Clone, Debug, Eq, Hash, PartialEq)]
pub struct TierBKey {
    pub object_id: String,
    pub default_front: bool,
    pub printed_entry_characteristics: bool,
    pub ignore_face_down: bool,
    pub maximum_layer: i8,
    pub include_base_power: bool,
    pub enforce_static_components: bool,
    pub retain_unlayered_library: bool,
    pub retain_activated_models: bool,
    pub include_display: bool,
}

#[derive(Clone, Debug)]
pub struct CachedValue<V> {
    pub value: V,
    pub detached_wrapper: bool,
}

#[derive(Debug)]
pub struct EffectiveCardStore<V> {
    pub epoch: Option<CacheEpoch>,
    pub tier_a: HashMap<TierAKey, CachedValue<V>>,
    pub tier_b_board: Vec<u8>,
    pub tier_b: HashMap<TierBKey, CachedValue<V>>,
    pub tier_a_hits: u64,
    pub tier_b_hits: u64,
    pub misses: u64,
    pub invalidations: u64,
}

impl<V> Default for EffectiveCardStore<V> {
    fn default() -> Self {
        Self::new()
    }
}

impl<V> EffectiveCardStore<V> {
    pub fn new() -> Self {
        Self {
            epoch: None,
            tier_a: HashMap::new(),
            tier_b_board: Vec::new(),
            tier_b: HashMap::new(),
            tier_a_hits: 0,
            tier_b_hits: 0,
            misses: 0,
            invalidations: 0,
        }
    }

    pub fn clear_all(&mut self) {
        if !self.tier_a.is_empty() || !self.tier_b.is_empty() || !self.tier_b_board.is_empty() {
            self.invalidations = self.invalidations.saturating_add(1);
        }
        self.tier_a.clear();
        self.tier_b.clear();
        self.tier_b_board.clear();
    }

    /// Synchronize the cache epoch (schema/pack/profile/catalog/semantics).
    /// Returns `true` when the epoch changed and cached entries were cleared.
    pub fn sync_epoch(&mut self, epoch: CacheEpoch) -> bool {
        if self.epoch.as_ref() == Some(&epoch) {
            return false;
        }
        let had_prior = self.epoch.is_some();
        let had_entries =
            !self.tier_a.is_empty() || !self.tier_b.is_empty() || !self.tier_b_board.is_empty();
        self.tier_a.clear();
        self.tier_b.clear();
        self.tier_b_board.clear();
        if had_prior || had_entries {
            self.invalidations = self.invalidations.saturating_add(1);
        }
        self.epoch = Some(epoch);
        true
    }

    pub fn get_tier_a(&mut self, key: &TierAKey) -> Option<&CachedValue<V>> {
        if let Some(entry) = self.tier_a.get(key) {
            self.tier_a_hits = self.tier_a_hits.saturating_add(1);
            Some(entry)
        } else {
            self.misses = self.misses.saturating_add(1);
            None
        }
    }

    pub fn insert_tier_a(&mut self, key: TierAKey, value: CachedValue<V>) {
        if self.tier_a.len() >= MAX_TIER_A_ENTRIES {
            self.tier_a.clear();
            self.invalidations = self.invalidations.saturating_add(1);
        }
        self.tier_a.insert(key, value);
    }

    pub fn get_tier_b(&mut self, board: &[u8], key: &TierBKey) -> Option<&CachedValue<V>> {
        if self.tier_b_board.as_slice() != board {
            if !self.tier_b.is_empty() || !self.tier_b_board.is_empty() {
                self.invalidations = self.invalidations.saturating_add(1);
                self.tier_b.clear();
            }
            self.tier_b_board.clear();
            self.tier_b_board.extend_from_slice(board);
            self.misses = self.misses.saturating_add(1);
            return None;
        }
        if let Some(entry) = self.tier_b.get(key) {
            self.tier_b_hits = self.tier_b_hits.saturating_add(1);
            Some(entry)
        } else {
            self.misses = self.misses.saturating_add(1);
            None
        }
    }

    pub fn insert_tier_b(&mut self, board: Vec<u8>, key: TierBKey, value: CachedValue<V>) {
        if self.tier_b_board != board {
            if !self.tier_b.is_empty() || !self.tier_b_board.is_empty() {
                self.invalidations = self.invalidations.saturating_add(1);
                self.tier_b.clear();
            }
            self.tier_b_board = board;
        } else if self.tier_b.len() >= MAX_TIER_B_ENTRIES {
            self.tier_b.clear();
            self.invalidations = self.invalidations.saturating_add(1);
        }
        self.tier_b.insert(key, value);
    }
}

/// Deterministic length-prefixed canonical byte encoder for exact snapshot comparison.
pub struct CanonicalWriter {
    pub bytes: Vec<u8>,
    pub max_bytes: usize,
}

impl CanonicalWriter {
    pub fn new(capacity: usize, max_bytes: usize) -> Self {
        Self {
            bytes: Vec::with_capacity(capacity),
            max_bytes,
        }
    }

    #[inline]
    pub fn push_tag(&mut self, tag: u8) -> bool {
        if self.bytes.len() >= self.max_bytes {
            return false;
        }
        self.bytes.push(tag);
        true
    }

    #[inline]
    pub fn push_bool(&mut self, v: bool) -> bool {
        self.push_tag(if v { 0x02 } else { 0x01 })
    }

    #[inline]
    pub fn push_none(&mut self) -> bool {
        self.push_tag(0x00)
    }

    #[inline]
    pub fn push_i64(&mut self, v: i64) -> bool {
        if self.bytes.len().saturating_add(9) > self.max_bytes {
            return false;
        }
        self.bytes.push(0x03);
        self.bytes.extend_from_slice(&v.to_le_bytes());
        true
    }

    #[inline]
    pub fn push_u32(&mut self, v: u32) -> bool {
        if self.bytes.len().saturating_add(4) > self.max_bytes {
            return false;
        }
        self.bytes.extend_from_slice(&v.to_le_bytes());
        true
    }

    #[inline]
    pub fn push_f64_bits(&mut self, v: f64) -> bool {
        if self.bytes.len().saturating_add(9) > self.max_bytes {
            return false;
        }
        self.bytes.push(0x04);
        self.bytes.extend_from_slice(&v.to_bits().to_le_bytes());
        true
    }

    #[inline]
    pub fn push_str(&mut self, s: &str) -> bool {
        let len = s.len();
        if self.bytes.len().saturating_add(5 + len) > self.max_bytes {
            return false;
        }
        self.bytes.push(0x05);
        self.bytes.extend_from_slice(&(len as u32).to_le_bytes());
        self.bytes.extend_from_slice(s.as_bytes());
        true
    }

    #[inline]
    pub fn push_opt_str(&mut self, s: Option<&str>) -> bool {
        match s {
            Some(v) => self.push_str(v),
            None => self.push_none(),
        }
    }

    #[inline]
    pub fn push_opt_i64(&mut self, v: Option<i64>) -> bool {
        match v {
            Some(n) => self.push_i64(n),
            None => self.push_none(),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_epoch() -> CacheEpoch {
        CacheEpoch {
            schema_version: Some(6),
            pack_fingerprint: Some("pack-a".to_owned()),
            profile: Some("commander_review".to_owned()),
            catalog_version_bytes: Some(vec![0x03, 1, 0, 0, 0, 0, 0, 0, 0]),
            semantics_identity: Some(0x1000),
        }
    }

    fn sample_tier_a(oracle_id: &str, zone: &str) -> TierAKey {
        TierAKey {
            oracle_id: oracle_id.to_owned(),
            zone: zone.to_owned(),
            default_front: false,
            printed_entry_characteristics: false,
            ignore_face_down: false,
            maximum_layer: -1,
            include_base_power: false,
            enforce_static_components: true,
            retain_unlayered_library: false,
            retain_activated_models: false,
            include_display: false,
            compat: false,
            boundary_version: Some(1),
            continuous_dependency_order_version: Some(1),
            cast_face_offers_version: Some(1),
            split_permanent_face_values_version: Some(1),
            control_history_version: Some(1),
            keyword_counter_timestamp_version: Some(1),
            face_down_characteristics_version: Some(1),
            saga_intrinsic_ability_version: Some(1),
            ledger_flags: 0,
        }
    }

    fn sample_tier_b(object_id: &str) -> TierBKey {
        TierBKey {
            object_id: object_id.to_owned(),
            default_front: false,
            printed_entry_characteristics: false,
            ignore_face_down: false,
            maximum_layer: -1,
            include_base_power: false,
            enforce_static_components: true,
            retain_unlayered_library: false,
            retain_activated_models: false,
            include_display: false,
        }
    }

    #[test]
    fn epoch_invalidates_both_tiers_on_schema_pack_profile_catalog_or_semantics_change() {
        let mut store = EffectiveCardStore::<u32>::new();
        let initial = sample_epoch();
        assert!(store.sync_epoch(initial.clone()));
        assert_eq!(store.invalidations, 0);
        // Repeating the same epoch must not invalidate.
        assert!(!store.sync_epoch(initial.clone()));

        let ka = sample_tier_a("o1", "library");
        let kb = sample_tier_b("c1");
        let board = vec![1, 2, 3];
        let mut changed = vec![initial.clone(); 5];
        changed[0].schema_version = Some(7);
        changed[1].pack_fingerprint = Some("pack-b".to_owned());
        changed[2].profile = Some("commander_duel".to_owned());
        changed[3].catalog_version_bytes = Some(vec![0x02]);
        changed[4].semantics_identity = Some(0x2000);

        for (idx, next) in changed.into_iter().enumerate() {
            store.insert_tier_a(
                ka.clone(),
                CachedValue {
                    value: idx as u32,
                    detached_wrapper: false,
                },
            );
            store.insert_tier_b(
                board.clone(),
                kb.clone(),
                CachedValue {
                    value: idx as u32,
                    detached_wrapper: false,
                },
            );
            assert!(store.sync_epoch(next));
            assert!(store.tier_a.is_empty());
            assert!(store.tier_b.is_empty());
            assert!(store.tier_b_board.is_empty());
            assert_eq!(store.invalidations, (idx + 1) as u64);
        }
    }

    #[test]
    fn tier_a_hits_and_version_and_zone_isolation() {
        let mut store = EffectiveCardStore::<u32>::new();
        let lib = sample_tier_a("o1", "library");
        let gy = sample_tier_a("o1", "graveyard");
        let mut dep_bumped = lib.clone();
        dep_bumped.continuous_dependency_order_version = Some(2);
        let mut saga_bumped = lib.clone();
        saga_bumped.saga_intrinsic_ability_version = Some(2);
        let mut kw_bumped = lib.clone();
        kw_bumped.keyword_counter_timestamp_version = Some(2);
        let mut fd_bumped = lib.clone();
        fd_bumped.face_down_characteristics_version = Some(2);

        assert!(store.get_tier_a(&lib).is_none());
        store.insert_tier_a(
            lib.clone(),
            CachedValue {
                value: 10,
                detached_wrapper: false,
            },
        );
        assert_eq!(store.get_tier_a(&lib).map(|v| v.value), Some(10));
        assert!(store.get_tier_a(&gy).is_none());
        assert!(store.get_tier_a(&dep_bumped).is_none());
        assert!(store.get_tier_a(&saga_bumped).is_none());
        assert!(store.get_tier_a(&kw_bumped).is_none());
        assert!(store.get_tier_a(&fd_bumped).is_none());
        assert_eq!(store.tier_a_hits, 1);
        assert_eq!(store.misses, 6);
    }

    #[test]
    fn tier_a_evicts_at_capacity() {
        let mut store = EffectiveCardStore::<usize>::new();
        for i in 0..=MAX_TIER_A_ENTRIES {
            let key = sample_tier_a(&format!("o{i}"), "library");
            store.insert_tier_a(
                key,
                CachedValue {
                    value: i,
                    detached_wrapper: false,
                },
            );
        }
        assert_eq!(store.tier_a.len(), 1);
        assert_eq!(store.invalidations, 1);
    }

    #[test]
    fn tier_b_invalidates_on_any_board_byte_change_and_isolates_default_front() {
        let mut store = EffectiveCardStore::<u32>::new();
        let k = sample_tier_b("c1");
        let mut k_front = k.clone();
        k_front.default_front = true;
        let board1 = vec![1, 2, 3, 4];
        let board2 = vec![1, 2, 3, 5];
        store.insert_tier_b(
            board1.clone(),
            k.clone(),
            CachedValue {
                value: 42,
                detached_wrapper: false,
            },
        );
        assert_eq!(store.get_tier_b(&board1, &k).map(|v| v.value), Some(42));
        assert!(store.get_tier_b(&board1, &k_front).is_none());
        assert!(store.get_tier_b(&board2, &k).is_none());
        assert!(store.tier_b.is_empty());
        assert_eq!(store.invalidations, 1);
    }

    #[test]
    fn tier_b_evicts_at_capacity_and_clear_all_is_idempotent() {
        let mut store = EffectiveCardStore::<usize>::new();
        let board = vec![9, 9];
        for i in 0..=MAX_TIER_B_ENTRIES {
            let key = sample_tier_b(&format!("c{i}"));
            store.insert_tier_b(
                board.clone(),
                key,
                CachedValue {
                    value: i,
                    detached_wrapper: false,
                },
            );
        }
        assert_eq!(store.tier_b.len(), 1);
        assert_eq!(store.invalidations, 1);
        store.clear_all();
        assert_eq!(store.invalidations, 2);
        store.clear_all();
        assert_eq!(store.invalidations, 2);
    }

    #[test]
    fn canonical_writer_avoids_ambiguity_and_enforces_bound() {
        let mut a = CanonicalWriter::new(64, 64);
        assert!(a.push_str("a") && a.push_str("bc"));
        let mut b = CanonicalWriter::new(64, 64);
        assert!(b.push_str("ab") && b.push_str("c"));
        assert_ne!(a.bytes, b.bytes);

        let mut c = CanonicalWriter::new(64, 64);
        assert!(c.push_none());
        let mut d = CanonicalWriter::new(64, 64);
        assert!(d.push_str(""));
        assert_ne!(c.bytes, d.bytes);

        let mut e = CanonicalWriter::new(64, 64);
        assert!(e.push_i64(0));
        let mut f = CanonicalWriter::new(64, 64);
        assert!(f.push_bool(false));
        assert_ne!(e.bytes, f.bytes);

        let mut small = CanonicalWriter::new(4, 4);
        assert!(!small.push_str("hello"));
    }
}
