//! Prepare the immutable match catalog before admitting a native executor.

use crate::runtime_error;
use null_priority_game_api::{ActivationSourceIndex, GameRecordDirectory, PreparedCardPrograms};
use pyo3::prelude::*;
use std::path::PathBuf;

#[pyclass]
pub(crate) struct PreparedLobbyRules {
    record: GameRecordDirectory,
    catalog: PreparedCardPrograms,
}

#[pyclass]
pub(crate) struct PreparedActivationSources {
    index: ActivationSourceIndex,
}

#[pymethods]
impl PreparedActivationSources {
    fn identity(&self) -> (u64, &str) {
        (self.index.revision(), self.index.state_hash())
    }

    fn candidates(
        &self,
        py: Python<'_>,
        seats: Vec<String>,
    ) -> Vec<Option<(Vec<String>, Vec<String>)>> {
        py.detach(|| {
            seats
                .iter()
                .map(|seat| {
                    self.index.for_seat(seat).map(|sources| {
                        (
                            sources.controlled_or_owned.clone(),
                            sources.other_controllers.clone(),
                        )
                    })
                })
                .collect()
        })
    }
}

#[pymethods]
impl PreparedLobbyRules {
    #[new]
    fn new(py: Python<'_>, root: PathBuf, game_id: String) -> PyResult<Self> {
        py.detach(move || {
            let record = GameRecordDirectory::open(&root, &game_id).map_err(runtime_error)?;
            let catalog = PreparedCardPrograms::open(&record).map_err(runtime_error)?;
            Ok(Self { record, catalog })
        })
    }

    fn identity(&self) -> (&str, usize, usize) {
        (
            self.catalog.fingerprint(),
            self.catalog.card_count(),
            self.catalog.ability_count(),
        )
    }

    fn card_fingerprints(&self, py: Python<'_>, oracles: Vec<String>) -> Vec<Option<String>> {
        py.detach(|| {
            oracles
                .iter()
                .map(|oracle| self.catalog.card_fingerprint(oracle).map(str::to_owned))
                .collect()
        })
    }

    fn activation_sources(&self, py: Python<'_>) -> PyResult<PreparedActivationSources> {
        py.detach(|| {
            let index =
                ActivationSourceIndex::read(&self.record, &self.catalog).map_err(runtime_error)?;
            Ok(PreparedActivationSources { index })
        })
    }

    /// Return only plain fixed mana leaves `(color, amount)` with no retention
    /// or spend restrictions. Non-fixed CR 107.4 mana effects (hybrid, 2-brid,
    /// Phyrexian, snow, variable, or restricted) yield `None` from
    /// `PreparedEffect::fixed_mana()` and are omitted rather than flattened.
    fn fixed_mana_leaves(
        &self,
        py: Python<'_>,
        keys: Vec<String>,
    ) -> Vec<Option<Vec<(char, u64)>>> {
        py.detach(|| {
            keys.iter()
                .map(|key| {
                    self.catalog.ability(key).map(|ability| {
                        ability
                            .effects()
                            .iter()
                            .filter_map(|effect| effect.fixed_mana())
                            .map(|mana| (mana.color, mana.amount))
                            .collect()
                    })
                })
                .collect()
        })
    }

    fn query_windows(
        &self,
        py: Python<'_>,
        windows: Vec<(String, String, String)>,
    ) -> Vec<Vec<(String, Vec<String>)>> {
        py.detach(|| {
            windows
                .iter()
                .map(|(oracle, zone, event)| {
                    self.catalog
                        .abilities_in_window(oracle, zone, event)
                        .map(|ability| {
                            let operations = ability
                                .effects()
                                .iter()
                                .map(|effect| effect.operation().to_owned())
                                .collect();
                            (ability.key().to_owned(), operations)
                        })
                        .collect()
                })
                .collect()
        })
    }
}
