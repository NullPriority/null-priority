//! Thin `CharacteristicRead` wrapper over `np_rules_layers::CharacteristicRead`.

use std::sync::Arc;

use super::runtime_host::RuntimeLayerHost;
use crate::game::{
    artifacts::{Catalog, protection::ProtectionQuality},
    layers::{CastingSubject, CharacteristicFacts},
    state::{ObjectRef, State},
    wire::Error,
};

pub use super::current_characteristics;

pub struct CharacteristicRead<'a> {
    pub(super) inner: np_rules_layers::CharacteristicRead<'a>,
}

impl<'a> CharacteristicRead<'a> {
    pub(crate) fn new(state: &'a State, catalog: &'a Catalog) -> Self {
        Self {
            inner: np_rules_layers::CharacteristicRead::new(&RuntimeLayerHost, state, catalog),
        }
    }

    pub(crate) fn with_bestow_announcement(self, subject: CastingSubject) -> Self {
        Self {
            inner: self.inner.with_bestow_announcement(subject),
        }
    }

    pub(crate) fn state(&self) -> &'a State {
        self.inner.state()
    }

    pub(crate) fn inner(&self) -> &np_rules_layers::CharacteristicRead<'a> {
        &self.inner
    }

    pub(crate) fn catalog(&self) -> &'a Catalog {
        self.inner.catalog()
    }

    pub(crate) fn target_facts(
        &self,
        target: ObjectRef,
    ) -> Result<Option<Arc<CharacteristicFacts>>, Error> {
        self.inner.target_facts(target)
    }

    pub(crate) fn current(
        &self,
        target: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        self.inner.current(target)
    }

    pub(crate) fn power_above_base(&self, target: ObjectRef) -> Result<u32, Error> {
        self.inner.power_above_base(target)
    }

    pub(crate) fn protection_for_existing_attachment(
        &self,
        target: ObjectRef,
        attachment: ObjectRef,
        is_aura_or_equipment: bool,
    ) -> Result<Option<Vec<ProtectionQuality>>, Error> {
        self.inner
            .protection_for_existing_attachment(target, attachment, is_aura_or_equipment)
    }

    pub(crate) fn ability_available(&self, source: ObjectRef, ability: &str) -> Result<bool, Error> {
        self.inner.ability_available(source, ability)
    }
}
