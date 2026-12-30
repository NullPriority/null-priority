//! Copiable and earlier-layer facts of an exact current occurrence.

use std::borrow::Cow;

use super::definition;
use crate::game::artifacts::continuous::{AttachedFormChange, RecipientBinding};
use crate::game::artifacts::{AbilityKind, CardDefinition, CardType, Catalog, ManaColor};
use crate::game::attachments::current_object_attachment;
use crate::game::state::{AttachmentEffect, Card, FaceDownForm, State, Zone};
use crate::game::wire::{Error, ErrorCode};

pub(super) struct EarlyFacts<'a> {
    pub printed: Option<&'a CardDefinition>,
    pub types: Cow<'a, [CardType]>,
    pub subtypes: Cow<'a, [String]>,
    pub colors: Cow<'a, [ManaColor]>,
    pub base_override: Option<(i32, i32)>,
    pub ability_loss_at: Option<u64>,
}

impl<'a> EarlyFacts<'a> {
    pub(super) fn printed(printed: &'a CardDefinition) -> Self {
        Self {
            printed: Some(printed),
            types: Cow::Borrowed(&printed.card_types),
            subtypes: Cow::Borrowed(&printed.subtypes),
            colors: Cow::Borrowed(&printed.colors),
            base_override: None,
            ability_loss_at: None,
        }
    }

    pub(super) fn has_type(&self, kind: CardType) -> bool {
        self.types.contains(&kind)
    }

    pub(super) fn name(&self) -> &'a str {
        self.printed.map_or("", |printed| printed.name.as_str())
    }
}

enum FormEdit<'a> {
    Attached(&'a AttachedFormChange),
    RemoveCreature,
}

pub(super) fn early_facts<'a>(
    state: &State,
    catalog: &'a Catalog,
    card: &Card,
) -> Result<EarlyFacts<'a>, Error> {
    let reference = card.reference();
    let mut facts = if card.face_down {
        if catalog.schema_version() < 6
            || state.face_down_form(reference) != Some(FaceDownForm::Manifest)
        {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "face-down characteristics require the admitted manifest form",
            ));
        }
        EarlyFacts {
            printed: None,
            types: Cow::Borrowed(&[CardType::Creature]),
            subtypes: Cow::Borrowed(&[]),
            colors: Cow::Borrowed(&[]),
            base_override: Some((2, 2)),
            ability_loss_at: None,
        }
    } else {
        EarlyFacts::printed(definition(catalog, card)?)
    };
    if card.zone != Zone::Battlefield || catalog.schema_version() < 6 {
        return Ok(facts);
    }
    if let Some(additional_type) = state
        .copied_token_form(reference)
        .and_then(|form| form.additional_type)
        && !facts.types.contains(&additional_type)
    {
        facts.types.to_mut().push(additional_type);
    }

    let mut edits = Vec::new();
    if card.attachment_effect == Some(AttachmentEffect::RemoveCreatureType)
        && let Some(link) = current_object_attachment(state, reference)?
    {
        edits.push((
            link.timestamp.unwrap_or(card.timestamp),
            FormEdit::RemoveCreature,
        ));
    }
    for &source in &card.attachments {
        let Some(link) = current_object_attachment(state, source)? else {
            continue;
        };
        if link.recipient != reference {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "form source is attached to another occurrence",
            ));
        }
        let source = state.object(source)?;
        if source.face_down {
            continue;
        }
        // The first typed form providers are Auras. Their own static abilities
        // are outside the admitted creature-form recipient scope.
        for ability in &definition(catalog, source)?.abilities {
            let AbilityKind::QualifiedContinuous { modifier } = &ability.kind else {
                continue;
            };
            let Some(form) = &modifier.form else {
                continue;
            };
            if matches!(
                modifier.base.recipients,
                RecipientBinding::AttachedObject { .. }
            ) {
                edits.push((
                    link.timestamp.unwrap_or(source.timestamp),
                    FormEdit::Attached(form),
                ));
            }
        }
    }
    edits.sort_by_key(|(timestamp, _)| *timestamp);
    for (timestamp, edit) in edits {
        match edit {
            FormEdit::Attached(AttachedFormChange::CreatureForm {
                subtype,
                color,
                base_power,
                base_toughness,
            }) => {
                facts.types = Cow::Borrowed(&[CardType::Creature]);
                facts.subtypes = Cow::Borrowed(std::slice::from_ref(subtype));
                if let Some(color) = color {
                    facts.colors = Cow::Borrowed(std::slice::from_ref(color));
                }
                facts.base_override = Some((*base_power, *base_toughness));
                facts.ability_loss_at = Some(timestamp);
            }
            FormEdit::Attached(AttachedFormChange::AddCreatureSubtype { subtype }) => {
                if facts.types.contains(&CardType::Creature) && !facts.subtypes.contains(subtype) {
                    facts.subtypes.to_mut().push(subtype.clone());
                }
            }
            FormEdit::RemoveCreature => {
                if facts.types.contains(&CardType::Creature) {
                    facts
                        .types
                        .to_mut()
                        .retain(|kind| *kind != CardType::Creature);
                    let remains_equipment = facts.types.contains(&CardType::Artifact);
                    facts.subtypes.to_mut().retain(|subtype| {
                        remains_equipment && subtype.eq_ignore_ascii_case("equipment")
                    });
                }
            }
        }
    }
    Ok(facts)
}
