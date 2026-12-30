//! Continuation admission, restoration, and live-action continuity modules for
//! the 212 additional field IDs under `private/gemini-native-1230` (`next/`).
//!
//! Shared coordinator module owned by the integration writer. All 13 team
//! submodules (`read.rs`, `apply.rs`, `tests.rs`) reuse `admission/mod.rs`
//! codecs and existing `rules-runtime` / `VerifiedCheckpoint` / `CheckpointDraft`
//! types — no second runtime, independent version registry, shadow `State`,
//! Python callback, card-name dispatch, or silent fallback.

pub(crate) mod opening {
    pub(crate) mod read;
    pub(crate) mod apply;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod turns {
    pub(crate) mod read;
    pub(crate) mod apply;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod priority {
    pub(crate) mod read;
    pub(crate) mod apply;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod players {
    pub(crate) mod read;
    pub(crate) mod apply;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod stack {
    pub(crate) mod read;
    pub(crate) mod apply;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod decisions {
    pub(crate) mod read;
    pub(crate) mod apply;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod triggers {
    pub(crate) mod read;
    pub(crate) mod apply;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod battlefield {
    pub(crate) mod read;
    pub(crate) mod apply;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod conditions {
    pub(crate) mod read;
    pub(crate) mod apply;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod attack {
    pub(crate) mod read;
    pub(crate) mod apply;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod combat_damage {
    pub(crate) mod read;
    pub(crate) mod apply;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod history {
    pub(crate) mod read;
    pub(crate) mod apply;
    #[cfg(test)]
    mod tests;
}

pub(crate) mod yield_policy {
    pub(crate) mod read;
    pub(crate) mod apply;
    #[cfg(test)]
    mod tests;
}
