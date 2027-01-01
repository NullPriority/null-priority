//! CR 309 supplemental definitions, including Undercity. The room material is pinned by the
//! program fingerprints below (ordered canonical JSON arrays from
//! quorune/semantic_packs/compiled-dungeon-rooms.json). Outside the deck pack,
//! these have no cast face, cost, spell ability or Commander legality.
use super::instruction::{NextTurnCreatureChange, TombChoiceRoom};
use super::quantity::AmountExpr;
use super::recipient::{CompanionGain, LifeBatch};
use super::*;
use crate::vocabulary::dungeon::{ALL_DUNGEONS, DungeonId, DungeonRoomRef, ORDINARY_DUNGEONS};
use np_game_types::object::Zone;

impl DungeonId {
    pub const fn ordinary_oracle_id(self) -> Option<&'static str> {
        match self {
            Self::Undercity => None,
            _ => Some(self.oracle_id()),
        }
    }

    pub const fn oracle_id(self) -> &'static str {
        match self {
            Self::LostMine => "5c446a7f-0301-4343-b0df-146cf2db605b",
            Self::MadMage => "30d0398c-bf5a-4b30-936f-afdb5a109b4b",
            Self::Tomb => "d2ea2605-0ca0-4782-851d-e706bd0114e4",
            Self::Undercity => "36b61021-72f0-4c22-a41d-9b2f093d7ca8",
        }
    }
}

fn provenance(dungeon: DungeonId) -> Result<CardProvenance, ArtifactError> {
    let (oracle, rulings, program) = match dungeon {
        DungeonId::LostMine => (
            "55879de18ec50882cd575a146ec21bef3f9b9af6889835be4a1d9f15cc0220c5",
            "de1fbfc41596011f0ec9af63e62673ac7b236aea114236bb52a8396a7aebed24",
            "8d650203147f6077817dde9a801e4aceede3163f6c2b450c017848f6c6c34e88",
        ),
        DungeonId::MadMage => (
            "9d45d5133873200e22cffb9957e6e6162cc8af5f3ebea9499c34a46e7bfbd40e",
            "1c04a8dc72a51dfa5c3dbd77226a776d12c60496c5e649db7bea9583bc44cfa8",
            "328815f5a320cde4e84b6ee129390ab4131691e1388a75d7f818e7826b56fcb4",
        ),
        DungeonId::Tomb => (
            "7440b5707e9acbe5a3fcf6f6acbe7be3049a10ca36e085cefb76b84d11d399fb",
            "bba313ed166bf68eeb5d0a4716a6b51497574a7ef2747c8baf4da3e38344aed9",
            "44b694d617908ff13a0e0f2973fb616ded16fe533a7899d83efedacfea09346a",
        ),
        DungeonId::Undercity => (
            "7d6fee7a515876c03f8b3e69ecaad666b11ec47d91ebaa7fe1346b69da514ccd",
            "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945",
            "7a374e16a5ed256d1b571d2e2416aeea26028acf0604c225a047033e8a07e992",
        ),
    };
    Ok(CardProvenance {
        oracle_source_hash: oracle.into(),
        rulings_source_hash: rulings.into(),
        card_program_fingerprint: program.into(),
        commander_legal: false,
    })
}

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

fn treasure(id: &str) -> AbilityDefinition {
    let activation = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
        cost: ActivationCost {
            mana: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            tap_source: true,
            untap_source: false,
            sacrifice_source: true,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
            ManaColor::White,
            ManaColor::Blue,
            ManaColor::Black,
            ManaColor::Red,
            ManaColor::Green,
        ]))),
        spend_restriction: None,
        requirements: Default::default(),
    };
    ability(
        format!("{id}:mana:0"),
        AbilityKind::Activated { activation },
    )
}

enum Reward {
    Goblin,
    Treasure,
    Skeleton,
    MenacingSkeleton,
    Atropal,
}

fn create_token(
    card: &str,
    parent: &str,
    reward: Reward,
    tokens: &mut Vec<TokenDefinition>,
) -> Result<Operation, ArtifactError> {
    let path = InstructionPath::flat(0)
        .ok_or_else(|| ArtifactError::new("invalid room instruction root"))?;
    let id = derivative_address::derivative_id(parent, &path)?;
    let mut token = TokenDefinition {
        parent_card: card.into(),
        parent_ability: parent.into(),
        id: id.clone(),
        instruction_path: None,
        definition_sha256: String::new(),
        name: String::new(),
        card_types: vec![CardType::Creature],
        legendary: false,
        subtypes: vec![],
        colors: vec![],
        power: Some(1),
        toughness: Some(1),
        keywords: vec![],
        abilities: vec![],
    };
    let mut count = 1;
    match reward {
        Reward::Goblin => {
            token.name = "Goblin Token".into();
            token.subtypes.push("goblin".into());
            token.colors.push(ManaColor::Red);
        }
        Reward::Treasure => {
            token.name = "Treasure Token".into();
            token.card_types = vec![CardType::Artifact];
            token.subtypes.push("treasure".into());
            token.power = None;
            token.toughness = None;
            token.abilities.push(treasure(&id));
        }
        Reward::Skeleton => {
            token.name = "Skeleton Token".into();
            token.subtypes.push("skeleton".into());
            token.colors.push(ManaColor::Black);
            count = 2;
        }
        Reward::MenacingSkeleton => {
            token.name = "Skeleton Token".into();
            token.subtypes.push("skeleton".into());
            token.colors.push(ManaColor::Black);
            token.power = Some(4);
            token.keywords.push(Keyword::Menace);
        }
        Reward::Atropal => {
            token.name = "The Atropal".into();
            token.subtypes = vec!["god".into(), "horror".into()];
            token.colors.push(ManaColor::Black);
            token.power = Some(4);
            token.toughness = Some(4);
            token.legendary = true;
            token.keywords.push(Keyword::Deathtouch);
        }
    }
    tokens.push(token);
    Ok(Operation::CreateToken {
        token: id,
        count,
        recipient: None,
        tapped: false,
        attacking: false,
        cleanup: None,
    })
}

fn room_ability(
    card: &str,
    room: DungeonRoomRef,
    tokens: &mut Vec<TokenDefinition>,
) -> Result<AbilityDefinition, ArtifactError> {
    use DungeonId::{LostMine, MadMage, Tomb, Undercity};
    let id = format!("{card}:room:front:{}", room.index);
    let mut def = ability(
        id,
        AbilityKind::Triggered {
            event: TriggerEvent::DungeonRoom { room },
        },
    );
    if matches!(
        (room.dungeon, room.index),
        (LostMine, 3 | 5) | (MadMage, 3) | (Undercity, 1 | 4)
    ) {
        def.targets.push(TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                ..Default::default()
            },
        });
    }
    if (room.dungeon, room.index) == (Undercity, 3) {
        def.targets.push(TargetRequirement::Player);
    }
    let scry = |count| Operation::Library {
        instruction: LibraryInstruction::Scry { count },
    };
    let op = match (room.dungeon, room.index) {
        (LostMine, 0) | (MadMage, 1) => scry(1),
        (LostMine, 1) => create_token(card, &def.id, Reward::Goblin, tokens)?,
        (LostMine, 2) | (MadMage, 2) => create_token(card, &def.id, Reward::Treasure, tokens)?,
        (LostMine, 3) => Operation::AddCounters {
            target: 0,
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        },
        (LostMine, 4) => Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(1),
                losers: RecipientRef::Opponents,
                gain: CompanionGain::Simultaneous {
                    amount: AmountExpr::Fixed(1),
                    recipient: RecipientRef::Controller,
                },
            },
        },
        (LostMine, 5) => Operation::ModifyCreatureUntilControllerNextTurn {
            target: 0,
            change: NextTurnCreatureChange::PowerPenaltyFour,
        },
        (LostMine, 6) => Operation::Draw { amount: 1 },
        (MadMage, 0) => Operation::GainLife { amount: 1 },
        (MadMage, 3) => Operation::ModifyCreatureUntilControllerNextTurn {
            target: 0,
            change: NextTurnCreatureChange::CantAttack,
        },
        (MadMage, 4) => scry(2),
        (MadMage, 5) => Operation::DungeonRunestoneCaverns,
        (MadMage, 6) => create_token(card, &def.id, Reward::Skeleton, tokens)?,
        (MadMage, 7) => scry(3),
        (MadMage, 8) => Operation::DungeonMadWizardLair,
        (Tomb, 0) => Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(1),
                losers: RecipientRef::AllPlayers,
                gain: CompanionGain::None,
            },
        },
        (Tomb, 1) => Operation::TombChoice {
            room: TombChoiceRoom::VeilsOfFear,
        },
        (Tomb, 2) => Operation::TombChoice {
            room: TombChoiceRoom::SandfallCell,
        },
        (Tomb, 3) => Operation::TombChoice {
            room: TombChoiceRoom::Oubliette,
        },
        (Tomb, 4) => create_token(card, &def.id, Reward::Atropal, tokens)?,
        (Undercity, 0) => Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    filter: LibraryCardFilter {
                        types_all: vec![CardType::Land],
                        supertypes_all: vec!["basic".into()],
                        ..Default::default()
                    },
                    max_count: 1,
                    max_count_expr: None,
                    destination: LibrarySearchDestination::Hand,
                    reveal: true,
                    ordered: false,
                    exile_free_cast_this_turn: false,
                },
            },
        },
        (Undercity, 1) => Operation::AddCounters {
            target: 0,
            kind: CounterKind::PlusOnePlusOne,
            count: 2,
        },
        (Undercity, 2) => scry(2),
        (Undercity, 3) => Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(5),
                losers: RecipientRef::AnnouncedTarget { slot: 0 },
                gain: CompanionGain::None,
            },
        },
        (Undercity, 4) => Operation::Goad {
            target: 0,
            rest_of_game: false,
        },
        (Undercity, 5) => create_token(card, &def.id, Reward::Treasure, tokens)?,
        (Undercity, 6) => Operation::Draw { amount: 1 },
        (Undercity, 7) => create_token(card, &def.id, Reward::MenacingSkeleton, tokens)?,
        (Undercity, 8) => Operation::DungeonThroneOfTheDeadThree,
        _ => return Err(ArtifactError::new("no pinned dungeon room program")),
    };
    def.instructions.push(op);
    Ok(def)
}

fn initiative_ability(take: bool) -> AbilityDefinition {
    let card = DungeonId::Undercity.oracle_id();
    let tag = if take { "take" } else { "venture" };
    let mut program = ability(
        format!("{card}:initiative:{tag}"),
        AbilityKind::Triggered {
            event: TriggerEvent::Initiative { take },
        },
    );
    program.instructions.push(if take {
        Operation::TakeInitiative
    } else {
        Operation::VentureIntoUndercity
    });
    program
}

fn definition(
    dungeon: DungeonId,
    tokens: &mut Vec<TokenDefinition>,
) -> Result<CardDefinition, ArtifactError> {
    let id = dungeon.oracle_id();
    let mut abilities = vec![];
    for index in 0..dungeon.room_count() {
        let room = DungeonRoomRef::new(
            dungeon,
            u8::try_from(index).map_err(|_| ArtifactError::new("room index overflow"))?,
        );
        abilities.push(room_ability(id, room, tokens)?);
    }
    if dungeon == DungeonId::Undercity {
        abilities.extend([initiative_ability(true), initiative_ability(false)]);
    }
    Ok(CardDefinition {
        id: id.into(),
        name: dungeon.display_name().into(),
        layout: Default::default(),
        secondary_face: None,
        card_types: vec![CardType::Dungeon],
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        token: false,
        subtypes: vec![],
        power: None,
        toughness: None,
        keywords: vec![],
        colors: vec![],
        color_identity: vec![],
        mana_cost: None,
        aura_enchant: None,
        saga_final_chapter: None,
        abilities,
        source: provenance(dungeon)?,
    })
}

pub(super) fn exact_definition(card: &CardDefinition) -> bool {
    ALL_DUNGEONS.iter().copied().find(|d| d.oracle_id() == card.id)
        .is_some_and(|d| definition(d,&mut vec![]).is_ok_and(|pinned|matches!((serde_json::to_value(pinned),serde_json::to_value(card)), (Ok(x),Ok(y)) if x==y)))
}

fn is_supplemental_trigger(a: &AbilityDefinition) -> bool {
    matches!(
        a.kind,
        AbilityKind::Triggered {
            event: TriggerEvent::DungeonRoom { .. } | TriggerEvent::Initiative { .. }
        }
    )
}

fn supplemental(version: u16, owners: &[DungeonId]) -> Result<Vec<CardDefinition>, ArtifactError> {
    if version < 6 {
        return Err(ArtifactError::new("dungeons require schema-v6"));
    }
    let mut tokens = vec![];
    let mut cards = owners
        .iter()
        .map(|&d| definition(d, &mut tokens))
        .collect::<Result<Vec<_>, _>>()?;
    stamp_token_digests(&mut tokens)?;
    let derivatives = validation::materialize_tokens(&cards, &tokens, version)?;
    cards.extend(derivatives);
    Ok(cards)
}

// Reserve room identities before accepting any external input, including secondary faces.
// Supply each inventory only for a typed producer. An Initiative-only pack does not
// silently open ordinary dungeon choices, and a Venture-only pack cannot enter Undercity.
pub(super) fn append_for_pack(
    cards: &mut Vec<CardDefinition>,
    version: u16,
) -> Result<(), ArtifactError> {
    let mut venture = false;
    let mut initiative = false;
    for card in cards.iter() {
        if ALL_DUNGEONS.iter().any(|d| d.oracle_id() == card.id)
            || card.has_type(CardType::Dungeon)
            || card
                .secondary_face
                .as_ref()
                .is_some_and(|f| f.card_types.contains(&CardType::Dungeon))
        {
            return Err(ArtifactError::new("dungeon definitions are catalog-owned"));
        }
        for a in card
            .abilities
            .iter()
            .chain(card.secondary_face.iter().flat_map(|f| f.abilities.iter()))
        {
            if is_supplemental_trigger(a) {
                return Err(ArtifactError::new(
                    "dungeon or Initiative trigger outside its catalog owner",
                ));
            }
            for body in a.all_instruction_bodies() {
                let mut sealed_operand = false;
                instruction_path::visit_instruction_paths(body, |_, op| {
                    venture |= matches!(op, Operation::VentureIntoDungeon);
                    initiative |= matches!(op, Operation::TakeInitiative);
                    sealed_operand |= matches!(
                        op,
                        Operation::VentureIntoUndercity | Operation::DungeonThroneOfTheDeadThree
                    );
                })
                .map_err(ArtifactError::new)?;
                if sealed_operand {
                    return Err(ArtifactError::new(
                        "catalog-owned Undercity operation in an authored card",
                    ));
                }
            }
        }
    }
    if venture || initiative {
        let mut owners = Vec::with_capacity(ALL_DUNGEONS.len());
        if venture {
            owners.extend_from_slice(ORDINARY_DUNGEONS);
        }
        if initiative {
            owners.push(DungeonId::Undercity);
        }
        cards.extend(supplemental(version, &owners)?);
    }
    Ok(())
}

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
        (card.card_types==[CardType::Dungeon] && matches!(&a.kind,AbilityKind::Triggered{event:TriggerEvent::DungeonRoom{room:expected}} if *expected==room)).then_some((card,a))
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
        cards.extend(supplemental(self.schema_version, dungeons)?);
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

    #[test]
    fn pinned_rooms_have_native_sources_and_distinct_closed_derivatives() {
        let rows = supplemental(6, ORDINARY_DUNGEONS).unwrap();
        assert_eq!(rows.len(), 8);
        for c in &rows {
            validation::validate_card(c, 6).unwrap();
            assert!(!c.source.commander_legal);
            assert!(c.spell_ability().is_none());
        }
        assert_eq!(rows.iter().filter(|c| c.token).count(), 5);
        assert_eq!(
            rows.iter().filter(|c| token::is_exact_treasure(c)).count(),
            2
        );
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
        assert!(supplemental(5, ORDINARY_DUNGEONS).is_err());
        let mut rows = supplemental(6, ORDINARY_DUNGEONS).unwrap();
        assert!(append_for_pack(&mut rows, 6).is_err());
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
        assert!(token::is_exact_treasure(reward(5)));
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
        assert!(append_for_pack(&mut vec![original.clone()], 6).is_err());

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
            assert!(append_for_pack(&mut vec![forged], 6).is_err());
        }
        let mut forged = initiative_fixture();
        let mut swapped_trigger = initiative_ability(false);
        swapped_trigger.id = format!("{}:forged", forged.id);
        forged.abilities.push(swapped_trigger);
        assert!(append_for_pack(&mut vec![forged], 6).is_err());
    }
}
