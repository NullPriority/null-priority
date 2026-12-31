//! Commander deck review against a single, already resolved catalog snapshot.
#![allow(unsafe_code)] // Audited Phase 5.1 FFI boundary inside np-python; keep np-rules-native safe.
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyList, PyString, PyTuple};

fn quantity(slot: &Bound<'_, PyTuple>) -> Option<u64> {
    slot.get_item(2)
        .ok()?
        .cast_exact::<PyInt>()
        .ok()?
        .extract()
        .ok()
}

/// A complete positive result requires an ordinary starting deck, a one-to-one
/// match with the physically checked slots, and explicit catalog permission.
/// Any other shape goes back to the full Commander diagnostics, including
/// special construction, companion bans and time-dependent preview rulings.
#[pyfunction]
pub fn commander_inventory_legal(
    submitted: &Bound<'_, PyList>,
    physical: &Bound<'_, PyTuple>,
    records: &Bound<'_, PyDict>,
) -> Option<bool> {
    if submitted.is_empty() || submitted.len() != physical.len() {
        return None;
    }
    for (slot, resolved) in submitted.iter().zip(physical.iter()) {
        let slot = slot.cast_exact::<PyTuple>().ok()?;
        let resolved = resolved.cast_exact::<PyTuple>().ok()?;
        if slot.len() != 4 || resolved.len() != 3 {
            return None;
        }
        let copies = quantity(slot)?;
        if copies == 0 || copies != quantity(resolved)? {
            return None;
        }
        let board = slot.get_item(0).ok()?;
        let board = board.cast_exact::<PyString>().ok()?.to_str().ok()?;
        let name = slot.get_item(1).ok()?;
        let name = name.cast_exact::<PyString>().ok()?.to_str().ok()?;
        if !matches!(board, "commander" | "mainboard")
            || !slot
                .get_item(3)
                .ok()?
                .cast_exact::<PyTuple>()
                .ok()?
                .is_empty()
            || resolved
                .get_item(0)
                .ok()?
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()?
                != board
            || resolved
                .get_item(1)
                .ok()?
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()?
                != name
        {
            return None;
        }
        let record = records.get_item(name).ok()??;
        let statuses = record.getattr("legalities").ok()?;
        let status = statuses
            .cast_exact::<PyDict>()
            .ok()?
            .get_item("commander")
            .ok()??;
        if status.cast_exact::<PyString>().ok()?.to_str().ok()? != "legal" {
            return Some(false);
        }
    }
    Some(true)
}

#[cfg(windows)]
mod windows {
    use std::{os::windows::ffi::OsStrExt, path::PathBuf};

    #[repr(C)]
    #[derive(Default)]
    struct AttributeData {
        attributes: u32,
        creation_time: [u32; 2],
        last_access_time: [u32; 2],
        last_write_time: [u32; 2],
        size_high: u32,
        size_low: u32,
    }

    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn GetFileAttributesExW(path: *const u16, level: u32, data: *mut AttributeData) -> i32;
    }

    pub(super) fn matches((path, modified, size): &(PathBuf, i128, u64)) -> bool {
        const REPARSE_POINT: u32 = 0x400;
        const TICKS_TO_UNIX_EPOCH: i128 = 116_444_736_000_000_000;
        let mut wide: Vec<u16> = path.as_os_str().encode_wide().collect();
        if wide.contains(&0) {
            return false;
        }
        wide.push(0);
        let mut data = AttributeData::default();
        // SAFETY: the path remains NUL-terminated and live for this call. Level 0
        // writes one WIN32_FILE_ATTRIBUTE_DATA into its repr(C) equivalent.
        if unsafe { GetFileAttributesExW(wide.as_ptr(), 0, &mut data) } == 0
            || data.attributes & REPARSE_POINT != 0
        {
            return false;
        }
        let [low, high] = data.last_write_time;
        let ticks = (i128::from(high) << 32) | i128::from(low);
        let bytes = (u64::from(data.size_high) << 32) | u64::from(data.size_low);
        bytes == *size && (ticks - TICKS_TO_UNIX_EPOCH) * 100 == *modified
    }
}

/// Check each discovery file independently. No directory timestamp substitutes
/// for an individual stat, and the separate capability proof still reads bytes.
#[cfg(windows)]
#[pyfunction]
pub fn face_source_stamps_match(py: Python<'_>, stamps: &Bound<'_, PyAny>) -> Option<bool> {
    let stamps: Vec<(std::path::PathBuf, i128, u64)> = stamps.extract().ok()?;
    Some(
        py.detach(|| {
            crate::capability_closure_py::check_source_observations(&stamps, windows::matches)
        }),
    )
}
