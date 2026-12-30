//! Read-only classification of the engine's simultaneous state-based actions.

use std::collections::{BTreeMap, BTreeSet, HashMap};

pub const PLAYER_ATTACHMENT_PREFIX: &str = "player:";

#[derive(Default)]
#[cfg_attr(feature = "python", derive(pyo3::FromPyObject), pyo3(from_item_all))]
pub struct PermanentSnapshot {
    pub id: String,
    pub role: bool,
    pub world: bool,
    pub world_timestamp: Option<i64>,
    pub controller: Option<String>,
    pub timestamp: Option<i64>,
    pub attached: Option<String>,
    pub attachment_legal: Option<bool>,
    pub phased: bool,
    pub creature: bool,
    pub planeswalker: bool,
    pub battle: bool,
    pub aura: bool,
    pub equipment_or_fortification: bool,
    pub toughness: Option<i64>,
    pub marked_damage: i64,
    pub deathtouch_damage: bool,
    pub loyalty: Option<i64>,
    pub defense: Option<i64>,
    pub battle_trigger_pending: bool,
    pub saga_sacrifice: bool,
    pub pair: (i64, i64),
    pub maxima_and_actual: Vec<(String, i64, i64)>,
    #[cfg_attr(feature = "python", pyo3(default))]
    pub battle_protector: Option<String>,
    #[cfg_attr(feature = "python", pyo3(default))]
    pub other_zone_attachment_controller: Option<String>,
}

/// Frozen clockwise seating and per-seat range-of-influence radii (CR 801).
#[derive(Clone, Debug)]
pub struct InfluenceScope {
    pub seats: Vec<String>,
    pub radii: Vec<usize>,
}

impl InfluenceScope {
    fn seat_index(&self, seat: &str) -> Option<usize> {
        self.seats.iter().position(|entry| entry == seat)
    }

    fn is_valid(&self) -> bool {
        if self.seats.is_empty() || self.seats.len() != self.radii.len() {
            return false;
        }
        let mut seen = BTreeSet::new();
        for seat in &self.seats {
            if seat.is_empty() || seat != seat.trim() || !seen.insert(seat.as_str()) {
                return false;
            }
        }
        true
    }

    fn reaches(&self, controller: &str, target_seat: &str) -> Option<bool> {
        let start = self.seat_index(controller)?;
        let target = self.seat_index(target_seat)?;
        let distance = target.abs_diff(start);
        let ring = self.seats.len();
        Some(distance.min(ring - distance) <= self.radii[start])
    }

    fn permanent_in_scope(&self, controller: &str, row: &PermanentSnapshot) -> Option<bool> {
        if let Some(row_controller) = row.controller.as_deref() {
            if self.reaches(controller, row_controller)? {
                return Some(true);
            }
        }
        if row.battle {
            if let Some(protector) = row.battle_protector.as_deref() {
                return self.reaches(controller, protector);
            }
        }
        Some(false)
    }
}

#[derive(Default)]
pub struct ObjectSnapshot {
    pub id: String,
    pub zone: String,
    pub is_token: bool,
    pub is_spell_copy: bool,
    pub is_card_copy: bool,
    pub retained_prepare_spell: bool,
}

pub struct StateBasedBatch {
    pub put_in_graveyard: Vec<String>,
    pub destroy: Vec<String>,
    pub detach: Vec<String>,
    pub counter_pairs: Vec<(String, i64)>,
    pub counter_maximums: Vec<(String, String, i64)>,
    pub cease: Vec<String>,
    pub world_rule: Vec<String>,
    pub saga_indexes: Vec<usize>,
    pub deathtouch_checks: Vec<String>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CreatureStateBasedAction {
    PutIntoGraveyard,
    Destroy,
}

/// CR 704.5f-h. The caller applies destruction protection and rechecks stability.
pub fn creature_state_based_action(
    toughness: i64,
    marked_damage: i64,
    deathtouch_damage: bool,
) -> Option<CreatureStateBasedAction> {
    if toughness <= 0 {
        Some(CreatureStateBasedAction::PutIntoGraveyard)
    } else if marked_damage >= toughness || deathtouch_damage {
        Some(CreatureStateBasedAction::Destroy)
    } else {
        None
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AttachmentStateBasedAction {
    PutIntoGraveyard,
    Detach,
}

/// CR 704.5m-p. Attachment legality has already been checked by the rules read.
pub fn attachment_state_based_action(
    aura: bool,
    equipment_or_fortification: bool,
    creature_or_battle: bool,
    attached: bool,
    illegal: bool,
) -> Option<AttachmentStateBasedAction> {
    if aura && (!attached || illegal || creature_or_battle) {
        Some(AttachmentStateBasedAction::PutIntoGraveyard)
    } else if attached
        && (creature_or_battle
            || (equipment_or_fortification && illegal)
            || !(aura || equipment_or_fortification))
    {
        Some(AttachmentStateBasedAction::Detach)
    } else {
        None
    }
}

/// CR 704.5i. A zero-loyalty planeswalker goes to graveyard without destruction.
pub fn zero_loyalty_put_into_graveyard(loyalty: i64) -> bool {
    loyalty <= 0
}

pub fn token_ceases(on_battlefield: bool, already_outside: bool) -> bool {
    !on_battlefield && !already_outside
}

pub fn opposing_counter_pairs(positive: i64, negative: i64) -> i64 {
    positive.min(negative).max(0)
}

pub fn evaluate(
    permanents: &[PermanentSnapshot],
    objects: impl IntoIterator<Item = ObjectSnapshot>,
) -> Option<StateBasedBatch> {
    evaluate_with_influence(permanents, objects, None)
}

pub fn evaluate_with_influence(
    permanents: &[PermanentSnapshot],
    objects: impl IntoIterator<Item = ObjectSnapshot>,
    influence: Option<&InfluenceScope>,
) -> Option<StateBasedBatch> {
    if let Some(scope) = influence {
        if !scope.is_valid() {
            return None;
        }
    }
    let live_objects: HashMap<&str, &PermanentSnapshot> = if influence.is_some() {
        permanents
            .iter()
            .filter(|row| !row.phased)
            .map(|row| (row.id.as_str(), row))
            .collect()
    } else {
        HashMap::new()
    };
    let mut graveyard = BTreeSet::new();
    let mut destroy = BTreeSet::new();
    let mut detach = BTreeSet::new();
    let mut pairs = BTreeMap::new();
    let mut maxima = BTreeMap::new();
    let mut worlds: Vec<(&str, i64, &PermanentSnapshot)> = Vec::new();
    let mut roles = HashMap::<(&str, &str), Vec<(&str, i64)>>::new();
    let mut deathtouch = BTreeSet::new();
    let mut saga = Vec::new();
    for (index, permanent) in permanents.iter().enumerate() {
        let id = permanent.id.as_str();
        if permanent.deathtouch_damage {
            deathtouch.insert(id);
        }
        if permanent.phased {
            continue;
        }
        // CR 801.8-9: apply range-of-influence attachment legality before Role
        // competition and independent Aura/Equipment/Fortification checks.
        let effective_attachment_legal =
            if let (Some(scope), Some(attached_to)) = (influence, permanent.attached.as_deref()) {
                if permanent.attachment_legal == Some(false) {
                    Some(false)
                } else {
                    let controller = permanent.controller.as_deref()?;
                    let legal = if let Some(target) = live_objects.get(attached_to) {
                        scope.permanent_in_scope(controller, target)?
                    } else if let Some(seat) = attached_to.strip_prefix(PLAYER_ATTACHMENT_PREFIX) {
                        if scope.seat_index(seat).is_some() {
                            scope.reaches(controller, seat)?
                        } else {
                            true
                        }
                    } else if let Some(other_ctrl) =
                        permanent.other_zone_attachment_controller.as_deref()
                    {
                        permanent.aura && scope.reaches(controller, other_ctrl)?
                    } else {
                        true
                    };
                    if legal {
                        permanent.attachment_legal
                    } else {
                        Some(false)
                    }
                }
            } else {
                permanent.attachment_legal
            };
        if let Some(subject) = permanent.attached.as_deref() {
            if permanent.role && effective_attachment_legal != Some(false) {
                let controller = permanent
                    .controller
                    .as_deref()
                    .filter(|owner| !owner.is_empty())?;
                let stamp = permanent.timestamp.filter(|stamp| *stamp >= 0)?;
                roles
                    .entry((controller, subject))
                    .or_default()
                    .push((id, stamp));
            }
        }
        if permanent.world {
            worlds.push((id, permanent.world_timestamp?, permanent));
        }
        if permanent.saga_sacrifice {
            saga.push(index);
        }
        if permanent.creature
            && let Some(toughness) = permanent.toughness
        {
            match creature_state_based_action(
                toughness,
                permanent.marked_damage,
                permanent.deathtouch_damage,
            ) {
                Some(CreatureStateBasedAction::PutIntoGraveyard) => {
                    graveyard.insert(id);
                }
                Some(CreatureStateBasedAction::Destroy) => {
                    destroy.insert(id);
                }
                None => {}
            }
        }
        if (permanent.planeswalker
            && permanent
                .loyalty
                .is_some_and(zero_loyalty_put_into_graveyard))
            || (permanent.battle
                && !permanent.battle_trigger_pending
                && permanent.defense.is_some_and(|n| n <= 0))
        {
            graveyard.insert(id);
        }
        match attachment_state_based_action(
            permanent.aura,
            permanent.equipment_or_fortification,
            permanent.creature || permanent.battle,
            permanent.attached.is_some(),
            effective_attachment_legal == Some(false),
        ) {
            Some(AttachmentStateBasedAction::PutIntoGraveyard) => {
                graveyard.insert(id);
            }
            Some(AttachmentStateBasedAction::Detach) => {
                detach.insert(id);
            }
            None => {}
        }
        let pair = opposing_counter_pairs(permanent.pair.0, permanent.pair.1);
        if pair > 0 {
            pairs.insert(id, pair);
        }
        for (kind, max, actual) in &permanent.maxima_and_actual {
            if actual > max {
                maxima.insert((id, kind.as_str()), actual.checked_sub(*max)?);
            }
        }
    }
    for group in roles.values() {
        if group.len() < 2 {
            continue;
        }
        let timestamp = group.iter().map(|row| row.1).max()?;
        if group.iter().filter(|row| row.1 == timestamp).count() != 1 {
            return None;
        }
        graveyard.extend(
            group
                .iter()
                .filter(|row| row.1 < timestamp)
                .map(|row| row.0),
        );
    }
    let mut world_rule = BTreeSet::new();
    if let Some(scope) = influence {
        // CR 801.12: directional World rule evaluated from each World's controller.
        for &(observer_id, observer_stamp, observer) in &worlds {
            let controller = observer.controller.as_deref()?;
            let mut visible_count = 0usize;
            let mut latest = i64::MIN;
            let mut latest_count = 0usize;
            for &(_, stamp, candidate) in &worlds {
                if scope.permanent_in_scope(controller, candidate)? {
                    visible_count += 1;
                    if visible_count == 1 || stamp > latest {
                        latest = stamp;
                        latest_count = 1;
                    } else if stamp == latest {
                        latest_count += 1;
                    }
                }
            }
            if visible_count >= 2 && (latest_count != 1 || observer_stamp < latest) {
                world_rule.insert(observer_id);
            }
        }
    } else if worlds.len() >= 2 {
        let latest = worlds.iter().map(|row| row.1).max()?;
        let tied = worlds.iter().filter(|row| row.1 == latest).count() != 1;
        world_rule.extend(
            worlds
                .iter()
                .filter(|row| tied || row.1 < latest)
                .map(|row| row.0),
        );
    }
    saga.sort_by_key(|&i| permanents[i].id.as_str());
    let saga_ids = saga
        .iter()
        .map(|&i| permanents[i].id.as_str())
        .collect::<BTreeSet<_>>();
    if saga_ids
        .iter()
        .any(|id| graveyard.contains(id) || destroy.contains(id) || world_rule.contains(id))
    {
        return None;
    }
    detach.retain(|id| {
        !graveyard.contains(id)
            && !destroy.contains(id)
            && !world_rule.contains(id)
            && !saga_ids.contains(id)
    });
    destroy.retain(|id| !graveyard.contains(id));
    let mut cease = BTreeSet::new();
    for ObjectSnapshot {
        id,
        zone,
        is_token,
        is_spell_copy,
        is_card_copy,
        retained_prepare_spell,
    } in objects
    {
        if (is_token && token_ceases(zone == "battlefield", zone == "outside"))
            || (zone != "outside"
                && ((is_spell_copy && zone != "stack")
                    || (is_card_copy
                        && zone != "stack"
                        && zone != "battlefield"
                        && !(retained_prepare_spell && zone == "exile"))))
        {
            cease.insert(id);
        }
    }
    let into_strings =
        |values: BTreeSet<&str>| values.into_iter().map(str::to_string).collect::<Vec<_>>();
    Some(StateBasedBatch {
        put_in_graveyard: into_strings(graveyard),
        destroy: into_strings(destroy),
        detach: into_strings(detach),
        counter_pairs: pairs
            .into_iter()
            .map(|(id, n)| (id.to_string(), n))
            .collect(),
        counter_maximums: maxima
            .into_iter()
            .map(|((id, kind), n)| (id.to_string(), kind.to_string(), n))
            .collect(),
        cease: cease.into_iter().collect(),
        world_rule: into_strings(world_rule),
        saga_indexes: saga,
        deathtouch_checks: into_strings(deathtouch),
    })
}

#[cfg(feature = "python")]
pub mod python {
    use pyo3::types::{PySet, PyTuple};
    use pyo3::{intern, prelude::*};

    /// Read classifications first, then timestamps. The two passes preserve
    /// state order and the engine's observation boundary.
    #[pyfunction(signature = (host, *, single_pass = false))]
    pub fn world_timestamp_changes<'py>(
        host: &Bound<'py, PyAny>,
        single_pass: bool,
    ) -> PyResult<(Bound<'py, PyTuple>, Bound<'py, PyTuple>)> {
        let py = host.py();
        let current_cards = || {
            host.getattr(intern!(py, "state"))?
                .getattr(intern!(py, "cards"))?
                .call_method0(intern!(py, "values"))
        };
        let mut clears = Vec::new();
        let mut gains = Vec::new();
        let object_id = intern!(py, "object_id");
        let timestamp = intern!(py, "world_supertype_timestamp");
        let has_world = |card: &Bound<'py, PyAny>| -> PyResult<bool> {
            Ok(card.getattr(intern!(py, "zone"))?.eq("battlefield")?
                && host
                    .call_method1(intern!(py, "_has_world_supertype"), (card,))?
                    .is_truthy()?)
        };
        if single_pass {
            // Stock classifications observe an immutable read frame. Only
            // read IDs for actual gains/losses and preserve table order.
            let classify = host.getattr(intern!(py, "_has_world_supertype"))?;
            let zone = intern!(py, "zone");
            let battlefield = intern!(py, "battlefield");
            for card in current_cards()?.try_iter()? {
                let card = card?;
                let is_world = card.getattr(zone)?.eq(battlefield)?
                    && classify.call1((&card,))?.is_truthy()?;
                match (is_world, card.getattr(timestamp)?.is_none()) {
                    (true, true) => gains.push(card.getattr(object_id)?),
                    (false, false) => clears.push(card.getattr(object_id)?),
                    _ => (),
                }
            }
            return Ok((PyTuple::new(py, clears)?, PyTuple::new(py, gains)?));
        }
        let worlds = PySet::empty(py)?;
        for card in current_cards()?.try_iter()? {
            let card = card?;
            if has_world(&card)? {
                worlds.add(card.getattr(object_id)?)?;
            }
        }
        for card in current_cards()?.try_iter()? {
            let card = card?;
            let known_world = worlds.contains(card.getattr(object_id)?)?;
            let timestamp = card.getattr(timestamp)?;
            if known_world && timestamp.is_none() {
                gains.push(card.getattr(object_id)?);
            } else if !known_world && !timestamp.is_none() {
                clears.push(card.getattr(object_id)?);
            }
        }
        Ok((PyTuple::new(py, clears)?, PyTuple::new(py, gains)?))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn zero_toughness_and_damage_commit_through_different_owners() {
        let permanents = [
            PermanentSnapshot {
                id: "zero".into(),
                creature: true,
                toughness: Some(0),
                deathtouch_damage: true,
                ..Default::default()
            },
            PermanentSnapshot {
                id: "lethal".into(),
                creature: true,
                toughness: Some(2),
                marked_damage: 2,
                ..Default::default()
            },
            PermanentSnapshot {
                id: "deathtouch".into(),
                creature: true,
                toughness: Some(3),
                marked_damage: 1,
                deathtouch_damage: true,
                ..Default::default()
            },
            PermanentSnapshot {
                id: "sublethal".into(),
                creature: true,
                toughness: Some(3),
                marked_damage: 1,
                ..Default::default()
            },
        ];
        let objects = [
            ObjectSnapshot {
                id: "departed".into(),
                zone: "exile".into(),
                is_spell_copy: true,
                ..Default::default()
            },
            ObjectSnapshot {
                id: "prepared".into(),
                zone: "exile".into(),
                is_card_copy: true,
                retained_prepare_spell: true,
                ..Default::default()
            },
        ];
        let batch = evaluate(&permanents, objects).unwrap();
        assert_eq!(batch.put_in_graveyard, ["zero"]);
        assert_eq!(batch.destroy, ["deathtouch", "lethal"]);
        assert_eq!(batch.deathtouch_checks, ["deathtouch", "zero"]);
        assert_eq!(batch.cease, ["departed"]);
    }

    #[test]
    fn asymmetric_influence_world_rule_matches_cr_801_12() {
        let scope = InfluenceScope {
            seats: ["a", "b", "c", "d", "e", "f"]
                .into_iter()
                .map(str::to_string)
                .collect(),
            radii: vec![1, 2, 1, 1, 2, 1],
        };
        let verdict = |rows: &[(&str, i64)]| {
            let permanents: Vec<_> = rows
                .iter()
                .map(|&(seat, stamp)| PermanentSnapshot {
                    id: seat.into(),
                    controller: Some(seat.into()),
                    world: true,
                    world_timestamp: Some(stamp),
                    ..Default::default()
                })
                .collect();
            evaluate_with_influence(&permanents, [], Some(&scope))
                .unwrap()
                .world_rule
        };
        assert_eq!(verdict(&[("b", 1), ("d", 2)]), ["b"]);
        assert_eq!(verdict(&[("d", 2), ("b", 1)]), ["b"]);
        assert!(verdict(&[("d", 1), ("b", 2)]).is_empty());
        assert!(verdict(&[("a", 1), ("d", 2)]).is_empty());
        assert_eq!(verdict(&[("a", 1), ("b", 1)]), ["a", "b"]);
    }

    #[test]
    fn asymmetric_influence_scopes_attachments_before_role_and_aura_checks() {
        let scope = InfluenceScope {
            seats: ["a", "b", "c", "d", "e", "f"]
                .into_iter()
                .map(str::to_string)
                .collect(),
            radii: vec![1, 2, 1, 1, 2, 1],
        };
        let permanents = [
            PermanentSnapshot {
                id: "far".into(),
                controller: Some("d".into()),
                ..Default::default()
            },
            PermanentSnapshot {
                id: "near".into(),
                controller: Some("b".into()),
                ..Default::default()
            },
            PermanentSnapshot {
                id: "aura".into(),
                controller: Some("a".into()),
                aura: true,
                attached: Some("far".into()),
                attachment_legal: Some(true),
                ..Default::default()
            },
            PermanentSnapshot {
                id: "good".into(),
                controller: Some("a".into()),
                aura: true,
                attached: Some("near".into()),
                attachment_legal: Some(true),
                ..Default::default()
            },
            PermanentSnapshot {
                id: "curse".into(),
                controller: Some("a".into()),
                aura: true,
                attached: Some("player:d".into()),
                attachment_legal: Some(true),
                ..Default::default()
            },
            PermanentSnapshot {
                id: "gear".into(),
                controller: Some("a".into()),
                equipment_or_fortification: true,
                attached: Some("far".into()),
                attachment_legal: Some(true),
                ..Default::default()
            },
            PermanentSnapshot {
                id: "battle_far_ctrl_near_prot".into(),
                controller: Some("d".into()),
                battle: true,
                battle_protector: Some("b".into()),
                ..Default::default()
            },
            PermanentSnapshot {
                id: "aura_on_battle".into(),
                controller: Some("a".into()),
                aura: true,
                attached: Some("battle_far_ctrl_near_prot".into()),
                attachment_legal: Some(true),
                ..Default::default()
            },
            PermanentSnapshot {
                id: "other_zone_aura".into(),
                controller: Some("a".into()),
                aura: true,
                attached: Some("exiled_card".into()),
                attachment_legal: Some(true),
                other_zone_attachment_controller: Some("d".into()),
                ..Default::default()
            },
            PermanentSnapshot {
                id: "other_zone_gear".into(),
                controller: Some("a".into()),
                equipment_or_fortification: true,
                attached: Some("exiled_card".into()),
                attachment_legal: Some(true),
                other_zone_attachment_controller: Some("b".into()),
                ..Default::default()
            },
        ];
        let batch = evaluate_with_influence(&permanents, [], Some(&scope)).unwrap();
        assert_eq!(batch.put_in_graveyard, ["aura", "curse", "other_zone_aura"]);
        assert_eq!(batch.detach, ["gear", "other_zone_gear"]);
    }
}

#[cfg(test)]
mod planeswalker_tests {
    use super::*;

    #[test]
    fn multitype_zero_loyalty_is_unconditional_even_when_lethal_creature_damage_also_applies() {
        let rows = [
            PermanentSnapshot {
                id: "zero-loyalty-creature".into(),
                creature: true,
                planeswalker: true,
                toughness: Some(3),
                marked_damage: 3,
                loyalty: Some(0),
                ..PermanentSnapshot::default()
            },
            PermanentSnapshot {
                id: "positive-loyalty-creature".into(),
                creature: true,
                planeswalker: true,
                toughness: Some(3),
                marked_damage: 3,
                loyalty: Some(1),
                ..PermanentSnapshot::default()
            },
            PermanentSnapshot {
                id: "zero-loyalty-ordinary-permanent".into(),
                loyalty: Some(0),
                ..PermanentSnapshot::default()
            },
        ];
        let result = evaluate(&rows, []).unwrap();
        assert_eq!(result.put_in_graveyard, ["zero-loyalty-creature"]);
        assert_eq!(result.destroy, ["positive-loyalty-creature"]);
    }
}
