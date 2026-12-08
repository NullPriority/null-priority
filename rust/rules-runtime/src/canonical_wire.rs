//! String encoding shared by native JSON record and protocol writers.

use std::fmt::Write;

pub fn write_string(out: &mut String, value: &str) {
    out.push('"');
    let mut start = 0;
    for (index, chr) in value.char_indices() {
        let escaped = match chr {
            '"' => "\\\"",
            '\\' => "\\\\",
            '\u{8}' => "\\b",
            '\u{c}' => "\\f",
            '\n' => "\\n",
            '\r' => "\\r",
            '\t' => "\\t",
            ctrl if ctrl < ' ' => {
                out.push_str(&value[start..index]);
                write!(out, "\\u{:04x}", u32::from(ctrl)).expect("writing to a String cannot fail");
                start = index + ctrl.len_utf8();
                continue;
            }
            _ => continue,
        };
        out.push_str(&value[start..index]);
        out.push_str(escaped);
        start = index + chr.len_utf8();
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
