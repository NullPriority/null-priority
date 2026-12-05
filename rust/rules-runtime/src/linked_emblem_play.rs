//! Authorize a fresh exile incarnation only through its matching enduring emblem.

type Identity = (String, String);
type EmblemSource = (String, String, String);

pub fn linked_emblem_play_authorized(
    seat: &str,
    source: &Identity,
    recorded_arrival: &Identity,
    current_arrival: &Identity,
    emblems: &[EmblemSource],
) -> bool {
    !seat.is_empty()
        && !source.0.is_empty()
        && !source.1.is_empty()
        && !current_arrival.0.is_empty()
        && !current_arrival.1.is_empty()
        && recorded_arrival == current_arrival
        && emblems.iter().any(|(physical, logical, owner)| {
            owner == seat && physical == &source.0 && logical == &source.1
        })
}

#[cfg(feature = "python")]
pub mod python {
    #[pyo3::pyfunction]
    pub fn linked_emblem_play_authorized(
        seat: &str,
        source: super::Identity,
        recorded_arrival: super::Identity,
        current_arrival: super::Identity,
        emblems: Vec<super::EmblemSource>,
    ) -> bool {
        super::linked_emblem_play_authorized(
            seat,
            &source,
            &recorded_arrival,
            &current_arrival,
            &emblems,
        )
    }
}

#[cfg(test)]
mod tests {
    use super::linked_emblem_play_authorized as permits;

    #[test]
    fn holder_source_and_exile_incarnations_must_each_match() {
        let source = ("origin".to_owned(), "origin@2".to_owned());
        let arrival = ("exile".to_owned(), "exile@7".to_owned());
        let rebound = ("exile".to_owned(), "exile@8".to_owned());
        let correct = [(source.0.clone(), source.1.clone(), "A".to_owned())];
        let old_emblem = [(source.0.clone(), "origin@1".to_owned(), "A".to_owned())];
        assert!(permits("A", &source, &arrival, &arrival, &correct));
        assert!(!permits("A", &source, &arrival, &rebound, &correct));
        assert!(!permits("A", &source, &arrival, &arrival, &old_emblem));
        assert!(!permits("B", &source, &arrival, &arrival, &correct));
    }
}
