pub type Profile = (
    &'static str,
    &'static str,
    Option<&'static str>,
    Vec<&'static str>,
);

pub fn graveyard_arrival_batch(text: &str) -> Option<Profile> {
    match text {
        "put onto the battlefield under your control all creature cards in all graveyards that were put there from the battlefield this turn." => {
            Some(("any", "battlefield", Some("actor"), vec!["creature"]))
        }
        "return to your hand all cards in your graveyard that were put there from the battlefield this turn." => {
            Some(("actor", "hand", None, vec![]))
        }
        "return to your hand all creature cards in your graveyard that were put there from the battlefield this turn." => {
            Some(("actor", "hand", None, vec!["creature"]))
        }
        _ => None,
    }
}

#[test]
fn arrive_kernel() {
    let body = "return to your hand all cards in your graveyard that were put there from the battlefield this turn.";
    assert_eq!(
        graveyard_arrival_batch(body),
        Some(("actor", "hand", None, vec![]))
    );
    assert!(graveyard_arrival_batch(&body.replace("this turn", "last turn")).is_none());
    assert!(graveyard_arrival_batch(&body.replace("your graveyard", "all graveyards")).is_none());
    let creatures = body.replace("all cards", "all creature cards");
    assert_eq!(
        graveyard_arrival_batch(&creatures),
        Some(("actor", "hand", None, vec!["creature"]))
    );
    for changed in [
        creatures.replace("this turn", "last turn"),
        creatures.replace("your graveyard", "all graveyards"),
        creatures.replace("from the battlefield", "from anywhere"),
        creatures.replace("creature cards", "artifact cards"),
    ] {
        assert!(graveyard_arrival_batch(&changed).is_none());
    }
}
