//! App transport for one authorized native library decision.

#[allow(unused_imports)]
// ext_prelude replaced by ViewHost

use np_rules_state_data::artifacts::library::{BasicLandDestination, LibraryInstruction, MillFollowup};
use np_rules_state_data::artifacts::{CardId, CardType, ManaColor, ManaCost};
use np_rules_state_data::effects::private_selection::PrivateOperand;
use np_rules_state_data::state::SeatId;
use np_rules_state_data::wire::{
    ChoiceInput, ChoiceSlot, ChoiceValue, DecisionId, Error, ErrorCode, Offer, OfferId, Selection,
};
use serde_json::{Map, Value, json};

/// Resolved from the exact candidate occurrence on the issued actor's grant.
/// Kept entirely separate from the player's normal zones and public Activity.
#[derive(Clone, Debug)]
pub struct LibraryCandidateView {
    pub issued: ChoiceValue,
    pub title: String,
    pub definition: CardId,
    pub card_types: Vec<CardType>,
    pub mana_cost: Option<ManaCost>,
    pub color_identity: Vec<ManaColor>,
}

#[derive(Clone, Debug)]
pub struct LibraryAdvice {
    pub offer: OfferId,
    pub kind: LibraryInstruction,
    pub options: Vec<LibraryCandidateView>,
}

#[derive(Clone, Debug)]
pub struct PrivateSelectionAdvice {
    pub offer: OfferId,
    pub operand: PrivateOperand,
    pub ordered: bool,
    pub options: Vec<LibraryCandidateView>,
    pub(super) owner: SeatId,
}

/// This top-level choice kind is supplied by the validated effect frame.
/// The browser request never names the operation, continuation, or source.
enum LibraryForm<'a> {
    Scry {
        top: &'a ChoiceSlot,
        bottom: &'a ChoiceSlot,
        reveal_only: bool,
    },
    Surveil {
        top: &'a ChoiceSlot,
        graveyard: &'a ChoiceSlot,
    },
    Explore {
        top: &'a ChoiceSlot,
        graveyard: &'a ChoiceSlot,
    },
    Search {
        cards: &'a ChoiceSlot,
        destination: BasicLandDestination,
    },
    Selection {
        cards: &'a ChoiceSlot,
        ordered: bool,
        operand: PrivateOperand,
    },
    MillFollowup {
        cards: &'a ChoiceSlot,
        to_battlefield: bool,
    },
    RevealUntilOrder {
        bottom: &'a ChoiceSlot,
    },
    OrderedBattlefield {
        cards: &'a ChoiceSlot,
        bottom: &'a ChoiceSlot,
    },
}

impl<'a> LibraryForm<'a> {
    fn for_offer(kind: LibraryInstruction, offer: &'a Offer) -> Result<Self, Error> {
        let slot = |id| {
            offer
                .choices
                .iter()
                .find(|slot| slot.id == id)
                .ok_or_else(unscoped_candidate)
        };
        match kind {
            LibraryInstruction::Scry { .. } | LibraryInstruction::RevealCreatureOtherwiseMayBottom => Ok(Self::Scry {
                top: slot("scry_top")?,
                bottom: slot("scry_bottom")?,
                reveal_only: matches!(kind, LibraryInstruction::RevealCreatureOtherwiseMayBottom),
            }),
            LibraryInstruction::Surveil { .. } => Ok(Self::Surveil {
                top: slot("surveil_top")?,
                graveyard: slot("surveil_graveyard")?,
            }),
            LibraryInstruction::Explore { .. } | LibraryInstruction::ExploreEntrant => Ok(Self::Explore {
                top: slot("explore_top")?,
                graveyard: slot("explore_graveyard")?,
            }),
            LibraryInstruction::SearchBasicLand { destination } => Ok(Self::Search {
                cards: slot("search_cards")?,
                destination,
            }),
            LibraryInstruction::Selection {
                selection:
                    np_rules_state_data::artifacts::private_selection::LibrarySelection::SearchLand {
                        search:
                            np_rules_state_data::artifacts::private_selection::LandSearch {
                                placement:
                                    np_rules_state_data::artifacts::private_selection::LandPlacement::HandRevealed,
                                ..
                            },
                    },
            } => Ok(Self::Search {
                cards: slot("search_cards")?,
                destination: BasicLandDestination::HandRevealed,
            }),
            LibraryInstruction::MillAndFollowup { followup, .. }
            | LibraryInstruction::MillAmountAndFollowup { followup, .. } => {
                let to_battlefield = match followup {
                    MillFollowup::FilteredMilledToBattlefield { .. }
                    | MillFollowup::ReturnFromOwnGraveyard { .. } => true,
                    MillFollowup::OwnGraveyardToHand { .. }
                    | MillFollowup::FilteredMilledToHand { .. }
                    | MillFollowup::ReturnOneOrSourceCounter { .. }
                    | MillFollowup::FilteredMilledToHandTownLife { .. } => false,
                    MillFollowup::PlayMilledThisTurn
                    | MillFollowup::AllAdventureMilledToHand
                    | MillFollowup::TokenPerMilledCreature { .. }
                    | MillFollowup::ReflexiveWhenMilled { .. } => return Err(unscoped_candidate()),
                };
                Ok(Self::MillFollowup {
                    cards: slot("mill_followup_cards")?,
                    to_battlefield,
                })
            }
            LibraryInstruction::RevealThroughLand { .. } => Ok(Self::RevealUntilOrder {
                bottom: slot("reveal_until_graveyard")?,
            }),
            LibraryInstruction::RevealUntil { .. } => Ok(Self::RevealUntilOrder {
                bottom: slot(if matches!(kind, LibraryInstruction::RevealUntil {
                    remainder_destination: np_rules_state_data::artifacts::LibraryRestDestination::Graveyard, ..
                }) { "reveal_until_graveyard" } else { "reveal_until_bottom" })?,
            }),
            LibraryInstruction::ScryAmount { .. }
            | LibraryInstruction::SurveilControlledArtifacts
            | LibraryInstruction::SurveilAttackedOpponents
            | LibraryInstruction::SurveilAmount { .. }
            | LibraryInstruction::Selection { .. }
            | LibraryInstruction::VariableSelection { .. }
            | LibraryInstruction::RevealedLegendaryWindowWithGraveyardTreasure { .. }
            | LibraryInstruction::Parley { .. }
            | LibraryInstruction::Clash { .. }
            | LibraryInstruction::SearchAndPartition { .. }
            | LibraryInstruction::Shuffle
            | LibraryInstruction::PlayAttackerTopWhileExiled
            | LibraryInstruction::PlayOpponentsTopWhileExiled
            | LibraryInstruction::PlayOpponentTopThisTurn
            | LibraryInstruction::PlayOpponentTopThreeNextOwnTurn
            | LibraryInstruction::ShuffleTargetPlayer
            | LibraryInstruction::SearchTargetControllerBasic { .. }
            | LibraryInstruction::SearchTargetControllerLandWithBasicType { .. }
            | LibraryInstruction::RevealLandOrHand
            | LibraryInstruction::RevealTopDrawIfCreature
            | LibraryInstruction::LookAtEachLibraryTop
            | LibraryInstruction::EachPlayerRevealTopLoseManaValueToHand
            | LibraryInstruction::MillEnchantedPlayerByTurnGraveyardArrivals
            | LibraryInstruction::ExileTopGrantPlayAndModifySourcePower
            | LibraryInstruction::LookCreatureToHandOrDraw
            | LibraryInstruction::RevealLandTappedOtherwiseDraw
            | LibraryInstruction::RevealCreatureOrGraveyard
            | LibraryInstruction::RevealDefendingTopLandToHand
            | LibraryInstruction::RevealTopToHandLoseManaValue
            | LibraryInstruction::RevealTopToHandLife { .. }
            | LibraryInstruction::ExileTopAndPermit { .. }
            | LibraryInstruction::ExileAmountAndPermit { .. }
            | LibraryInstruction::ExileTopForFreePlay
            | LibraryInstruction::ExileTopForCombatImpulse { .. }
            | LibraryInstruction::ExileTop { .. }
            | LibraryInstruction::Mill { .. }
            | LibraryInstruction::MillAmount { .. }
            | LibraryInstruction::MillTargetGroupEachGraveyard { .. } => Err(unscoped_candidate()),
        }
    }
}

pub(super) fn domain(kind: LibraryInstruction, offer: &Offer) -> Result<&[ChoiceValue], Error> {
    Ok(match LibraryForm::for_offer(kind, offer)? {
        LibraryForm::Scry { top, bottom, .. } if top.options == bottom.options => &top.options,
        LibraryForm::Surveil { top, graveyard } if top.options == graveyard.options => &top.options,
        LibraryForm::Explore { top, graveyard } if top.options == graveyard.options => &top.options,
        LibraryForm::Scry { .. } | LibraryForm::Surveil { .. } | LibraryForm::Explore { .. } => {
            return Err(unscoped_candidate());
        }
        LibraryForm::Search { cards, .. }
        | LibraryForm::Selection { cards, .. }
        | LibraryForm::MillFollowup { cards, .. } => &cards.options,
        LibraryForm::RevealUntilOrder { bottom }
        | LibraryForm::OrderedBattlefield { bottom, .. } => &bottom.options,
    })
}

pub(super) struct LibraryChoice<'a> {
    decision: DecisionId,
    form: LibraryForm<'a>,
    previews: &'a [LibraryCandidateView],
}

impl<'a> LibraryChoice<'a> {
    pub(super) fn for_private_selection(
        decision: DecisionId,
        offer: &'a Offer,
        advice: &'a PrivateSelectionAdvice,
    ) -> Result<Option<Self>, Error> {
        if offer.id != advice.offer {
            return Ok(None);
        }
        let cards = offer
            .choices
            .iter()
            .find(|slot| slot.id == "selection_cards")
            .ok_or_else(unscoped_candidate)?;
        let form = if let Some(bottom) = offer.choices.iter().find(|slot| {
            matches!(slot.id.as_str(), "library_bottom_order" | "library_graveyard_order")
        }) {
            if cards.options.iter().any(|candidate| !bottom.options.contains(candidate)) {
                return Err(unscoped_candidate());
            }
            LibraryForm::OrderedBattlefield { cards, bottom }
        } else {
            LibraryForm::Selection { cards, ordered: advice.ordered, operand: advice.operand.clone() }
        };
        Ok(Some(Self { decision, previews: &advice.options, form }))
    }

    pub(super) fn for_offer(
        decision: DecisionId,
        offer: &'a Offer,
        advice: &'a LibraryAdvice,
    ) -> Result<Option<Self>, Error> {
        if offer.id != advice.offer {
            return Ok(None);
        }
        Ok(Some(Self {
            decision,
            form: LibraryForm::for_offer(advice.kind.clone(), offer)?,
            previews: &advice.options,
        }))
    }
    pub(super) fn decision_kind(&self) -> &'static str {
        match &self.form {
            LibraryForm::Scry { .. }
            | LibraryForm::Surveil { .. }
            | LibraryForm::Explore { .. } => "semantic.choice",
            LibraryForm::Search { .. } => "semantic.search",
            LibraryForm::Selection { .. }
            | LibraryForm::OrderedBattlefield { .. }
            | LibraryForm::MillFollowup { .. }
            | LibraryForm::RevealUntilOrder { .. } => "semantic.choice",
        }
    }

    fn alias_prefix(&self) -> String {
        format!("library-{}-", self.decision.0)
    }

    pub(super) fn project(&self, artwork_seat: &str) -> Result<(Value, Value), Error> {
        if let Some(slot) = self.top_card_destination_slot() {
            let [preview] = self.previews else { return Err(unscoped_candidate()); };
            if slot.min != 1 || slot.max != 1 || !matches!(preview.issued,
                ChoiceValue::Target { target: np_rules_state_data::wire::Target::Object { .. } })
            {
                return Err(unscoped_candidate());
            }
            let options = slot.options.iter().map(|choice| {
                let ChoiceValue::Option { id } = choice else { return Err(unscoped_candidate()); };
                let label = match id.as_str() {
                    "battlefield_tapped" => "Put onto the battlefield tapped",
                    "bottom" => "Put on the bottom",
                    "keep" => "Leave on top",
                    _ => return Err(unscoped_candidate()),
                };
                Ok(json!({"value":id,"label":label}))
            }).collect::<Result<Vec<_>,Error>>()?;
            return Ok((
                json!({"v":1,"submit_label":"Confirm destination","fields":[{
                    "name":slot.id,"control":"refs","label":"Destination","required":true,
                    "minimum":1,"maximum":1,"options":options
                }]}),
                json!({"operation":"private_selection","selection_zone":"library",
                    "selection_kind":"top_land_tapped_or_bottom",
                    "preview_cards":[{"id":format!("{}1",self.alias_prefix()),"n":preview.title,
                        "artwork_seat":artwork_seat,"cid":super::short_card_id(&preview.definition)}],
                    "presentation":{"title":"Choose a destination for the inspected card"}}),
            ));
        }
        let (slot, alternate) = match &self.form {
            LibraryForm::Scry { top, bottom, .. } => (*top, Some(*bottom)),
            LibraryForm::Surveil { top, graveyard }
            | LibraryForm::Explore { top, graveyard } => (*top, Some(*graveyard)),
            LibraryForm::Search { cards, .. }
            | LibraryForm::Selection { cards, .. }
            | LibraryForm::MillFollowup { cards, .. } => (*cards, None),
            LibraryForm::RevealUntilOrder { bottom }
            | LibraryForm::OrderedBattlefield { bottom, .. } => (*bottom, None),
        };
        if slot.options.len() != self.previews.len()
            || !slot
                .options
                .iter()
                .zip(self.previews)
                .all(|(issued, preview)| *issued == preview.issued)
            || alternate.is_some_and(|alternate| alternate.options != slot.options)
        {
            return Err(unscoped_candidate());
        }
        let mut options = Vec::with_capacity(self.previews.len());
        let mut previews = Vec::with_capacity(self.previews.len());
        let prefix = self.alias_prefix();
        for (index, candidate) in self.previews.iter().enumerate() {
            let alias = format!("{prefix}{}", index + 1);
            options.push(json!({"value": alias, "label": candidate.title}));
            previews.push(
                json!({"id": alias, "n": candidate.title, "artwork_seat": artwork_seat,
                "cid": super::short_card_id(&candidate.definition)}),
            );
        }
        let (field, context, label) = match &self.form {
            LibraryForm::Scry { reveal_only, .. } => (
                json!({
                    "name": "cards", "control": "ordered_partition", "label": "Cards", "required": true,
                    "options": options, "partitions": {
                        "top": {"label": "Top of library", "order": "top_to_bottom"},
                        "bottom": {"label": "Bottom of library", "order": "bottom_to_top"},
                    },
                }),
                json!({"operation": if *reveal_only { "revealed_keep_or_bottom" } else { "scry" },
                    "preview_cards": previews}),
                "Confirm order",
            ),
            LibraryForm::Surveil { .. } | LibraryForm::Explore { .. } => {
                let operation = if matches!(self.form, LibraryForm::Surveil { .. }) {
                    "surveil"
                } else {
                    "explore"
                };
                (
                    json!({
                        "name": "cards", "control": "ordered_partition", "label": "Cards", "required": true,
                        "options": options, "partitions": {
                            "top": {"label": "Top of library", "order": "top_to_bottom"},
                            "graveyard": {"label": "Graveyard", "order": "graveyard_top_to_bottom"},
                        },
                    }),
                    json!({"operation": operation, "preview_cards": previews}),
                    "Confirm order",
                )
            }
            LibraryForm::Search { cards, destination } => {
                let search_spec = match destination {
                    BasicLandDestination::BattlefieldTapped => {
                        json!({"destination": "battlefield", "reveal": false})
                    }
                    BasicLandDestination::HandRevealed => {
                        json!({"destination": "hand", "reveal": true})
                    }
                };
                (
                    json!({
                        "name": "search_cards", "control": "refs", "label": "Choose cards from the search",
                        "required": cards.min > 0, "minimum": cards.min, "maximum": cards.max, "options": options,
                    }),
                    json!({"operation": "search", "preview_cards": previews,
                        "presentation": {"title": "Choose cards from the search"},
                        "search_spec": search_spec}),
                    "Confirm selection",
                )
            }
            LibraryForm::MillFollowup {
                cards,
                to_battlefield,
            } => {
                let title = if *to_battlefield {
                    "Choose cards to put onto the battlefield"
                } else {
                    "Choose milled cards to put into your hand"
                };
                (
                    json!({
                        "name": "mill_followup_cards",
                        "control": "refs",
                        "label": title,
                        "required": cards.min > 0,
                        "minimum": cards.min,
                        "maximum": cards.max,
                        "ordered": false,
                        "options": options,
                    }),
                    json!({
                        "operation": "mill_followup",
                        "preview_cards": previews,
                        "presentation": {"title": title},
                    }),
                    "Confirm selection",
                )
            }
            LibraryForm::RevealUntilOrder { bottom } => {
                let title = if bottom.id == "reveal_until_graveyard" {
                    "Order cards for your graveyard, top first"
                } else {
                    "Order cards for the bottom of your library"
                };
                (
                json!({
                    "name": bottom.id,
                    "control": "refs",
                    "label": title,
                    "required": true,
                    "minimum": bottom.min,
                    "maximum": bottom.max,
                    "ordered": true,
                    "options": options,
                }),
                json!({
                    "operation": bottom.id,
                    "preview_cards": previews,
                    "presentation": {"title": title},
                }),
                "Confirm order",
            )},
            LibraryForm::OrderedBattlefield { cards, bottom } => {
                let selectable: Vec<_> = self.previews.iter().zip(&options)
                    .filter_map(|(preview, option)| cards.accepts(&preview.issued).then_some(option))
                    .collect();
                let graveyard = bottom.id == crate::host::LIBRARY_GRAVEYARD_ORDER_SLOT;
                return Ok((json!({"v": 1, "submit_label": "Confirm selection", "fields": [
                    {"name": cards.id, "control": "refs", "label": if graveyard { "Put into your hand" } else { "Put onto the battlefield" },
                        "required": cards.min > 0, "minimum": cards.min, "maximum": cards.max,
                        "options": selectable},
                    {"name": bottom.id, "control": "refs",
                        "label": if graveyard { "Order the rest for your graveyard, bottom card first" }
                            else { "Order the rest, bottom card first" },
                        "required": bottom.min > 0, "minimum": bottom.min, "maximum": bottom.max,
                        "ordered": true, "options": options},
                ]}), json!({"operation": if graveyard { "revealed_graveyard_window" } else { "ordered_battlefield_window" },
                    "preview_cards": previews})));
            }
            LibraryForm::Selection {
                cards,
                ordered,
                operand,
            } => {
                use np_rules_state_data::artifacts::private_selection::{
                    HandSelection, LandPlacement, LibraryRestDestination, LibrarySearchDestination,
                    LibrarySelection,
                };
                let (zone, kind, title, count, rest_destination) = match operand {
                    PrivateOperand::SearchDepartedName => (
                        "library", "search_departed_name", "Choose matching cards to exile", None, None,
                    ),
                    PrivateOperand::SearchPartition(presentation) => (
                        "library",
                        "search_partition",
                        match presentation {
                            np_rules_state_data::effects::search_partition::Presentation::Search => {
                                "Choose cards to reveal from your library"
                            }
                            np_rules_state_data::effects::search_partition::Presentation::SearchExactPair => {
                                "Choose two different eligible names, or choose no cards"
                            }
                            np_rules_state_data::effects::search_partition::Presentation::ChooseForHand => {
                                "Choose the revealed card to put into hand"
                            }
                            np_rules_state_data::effects::search_partition::Presentation::ChooseForGraveyard => {
                                "Choose the revealed cards to put into the graveyard"
                            }
                            np_rules_state_data::effects::search_partition::Presentation::OrderGraveyard => {
                                "Order the graveyard cards, top first"
                            }
                        },
                        None,
                        None,
                    ),
                    PrivateOperand::Hand(HandSelection::RecruitDiscard { .. }) => (
                        "hand","discard","Discard a card to recruit",Some(1),None,
                    ),
                    PrivateOperand::Hand(HandSelection::Discard { count }) => (
                        "hand",
                        "discard",
                        "Choose cards to discard",
                        Some(*count),
                        None,
                    ),
                    PrivateOperand::Hand(HandSelection::DiscardAll) => (
                        "hand",
                        "discard_all",
                        "Discard your hand",
                        None,
                        None,
                    ),
                    PrivateOperand::Hand(HandSelection::PutLand | HandSelection::PutLandWithSubtypeLife { .. }) => (
                        "hand",
                        "put_land",
                        "Choose a land from your hand",
                        None,
                        None,
                    ),
                    PrivateOperand::Hand(HandSelection::PutLandTapped) => (
                        "hand",
                        "put_land_tapped",
                        "Choose a land from your hand",
                        None,
                        None,
                    ),
                    PrivateOperand::Hand(HandSelection::PutCreatures { up_to_two }) => (
                        "hand",
                        "put_creatures",
                        if *up_to_two { "Choose up to two creature cards" } else { "Choose any number of creature cards" },
                        up_to_two.then_some(2),
                        None,
                    ),
                    PrivateOperand::Hand(HandSelection::PutUpToTwoLandsTapped) => (
                        "hand",
                        "put_lands_tapped",
                        "Choose up to two land cards to enter tapped",
                        Some(2),
                        None,
                    ),
                    PrivateOperand::Hand(HandSelection::PutCreatureAndLand) => (
                        "hand",
                        "put_creature_and_land",
                        "Choose up to one creature card and up to one land card",
                        Some(2),
                        None,
                    ),
                    PrivateOperand::Hand(HandSelection::PutCreatureOrSpacecraftWithLandCounters) => (
                        "hand", "put_card",
                        "Choose up to one creature or Spacecraft card to enter with counters",
                        Some(1), None,
                    ),
                    PrivateOperand::Hand(HandSelection::PutFilteredCards { tapped, .. }) => (
                        "hand", if *tapped { "put_lands_tapped" } else { "put_permanent_cards" },
                        "Choose cards to put onto the battlefield", None, None,
                    ),
                    PrivateOperand::Hand(HandSelection::PutLandCountBoundedPermanentTapped) => (
                        "hand", "put_card_tapped", "Choose a permanent card from your hand",
                        Some(1), None,
                    ),
                    PrivateOperand::Hand(HandSelection::PutCard { tapped, .. }) => (
                        "hand",
                        if *tapped {
                            "put_card_tapped"
                        } else {
                            "put_card"
                        },
                        "Choose a card from your hand",
                        None,
                        None,
                    ),
                    PrivateOperand::Hand(HandSelection::PutCardBack { count, shuffle }) => (
                        "hand",
                        if *shuffle { "shuffle_hand_card" } else { "put_card_to_library_bottom" },
                        if *shuffle { "Choose a card to shuffle into your library" }
                        else if *ordered { "Order cards for the bottom of your library, bottom card first" }
                        else { "Choose a card for the bottom of your library" },
                        Some(*count), None,
                    ),
                    PrivateOperand::Hand(HandSelection::PutAttacking { .. }) => (
                        "hand", "put_attacking_creature", "Choose a creature to enter tapped and attacking", Some(1), None,
                    ),
                    PrivateOperand::Hand(HandSelection::ShuffleSelectedThenDraw) => (
                        "hand", "shuffle_selected_then_draw", "Choose cards to shuffle into your library", None, None,
                    ),
                    PrivateOperand::Hand(HandSelection::BottomThenDraw { all, .. }) => (
                        "hand",
                        "put_card_to_library_bottom",
                        if *all { "Order your hand for the bottom of your library, bottom card first" }
                        else { "Choose cards for the bottom of your library, bottom card first" },
                        None, None,
                    ),
                    PrivateOperand::Hand(HandSelection::PutCardToLibraryTop { count }) => (
                        "hand",
                        "put_card_to_library_top",
                        if *ordered {
                            "Order cards to put on top of your library"
                        } else {
                            "Choose a card to put on top of your library"
                        },
                        Some(*count),
                        None,
                    ),
                    PrivateOperand::Library(LibrarySelection::OrderTop { .. } | LibrarySelection::OrderTopByPaidX) => (
                        "library",
                        "order_top",
                        "Order the top cards of your library",
                        None,
                        None,
                    ),
                    PrivateOperand::Library(LibrarySelection::TopToHand { .. }) => (
                        "library",
                        "top_to_hand",
                        "Choose from the library",
                        None,
                        None,
                    ),
                    PrivateOperand::Library(LibrarySelection::TopToHandAndRest {
                        take,
                        rest,
                        ..
                    }) => (
                        "library",
                        "top_to_hand_and_rest",
                        "Choose cards to put into your hand",
                        Some(*take),
                        Some(match rest {
                            LibraryRestDestination::Bottom => "bottom",
                            LibraryRestDestination::Graveyard => "graveyard",
                        }),
                    ),
                    PrivateOperand::Library(LibrarySelection::TopFilteredToHandAndRest {
                        maximum,
                        rest,
                        ..
                    }) => (
                        "library",
                        "top_filtered_to_hand_and_rest",
                        "Choose cards to put into your hand",
                        Some(*maximum),
                        Some(match rest {
                            LibraryRestDestination::Bottom => "bottom",
                            LibraryRestDestination::Graveyard => "graveyard",
                        }),
                    ),
                    PrivateOperand::Library(LibrarySelection::TopAllMatchingToHandAndRest {
                        rest,
                        ..
                    }) => (
                        "library",
                        "top_all_matching_to_hand_and_rest",
                        "Choose cards to put into your hand",
                        None,
                        Some(match rest {
                            LibraryRestDestination::Bottom => "bottom",
                            LibraryRestDestination::Graveyard => "graveyard",
                        }),
                    ),
                    PrivateOperand::Library(LibrarySelection::TopOptionalSlotsToHandAndRest {
                        rest,
                        ..
                    }) => (
                        "library",
                        "top_optional_slots_to_hand_and_rest",
                        "Choose cards to put into your hand",
                        None,
                        Some(match rest {
                            LibraryRestDestination::Bottom => "bottom",
                            LibraryRestDestination::Graveyard => "graveyard",
                        }),
                    ),
                    PrivateOperand::Library(LibrarySelection::TopToHandAndTop {
                        take_hand,
                        rest,
                        ..
                    }) => (
                        "library",
                        "top_to_hand_and_top",
                        "Choose cards to put into your hand",
                        Some(*take_hand),
                        Some(match rest {
                            LibraryRestDestination::Bottom => "bottom",
                            LibraryRestDestination::Graveyard => "graveyard",
                        }),
                    ),
                    PrivateOperand::Library(LibrarySelection::TopLand) => (
                        "library", "top_land", "Put the land onto the battlefield?", Some(1), None,
                    ),
                    PrivateOperand::Library(LibrarySelection::TopLandTapped) => (
                        "library", "top_land_tapped", "Put the land onto the battlefield tapped?", Some(1), None,
                    ),
                    PrivateOperand::Library(LibrarySelection::TopLandTappedOrBottom) => (
                        "library", "top_land_tapped_or_bottom", "Choose a destination for the inspected card", Some(1), None,
                    ),
                    PrivateOperand::Library(LibrarySelection::TopLandTappedOtherwiseHand) => (
                        "library", "top_land_tapped_or_hand", "Put the land onto the battlefield tapped or into your hand",
                        Some(1), None,
                    ),
                    PrivateOperand::Library(LibrarySelection::TopOptionalGraveyard { .. }
                        | LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard) => (
                        "library",
                        "top_optional_graveyard",
                        "Choose a card to put into your graveyard",
                        Some(1),
                        None,
                    ),
                    PrivateOperand::Library(LibrarySelection::SearchLand { .. }) => (
                        "library",
                        "search_land",
                        "Choose cards from the search",
                        None,
                        None,
                    ),
                    PrivateOperand::Library(
                        LibrarySelection::SearchLibrary { .. }
                            | LibrarySelection::SearchTargetedLibrary { .. },
                    ) => (
                        "library",
                        "search_library",
                        "Choose cards from the search",
                        None,
                        None,
                    ),
                    PrivateOperand::VariableSelection {
                        selection_policy: np_rules_state_data::artifacts::VariableSelectionPolicy::UpToSourceChosenCreatureType {
                            keep_remainder_top: true,
                        }, ..
                    } => ("library", "variable_selection", "Choose a creature to put into your hand", Some(1), None),
                    PrivateOperand::VariableSelection {
                        remainder_destination,
                        ..
                    } => {
                        let rest = match remainder_destination {
                            np_rules_state_data::artifacts::LibraryRestDestination::Bottom => Some("bottom"),
                            np_rules_state_data::artifacts::LibraryRestDestination::Graveyard => {
                                Some("graveyard")
                            }
                        };
                        (
                            "library",
                            "variable_selection",
                            "Choose cards from the top of your library",
                            None,
                            rest,
                        )
                    }
                };
                let mut context = json!({
                    "operation": "private_selection",
                    "selection_zone": zone,
                    "selection_kind": kind,
                    "preview_cards": previews,
                    "presentation": {"title": title},
                });
                if let Some(count) = count {
                    context["count"] = json!(count);
                }
                if let Some(rest_destination) = rest_destination {
                    context["rest_destination"] = json!(rest_destination);
                }
                if matches!(
                    operand,
                    PrivateOperand::Library(LibrarySelection::SearchLand { search })
                        if search.placement == LandPlacement::HandRevealed
                ) {
                    context["search_spec"] = json!({"destination": "hand", "reveal": true});
                } else if let PrivateOperand::Library(
                    LibrarySelection::SearchLibrary {
                        destination,
                        reveal,
                        ..
                    }
                    | LibrarySelection::SearchTargetedLibrary {
                        destination,
                        reveal,
                        ..
                    },
                ) = operand
                {
                    let destination = match destination {
                        LibrarySearchDestination::FirstTappedRestHand => "first_tapped_rest_hand",
                        LibrarySearchDestination::FirstTwoTappedRestHand => "first_two_tapped_rest_hand",
                        LibrarySearchDestination::FirstHandRestGraveyard => "first_hand_rest_graveyard",
                        LibrarySearchDestination::Hand => "hand",
                        LibrarySearchDestination::Battlefield
                        | LibrarySearchDestination::BattlefieldTapped => "battlefield",
                        LibrarySearchDestination::Graveyard => "graveyard",
                        LibrarySearchDestination::Exile => "exile",
                        LibrarySearchDestination::LibraryTop
                        | LibrarySearchDestination::LibraryThird => "library",
                    };
                    context["search_spec"] = json!({"destination": destination, "reveal": reveal});
                    if let PrivateOperand::Library(LibrarySelection::SearchLibrary { filter, .. }) = operand
                        && let Some(rule) = &filter.search_rule
                    {
                        context["search_spec"]["rule"] = json!(rule);
                        if rule.distinct() {
                            context["search_spec"]["different_names"] = json!(true);
                        }
                    }
                }
                (
                    json!({
                        "name": "selection_cards",
                        "control": "refs",
                        "label": if *ordered { "Order cards" } else { title },
                        "required": cards.min > 0,
                        "minimum": cards.min,
                        "maximum": cards.max,
                        "ordered": ordered,
                        "options": options,
                    }),
                    context,
                    "Confirm selection",
                )
            }
        };
        Ok((
            json!({"v": 1, "submit_label": label, "fields": [field]}),
            context,
        ))
    }

    fn top_card_destination_slot(&self) -> Option<&ChoiceSlot> {
        use np_rules_state_data::artifacts::LibrarySelection;
        match &self.form {
            LibraryForm::Selection { cards, operand:PrivateOperand::Library(
                LibrarySelection::TopLandTappedOrBottom
            ), .. } => Some(cards),
            _ => None,
        }
    }

    pub(super) fn selection(&self, raw: Map<String, Value>) -> Result<Selection, Error> {
        if let Some(slot) = self.top_card_destination_slot() {
            if raw.len() != 1 { return Err(invalid_selection()); }
            let [value] = raw.get(&slot.id).and_then(Value::as_array).map(Vec::as_slice)
                .ok_or_else(invalid_selection)? else { return Err(invalid_selection()); };
            let id = value.as_str().ok_or_else(invalid_selection)?;
            let choice = ChoiceValue::Option { id:id.into() };
            if !slot.accepts(&choice) { return Err(invalid_selection()); }
            return Ok(Selection { choices:vec![ChoiceInput { slot:slot.id.clone(),values:vec![choice] }] });
        }
        if let LibraryForm::OrderedBattlefield { cards, bottom } = &self.form {
            if raw.keys().any(|key| key != &cards.id && key != &bottom.id) {
                return Err(invalid_selection());
            }
            let empty = json!([]);
            return Ok(Selection { choices: vec![
                self.lane(cards, raw.get(&cards.id).or(Some(&empty)))?,
                self.lane(bottom, raw.get(&bottom.id).or(Some(&empty)))?,
            ] });
        }
        if raw.len() != 1 {
            return Err(invalid_selection());
        }
        let choices = match &self.form {
            LibraryForm::Scry { top, bottom, .. } => {
                let partition = raw
                    .get("cards")
                    .and_then(Value::as_object)
                    .ok_or_else(invalid_selection)?;
                if partition.len() != 2 {
                    return Err(invalid_selection());
                }
                vec![
                    self.lane(top, partition.get("top"))?,
                    self.lane(bottom, partition.get("bottom"))?,
                ]
            }
            LibraryForm::Surveil { top, graveyard }
            | LibraryForm::Explore { top, graveyard } => {
                let partition = raw
                    .get("cards")
                    .and_then(Value::as_object)
                    .ok_or_else(invalid_selection)?;
                if partition.len() != 2 {
                    return Err(invalid_selection());
                }
                vec![
                    self.lane(top, partition.get("top"))?,
                    self.lane(graveyard, partition.get("graveyard"))?,
                ]
            }
            LibraryForm::Search { cards, .. } => vec![self.lane(cards, raw.get("search_cards"))?],
            LibraryForm::MillFollowup { cards, .. } => {
                vec![self.lane(cards, raw.get("mill_followup_cards"))?]
            }
            LibraryForm::Selection { cards, .. } => {
                vec![self.lane(cards, raw.get("selection_cards"))?]
            }
            LibraryForm::RevealUntilOrder { bottom } => {
                vec![self.lane(bottom, raw.get(&bottom.id))?]
            }
            LibraryForm::OrderedBattlefield { .. } => unreachable!("paired reply handled above"),
        };
        Ok(Selection { choices })
    }

    fn lane(&self, slot: &ChoiceSlot, value: Option<&Value>) -> Result<ChoiceInput, Error> {
        let prefix = self.alias_prefix();
        let values = value
            .and_then(Value::as_array)
            .ok_or_else(invalid_selection)?
            .iter()
            .map(|value| {
                let index = value
                    .as_str()
                    .and_then(|alias| alias.strip_prefix(prefix.as_str()))
                    .filter(|ordinal| {
                        !ordinal.starts_with('0')
                            && ordinal.bytes().all(|byte| byte.is_ascii_digit())
                    })
                    .and_then(|ordinal| ordinal.parse::<usize>().ok())
                    .and_then(|ordinal| ordinal.checked_sub(1))
                    .ok_or_else(invalid_selection)?;
                self.previews
                    .get(index)
                    .filter(|candidate| slot.accepts(&candidate.issued))
                    .map(|candidate| candidate.issued.clone())
                    .ok_or_else(invalid_selection)
            })
            .collect::<Result<Vec<_>, Error>>()?;
        Ok(ChoiceInput {
            slot: slot.id.clone(),
            values,
        })
    }
}

pub(super) fn unscoped_candidate() -> Error {
    Error::new(
        ErrorCode::InvalidState,
        "An issued candidate is outside the scoped view",
    )
}

fn invalid_selection() -> Error {
    Error::new(
        ErrorCode::InvalidSelection,
        "A choice does not match the issued form",
    )
}
