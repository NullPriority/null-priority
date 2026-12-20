//! String encoding shared by native JSON record and protocol writers.

use std::fmt::Write;

pub fn write_string(out: &mut String, value: &str) {
    let bytes = value.as_bytes();
    out.reserve(bytes.len() + 2);
    out.push('"');
    // UTF-8 continuation/lead bytes are >= 0x80, so only ASCII bytes can need escaping.
    let Some(first) = bytes
        .iter()
        .position(|&byte| byte < b' ' || byte == b'"' || byte == b'\\')
    else {
        out.push_str(value);
        out.push('"');
        return;
    };
    out.push_str(&value[..first]);
    let mut start = first;
    for (offset, &byte) in bytes[first..].iter().enumerate() {
        if byte >= b' ' && byte != b'"' && byte != b'\\' {
            continue;
        }
        let index = first + offset;
        let escaped = match byte {
            b'"' => "\\\"",
            b'\\' => "\\\\",
            0x08 => "\\b",
            0x0c => "\\f",
            b'\n' => "\\n",
            b'\r' => "\\r",
            b'\t' => "\\t",
            ctrl => {
                out.push_str(&value[start..index]);
                write!(out, "\\u{:04x}", u32::from(ctrl)).expect("writing to a String cannot fail");
                start = index + 1;
                continue;
            }
        };
        out.push_str(&value[start..index]);
        out.push_str(escaped);
        start = index + 1;
    }
    out.push_str(&value[start..]);
    out.push('"');
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn escapes_only_the_characters_that_canonical_json_requires() {
        let mut out = String::new();
        write_string(&mut out, "line\nΩ/😀\u{1}\t\"\\");
        assert_eq!(out, r#""line\nΩ/😀\u0001\t\"\\""#);
    }

    #[test]
    fn fast_path_handles_empty_ascii_utf8_and_boundary_escapes() {
        for (input, expected) in [
            ("", r#""""#),
            (
                "damage.result.player_life",
                r#""damage.result.player_life""#,
            ),
            ("Ω/😀", r#""Ω/😀""#),
            ("\"", r#""\"""#),
            ("abc\\", r#""abc\\""#),
            ("\x08\x0c\r", r#""\b\f\r""#),
            ("\x1f ", r#""\u001f ""#),
        ] {
            let mut out = String::new();
            write_string(&mut out, input);
            assert_eq!(out, expected);
        }
    }
}
