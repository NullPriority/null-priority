//! Read-only classification of the engine's simultaneous state-based actions.

use std::collections::{BTreeMap, BTreeSet, HashMap};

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

pub fn evaluate(
    permanents: &[PermanentSnapshot],
    objects: impl IntoIterator<Item = ObjectSnapshot>,
) -> Option<StateBasedBatch> {
    let mut graveyard = BTreeSet::new();
    let mut destroy = BTreeSet::new();
    let mut detach = BTreeSet::new();
    let mut pairs = BTreeMap::new();
    let mut maxima = BTreeMap::new();
    let mut worlds = Vec::new();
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
        if let Some(subject) = permanent.attached.as_deref() {
            if permanent.role && permanent.attachment_legal != Some(false) {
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
            worlds.push((id, permanent.world_timestamp?));
        }
        if permanent.saga_sacrifice {
            saga.push(index);
        }
        if permanent.creature {
            if let Some(toughness) = permanent.toughness {
                if toughness <= 0 {
                    graveyard.insert(id);
                } else if permanent.marked_damage >= toughness || permanent.deathtouch_damage {
                    destroy.insert(id);
                }
            }
        }
        if (permanent.planeswalker && permanent.loyalty.is_some_and(|n| n <= 0))
            || (permanent.battle
                && !permanent.battle_trigger_pending
                && permanent.defense.is_some_and(|n| n <= 0))
        {
            graveyard.insert(id);
        }
        let cannot_remain_attached = permanent.creature || permanent.battle;
        if permanent.aura
            && (permanent.attached.is_none()
                || permanent.attachment_legal == Some(false)
                || cannot_remain_attached)
        {
            graveyard.insert(id);
        }
        if permanent.attached.is_some()
            && (cannot_remain_attached
                || (permanent.equipment_or_fortification
                    && permanent.attachment_legal == Some(false))
                || !(permanent.aura || permanent.equipment_or_fortification))
        {
            detach.insert(id);
        }
        let pair = permanent.pair.0.min(permanent.pair.1);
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
    if worlds.len() >= 2 {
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
        if zone != "outside"
            && ((is_token && zone != "battlefield")
                || (is_spell_copy && zone != "stack")
                || (is_card_copy
                    && zone != "stack"
                    && zone != "battlefield"
                    && !(retained_prepare_spell && zone == "exile")))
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
                ..Default::default()
            },
            PermanentSnapshot {
                id: "lethal".into(),
                creature: true,
                toughness: Some(2),
                marked_damage: 2,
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
        assert_eq!(batch.destroy, ["lethal"]);
        assert_eq!(batch.cease, ["departed"]);
    }
}
