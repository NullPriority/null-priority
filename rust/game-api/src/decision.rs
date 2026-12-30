//! Rust-owned priority decisions and ephemeral, principal-bound capabilities.

use crate::VerifiedCheckpoint;
use crate::checkpoint_io::{pilot_matches, pilot_principal, read_optional_member, sha256_hex};
use base64::{Engine, engine::general_purpose::URL_SAFE_NO_PAD};
use ring::rand::{SecureRandom, SystemRandom};
use serde::{Deserialize, Serialize};
use serde_json::value::RawValue;
use std::collections::BTreeMap;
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

    pub(crate) fn actor(&self) -> &str {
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
        if pending.allowed_actions.iter().any(|name| name == "concede")
            && !grant.actions.iter().any(|name| name == "concede")
        {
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
                .retain(|action| action["action"] != "concede");
            if let Some(legacy_actions) = context.get_mut("legal_actions")
                && !legacy_actions.is_null()
            {
                legacy_actions
                    .as_array_mut()
                    .ok_or(DecisionError::InvalidCatalog)?
                    .retain(|action| action["action"] != "concede");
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
        if !bool::from(grant.token.as_bytes().ct_eq(token.as_bytes())) {
            return Err(DecisionError::Unauthorized);
        }
        let offer = self
            .offers
            .iter()
            .find(|offer| offer.id == action_id && grant.actions.contains(&offer.action))
            .ok_or(DecisionError::Unauthorized)?;
        if offer.action == "concede" && !pilot_matches(principal, decision.actor()) {
            return Err(DecisionError::Unauthorized);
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
                    .any(|action| action == "concede");
            grants.push(mint(
                controlling_seat,
                decision
                    .allowed_actions
                    .iter()
                    .filter(|action| !delegated || *action != "concede")
                    .cloned()
                    .collect(),
                &grants,
            )?);
            if delegated {
                grants.push(mint(actor, vec!["concede".into()], &grants)?);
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
