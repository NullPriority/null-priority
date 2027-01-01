//! Prepare stable journal positions for exact physical objects and incarnations.

use std::collections::HashMap;

type ObjectIdentity = (String, String);
pub type RecipientScope = (bool, Option<ObjectIdentity>, Vec<ObjectIdentity>);

#[derive(Default)]
pub struct LockedEffectIndex {
    by_object: HashMap<String, HashMap<String, Vec<usize>>>,
}

impl LockedEffectIndex {
    pub fn prepare(effects: impl IntoIterator<Item = Vec<(String, String)>>) -> Self {
        let mut index = Self::default();
        for (sequence, locked) in effects.into_iter().enumerate() {
            for (object_id, incarnation) in locked {
                let positions = index
                    .by_object
                    .entry(object_id)
                    .or_default()
                    .entry(incarnation)
                    .or_default();
                if positions.last() != Some(&sequence) {
                    positions.push(sequence);
                }
            }
        }
        index
    }

    pub fn lookup(&self, object_id: &str, incarnation: &str) -> &[usize] {
        self.by_object
            .get(object_id)
            .and_then(|objects| objects.get(incarnation))
            .map_or(&[], Vec::as_slice)
    }
}

#[derive(Clone, PartialEq, Eq, Hash)]
pub(crate) enum RecipientMask {
    Inline { bits: u128, length: u8 },
    Wide(Vec<bool>),
}

impl RecipientMask {
    pub(crate) fn from_bools(flags: Vec<bool>) -> Self {
        if flags.len() > 128 {
            return Self::Wide(flags);
        }
        Self::inline(&flags)
    }

    pub(crate) fn from_slice(flags: &[bool]) -> Self {
        if flags.len() > 128 {
            Self::Wide(flags.to_vec())
        } else {
            Self::inline(flags)
        }
    }

    fn inline(flags: &[bool]) -> Self {
        let length = flags.len() as u8;
        let mut bits = 0u128;
        for (index, enabled) in flags.iter().copied().enumerate() {
            if enabled {
                bits |= 1u128 << index;
            }
        }
        Self::Inline { bits, length }
    }

    pub(crate) fn len(&self) -> usize {
        match self {
            Self::Inline { length, .. } => usize::from(*length),
            Self::Wide(flags) => flags.len(),
        }
    }

    pub(crate) fn enabled(&self, position: usize) -> bool {
        match self {
            Self::Inline { bits, .. } => bits & (1u128 << position) != 0,
            Self::Wide(flags) => flags[position],
        }
    }

    fn enable(&mut self, position: usize) {
        match self {
            Self::Inline { bits, .. } => *bits |= 1u128 << position,
            Self::Wide(flags) => flags[position] = true,
        }
    }

    fn into_vec(self) -> Vec<bool> {
        match self {
            Self::Inline { bits, length } => (0..length)
                .map(|index| bits & (1u128 << index) != 0)
                .collect(),
            Self::Wide(flags) => flags,
        }
    }
}

pub struct EffectRecipients {
    unrestricted: RecipientMask,
    scoped: LockedEffectIndex,
}

impl EffectRecipients {
    pub fn prepare(scopes: Vec<RecipientScope>) -> Self {
        let mut unrestricted = Vec::with_capacity(scopes.len());
        let scoped =
            LockedEffectIndex::prepare(scopes.into_iter().map(|(bound, related, locked)| {
                unrestricted.push(!bound && locked.is_empty());
                if !bound {
                    return locked;
                }
                related
                    .filter(|identity| locked.is_empty() || locked.contains(identity))
                    .into_iter()
                    .collect()
            }));
        Self {
            unrestricted: RecipientMask::from_bools(unrestricted),
            scoped,
        }
    }

    pub fn active(&self, object_id: &str, incarnation: &str) -> Vec<bool> {
        self.active_mask(object_id, incarnation).into_vec()
    }

    pub(crate) fn active_mask(&self, object_id: &str, incarnation: &str) -> RecipientMask {
        let mut active = self.unrestricted.clone();
        for &position in self.scoped.lookup(object_id, incarnation) {
            active.enable(position);
        }
        active
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lookup_uses_incarnation_and_retains_journal_order() {
        let old = ("object".into(), "old".into());
        let new = ("object".into(), "new".into());
        let index =
            LockedEffectIndex::prepare([vec![old.clone(), old.clone()], vec![new], vec![old]]);
        assert_eq!(index.lookup("object", "old"), &[0, 2]);
        assert_eq!(index.lookup("object", "new"), &[1]);
        assert!(index.lookup("object", "missing").is_empty());
    }

    #[test]
    fn recipient_masks_preserve_high_positions_and_wide_plans() {
        for width in [64, 128, 129] {
            let identity = ("target".into(), "current".into());
            let mut scopes = vec![(true, None, Vec::new()); width];
            scopes[0] = (false, None, Vec::new());
            scopes[width - 1] = (true, Some(identity), Vec::new());
            let recipients = EffectRecipients::prepare(scopes);
            let active = recipients.active("target", "current");
            assert_eq!(active.len(), width);
            assert!(active[0] && active[width - 1]);
            assert_eq!(active.iter().filter(|&&enabled| enabled).count(), 2);
            assert!(!recipients.active("target", "retired")[width - 1]);
            let direct = RecipientMask::from_slice(&active);
            assert!(direct == recipients.active_mask("target", "current"));
        }
    }

    #[test]
    fn recipient_selection_intersects_relation_and_locks_in_program_order() {
        let old = ("object".into(), "old".into());
        let new = ("object".into(), "new".into());
        let other = ("other".into(), "old".into());
        let recipients = EffectRecipients::prepare(vec![
            (false, None, vec![]),
            (true, Some(old.clone()), vec![]),
            (false, None, vec![new.clone(), other]),
            (true, Some(new.clone()), vec![old, new.clone()]),
            (true, Some(new), vec![("other".into(), "new".into())]),
            (true, None, vec![]),
        ]);
        assert_eq!(
            recipients.active("object", "old"),
            [true, true, false, false, false, false]
        );
        assert_eq!(
            recipients.active("object", "new"),
            [true, false, true, true, false, false]
        );
        assert_eq!(
            recipients.active("other", "old"),
            [true, false, true, false, false, false]
        );
        assert_eq!(
            recipients.active("object", "later"),
            [true, false, false, false, false, false]
        );
    }
}
