//! Legacy projection of an actual immediate ordinary mana activation.

#[allow(unused_imports)] use _np_rules_native::game::state::{CardExt, CardLegacyExt, StateExt, StateManaExt, GameConfigExt, StateGoadExt, StateLinksExt, StatePureExt, StateGoadPureExt, StateLinksPureExt, StateManaPureExt };
use std::io;

use _np_rules_native::game::{
    artifacts::{
        ActivationAccess, ActivationSpec, ActivationTiming, Catalog, cost::PaidCostReceipt,
    },
    events::EventKind,
    state::{SeatId, State, Zone},
    wire::{Action, Offer, Transition},
};
use serde_json::{Map, Value, json};

use super::{
    fixed_basic_source, malformed, money_map, raw_member, read_player_row_mut,
    require_live_seat_label, require_not_eliminated_label, unsupported,
    verify_card_row_occurrence, verify_ordinary_card_invariants,
};
use crate::{
    CheckpointDraft, VerifiedCheckpoint,
    native_record_state::{
        logical_object_id, phase_step, player_label, public_event_visibility, strip_offer_envelope,
    },
};

/// Reject non-intrinsic, non-battlefield, or generalized activation costs
/// (`life_payment`, `loyalty_delta`, `crew_power`, `price_options`,
/// `source_counter`, `mana_self_damage`, use limits) before the pure-tap
/// basic mana writer can run.
pub(super) fn validate_activation_cost_envelope(activation: &ActivationSpec) -> io::Result<()> {
    if activation.access != ActivationAccess::BattlefieldController {
        return Err(unsupported("legacy activation from non-battlefield zone"));
    }
    if activation.timing != ActivationTiming::Priority {
        return Err(unsupported("legacy activation requires priority timing"));
    }
    if activation.spend_restriction.is_some() {
        return Err(unsupported("legacy activation with mana spend_restriction"));
    }
    if activation.requirements.condition.is_some() {
        return Err(unsupported("legacy activation with prerequisite condition"));
    }
    if activation.requirements.attachment.is_some() {
        return Err(unsupported("legacy activation with equip/reconfigure attachment"));
    }
    if activation.cost.life_payment > 0 {
        return Err(unsupported("legacy activation with life_payment cost"));
    }
    if activation.cost.loyalty_delta.is_some() {
        return Err(unsupported("legacy activation with loyalty_delta cost"));
    }
    if activation.cost.crew_power.is_some() {
        return Err(unsupported("legacy activation with crew_power cost"));
    }
    if activation.requirements.saddle_threshold.is_some() {
        return Err(unsupported("legacy activation with saddle_threshold requirement"));
    }
    if !activation.requirements.price_options.is_empty() {
        return Err(unsupported("legacy activation with price_options"));
    }
    if activation.requirements.source_counter.is_some() {
        return Err(unsupported("legacy activation with source_counter cost"));
    }
    if activation.requirements.mana_self_damage.is_some() {
        return Err(unsupported("legacy activation with mana_self_damage"));
    }
    if activation.requirements.skip_actor_untap {
        return Err(unsupported("legacy activation with skip_actor_untap"));
    }
    if activation.requirements.limit.is_some()
        || !activation.requirements.extra_limits.is_empty()
    {
        return Err(unsupported("legacy activation with per-turn limit"));
    }
    Ok(())
}

/// Fail-closed check binding a `PaidCostReceipt` against generalized
/// activation requirements (`life_payment`, `price_options`, `source_counter`,
/// `loyalty_delta`, `crew_power`).
pub(super) fn validate_selected_object_activation_receipt(
    paid: &PaidCostReceipt,
    activation: &ActivationSpec,
) -> io::Result<()> {
    if !activation.requirements.price_options.is_empty() {
        let Some(chosen) = paid.activation_price else {
            return Err(malformed("activation receipt missing chosen price_option"));
        };
        let Some(spec) = activation
            .requirements
            .price_options
            .iter()
            .find(|option| option.id == chosen.option)
        else {
            return Err(malformed("activation receipt names unknown price_option"));
        };
        if spec.life > 0 && chosen.life_payment.is_none() {
            return Err(malformed("activation price_option missing life_payment event"));
        }
    } else if paid.activation_price.is_some() {
        return Err(malformed("unexpected activation_price on single-price activation"));
    }
    if activation.cost.life_payment > 0
        && paid.activation_price.is_none_or(|price| price.life_payment.is_none())
    {
        return Err(malformed("activation receipt missing required life_payment event"));
    }
    if let Some(required) = activation.requirements.source_counter {
        let Some(paid_counter) = paid.counter else {
            return Err(malformed("activation receipt missing source_counter payment"));
        };
        if (!required.any_kind && paid_counter.counter != required.counter)
            || paid_counter.amount != required.amount
        {
            return Err(malformed("activation receipt source_counter mismatch"));
        }
    } else if paid.counter.is_some() {
        return Err(malformed("unexpected source_counter payment on activation receipt"));
    }
    if activation.cost.loyalty_delta.is_some()
        && activation.access != ActivationAccess::BattlefieldController
    {
        return Err(unsupported("loyalty_delta activation requires battlefield controller"));
    }
    if activation.cost.crew_power.is_some()
        && (activation.cost.tap_source || activation.cost.sacrifice_source || activation.cost.costs_mana())
    {
        return Err(unsupported("crew_power activation cannot also require tap, sacrifice, or mana"));
    }
    Ok(())
}

pub(super) struct CommittedMana {
    cards: Map<String, Value>,
    pub(super) event_row: Value,
    pub(super) source_ref: String,
    pub(super) payload: Value,
}

impl CommittedMana {
    pub(super) fn apply(&self, draft: &mut CheckpointDraft<'_>) -> io::Result<()> {
        draft.set("cards", &self.cards)
    }
}

pub(super) struct ManaBoundary<'a> {
    pub verified: &'a VerifiedCheckpoint,
    pub catalog: &'a Catalog,
    pub state: &'a State,
    pub transition: &'a Transition,
    pub acting_seat: SeatId,
    pub offer: &'a Offer,
    pub offered_wire: &'a Value,
    pub event_sequence: u64,
}

impl ManaBoundary<'_> {
    pub(super) fn encode(self, players: &mut Map<String, Value>) -> io::Result<CommittedMana> {
        let ManaBoundary {
            verified,
            catalog,
            state,
            transition,
            acting_seat,
            offer,
            offered_wire,
            event_sequence,
        } = self;
        let Action::Activate { source, ability } = &offer.action else {
            return Err(malformed("committed mana command has no native source"));
        };
        let [event] = transition.events.as_slice() else {
            return Err(unsupported(
                "v3 mana activation with additional action work",
            ));
        };
        let EventKind::ManaProduced {
            seat,
            source: produced_source,
            ability: produced_ability,
            bundle,
            input_spent,
            ..
        } = &event.kind
        else {
            return Err(unsupported(
                "v3 immediate activation must produce actual mana",
            ));
        };
        if *seat != acting_seat
            || source != produced_source
            || ability != produced_ability
            || input_spent.is_some_and(|pool| pool.iter().any(|count| *count != 0))
        {
            return Err(unsupported(
                "legacy mana production does not carry witnessed basic cost/identity",
            ));
        }
        let actor_label = require_live_seat_label(
            state,
            acting_seat,
            "legacy mana activation actor is eliminated",
        )?;
        require_not_eliminated_label(
            verified,
            actor_label,
            "legacy mana activation actor listed in eliminated_players",
        )?;
        verify_ordinary_card_invariants(state, *source, "legacy mana activation source")?;
        let card = state.object(*source).map_err(io::Error::other)?;
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| malformed("legacy mana source definition"))?;
        let program = catalog
            .ability(ability)
            .ok_or_else(|| malformed("legacy mana program"))?;
        if let _np_rules_native::game::artifacts::AbilityKind::Activated { activation } =
            &program.kind
        {
            validate_activation_cost_envelope(activation)?;
        }
        let (wire_ability, _) = fixed_basic_source(definition, program)
            .ok_or_else(|| unsupported("legacy mana activation of a non-intrinsic source"))?;
        let wire = card
            .legacy_identity()
            .ok_or_else(|| malformed("legacy mana source identity"))?;
        let logical = logical_object_id(&wire.object_id, card.incarnation);
        let actor = state.player(acting_seat).map_err(io::Error::other)?;
        let lots = state
            .mana_source_lots(acting_seat)
            .map_err(io::Error::other)?;
        let [lot] = lots else {
            return Err(unsupported(
                "legacy activation with multiple or missing production lots",
            ));
        };
        let reversal = lot.reversible.as_ref().ok_or_else(|| {
            unsupported("native activation did not retain a genuine reversible receipt")
        })?;
        if lot.source != *source
            || &lot.bundle != bundle
            || reversal.ability != *ability
            || card.zone != Zone::Battlefield
            || !card.tapped
            || card.last_activation_turn != Some(state.turn_sequence())
        {
            return Err(malformed(
                "legacy mana activation identity, balance or reversible receipt",
            ));
        }
        let mut cards: Map<String, Value> = raw_member(verified, "cards")?;
        let old_card = cards
            .get_mut(&wire.object_id)
            .ok_or_else(|| malformed("legacy previous source"))?;
        verify_card_row_occurrence(
            old_card,
            "battlefield",
            card.incarnation,
            None,
            "legacy mana activation source changed",
        )?;
        if old_card["tapped"] != false {
            return Err(malformed("legacy mana activation source changed"));
        }
        old_card["tapped"] = json!(true);
        old_card["annotations"]
            .as_object_mut()
            .ok_or_else(|| malformed("legacy mana source annotations"))?
            .insert(
                "last_permanent_activation".into(),
                json!([logical, state.turn_sequence()]),
            );

        let legacy_actor = read_player_row_mut(players, &actor.label, "legacy mana player")?;
        legacy_actor["mana_pool"] = json!(money_map(actor.mana, true));
        let stats = legacy_actor["stats"]
            .as_object_mut()
            .ok_or_else(|| malformed("legacy mana player stats"))?;
        let (phase, step) = phase_step(verified)?;
        let mut receipt = json!({"ability_id":wire_ability,"bundle":money_map(*bundle,false),
            "phase":phase,"priority_epoch":reversal.priority_epoch,"source_logical_object_id":logical,
            "source_object_id":wire.object_id,"source_ref":wire.public_ref,"step":step,
            "turn_sequence":reversal.turn_sequence});
        if let Some(prior) = reversal.previous_activation_turn {
            receipt["previous_activation"] = json!([logical, prior]);
        }
        stats.insert("mana_provenance_v1".into(),json!([{"bundle":money_map(*bundle,false),
            "producer_identity":[wire.object_id,logical],"restriction":null,"snow":false,"source_ref":wire.public_ref}]));
        stats.insert("reversible_mana_activations".into(), json!([receipt]));

        let audience = public_event_visibility(state);
        let active = player_label(state, state.active_player())?;
        let event_row = json!({
            "id":event_sequence,"revision":transition.revision,"turn":state.turn_sequence(),
            "phase":phase,"step":step,"actor":actor.label,"active_player":active,"code":"mana.ability",
            "importance":0,"changed_objects":[wire.object_id],"changed_players":[actor.label],"visibility":audience,
            "details":{"ability":wire_ability,"bundle":money_map(*bundle,false),"cost_objects":[],
                "from":"battlefield","source":wire.public_ref},
        });

        let payload = strip_offer_envelope(offered_wire.clone(), "authorized v3 mana offer")?;
        Ok(CommittedMana {
            cards,
            event_row,
            source_ref: wire.public_ref.clone(),
            payload,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::{
        artifacts::{
            ActivationCost, ActivationRequirements, ActivationResult, ActivationTiming, ManaCost,
            ManaOutput,
            activation_requirements::{ActivationPriceOption, PaidActivationPrice, PriceOptionId},
            cost::CostDeclaration,
        },
        events::EventId,
    };

    fn base_spec() -> ActivationSpec {
        ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana: ManaCost {
                    generic: 0,
                    colored: [0; 6],
                },
                tap_source: true,
                untap_source: false,
                sacrifice_source: false,
                exile_source: false,
                discard_source: false,
                life_payment: 0,
                loyalty_delta: None,
                crew_power: None,
                energy_payment: 0,
                selected_cost: None,
                station: None,
            },
            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0])),
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        }
    }

    fn base_receipt() -> PaidCostReceipt {
        serde_json::from_value(json!({
            "payer": 0,
            "announced_source": {"id": 1, "incarnation": 1},
            "ability": "card:act",
            "declaration": CostDeclaration::default(),
            "mana_spent": [0, 0, 0, 0, 0, 0],
            "objects": [],
        }))
        .expect("valid test PaidCostReceipt")
    }

    #[test]
    fn activation_envelope_rejects_generalized_costs() {
        assert!(validate_activation_cost_envelope(&base_spec()).is_ok());

        let mut life = base_spec();
        life.cost.life_payment = 2;
        assert_eq!(
            validate_activation_cost_envelope(&life).unwrap_err().kind(),
            io::ErrorKind::Unsupported
        );

        let mut loyalty = base_spec();
        loyalty.cost.loyalty_delta = Some(-2);
        assert_eq!(
            validate_activation_cost_envelope(&loyalty).unwrap_err().kind(),
            io::ErrorKind::Unsupported
        );

        let mut crew = base_spec();
        crew.cost.crew_power = Some(3);
        assert_eq!(
            validate_activation_cost_envelope(&crew).unwrap_err().kind(),
            io::ErrorKind::Unsupported
        );

        let mut priced = base_spec();
        priced.requirements.price_options.push(ActivationPriceOption {
            id: PriceOptionId(0),
            mana: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            life: 2,
            snow: 0,
        });
        assert_eq!(
            validate_activation_cost_envelope(&priced).unwrap_err().kind(),
            io::ErrorKind::Unsupported
        );

        let mut graveyard = base_spec();
        graveyard.access = ActivationAccess::OwnGraveyard;
        assert_eq!(
            validate_activation_cost_envelope(&graveyard).unwrap_err().kind(),
            io::ErrorKind::Unsupported
        );
    }

    #[test]
    fn selected_object_receipt_validates_price_options_and_life_payment() {
        let mut spec = base_spec();
        spec.requirements.price_options.push(ActivationPriceOption {
            id: PriceOptionId(0),
            mana: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            life: 2,
            snow: 0,
        });
        // Missing price_option fails closed.
        assert_eq!(
            validate_selected_object_activation_receipt(&base_receipt(), &spec)
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
        // Unknown price_option ordinal fails closed.
        let mut unknown = base_receipt();
        unknown.activation_price = Some(PaidActivationPrice {
            option: PriceOptionId(9),
            life_payment: Some(EventId(10)),
        });
        assert_eq!(
            validate_selected_object_activation_receipt(&unknown, &spec)
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
        // Missing life_payment event when option requires life fails closed.
        let mut no_life = base_receipt();
        no_life.activation_price = Some(PaidActivationPrice {
            option: PriceOptionId(0),
            life_payment: None,
        });
        assert_eq!(
            validate_selected_object_activation_receipt(&no_life, &spec)
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
        // Valid matching price_option + life_payment event passes.
        let mut valid = base_receipt();
        valid.activation_price = Some(PaidActivationPrice {
            option: PriceOptionId(0),
            life_payment: Some(EventId(10)),
        });
        assert!(validate_selected_object_activation_receipt(&valid, &spec).is_ok());
    }
}
