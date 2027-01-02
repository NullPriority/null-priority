//! PyO3 bindings for `_np_rules_native::state_based`.

use _np_rules_native::state_based::{
    self, InfluenceScope, ObjectSnapshot, evaluate_with_influence,
};
use pyo3::types::{PySet, PyTuple};
use pyo3::{intern, prelude::*};

#[derive(Default, FromPyObject)]
#[pyo3(from_item_all)]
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
    #[pyo3(default)]
    pub battle_protector: Option<String>,
    #[pyo3(default)]
    pub other_zone_attachment_controller: Option<String>,
}

impl From<PermanentSnapshot> for state_based::PermanentSnapshot {
    fn from(snapshot: PermanentSnapshot) -> Self {
        Self {
            id: snapshot.id,
            role: snapshot.role,
            world: snapshot.world,
            world_timestamp: snapshot.world_timestamp,
            controller: snapshot.controller,
            timestamp: snapshot.timestamp,
            attached: snapshot.attached,
            attachment_legal: snapshot.attachment_legal,
            phased: snapshot.phased,
            creature: snapshot.creature,
            planeswalker: snapshot.planeswalker,
            battle: snapshot.battle,
            aura: snapshot.aura,
            equipment_or_fortification: snapshot.equipment_or_fortification,
            toughness: snapshot.toughness,
            marked_damage: snapshot.marked_damage,
            deathtouch_damage: snapshot.deathtouch_damage,
            loyalty: snapshot.loyalty,
            defense: snapshot.defense,
            battle_trigger_pending: snapshot.battle_trigger_pending,
            saga_sacrifice: snapshot.saga_sacrifice,
            pair: snapshot.pair,
            maxima_and_actual: snapshot.maxima_and_actual,
            battle_protector: snapshot.battle_protector,
            other_zone_attachment_controller: snapshot.other_zone_attachment_controller,
        }
    }
}

type ObjectRow = (String, String, bool, bool, bool, bool);
type Batch = (
    Vec<String>,
    Vec<String>,
    Vec<String>,
    Vec<(String, i64)>,
    Vec<(String, String, i64)>,
    Vec<String>,
    Vec<String>,
    Vec<usize>,
    Vec<String>,
);

#[pyfunction]
#[pyo3(signature = (permanents, objects, influence = None))]
pub fn evaluate_state_based(
    permanents: Vec<PermanentSnapshot>,
    objects: Vec<ObjectRow>,
    influence: Option<(Vec<String>, Vec<usize>)>,
) -> Option<Batch> {
    let permanents: Vec<state_based::PermanentSnapshot> =
        permanents.into_iter().map(Into::into).collect();
    let objects = objects.into_iter().map(
        |(id, zone, is_token, is_spell_copy, is_card_copy, retained_prepare_spell)| {
            ObjectSnapshot {
                id,
                zone,
                is_token,
                is_spell_copy,
                is_card_copy,
                retained_prepare_spell,
            }
        },
    );
    let scope = influence.map(|(seats, radii)| InfluenceScope { seats, radii });
    let batch = evaluate_with_influence(&permanents, objects, scope.as_ref())?;
    Some((
        batch.put_in_graveyard,
        batch.destroy,
        batch.detach,
        batch.counter_pairs,
        batch.counter_maximums,
        batch.cease,
        batch.world_rule,
        batch.saga_indexes,
        batch.deathtouch_checks,
    ))
}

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

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("STATE_BASED_ABI", 1)?;
    module.add_function(wrap_pyfunction!(evaluate_state_based, module)?)?;
    module.add_function(wrap_pyfunction!(world_timestamp_changes, module)?)?;
    Ok(())
}
