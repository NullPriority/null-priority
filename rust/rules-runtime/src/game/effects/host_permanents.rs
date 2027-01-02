//! Thin `EffectsPermanentsHost` binding backed by `np-rules-host-effects-board`.

use np_rules_host_effects_board::EffectsBoardAdapter;

use super::host_core::RuntimeEffectsBoardCallbacks;

#[allow(non_upper_case_globals)]
pub(crate) const RuntimeEffectsPermanentsHost: EffectsBoardAdapter<RuntimeEffectsBoardCallbacks> =
    EffectsBoardAdapter(RuntimeEffectsBoardCallbacks);
