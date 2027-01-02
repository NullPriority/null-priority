//! Game Record v3 wire codec for witnessed ordinary paid spell frames.

#[allow(unused_imports)] use _np_rules_native::game::state::{CardExt, CardLegacyExt, StateExt, StateManaExt, GameConfigExt, StateGoadExt, StateLinksExt, StatePureExt, StateGoadPureExt, StateLinksPureExt, StateManaPureExt };
use std::collections::{BTreeMap, BTreeSet};
use std::io;

use _np_rules_native::game::{
    artifacts::{AbilityId, CardType, Catalog},
    events::{Event, EventKind},
    scheduler::{ProgramRef, StackEntry, StackKind, Step},
    state::{
        ManaPool, ObjectKind, ObjectRef, SeatId, StackId, State, Zone,
        legacy_stack::{
            HistoricalObjectOccurrence, LegacyOrdinaryStackSpell, LegacyPriorityAuthority,
            LegacySettledCast, LegacyStackIdentity, LegacyStackRegion, LegacyStackTarget,
        },
    },
    wire::{DecisionId, Target},
};
use ring::digest::{Context, SHA1_FOR_LEGACY_USE_ONLY};
use serde::{Deserialize, Serialize};
use serde_json::{Number, value::RawValue};

use super::cast::{CastFundingKeyword, CastPath};
use super::dialect::OrdinaryCastDialect;
use crate::{
    checkpoint_io::{invalid, unsupported},
    native_record_state::{logical_object_id, mana_total, player_labels, seat_id},
};

/// Returns true when a permanent snapshot's type line names a dual-role
/// targetable permanent (`Planeswalker` or `Battle`).
pub(super) fn is_dual_role_type_line(type_line: &str) -> bool {
    type_line
        .split(|ch: char| !ch.is_ascii_alphabetic())
        .any(|token| matches!(token, "Planeswalker" | "Battle"))
}

const COLORS: [char; 6] = ['W', 'U', 'B', 'R', 'G', 'C'];
const URL_NAMESPACE: [u8; 16] = [
    0x6b, 0xa7, 0xb8, 0x11, 0x9d, 0xad, 0x11, 0xd1, 0x80, 0xb4, 0x00, 0xc0, 0x4f, 0xd4, 0x30, 0xc8,
];

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WireStackSpell {
    stack_id: String,
    #[serde(rename = "ref")]
    reference: String,
    #[serde(rename = "kind")]
    kind: SpellKind,
    controller: String,
    label: String,
    card_object_id: String,
    source_object_id: Option<String>,
    semantic_key: String,
    targets: Vec<String>,
    modes: Vec<String>,
    x_value: Option<u32>,
    y_value: Option<u32>,
    chosen_face: Option<String>,
    notes: String,
    default_destination: Zone,
    visibility: Vec<String>,
    context: WireOrdinaryCastContext,
    #[serde(default)]
    mana_colors_spent: Vec<char>,
    #[serde(default)]
    referred_object_ids: Vec<String>,
    mana_spent_counts: WireSpent,
}

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum SpellKind {
    Spell,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct WireSpent {
    schema_version: u16,
    object_id: String,
    logical_object_id: String,
    amounts: BTreeMap<char, u32>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct WireOrdinaryCastContext {
    cast_origin: Zone,
    mana_spent_total: u64,
    target_groups: BTreeMap<String, Vec<String>>,
    target_snapshots: BTreeMap<String, WireTargetSnapshot>,
    targets_revalidated: bool,
    targets_chosen_at_creation: bool,
    aura_spell: bool,
    cant_be_countered: bool,
    granted_improvise: bool,
    cost_option: String,
    kicked: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    target_schema_override: Option<WireSingleDamageTarget>,
}

/// Snapshot shape for the ordinary target binder only. Physics/legality is
/// still checked by native target revalidation. These fields cannot add a
/// target or authorize a selector.
#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct WireTargetSnapshot {
    #[serde(rename = "ref")]
    reference: String,
    category: WireTargetCategory,
    controller: String,
    owner: String,
    colors: Vec<String>,
    mana_value: Number,
    type_line: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    object_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    zone_change_counter: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    zone: Option<Zone>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    stack_id: Option<String>,
}

#[derive(Clone, Copy, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
enum WireTargetCategory {
    Player,
    Permanent,
    Spell,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct WireSingleDamageTarget {
    categories: Vec<String>,
    count: u16,
    groups: Vec<WireTargetGroup>,
    legal_refs: Vec<String>,
    predicate: String,
    zones: Vec<String>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct WireTargetGroup {
    id: String,
    allow_reuse: bool,
    categories: Vec<String>,
    different_from_groups: Vec<String>,
    distinct: bool,
    legal_refs: Vec<String>,
    min: u16,
    max: u16,
    zones: Vec<String>,
}

/// A live stack card extracted from the verified card membership ledger
/// before the typed State loader consumes it. No characteristic fallback.
pub(crate) struct StackSource<'a> {
    pub id: &'a str,
    pub definition: &'a str,
    pub public_ref: &'a str,
    pub name: &'a str,
    pub controller: SeatId,
    pub zone: Zone,
    pub incarnation: u32,
}

pub(crate) struct ImportedStackRegion {
    pub stack: LegacyStackRegion,
    /// Process these cards as ordered Stack membership only after all
    /// seat-zone members were consumed. Duplicate/unindexed rows reject.
    pub physical_cards: Vec<String>,
}

pub(crate) fn read_stack(
    raw: &RawValue,
    game_id: &str,
    seats: &[String],
    live_sources: &BTreeMap<&str, StackSource<'_>>,
    next_stack: u64,
    _dialect: &OrdinaryCastDialect,
) -> io::Result<ImportedStackRegion> {
    let rows: Vec<WireStackSpell> = match serde_json::from_str(raw.get()) {
        Ok(rows) => rows,
        Err(_) => {
            if let Ok(raw_items) = serde_json::from_str::<Vec<serde_json::Value>>(raw.get()) {
                for item in raw_items {
                    if let Some(kind) = item.get("kind").and_then(serde_json::Value::as_str)
                        && kind != "spell"
                    {
                        return Err(io::Error::new(
                            io::ErrorKind::Unsupported,
                            format!("legacy stack does not admit stack object kind {kind}"),
                        ));
                    }
                }
            }
            return Err(unsupported("stack has an unconverted spell or payload"));
        }
    };
    let mut spells = Vec::with_capacity(rows.len());
    let mut physical_cards = Vec::with_capacity(rows.len());
    let mut lower_ids = BTreeMap::new();
    let mut sources = BTreeSet::new();

    for row in rows {
        let ordinal = StackId(counter_id(&row.reference, 'S')?);
        let stack_id = stable_stack_id(game_id, ordinal);
        if stack_id != row.stack_id || !sources.insert(row.card_object_id.clone()) {
            return Err(invalid("stack physical membership or legacy identifier"));
        }
        let controller = seat_id(seats, &row.controller, "stack.controller")?;
        let source = live_sources
            .get(row.card_object_id.as_str())
            .ok_or_else(|| invalid("stack physical object is absent"))?;
        if source.id != row.card_object_id
            || source.zone != Zone::Stack
            || source.controller != controller
            || source.name != row.label
        {
            return Err(invalid("stack physical identity/controller"));
        }
        let WireStackSpell {
            kind: SpellKind::Spell,
            ..
        } = &row;
        if row.source_object_id.is_some()
            || !row.modes.is_empty()
            || row.x_value.is_some()
            || row.y_value.is_some()
            || row.chosen_face.is_some()
            || !row.notes.is_empty()
            || !row.referred_object_ids.is_empty()
            || row.visibility != seats
            || row.context.targets_revalidated
            || !row.context.targets_chosen_at_creation
            || row.context.aura_spell
            || row.context.cant_be_countered
            || row.context.granted_improvise
            || row.context.kicked
            || row.context.cast_origin != Zone::Hand
            || row.default_destination != Zone::Graveyard
        {
            let reason = if row.modes.len() > 1 {
                "legacy stack does not admit modal mode_count > 1"
            } else if row.context.granted_improvise {
                "legacy stack does not admit granted_improvise funding"
            } else {
                "only an ordinary still-unresolved hand spell is covered"
            };
            return Err(unsupported(reason));
        }
        match CastPath::from_wire_option(&row.context.cost_option) {
            Some(CastPath::Printed) if row.context.cost_option == "normal" => {}
            Some(alt) => {
                return Err(io::Error::new(
                    io::ErrorKind::Unsupported,
                    format!(
                        "legacy stack does not admit alternate cost_option {}",
                        alt.wire_name()
                    ),
                ));
            }
            None => {
                if let Some(funding) = CastFundingKeyword::from_wire_option(&row.context.cost_option)
                {
                    return Err(io::Error::new(
                        io::ErrorKind::Unsupported,
                        format!(
                            "legacy stack does not admit funding cost_option {}",
                            funding.wire_name()
                        ),
                    ));
                }
                if matches!(
                    row.context.cost_option.as_str(),
                    "buyback"
                        | "dash"
                        | "blitz"
                        | "suspend"
                        | "retrace"
                        | "jump_start"
                        | "rebound"
                        | "aftermath"
                        | "mayhem"
                        | "morph"
                        | "megamorph"
                        | "disguise"
                        | "cloak"
                        | "assist"
                        | "affinity"
                        | "emerge"
                ) {
                    return Err(io::Error::new(
                        io::ErrorKind::Unsupported,
                        format!(
                            "legacy stack does not admit alternate cost_option {}",
                            row.context.cost_option
                        ),
                    ));
                }
                return Err(unsupported("legacy stack has unknown cost_option"));
            }
        }
        let source_identity = HistoricalObjectOccurrence {
            id: source.id.to_owned(),
            incarnation: source.incarnation,
        };
        let mana = row.mana_spent_counts.checked(&source_identity)?;
        if row.context.mana_spent_total != mana_total(mana)
            || row.mana_colors_spent != colors_spent(mana)
        {
            return Err(invalid("legacy spell payment projections disagree"));
        }
        validate_one_target(&row.targets, &row.context)?;
        let targets = row
            .targets
            .iter()
            .map(|target| {
                let snapshot = row
                    .context
                    .target_snapshots
                    .get(target)
                    .ok_or_else(|| invalid("target lacks announcement snapshot"))?;
                snapshot.bind(target, seats, &lower_ids, live_sources)
            })
            .collect::<io::Result<Vec<_>>>()?;
        lower_ids.insert(row.reference.clone(), stack_id.clone());
        physical_cards.push(row.card_object_id);
        spells.push(LegacyOrdinaryStackSpell {
            identity: LegacyStackIdentity {
                ordinal,
                opaque_id: stack_id,
            },
            physical_source: source_identity,
            controller,
            program: ProgramRef {
                card: source.definition.to_owned(),
                ability: Some(row.semantic_key),
            },
            targets,
            paid: LegacySettledCast {
                origin: row.context.cast_origin,
                disposition: row.default_destination,
                mana,
            },
        });
    }
    Ok(ImportedStackRegion {
        stack: LegacyStackRegion { next_stack, spells },
        physical_cards,
    })
}

impl WireSpent {
    fn checked(&self, source: &HistoricalObjectOccurrence) -> io::Result<ManaPool> {
        if self.schema_version != 1
            || self.object_id != source.id
            || self.logical_object_id != logical_object_id(&source.id, source.incarnation)
            || self.amounts.len() != COLORS.len()
        {
            return Err(invalid("legacy mana receipt is unbound or incomplete"));
        }
        let mut mana = ManaPool::default();
        for (index, symbol) in COLORS.into_iter().enumerate() {
            mana[index] = *self
                .amounts
                .get(&symbol)
                .ok_or_else(|| invalid("legacy mana receipt omits a concrete color"))?;
        }
        Ok(mana)
    }

    fn from_cast(source: &HistoricalObjectOccurrence, spent: ManaPool) -> Self {
        Self {
            schema_version: 1,
            object_id: source.id.clone(),
            logical_object_id: logical_object_id(&source.id, source.incarnation),
            amounts: COLORS.into_iter().zip(spent).collect(),
        }
    }
}

impl WireTargetSnapshot {
    fn bind(
        &self,
        target: &str,
        seats: &[String],
        lower_ids: &BTreeMap<String, String>,
        live_sources: &BTreeMap<&str, StackSource<'_>>,
    ) -> io::Result<LegacyStackTarget> {
        if self.reference != target
            || !self
                .mana_value
                .as_f64()
                .is_some_and(|value| value.is_finite() && value >= 0.0)
        {
            return Err(invalid("historical target snapshot identity"));
        }
        match self.category {
            WireTargetCategory::Player
                if self.object_id.is_none()
                    && self.stack_id.is_none()
                    && self.zone_change_counter.is_none()
                    && self.zone.is_none()
                    && self.controller == target
                    && self.owner == target
                    && self.colors.is_empty()
                    && self.mana_value.as_u64() == Some(0)
                    && self.type_line == "Player" =>
            {
                seat_id(seats, target, "stack.target").map(LegacyStackTarget::Player)
            }
            WireTargetCategory::Permanent
                if self.stack_id.is_none() && self.zone == Some(Zone::Battlefield) =>
            {
                let id = self
                    .object_id
                    .clone()
                    .ok_or_else(|| invalid("object target snapshot ID"))?;
                let incarnation = self.zone_change_counter.ok_or_else(|| {
                    unsupported("object target lacks its announcement generation")
                })?;
                let live = live_sources
                    .get(id.as_str())
                    .ok_or_else(|| unsupported("historical target no longer exists"))?;
                if live.public_ref != target
                    || live.incarnation != incarnation
                    || live.zone != Zone::Battlefield
                {
                    return Err(unsupported("historical target changed generation or zone"));
                }
                Ok(LegacyStackTarget::Object(HistoricalObjectOccurrence {
                    id,
                    incarnation,
                }))
            }
            WireTargetCategory::Spell
                if self.object_id.is_none()
                    && self.zone_change_counter.is_none()
                    && self.zone.is_none()
                    && self.stack_id.is_some()
                    && self.stack_id.as_ref() == lower_ids.get(target) =>
            {
                Ok(LegacyStackTarget::Stack(StackId(counter_id(target, 'S')?)))
            }
            _ => Err(unsupported(
                "target has no supported exact announcement binding",
            )),
        }
    }

    fn player(label: &str) -> Self {
        Self {
            reference: label.to_owned(),
            category: WireTargetCategory::Player,
            controller: label.to_owned(),
            owner: label.to_owned(),
            colors: Vec::new(),
            mana_value: Number::from(0),
            type_line: "Player".to_owned(),
            object_id: None,
            zone_change_counter: None,
            zone: None,
            stack_id: None,
        }
    }
}

fn validate_one_target(targets: &[String], context: &WireOrdinaryCastContext) -> io::Result<()> {
    if targets.len() != 1
        || context.target_groups.len() != 1
        || context.target_groups.get("target_0").map(Vec::as_slice) != Some(targets)
        || context.target_snapshots.len() != targets.len()
    {
        return Err(unsupported(
            "legacy spell is outside the single exact target form",
        ));
    }
    if let Some(schema) = &context.target_schema_override {
        schema.check(targets)?;
    }
    Ok(())
}

impl WireSingleDamageTarget {
    fn damageable(legal_refs: Vec<String>) -> Self {
        let categories = vec!["player".to_owned(), "permanent".to_owned()];
        let zones = vec!["player".to_owned(), "battlefield".to_owned()];
        Self {
            count: 1,
            predicate: "damageable".to_owned(),
            groups: vec![WireTargetGroup {
                id: "target_0".to_owned(),
                allow_reuse: false,
                categories: categories.clone(),
                different_from_groups: Vec::new(),
                distinct: true,
                legal_refs: legal_refs.clone(),
                min: 1,
                max: 1,
                zones: zones.clone(),
            }],
            categories,
            zones,
            legal_refs,
        }
    }

    fn check(&self, targets: &[String]) -> io::Result<()> {
        let [group] = self.groups.as_slice() else {
            return Err(unsupported("legacy target schema has multiple groups"));
        };
        let distinct: BTreeSet<_> = self.legal_refs.iter().collect();
        if self.count != 1
            || self.predicate != "damageable"
            || self.categories != ["player", "permanent"]
            || self.zones != ["player", "battlefield"]
            || distinct.len() != self.legal_refs.len()
            || !targets.iter().all(|target| distinct.contains(target))
            || group.id != "target_0"
            || group.min != 1
            || group.max != 1
            || group.allow_reuse
            || !group.distinct
            || !group.different_from_groups.is_empty()
            || group.categories != self.categories
            || group.zones != self.zones
            || group.legal_refs != self.legal_refs
        {
            return Err(unsupported(
                "legacy damageable target schema differs from the closed shape",
            ));
        }
        Ok(())
    }
}

#[derive(Serialize)]
pub(crate) struct ProjectedV3StackSpell {
    stack_id: String,
    #[serde(rename = "ref")]
    reference: String,
    kind: &'static str,
    controller: String,
    label: String,
    card_object_id: String,
    source_object_id: Option<String>,
    semantic_key: AbilityId,
    targets: Vec<String>,
    modes: Vec<String>,
    x_value: Option<u32>,
    chosen_face: Option<String>,
    notes: String,
    default_destination: Zone,
    visibility: Vec<String>,
    context: WireOrdinaryCastContext,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    mana_colors_spent: Vec<char>,
    mana_spent_counts: WireSpent,
}

/// Render the first supported ordinary paid cast from the real committed
/// transition. The sole parameter taken from the announcement is its
/// authorized target domain before payment; it supplies presentation facts,
/// never target legality, consumed mana or the final source incarnation.
pub(crate) fn project_committed_damage_spell(
    game_id: &str,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    announced_source: ObjectRef,
    transition: &[Event],
    announced_targets: &[Target],
    _dialect: &OrdinaryCastDialect,
) -> io::Result<ProjectedV3StackSpell> {
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid("native spell source is absent"))?;
    let card = state.object(source).map_err(io::Error::other)?;
    if card.kind != ObjectKind::Card {
        return Err(io::Error::new(
            io::ErrorKind::Unsupported,
            format!(
                "legacy stack projection does not admit object_kind {:?}",
                card.kind
            ),
        ));
    }
    if card.battle_protector.is_some() {
        return Err(unsupported(
            "legacy stack projection does not admit battle_protector",
        ));
    }
    if card.world_supertype_timestamp().is_some() {
        return Err(unsupported(
            "legacy stack projection does not admit world_supertype_timestamp",
        ));
    }
    let definition = catalog
        .card(&entry.object.program.card)
        .ok_or_else(|| invalid("native spell definition is absent"))?;
    if definition.has_type(CardType::Kindred) {
        return Err(unsupported(
            "legacy stack projection does not admit CardType::Kindred",
        ));
    }
    if definition.world {
        return Err(unsupported(
            "legacy stack projection does not admit World supertype",
        ));
    }
    if definition.subtypes.iter().any(|subtype| subtype == "Saga") {
        return Err(unsupported(
            "legacy stack projection does not admit Saga spells",
        ));
    }
    let legacy = card
        .legacy_identity()
        .ok_or_else(|| unsupported("native spell has no verified historical physical identity"))?;
    let [Target::Player { seat: target }] = entry.object.targets.as_slice() else {
        return Err(unsupported(
            "first historical writer needs one player target",
        ));
    };
    let target = state.player(*target).map_err(io::Error::other)?;
    let actor = state
        .player(entry.object.controller)
        .map_err(io::Error::other)?;
    let program = definition
        .spell_ability()
        .ok_or_else(|| invalid("native spell program is absent"))?;
    if program.targets.as_slice()
        != [_np_rules_native::game::artifacts::TargetRequirement::AnyTarget]
        || entry.object.kind != StackKind::Spell
        || !(definition.has_type(CardType::Instant) || definition.has_type(CardType::Sorcery))
        || entry.object.program.ability.as_ref() != Some(&program.id)
        || entry.instruction != 0
        || entry.targets_checked
    {
        return Err(unsupported(
            "native spell frame is outside the ordinary damageable shape",
        ));
    }
    let mut receipt = None;
    for event in transition {
        if let EventKind::SpellCast {
            seat,
            source: cast,
            origin,
            ability,
            targets,
            spent,
            ..
        } = &event.kind
        {
            if *cast == source {
                if *seat != actor.id
                    || *origin != Zone::Hand
                    || ability != &program.id
                    || targets != &entry.object.targets
                    || receipt.replace((event.id, *spent)).is_some()
                {
                    return Err(invalid("inconsistent actual cast receipt"));
                }
            }
        }
    }
    let (cast_event, spent) = receipt.ok_or_else(|| invalid("native cast receipt is absent"))?;
    let paid = entry
        .paid_cost
        .as_ref()
        .ok_or_else(|| invalid("native cast has no paid announcement"))?;
    if paid.payer != actor.id
        || paid.announced_source != announced_source
        || paid.ability != program.id
        || paid.mana_spent != spent
        || announced_source.id != source.id
        || announced_source.incarnation.checked_add(1) != Some(source.incarnation)
    {
        return Err(invalid(
            "native paid cast has an inconsistent source or payment",
        ));
    }
    let [movement]: [&Event; 1] = transition
        .iter()
        .filter(|event| {
            matches!(
                event.kind,
                EventKind::ZoneChanged {
                    from: None,
                    origin: Zone::Hand,
                    to: Some(arrival),
                    destination: Zone::Stack,
                    ..
                } if arrival == source
            )
        })
        .collect::<Vec<_>>()
        .try_into()
        .map_err(|_| invalid("native cast has no unique public stack arrival"))?;
    // The public history omits the private departing hand ref. The actual
    // paid announcement above provides the exact private source incarnation.
    if movement.id >= cast_event {
        return Err(invalid("native spell arrival followed its cast event"));
    }
    let actual_domain = announced_targets
        .iter()
        .map(|candidate| match *candidate {
            Target::Player { seat } => state
                .player(seat)
                .map(|row| row.label.clone())
                .map_err(io::Error::other),
            Target::Object { object } => {
                let target_card = state.object(object).map_err(io::Error::other)?;
                if target_card.zone != Zone::Battlefield {
                    return Err(unsupported(
                        "damageable target candidate is outside the battlefield",
                    ));
                }
                target_card
                    .legacy_identity()
                    .map(|id| id.public_ref.clone())
                    .ok_or_else(|| unsupported("target candidate lacks a historical reference"))
            }
            Target::Stack { .. } => Err(unsupported("stack targets in ordinary damageable offer")),
        })
        .collect::<io::Result<Vec<_>>>()?;
    let schema = WireSingleDamageTarget::damageable(actual_domain);
    let targets = vec![target.label.clone()];
    schema.check(&targets)?;

    Ok(ProjectedV3StackSpell {
        stack_id: stable_stack_id(game_id, entry.id),
        reference: format!("S{}", entry.id.0),
        kind: "spell",
        controller: actor.label.clone(),
        label: definition.name.clone(),
        card_object_id: legacy.object_id.clone(),
        source_object_id: None,
        semantic_key: program.id.clone(),
        targets: targets.clone(),
        modes: Vec::new(),
        x_value: None,
        chosen_face: None,
        notes: String::new(),
        default_destination: Zone::Graveyard,
        visibility: player_labels(state)
            .into_iter()
            .map(str::to_owned)
            .collect(),
        context: WireOrdinaryCastContext {
            cast_origin: Zone::Hand,
            mana_spent_total: mana_total(spent),
            target_groups: BTreeMap::from([("target_0".to_owned(), targets)]),
            target_snapshots: BTreeMap::from([(
                target.label.clone(),
                WireTargetSnapshot::player(&target.label),
            )]),
            targets_revalidated: false,
            targets_chosen_at_creation: true,
            aura_spell: false,
            cant_be_countered: false,
            granted_improvise: false,
            cost_option: "normal".to_owned(),
            kicked: false,
            target_schema_override: None,
        },
        mana_colors_spent: colors_spent(spent),
        mana_spent_counts: WireSpent::from_cast(
            &HistoricalObjectOccurrence {
                id: legacy.object_id.clone(),
                incarnation: source.incarnation,
            },
            spent,
        ),
    })
}

/// Wire-only RFC 4122 v5 identity inherited from the stock Game Record
/// writer. It supplies no authorization and is not the native stack handle.
fn stable_stack_id(game_id: &str, ordinal: StackId) -> String {
    let mut digest = Context::new(&SHA1_FOR_LEGACY_USE_ONLY);
    digest.update(&URL_NAMESPACE);
    digest.update(format!("mtg-commander-sim:{game_id}:stack:S{}", ordinal.0).as_bytes());
    let digest = digest.finish();
    let mut bytes = [0_u8; 16];
    bytes.copy_from_slice(&digest.as_ref()[..16]);
    bytes[6] = (bytes[6] & 0x0f) | 0x50;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    crate::checkpoint_io::hex_encode(&bytes)
}

fn colors_spent(mana: ManaPool) -> Vec<char> {
    COLORS
        .into_iter()
        .zip(mana)
        .take(5)
        .filter_map(|(symbol, amount)| (amount != 0).then_some(symbol))
        .collect()
}

fn counter_id(value: &str, prefix: char) -> io::Result<u64> {
    let number: u64 = value
        .strip_prefix(prefix)
        .and_then(|name| name.parse().ok())
        .ok_or_else(|| invalid("legacy counter reference"))?;
    if number == 0 || value != format!("{prefix}{number}") {
        return Err(invalid("noncanonical legacy counter reference"));
    }
    Ok(number)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WirePriorityWindow {
    decision_id: String,
    kind: String,
    role: String,
    actors: Vec<String>,
    allowed_actions: Vec<String>,
    payload_by_actor: BTreeMap<String, WirePriorityHints>,
    simultaneous: bool,
    responses: BTreeMap<String, Box<RawValue>>,
    continuation: BTreeMap<String, Box<RawValue>>,
    created_revision: u64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WirePriorityHints {
    // Archived offer payloads are not inputs to Game::submit.
    legal: Box<RawValue>,
    stack: Vec<WireLegacyStackLine>,
    yield_modes: Vec<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WireLegacyStackLine {
    id: String,
    label: String,
    controller: String,
}

#[derive(Clone, Copy)]
pub(crate) struct LegacyPriorityEnvelope {
    pub shared_rooms: bool,
    pub companion: bool,
}

pub(crate) struct HistoricPriorityBoundary<'a> {
    pub revision: u64,
    pub decision_counter: u64,
    pub active: &'a str,
    pub priority: &'a str,
    pub passes: &'a [String],
    pub turn: u64,
    pub step: Step,
    pub step_occurrence: u64,
    pub priority_epoch: u64,
    pub shared_rooms: bool,
}

/// Reconstruct the current decision owner, with known wire-only envelope
/// variants. Transport authenticates a newly issued native grant afterwards.
pub(crate) fn read_priority_authority(
    raw: &RawValue,
    seats: &[String],
    boundary: HistoricPriorityBoundary<'_>,
    stack: &LegacyStackRegion,
) -> io::Result<(LegacyPriorityAuthority, LegacyPriorityEnvelope)> {
    use crate::priority_submission_contract as contract;

    let row: WirePriorityWindow = serde_json::from_str(raw.get())
        .map_err(|_| unsupported("legacy pending decision wire shape"))?;
    let ordinal = counter_id(&row.decision_id, 'D')?;
    if row.kind != "priority"
        || row.role != "pilot"
        || row.actors.len() != 1
        || row.actors.first().map(String::as_str) != Some(boundary.priority)
        || row.created_revision != boundary.revision
        || ordinal != boundary.decision_counter
        || row.simultaneous
        || !row.responses.is_empty()
        || !row.continuation.is_empty()
        || row.payload_by_actor.len() != 1
    {
        return Err(unsupported(
            "legacy authority is not a current unanswered single-pilot priority grant",
        ));
    }
    let hints = row
        .payload_by_actor
        .get(boundary.priority)
        .ok_or_else(|| invalid("priority hint owner differs from decision actor"))?;
    if !hints.legal.get().starts_with('{')
        || !hints
            .yield_modes
            .iter()
            .map(String::as_str)
            .eq(std::iter::once("none").chain(contract::YIELD_MODES.iter().copied()))
        || hints.stack.len() != stack.spells.len()
    {
        return Err(unsupported("legacy priority hint envelope"));
    }
    for (line, spell) in hints.stack.iter().zip(stack.spells.iter().rev()) {
        if line.id != spell.identity.reference()
            || line.controller
                != seats
                    .get(usize::from(spell.controller.0))
                    .map(String::as_str)
                    .ok_or_else(|| invalid("stack hint controller"))?
            || line.label.is_empty()
        {
            return Err(invalid(
                "legacy visible stack hint disagrees with verified membership",
            ));
        }
    }

    let base = if boundary.shared_rooms {
        contract::PRIORITY_ACTIONS_WITH_ROOMS
    } else {
        contract::PRIORITY_ACTIONS
    };
    let actual: Vec<_> = row.allowed_actions.iter().map(String::as_str).collect();
    let companion = if actual == base {
        false
    } else {
        let position = base
            .iter()
            .position(|action| *action == "stage_cast_lifecycle")
            .ok_or_else(|| invalid("legacy priority protocol is incomplete"))?
            + 1;
        if !actual.iter().copied().eq(base[..position]
            .iter()
            .copied()
            .chain(["companion_to_hand"])
            .chain(base[position..].iter().copied()))
        {
            return Err(unsupported("legacy priority action protocol variant"));
        }
        true
    };

    Ok((
        LegacyPriorityAuthority {
            decision: DecisionId(ordinal),
            revision: boundary.revision,
            actor: seat_id(seats, boundary.priority, "pending_decision.actors")?,
            active: seat_id(seats, boundary.active, "active_player")?,
            turn: boundary.turn,
            step: boundary.step,
            step_occurrence: boundary.step_occurrence,
            priority_epoch: boundary.priority_epoch,
            passes: boundary
                .passes
                .iter()
                .map(|seat| seat_id(seats, seat, "priority_passes"))
                .collect::<io::Result<_>>()?,
        },
        LegacyPriorityEnvelope {
            shared_rooms: boundary.shared_rooms,
            companion,
        },
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn wire_spent_and_counter_id_reject_forged_or_incomplete_records() {
        assert_eq!(counter_id("S1", 'S').unwrap(), 1);
        assert_eq!(counter_id("D42", 'D').unwrap(), 42);
        assert!(counter_id("S0", 'S').is_err());
        assert!(counter_id("S01", 'S').is_err());
        assert!(counter_id("D1", 'S').is_err());

        let occ = HistoricalObjectOccurrence {
            id: "obj-1".into(),
            incarnation: 3,
        };
        let spent = WireSpent::from_cast(&occ, [1, 0, 0, 2, 0, 0]);
        assert_eq!(spent.checked(&occ).unwrap(), [1, 0, 0, 2, 0, 0]);
        assert_eq!(colors_spent([1, 0, 0, 2, 0, 5]), vec!['W', 'R']);

        let stale = HistoricalObjectOccurrence {
            id: "obj-1".into(),
            incarnation: 2,
        };
        assert_eq!(
            spent.checked(&stale).unwrap_err().kind(),
            io::ErrorKind::InvalidData
        );

        let mut incomplete = WireSpent::from_cast(&occ, [0; 6]);
        incomplete.amounts.remove(&'C');
        assert_eq!(
            incomplete.checked(&occ).unwrap_err().kind(),
            io::ErrorKind::InvalidData
        );
    }

    #[test]
    fn target_snapshot_binds_dual_role_planeswalker_and_battle_and_rejects_stale() {
        assert!(is_dual_role_type_line("Legendary Planeswalker — Jace"));
        assert!(is_dual_role_type_line("Battle — Siege"));
        assert!(!is_dual_role_type_line("Creature — Goblin"));

        let seats = vec!["p1".to_owned(), "p2".to_owned()];
        let mut live = BTreeMap::new();
        live.insert(
            "pw-1",
            StackSource {
                id: "pw-1",
                definition: "jace",
                public_ref: "P9",
                name: "Jace",
                controller: SeatId(1),
                zone: Zone::Battlefield,
                incarnation: 4,
            },
        );
        let snap = WireTargetSnapshot {
            reference: "P9".into(),
            category: WireTargetCategory::Permanent,
            controller: "p2".into(),
            owner: "p2".into(),
            colors: vec!["U".into()],
            mana_value: Number::from(4),
            type_line: "Legendary Planeswalker — Jace".into(),
            object_id: Some("pw-1".into()),
            zone_change_counter: Some(4),
            zone: Some(Zone::Battlefield),
            stack_id: None,
        };
        let bound = snap.bind("P9", &seats, &BTreeMap::new(), &live).unwrap();
        assert_eq!(
            bound,
            LegacyStackTarget::Object(HistoricalObjectOccurrence {
                id: "pw-1".into(),
                incarnation: 4,
            })
        );

        let mut stale = snap;
        stale.zone_change_counter = Some(3);
        assert_eq!(
            stale
                .bind("P9", &seats, &BTreeMap::new(), &live)
                .unwrap_err()
                .kind(),
            io::ErrorKind::Unsupported
        );
    }

    #[test]
    fn single_damage_target_schema_rejects_duplicate_and_unknown_targets() {
        let schema = WireSingleDamageTarget::damageable(vec!["p2".into(), "P9".into()]);
        assert!(schema.check(&["p2".into()]).is_ok());
        assert_eq!(
            schema.check(&["p1".into()]).unwrap_err().kind(),
            io::ErrorKind::Unsupported
        );
        let dup = WireSingleDamageTarget::damageable(vec!["p2".into(), "p2".into()]);
        assert_eq!(
            dup.check(&["p2".into()]).unwrap_err().kind(),
            io::ErrorKind::Unsupported
        );
    }
}
