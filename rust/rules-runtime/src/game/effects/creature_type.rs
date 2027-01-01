//! Draft for effects/creature_type.rs at 7b441dafa. The scheduler owns command issuance.
//! The effects dispatcher must supply the authenticated public prefix from the event journal.
use super::{bindings, invalid_state, path};
use crate::game::artifacts::{Catalog, CreatureTypeChoiceEffect, Operation};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::scheduler::{StackEntry, apnap_order};
use crate::game::state::{SeatId, StackId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};
use serde::{Deserialize, Serialize};

const SLOT: &str = "choose_creature_type";

// Regenerate against the pinned CR 205.3m and quorune/creature_subtypes.py.
// Keep this vocabulary at a shared owner when other use sites migrate.
pub(crate) const TYPES: &[&str] = &[
    "advisor", "aenar", "aetherborn", "alien", "ally", "andorian",
    "android", "angel", "antelope", "ape", "archer", "archon",
    "armadillo", "army", "artificer", "assassin", "assembly-worker", "astartes",
    "atog", "aurochs", "avatar", "azra", "badger", "bajoran",
    "balloon", "barbarian", "bard", "basilisk", "bat", "bear",
    "beast", "beaver", "beeble", "beholder", "berserker", "betazoid",
    "bird", "bison", "blinkmoth", "boar", "bolian", "borg",
    "brikar", "bringer", "brushwagg", "c'tan", "caitian", "camarid",
    "camel", "capybara", "cardassian", "caribou", "carrier", "cat",
    "centaur", "child", "chimera", "citizen", "cleric", "clown",
    "cockatrice", "construct", "coward", "coyote", "crab", "crocodile",
    "custodes", "cyberman", "cyclops", "dalek", "dauthi", "demigod",
    "demon", "denobulan", "deserter", "detective", "devil", "dinosaur",
    "djinn", "doctor", "dog", "dragon", "drake", "dreadnought",
    "drix", "drone", "druid", "dryad", "dwarf", "echidna",
    "edosian", "efreet", "egg", "el-aurian", "elder", "eldrazi",
    "elemental", "elephant", "elf", "elk", "employee", "eternal",
    "excalbian", "eye", "faerie", "ferengi", "ferret", "fish",
    "flagbearer", "fox", "fractal", "frog", "fungus", "gamer",
    "gamma", "gargoyle", "germ", "giant", "giraffe", "gith",
    "glimmer", "gnoll", "gnome", "goat", "goblin", "god",
    "golem", "gorgon", "gorn", "graveborn", "gremlin", "griffin",
    "guest", "hag", "halfling", "hamster", "harpy", "hedgehog",
    "hellion", "hero", "hippo", "hippogriff", "hirogen", "homarid",
    "homunculus", "horror", "horse", "human", "hydra", "hyena",
    "illusion", "illyrian", "imp", "incarnation", "inhuman", "inkling",
    "inquisitor", "insect", "jackal", "jellyfish", "jem'hadar", "juggernaut",
    "kangaroo", "kavu", "kelpien", "kirin", "kithkin", "klingon",
    "knight", "kobold", "kor", "kraken", "kree", "kwejian",
    "lamia", "lammasu", "lanthanite", "leech", "lemur", "leviathan",
    "lhurgoyf", "licid", "lizard", "llama", "lobster", "manticore",
    "masticore", "medusan", "melkotian", "mercenary", "merfolk", "metathran",
    "minion", "minotaur", "mite", "mole", "monger", "mongoose",
    "monk", "monkey", "moogle", "moonfolk", "mount", "mouse",
    "mutant", "myr", "mystic", "na'kuhl", "nautilus", "necron",
    "nephilim", "nightmare", "nightstalker", "ninja", "noble", "noggle",
    "nomad", "nymph", "ocampa", "octopus", "officer", "ogre",
    "ooze", "orb", "orc", "orgg", "orion", "otter",
    "ouphe", "ox", "oyster", "pangolin", "peasant", "pegasus",
    "pentavite", "performer", "pest", "phelddagrif", "phoenix", "phyrexian",
    "pilot", "pincher", "pirate", "plant", "platypus", "porcupine",
    "possum", "praetor", "primarch", "prism", "processor", "q",
    "qu", "rabbit", "raccoon", "ranger", "rat", "rebel",
    "reflection", "rhino", "rigger", "robot", "rogue", "romulan",
    "sable", "salamander", "samurai", "sand", "saproling", "satyr",
    "scarecrow", "scientist", "scion", "scorpion", "scout", "sculpture",
    "seal", "serf", "serpent", "servo", "shade", "shaman",
    "shapeshifter", "shark", "sheep", "shi'ar", "siren", "skeleton",
    "skrull", "skunk", "slith", "sliver", "sloth", "slug",
    "snail", "snake", "soldier", "soltari", "sorcerer", "spawn",
    "specter", "spellshaper", "sphinx", "spider", "spike", "spirit",
    "splinter", "sponge", "spy", "squid", "squirrel", "starfish",
    "surrakar", "survivor", "symbiote", "synth", "talaxian", "talosian",
    "tamarian", "tellarite", "tentacle", "tetravite", "thalakos", "tholian",
    "thopter", "thrull", "tiefling", "time lord", "tosk", "toy",
    "treefolk", "tribble", "trill", "trilobite", "triskelavite", "troll",
    "turtle", "tyranid", "unicorn", "utrom", "vampire", "varmint",
    "vau-n'akat", "vedalken", "villain", "volver", "vorta", "vulcan",
    "wall", "walrus", "warlock", "warrior", "weasel", "weird",
    "werewolf", "whale", "wizard", "wolf", "wolverine", "wombat",
    "worm", "wraith", "wurm", "xindi", "yeti", "zombie",
    "zubera",
];

fn admitted(id: &str, excluded: Option<&str>) -> bool {
    Some(id) != excluded && TYPES.binary_search(&id).is_ok()
}

fn selection_error() -> Error {
    Error::new(ErrorCode::InvalidSelection, "Expected one offered creature type")
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Request {
    stack: StackId,
    path: InstructionPath,
    actor: SeatId,
    answered: Vec<(SeatId, String)>,
}

pub(crate) enum Step {
    Next(Request),
    Apply(Vec<(SeatId, String)>),
}

struct Plan<'a> {
    seats: Vec<SeatId>,
    excluded: Option<&'a str>,
}

fn plan<'a>(
    state: &State, catalog: &'a Catalog, entry: &StackEntry, at: &InstructionPath,
) -> Result<Option<Plan<'a>>, Error> {
    if catalog.schema_version() < 6 || !entry.targets_checked
        || at.root() != entry.instruction || !entry.reflexive_body.is_empty()
    {
        return Err(invalid_state("invalid creature type preflight"));
    }
    let operation = path::operation_at(catalog, entry, at)?;
    operation.validate()?;
    let Operation::ChooseCreatureType { excluded, effect } = operation else {
        return Err(invalid_state("creature type path changed"));
    };
    let excluded = excluded.as_deref();
    if excluded.is_some_and(|id| TYPES.binary_search(&id).is_err()) {
        return Err(invalid_state("unknown excluded creature type"));
    }
    if let Some(slot) = operation.target_slot()
        && bindings::current_bound_target(state, entry, slot)?.is_none()
    {
        return Ok(None);
    }
    let seats = if matches!(effect, CreatureTypeChoiceEffect::ApnapGraveyardReturn) {
        apnap_order(state)
    } else {
        let seat = entry.object.controller;
        if !state.player(seat).map_err(invalid_state)?.in_game {
            return Ok(None);
        }
        vec![seat]
    };
    Ok(Some(Plan { seats, excluded }))
}

pub(super) fn controlled_creatures_of_type(
    state:&State, catalog:&Catalog, controller:SeatId, subtype:&str,
) -> Result<u32, Error> {
    let query = crate::game::artifacts::quantity::QueryQuantity {
        domain:crate::game::artifacts::quantity::QueryDomain::Battlefield,
        predicate:crate::game::artifacts::ObjectPredicate {
            zones:vec![crate::game::state::Zone::Battlefield],
            controller:crate::game::artifacts::ControllerRelation::ContextController,
            types_all:vec![crate::game::artifacts::CardType::Creature],
            subtypes_any:vec![subtype.into()],
            ..Default::default()
        },
        reduction:crate::game::artifacts::quantity::QueryReduction::Count,
    };
    let count = crate::game::layers::read_quantity(
        state,catalog,&query,crate::game::layers::MatchContext { controller,source:None },
        crate::game::layers::ReadStage::StablePublic,
    )?.ok_or_else(||invalid_state("chosen-type Treasure lost its creature count"))?;
    u32::try_from(count).map_err(|_|invalid_state("chosen-type Treasure count is out of range"))
}

impl Request {
    pub(crate) fn begin(
        state: &State, catalog: &Catalog, entry: &StackEntry, at: InstructionPath,
    ) -> Result<Option<Self>, Error> {
        let Some(plan) = plan(state, catalog, entry, &at)? else { return Ok(None) };
        let Some(&actor) = plan.seats.first() else { return Ok(None) };
        Ok(Some(Self { stack: entry.id, path: at, actor, answered: Vec::new() }))
    }

    pub(crate) fn actor(&self) -> SeatId { self.actor }
    pub(crate) fn path(&self) -> &InstructionPath { &self.path }

    fn checked<'a>(
        &self, state: &State, catalog: &'a Catalog, entry: &StackEntry,
        published: &[(SeatId, String)],
    ) -> Result<Plan<'a>, Error> {
        let plan = plan(state, catalog, entry, &self.path)?
            .ok_or_else(|| invalid_state("creature type target or controller departed"))?;
        if self.stack != entry.id
            || plan.seats.get(self.answered.len()) != Some(&self.actor)
            || self.answered.as_slice() != published
            || !self.answered.iter().zip(&plan.seats).all(|((actor, id), seat)| {
                actor == seat && admitted(id, plan.excluded)
            })
        {
            return Err(invalid_state("creature type prompt no longer matches public answers"));
        }
        Ok(plan)
    }

    pub(crate) fn slot(
        &self, state: &State, catalog: &Catalog, entry: &StackEntry,
        published: &[(SeatId, String)],
    ) -> Result<ChoiceSlot, Error> {
        let plan = self.checked(state, catalog, entry, published)?;
        Ok(ChoiceSlot {
            id: SLOT.into(),
            min: 1,
            max: 1,
            options: TYPES.iter().copied()
                .filter(|id| Some(*id) != plan.excluded)
                .map(|id| ChoiceValue::Option { id: id.into() })
                .collect(),
        })
    }

    // Pure decode. The caller commits exactly this choice as a public occurrence
    // in the same transaction as either issuing the next seat or applying the payload.
    pub(crate) fn answer(
        mut self, state: &State, catalog: &Catalog, entry: &StackEntry,
        published: &[(SeatId, String)], pilot: SeatId, selection: &Selection,
    ) -> Result<Step, Error> {
        let plan = self.checked(state, catalog, entry, published)?;
        if pilot != self.actor {
            return Err(Error::new(ErrorCode::ForeignPilot, "Wrong creature type chooser"));
        }
        let [choice] = selection.choices.as_slice() else { return Err(selection_error()) };
        let [ChoiceValue::Option { id }] = choice.values.as_slice() else {
            return Err(selection_error());
        };
        if choice.slot != SLOT || !admitted(id, plan.excluded) {
            return Err(selection_error());
        }
        self.answered.push((pilot, id.clone()));
        if let Some(&next) = plan.seats.get(self.answered.len()) {
            self.actor = next;
            return Ok(Step::Next(self));
        }
        Ok(Step::Apply(self.answered))
    }
}
