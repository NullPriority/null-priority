//! Static object queries over facts already authorized by the rules owner.

use crate::battlefield::{Plan, Row, matches};
use std::collections::BTreeSet;

#[derive(Debug, Clone)]
#[cfg_attr(feature = "python", derive(pyo3::FromPyObject), pyo3(from_item_all))]
pub struct StaticQuery {
    pub plan: Plan,
    pub owner: Option<String>,
    pub controller: Option<String>,
    pub nonowner_control: bool,
    pub excluded_controllers: Vec<String>,
    pub commander: Option<bool>,
    pub token: Option<bool>,
    pub tapped: Option<bool>,
    pub known_to_actor: Option<bool>,
    pub exclude_ref: Option<String>,
    pub mana_value_max: Option<f64>,
    pub minimum_color_count: Option<usize>,
    pub keywords_all: Vec<String>,
    pub keywords_none: Vec<String>,
    pub numeric: Option<(u8, bool, i64)>,
    pub state: Option<(u16, u16)>,
    pub counters: Option<(bool, Option<String>, u64)>,
    pub receiver_union: Vec<(Plan, Option<String>)>,
}

#[derive(Debug, Clone)]
#[cfg_attr(feature = "python", derive(pyo3::FromPyObject), pyo3(from_item_all))]
pub struct ObjectFacts {
    pub row: Row,
    pub owner: String,
    pub controller: String,
    pub reference: String,
    pub commander: bool,
    pub token: bool,
    pub tapped: bool,
    pub known_to_actor: bool,
    pub mana_value: f64,
    pub keyword_types: Vec<String>,
    pub power: Option<i64>,
    pub toughness: Option<i64>,
    pub state_flags: Option<u16>,
    pub counters: Option<Vec<(String, u64)>>,
    pub counter_total: Option<u128>,
}

pub fn accepts(facts: &ObjectFacts, query: &StaticQuery) -> bool {
    if !matches(&facts.row, &query.plan)
        || query
            .owner
            .as_ref()
            .is_some_and(|value| *value != facts.owner)
        || query
            .controller
            .as_ref()
            .is_some_and(|value| *value != facts.controller)
        || (query.nonowner_control
            && (facts.owner.is_empty()
                || facts.controller.is_empty()
                || facts.owner == facts.controller))
        || query.excluded_controllers.contains(&facts.controller)
        || query
            .commander
            .is_some_and(|value| value != facts.commander)
        || query.token.is_some_and(|value| value != facts.token)
        || query.tapped.is_some_and(|value| value != facts.tapped)
        || query
            .known_to_actor
            .is_some_and(|value| value != facts.known_to_actor)
        || query.exclude_ref.as_ref() == Some(&facts.reference)
        || query.mana_value_max.is_some_and(|value| {
            !matches!(
                facts.mana_value.partial_cmp(&value),
                Some(std::cmp::Ordering::Less | std::cmp::Ordering::Equal)
            )
        })
        || !query
            .keywords_all
            .iter()
            .all(|value| facts.keyword_types.contains(value))
        || query
            .keywords_none
            .iter()
            .any(|value| facts.keyword_types.contains(value))
        || (!query.receiver_union.is_empty()
            && !query.receiver_union.iter().any(|(plan, exclude_ref)| {
                matches(&facts.row, plan) && exclude_ref.as_ref() != Some(&facts.reference)
            }))
    {
        return false;
    }
    query
        .minimum_color_count
        .is_none_or(|minimum| facts.row.4.iter().collect::<BTreeSet<_>>().len() >= minimum)
        && query
            .numeric
            .is_none_or(|predicate| matches_numeric(facts.power, facts.toughness, predicate))
        && query.state.is_none_or(|(required, excluded)| {
            facts
                .state_flags
                .is_some_and(|flags| flags & required == required && flags & excluded == 0)
        })
        && query
            .counters
            .as_ref()
            .is_none_or(|(absence, name, minimum)| {
                let count = if let Some(name) = name {
                    facts.counters.as_ref().map(|counters| {
                        counters
                            .iter()
                            .find(|(counter, _)| counter == name)
                            .map_or(0, |(_, count)| u128::from(*count))
                    })
                } else {
                    facts.counter_total
                };
                count.is_some_and(|count| {
                    if *absence {
                        count == 0
                    } else {
                        count >= u128::from(*minimum)
                    }
                })
            })
}

pub(crate) fn matches_numeric(
    power: Option<i64>,
    toughness: Option<i64>,
    (kind, at_least, threshold): (u8, bool, i64),
) -> bool {
    let threshold = i128::from(threshold);
    let permits = |value: i128| {
        if at_least {
            value >= threshold
        } else {
            value <= threshold
        }
    };
    let power = power.map(i128::from);
    let toughness = toughness.map(i128::from);
    match kind {
        0 => power.is_some_and(permits),
        1 => toughness.is_some_and(permits),
        2 => power.is_some_and(permits) || toughness.is_some_and(permits),
        3 => power.zip(toughness).is_some_and(|(a, b)| permits(a + b)),
        4 => !at_least && power == Some(threshold) && toughness == Some(threshold),
        _ => false,
    }
}

pub fn select(rows: &[ObjectFacts], query: &StaticQuery) -> Vec<usize> {
    rows.iter()
        .enumerate()
        .filter_map(|(index, facts)| accepts(facts, query).then_some(index))
        .collect()
}

#[cfg(feature = "python")]
mod direct_python {
    use super::{StaticQuery, matches_numeric};
    use crate::battlefield::Plan;
    use pyo3::intern;
    use pyo3::prelude::*;
    use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyString, PyTuple, PyType};
    use std::cmp::Ordering;

    pub(crate) struct InternedRowCoreFields<'py> {
        pub(crate) zone: &'py Bound<'py, PyString>,
        pub(crate) controller: &'py Bound<'py, PyString>,
        pub(crate) types: &'py Bound<'py, PyString>,
        pub(crate) subtypes: &'py Bound<'py, PyString>,
        pub(crate) supertypes: &'py Bound<'py, PyString>,
        pub(crate) colors: &'py Bound<'py, PyString>,
        pub(crate) phased_out: &'py Bound<'py, PyString>,
        pub(crate) effective_power: &'py Bound<'py, PyString>,
        pub(crate) effective_toughness: &'py Bound<'py, PyString>,
        pub(crate) keywords: &'py Bound<'py, PyString>,
    }

    impl<'py> InternedRowCoreFields<'py> {
        pub(crate) fn new(py: Python<'py>) -> Self {
            Self {
                zone: intern!(py, "zone"),
                controller: intern!(py, "controller"),
                types: intern!(py, "types"),
                subtypes: intern!(py, "subtypes"),
                supertypes: intern!(py, "supertypes"),
                colors: intern!(py, "colors"),
                phased_out: intern!(py, "phased_out"),
                effective_power: intern!(py, "effective_power"),
                effective_toughness: intern!(py, "effective_toughness"),
                keywords: intern!(py, "keywords"),
            }
        }
    }

    pub(crate) fn validate_row_type(
        row: &Bound<'_, PyAny>,
        row_type: &Bound<'_, PyType>,
    ) -> Option<()> {
        row.get_type().is(row_type).then_some(())
    }

    pub(crate) fn read_str_attr<'py>(
        row: &Bound<'py, PyAny>,
        field: &Bound<'py, PyString>,
    ) -> Option<Bound<'py, PyString>> {
        row.getattr(field)
            .ok()?
            .cast_exact::<PyString>()
            .ok()
            .cloned()
    }

    pub(crate) fn read_opt_str_attr<'py>(
        row: &Bound<'py, PyAny>,
        field: &Bound<'py, PyString>,
    ) -> Option<Option<Bound<'py, PyString>>> {
        let value = row.getattr(field).ok()?;
        if value.is_none() {
            Some(None)
        } else {
            Some(Some(value.cast_exact::<PyString>().ok()?.clone()))
        }
    }

    pub(crate) fn read_tuple_attr<'py>(
        row: &Bound<'py, PyAny>,
        field: &Bound<'py, PyString>,
    ) -> Option<Bound<'py, PyTuple>> {
        row.getattr(field)
            .ok()?
            .cast_exact::<PyTuple>()
            .ok()
            .cloned()
    }

    pub(crate) fn read_bool_attr<'py>(
        row: &Bound<'py, PyAny>,
        field: &Bound<'py, PyString>,
    ) -> Option<bool> {
        Some(
            row.getattr(field)
                .ok()?
                .cast_exact::<PyBool>()
                .ok()?
                .is_true(),
        )
    }

    pub(crate) fn read_stat_attr<'py>(
        row: &Bound<'py, PyAny>,
        field: &Bound<'py, PyString>,
    ) -> Option<Option<i64>> {
        let value = row.getattr(field).ok()?;
        if value.is_none() {
            Some(None)
        } else {
            Some(Some(
                value.cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            ))
        }
    }

    pub(crate) fn all_exact_str(tuple: &Bound<'_, PyTuple>) -> bool {
        tuple
            .iter()
            .all(|term| term.is_exact_instance_of::<PyString>())
    }

    pub(crate) struct InternedQueryFields<'py> {
        pub(crate) core: InternedRowCoreFields<'py>,
        owner: &'py Bound<'py, PyString>,
        pub(crate) reference: &'py Bound<'py, PyString>,
        commander: &'py Bound<'py, PyString>,
        token: &'py Bound<'py, PyString>,
        tapped: &'py Bound<'py, PyString>,
        known_to_actor: &'py Bound<'py, PyString>,
        pub(crate) mana_value: &'py Bound<'py, PyString>,
        counters: &'py Bound<'py, PyString>,
        lookup: &'py Bound<'py, PyString>,
        entered_this_turn: &'py Bound<'py, PyString>,
        attacking: &'py Bound<'py, PyString>,
        blocking: &'py Bound<'py, PyString>,
        enchanted: &'py Bound<'py, PyString>,
        equipped: &'py Bound<'py, PyString>,
        modified: &'py Bound<'py, PyString>,
        monstrous_value: &'py Bound<'py, PyString>,
        face_down: &'py Bound<'py, PyString>,
    }

    impl<'py> InternedQueryFields<'py> {
        pub(crate) fn new(py: Python<'py>) -> Self {
            Self {
                core: InternedRowCoreFields::new(py),
                owner: intern!(py, "owner"),
                reference: intern!(py, "ref"),
                commander: intern!(py, "commander"),
                token: intern!(py, "token"),
                tapped: intern!(py, "tapped"),
                known_to_actor: intern!(py, "known_to_actor"),
                mana_value: intern!(py, "mana_value"),
                counters: intern!(py, "counters"),
                lookup: intern!(py, "_lookup"),
                entered_this_turn: intern!(py, "entered_this_turn"),
                attacking: intern!(py, "attacking"),
                blocking: intern!(py, "blocking"),
                enchanted: intern!(py, "enchanted"),
                equipped: intern!(py, "equipped"),
                modified: intern!(py, "modified"),
                monstrous_value: intern!(py, "monstrous_value"),
                face_down: intern!(py, "face_down"),
            }
        }
    }

    pub(crate) fn frozen_map_lookup<'py>(
        obj: &Bound<'py, PyAny>,
        frozen_map_type: &Bound<'py, PyType>,
        lookup_field: &Bound<'py, PyString>,
    ) -> Option<Bound<'py, PyDict>> {
        if !obj.get_type().is(frozen_map_type) {
            return None;
        }
        obj.getattr(lookup_field)
            .ok()?
            .cast_exact::<PyDict>()
            .ok()
            .cloned()
    }

    pub(crate) struct RowCache<'py, 'a> {
        row: &'a Bound<'py, PyAny>,
        fields: &'a InternedQueryFields<'py>,
        frozen_map_type: Option<&'a Bound<'py, PyType>>,
        zone: Option<Bound<'py, PyString>>,
        types: Option<Bound<'py, PyTuple>>,
        subtypes: Option<Bound<'py, PyTuple>>,
        supertypes: Option<Bound<'py, PyTuple>>,
        colors: Option<Bound<'py, PyTuple>>,
        phased_out: Option<bool>,
        owner: Option<Bound<'py, PyString>>,
        controller: Option<Option<Bound<'py, PyString>>>,
        reference: Option<Bound<'py, PyString>>,
        commander: Option<bool>,
        token: Option<bool>,
        tapped: Option<bool>,
        known_to_actor: Option<bool>,
        mana_value: Option<f64>,
        power: Option<Option<i64>>,
        toughness: Option<Option<i64>>,
        state_flags: Option<u16>,
        counters_dict: Option<Bound<'py, PyDict>>,
        counter_total: Option<u128>,
    }

    impl<'py, 'a> RowCache<'py, 'a> {
        pub(crate) fn new(
            row: &'a Bound<'py, PyAny>,
            fields: &'a InternedQueryFields<'py>,
            frozen_map_type: Option<&'a Bound<'py, PyType>>,
        ) -> Self {
            Self {
                row,
                fields,
                frozen_map_type,
                zone: None,
                types: None,
                subtypes: None,
                supertypes: None,
                colors: None,
                phased_out: None,
                owner: None,
                controller: None,
                reference: None,
                commander: None,
                token: None,
                tapped: None,
                known_to_actor: None,
                mana_value: None,
                power: None,
                toughness: None,
                state_flags: None,
                counters_dict: None,
                counter_total: None,
            }
        }

        pub(crate) fn zone(&mut self) -> Option<&str> {
            if self.zone.is_none() {
                self.zone = Some(read_str_attr(self.row, self.fields.core.zone)?);
            }
            self.zone.as_ref()?.to_str().ok()
        }

        pub(crate) fn types(&mut self) -> Option<Bound<'py, PyTuple>> {
            if self.types.is_none() {
                self.types = Some(read_tuple_attr(self.row, self.fields.core.types)?);
            }
            self.types.clone()
        }

        fn subtypes(&mut self) -> Option<Bound<'py, PyTuple>> {
            if self.subtypes.is_none() {
                self.subtypes = Some(read_tuple_attr(self.row, self.fields.core.subtypes)?);
            }
            self.subtypes.clone()
        }

        fn supertypes(&mut self) -> Option<Bound<'py, PyTuple>> {
            if self.supertypes.is_none() {
                self.supertypes = Some(read_tuple_attr(self.row, self.fields.core.supertypes)?);
            }
            self.supertypes.clone()
        }

        pub(crate) fn colors(&mut self) -> Option<Bound<'py, PyTuple>> {
            if self.colors.is_none() {
                self.colors = Some(read_tuple_attr(self.row, self.fields.core.colors)?);
            }
            self.colors.clone()
        }

        fn phased_out(&mut self) -> Option<bool> {
            if self.phased_out.is_none() {
                self.phased_out = Some(read_bool_attr(self.row, self.fields.core.phased_out)?);
            }
            self.phased_out
        }

        fn owner(&mut self) -> Option<&str> {
            if self.owner.is_none() {
                self.owner = Some(read_str_attr(self.row, self.fields.owner)?);
            }
            self.owner.as_ref()?.to_str().ok()
        }

        pub(crate) fn controller_opt(&mut self) -> Option<Option<&str>> {
            if self.controller.is_none() {
                self.controller = Some(read_opt_str_attr(self.row, self.fields.core.controller)?);
            }
            match self.controller.as_ref()? {
                Some(s) => Some(Some(s.to_str().ok()?)),
                None => Some(None),
            }
        }

        pub(crate) fn controller(&mut self) -> Option<&str> {
            match self.controller_opt()? {
                Some(s) => Some(s),
                None => Some(""),
            }
        }

        pub(crate) fn reference(&mut self) -> Option<&str> {
            if self.reference.is_none() {
                self.reference = Some(read_str_attr(self.row, self.fields.reference)?);
            }
            self.reference.as_ref()?.to_str().ok()
        }

        fn commander(&mut self) -> Option<bool> {
            if self.commander.is_none() {
                self.commander = Some(read_bool_attr(self.row, self.fields.commander)?);
            }
            self.commander
        }

        fn token(&mut self) -> Option<bool> {
            if self.token.is_none() {
                self.token = Some(read_bool_attr(self.row, self.fields.token)?);
            }
            self.token
        }

        fn tapped(&mut self) -> Option<bool> {
            if self.tapped.is_none() {
                self.tapped = Some(read_bool_attr(self.row, self.fields.tapped)?);
            }
            self.tapped
        }

        fn known_to_actor(&mut self) -> Option<bool> {
            if self.known_to_actor.is_none() {
                self.known_to_actor = Some(read_bool_attr(self.row, self.fields.known_to_actor)?);
            }
            self.known_to_actor
        }

        pub(crate) fn mana_value_raw(&mut self) -> Option<f64> {
            if self.mana_value.is_none() {
                let value = self.row.getattr(self.fields.mana_value).ok()?;
                let mv = if let Ok(int_val) = value.cast_exact::<PyInt>() {
                    let raw = int_val.extract::<i64>().ok()?;
                    if raw < 0 || raw >= (1i64 << 53) {
                        return None;
                    }
                    raw as f64
                } else if let Ok(float_val) = value.cast_exact::<PyFloat>() {
                    float_val.value()
                } else {
                    return None;
                };
                self.mana_value = Some(mv);
            }
            self.mana_value
        }

        fn mana_value(&mut self) -> Option<f64> {
            self.mana_value_raw()
                .filter(|&raw| raw >= 0.0 || raw.is_nan())
        }

        fn power(&mut self) -> Option<Option<i64>> {
            if self.power.is_none() {
                self.power = Some(read_stat_attr(self.row, self.fields.core.effective_power)?);
            }
            self.power
        }

        fn toughness(&mut self) -> Option<Option<i64>> {
            if self.toughness.is_none() {
                self.toughness = Some(read_stat_attr(
                    self.row,
                    self.fields.core.effective_toughness,
                )?);
            }
            self.toughness
        }

        fn counters_dict(&mut self) -> Option<Bound<'py, PyDict>> {
            if self.counters_dict.is_none() {
                let fm_type = self.frozen_map_type?;
                let counters = self.row.getattr(self.fields.counters).ok()?;
                let lookup = frozen_map_lookup(&counters, fm_type, self.fields.lookup)?;
                self.counters_dict = Some(lookup);
            }
            self.counters_dict.clone()
        }

        fn ensure_counters_validated(&mut self) -> Option<(Bound<'py, PyDict>, u128)> {
            let dict = self.counters_dict()?;
            if self.counter_total.is_none() {
                let mut total: u128 = 0;
                for (key, value) in dict.iter() {
                    let name = key.cast_exact::<PyString>().ok()?.to_str().ok()?;
                    if !is_normalized_ascii_counter_name(name) {
                        return None;
                    }
                    let count = value.cast_exact::<PyInt>().ok()?.extract::<u64>().ok()?;
                    total = total.checked_add(u128::from(count))?;
                }
                self.counter_total = Some(total);
            }
            Some((dict, self.counter_total?))
        }

        fn state_flags(&mut self) -> Option<u16> {
            if self.state_flags.is_none() {
                // Verify row.counters is an exact FrozenMap, matching _native_state_facts.
                let _ = self.counters_dict()?;
                let entered = read_bool_attr(self.row, self.fields.entered_this_turn)?;
                let tapped = self.tapped()?;
                let attacking = read_bool_attr(self.row, self.fields.attacking)?;
                let blocking = read_bool_attr(self.row, self.fields.blocking)?;
                let enchanted = read_bool_attr(self.row, self.fields.enchanted)?;
                let equipped = read_bool_attr(self.row, self.fields.equipped)?;
                let modified = read_bool_attr(self.row, self.fields.modified)?;
                let monstrous = !self
                    .row
                    .getattr(self.fields.monstrous_value)
                    .ok()?
                    .is_none();
                let face_down = read_bool_attr(self.row, self.fields.face_down)?;
                let mut flags = 0u16;
                flags |= u16::from(entered);
                flags |= u16::from(tapped) << 1;
                flags |= u16::from(attacking) << 2;
                flags |= u16::from(blocking) << 3;
                flags |= u16::from(enchanted) << 4;
                flags |= u16::from(equipped) << 5;
                flags |= u16::from(modified) << 6;
                flags |= u16::from(monstrous) << 7;
                flags |= u16::from(face_down) << 8;
                self.state_flags = Some(flags);
            }
            self.state_flags
        }
    }

    pub(crate) fn is_normalized_ascii_counter_name(name: &str) -> bool {
        if name.is_empty() || !name.is_ascii() {
            return false;
        }
        let bytes = name.as_bytes();
        if bytes[0] == b' ' || bytes[bytes.len() - 1] == b' ' {
            return false;
        }
        let mut prev_space = false;
        for &b in bytes {
            if b.is_ascii_uppercase() || (b.is_ascii_whitespace() && b != b' ') {
                return false;
            }
            if b == b' ' {
                if prev_space {
                    return false;
                }
                prev_space = true;
            } else {
                prev_space = false;
            }
        }
        true
    }

    fn matches_str_tuple<'py>(
        tuple: &Bound<'py, PyTuple>,
        all_req: &[String],
        any_req: &[String],
        none_req: &[String],
    ) -> Option<bool> {
        if all_req.is_empty() && any_req.is_empty() && none_req.is_empty() {
            return Some(true);
        }
        let mut has_any = any_req.is_empty();
        let mut has_none = false;
        let use_mask = all_req.len() <= 64;
        let mut all_mask = 0u64;
        for item in tuple.iter() {
            let s = item.cast_exact::<PyString>().ok()?.to_str().ok()?;
            if !has_none && none_req.iter().any(|term| term.as_str() == s) {
                has_none = true;
            }
            if !has_any && any_req.iter().any(|term| term.as_str() == s) {
                has_any = true;
            }
            if use_mask && !all_req.is_empty() {
                for (bit, term) in all_req.iter().enumerate() {
                    if term.as_str() == s {
                        all_mask |= 1u64 << bit;
                    }
                }
            }
        }
        if has_none || !has_any {
            return Some(false);
        }
        if all_req.is_empty() {
            return Some(true);
        }
        if use_mask {
            let target = if all_req.len() == 64 {
                u64::MAX
            } else {
                (1u64 << all_req.len()) - 1
            };
            return Some(all_mask == target);
        }
        for term in all_req {
            let mut found = false;
            for item in tuple.iter() {
                if item.cast_exact::<PyString>().ok()?.to_str().ok()? == term.as_str() {
                    found = true;
                    break;
                }
            }
            if !found {
                return Some(false);
            }
        }
        Some(true)
    }

    fn has_at_least_distinct_colors<'py>(
        tuple: &Bound<'py, PyTuple>,
        minimum: usize,
    ) -> Option<bool> {
        let mut distinct = 0usize;
        for (i, item) in tuple.iter().enumerate() {
            let s = item.cast_exact::<PyString>().ok()?.to_str().ok()?;
            let mut duplicate = false;
            for j in 0..i {
                let prev = tuple.get_item(j).ok()?;
                let prev_str = prev.cast_exact::<PyString>().ok()?.to_str().ok()?;
                if prev_str == s {
                    duplicate = true;
                    break;
                }
            }
            if !duplicate {
                distinct += 1;
                if distinct >= minimum {
                    return Some(true);
                }
            }
        }
        Some(false)
    }

    pub(crate) fn matches_plan(cache: &mut RowCache<'_, '_>, plan: &Plan) -> Option<bool> {
        let (
            zones,
            (types_all, types_any, excluded_types),
            (subtypes_all, subtypes_any, excluded_subtypes),
            (supertypes_all, excluded_supertypes),
            (colors_all, colors_any, colors_none),
            colorless,
            include_phased,
        ) = plan;
        if !*include_phased && cache.phased_out()? {
            return Some(false);
        }
        if !zones.is_empty() {
            let zone = cache.zone()?;
            if !zones.iter().any(|z| z.as_str() == zone) {
                return Some(false);
            }
        }
        if !types_all.is_empty() || !types_any.is_empty() || !excluded_types.is_empty() {
            let types = cache.types()?;
            if !matches_str_tuple(&types, types_all, types_any, excluded_types)? {
                return Some(false);
            }
        }
        if !subtypes_all.is_empty() || !subtypes_any.is_empty() || !excluded_subtypes.is_empty() {
            let subtypes = cache.subtypes()?;
            if !matches_str_tuple(&subtypes, subtypes_all, subtypes_any, excluded_subtypes)? {
                return Some(false);
            }
        }
        if !supertypes_all.is_empty() || !excluded_supertypes.is_empty() {
            let supertypes = cache.supertypes()?;
            if !matches_str_tuple(&supertypes, supertypes_all, &[], excluded_supertypes)? {
                return Some(false);
            }
        }
        if colorless.is_some()
            || !colors_all.is_empty()
            || !colors_any.is_empty()
            || !colors_none.is_empty()
        {
            let colors = cache.colors()?;
            if let Some(expected) = colorless
                && *expected != colors.is_empty()
            {
                return Some(false);
            }
            if !matches_str_tuple(&colors, colors_all, colors_any, colors_none)? {
                return Some(false);
            }
        }
        Some(true)
    }

    pub(crate) fn accepts_row(cache: &mut RowCache<'_, '_>, query: &StaticQuery) -> Option<bool> {
        if !matches_plan(cache, &query.plan)? {
            return Some(false);
        }
        if let Some(expected) = query.owner.as_deref()
            && cache.owner()? != expected
        {
            return Some(false);
        }
        if let Some(expected) = query.controller.as_deref()
            && cache.controller()? != expected
        {
            return Some(false);
        }
        if query.nonowner_control {
            let owner = cache.owner()?.to_owned();
            let controller = cache.controller()?;
            if owner.is_empty() || controller.is_empty() || owner == controller {
                return Some(false);
            }
        }
        if !query.excluded_controllers.is_empty() {
            let controller = cache.controller()?;
            if query
                .excluded_controllers
                .iter()
                .any(|excluded| excluded.as_str() == controller)
            {
                return Some(false);
            }
        }
        if let Some(expected) = query.commander
            && cache.commander()? != expected
        {
            return Some(false);
        }
        if let Some(expected) = query.token
            && cache.token()? != expected
        {
            return Some(false);
        }
        if let Some(expected) = query.tapped
            && cache.tapped()? != expected
        {
            return Some(false);
        }
        if let Some(expected) = query.known_to_actor
            && cache.known_to_actor()? != expected
        {
            return Some(false);
        }
        if let Some(excluded) = query.exclude_ref.as_deref()
            && cache.reference()? == excluded
        {
            return Some(false);
        }
        if let Some(bound) = query.mana_value_max {
            let mv = cache.mana_value()?;
            if !matches!(
                mv.partial_cmp(&bound),
                Some(Ordering::Less | Ordering::Equal)
            ) {
                return Some(false);
            }
        }
        if !query.receiver_union.is_empty() {
            let mut matched = false;
            for (branch_plan, exclude_ref) in &query.receiver_union {
                if matches_plan(cache, branch_plan)? {
                    if let Some(excluded) = exclude_ref.as_deref()
                        && cache.reference()? == excluded
                    {
                        continue;
                    }
                    matched = true;
                    break;
                }
            }
            if !matched {
                return Some(false);
            }
        }
        if let Some(minimum) = query.minimum_color_count {
            let colors = cache.colors()?;
            if !has_at_least_distinct_colors(&colors, minimum)? {
                return Some(false);
            }
        }
        if let Some(predicate) = query.numeric {
            let power = cache.power()?;
            let toughness = cache.toughness()?;
            if !matches_numeric(power, toughness, predicate) {
                return Some(false);
            }
        }
        if let Some((required, excluded)) = query.state {
            let flags = cache.state_flags()?;
            if flags & required != required || flags & excluded != 0 {
                return Some(false);
            }
        }
        if let Some((absence, ref name, minimum)) = query.counters {
            let (dict, total) = cache.ensure_counters_validated()?;
            let count = if let Some(target_name) = name {
                match dict.get_item(target_name.as_str()).ok()? {
                    Some(val) => u128::from(val.cast_exact::<PyInt>().ok()?.extract::<u64>().ok()?),
                    None => 0,
                }
            } else {
                total
            };
            let ok = if absence {
                count == 0
            } else {
                count >= u128::from(minimum)
            };
            if !ok {
                return Some(false);
            }
        }
        Some(true)
    }

    pub(crate) fn query_supported_direct(
        query: &StaticQuery,
        frozen_map_type: Option<&Bound<'_, PyType>>,
    ) -> bool {
        query.keywords_all.is_empty()
            && query.keywords_none.is_empty()
            && query.controller.as_deref() != Some("")
            && !query.excluded_controllers.iter().any(String::is_empty)
            && ((query.state.is_none() && query.counters.is_none()) || frozen_map_type.is_some())
    }

    pub fn query_positions_from_rows<'py>(
        rows: &Bound<'py, PyTuple>,
        row_type: &Bound<'py, PyType>,
        query: &StaticQuery,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<Vec<usize>> {
        if !query_supported_direct(query, frozen_map_type) {
            return None;
        }
        let fields = InternedQueryFields::new(rows.py());
        let mut positions = Vec::new();
        for (index, row) in rows.iter().enumerate() {
            validate_row_type(&row, row_type)?;
            let mut cache = RowCache::new(&row, &fields, frozen_map_type);
            if accepts_row(&mut cache, query)? {
                positions.push(index);
            }
        }
        Some(positions)
    }

    pub fn query_count_from_rows<'py>(
        rows: &Bound<'py, PyTuple>,
        row_type: &Bound<'py, PyType>,
        queries: &[&StaticQuery],
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<usize> {
        if queries.is_empty() {
            return Some(0);
        }
        if !queries
            .iter()
            .all(|query| query_supported_direct(query, frozen_map_type))
        {
            return None;
        }
        let fields = InternedQueryFields::new(rows.py());
        let mut matched = 0usize;
        for row in rows.iter() {
            validate_row_type(&row, row_type)?;
            let mut cache = RowCache::new(&row, &fields, frozen_map_type);
            for query in queries {
                if accepts_row(&mut cache, query)? {
                    matched += 1;
                    break;
                }
            }
        }
        Some(matched)
    }
}

#[cfg(feature = "python")]
pub(crate) use direct_python::{
    InternedQueryFields, InternedRowCoreFields, RowCache, accepts_row, all_exact_str,
    frozen_map_lookup, is_normalized_ascii_counter_name, matches_plan, query_supported_direct,
    read_bool_attr, read_opt_str_attr, read_stat_attr, read_str_attr, read_tuple_attr,
    validate_row_type,
};
#[cfg(feature = "python")]
pub use direct_python::{query_count_from_rows, query_positions_from_rows};
