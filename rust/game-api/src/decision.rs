//! Rust-owned priority decisions and ephemeral, principal-bound capabilities.

use crate::VerifiedCheckpoint;
use crate::checkpoint_io::{
    is_json_object, pilot_matches, pilot_principal, read_optional_member, sha256_hex,
};
use base64::{Engine, engine::general_purpose::URL_SAFE_NO_PAD};
use ring::rand::{SecureRandom, SystemRandom};
use serde::{Deserialize, Serialize};
use serde_json::value::RawValue;
use std::collections::{BTreeMap, BTreeSet};
use subtle::ConstantTimeEq;

#[derive(Clone, Serialize, Deserialize)]
pub struct PriorityDecision {
    decision_id: String,
    kind: String,
    role: String,
    actors: Vec<String>,
    allowed_actions: Vec<String>,
    payload_by_actor: BTreeMap<String, Box<RawValue>>,
    #[serde(default)]
    simultaneous: bool,
    #[serde(default)]
    responses: BTreeMap<String, Box<RawValue>>,
    #[serde(default)]
    continuation: BTreeMap<String, Box<RawValue>>,
    created_revision: u64,
}

impl PriorityDecision {
    pub fn id(&self) -> &str {
        &self.decision_id
    }

    pub fn actor(&self) -> &str {
        &self.actors[0]
    }

    pub(crate) fn response(&self) -> Option<&RawValue> {
        self.responses.get(self.actor()).map(Box::as_ref)
    }
}

/// Current authority from the game rules. The controller is an active seat,
/// resolved by the server's turn-control owner rather than the client.
#[derive(Clone, Copy)]
pub struct PriorityControl<'a> {
    pub actor_in_game: bool,
    pub controller: Option<&'a str>,
}

pub struct PriorityIssue<'a> {
    pub actor: &'a str,
    pub revision: u64,
    pub allowed_actions: Vec<String>,
    pub payload: Box<RawValue>,
    pub control: PriorityControl<'a>,
}

#[derive(Clone)]
struct Grant {
    principal: String,
    token: String,
    actions: Vec<String>,
}

#[derive(Clone)]
pub struct PriorityDecisions {
    counter: u64,
    pending: Option<PriorityDecision>,
    offers: Vec<PriorityOffer>,
    grants: Vec<Grant>,
}

pub struct PriorityGrant<'a> {
    pub decision_id: &'a str,
    pub actor: &'a str,
    pub token: &'a str,
    pub legal_action_ids: Vec<&'a str>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum DecisionError {
    PendingDecision,
    UnsupportedDecision,
    InvalidCounter,
    InvalidCatalog,
    EntropyUnavailable,
    Unauthorized,
    InvalidResponse,
}

#[derive(Deserialize, Clone)]
struct PriorityOffer {
    id: String,
    action: String,
    #[serde(flatten)]
    fields: BTreeMap<String, serde_json::Value>,
}

#[derive(Deserialize)]
struct PriorityHints {
    legal: Option<LegalActions>,
    legal_actions: Option<Vec<PriorityOffer>>,
}

#[derive(Deserialize)]
struct LegalActions {
    actions: Option<Vec<PriorityOffer>>,
}

impl PriorityDecisions {
    pub fn new(counter: u64) -> Self {
        Self {
            counter,
            pending: None,
            offers: Vec::new(),
            grants: Vec::new(),
        }
    }

    pub fn from_checkpoint(
        checkpoint: &VerifiedCheckpoint,
        control: PriorityControl<'_>,
    ) -> Result<Self, DecisionError> {
        #[derive(Deserialize, Default)]
        struct RefCounters {
            #[serde(default)]
            decision: u64,
        }
        let counters: RefCounters = read_optional_member(checkpoint, "ref_counters")
            .map_err(|_| DecisionError::InvalidCounter)?
            .unwrap_or_default();
        let pending: Option<PriorityDecision> =
            read_optional_member(checkpoint, "pending_decision")
                .map_err(|_| DecisionError::UnsupportedDecision)?
                .flatten();
        let mut owner = Self::new(counters.decision);
        if let Some(decision) = pending {
            if decision.kind != "priority"
                || decision.role != "pilot"
                || decision.actors.len() != 1
                || decision.actors[0].is_empty()
                || decision.simultaneous
            {
                return Err(DecisionError::UnsupportedDecision);
            }
            owner.install(decision, control)?;
        }
        Ok(owner)
    }

    pub fn counter(&self) -> u64 {
        self.counter
    }

    pub fn pending(&self) -> Option<&PriorityDecision> {
        self.pending.as_ref()
    }

    pub(crate) fn pending_principals(&self, control: PriorityControl<'_>) -> Vec<&str> {
        self.grants.iter().filter(|grant| self.live_grant(&grant.principal, control).is_some())
            .map(|grant| grant.principal.as_str()).collect()
    }

    pub(crate) fn offer(
        &self,
        principal: &str,
        action_id: &str,
        control: PriorityControl<'_>,
    ) -> Option<(&str, &BTreeMap<String, serde_json::Value>)> {
        let grant = self.live_grant(principal, control)?;
        self.offers
            .iter()
            .find(|offer| offer.id == action_id && grant.actions.contains(&offer.action))
            .map(|offer| (offer.action.as_str(), &offer.fields))
    }

    pub(crate) fn has_activation_stop(&self, action_id: &str) -> bool {
        self.offers.iter().any(|offer| {
            offer.id == action_id
                && offer.action == "activate"
                && offer
                    .fields
                    .get("mana_ability")
                    .and_then(serde_json::Value::as_bool)
                    != Some(true)
        })
    }

    pub(crate) fn checkpoint_capabilities(&self) -> Vec<CheckpointCapability<'_>> {
        let Some(decision) = self.pending.as_ref() else {
            return Vec::new();
        };
        let mut capabilities: Vec<_> = self
            .grants
            .iter()
            .map(|grant| CheckpointCapability {
                id: capability_id(&grant.token),
                decision_id: decision.id(),
                principal: &grant.principal,
                actor: decision.actor(),
            })
            .collect();
        capabilities.sort_unstable_by(|left, right| {
            (left.principal, &left.id).cmp(&(right.principal, &right.id))
        });
        capabilities
    }

    pub(crate) fn journal_context(
        &self,
        principal: &str,
        control: PriorityControl<'_>,
    ) -> Result<PriorityJournalDecision, DecisionError> {
        let pending = self.pending.as_ref().ok_or(DecisionError::Unauthorized)?;
        let grant = self
            .live_grant(principal, control)
            .ok_or(DecisionError::Unauthorized)?;
        let mut context: serde_json::Map<String, serde_json::Value> = pending
            .payload_by_actor
            .get(pending.actor())
            .map(|value| serde_json::from_str(value.get()))
            .transpose()
            .map_err(|_| DecisionError::InvalidCatalog)?
            .unwrap_or_default();
        let should_strip_concede = pending
            .allowed_actions
            .iter()
            .any(|name| is_concede_action(name))
            && !grant.actions.iter().any(|name| is_concede_action(name));
        if should_strip_concede {
            let retain_allowed = |action: &serde_json::Value| {
                action["action"]
                    .as_str()
                    .is_none_or(|name| !is_concede_action(name))
            };
            let legal = context
                .entry("legal")
                .or_insert_with(|| serde_json::json!({}));
            if legal.is_null() {
                *legal = serde_json::json!({});
            }
            let legal = legal.as_object_mut().ok_or(DecisionError::InvalidCatalog)?;
            let actions = legal
                .entry("actions")
                .or_insert_with(|| serde_json::json!([]));
            actions
                .as_array_mut()
                .ok_or(DecisionError::InvalidCatalog)?
                .retain(retain_allowed);
            if let Some(legacy_actions) = context.get_mut("legal_actions")
                && !legacy_actions.is_null()
            {
                legacy_actions
                    .as_array_mut()
                    .ok_or(DecisionError::InvalidCatalog)?
                    .retain(retain_allowed);
            }
        }
        let alternatives = context
            .get("legal")
            .and_then(|legal| legal["actions"].as_array())
            .filter(|actions| !actions.is_empty())
            .or_else(|| {
                context
                    .get("legal_actions")
                    .and_then(|actions| actions.as_array())
                    .filter(|actions| !actions.is_empty())
            })
            .cloned()
            .unwrap_or_else(|| {
                grant
                    .actions
                    .iter()
                    .map(|name| serde_json::json!({"id":name,"action":name}))
                    .collect()
            });
        Ok(PriorityJournalDecision {
            capability_id: capability_id(&grant.token),
            context,
            alternatives,
        })
    }

    pub fn issue(&mut self, request: PriorityIssue<'_>) -> Result<(), DecisionError> {
        if self.pending.is_some() {
            return Err(DecisionError::PendingDecision);
        }
        if request.actor.is_empty() || !request.control.actor_in_game {
            return Err(DecisionError::Unauthorized);
        }
        if request.allowed_actions.iter().any(|action| action.is_empty()) {
            return Err(DecisionError::InvalidCatalog);
        }
        let next = self
            .counter
            .checked_add(1)
            .ok_or(DecisionError::InvalidCounter)?;
        let decision = PriorityDecision {
            decision_id: format!("D{next}"),
            kind: "priority".into(),
            role: "pilot".into(),
            actors: vec![request.actor.into()],
            allowed_actions: request.allowed_actions,
            payload_by_actor: BTreeMap::from([(request.actor.into(), request.payload)]),
            simultaneous: false,
            responses: BTreeMap::new(),
            continuation: BTreeMap::new(),
            created_revision: request.revision,
        };
        self.install(decision, request.control)?;
        self.counter = next;
        Ok(())
    }

    pub fn grant_for(
        &self,
        principal: &str,
        control: PriorityControl<'_>,
    ) -> Option<PriorityGrant<'_>> {
        let decision = self.pending.as_ref()?;
        let grant = self.live_grant(principal, control)?;
        Some(PriorityGrant {
            decision_id: decision.id(),
            actor: decision.actor(),
            token: &grant.token,
            legal_action_ids: self
                .offers
                .iter()
                .filter(|offer| grant.actions.contains(&offer.action))
                .map(|offer| offer.id.as_str())
                .collect(),
        })
    }

    /// Consume the scoped capability and finish the single-seat priority window.
    /// The serialized game owner publishes this decision with the rule result.
    pub fn respond_and_close(
        &mut self,
        principal: &str,
        token: &str,
        action_id: &str,
        payload: &RawValue,
        control: PriorityControl<'_>,
    ) -> Result<PriorityDecision, DecisionError> {
        let decision = self.pending.as_ref().ok_or(DecisionError::Unauthorized)?;
        let grant = self
            .live_grant(principal, control)
            .ok_or(DecisionError::Unauthorized)?;
        if token.is_empty() || !bool::from(grant.token.as_bytes().ct_eq(token.as_bytes())) {
            return Err(DecisionError::Unauthorized);
        }
        let offer = self
            .offers
            .iter()
            .find(|offer| offer.id == action_id && grant.actions.contains(&offer.action))
            .ok_or(DecisionError::Unauthorized)?;
        if is_concede_action(&offer.action) && !pilot_matches(principal, decision.actor()) {
            return Err(DecisionError::Unauthorized);
        }
        if !is_json_object(payload.get()) {
            return Err(DecisionError::InvalidResponse);
        }
        let mut response: BTreeMap<String, Box<RawValue>> =
            serde_json::from_str(payload.get()).map_err(|_| DecisionError::InvalidResponse)?;
        if response.get("action").is_some_and(|action| {
            serde_json::from_str::<String>(action.get()).ok().as_deref()
                != Some(offer.action.as_str())
        }) {
            return Err(DecisionError::InvalidResponse);
        }
        response.insert(
            "action".into(),
            serde_json::value::to_raw_value(&offer.action)
                .map_err(|_| DecisionError::InvalidResponse)?,
        );
        let response = serde_json::value::to_raw_value(&response)
            .map_err(|_| DecisionError::InvalidResponse)?;
        let mut decision = self.pending.take().expect("authorized decision is pending");
        decision
            .responses
            .insert(decision.actors[0].clone(), response);
        self.offers.clear();
        self.grants.clear();
        Ok(decision)
    }

    fn install(
        &mut self,
        decision: PriorityDecision,
        control: PriorityControl<'_>,
    ) -> Result<(), DecisionError> {
        let actor = decision.actor();
        let hints = if let Some(payload) = decision.payload_by_actor.get(actor) {
            serde_json::from_str::<PriorityHints>(payload.get())
                .map_err(|_| DecisionError::InvalidCatalog)?
        } else {
            PriorityHints {
                legal: None,
                legal_actions: None,
            }
        };
        let offers = hints
            .legal
            .and_then(|legal| legal.actions)
            .filter(|offers| !offers.is_empty())
            .or_else(|| hints.legal_actions.filter(|offers| !offers.is_empty()))
            .unwrap_or_else(|| {
                decision
                    .allowed_actions
                    .iter()
                    .map(|action| PriorityOffer {
                        id: action.clone(),
                        action: action.clone(),
                        fields: BTreeMap::new(),
                    })
                    .collect()
            });
        let mut seen_offer_ids = BTreeSet::new();
        for offer in &offers {
            if offer.id.is_empty()
                || offer.action.is_empty()
                || !seen_offer_ids.insert(offer.id.as_str())
            {
                return Err(DecisionError::InvalidCatalog);
            }
        }
        let mut grants = Vec::new();
        if control.actor_in_game && !decision.responses.contains_key(actor) {
            let controlling_seat = control
                .controller
                .filter(|seat| !seat.is_empty() && *seat != actor)
                .unwrap_or(actor);
            let delegated = controlling_seat != actor
                && decision
                    .allowed_actions
                    .iter()
                    .any(|action| is_concede_action(action));
            let controller_actions: Vec<String> = decision
                .allowed_actions
                .iter()
                .filter(|action| !delegated || !is_concede_action(action))
                .cloned()
                .collect();
            if !controller_actions.is_empty() {
                grants.push(mint(controlling_seat, controller_actions, &grants)?);
            }
            if delegated {
                let concede_actions: Vec<String> = decision
                    .allowed_actions
                    .iter()
                    .filter(|action| is_concede_action(action))
                    .cloned()
                    .collect();
                grants.push(mint(actor, concede_actions, &grants)?);
            }
        }
        self.pending = Some(decision);
        self.offers = offers;
        self.grants = grants;
        Ok(())
    }

    fn live_grant(&self, principal: &str, control: PriorityControl<'_>) -> Option<&Grant> {
        let actor = self.pending.as_ref()?.actor();
        if !control.actor_in_game
            || !(pilot_matches(principal, actor)
                || control
                    .controller
                    .is_some_and(|seat| !seat.is_empty() && pilot_matches(principal, seat)))
        {
            return None;
        }
        self.grants
            .iter()
            .find(|grant| grant.principal == principal)
    }
}

#[derive(Serialize)]
pub(crate) struct CheckpointCapability<'a> {
    id: String,
    decision_id: &'a str,
    principal: &'a str,
    actor: &'a str,
}

pub(crate) struct PriorityJournalDecision {
    pub capability_id: String,
    pub context: serde_json::Map<String, serde_json::Value>,
    pub alternatives: Vec<serde_json::Value>,
}

fn capability_id(token: &str) -> String {
    sha256_hex(token.as_bytes())
}

pub(crate) fn is_concede_action(action: &str) -> bool {
    matches!(action, "concede" | "concede_self")
}

#[cfg(feature = "native-game")]
#[allow(dead_code)]
pub(crate) mod domains {
    use super::is_concede_action;
    use crate::checkpoint_io::pilot_matches;
    use _np_rules_native::game::artifacts::{CardType, CastMethod, Keyword};
    use _np_rules_native::game::events::ReplacementResumeKind;
    use serde::{
        Deserialize,
        de::{self, MapAccess, Visitor},
    };
    use serde_json::{Map, Value, value::RawValue};
    use std::{
        collections::{BTreeMap, BTreeSet},
        fmt,
    };

    #[derive(Debug, Clone, PartialEq, Eq)]
    pub(crate) enum DomainValidationError {
        MalformedPayload(&'static str),
        DuplicateEntry(&'static str),
        Overlap(&'static str),
        OutOfDomain(&'static str),
        CountOutOfBounds {
            domain: &'static str,
            actual: usize,
            expected: String,
        },
        TotalOutOfBounds {
            domain: &'static str,
            actual: u64,
            expected: String,
        },
        Unauthorized(&'static str),
        InvalidPayment(&'static str),
        Overflow(&'static str),
    }

    impl fmt::Display for DomainValidationError {
        fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
            match self {
                Self::MalformedPayload(msg)
                | Self::DuplicateEntry(msg)
                | Self::Overlap(msg)
                | Self::OutOfDomain(msg)
                | Self::Unauthorized(msg)
                | Self::InvalidPayment(msg)
                | Self::Overflow(msg) => out.write_str(msg),
                Self::CountOutOfBounds {
                    domain,
                    actual,
                    expected,
                } => write!(out, "{domain}: got {actual}, expected {expected}"),
                Self::TotalOutOfBounds {
                    domain,
                    actual,
                    expected,
                } => write!(out, "{domain}: total {actual}, expected {expected}"),
            }
        }
    }

    impl std::error::Error for DomainValidationError {}

    pub(crate) fn is_canonical_uint(raw: &str) -> bool {
        raw == "0"
            || (!raw.is_empty()
                && !raw.starts_with('0')
                && raw.bytes().all(|byte| byte.is_ascii_digit()))
    }

    /// Parse canonical indexed cost slots (`cost_0`, `cost_1`, ...), including Escape exile slots.
    pub(crate) fn parse_cost_slot_index(id: &str) -> Option<usize> {
        let suffix = id.strip_prefix("cost_")?;
        if !is_canonical_uint(suffix) {
            return None;
        }
        suffix.parse::<usize>().ok()
    }

    pub(crate) fn is_cost_slot(id: &str) -> bool {
        parse_cost_slot_index(id).is_some()
    }

    #[derive(Debug, Clone, Copy, PartialEq, Eq)]
    pub(crate) enum AttackAimRole {
        Planeswalker,
        Battle,
    }

    impl AttackAimRole {
        pub(crate) fn as_str(self) -> &'static str {
            match self {
                Self::Planeswalker => "planeswalker",
                Self::Battle => "battle",
            }
        }

        pub(crate) fn display_label(self) -> &'static str {
            match self {
                Self::Planeswalker => "Planeswalker",
                Self::Battle => "Battle",
            }
        }
    }

    #[derive(Debug, Clone, PartialEq, Eq)]
    pub(crate) struct ParsedAttackAim {
        pub(crate) object_id: String,
        pub(crate) incarnation: u32,
        pub(crate) role: AttackAimRole,
    }

    /// Parse canonical dual-role attack aim IDs (`aim:<id>:<incarnation>:<role>`).
    pub(crate) fn parse_attack_aim_id(value: &str) -> Option<ParsedAttackAim> {
        let rest = value.strip_prefix("aim:")?;
        let mut parts = rest.split(':');
        let object_id = parts.next()?;
        let incarnation_raw = parts.next()?;
        let role_raw = parts.next()?;
        if parts.next().is_some() {
            return None;
        }
        if !is_canonical_uint(object_id) || !is_canonical_uint(incarnation_raw) {
            return None;
        }
        let incarnation = incarnation_raw.parse::<u32>().ok()?;
        let role = match role_raw {
            "planeswalker" => AttackAimRole::Planeswalker,
            "battle" => AttackAimRole::Battle,
            _ => return None,
        };
        let parsed = ParsedAttackAim {
            object_id: object_id.to_owned(),
            incarnation,
            role,
        };
        (format!("aim:{}:{}:{}", parsed.object_id, parsed.incarnation, parsed.role.as_str())
            == value)
            .then_some(parsed)
    }

    #[derive(Debug, Clone, PartialEq, Eq)]
    pub(crate) struct ModeSelectionBounds {
        pub(crate) min: usize,
        pub(crate) max: usize,
        pub(crate) legal_counts: Vec<usize>,
    }

    impl ModeSelectionBounds {
        pub(crate) fn from_schema(schema: &Map<String, Value>) -> Option<Self> {
            let mode_count = schema.get("mode_count").and_then(Value::as_u64).and_then(|v| usize::try_from(v).ok());
            let mut legal_counts = Vec::new();
            if let Some(arr) = schema.get("legal_mode_counts").and_then(Value::as_array) {
                for entry in arr {
                    let count = entry.as_u64().and_then(|v| usize::try_from(v).ok())?;
                    legal_counts.push(count);
                }
            }
            let raw_min = schema
                .get("min_modes")
                .and_then(Value::as_u64)
                .and_then(|v| usize::try_from(v).ok())
                .or(mode_count);
            let raw_max = schema
                .get("max_modes")
                .and_then(Value::as_u64)
                .and_then(|v| usize::try_from(v).ok())
                .or(mode_count);
            if raw_min.is_none() && raw_max.is_none() && legal_counts.is_empty() {
                return None;
            }
            let min = raw_min.unwrap_or_else(|| legal_counts.iter().copied().min().unwrap_or(1));
            let max = raw_max.unwrap_or_else(|| legal_counts.iter().copied().max().unwrap_or(min));
            Some(Self {
                min,
                max,
                legal_counts,
            })
        }
    }

    pub(crate) fn validate_mode_selection(
        bounds: &ModeSelectionBounds,
        selected: &[String],
        allowed: &BTreeSet<String>,
    ) -> Result<(), DomainValidationError> {
        if bounds.min > bounds.max {
            return Err(DomainValidationError::MalformedPayload(
                "Invalid mode bounds: min exceeds max",
            ));
        }
        let mut seen = BTreeSet::new();
        for mode in selected {
            if !seen.insert(mode.as_str()) {
                return Err(DomainValidationError::DuplicateEntry(
                    "Choose each mode occurrence at most once",
                ));
            }
            if !allowed.contains(mode) {
                return Err(DomainValidationError::OutOfDomain(
                    "Selected mode is outside the issued catalog",
                ));
            }
        }
        let count = selected.len();
        if !bounds.legal_counts.is_empty() {
            if !bounds.legal_counts.contains(&count) {
                return Err(DomainValidationError::CountOutOfBounds {
                    domain: "mode selection",
                    actual: count,
                    expected: format!("one of {:?}", bounds.legal_counts),
                });
            }
            return Ok(());
        }
        if count < bounds.min || count > bounds.max {
            return Err(DomainValidationError::CountOutOfBounds {
                domain: "mode selection",
                actual: count,
                expected: format!("{}..={}", bounds.min, bounds.max),
            });
        }
        Ok(())
    }

    pub(crate) fn validate_cost_slots(
        slots: &BTreeMap<String, Vec<String>>,
        domains: &BTreeMap<String, (usize, usize, BTreeSet<String>)>,
    ) -> Result<(), DomainValidationError> {
        for (slot_id, selected) in slots {
            if !is_cost_slot(slot_id) {
                return Err(DomainValidationError::MalformedPayload(
                    "Invalid indexed cost slot identifier",
                ));
            }
            let (min, max, allowed) = domains.get(slot_id).ok_or(
                DomainValidationError::OutOfDomain("Cost slot is outside the issued catalog"),
            )?;
            validate_unique_refs("cost slot", selected, allowed, *min, *max)?;
        }
        for (slot_id, (min, _, _)) in domains {
            if *min > 0 && !slots.contains_key(slot_id) {
                return Err(DomainValidationError::CountOutOfBounds {
                    domain: "cost slot",
                    actual: 0,
                    expected: format!("at least {min}"),
                });
            }
        }
        Ok(())
    }

    #[derive(Debug, Clone, Copy, PartialEq, Eq)]
    pub(crate) enum LibraryPartitionKind {
        Scry,
        Surveil,
        Explore,
    }

    impl LibraryPartitionKind {
        pub(crate) fn slot_pair(self) -> (&'static str, &'static str) {
            match self {
                Self::Scry => ("scry_top", "scry_bottom"),
                Self::Surveil => ("surveil_top", "surveil_graveyard"),
                Self::Explore => ("explore_top", "explore_graveyard"),
            }
        }

        pub(crate) fn lane_keys(self) -> (&'static str, &'static str) {
            match self {
                Self::Scry => ("top", "bottom"),
                Self::Surveil | Self::Explore => ("top", "graveyard"),
            }
        }
    }

    pub(crate) fn validate_library_partition(
        _kind: LibraryPartitionKind,
        lane_a: &[String],
        lane_b: &[String],
        issued: &BTreeSet<String>,
    ) -> Result<(), DomainValidationError> {
        let mut seen = BTreeSet::new();
        for card in lane_a {
            if !issued.contains(card) {
                return Err(DomainValidationError::OutOfDomain(
                    "Partition card is outside the issued candidates",
                ));
            }
            if !seen.insert(card.as_str()) {
                return Err(DomainValidationError::DuplicateEntry(
                    "Duplicate card in first library partition lane",
                ));
            }
        }
        for card in lane_b {
            if !issued.contains(card) {
                return Err(DomainValidationError::OutOfDomain(
                    "Partition card is outside the issued candidates",
                ));
            }
            if lane_a.iter().any(|entry| entry == card) {
                return Err(DomainValidationError::Overlap(
                    "Card cannot appear in both library partition lanes",
                ));
            }
            if !seen.insert(card.as_str()) {
                return Err(DomainValidationError::DuplicateEntry(
                    "Duplicate card in second library partition lane",
                ));
            }
        }
        if seen.len() != issued.len() {
            return Err(DomainValidationError::CountOutOfBounds {
                domain: "library partition",
                actual: seen.len(),
                expected: format!("exact coverage of {} cards", issued.len()),
            });
        }
        Ok(())
    }

    pub(crate) fn validate_search_selection(
        selected: &[String],
        issued: &BTreeSet<String>,
        min: usize,
        max: usize,
    ) -> Result<(), DomainValidationError> {
        validate_unique_refs("search", selected, issued, min, max)
    }

    #[derive(Debug, Clone, Copy, PartialEq, Eq)]
    pub(crate) enum ChooseCardsApnapOp {
        Discard,
        Sacrifice,
        HandInspect,
    }

    pub(crate) fn validate_choose_cards_apnap(
        _op: ChooseCardsApnapOp,
        authorized_actor: &str,
        principal: &str,
        selected: &[String],
        issued: &BTreeSet<String>,
        min: usize,
        max: usize,
    ) -> Result<(), DomainValidationError> {
        if authorized_actor.is_empty() || !pilot_matches(principal, authorized_actor) {
            return Err(DomainValidationError::Unauthorized(
                "Caller is not authorized to answer this APNAP selection",
            ));
        }
        validate_unique_refs("choose_cards_apnap", selected, issued, min, max)
    }

    pub(crate) fn validate_battle_protector(
        selected_seats: &[String],
        eligible_seats: &BTreeSet<String>,
        active_seats: &BTreeSet<String>,
    ) -> Result<String, DomainValidationError> {
        let [seat] = selected_seats else {
            return Err(DomainValidationError::CountOutOfBounds {
                domain: "battle_protector",
                actual: selected_seats.len(),
                expected: "exactly 1".into(),
            });
        };
        if seat.is_empty() || !eligible_seats.contains(seat) || !active_seats.contains(seat) {
            return Err(DomainValidationError::OutOfDomain(
                "Selected battle protector is not an eligible active player",
            ));
        }
        Ok(seat.clone())
    }

    struct UniqueRawMap(BTreeMap<String, Box<RawValue>>);

    impl<'de> Deserialize<'de> for UniqueRawMap {
        fn deserialize<D: serde::Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
            struct UniqueMapVisitor;

            impl<'de> Visitor<'de> for UniqueMapVisitor {
                type Value = UniqueRawMap;

                fn expecting(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
                    formatter.write_str("a JSON object with unique keys")
                }

                fn visit_map<A: MapAccess<'de>>(self, mut access: A) -> Result<Self::Value, A::Error> {
                    let mut map = BTreeMap::new();
                    while let Some((key, value)) = access.next_entry::<String, Box<RawValue>>()? {
                        if map.insert(key, value).is_some() {
                            return Err(de::Error::custom("duplicate key in allocation map"));
                        }
                    }
                    Ok(UniqueRawMap(map))
                }
            }

            deserializer.deserialize_map(UniqueMapVisitor)
        }
    }

    /// Parse and validate an allocated damage/counter JSON object. Rejects duplicate
    /// keys, non-integer/negative/leading-zero amounts, out-of-domain recipients, and overflow.
    pub(crate) fn validate_allocated_amounts(
        raw_json: &str,
        allowed_targets: &BTreeSet<String>,
        min_per_target: u64,
        min_total: u64,
        max_total: u64,
    ) -> Result<BTreeMap<String, u64>, DomainValidationError> {
        if min_total > max_total {
            return Err(DomainValidationError::MalformedPayload(
                "Invalid allocation total bounds",
            ));
        }
        let UniqueRawMap(entries) = serde_json::from_str(raw_json)
            .map_err(|_| DomainValidationError::MalformedPayload("Invalid allocation object"))?;
        let mut parsed = BTreeMap::new();
        let mut total = 0_u64;
        for (target, raw_amount) in entries {
            if !allowed_targets.contains(&target) {
                return Err(DomainValidationError::OutOfDomain(
                    "Allocation recipient is outside the issued domain",
                ));
            }
            let text = raw_amount.get().trim();
            if !is_canonical_uint(text) {
                return Err(DomainValidationError::MalformedPayload(
                    "Allocation amount must be a canonical non-negative integer",
                ));
            }
            let amount = text.parse::<u64>().map_err(|_| {
                DomainValidationError::Overflow("Allocation amount overflows u64")
            })?;
            if amount < min_per_target {
                return Err(DomainValidationError::TotalOutOfBounds {
                    domain: "allocation recipient",
                    actual: amount,
                    expected: format!("at least {min_per_target}"),
                });
            }
            total = total.checked_add(amount).ok_or(DomainValidationError::Overflow(
                "Allocation total overflows u64",
            ))?;
            parsed.insert(target, amount);
        }
        if total < min_total || total > max_total {
            return Err(DomainValidationError::TotalOutOfBounds {
                domain: "allocation total",
                actual: total,
                expected: format!("{min_total}..={max_total}"),
            });
        }
        Ok(parsed)
    }

    #[derive(Debug, Default, Clone, PartialEq, Eq)]
    pub(crate) struct ManaPayment {
        pub(crate) white: u64,
        pub(crate) blue: u64,
        pub(crate) black: u64,
        pub(crate) red: u64,
        pub(crate) green: u64,
        pub(crate) colorless: u64,
        pub(crate) generic: u64,
    }

    impl ManaPayment {
        pub(crate) fn total(&self) -> Result<u64, DomainValidationError> {
            [
                self.white,
                self.blue,
                self.black,
                self.red,
                self.green,
                self.colorless,
                self.generic,
            ]
            .into_iter()
            .try_fold(0_u64, |acc, amount| {
                acc.checked_add(amount)
                    .ok_or(DomainValidationError::Overflow("Mana payment overflows u64"))
            })
        }

        pub(crate) fn colored_total(&self) -> Result<u64, DomainValidationError> {
            [
                self.white,
                self.blue,
                self.black,
                self.red,
                self.green,
                self.colorless,
            ]
            .into_iter()
            .try_fold(0_u64, |acc, amount| {
                acc.checked_add(amount)
                    .ok_or(DomainValidationError::Overflow("Mana payment overflows u64"))
            })
        }

        pub(crate) fn covers(&self, required: &Self) -> Result<bool, DomainValidationError> {
            if self.white < required.white
                || self.blue < required.blue
                || self.black < required.black
                || self.red < required.red
                || self.green < required.green
                || self.colorless < required.colorless
            {
                return Ok(false);
            }
            let leftover = (self.white - required.white)
                .checked_add(self.blue - required.blue)
                .and_then(|v| v.checked_add(self.black - required.black))
                .and_then(|v| v.checked_add(self.red - required.red))
                .and_then(|v| v.checked_add(self.green - required.green))
                .and_then(|v| v.checked_add(self.colorless - required.colorless))
                .and_then(|v| v.checked_add(self.generic))
                .ok_or(DomainValidationError::Overflow("Mana payment overflows u64"))?;
            Ok(leftover >= required.generic)
        }
    }

    pub(crate) fn parse_mana_payment(
        raw: &Value,
    ) -> Result<ManaPayment, DomainValidationError> {
        let obj = raw.as_object().ok_or(DomainValidationError::InvalidPayment(
            "Mana payment must be an object",
        ))?;
        let mut payment = ManaPayment::default();
        for (key, value) in obj {
            let amount = value.as_u64().ok_or(DomainValidationError::InvalidPayment(
                "Mana payment amounts must be non-negative integers",
            ))?;
            match key.as_str() {
                "W" => payment.white = amount,
                "U" => payment.blue = amount,
                "B" => payment.black = amount,
                "R" => payment.red = amount,
                "G" => payment.green = amount,
                "C" => payment.colorless = amount,
                "generic" => payment.generic = amount,
                _ => {
                    return Err(DomainValidationError::InvalidPayment(
                        "Mana payment contains an unknown symbol",
                    ));
                }
            }
        }
        let _ = payment.total()?;
        Ok(payment)
    }

    /// Validate optional payment / Ward / kicker / entry-life choices.
    /// Declining rejects attached payment fields; accepting verifies coverage.
    pub(crate) fn validate_optional_payment(
        choice: &str,
        accept_id: &str,
        decline_id: &str,
        mana_payload: Option<&Value>,
        required_cost: Option<&ManaPayment>,
    ) -> Result<bool, DomainValidationError> {
        if choice == decline_id {
            if mana_payload.is_some_and(|v| !v.is_null()) {
                return Err(DomainValidationError::InvalidPayment(
                    "Declined optional payment must not include mana payment data",
                ));
            }
            return Ok(false);
        }
        if choice != accept_id {
            return Err(DomainValidationError::OutOfDomain(
                "Optional payment option is outside the issued choices",
            ));
        }
        if let Some(required) = required_cost {
            let raw = mana_payload.ok_or(DomainValidationError::InvalidPayment(
                "Accepted optional payment is missing mana payment data",
            ))?;
            let paid = parse_mana_payment(raw)?;
            if !paid.covers(required)? {
                return Err(DomainValidationError::InvalidPayment(
                    "Mana payment does not cover the required cost",
                ));
            }
        } else if let Some(raw) = mana_payload {
            let _ = parse_mana_payment(raw)?;
        }
        Ok(true)
    }

    pub(crate) fn validate_attack_tax(
        attackers: &[String],
        legal_attackers: &BTreeSet<String>,
        flat_generic: u64,
        per_attacker_generic: u64,
        payment: Option<&Value>,
    ) -> Result<u64, DomainValidationError> {
        let mut seen = BTreeSet::new();
        for attacker in attackers {
            if !legal_attackers.contains(attacker) {
                return Err(DomainValidationError::OutOfDomain(
                    "Taxed attacker is outside the legal attacker set",
                ));
            }
            if !seen.insert(attacker.as_str()) {
                return Err(DomainValidationError::DuplicateEntry(
                    "Duplicate attacker in attack tax declaration",
                ));
            }
        }
        if attackers.is_empty() {
            return Ok(0);
        }
        let variable = per_attacker_generic
            .checked_mul(attackers.len() as u64)
            .ok_or(DomainValidationError::Overflow("Attack tax overflows u64"))?;
        let due = flat_generic
            .checked_add(variable)
            .ok_or(DomainValidationError::Overflow("Attack tax overflows u64"))?;
        if due > 0 {
            let raw = payment.ok_or(DomainValidationError::InvalidPayment(
                "Attack tax payment is required for declared attackers",
            ))?;
            let paid = parse_mana_payment(raw)?;
            let required = ManaPayment {
                generic: due,
                ..ManaPayment::default()
            };
            if !paid.covers(&required)? {
                return Err(DomainValidationError::InvalidPayment(
                    "Attack tax payment does not cover the required total",
                ));
            }
        }
        Ok(due)
    }

    pub(crate) fn validate_equip_grant(
        source: &str,
        target: &str,
        legal_sources: &BTreeSet<String>,
        legal_targets: &BTreeSet<String>,
    ) -> Result<(), DomainValidationError> {
        if source.is_empty() || !legal_sources.contains(source) {
            return Err(DomainValidationError::OutOfDomain(
                "Equip grant source is outside the issued equipment set",
            ));
        }
        if target.is_empty() || !legal_targets.contains(target) {
            return Err(DomainValidationError::OutOfDomain(
                "Equip grant target is outside the issued creature set",
            ));
        }
        if source == target {
            return Err(DomainValidationError::MalformedPayload(
                "Equipment cannot equip itself",
            ));
        }
        Ok(())
    }

    pub(crate) fn validate_block_only(
        assignments: &BTreeMap<String, Vec<String>>,
        allowed_attackers_by_blocker: &BTreeMap<String, BTreeSet<String>>,
    ) -> Result<(), DomainValidationError> {
        for (blocker, attackers) in assignments {
            let allowed = allowed_attackers_by_blocker.get(blocker).ok_or(
                DomainValidationError::OutOfDomain(
                    "Blocker is outside the issued BlockOnly restriction map",
                ),
            )?;
            let mut seen = BTreeSet::new();
            for attacker in attackers {
                if !seen.insert(attacker.as_str()) {
                    return Err(DomainValidationError::DuplicateEntry(
                        "Duplicate attacker in blocker assignment",
                    ));
                }
                if !allowed.contains(attacker) {
                    return Err(DomainValidationError::OutOfDomain(
                        "Blocker cannot block this attacker under BlockOnly restriction",
                    ));
                }
            }
        }
        Ok(())
    }

    pub(crate) fn parse_replacement_id(id: &str) -> Option<usize> {
        let suffix = id.strip_prefix("replacement:")?;
        if !is_canonical_uint(suffix) {
            return None;
        }
        suffix.parse::<usize>().ok()
    }

    pub(crate) fn validate_replacement_choice(
        id: &str,
        count: usize,
        allow_zone_tokens: bool,
    ) -> Result<(), DomainValidationError> {
        if allow_zone_tokens && matches!(id, "normal" | "command") {
            return Ok(());
        }
        let index = parse_replacement_id(id).ok_or(DomainValidationError::MalformedPayload(
            "Invalid replacement identifier",
        ))?;
        if index >= count {
            return Err(DomainValidationError::OutOfDomain(
                "Replacement choice is outside the offered set",
            ));
        }
        Ok(())
    }

    pub(crate) fn validate_replacement_order(
        order: &[String],
        count: usize,
    ) -> Result<Vec<usize>, DomainValidationError> {
        if order.len() != count {
            return Err(DomainValidationError::CountOutOfBounds {
                domain: "replacement order",
                actual: order.len(),
                expected: format!("exact permutation of {count}"),
            });
        }
        let mut seen = BTreeSet::new();
        let mut indices = Vec::with_capacity(count);
        for id in order {
            let index = parse_replacement_id(id).ok_or(DomainValidationError::MalformedPayload(
                "Invalid replacement identifier in ordering",
            ))?;
            if index >= count {
                return Err(DomainValidationError::OutOfDomain(
                    "Replacement identifier is outside the offered set",
                ));
            }
            if !seen.insert(index) {
                return Err(DomainValidationError::DuplicateEntry(
                    "Duplicate replacement in ordering",
                ));
            }
            indices.push(index);
        }
        Ok(indices)
    }

    pub(crate) fn check_concede_permission(
        action: &str,
        principal: &str,
        actor: &str,
        actor_in_game: bool,
    ) -> Result<(), DomainValidationError> {
        if !is_concede_action(action) {
            return Ok(());
        }
        if !actor_in_game || actor.is_empty() || !pilot_matches(principal, actor) {
            return Err(DomainValidationError::Unauthorized(
                "Only the active seat itself may concede",
            ));
        }
        Ok(())
    }

    pub(crate) const ALL_CARD_TYPES: [CardType; 9] = [
        CardType::Land,
        CardType::Creature,
        CardType::Artifact,
        CardType::Enchantment,
        CardType::Instant,
        CardType::Sorcery,
        CardType::Planeswalker,
        CardType::Battle,
        CardType::Kindred,
    ];

    pub(crate) const ALL_KEYWORDS: [Keyword; 56] = [
        Keyword::Flying,
        Keyword::Reach,
        Keyword::Vigilance,
        Keyword::Haste,
        Keyword::Defender,
        Keyword::FirstStrike,
        Keyword::DoubleStrike,
        Keyword::Trample,
        Keyword::Deathtouch,
        Keyword::Lifelink,
        Keyword::Menace,
        Keyword::Hexproof,
        Keyword::Shroud,
        Keyword::Indestructible,
        Keyword::Phasing,
        Keyword::Banding,
        Keyword::Annihilator,
        Keyword::BattleCry,
        Keyword::Cascade,
        Keyword::Changeling,
        Keyword::Convoke,
        Keyword::Decayed,
        Keyword::Delve,
        Keyword::Dethrone,
        Keyword::Devoid,
        Keyword::Exalted,
        Keyword::Extort,
        Keyword::Fear,
        Keyword::Flanking,
        Keyword::Flash,
        Keyword::Forestwalk,
        Keyword::Horsemanship,
        Keyword::Infect,
        Keyword::Intimidate,
        Keyword::Islandwalk,
        Keyword::Melee,
        Keyword::Modular,
        Keyword::Mountainwalk,
        Keyword::Myriad,
        Keyword::Persist,
        Keyword::Plainswalk,
        Keyword::Protection,
        Keyword::Prowess,
        Keyword::Rebound,
        Keyword::Riot,
        Keyword::Shadow,
        Keyword::Skulk,
        Keyword::SplitSecond,
        Keyword::Storm,
        Keyword::Sunburst,
        Keyword::Swampwalk,
        Keyword::Toxic,
        Keyword::Training,
        Keyword::Undying,
        Keyword::Ward,
        Keyword::Wither,
    ];

    pub(crate) fn card_type_label(card_type: CardType) -> &'static str {
        match card_type {
            CardType::Land => "Land",
            CardType::Creature => "Creature",
            CardType::Artifact => "Artifact",
            CardType::Enchantment => "Enchantment",
            CardType::Instant => "Instant",
            CardType::Sorcery => "Sorcery",
            CardType::Planeswalker => "Planeswalker",
            CardType::Battle => "Battle",
            CardType::Kindred => "Kindred",
            CardType::Dungeon => "Dungeon",
        }
    }

    pub(crate) fn parse_card_type(wire: &str) -> Option<CardType> {
        match wire {
            "land" => Some(CardType::Land),
            "creature" => Some(CardType::Creature),
            "artifact" => Some(CardType::Artifact),
            "enchantment" => Some(CardType::Enchantment),
            "instant" => Some(CardType::Instant),
            "sorcery" => Some(CardType::Sorcery),
            "planeswalker" => Some(CardType::Planeswalker),
            "battle" => Some(CardType::Battle),
            "kindred" => Some(CardType::Kindred),
            _ => None,
        }
    }

    pub(crate) fn parse_keyword(wire: &str) -> Option<Keyword> {
        ALL_KEYWORDS.into_iter().find(|keyword| {
            let label = keyword.label();
            label.len() == wire.len()
                && label.bytes().zip(wire.bytes()).all(|(a, b)| {
                    let expected = if a == b' ' {
                        b'_'
                    } else {
                        a.to_ascii_lowercase()
                    };
                    expected == b
                })
        })
    }

    /// True for copy object kinds on the checkpoint/browser wire (`spell_copy`,
    /// `card_copy`, or bare `copy`), aligned with `StockObjectKind` without
    /// assuming an unexported `ObjectKind::Copy` enum variant.
    pub(crate) fn is_copy_object_kind(kind: &str) -> bool {
        matches!(kind, "spell_copy" | "card_copy" | "copy")
    }

    #[derive(Debug, Clone, Copy, PartialEq, Eq)]
    pub(crate) enum ReplacementOrderFamily {
        Damage,
        Destruction,
        Zone,
        Resume(ReplacementResumeKind),
    }

    #[derive(Debug, Clone, Copy, PartialEq, Eq)]
    pub(crate) enum PromptFamily {
        Priority,
        MulliganDeclare,
        OptionalEffect,
        OptionalManaPayment,
        ReplacementOrder(ReplacementOrderFamily),
        LibraryPartition(LibraryPartitionKind),
        LibrarySearch,
        ChooseCardsApnap,
        MadnessCastChoice,
        BattleProtector,
        ControlledAttachmentSet,
        AttackTax,
    }

    /// Map a wire decision `kind` strictly onto [`PromptFamily`], reusing
    /// `ReplacementResumeKind::from_tag` for all 12 `replacement.order.*` tags.
    pub(crate) fn classify_prompt_family(kind: &str) -> Result<PromptFamily, DomainValidationError> {
        match kind {
            "priority" => Ok(PromptFamily::Priority),
            "mulligan.declare" => Ok(PromptFamily::MulliganDeclare),
            "optional_effect" => Ok(PromptFamily::OptionalEffect),
            "optional_mana" | "optional_mana_payment" | "echo" | "conditional_counter" => {
                Ok(PromptFamily::OptionalManaPayment)
            }
            "replacement.damage" | "damage_replacement" => Ok(PromptFamily::ReplacementOrder(
                ReplacementOrderFamily::Damage,
            )),
            "replacement.destruction" | "destruction_replacement" => Ok(
                PromptFamily::ReplacementOrder(ReplacementOrderFamily::Destruction),
            ),
            "replacement.zone" | "zone_replacement" => Ok(PromptFamily::ReplacementOrder(
                ReplacementOrderFamily::Zone,
            )),
            "library.scry" | "scry" => {
                Ok(PromptFamily::LibraryPartition(LibraryPartitionKind::Scry))
            }
            "library.surveil" | "surveil" => {
                Ok(PromptFamily::LibraryPartition(LibraryPartitionKind::Surveil))
            }
            "library.explore" | "explore" => {
                Ok(PromptFamily::LibraryPartition(LibraryPartitionKind::Explore))
            }
            "library.search" | "search" => Ok(PromptFamily::LibrarySearch),
            "choose_cards_apnap" => Ok(PromptFamily::ChooseCardsApnap),
            "madness_cast_choice" => Ok(PromptFamily::MadnessCastChoice),
            "battle_protector" | "state.battle_protector" | "battle.enter_protector" => {
                Ok(PromptFamily::BattleProtector)
            }
            "controlled_attachment_set" => Ok(PromptFamily::ControlledAttachmentSet),
            "attack_tax" => Ok(PromptFamily::AttackTax),
            other => {
                if let Some(tag) = other.strip_prefix("replacement.order.") {
                    let resume = ReplacementResumeKind::from_tag(tag).map_err(|_| {
                        DomainValidationError::OutOfDomain(
                            "Unknown replacement.order resume tag",
                        )
                    })?;
                    Ok(PromptFamily::ReplacementOrder(
                        ReplacementOrderFamily::Resume(resume),
                    ))
                } else {
                    Err(DomainValidationError::OutOfDomain(
                        "Unsupported prompt decision family",
                    ))
                }
            }
        }
    }

    pub(crate) fn parse_cast_method(
        cost_option: &str,
    ) -> Result<Option<CastMethod>, DomainValidationError> {
        match cost_option {
            "normal" | "printed" => Ok(Some(CastMethod::Printed)),
            "overload" => Ok(Some(CastMethod::Overload)),
            "cleave" => Ok(Some(CastMethod::Cleave)),
            "awaken" | "granted_awaken" => Ok(Some(CastMethod::Awaken)),
            "flashback" => Ok(Some(CastMethod::Flashback)),
            "granted_flashback" => Ok(Some(CastMethod::GrantedFlashback)),
            "escape" => Ok(Some(CastMethod::Escape)),
            "evoke" => Ok(Some(CastMethod::Evoke)),
            "bestow" => Ok(Some(CastMethod::Bestow)),
            "madness" => Ok(Some(CastMethod::Madness)),
            "spectacle" => Ok(Some(CastMethod::Spectacle)),
            "foretell" => Ok(Some(CastMethod::Foretell)),
            "plot" => Ok(Some(CastMethod::Plot)),
            "disguise" => Ok(Some(CastMethod::Disguise)),
            "warp" => Ok(Some(CastMethod::Warp)),
            "alternative_fixed_mana" => Ok(Some(CastMethod::AlternativeFixedMana)),
            "web_slinging" => Ok(Some(CastMethod::WebSlinging)),
            "graveyard_discard" => Ok(Some(CastMethod::GraveyardDiscard)),
            "graveyard_paid" => Ok(Some(CastMethod::GraveyardPaid)),
            "jump_start" => Ok(Some(CastMethod::JumpStart)),
            "aftermath" => Ok(Some(CastMethod::Aftermath)),
            "harmonize" => Ok(Some(CastMethod::Harmonize)),
            "offering" => Ok(Some(CastMethod::Offering)),
            "sneak" => Ok(Some(CastMethod::Sneak)),
            "without_mana_cost" => Ok(Some(CastMethod::WithoutManaCost)),
            "library_top_life" => Ok(Some(CastMethod::LibraryTopLife)),
            "kicker" | "multikicker" => Ok(None),
            _ => Err(DomainValidationError::OutOfDomain(
                "Unknown cast method option",
            )),
        }
    }

    pub(crate) fn validate_alternate_cast(
        cost_option: Option<&str>,
        cast_origin: Option<&str>,
        x_value: Option<u64>,
        kicked: bool,
        multikicker_count: u64,
        escape_exiled_ids: &[String],
    ) -> Result<Option<CastMethod>, DomainValidationError> {
        if multikicker_count > 0 && !kicked {
            return Err(DomainValidationError::MalformedPayload(
                "multikicker_count requires kicked=true",
            ));
        }
        let method = match cost_option {
            Some(opt) => parse_cast_method(opt)?,
            None => None,
        };
        if let Some(m) = method {
            if !m.permits_announced_mana_x() && x_value.is_some_and(|x| x != 0) {
                return Err(DomainValidationError::InvalidPayment(
                    "Non-printed alternate cast forbids non-zero X value",
                ));
            }
            match (m, cast_origin) {
                (CastMethod::WebSlinging | CastMethod::Offering | CastMethod::Sneak, Some(origin)) if origin != "hand" => {
                    return Err(DomainValidationError::OutOfDomain(
                        "Web-slinging must be cast from hand",
                    ));
                }
                (CastMethod::Flashback | CastMethod::Escape | CastMethod::GraveyardDiscard | CastMethod::GraveyardPaid | CastMethod::JumpStart | CastMethod::Aftermath | CastMethod::Harmonize, Some(origin))
                    if origin != "graveyard" =>
                {
                    return Err(DomainValidationError::OutOfDomain(
                        "Flashback and Escape must be cast from graveyard",
                    ));
                }
                (
                    CastMethod::Madness
                    | CastMethod::Foretell
                    | CastMethod::Plot
                    | CastMethod::Warp,
                    Some(origin),
                ) if origin != "exile" => {
                    return Err(DomainValidationError::OutOfDomain(
                        "Madness, Foretell, Plot, and Warp must be cast from exile",
                    ));
                }
                _ => {}
            }
        }
        if !escape_exiled_ids.is_empty() && method != Some(CastMethod::Escape) {
            return Err(DomainValidationError::InvalidPayment(
                "escape_exiled_ids is only valid for Escape casts",
            ));
        }
        Ok(method)
    }

    pub(crate) fn validate_mulligan_declare(
        keep: bool,
        bottom_cards: &[String],
        hand: &BTreeSet<String>,
        required_bottom: usize,
    ) -> Result<(), DomainValidationError> {
        if !keep {
            if !bottom_cards.is_empty() {
                return Err(DomainValidationError::MalformedPayload(
                    "Declaring a mulligan must not submit bottomed cards",
                ));
            }
            return Ok(());
        }
        validate_unique_refs(
            "mulligan.declare",
            bottom_cards,
            hand,
            required_bottom,
            required_bottom,
        )
    }

    pub(crate) fn validate_madness_cast_choice(
        choice: &str,
        cast_id: &str,
        decline_id: &str,
        mana_payload: Option<&Value>,
        required_cost: Option<&ManaPayment>,
    ) -> Result<bool, DomainValidationError> {
        validate_optional_payment(choice, cast_id, decline_id, mana_payload, required_cost)
    }

    pub(crate) fn validate_controlled_attachment_set(
        selected: &[String],
        allowed_controlled: &BTreeSet<String>,
        min: usize,
        max: usize,
    ) -> Result<(), DomainValidationError> {
        validate_unique_refs(
            "controlled_attachment_set",
            selected,
            allowed_controlled,
            min,
            max,
        )
    }

    pub(crate) fn validate_replacement_order_for_resume(
        order: &[String],
        count: usize,
        resume_tag: &str,
    ) -> Result<(ReplacementResumeKind, Vec<usize>), DomainValidationError> {
        let resume = ReplacementResumeKind::from_tag(resume_tag).map_err(|_| {
            DomainValidationError::OutOfDomain("Unknown replacement.order resume tag")
        })?;
        let indices = validate_replacement_order(order, count)?;
        Ok((resume, indices))
    }

    fn validate_unique_refs(
        domain: &'static str,
        selected: &[String],
        allowed: &BTreeSet<String>,
        min: usize,
        max: usize,
    ) -> Result<(), DomainValidationError> {
        if min > max {
            return Err(DomainValidationError::MalformedPayload(
                "Invalid selection bounds: min exceeds max",
            ));
        }
        let mut seen = BTreeSet::new();
        for item in selected {
            if !seen.insert(item.as_str()) {
                return Err(DomainValidationError::DuplicateEntry(
                    "Duplicate card reference in selection",
                ));
            }
            if !allowed.contains(item) {
                return Err(DomainValidationError::OutOfDomain(
                    "Selected card reference is outside the issued options",
                ));
            }
        }
        if selected.len() < min || selected.len() > max {
            return Err(DomainValidationError::CountOutOfBounds {
                domain,
                actual: selected.len(),
                expected: format!("{min}..={max}"),
            });
        }
        Ok(())
    }
}

fn mint(seat: &str, actions: Vec<String>, occupied: &[Grant]) -> Result<Grant, DecisionError> {
    let rng = SystemRandom::new();
    loop {
        let mut bytes = [0; 32];
        rng.fill(&mut bytes)
            .map_err(|_| DecisionError::EntropyUnavailable)?;
        let token = format!("c_{}", URL_SAFE_NO_PAD.encode(bytes));
        if occupied.iter().all(|grant| grant.token != token) {
            return Ok(Grant {
                principal: pilot_principal(seat),
                token,
                actions,
            });
        }
    }
}

#[cfg(all(test, feature = "native-game"))]
mod tests {
    use super::domains::*;
    use super::*;
    use serde_json::{json, value::to_raw_value};

    fn live() -> PriorityControl<'static> {
        PriorityControl {
            actor_in_game: true,
            controller: None,
        }
    }

    fn set(items: &[&str]) -> BTreeSet<String> {
        items.iter().map(|s| (*s).to_owned()).collect()
    }

    fn vecs(items: &[&str]) -> Vec<String> {
        items.iter().map(|s| (*s).to_owned()).collect()
    }

    #[test]
    fn delegated_controller_never_receives_concede_or_concede_self() {
        let delegated = PriorityControl {
            actor_in_game: true,
            controller: Some("B"),
        };
        let mut owner = PriorityDecisions::new(0);
        let payload = to_raw_value(&json!({
            "legal": {"actions": [
                {"id": "pass", "action": "pass"},
                {"id": "concede", "action": "concede"},
                {"id": "concede_self", "action": "concede_self"},
            ]},
            "legal_actions": [
                {"id": "pass", "action": "pass"},
                {"id": "concede_self", "action": "concede_self"},
            ]
        }))
        .unwrap();
        owner
            .issue(PriorityIssue {
                actor: "A",
                revision: 1,
                allowed_actions: vecs(&["pass", "concede", "concede_self"]),
                payload,
                control: delegated,
            })
            .unwrap();

        let ctrl_grant = owner.grant_for("pilot:B", delegated).unwrap();
        assert_eq!(ctrl_grant.legal_action_ids, vec!["pass"]);
        let ctrl_ctx = owner.journal_context("pilot:B", delegated).unwrap();
        let legal_actions = ctrl_ctx.context["legal"]["actions"].as_array().unwrap();
        assert!(legal_actions.iter().all(|a| a["action"] == "pass"));
        let legacy = ctrl_ctx.context["legal_actions"].as_array().unwrap();
        assert!(legacy.iter().all(|a| a["action"] == "pass"));

        let actor_grant = owner.grant_for("pilot:A", delegated).unwrap();
        assert_eq!(actor_grant.legal_action_ids, vec!["concede", "concede_self"]);

        // Controller cannot forge concede_self even with its own live token.
        let ctrl_token = ctrl_grant.token.to_owned();
        let forged = to_raw_value(&json!({"action": "concede_self"})).unwrap();
        assert_eq!(
            owner
                .respond_and_close("pilot:B", &ctrl_token, "concede_self", &forged, delegated)
                .err(),
            Some(DecisionError::Unauthorized)
        );
        assert_eq!(
            check_concede_permission("concede_self", "pilot:B", "A", true).unwrap_err(),
            DomainValidationError::Unauthorized("Only the active seat itself may concede")
        );
        assert!(check_concede_permission("concede_self", "pilot:A", "A", false).is_err());
    }

    #[test]
    fn respond_and_close_rejects_malformed_payload_empty_token_and_action_mismatch() {
        let mut owner = PriorityDecisions::new(0);
        let payload = to_raw_value(&json!({"legal": {"actions": [{"id": "pass", "action": "pass"}]}})).unwrap();
        owner
            .issue(PriorityIssue {
                actor: "A",
                revision: 1,
                allowed_actions: vecs(&["pass"]),
                payload,
                control: live(),
            })
            .unwrap();
        let token = owner.grant_for("pilot:A", live()).unwrap().token.to_owned();
        let non_obj = to_raw_value(&json!([])).unwrap();
        let wrong_action = to_raw_value(&json!({"action": "concede"})).unwrap();
        let valid = to_raw_value(&json!({"action": "pass"})).unwrap();
        assert_eq!(
            owner.respond_and_close("pilot:A", "", "pass", &valid, live()).err(),
            Some(DecisionError::Unauthorized)
        );
        assert_eq!(
            owner.respond_and_close("pilot:A", &token, "pass", &non_obj, live()).err(),
            Some(DecisionError::InvalidResponse)
        );
        assert_eq!(
            owner.respond_and_close("pilot:A", &token, "pass", &wrong_action, live()).err(),
            Some(DecisionError::InvalidResponse)
        );
        assert!(owner.respond_and_close("pilot:A", &token, "pass", &valid, live()).is_ok());
        // Token cannot be reused after decision closes.
        assert_eq!(
            owner.respond_and_close("pilot:A", &token, "pass", &valid, live()).err(),
            Some(DecisionError::Unauthorized)
        );
    }

    #[test]
    fn validates_new_choice_domains() {
        // mode_count > 1 and legal_mode_counts.
        let schema = json!({"mode_count": 2}).as_object().unwrap().clone();
        let bounds = ModeSelectionBounds::from_schema(&schema).unwrap();
        assert!(validate_mode_selection(&bounds, &vecs(&["m1", "m2"]), &set(&["m1", "m2", "m3"])).is_ok());
        assert!(validate_mode_selection(&bounds, &vecs(&["m1"]), &set(&["m1", "m2"])).is_err());
        assert!(validate_mode_selection(&bounds, &vecs(&["m1", "m1"]), &set(&["m1", "m2"])).is_err());

        // cost_<k> slots.
        assert_eq!(parse_cost_slot_index("cost_0"), Some(0));
        assert_eq!(parse_cost_slot_index("cost_12"), Some(12));
        assert_eq!(parse_cost_slot_index("cost_01"), None);
        assert_eq!(parse_cost_slot_index("cost_-1"), None);
        let domains = BTreeMap::from([("cost_0".into(), (1, 2, set(&["g1", "g2"])))]);
        assert!(validate_cost_slots(&BTreeMap::from([("cost_0".into(), vecs(&["g1"]))]), &domains).is_ok());
        assert!(validate_cost_slots(&BTreeMap::new(), &domains).is_err());

        // Surveil / Explore / Scry / Search partitions.
        let issued = set(&["c1", "c2", "c3"]);
        assert!(validate_library_partition(LibraryPartitionKind::Surveil, &vecs(&["c1"]), &vecs(&["c2", "c3"]), &issued).is_ok());
        assert!(validate_library_partition(LibraryPartitionKind::Explore, &vecs(&["c1", "c2"]), &vecs(&["c2", "c3"]), &issued).is_err());
        assert!(validate_library_partition(LibraryPartitionKind::Scry, &vecs(&["c1"]), &vecs(&["c2"]), &issued).is_err());
        assert!(validate_search_selection(&vecs(&["c1"]), &issued, 0, 1).is_ok());
        assert!(validate_search_selection(&vecs(&["c9"]), &issued, 0, 1).is_err());

        // choose_cards_apnap.
        assert!(validate_choose_cards_apnap(ChooseCardsApnapOp::Discard, "A", "pilot:A", &vecs(&["c1"]), &issued, 1, 1).is_ok());
        assert!(validate_choose_cards_apnap(ChooseCardsApnapOp::HandInspect, "A", "pilot:B", &vecs(&["c1"]), &issued, 1, 1).is_err());

        // battle_protector.
        assert_eq!(validate_battle_protector(&vecs(&["B"]), &set(&["B", "C"]), &set(&["A", "B"])).unwrap(), "B");
        assert!(validate_battle_protector(&vecs(&["C"]), &set(&["B", "C"]), &set(&["A", "B"])).is_err());

        // dual-role aim:<id>:<incarnation>:<role>.
        let aim = parse_attack_aim_id("aim:42:3:planeswalker").unwrap();
        assert_eq!(aim.object_id, "42");
        assert_eq!(aim.incarnation, 3);
        assert_eq!(aim.role, AttackAimRole::Planeswalker);
        assert!(parse_attack_aim_id("aim:042:3:battle").is_none());
        assert!(parse_attack_aim_id("aim:42:3:player").is_none());

        // Allocated damage/counters rejects duplicates, negatives, floats, and out-of-bounds totals.
        let targets = set(&["t1", "t2"]);
        let alloc = validate_allocated_amounts(r#"{"t1":2,"t2":3}"#, &targets, 1, 5, 5).unwrap();
        assert_eq!(alloc["t1"], 2);
        assert!(validate_allocated_amounts(r#"{"t1":2,"t1":3}"#, &targets, 1, 5, 5).is_err());
        assert!(validate_allocated_amounts(r#"{"t1":2.5,"t2":2}"#, &targets, 1, 4, 5).is_err());
        assert!(validate_allocated_amounts(r#"{"t1":0,"t2":5}"#, &targets, 1, 5, 5).is_err());

        // Ward / optional payment.
        let req = ManaPayment { generic: 2, blue: 1, ..ManaPayment::default() };
        assert!(!validate_optional_payment("decline", "apply", "decline", None, Some(&req)).unwrap());
        assert!(validate_optional_payment("decline", "apply", "decline", Some(&json!({"U":1})), Some(&req)).is_err());
        assert!(validate_optional_payment("apply", "apply", "decline", Some(&json!({"U":1,"generic":2})), Some(&req)).unwrap());
        assert!(validate_optional_payment("apply", "apply", "decline", Some(&json!({"U":1,"generic":1})), Some(&req)).is_err());

        // AttackTax, EquipGrant, BlockOnly, replacement ordering.
        assert_eq!(validate_attack_tax(&vecs(&["a1", "a2"]), &set(&["a1", "a2"]), 1, 2, Some(&json!({"W":5}))).unwrap(), 5);
        assert!(validate_attack_tax(&vecs(&["a1"]), &set(&["a1"]), 0, 2, Some(&json!({"W":1}))).is_err());
        assert!(validate_equip_grant("eq1", "cr1", &set(&["eq1"]), &set(&["cr1"])).is_ok());
        assert!(validate_equip_grant("eq1", "eq1", &set(&["eq1"]), &set(&["eq1"])).is_err());
        let block_map = BTreeMap::from([("b1".into(), set(&["atk1"]))]);
        assert!(validate_block_only(&BTreeMap::from([("b1".into(), vecs(&["atk1"]))]), &block_map).is_ok());
        assert!(validate_block_only(&BTreeMap::from([("b1".into(), vecs(&["atk2"]))]), &block_map).is_err());
        assert_eq!(validate_replacement_order(&vecs(&["replacement:1", "replacement:0"]), 2).unwrap(), vec![1, 0]);
        assert!(validate_replacement_order(&vecs(&["replacement:01", "replacement:0"]), 2).is_err());
        assert!(validate_replacement_choice("normal", 1, true).is_ok());
    }

    #[test]
    fn validates_sweep2_types_keywords_alternate_cast_and_prompt_families() {
        use _np_rules_native::game::artifacts::{CardType, CastMethod, Keyword};
        use _np_rules_native::game::events::ReplacementResumeKind;

        // All 9 card types including Battle and Kindred.
        assert_eq!(ALL_CARD_TYPES.len(), 9);
        assert_eq!(parse_card_type("kindred"), Some(CardType::Kindred));
        assert_eq!(parse_card_type("battle"), Some(CardType::Battle));
        assert_eq!(card_type_label(CardType::Kindred), "Kindred");
        assert!(parse_card_type("unknown").is_none());

        // All 56 keywords (14 evergreen + Phasing + Banding + 40 S01 keywords) round-trip.
        assert_eq!(ALL_KEYWORDS.len(), 56);
        assert_eq!(
            ALL_KEYWORDS.iter().copied().filter(|k| k.requires_v6()).count(),
            42
        );
        for &kw in &ALL_KEYWORDS {
            let wire = kw.label().to_ascii_lowercase().replace(' ', "_");
            assert_eq!(parse_keyword(&wire), Some(kw), "keyword wire={wire}");
        }
        assert_eq!(parse_keyword("battle_cry"), Some(Keyword::BattleCry));
        assert_eq!(parse_keyword("split_second"), Some(Keyword::SplitSecond));
        assert_eq!(parse_keyword("wither"), Some(Keyword::Wither));
        assert!(parse_keyword("nonexistent").is_none());

        // Copy object kinds.
        assert!(is_copy_object_kind("spell_copy"));
        assert!(is_copy_object_kind("card_copy"));
        assert!(is_copy_object_kind("copy"));
        assert!(!is_copy_object_kind("card"));
        assert!(!is_copy_object_kind("token"));

        // Prompt families including all 12 ReplacementResumeKind tags.
        assert_eq!(classify_prompt_family("mulligan.declare").unwrap(), PromptFamily::MulliganDeclare);
        assert_eq!(classify_prompt_family("optional_effect").unwrap(), PromptFamily::OptionalEffect);
        assert_eq!(classify_prompt_family("madness_cast_choice").unwrap(), PromptFamily::MadnessCastChoice);
        assert_eq!(classify_prompt_family("battle_protector").unwrap(), PromptFamily::BattleProtector);
        assert_eq!(classify_prompt_family("controlled_attachment_set").unwrap(), PromptFamily::ControlledAttachmentSet);
        assert_eq!(classify_prompt_family("library.search").unwrap(), PromptFamily::LibrarySearch);
        assert_eq!(classify_prompt_family("attack_tax").unwrap(), PromptFamily::AttackTax);
        for resume in ReplacementResumeKind::ALL {
            let kind = format!("replacement.order.{}", resume.tag());
            assert_eq!(
                classify_prompt_family(&kind).unwrap(),
                PromptFamily::ReplacementOrder(ReplacementOrderFamily::Resume(resume))
            );
        }
        assert!(classify_prompt_family("replacement.order.bogus").is_err());
        assert!(classify_prompt_family("unknown.family").is_err());

        assert_eq!(
            validate_alternate_cast(Some("cleave"), Some("hand"), None, false, 0, &[]).unwrap(),
            Some(CastMethod::Cleave)
        );
        // Alternate cast routes.
        assert_eq!(
            validate_alternate_cast(Some("escape"), Some("graveyard"), Some(0), false, 0, &vecs(&["e1"])).unwrap(),
            Some(CastMethod::Escape)
        );
        assert!(validate_alternate_cast(Some("escape"), Some("hand"), Some(0), false, 0, &[]).is_err());
        assert!(validate_alternate_cast(Some("plot"), Some("graveyard"), Some(0), false, 0, &[]).is_err());
        assert!(validate_alternate_cast(Some("plot"), Some("exile"), Some(2), false, 0, &[]).is_err());
        assert!(validate_alternate_cast(Some("normal"), Some("hand"), None, false, 0, &vecs(&["e1"])).is_err());
        assert!(validate_alternate_cast(Some("multikicker"), Some("hand"), None, false, 2, &[]).is_err());
        assert_eq!(
            validate_alternate_cast(Some("multikicker"), Some("hand"), None, true, 2, &[]).unwrap(),
            None
        );

        // Mulligan, madness, controlled attachment set, replacement resume order.
        let hand = set(&["h1", "h2", "h3"]);
        assert!(validate_mulligan_declare(true, &vecs(&["h1"]), &hand, 1).is_ok());
        assert!(validate_mulligan_declare(true, &vecs(&["h1", "h2"]), &hand, 1).is_err());
        assert!(validate_mulligan_declare(false, &[], &hand, 1).is_ok());
        assert!(validate_mulligan_declare(false, &vecs(&["h1"]), &hand, 1).is_err());
        let madness_req = ManaPayment { red: 1, generic: 1, ..ManaPayment::default() };
        assert!(!validate_madness_cast_choice("decline", "cast", "decline", None, Some(&madness_req)).unwrap());
        assert!(validate_madness_cast_choice("decline", "cast", "decline", Some(&json!({"R":1})), Some(&madness_req)).is_err());
        assert!(validate_madness_cast_choice("cast", "cast", "decline", Some(&json!({"R":1,"generic":1})), Some(&madness_req)).unwrap());
        assert!(validate_controlled_attachment_set(&vecs(&["a1"]), &set(&["a1", "a2"]), 1, 2).is_ok());
        assert!(validate_controlled_attachment_set(&vecs(&["a9"]), &set(&["a1", "a2"]), 1, 2).is_err());
        let (resume, order) =
            validate_replacement_order_for_resume(&vecs(&["replacement:0"]), 1, "face_up_copy").unwrap();
        assert_eq!(resume, ReplacementResumeKind::FaceUpCopy);
        assert_eq!(order, vec![0]);
        assert!(validate_replacement_order_for_resume(&vecs(&["replacement:0"]), 1, "invalid_tag").is_err());
    }
}
