//! PyO3 bindings and filesystem source manifest checks for `_np_rules_native::capability_closure`.

use _np_rules_native::capability_closure::{self, CapabilityRow};
use pyo3::prelude::*;
use std::{
    collections::HashSet,
    fs,
    io::{ErrorKind, Read},
    path::{Path, PathBuf},
    sync::Mutex,
    thread,
};

#[pyclass(name = "CapabilityGraph", frozen, module = "_np_rules_native")]
pub struct CapabilityGraph(capability_closure::CapabilityGraph);

#[pymethods]
impl CapabilityGraph {
    #[new]
    fn new(rows: Vec<CapabilityRow>) -> Self {
        Self(capability_closure::CapabilityGraph::prepare(rows))
    }

    fn resolve(&self, requested: Vec<String>, profile: &str) -> (Vec<String>, Vec<String>) {
        self.0.closure_members(&requested, profile)
    }
}

/// An exact observation of all paths consulted by one successful registry validation.
#[pyclass(frozen, module = "_np_rules_native")]
pub struct CapabilitySourceManifest {
    observations: Vec<SourceObservation>,
}

enum SourceObservation {
    Directory(PathBuf, bool),
    File(PathBuf, bool),
    Source(PathBuf, Vec<u8>),
}

impl SourceObservation {
    fn matches(&self) -> bool {
        match self {
            Self::Directory(path, expected) => {
                observed_kind_matches(path, *expected, fs::Metadata::is_dir)
            }
            Self::File(path, expected) => {
                observed_kind_matches(path, *expected, fs::Metadata::is_file)
            }
            Self::Source(path, expected) => exact_source_matches(path, expected),
        }
    }
}

fn exact_source_matches(path: &Path, expected: &[u8]) -> bool {
    // Preserve the path-kind proof before opening the file. Read all the bytes
    // even when timestamps and sizes agree with the original observation.
    if !fs::metadata(path).is_ok_and(|meta| meta.is_file() && meta.len() == expected.len() as u64) {
        return false;
    }
    let Ok(mut file) = fs::File::open(path) else {
        return false;
    };
    let mut buffer = [0_u8; 8192];
    for chunk in expected.chunks(buffer.len()) {
        let read = &mut buffer[..chunk.len()];
        if file.read_exact(read).is_err() || read != chunk {
            return false;
        }
    }
    let mut trailing = [0_u8];
    loop {
        match file.read(&mut trailing) {
            Ok(count) => return count == 0,
            Err(error) if error.kind() == ErrorKind::Interrupted => (),
            Err(_) => return false,
        }
    }
}

#[pymethods]
impl CapabilitySourceManifest {
    #[new]
    fn new(
        directories: Vec<(PathBuf, bool)>,
        files: Vec<(PathBuf, bool)>,
        sources: Vec<(PathBuf, Vec<u8>)>,
    ) -> Self {
        let source_paths: HashSet<_> = sources.iter().map(|(path, _)| path).collect();
        let mut observations = Vec::with_capacity(directories.len() + files.len() + sources.len());
        observations.extend(
            directories
                .into_iter()
                .map(|(path, present)| SourceObservation::Directory(path, present)),
        );
        observations.extend(files.into_iter().filter_map(|(path, present)| {
            // Positive observations of files checked by exact_source_matches
            // already follow the same path and test for a regular file.
            (!present || !source_paths.contains(&path))
                .then_some(SourceObservation::File(path, present))
        }));
        observations.extend(
            sources
                .into_iter()
                .map(|(path, data)| SourceObservation::Source(path, data)),
        );
        Self { observations }
    }

    fn matches(&self, py: Python<'_>) -> bool {
        py.detach(|| check_source_observations(&self.observations, SourceObservation::matches))
    }
}

pub(crate) fn check_source_observations<T: Sync>(
    observations: &[T],
    matches: impl Fn(&T) -> bool + Sync,
) -> bool {
    // Bound extra I/O workers across simultaneous capability and deck reviews.
    static SCAN_WORKERS: Mutex<()> = Mutex::new(());
    let parallel_scan = SCAN_WORKERS.try_lock();
    let workers = if parallel_scan.is_ok() {
        thread::available_parallelism().map_or(1, |count| count.get().min(4))
    } else {
        1
    };
    all_observations_match(observations, workers, matches)
}

fn all_observations_match<T: Sync>(
    observations: &[T],
    workers: usize,
    matches: impl Fn(&T) -> bool + Sync,
) -> bool {
    if workers <= 1 || observations.len() < 128 {
        return observations.iter().all(matches);
    }
    thread::scope(|scope| {
        // Spread directory probes and full content reads between all lanes.
        let scan = |lane| observations[lane..].iter().step_by(workers).all(&matches);
        let mut valid = true;
        let mut readers = Vec::with_capacity(workers - 1);
        for lane in 1..workers {
            match thread::Builder::new().spawn_scoped(scope, move || scan(lane)) {
                Ok(reader) => readers.push(reader),
                Err(_) => valid &= scan(lane),
            }
        }
        valid &= scan(0);
        for reader in readers {
            valid &= reader.join().unwrap_or(false);
        }
        valid
    })
}

fn observed_kind_matches(
    path: &Path,
    expected: bool,
    is_kind: impl FnOnce(&fs::Metadata) -> bool,
) -> bool {
    match fs::metadata(path) {
        Ok(metadata) => is_kind(&metadata) == expected,
        Err(error) => {
            !expected && matches!(error.kind(), ErrorKind::NotFound | ErrorKind::NotADirectory)
        }
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("CAPABILITY_CLOSURE_ABI", 1)?;
    module.add_class::<CapabilityGraph>()?;
    module.add_class::<CapabilitySourceManifest>()?;
    Ok(())
}
