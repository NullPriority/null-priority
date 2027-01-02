//! Ephemeral bearer binding for native decision authority.
//!
//! A transport authenticates membership and supplies the bound principal and
//! seat. The only issued choices come from the authoritative native Decision.
//! Bearers, keys, connection epochs and guest identities are never saved.

use std::collections::BTreeMap;
use std::fmt::Write;

use ring::{hmac, rand::SystemRandom};
use serde::Serialize;

use super::scheduler::DecisionRole;
use super::state::SeatId;
use super::wire::{Decision, DecisionId, Error, ErrorCode, OfferId};

#[derive(Eq, PartialEq, Serialize)]
struct Scope {
    principal: String,
    actor: SeatId,
    decision_id: DecisionId,
    created_revision: u64,
    role: DecisionRole,
    offers: Vec<OfferId>,
}

struct Grant {
    scope: Scope,
    epoch: u64,
    consumed: bool,
}

#[derive(Default)]
pub struct Capabilities {
    key: Option<hmac::Key>,
    last_epoch: u64,
    grants: BTreeMap<SeatId, Grant>,
}

impl Capabilities {
    /// Rebind the authenticated seat before the first delivery on a new stream.
    pub fn rebind(&mut self, actor: SeatId) {
        self.grants.remove(&actor);
    }

    /// A paused or replaced service boundary must retire live browser grants.
    pub fn invalidate(&mut self) {
        self.grants.clear();
    }

    pub fn issue(
        &mut self,
        principal: &str,
        role: DecisionRole,
        decision: &Decision,
    ) -> Result<String, Error> {
        if principal.is_empty() || principal.len() > 128 || !principal.is_ascii() {
            return Err(unauthorized());
        }
        let scope = Scope {
            principal: principal.into(),
            actor: decision.actor,
            decision_id: decision.id,
            created_revision: decision.revision,
            role,
            offers: decision.offers.iter().map(|offer| offer.id).collect(),
        };
        if self.key.is_none() {
            self.key = Some(
                hmac::Key::generate(hmac::HMAC_SHA256, &SystemRandom::new()).map_err(|_| {
                    Error::new(
                        ErrorCode::InvalidState,
                        "Native capability entropy is unavailable",
                    )
                })?,
            );
        }
        let actor = decision.actor;
        if self
            .grants
            .get(&actor)
            .is_none_or(|grant| grant.consumed || grant.scope != scope)
        {
            self.last_epoch = self.last_epoch.checked_add(1).ok_or_else(|| {
                Error::new(ErrorCode::InvalidState, "Native capability epoch exhausted")
            })?;
            self.grants.insert(
                actor,
                Grant {
                    scope,
                    epoch: self.last_epoch,
                    consumed: false,
                },
            );
        }
        let key = self.key.as_ref().ok_or_else(unauthorized)?;
        let grant = self.grants.get(&actor).ok_or_else(unauthorized)?;
        let tag = hmac::sign(key, &message(grant)?);
        let mut token = String::from("c_");
        for byte in tag.as_ref() {
            write!(&mut token, "{byte:02x}").expect("writing to a string is infallible");
        }
        Ok(token)
    }

    pub fn authorize(
        &self,
        principal: &str,
        actor: SeatId,
        current: (u64, Option<DecisionRole>),
        expected_revision: u64,
        decision_id: DecisionId,
        offer_id: OfferId,
        token: &str,
    ) -> Result<(), Error> {
        let (current_revision, current_role) = current;
        if principal.is_empty() || principal.len() > 128 || !principal.is_ascii() {
            return Err(unauthorized());
        }
        if expected_revision != current_revision {
            return Err(Error::new(
                ErrorCode::StaleRevision,
                "The projected view revision is stale",
            ));
        }
        let grant = self
            .grants
            .get(&actor)
            .filter(|grant| !grant.consumed && grant.scope.principal == principal)
            .ok_or_else(unauthorized)?;
        let key = self.key.as_ref().ok_or_else(unauthorized)?;
        hmac::verify(
            key,
            &message(grant)?,
            &decode_token(token).ok_or_else(unauthorized)?,
        )
        .map_err(|_| unauthorized())?;
        if current_role != Some(grant.scope.role) {
            return Err(unauthorized());
        }
        if grant.scope.decision_id != decision_id
            || grant.scope.created_revision != expected_revision
        {
            return Err(Error::new(
                ErrorCode::StaleDecision,
                "The decision is no longer current",
            ));
        }
        if !grant.scope.offers.contains(&offer_id) {
            return Err(Error::new(
                ErrorCode::UnknownOffer,
                "The action is outside the issued decision",
            ));
        }
        Ok(())
    }

    /// Call only after the same staged native action has committed successfully.
    pub fn consume(&mut self, actor: SeatId) {
        if let Some(grant) = self.grants.get_mut(&actor) {
            grant.consumed = true;
        }
    }
}

fn message(grant: &Grant) -> Result<Vec<u8>, Error> {
    serde_json::to_vec(&(grant.epoch, &grant.scope)).map_err(|_| {
        Error::new(
            ErrorCode::InvalidState,
            "Native capability scope could not be encoded",
        )
    })
}

fn decode_token(token: &str) -> Option<[u8; 32]> {
    let hex = token.strip_prefix("c_")?;
    if hex.len() != 64
        || !hex
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
    {
        return None;
    }
    let mut bytes = [0; 32];
    for (index, byte) in bytes.iter_mut().enumerate() {
        let start = index * 2;
        *byte = u8::from_str_radix(&hex[start..start + 2], 16).ok()?;
    }
    Some(bytes)
}

fn unauthorized() -> Error {
    Error::new(
        ErrorCode::ForeignPilot,
        "The capability is unknown, stale or unauthorized",
    )
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::wire::{Action, DecisionKind, Offer};

    fn decision(seat: u16, id: u64) -> Decision {
        Decision {
            id: DecisionId(id),
            actor: SeatId(seat),
            revision: 8,
            kind: DecisionKind::Priority,
            offers: vec![Offer {
                id: OfferId(4),
                action: Action::Pass,
                choices: Vec::new(),
            }],
        }
    }

    #[test]
    fn ephemeral_capabilities_isolate_scopes_and_retire_only_the_accepted_grant() {
        let mut caps = Capabilities::default();
        let a = decision(0, 13);
        let b = decision(1, 14);
        let a_token = caps.issue("fixture-a", DecisionRole::Pilot, &a).unwrap();
        let b_token = caps.issue("fixture-b", DecisionRole::Pilot, &b).unwrap();
        let authorize = |caps: &Capabilities, principal, decision: &Decision, offer, token| {
            caps.authorize(
                principal,
                decision.actor,
                (8, Some(DecisionRole::Pilot)),
                decision.revision,
                decision.id,
                OfferId(offer),
                token,
            )
        };
        assert!(authorize(&caps, "fixture-a", &a, 4, &a_token).is_ok());
        assert_eq!(
            authorize(&caps, "fixture-b", &b, 4, &a_token)
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );
        assert_eq!(
            authorize(&caps, "fixture-a", &a, 5, &a_token)
                .unwrap_err()
                .code,
            ErrorCode::UnknownOffer
        );
        assert!(authorize(&caps, "fixture-a", &a, 4, &a_token).is_ok());
        caps.consume(a.actor);
        assert_eq!(
            authorize(&caps, "fixture-a", &a, 4, &a_token)
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );
        assert!(authorize(&caps, "fixture-b", &b, 4, &b_token).is_ok());
        caps.rebind(b.actor);
        let refreshed = caps.issue("fixture-b", DecisionRole::Pilot, &b).unwrap();
        assert_eq!(
            authorize(&caps, "fixture-b", &b, 4, &b_token)
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );
        assert!(authorize(&caps, "fixture-b", &b, 4, &refreshed).is_ok());
        let reopened = Capabilities::default();
        assert_eq!(
            authorize(&reopened, "fixture-b", &b, 4, &refreshed)
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );
    }

    #[test]
    fn authority_rejects_eliminated_seat_principal_rotation_invalidation_and_bad_tokens() {
        let mut caps = Capabilities::default();
        let a = decision(0, 21);
        let token_a = caps.issue("pilot-a", DecisionRole::Pilot, &a).unwrap();

        // Eliminated player (no current decision role) cannot authorize.
        assert_eq!(
            caps.authorize(
                "pilot-a",
                a.actor,
                (8, None),
                a.revision,
                a.id,
                OfferId(4),
                &token_a,
            )
            .unwrap_err()
            .code,
            ErrorCode::ForeignPilot
        );

        // Stale revision and stale decision ID fail distinctly.
        assert_eq!(
            caps.authorize(
                "pilot-a",
                a.actor,
                (9, Some(DecisionRole::Pilot)),
                a.revision,
                a.id,
                OfferId(4),
                &token_a,
            )
            .unwrap_err()
            .code,
            ErrorCode::StaleRevision
        );
        assert_eq!(
            caps.authorize(
                "pilot-a",
                a.actor,
                (8, Some(DecisionRole::Pilot)),
                a.revision,
                DecisionId(99),
                OfferId(4),
                &token_a,
            )
            .unwrap_err()
            .code,
            ErrorCode::StaleDecision
        );

        // Malformed principals are rejected at issue and authorize.
        assert!(caps.issue("", DecisionRole::Pilot, &a).is_err());
        assert!(caps.issue("non-ascii-é", DecisionRole::Pilot, &a).is_err());
        assert!(
            caps.authorize(
                "",
                a.actor,
                (8, Some(DecisionRole::Pilot)),
                a.revision,
                a.id,
                OfferId(4),
                &token_a,
            )
            .is_err()
        );

        // Tampered token fails verification.
        let tampered = format!("c_{}", "0".repeat(64));
        assert_eq!(
            caps.authorize(
                "pilot-a",
                a.actor,
                (8, Some(DecisionRole::Pilot)),
                a.revision,
                a.id,
                OfferId(4),
                &tampered,
            )
            .unwrap_err()
            .code,
            ErrorCode::ForeignPilot
        );

        // Reissuing for a new controller principal revokes the prior principal's grant.
        let token_ctrl = caps.issue("controller-b", DecisionRole::Pilot, &a).unwrap();
        assert!(
            caps.authorize(
                "pilot-a",
                a.actor,
                (8, Some(DecisionRole::Pilot)),
                a.revision,
                a.id,
                OfferId(4),
                &token_a,
            )
            .is_err()
        );
        assert!(
            caps.authorize(
                "controller-b",
                a.actor,
                (8, Some(DecisionRole::Pilot)),
                a.revision,
                a.id,
                OfferId(4),
                &token_ctrl,
            )
            .is_ok()
        );

        // Invalidate retires all live grants.
        caps.invalidate();
        assert!(
            caps.authorize(
                "controller-b",
                a.actor,
                (8, Some(DecisionRole::Pilot)),
                a.revision,
                a.id,
                OfferId(4),
                &token_ctrl,
            )
            .is_err()
        );
    }
}
