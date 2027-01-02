//! `Catalog` glue over CR 309 dungeon definitions owned by `np-program-mechanics`.

use super::*;
use crate::vocabulary::dungeon::{DungeonId, DungeonRoomRef};
use np_program_mechanics::artifacts::dungeon::{initiative_ability, supplemental};
#[cfg(test)]
use crate::vocabulary::dungeon::ORDINARY_DUNGEONS;
#[cfg(test)]
use np_program_mechanics::artifacts::dungeon::{append_for_pack, definition};

impl Catalog {
    pub fn dungeon_room(
        &self,
        room: DungeonRoomRef,
    ) -> Option<(&CardDefinition, &AbilityDefinition)> {
        if usize::from(room.index) >= room.dungeon.room_count() {
            return None;
        }
        let card = self.card(room.dungeon.oracle_id())?;
        let a = card.abilities.get(usize::from(room.index))?;
        (card.card_types == [CardType::Dungeon]
            && matches!(&a.kind, AbilityKind::Triggered { event: TriggerEvent::DungeonRoom { room: expected } } if *expected == room))
            .then_some((card, a))
    }

    pub fn initiative_program(
        &self,
        take: bool,
    ) -> Option<(&CardDefinition, &AbilityDefinition)> {
        let dungeon = DungeonId::Undercity;
        let card = self.card(dungeon.oracle_id())?;
        let index = dungeon.room_count() + usize::from(!take);
        let ability = card.abilities.get(index)?;
        (card.card_types == [CardType::Dungeon] && *ability == initiative_ability(take))
            .then_some((card, ability))
    }
}

#[cfg(test)]
impl Catalog {
    /// Exercise command-zone lifecycle in isolation. A failed operand never gets
    /// a normalized instruction. This does not admit a Venture/Initiative card.
    pub(crate) fn install_dungeon_test_programs(&mut self) -> Result<(), ArtifactError> {
        self.install_test_dungeons(ORDINARY_DUNGEONS)
    }

    pub(crate) fn install_undercity_test_programs(&mut self) -> Result<(), ArtifactError> {
        self.install_test_dungeons(&[DungeonId::Undercity])
    }
}

impl Catalog {
    pub(super) fn install_test_dungeons(&mut self, dungeons: &[DungeonId]) -> Result<(), ArtifactError> {
        if self.cards.len() != self.pack_len {
            return Err(ArtifactError::new("duplicate room fixture"));
        }
        let mut cards = self.cards.clone();
        cards.extend(supplemental(
            self.schema_version,
            dungeons,
            validation::materialize_tokens,
        )?);
        let (ci, ai, _) = index_pack_cards(&cards, self.schema_version)?;
        self.cards = cards;
        self.card_index = ci;
        self.ability_index = ai;
        let mut index = EffectIndex::new();
        let held = if dungeons.contains(&DungeonId::MadMage) {
            Some(
                self.dungeon_room(DungeonRoomRef::new(DungeonId::MadMage, 5))
                    .ok_or_else(|| ArtifactError::new("no Runestone program"))?
                    .1
                    .id
                    .clone(),
            )
        } else {
            None
        };
        let mut holds = 0;
        validation::visit_issues(
            self,
            |issue| {
                if matches!(issue.stage, AdmissionStage::Ability)
                    && held.as_ref().is_some_and(|id| issue.ability.as_ref() == Some(id))
                    && issue.detail.contains("Runestone Caverns requires resolving paid play, land quota and repeated child actions")
                {
                    holds += 1;
                    Ok(())
                } else {
                    Err(ArtifactError::new(issue.detail))
                }
            },
            |id, mode, path, operand| {
                index
                    .entry(id.to_owned())
                    .or_default()
                    .entry(mode)
                    .or_default()
                    .insert(path, operand);
            },
        )?;
        if holds != usize::from(held.is_some())
            || held.as_ref().is_some_and(|id| index.contains_key(id))
        {
            return Err(ArtifactError::new(
                "expected only the unresolved Runestone admission hold",
            ));
        }
        self.effect_index = index;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use super::super::quantity::AmountExpr;
    use super::super::recipient::{CompanionGain, LifeBatch};
    use np_program_validation::token::is_exact_treasure;

    fn ability(id: String, kind: AbilityKind) -> AbilityDefinition {
        AbilityDefinition {
            id,
            kind,
            targets: vec![],
            instructions: vec![],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        }
    }

    #[test]
    fn pinned_rooms_have_native_sources_and_distinct_closed_derivatives() {
        let rows = supplemental(6, ORDINARY_DUNGEONS, validation::materialize_tokens).unwrap();
        assert_eq!(rows.len(), 8);
        for c in &rows {
            validation::validate_card(c, 6).unwrap();
            assert!(!c.source.commander_legal);
            assert!(c.spell_ability().is_none());
        }
        assert_eq!(rows.iter().filter(|c| c.token).count(), 5);
        assert_eq!(rows.iter().filter(|c| is_exact_treasure(c)).count(), 2);
        let mut catalog = fixture_catalog_v6(vec![]).unwrap();
        catalog.install_dungeon_test_programs().unwrap();
        assert_eq!(catalog.cards().len(), 0);
        let mut count = 0;
        for &d in ORDINARY_DUNGEONS {
            for index in 0..d.room_count() as u8 {
                let room = DungeonRoomRef::new(d, index);
                let (card, a) = catalog.dungeon_room(room).unwrap();
                assert_eq!(Some(card.id.as_str()), d.ordinary_oracle_id());
                assert_eq!(catalog.ability(&a.id), Some(a));
                assert_eq!(catalog.card_for_ability(&a.id).unwrap().id, card.id);
                assert_eq!(
                    a.targets.len(),
                    usize::from(matches!(
                        (d, index),
                        (DungeonId::LostMine, 3 | 5) | (DungeonId::MadMage, 3)
                    ))
                );
                assert_eq!(a.instructions.len(), 1);
                let admitted = catalog.normalized_effect(&a.id, &InstructionPath::flat(0).unwrap());
                assert_eq!(admitted.is_none(), (d, index) == (DungeonId::MadMage, 5));
                if let Operation::CreateToken {
                    token: id,
                    count: n,
                    ..
                } = &a.instructions[0]
                {
                    let t = catalog.token(id).unwrap();
                    assert_eq!(
                        *n,
                        if d == DungeonId::MadMage && index == 6 {
                            2
                        } else {
                            1
                        }
                    );
                    if d == DungeonId::Tomb {
                        assert!(t.legendary);
                        assert_eq!(t.keywords, [Keyword::Deathtouch]);
                        assert_eq!((t.power, t.toughness), (Some(4), Some(4)));
                    }
                }
                count += 1;
            }
            assert!(
                catalog
                    .dungeon_room(DungeonRoomRef::new(d, d.room_count() as u8))
                    .is_none()
            );
        }
        assert_eq!(count, 21);
        assert!(
            catalog
                .dungeon_room(DungeonRoomRef::new(DungeonId::Undercity, 0))
                .is_none()
        );
        assert!(catalog.install_dungeon_test_programs().is_err());
    }

    #[test]
    fn room_program_mutation_and_pack_spoofing_are_rejected() {
        assert!(supplemental(5, ORDINARY_DUNGEONS, validation::materialize_tokens).is_err());
        let mut rows = supplemental(6, ORDINARY_DUNGEONS, validation::materialize_tokens).unwrap();
        assert!(append_for_pack(&mut rows, 6, validation::materialize_tokens).is_err());
        let c = &mut rows[0];
        c.abilities[0].instructions = vec![Operation::Draw { amount: 1 }];
        assert!(validation::validate_card(c, 6).is_err());
        c.card_types = vec![CardType::Artifact];
        assert!(validation::validate_card(c, 6).is_err());
        let mut tokens = vec![];
        let original = definition(DungeonId::LostMine, &mut tokens).unwrap();
        tokens[0].parent_ability = original.abilities[2].id.clone();
        stamp_token_digests(&mut tokens).unwrap();
        assert!(validation::materialize_tokens(&[original], &tokens, 6).is_err());
    }

    fn initiative_fixture() -> CardDefinition {
        let id = "73000000-0000-4000-8000-000000000021";
        let mut card = definition(DungeonId::Undercity, &mut Vec::new()).unwrap();
        card.id = id.into();
        card.name = "Take the initiative witness".into();
        card.card_types = vec![CardType::Sorcery];
        card.mana_cost = Some(ManaCost {
            generic: 1,
            colored: [0; 6],
        });
        card.source = fixture_card_provenance();
        let mut program = ability(format!("{id}:spell:front"), AbilityKind::Spell);
        program.instructions.push(Operation::TakeInitiative);
        card.abilities = vec![program];
        card
    }

    #[test]
    fn undercity_catalog_registers_nine_closed_rooms_and_two_inherent_triggers() {
        let catalog = fixture_catalog_v6(vec![initiative_fixture()]).unwrap();
        let dungeon = DungeonId::Undercity;
        let room = |index| {
            catalog
                .dungeon_room(DungeonRoomRef::new(dungeon, index))
                .unwrap()
        };
        let (definition, _) = room(0);
        assert_eq!(definition.id, dungeon.oracle_id());
        assert!(!definition.source.commander_legal);
        assert!(definition.spell_ability().is_none());
        assert_eq!(catalog.cards().len(), 1);
        assert!(
            catalog
                .dungeon_room(DungeonRoomRef::new(DungeonId::LostMine, 0))
                .is_none()
        );
        assert_eq!(definition.abilities.len(), 11);

        for index in 0..9u8 {
            let (owner, program) = room(index);
            assert_eq!(owner.id, definition.id);
            assert_eq!(program.id, format!("{}:room:front:{index}", owner.id));
            assert_eq!(catalog.ability(&program.id), Some(program));
            assert_eq!(
                program.targets.len(),
                usize::from(matches!(index, 1 | 3 | 4))
            );
            assert_eq!(program.instructions.len(), 1);
            assert!(
                catalog
                    .normalized_effect(&program.id, &InstructionPath::flat(0).unwrap())
                    .is_some()
            );
        }
        assert!(
            catalog
                .dungeon_room(DungeonRoomRef::new(dungeon, 9))
                .is_none()
        );
        assert!(
            catalog
                .dungeon_room(DungeonRoomRef::new(dungeon, 10))
                .is_none()
        );
        assert!(
            matches!(room(0).1.instructions.as_slice(), [Operation::Library {
            instruction: LibraryInstruction::Selection { selection: LibrarySelection::SearchLibrary {
                filter, destination: LibrarySearchDestination::Hand, max_count: 1,
                max_count_expr: None, reveal: true, ordered: false, exile_free_cast_this_turn: false,
            }}
        }] if filter.types_all == [CardType::Land] && filter.supertypes_all == ["basic"])
        );
        assert_eq!(
            room(1).1.instructions,
            [Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 2,
            }]
        );
        assert_eq!(
            room(2).1.instructions,
            [Operation::Library {
                instruction: LibraryInstruction::Scry { count: 2 }
            }]
        );
        assert_eq!(room(3).1.targets, [TargetRequirement::Player]);
        assert_eq!(
            room(3).1.instructions,
            [Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(5),
                    losers: RecipientRef::AnnouncedTarget { slot: 0 },
                    gain: CompanionGain::None,
                }
            }]
        );
        assert_eq!(
            room(4).1.instructions,
            [Operation::Goad {
                target: 0,
                rest_of_game: false
            }]
        );
        assert_eq!(room(6).1.instructions, [Operation::Draw { amount: 1 }]);
        assert_eq!(
            room(8).1.instructions,
            [Operation::DungeonThroneOfTheDeadThree]
        );

        let reward = |index| {
            let [
                Operation::CreateToken {
                    token, count: 1, ..
                },
            ] = room(index).1.instructions.as_slice()
            else {
                panic!("Undercity reward must create one exact token")
            };
            catalog.token(token).unwrap()
        };
        assert!(is_exact_treasure(reward(5)));
        let skeleton = reward(7);
        assert_eq!(skeleton.subtypes, ["skeleton"]);
        assert_eq!(skeleton.colors, [ManaColor::Black]);
        assert_eq!(skeleton.keywords, [Keyword::Menace]);
        assert_eq!((skeleton.power, skeleton.toughness), (Some(4), Some(1)));
        for take in [true, false] {
            let (owner, program) = catalog.initiative_program(take).unwrap();
            assert_eq!(owner.id, definition.id);
            assert_eq!(*program, initiative_ability(take));
            assert!(
                catalog
                    .normalized_effect(&program.id, &InstructionPath::flat(0).unwrap())
                    .is_some()
            );
        }
    }

    #[test]
    fn undercity_rejects_altered_definition_and_authored_catalog_operands() {
        let dungeon = DungeonId::Undercity;
        let original = definition(dungeon, &mut Vec::new()).unwrap();
        assert!(validation::validate_card(&original, 6).is_ok());
        assert!(append_for_pack(&mut vec![original.clone()], 6, validation::materialize_tokens).is_err());

        let mut swapped = original.clone();
        swapped.abilities.swap(0, 1);
        assert!(validation::validate_card(&swapped, 6).is_err());
        let mut near_miss = original.clone();
        near_miss.abilities[3].targets = vec![TargetRequirement::OpponentPlayer];
        assert!(validation::validate_card(&near_miss, 6).is_err());
        let mut shortened = original;
        shortened.abilities.pop();
        assert!(validation::validate_card(&shortened, 6).is_err());

        for op in [
            Operation::VentureIntoUndercity,
            Operation::DungeonThroneOfTheDeadThree,
        ] {
            let mut forged = initiative_fixture();
            forged.abilities[0].instructions = vec![op];
            assert!(append_for_pack(&mut vec![forged], 6, validation::materialize_tokens).is_err());
        }
        let mut forged = initiative_fixture();
        let mut swapped_trigger = initiative_ability(false);
        swapped_trigger.id = format!("{}:forged", forged.id);
        forged.abilities.push(swapped_trigger);
        assert!(append_for_pack(&mut vec![forged], 6, validation::materialize_tokens).is_err());
    }
}
