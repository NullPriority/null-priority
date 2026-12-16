#[cfg(feature = "python")]
use pyo3::prelude::*;

#[cfg_attr(feature = "python", pyfunction)]
fn native_planar_vote(
    mut seats: Vec<String>,
    caster: &str,
    ballots: Vec<String>,
) -> Option<(Vec<String>, Option<String>)> {
    let index = seats.iter().position(|seat| seat == caster)?;
    if ballots.len() > seats.len()
        || seats
            .iter()
            .enumerate()
            .any(|(i, seat)| seat.is_empty() || seats[..i].contains(seat))
        || ballots
            .iter()
            .any(|vote| !matches!(vote.as_str(), "planeswalk" | "chaos"))
    {
        return None;
    }
    seats.rotate_left(index);
    let result = (ballots.len() == seats.len()).then(|| {
        let count = ballots
            .iter()
            .filter(|vote| vote.as_str() == "planeswalk")
            .count();
        (if count > ballots.len() / 2 {
            "planeswalk"
        } else {
            "chaos"
        })
        .to_owned()
    });
    Some((seats, result))
}

#[cfg_attr(feature = "python", pyfunction)]
fn native_artifact_entry_line(line: &str) -> String {
    let left = line.split('—').next().unwrap_or_default();
    if left
        .split_whitespace()
        .any(|word| word.eq_ignore_ascii_case("artifact"))
    {
        return line.to_owned();
    }
    if let Some(i) = left.find("Creature") {
        return format!("{}Artifact {}", &line[..i], &line[i..]);
    }
    format!("Artifact {line}")
}

#[cfg(feature = "python")]
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_planar_vote, module)?)?;
    module.add_function(wrap_pyfunction!(native_artifact_entry_line, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn planar_tie_majority_and_invalid() {
        let run = |v: &str| {
            native_planar_vote(
                vec!["A".into(), "B".into()],
                "B",
                vec!["planeswalk".into(), v.into()],
            )
        };
        let (order, result) = run("chaos").unwrap();
        assert_eq!(order, ["B", "A"]);
        assert_eq!(result.as_deref(), Some("chaos"));
        assert_eq!(run("planeswalk").unwrap().1.as_deref(), Some("planeswalk"));
        assert!(run("pass").is_none());
        assert_eq!(
            native_artifact_entry_line("Legendary Creature — Bear"),
            "Legendary Artifact Creature — Bear"
        );
    }
}
