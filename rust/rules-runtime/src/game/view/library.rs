//! App transport for one authorized native library decision.

use crate::game::artifacts::library::{BasicLandDestination, LibraryInstruction};
use crate::game::artifacts::{CardId, CardType, ManaColor, ManaCost};
use crate::game::effects::PrivateOperand;
use crate::game::state::SeatId;
use crate::game::wire::{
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
pub(crate) struct PrivateSelectionAdvice {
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
        hand: bool,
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
            LibraryInstruction::Scry { .. } => Ok(Self::Scry {
                top: slot("scry_top")?,
                bottom: slot("scry_bottom")?,
            }),
            LibraryInstruction::Surveil { .. } => Ok(Self::Surveil {
                top: slot("surveil_top")?,
                graveyard: slot("surveil_graveyard")?,
            }),
            LibraryInstruction::Explore { .. } => Ok(Self::Explore {
                top: slot("explore_top")?,
                graveyard: slot("explore_graveyard")?,
            }),
            LibraryInstruction::SearchBasicLand { destination } => Ok(Self::Search {
                cards: slot("search_cards")?,
                destination,
            }),
            LibraryInstruction::Selection { .. }
            | LibraryInstruction::Shuffle
            | LibraryInstruction::SearchTargetControllerBasic { .. }
            | LibraryInstruction::RevealLandOrHand
            | LibraryInstruction::ExileTopAndPermit { .. }
            | LibraryInstruction::Mill { .. } => Err(unscoped_candidate()),
        }
    }
}

pub(super) fn domain(kind: LibraryInstruction, offer: &Offer) -> Result<&[ChoiceValue], Error> {
    Ok(match LibraryForm::for_offer(kind, offer)? {
        LibraryForm::Scry { top, bottom } if top.options == bottom.options => &top.options,
        LibraryForm::Surveil { top, graveyard } if top.options == graveyard.options => &top.options,
        LibraryForm::Explore { top, graveyard } if top.options == graveyard.options => &top.options,
        LibraryForm::Scry { .. } | LibraryForm::Surveil { .. } | LibraryForm::Explore { .. } => {
            return Err(unscoped_candidate());
        }
        LibraryForm::Search { cards, .. } | LibraryForm::Selection { cards, .. } => &cards.options,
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
        Ok(Some(Self {
            decision,
            previews: &advice.options,
            form: LibraryForm::Selection {
                cards,
                ordered: advice.ordered,
                hand: matches!(&advice.operand, PrivateOperand::Hand(_)),
            },
        }))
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
            form: LibraryForm::for_offer(advice.kind, offer)?,
            previews: &advice.options,
        }))
    }
    pub(super) fn decision_kind(&self) -> &'static str {
        match &self.form {
            LibraryForm::Scry { .. }
            | LibraryForm::Surveil { .. }
            | LibraryForm::Explore { .. } => "semantic.choice",
            LibraryForm::Search { .. } => "semantic.search",
            LibraryForm::Selection { .. } => "semantic.choice",
        }
    }

    fn alias_prefix(&self) -> String {
        format!("library-{}-", self.decision.0)
    }

    pub(super) fn project(&self, artwork_seat: &str) -> Result<(Value, Value), Error> {
        let (slot, alternate) = match &self.form {
            LibraryForm::Scry { top, bottom } => (*top, Some(*bottom)),
            LibraryForm::Surveil { top, graveyard }
            | LibraryForm::Explore { top, graveyard } => (*top, Some(*graveyard)),
            LibraryForm::Search { cards, .. } | LibraryForm::Selection { cards, .. } => {
                (*cards, None)
            }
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
            LibraryForm::Scry { .. } => (
                json!({
                    "name": "cards", "control": "ordered_partition", "label": "Cards", "required": true,
                    "options": options, "partitions": {
                        "top": {"label": "Top of library", "order": "top_to_bottom"},
                        "bottom": {"label": "Bottom of library", "order": "bottom_to_top"},
                    },
                }),
                json!({"operation": "scry", "preview_cards": previews}),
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
            LibraryForm::Selection {
                cards,
                ordered,
                hand,
            } => (
                json!({"name": "selection_cards", "control": "refs", "label": if *ordered {"Order cards"} else {"Choose cards"},
                    "required": cards.min > 0, "minimum": cards.min, "maximum": cards.max, "ordered": ordered, "options": options}),
                json!({"operation": "private_selection", "preview_cards": previews,
                    "presentation": {"title": if *hand {"Choose from the hand"} else {"Choose from the library"}}}),
                "Confirm selection",
            ),
        };
        Ok((
            json!({"v": 1, "submit_label": label, "fields": [field]}),
            context,
        ))
    }

    pub(super) fn selection(&self, raw: Map<String, Value>) -> Result<Selection, Error> {
        if raw.len() != 1 {
            return Err(invalid_selection());
        }
        let choices = match &self.form {
            LibraryForm::Scry { top, bottom } => {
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
            LibraryForm::Selection { cards, .. } => {
                vec![self.lane(cards, raw.get("selection_cards"))?]
            }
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
