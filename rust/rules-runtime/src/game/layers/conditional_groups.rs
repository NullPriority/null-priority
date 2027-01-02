//! Thin forwarding shim for `np_rules_layers::conditional_groups`.

use super::runtime_host::RuntimeLayerHost;
use crate::game::{
    artifacts::Catalog,
    state::State,
    wire::Error,
};

pub use np_rules_layers::conditional_groups::{
    ConditionalGroupMember, ConditionalRecipientRole, EvaluatedGroupEffects, GoadPolicy,
    GroupRecipientContext, UntapPolicy, collect_distinct_roles,
    evaluate_conditional_group_with_predicate, has_mixed_group_components,
    has_unqualified_base_member, merge_untap_policies, recipient_role_matches,
    validate_conditional_group, validate_group_member,
};

pub fn evaluate_conditional_group_for_recipient(state: &State, catalog: &Catalog, members: &[ConditionalGroupMember], ctx: GroupRecipientContext) -> Result<EvaluatedGroupEffects, Error> {
    np_rules_layers::conditional_groups::evaluate_conditional_group_for_recipient(&RuntimeLayerHost, state, catalog, members, ctx)
}
