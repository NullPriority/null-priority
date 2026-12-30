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

#[cfg(feature = "python")]
mod python_impl {
    use super::*;
    use crate::python_read_copy::copy_characteristic_snapshot;
    use pyo3::exceptions::PyAttributeError;
    use pyo3::intern;
    use pyo3::prelude::*;
    use pyo3::types::{
        PyBool, PyBytes, PyDict, PyFloat, PyFrozenSet, PyInt, PyList, PySet, PyString, PyTuple,
        PyType, PyWeakrefReference,
    };
    use std::cell::RefCell;

    pub const EFFECTIVE_CARD_CACHE_ABI: u32 = 1;

    const MAX_ENGINE_CACHES: usize = 64;
    const MAX_BATTLEFIELD_PERMANENTS: usize = 96;
    const MAX_COMMAND_CARDS: usize = 16;
    const MAX_CONTINUOUS_EFFECTS: usize = 64;
    const MAX_BOARD_BYTES: usize = 65_536;
    const MAX_EPOCH_BYTES: usize = 1_024;
    const MAX_NESTED_DEPTH: usize = 6;
    const MAX_NESTED_NODES: usize = 96;
    const MAX_SMALL_CONTAINER: usize = 64;

    /// Read an optional attribute while failing closed on non-`AttributeError` exceptions.
    #[inline]
    fn getattr_optional<'py>(
        obj: &Bound<'py, PyAny>,
        name: &Bound<'py, PyString>,
    ) -> Option<Option<Bound<'py, PyAny>>> {
        match obj.getattr(name) {
            Ok(val) => Some(Some(val)),
            Err(err) if err.is_instance_of::<PyAttributeError>(obj.py()) => Some(None),
            Err(_) => None,
        }
    }

    struct EngineCacheEntry {
        owner_ref: Py<PyWeakrefReference>,
        catalog_version: Option<Py<PyAny>>,
        semantics_identity: Option<Py<PyAny>>,
        store: EffectiveCardStore<Py<PyAny>>,
    }

    impl EngineCacheEntry {
        fn matches_owner(&self, owner: &Bound<'_, PyAny>) -> bool {
            let live = unsafe { pyo3::ffi::PyWeakref_GetObject(self.owner_ref.as_ptr()) };
            live == owner.as_ptr()
        }

        fn is_alive(&self) -> bool {
            let live = unsafe { pyo3::ffi::PyWeakref_GetObject(self.owner_ref.as_ptr()) };
            live != unsafe { pyo3::ffi::Py_None() } && !live.is_null()
        }
    }

    thread_local! {
        static ENGINE_CACHES: RefCell<HashMap<usize, EngineCacheEntry>> =
            RefCell::new(HashMap::new());
    }

    fn prune_dead_engines(map: &mut HashMap<usize, EngineCacheEntry>) {
        if map.len() > MAX_ENGINE_CACHES {
            map.retain(|_, entry| entry.is_alive());
            if map.len() > MAX_ENGINE_CACHES {
                map.clear();
            }
        }
    }

    #[inline]
    fn dict_has_only_str_keys(dict: &Bound<'_, PyDict>) -> bool {
        for (k, _) in dict.iter() {
            if !k.is_exact_instance_of::<PyString>() {
                return false;
            }
        }
        true
    }

    #[inline]
    fn validate_instance_dict<'py>(
        obj: &Bound<'py, PyAny>,
        forbidden: &Bound<'py, PyTuple>,
        allowed_slot: Option<&Bound<'py, PyString>>,
    ) -> PyResult<Option<Bound<'py, PyDict>>> {
        let Ok(raw_dict) = obj.getattr(intern!(obj.py(), "__dict__")) else {
            return Ok(None);
        };
        let Ok(dict) = raw_dict.cast_into_exact::<PyDict>() else {
            return Ok(None);
        };
        if !dict_has_only_str_keys(&dict) {
            return Ok(None);
        }
        for name in forbidden.iter() {
            if let Some(allowed) = allowed_slot
                && let Ok(name_py) = name.cast_exact::<PyString>()
                && let Ok(allowed_str) = allowed.to_str()
                && let Ok(name_str) = name_py.to_str()
                && name_str == allowed_str
            {
                continue;
            }
            if dict.contains(&name)? {
                return Ok(None);
            }
        }
        Ok(Some(dict))
    }

    #[inline]
    fn no_forbidden_instance_attrs(
        obj: &Bound<'_, PyAny>,
        forbidden: &Bound<'_, PyTuple>,
    ) -> PyResult<bool> {
        Ok(validate_instance_dict(obj, forbidden, None)?.is_some())
    }

    #[inline]
    fn check_attr_checks(checks: &Bound<'_, PyTuple>) -> PyResult<bool> {
        let py = checks.py();
        let code_attr = intern!(py, "__code__");
        for item in checks.iter() {
            let Ok(entry) = item.cast_exact::<PyTuple>() else {
                return Ok(false);
            };
            if entry.len() != 4 {
                return Ok(false);
            }
            let owner = entry.get_item(0)?;
            let Ok(name) = entry.get_item(1)?.cast_into_exact::<PyString>() else {
                return Ok(false);
            };
            let expected_fn = entry.get_item(2)?;
            let expected_code = entry.get_item(3)?;
            let Ok(current_fn) = owner.getattr(&name) else {
                return Ok(false);
            };
            let func_obj = if current_fn.is(&expected_fn) {
                current_fn
            } else if let Ok(bound_func) = current_fn.getattr(intern!(py, "__func__")) {
                if let Ok(bound_self) = current_fn.getattr(intern!(py, "__self__"))
                    && !bound_self.is(&owner)
                {
                    return Ok(false);
                }
                if !bound_func.is(&expected_fn) {
                    return Ok(false);
                }
                bound_func
            } else {
                return Ok(false);
            };
            let Ok(current_code) = func_obj.getattr(code_attr) else {
                return Ok(false);
            };
            if !current_code.is(&expected_code) {
                return Ok(false);
            }
        }
        Ok(true)
    }

    struct ValidatedContext<'py> {
        cache_owner: Bound<'py, PyAny>,
        state: Bound<'py, PyAny>,
        semantics: Bound<'py, PyAny>,
        card_cls: Bound<'py, PyType>,
        effect_cls: Bound<'py, PyType>,
        detached_cls: Bound<'py, PyType>,
        compat: bool,
        catalog_version: Bound<'py, PyAny>,
        semantics_identity: Bound<'py, PyAny>,
        epoch: CacheEpoch,
    }

    /// Expected `stock_guards` layout (15-tuple):
    /// 0: read_host_cls (`CharacteristicReadHost`)
    /// 1: engine_cls (`CommanderEngine`)
    /// 2: card_cls (`CardInstance`)
    /// 3: db_cls (`CardDatabase`)
    /// 4: semantics_cls (`SemanticRegistry`)
    /// 5: object_getattribute (`object.__getattribute__`)
    /// 6: engine_attr_checks: tuple[(owner, name, fn, code), ...]
    /// 7: module_attr_checks: tuple[(owner, name, fn, code), ...]
    /// 8: db_attr_checks: tuple[(owner, name, fn, code), ...]
    /// 9: semantics_attr_checks: tuple[(owner, name, fn, code), ...]
    /// 10: continuous_effect_cls (`ContinuousEffect`)
    /// 11: detached_cls (`DetachedLibraryEvaluation`)
    /// 12: engine_forbidden: tuple[str, ...]
    /// 13: db_forbidden: tuple[str, ...]
    /// 14: semantics_forbidden: tuple[str, ...]
    fn validate_context<'py>(
        py: Python<'py>,
        host: &Bound<'py, PyAny>,
        stock_guards: &Bound<'py, PyTuple>,
    ) -> PyResult<Option<ValidatedContext<'py>>> {
        if stock_guards.len() != 15 {
            return Ok(None);
        }
        let read_host_cls = stock_guards.get_item(0)?.cast_into_exact::<PyType>()?;
        let engine_cls = stock_guards.get_item(1)?.cast_into_exact::<PyType>()?;
        let card_cls = stock_guards.get_item(2)?.cast_into_exact::<PyType>()?;
        let db_cls = stock_guards.get_item(3)?.cast_into_exact::<PyType>()?;
        let semantics_cls = stock_guards.get_item(4)?.cast_into_exact::<PyType>()?;
        let object_getattribute = stock_guards.get_item(5)?;
        let engine_attr_checks = stock_guards.get_item(6)?.cast_into_exact::<PyTuple>()?;
        let module_attr_checks = stock_guards.get_item(7)?.cast_into_exact::<PyTuple>()?;
        let db_attr_checks = stock_guards.get_item(8)?.cast_into_exact::<PyTuple>()?;
        let semantics_attr_checks = stock_guards.get_item(9)?.cast_into_exact::<PyTuple>()?;
        let effect_cls = stock_guards.get_item(10)?.cast_into_exact::<PyType>()?;
        let detached_cls = stock_guards.get_item(11)?.cast_into_exact::<PyType>()?;
        let engine_forbidden = stock_guards.get_item(12)?.cast_into_exact::<PyTuple>()?;
        let db_forbidden = stock_guards.get_item(13)?.cast_into_exact::<PyTuple>()?;
        let semantics_forbidden = stock_guards.get_item(14)?.cast_into_exact::<PyTuple>()?;

        // Unwrap CharacteristicReadHost chain safely.
        let mut cache_owner = host.clone();
        let mut unwrap_depth = 0usize;
        while cache_owner.get_type().is(&read_host_cls) {
            unwrap_depth += 1;
            if unwrap_depth > 8 {
                return Ok(None);
            }
            cache_owner = cache_owner.getattr(intern!(py, "original"))?;
        }
        if !cache_owner.get_type().is(&engine_cls) {
            return Ok(None);
        }
        let getattribute = intern!(py, "__getattribute__");
        if !engine_cls.getattr(getattribute)?.is(&object_getattribute)
            || !db_cls.getattr(getattribute)?.is(&object_getattribute)
            || !semantics_cls
                .getattr(getattribute)?
                .is(&object_getattribute)
        {
            return Ok(None);
        }
        if !no_forbidden_instance_attrs(&cache_owner, &engine_forbidden)? {
            return Ok(None);
        }
        if !check_attr_checks(&engine_attr_checks)?
            || !check_attr_checks(&module_attr_checks)?
            || !check_attr_checks(&db_attr_checks)?
            || !check_attr_checks(&semantics_attr_checks)?
        {
            return Ok(None);
        }

        let card_db = host.getattr(intern!(py, "card_db"))?;
        if !card_db.get_type().is(&db_cls) || !no_forbidden_instance_attrs(&card_db, &db_forbidden)?
        {
            return Ok(None);
        }
        let oracle_id_attr = intern!(py, "_oracle_lookup_identity");
        let semantics = host.getattr(intern!(py, "semantics"))?;
        if !semantics.get_type().is(&semantics_cls) {
            return Ok(None);
        }
        // `_oracle_lookup_identity` is the required per-registry epoch token set in
        // `SemanticRegistry.__init__`, so permit it solely as a direct non-None
        // instance dict slot while rejecting every other forbidden attribute and
        // any class-level attribute/descriptor shadowing it.
        let Some(semantics_dict) =
            validate_instance_dict(&semantics, &semantics_forbidden, Some(oracle_id_attr))?
        else {
            return Ok(None);
        };
        if semantics_cls.getattr(oracle_id_attr).is_ok() {
            return Ok(None);
        }
        let compat_obj = semantics.getattr(intern!(py, "runtime_handler_compatibility_enabled"))?;
        if !compat_obj.is_exact_instance_of::<PyBool>() {
            return Ok(None);
        }
        let compat = compat_obj.is_truthy()?;
        let Some(semantics_identity) = semantics_dict.get_item(oracle_id_attr)? else {
            return Ok(None);
        };
        if semantics_identity.is_none() {
            return Ok(None);
        }
        let catalog_version = card_db.call_method0(intern!(py, "trust_cache_version"))?;
        if catalog_version.is_none() {
            return Ok(None);
        }
        let state = host.getattr(intern!(py, "state"))?;
        // Ensure state does not have custom __getattribute__ hooks.
        if !state
            .get_type()
            .getattr(getattribute)?
            .is(&object_getattribute)
        {
            return Ok(None);
        }
        // Fail closed on draft colors / registered reveals (outside-game color choices).
        match getattr_optional(&state, intern!(py, "_draft_colors")) {
            Some(Some(dc)) if dc.is_truthy()? => return Ok(None),
            Some(_) => {}
            None => return Ok(None),
        }
        match getattr_optional(&state, intern!(py, "_registered_reveals")) {
            Some(Some(rr)) if rr.is_truthy()? => return Ok(None),
            Some(_) => {}
            None => return Ok(None),
        }
        let Some(schema_version) = extract_opt_i64_attr(&card_db, intern!(py, "schema_version"))
        else {
            return Ok(None);
        };
        let Some(pack_fingerprint) = extract_opt_str_attr(&card_db, intern!(py, "fingerprint"))
        else {
            return Ok(None);
        };
        let profile = match getattr_optional(&state, intern!(py, "config")) {
            Some(Some(config)) if !config.is_none() => {
                let Some(profile) = extract_opt_str_attr(&config, intern!(py, "review_profile"))
                else {
                    return Ok(None);
                };
                profile
            }
            Some(_) => None,
            None => return Ok(None),
        };
        let mut epoch_writer = CanonicalWriter::new(128, MAX_EPOCH_BYTES);
        let mut epoch_nodes = 0usize;
        let catalog_version_bytes =
            encode_builtin_value(&mut epoch_writer, &catalog_version, 0, &mut epoch_nodes)
                .then_some(epoch_writer.bytes);
        let epoch = CacheEpoch {
            schema_version,
            pack_fingerprint,
            profile,
            catalog_version_bytes,
            semantics_identity: Some(semantics_identity.as_ptr() as usize),
        };

        Ok(Some(ValidatedContext {
            cache_owner,
            state,
            semantics,
            card_cls,
            effect_cls,
            detached_cls,
            compat,
            catalog_version,
            semantics_identity,
            epoch,
        }))
    }

    fn clear_engine_cache(owner: &Bound<'_, PyAny>) {
        let addr = owner.as_ptr() as usize;
        ENGINE_CACHES.with(|cell| {
            let mut map = cell.borrow_mut();
            if let Some(entry) = map.get_mut(&addr) {
                if entry.matches_owner(owner) {
                    entry.store.clear_all();
                } else {
                    map.remove(&addr);
                }
            }
        });
    }

    fn sync_engine_epoch(
        owner: &Bound<'_, PyAny>,
        catalog_version: &Bound<'_, PyAny>,
        semantics_identity: &Bound<'_, PyAny>,
        epoch: &CacheEpoch,
    ) -> PyResult<bool> {
        let addr = owner.as_ptr() as usize;
        let existing = ENGINE_CACHES.with(|cell| {
            let map = cell.borrow();
            let entry = map.get(&addr)?;
            if !entry.matches_owner(owner) {
                return None;
            }
            Some((
                entry
                    .catalog_version
                    .as_ref()
                    .map(|v| v.clone_ref(owner.py())),
                entry
                    .semantics_identity
                    .as_ref()
                    .map(|v| v.clone_ref(owner.py())),
                entry.store.epoch.as_ref() == Some(epoch),
            ))
        });

        let needs_reset = match existing {
            None => true,
            Some((Some(prev_cat), Some(prev_sem), epoch_matches)) => {
                if !epoch_matches {
                    true
                } else if !prev_sem.bind(owner.py()).is(semantics_identity) {
                    true
                } else {
                    let prev_cat_bound = prev_cat.bind(owner.py());
                    !prev_cat_bound.get_type().is(&catalog_version.get_type())
                        || !prev_cat_bound.eq(catalog_version)?
                }
            }
            Some(_) => true,
        };

        if needs_reset {
            let weakref = PyWeakrefReference::new(owner)?;
            let cat_stored = catalog_version.clone().unbind();
            let sem_stored = semantics_identity.clone().unbind();
            let next_epoch = epoch.clone();
            ENGINE_CACHES.with(|cell| {
                let mut map = cell.borrow_mut();
                prune_dead_engines(&mut map);
                if let Some(entry) = map.get_mut(&addr)
                    && entry.matches_owner(owner)
                {
                    entry.catalog_version = Some(cat_stored);
                    entry.semantics_identity = Some(sem_stored);
                    if !entry.store.sync_epoch(next_epoch) {
                        entry.store.clear_all();
                    }
                } else {
                    let mut store = EffectiveCardStore::new();
                    store.sync_epoch(next_epoch);
                    map.insert(
                        addr,
                        EngineCacheEntry {
                            owner_ref: weakref.unbind(),
                            catalog_version: Some(cat_stored),
                            semantics_identity: Some(sem_stored),
                            store,
                        },
                    );
                }
            });
            return Ok(true);
        }
        Ok(false)
    }

    #[inline]
    fn extract_opt_i64_attr(
        obj: &Bound<'_, PyAny>,
        name: &Bound<'_, PyString>,
    ) -> Option<Option<i64>> {
        let Some(val) = getattr_optional(obj, name)? else {
            return Some(None);
        };
        if val.is_none() {
            return Some(None);
        }
        if val.is_exact_instance_of::<PyBool>() {
            return None;
        }
        if let Ok(i) = val.cast_exact::<PyInt>() {
            return i.extract::<i64>().ok().map(Some);
        }
        None
    }

    #[inline]
    fn extract_opt_str_attr(
        obj: &Bound<'_, PyAny>,
        name: &Bound<'_, PyString>,
    ) -> Option<Option<String>> {
        let Some(val) = getattr_optional(obj, name)? else {
            return Some(None);
        };
        if val.is_none() {
            return Some(None);
        }
        let s = val.cast_exact::<PyString>().ok()?;
        s.to_str().ok().map(|t| Some(t.to_owned()))
    }

    #[inline]
    fn extract_ledger_flags(state: &Bound<'_, PyAny>) -> Option<u8> {
        let py = state.py();
        let Some(ledger) = getattr_optional(state, intern!(py, "spell_resolution_name_ledger"))?
        else {
            return Some(0);
        };
        if ledger.is_none() {
            return Some(0);
        }
        let has_hist = match getattr_optional(&ledger, intern!(py, "cast_history"))? {
            Some(h) => !h.is_none(),
            None => false,
        };
        Some(if has_hist { 0b11 } else { 0b01 })
    }

    #[inline]
    fn is_plain_off_battlefield_card(
        py: Python<'_>,
        card: &Bound<'_, PyAny>,
        card_cls: &Bound<'_, PyType>,
    ) -> PyResult<Option<(String, String)>> {
        if !card.get_type().is(card_cls) {
            return Ok(None);
        }
        let zone_obj = card.getattr(intern!(py, "zone"))?;
        let Ok(zone_py) = zone_obj.cast_exact::<PyString>() else {
            return Ok(None);
        };
        let Ok(zone) = zone_py.to_str() else {
            return Ok(None);
        };
        if zone.is_empty() || zone == "battlefield" || zone == "stack" {
            return Ok(None);
        }
        let kind_obj = card.getattr(intern!(py, "object_kind"))?;
        let Ok(kind_py) = kind_obj.cast_exact::<PyString>() else {
            return Ok(None);
        };
        if kind_py.to_str().ok() != Some("card") {
            return Ok(None);
        }
        let is_token = card.getattr(intern!(py, "is_token"))?;
        let face_down = card.getattr(intern!(py, "face_down"))?;
        let phased_out = card.getattr(intern!(py, "phased_out"))?;
        if !is_token.is_exact_instance_of::<PyBool>()
            || is_token.is_truthy()?
            || !face_down.is_exact_instance_of::<PyBool>()
            || face_down.is_truthy()?
            || !phased_out.is_exact_instance_of::<PyBool>()
            || phased_out.is_truthy()?
        {
            return Ok(None);
        }
        if !card.getattr(intern!(py, "active_face"))?.is_none()
            || !card.getattr(intern!(py, "shared_type_doors"))?.is_none()
            || !card
                .getattr(intern!(py, "permanent_composition"))?
                .is_none()
            || !card.getattr(intern!(py, "attached_to"))?.is_none()
        {
            return Ok(None);
        }
        let ann = card.getattr(intern!(py, "annotations"))?;
        let Ok(ann_dict) = ann.cast_exact::<PyDict>() else {
            return Ok(None);
        };
        if !ann_dict.is_empty() {
            return Ok(None);
        }
        let counters = card.getattr(intern!(py, "counters"))?;
        let Ok(cnt_dict) = counters.cast_exact::<PyDict>() else {
            return Ok(None);
        };
        if !cnt_dict.is_empty() {
            return Ok(None);
        }
        let temp_kw = card.getattr(intern!(py, "temporary_keywords"))?;
        let Ok(temp_kw_list) = temp_kw.cast_exact::<PyList>() else {
            return Ok(None);
        };
        if !temp_kw_list.is_empty() {
            return Ok(None);
        }
        let attachments = card.getattr(intern!(py, "attachments"))?;
        let Ok(att_list) = attachments.cast_exact::<PyList>() else {
            return Ok(None);
        };
        if !att_list.is_empty() {
            return Ok(None);
        }
        let Some(kw_ts_opt) = getattr_optional(card, intern!(py, "keyword_counter_timestamps"))
        else {
            return Ok(None);
        };
        if let Some(kw_ts) = kw_ts_opt {
            let Ok(kw_ts_dict) = kw_ts.cast_exact::<PyDict>() else {
                return Ok(None);
            };
            if !kw_ts_dict.is_empty() {
                return Ok(None);
            }
        }
        let Some(goaded_opt) = getattr_optional(card, intern!(py, "goaded_by")) else {
            return Ok(None);
        };
        if let Some(goaded) = goaded_opt {
            let Ok(goaded_list) = goaded.cast_exact::<PyList>() else {
                return Ok(None);
            };
            if !goaded_list.is_empty() {
                return Ok(None);
            }
        }
        let oracle_obj = card.getattr(intern!(py, "oracle_id"))?;
        let Ok(oracle_py) = oracle_obj.cast_exact::<PyString>() else {
            return Ok(None);
        };
        let Ok(oracle_id) = oracle_py.to_str() else {
            return Ok(None);
        };
        let Some(init_opt) = getattr_optional(card, intern!(py, "initial_identity")) else {
            return Ok(None);
        };
        if let Some(init_id) = init_opt
            && !init_id.is_none()
        {
            let Some(chosen_opt) = getattr_optional(&init_id, intern!(py, "chosen")) else {
                return Ok(None);
            };
            if chosen_opt.is_some_and(|c| !c.is_none()) {
                return Ok(None);
            }
            let init_oracle = init_id.getattr(intern!(py, "oracle_id"))?;
            if init_oracle
                .cast_exact::<PyString>()
                .ok()
                .and_then(|s| s.to_str().ok())
                != Some(oracle_id)
            {
                return Ok(None);
            }
        }
        Ok(Some((oracle_id.to_owned(), zone.to_owned())))
    }

    fn build_tier_a_key(
        ctx: &ValidatedContext<'_>,
        oracle_id: String,
        zone: String,
        default_front: bool,
        printed_entry_characteristics: bool,
        ignore_face_down: bool,
        maximum_layer: i8,
        include_base_power: bool,
        enforce_static_components: bool,
        retain_unlayered_library: bool,
        retain_activated_models: bool,
        include_display: bool,
    ) -> Option<TierAKey> {
        let py = ctx.state.py();
        let boundary_version = extract_opt_i64_attr(
            &ctx.state,
            intern!(py, "characteristic_query_boundary_version"),
        )?;
        let continuous_dependency_order_version = extract_opt_i64_attr(
            &ctx.state,
            intern!(py, "continuous_dependency_order_version"),
        )?;
        let cast_face_offers_version =
            extract_opt_i64_attr(&ctx.state, intern!(py, "cast_face_offers_version"))?;
        let split_permanent_face_values_version = extract_opt_i64_attr(
            &ctx.state,
            intern!(py, "split_permanent_face_values_version"),
        )?;
        let control_history_version =
            extract_opt_i64_attr(&ctx.state, intern!(py, "control_history_version"))?;
        let keyword_counter_timestamp_version = extract_opt_i64_attr(
            &ctx.state,
            intern!(py, "keyword_counter_timestamp_version"),
        )?;
        let face_down_characteristics_version = extract_opt_i64_attr(
            &ctx.state,
            intern!(py, "face_down_characteristics_version"),
        )?;
        let saga_intrinsic_ability_version =
            extract_opt_i64_attr(&ctx.state, intern!(py, "saga_intrinsic_ability_version"))?;
        let ledger_flags = extract_ledger_flags(&ctx.state)?;
        Some(TierAKey {
            oracle_id,
            zone,
            default_front,
            printed_entry_characteristics,
            ignore_face_down,
            maximum_layer,
            include_base_power,
            enforce_static_components,
            retain_unlayered_library,
            retain_activated_models,
            include_display,
            compat: ctx.compat,
            boundary_version,
            continuous_dependency_order_version,
            cast_face_offers_version,
            split_permanent_face_values_version,
            control_history_version,
            keyword_counter_timestamp_version,
            face_down_characteristics_version,
            saga_intrinsic_ability_version,
            ledger_flags,
        })
    }

    fn encode_builtin_value(
        writer: &mut CanonicalWriter,
        value: &Bound<'_, PyAny>,
        depth: usize,
        nodes: &mut usize,
    ) -> bool {
        *nodes = nodes.saturating_add(1);
        if depth > MAX_NESTED_DEPTH || *nodes > MAX_NESTED_NODES {
            return false;
        }
        if value.is_none() {
            return writer.push_none();
        }
        if value.is_exact_instance_of::<PyBool>() {
            return value.is_truthy().ok().is_some_and(|b| writer.push_bool(b));
        }
        if let Ok(i) = value.cast_exact::<PyInt>() {
            return i.extract::<i64>().ok().is_some_and(|n| writer.push_i64(n));
        }
        if let Ok(f) = value.cast_exact::<PyFloat>() {
            return writer.push_f64_bits(f.value());
        }
        if let Ok(s) = value.cast_exact::<PyString>() {
            return s.to_str().ok().is_some_and(|t| writer.push_str(t));
        }
        if let Ok(b) = value.cast_exact::<PyBytes>() {
            let slice = b.as_bytes();
            if writer.bytes.len().saturating_add(5 + slice.len()) > writer.max_bytes {
                return false;
            }
            writer.bytes.push(0x06);
            writer
                .bytes
                .extend_from_slice(&(slice.len() as u32).to_le_bytes());
            writer.bytes.extend_from_slice(slice);
            return true;
        }
        if let Ok(list) = value.cast_exact::<PyList>() {
            if list.len() > MAX_SMALL_CONTAINER
                || !writer.push_tag(0x10)
                || !writer.push_u32(list.len() as u32)
            {
                return false;
            }
            for item in list.iter() {
                if !encode_builtin_value(writer, &item, depth + 1, nodes) {
                    return false;
                }
            }
            return true;
        }
        if let Ok(tuple) = value.cast_exact::<PyTuple>() {
            if tuple.len() > MAX_SMALL_CONTAINER
                || !writer.push_tag(0x11)
                || !writer.push_u32(tuple.len() as u32)
            {
                return false;
            }
            for item in tuple.iter() {
                if !encode_builtin_value(writer, &item, depth + 1, nodes) {
                    return false;
                }
            }
            return true;
        }
        if let Ok(dict) = value.cast_exact::<PyDict>() {
            if dict.len() > MAX_SMALL_CONTAINER {
                return false;
            }
            let mut pairs: Vec<(String, Bound<'_, PyAny>)> = Vec::with_capacity(dict.len());
            for (k, v) in dict.iter() {
                let Ok(ks) = k.cast_exact::<PyString>() else {
                    return false;
                };
                let Ok(kt) = ks.to_str() else {
                    return false;
                };
                pairs.push((kt.to_owned(), v));
            }
            pairs.sort_by(|a, b| a.0.cmp(&b.0));
            if !writer.push_tag(0x12) || !writer.push_u32(pairs.len() as u32) {
                return false;
            }
            for (k, v) in pairs {
                if !writer.push_str(&k) || !encode_builtin_value(writer, &v, depth + 1, nodes) {
                    return false;
                }
            }
            return true;
        }
        if let Ok(set) = value.cast_exact::<PySet>() {
            if set.len() > MAX_SMALL_CONTAINER {
                return false;
            }
            let mut items: Vec<String> = Vec::with_capacity(set.len());
            for item in set.iter() {
                let Ok(s) = item.cast_exact::<PyString>() else {
                    return false;
                };
                let Ok(t) = s.to_str() else {
                    return false;
                };
                items.push(t.to_owned());
            }
            items.sort();
            if !writer.push_tag(0x13) || !writer.push_u32(items.len() as u32) {
                return false;
            }
            for item in items {
                if !writer.push_str(&item) {
                    return false;
                }
            }
            return true;
        }
        if let Ok(fset) = value.cast_exact::<PyFrozenSet>() {
            if fset.len() > MAX_SMALL_CONTAINER {
                return false;
            }
            let mut items: Vec<String> = Vec::with_capacity(fset.len());
            for item in fset.iter() {
                let Ok(s) = item.cast_exact::<PyString>() else {
                    return false;
                };
                let Ok(t) = s.to_str() else {
                    return false;
                };
                items.push(t.to_owned());
            }
            items.sort();
            if !writer.push_tag(0x14) || !writer.push_u32(items.len() as u32) {
                return false;
            }
            for item in items {
                if !writer.push_str(&item) {
                    return false;
                }
            }
            return true;
        }
        false
    }

    #[inline]
    fn encode_str_attr(
        writer: &mut CanonicalWriter,
        obj: &Bound<'_, PyAny>,
        name: &Bound<'_, PyString>,
    ) -> bool {
        let Ok(val) = obj.getattr(name) else {
            return false;
        };
        if let Ok(s) = val.cast_exact::<PyString>() {
            return s.to_str().ok().is_some_and(|t| writer.push_str(t));
        }
        false
    }

    #[inline]
    fn encode_opt_str_attr(
        writer: &mut CanonicalWriter,
        obj: &Bound<'_, PyAny>,
        name: &Bound<'_, PyString>,
    ) -> bool {
        let Ok(val) = obj.getattr(name) else {
            return false;
        };
        if val.is_none() {
            return writer.push_none();
        }
        if let Ok(s) = val.cast_exact::<PyString>() {
            return s.to_str().ok().is_some_and(|t| writer.push_str(t));
        }
        false
    }

    #[inline]
    fn encode_bool_attr(
        writer: &mut CanonicalWriter,
        obj: &Bound<'_, PyAny>,
        name: &Bound<'_, PyString>,
    ) -> bool {
        let Ok(val) = obj.getattr(name) else {
            return false;
        };
        if !val.is_exact_instance_of::<PyBool>() {
            return false;
        }
        val.is_truthy().ok().is_some_and(|b| writer.push_bool(b))
    }

    #[inline]
    fn encode_i64_attr(
        writer: &mut CanonicalWriter,
        obj: &Bound<'_, PyAny>,
        name: &Bound<'_, PyString>,
    ) -> bool {
        let Ok(val) = obj.getattr(name) else {
            return false;
        };
        if val.is_exact_instance_of::<PyBool>() {
            return false;
        }
        val.cast_exact::<PyInt>()
            .ok()
            .and_then(|i| i.extract::<i64>().ok())
            .is_some_and(|n| writer.push_i64(n))
    }

    #[inline]
    fn encode_opt_i64_attr(
        writer: &mut CanonicalWriter,
        obj: &Bound<'_, PyAny>,
        name: &Bound<'_, PyString>,
    ) -> bool {
        let Some(v) = extract_opt_i64_attr(obj, name) else {
            return false;
        };
        writer.push_opt_i64(v)
    }

    #[inline]
    fn encode_str_list_attr(
        writer: &mut CanonicalWriter,
        obj: &Bound<'_, PyAny>,
        name: &Bound<'_, PyString>,
    ) -> bool {
        let Ok(val) = obj.getattr(name) else {
            return false;
        };
        let Ok(list) = val.cast_exact::<PyList>() else {
            return false;
        };
        if list.len() > MAX_SMALL_CONTAINER
            || !writer.push_tag(0x20)
            || !writer.push_u32(list.len() as u32)
        {
            return false;
        }
        for item in list.iter() {
            let Ok(s) = item.cast_exact::<PyString>() else {
                return false;
            };
            let Ok(t) = s.to_str() else {
                return false;
            };
            if !writer.push_str(t) {
                return false;
            }
        }
        true
    }

    #[inline]
    fn encode_str_int_dict_attr(
        writer: &mut CanonicalWriter,
        obj: &Bound<'_, PyAny>,
        name: &Bound<'_, PyString>,
    ) -> bool {
        let Ok(val) = obj.getattr(name) else {
            return false;
        };
        let Ok(dict) = val.cast_exact::<PyDict>() else {
            return false;
        };
        if dict.is_empty() {
            return writer.push_tag(0x21) && writer.push_u32(0);
        }
        if dict.len() > MAX_SMALL_CONTAINER {
            return false;
        }
        let mut pairs: Vec<(String, i64)> = Vec::with_capacity(dict.len());
        for (k, v) in dict.iter() {
            let Ok(ks) = k.cast_exact::<PyString>() else {
                return false;
            };
            let Ok(kt) = ks.to_str() else {
                return false;
            };
            if v.is_exact_instance_of::<PyBool>() {
                return false;
            }
            let Ok(vi) = v.cast_exact::<PyInt>() else {
                return false;
            };
            let Ok(n) = vi.extract::<i64>() else {
                return false;
            };
            pairs.push((kt.to_owned(), n));
        }
        pairs.sort_by(|a, b| a.0.cmp(&b.0));
        if !writer.push_tag(0x21) || !writer.push_u32(pairs.len() as u32) {
            return false;
        }
        for (k, n) in pairs {
            if !writer.push_str(&k) || !writer.push_i64(n) {
                return false;
            }
        }
        true
    }

    fn encode_full_card_stamp(
        py: Python<'_>,
        writer: &mut CanonicalWriter,
        card: &Bound<'_, PyAny>,
        card_cls: &Bound<'_, PyType>,
    ) -> bool {
        if !card.get_type().is(card_cls) {
            return false;
        }
        // Fail closed on complex structured card attachments/faces/compositions.
        if !card
            .getattr(intern!(py, "shared_type_doors"))
            .is_ok_and(|v| v.is_none())
            || !card
                .getattr(intern!(py, "permanent_composition"))
                .is_ok_and(|v| v.is_none())
            || !card
                .getattr(intern!(py, "phasing_record"))
                .is_ok_and(|v| v.is_none())
            || !card
                .getattr(intern!(py, "source_continuity"))
                .is_ok_and(|v| v.is_none())
        {
            return false;
        }
        let Some(goaded_opt) = getattr_optional(card, intern!(py, "goaded_by")) else {
            return false;
        };
        if let Some(goaded) = goaded_opt {
            let Ok(glist) = goaded.cast_exact::<PyList>() else {
                return false;
            };
            if !glist.is_empty() {
                return false;
            }
        }
        let Ok(card_oracle_obj) = card.getattr(intern!(py, "oracle_id")) else {
            return false;
        };
        let Ok(card_oracle_py) = card_oracle_obj.cast_exact::<PyString>() else {
            return false;
        };
        let Ok(card_oracle) = card_oracle_py.to_str() else {
            return false;
        };
        let Some(init_opt) = getattr_optional(card, intern!(py, "initial_identity")) else {
            return false;
        };
        if let Some(init_id) = init_opt
            && !init_id.is_none()
        {
            // Verify chosen is None and oracle_id matches card.oracle_id.
            let Some(chosen_opt) = getattr_optional(&init_id, intern!(py, "chosen")) else {
                return false;
            };
            if chosen_opt.is_some_and(|c| !c.is_none()) {
                return false;
            }
            let Ok(init_oracle_obj) = init_id.getattr(intern!(py, "oracle_id")) else {
                return false;
            };
            let Ok(init_oracle_py) = init_oracle_obj.cast_exact::<PyString>() else {
                return false;
            };
            if init_oracle_py.to_str().ok() != Some(card_oracle) {
                return false;
            }
            if !writer.push_tag(0x07) || !writer.push_str(card_oracle) {
                return false;
            }
        } else if !writer.push_none() {
            return false;
        }
        let Some(commander_designation) =
            extract_opt_str_attr(card, intern!(py, "commander_designation_id"))
        else {
            return false;
        };
        if !(encode_str_attr(writer, card, intern!(py, "object_id"))
            && encode_str_attr(writer, card, intern!(py, "oracle_id"))
            && encode_str_attr(writer, card, intern!(py, "printed_name"))
            && encode_str_attr(writer, card, intern!(py, "object_kind"))
            && encode_str_attr(writer, card, intern!(py, "owner"))
            && encode_str_attr(writer, card, intern!(py, "controller"))
            && encode_str_attr(writer, card, intern!(py, "zone"))
            && encode_i64_attr(writer, card, intern!(py, "zone_change_counter"))
            && encode_i64_attr(writer, card, intern!(py, "zone_timestamp"))
            && encode_opt_i64_attr(writer, card, intern!(py, "world_supertype_timestamp"))
            && encode_i64_attr(
                writer,
                card,
                intern!(py, "entered_battlefield_turn_sequence"),
            )
            && encode_bool_attr(writer, card, intern!(py, "is_token"))
            && encode_bool_attr(writer, card, intern!(py, "is_commander"))
            && writer.push_opt_str(commander_designation.as_deref())
            && encode_bool_attr(writer, card, intern!(py, "tapped"))
            && encode_bool_attr(writer, card, intern!(py, "face_down"))
            && encode_opt_str_attr(writer, card, intern!(py, "active_face"))
            && encode_bool_attr(writer, card, intern!(py, "phased_out"))
            && encode_bool_attr(writer, card, intern!(py, "has_left_battlefield"))
            && encode_i64_attr(writer, card, intern!(py, "transform_count"))
            && encode_opt_str_attr(writer, card, intern!(py, "attached_to"))
            && encode_str_list_attr(writer, card, intern!(py, "attachments"))
            && encode_opt_str_attr(writer, card, intern!(py, "attacking"))
            && encode_opt_str_attr(writer, card, intern!(py, "blocking"))
            && encode_opt_str_attr(writer, card, intern!(py, "battle_protector"))
            && encode_opt_i64_attr(writer, card, intern!(py, "monstrous_value"))
            && encode_bool_attr(writer, card, intern!(py, "renowned"))
            && encode_bool_attr(writer, card, intern!(py, "harnessed"))
            && encode_opt_i64_attr(writer, card, intern!(py, "suspected_at"))
            && encode_opt_i64_attr(writer, card, intern!(py, "class_level"))
            && encode_bool_attr(writer, card, intern!(py, "unearthed"))
            && encode_i64_attr(writer, card, intern!(py, "acquired_control_turn_count"))
            && encode_i64_attr(writer, card, intern!(py, "acquired_control_timestamp"))
            && encode_bool_attr(writer, card, intern!(py, "deathtouch_damage"))
            && encode_i64_attr(writer, card, intern!(py, "marked_damage"))
            && encode_i64_attr(writer, card, intern!(py, "regeneration_shields"))
            && encode_str_int_dict_attr(writer, card, intern!(py, "counters"))
            && encode_str_list_attr(writer, card, intern!(py, "temporary_keywords"))
            && encode_str_int_dict_attr(writer, card, intern!(py, "keyword_counter_timestamps")))
        {
            return false;
        }
        let Ok(ann) = card.getattr(intern!(py, "annotations")) else {
            return false;
        };
        let mut nodes = 0usize;
        encode_builtin_value(writer, &ann, 0, &mut nodes)
    }

    fn encode_compact_card_stamp(
        py: Python<'_>,
        writer: &mut CanonicalWriter,
        card: &Bound<'_, PyAny>,
        card_cls: &Bound<'_, PyType>,
    ) -> bool {
        if !card.get_type().is(card_cls) {
            return false;
        }
        let Ok(ann) = card.getattr(intern!(py, "annotations")) else {
            return false;
        };
        let Ok(ann_dict) = ann.cast_exact::<PyDict>() else {
            return false;
        };
        let Ok(cnt) = card.getattr(intern!(py, "counters")) else {
            return false;
        };
        let Ok(cnt_dict) = cnt.cast_exact::<PyDict>() else {
            return false;
        };
        // If an off-battlefield card has annotations or counters, encode full stamp.
        if !ann_dict.is_empty() || !cnt_dict.is_empty() {
            return writer.push_tag(0x31) && encode_full_card_stamp(py, writer, card, card_cls);
        }
        writer.push_tag(0x30)
            && encode_str_attr(writer, card, intern!(py, "object_id"))
            && encode_str_attr(writer, card, intern!(py, "oracle_id"))
            && encode_str_attr(writer, card, intern!(py, "object_kind"))
            && encode_str_attr(writer, card, intern!(py, "zone"))
            && encode_i64_attr(writer, card, intern!(py, "zone_change_counter"))
            && encode_bool_attr(writer, card, intern!(py, "is_token"))
            && encode_bool_attr(writer, card, intern!(py, "face_down"))
            && encode_opt_str_attr(writer, card, intern!(py, "active_face"))
    }

    fn encode_continuous_effects(
        py: Python<'_>,
        writer: &mut CanonicalWriter,
        state: &Bound<'_, PyAny>,
        effect_cls: &Bound<'_, PyType>,
    ) -> bool {
        let Ok(ce_obj) = state.getattr(intern!(py, "continuous_effects")) else {
            return false;
        };
        if ce_obj.is_none() {
            return writer.push_tag(0x40) && writer.push_u32(0);
        }
        let len = if let Ok(list) = ce_obj.cast_exact::<PyList>() {
            list.len()
        } else if let Ok(tup) = ce_obj.cast_exact::<PyTuple>() {
            tup.len()
        } else {
            return false;
        };
        if len == 0 {
            return writer.push_tag(0x40) && writer.push_u32(0);
        }
        // Fail closed when journal continuous effects are present so complex
        // effect predicates/operations/durations never risk a stale Tier B hit.
        let _ = effect_cls;
        if len > MAX_CONTINUOUS_EFFECTS {
            return false;
        }
        false
    }

    fn build_board_bytes(
        py: Python<'_>,
        ctx: &ValidatedContext<'_>,
        queried_card: &Bound<'_, PyAny>,
    ) -> Option<Vec<u8>> {
        let state = &ctx.state;
        // Require stack empty for Tier B so stack resolution effects cannot skew reads.
        let stack = state.getattr(intern!(py, "stack")).ok()?;
        let stack_list = stack.cast_exact::<PyList>().ok()?;
        if !stack_list.is_empty() {
            return None;
        }
        // Require soulbond_pairs absent/empty; fail closed on non-AttributeError failures.
        match getattr_optional(state, intern!(py, "soulbond_pairs")) {
            Some(Some(sb)) if !sb.is_none() && sb.is_truthy().ok()? => return None,
            Some(_) => {}
            None => return None,
        }
        let cards_obj = state.getattr(intern!(py, "cards")).ok()?;
        let cards = cards_obj.cast_exact::<PyDict>().ok()?;
        let queried_id_obj = queried_card.getattr(intern!(py, "object_id")).ok()?;
        let queried_id = queried_id_obj.cast_exact::<PyString>().ok()?;
        // Ensure queried card is the live authoritative instance in state.cards.
        match cards.get_item(queried_id).ok()? {
            Some(live) if live.is(queried_card) => {}
            _ => return None,
        }

        let mut writer = CanonicalWriter::new(1024, MAX_BOARD_BYTES);

        // Encode state-level metadata & version stamps (includes state.revision!).
        if !(encode_i64_attr(&mut writer, state, intern!(py, "revision"))
            && encode_i64_attr(&mut writer, state, intern!(py, "turn_sequence"))
            && encode_opt_str_attr(&mut writer, state, intern!(py, "active_player"))
            && encode_str_attr(&mut writer, state, intern!(py, "phase"))
            && encode_str_attr(&mut writer, state, intern!(py, "step"))
            && encode_opt_str_attr(&mut writer, state, intern!(py, "monarch"))
            && encode_opt_str_attr(&mut writer, state, intern!(py, "initiative"))
            && encode_opt_str_attr(&mut writer, state, intern!(py, "day_night"))
            && encode_opt_i64_attr(
                &mut writer,
                state,
                intern!(py, "characteristic_query_boundary_version"),
            )
            && encode_opt_i64_attr(
                &mut writer,
                state,
                intern!(py, "continuous_dependency_order_version"),
            )
            && encode_opt_i64_attr(&mut writer, state, intern!(py, "cast_face_offers_version"))
            && encode_opt_i64_attr(
                &mut writer,
                state,
                intern!(py, "split_permanent_face_values_version"),
            )
            && encode_opt_i64_attr(&mut writer, state, intern!(py, "control_history_version"))
            && encode_opt_i64_attr(
                &mut writer,
                state,
                intern!(py, "keyword_counter_timestamp_version"),
            )
            && encode_opt_i64_attr(
                &mut writer,
                state,
                intern!(py, "face_down_characteristics_version"),
            )
            && encode_opt_i64_attr(
                &mut writer,
                state,
                intern!(py, "saga_intrinsic_ability_version"),
            ))
        {
            return None;
        }
        if !writer.push_tag(extract_ledger_flags(state)?) {
            return None;
        }

        // Fail closed if continuous_effects journal is non-empty.
        if !encode_continuous_effects(py, &mut writer, state, &ctx.effect_cls) {
            return None;
        }

        // Encode commander_oracle_ids.
        let co_ids = state.getattr(intern!(py, "commander_oracle_ids")).ok()?;
        let mut nodes = 0usize;
        if !encode_builtin_value(&mut writer, &co_ids, 0, &mut nodes) {
            return None;
        }
        // Encode state.annotations (usually empty).
        let state_ann = state.getattr(intern!(py, "annotations")).ok()?;
        if !encode_builtin_value(&mut writer, &state_ann, 0, &mut nodes) {
            return None;
        }

        let turn_order_obj = state.getattr(intern!(py, "turn_order")).ok()?;
        let turn_order = turn_order_obj.cast_exact::<PyList>().ok()?;
        let players_obj = state.getattr(intern!(py, "players")).ok()?;
        let players = players_obj.cast_exact::<PyDict>().ok()?;
        if players.len() != turn_order.len() {
            return None;
        }
        if !writer.push_tag(0x50) || !writer.push_u32(turn_order.len() as u32) {
            return None;
        }

        let mut bf_count = 0usize;
        let mut found_queried = false;
        let bf_key = intern!(py, "battlefield");
        let cmd_key = intern!(py, "command");
        let compact_zones = [
            intern!(py, "graveyard"),
            intern!(py, "exile"),
            intern!(py, "hand"),
        ];
        let lib_key = intern!(py, "library");
        let zones_attr = intern!(py, "zones");

        for seat_item in turn_order.iter() {
            let seat = seat_item.cast_exact::<PyString>().ok()?;
            let seat_str = seat.to_str().ok()?;
            if !writer.push_str(seat_str) {
                return None;
            }
            let player = players.get_item(seat).ok()??;
            if !(encode_bool_attr(&mut writer, &player, intern!(py, "in_game"))
                && encode_i64_attr(&mut writer, &player, intern!(py, "life"))
                && encode_i64_attr(&mut writer, &player, intern!(py, "poison"))
                && encode_i64_attr(&mut writer, &player, intern!(py, "energy"))
                && encode_str_int_dict_attr(&mut writer, &player, intern!(py, "counters"))
                && encode_str_list_attr(&mut writer, &player, intern!(py, "attachments")))
            {
                return None;
            }
            if !player
                .getattr(intern!(py, "dungeon_journey"))
                .is_ok_and(|d| d.is_none())
            {
                return None;
            }
            let stats = player.getattr(intern!(py, "stats")).ok()?;
            let mut pnodes = 0usize;
            if !encode_builtin_value(&mut writer, &stats, 0, &mut pnodes) {
                return None;
            }
            let pairing = player.getattr(intern!(py, "commander_pairing")).ok()?;
            if !pairing.is_none() {
                return None;
            }

            let zones_obj = player.getattr(zones_attr).ok()?;
            let zones = zones_obj.cast_exact::<PyDict>().ok()?;

            // Battlefield: full stamp for every permanent.
            let bf_obj = zones.get_item(bf_key).ok()??;
            let bf_list = bf_obj.cast_exact::<PyList>().ok()?;
            bf_count += bf_list.len();
            if bf_count > MAX_BATTLEFIELD_PERMANENTS
                || !writer.push_tag(0x51)
                || !writer.push_u32(bf_list.len() as u32)
            {
                return None;
            }
            for oid_obj in bf_list.iter() {
                let oid = oid_obj.cast_exact::<PyString>().ok()?;
                let card = cards.get_item(oid).ok()??;
                if card.is(queried_card) {
                    found_queried = true;
                }
                if !encode_full_card_stamp(py, &mut writer, &card, &ctx.card_cls) {
                    return None;
                }
            }

            // Command zone: full stamp (catches Ring emblems & commanders).
            let cmd_obj = zones.get_item(cmd_key).ok()??;
            let cmd_list = cmd_obj.cast_exact::<PyList>().ok()?;
            if cmd_list.len() > MAX_COMMAND_CARDS
                || !writer.push_tag(0x52)
                || !writer.push_u32(cmd_list.len() as u32)
            {
                return None;
            }
            for oid_obj in cmd_list.iter() {
                let oid = oid_obj.cast_exact::<PyString>().ok()?;
                let card = cards.get_item(oid).ok()??;
                if !encode_full_card_stamp(py, &mut writer, &card, &ctx.card_cls) {
                    return None;
                }
            }

            // Graveyard, exile, hand: compact stamp (full stamp if annotated/countered).
            for zkey in compact_zones {
                let z_obj = zones.get_item(zkey).ok()??;
                let z_list = z_obj.cast_exact::<PyList>().ok()?;
                if !writer.push_tag(0x53) || !writer.push_u32(z_list.len() as u32) {
                    return None;
                }
                for oid_obj in z_list.iter() {
                    let oid = oid_obj.cast_exact::<PyString>().ok()?;
                    let card = cards.get_item(oid).ok()??;
                    if !encode_compact_card_stamp(py, &mut writer, &card, &ctx.card_cls) {
                        return None;
                    }
                }
            }

            // Library: length + top card identity/incarnation/oracle_id.
            let lib_obj = zones.get_item(lib_key).ok()??;
            let lib_list = lib_obj.cast_exact::<PyList>().ok()?;
            if !writer.push_tag(0x54) || !writer.push_u32(lib_list.len() as u32) {
                return None;
            }
            if !lib_list.is_empty() {
                let top_oid_obj = lib_list.get_item(0).ok()?;
                let top_oid = top_oid_obj.cast_exact::<PyString>().ok()?;
                let top_card = cards.get_item(top_oid).ok()??;
                if !encode_compact_card_stamp(py, &mut writer, &top_card, &ctx.card_cls) {
                    return None;
                }
            }
        }

        if !found_queried {
            return None;
        }
        Some(writer.bytes)
    }

    #[pyfunction]
    #[pyo3(signature = (
        host,
        card,
        printed_entry_characteristics,
        ignore_face_down,
        maximum_layer,
        include_base_power,
        enforce_static_components,
        retain_unlayered_library,
        retain_activated_models,
        include_display,
        default_front,
        stock_guards,
        off_bf_effects_empty,
        deepcopy,
        frozen_slots = None,
    ))]
    #[allow(clippy::too_many_arguments)]
    pub fn effective_card_cache_lookup<'py>(
        py: Python<'py>,
        host: &Bound<'py, PyAny>,
        card: &Bound<'py, PyAny>,
        printed_entry_characteristics: bool,
        ignore_face_down: bool,
        maximum_layer: i8,
        include_base_power: bool,
        enforce_static_components: bool,
        retain_unlayered_library: bool,
        retain_activated_models: bool,
        include_display: bool,
        default_front: bool,
        stock_guards: &Bound<'py, PyTuple>,
        off_bf_effects_empty: bool,
        deepcopy: &Bound<'py, PyAny>,
        frozen_slots: Option<&Bound<'py, PyTuple>>,
    ) -> PyResult<Option<Bound<'py, PyAny>>> {
        let Some(ctx) = validate_context(py, host, stock_guards)? else {
            return Ok(None);
        };
        if sync_engine_epoch(
            &ctx.cache_owner,
            &ctx.catalog_version,
            &ctx.semantics_identity,
            &ctx.epoch,
        )? {
            return Ok(None);
        }
        if !card.get_type().is(&ctx.card_cls) {
            return Ok(None);
        }

        // Tier A: plain off-battlefield non-stack card.
        if off_bf_effects_empty
            && let Some((oracle_id, zone)) = is_plain_off_battlefield_card(py, card, &ctx.card_cls)?
            && let Some(key) = build_tier_a_key(
                &ctx,
                oracle_id,
                zone,
                default_front,
                printed_entry_characteristics,
                ignore_face_down,
                maximum_layer,
                include_base_power,
                enforce_static_components,
                retain_unlayered_library,
                retain_activated_models,
                include_display,
            )
        {
            let addr = ctx.cache_owner.as_ptr() as usize;
            let hit = ENGINE_CACHES.with(|cell| {
                let mut map = cell.borrow_mut();
                let entry = map.get_mut(&addr)?;
                if !entry.matches_owner(&ctx.cache_owner) {
                    return None;
                }
                let cached = entry.store.get_tier_a(&key)?;
                Some((cached.value.clone_ref(py), cached.detached_wrapper))
            });
            if let Some((stored, detached_wrapper)) = hit {
                let copied =
                    copy_characteristic_snapshot(stored.bind(py), deepcopy, false, frozen_slots)?;
                if detached_wrapper {
                    return ctx.detached_cls.call1((copied,)).map(Some);
                }
                return PyTuple::new(py, [copied, py.None().into_bound(py)])
                    .map(|t| Some(t.into_any()));
            }
            return Ok(None);
        }

        // Tier B: battlefield permanent with exact canonical board stamp.
        let zone_obj = card.getattr(intern!(py, "zone"))?;
        if zone_obj
            .cast_exact::<PyString>()
            .ok()
            .and_then(|z| z.to_str().ok())
            != Some("battlefield")
        {
            return Ok(None);
        }
        let Some(board_bytes) = build_board_bytes(py, &ctx, card) else {
            return Ok(None);
        };
        let oid_obj = card.getattr(intern!(py, "object_id"))?;
        let Ok(oid_str) = oid_obj.cast_exact::<PyString>()?.to_str() else {
            return Ok(None);
        };
        let key = TierBKey {
            object_id: oid_str.to_owned(),
            default_front,
            printed_entry_characteristics,
            ignore_face_down,
            maximum_layer,
            include_base_power,
            enforce_static_components,
            retain_unlayered_library,
            retain_activated_models,
            include_display,
        };
        let addr = ctx.cache_owner.as_ptr() as usize;
        let hit = ENGINE_CACHES.with(|cell| {
            let mut map = cell.borrow_mut();
            let entry = map.get_mut(&addr)?;
            if !entry.matches_owner(&ctx.cache_owner) {
                return None;
            }
            let cached = entry.store.get_tier_b(&board_bytes, &key)?;
            Some((cached.value.clone_ref(py), cached.detached_wrapper))
        });
        if let Some((stored, _detached_wrapper)) = hit {
            let copied =
                copy_characteristic_snapshot(stored.bind(py), deepcopy, false, frozen_slots)?;
            return Ok(Some(copied));
        }
        Ok(None)
    }

    #[pyfunction]
    #[pyo3(signature = (
        host,
        card,
        printed_entry_characteristics,
        ignore_face_down,
        maximum_layer,
        include_base_power,
        enforce_static_components,
        retain_unlayered_library,
        retain_activated_models,
        include_display,
        default_front,
        stock_guards,
        off_bf_effects_empty,
        tier_a_unlayered,
        result,
        deepcopy,
        frozen_slots = None,
    ))]
    #[allow(clippy::too_many_arguments)]
    pub fn effective_card_cache_store<'py>(
        py: Python<'py>,
        host: &Bound<'py, PyAny>,
        card: &Bound<'py, PyAny>,
        printed_entry_characteristics: bool,
        ignore_face_down: bool,
        maximum_layer: i8,
        include_base_power: bool,
        enforce_static_components: bool,
        retain_unlayered_library: bool,
        retain_activated_models: bool,
        include_display: bool,
        default_front: bool,
        stock_guards: &Bound<'py, PyTuple>,
        off_bf_effects_empty: bool,
        tier_a_unlayered: bool,
        result: &Bound<'py, PyAny>,
        deepcopy: &Bound<'py, PyAny>,
        frozen_slots: Option<&Bound<'py, PyTuple>>,
    ) -> PyResult<bool> {
        let Some(ctx) = validate_context(py, host, stock_guards)? else {
            return Ok(false);
        };
        sync_engine_epoch(
            &ctx.cache_owner,
            &ctx.catalog_version,
            &ctx.semantics_identity,
            &ctx.epoch,
        )?;
        if !card.get_type().is(&ctx.card_cls) {
            return Ok(false);
        }

        // Tier A store: only unlayered plain off-battlefield non-stack cards with no runtime handlers.
        if tier_a_unlayered
            && off_bf_effects_empty
            && let Some((oracle_id, zone)) = is_plain_off_battlefield_card(py, card, &ctx.card_cls)?
            && let Some(key) = build_tier_a_key(
                &ctx,
                oracle_id.clone(),
                zone,
                default_front,
                printed_entry_characteristics,
                ignore_face_down,
                maximum_layer,
                include_base_power,
                enforce_static_components,
                retain_unlayered_library,
                retain_activated_models,
                include_display,
            )
        {
            // Match _read_compiled_base invariant: skip oracles with runtime_handler_programs.
            let handlers = ctx.semantics.call_method(
                intern!(py, "runtime_handler_programs_for_oracle"),
                (oracle_id,),
                Some(&{
                    let kw = PyDict::new(py);
                    kw.set_item(intern!(py, "active_zone"), intern!(py, "all"))?;
                    kw.set_item(
                        intern!(py, "event"),
                        intern!(py, "characteristics.evaluate"),
                    )?;
                    kw
                }),
            )?;
            if handlers.is_truthy()? {
                return Ok(false);
            }
            let (payload, detached_wrapper) = if result.get_type().is(&ctx.detached_cls) {
                (result.getattr(intern!(py, "fields"))?, true)
            } else if let Ok(tup) = result.cast_exact::<PyTuple>()
                && tup.len() == 2
                && tup.get_item(1)?.is_none()
            {
                (tup.get_item(0)?, false)
            } else {
                return Ok(false);
            };
            let detached =
                copy_characteristic_snapshot(&payload, deepcopy, false, frozen_slots)?.unbind();
            let addr = ctx.cache_owner.as_ptr() as usize;
            ENGINE_CACHES.with(|cell| {
                let mut map = cell.borrow_mut();
                if let Some(entry) = map.get_mut(&addr)
                    && entry.matches_owner(&ctx.cache_owner)
                {
                    entry.store.insert_tier_a(
                        key,
                        CachedValue {
                            value: detached,
                            detached_wrapper,
                        },
                    );
                }
            });
            return Ok(true);
        }

        // Tier B store: battlefield permanent with exact canonical board stamp.
        let zone_obj = card.getattr(intern!(py, "zone"))?;
        if zone_obj
            .cast_exact::<PyString>()
            .ok()
            .and_then(|z| z.to_str().ok())
            != Some("battlefield")
        {
            return Ok(false);
        }
        let Ok(tup) = result.cast_exact::<PyTuple>() else {
            return Ok(false);
        };
        if tup.len() != 2 {
            return Ok(false);
        }
        let Some(board_bytes) = build_board_bytes(py, &ctx, card) else {
            return Ok(false);
        };
        let oid_obj = card.getattr(intern!(py, "object_id"))?;
        let Ok(oid_str) = oid_obj.cast_exact::<PyString>()?.to_str() else {
            return Ok(false);
        };
        let key = TierBKey {
            object_id: oid_str.to_owned(),
            default_front,
            printed_entry_characteristics,
            ignore_face_down,
            maximum_layer,
            include_base_power,
            enforce_static_components,
            retain_unlayered_library,
            retain_activated_models,
            include_display,
        };
        let detached =
            copy_characteristic_snapshot(result, deepcopy, false, frozen_slots)?.unbind();
        let addr = ctx.cache_owner.as_ptr() as usize;
        ENGINE_CACHES.with(|cell| {
            let mut map = cell.borrow_mut();
            if let Some(entry) = map.get_mut(&addr)
                && entry.matches_owner(&ctx.cache_owner)
            {
                entry.store.insert_tier_b(
                    board_bytes,
                    key,
                    CachedValue {
                        value: detached,
                        detached_wrapper: false,
                    },
                );
            }
        });
        Ok(true)
    }

    #[pyfunction]
    pub fn effective_card_cache_invalidate(host: &Bound<'_, PyAny>) -> PyResult<bool> {
        let py = host.py();
        let mut owner = host.clone();
        let mut depth = 0usize;
        while owner.hasattr(intern!(py, "original"))?
            && owner.get_type().name()?.to_str().ok() == Some("CharacteristicReadHost")
        {
            depth += 1;
            if depth > 8 {
                return Ok(false);
            }
            owner = owner.getattr(intern!(py, "original"))?;
        }
        clear_engine_cache(&owner);
        Ok(true)
    }

    #[pyfunction]
    pub fn effective_card_cache_stats(
        host: &Bound<'_, PyAny>,
    ) -> PyResult<(usize, usize, u64, u64, u64, u64)> {
        let py = host.py();
        let mut owner = host.clone();
        let mut depth = 0usize;
        while owner.hasattr(intern!(py, "original"))?
            && owner.get_type().name()?.to_str().ok() == Some("CharacteristicReadHost")
        {
            depth += 1;
            if depth > 8 {
                return Ok((0, 0, 0, 0, 0, 0));
            }
            owner = owner.getattr(intern!(py, "original"))?;
        }
        let addr = owner.as_ptr() as usize;
        Ok(ENGINE_CACHES.with(|cell| {
            let map = cell.borrow();
            match map.get(&addr) {
                Some(entry) if entry.matches_owner(&owner) => (
                    entry.store.tier_a.len(),
                    entry.store.tier_b.len(),
                    entry.store.tier_a_hits,
                    entry.store.tier_b_hits,
                    entry.store.misses,
                    entry.store.invalidations,
                ),
                _ => (0, 0, 0, 0, 0, 0),
            }
        }))
    }
}

#[cfg(feature = "python")]
pub use python_impl::{
    EFFECTIVE_CARD_CACHE_ABI, effective_card_cache_invalidate, effective_card_cache_lookup,
    effective_card_cache_stats, effective_card_cache_store,
};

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
