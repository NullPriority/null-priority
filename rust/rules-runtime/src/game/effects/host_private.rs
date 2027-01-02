//! Thin `EffectsPrivateHost` binding backed by `np-rules-host-effects-board`.

use np_rules_effects_private::host::EffectProgress as PEffectProgress;
use np_rules_host_effects_board::EffectsBoardAdapter;

use super::host_core::{RuntimeEffectsBoardCallbacks, from_board_progress};
use super::EffectProgress;

#[allow(non_upper_case_globals)]
pub(crate) const RuntimeEffectsPrivateHost: EffectsBoardAdapter<RuntimeEffectsBoardCallbacks> =
    EffectsBoardAdapter(RuntimeEffectsBoardCallbacks);

pub(super) fn to_rt_effect_progress(p: PEffectProgress) -> EffectProgress {
    from_board_progress(np_rules_host_effects_board::host_private::to_rt_effect_progress(
        p,
        &RuntimeEffectsBoardCallbacks,
    ))
}
