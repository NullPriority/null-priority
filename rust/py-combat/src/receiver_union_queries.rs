//! Compile closed battlefield receivers to the existing native object query.

use _np_rules_native::battlefield::Plan;
use _np_rules_native::object_query::StaticQuery;

type Leaf = (Plan, Option<String>);

pub(crate) enum Receiver {
    HistoricCreatures,
    Query(StaticQuery),
}

pub(crate) struct ReceiverSubject {
    pub receiver: Receiver,
    pub controlled: bool,
    pub exclude_source: bool,
}

fn battlefield() -> Plan {
    let mut plan = Plan::default();
    plan.0 = vec!["battlefield".into()];
    plan
}

fn query(plan: Plan, receiver_union: Vec<Leaf>, tapped: Option<bool>) -> StaticQuery {
    StaticQuery {
        plan,
        owner: None,
        controller: None,
        nonowner_control: false,
        excluded_controllers: Vec::new(),
        commander: None,
        token: None,
        tapped,
        known_to_actor: None,
        exclude_ref: None,
        mana_value_max: None,
        minimum_color_count: None,
        keywords_all: Vec::new(),
        keywords_none: Vec::new(),
        numeric: None,
        state: None,
        counters: None,
        receiver_union,
    }
}

fn permanent_type(word: &str) -> Option<&str> {
    match word {
        "artifact" | "battle" | "creature" | "enchantment" | "land" | "planeswalker" => Some(word),
        _ => None,
    }
}

fn leaf<E>(
    text: &str,
    creatures: bool,
    subtype: &mut impl FnMut(&str) -> Result<Option<String>, E>,
) -> Result<Option<Leaf>, E> {
    let (word, excluded) = match text.strip_prefix("other ") {
        Some(word) => (word, Some("$source".into())),
        None => (text, None),
    };
    let mut plan = battlefield();
    match (word, creatures) {
        ("land" | "lands", false) => plan.1.0 = vec!["land".into()],
        ("artifact", true) | ("artifact creatures", false) => {
            plan.1.0 = vec!["artifact".into(), "creature".into()];
        }
        ("snow", true) => {
            plan.1.0 = vec!["creature".into()];
            plan.3.0 = vec!["snow".into()];
        }
        ("white" | "blue" | "black" | "red" | "green", true) => {
            let symbol = match word {
                "white" => "W",
                "blue" => "U",
                "black" => "B",
                "red" => "R",
                _ => "G",
            };
            plan.1.0 = vec!["creature".into()];
            plan.4.0 = vec![symbol.into()];
        }
        ("plains" | "islands" | "swamps" | "mountains" | "forests", false) => {
            plan.1.0 = vec!["land".into()];
            plan.2.0 = vec![if word == "plains" {
                word.into()
            } else {
                word[..word.len() - 1].into()
            }];
        }
        _ => {
            let Some(subtype) = subtype(word)? else {
                return Ok(None);
            };
            if creatures {
                plan.1.0 = vec!["creature".into()];
            }
            plan.2.0 = vec![subtype];
        }
    }
    Ok(Some((plan, excluded)))
}

fn distinct(leaves: &[Leaf]) -> bool {
    leaves
        .iter()
        .enumerate()
        .all(|(index, value)| !leaves[..index].contains(value))
}

fn subject(receiver: Receiver, controlled: bool, exclude_source: bool) -> ReceiverSubject {
    ReceiverSubject {
        receiver,
        controlled,
        exclude_source,
    }
}

fn query_subject(
    plan: Plan,
    branches: Vec<Leaf>,
    controlled: bool,
    exclude_source: bool,
) -> ReceiverSubject {
    subject(
        Receiver::Query(query(plan, branches, None)),
        controlled,
        exclude_source,
    )
}

fn fixed_list(text: &str) -> Option<ReceiverSubject> {
    let (body, controlled) = text
        .strip_suffix(" you control")
        .map_or((text, false), |body| (body, true));
    let (before, last) = body.rsplit_once(", and ")?;
    let words: Vec<_> = before.split(", ").chain([last]).collect();
    if !(3..=4).contains(&words.len()) {
        return None;
    }
    let mut branches = Vec::with_capacity(words.len());
    for word in words {
        let mut plan = battlefield();
        plan.1.0 = vec![permanent_type(word.strip_suffix('s')?)?.into()];
        branches.push((plan, None));
    }
    distinct(&branches).then(|| query_subject(battlefield(), branches, controlled, false))
}

pub(crate) fn fixed_receiver<E>(
    normalized: &str,
    mount_and_vehicle: &[String],
    mut subtype: impl FnMut(&str) -> Result<Option<String>, E>,
) -> Result<Option<ReceiverSubject>, E> {
    let text = normalized.strip_prefix("each ").unwrap_or(normalized);
    let (body, exclude_source) = text
        .strip_prefix("other ")
        .map_or((text, false), |body| (body, true));
    match body {
        "historic creatures you control" => {
            return Ok(Some(subject(
                Receiver::HistoricCreatures,
                true,
                exclude_source,
            )));
        }
        "legendary permanent you control" if normalized.starts_with("each ") && !exclude_source => {
            let mut plan = battlefield();
            plan.3.0 = vec!["legendary".into()];
            return Ok(Some(query_subject(plan, Vec::new(), true, false)));
        }
        _ => {}
    }
    if let Some(mut compiled) = fixed_list(body) {
        compiled.exclude_source = exclude_source;
        return Ok(Some(compiled));
    }
    if matches!(
        body,
        "mounts and vehicles you control"
            | "mounts and/or vehicles you control"
            | "mount or vehicle you control"
    ) {
        let mut plan = battlefield();
        plan.2.1 = mount_and_vehicle.to_vec();
        return Ok(Some(query_subject(plan, Vec::new(), true, exclude_source)));
    }
    if !text.contains(" and ") || text.contains(", ") || text.contains(" or ") {
        return Ok(None);
    }
    let (controlled, pieces): (_, Vec<(&str, bool)>) = if body.contains(" you control and ") {
        let clauses: Vec<_> = body
            .split(" and ")
            .map(|word| word.strip_suffix(" you control"))
            .collect();
        if clauses.iter().any(Option::is_none) {
            return Ok(None);
        }
        (
            true,
            clauses
                .into_iter()
                .flatten()
                .map(|word| (word, false))
                .collect(),
        )
    } else {
        let (summary, controlled) = body
            .strip_suffix(" you control")
            .map_or((body, false), |word| (word, true));
        let clauses: Vec<_> = summary.split(" and ").collect();
        let parts = if clauses.iter().all(|word| word.ends_with(" creatures")) {
            clauses
                .iter()
                .filter_map(|word| word.strip_suffix(" creatures").map(|body| (body, true)))
                .collect()
        } else if let Some(shared) = summary.strip_suffix(" creatures") {
            shared.split(" and ").map(|word| (word, true)).collect()
        } else {
            clauses.into_iter().map(|word| (word, false)).collect()
        };
        (controlled, parts)
    };
    let parts = pieces
        .into_iter()
        .map(|(word, creatures)| leaf(word, creatures, &mut subtype))
        .collect::<Result<Vec<_>, _>>()?;
    let Some(branches) = parts.into_iter().collect::<Option<Vec<_>>>() else {
        return Ok(None);
    };
    Ok((2..=4)
        .contains(&branches.len())
        .then_some(branches)
        .filter(|values| distinct(values))
        .map(|values| query_subject(battlefield(), values, controlled, exclude_source)))
}

fn skip_space(text: &str) -> usize {
    text.len() - text.trim_start_matches(char::is_whitespace).len()
}

fn connector_with_space(text: &str) -> Option<usize> {
    for conjunction in ["and/or", "and"] {
        if let Some(tail) = text.strip_prefix(conjunction) {
            let spaces = skip_space(tail);
            if spaces != 0 {
                return Some(conjunction.len() + spaces);
            }
        }
    }
    None
}

fn is_word(character: char) -> bool {
    character.is_alphanumeric() || character == '_'
}

fn has_conjunction(text: &str) -> bool {
    text.match_indices("and").any(|(start, _)| {
        !text[..start].chars().next_back().is_some_and(is_word)
            && !text[start + 3..].chars().next().is_some_and(is_word)
    })
}

fn quantity_parts(text: &str) -> Vec<&str> {
    let mut parts = Vec::new();
    let mut start = 0;
    let mut cursor = 0;
    while let Some(character) = text[cursor..].chars().next() {
        let width = if character == ',' {
            let start_words = cursor + 1 + skip_space(&text[cursor + 1..]);
            start_words - cursor + connector_with_space(&text[start_words..]).unwrap_or(0)
        } else if character.is_whitespace() {
            let spaces = skip_space(&text[cursor..]);
            let Some(conjunction) = connector_with_space(&text[cursor + spaces..]) else {
                cursor += spaces;
                continue;
            };
            spaces + conjunction
        } else {
            cursor += character.len_utf8();
            continue;
        };
        parts.push(&text[start..cursor]);
        cursor += width;
        start = cursor;
    }
    parts.push(&text[start..]);
    parts
}

pub(crate) fn characteristic_quantity<E>(
    text: &str,
    zone: &str,
    mut subtype: impl FnMut(&str) -> Result<Option<String>, E>,
) -> Result<Option<StaticQuery>, E> {
    if zone != "battlefield" || !has_conjunction(text) {
        return Ok(None);
    }
    let (body, tapped) = if let Some(rest) = text.strip_prefix("tapped ") {
        (rest, Some(true))
    } else if let Some(rest) = text.strip_prefix("untapped ") {
        (rest, Some(false))
    } else {
        (text, None)
    };
    let words = quantity_parts(body);
    if !(2..=4).contains(&words.len()) || words.contains(&"") {
        return Ok(None);
    }
    let mut all_types = true;
    let mut branches = Vec::with_capacity(words.len());
    for word in words {
        let mut plan = battlefield();
        if let Some(kind) =
            permanent_type(word).or_else(|| word.strip_suffix('s').and_then(permanent_type))
        {
            plan.1.0 = vec![kind.into()];
            branches.push((plan, None));
        } else {
            all_types = false;
            if matches!(word, "equipment" | "vehicle" | "vehicles" | "spacecraft") {
                plan.1.0 = vec!["artifact".into()];
                plan.2.0 = vec![if word == "vehicles" { "vehicle" } else { word }.into()];
                branches.push((plan, None));
            } else if let Some(parsed) = leaf(word, false, &mut subtype)? {
                branches.push(parsed);
            } else {
                return Ok(None);
            }
        }
    }
    if !distinct(&branches) {
        return Ok(None);
    }
    if all_types {
        let mut plan = battlefield();
        plan.1.1 = branches
            .into_iter()
            .flat_map(|(part, _)| part.1.0)
            .collect();
        Ok(Some(query(plan, Vec::new(), tapped)))
    } else {
        Ok(tapped
            .is_none()
            .then(|| query(battlefield(), branches, None)))
    }
}

pub(crate) fn relative_subject(text: &str) -> Option<(bool, &str)> {
    for (prefix, creatures) in [
        ("permanents you control that are ", false),
        ("creatures you control that are ", true),
    ] {
        if text
            .get(..prefix.len())
            .is_some_and(|head| head.eq_ignore_ascii_case(prefix))
        {
            let body = &text[prefix.len()..];
            return (!body.is_empty() && !body.contains('\n')).then_some((creatures, body));
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::battlefield::matches;
    use std::convert::Infallible;

    fn subtype(word: &str) -> Result<Option<String>, Infallible> {
        Ok(match word {
            "clerics" => Some("cleric".into()),
            _ => None,
        })
    }

    #[test]
    fn singular_legendary_receiver_includes_noncreature_permanents() {
        let result = fixed_receiver("each legendary permanent you control", &[], subtype)
            .unwrap()
            .unwrap();
        assert!(result.controlled && !result.exclude_source);
        let Receiver::Query(query) = result.receiver else {
            panic!("Expected a fixed query")
        };
        assert!(matches(
            &(
                "battlefield".into(),
                vec!["artifact".into()],
                Vec::new(),
                vec!["legendary".into()],
                Vec::new(),
                false
            ),
            &query.plan
        ));
        assert!(!matches(
            &(
                "battlefield".into(),
                vec!["creature".into()],
                Vec::new(),
                Vec::new(),
                Vec::new(),
                false
            ),
            &query.plan
        ));
        for near in [
            "each other legendary permanent you control",
            "each legendary permanent an opponent controls",
            "legendary permanent you control",
            "each legendary permanent you own",
        ] {
            assert!(fixed_receiver(near, &[], subtype).unwrap().is_none());
        }
    }

    #[test]
    fn list_and_branch_local_exclusions_preserve_order() {
        let result = fixed_receiver(
            "lands you control and other clerics you control",
            &[],
            subtype,
        )
        .unwrap()
        .unwrap();
        let Receiver::Query(query) = result.receiver else {
            panic!("Expected a fixed query")
        };
        assert_eq!(query.receiver_union[0].0.1.0, ["land"]);
        assert_eq!(query.receiver_union[1].0.2.0, ["cleric"]);
        assert_eq!(query.receiver_union[1].1.as_deref(), Some("$source"));
        assert!(
            fixed_receiver("each creature", &[], subtype)
                .unwrap()
                .is_none()
        );
        assert!(
            fixed_receiver("lands and lands you control", &[], subtype)
                .unwrap()
                .is_none()
        );
    }

    #[test]
    fn spacecraft_quantity_requires_the_artifact_subtype_on_the_battlefield() {
        let result = characteristic_quantity("creatures and/or spacecraft", "battlefield", subtype)
            .unwrap()
            .unwrap();
        assert_eq!(result.receiver_union.len(), 2);
        assert_eq!(result.receiver_union[0].0.1.0, ["creature"]);
        let branch = &result.receiver_union[1].0;
        assert_eq!(branch.1.0, ["artifact"]);
        assert_eq!(branch.2.0, ["spacecraft"]);
        for (kind, expected) in [("artifact", true), ("plane", false)] {
            let row = (
                "battlefield".into(),
                vec![kind.into()],
                vec!["spacecraft".into()],
                Vec::new(),
                Vec::new(),
                false,
            );
            assert_eq!(matches(&row, branch), expected);
        }
        assert!(
            characteristic_quantity("creatures and/or spacecraft", "hand", subtype)
                .unwrap()
                .is_none()
        );
    }

    #[test]
    fn quantity_grammar_preserves_tap_scope_and_mixed_leaves() {
        let result = characteristic_quantity(
            "untapped lands, creatures, and artifacts",
            "battlefield",
            subtype,
        )
        .unwrap()
        .unwrap();
        assert_eq!(result.tapped, Some(false));
        assert_eq!(result.plan.1.1, ["land", "creature", "artifact"]);
        let mixed = characteristic_quantity("lands and/or clerics", "battlefield", subtype)
            .unwrap()
            .unwrap();
        assert_eq!(mixed.receiver_union[1].0.2.0, ["cleric"]);
        assert!(
            characteristic_quantity("untapped lands and clerics", "battlefield", subtype)
                .unwrap()
                .is_none()
        );
        assert!(
            characteristic_quantity("lands and lands", "battlefield", subtype)
                .unwrap()
                .is_none()
        );
        assert_eq!(
            relative_subject("Creatures you control that are artifacts and/or Clerics"),
            Some((true, "artifacts and/or Clerics"))
        );
        assert!(
            relative_subject("creatures you control that are artifacts\nand clerics").is_none()
        );
    }
}
