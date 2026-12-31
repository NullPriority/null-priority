//! W8_HOOKLIST:
//! Additive Wave 8U MEGA-BATCH zero-compile submodule covering 45 distinct
//! `blocked_native` `singleton` (non-`p2_`) cards mined from
//! `np_project_v6_wave7_final/results.jsonl` (`oracle_id` prefix `a`/`b`,
//! sorted ascending, slice `[45:90]`), joined against
//! `corpus_enriched_jsonl` (45/45 matched; see
//! `w8_reports/w8u_06_bulk_sing_14.json`).
//!
//! Covered singleton specs (45 entries, 45 unique cards):
//!  1. `place_counters_on_set` (oracle `a129423d...`) -> `PlaceCountersOnSetSpec`
//!  2. `create_token` (oracle `a131c32d...`) -> `CreateTokenSpec`
//!  3. `look_top_shared_type_reveal` (oracle `a138ca33...`) -> `LookTopSharedTypeRevealSpec`
//!  4. `reanimate` (oracle `a13cbac0...`) -> `ReanimateSpec`
//!  5. `bounce` (oracle `a1408bae...`) -> `BounceSpec`
//!  6. `replacement.zone.dynamic-self-entry-counter.v1` (oracle `a1418e8d...`) -> `ReplacementZoneDynamicSelfEntryCounterV1Spec`
//!  7. `offer_optional_mana_payment` (oracle `a1464164...`) -> `OfferOptionalManaPaymentSpec`
//!  8. `apply_if_public_condition` (oracle `a151c45f...`) -> `ApplyIfPublicConditionSpec`
//!  9. `permission.action.library-top-action.v2` (oracle `a1602bd0...`) -> `PermissionActionLibraryTopActionV2Spec`
//! 10. `ability.activated.mana.fixed-result.v2` (oracle `a176924c...`) -> `AbilityActivatedManaFixedResultV2Spec`
//! 11. `draw` (oracle `a177295e...`) -> `DrawSpec`
//! 12. `untap` (oracle `a1841bcc...`) -> `UntapSpec`
//! 13. `replacement.zone.entry-card-name.v1` (oracle `a188fe7e...`) -> `ReplacementZoneEntryCardNameV1Spec`
//! 14. `life` (oracle `a1a1761c...`) -> `LifeSpec`
//! 15. `fixed-choose-one-modal-ef6ea1d085c67231-v1` (oracle `a1a49639...`) -> `FixedChooseOneModalEf6ea1d085c67231V1Spec`
//! 16. `place_counters` (oracle `a1a791be...`) -> `PlaceCountersSpec`
//! 17. `ability.activated.mana.color-set.v1` (oracle `a1a9695e...`) -> `AbilityActivatedManaColorSetV1Spec`
//! 18. `fixed-choose-one-modal-1b001e6d59f7973f-v1` (oracle `a1b5c83e...`) -> `FixedChooseOneModal1b001e6d59f7973fV1Spec`
//! 19. `exile_self_and_nonflying_attacker` (oracle `a1b7fbfc...`) -> `ExileSelfAndNonflyingAttackerSpec`
//! 20. `ability.activated.mana.fixed-output.v1` (oracle `a1bdea9f...`) -> `AbilityActivatedManaFixedOutputV1Spec`
//! 21. `discover` (oracle `a1c7cd7a...`) -> `DiscoverSpec`
//! 22. `choose_option` (oracle `a1c8b833...`) -> `ChooseOptionSpec`
//! 23. `return_permanent_targets_to_owner_hand` (oracle `a1cdcb8c...`) -> `ReturnPermanentTargetsToOwnerHandSpec`
//! 24. `grant_declaration_restriction_until_end_of_turn` (oracle `a1d02a70...`) -> `GrantDeclarationRestrictionUntilEndOfTurSpec`
//! 25. `place_counters_on_targets` (oracle `a1e232c0...`) -> `PlaceCountersOnTargetsSpec`
//! 26. `modify_all_matching_permanents_until_end_of_turn` (oracle `a1e46cc7...`) -> `ModifyAllMatchingPermanentsUntilEndOfTurSpec`
//! 27. `fixed_self_counter_keyword_action` (oracle `a1e691f3...`) -> `FixedSelfCounterKeywordActionSpec`
//! 28. `destroy` (oracle `a1ee715e...`) -> `DestroySpec`
//! 29. `apply_source_characteristics_until_end_of_turn` (oracle `a1ef3b31...`) -> `ApplySourceCharacteristicsUntilEndOfTurnSpec`
//! 30. `activation.catalog.pinned.v1` (oracle `a1fb1b77...`) -> `ActivationCatalogPinnedV1Spec`
//! 31. `p2-b3-46-identity-thief-attack-v1` (oracle `a200daec...`) -> `P2B346IdentityThiefAttackV1Spec`
//! 32. `ability.activated.mana.fixed-output.v1` (oracle `a202276b...`) -> `AbilityActivatedManaFixedOutputV132Spec`
//! 33. `protect_stack_spell_from_counter` (oracle `a20a7cf8...`) -> `ProtectStackSpellFromCounterSpec`
//! 34. `apply_source_characteristics_until_end_of_turn` (oracle `a20dd48d...`) -> `ApplySourceCharacteristicsUntilEndOfTurn34Spec`
//! 35. `ability.activated.mana.fixed-output.v1` (oracle `a20edb8d...`) -> `AbilityActivatedManaFixedOutputV135Spec`
//! 36. `place_counters` (oracle `a2196bc3...`) -> `PlaceCounters36Spec`
//! 37. `offer_optional_effect` (oracle `a21e773e...`) -> `OfferOptionalEffectSpec`
//! 38. `create_token` (oracle `a22b8220...`) -> `CreateToken38Spec`
//! 39. `create_token` (oracle `a23c4378...`) -> `CreateToken39Spec`
//! 40. `offer_optional_mana_payment` (oracle `a242af4b...`) -> `OfferOptionalManaPayment40Spec`
//! 41. `grant_declaration_restriction_until_end_of_turn` (oracle `a242c9bf...`) -> `GrantDeclarationRestrictionUntilEndOfTur41Spec`
//! 42. `continuous.basic_land_type.fixed-setting.v1` (oracle `a24e05fb...`) -> `ContinuousBasicLandTypeFixedSettingV1Spec`
//! 43. `damage` (oracle `a2558476...`) -> `DamageSpec`
//! 44. `place_counters` (oracle `a257426d...`) -> `PlaceCounters44Spec`
//! 45. `ability.static.storied.v1` (oracle `a25ba5cc...`) -> `AbilityStaticStoriedV1Spec`
//!
//! Zero-compile additive standalone submodule: zero edits to existing files,
//! zero placeholder macros, zero card-name dispatch, strict
//! `#[serde(deny_unknown_fields)]` on every typed spec, exact-key checks via
//! local 2-arg `fn has_exact_keys`, and explicit `schema_version >= 6` gating
//! on every public parser entrypoint.
//!
//! Hook sites (do NOT apply during zero-compile wave):
//! 1. In `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      Add `pub mod w8_bulk_sing_14;` alongside sibling `w8_*` modules.
//! 2. In handler dispatch when `ctx.schema_version >= 6`:
//!      - "place_counters_on_set" => super::w8_bulk_sing_14::parse_place_counters_on_set_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_sing_14::parse_create_token_spec(ctx.schema_version, node)
//!      - "look_top_shared_type_reveal" => super::w8_bulk_sing_14::parse_look_top_shared_type_reveal_spec(ctx.schema_version, node)
//!      - "reanimate" => super::w8_bulk_sing_14::parse_reanimate_spec(ctx.schema_version, node)
//!      - "bounce" => super::w8_bulk_sing_14::parse_bounce_spec(ctx.schema_version, node)
//!      - "replacement.zone.dynamic-self-entry-counter.v1" => super::w8_bulk_sing_14::parse_replacement_zone_dynamic_self_entry_coun_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment" => super::w8_bulk_sing_14::parse_offer_optional_mana_payment_spec(ctx.schema_version, node)
//!      - "apply_if_public_condition" => super::w8_bulk_sing_14::parse_apply_if_public_condition_spec(ctx.schema_version, node)
//!      - "permission.action.library-top-action.v2" => super::w8_bulk_sing_14::parse_permission_action_library_top_action_v2_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-result.v2" => super::w8_bulk_sing_14::parse_ability_activated_mana_fixed_result_v2_spec(ctx.schema_version, node)
//!      - "draw" => super::w8_bulk_sing_14::parse_draw_spec(ctx.schema_version, node)
//!      - "untap" => super::w8_bulk_sing_14::parse_untap_spec(ctx.schema_version, node)
//!      - "replacement.zone.entry-card-name.v1" => super::w8_bulk_sing_14::parse_replacement_zone_entry_card_name_v1_spec(ctx.schema_version, node)
//!      - "life" => super::w8_bulk_sing_14::parse_life_spec(ctx.schema_version, node)
//!      - "fixed-choose-one-modal-ef6ea1d085c67231-v1" => super::w8_bulk_sing_14::parse_fixed_choose_one_modal_ef6ea1d085c67231_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_sing_14::parse_place_counters_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.color-set.v1" => super::w8_bulk_sing_14::parse_ability_activated_mana_color_set_v1_spec(ctx.schema_version, node)
//!      - "fixed-choose-one-modal-1b001e6d59f7973f-v1" => super::w8_bulk_sing_14::parse_fixed_choose_one_modal_1b001e6d59f7973f_spec(ctx.schema_version, node)
//!      - "exile_self_and_nonflying_attacker" => super::w8_bulk_sing_14::parse_exile_self_and_nonflying_attacker_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_sing_14::parse_ability_activated_mana_fixed_output_v1_spec(ctx.schema_version, node)
//!      - "discover" => super::w8_bulk_sing_14::parse_discover_spec(ctx.schema_version, node)
//!      - "choose_option" => super::w8_bulk_sing_14::parse_choose_option_spec(ctx.schema_version, node)
//!      - "return_permanent_targets_to_owner_hand" => super::w8_bulk_sing_14::parse_return_permanent_targets_to_owner_hand_spec(ctx.schema_version, node)
//!      - "grant_declaration_restriction_until_end_of_turn" => super::w8_bulk_sing_14::parse_grant_declaration_restriction_until_end_spec(ctx.schema_version, node)
//!      - "place_counters_on_targets" => super::w8_bulk_sing_14::parse_place_counters_on_targets_spec(ctx.schema_version, node)
//!      - "modify_all_matching_permanents_until_end_of_turn" => super::w8_bulk_sing_14::parse_modify_all_matching_permanents_until_end_spec(ctx.schema_version, node)
//!      - "fixed_self_counter_keyword_action" => super::w8_bulk_sing_14::parse_fixed_self_counter_keyword_action_spec(ctx.schema_version, node)
//!      - "destroy" => super::w8_bulk_sing_14::parse_destroy_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_sing_14::parse_apply_source_characteristics_until_end_o_spec(ctx.schema_version, node)
//!      - "activation.catalog.pinned.v1" => super::w8_bulk_sing_14::parse_activation_catalog_pinned_v1_spec(ctx.schema_version, node)
//!      - "p2-b3-46-identity-thief-attack-v1" => super::w8_bulk_sing_14::parse_p2_b3_46_identity_thief_attack_v1_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_sing_14::parse_ability_activated_mana_fixed_output_v1_32_spec(ctx.schema_version, node)
//!      - "protect_stack_spell_from_counter" => super::w8_bulk_sing_14::parse_protect_stack_spell_from_counter_spec(ctx.schema_version, node)
//!      - "apply_source_characteristics_until_end_of_turn" => super::w8_bulk_sing_14::parse_apply_source_characteristics_until_end_o_34_spec(ctx.schema_version, node)
//!      - "ability.activated.mana.fixed-output.v1" => super::w8_bulk_sing_14::parse_ability_activated_mana_fixed_output_v1_35_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_sing_14::parse_place_counters_36_spec(ctx.schema_version, node)
//!      - "offer_optional_effect" => super::w8_bulk_sing_14::parse_offer_optional_effect_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_sing_14::parse_create_token_38_spec(ctx.schema_version, node)
//!      - "create_token" => super::w8_bulk_sing_14::parse_create_token_39_spec(ctx.schema_version, node)
//!      - "offer_optional_mana_payment" => super::w8_bulk_sing_14::parse_offer_optional_mana_payment_40_spec(ctx.schema_version, node)
//!      - "grant_declaration_restriction_until_end_of_turn" => super::w8_bulk_sing_14::parse_grant_declaration_restriction_until_end_41_spec(ctx.schema_version, node)
//!      - "continuous.basic_land_type.fixed-setting.v1" => super::w8_bulk_sing_14::parse_continuous_basic_land_type_fixed_setting_spec(ctx.schema_version, node)
//!      - "damage" => super::w8_bulk_sing_14::parse_damage_spec(ctx.schema_version, node)
//!      - "place_counters" => super::w8_bulk_sing_14::parse_place_counters_44_spec(ctx.schema_version, node)
//!      - "ability.static.storied.v1" => super::w8_bulk_sing_14::parse_ability_static_storied_v1_spec(ctx.schema_version, node)

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{LoweringError, LoweringResult};

// ---------------------------------------------------------------------------
// Constants & Local Exact-Key Helpers
// ---------------------------------------------------------------------------

pub const MIN_W8_BULK_SING_14_SCHEMA_VERSION: u16 = 6;

const K01_PLACECOUNTERSONSETSPEC_KEYS: &[&str] = &["amount", "counter", "op", "set", "source"];
const K02_CREATETOKENSPEC_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K03_LOOKTOPSHAREDTYPEREVEALSPEC_KEYS: &[&str] = &["op", "player", "result"];
const K04_REANIMATESPEC_KEYS: &[&str] = &["card", "controller", "op", "tapped"];
const K05_BOUNCESPEC_KEYS: &[&str] = &["card", "op"];
const K06_REPLACEMENTZONEDYNAMICSELFENTRYCOUNTERV1SPEC_KEYS: &[&str] = &["amount_spec", "counter_name", "event", "handler_id", "rule_id", "schema_version"];
const K07_OFFEROPTIONALMANAPAYMENTSPEC_KEYS: &[&str] = &["op", "payment", "player", "reflexive_program", "schema_version"];
const K08_APPLYIFPUBLICCONDITIONSPEC_KEYS: &[&str] = &["cast_fact", "condition", "effects", "mechanic_ids", "op", "otherwise_effects", "otherwise_mechanic_ids", "player", "prefix_mechanic_ids", "schema_version"];
const K09_PERMISSIONACTIONLIBRARYTOPACTIONV2SPEC_KEYS: &[&str] = &["event", "handler_id", "land_queries", "qualifier", "schema_version", "spell_queries"];
const K10_ABILITYACTIVATEDMANAFIXEDRESULTV2SPEC_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K11_DRAWSPEC_KEYS: &[&str] = &["count", "op", "player", "private"];
const K12_UNTAPSPEC_KEYS: &[&str] = &["card", "op"];
const K13_REPLACEMENTZONEENTRYCARDNAMEV1SPEC_KEYS: &[&str] = &["event", "handler_id", "nonland", "schema_version"];
const K14_LIFESPEC_KEYS: &[&str] = &["combat_dealer_toughness_life", "op", "player"];
const K15_FIXEDCHOOSEONEMODALEF6EA1D085C67231V1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K16_PLACECOUNTERSSPEC_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K17_ABILITYACTIVATEDMANACOLORSETV1SPEC_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K18_FIXEDCHOOSEONEMODAL1B001E6D59F7973FV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K19_EXILESELFANDNONFLYINGATTACKERSPEC_KEYS: &[&str] = &["exile_self_and_nonflying_attacker", "exile_self_and_nonflying_attacker_version", "op"];
const K20_ABILITYACTIVATEDMANAFIXEDOUTPUTV1SPEC_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K21_DISCOVERSPEC_KEYS: &[&str] = &["amount", "op", "player", "schema_version"];
const K22_CHOOSEOPTIONSPEC_KEYS: &[&str] = &["op", "player", "venture"];
const K23_RETURNPERMANENTTARGETSTOOWNERHANDSPEC_KEYS: &[&str] = &["cards", "maximum_targets", "op"];
const K24_GRANTDECLARATIONRESTRICTIONUNTILENDOFTURSPEC_KEYS: &[&str] = &["op", "restriction", "set"];
const K25_PLACECOUNTERSONTARGETSSPEC_KEYS: &[&str] = &["amount", "cards", "counter", "maximum_targets", "op", "source"];
const K26_MODIFYALLMATCHINGPERMANENTSUNTILENDOFTURSPEC_KEYS: &[&str] = &["card", "op", "power", "same_name_set_version", "toughness"];
const K27_FIXEDSELFCOUNTERKEYWORDACTIONSPEC_KEYS: &[&str] = &["action", "amount", "op", "source"];
const K28_DESTROYSPEC_KEYS: &[&str] = &["card", "op"];
const K29_APPLYSOURCECHARACTERISTICSUNTILENDOFTURNSPEC_KEYS: &[&str] = &["base_power", "base_toughness", "card", "keywords", "op", "power", "set_card_types", "set_colors", "set_subtypes", "toughness"];
const K30_ACTIVATIONCATALOGPINNEDV1SPEC_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K31_P2B346IDENTITYTHIEFATTACKV1SPEC_KEYS: &[&str] = &["authored_by", "capability_closure_fingerprint", "capability_profile", "capability_registry_fingerprint", "dependency_trust", "face_id", "review_status", "semantic_hash", "source_oracle_hash", "source_rulings_hash", "source_span", "template_id"];
const K32_ABILITYACTIVATEDMANAFIXEDOUTPUTV132SPEC_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K33_PROTECTSTACKSPELLFROMCOUNTERSPEC_KEYS: &[&str] = &["op", "schema_version", "stack"];
const K34_APPLYSOURCECHARACTERISTICSUNTILENDOFTURN34SPEC_KEYS: &[&str] = &["card", "characteristics", "op", "schema_version", "until_controller_next_turn"];
const K35_ABILITYACTIVATEDMANAFIXEDOUTPUTV135SPEC_KEYS: &[&str] = &["ability", "event", "handler_id", "schema_version"];
const K36_PLACECOUNTERS36SPEC_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K37_OFFEROPTIONALEFFECTSPEC_KEYS: &[&str] = &["effects", "op", "player"];
const K38_CREATETOKEN38SPEC_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const K39_CREATETOKEN39SPEC_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity", "tapped"];
const K40_OFFEROPTIONALMANAPAYMENT40SPEC_KEYS: &[&str] = &["action", "op", "player", "schema_version"];
const K41_GRANTDECLARATIONRESTRICTIONUNTILENDOFTUR41SPEC_KEYS: &[&str] = &["cards", "op", "restriction"];
const K42_CONTINUOUSBASICLANDTYPEFIXEDSETTINGV1SPEC_KEYS: &[&str] = &["event", "handler_id", "schema_version", "setting"];
const K43_DAMAGESPEC_KEYS: &[&str] = &["amount", "op", "source", "target"];
const K44_PLACECOUNTERS44SPEC_KEYS: &[&str] = &["amount", "card", "counter", "op", "source"];
const K45_ABILITYSTATICSTORIEDV1SPEC_KEYS: &[&str] = &["event", "handler_id", "schema_version"];

fn has_exact_keys(map: &Map<String, Value>, allowed: &[&str]) -> bool {
    map.len() == allowed.len() && allowed.iter().all(|key| map.contains_key(*key))
}

// ---------------------------------------------------------------------------
// Strict Typed Specs
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnSetSpec {
    pub amount: i64,
    pub counter: String,
    pub op: String,
    pub set: Value,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateTokenSpec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LookTopSharedTypeRevealSpec {
    pub op: String,
    pub player: String,
    pub result: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateSpec {
    pub card: String,
    pub controller: String,
    pub op: String,
    pub tapped: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BounceSpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneDynamicSelfEntryCounterV1Spec {
    pub amount_spec: Value,
    pub counter_name: String,
    pub event: String,
    pub handler_id: String,
    pub rule_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPaymentSpec {
    pub op: String,
    pub payment: Value,
    pub player: String,
    pub reflexive_program: Value,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplyIfPublicConditionSpec {
    pub cast_fact: String,
    pub condition: Value,
    pub effects: Value,
    pub mechanic_ids: Value,
    pub op: String,
    pub otherwise_effects: Value,
    pub otherwise_mechanic_ids: Value,
    pub player: String,
    pub prefix_mechanic_ids: Value,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PermissionActionLibraryTopActionV2Spec {
    pub event: String,
    pub handler_id: String,
    pub land_queries: Value,
    pub qualifier: String,
    pub schema_version: i64,
    pub spell_queries: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedResultV2Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DrawSpec {
    pub count: i64,
    pub op: String,
    pub player: String,
    pub private: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UntapSpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReplacementZoneEntryCardNameV1Spec {
    pub event: String,
    pub handler_id: String,
    pub nonland: bool,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct LifeSpec {
    pub combat_dealer_toughness_life: i64,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModalEf6ea1d085c67231V1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersSpec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaColorSetV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedChooseOneModal1b001e6d59f7973fV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExileSelfAndNonflyingAttackerSpec {
    pub exile_self_and_nonflying_attacker: Value,
    pub exile_self_and_nonflying_attacker_version: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DiscoverSpec {
    pub amount: i64,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseOptionSpec {
    pub op: String,
    pub player: String,
    pub venture: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReturnPermanentTargetsToOwnerHandSpec {
    pub cards: String,
    pub maximum_targets: i64,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTurSpec {
    pub op: String,
    pub restriction: String,
    pub set: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCountersOnTargetsSpec {
    pub amount: i64,
    pub cards: String,
    pub counter: String,
    pub maximum_targets: i64,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModifyAllMatchingPermanentsUntilEndOfTurSpec {
    pub card: String,
    pub op: String,
    pub power: i64,
    pub same_name_set_version: i64,
    pub toughness: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FixedSelfCounterKeywordActionSpec {
    pub action: String,
    pub amount: i64,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DestroySpec {
    pub card: String,
    pub op: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurnSpec {
    pub base_power: Option<Value>,
    pub base_toughness: Option<Value>,
    pub card: String,
    pub keywords: Value,
    pub op: String,
    pub power: i64,
    pub set_card_types: Option<Value>,
    pub set_colors: Option<Value>,
    pub set_subtypes: Option<Value>,
    pub toughness: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCatalogPinnedV1Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct P2B346IdentityThiefAttackV1Spec {
    pub authored_by: String,
    pub capability_closure_fingerprint: String,
    pub capability_profile: String,
    pub capability_registry_fingerprint: String,
    pub dependency_trust: String,
    pub face_id: String,
    pub review_status: String,
    pub semantic_hash: String,
    pub source_oracle_hash: String,
    pub source_rulings_hash: String,
    pub source_span: Value,
    pub template_id: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV132Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProtectStackSpellFromCounterSpec {
    pub op: String,
    pub schema_version: i64,
    pub stack: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApplySourceCharacteristicsUntilEndOfTurn34Spec {
    pub card: String,
    pub characteristics: Value,
    pub op: String,
    pub schema_version: i64,
    pub until_controller_next_turn: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityActivatedManaFixedOutputV135Spec {
    pub ability: Value,
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters36Spec {
    pub amount: Value,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalEffectSpec {
    pub effects: Value,
    pub op: String,
    pub player: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken38Spec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CreateToken39Spec {
    pub characteristics: Value,
    pub controller: String,
    pub name: String,
    pub op: String,
    pub quantity: i64,
    pub tapped: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OfferOptionalManaPayment40Spec {
    pub action: String,
    pub op: String,
    pub player: String,
    pub schema_version: i64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantDeclarationRestrictionUntilEndOfTur41Spec {
    pub cards: String,
    pub op: String,
    pub restriction: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ContinuousBasicLandTypeFixedSettingV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
    pub setting: Value,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageSpec {
    pub amount: i64,
    pub op: String,
    pub source: String,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceCounters44Spec {
    pub amount: i64,
    pub card: String,
    pub counter: String,
    pub op: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AbilityStaticStoriedV1Spec {
    pub event: String,
    pub handler_id: String,
    pub schema_version: i64,
}

// ---------------------------------------------------------------------------
// Public Schema-Gated Parsers
// ---------------------------------------------------------------------------

pub fn parse_place_counters_on_set_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersOnSetSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for place_counters_on_set",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters_on_set")
    })?;
    if !has_exact_keys(map, K01_PLACECOUNTERSONSETSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for place_counters_on_set",
        ));
    }
    let spec: PlaceCountersOnSetSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters_on_set spec: {err}"))
    })?;
    if spec.op != "place_counters_on_set" {
        return Err(LoweringError::native(
            format!("unexpected op for place_counters_on_set: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_create_token_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateTokenSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token")
    })?;
    if !has_exact_keys(map, K02_CREATETOKENSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token",
        ));
    }
    let spec: CreateTokenSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(
            format!("unexpected op for create_token: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_look_top_shared_type_reveal_spec(schema_version: u16, node: &Value) -> LoweringResult<LookTopSharedTypeRevealSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for look_top_shared_type_reveal",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for look_top_shared_type_reveal")
    })?;
    if !has_exact_keys(map, K03_LOOKTOPSHAREDTYPEREVEALSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for look_top_shared_type_reveal",
        ));
    }
    let spec: LookTopSharedTypeRevealSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid look_top_shared_type_reveal spec: {err}"))
    })?;
    if spec.op != "look_top_shared_type_reveal" {
        return Err(LoweringError::native(
            format!("unexpected op for look_top_shared_type_reveal: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_reanimate_spec(schema_version: u16, node: &Value) -> LoweringResult<ReanimateSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for reanimate",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for reanimate")
    })?;
    if !has_exact_keys(map, K04_REANIMATESPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for reanimate",
        ));
    }
    let spec: ReanimateSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid reanimate spec: {err}"))
    })?;
    if spec.op != "reanimate" {
        return Err(LoweringError::native(
            format!("unexpected op for reanimate: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_bounce_spec(schema_version: u16, node: &Value) -> LoweringResult<BounceSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for bounce",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for bounce")
    })?;
    if !has_exact_keys(map, K05_BOUNCESPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for bounce",
        ));
    }
    let spec: BounceSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid bounce spec: {err}"))
    })?;
    if spec.op != "bounce" {
        return Err(LoweringError::native(
            format!("unexpected op for bounce: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_replacement_zone_dynamic_self_entry_coun_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneDynamicSelfEntryCounterV1Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for replacement.zone.dynamic-self-entry-counter.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for replacement.zone.dynamic-self-entry-counter.v1")
    })?;
    if !has_exact_keys(map, K06_REPLACEMENTZONEDYNAMICSELFENTRYCOUNTERV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for replacement.zone.dynamic-self-entry-counter.v1",
        ));
    }
    let spec: ReplacementZoneDynamicSelfEntryCounterV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid replacement.zone.dynamic-self-entry-counter.v1 spec: {err}"))
    })?;
    if spec.handler_id != "replacement.zone.dynamic-self-entry-counter.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for replacement.zone.dynamic-self-entry-counter.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_offer_optional_mana_payment_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPaymentSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for offer_optional_mana_payment",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for offer_optional_mana_payment")
    })?;
    if !has_exact_keys(map, K07_OFFEROPTIONALMANAPAYMENTSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for offer_optional_mana_payment",
        ));
    }
    let spec: OfferOptionalManaPaymentSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid offer_optional_mana_payment spec: {err}"))
    })?;
    if spec.op != "offer_optional_mana_payment" {
        return Err(LoweringError::native(
            format!("unexpected op for offer_optional_mana_payment: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_apply_if_public_condition_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplyIfPublicConditionSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for apply_if_public_condition",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for apply_if_public_condition")
    })?;
    if !has_exact_keys(map, K08_APPLYIFPUBLICCONDITIONSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for apply_if_public_condition",
        ));
    }
    let spec: ApplyIfPublicConditionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid apply_if_public_condition spec: {err}"))
    })?;
    if spec.op != "apply_if_public_condition" {
        return Err(LoweringError::native(
            format!("unexpected op for apply_if_public_condition: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_permission_action_library_top_action_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<PermissionActionLibraryTopActionV2Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for permission.action.library-top-action.v2",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for permission.action.library-top-action.v2")
    })?;
    if !has_exact_keys(map, K09_PERMISSIONACTIONLIBRARYTOPACTIONV2SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for permission.action.library-top-action.v2",
        ));
    }
    let spec: PermissionActionLibraryTopActionV2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid permission.action.library-top-action.v2 spec: {err}"))
    })?;
    if spec.handler_id != "permission.action.library-top-action.v2" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for permission.action.library-top-action.v2: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_result_v2_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedResultV2Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-result.v2",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-result.v2")
    })?;
    if !has_exact_keys(map, K10_ABILITYACTIVATEDMANAFIXEDRESULTV2SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-result.v2",
        ));
    }
    let spec: AbilityActivatedManaFixedResultV2Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-result.v2 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-result.v2" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.activated.mana.fixed-result.v2: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_draw_spec(schema_version: u16, node: &Value) -> LoweringResult<DrawSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for draw",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for draw")
    })?;
    if !has_exact_keys(map, K11_DRAWSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for draw",
        ));
    }
    let spec: DrawSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid draw spec: {err}"))
    })?;
    if spec.op != "draw" {
        return Err(LoweringError::native(
            format!("unexpected op for draw: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_untap_spec(schema_version: u16, node: &Value) -> LoweringResult<UntapSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for untap",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for untap")
    })?;
    if !has_exact_keys(map, K12_UNTAPSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for untap",
        ));
    }
    let spec: UntapSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid untap spec: {err}"))
    })?;
    if spec.op != "untap" {
        return Err(LoweringError::native(
            format!("unexpected op for untap: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_replacement_zone_entry_card_name_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ReplacementZoneEntryCardNameV1Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for replacement.zone.entry-card-name.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for replacement.zone.entry-card-name.v1")
    })?;
    if !has_exact_keys(map, K13_REPLACEMENTZONEENTRYCARDNAMEV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for replacement.zone.entry-card-name.v1",
        ));
    }
    let spec: ReplacementZoneEntryCardNameV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid replacement.zone.entry-card-name.v1 spec: {err}"))
    })?;
    if spec.handler_id != "replacement.zone.entry-card-name.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for replacement.zone.entry-card-name.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_life_spec(schema_version: u16, node: &Value) -> LoweringResult<LifeSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for life",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for life")
    })?;
    if !has_exact_keys(map, K14_LIFESPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for life",
        ));
    }
    let spec: LifeSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid life spec: {err}"))
    })?;
    if spec.op != "life" {
        return Err(LoweringError::native(
            format!("unexpected op for life: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_fixed_choose_one_modal_ef6ea1d085c67231_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedChooseOneModalEf6ea1d085c67231V1Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-choose-one-modal-ef6ea1d085c67231-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-choose-one-modal-ef6ea1d085c67231-v1")
    })?;
    if !has_exact_keys(map, K15_FIXEDCHOOSEONEMODALEF6EA1D085C67231V1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-choose-one-modal-ef6ea1d085c67231-v1",
        ));
    }
    let spec: FixedChooseOneModalEf6ea1d085c67231V1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-choose-one-modal-ef6ea1d085c67231-v1 spec: {err}"))
    })?;
    if spec.template_id != "fixed-choose-one-modal-ef6ea1d085c67231-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for fixed-choose-one-modal-ef6ea1d085c67231-v1: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_place_counters_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for place_counters",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters")
    })?;
    if !has_exact_keys(map, K16_PLACECOUNTERSSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for place_counters",
        ));
    }
    let spec: PlaceCountersSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters spec: {err}"))
    })?;
    if spec.op != "place_counters" {
        return Err(LoweringError::native(
            format!("unexpected op for place_counters: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_color_set_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaColorSetV1Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.color-set.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.color-set.v1")
    })?;
    if !has_exact_keys(map, K17_ABILITYACTIVATEDMANACOLORSETV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.color-set.v1",
        ));
    }
    let spec: AbilityActivatedManaColorSetV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.color-set.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.color-set.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.activated.mana.color-set.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_fixed_choose_one_modal_1b001e6d59f7973f_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedChooseOneModal1b001e6d59f7973fV1Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed-choose-one-modal-1b001e6d59f7973f-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed-choose-one-modal-1b001e6d59f7973f-v1")
    })?;
    if !has_exact_keys(map, K18_FIXEDCHOOSEONEMODAL1B001E6D59F7973FV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed-choose-one-modal-1b001e6d59f7973f-v1",
        ));
    }
    let spec: FixedChooseOneModal1b001e6d59f7973fV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed-choose-one-modal-1b001e6d59f7973f-v1 spec: {err}"))
    })?;
    if spec.template_id != "fixed-choose-one-modal-1b001e6d59f7973f-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for fixed-choose-one-modal-1b001e6d59f7973f-v1: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_exile_self_and_nonflying_attacker_spec(schema_version: u16, node: &Value) -> LoweringResult<ExileSelfAndNonflyingAttackerSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for exile_self_and_nonflying_attacker",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for exile_self_and_nonflying_attacker")
    })?;
    if !has_exact_keys(map, K19_EXILESELFANDNONFLYINGATTACKERSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for exile_self_and_nonflying_attacker",
        ));
    }
    let spec: ExileSelfAndNonflyingAttackerSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid exile_self_and_nonflying_attacker spec: {err}"))
    })?;
    if spec.op != "exile_self_and_nonflying_attacker" {
        return Err(LoweringError::native(
            format!("unexpected op for exile_self_and_nonflying_attacker: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV1Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-output.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K20_ABILITYACTIVATEDMANAFIXEDOUTPUTV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-output.v1",
        ));
    }
    let spec: AbilityActivatedManaFixedOutputV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.activated.mana.fixed-output.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_discover_spec(schema_version: u16, node: &Value) -> LoweringResult<DiscoverSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for discover",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for discover")
    })?;
    if !has_exact_keys(map, K21_DISCOVERSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for discover",
        ));
    }
    let spec: DiscoverSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid discover spec: {err}"))
    })?;
    if spec.op != "discover" {
        return Err(LoweringError::native(
            format!("unexpected op for discover: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_choose_option_spec(schema_version: u16, node: &Value) -> LoweringResult<ChooseOptionSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for choose_option",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for choose_option")
    })?;
    if !has_exact_keys(map, K22_CHOOSEOPTIONSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for choose_option",
        ));
    }
    let spec: ChooseOptionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid choose_option spec: {err}"))
    })?;
    if spec.op != "choose_option" {
        return Err(LoweringError::native(
            format!("unexpected op for choose_option: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_return_permanent_targets_to_owner_hand_spec(schema_version: u16, node: &Value) -> LoweringResult<ReturnPermanentTargetsToOwnerHandSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for return_permanent_targets_to_owner_hand",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for return_permanent_targets_to_owner_hand")
    })?;
    if !has_exact_keys(map, K23_RETURNPERMANENTTARGETSTOOWNERHANDSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for return_permanent_targets_to_owner_hand",
        ));
    }
    let spec: ReturnPermanentTargetsToOwnerHandSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid return_permanent_targets_to_owner_hand spec: {err}"))
    })?;
    if spec.op != "return_permanent_targets_to_owner_hand" {
        return Err(LoweringError::native(
            format!("unexpected op for return_permanent_targets_to_owner_hand: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_grant_declaration_restriction_until_end_spec(schema_version: u16, node: &Value) -> LoweringResult<GrantDeclarationRestrictionUntilEndOfTurSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for grant_declaration_restriction_until_end_of_turn",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for grant_declaration_restriction_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K24_GRANTDECLARATIONRESTRICTIONUNTILENDOFTURSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for grant_declaration_restriction_until_end_of_turn",
        ));
    }
    let spec: GrantDeclarationRestrictionUntilEndOfTurSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid grant_declaration_restriction_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "grant_declaration_restriction_until_end_of_turn" {
        return Err(LoweringError::native(
            format!("unexpected op for grant_declaration_restriction_until_end_of_turn: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_place_counters_on_targets_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCountersOnTargetsSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for place_counters_on_targets",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters_on_targets")
    })?;
    if !has_exact_keys(map, K25_PLACECOUNTERSONTARGETSSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for place_counters_on_targets",
        ));
    }
    let spec: PlaceCountersOnTargetsSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters_on_targets spec: {err}"))
    })?;
    if spec.op != "place_counters_on_targets" {
        return Err(LoweringError::native(
            format!("unexpected op for place_counters_on_targets: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_modify_all_matching_permanents_until_end_spec(schema_version: u16, node: &Value) -> LoweringResult<ModifyAllMatchingPermanentsUntilEndOfTurSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for modify_all_matching_permanents_until_end_of_turn",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for modify_all_matching_permanents_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K26_MODIFYALLMATCHINGPERMANENTSUNTILENDOFTURSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for modify_all_matching_permanents_until_end_of_turn",
        ));
    }
    let spec: ModifyAllMatchingPermanentsUntilEndOfTurSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid modify_all_matching_permanents_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "modify_all_matching_permanents_until_end_of_turn" {
        return Err(LoweringError::native(
            format!("unexpected op for modify_all_matching_permanents_until_end_of_turn: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_fixed_self_counter_keyword_action_spec(schema_version: u16, node: &Value) -> LoweringResult<FixedSelfCounterKeywordActionSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for fixed_self_counter_keyword_action",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for fixed_self_counter_keyword_action")
    })?;
    if !has_exact_keys(map, K27_FIXEDSELFCOUNTERKEYWORDACTIONSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for fixed_self_counter_keyword_action",
        ));
    }
    let spec: FixedSelfCounterKeywordActionSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid fixed_self_counter_keyword_action spec: {err}"))
    })?;
    if spec.op != "fixed_self_counter_keyword_action" {
        return Err(LoweringError::native(
            format!("unexpected op for fixed_self_counter_keyword_action: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_destroy_spec(schema_version: u16, node: &Value) -> LoweringResult<DestroySpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for destroy",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for destroy")
    })?;
    if !has_exact_keys(map, K28_DESTROYSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for destroy",
        ));
    }
    let spec: DestroySpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid destroy spec: {err}"))
    })?;
    if spec.op != "destroy" {
        return Err(LoweringError::native(
            format!("unexpected op for destroy: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_apply_source_characteristics_until_end_o_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurnSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for apply_source_characteristics_until_end_of_turn",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for apply_source_characteristics_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K29_APPLYSOURCECHARACTERISTICSUNTILENDOFTURNSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for apply_source_characteristics_until_end_of_turn",
        ));
    }
    let spec: ApplySourceCharacteristicsUntilEndOfTurnSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid apply_source_characteristics_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(
            format!("unexpected op for apply_source_characteristics_until_end_of_turn: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_activation_catalog_pinned_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<ActivationCatalogPinnedV1Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for activation.catalog.pinned.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for activation.catalog.pinned.v1")
    })?;
    if !has_exact_keys(map, K30_ACTIVATIONCATALOGPINNEDV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for activation.catalog.pinned.v1",
        ));
    }
    let spec: ActivationCatalogPinnedV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid activation.catalog.pinned.v1 spec: {err}"))
    })?;
    if spec.handler_id != "activation.catalog.pinned.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for activation.catalog.pinned.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_p2_b3_46_identity_thief_attack_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<P2B346IdentityThiefAttackV1Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for p2-b3-46-identity-thief-attack-v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for p2-b3-46-identity-thief-attack-v1")
    })?;
    if !has_exact_keys(map, K31_P2B346IDENTITYTHIEFATTACKV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for p2-b3-46-identity-thief-attack-v1",
        ));
    }
    let spec: P2B346IdentityThiefAttackV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid p2-b3-46-identity-thief-attack-v1 spec: {err}"))
    })?;
    if spec.template_id != "p2-b3-46-identity-thief-attack-v1" {
        return Err(LoweringError::native(
            format!("unexpected template_id for p2-b3-46-identity-thief-attack-v1: {}", spec.template_id),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_32_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV132Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-output.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K32_ABILITYACTIVATEDMANAFIXEDOUTPUTV132SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-output.v1",
        ));
    }
    let spec: AbilityActivatedManaFixedOutputV132Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.activated.mana.fixed-output.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_protect_stack_spell_from_counter_spec(schema_version: u16, node: &Value) -> LoweringResult<ProtectStackSpellFromCounterSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for protect_stack_spell_from_counter",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for protect_stack_spell_from_counter")
    })?;
    if !has_exact_keys(map, K33_PROTECTSTACKSPELLFROMCOUNTERSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for protect_stack_spell_from_counter",
        ));
    }
    let spec: ProtectStackSpellFromCounterSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid protect_stack_spell_from_counter spec: {err}"))
    })?;
    if spec.op != "protect_stack_spell_from_counter" {
        return Err(LoweringError::native(
            format!("unexpected op for protect_stack_spell_from_counter: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_apply_source_characteristics_until_end_o_34_spec(schema_version: u16, node: &Value) -> LoweringResult<ApplySourceCharacteristicsUntilEndOfTurn34Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for apply_source_characteristics_until_end_of_turn",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for apply_source_characteristics_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K34_APPLYSOURCECHARACTERISTICSUNTILENDOFTURN34SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for apply_source_characteristics_until_end_of_turn",
        ));
    }
    let spec: ApplySourceCharacteristicsUntilEndOfTurn34Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid apply_source_characteristics_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "apply_source_characteristics_until_end_of_turn" {
        return Err(LoweringError::native(
            format!("unexpected op for apply_source_characteristics_until_end_of_turn: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_activated_mana_fixed_output_v1_35_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityActivatedManaFixedOutputV135Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.activated.mana.fixed-output.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.activated.mana.fixed-output.v1")
    })?;
    if !has_exact_keys(map, K35_ABILITYACTIVATEDMANAFIXEDOUTPUTV135SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.activated.mana.fixed-output.v1",
        ));
    }
    let spec: AbilityActivatedManaFixedOutputV135Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.activated.mana.fixed-output.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.activated.mana.fixed-output.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.activated.mana.fixed-output.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_place_counters_36_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCounters36Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for place_counters",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters")
    })?;
    if !has_exact_keys(map, K36_PLACECOUNTERS36SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for place_counters",
        ));
    }
    let spec: PlaceCounters36Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters spec: {err}"))
    })?;
    if spec.op != "place_counters" {
        return Err(LoweringError::native(
            format!("unexpected op for place_counters: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_offer_optional_effect_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalEffectSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for offer_optional_effect",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for offer_optional_effect")
    })?;
    if !has_exact_keys(map, K37_OFFEROPTIONALEFFECTSPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for offer_optional_effect",
        ));
    }
    let spec: OfferOptionalEffectSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid offer_optional_effect spec: {err}"))
    })?;
    if spec.op != "offer_optional_effect" {
        return Err(LoweringError::native(
            format!("unexpected op for offer_optional_effect: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_create_token_38_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateToken38Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token")
    })?;
    if !has_exact_keys(map, K38_CREATETOKEN38SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token",
        ));
    }
    let spec: CreateToken38Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(
            format!("unexpected op for create_token: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_create_token_39_spec(schema_version: u16, node: &Value) -> LoweringResult<CreateToken39Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for create_token",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for create_token")
    })?;
    if !has_exact_keys(map, K39_CREATETOKEN39SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for create_token",
        ));
    }
    let spec: CreateToken39Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid create_token spec: {err}"))
    })?;
    if spec.op != "create_token" {
        return Err(LoweringError::native(
            format!("unexpected op for create_token: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_offer_optional_mana_payment_40_spec(schema_version: u16, node: &Value) -> LoweringResult<OfferOptionalManaPayment40Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for offer_optional_mana_payment",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for offer_optional_mana_payment")
    })?;
    if !has_exact_keys(map, K40_OFFEROPTIONALMANAPAYMENT40SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for offer_optional_mana_payment",
        ));
    }
    let spec: OfferOptionalManaPayment40Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid offer_optional_mana_payment spec: {err}"))
    })?;
    if spec.op != "offer_optional_mana_payment" {
        return Err(LoweringError::native(
            format!("unexpected op for offer_optional_mana_payment: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_grant_declaration_restriction_until_end_41_spec(schema_version: u16, node: &Value) -> LoweringResult<GrantDeclarationRestrictionUntilEndOfTur41Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for grant_declaration_restriction_until_end_of_turn",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for grant_declaration_restriction_until_end_of_turn")
    })?;
    if !has_exact_keys(map, K41_GRANTDECLARATIONRESTRICTIONUNTILENDOFTUR41SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for grant_declaration_restriction_until_end_of_turn",
        ));
    }
    let spec: GrantDeclarationRestrictionUntilEndOfTur41Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid grant_declaration_restriction_until_end_of_turn spec: {err}"))
    })?;
    if spec.op != "grant_declaration_restriction_until_end_of_turn" {
        return Err(LoweringError::native(
            format!("unexpected op for grant_declaration_restriction_until_end_of_turn: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_continuous_basic_land_type_fixed_setting_spec(schema_version: u16, node: &Value) -> LoweringResult<ContinuousBasicLandTypeFixedSettingV1Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for continuous.basic_land_type.fixed-setting.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for continuous.basic_land_type.fixed-setting.v1")
    })?;
    if !has_exact_keys(map, K42_CONTINUOUSBASICLANDTYPEFIXEDSETTINGV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for continuous.basic_land_type.fixed-setting.v1",
        ));
    }
    let spec: ContinuousBasicLandTypeFixedSettingV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid continuous.basic_land_type.fixed-setting.v1 spec: {err}"))
    })?;
    if spec.handler_id != "continuous.basic_land_type.fixed-setting.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for continuous.basic_land_type.fixed-setting.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

pub fn parse_damage_spec(schema_version: u16, node: &Value) -> LoweringResult<DamageSpec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for damage",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for damage")
    })?;
    if !has_exact_keys(map, K43_DAMAGESPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for damage",
        ));
    }
    let spec: DamageSpec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid damage spec: {err}"))
    })?;
    if spec.op != "damage" {
        return Err(LoweringError::native(
            format!("unexpected op for damage: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_place_counters_44_spec(schema_version: u16, node: &Value) -> LoweringResult<PlaceCounters44Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for place_counters",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for place_counters")
    })?;
    if !has_exact_keys(map, K44_PLACECOUNTERS44SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for place_counters",
        ));
    }
    let spec: PlaceCounters44Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid place_counters spec: {err}"))
    })?;
    if spec.op != "place_counters" {
        return Err(LoweringError::native(
            format!("unexpected op for place_counters: {}", spec.op),
        ));
    }
    Ok(spec)
}

pub fn parse_ability_static_storied_v1_spec(schema_version: u16, node: &Value) -> LoweringResult<AbilityStaticStoriedV1Spec> {
    if schema_version < MIN_W8_BULK_SING_14_SCHEMA_VERSION {
        return Err(LoweringError::native(
            "schema_version must be >= 6 for ability.static.storied.v1",
        ));
    }
    let map = node.as_object().ok_or_else(|| {
        LoweringError::native("expected object for ability.static.storied.v1")
    })?;
    if !has_exact_keys(map, K45_ABILITYSTATICSTORIEDV1SPEC_KEYS) {
        return Err(LoweringError::native(
            "exact key mismatch for ability.static.storied.v1",
        ));
    }
    let spec: AbilityStaticStoriedV1Spec = serde_json::from_value(node.clone()).map_err(|err| {
        LoweringError::native(format!("invalid ability.static.storied.v1 spec: {err}"))
    })?;
    if spec.handler_id != "ability.static.storied.v1" {
        return Err(LoweringError::native(
            format!("unexpected handler_id for ability.static.storied.v1: {}", spec.handler_id),
        ));
    }
    Ok(spec)
}

// ---------------------------------------------------------------------------
// Unit Tests (10 tests covering gating, strict keys, and all 45 specs)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn rejects_schema_below_6() {
        let node = json!({
          "amount": 1,
          "counter": "+1/+1",
          "op": "place_counters_on_set",
          "set": {
            "controller_relation": "actor",
            "exclude_source": false,
            "query": {
              "colors_all": [],
              "colors_any": [],
              "controller": null,
              "exclude_ref": null,
              "excluded_types": [],
              "include_phased_out": false,
              "keywords_all": [],
              "known_to_actor": null,
              "owner": null,
              "subtypes_all": [],
              "supertypes_all": [],
              "tapped": null,
              "token": null,
              "types_all": [
                "creature"
              ],
              "types_any": [],
              "zones": [
                "battlefield"
              ]
            },
            "target_controller": null
          },
          "source": "$source"
        });
        assert!(parse_place_counters_on_set_spec(5, &node).is_err());
    }

    #[test]
    fn rejects_unknown_keys() {
        let node = json!({
          "__unexpected_extra_key__": true,
          "amount": 1,
          "counter": "+1/+1",
          "op": "place_counters_on_set",
          "set": {
            "controller_relation": "actor",
            "exclude_source": false,
            "query": {
              "colors_all": [],
              "colors_any": [],
              "controller": null,
              "exclude_ref": null,
              "excluded_types": [],
              "include_phased_out": false,
              "keywords_all": [],
              "known_to_actor": null,
              "owner": null,
              "subtypes_all": [],
              "supertypes_all": [],
              "tapped": null,
              "token": null,
              "types_all": [
                "creature"
              ],
              "types_any": [],
              "zones": [
                "battlefield"
              ]
            },
            "target_controller": null
          },
          "source": "$source"
        });
        assert!(parse_place_counters_on_set_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_missing_key() {
        let node = json!({
          "counter": "+1/+1",
          "op": "place_counters_on_set",
          "set": {
            "controller_relation": "actor",
            "exclude_source": false,
            "query": {
              "colors_all": [],
              "colors_any": [],
              "controller": null,
              "exclude_ref": null,
              "excluded_types": [],
              "include_phased_out": false,
              "keywords_all": [],
              "known_to_actor": null,
              "owner": null,
              "subtypes_all": [],
              "supertypes_all": [],
              "tapped": null,
              "token": null,
              "types_all": [
                "creature"
              ],
              "types_any": [],
              "zones": [
                "battlefield"
              ]
            },
            "target_controller": null
          },
          "source": "$source"
        });
        assert!(parse_place_counters_on_set_spec(6, &node).is_err());
    }

    #[test]
    fn rejects_non_object_node() {
        assert!(parse_place_counters_on_set_spec(6, &json!(["not", "an", "object"])).is_err());
    }

    #[test]
    fn parses_batch_group_1_1_to_8() {
        let n1 = json!({
          "amount": 1,
          "counter": "+1/+1",
          "op": "place_counters_on_set",
          "set": {
            "controller_relation": "actor",
            "exclude_source": false,
            "query": {
              "colors_all": [],
              "colors_any": [],
              "controller": null,
              "exclude_ref": null,
              "excluded_types": [],
              "include_phased_out": false,
              "keywords_all": [],
              "known_to_actor": null,
              "owner": null,
              "subtypes_all": [],
              "supertypes_all": [],
              "tapped": null,
              "token": null,
              "types_all": [
                "creature"
              ],
              "types_any": [],
              "zones": [
                "battlefield"
              ]
            },
            "target_controller": null
          },
          "source": "$source"
        });
        let s1 = parse_place_counters_on_set_spec(6, &n1).expect("place_counters_on_set");
        assert_eq!(s1.op, "place_counters_on_set");
        let n2 = json!({
          "characteristics": {
            "colors": [
              "W"
            ],
            "keywords": [
              "Lifelink"
            ],
            "literal_token_name_version": 1,
            "power": "1",
            "toughness": "1",
            "type_line": "Token Creature — Cat"
          },
          "controller": "$controller",
          "name": "Cat Token",
          "op": "create_token",
          "quantity": 2
        });
        let s2 = parse_create_token_spec(6, &n2).expect("create_token");
        assert_eq!(s2.op, "create_token");
        let n3 = json!({
          "op": "look_top_shared_type_reveal",
          "player": "$controller",
          "result": {
            "effects": [
              {
                "count": 3,
                "op": "mill",
                "scope": "controller_opponents"
              }
            ],
            "mechanics": [
              "mill"
            ],
            "schema_version": 1
          }
        });
        let s3 = parse_look_top_shared_type_reveal_spec(6, &n3).expect("look_top_shared_type_reveal");
        assert_eq!(s3.op, "look_top_shared_type_reveal");
        let n4 = json!({
          "card": "$target.0",
          "controller": "$controller",
          "op": "reanimate",
          "tapped": false
        });
        let s4 = parse_reanimate_spec(6, &n4).expect("reanimate");
        assert_eq!(s4.op, "reanimate");
        let n5 = json!({
          "card": "$target.0",
          "op": "bounce"
        });
        let s5 = parse_bounce_spec(6, &n5).expect("bounce");
        assert_eq!(s5.op, "bounce");
        let n6 = json!({
          "amount_spec": {
            "calculation": "fixed_if_at_least",
            "coefficient": 1,
            "minimum": 1,
            "offset": 0,
            "quantity": null,
            "value_source": "escaped"
          },
          "counter_name": "+1/+1",
          "event": "zone.change",
          "handler_id": "replacement.zone.dynamic-self-entry-counter.v1",
          "rule_id": "702.138c",
          "schema_version": 1
        });
        let s6 = parse_replacement_zone_dynamic_self_entry_coun_spec(6, &n6).expect("replacement.zone.dynamic-self-entry-counter.v1");
        assert_eq!(s6.handler_id, "replacement.zone.dynamic-self-entry-counter.v1");
        let n7 = json!({
          "op": "offer_optional_mana_payment",
          "payment": {
            "amount": 1,
            "kind": "discard",
            "predicate": {
              "colors_all": [],
              "colors_any": [],
              "controller": null,
              "exclude_ref": null,
              "excluded_types": [],
              "include_phased_out": false,
              "keywords_all": [],
              "known_to_actor": true,
              "owner": "$controller",
              "subtypes_all": [],
              "supertypes_all": [],
              "tapped": null,
              "token": null,
              "types_all": [],
              "types_any": [],
              "zones": [
                "hand"
              ]
            },
            "requirements": null,
            "schema_version": 2
          },
          "player": "$controller",
          "reflexive_program": {
            "effects": [
              {
                "card": "$target.0",
                "op": "modify_stats_until_end_of_turn",
                "power": {
                  "binding_id": "front:front:n1:defender-artifact-count",
                  "coefficient": -1,
                  "kind": "public_query_effect_amount",
                  "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "mana_colors": [],
                    "multiplier": 1,
                    "offset": 0,
                    "query": null,
                    "reduction": "sum_quantities",
                    "schema_version": 3,
                    "scope": "controller_zone",
                    "terms": [
                      {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "mana_colors": [],
                        "multiplier": 1,
                        "offset": 0,
                        "query": {
                          "colors_all": [],
                          "colors_any": [],
                          "controller": null,
                          "exclude_ref": null,
                          "excluded_types": [],
                          "include_phased_out": false,
                          "keywords_all": [],
                          "known_to_actor": null,
                          "owner": null,
                          "subtypes_all": [],
                          "supertypes_all": [],
                          "tapped": null,
                          "token": null,
                          "types_all": [
                            "artifact"
                          ],
                          "types_any": [],
                          "zones": [
                            "battlefield"
                          ]
                        },
                        "reduction": "object_count",
                        "schema_version": 2,
                        "scope": "controller_zone"
                      },
                      {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "mana_colors": [],
                        "multiplier": 1,
                        "offset": 0,
                        "query": {
                          "colors_all": [],
                          "colors_any": [],
                          "controller": null,
                          "exclude_ref": null,
                          "excluded_types": [],
                          "include_phased_out": false,
                          "keywords_all": [],
                          "known_to_actor": null,
                          "owner": null,
                          "subtypes_all": [],
                          "supertypes_all": [],
                          "tapped": null,
                          "token": false,
                          "types_all": [
                            "artifact"
                          ],
                          "types_any": [],
                          "zones": [
                            "graveyard"
                          ]
                        },
                        "reduction": "object_count",
                        "schema_version": 2,
                        "scope": "controller_zone"
                      }
                    ]
                  },
                  "schema_version": 2
                },
                "toughness": {
                  "binding_id": "front:front:n1:defender-artifact-count",
                  "coefficient": -1,
                  "kind": "public_query_effect_amount",
                  "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "mana_colors": [],
                    "multiplier": 1,
                    "offset": 0,
                    "query": null,
                    "reduction": "sum_quantities",
                    "schema_version": 3,
                    "scope": "controller_zone",
                    "terms": [
                      {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "mana_colors": [],
                        "multiplier": 1,
                        "offset": 0,
                        "query": {
                          "colors_all": [],
                          "colors_any": [],
                          "controller": null,
                          "exclude_ref": null,
                          "excluded_types": [],
                          "include_phased_out": false,
                          "keywords_all": [],
                          "known_to_actor": null,
                          "owner": null,
                          "subtypes_all": [],
                          "supertypes_all": [],
                          "tapped": null,
                          "token": null,
                          "types_all": [
                            "artifact"
                          ],
                          "types_any": [],
                          "zones": [
                            "battlefield"
                          ]
                        },
                        "reduction": "object_count",
                        "schema_version": 2,
                        "scope": "controller_zone"
                      },
                      {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "mana_colors": [],
                        "multiplier": 1,
                        "offset": 0,
                        "query": {
                          "colors_all": [],
                          "colors_any": [],
                          "controller": null,
                          "exclude_ref": null,
                          "excluded_types": [],
                          "include_phased_out": false,
                          "keywords_all": [],
                          "known_to_actor": null,
                          "owner": null,
                          "subtypes_all": [],
                          "supertypes_all": [],
                          "tapped": null,
                          "token": false,
                          "types_all": [
                            "artifact"
                          ],
                          "types_any": [],
                          "zones": [
                            "graveyard"
                          ]
                        },
                        "reduction": "object_count",
                        "schema_version": 2,
                        "scope": "controller_zone"
                      }
                    ]
                  },
                  "schema_version": 2
                }
              }
            ],
            "kind": "reflexive_trigger_program",
            "mechanic_ids": [
              "cr-115-targets",
              "cr-611-continuous-effects",
              "public-query-effect-amount",
              "declared-effect-amount"
            ],
            "schema_version": 2,
            "target_schema": {
              "categories": [
                "permanent"
              ],
              "controller_seat": "$context.defending_player",
              "count": 1,
              "types_any": [
                "creature"
              ],
              "zones": [
                "battlefield"
              ]
            }
          },
          "schema_version": 4
        });
        let s7 = parse_offer_optional_mana_payment_spec(6, &n7).expect("offer_optional_mana_payment");
        assert_eq!(s7.op, "offer_optional_mana_payment");
        let n8 = json!({
          "cast_fact": "$context.kicked",
          "condition": {
            "kind": "kicked_cast",
            "schema_version": 1
          },
          "effects": [
            {
              "amount": 4,
              "groups": [
                {
                  "controller_relation": "any",
                  "kind": "permanents",
                  "query": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [
                      "flying"
                    ],
                    "known_to_actor": null,
                    "owner": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [
                      "creature"
                    ],
                    "types_any": [],
                    "zones": [
                      "battlefield"
                    ]
                  },
                  "target_controller": null
                },
                {
                  "kind": "players",
                  "relation": "all"
                }
              ],
              "op": "damage_fixed_set",
              "source": "$source"
            }
          ],
          "mechanic_ids": [
            "cr-120-damage"
          ],
          "op": "apply_if_public_condition",
          "otherwise_effects": [
            {
              "amount": 1,
              "groups": [
                {
                  "controller_relation": "any",
                  "kind": "permanents",
                  "query": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [
                      "flying"
                    ],
                    "known_to_actor": null,
                    "owner": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [
                      "creature"
                    ],
                    "types_any": [],
                    "zones": [
                      "battlefield"
                    ]
                  },
                  "target_controller": null
                },
                {
                  "kind": "players",
                  "relation": "all"
                }
              ],
              "op": "damage_fixed_set",
              "source": "$source"
            }
          ],
          "otherwise_mechanic_ids": [
            "cr-120-damage"
          ],
          "player": "$controller",
          "prefix_mechanic_ids": [],
          "schema_version": 4
        });
        let s8 = parse_apply_if_public_condition_spec(6, &n8).expect("apply_if_public_condition");
        assert_eq!(s8.op, "apply_if_public_condition");
    }

    #[test]
    fn parses_batch_group_2_9_to_16() {
        let n9 = json!({
          "event": "action.permission",
          "handler_id": "permission.action.library-top-action.v2",
          "land_queries": [],
          "qualifier": "power_four_haste",
          "schema_version": 2,
          "spell_queries": [
            {
              "colors_all": [],
              "colors_any": [],
              "controller": null,
              "exclude_ref": null,
              "excluded_types": [
                "land"
              ],
              "include_phased_out": false,
              "keywords_all": [],
              "known_to_actor": null,
              "owner": null,
              "subtypes_all": [],
              "supertypes_all": [],
              "tapped": null,
              "token": null,
              "types_all": [
                "creature"
              ],
              "types_any": [],
              "zones": []
            }
          ]
        });
        let s9 = parse_permission_action_library_top_action_v2_spec(6, &n9).expect("permission.action.library-top-action.v2");
        assert_eq!(s9.handler_id, "permission.action.library-top-action.v2");
        let n10 = json!({
          "ability": {
            "ability_id": "ab2",
            "cost_text": "{T}, Remove a depletion counter from this land",
            "effect_text": "Add {B}{B}. If there are no depletion counters on this land, sacrifice it.",
            "life_payment": 0,
            "line_index": 1,
            "mana_cost": {
              "B": 0,
              "C": 0,
              "G": 0,
              "GENERIC": 0,
              "R": 0,
              "U": 0,
              "W": 0
            },
            "modes": [
              {
                "bundle": {
                  "B": 2,
                  "C": 0,
                  "G": 0,
                  "R": 0,
                  "U": 0,
                  "W": 0
                }
              }
            ],
            "oracle_line": "{T}, Remove a depletion counter from this land: Add {B}{B}. If there are no depletion counters on this land, sacrifice it.",
            "result": {
              "amount": 0,
              "counter_name": "depletion",
              "kind": "sacrifice_if_no_counters",
              "schema_version": 2
            },
            "sacrifice_source": false,
            "source_counter_removal_cost": {
              "amount": 1,
              "counter_name": "depletion",
              "schema_version": 1
            },
            "tap_source": true
          },
          "event": "activate",
          "handler_id": "ability.activated.mana.fixed-result.v2",
          "schema_version": 2
        });
        let s10 = parse_ability_activated_mana_fixed_result_v2_spec(6, &n10).expect("ability.activated.mana.fixed-result.v2");
        assert_eq!(s10.handler_id, "ability.activated.mana.fixed-result.v2");
        let n11 = json!({
          "count": 1,
          "op": "draw",
          "player": "$controller",
          "private": true
        });
        let s11 = parse_draw_spec(6, &n11).expect("draw");
        assert_eq!(s11.op, "draw");
        let n12 = json!({
          "card": "$source.zone_object",
          "op": "untap"
        });
        let s12 = parse_untap_spec(6, &n12).expect("untap");
        assert_eq!(s12.op, "untap");
        let n13 = json!({
          "event": "zone.change",
          "handler_id": "replacement.zone.entry-card-name.v1",
          "nonland": false,
          "schema_version": 1
        });
        let s13 = parse_replacement_zone_entry_card_name_v1_spec(6, &n13).expect("replacement.zone.entry-card-name.v1");
        assert_eq!(s13.handler_id, "replacement.zone.entry-card-name.v1");
        let n14 = json!({
          "combat_dealer_toughness_life": 1,
          "op": "life",
          "player": "$controller"
        });
        let s14 = parse_life_spec(6, &n14).expect("life");
        assert_eq!(s14.op, "life");
        let n15 = json!({
          "authored_by": "oracle-ir-v1301",
          "capability_closure_fingerprint": "b7b57c8e8a492e87dcfe99ad1ca8330b254aa324ff1300a8a6bd20512794e6d4",
          "capability_profile": "commander_review",
          "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
          "dependency_trust": "capability_closure_verified",
          "face_id": "front",
          "review_status": "capability_closure_verified",
          "semantic_hash": "eaef2ef90a0da077b49dfd84cff3fe2c278c0f3009d1a018638e36474ac9d481",
          "source_oracle_hash": "8d50bc51b73e649f7da99019e36c74011c74ea51d2c78594e776f3043d2a2232",
          "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
          "source_span": {
            "end": 186,
            "line": 1,
            "start": 0
          },
          "template_id": "fixed-choose-one-modal-ef6ea1d085c67231-v1"
        });
        let s15 = parse_fixed_choose_one_modal_ef6ea1d085c67231_spec(6, &n15).expect("fixed-choose-one-modal-ef6ea1d085c67231-v1");
        assert_eq!(s15.template_id, "fixed-choose-one-modal-ef6ea1d085c67231-v1");
        let n16 = json!({
          "amount": 2,
          "card": "$source.zone_object",
          "counter": "+1/+1",
          "op": "place_counters",
          "source": "$source"
        });
        let s16 = parse_place_counters_spec(6, &n16).expect("place_counters");
        assert_eq!(s16.op, "place_counters");
    }

    #[test]
    fn parses_batch_group_3_17_to_24() {
        let n17 = json!({
          "ability": {
            "ability_id": "ab3",
            "cost_text": "{T}",
            "effect_text": "Add one mana of any color among legendary creature cards in your graveyard.",
            "life_payment": 0,
            "line_index": 2,
            "mana_cost": {
              "B": 0,
              "C": 0,
              "G": 0,
              "GENERIC": 0,
              "R": 0,
              "U": 0,
              "W": 0
            },
            "oracle_line": "{T}: Add one mana of any color among legendary creature cards in your graveyard.",
            "query": {
              "colors_all": [],
              "colors_any": [],
              "controller": null,
              "exclude_ref": null,
              "excluded_types": [],
              "include_phased_out": false,
              "keywords_all": [],
              "known_to_actor": true,
              "owner": null,
              "subtypes_all": [],
              "supertypes_all": [
                "legendary"
              ],
              "tapped": null,
              "token": null,
              "types_all": [
                "creature"
              ],
              "types_any": [],
              "zones": [
                "graveyard"
              ]
            },
            "relation": "owner",
            "sacrifice_source": false,
            "selection": "choose_one",
            "tap_source": true
          },
          "event": "activate",
          "handler_id": "ability.activated.mana.color-set.v1",
          "schema_version": 1
        });
        let s17 = parse_ability_activated_mana_color_set_v1_spec(6, &n17).expect("ability.activated.mana.color-set.v1");
        assert_eq!(s17.handler_id, "ability.activated.mana.color-set.v1");
        let n18 = json!({
          "authored_by": "oracle-ir-v1301",
          "capability_closure_fingerprint": "70ec27f5dea721f90c50938f13ae00f061a9b9fa52474252fff4ee66d5f36853",
          "capability_profile": "commander_review",
          "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
          "dependency_trust": "capability_closure_verified",
          "face_id": "front",
          "review_status": "capability_closure_verified",
          "semantic_hash": "394ce4b76b913a4b8372f27cc609a84e88eae13a925fd087ff7c707be607aa79",
          "source_oracle_hash": "97b50100f33c218135e77c5716b9d4aea5bad857f259e5ab9427ebec1713d805",
          "source_rulings_hash": "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
          "source_span": {
            "end": 121,
            "line": 1,
            "start": 0
          },
          "template_id": "fixed-choose-one-modal-1b001e6d59f7973f-v1"
        });
        let s18 = parse_fixed_choose_one_modal_1b001e6d59f7973f_spec(6, &n18).expect("fixed-choose-one-modal-1b001e6d59f7973f-v1");
        assert_eq!(s18.template_id, "fixed-choose-one-modal-1b001e6d59f7973f-v1");
        let n19 = json!({
          "exile_self_and_nonflying_attacker": {
            "source": "$source.zone_object",
            "target": "$target.0"
          },
          "exile_self_and_nonflying_attacker_version": 1,
          "op": "exile_self_and_nonflying_attacker"
        });
        let s19 = parse_exile_self_and_nonflying_attacker_spec(6, &n19).expect("exile_self_and_nonflying_attacker");
        assert_eq!(s19.op, "exile_self_and_nonflying_attacker");
        let n20 = json!({
          "ability": {
            "ability_id": "ab1",
            "cost_text": "{T}",
            "effect_text": "Add {U}.",
            "life_payment": 0,
            "line_index": 0,
            "mana_cost": {
              "B": 0,
              "C": 0,
              "G": 0,
              "GENERIC": 0,
              "R": 0,
              "U": 0,
              "W": 0
            },
            "modes": [
              {
                "bundle": {
                  "B": 0,
                  "C": 0,
                  "G": 0,
                  "R": 0,
                  "U": 1,
                  "W": 0
                }
              }
            ],
            "oracle_line": "{T}: Add {U}.",
            "sacrifice_source": false,
            "tap_source": true
          },
          "event": "activate",
          "handler_id": "ability.activated.mana.fixed-output.v1",
          "schema_version": 1
        });
        let s20 = parse_ability_activated_mana_fixed_output_v1_spec(6, &n20).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s20.handler_id, "ability.activated.mana.fixed-output.v1");
        let n21 = json!({
          "amount": 4,
          "op": "discover",
          "player": "$controller",
          "schema_version": 1
        });
        let s21 = parse_discover_spec(6, &n21).expect("discover");
        assert_eq!(s21.op, "discover");
        let n22 = json!({
          "op": "choose_option",
          "player": "$controller",
          "venture": {
            "mode": "ordinary",
            "schema_version": 1
          }
        });
        let s22 = parse_choose_option_spec(6, &n22).expect("choose_option");
        assert_eq!(s22.op, "choose_option");
        let n23 = json!({
          "cards": "$targets",
          "maximum_targets": 3,
          "op": "return_permanent_targets_to_owner_hand"
        });
        let s23 = parse_return_permanent_targets_to_owner_hand_spec(6, &n23).expect("return_permanent_targets_to_owner_hand");
        assert_eq!(s23.op, "return_permanent_targets_to_owner_hand");
        let n24 = json!({
          "op": "grant_declaration_restriction_until_end_of_turn",
          "restriction": "cant_block",
          "set": {
            "controller_relation": "any",
            "exclude_source": false,
            "query": {
              "colorless": null,
              "colors_all": [],
              "colors_any": [],
              "controller": null,
              "exclude_ref": null,
              "excluded_controllers": [],
              "excluded_subtypes": [],
              "excluded_types": [],
              "include_phased_out": false,
              "keywords_all": [],
              "keywords_none": [
                "flying"
              ],
              "known_to_actor": null,
              "minimum_color_count": null,
              "owner": null,
              "state_predicate": null,
              "subtypes_all": [],
              "subtypes_any": [],
              "supertypes_all": [],
              "tapped": null,
              "token": null,
              "types_all": [
                "creature"
              ],
              "types_any": [],
              "zones": [
                "battlefield"
              ]
            },
            "target_controller": null
          }
        });
        let s24 = parse_grant_declaration_restriction_until_end_spec(6, &n24).expect("grant_declaration_restriction_until_end_of_turn");
        assert_eq!(s24.op, "grant_declaration_restriction_until_end_of_turn");
    }

    #[test]
    fn parses_batch_group_4_25_to_31() {
        let n25 = json!({
          "amount": 1,
          "cards": "$targets",
          "counter": "-1/-1",
          "maximum_targets": 1,
          "op": "place_counters_on_targets",
          "source": "$source"
        });
        let s25 = parse_place_counters_on_targets_spec(6, &n25).expect("place_counters_on_targets");
        assert_eq!(s25.op, "place_counters_on_targets");
        let n26 = json!({
          "card": "$target.0",
          "op": "modify_all_matching_permanents_until_end_of_turn",
          "power": -2,
          "same_name_set_version": 1,
          "toughness": -2
        });
        let s26 = parse_modify_all_matching_permanents_until_end_spec(6, &n26).expect("modify_all_matching_permanents_until_end_of_turn");
        assert_eq!(s26.op, "modify_all_matching_permanents_until_end_of_turn");
        let n27 = json!({
          "action": "vanishing_upkeep",
          "amount": 1,
          "op": "fixed_self_counter_keyword_action",
          "source": "$source"
        });
        let s27 = parse_fixed_self_counter_keyword_action_spec(6, &n27).expect("fixed_self_counter_keyword_action");
        assert_eq!(s27.op, "fixed_self_counter_keyword_action");
        let n28 = json!({
          "card": "$event.damaged_permanent",
          "op": "destroy"
        });
        let s28 = parse_destroy_spec(6, &n28).expect("destroy");
        assert_eq!(s28.op, "destroy");
        let n29 = json!({
          "base_power": null,
          "base_toughness": null,
          "card": "$source.zone_object",
          "keywords": [],
          "op": "apply_source_characteristics_until_end_of_turn",
          "power": 2,
          "set_card_types": null,
          "set_colors": null,
          "set_subtypes": null,
          "toughness": 0
        });
        let s29 = parse_apply_source_characteristics_until_end_o_spec(6, &n29).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s29.op, "apply_source_characteristics_until_end_of_turn");
        let n30 = json!({
          "ability": {
            "ability_id": "ab1",
            "activation_conditions": [],
            "activation_limit": null,
            "builtin_semantic_key": "a1fb1b77-a49f-4447-bbe0-156407f192e2:ability:ab1",
            "choices": [],
            "color_set_mana_output": null,
            "complex_symbols": [],
            "cost_text": "{T}",
            "crew_threshold": null,
            "discard_source": false,
            "dynamic_mana_output": null,
            "effect_text": "Return this creature and target creature you control to their owner's hand.",
            "energy_payment": 0,
            "exile_source": false,
            "fixed_mana_outputs": [],
            "generic_reduction_per_legendary_creature": 0,
            "library_search_types": [],
            "life_payment": 0,
            "line_index": 0,
            "loyalty_delta": null,
            "mana": {
              "B": 0,
              "C": 0,
              "G": 0,
              "GENERIC": 0,
              "R": 0,
              "U": 0,
              "W": 0
            },
            "mana_ability": false,
            "mana_spend_restriction": null,
            "oracle_line": "{T}: Return this creature and target creature you control to their owner's hand.",
            "sacrifice_source": false,
            "schema_version": 1,
            "sorcery_speed": false,
            "tap_source": true,
            "target_schema": null,
            "uncompiled_costs": [],
            "untap_source": false,
            "zones": [
              "battlefield"
            ]
          },
          "event": "activate",
          "handler_id": "activation.catalog.pinned.v1",
          "schema_version": 1
        });
        let s30 = parse_activation_catalog_pinned_v1_spec(6, &n30).expect("activation.catalog.pinned.v1");
        assert_eq!(s30.handler_id, "activation.catalog.pinned.v1");
        let n31 = json!({
          "authored_by": "oracle-ir-v1301",
          "capability_closure_fingerprint": "92d0cc6d5b48309af262bbccc2f9d243875e1f57eb29caa7fd4059d8a69952a5",
          "capability_profile": "commander_review",
          "capability_registry_fingerprint": "d1d7a22166415099100feb9ff9265f47328eb4e3370d28d295aad20a5dcef04a",
          "dependency_trust": "capability_closure_verified",
          "face_id": "front",
          "review_status": "capability_closure_verified",
          "semantic_hash": "2fc290622da6bf60ca97a55e8e45a1bb88b624ed8309262f265466141c2a9b8e",
          "source_oracle_hash": "64e7c5f2a83bd9ac43bfac6105f5f90f5d040dbcdeb6def05d1c7a6400a06169",
          "source_rulings_hash": "9827c547514b37c56e3784dde5b844d144bd398956498deebb4f74032d56dbcd",
          "source_span": {
            "end": 262,
            "line": 1,
            "start": 0
          },
          "template_id": "p2-b3-46-identity-thief-attack-v1"
        });
        let s31 = parse_p2_b3_46_identity_thief_attack_v1_spec(6, &n31).expect("p2-b3-46-identity-thief-attack-v1");
        assert_eq!(s31.template_id, "p2-b3-46-identity-thief-attack-v1");
    }

    #[test]
    fn parses_batch_group_5_32_to_38() {
        let n32 = json!({
          "ability": {
            "ability_id": "ab1",
            "cost_text": "{T}",
            "effect_text": "Add {W}.",
            "life_payment": 0,
            "line_index": 0,
            "mana_cost": {
              "B": 0,
              "C": 0,
              "G": 0,
              "GENERIC": 0,
              "R": 0,
              "U": 0,
              "W": 0
            },
            "modes": [
              {
                "bundle": {
                  "B": 0,
                  "C": 0,
                  "G": 0,
                  "R": 0,
                  "U": 0,
                  "W": 1
                }
              }
            ],
            "oracle_line": "{T}: Add {W}.",
            "sacrifice_source": false,
            "tap_source": true
          },
          "event": "activate",
          "handler_id": "ability.activated.mana.fixed-output.v1",
          "schema_version": 1
        });
        let s32 = parse_ability_activated_mana_fixed_output_v1_32_spec(6, &n32).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s32.handler_id, "ability.activated.mana.fixed-output.v1");
        let n33 = json!({
          "op": "protect_stack_spell_from_counter",
          "schema_version": 1,
          "stack": "$target.0"
        });
        let s33 = parse_protect_stack_spell_from_counter_spec(6, &n33).expect("protect_stack_spell_from_counter");
        assert_eq!(s33.op, "protect_stack_spell_from_counter");
        let n34 = json!({
          "card": "$target.0",
          "characteristics": {
            "offset": 0,
            "quantity": "recipient_mana_value",
            "settings": {
              "card_types": [
                "Artifact",
                "Creature"
              ],
              "colors": null,
              "creature_subtypes": null,
              "keywords": [],
              "remove_all_abilities": false,
              "retain_creature_subtypes": true,
              "retain_types": true,
              "schema_version": 2
            }
          },
          "op": "apply_source_characteristics_until_end_of_turn",
          "schema_version": 16,
          "until_controller_next_turn": true
        });
        let s34 = parse_apply_source_characteristics_until_end_o_34_spec(6, &n34).expect("apply_source_characteristics_until_end_of_turn");
        assert_eq!(s34.op, "apply_source_characteristics_until_end_of_turn");
        let n35 = json!({
          "ability": {
            "ability_id": "ab2",
            "cost_text": "Sacrifice this creature",
            "effect_text": "Add {C}.",
            "life_payment": 0,
            "line_index": 1,
            "mana_cost": {
              "B": 0,
              "C": 0,
              "G": 0,
              "GENERIC": 0,
              "R": 0,
              "U": 0,
              "W": 0
            },
            "modes": [
              {
                "bundle": {
                  "B": 0,
                  "C": 1,
                  "G": 0,
                  "R": 0,
                  "U": 0,
                  "W": 0
                }
              }
            ],
            "oracle_line": "Sacrifice this creature: Add {C}.",
            "sacrifice_source": true,
            "tap_source": false
          },
          "event": "activate",
          "handler_id": "ability.activated.mana.fixed-output.v1",
          "schema_version": 1
        });
        let s35 = parse_ability_activated_mana_fixed_output_v1_35_spec(6, &n35).expect("ability.activated.mana.fixed-output.v1");
        assert_eq!(s35.handler_id, "ability.activated.mana.fixed-output.v1");
        let n36 = json!({
          "amount": {
            "coefficient": 1,
            "kind": "cast_x_effect_amount",
            "schema_version": 1
          },
          "card": "$target.0",
          "counter": "+1/+1",
          "op": "place_counters",
          "source": "$source"
        });
        let s36 = parse_place_counters_36_spec(6, &n36).expect("place_counters");
        assert_eq!(s36.op, "place_counters");
        let n37 = json!({
          "effects": [
            {
              "count": 1,
              "op": "draw",
              "player": "$controller",
              "private": true
            }
          ],
          "op": "offer_optional_effect",
          "player": "$controller"
        });
        let s37 = parse_offer_optional_effect_spec(6, &n37).expect("offer_optional_effect");
        assert_eq!(s37.op, "offer_optional_effect");
        let n38 = json!({
          "characteristics": {
            "ability_fragments": [
              {
                "kind": "granted_triggered",
                "value": {
                  "ability_id": "trigger:front:n1:granted:token:1",
                  "event": "creature.dies.self",
                  "label": "When this token dies, you gain 1 life.",
                  "schema_version": 1,
                  "semantic_key": "a22b8220-b41d-4b58-aa68-2c65ce37c517:trigger:front:n1:granted:token:1"
                }
              }
            ],
            "colors": [
              "B",
              "G"
            ],
            "literal_token_name_version": 1,
            "power": "1",
            "toughness": "1",
            "type_line": "Token Creature — Pest"
          },
          "controller": "$controller",
          "name": "Pest Token",
          "op": "create_token",
          "quantity": 1
        });
        let s38 = parse_create_token_38_spec(6, &n38).expect("create_token");
        assert_eq!(s38.op, "create_token");
    }

    #[test]
    fn parses_batch_group_6_39_to_45() {
        let n39 = json!({
          "characteristics": {
            "activated_ability_profile": "tap_colorless_restricted_v1",
            "display_text": "{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.",
            "literal_token_name_version": 1,
            "type_line": "Token Artifact — Powerstone"
          },
          "controller": "$controller",
          "name": "Powerstone Token",
          "op": "create_token",
          "quantity": 1,
          "tapped": true
        });
        let s39 = parse_create_token_39_spec(6, &n39).expect("create_token");
        assert_eq!(s39.op, "create_token");
        let n40 = json!({
          "action": "attacker_discard_draw",
          "op": "offer_optional_mana_payment",
          "player": "$context.player",
          "schema_version": 41
        });
        let s40 = parse_offer_optional_mana_payment_40_spec(6, &n40).expect("offer_optional_mana_payment");
        assert_eq!(s40.op, "offer_optional_mana_payment");
        let n41 = json!({
          "cards": "$targets",
          "op": "grant_declaration_restriction_until_end_of_turn",
          "restriction": "unblockable"
        });
        let s41 = parse_grant_declaration_restriction_until_end_41_spec(6, &n41).expect("grant_declaration_restriction_until_end_of_turn");
        assert_eq!(s41.op, "grant_declaration_restriction_until_end_of_turn");
        let n42 = json!({
          "event": "characteristics.evaluate",
          "handler_id": "continuous.basic_land_type.fixed-setting.v1",
          "schema_version": 1,
          "setting": {
            "basic_types": [
              "plains"
            ],
            "scope": "all_mountains"
          }
        });
        let s42 = parse_continuous_basic_land_type_fixed_setting_spec(6, &n42).expect("continuous.basic_land_type.fixed-setting.v1");
        assert_eq!(s42.handler_id, "continuous.basic_land_type.fixed-setting.v1");
        let n43 = json!({
          "amount": 1,
          "op": "damage",
          "source": "$source",
          "target": "$target.0"
        });
        let s43 = parse_damage_spec(6, &n43).expect("damage");
        assert_eq!(s43.op, "damage");
        let n44 = json!({
          "amount": 2,
          "card": "$source.zone_object",
          "counter": "+1/+1",
          "op": "place_counters",
          "source": "$source"
        });
        let s44 = parse_place_counters_44_spec(6, &n44).expect("place_counters");
        assert_eq!(s44.op, "place_counters");
        let n45 = json!({
          "event": "characteristics.evaluate",
          "handler_id": "ability.static.storied.v1",
          "schema_version": 1
        });
        let s45 = parse_ability_static_storied_v1_spec(6, &n45).expect("ability.static.storied.v1");
        assert_eq!(s45.handler_id, "ability.static.storied.v1");
    }

}
