use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PySequence, PyString, PyTuple};
use std::collections::{BTreeSet, HashMap, HashSet};

#[inline]
fn casefold_string(py: Python<'_>, value: &Bound<'_, PyAny>) -> PyResult<String> {
    if let Ok(s) = value.cast_exact::<PyString>() {
        let text = s.to_str()?;
        if text.is_ascii() {
            return Ok(text.to_ascii_lowercase());
        }
        return s.call_method0(intern!(py, "casefold"))?.extract::<String>();
    }
    let text_obj = value.str()?;
    let text = text_obj.to_str()?;
    if text.is_ascii() {
        return Ok(text.to_ascii_lowercase());
    }
    text_obj
        .call_method0(intern!(py, "casefold"))?
        .extract::<String>()
}

fn mapping_get<'py>(
    py: Python<'py>,
    mapping: &Bound<'py, PyAny>,
    key: &Bound<'py, PyString>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    if let Ok(dict) = mapping.cast_exact::<PyDict>() {
        return dict.get_item(key);
    }
    let value = mapping.call_method1(intern!(py, "get"), (key,))?;
    if value.is_none() {
        Ok(None)
    } else {
        Ok(Some(value))
    }
}

fn default_base_keywords<'py>(
    py: Python<'py>,
    base: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    if let Ok(dict) = base.cast_exact::<PyDict>() {
        if let Some(value) = dict.get_item(intern!(py, "keywords"))? {
            return Ok(value);
        }
        return Ok(PyList::empty(py).into_any());
    }
    base.call_method1(
        intern!(py, "get"),
        (intern!(py, "keywords"), PyList::empty(py)),
    )
}

fn base_keywords_items<'py>(
    py: Python<'py>,
    base: &Bound<'py, PyAny>,
) -> PyResult<Vec<Bound<'py, PyAny>>> {
    let raw = match mapping_get(py, base, intern!(py, "keywords"))? {
        Some(value) => value,
        None => return Ok(Vec::new()),
    };
    if let Ok(list) = raw.cast_exact::<PyList>() {
        return Ok(list.iter().collect());
    }
    if let Ok(tuple) = raw.cast_exact::<PyTuple>() {
        return Ok(tuple.iter().collect());
    }
    raw.try_iter()?.collect()
}

fn has_faces<'py>(
    py: Python<'py>,
    record: &Bound<'py, PyAny>,
) -> PyResult<(bool, Bound<'py, PyAny>)> {
    let faces = record.getattr(intern!(py, "faces"))?;
    Ok((faces.is_truthy()?, faces))
}

#[pyclass(frozen)]
pub struct PrintedFaceKeywordTables {
    known_printed: HashSet<String>,
    bound_names: HashSet<String>,
    qualified_printed: HashSet<String>,
    qualified_hexproof: HashSet<String>,
    canonical: HashMap<String, String>,
    daybound_template: String,
    daybound_value: String,
    nightbound_template: String,
    nightbound_value: String,
}

#[pymethods]
impl PrintedFaceKeywordTables {
    #[new]
    #[pyo3(signature = (
        known_printed,
        bound_names,
        qualified_printed,
        qualified_hexproof,
        canonical,
        daybound_template,
        daybound_value,
        nightbound_template,
        nightbound_value,
    ))]
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        known_printed: Vec<String>,
        bound_names: Vec<String>,
        qualified_printed: Vec<String>,
        qualified_hexproof: Vec<String>,
        canonical: HashMap<String, String>,
        daybound_template: String,
        daybound_value: String,
        nightbound_template: String,
        nightbound_value: String,
    ) -> Self {
        Self {
            known_printed: known_printed.into_iter().collect(),
            bound_names: bound_names.into_iter().collect(),
            qualified_printed: qualified_printed.into_iter().collect(),
            qualified_hexproof: qualified_hexproof.into_iter().collect(),
            canonical,
            daybound_template,
            daybound_value,
            nightbound_template,
            nightbound_value,
        }
    }

    pub fn resolve<'py>(
        &self,
        py: Python<'py>,
        host: &Bound<'py, PyAny>,
        card: &Bound<'py, PyAny>,
        record: &Bound<'py, PyAny>,
        base: &Bound<'py, PyAny>,
        program_matches_face: &Bound<'py, PyAny>,
        conditional_flash_authorship: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let annotations = card.getattr(intern!(py, "annotations"))?;
        if mapping_get(py, &annotations, intern!(py, "copy_overrides"))?.is_some()
            || card.getattr(intern!(py, "is_token"))?.is_truthy()?
        {
            return default_base_keywords(py, base);
        }
        let object_kind = card.getattr(intern!(py, "object_kind"))?;
        if let Ok(kind_str) = object_kind.cast_exact::<PyString>() {
            let kind = kind_str.to_str()?;
            if kind == "card_copy" || kind == "spell_copy" {
                return default_base_keywords(py, base);
            }
        } else if object_kind.eq(intern!(py, "card_copy"))?
            || object_kind.eq(intern!(py, "spell_copy"))?
        {
            return default_base_keywords(py, base);
        }
        if record.is_none() {
            return default_base_keywords(py, base);
        }

        let (record_has_faces, faces) = has_faces(py, record)?;
        if record_has_faces {
            let zone = card.getattr(intern!(py, "zone"))?;
            let in_play_or_stack = if let Ok(z) = zone.cast_exact::<PyString>() {
                let zs = z.to_str()?;
                zs == "stack" || zs == "battlefield"
            } else {
                zone.eq(intern!(py, "stack"))? || zone.eq(intern!(py, "battlefield"))?
            };
            if !in_play_or_stack {
                let prospective =
                    mapping_get(py, &annotations, intern!(py, "prospective_cast_face"))?;
                let has_prospective = match prospective {
                    Some(v) => v.is_truthy()?,
                    None => false,
                };
                if !has_prospective {
                    let in_public_zone = if let Ok(z) = zone.cast_exact::<PyString>() {
                        let zs = z.to_str()?;
                        zs == "graveyard" || zs == "exile" || zs == "command"
                    } else {
                        zone.eq(intern!(py, "graveyard"))?
                            || zone.eq(intern!(py, "exile"))?
                            || zone.eq(intern!(py, "command"))?
                    };
                    if !in_public_zone {
                        return default_base_keywords(py, base);
                    }
                    let layout = record.getattr(intern!(py, "layout"))?;
                    let is_dfc = if let Ok(l) = layout.cast_exact::<PyString>() {
                        let ls = l.to_str()?;
                        ls == "transform" || ls == "modal_dfc"
                    } else {
                        layout.eq(intern!(py, "transform"))?
                            || layout.eq(intern!(py, "modal_dfc"))?
                    };
                    if !is_dfc {
                        return default_base_keywords(py, base);
                    }
                    let base_name = mapping_get(py, base, intern!(py, "name"))?;
                    let front_face = faces.get_item(0)?;
                    let front_name = mapping_get(py, &front_face, intern!(py, "name"))?;
                    let matches_front = match (base_name, front_name) {
                        (Some(a), Some(b)) => a.eq(b)?,
                        (None, None) => true,
                        _ => false,
                    };
                    if !matches_front {
                        return default_base_keywords(py, base);
                    }
                }
            }
        }

        let oracle_id = record.getattr(intern!(py, "oracle_id"))?;
        let programs_obj = host
            .getattr(intern!(py, "semantics"))?
            .call_method1(intern!(py, "programs_for_oracle"), (oracle_id,))?;
        let programs: Vec<Bound<'py, PyAny>> =
            if let Ok(tuple) = programs_obj.cast_exact::<PyTuple>() {
                tuple.iter().collect()
            } else if let Ok(list) = programs_obj.cast_exact::<PyList>() {
                list.iter().collect()
            } else {
                programs_obj.try_iter()?.collect::<PyResult<_>>()?
            };

        let base_items = base_keywords_items(py, base)?;
        let base_folded: Vec<String> = base_items
            .iter()
            .map(|item| casefold_string(py, item))
            .collect::<PyResult<_>>()?;
        let check_bound =
            record_has_faces && base_folded.iter().any(|k| self.bound_names.contains(k));

        let mut current: HashSet<String> = HashSet::new();
        let trusted_fn = intern!(py, "semantic_program_is_current_trusted");
        let prov_attr = intern!(py, "provenance");
        let tpl_key = intern!(py, "template_id");
        let cov_attr = intern!(py, "coverage");

        for program in &programs {
            let provenance = program.getattr(prov_attr)?;
            let template_id = if let Ok(dict) = provenance.cast_exact::<PyDict>() {
                dict.get_item(tpl_key)?
            } else {
                mapping_get(py, &provenance, tpl_key)?
            };
            let Some(tpl) = template_id else {
                continue;
            };
            let (is_printed_kw, bound_mode) = if let Ok(tpl_s) = tpl.cast_exact::<PyString>() {
                let s = tpl_s.to_str()?;
                if s == "printed-keyword-list-v1" {
                    (true, None)
                } else if check_bound && s == self.daybound_template {
                    (false, Some(&self.daybound_value))
                } else if check_bound && s == self.nightbound_template {
                    (false, Some(&self.nightbound_value))
                } else {
                    continue;
                }
            } else if tpl.eq(intern!(py, "printed-keyword-list-v1"))? {
                (true, None)
            } else if check_bound && tpl.eq(self.daybound_template.as_str())? {
                (false, Some(&self.daybound_value))
            } else if check_bound && tpl.eq(self.nightbound_template.as_str())? {
                (false, Some(&self.nightbound_value))
            } else {
                continue;
            };

            let matched = program_matches_face
                .call1((record, program, card))?
                .is_truthy()?;
            if !matched {
                continue;
            }
            let trusted = host.call_method1(trusted_fn, (program,))?.is_truthy()?;
            if !trusted {
                continue;
            }
            if is_printed_kw {
                let coverage = program.getattr(cov_attr)?;
                if let Ok(tuple) = coverage.cast_exact::<PyTuple>() {
                    for value in tuple.iter() {
                        let kw = casefold_string(py, &value)?;
                        if self.known_printed.contains(&kw) {
                            current.insert(kw);
                        }
                    }
                } else if let Ok(list) = coverage.cast_exact::<PyList>() {
                    for value in list.iter() {
                        let kw = casefold_string(py, &value)?;
                        if self.known_printed.contains(&kw) {
                            current.insert(kw);
                        }
                    }
                } else {
                    for value in coverage.try_iter()? {
                        let kw = casefold_string(py, &value?)?;
                        if self.known_printed.contains(&kw) {
                            current.insert(kw);
                        }
                    }
                }
            } else if let Some(mode_val) = bound_mode {
                current.insert(mode_val.clone());
            }
        }

        let mut qualified: BTreeSet<String> = BTreeSet::new();
        let mut has_qualified_hexproof = false;
        for kw in &current {
            if self.qualified_printed.contains(kw) {
                qualified.insert(kw.clone());
                if self.qualified_hexproof.contains(kw) {
                    has_qualified_hexproof = true;
                }
            }
        }

        let mut result: Vec<Bound<'py, PyAny>> =
            Vec::with_capacity(base_items.len() + qualified.len());
        let mut result_folded: Vec<String> = Vec::with_capacity(base_items.len() + qualified.len());
        if record_has_faces {
            for (item, folded) in base_items.into_iter().zip(base_folded.into_iter()) {
                if current.contains(&folded)
                    || (!self.known_printed.contains(&folded)
                        && !self.bound_names.contains(&folded))
                {
                    result.push(item);
                    result_folded.push(folded);
                }
            }
        } else {
            result = base_items;
            result_folded = base_folded;
        }

        let mut present: HashSet<String> = result_folded.iter().cloned().collect();
        let has_plain_hexproof = current.contains("hexproof");

        if record_has_faces {
            let mut missing: Vec<&String> = current
                .iter()
                .filter(|kw| {
                    !present.contains(*kw)
                        && kw.as_str() != "protection"
                        && !(has_qualified_hexproof
                            && !has_plain_hexproof
                            && kw.as_str() == "hexproof")
                })
                .collect();
            missing.sort_unstable();
            for kw in missing {
                if let Some(canon) = self.canonical.get(kw) {
                    result.push(PyString::new(py, canon).into_any());
                    result_folded.push(kw.clone());
                    present.insert(kw.clone());
                }
            }
        }

        if has_qualified_hexproof && !has_plain_hexproof {
            let mut kept_items = Vec::with_capacity(result.len());
            let mut kept_folded = Vec::with_capacity(result_folded.len());
            for (item, folded) in result.into_iter().zip(result_folded.into_iter()) {
                if folded != "hexproof" && folded != "hexproof from" {
                    kept_items.push(item);
                    kept_folded.push(folded);
                }
            }
            result = kept_items;
            result_folded = kept_folded;
        }

        if present.contains("flash") {
            let pair = conditional_flash_authorship.call1((host, card))?;
            let seq = pair.cast::<PySequence>()?;
            let conditional = seq.get_item(0)?.is_truthy()?;
            let printed = seq.get_item(1)?.is_truthy()?;
            if conditional && !printed {
                let mut kept_items = Vec::with_capacity(result.len());
                for (item, folded) in result.into_iter().zip(result_folded.into_iter()) {
                    if folded != "flash" {
                        kept_items.push(item);
                    }
                }
                result = kept_items;
            }
        }

        for kw in qualified {
            if !present.contains(&kw) {
                let titled = PyString::new(py, &kw).call_method0(intern!(py, "title"))?;
                result.push(titled);
            }
        }

        Ok(PyList::new(py, result)?.into_any())
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<PrintedFaceKeywordTables>()?;
    module.add("CURRENT_FACE_KEYWORDS_ABI", 1)?;
    Ok(())
}
