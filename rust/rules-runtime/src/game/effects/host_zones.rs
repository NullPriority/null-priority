//! Thin `EffectsZonesHost` binding backed by `np-rules-host-effects-board`.

use np_rules_effects_zones::compat::EffectProgress as ZEffectProgress;
use np_rules_host_effects_board::EffectsBoardAdapter;

use super::host_core::{RuntimeEffectsBoardCallbacks, from_board_progress};
use super::EffectProgress;

#[allow(non_upper_case_globals)]
pub(crate) const RuntimeEffectsZonesHost: EffectsBoardAdapter<RuntimeEffectsBoardCallbacks> =
    EffectsBoardAdapter(RuntimeEffectsBoardCallbacks);

pub(super) fn to_rt_effect_progress(p: ZEffectProgress) -> EffectProgress {
    from_board_progress(np_rules_host_effects_board::host_zones::to_rt_effect_progress(
        p,
        &RuntimeEffectsBoardCallbacks,
    ))
}
