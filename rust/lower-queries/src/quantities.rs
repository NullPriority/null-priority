//! Lower admitted `CardProgram` amount operands, public queries, and conditions.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
pub mod counter_amount;
pub mod paid_object_activation;
pub mod public_count;
pub mod scalar;

mod amount;
mod condition;
mod public_query;

#[cfg(test)]
mod tests_conditions;
#[cfg(test)]
mod tests_core;
#[cfg(test)]
mod tests_queries;

use serde_json::{Map, Value};

use np_lowering_input::context::{
    LoweringError, LoweringResult, exact_bool, exact_i32, exact_keys as has_exact_keys, exact_str,
    exact_str_list, exact_u32, is_version_one,
};
use super::predicates::{
    lower_object_predicate_ext, normalize_counter_name, parse_card_type, parse_color,
    parse_keyword,
};
use np_card_program::artifacts::cost::CostSlotId;
use np_card_program::artifacts::instruction::CounterKind;
use np_card_program::artifacts::object_predicate::{
    CombatStateFilter, ControllerRelation, ObjectPredicate, ObjectStatePredicate,
};
use np_card_program::artifacts::quantity::{
    AmountArithmetic, AmountExpr, BoundAmountRef, ColorSet, ConditionSubject, EffectiveStat,
    MAX_PUBLIC_CONDITION_CHILDREN, MAX_PUBLIC_CONDITION_DEPTH, NumericComparison, ObjectRead,
    OpponentGreaterMetric, PaidObjectCharacteristic, PowerAggregateReduction, PublicCondition,
    QueryDomain, QueryQuantity, QueryReduction, RoundingMode, TurnMetric, ZoneScope,
    counter_requires_v6, is_valid_card_name,
};
use np_card_program::artifacts::{CardType, Keyword, ManaColor};
use np_game_types::object::Zone;


#[allow(unused_imports)]
use amount::*;
#[allow(unused_imports)]
use condition::*;
#[allow(unused_imports)]
use public_query::*;

pub use amount::{PaidObjectProvider, PaidObjectSlot, resolve_paid_sacrifice_slot, is_named_graveyard_batch, lower_amount_with_paid_object, lower_amount_with_bindings, validate_target_player_count, require_source_entry_x, lower_amount, lower_largest_creature_type_group_amount, lower_paired_stat_aggregate, lower_counter_kind, lower_modifier_keywords};
pub use condition::{lower_public_condition_ext, lower_public_condition};
pub use public_query::{amount_binding_id, lower_public_query, lower_stat_reduction};
