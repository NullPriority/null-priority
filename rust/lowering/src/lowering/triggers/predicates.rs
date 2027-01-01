//! Homogeneous union lowering, predicate accumulator, and attack/zone/spell-cast predicate builders.

use _np_rules_native::game::artifacts::CardType;
use _np_rules_native::game::artifacts::object_predicate::{CounterMinimumFilter, MAX_ANY_OF_BRANCHES, ManaValueFilter, ObjectPredicate, ObjectStatePredicate, PowerBound, SeatRelation};
use _np_rules_native::game::events::{SubjectRelation, ZoneTiming};
use _np_rules_native::game::state::Zone;
use serde_json::Value;
use std::collections::BTreeSet;

use super::common::{conjuncts, exact_i32_value, exact_nonneg_i32_value, flatten_conjuncts, is_atom, json_exact_eq, parse_bool_flag, parse_colorless, parse_colors_any, parse_colors_none, parse_controller_relation, parse_legendary_supertype, parse_mana_value_filter, parse_min_color_count, parse_normalized_counter_name, parse_single_color, parse_single_keyword, parse_union_card_type, push_unique, source_object_clause};

pub(crate) fn parse_owner_relation(clause: &Value) -> Option<SeatRelation> {
    if let Some(val) = is_atom(clause, "owner", "eq") {
        return match val.as_str()? {
            "$source.controller" | "$controller" => Some(SeatRelation::ContextController),
            "$source.owner" => Some(SeatRelation::SourceOwner),
            _ => None,
        };
    }
    if let Some(val) = is_atom(clause, "owner", "ne") {
        return match val.as_str()? {
            "$source.controller" | "$controller" => Some(SeatRelation::Opponent),
            _ => None,
        };
    }
    None
}

enum UnionMatch {
    Types(Vec<CardType>),
    Subtypes(Vec<String>),
}

fn parse_types_none(node: &Value, field: &str, schema_version: u16) -> Option<Vec<CardType>> {
    if schema_version < 4 {
        return None;
    }
    let map = node.as_object()?;
    if map.len() != 1 {
        return None;
    }
    let inner = map.get("not")?;
    if is_atom(inner, field, "contains_any").is_none() {
        return None;
    }
    match lower_union(inner, &[field], schema_version)? {
        UnionMatch::Types(types_none) => Some(types_none),
        UnionMatch::Subtypes(_) => None,
    }
}

fn parse_subtypes_none(node: &Value, field: &str, schema_version: u16) -> Option<Vec<String>> {
    if schema_version < 6 {
        return None;
    }
    let map = node.as_object()?;
    if map.len() != 1 {
        return None;
    }
    let inner = map.get("not")?;
    if is_atom(inner, field, "contains_any").is_none() {
        return None;
    }
    match lower_union(inner, &[field], schema_version)? {
        UnionMatch::Subtypes(subtypes_none) => Some(subtypes_none),
        UnionMatch::Types(_) => None,
    }
}

fn lower_union(node: &Value, allowed_fields: &[&str], schema_version: u16) -> Option<UnionMatch> {
    let members: Vec<&Value> = if let Some(map) = node.as_object()
        && map.len() == 1
        && let Some(Value::Array(list)) = map.get("any")
    {
        if list.is_empty() {
            return None;
        }
        list.iter().collect()
    } else {
        vec![node]
    };

    let mut selected: Option<&str> = None;
    let mut terms_set: BTreeSet<String> = BTreeSet::new();
    for member in members {
        let field = member.get("field")?.as_str()?;
        let &allowed_field = allowed_fields.iter().find(|&&allowed| allowed == field)?;
        let value = is_atom(member, allowed_field, "contains_any")?;
        let arr = value.as_array()?;
        if arr.is_empty() {
            return None;
        }
        let is_subtype_field = allowed_field.ends_with("subtypes");
        for item in arr {
            let term = item.as_str()?;
            if term.is_empty() || term != term.trim() || term != term.to_lowercase() {
                return None;
            }
            if !is_subtype_field && parse_union_card_type(term, schema_version).is_none() {
                return None;
            }
            terms_set.insert(term.to_string());
        }
        match selected {
            None => selected = Some(allowed_field),
            Some(prev) if prev == allowed_field => {}
            Some(_) => return None,
        }
    }

    let field = selected?;
    if field.ends_with("subtypes") {
        Some(UnionMatch::Subtypes(terms_set.into_iter().collect()))
    } else {
        let types = terms_set
            .into_iter()
            .map(|term| parse_union_card_type(&term, schema_version))
            .collect::<Option<Vec<_>>>()?;
        Some(UnionMatch::Types(types))
    }
}

pub(super) struct PredicateFields<'a> {
    pub(super) controller_fields: &'a [&'a str],
    pub(super) types: &'a str,
    pub(super) subtypes: &'a str,
    pub(super) colors: &'a str,
    pub(super) keywords: &'a str,
    pub(super) supertypes: &'a str,
    pub(super) power: &'a str,
    pub(super) token: &'a str,
    pub(super) mana_value: Option<&'a str>,
    pub(super) card_subject: bool,
    pub(super) from_battlefield_noop: bool,
    pub(super) zone_mode: Option<ZoneTiming>,
}

pub(super) struct PredicateAccumulator {
    pub(super) predicate: ObjectPredicate,
    pub(super) subject: Option<SubjectRelation>,
    pub(super) token: Option<bool>,
    pub(super) mana_value_at_most: Option<u32>,
    pub(super) is_any_of_branch: bool,
    pub(super) seen_controller: bool,
    pub(super) seen_types_any: bool,
    pub(super) seen_subtypes: bool,
    pub(super) seen_power: bool,
    pub(super) seen_token: bool,
    pub(super) seen_mana_value: bool,
    pub(super) seen_legendary: bool,
    pub(super) seen_from: bool,
    pub(super) seen_tapped: bool,
}

impl PredicateAccumulator {
    pub(super) fn new(zones: Vec<Zone>, initial_subject: Option<SubjectRelation>) -> Self {
        Self {
            predicate: ObjectPredicate {
                zones,
                ..ObjectPredicate::default()
            },
            subject: initial_subject,
            token: None,
            mana_value_at_most: None,
            is_any_of_branch: false,
            seen_controller: false,
            seen_types_any: false,
            seen_subtypes: false,
            seen_power: false,
            seen_token: false,
            seen_mana_value: false,
            seen_legendary: false,
            seen_from: false,
            seen_tapped: false,
        }
    }

    fn new_any_of_branch(zones: Vec<Zone>) -> Self {
        let mut acc = Self::new(zones, None);
        acc.is_any_of_branch = true;
        acc
    }

    pub(super) fn apply_clause(
        &mut self,
        clause: &Value,
        fields: &PredicateFields<'_>,
        schema_version: u16,
    ) -> bool {
        if let Some(rel) = fields
            .controller_fields
            .iter()
            .find_map(|f| parse_controller_relation(clause, f))
        {
            if self.seen_controller {
                return false;
            }
            self.predicate.controller = rel;
            self.seen_controller = true;
            return true;
        }
        if schema_version >= 6
            && matches!(
                fields.zone_mode,
                Some(ZoneTiming::EnterGraveyard | ZoneTiming::Enter | ZoneTiming::Leave
                    | ZoneTiming::PutIntoGraveyard)
            )
            && let Some(rel) = parse_owner_relation(clause)
        {
            if self.predicate.owner.is_some() {
                return false;
            }
            self.predicate.owner = Some(rel);
            return true;
        }
        if fields.card_subject {
            if json_exact_eq(clause, &source_object_clause()) {
                if self.is_any_of_branch {
                    if self.predicate.is_source || self.predicate.exclude_source {
                        return false;
                    }
                    self.predicate.is_source = true;
                    return true;
                }
                if self.subject.is_some() {
                    return false;
                }
                self.subject = Some(SubjectRelation::Source);
                return true;
            }
            if let Some(val) = is_atom(clause, "card", "ne")
                && val.as_str() == Some("$source.ref")
            {
                if self.is_any_of_branch {
                    if self.predicate.is_source || self.predicate.exclude_source {
                        return false;
                    }
                    self.predicate.exclude_source = true;
                    return true;
                }
                if self.subject.is_some() {
                    return false;
                }
                self.subject = Some(SubjectRelation::Other);
                self.predicate.exclude_source = fields.zone_mode.is_none();
                return true;
            }
        }
        if fields.from_battlefield_noop
            && let Some(val) = is_atom(clause, "from", "eq")
            && val.as_str() == Some("battlefield")
        {
            if self.seen_from {
                return false;
            }
            self.seen_from = true;
            return true;
        }
        if schema_version >= 6
            && fields.zone_mode == Some(ZoneTiming::Enter)
            && let Some(flag) = parse_bool_flag(clause, "tapped")
                .or_else(|| parse_bool_flag(clause, "entered_tapped"))
        {
            if self.seen_tapped {
                return false;
            }
            self.predicate.tapped = Some(flag);
            self.seen_tapped = true;
            return true;
        }
        if let Some(flag) = parse_bool_flag(clause, fields.token) {
            if self.seen_token {
                return false;
            }
            if fields.zone_mode.is_some() {
                self.token = Some(flag);
            } else {
                if schema_version < 5 {
                    return false;
                }
                self.predicate.token = Some(flag);
            }
            self.seen_token = true;
            return true;
        }
        if fields.zone_mode.is_some()
            && let Some(val) = is_atom(clause, fields.token, "in")
            && let Some(arr) = val.as_array()
            && arr.len() == 2
            && let (Some(a), Some(b)) = (arr[0].as_bool(), arr[1].as_bool())
            && a != b
        {
            if self.seen_token {
                return false;
            }
            // Canonical boolean union `[true, false]` / `[false, true]` imposes no constraint.
            self.seen_token = true;
            return true;
        }
        if let Some(val) = is_atom(clause, fields.power, "gte")
            && let Some(bound) = exact_i32_value(val)
        {
            if self.seen_power {
                return false;
            }
            self.predicate.power = Some(PowerBound::AtLeast(bound));
            self.seen_power = true;
            return true;
        }
        if let Some(val) = is_atom(clause, fields.power, "lte")
            && let Some(bound) = exact_i32_value(val)
        {
            if self.seen_power {
                return false;
            }
            self.predicate.power = Some(PowerBound::AtMost(bound));
            self.seen_power = true;
            return true;
        }
        if let Some(mv_field) = fields.mana_value
            && let Some(filter) = parse_mana_value_filter(clause, mv_field)
        {
            if self.seen_mana_value {
                return false;
            }
            match fields.zone_mode {
                Some(ZoneTiming::Enter) => match filter {
                    ManaValueFilter::AtMost(max) => self.mana_value_at_most = Some(max),
                    _ => return false,
                },
                Some(
                    ZoneTiming::Dies
                    | ZoneTiming::Leave
                    | ZoneTiming::PutIntoGraveyard
                    | ZoneTiming::EnterGraveyard,
                ) => {
                    return false;
                }
                None => {
                    if schema_version < 4 {
                        return false;
                    }
                    self.predicate.mana_value = Some(filter);
                }
            }
            self.seen_mana_value = true;
            return true;
        }
        if let Some(color) = parse_single_color(clause, fields.colors) {
            if self.predicate.colorless == Some(true) {
                return false;
            }
            return push_unique(&mut self.predicate.colors_all, color);
        }
        if let Some(colors_any) = parse_colors_any(clause, fields.colors, schema_version) {
            if self.predicate.colorless == Some(true)
                || !self.predicate.colors_any.is_empty()
                || colors_any
                    .iter()
                    .any(|c| self.predicate.colors_none.contains(c))
            {
                return false;
            }
            self.predicate.colors_any = colors_any;
            return true;
        }
        if let Some(flag) = parse_colorless(clause, fields.colors, schema_version) {
            if self.predicate.colorless.is_some()
                || !self.predicate.colors_all.is_empty()
                || self.predicate.minimum_color_count.is_some()
            {
                return false;
            }
            self.predicate.colorless = Some(flag);
            return true;
        }
        if let Some(min_colors) = parse_min_color_count(clause, fields.colors, schema_version) {
            if self.predicate.minimum_color_count.is_some()
                || self.predicate.colorless == Some(true)
            {
                return false;
            }
            self.predicate.minimum_color_count = Some(min_colors);
            return true;
        }
        if let Some(keyword) = parse_single_keyword(clause, fields.keywords, schema_version) {
            return push_unique(&mut self.predicate.keywords_all, keyword);
        }
        if let Some(legendary) = parse_legendary_supertype(clause, fields.supertypes) {
            if self.seen_legendary {
                return false;
            }
            self.predicate.legendary = Some(legendary);
            self.seen_legendary = true;
            return true;
        }
        if let Some(types_none) = parse_types_none(clause, fields.types, schema_version) {
            for t in types_none {
                if self.predicate.types_all.contains(&t)
                    || !push_unique(&mut self.predicate.types_none, t)
                {
                    return false;
                }
            }
            return true;
        }
        if let Some(subtypes_none) = parse_subtypes_none(clause, fields.subtypes, schema_version) {
            for s in subtypes_none {
                if self.predicate.subtypes_all.contains(&s)
                    || !push_unique(&mut self.predicate.subtypes_none, s)
                {
                    return false;
                }
            }
            return true;
        }
        if let Some(colors_none) = parse_colors_none(clause, fields.colors, schema_version) {
            for c in colors_none {
                if self.predicate.colors_all.contains(&c)
                    || !push_unique(&mut self.predicate.colors_none, c)
                {
                    return false;
                }
            }
            return true;
        }
        let Some(matched) = lower_union(clause, &[fields.types, fields.subtypes], schema_version)
        else {
            return false;
        };
        match matched {
            UnionMatch::Types(types) => {
                if types.len() == 1 {
                    let card_type = types[0];
                    if self.predicate.types_none.contains(&card_type) {
                        return false;
                    }
                    // Preserve idempotency when e.g. `creature.enter` also carries `types: ["creature"]`.
                    let _ = push_unique(&mut self.predicate.types_all, card_type);
                    true
                } else {
                    if self.seen_types_any {
                        return false;
                    }
                    self.predicate.types_any = types;
                    self.seen_types_any = true;
                    true
                }
            }
            UnionMatch::Subtypes(subtypes) => {
                if self.seen_subtypes {
                    return false;
                }
                self.predicate.subtypes_any = subtypes;
                self.seen_subtypes = true;
                true
            }
        }
    }
}

pub(super) fn lower_attack_predicate(clauses: &[&Value], schema_version: u16) -> Option<ObjectPredicate> {
    let version_idx = clauses
        .iter()
        .position(|node| is_atom(node, "attacker_characteristics_version", "eq").is_some())?;
    let version = is_atom(
        clauses[version_idx],
        "attacker_characteristics_version",
        "eq",
    )?;
    if exact_i32_value(version) != Some(1) {
        return None;
    }
    let fields = PredicateFields {
        controller_fields: &["controller"],
        types: "attacker_characteristics_types",
        subtypes: "attacker_characteristics_subtypes",
        colors: "attacker_characteristics_colors",
        keywords: "attacker_characteristics_keywords",
        supertypes: "attacker_characteristics_supertypes",
        power: "attacker_characteristics_power",
        token: "attacker_characteristics_token",
        mana_value: None,
        card_subject: true,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    for (idx, node) in clauses.iter().enumerate() {
        if idx == version_idx {
            continue;
        }
        // Reject self-source inside qualified attack predicate; SelfAttacked owns that path.
        if json_exact_eq(node, &source_object_clause()) {
            return None;
        }
        if acc.apply_clause(node, &fields, schema_version) {
            continue;
        }
        if schema_version >= 6 && apply_attack_extended_clause(&mut acc.predicate, node) {
            continue;
        }
        return None;
    }
    acc.predicate.validate().ok()?;
    Some(acc.predicate)
}

fn apply_attack_extended_clause(predicate: &mut ObjectPredicate, node: &Value) -> bool {
    if let Some(flag) = is_atom(node, "attacker_characteristics_commander", "eq").and_then(Value::as_bool) {
        if predicate.commander.is_some() {
            return false;
        }
        predicate.commander = Some(flag);
        return true;
    }
    if let Some(flag) = is_atom(node, "attacker_characteristics_modified", "eq").and_then(Value::as_bool) {
        let state = predicate
            .state_predicate
            .get_or_insert_with(ObjectStatePredicate::default);
        if state.modified.is_some() {
            return false;
        }
        state.modified = Some(flag);
        return true;
    }
    if let Some(flag) =
        is_atom(node, "attacker_characteristics_equal_power_toughness", "eq").and_then(Value::as_bool)
    {
        if !flag || predicate.equal_power_toughness {
            return false;
        }
        predicate.equal_power_toughness = true;
        return true;
    }
    if let Some(arr) =
        is_atom(node, "attacker_characteristics_counter_names", "contains_any").and_then(Value::as_array)
    {
        if arr.len() != 1 {
            return false;
        }
        let Some(counter_name) = arr[0].as_str().and_then(parse_normalized_counter_name) else {
            return false;
        };
        let state = predicate
            .state_predicate
            .get_or_insert_with(ObjectStatePredicate::default);
        if state.counter_minimum.is_some() {
            return false;
        }
        state.counter_minimum = Some(CounterMinimumFilter {
            counter_name,
            minimum: 1,
        });
        return true;
    }
    if let Some(map) = node.as_object()
        && map.len() == 1
        && let Some(Value::Array(raw_branches)) = map.get("any")
    {
        if !predicate.any_of.is_empty()
            || raw_branches.is_empty()
            || raw_branches.len() > MAX_ANY_OF_BRANCHES
        {
            return false;
        }
        let mut branches = Vec::with_capacity(raw_branches.len());
        for raw_branch in raw_branches {
            let state = if let Some(flag) =
                is_atom(raw_branch, "attacker_characteristics_enchanted", "eq")
                    .and_then(Value::as_bool)
            {
                ObjectStatePredicate {
                    enchanted: Some(flag),
                    ..ObjectStatePredicate::default()
                }
            } else if let Some(flag) =
                is_atom(raw_branch, "attacker_characteristics_equipped", "eq")
                    .and_then(Value::as_bool)
            {
                ObjectStatePredicate {
                    equipped: Some(flag),
                    ..ObjectStatePredicate::default()
                }
            } else {
                return false;
            };
            let branch = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(state),
                ..ObjectPredicate::default()
            };
            if branch.validate().is_err() {
                return false;
            }
            branches.push(branch);
        }
        predicate.any_of = branches;
        return true;
    }
    false
}

pub(super) fn lower_bare_attack_predicate(clauses: &[&Value], schema_version: u16) -> Option<ObjectPredicate> {
    if schema_version < 6 || clauses.is_empty() {
        return None;
    }
    let fields = PredicateFields {
        controller_fields: &["controller"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: None,
        card_subject: false,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    acc.predicate.types_all.push(CardType::Creature);
    for clause in clauses {
        if !acc.apply_clause(clause, &fields, schema_version) {
            return None;
        }
    }
    acc.predicate.validate().ok()?;
    Some(acc.predicate)
}

pub(super) fn lower_zone_any_of_clause(
    node: &Value,
    fields: &PredicateFields<'_>,
    schema_version: u16,
) -> Option<Vec<ObjectPredicate>> {
    if schema_version < 6 {
        return None;
    }
    if lower_union(node, &[fields.types, fields.subtypes], schema_version).is_some() {
        return None;
    }
    let map = node.as_object()?;
    if map.len() != 1 {
        return None;
    }
    let list = map.get("any")?.as_array()?;
    if list.is_empty() || list.len() > MAX_ANY_OF_BRANCHES {
        return None;
    }
    let branch_fields = PredicateFields {
        controller_fields: fields.controller_fields,
        types: fields.types,
        subtypes: fields.subtypes,
        colors: fields.colors,
        keywords: fields.keywords,
        supertypes: fields.supertypes,
        power: fields.power,
        token: fields.token,
        // Fail closed on mana_value inside zone any_of branches (no per-branch lookback).
        mana_value: None,
        card_subject: fields.card_subject,
        from_battlefield_noop: fields.from_battlefield_noop,
        // Branch mode stores `token` on `predicate.token` and `card eq/ne $source.ref`
        // on `predicate.is_source` / `predicate.exclude_source`.
        zone_mode: None,
    };
    let mut branches = Vec::with_capacity(list.len());
    for branch_node in list {
        let mut branch_clauses = Vec::new();
        if !flatten_conjuncts(branch_node, 8, &mut branch_clauses) || branch_clauses.is_empty() {
            return None;
        }
        let mut acc = PredicateAccumulator::new_any_of_branch(vec![Zone::Battlefield]);
        let mut seen_self_identity = false;
        let mut seen_other_identity_truthy = false;
        let mut seen_other_identity_ne = false;
        for clause in branch_clauses {
            if fields.from_battlefield_noop {
                if is_atom(clause, "card_object_identity", "eq").and_then(Value::as_str)
                    == Some("$source.logical_object_id")
                {
                    if seen_self_identity {
                        return None;
                    }
                    seen_self_identity = true;
                    continue;
                }
                if is_atom(clause, "card_object_identity", "truthy")
                    .is_some_and(|v| v.is_null() || v.as_bool() == Some(true))
                {
                    if seen_other_identity_truthy {
                        return None;
                    }
                    seen_other_identity_truthy = true;
                    continue;
                }
                if is_atom(clause, "card_object_identity", "ne").and_then(Value::as_str)
                    == Some("$source.logical_object_id")
                {
                    if seen_other_identity_ne {
                        return None;
                    }
                    seen_other_identity_ne = true;
                    continue;
                }
            }
            if !acc.apply_clause(clause, &branch_fields, schema_version) {
                return None;
            }
        }
        if seen_self_identity && !acc.predicate.is_source {
            return None;
        }
        if (seen_other_identity_truthy || seen_other_identity_ne) && !acc.predicate.exclude_source {
            return None;
        }
        if acc.predicate.validate().is_err() {
            return None;
        }
        branches.push(acc.predicate);
    }
    Some(branches)
}

fn lower_spell_cast_any_of_clause(
    node: &Value,
    fields: &PredicateFields<'_>,
    schema_version: u16,
) -> Option<Vec<ObjectPredicate>> {
    if schema_version < 6 {
        return None;
    }
    if lower_union(node, &[fields.types, fields.subtypes], schema_version).is_some() {
        return None;
    }
    let map = node.as_object()?;
    if map.len() != 1 {
        return None;
    }
    let list = map.get("any")?.as_array()?;
    if list.is_empty() || list.len() > MAX_ANY_OF_BRANCHES {
        return None;
    }
    let mut branches = Vec::with_capacity(list.len());
    for branch_node in list {
        let mut branch_clauses = Vec::new();
        if !flatten_conjuncts(branch_node, 8, &mut branch_clauses) || branch_clauses.is_empty() {
            return None;
        }
        let mut acc = PredicateAccumulator::new(vec![Zone::Stack], None);
        for clause in branch_clauses {
            if !acc.apply_clause(clause, fields, schema_version) || acc.seen_token {
                return None;
            }
        }
        if acc.predicate.validate().is_err() {
            return None;
        }
        branches.push(acc.predicate);
    }
    Some(branches)
}

fn lower_spell_cast_mana_value_in_clause(
    node: &Value,
    field: &str,
    schema_version: u16,
) -> Option<Vec<ObjectPredicate>> {
    if schema_version < 6 {
        return None;
    }
    let arr = is_atom(node, field, "in")?.as_array()?;
    if arr.is_empty() || arr.len() > MAX_ANY_OF_BRANCHES {
        return None;
    }
    let mut values: Vec<u32> = Vec::with_capacity(arr.len());
    for item in arr {
        let mv = exact_nonneg_i32_value(item)? as u32;
        if !values.contains(&mv) {
            values.push(mv);
        }
    }
    let branches: Vec<ObjectPredicate> = values
        .into_iter()
        .map(|mv| ObjectPredicate {
            zones: vec![Zone::Stack],
            mana_value: Some(ManaValueFilter::Equal(mv)),
            ..ObjectPredicate::default()
        })
        .collect();
    if branches.iter().any(|b| b.validate().is_err()) {
        return None;
    }
    Some(branches)
}

pub(super) fn lower_spell_cast_clauses(clauses: &[&Value], schema_version: u16) -> Option<ObjectPredicate> {
    let fields = PredicateFields {
        controller_fields: &["controller"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: false,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Stack], None);
    for &clause in clauses {
        if acc.apply_clause(clause, &fields, schema_version) {
            continue;
        }
        if acc.predicate.any_of.is_empty()
            && let Some(branches) = lower_spell_cast_any_of_clause(clause, &fields, schema_version)
        {
            acc.predicate.any_of = branches;
            continue;
        }
        if acc.predicate.any_of.is_empty()
            && !acc.seen_mana_value
            && let Some(branches) =
                lower_spell_cast_mana_value_in_clause(clause, "mana_value", schema_version)
        {
            acc.seen_mana_value = true;
            acc.predicate.any_of = branches;
            continue;
        }
        return None;
    }
    acc.predicate.validate().ok()?;
    Some(acc.predicate)
}

pub(super) fn lower_spell_cast_predicate(
    schema_version: u16,
    condition: Option<&Value>,
) -> Option<ObjectPredicate> {
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return None;
    }
    lower_spell_cast_clauses(&clauses, schema_version)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn zone_fields(zone_mode: Option<ZoneTiming>) -> PredicateFields<'static> {
        PredicateFields {
            controller_fields: &["controller"],
            types: "types",
            subtypes: "subtypes",
            colors: "colors",
            keywords: "keywords",
            supertypes: "supertypes",
            power: "power",
            token: "token",
            mana_value: Some("mana_value"),
            card_subject: false,
            from_battlefield_noop: false,
            zone_mode,
        }
    }

    #[test]
    fn zone_enter_mana_value_accepts_at_most_and_rejects_other_ops() {
        let fields = zone_fields(Some(ZoneTiming::Enter));

        let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
        let lte = json!({"field": "mana_value", "op": "lte", "value": 3});
        assert!(acc.apply_clause(&lte, &fields, 6));
        assert_eq!(acc.mana_value_at_most, Some(3));
        assert_eq!(acc.predicate.mana_value, None);

        for op in ["eq", "gte"] {
            let mut rejected = PredicateAccumulator::new(vec![Zone::Battlefield], None);
            let clause = json!({"field": "mana_value", "op": op, "value": 3});
            assert!(!rejected.apply_clause(&clause, &fields, 6), "expected {op} to fail closed on enter");
            assert_eq!(rejected.mana_value_at_most, None);
        }
    }

    #[test]
    fn zone_dies_rejects_mana_value_filter() {
        let fields = zone_fields(Some(ZoneTiming::Dies));
        let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
        let clause = json!({"field": "mana_value", "op": "lte", "value": 2});
        assert!(!acc.apply_clause(&clause, &fields, 6));
        assert_eq!(acc.mana_value_at_most, None);
    }

    #[test]
    fn spell_cast_mana_value_respects_schema_version_and_variant() {
        let eq = json!({"field": "mana_value", "op": "eq", "value": 2});
        let lte = json!({"field": "mana_value", "op": "lte", "value": 4});
        let gte = json!({"field": "mana_value", "op": "gte", "value": 5});

        assert!(lower_spell_cast_predicate(3, Some(&eq)).is_none());
        assert_eq!(
            lower_spell_cast_predicate(4, Some(&eq)).and_then(|p| p.mana_value),
            Some(ManaValueFilter::Equal(2))
        );
        assert_eq!(
            lower_spell_cast_predicate(4, Some(&lte)).and_then(|p| p.mana_value),
            Some(ManaValueFilter::AtMost(4))
        );
        assert_eq!(
            lower_spell_cast_predicate(4, Some(&gte)).and_then(|p| p.mana_value),
            Some(ManaValueFilter::AtLeast(5))
        );
    }

    #[test]
    fn predicate_accumulator_rejects_unsupported_toughness_and_equal_power_toughness() {
        let fields = zone_fields(None);
        for clause in [
            json!({"field": "toughness", "op": "gte", "value": 4}),
            json!({"field": "equal_power_toughness", "op": "eq", "value": true}),
        ] {
            let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
            assert!(!acc.apply_clause(&clause, &fields, 6));
        }
    }

    #[test]
    fn lower_attack_predicate_supports_v6_extended_clauses_and_fails_closed() {
        let ver = json!({"field": "attacker_characteristics_version", "op": "eq", "value": 1});
        let ctrl = json!({"field": "controller", "op": "eq", "value": "$source.controller"});
        let creature = json!({"field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"]});

        // Keleth: commander == true
        let cmd = json!({"field": "attacker_characteristics_commander", "op": "eq", "value": true});
        let pred_cmd = lower_attack_predicate(&[&ver, &ctrl, &creature, &cmd], 6).expect("commander");
        assert_eq!(pred_cmd.commander, Some(true));
        assert!(lower_attack_predicate(&[&ver, &ctrl, &creature, &cmd], 5).is_none());
        assert!(lower_attack_predicate(&[&ver, &ctrl, &creature, &cmd, &cmd], 6).is_none());

        // Kami of Celebration: modified == true
        let modified = json!({"field": "attacker_characteristics_modified", "op": "eq", "value": true});
        let pred_mod = lower_attack_predicate(&[&ver, &ctrl, &creature, &modified], 6).expect("modified");
        assert_eq!(pred_mod.state_predicate.as_ref().and_then(|s| s.modified), Some(true));
        assert!(lower_attack_predicate(&[&ver, &ctrl, &creature, &modified, &modified], 6).is_none());

        // Master Symmetrist: equal_power_toughness == true
        let eq_pt = json!({"field": "attacker_characteristics_equal_power_toughness", "op": "eq", "value": true});
        let pred_eq_pt = lower_attack_predicate(&[&ver, &ctrl, &creature, &eq_pt], 6).expect("equal P/T");
        assert!(pred_eq_pt.equal_power_toughness);
        assert!(lower_attack_predicate(&[&ver, &ctrl, &creature, &eq_pt], 5).is_none());
        let eq_pt_false = json!({"field": "attacker_characteristics_equal_power_toughness", "op": "eq", "value": false});
        assert!(lower_attack_predicate(&[&ver, &ctrl, &creature, &eq_pt_false], 6).is_none());

        // Tenured Inkcaster / Elite Scaleguard: single counter name
        let p1p1 = json!({"field": "attacker_characteristics_counter_names", "op": "contains_any", "value": ["+1/+1"]});
        let pred_cnt = lower_attack_predicate(&[&ver, &ctrl, &creature, &p1p1], 6).expect("counter_names");
        assert_eq!(
            pred_cnt.state_predicate.as_ref().and_then(|s| s.counter_minimum.clone()),
            Some(CounterMinimumFilter {
                counter_name: "+1/+1".to_string(),
                minimum: 1,
            })
        );
        let multi_cnt = json!({"field": "attacker_characteristics_counter_names", "op": "contains_any", "value": ["+1/+1", "flying"]});
        assert!(lower_attack_predicate(&[&ver, &ctrl, &creature, &multi_cnt], 6).is_none());

        // Reyav, Master Smith: any([enchanted, equipped])
        let ench_or_eq = json!({"any": [
            {"field": "attacker_characteristics_enchanted", "op": "eq", "value": true},
            {"field": "attacker_characteristics_equipped", "op": "eq", "value": true}
        ]});
        let pred_any = lower_attack_predicate(&[&ver, &ctrl, &creature, &ench_or_eq], 6).expect("any enchanted/equipped");
        assert_eq!(pred_any.any_of.len(), 2);
        assert_eq!(pred_any.any_of[0].state_predicate.as_ref().and_then(|s| s.enchanted), Some(true));
        assert_eq!(pred_any.any_of[1].state_predicate.as_ref().and_then(|s| s.equipped), Some(true));
        assert!(lower_attack_predicate(&[&ver, &ctrl, &creature, &ench_or_eq], 5).is_none());
        let bad_any = json!({"any": [
            {"field": "attacker_characteristics_enchanted", "op": "eq", "value": true},
            {"field": "attacker_characteristics_modified", "op": "eq", "value": true}
        ]});
        assert!(lower_attack_predicate(&[&ver, &ctrl, &creature, &bad_any], 6).is_none());
    }

    #[test]
    fn bare_attack_predicate_lowers_power_bound_and_rejects_duplicate() {
        let gte = json!({"field": "power", "op": "gte", "value": 4});
        let pred = lower_bare_attack_predicate(&[&gte], 6).expect("expected attack predicate");
        assert_eq!(pred.power, Some(PowerBound::AtLeast(4)));

        let lte = json!({"field": "power", "op": "lte", "value": 2});
        assert!(lower_bare_attack_predicate(&[&gte, &lte], 6).is_none());
    }

    #[test]
    fn parse_owner_relation_accepts_known_relations_and_rejects_unknown() {
        assert_eq!(
            parse_owner_relation(&json!({"field": "owner", "op": "eq", "value": "$source.controller"})),
            Some(SeatRelation::ContextController)
        );
        assert_eq!(
            parse_owner_relation(&json!({"field": "owner", "op": "ne", "value": "$source.controller"})),
            Some(SeatRelation::Opponent)
        );
        assert_eq!(
            parse_owner_relation(&json!({"field": "owner", "op": "eq", "value": "$source.owner"})),
            Some(SeatRelation::SourceOwner)
        );
        assert_eq!(
            parse_owner_relation(&json!({"field": "owner", "op": "eq", "value": "$target.owner"})),
            None
        );

        let fields = zone_fields(Some(ZoneTiming::EnterGraveyard));
        let mut acc = PredicateAccumulator::new(vec![Zone::Graveyard], None);
        let opp = json!({"field": "owner", "op": "ne", "value": "$source.controller"});
        assert!(acc.apply_clause(&opp, &fields, 6));
        assert_eq!(acc.predicate.owner, Some(SeatRelation::Opponent));
        assert!(!acc.apply_clause(&opp, &fields, 6));
    }
}
