//! Versioned native random streams. Historical CPython stream archives are separate.

use std::collections::BTreeMap;

use ring::digest::{Context, SHA256};
use serde::{Deserialize, Serialize};

use crate::core::{ObjectId, StateError, StockImportOrigin};

pub mod stock_library_shuffle;
pub mod stock_opening;

pub use stock_library_shuffle::{StockLibraryShuffle, StockShuffleEvidence};
pub use stock_opening::{
    StockLibraryOccurrence, StockOpeningLineage, StockOpeningProof, StockOpeningSeat,
    StockSearchShuffle,
};

const NATIVE_RNG_VERSION: u32 = 1;
const STEP: u64 = 0x9e37_79b9_7f4a_7c15;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RngState {
    pub version: u32,
    pub seed: u64,
    pub position: u64,
    pub streams: BTreeMap<String, u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub stock_opening: Option<StockOpeningLineage>,
}

impl RngState {
    pub fn new(seed: u64) -> Self {
        Self {
            version: NATIVE_RNG_VERSION,
            seed,
            position: 0,
            streams: BTreeMap::new(),
            stock_opening: None,
        }
    }

    pub fn seed(&self) -> u64 {
        self.seed
    }

    pub fn position(&self, stream: Option<&str>) -> u64 {
        stream.map_or(self.position, |name| {
            self.streams.get(name).copied().unwrap_or(0)
        })
    }

    pub fn stock_opening(&self) -> Option<&StockOpeningLineage> {
        self.stock_opening.as_ref()
    }

    pub fn validate(&self) -> Result<(), StateError> {
        if self.stock_opening.is_some() && (self.position != 0 || !self.streams.is_empty()) {
            return Err(StateError::InvalidSnapshot(
                "stock replay used an unverified native stream",
            ));
        }
        if self.version != NATIVE_RNG_VERSION {
            return Err(StateError::Unsupported("native random stream version"));
        }
        if self
            .streams
            .keys()
            .any(|stream| stream.is_empty() || stream.trim() != stream)
        {
            return Err(StateError::InvalidSnapshot("invalid named random stream"));
        }
        Ok(())
    }

    pub fn install_stock_opening(
        &mut self,
        origin: StockImportOrigin,
        proof: StockOpeningProof,
    ) -> Result<(), StateError> {
        origin.validate()?;
        if origin.origin_revision() != 0 || self != &Self::new(self.seed) {
            return Err(StateError::InvalidSetup(
                "stock opening must start before the initial deal",
            ));
        }
        self.stock_opening = Some(StockOpeningLineage { origin, proof });
        Ok(())
    }

    pub fn has_stock_opening(&self) -> bool {
        self.stock_opening.is_some()
    }

    pub fn same_stock_opening(&self, anchor: &Self) -> bool {
        self.seed == anchor.seed && self.stock_opening == anchor.stock_opening
    }

    pub fn reference_alias(&self, game_id: &str, timestamp: u64) -> String {
        self.alias_in_namespace(b"null-priority/object-alias/v1", game_id, timestamp)
    }

    pub fn imported_reference_alias(&self, game_id: &str, ordinal: ObjectId) -> String {
        self.alias_in_namespace(
            b"null-priority/imported-object-alias/v1",
            game_id,
            ordinal.0,
        )
    }

    fn alias_in_namespace(&self, namespace: &[u8], game_id: &str, ordinal: u64) -> String {
        let mut hash = Context::new(&SHA256);
        hash.update(namespace);
        hash.update(&self.seed.to_le_bytes());
        hash.update(&ordinal.to_le_bytes());
        hash.update(game_id.as_bytes());
        let digest = hash.finish();
        let mut alias = String::from("o_");
        for byte in &digest.as_ref()[..16] {
            use std::fmt::Write;
            write!(&mut alias, "{byte:02x}").expect("writing to a string is infallible");
        }
        alias
    }

    pub fn next(&mut self, stream: Option<&str>) -> Result<u64, StateError> {
        let (position, seed) = if let Some(stream) = stream {
            if stream.is_empty() || stream.trim() != stream {
                return Err(StateError::InvalidMutation(
                    "expected a nonempty random stream name",
                ));
            }
            let salt = stream
                .as_bytes()
                .iter()
                .fold(0xcbf2_9ce4_8422_2325u64, |hash, byte| {
                    (hash ^ u64::from(*byte)).wrapping_mul(0x0000_0100_0000_01b3)
                });
            (
                self.streams.entry(stream.to_owned()).or_default(),
                self.seed ^ salt,
            )
        } else {
            (&mut self.position, self.seed)
        };
        *position = position
            .checked_add(1)
            .ok_or(StateError::Limit("random stream position"))?;
        let value = seed.wrapping_add(position.wrapping_mul(STEP));
        let value = (value ^ (value >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        let value = (value ^ (value >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        Ok(value ^ (value >> 31))
    }

    pub fn below(&mut self, stream: Option<&str>, upper: u64) -> Result<u64, StateError> {
        if upper == 0 {
            return Err(StateError::InvalidMutation("empty random selection"));
        }
        let cutoff = upper.wrapping_neg() % upper;
        loop {
            let value = self.next(stream)?;
            if value >= cutoff {
                return Ok(value % upper);
            }
        }
    }

    pub fn first_random_draw_for_stream(
        &self,
        stream: &str,
        upper: u64,
    ) -> Result<(u64, u64), StateError> {
        if self.has_stock_opening() {
            return Err(StateError::Unsupported(
                "unverified random consumer in stock opening replay",
            ));
        }
        let mut replay = self.clone();
        replay.streams.remove(stream);
        let value = replay.below(Some(stream), upper)?;
        Ok((value, replay.streams.get(stream).copied().unwrap_or(0)))
    }
}
