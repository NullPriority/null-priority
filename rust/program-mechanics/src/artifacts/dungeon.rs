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

pub fn initiative_ability(take: bool) -> AbilityDefinition {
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

pub fn definition(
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

pub fn exact_definition(card: &CardDefinition) -> bool {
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

pub fn supplemental(
    version: u16,
    owners: &[DungeonId],
    materialize_tokens: impl FnOnce(&[CardDefinition], &[TokenDefinition], u16) -> Result<Vec<CardDefinition>, ArtifactError>,
) -> Result<Vec<CardDefinition>, ArtifactError> {
    if version < 6 {
        return Err(ArtifactError::new("dungeons require schema-v6"));
    }
    let mut tokens = vec![];
    let mut cards = owners
        .iter()
        .map(|&d| definition(d, &mut tokens))
        .collect::<Result<Vec<_>, _>>()?;
    stamp_token_digests(&mut tokens)?;
    let derivatives = materialize_tokens(&cards, &tokens, version)?;
    cards.extend(derivatives);
    Ok(cards)
}

// Reserve room identities before accepting any external input, including secondary faces.
// Supply each inventory only for a typed producer. An Initiative-only pack does not
// silently open ordinary dungeon choices, and a Venture-only pack cannot enter Undercity.
pub fn append_for_pack(
    cards: &mut Vec<CardDefinition>,
    version: u16,
    materialize_tokens: impl FnOnce(&[CardDefinition], &[TokenDefinition], u16) -> Result<Vec<CardDefinition>, ArtifactError>,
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
        cards.extend(supplemental(version, &owners, materialize_tokens)?);
    }
    Ok(())
}
