//! CPython 3.12 compatibility for an admitted stock record's library permutations.
//!
//! This operates on a checked ordered library. The existing native RNG
//! retains the default route for native records and all unrelated streams.

use ring::digest::{SHA512, digest};
use std::collections::BTreeSet;

use super::StateError;

const WORDS: usize = 624;
const OFFSET: usize = 397;
const UPPER: u32 = 0x8000_0000;
const LOWER: u32 = 0x7fff_ffff;

/// Stock setup and committed library shuffles use distinct seed namespaces.
#[derive(Clone, Copy, Debug)]
pub(super) enum StockLibraryShuffle {
    Initial,
    Library { occurrence: u64 },
}

/// The caller has already authenticated these historical values and mapped
/// the current recorded occurrences to native identities. The helper checks
/// the ordering and chance result before the caller changes game state.
pub(super) struct StockShuffleEvidence<'a, T> {
    pub(super) before: &'a [T],
    pub(super) after_ordinals: &'a [u32],
}

impl StockLibraryShuffle {
    /// `seat` is the verified historical key, independent of a display name.
    pub(super) fn checked_permutation<T: Copy + Ord>(
        self,
        live_order: &[T],
        seed: u64,
        seat: &str,
        evidence: StockShuffleEvidence<'_, T>,
    ) -> Result<Vec<u32>, StateError> {
        if live_order != evidence.before
            || live_order.iter().copied().collect::<BTreeSet<_>>().len() != live_order.len()
        {
            return Err(StateError::InvalidSnapshot(
                "stock shuffle member order differs",
            ));
        }
        if seat.is_empty() || seat.trim() != seat {
            return Err(StateError::InvalidSnapshot("invalid stock RNG seat key"));
        }
        let stream = match self {
            Self::Initial => format!("{seed}|{seat}|initial"),
            Self::Library { occurrence: 0 } => {
                return Err(StateError::InvalidSnapshot(
                    "invalid stock shuffle occurrence",
                ));
            }
            Self::Library { occurrence } => format!("{seed}|{seat}|shuffle|{occurrence}"),
        };
        let count = u32::try_from(live_order.len())
            .map_err(|_| StateError::Limit("stock shuffle library"))?;
        let ordinals = stock_permutation(count, stream.as_bytes());
        if ordinals.as_slice() != evidence.after_ordinals {
            return Err(StateError::InvalidSnapshot(
                "stock shuffle permutation differs",
            ));
        }
        Ok(ordinals)
    }
}

fn stock_permutation(count: u32, stream: &[u8]) -> Vec<u32> {
    let mut ordinals = (0..count).collect::<Vec<_>>();
    let mut rng = PythonMt19937::for_string_seed(stream);
    for index in (1..count).rev() {
        let chosen = rng.below(index + 1);
        ordinals.swap(index as usize, chosen as usize);
    }
    ordinals
}

struct PythonMt19937 {
    words: [u32; WORDS],
    position: usize,
}

impl PythonMt19937 {
    fn for_string_seed(seed: &[u8]) -> Self {
        // Random.seed(version=2) creates a positive integer from the UTF-8
        // bytes and their SHA-512 suffix. Its C owner seeds from low words first.
        let suffix = digest(&SHA512, seed);
        let material = [seed, suffix.as_ref()].concat();
        let key: Vec<u32> = material
            .rchunks(4)
            .map(|bytes| {
                let mut word = [0; 4];
                word[4 - bytes.len()..].copy_from_slice(bytes);
                u32::from_be_bytes(word)
            })
            .collect();
        Self::from_key_words(&key)
    }

    fn from_key_words(key: &[u32]) -> Self {
        let mut words = [0u32; WORDS];
        words[0] = 19_650_218;
        for index in 1..WORDS {
            words[index] = seed_term(words[index - 1], 1_812_433_253).wrapping_add(index as u32);
        }

        let mut index = 1;
        for ordinal in 0..WORDS.max(key.len()) {
            let key_index = ordinal % key.len();
            words[index] = (words[index] ^ seed_term(words[index - 1], 1_664_525))
                .wrapping_add(key[key_index])
                .wrapping_add(key_index as u32);
            index = next_seed_word(&mut words, index);
        }
        for _ in 1..WORDS {
            words[index] = (words[index] ^ seed_term(words[index - 1], 1_566_083_941))
                .wrapping_sub(index as u32);
            index = next_seed_word(&mut words, index);
        }
        words[0] = UPPER;
        Self {
            words,
            position: WORDS,
        }
    }

    fn below(&mut self, upper: u32) -> u32 {
        // CPython's _randbelow_with_getrandbits uses bit_length(upper),
        // including one extra high bit for powers of two. Rejection matters.
        let shift = upper.leading_zeros();
        loop {
            let value = self.next_word() >> shift;
            if value < upper {
                return value;
            }
        }
    }

    fn next_word(&mut self) -> u32 {
        if self.position == WORDS {
            for index in 0..WORDS {
                let adjacent =
                    (self.words[index] & UPPER) | (self.words[(index + 1) % WORDS] & LOWER);
                let parity_mask = (adjacent & 1).wrapping_neg() & 0x9908_b0df;
                self.words[index] =
                    self.words[(index + OFFSET) % WORDS] ^ (adjacent >> 1) ^ parity_mask;
            }
            self.position = 0;
        }
        let mut value = self.words[self.position];
        self.position += 1;
        value ^= value >> 11;
        value ^= (value << 7) & 0x9d2c_5680;
        value ^= (value << 15) & 0xefc6_0000;
        value ^ (value >> 18)
    }
}

fn seed_term(previous: u32, multiplier: u32) -> u32 {
    (previous ^ (previous >> 30)).wrapping_mul(multiplier)
}

fn next_seed_word(words: &mut [u32; WORDS], index: usize) -> usize {
    if index + 1 == WORDS {
        words[0] = words[WORDS - 1];
        1
    } else {
        index + 1
    }
}

#[cfg(test)]
mod tests {
    use ring::digest::{SHA256, digest};

    use super::{StockLibraryShuffle, StockShuffleEvidence, stock_permutation};

    fn seal_ordinals(ordinals: &[u32]) -> String {
        let bytes: Vec<_> = ordinals
            .iter()
            .flat_map(|ordinal| ordinal.to_le_bytes())
            .collect();
        let digest = digest(&SHA256, &bytes);
        digest
            .as_ref()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect()
    }

    fn check(stage: StockLibraryShuffle, count: u32, seat: &str, stream: &[u8], seal: &str) {
        let ordinals = stock_permutation(count, stream);
        assert_eq!(seal_ordinals(&ordinals), seal);
        let before: Vec<_> = (0..count).collect();
        let ordered = stage
            .checked_permutation(
                &before,
                6_173_001,
                seat,
                StockShuffleEvidence {
                    before: &before,
                    after_ordinals: &ordinals,
                },
            )
            .unwrap();
        assert_eq!(ordered, ordinals);
    }

    #[test]
    fn reproduces_genuine_stock_opening_and_search_streams() {
        check(
            StockLibraryShuffle::Initial,
            99,
            "A",
            b"6173001|A|initial",
            "50a75e061f6a62194aebad9aa614e889dee4cb6ac7810dd334de51569b224489",
        );
        check(
            StockLibraryShuffle::Initial,
            99,
            "B",
            b"6173001|B|initial",
            "3f3dbe81a63cea20802da42c4a6d37f812d129c46f53398bcaa29878d79cb4d4",
        );
        check(
            StockLibraryShuffle::Library { occurrence: 1 },
            90,
            "B",
            b"6173001|B|shuffle|1",
            "e06b59e6163c77ab50a8968c94c4429f586cf82dd194dd503986b9032446cb31",
        );
        check(
            StockLibraryShuffle::Library { occurrence: 2 },
            87,
            "B",
            b"6173001|B|shuffle|2",
            "53de9c21dabb87094f945e94865e9eb2712e1d5d97e44d88abe2162f9c3df9c3",
        );
        check(
            StockLibraryShuffle::Library { occurrence: 1 },
            79,
            "A",
            b"6173001|A|shuffle|1",
            "6c91f278cd5775989ad6559ad2ec5c045712fd89b1d850404bdece0d0340635c",
        );
        check(
            StockLibraryShuffle::Library { occurrence: 2 },
            77,
            "A",
            b"6173001|A|shuffle|2",
            "89605639d98cdd58cf3adb2b345064b51a2ef56f7e5b5d9455107a39c3cbaaf3",
        );
    }

    #[test]
    fn reproduces_stock_private_bottom_namespace() {
        let ordinals = stock_permutation(17, b"6173001|A|fixed-library-selection|47|S006");
        assert_eq!(
            seal_ordinals(&ordinals),
            "39705a1b2022cbd923dd23eb442c20ae6c21ac27fb3cae4c2ee14c99166ee450",
        );
    }

    #[test]
    fn rejects_unverified_members_and_tampered_permutations() {
        let cards = [10u32, 20, 30, 40];
        let stage = StockLibraryShuffle::Initial;
        let unchanged = StockShuffleEvidence {
            before: &cards,
            after_ordinals: &[0, 1, 2, 2],
        };
        assert!(
            stage
                .checked_permutation(&cards, 7, "A", unchanged)
                .is_err()
        );
        let wrong_members = StockShuffleEvidence {
            before: &[10, 30, 20, 40],
            after_ordinals: &[0, 1, 2, 3],
        };
        assert!(
            stage
                .checked_permutation(&cards, 7, "A", wrong_members)
                .is_err()
        );
        let same_card = StockShuffleEvidence {
            before: &[10, 10],
            after_ordinals: &[0, 1],
        };
        assert!(
            stage
                .checked_permutation(&[10, 10], 7, "A", same_card)
                .is_err()
        );
    }

    #[test]
    fn rejects_invalid_stock_stream_coordinates() {
        let cards = [0u32, 1];
        let evidence = || StockShuffleEvidence {
            before: &cards,
            after_ordinals: &[0, 1],
        };
        assert!(
            StockLibraryShuffle::Library { occurrence: 0 }
                .checked_permutation(&cards, 7, "A", evidence())
                .is_err()
        );
        assert!(
            StockLibraryShuffle::Initial
                .checked_permutation(&cards, 7, " A", evidence())
                .is_err()
        );
    }
}
