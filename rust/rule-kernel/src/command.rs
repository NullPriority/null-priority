//! Portable validation of the closed client command envelope fields.

include!("command_schema.rs");

pub fn command_id_is_valid(id: &str) -> bool {
    let bytes = id.as_bytes();
    bytes.len() <= COMMAND_ID_MAX_LENGTH
        && bytes.first().is_some_and(u8::is_ascii_alphanumeric)
        && bytes[1..]
            .iter()
            .all(|part| part.is_ascii_alphanumeric() || matches!(*part, b'.' | b'_' | b':' | b'-'))
}

pub fn wire_string_is_valid(value: &str, length: (usize, usize)) -> bool {
    let length_range = length.0..=length.1;
    length_range.contains(&value.chars().count())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn command_ids_only_accept_the_closed_ascii_form() {
        assert!(command_id_is_valid("A-4:_0.end"));
        assert!(!command_id_is_valid(""));
        assert!(!command_id_is_valid("_start"));
        assert!(!command_id_is_valid("end\n"));
        assert!(!command_id_is_valid("comando-é"));
        assert!(!command_id_is_valid(&"a".repeat(129)));
    }
}
