//! Internal prelude re-exporting local extension traits for `np-rules-effects-rules`.

#![allow(unused_imports)]
pub(crate) use crate::cipher::{CopyRequestExt as _, EncodeMoveExt as _, EncodeRequestExt as _};
pub(crate) use crate::compat::{
    CardAccessExt as _, CharacteristicFactsAccessExt as _, DepartureReceiptAccessExt as _,
    NativeDecisionReceiptAccessExt as _, NextCastSpellScopeAccessExt as _, PlayerAccessExt as _,
    StateAccessExt as _, ZoneContinuationAccessExt as _, ZoneDetailsAccessExt as _,
    ZoneProposalAccessExt as _,
};
pub(crate) use crate::cumulative_upkeep::{
    LifeRequestExt as _, ObjectRequestExt as _, RequestExt4 as _,
};
pub(crate) use crate::designations::{DayNightDesignationExt as _, DesignationStateExt as _};
pub(crate) use crate::dungeon::{
    DungeonJourneyExt as _, DungeonStateExt as _, DungeonVisitExt as _, RequestExt6 as _,
    VentureRoomRequestExt as _,
};
pub(crate) use crate::own_commander::{
    OwnedCommanderManaValueRequestExt as _, ReturnOwnCommanderRequestExt as _,
};
pub(crate) use crate::tempt::{RingBearerRequestExt as _, RingStateExt as _};
pub(crate) use crate::throne::ThroneRequestExt as _;
pub(crate) use crate::venture_wizard::WizardOfferExt as _;
pub(crate) use np_card_program::artifacts::cast_permissions::CastPermissionCardExt as _;
pub(crate) use np_card_program::artifacts::cast_watch::SagaCastRiderExt as _;
