#![forbid(unsafe_code)]
//! Extracted authoritative continuous-effect query/quantity evaluator (`np-rules-layers-queries`).
//!
//! Owns [`host`], [`quantities`], [`MatchContext`], [`EffectiveCreature`], and the narrow
//! [`LayersQueriesHost`] / [`CharacteristicReader`] callback traits implemented by
//! `np-rules-layers`.

#[cfg(feature = "native-game")]
#[path = "."]
mod crate_impl {
    pub mod host;
    pub mod quantities;

    pub use self::host::{AttachmentLink, LayerHost, LiveAbilityPrograms};
    use np_rules_state_data::artifacts::{
        CardDefinition, CardType, Catalog, Keyword, ManaColor, ObjectPredicate,
    };
    pub use np_rules_state_data::layers::facts::CharacteristicFacts;
    use np_rules_state_data::state::{Card, ObjectRef, SeatId, State};
    use np_rules_state_data::wire::{Error, ErrorCode};

    pub trait CharacteristicFactsExt: Sized {
        fn has_type(&self, card_type: CardType) -> bool;
        fn has_keyword(&self, keyword: Keyword) -> bool;
    }

    impl CharacteristicFactsExt for CharacteristicFacts {
        fn has_type(&self, card_type: CardType) -> bool {
            self.types.contains(&card_type)
        }
        fn has_keyword(&self, keyword: Keyword) -> bool {
            self.keywords.contains(&keyword)
        }
    }

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    pub struct MatchContext {
        pub controller: SeatId,
        pub source: Option<ObjectRef>,
    }

    #[derive(Clone, Debug, Eq, PartialEq)]
    pub struct EffectiveCreature {
        pub power: i32,
        pub toughness: i32,
        pub keywords: Vec<Keyword>,
    }
    impl EffectiveCreature {
        pub fn has_keyword(&self, keyword: Keyword) -> bool {
            self.keywords.contains(&keyword)
        }
    }

    /// Owned projection of `EarlyFacts` containing only the fields read by
    /// `quantities` and `opponent_characteristics`.
    #[derive(Clone, Debug)]
    pub struct EarlyQueryFacts {
        pub name: String,
        pub types: Vec<CardType>,
        pub subtypes: Vec<String>,
        pub colors: Vec<ManaColor>,
        pub all_creature_types: bool,
        pub mana_value: u32,
    }

    impl EarlyQueryFacts {
        pub fn has_type(&self, card_type: CardType) -> bool {
            self.types.contains(&card_type)
        }

        pub fn has_subtype(&self, subtype: &str) -> bool {
            self.subtypes
                .iter()
                .any(|actual| actual.eq_ignore_ascii_case(subtype))
        }

        pub fn name(&self) -> &str {
            &self.name
        }

        pub fn mana_value(&self) -> u32 {
            self.mana_value
        }
    }

    /// Cached per-query characteristic read frame supplied by `np-rules-layers`.
    pub trait CharacteristicReader<'a> {
        fn host(&self) -> &'a dyn LayerHost;
        fn state(&self) -> &'a State;
        fn catalog(&self) -> &'a Catalog;
        fn current(&self, target: ObjectRef) -> Result<Option<CharacteristicFacts>, Error>;
    }

    /// Narrow callback trait supplying the `np-rules-layers` operations needed by
    /// [`quantities`] without creating a crate dependency cycle.
    pub trait LayersQueriesHost {
        fn open_frame<'a>(
            &self,
            host: &'a dyn LayerHost,
            state: &'a State,
            catalog: &'a Catalog,
        ) -> Box<dyn CharacteristicReader<'a> + 'a>;

        fn battlefield_card<'s>(
            &self,
            host: &dyn LayerHost,
            state: &'s State,
            reference: ObjectRef,
        ) -> Result<Option<&'s Card>, Error>;

        fn early_facts(
            &self,
            host: &dyn LayerHost,
            state: &State,
            catalog: &Catalog,
            card: &Card,
        ) -> Result<EarlyQueryFacts, Error>;

        fn effective_creature(
            &self,
            host: &dyn LayerHost,
            state: &State,
            catalog: &Catalog,
            target: ObjectRef,
        ) -> Result<Option<EffectiveCreature>, Error>;

        fn matches_early_predicate(
            &self,
            host: &dyn LayerHost,
            state: &State,
            catalog: &Catalog,
            card: &Card,
            predicate: &ObjectPredicate,
            context: MatchContext,
            include_attachment_facts: Option<bool>,
        ) -> Result<bool, Error>;

        fn matches_facts(
            &self,
            facts: &CharacteristicFacts,
            predicate: &ObjectPredicate,
            context: MatchContext,
        ) -> bool;

        fn select_battlefield(
            &self,
            host: &dyn LayerHost,
            state: &State,
            catalog: &Catalog,
            predicate: &ObjectPredicate,
            context: MatchContext,
        ) -> Result<Vec<ObjectRef>, Error>;
    }

    pub fn definition<'a>(
        catalog: &'a Catalog,
        card: &Card,
    ) -> Result<&'a CardDefinition, Error> {
        catalog.card(&card.definition).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                format!("live object has an unknown card definition: {}", card.definition),
            )
        })
    }
}

#[cfg(feature = "native-game")]
pub use crate_impl::*;
