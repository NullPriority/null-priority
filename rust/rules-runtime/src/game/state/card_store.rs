//! Physical-card storage with a shared ordered index and copy-on-write rows.

use std::{collections::BTreeMap, sync::Arc};

use serde::{Deserialize, Deserializer, Serialize, Serializer};

use super::{Card, ObjectId};

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(super) struct CardStore(Arc<BTreeMap<ObjectId, Arc<Card>>>);

impl CardStore {
    fn index_mut(&mut self) -> &mut BTreeMap<ObjectId, Arc<Card>> {
        #[cfg(feature = "native-profile")]
        if Arc::get_mut(&mut self.0).is_none() {
            let _scope = crate::game::profile::scope("state.cards_shared_index_write");
            return Arc::make_mut(&mut self.0);
        }
        Arc::make_mut(&mut self.0)
    }

    pub(super) fn get(&self, id: &ObjectId) -> Option<&Card> {
        self.0.get(id).map(Arc::as_ref)
    }

    pub(super) fn get_mut(&mut self, id: &ObjectId) -> Option<&mut Card> {
        #[cfg(feature = "native-profile")]
        let _scope = crate::game::profile::scope("state.cards_write");
        self.index_mut().get_mut(id).map(Arc::make_mut)
    }

    pub(super) fn contains_key(&self, id: &ObjectId) -> bool {
        self.0.contains_key(id)
    }

    pub(super) fn insert(&mut self, id: ObjectId, card: Card) {
        self.index_mut().insert(id, Arc::new(card));
    }

    pub(super) fn remove(&mut self, id: &ObjectId) {
        self.index_mut().remove(id);
    }

    pub(super) fn iter(&self) -> impl Iterator<Item = (&ObjectId, &Card)> {
        self.0.iter().map(|(id, card)| (id, card.as_ref()))
    }

    pub(super) fn values(&self) -> impl Iterator<Item = &Card> {
        self.0.values().map(Arc::as_ref)
    }

    #[cfg(test)]
    pub(super) fn shares_index(&self, other: &Self) -> bool {
        Arc::ptr_eq(&self.0, &other.0)
    }

    #[cfg(test)]
    pub(super) fn shares_card(&self, other: &Self, id: ObjectId) -> bool {
        self.0
            .get(&id)
            .zip(other.0.get(&id))
            .is_some_and(|(left, right)| Arc::ptr_eq(left, right))
    }
}

impl Serialize for CardStore {
    fn serialize<S>(&self, serializer: S) -> Result<S::Ok, S::Error>
    where
        S: Serializer,
    {
        serializer.collect_map(self.iter())
    }
}

impl<'de> Deserialize<'de> for CardStore {
    fn deserialize<D>(deserializer: D) -> Result<Self, D::Error>
    where
        D: Deserializer<'de>,
    {
        let cards = BTreeMap::<ObjectId, Card>::deserialize(deserializer)?;
        Ok(Self(Arc::new(
            cards
                .into_iter()
                .map(|(id, card)| (id, Arc::new(card)))
                .collect(),
        )))
    }
}
