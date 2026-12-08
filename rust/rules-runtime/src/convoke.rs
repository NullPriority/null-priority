//! Canonical Convoke remainders; affordability still belongs to the game host.

use std::collections::BTreeMap;
use std::collections::btree_map::Entry;

pub type Mana = [u32; 7];
pub type Assignments = Vec<(Mana, Vec<u8>)>;
pub type SearchGroup = (Vec<usize>, Option<Assignments>);
pub const MANA_KEYS: [&str; 7] = ["GENERIC", "W", "U", "B", "R", "G", "C"];
const PAYMENT_POSITIONS: [usize; 6] = [1, 2, 3, 4, 5, 0];
pub const PAYMENT_SYMBOLS: [&str; 6] = [
    MANA_KEYS[PAYMENT_POSITIONS[0]],
    MANA_KEYS[PAYMENT_POSITIONS[1]],
    MANA_KEYS[PAYMENT_POSITIONS[2]],
    MANA_KEYS[PAYMENT_POSITIONS[3]],
    MANA_KEYS[PAYMENT_POSITIONS[4]],
    MANA_KEYS[PAYMENT_POSITIONS[5]],
];
const STATE_LIMIT: usize = 32_768;
const RANKS_PER_WORD: usize = 42;

pub fn remainders(base: Mana, colors: &[u8]) -> Option<Assignments> {
    if colors.len() > 128 || colors.iter().any(|mask| mask & !0b11111 != 0) {
        return None;
    }
    if colors.len() as u64 > payment_capacity(&base) {
        return Some(Vec::new());
    }
    if colors.len() <= RANKS_PER_WORD {
        assignments::<1>(base, colors)
    } else {
        assignments::<4>(base, colors)
    }
}

fn rank_slot(index: usize) -> (usize, usize) {
    (
        index / RANKS_PER_WORD,
        (RANKS_PER_WORD - 1 - index % RANKS_PER_WORD) * 3,
    )
}

fn assignments<const WORDS: usize>(base: Mana, colors: &[u8]) -> Option<Assignments> {
    let mut states = BTreeMap::from([(base, [0u128; WORDS])]);
    for (index, &mask) in colors.iter().enumerate() {
        let (word, shift) = rank_slot(index);
        let mut next = BTreeMap::new();
        for (remainder, chosen) in states {
            for (rank, &position) in PAYMENT_POSITIONS.iter().enumerate() {
                if remainder[position] == 0 || (rank < 5 && mask & (1 << rank) == 0) {
                    continue;
                }
                let mut updated = remainder;
                updated[position] -= 1;
                // Every assignment at this depth has the same length.
                // Placing earlier ranks in high bits keeps the printed
                // lexicographic tie break without cloning a heap vector.
                let mut assignment = chosen;
                assignment[word] |= (rank as u128) << shift;
                match next.entry(updated) {
                    Entry::Vacant(entry) => {
                        entry.insert(assignment);
                    }
                    Entry::Occupied(mut entry) if assignment < *entry.get() => {
                        entry.insert(assignment);
                    }
                    Entry::Occupied(_) => {}
                }
                if next.len() > STATE_LIMIT {
                    return None;
                }
            }
        }
        states = next;
        if states.is_empty() {
            break;
        }
    }
    Some(
        states
            .into_iter()
            .map(|(remainder, ranks)| {
                let chosen = (0..colors.len())
                    .map(|index| {
                        let (word, shift) = rank_slot(index);
                        ((ranks[word] >> shift) & 7) as u8
                    })
                    .collect();
                (remainder, chosen)
            })
            .collect(),
    )
}

fn payment_capacity(base: &Mana) -> u64 {
    PAYMENT_POSITIONS
        .iter()
        .map(|&position| u64::from(base[position]))
        .sum()
}

#[cfg_attr(feature = "python", pyo3::pyclass)]
pub struct ConvokeSearch {
    base: Mana,
    sources: Vec<(usize, u8)>,
    maximum: usize,
    next: Option<Vec<usize>>,
}

impl ConvokeSearch {
    pub fn prepare(base: Mana, colors: Vec<u8>) -> Option<Self> {
        if colors.len() > 128 || colors.iter().any(|mask| mask & !0b11111 != 0) {
            return None;
        }
        let payable_colors =
            PAYMENT_POSITIONS[..5]
                .iter()
                .enumerate()
                .fold(0, |mask, (rank, &position)| {
                    if base[position] > 0 {
                        mask | (1 << rank)
                    } else {
                        mask
                    }
                });
        let sources: Vec<_> = colors
            .into_iter()
            .enumerate()
            .filter(|(_, colors)| base[0] > 0 || *colors & payable_colors != 0)
            .collect();
        let maximum = (sources.len() as u64).min(payment_capacity(&base)) as usize;
        Some(Self {
            base,
            sources,
            maximum,
            next: Some(Vec::new()),
        })
    }

    pub fn next_candidate_group(&mut self) -> Option<SearchGroup> {
        let selected = self.next.take()?;
        self.next = next_combination(&selected, self.sources.len(), self.maximum);
        let (positions, colors): (Vec<_>, Vec<_>) =
            selected.iter().map(|&index| self.sources[index]).unzip();
        Some((positions, remainders(self.base, &colors)))
    }
}

fn next_combination(selected: &[usize], available: usize, maximum: usize) -> Option<Vec<usize>> {
    let size = selected.len();
    for position in (0..size).rev() {
        if selected[position] < available - size + position {
            let mut next = selected[..position].to_vec();
            let start = selected[position] + 1;
            next.extend(start..start + (size - position));
            return Some(next);
        }
    }
    (size < maximum).then(|| (0..size + 1).collect())
}

#[cfg(feature = "python")]
#[pyo3::pymethods]
impl ConvokeSearch {
    fn next_group(&mut self) -> Option<SearchGroup> {
        self.next_candidate_group()
    }
}

#[cfg(test)]
mod tests {
    use super::{ConvokeSearch, remainders};

    #[test]
    fn equal_remainders_choose_the_same_colored_tie_break_and_never_spend_colorless() {
        let base = [1, 1, 0, 0, 0, 0, 1];
        assert_eq!(
            remainders(base, &[1, 1]),
            Some(vec![([0, 0, 0, 0, 0, 0, 1], vec![0, 5])])
        );
    }

    #[test]
    fn search_keeps_original_positions_of_sources_that_can_pay() {
        let mut search = ConvokeSearch::prepare([0, 2, 0, 0, 0, 0, 0], vec![1, 4, 1]).unwrap();
        let mut actual = Vec::new();
        while let Some((indices, assignments)) = search.next_candidate_group() {
            assert!(!assignments.unwrap().is_empty());
            actual.push(indices);
        }
        assert_eq!(actual, [vec![], vec![0], vec![2], vec![0, 2]]);
    }

    #[test]
    fn packed_assignments_preserve_ranks_across_words() {
        let mut sources = vec![0; 128];
        sources[0] = 1;
        let mut expected = vec![5; 128];
        expected[0] = 0;
        assert_eq!(
            remainders([127, 1, 0, 0, 0, 0, 1], &sources),
            Some(vec![([0, 0, 0, 0, 0, 0, 1], expected)])
        );
    }
}
