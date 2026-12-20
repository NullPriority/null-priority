use super::{ReadCopy, is_atom, live_dict_items};
use pyo3::exceptions::{PyAttributeError, PyRuntimeError};
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyFrozenSet, PyIterator, PyList, PyString, PyTuple, PyType};

pub(super) struct JournalTypes<'py> {
    sealed_row: Bound<'py, PyType>,
    finalized_event: Bound<'py, PyType>,
    opportunity_journal: Bound<'py, PyType>,
    event_journal: Bound<'py, PyType>,
    event: Bound<'py, PyType>,
    turn_history_event: Bound<'py, PyType>,
    event_fields: Bound<'py, PyTuple>,
    history_fields: Bound<'py, PyTuple>,
    cache_history_result: Option<Bound<'py, PyAny>>,
    allocate: Bound<'py, PyAny>,
}

impl<'py> JournalTypes<'py> {
    fn from_python(types: &Bound<'py, PyTuple>, allocate: &Bound<'py, PyAny>) -> PyResult<Self> {
        Ok(Self {
            sealed_row: types.get_item(0)?.cast_into::<PyType>()?,
            finalized_event: types.get_item(1)?.cast_into::<PyType>()?,
            opportunity_journal: types.get_item(2)?.cast_into::<PyType>()?,
            event_journal: types.get_item(3)?.cast_into::<PyType>()?,
            event: types.get_item(4)?.cast_into::<PyType>()?,
            turn_history_event: types.get_item(5)?.cast_into::<PyType>()?,
            event_fields: types.get_item(6)?.cast_into::<PyTuple>()?,
            history_fields: types.get_item(7)?.cast_into::<PyTuple>()?,
            cache_history_result: if types.len() > 8 {
                Some(types.get_item(8)?)
            } else {
                None
            },
            allocate: allocate.clone(),
        })
    }

    fn share_history(
        &self,
        history: &Bound<'py, PyAny>,
        memo: &Bound<'py, PyDict>,
    ) -> PyResult<()> {
        if history.is_none() {
            return Ok(());
        }
        let events = history.getattr(intern!(history.py(), "events"))?;
        for event in events.try_iter()? {
            let event = event?;
            if !event.get_type().is(&self.turn_history_event) {
                continue;
            }
            if self.history_event_is_shareable(&event)? {
                memo.set_item(event.as_ptr() as usize, event)?;
            }
        }
        Ok(())
    }

    fn history_event_is_shareable(&self, event: &Bound<'py, PyAny>) -> PyResult<bool> {
        let py = event.py();
        let marker = intern!(py, "_snapshot_shareable");
        if self.cache_history_result.is_some() {
            match event.getattr(marker) {
                Ok(value) if value.is_exact_instance_of::<pyo3::types::PyBool>() => {
                    return value.is_truthy();
                }
                Err(error) if !error.is_instance_of::<PyAttributeError>(py) => return Err(error),
                _ => {}
            }
        }
        let mut immutable = true;
        for field in self.history_fields.iter() {
            let value = event.getattr(field.cast_into::<PyString>()?)?;
            if is_atom::<true>(&value) {
                continue;
            }
            if !is_plain_history_tuple(&value) {
                immutable = false;
                break;
            }
        }
        if let Some(store) = &self.cache_history_result {
            store.call1((event, marker, immutable))?;
        }
        Ok(immutable)
    }
}

fn is_plain_history_tuple(value: &Bound<'_, PyAny>) -> bool {
    value.cast_exact::<PyTuple>().is_ok_and(|items| {
        items
            .iter_borrowed()
            .all(|item| item.is_exact_instance_of::<PyString>())
    })
}

#[pyfunction]
pub fn borrow_turn_history_fields<'py>(
    event: &Bound<'py, PyAny>,
    stock_mro: &Bound<'py, PyTuple>,
    members: &Bound<'py, PyAny>,
    base_members: &Bound<'py, PyAny>,
    definition: &Bound<'py, PyDict>,
    fields: &Bound<'py, PyTuple>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let payload = PyDict::new(event.py());
    let stock = visit_stock_dataclass_fields(
        event,
        stock_mro,
        members,
        Some(base_members),
        definition,
        fields,
        |name, value, wire_array| {
            if !is_atom::<true>(&value) && !(wire_array && is_plain_history_tuple(&value)) {
                return Ok(false);
            }
            payload.set_item(name, value)?;
            Ok(true)
        },
    )?;
    Ok(stock.then_some(payload))
}

fn visit_stock_dataclass_fields<'py>(
    event: &Bound<'py, PyAny>,
    stock_mro: &Bound<'py, PyTuple>,
    members: &Bound<'py, PyAny>,
    base_members: Option<&Bound<'py, PyAny>>,
    definition: &Bound<'py, PyDict>,
    fields: &Bound<'py, PyTuple>,
    mut visit: impl FnMut(Bound<'py, PyString>, Bound<'py, PyAny>, bool) -> PyResult<bool>,
) -> PyResult<bool> {
    let py = event.py();
    let event_type = event.get_type();
    if !event_type.is(&stock_mro.get_item(0)?)
        || !event_type.getattr(intern!(py, "__mro__"))?.is(stock_mro)
    {
        return Ok(false);
    }
    for class_members in std::iter::once(members).chain(base_members) {
        if class_members.contains(intern!(py, "__getattribute__"))?
            || class_members.contains(intern!(py, "__getattr__"))?
        {
            return Ok(false);
        }
    }
    let lookup = members.getattr(intern!(py, "get"))?;
    if !lookup
        .call1((intern!(py, "__dataclass_fields__"),))?
        .is(definition)
        || definition.len() != fields.len()
    {
        return Ok(false);
    }
    for ((recorded_name, recorded_field), field) in definition.iter().zip(fields.iter()) {
        let (name, field, slot, wire_array) = field.extract::<(
            Bound<'py, PyString>,
            Bound<'py, PyAny>,
            Bound<'py, PyAny>,
            bool,
        )>()?;
        if !recorded_name.is(&name)
            || !recorded_field.is(&field)
            || !lookup.call1((&name,))?.is(&slot)
        {
            return Ok(false);
        }
        // The stock member descriptor cannot run a user getter. An uninitialized
        // slot is left to the original asdict path, which owns error ordering.
        let value = match event.getattr(&name) {
            Ok(value) => value,
            Err(error) if error.is_instance_of::<PyAttributeError>(py) => return Ok(false),
            Err(error) => return Err(error),
        };
        if !visit(name, value, wire_array)? {
            return Ok(false);
        }
    }
    Ok(true)
}

type CheckpointDtoLayout<'py> = (
    Bound<'py, PyTuple>,
    Bound<'py, PyAny>,
    Bound<'py, PyDict>,
    Bound<'py, PyTuple>,
);

type NestedPlayerLayouts<'py> = (CheckpointDtoLayout<'py>, CheckpointDtoLayout<'py>);

fn visit_checkpoint_dto<'py>(
    value: &Bound<'py, PyAny>,
    (mro, members, definition, fields): &CheckpointDtoLayout<'py>,
    visit: impl FnMut(Bound<'py, PyString>, Bound<'py, PyAny>, bool) -> PyResult<bool>,
) -> PyResult<bool> {
    visit_stock_dataclass_fields(value, mro, members, None, definition, fields, visit)
}

fn copy_checkpoint_dto<'py>(
    value: &Bound<'py, PyAny>,
    layout: &CheckpointDtoLayout<'py>,
    nested: Option<&NestedPlayerLayouts<'py>>,
    copy: &mut ReadCopy<'py, '_, false>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let payload = PyDict::new(value.py());
    let stock = visit_checkpoint_dto(value, layout, |name, field, _| {
        let copied = match (name.to_str()?, nested) {
            ("yield_policy", Some((policy, _))) => {
                copy_checkpoint_dto(&field, policy, None, copy)?.map(Bound::into_any)
            }
            ("dungeon_journey", Some((_, journey))) if !field.is_none() => {
                let plain = visit_checkpoint_dto(&field, journey, |_, value, _| {
                    Ok(is_atom::<false>(&value)
                        || value
                            .cast_exact::<PyTuple>()
                            .is_ok_and(|items| items.is_empty()))
                })?;
                // The player owner still calls the explicit dungeon serializer.
                plain.then_some(field)
            }
            _ => copy.copy(&field, 0)?,
        };
        let Some(copied) = copied else {
            return Ok(false);
        };
        payload.set_item(name, copied)?;
        Ok(true)
    })?;
    Ok(stock.then_some(payload))
}

#[pyfunction]
#[pyo3(signature = (value, layout, nested=None))]
pub fn copy_player_checkpoint_fields<'py>(
    value: &Bound<'py, PyAny>,
    layout: CheckpointDtoLayout<'py>,
    nested: Option<NestedPlayerLayouts<'py>>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    // Dataclass asdict creates separate copies for repeated container inputs.
    let mut copy = ReadCopy::<false>::new(false, None);
    copy.copy_atomic_tuples = true;
    copy_checkpoint_dto(value, &layout, nested.as_ref(), &mut copy)
}

struct StockFieldCopy<'py> {
    globals: Bound<'py, PyDict>,
    list_copier: Bound<'py, PyAny>,
    dict_copier: Bound<'py, PyAny>,
    keep_alive: Bound<'py, PyAny>,
    flat_copiers: Option<Bound<'py, PyTuple>>,
}

impl<'py> StockFieldCopy<'py> {
    fn stock_copier(
        &self,
        kind: &Bound<'py, PyType>,
        expected: &Bound<'py, PyAny>,
    ) -> PyResult<bool> {
        let py = kind.py();
        let Some(dispatch) = self.globals.get_item(intern!(py, "_deepcopy_dispatch"))? else {
            return Ok(false);
        };
        let Ok(dispatch) = dispatch.cast_exact::<PyDict>() else {
            return Ok(false);
        };
        Ok(!expected.is_none()
            && dispatch
                .get_item(kind)?
                .is_some_and(|copier| copier.is(expected))
            && !self.keep_alive.is_none()
            && self
                .globals
                .get_item(intern!(py, "_keep_alive"))?
                .is_some_and(|keep| keep.is(&self.keep_alive)))
    }

    fn flat_copier(
        &self,
        handler: &Bound<'py, PyAny>,
        index: usize,
    ) -> PyResult<Option<(Bound<'py, PyDict>, Bound<'py, PyAny>)>> {
        let Some(layout) = &self.flat_copiers else {
            return Ok(None);
        };
        let py = handler.py();
        let atomic_layout = layout.get_item(2)?;
        let Ok(atomic_layout) = atomic_layout.cast_exact::<PyTuple>() else {
            return Ok(None);
        };
        let atomic = atomic_layout.get_item(0)?;
        if !matching_copy_function(handler, &layout.get_item(index)?)?
            || !matching_copy_function(&atomic, atomic_layout.as_any())?
            || !matching_copy_function(&self.keep_alive, &layout.get_item(3)?)?
        {
            return Ok(None);
        }
        Ok(self
            .globals
            .get_item(intern!(py, "_deepcopy_dispatch"))?
            .and_then(|dispatch| dispatch.cast_into_exact::<PyDict>().ok())
            .map(|dispatch| (dispatch, atomic)))
    }
}

fn matching_copy_function(
    function: &Bound<'_, PyAny>,
    layout: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let Ok(layout) = layout.cast_exact::<PyTuple>() else {
        return Ok(false);
    };
    let py = function.py();
    Ok(function.is(&layout.get_item(0)?)
        && function
            .getattr(intern!(py, "__code__"))?
            .is(&layout.get_item(1)?)
        && function
            .getattr(intern!(py, "__defaults__"))?
            .is(&layout.get_item(2)?))
}

enum Slots<'a, 'py> {
    Event(&'a Bound<'py, PyTuple>, usize),
    Game(&'a Bound<'py, PyType>, Option<&'a StockFieldCopy<'py>>),
    Card(Option<&'a StockFieldCopy<'py>>),
}

impl<'py, 'config, const MEMOIZE: bool, const JOURNAL: bool>
    ReadCopy<'py, 'config, MEMOIZE, JOURNAL>
{
    pub(super) fn copy_journal_object(
        &mut self,
        value: &Bound<'py, PyAny>,
        depth: usize,
    ) -> PyResult<Option<Bound<'py, PyAny>>> {
        let Some(types) = &self.journal else {
            return self.delegate(value);
        };
        let py = value.py();
        let kind = value.get_type();
        let identity = value.as_ptr() as usize;
        if kind.is(&types.sealed_row) || kind.is(&types.finalized_event) {
            self.remember(identity, value.clone())?;
            return Ok(Some(value.clone()));
        }
        if (kind.is(&types.opportunity_journal) || kind.is(&types.event_journal))
            && value.getattr(intern!(py, "shareable"))?.is_truthy()?
        {
            let snapshot = value.call_method0(intern!(py, "snapshot"))?;
            self.remember(identity, snapshot.clone())?;
            return Ok(Some(snapshot));
        }
        if kind.is(&types.event) {
            let fields = types.event_fields.clone();
            let allocate = types.allocate.clone();
            return self
                .copy_slots(value, &allocate, Slots::Event(&fields, depth))
                .map(Some);
        }
        if let Some(copied) = self.copy_frozen_slots(value, depth)? {
            return Ok(Some(copied));
        }
        self.delegate(value)
    }

    fn copied_or_python(
        &mut self,
        value: &Bound<'py, PyAny>,
        depth: usize,
    ) -> PyResult<Bound<'py, PyAny>> {
        match self.copy(value, depth)? {
            Some(copied) => Ok(copied),
            None => self.copy_python(value),
        }
    }

    fn copy_python(&mut self, value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        if let Some(copied) = self.copy_frozen_slots(value, 0)? {
            return Ok(copied);
        }
        self.delegate(value)?.ok_or_else(|| {
            PyRuntimeError::new_err("Transaction copier requires the Python copy protocol")
        })
    }

    fn copy_stock_field_container(
        &self,
        value: &Bound<'py, PyAny>,
        policy: &StockFieldCopy<'py>,
    ) -> PyResult<Option<Bound<'py, PyAny>>> {
        let list = value.cast_exact::<PyList>().ok();
        let dict = value.cast_exact::<PyDict>().ok();
        let (handler, index, empty) = if let Some(list) = list {
            (&policy.list_copier, 0, list.is_empty())
        } else if let Some(dict) = dict {
            (&policy.dict_copier, 1, dict.is_empty())
        } else {
            return Ok(None);
        };
        let Some(memo) = &self.python_memo else {
            return Ok(None);
        };
        let address = value.as_ptr() as usize;
        if let Some(snapshot) = memo.get_item(address)? {
            return Ok(Some(snapshot));
        }
        if !policy.stock_copier(&value.get_type(), handler)? {
            return Ok(None);
        }
        if !empty {
            let Some((dispatch, atomic)) = policy.flat_copier(handler, index)? else {
                return Ok(None);
            };
            let stock_atom = |item: &Bound<'py, PyAny>| -> PyResult<bool> {
                Ok(is_atom::<true>(item)
                    && memo.get_item(item.as_ptr() as usize)?.is_none()
                    && dispatch
                        .get_item(item.get_type())?
                        .is_some_and(|copier| copier.is(&atomic)))
            };
            if let Some(list) = list {
                for item in list.iter() {
                    if !stock_atom(&item)? {
                        return Ok(None);
                    }
                }
            } else if let Some(dict) = dict {
                for (key, item) in dict.iter() {
                    if !stock_atom(&item)? || !stock_atom(&key)? {
                        return Ok(None);
                    }
                }
            }
        }
        let result = if let Some(list) = list {
            list.get_slice(0, list.len()).into_any()
        } else {
            value.cast_exact::<PyDict>()?.copy()?.into_any()
        };
        // Stock deepcopy retains originals under the memo's own identity.
        // Keep that contract so later custom hooks cannot reuse a live key.
        let memo_address = memo.as_ptr() as usize;
        let kept = match memo.get_item(memo_address)? {
            Some(values) => {
                let Ok(list) = values.cast_into_exact::<PyList>() else {
                    return Ok(None);
                };
                list
            }
            None => {
                let list = PyList::empty(value.py());
                memo.set_item(memo_address, &list)?;
                list
            }
        };
        memo.set_item(address, &result)?;
        kept.append(value)?;
        Ok(Some(result))
    }

    fn copy_card_map(
        &mut self,
        cards: &Bound<'py, PyDict>,
        allocate: &Bound<'py, PyAny>,
        card_type: &Bound<'py, PyType>,
        empty_fields: Option<&StockFieldCopy<'py>>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let result = PyDict::new(cards.py());
        self.remember(cards.as_ptr() as usize, result.clone().into_any())?;
        for item in live_dict_items(cards)? {
            let (key, card) = item?;
            let card = if card.get_type().is(card_type)
                && self.recalled(card.as_ptr() as usize)?.is_none()
            {
                self.copy_slots(&card, allocate, Slots::Card(empty_fields))?
            } else {
                self.copy_python(&card)?
            };
            let key = if key.is_exact_instance_of::<PyString>() {
                key
            } else {
                self.copy_python(&key)?
            };
            result.set_item(key, card)?;
        }
        Ok(result.into_any())
    }

    fn copy_slots(
        &mut self,
        record: &Bound<'py, PyAny>,
        allocate: &Bound<'py, PyAny>,
        mode: Slots<'_, 'py>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = record.py();
        let kind = record.get_type();
        let result = allocate.call1((&kind,))?;
        self.remember(record.as_ptr() as usize, result.clone())?;
        let fields = match mode {
            Slots::Event(fields, _) => fields.clone().into_any(),
            _ => kind.getattr(intern!(py, "__slots__"))?,
        };
        for name in fields.try_iter()? {
            let name = name?.cast_into::<PyString>()?;
            let value = match record.getattr(&name) {
                Ok(value) => value,
                Err(error)
                    if !matches!(mode, Slots::Event(..))
                        && error.is_instance_of::<PyAttributeError>(py) =>
                {
                    continue;
                }
                Err(error) => return Err(error),
            };
            let value = if is_atom::<true>(&value) {
                value
            } else {
                match mode {
                    Slots::Event(_, depth) => self.copied_or_python(&value, depth + 1)?,
                    Slots::Game(card_type, empty_fields)
                        if name.as_any().eq(intern!(py, "cards"))?
                            && value.is_exact_instance_of::<PyDict>()
                            && self.recalled(value.as_ptr() as usize)?.is_none() =>
                    {
                        self.copy_card_map(
                            value.cast_exact::<PyDict>()?,
                            allocate,
                            card_type,
                            empty_fields,
                        )?
                    }
                    Slots::Card(Some(policy)) | Slots::Game(_, Some(policy)) => {
                        match self.copy_stock_field_container(&value, policy)? {
                            Some(copied) => copied,
                            None => self.copy_python(&value)?,
                        }
                    }
                    _ => self.copy_python(&value)?,
                }
            };
            result.setattr(name, value)?;
        }
        Ok(result)
    }
}

#[pyfunction]
pub fn borrow_checkpoint_card_fields<'py>(
    card: &Bound<'py, PyAny>,
    fields: &Bound<'py, PyTuple>,
    serialized: &Bound<'py, PyFrozenSet>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let payload = PyDict::new(card.py());
    for name in fields.iter() {
        let name = name.cast_into_exact::<PyString>()?;
        payload.set_item(&name, card.getattr(&name)?)?;
    }
    for (name, value) in payload.iter() {
        if !is_atom::<true>(&value)
            && !serialized.contains(name)?
            && !checkpoint_card_container_is_plain(&value)
        {
            return Ok(None);
        }
    }
    Ok(Some(payload))
}

fn checkpoint_card_container_is_plain(value: &Bound<'_, PyAny>) -> bool {
    if let Ok(list) = value.cast_exact::<PyList>() {
        list.iter().all(|item| is_atom::<true>(&item))
    } else if let Ok(dict) = value.cast_exact::<PyDict>() {
        dict.iter()
            .all(|(key, item)| is_atom::<true>(&key) && is_atom::<true>(&item))
    } else {
        false
    }
}

enum CheckpointCardRule {
    Keep,
    OmitNone,
    OmitFalse,
    Serialize,
}

type CheckpointCardPrefix<'py> = (
    Bound<'py, PyDict>,
    Option<Bound<'py, PyTuple>>,
    Bound<'py, PyIterator>,
);

struct CheckpointNestedTypes<'py> {
    printing: Option<Option<(Bound<'py, PyType>, Bound<'py, PyType>)>>,
    continuity: Option<Option<Bound<'py, PyType>>>,
}

fn is_stock_dataclass_type(ty: &Bound<'_, PyType>, module_name: &str, has_to_dict: bool) -> bool {
    let py = ty.py();
    let Ok(mro) = ty.getattr(intern!(py, "__mro__")) else {
        return false;
    };
    let Ok(mro) = mro.cast_into_exact::<PyTuple>() else {
        return false;
    };
    if mro.len() != 2 {
        return false;
    }
    let Ok(dict) = ty.getattr(intern!(py, "__dict__")) else {
        return false;
    };
    if dict
        .contains(intern!(py, "__getattribute__"))
        .unwrap_or(true)
        || dict.contains(intern!(py, "__getattr__")).unwrap_or(true)
    {
        return false;
    }
    if has_to_dict {
        let Ok(to_dict) = dict.get_item(intern!(py, "to_dict")) else {
            return false;
        };
        let Ok(globals) = to_dict.getattr(intern!(py, "__globals__")) else {
            return false;
        };
        let Ok(mod_val) = globals.get_item(intern!(py, "__name__")) else {
            return false;
        };
        if mod_val.extract::<&str>().ok() != Some(module_name) {
            return false;
        }
    }
    true
}

impl<'py> CheckpointNestedTypes<'py> {
    fn new() -> Self {
        Self {
            printing: None,
            continuity: None,
        }
    }

    fn printing_types(
        &mut self,
        py: Python<'py>,
    ) -> Option<&(Bound<'py, PyType>, Bound<'py, PyType>)> {
        if self.printing.is_none() {
            let loaded = (|| {
                let module = py.import(intern!(py, "quorune.card_printing")).ok()?;
                let printing_ty = module
                    .getattr(intern!(py, "CardPrinting"))
                    .ok()?
                    .cast_into_exact::<PyType>()
                    .ok()?;
                let marks_ty = module
                    .getattr(intern!(py, "PrintingMarks"))
                    .ok()?
                    .cast_into_exact::<PyType>()
                    .ok()?;
                if !is_stock_dataclass_type(&printing_ty, "quorune.card_printing", true)
                    || !is_stock_dataclass_type(&marks_ty, "quorune.card_printing", false)
                {
                    return None;
                }
                Some((printing_ty, marks_ty))
            })();
            self.printing = Some(loaded);
        }
        self.printing.as_ref().and_then(Option::as_ref)
    }

    fn continuity_type(&mut self, py: Python<'py>) -> Option<&Bound<'py, PyType>> {
        if self.continuity.is_none() {
            let loaded = (|| {
                let module = py.import(intern!(py, "quorune.source_continuity")).ok()?;
                let continuity_ty = module
                    .getattr(intern!(py, "SourceContinuityHistory"))
                    .ok()?
                    .cast_into_exact::<PyType>()
                    .ok()?;
                if !is_stock_dataclass_type(&continuity_ty, "quorune.source_continuity", true) {
                    return None;
                }
                Some(continuity_ty)
            })();
            self.continuity = Some(loaded);
        }
        self.continuity.as_ref().and_then(Option::as_ref)
    }
}

fn serialize_plain_printing<'py>(
    value: &Bound<'py, PyAny>,
    marks_ty: &Bound<'py, PyType>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let py = value.py();
    let out = PyDict::new(py);
    for field in [
        "scryfall_id",
        "set_code",
        "collector_number",
        "language",
        "finish",
        "provider_id",
    ] {
        let item = match value.getattr(field) {
            Ok(v) => v,
            Err(e) if e.is_instance_of::<PyAttributeError>(py) => return Ok(None),
            Err(e) => return Err(e),
        };
        if !is_atom::<true>(&item) {
            return Ok(None);
        }
        if item.is_truthy()? {
            out.set_item(field, item)?;
        }
    }
    let faces = match value.getattr(intern!(py, "faces")) {
        Ok(v) => v,
        Err(e) if e.is_instance_of::<PyAttributeError>(py) => return Ok(None),
        Err(e) => return Err(e),
    };
    let Ok(faces_tuple) = faces.cast_exact::<PyTuple>() else {
        return Ok(None);
    };
    if !faces_tuple
        .iter_borrowed()
        .all(|item| is_atom::<true>(&item))
    {
        return Ok(None);
    }
    if !faces_tuple.is_empty() {
        out.set_item(intern!(py, "faces"), faces)?;
    }
    let marks = match value.getattr(intern!(py, "marks")) {
        Ok(v) => v,
        Err(e) if e.is_instance_of::<PyAttributeError>(py) => return Ok(None),
        Err(e) => return Err(e),
    };
    if !marks.is_none() {
        if !marks.get_type().is(marks_ty) {
            return Ok(None);
        }
        let marks_dict = PyDict::new(py);
        for field in ["rarity", "promotion", "version", "credit", "legal"] {
            let item = match marks.getattr(field) {
                Ok(v) => v,
                Err(e) if e.is_instance_of::<PyAttributeError>(py) => return Ok(None),
                Err(e) => return Err(e),
            };
            if !is_atom::<true>(&item) {
                return Ok(None);
            }
            if item.is_truthy()? {
                marks_dict.set_item(field, item)?;
            }
        }
        if !marks_dict.is_empty() {
            out.set_item(intern!(py, "marks"), marks_dict)?;
        }
    }
    Ok(Some(out))
}

fn clone_plain_checkpoint_container<'py>(
    value: &Bound<'py, PyAny>,
    depth: usize,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    if depth >= 8 {
        return Ok(None);
    }
    let py = value.py();
    if let Ok(list) = value.cast_exact::<PyList>() {
        let out = PyList::empty(py);
        for item in list.iter() {
            if is_atom::<true>(&item) {
                out.append(item)?;
            } else if let Some(cloned) = clone_plain_checkpoint_container(&item, depth + 1)? {
                out.append(cloned)?;
            } else {
                return Ok(None);
            }
        }
        Ok(Some(out.into_any()))
    } else if let Ok(dict) = value.cast_exact::<PyDict>() {
        let out = PyDict::new(py);
        for (key, item) in dict.iter() {
            if !is_atom::<true>(&key) {
                return Ok(None);
            }
            if is_atom::<true>(&item) {
                out.set_item(key, item)?;
            } else if let Some(cloned) = clone_plain_checkpoint_container(&item, depth + 1)? {
                out.set_item(key, cloned)?;
            } else {
                return Ok(None);
            }
        }
        Ok(Some(out.into_any()))
    } else {
        Ok(None)
    }
}

fn serialize_plain_continuity<'py>(
    value: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let py = value.py();
    let out = PyDict::new(py);
    for field in [
        "control_epoch",
        "untap_epoch",
        "phase_epoch",
        "last_control_timestamp",
        "last_tap_timestamp",
        "last_phase_in_timestamp",
    ] {
        let item = match value.getattr(field) {
            Ok(v) => v,
            Err(e) if e.is_instance_of::<PyAttributeError>(py) => return Ok(None),
            Err(e) => return Err(e),
        };
        if !is_atom::<true>(&item) {
            return Ok(None);
        }
        out.set_item(field, item)?;
    }
    Ok(Some(out))
}

#[pyfunction]
#[pyo3(signature = (cards, card_type, members, layout, *, identity_type=None))]
pub fn borrow_checkpoint_card_batch<'py>(
    cards: &Bound<'py, PyDict>,
    card_type: &Bound<'py, PyType>,
    members: &Bound<'py, PyAny>,
    layout: &Bound<'py, PyTuple>,
    identity_type: Option<&Bound<'py, PyType>>,
) -> PyResult<Option<CheckpointCardPrefix<'py>>> {
    let py = cards.py();
    let member_lookup = members.getattr(intern!(py, "get"))?;
    let mut fields = Vec::with_capacity(layout.len());
    for field in layout.iter() {
        let (name, original, rule) =
            field.extract::<(Bound<'py, PyString>, Bound<'py, PyAny>, u8)>()?;
        if !member_lookup.call1((&name,))?.is(&original) {
            return Ok(None);
        }
        let rule = match rule {
            0 => CheckpointCardRule::Keep,
            1 => CheckpointCardRule::OmitNone,
            2 => CheckpointCardRule::OmitFalse,
            3 => CheckpointCardRule::Serialize,
            _ => {
                return Err(PyRuntimeError::new_err(
                    "invalid checkpoint card field rule",
                ));
            }
        };
        fields.push((name, rule));
    }
    let rows = PyDict::new(py);
    let mut nested = CheckpointNestedTypes::new();
    let remaining = cards.call_method0(intern!(py, "items"))?.try_iter()?;
    for entry in &remaining {
        let entry = entry?.cast_into_exact::<PyTuple>()?;
        let key = entry.get_item(0)?;
        let card = entry.get_item(1)?;
        if !key.is_exact_instance_of::<PyString>() || !card.get_type().is(card_type) {
            return Ok(Some((rows, Some(entry), remaining)));
        }
        let Some(payload) =
            borrow_plain_checkpoint_card(&card, &fields, identity_type, &mut nested)?
        else {
            return Ok(Some((rows, Some(entry), remaining)));
        };
        rows.set_item(key, payload)?;
    }
    Ok(Some((rows, None, remaining)))
}

fn borrow_plain_checkpoint_card<'py>(
    card: &Bound<'py, PyAny>,
    fields: &[(Bound<'py, PyString>, CheckpointCardRule)],
    identity_type: Option<&Bound<'py, PyType>>,
    nested: &mut CheckpointNestedTypes<'py>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let py = card.py();
    let payload = PyDict::new(py);
    for (name, rule) in fields {
        let value = match card.getattr(name) {
            Ok(value) => value,
            Err(error) if error.is_instance_of::<PyAttributeError>(py) => return Ok(None),
            Err(error) => return Err(error),
        };
        if matches!(rule, CheckpointCardRule::Serialize) {
            if value.is_none() {
                continue;
            }
            let field_name = name.to_str()?;
            if let Some(id_ty) = identity_type
                && field_name == "initial_identity"
                && value.get_type().is(id_ty)
            {
                let chosen = value.getattr(intern!(py, "chosen"))?;
                if !chosen.is_none() {
                    return Ok(None);
                }
                let oracle_id = value.getattr(intern!(py, "oracle_id"))?;
                let printed = value.getattr(intern!(py, "printed"))?;
                if !is_atom::<true>(&oracle_id) {
                    return Ok(None);
                }
                let Ok(printed_tuple) = printed.cast_exact::<PyTuple>() else {
                    return Ok(None);
                };
                if !printed_tuple
                    .iter_borrowed()
                    .all(|item| is_atom::<true>(&item))
                {
                    return Ok(None);
                }
                let id_dict = PyDict::new(py);
                id_dict.set_item(intern!(py, "oracle_id"), oracle_id)?;
                id_dict.set_item(
                    intern!(py, "printed"),
                    PyList::new(py, printed_tuple.iter_borrowed())?,
                )?;
                payload.set_item(name, id_dict)?;
                continue;
            }
            if field_name == "printing"
                && let Some((printing_ty, marks_ty)) = nested.printing_types(py)
                && value.get_type().is(printing_ty)
            {
                let Some(printing_dict) = serialize_plain_printing(&value, marks_ty)? else {
                    return Ok(None);
                };
                payload.set_item(name, printing_dict)?;
                continue;
            }
            return Ok(None);
        }
        if !is_atom::<true>(&value) && !checkpoint_card_container_is_plain(&value) {
            if matches!(rule, CheckpointCardRule::OmitNone)
                && name.to_str()? == "source_continuity"
                && let Some(continuity_ty) = nested.continuity_type(py)
                && value.get_type().is(continuity_ty)
            {
                let Some(cont_dict) = serialize_plain_continuity(&value)? else {
                    return Ok(None);
                };
                payload.set_item(name, cont_dict)?;
                continue;
            }
            if let Some(cloned) = clone_plain_checkpoint_container(&value, 0)? {
                let omit = match rule {
                    CheckpointCardRule::OmitNone => false,
                    CheckpointCardRule::OmitFalse => !cloned.is_truthy()?,
                    _ => false,
                };
                if !omit {
                    payload.set_item(name, cloned)?;
                }
                continue;
            }
            return Ok(None);
        }
        let omit = match rule {
            CheckpointCardRule::OmitNone => value.is_none(),
            CheckpointCardRule::OmitFalse => !value.is_truthy()?,
            _ => false,
        };
        if !omit {
            payload.set_item(name, value)?;
        }
    }
    Ok(Some(payload))
}

#[pyfunction]
#[pyo3(signature = (state, memo, state_type, card_type, deepcopy, allocate, journal_types=None, *, empty_card_fields=None, frozen_slots=None))]
pub fn copy_transaction_snapshot<'py>(
    state: &Bound<'py, PyAny>,
    memo: &Bound<'py, PyDict>,
    state_type: &Bound<'py, PyType>,
    card_type: &Bound<'py, PyType>,
    deepcopy: &Bound<'py, PyAny>,
    allocate: &Bound<'py, PyAny>,
    journal_types: Option<&Bound<'py, PyTuple>>,
    empty_card_fields: Option<&Bound<'py, PyTuple>>,
    frozen_slots: Option<&Bound<'py, PyTuple>>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = state.py();
    let mut copy = ReadCopy::<true, true>::new(true, Some(deepcopy));
    copy.frozen_slots = frozen_slots;
    copy.python_memo = Some(memo.clone());
    if let Some(types) = journal_types {
        let types = JournalTypes::from_python(types, allocate)?;
        types.share_history(&state.getattr(intern!(py, "turn_history"))?, memo)?;
        copy.journal = Some(types);
        copy.copied_or_python(&state.getattr(intern!(py, "events"))?, 0)?;
        copy.copied_or_python(&state.getattr(intern!(py, "action_opportunities"))?, 0)?;
    }
    if state.get_type().is(state_type) && copy.recalled(state.as_ptr() as usize)?.is_none() {
        let policy = match empty_card_fields.filter(|_| memo.is_exact_instance_of::<PyDict>()) {
            Some(copiers) => Some(StockFieldCopy {
                globals: deepcopy
                    .getattr(intern!(py, "__globals__"))?
                    .cast_into_exact::<PyDict>()?,
                list_copier: copiers.get_item(0)?,
                dict_copier: copiers.get_item(1)?,
                keep_alive: copiers.get_item(2)?,
                flat_copiers: copiers
                    .get_item(3)
                    .ok()
                    .and_then(|value| value.cast_into_exact().ok()),
            }),
            None => None,
        };
        return copy.copy_slots(state, allocate, Slots::Game(card_type, policy.as_ref()));
    }
    copy.copy_python(state)
}
