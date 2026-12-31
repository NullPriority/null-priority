//! Reachability over an already-validated immutable capability registry.

use std::collections::{BTreeSet, HashMap, HashSet};

#[cfg(feature = "python")]
use std::{
    fs,
    io::{ErrorKind, Read},
    path::{Path, PathBuf},
    sync::Mutex,
    thread,
};

pub type CapabilityRow = (String, String, Vec<String>, Vec<String>, Vec<String>);

struct Node {
    status: String,
    profiles: Vec<String>,
    blockers: Vec<String>,
    dependencies: Vec<String>,
}

#[cfg_attr(feature = "python", pyo3::pyclass(frozen))]
pub struct CapabilityGraph {
    nodes: HashMap<String, Node>,
}

impl CapabilityGraph {
    pub fn prepare(rows: Vec<CapabilityRow>) -> Self {
        let nodes = rows
            .into_iter()
            .map(|(id, status, profiles, blockers, dependencies)| {
                (
                    id,
                    Node {
                        status,
                        profiles,
                        blockers,
                        dependencies,
                    },
                )
            })
            .collect();
        Self { nodes }
    }

    pub fn closure_members(
        &self,
        requested: &[String],
        profile: &str,
    ) -> (Vec<String>, Vec<String>) {
        let mut reachable = BTreeSet::new();
        let mut blockers = BTreeSet::new();
        let mut seen = HashSet::new();
        let mut pending: Vec<_> = requested.iter().map(String::as_str).collect();
        while let Some(id) = pending.pop() {
            if !seen.insert(id) {
                continue;
            }
            let Some(node) = self.nodes.get(id) else {
                blockers.insert(format!("missing:{id}"));
                continue;
            };
            reachable.insert(id);
            if !node.profiles.iter().any(|allowed| allowed == profile) {
                blockers.insert(format!("profile:{id}:{profile}"));
            }
            if node.status != "trusted" {
                blockers.insert(format!("status:{id}:{}", node.status));
            }
            blockers.extend(
                node.blockers
                    .iter()
                    .map(|reason| format!("blocker:{id}:{reason}")),
            );
            pending.extend(node.dependencies.iter().map(String::as_str));
        }
        (
            reachable.into_iter().map(str::to_owned).collect(),
            blockers.into_iter().collect(),
        )
    }
}

/// An exact observation of all paths consulted by one successful registry validation.
#[cfg(feature = "python")]
#[pyo3::pyclass(frozen)]
pub struct CapabilitySourceManifest {
    observations: Vec<SourceObservation>,
}

#[cfg(feature = "python")]
enum SourceObservation {
    Directory(PathBuf, bool),
    File(PathBuf, bool),
    Source(PathBuf, Vec<u8>),
}

#[cfg(feature = "python")]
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

#[cfg(feature = "python")]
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

#[cfg(feature = "python")]
#[pyo3::pymethods]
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

    fn matches(&self, py: pyo3::Python<'_>) -> bool {
        py.detach(|| check_source_observations(&self.observations, SourceObservation::matches))
    }
}

#[cfg(feature = "python")]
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

#[cfg(feature = "python")]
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

#[cfg(feature = "python")]
fn observed_kind_matches(
    path: &std::path::Path,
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

#[cfg(feature = "python")]
#[pyo3::pymethods]
impl CapabilityGraph {
    #[new]
    fn new(rows: Vec<CapabilityRow>) -> Self {
        Self::prepare(rows)
    }

    fn resolve(&self, requested: Vec<String>, profile: &str) -> (Vec<String>, Vec<String>) {
        self.closure_members(&requested, profile)
    }
}
