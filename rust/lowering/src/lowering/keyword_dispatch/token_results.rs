//! Source-bound keyword evidence from executable token creation.

use super::{
    AbilityDefinition, AbilityIR, AbilityKind, CardProgram, CardRecord, Operation, TokenDefinition,
    bound_source, exact_span, heading_face_oracle_text,
};
use _np_rules_native::game::artifacts::cost::{CostSpec, GiftCostSpec, GiftKind};
use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor, RecipientRef, TriggerEvent};
use _np_rules_native::game::events::{
    Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing,
    ZoneTiming,
};
use std::collections::BTreeSet;

const OCTOPUS_PROMISE: &str = "Gift an Octopus (You may promise an opponent a gift as you cast this spell. If you do, when it enters, they create an 8/8 blue Octopus creature token.)";

pub(in crate::lowering) fn permanent_token_gift(
    record: &CardRecord,
    program: &CardProgram,
    face: &str,
    abilities: &[AbilityDefinition],
    derivatives: &[TokenDefinition],
    implicit_spell_cost: Option<&CostSpec>,
) -> bool {
    if !implicit_spell_cost.is_some_and(|cost| {
        cost.gift
            == Some(GiftCostSpec {
                kind: GiftKind::Octopus,
            })
    }) {
        return false;
    }
    let Some(text) = heading_face_oracle_text(record, face, face) else {
        return false;
    };
    let mut gifts = abilities.iter().filter_map(|ability| {
        let (source, line) = bound_source(record, program, face, text, &ability.id)?;
        let [Operation::CreatePromisedToken { token }] = ability.instructions.as_slice() else {
            return None;
        };
        if line != OCTOPUS_PROMISE
            || !trusted_span(record, text, line, source)
            || !source.has_capability("casting.additional_cost.gift_card_spell")
            || !source.has_capability("token.creation.fixed_definition")
            || !source.has_coverage("gift")
            || source.event != "permanent.enter.self"
            || source.active_zone != "battlefield"
            || !ability.targets.is_empty()
            || !ability.target_groups.is_empty()
            || ability.has_mode_shape()
            || ability.costs.is_some()
            || !matches!(
                &ability.kind,
                AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Zone {
                            transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Source,
                            ..
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: Some(InterveningCondition::SourceGiftPromised),
                    }),
                }
            )
        {
            return None;
        }
        let created = unique_token(record, ability, derivatives, token)?;
        (created.card_types == [CardType::Creature]
            && created.subtypes == ["octopus"]
            && created.colors == [ManaColor::Blue]
            && created.power == Some(8)
            && created.toughness == Some(8)
            && !created.legendary
            && created.abilities.is_empty()
            && created.keywords.is_empty())
        .then_some(())
    });
    gifts.next().is_some() && gifts.next().is_none()
}

fn trusted_span(record: &CardRecord, text: &str, line: &str, source: &AbilityIR) -> bool {
    source.trust_level == "trusted"
        && !source.requires_arbiter
        && source.template_id().is_some()
        && source.key == format!("{}:{}", record.oracle_id, source.ability_id)
        && exact_span(source, text, line.chars().count())
}

fn unique_token<'a>(
    record: &CardRecord,
    ability: &AbilityDefinition,
    derivatives: &'a [TokenDefinition],
    token: &str,
) -> Option<&'a TokenDefinition> {
    let mut candidates = derivatives.iter().filter(|def| def.id == token);
    let created = candidates.next()?;
    if candidates.next().is_some()
        || created.parent_card != record.oracle_id
        || created.parent_ability != ability.id
    {
        return None;
    }
    Some(created)
}

pub(super) fn reconcile_saga_token(
    record: &CardRecord,
    text: &str,
    line: &str,
    ability: &AbilityDefinition,
    source: &AbilityIR,
    derivatives: &[TokenDefinition],
    expected: &BTreeSet<String>,
    actual: &mut BTreeSet<String>,
) {
    if expected.contains("vigilance")
        && saga_creates_vigilant_legend(record, text, line, ability, source, derivatives)
    {
        actual.insert("vigilance".into());
    }
    if !expected.contains("trample")
        || actual.contains("trample")
        || !trusted_span(record, text, line, source)
        || !source.has_capability("counter.producer.saga_lore")
        || !source.has_capability("token.creation.fixed_definition")
        || !source.has_capability("combat.damage.assignment.trample")
        || !matches!(
            ability.kind,
            AbilityKind::Triggered {
                event: TriggerEvent::SagaChapter { chapter: 4 }
            }
        )
        || !ability.targets.is_empty()
        || !ability.target_groups.is_empty()
        || ability.has_mode_shape()
        || text.lines().any(|other| {
            other != line
                && other.split(" (").next().is_some_and(|clause| {
                    clause
                        .split(',')
                        .any(|word| word.trim().eq_ignore_ascii_case("trample"))
                })
        })
    {
        return;
    }
    let Some((_, keyword_clause)) = line
        .strip_prefix("IV — Create ")
        .and_then(|clause| clause.split_once(" creature token with "))
    else {
        return;
    };
    let Some((keywords, _)) = keyword_clause.split_once(", and \"") else {
        return;
    };
    if !keywords.split(", ").any(|word| word == "trample") {
        return;
    }
    let [node] = source.effects.as_slice() else {
        return;
    };
    if node["op"] != "create_token"
        || !node["characteristics"]["keywords"]
            .as_array()
            .is_some_and(|keywords| {
                keywords
                    .iter()
                    .filter(|kw| kw.as_str() == Some("Trample"))
                    .count()
                    == 1
            })
    {
        return;
    }
    let [
        Operation::CreateToken {
            token,
            count: 1,
            recipient: None | Some(RecipientRef::Controller),
            tapped: false,
            attacking: false,
            cleanup: None,
        },
    ] = ability.instructions.as_slice()
    else {
        return;
    };
    if unique_token(record, ability, derivatives, token).is_some_and(|def| {
        def.legendary
            && def.card_types == [CardType::Creature]
            && def.keywords.contains(&Keyword::Trample)
    }) {
        actual.insert("trample".into());
    }
}

fn saga_creates_vigilant_legend(
    record: &CardRecord, text: &str, line: &str, ability: &AbilityDefinition,
    source: &AbilityIR, derivatives: &[TokenDefinition],
) -> bool {
    let Some(name) = line.strip_prefix("III — Create ").and_then(|clause|
        clause.strip_suffix(", a legendary 8/8 white Angel creature token with flying, vigilance, and indestructible."))
    else { return false; };
    if name.is_empty()
        || source.trust_level != "trusted" || source.requires_arbiter
        || source.key != ability.id || !exact_span(source, text, line.chars().count())
        || source.event != "saga.chapter.3"
        || !source.has_capability("counter.producer.saga_lore")
        || !source.has_capability("token.creation.fixed_definition")
        || !source.has_capability("combat.attack.vigilance")
        || !matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SagaChapter { chapter: 3 } })
        || !ability.targets.is_empty() || !ability.target_groups.is_empty() || ability.has_mode_shape()
    { return false; }
    let [node] = source.effects.as_slice() else { return false; };
    let [Operation::CreateToken {
        token, count: 1, recipient: None | Some(RecipientRef::Controller),
        tapped: false, attacking: false, cleanup: None,
    }] = ability.instructions.as_slice() else { return false; };
    node["op"] == "create_token" && node["name"] == name && node["quantity"] == 1
        && node["controller"] == "$controller"
        && node["characteristics"]["keywords"] == serde_json::json!(["Flying", "Vigilance", "Indestructible"])
        && unique_token(record, ability, derivatives, token).is_some_and(|def| {
            def.name == name && def.legendary && def.card_types == [CardType::Creature]
                && def.subtypes == ["angel"] && def.colors == [ManaColor::White]
                && def.power == Some(8) && def.toughness == Some(8)
                && [Keyword::Flying, Keyword::Vigilance, Keyword::Indestructible].iter()
                    .all(|keyword| def.keywords.contains(keyword))
        })
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::ObjectPredicate;
    use _np_rules_native::game::state::Zone;
    use serde_json::json;

    const TEST_ID: &str = "44000000-0000-4000-8000-000000000019";

    fn source(line: &str, id: &str, caps: &[&str]) -> (CardRecord, AbilityIR) {
        let record = CardRecord {
            oracle_id: TEST_ID.into(),
            oracle_text: line.into(),
            ..Default::default()
        };
        let source = AbilityIR {
            key: format!("{TEST_ID}:{id}"),
            ability_id: id.into(),
            face_id: Some("front".into()),
            trust_level: "trusted".into(),
            capability_dependencies: caps.iter().map(|cap| (*cap).into()).collect(),
            provenance: json!({"template_id":"fixture","source_span":{"line":1,"start":0,"end":line.chars().count()}}),
            ..Default::default()
        };
        (record, source)
    }

    fn token(parent: &str) -> TokenDefinition {
        TokenDefinition {
            id: format!("token:{parent}:0"),
            parent_card: TEST_ID.into(),
            parent_ability: parent.into(),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Octopus Token".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            subtypes: vec!["octopus".into()],
            colors: vec![ManaColor::Blue],
            power: Some(8),
            toughness: Some(8),
            keywords: vec![],
            abilities: vec![],
        }
    }

    #[test]
    fn octopus_gift_keyword_requires_the_implicit_price_and_paid_entry_path() {
        let (record, mut source) = source(
            OCTOPUS_PROMISE,
            "trigger:front:n1",
            &[
                "casting.additional_cost.gift_card_spell",
                "token.creation.fixed_definition",
            ],
        );
        source.coverage.push("gift".into());
        source.event = "permanent.enter.self".into();
        source.active_zone = "battlefield".into();
        let derivative = token(&source.key);
        let program = CardProgram {
            abilities: vec![source.clone()],
            faces: vec![crate::lowering::FaceIR {
                face_id: "front".into(),
                oracle_text: OCTOPUS_PROMISE.into(),
                ..Default::default()
            }],
            ..Default::default()
        };
        let mut host = crate::lowering::make_ability(
            source.key,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..Default::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::SourceGiftPromised),
                }),
            },
            vec![],
            vec![Operation::CreatePromisedToken {
                token: derivative.id.clone(),
            }],
            None,
            vec![],
            None,
        );
        let price = CostSpec {
            gift: Some(GiftCostSpec {
                kind: GiftKind::Octopus,
            }),
            ..Default::default()
        };
        let closed =
            |host: &AbilityDefinition, derivative: &TokenDefinition, price: Option<&CostSpec>| {
                permanent_token_gift(
                    &record,
                    &program,
                    "front",
                    std::slice::from_ref(host),
                    std::slice::from_ref(derivative),
                    price,
                )
            };
        assert!(closed(&host, &derivative, Some(&price)));
        assert!(!closed(&host, &derivative, None));
        let mut wrong = derivative.clone();
        wrong.parent_ability = "unrelated".into();
        assert!(!closed(&host, &wrong, Some(&price)));
        let AbilityKind::Triggered {
            event: TriggerEvent::Subscription(subscription),
        } = &mut host.kind
        else {
            unreachable!()
        };
        subscription.intervening = None;
        assert!(!closed(&host, &derivative, Some(&price)));
    }

    #[test]
    fn final_saga_vigilance_requires_the_created_token_derivative() {
        let line = "III — Create Example, a legendary 8/8 white Angel creature token with flying, vigilance, and indestructible.";
        let (record, mut source) = source(line, "trigger:front:n1", &[
            "counter.producer.saga_lore", "token.creation.fixed_definition", "combat.attack.vigilance",
        ]);
        source.event = "saga.chapter.3".into();
        source.effects = vec![json!({"op":"create_token","name":"Example","controller":"$controller",
            "quantity":1,"characteristics":{"keywords":["Flying","Vigilance","Indestructible"]}})];
        let mut derivative = token(&source.key);
        derivative.name = "Example".into();
        derivative.legendary = true;
        derivative.subtypes = vec!["angel".into()];
        derivative.colors = vec![ManaColor::White];
        derivative.keywords = vec![Keyword::Flying,Keyword::Vigilance,Keyword::Indestructible];
        let host = crate::lowering::make_ability(
            source.key.clone(), AbilityKind::Triggered { event: TriggerEvent::SagaChapter { chapter: 3 } },
            vec![], vec![Operation::CreateToken { token:derivative.id.clone(), count:1, recipient:None,
                tapped:false, attacking:false, cleanup:None }], None, vec![], None,
        );
        let check = |derivative: &TokenDefinition| saga_creates_vigilant_legend(
            &record, line, line, &host, &source, std::slice::from_ref(derivative),
        );
        assert!(check(&derivative));
        derivative.keywords.retain(|keyword| *keyword != Keyword::Vigilance);
        assert!(!check(&derivative));
        derivative.keywords.push(Keyword::Vigilance);
        derivative.parent_ability = "fixture:earlier-chapter".into();
        assert!(!check(&derivative));
    }

    #[test]
    fn saga_token_trample_keyword_requires_its_created_derivative() {
        let line = r#"IV — Create a legendary 8/8 blue Octopus creature token with flying, trample, and "Whenever this token attacks, draw a card.""#;
        let (record, mut source) = source(
            line,
            "trigger:front:n1",
            &[
                "counter.producer.saga_lore",
                "token.creation.fixed_definition",
                "combat.damage.assignment.trample",
            ],
        );
        source.effects =
            vec![json!({"op":"create_token","characteristics":{"keywords":["Flying","Trample"]}})];
        let mut derivative = token(&source.key);
        derivative.legendary = true;
        derivative.keywords = vec![Keyword::Flying, Keyword::Trample];
        let host = crate::lowering::make_ability(
            source.key.clone(),
            AbilityKind::Triggered {
                event: TriggerEvent::SagaChapter { chapter: 4 },
            },
            vec![],
            vec![Operation::CreateToken {
                token: derivative.id.clone(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
            None,
            vec![],
            None,
        );
        let check = |derivative: &TokenDefinition| {
            let mut actual = BTreeSet::new();
            reconcile_saga_token(
                &record,
                line,
                line,
                &host,
                &source,
                std::slice::from_ref(derivative),
                &BTreeSet::from(["trample".into()]),
                &mut actual,
            );
            actual.contains("trample")
        };
        assert!(check(&derivative));
        derivative.keywords = vec![Keyword::Flying];
        assert!(!check(&derivative));
        derivative.keywords.push(Keyword::Trample);
        derivative.id = "different-token".into();
        assert!(!check(&derivative));
    }
}
