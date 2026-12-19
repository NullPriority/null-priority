//! String encoding shared by native JSON record and protocol writers.

use std::fmt::Write;

pub fn write_string(out: &mut String, value: &str) {
    let bytes = value.as_bytes();
    out.reserve(bytes.len() + 2);
    out.push('"');
    let mut start = 0;
    for (index, &byte) in bytes.iter().enumerate() {
        // UTF-8 continuation/lead bytes are >= 0x80, so only ASCII bytes can need escaping.
        if byte >= b' ' && byte != b'"' && byte != b'\\' {
            continue;
        }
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
}
