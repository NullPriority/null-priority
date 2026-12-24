//! Zero-dependency pure-Rust regex literal/length prefilter, batch RegexSet-style
//! candidate filter, and low-overhead `fullmatch` dispatcher for `regex_working_set`.
//!
//! Soundness contract (zero false negatives vs CPython 3.12 `re.fullmatch`):
//! - For ASCII inputs (`text.is_ascii()`), bytes map 1:1 to Python code points.
//! - For non-ASCII inputs under `IGNORECASE` (Unicode mode), ALL Unicode code points
//!   matching any ASCII byte 0x00..=0x7F in Python 3.12 `re.I` are folded explicitly:
//!     * U+0130 ('İ') -> b'i'
//!     * U+0131 ('ı') -> b'i'
//!     * U+017F ('ſ') -> b's'
//!     * U+212A ('K') -> b'k'
//!   Every other non-ASCII scalar maps to sentinel byte `0xFF`, preserving exact
//!   1-byte-per-code-point length so `min_len`/`max_len`/prefix/suffix/required
//!   checks stay 100% sound across all 1,114,112 Unicode code points.
//! - Extracted literals only ever contain ASCII bytes `0x00..=0x7F` (lowercased when
//!   `ignore_case` is true). Non-ASCII pattern literals act as opaque 1-char wildcards.
//! - Verbose patterns (`(?x` / `re.VERBOSE`) and case-sensitive patterns containing
//!   inline `(?i` are marked `Unfiltered` so candidates are always passed through.
//! - Confirmed candidates always execute exact stdlib `Pattern.fullmatch`.

#[cfg(feature = "python")]
use std::collections::HashMap;
#[cfg(feature = "python")]
use std::hash::{BuildHasherDefault, Hasher};
#[cfg(feature = "python")]
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering};
#[cfg(feature = "python")]
use std::sync::{Mutex, OnceLock};

#[cfg(feature = "python")]
use pyo3::ffi;
#[cfg(feature = "python")]
use pyo3::prelude::*;
#[cfg(feature = "python")]
use pyo3::types::{PyDict, PyModule};

const MAX_PARSE_DEPTH: usize = 32;
const MAX_LITERAL_LEN: usize = 64;
const MAX_REQUIRED: usize = 6;
const MAX_ALTS: usize = 16;
const MAX_REPEAT_EXPAND: usize = 8;
const STACK_NORM_CAP: usize = 512;
const NON_ASCII_SENTINEL: u8 = 0xFF;
#[cfg(feature = "python")]
const FAST_GEN_LIMIT: usize = 2048;

/// Fast non-cryptographic hasher for pointer/index maps (zero external deps).
#[cfg(feature = "python")]
#[derive(Default)]
struct FxHasher(u64);

#[cfg(feature = "python")]
impl Hasher for FxHasher {
    #[inline]
    fn write(&mut self, bytes: &[u8]) {
        for &b in bytes {
            self.0 = (self.0.rotate_left(5) ^ u64::from(b)).wrapping_mul(0x517cc1b727220a95);
        }
    }

    #[inline]
    fn write_usize(&mut self, i: usize) {
        self.0 = (self.0.rotate_left(5) ^ (i as u64)).wrapping_mul(0x517cc1b727220a95);
    }

    #[inline]
    fn write_u64(&mut self, i: u64) {
        self.0 = (self.0.rotate_left(5) ^ i).wrapping_mul(0x517cc1b727220a95);
    }

    #[inline]
    fn finish(&self) -> u64 {
        self.0
    }
}

#[cfg(feature = "python")]
type FxHashMap<K, V> = HashMap<K, V, BuildHasherDefault<FxHasher>>;

#[inline]
fn fold_byte(b: u8, ignore_case: bool) -> u8 {
    if ignore_case {
        b.to_ascii_lowercase()
    } else {
        b
    }
}

/// Normalize a non-ASCII UTF-8 `&str` into a 1-byte-per-code-point buffer when
/// `ignore_case` is true. Every non-ASCII char matching any ASCII char under
/// Python 3.12 `re.I` (`İ`, `ı`, `ſ`, `K`) is folded to its ASCII equivalent.
/// Also returns `has_special_fold = true` if any of those 4 code points appeared.
#[inline]
fn normalize_unicode_icase(text: &str, out: &mut Vec<u8>) -> bool {
    out.clear();
    out.reserve(text.len());
    let mut has_special = false;
    for ch in text.chars() {
        let code = ch as u32;
        if code < 128 {
            out.push((code as u8).to_ascii_lowercase());
        } else {
            match code {
                0x0130 | 0x0131 => {
                    has_special = true;
                    out.push(b'i');
                }
                0x017F => {
                    has_special = true;
                    out.push(b's');
                }
                0x212A => {
                    has_special = true;
                    out.push(b'k');
                }
                _ => out.push(NON_ASCII_SENTINEL),
            }
        }
    }
    has_special
}

#[inline]
fn has_special_unicode_fold(text: &str) -> bool {
    // Fast byte scan for UTF-8 prefixes:
    //   U+0130: C4 B0
    //   U+0131: C4 B1
    //   U+017F: C5 BF
    //   U+212A: E2 84 AA
    let b = text.as_bytes();
    let len = b.len();
    let mut i = 0;
    while i + 1 < len {
        match b[i] {
            0xC4 if b[i + 1] == 0xB0 || b[i + 1] == 0xB1 => return true,
            0xC5 if b[i + 1] == 0xBF => return true,
            0xE2 if i + 2 < len && b[i + 1] == 0x84 && b[i + 2] == 0xAA => return true,
            _ => {}
        }
        i += 1;
    }
    false
}

#[inline]
fn contains_bytes(haystack: &[u8], needle: &[u8]) -> bool {
    let n = needle.len();
    if n == 0 {
        return true;
    }
    if n > haystack.len() {
        return false;
    }
    if n == 1 {
        let target = needle[0];
        return haystack.contains(&target);
    }
    let first = needle[0];
    let last = needle[n - 1];
    let limit = haystack.len() - n;
    let mut i = 0;
    while i <= limit {
        if haystack[i] == first && haystack[i + n - 1] == last {
            if n == 2 || haystack[i + 1..i + n - 1] == needle[1..n - 1] {
                return true;
            }
        }
        i += 1;
    }
    false
}

#[inline]
fn starts_with_ascii_icase(haystack: &[u8], lower_prefix: &[u8]) -> bool {
    if lower_prefix.len() > haystack.len() {
        return false;
    }
    for (&h, &p) in haystack.iter().zip(lower_prefix.iter()) {
        if h.to_ascii_lowercase() != p {
            return false;
        }
    }
    true
}

#[inline]
fn ends_with_ascii_icase(haystack: &[u8], lower_suffix: &[u8]) -> bool {
    let sl = lower_suffix.len();
    if sl > haystack.len() {
        return false;
    }
    let start = haystack.len() - sl;
    for (&h, &s) in haystack[start..].iter().zip(lower_suffix.iter()) {
        if h.to_ascii_lowercase() != s {
            return false;
        }
    }
    true
}

#[inline]
fn contains_ascii_icase(haystack: &[u8], lower_needle: &[u8]) -> bool {
    let n = lower_needle.len();
    if n == 0 {
        return true;
    }
    if n > haystack.len() {
        return false;
    }
    let first = lower_needle[0];
    let last = lower_needle[n - 1];
    let limit = haystack.len() - n;
    let mut i = 0;
    while i <= limit {
        if haystack[i].to_ascii_lowercase() == first
            && haystack[i + n - 1].to_ascii_lowercase() == last
        {
            let mut ok = true;
            let mut j = 1;
            while j + 1 < n {
                if haystack[i + j].to_ascii_lowercase() != lower_needle[j] {
                    ok = false;
                    break;
                }
                j += 1;
            }
            if ok {
                return true;
            }
        }
        i += 1;
    }
    false
}

#[inline]
fn push_required(reqs: &mut Vec<Vec<u8>>, lit: Vec<u8>) {
    if lit.len() < 2 {
        return;
    }
    // Skip if already covered as a substring of an existing required literal.
    if reqs.iter().any(|r| contains_bytes(r, &lit)) {
        return;
    }
    // Drop existing literals that are substrings of the new longer literal.
    reqs.retain(|r| !contains_bytes(&lit, r));
    reqs.push(lit);
    // Keep strongest (longest) literals capped at MAX_REQUIRED.
    reqs.sort_unstable_by(|a, b| b.len().cmp(&a.len()).then_with(|| a.cmp(b)));
    if reqs.len() > MAX_REQUIRED {
        reqs.truncate(MAX_REQUIRED);
    }
}

#[derive(Clone, Debug)]
struct Summary {
    min_len: usize,
    max_len: Option<usize>,
    /// True iff every match of this subexpression equals `prefix` verbatim
    /// (`min_len == max_len == prefix.len()`).
    exact_lit: bool,
    prefix: Vec<u8>,
    suffix: Vec<u8>,
    /// Alternative complete prefixes (all non-empty). Empty means unknown/unconstrained.
    prefix_alts: Vec<Vec<u8>>,
    /// Alternative complete suffixes (all non-empty). Empty means unknown/unconstrained.
    suffix_alts: Vec<Vec<u8>>,
    required: Vec<Vec<u8>>,
    impossible: bool,
}

impl Summary {
    fn empty() -> Self {
        Self {
            min_len: 0,
            max_len: Some(0),
            exact_lit: true,
            prefix: Vec::new(),
            suffix: Vec::new(),
            prefix_alts: Vec::new(),
            suffix_alts: Vec::new(),
            required: Vec::new(),
            impossible: false,
        }
    }

    fn impossible() -> Self {
        Self {
            min_len: 0,
            max_len: Some(0),
            exact_lit: false,
            prefix: Vec::new(),
            suffix: Vec::new(),
            prefix_alts: Vec::new(),
            suffix_alts: Vec::new(),
            required: Vec::new(),
            impossible: true,
        }
    }

    fn literal(bytes: Vec<u8>) -> Self {
        let len = bytes.len();
        let req = if len >= 2 {
            vec![bytes.clone()]
        } else {
            Vec::new()
        };
        let capped_pref = if len > MAX_LITERAL_LEN {
            bytes[..MAX_LITERAL_LEN].to_vec()
        } else {
            bytes.clone()
        };
        let capped_suf = if len > MAX_LITERAL_LEN {
            bytes[len - MAX_LITERAL_LEN..].to_vec()
        } else {
            bytes
        };
        Self {
            min_len: len,
            max_len: Some(len),
            exact_lit: len <= MAX_LITERAL_LEN,
            prefix: capped_pref,
            suffix: capped_suf,
            prefix_alts: Vec::new(),
            suffix_alts: Vec::new(),
            required: req,
            impossible: false,
        }
    }

    fn any_single_char() -> Self {
        Self {
            min_len: 1,
            max_len: Some(1),
            exact_lit: false,
            prefix: Vec::new(),
            suffix: Vec::new(),
            prefix_alts: Vec::new(),
            suffix_alts: Vec::new(),
            required: Vec::new(),
            impossible: false,
        }
    }

    fn unbounded_unknown() -> Self {
        Self {
            min_len: 0,
            max_len: None,
            exact_lit: false,
            prefix: Vec::new(),
            suffix: Vec::new(),
            prefix_alts: Vec::new(),
            suffix_alts: Vec::new(),
            required: Vec::new(),
            impossible: false,
        }
    }

    fn effective_prefix_alts(&self) -> Vec<Vec<u8>> {
        if !self.prefix_alts.is_empty() {
            self.prefix_alts.clone()
        } else if !self.prefix.is_empty() {
            vec![self.prefix.clone()]
        } else {
            Vec::new()
        }
    }

    fn effective_suffix_alts(&self) -> Vec<Vec<u8>> {
        if !self.suffix_alts.is_empty() {
            self.suffix_alts.clone()
        } else if !self.suffix.is_empty() {
            vec![self.suffix.clone()]
        } else {
            Vec::new()
        }
    }

    fn concat(self, other: Self) -> Self {
        if self.impossible || other.impossible {
            return Self::impossible();
        }
        let min_len = self.min_len.saturating_add(other.min_len);
        let max_len = match (self.max_len, other.max_len) {
            (Some(a), Some(b)) => a.checked_add(b),
            _ => None,
        };
        let exact_lit = self.exact_lit
            && other.exact_lit
            && self.prefix.len() + other.prefix.len() <= MAX_LITERAL_LEN;

        // Prefix
        let mut prefix = self.prefix;
        let mut prefix_alts = self.prefix_alts;
        if self.exact_lit {
            if !other.prefix_alts.is_empty() && prefix.len() <= MAX_LITERAL_LEN {
                let mut combined = Vec::with_capacity(other.prefix_alts.len());
                for alt in &other.prefix_alts {
                    let mut p = prefix.clone();
                    let rem = MAX_LITERAL_LEN.saturating_sub(p.len());
                    let take = alt.len().min(rem);
                    p.extend_from_slice(&alt[..take]);
                    if !p.is_empty() {
                        combined.push(p);
                    }
                }
                prefix_alts = dedup_alts(combined);
            }
            if !other.prefix.is_empty() && prefix.len() < MAX_LITERAL_LEN {
                let rem = MAX_LITERAL_LEN - prefix.len();
                let take = other.prefix.len().min(rem);
                prefix.extend_from_slice(&other.prefix[..take]);
            }
        } else if prefix.is_empty() && prefix_alts.is_empty() {
            // If `self` is zero-width (`min_len == 0 && max_len == Some(0)`), inherit `other`.
            if self.min_len == 0 && self.max_len == Some(0) {
                prefix = other.prefix;
                prefix_alts = other.prefix_alts;
            }
        }

        // Suffix
        let mut suffix = other.suffix;
        let mut suffix_alts = other.suffix_alts;
        if other.exact_lit {
            if !self.suffix_alts.is_empty() && suffix.len() <= MAX_LITERAL_LEN {
                let mut combined = Vec::with_capacity(self.suffix_alts.len());
                for alt in &self.suffix_alts {
                    let mut s = alt.clone();
                    let total = s.len() + suffix.len();
                    s.extend_from_slice(&suffix);
                    if total > MAX_LITERAL_LEN {
                        s.drain(0..total - MAX_LITERAL_LEN);
                    }
                    if !s.is_empty() {
                        combined.push(s);
                    }
                }
                suffix_alts = dedup_alts(combined);
            }
            if !self.suffix.is_empty() && suffix.len() < MAX_LITERAL_LEN {
                let rem = MAX_LITERAL_LEN - suffix.len();
                let take = self.suffix.len().min(rem);
                let mut merged = Vec::with_capacity(take + suffix.len());
                merged.extend_from_slice(&self.suffix[self.suffix.len() - take..]);
                merged.extend_from_slice(&suffix);
                suffix = merged;
            }
        } else if suffix.is_empty()
            && suffix_alts.is_empty()
            && other.min_len == 0
            && other.max_len == Some(0)
        {
            suffix = self.suffix;
            suffix_alts = self.suffix_alts;
        }

        // Required substrings
        let mut required = self.required;
        for r in other.required {
            push_required(&mut required, r);
        }
        if exact_lit && prefix.len() >= 2 {
            push_required(&mut required, prefix.clone());
        }

        Self {
            min_len,
            max_len,
            exact_lit,
            prefix,
            suffix,
            prefix_alts,
            suffix_alts,
            required,
            impossible: false,
        }
    }

    fn apply_quantifier(mut self, min: usize, max: Option<usize>) -> Self {
        if min == 1 && max == Some(1) {
            return self;
        }
        if max == Some(0) {
            return Self::empty();
        }
        if min == 0 {
            let max_len = match (self.max_len, max) {
                (Some(a), Some(b)) => a.checked_mul(b),
                _ => None,
            };
            return Self {
                min_len: 0,
                max_len,
                exact_lit: false,
                prefix: Vec::new(),
                suffix: Vec::new(),
                prefix_alts: Vec::new(),
                suffix_alts: Vec::new(),
                required: Vec::new(),
                impossible: false,
            };
        }
        if self.impossible {
            return Self::impossible();
        }
        let min_len = self.min_len.saturating_mul(min);
        let max_len = match (self.max_len, max) {
            (Some(a), Some(b)) => a.checked_mul(b),
            _ => None,
        };
        let exact_lit = self.exact_lit
            && max == Some(min)
            && min <= MAX_REPEAT_EXPAND
            && self.prefix.len().saturating_mul(min) <= MAX_LITERAL_LEN;
        if self.exact_lit && min > 1 && min <= MAX_REPEAT_EXPAND && !self.prefix.is_empty() {
            let mut rep = Vec::with_capacity((self.prefix.len() * min).min(MAX_LITERAL_LEN));
            for _ in 0..min {
                let rem = MAX_LITERAL_LEN.saturating_sub(rep.len());
                if rem == 0 {
                    break;
                }
                let take = self.prefix.len().min(rem);
                rep.extend_from_slice(&self.prefix[..take]);
            }
            self.prefix = rep.clone();
            self.suffix = rep;
            self.prefix_alts.clear();
            self.suffix_alts.clear();
            if self.prefix.len() >= 2 {
                push_required(&mut self.required, self.prefix.clone());
            }
        }
        self.min_len = min_len;
        self.max_len = max_len;
        self.exact_lit = exact_lit;
        self
    }

    fn union_branches(branches: Vec<Self>) -> Self {
        let live: Vec<Self> = branches.into_iter().filter(|b| !b.impossible).collect();
        if live.is_empty() {
            return Self::impossible();
        }
        if live.len() == 1 {
            return live.into_iter().next().unwrap();
        }
        let mut min_len = live[0].min_len;
        let mut max_len = live[0].max_len;
        for b in &live[1..] {
            if b.min_len < min_len {
                min_len = b.min_len;
            }
            max_len = match (max_len, b.max_len) {
                (Some(a), Some(c)) => Some(a.max(c)),
                _ => None,
            };
        }

        // Common prefix across all live branches
        let mut common_prefix = live[0].prefix.clone();
        for b in &live[1..] {
            let lcp = longest_common_prefix(&common_prefix, &b.prefix);
            common_prefix.truncate(lcp);
            if common_prefix.is_empty() {
                break;
            }
        }

        // Common suffix across all live branches
        let mut common_suffix = live[0].suffix.clone();
        for b in &live[1..] {
            let lcs = longest_common_suffix(&common_suffix, &b.suffix);
            let cut = common_suffix.len() - lcs;
            if cut > 0 {
                common_suffix.drain(0..cut);
            }
            if common_suffix.is_empty() {
                break;
            }
        }

        // Alternative prefixes (only if every live branch contributes a non-empty prefix/alt set)
        let mut prefix_alts = Vec::new();
        let mut all_have_prefix = true;
        for b in &live {
            let alts = b.effective_prefix_alts();
            if alts.is_empty() {
                all_have_prefix = false;
                break;
            }
            if prefix_alts.len() + alts.len() > MAX_ALTS {
                all_have_prefix = false;
                break;
            }
            prefix_alts.extend(alts);
        }
        if all_have_prefix {
            prefix_alts = dedup_alts(prefix_alts);
            if prefix_alts.len() == 1 {
                if prefix_alts[0].len() > common_prefix.len() {
                    common_prefix = prefix_alts.pop().unwrap();
                } else {
                    prefix_alts.clear();
                }
            }
        } else {
            prefix_alts.clear();
        }

        // Alternative suffixes
        let mut suffix_alts = Vec::new();
        let mut all_have_suffix = true;
        for b in &live {
            let alts = b.effective_suffix_alts();
            if alts.is_empty() {
                all_have_suffix = false;
                break;
            }
            if suffix_alts.len() + alts.len() > MAX_ALTS {
                all_have_suffix = false;
                break;
            }
            suffix_alts.extend(alts);
        }
        if all_have_suffix {
            suffix_alts = dedup_alts(suffix_alts);
            if suffix_alts.len() == 1 {
                if suffix_alts[0].len() > common_suffix.len() {
                    common_suffix = suffix_alts.pop().unwrap();
                } else {
                    suffix_alts.clear();
                }
            }
        } else {
            suffix_alts.clear();
        }

        // Common required substrings across all live branches
        let mut required = Vec::new();
        if live.len() <= 8 {
            for cand in &live[0].required {
                if live[1..]
                    .iter()
                    .all(|b| b.required.iter().any(|r| contains_bytes(r, cand)))
                {
                    push_required(&mut required, cand.clone());
                }
            }
        }

        Self {
            min_len,
            max_len,
            exact_lit: false,
            prefix: common_prefix,
            suffix: common_suffix,
            prefix_alts,
            suffix_alts,
            required,
            impossible: false,
        }
    }
}

#[inline]
fn longest_common_prefix(a: &[u8], b: &[u8]) -> usize {
    a.iter().zip(b.iter()).take_while(|(x, y)| x == y).count()
}

#[inline]
fn longest_common_suffix(a: &[u8], b: &[u8]) -> usize {
    a.iter()
        .rev()
        .zip(b.iter().rev())
        .take_while(|(x, y)| x == y)
        .count()
}

fn dedup_alts(mut alts: Vec<Vec<u8>>) -> Vec<Vec<u8>> {
    alts.retain(|a| !a.is_empty());
    // Sort shorter first so we drop redundant longer prefixes/alternatives? No: for prefixes
    // "when" covers "whenever", so keep shorter ones if exact prefix overlap exists.
    alts.sort_unstable();
    alts.dedup();
    alts
}

/// Remove redundant alternatives from `prefix_alts` when a shorter prefix already covers them.
fn simplify_prefix_alts(alts: Vec<Vec<u8>>) -> Vec<Vec<u8>> {
    let mut sorted = dedup_alts(alts);
    sorted.sort_unstable_by(|a, b| a.len().cmp(&b.len()).then_with(|| a.cmp(b)));
    let mut out: Vec<Vec<u8>> = Vec::with_capacity(sorted.len());
    for cand in sorted {
        if !out.iter().any(|p| cand.starts_with(p)) {
            out.push(cand);
        }
    }
    out
}

fn simplify_suffix_alts(alts: Vec<Vec<u8>>) -> Vec<Vec<u8>> {
    let mut sorted = dedup_alts(alts);
    sorted.sort_unstable_by(|a, b| a.len().cmp(&b.len()).then_with(|| a.cmp(b)));
    let mut out: Vec<Vec<u8>> = Vec::with_capacity(sorted.len());
    for cand in sorted {
        if !out.iter().any(|s| cand.ends_with(s)) {
            out.push(cand);
        }
    }
    out
}

struct Parser<'a> {
    bytes: &'a [u8],
    pos: usize,
    ignore_case: bool,
    unfiltered: bool,
}

impl<'a> Parser<'a> {
    fn new(pattern: &'a str, ignore_case: bool) -> Self {
        Self {
            bytes: pattern.as_bytes(),
            pos: 0,
            ignore_case,
            unfiltered: false,
        }
    }

    #[inline]
    fn peek(&self) -> Option<u8> {
        self.bytes.get(self.pos).copied()
    }

    fn parse_alternation(&mut self, depth: usize, stop_at_paren: bool) -> Summary {
        if depth > MAX_PARSE_DEPTH || self.unfiltered {
            self.unfiltered = true;
            return Summary::unbounded_unknown();
        }
        let mut branches = Vec::new();
        loop {
            branches.push(self.parse_sequence(depth, stop_at_paren));
            if self.unfiltered {
                return Summary::unbounded_unknown();
            }
            if self.peek() == Some(b'|') {
                self.pos += 1;
            } else {
                break;
            }
        }
        if stop_at_paren {
            if self.peek() == Some(b')') {
                self.pos += 1;
            } else {
                self.unfiltered = true;
                return Summary::unbounded_unknown();
            }
        }
        Summary::union_branches(branches)
    }

    fn parse_sequence(&mut self, depth: usize, stop_at_paren: bool) -> Summary {
        let mut acc: Option<Summary> = None;
        let mut lit_run: Vec<u8> = Vec::new();

        let flush_lit = |lit_run: &mut Vec<u8>, acc: &mut Option<Summary>| {
            if !lit_run.is_empty() {
                let s = Summary::literal(std::mem::take(lit_run));
                *acc = Some(match acc.take() {
                    Some(prev) => prev.concat(s),
                    None => s,
                });
            }
        };

        while self.pos < self.bytes.len() && !self.unfiltered {
            let b = self.bytes[self.pos];
            if b == b'|' || (stop_at_paren && b == b')') {
                break;
            }
            if b == b'(' {
                flush_lit(&mut lit_run, &mut acc);
                let mut atom = self.parse_group(depth + 1);
                if self.unfiltered {
                    return Summary::unbounded_unknown();
                }
                if let Some((min, max)) = self.parse_quantifier() {
                    atom = atom.apply_quantifier(min, max);
                }
                acc = Some(match acc.take() {
                    Some(prev) => prev.concat(atom),
                    None => atom,
                });
                continue;
            }
            if b == b'[' {
                flush_lit(&mut lit_run, &mut acc);
                let mut atom = self.parse_char_class();
                if self.unfiltered {
                    return Summary::unbounded_unknown();
                }
                if let Some((min, max)) = self.parse_quantifier() {
                    atom = atom.apply_quantifier(min, max);
                }
                acc = Some(match acc.take() {
                    Some(prev) => prev.concat(atom),
                    None => atom,
                });
                continue;
            }
            if b == b'.' {
                flush_lit(&mut lit_run, &mut acc);
                self.pos += 1;
                let mut atom = Summary::any_single_char();
                if let Some((min, max)) = self.parse_quantifier() {
                    atom = atom.apply_quantifier(min, max);
                }
                acc = Some(match acc.take() {
                    Some(prev) => prev.concat(atom),
                    None => atom,
                });
                continue;
            }
            if b == b'^' || b == b'$' {
                flush_lit(&mut lit_run, &mut acc);
                self.pos += 1;
                let mut atom = Summary::empty();
                if let Some((min, max)) = self.parse_quantifier() {
                    atom = atom.apply_quantifier(min, max);
                }
                acc = Some(match acc.take() {
                    Some(prev) => prev.concat(atom),
                    None => atom,
                });
                continue;
            }
            if b == b'\\' {
                let saved = self.pos;
                if let Some(ch) = self.try_parse_escaped_ascii_literal() {
                    let folded = fold_byte(ch, self.ignore_case);
                    if self.has_quantifier_ahead() {
                        flush_lit(&mut lit_run, &mut acc);
                        let mut atom = Summary::literal(vec![folded]);
                        if let Some((min, max)) = self.parse_quantifier() {
                            atom = atom.apply_quantifier(min, max);
                        }
                        acc = Some(match acc.take() {
                            Some(prev) => prev.concat(atom),
                            None => atom,
                        });
                    } else {
                        lit_run.push(folded);
                    }
                    continue;
                }
                self.pos = saved;
                flush_lit(&mut lit_run, &mut acc);
                let mut atom = self.parse_escape_non_literal();
                if self.unfiltered {
                    return Summary::unbounded_unknown();
                }
                if let Some((min, max)) = self.parse_quantifier() {
                    atom = atom.apply_quantifier(min, max);
                }
                acc = Some(match acc.take() {
                    Some(prev) => prev.concat(atom),
                    None => atom,
                });
                continue;
            }
            if b == b')' && !stop_at_paren {
                self.unfiltered = true;
                return Summary::unbounded_unknown();
            }
            if b == b'*' || b == b'+' || b == b'?' {
                // Unexpected leading quantifier -> malformed regex; let stdlib raise re.error.
                self.unfiltered = true;
                return Summary::unbounded_unknown();
            }
            if b == b'{' {
                // Unattached `{` in Python `re` is a literal character unless it forms a valid quantifier.
                let folded = b'{';
                self.pos += 1;
                if self.has_quantifier_ahead() {
                    flush_lit(&mut lit_run, &mut acc);
                    let mut atom = Summary::literal(vec![folded]);
                    if let Some((min, max)) = self.parse_quantifier() {
                        atom = atom.apply_quantifier(min, max);
                    }
                    acc = Some(match acc.take() {
                        Some(prev) => prev.concat(atom),
                        None => atom,
                    });
                } else {
                    lit_run.push(folded);
                }
                continue;
            }
            if b >= 0x80 {
                // Non-ASCII UTF-8 character in pattern: advance whole scalar, treat as opaque 1-char wildcard.
                flush_lit(&mut lit_run, &mut acc);
                let step = utf8_char_len(b);
                if self.pos + step > self.bytes.len() {
                    self.unfiltered = true;
                    return Summary::unbounded_unknown();
                }
                self.pos += step;
                let mut atom = Summary::any_single_char();
                if let Some((min, max)) = self.parse_quantifier() {
                    atom = atom.apply_quantifier(min, max);
                }
                acc = Some(match acc.take() {
                    Some(prev) => prev.concat(atom),
                    None => atom,
                });
                continue;
            }
            // Ordinary ASCII literal
            self.pos += 1;
            let folded = fold_byte(b, self.ignore_case);
            if self.has_quantifier_ahead() {
                flush_lit(&mut lit_run, &mut acc);
                let mut atom = Summary::literal(vec![folded]);
                if let Some((min, max)) = self.parse_quantifier() {
                    atom = atom.apply_quantifier(min, max);
                }
                acc = Some(match acc.take() {
                    Some(prev) => prev.concat(atom),
                    None => atom,
                });
            } else {
                lit_run.push(folded);
            }
        }

        flush_lit(&mut lit_run, &mut acc);
        acc.unwrap_or_else(Summary::empty)
    }

    fn parse_group(&mut self, depth: usize) -> Summary {
        // Consumes opening '('
        self.pos += 1;
        if self.pos >= self.bytes.len() {
            self.unfiltered = true;
            return Summary::unbounded_unknown();
        }
        if self.bytes[self.pos] != b'?' {
            return self.parse_alternation(depth, true);
        }
        self.pos += 1;
        if self.pos >= self.bytes.len() {
            self.unfiltered = true;
            return Summary::unbounded_unknown();
        }
        match self.bytes[self.pos] {
            b':' | b'>' => {
                self.pos += 1;
                self.parse_alternation(depth, true)
            }
            b'#' => {
                // Comment group (?#...)
                self.pos += 1;
                while self.pos < self.bytes.len() && self.bytes[self.pos] != b')' {
                    self.pos += 1;
                }
                if self.pos < self.bytes.len() {
                    self.pos += 1;
                    Summary::empty()
                } else {
                    self.unfiltered = true;
                    Summary::unbounded_unknown()
                }
            }
            b'=' => {
                // Positive lookahead (?=...) -> zero-width
                self.pos += 1;
                let inner = self.parse_alternation(depth, true);
                if inner.impossible {
                    Summary::impossible()
                } else {
                    Summary::empty()
                }
            }
            b'!' => {
                // Negative lookahead (?!...) -> zero-width; (?!) is unconditionally impossible!
                self.pos += 1;
                if self.peek() == Some(b')') {
                    self.pos += 1;
                    return Summary::impossible();
                }
                let _ = self.parse_alternation(depth, true);
                Summary::empty()
            }
            b'<' => {
                self.pos += 1;
                if self.pos >= self.bytes.len() {
                    self.unfiltered = true;
                    return Summary::unbounded_unknown();
                }
                if self.bytes[self.pos] == b'=' || self.bytes[self.pos] == b'!' {
                    self.pos += 1;
                    let _ = self.parse_alternation(depth, true);
                    Summary::empty()
                } else {
                    self.unfiltered = true;
                    Summary::unbounded_unknown()
                }
            }
            b'P' => {
                self.pos += 1;
                if self.pos >= self.bytes.len() {
                    self.unfiltered = true;
                    return Summary::unbounded_unknown();
                }
                if self.bytes[self.pos] == b'<' {
                    // Named capturing group (?P<name>...)
                    self.pos += 1;
                    while self.pos < self.bytes.len() && self.bytes[self.pos] != b'>' {
                        self.pos += 1;
                    }
                    if self.pos >= self.bytes.len() {
                        self.unfiltered = true;
                        return Summary::unbounded_unknown();
                    }
                    self.pos += 1;
                    self.parse_alternation(depth, true)
                } else if self.bytes[self.pos] == b'=' {
                    // Named backreference (?P=name)
                    self.pos += 1;
                    while self.pos < self.bytes.len() && self.bytes[self.pos] != b')' {
                        self.pos += 1;
                    }
                    if self.pos >= self.bytes.len() {
                        self.unfiltered = true;
                        return Summary::unbounded_unknown();
                    }
                    self.pos += 1;
                    Summary::unbounded_unknown()
                } else {
                    self.unfiltered = true;
                    Summary::unbounded_unknown()
                }
            }
            b'(' => {
                // Conditional (?(id)yes|no)
                self.pos += 1;
                while self.pos < self.bytes.len() && self.bytes[self.pos] != b')' {
                    self.pos += 1;
                }
                if self.pos >= self.bytes.len() {
                    self.unfiltered = true;
                    return Summary::unbounded_unknown();
                }
                self.pos += 1;
                let yes = self.parse_sequence(depth, true);
                if self.unfiltered {
                    return Summary::unbounded_unknown();
                }
                if self.peek() == Some(b'|') {
                    self.pos += 1;
                    let no = self.parse_sequence(depth, true);
                    if self.peek() == Some(b')') {
                        self.pos += 1;
                    } else {
                        self.unfiltered = true;
                        return Summary::unbounded_unknown();
                    }
                    Summary::union_branches(vec![yes, no])
                } else if self.peek() == Some(b')') {
                    self.pos += 1;
                    Summary::union_branches(vec![yes, Summary::empty()])
                } else {
                    self.unfiltered = true;
                    Summary::unbounded_unknown()
                }
            }
            // Inline flags: (?aiLmsux) or (?aiLmsux-imsx:...)
            b'a' | b'i' | b'L' | b'm' | b's' | b'u' | b'x' | b'-' => {
                let mut neg = false;
                let mut enables_x = false;
                let mut enables_i = false;
                while self.pos < self.bytes.len() {
                    let fb = self.bytes[self.pos];
                    match fb {
                        b'-' => {
                            neg = true;
                            self.pos += 1;
                        }
                        b'x' => {
                            if !neg {
                                enables_x = true;
                            }
                            self.pos += 1;
                        }
                        b'i' => {
                            if !neg {
                                enables_i = true;
                            }
                            self.pos += 1;
                        }
                        b'a' | b'L' | b'm' | b's' | b'u' => {
                            self.pos += 1;
                        }
                        b')' => {
                            self.pos += 1;
                            if enables_x || (!self.ignore_case && enables_i) {
                                self.unfiltered = true;
                                return Summary::unbounded_unknown();
                            }
                            return Summary::empty();
                        }
                        b':' => {
                            self.pos += 1;
                            if enables_x || (!self.ignore_case && enables_i) {
                                self.unfiltered = true;
                                return Summary::unbounded_unknown();
                            }
                            return self.parse_alternation(depth, true);
                        }
                        _ => {
                            self.unfiltered = true;
                            return Summary::unbounded_unknown();
                        }
                    }
                }
                self.unfiltered = true;
                Summary::unbounded_unknown()
            }
            _ => {
                self.unfiltered = true;
                Summary::unbounded_unknown()
            }
        }
    }

    fn parse_char_class(&mut self) -> Summary {
        // Consumes opening '['
        self.pos += 1;
        if self.pos < self.bytes.len() && self.bytes[self.pos] == b'^' {
            self.pos += 1;
        }
        if self.pos < self.bytes.len() && self.bytes[self.pos] == b']' {
            self.pos += 1;
        }
        while self.pos < self.bytes.len() {
            let b = self.bytes[self.pos];
            if b == b'\\' {
                self.pos += 2;
                continue;
            }
            if b == b']' {
                self.pos += 1;
                return Summary::any_single_char();
            }
            self.pos += 1;
        }
        self.unfiltered = true;
        Summary::unbounded_unknown()
    }

    fn try_parse_escaped_ascii_literal(&mut self) -> Option<u8> {
        // self.bytes[self.pos] == b'\\'
        if self.pos + 1 >= self.bytes.len() {
            return None;
        }
        let next = self.bytes[self.pos + 1];
        if next >= 0x80 {
            return None;
        }
        let lit = match next {
            b'n' => b'\n',
            b'r' => b'\r',
            b't' => b'\t',
            b'f' => 0x0C,
            b'v' => 0x0B,
            b'a' => 0x07,
            b'0'..=b'9' => return None,
            // Character classes, assertions, and multi-char escapes
            b'd' | b'D' | b's' | b'S' | b'w' | b'W' | b'b' | b'B' | b'A' | b'Z' | b'x' | b'u'
            | b'U' | b'N' => return None,
            // Any other escaped ASCII byte (punctuation like \., \{, \}, \[, \], \', \", \ , etc.)
            _ => next,
        };
        self.pos += 2;
        Some(lit)
    }

    fn parse_escape_non_literal(&mut self) -> Summary {
        // self.bytes[self.pos] == b'\\'
        self.pos += 1;
        if self.pos >= self.bytes.len() {
            self.unfiltered = true;
            return Summary::unbounded_unknown();
        }
        let next = self.bytes[self.pos];
        match next {
            b'b' | b'B' | b'A' | b'Z' => {
                self.pos += 1;
                Summary::empty()
            }
            b'd' | b'D' | b's' | b'S' | b'w' | b'W' => {
                self.pos += 1;
                Summary::any_single_char()
            }
            b'x' => {
                self.pos += 3;
                if self.pos > self.bytes.len() {
                    self.unfiltered = true;
                    Summary::unbounded_unknown()
                } else {
                    Summary::any_single_char()
                }
            }
            b'u' => {
                self.pos += 5;
                if self.pos > self.bytes.len() {
                    self.unfiltered = true;
                    Summary::unbounded_unknown()
                } else {
                    Summary::any_single_char()
                }
            }
            b'U' => {
                self.pos += 9;
                if self.pos > self.bytes.len() {
                    self.unfiltered = true;
                    Summary::unbounded_unknown()
                } else {
                    Summary::any_single_char()
                }
            }
            b'N' => {
                self.pos += 1;
                if self.peek() != Some(b'{') {
                    self.unfiltered = true;
                    return Summary::unbounded_unknown();
                }
                while self.pos < self.bytes.len() && self.bytes[self.pos] != b'}' {
                    self.pos += 1;
                }
                if self.pos >= self.bytes.len() {
                    self.unfiltered = true;
                    return Summary::unbounded_unknown();
                }
                self.pos += 1;
                Summary::any_single_char()
            }
            b'1'..=b'9' => {
                // Backreference or octal escape: consume up to 3 digits, variable length conservatively.
                self.pos += 1;
                if self.pos < self.bytes.len() && self.bytes[self.pos].is_ascii_digit() {
                    self.pos += 1;
                }
                Summary::unbounded_unknown()
            }
            b'0' => {
                self.pos += 1;
                let mut count = 0;
                while count < 2
                    && self.pos < self.bytes.len()
                    && matches!(self.bytes[self.pos], b'0'..=b'7')
                {
                    self.pos += 1;
                    count += 1;
                }
                Summary::any_single_char()
            }
            _ => {
                let step = utf8_char_len(next);
                if self.pos + step > self.bytes.len() {
                    self.unfiltered = true;
                    return Summary::unbounded_unknown();
                }
                self.pos += step;
                Summary::any_single_char()
            }
        }
    }

    #[inline]
    fn has_quantifier_ahead(&self) -> bool {
        match self.peek() {
            Some(b'?') | Some(b'*') | Some(b'+') => true,
            Some(b'{') => self.peek_valid_brace_quantifier().is_some(),
            _ => false,
        }
    }

    fn peek_valid_brace_quantifier(&self) -> Option<(usize, Option<usize>, usize)> {
        let mut p = self.pos + 1;
        let len = self.bytes.len();
        let mut min_val: usize = 0;
        let mut has_min = false;
        while p < len && self.bytes[p].is_ascii_digit() {
            has_min = true;
            min_val = min_val
                .checked_mul(10)?
                .checked_add((self.bytes[p] - b'0') as usize)?;
            p += 1;
        }
        if p >= len {
            return None;
        }
        if self.bytes[p] == b'}' {
            if !has_min {
                return None;
            }
            return Some((min_val, Some(min_val), p + 1));
        }
        if self.bytes[p] == b',' {
            p += 1;
            let mut max_val: usize = 0;
            let mut has_max = false;
            while p < len && self.bytes[p].is_ascii_digit() {
                has_max = true;
                max_val = max_val
                    .checked_mul(10)?
                    .checked_add((self.bytes[p] - b'0') as usize)?;
                p += 1;
            }
            if p < len && self.bytes[p] == b'}' {
                if !has_min && !has_max {
                    return None;
                }
                let lo = if has_min { min_val } else { 0 };
                let hi = if has_max { Some(max_val) } else { None };
                return Some((lo, hi, p + 1));
            }
        }
        None
    }

    fn parse_quantifier(&mut self) -> Option<(usize, Option<usize>)> {
        let (min, max) = match self.peek()? {
            b'?' => {
                self.pos += 1;
                (0, Some(1))
            }
            b'*' => {
                self.pos += 1;
                (0, None)
            }
            b'+' => {
                self.pos += 1;
                (1, None)
            }
            b'{' => {
                let (lo, hi, end_pos) = self.peek_valid_brace_quantifier()?;
                if let Some(h) = hi
                    && h < lo
                {
                    self.unfiltered = true;
                    return None;
                }
                self.pos = end_pos;
                (lo, hi)
            }
            _ => return None,
        };
        // Consume optional lazy (`?`) or possessive (`+`) modifier.
        if matches!(self.peek(), Some(b'?') | Some(b'+')) {
            self.pos += 1;
        }
        Some((min, max))
    }
}

#[inline]
fn utf8_char_len(first_byte: u8) -> usize {
    if first_byte < 0x80 {
        1
    } else if first_byte & 0xE0 == 0xC0 {
        2
    } else if first_byte & 0xF0 == 0xE0 {
        3
    } else {
        4
    }
}

#[derive(Clone, Debug)]
struct PatternFilter {
    ignore_case: bool,
    unfiltered: bool,
    impossible: bool,
    min_len: usize,
    max_len: Option<usize>,
    prefix: Vec<u8>,
    suffix: Vec<u8>,
    prefix_alts: Vec<Vec<u8>>,
    suffix_alts: Vec<Vec<u8>>,
    required: Vec<Vec<u8>>,
}

impl PatternFilter {
    fn compile(pattern: &str, ignore_case: bool) -> Self {
        let mut parser = Parser::new(pattern, ignore_case);
        let summary = parser.parse_alternation(0, false);
        if parser.unfiltered || parser.pos != parser.bytes.len() {
            return Self {
                ignore_case,
                unfiltered: true,
                impossible: false,
                min_len: 0,
                max_len: None,
                prefix: Vec::new(),
                suffix: Vec::new(),
                prefix_alts: Vec::new(),
                suffix_alts: Vec::new(),
                required: Vec::new(),
            };
        }
        let mut prefix_alts = simplify_prefix_alts(summary.prefix_alts);
        let mut suffix_alts = simplify_suffix_alts(summary.suffix_alts);
        // Drop redundant prefix_alts if identical to `prefix`.
        if prefix_alts.len() == 1 && prefix_alts[0] == summary.prefix {
            prefix_alts.clear();
        }
        if suffix_alts.len() == 1 && suffix_alts[0] == summary.suffix {
            suffix_alts.clear();
        }
        // Drop required literals that are already guaranteed by `prefix` or `suffix`.
        let mut required = summary.required;
        required.retain(|r| {
            !(contains_bytes(&summary.prefix, r) || contains_bytes(&summary.suffix, r))
        });
        Self {
            ignore_case,
            unfiltered: false,
            impossible: summary.impossible,
            min_len: summary.min_len,
            max_len: summary.max_len,
            prefix: summary.prefix,
            suffix: summary.suffix,
            prefix_alts,
            suffix_alts,
            required,
        }
    }

    /// Return the exact complete set of allowed lowercased first bytes (if known and finite),
    /// or `None` if unconstrained/unfiltered.
    fn first_bytes(&self) -> Option<Vec<u8>> {
        if self.unfiltered || self.impossible {
            return None;
        }
        if !self.prefix_alts.is_empty() {
            let mut bs: Vec<u8> = self.prefix_alts.iter().map(|p| p[0]).collect();
            bs.sort_unstable();
            bs.dedup();
            return Some(bs);
        }
        if !self.prefix.is_empty() {
            return Some(vec![self.prefix[0]]);
        }
        None
    }

    /// Fast prefilter test against an ASCII byte slice (zero allocation).
    #[inline]
    fn may_match_ascii(&self, bytes: &[u8]) -> bool {
        if self.unfiltered {
            return true;
        }
        if self.impossible {
            return false;
        }
        let len = bytes.len();
        if len < self.min_len {
            return false;
        }
        if let Some(max) = self.max_len
            && len > max
        {
            return false;
        }
        if self.ignore_case {
            if !self.prefix.is_empty() && !starts_with_ascii_icase(bytes, &self.prefix) {
                return false;
            }
            if !self.prefix_alts.is_empty()
                && !self
                    .prefix_alts
                    .iter()
                    .any(|p| starts_with_ascii_icase(bytes, p))
            {
                return false;
            }
            if !self.suffix.is_empty() && !ends_with_ascii_icase(bytes, &self.suffix) {
                return false;
            }
            if !self.suffix_alts.is_empty()
                && !self
                    .suffix_alts
                    .iter()
                    .any(|s| ends_with_ascii_icase(bytes, s))
            {
                return false;
            }
            for req in &self.required {
                if !contains_ascii_icase(bytes, req) {
                    return false;
                }
            }
        } else {
            if !self.prefix.is_empty() && !bytes.starts_with(&self.prefix) {
                return false;
            }
            if !self.prefix_alts.is_empty()
                && !self.prefix_alts.iter().any(|p| bytes.starts_with(p))
            {
                return false;
            }
            if !self.suffix.is_empty() && !bytes.ends_with(&self.suffix) {
                return false;
            }
            if !self.suffix_alts.is_empty() && !self.suffix_alts.iter().any(|s| bytes.ends_with(s))
            {
                return false;
            }
            for req in &self.required {
                if !contains_bytes(bytes, req) {
                    return false;
                }
            }
        }
        true
    }

    /// Fast prefilter test against an already normalized 1-byte-per-code-point buffer.
    #[inline]
    fn may_match_normalized(&self, norm: &[u8]) -> bool {
        if self.unfiltered {
            return true;
        }
        if self.impossible {
            return false;
        }
        let len = norm.len();
        if len < self.min_len {
            return false;
        }
        if let Some(max) = self.max_len
            && len > max
        {
            return false;
        }
        if !self.prefix.is_empty() && !norm.starts_with(&self.prefix) {
            return false;
        }
        if !self.prefix_alts.is_empty() && !self.prefix_alts.iter().any(|p| norm.starts_with(p)) {
            return false;
        }
        if !self.suffix.is_empty() && !norm.ends_with(&self.suffix) {
            return false;
        }
        if !self.suffix_alts.is_empty() && !self.suffix_alts.iter().any(|s| norm.ends_with(s)) {
            return false;
        }
        for req in &self.required {
            if !contains_bytes(norm, req) {
                return false;
            }
        }
        true
    }

    /// Full sound prefilter test against any Rust `&str`.
    #[inline]
    fn may_match_str(&self, text: &str) -> bool {
        if self.unfiltered {
            return true;
        }
        if self.impossible {
            return false;
        }
        let raw = text.as_bytes();
        // Fast lower-bound length check (each UTF-8 char is >= 1 byte).
        if raw.len() < self.min_len {
            return false;
        }
        if text.is_ascii() {
            return self.may_match_ascii(raw);
        }
        if !self.ignore_case {
            // Case-sensitive: non-ASCII bytes never match any ASCII literal byte.
            let char_len = text.chars().count();
            if char_len < self.min_len {
                return false;
            }
            if let Some(max) = self.max_len
                && char_len > max
            {
                return false;
            }
            if !self.prefix.is_empty() && !raw.starts_with(&self.prefix) {
                return false;
            }
            if !self.prefix_alts.is_empty() && !self.prefix_alts.iter().any(|p| raw.starts_with(p))
            {
                return false;
            }
            if !self.suffix.is_empty() && !raw.ends_with(&self.suffix) {
                return false;
            }
            if !self.suffix_alts.is_empty() && !self.suffix_alts.iter().any(|s| raw.ends_with(s)) {
                return false;
            }
            for req in &self.required {
                if !contains_bytes(raw, req) {
                    return false;
                }
            }
            return true;
        }
        let mut buf = Vec::new();
        normalize_unicode_icase(text, &mut buf);
        self.may_match_normalized(&buf)
    }
}

/// Core batch candidate matcher (also usable in pure-Rust unit tests without Python).
pub(crate) struct CorePrefilterSet {
    entries: Vec<PatternFilter>,
    first_byte_buckets: Box<[Vec<usize>; 256]>,
    fallback_indices: Vec<usize>,
    empty_candidates: Vec<usize>,
}

impl CorePrefilterSet {
    pub(crate) fn new(patterns: &[String], ignore_case: bool) -> Self {
        let mut entries = Vec::with_capacity(patterns.len());
        let mut first_byte_buckets: Box<[Vec<usize>; 256]> =
            Box::new(std::array::from_fn(|_| Vec::new()));
        let mut fallback_indices = Vec::new();
        let mut empty_candidates = Vec::new();

        for (idx, pat) in patterns.iter().enumerate() {
            let filter = PatternFilter::compile(pat, ignore_case);
            if !filter.impossible {
                if filter.unfiltered || filter.min_len == 0 {
                    empty_candidates.push(idx);
                }
                if let Some(fbs) = filter.first_bytes() {
                    for fb in fbs {
                        first_byte_buckets[fb as usize].push(idx);
                    }
                } else {
                    fallback_indices.push(idx);
                }
            }
            entries.push(filter);
        }

        Self {
            entries,
            first_byte_buckets,
            fallback_indices,
            empty_candidates,
        }
    }

    #[cfg(feature = "python")]
    pub(crate) fn from_specs(specs: &[(String, bool)]) -> Self {
        let mut entries = Vec::with_capacity(specs.len());
        let mut first_byte_buckets: Box<[Vec<usize>; 256]> =
            Box::new(std::array::from_fn(|_| Vec::new()));
        let mut fallback_indices = Vec::new();
        let mut empty_candidates = Vec::new();

        for (idx, (pat, ignore_case)) in specs.iter().enumerate() {
            let filter = PatternFilter::compile(pat, *ignore_case);
            if !filter.impossible {
                if filter.unfiltered || filter.min_len == 0 {
                    empty_candidates.push(idx);
                }
                if !filter.ignore_case {
                    // For mixed-case sets, index both cases into the lowercased lookup bucket
                    // so `candidates` can always look up by folded first byte.
                    if let Some(fbs) = filter.first_bytes() {
                        let mut lowered: Vec<u8> =
                            fbs.into_iter().map(|b| b.to_ascii_lowercase()).collect();
                        lowered.sort_unstable();
                        lowered.dedup();
                        for fb in lowered {
                            first_byte_buckets[fb as usize].push(idx);
                        }
                    } else {
                        fallback_indices.push(idx);
                    }
                } else if let Some(fbs) = filter.first_bytes() {
                    for fb in fbs {
                        first_byte_buckets[fb as usize].push(idx);
                    }
                } else {
                    fallback_indices.push(idx);
                }
            }
            entries.push(filter);
        }

        Self {
            entries,
            first_byte_buckets,
            fallback_indices,
            empty_candidates,
        }
    }

    pub(crate) fn candidates(&self, text: &str) -> Vec<usize> {
        if text.is_empty() {
            return self.empty_candidates.clone();
        }
        let mut out = Vec::new();
        if text.is_ascii() {
            let raw = text.as_bytes();
            let mut stack_buf = [0u8; STACK_NORM_CAP];
            let mut heap_buf = Vec::new();
            let norm: &[u8] = if raw.len() <= STACK_NORM_CAP {
                for (dst, &src) in stack_buf[..raw.len()].iter_mut().zip(raw.iter()) {
                    *dst = src.to_ascii_lowercase();
                }
                &stack_buf[..raw.len()]
            } else {
                heap_buf.reserve(raw.len());
                for &src in raw {
                    heap_buf.push(src.to_ascii_lowercase());
                }
                &heap_buf
            };
            let first = norm[0] as usize;
            for &idx in &self.first_byte_buckets[first] {
                let entry = &self.entries[idx];
                let hit = if entry.ignore_case {
                    entry.may_match_normalized(norm)
                } else {
                    entry.may_match_ascii(raw)
                };
                if hit {
                    out.push(idx);
                }
            }
            for &idx in &self.fallback_indices {
                let entry = &self.entries[idx];
                let hit = if entry.ignore_case {
                    entry.may_match_normalized(norm)
                } else {
                    entry.may_match_ascii(raw)
                };
                if hit {
                    out.push(idx);
                }
            }
        } else {
            let mut norm = Vec::new();
            normalize_unicode_icase(text, &mut norm);
            let first = norm[0] as usize;
            for &idx in &self.first_byte_buckets[first] {
                let entry = &self.entries[idx];
                let hit = if entry.ignore_case {
                    entry.may_match_normalized(&norm)
                } else {
                    entry.may_match_str(text)
                };
                if hit {
                    out.push(idx);
                }
            }
            for &idx in &self.fallback_indices {
                let entry = &self.entries[idx];
                let hit = if entry.ignore_case {
                    entry.may_match_normalized(&norm)
                } else {
                    entry.may_match_str(text)
                };
                if hit {
                    out.push(idx);
                }
            }
        }
        if out.len() > 1 {
            out.sort_unstable();
        }
        out
    }
}

// ---------------------------------------------------------------------------
// Python bindings (`#[cfg(feature = "python")]`)
// ---------------------------------------------------------------------------

#[cfg(feature = "python")]
#[pyclass(module = "_quorune_rules_native", frozen)]
pub struct RegexPrefilter {
    inner: PatternFilter,
}

#[cfg(feature = "python")]
#[pymethods]
impl RegexPrefilter {
    #[new]
    #[pyo3(signature = (pattern, ignore_case = true))]
    fn new(pattern: &str, ignore_case: bool) -> Self {
        Self {
            inner: PatternFilter::compile(pattern, ignore_case),
        }
    }

    #[inline]
    fn may_match(&self, text: &str) -> bool {
        self.inner.may_match_str(text)
    }

    #[getter]
    fn unfiltered(&self) -> bool {
        self.inner.unfiltered
    }

    #[getter]
    fn is_impossible(&self) -> bool {
        self.inner.impossible
    }

    #[getter]
    fn min_len(&self) -> usize {
        self.inner.min_len
    }

    #[getter]
    fn max_len(&self) -> Option<usize> {
        self.inner.max_len
    }

    #[getter]
    fn prefix(&self) -> &[u8] {
        &self.inner.prefix
    }

    #[getter]
    fn suffix(&self) -> &[u8] {
        &self.inner.suffix
    }

    #[getter]
    fn required(&self) -> Vec<Vec<u8>> {
        self.inner.required.clone()
    }

    #[getter]
    fn prefix_alts(&self) -> Vec<Vec<u8>> {
        self.inner.prefix_alts.clone()
    }

    #[getter]
    fn suffix_alts(&self) -> Vec<Vec<u8>> {
        self.inner.suffix_alts.clone()
    }
}

#[cfg(feature = "python")]
#[pyclass(module = "_quorune_rules_native", frozen)]
pub struct RegexPrefilterSet {
    inner: CorePrefilterSet,
}

#[cfg(feature = "python")]
#[pymethods]
impl RegexPrefilterSet {
    #[new]
    #[pyo3(signature = (patterns, ignore_case = true))]
    fn new(patterns: Vec<String>, ignore_case: bool) -> Self {
        Self {
            inner: CorePrefilterSet::new(&patterns, ignore_case),
        }
    }

    #[staticmethod]
    fn from_specs(specs: Vec<(String, i32)>, ignorecase_flag_int: i32) -> Self {
        let converted: Vec<(String, bool)> = specs
            .into_iter()
            .map(|(pat, flags)| (pat, (flags & ignorecase_flag_int) != 0))
            .collect();
        Self {
            inner: CorePrefilterSet::from_specs(&converted),
        }
    }

    #[inline]
    fn candidates(&self, text: &str) -> Vec<usize> {
        self.inner.candidates(text)
    }

    fn __len__(&self) -> usize {
        self.inner.entries.len()
    }
}

/// Prefilter for a single-active-ref pattern plan (eliminates Python `string.lower()`
/// and prunes both absent-ref and present-ref non-matches in one Rust call).
///
/// `classify(text)` return codes:
/// - `0`: guaranteed non-match (return `None` immediately)
/// - `1`: no active ref name present in `text`, candidate for `pruned_fm(text)`
/// - `2`: active ref name present in `text`, run Case B / `full_fm(text)`
/// - `3`: special Unicode fold char (`\u0130`, `\u0131`, `\u017f`, `\u212a`) present;
///        run exact `full_fm(text)`
#[cfg(feature = "python")]
#[pyclass(module = "_quorune_rules_native", frozen)]
pub struct ActiveRefPrefilter {
    full_filter: PatternFilter,
    pruned_filter: PatternFilter,
    needles_lower: Vec<Vec<u8>>,
}

#[cfg(feature = "python")]
#[pymethods]
impl ActiveRefPrefilter {
    #[new]
    #[pyo3(signature = (full_pattern, pruned_pattern, needles, ignore_case = true))]
    fn new(
        full_pattern: &str,
        pruned_pattern: &str,
        needles: Vec<String>,
        ignore_case: bool,
    ) -> Self {
        let full_filter = PatternFilter::compile(full_pattern, ignore_case);
        let pruned_filter = PatternFilter::compile(pruned_pattern, ignore_case);
        let needles_lower = needles
            .into_iter()
            .map(|n| {
                n.bytes()
                    .map(|b| fold_byte(b, ignore_case))
                    .collect::<Vec<u8>>()
            })
            .collect();
        Self {
            full_filter,
            pruned_filter,
            needles_lower,
        }
    }

    #[inline]
    fn classify(&self, text: &str) -> u8 {
        if text.is_ascii() {
            let raw = text.as_bytes();
            if !self.full_filter.may_match_ascii(raw) {
                return 0;
            }
            let icase = self.full_filter.ignore_case;
            let present = if icase {
                self.needles_lower
                    .iter()
                    .any(|n| contains_ascii_icase(raw, n))
            } else {
                self.needles_lower.iter().any(|n| contains_bytes(raw, n))
            };
            if present {
                return 2;
            }
            if !self.pruned_filter.may_match_ascii(raw) {
                return 0;
            }
            return 1;
        }
        if self.full_filter.ignore_case && has_special_unicode_fold(text) {
            return 3;
        }
        if !self.full_filter.may_match_str(text) {
            return 0;
        }
        if self.full_filter.ignore_case {
            let mut norm = Vec::new();
            normalize_unicode_icase(text, &mut norm);
            let present = self.needles_lower.iter().any(|n| contains_bytes(&norm, n));
            if present {
                return 2;
            }
            if !self.pruned_filter.may_match_normalized(&norm) {
                return 0;
            }
            1
        } else {
            let raw = text.as_bytes();
            let present = self.needles_lower.iter().any(|n| contains_bytes(raw, n));
            if present {
                return 2;
            }
            if !self.pruned_filter.may_match_str(text) {
                return 0;
            }
            1
        }
    }
}

// ---------------------------------------------------------------------------
// Direct C-level fastcall dispatcher for `regex_working_set.fullmatch`
// ---------------------------------------------------------------------------

#[cfg(feature = "python")]
static ACTIVE_SCOPE_DEPTH: AtomicUsize = AtomicUsize::new(0);
#[cfg(feature = "python")]
static NEXT_SCOPE_ID: AtomicU64 = AtomicU64::new(1);
#[cfg(feature = "python")]
static NEXT_SCOPE_GEN: AtomicU64 = AtomicU64::new(1);

#[cfg(feature = "python")]
struct PrefilterRuntime {
    stdlib_re_dict: Py<PyDict>,
    factory: Py<PyAny>,
    factory_code: Py<PyAny>,
    entrypoint: Py<PyAny>,
    entrypoint_code: Py<PyAny>,
    ignorecase_flag: Py<PyAny>,
    ignorecase_int: i64,
    active_scope_cv: Py<PyAny>,
    get_fm_i: Py<PyAny>,
    get_fm_0: Py<PyAny>,
    fullmatch_slow: Py<PyAny>,
    key_compile: Py<PyAny>,
    key_priv_compile: Py<PyAny>,
    key_code: Py<PyAny>,
    key_scope_id: Py<PyAny>,
    key_scope_gen: Py<PyAny>,
}

// Safety: stored Python references are only accessed while holding the GIL.
#[cfg(feature = "python")]
unsafe impl Send for PrefilterRuntime {}
#[cfg(feature = "python")]
unsafe impl Sync for PrefilterRuntime {}

#[cfg(feature = "python")]
static RUNTIME: OnceLock<PrefilterRuntime> = OnceLock::new();

#[cfg(feature = "python")]
struct CachedEntry {
    key: Py<PyAny>,
    fm: Py<PyAny>,
    filter: PatternFilter,
    has_noncap_group: bool,
    verified_clean_scope_id: u64,
    verified_clean_gen: u64,
}

#[cfg(feature = "python")]
struct TwoGenCache {
    cur: Vec<CachedEntry>,
    cur_by_ptr: FxHashMap<usize, usize>,
    cur_by_text: FxHashMap<String, usize>,
    prev: Vec<CachedEntry>,
    prev_by_ptr: FxHashMap<usize, usize>,
    prev_by_text: FxHashMap<String, usize>,
}

#[cfg(feature = "python")]
impl TwoGenCache {
    fn new() -> Self {
        Self {
            cur: Vec::new(),
            cur_by_ptr: FxHashMap::default(),
            cur_by_text: FxHashMap::default(),
            prev: Vec::new(),
            prev_by_ptr: FxHashMap::default(),
            prev_by_text: FxHashMap::default(),
        }
    }

    fn clear(&mut self) {
        self.cur.clear();
        self.cur_by_ptr.clear();
        self.cur_by_text.clear();
        self.prev.clear();
        self.prev_by_ptr.clear();
        self.prev_by_text.clear();
    }

    #[inline]
    fn get_mut(&mut self, ptr: usize, text: &str) -> Option<&mut CachedEntry> {
        if let Some(&idx) = self.cur_by_ptr.get(&ptr) {
            return Some(&mut self.cur[idx]);
        }
        if let Some(&idx) = self.cur_by_text.get(text) {
            return Some(&mut self.cur[idx]);
        }
        if let Some(&idx) = self.prev_by_ptr.get(&ptr) {
            return Some(&mut self.prev[idx]);
        }
        if let Some(&idx) = self.prev_by_text.get(text) {
            return Some(&mut self.prev[idx]);
        }
        None
    }

    fn insert(&mut self, py: Python<'_>, key: Py<PyAny>, text: String, entry: CachedEntry) {
        let ptr = key.as_ptr() as usize;
        if self.cur_by_ptr.contains_key(&ptr) || self.cur_by_text.contains_key(&text) {
            return;
        }
        if self.cur.len() >= FAST_GEN_LIMIT {
            std::mem::swap(&mut self.cur, &mut self.prev);
            std::mem::swap(&mut self.cur_by_ptr, &mut self.prev_by_ptr);
            std::mem::swap(&mut self.cur_by_text, &mut self.prev_by_text);
            self.cur.clear();
            self.cur_by_ptr.clear();
            self.cur_by_text.clear();
        }
        let idx = self.cur.len();
        self.cur_by_ptr.insert(ptr, idx);
        self.cur_by_text.insert(text, idx);
        let _ = py;
        self.cur.push(entry);
    }
}

#[cfg(feature = "python")]
struct CachePair {
    i: TwoGenCache,
    z: TwoGenCache,
}

#[cfg(feature = "python")]
static CACHES: OnceLock<Mutex<CachePair>> = OnceLock::new();

#[cfg(feature = "python")]
#[inline]
fn caches() -> &'static Mutex<CachePair> {
    CACHES.get_or_init(|| {
        Mutex::new(CachePair {
            i: TwoGenCache::new(),
            z: TwoGenCache::new(),
        })
    })
}

#[cfg(feature = "python")]
#[inline]
unsafe fn py_str_utf8<'a>(obj: *mut ffi::PyObject) -> Option<&'a str> {
    unsafe {
        if ffi::Py_TYPE(obj) != &raw mut ffi::PyUnicode_Type {
            return None;
        }
        let mut size: ffi::Py_ssize_t = 0;
        let ptr = ffi::PyUnicode_AsUTF8AndSize(obj, &mut size);
        if ptr.is_null() || size < 0 {
            return None;
        }
        let bytes = std::slice::from_raw_parts(ptr.cast::<u8>(), size as usize);
        std::str::from_utf8(bytes).ok()
    }
}

#[cfg(feature = "python")]
#[inline]
unsafe fn guards_intact(rt: &PrefilterRuntime) -> bool {
    unsafe {
        let dict_ptr = rt.stdlib_re_dict.as_ptr();
        let cur_compile = ffi::PyDict_GetItem(dict_ptr, rt.key_compile.as_ptr());
        if cur_compile != rt.factory.as_ptr() {
            return false;
        }
        let cur_entry = ffi::PyDict_GetItem(dict_ptr, rt.key_priv_compile.as_ptr());
        if cur_entry != rt.entrypoint.as_ptr() {
            return false;
        }
        let f_code = ffi::PyObject_GetAttr(rt.factory.as_ptr(), rt.key_code.as_ptr());
        if f_code.is_null() {
            ffi::PyErr_Clear();
            return false;
        }
        let f_ok = f_code == rt.factory_code.as_ptr();
        ffi::Py_DECREF(f_code);
        if !f_ok {
            return false;
        }
        let e_code = ffi::PyObject_GetAttr(rt.entrypoint.as_ptr(), rt.key_code.as_ptr());
        if e_code.is_null() {
            ffi::PyErr_Clear();
            return false;
        }
        let e_ok = e_code == rt.entrypoint_code.as_ptr();
        ffi::Py_DECREF(e_code);
        e_ok
    }
}

/// Read `(scope_id, scope_gen)` from `_ACTIVE_SCOPE` ContextVar in C.
/// Returns `Some((0, 0))` if no scope is active in the current context,
/// `Some((id, gen))` if a scope is active, or `None` on unexpected error.
#[cfg(feature = "python")]
#[inline]
unsafe fn read_active_scope_tag(rt: &PrefilterRuntime) -> Option<(u64, u64)> {
    unsafe {
        let mut scope_ptr: *mut ffi::PyObject = std::ptr::null_mut();
        let rc = ffi::PyContextVar_Get(rt.active_scope_cv.as_ptr(), ffi::Py_None(), &mut scope_ptr);
        if rc != 0 || scope_ptr.is_null() {
            ffi::PyErr_Clear();
            return None;
        }
        if scope_ptr == ffi::Py_None() {
            ffi::Py_DECREF(scope_ptr);
            return Some((0, 0));
        }
        let id_obj = ffi::PyObject_GetAttr(scope_ptr, rt.key_scope_id.as_ptr());
        if id_obj.is_null() {
            ffi::PyErr_Clear();
            ffi::Py_DECREF(scope_ptr);
            return None;
        }
        let gen_obj = ffi::PyObject_GetAttr(scope_ptr, rt.key_scope_gen.as_ptr());
        ffi::Py_DECREF(scope_ptr);
        if gen_obj.is_null() {
            ffi::PyErr_Clear();
            ffi::Py_DECREF(id_obj);
            return None;
        }
        let scope_id = ffi::PyLong_AsUnsignedLongLong(id_obj);
        let id_err = !ffi::PyErr_Occurred().is_null();
        if id_err {
            ffi::PyErr_Clear();
        }
        let scope_gen = ffi::PyLong_AsUnsignedLongLong(gen_obj);
        let gen_err = !ffi::PyErr_Occurred().is_null();
        if gen_err {
            ffi::PyErr_Clear();
        }
        ffi::Py_DECREF(id_obj);
        ffi::Py_DECREF(gen_obj);
        if id_err || gen_err {
            return None;
        }
        Some((scope_id, scope_gen))
    }
}

#[cfg(feature = "python")]
#[inline]
unsafe fn call_slow(
    rt: &PrefilterRuntime,
    args: *const *mut ffi::PyObject,
    nargs: ffi::Py_ssize_t,
    kwnames: *mut ffi::PyObject,
) -> *mut ffi::PyObject {
    unsafe { ffi::PyObject_Vectorcall(rt.fullmatch_slow.as_ptr(), args, nargs as usize, kwnames) }
}

#[cfg(feature = "python")]
unsafe extern "C" fn regex_fullmatch_fastcall(
    _self: *mut ffi::PyObject,
    args: *const *mut ffi::PyObject,
    nargs: ffi::Py_ssize_t,
    kwnames: *mut ffi::PyObject,
) -> *mut ffi::PyObject {
    unsafe {
        let Some(rt) = RUNTIME.get() else {
            ffi::PyErr_SetString(
                ffi::PyExc_RuntimeError,
                c"regex prefilter runtime not initialized".as_ptr(),
            );
            return std::ptr::null_mut();
        };

        // Fast path: positional only (2 or 3 args) and exact str inputs.
        if !kwnames.is_null() || (nargs != 2 && nargs != 3) {
            return call_slow(rt, args, nargs, kwnames);
        }
        if !guards_intact(rt) {
            return call_slow(rt, args, nargs, kwnames);
        }

        let pat_obj = *args;
        let str_obj = *args.add(1);
        let Some(pat_str) = py_str_utf8(pat_obj) else {
            return call_slow(rt, args, nargs, kwnames);
        };
        let Some(text_str) = py_str_utf8(str_obj) else {
            return call_slow(rt, args, nargs, kwnames);
        };

        let ignore_case = if nargs == 2 {
            false
        } else {
            let flags_obj = *args.add(2);
            if flags_obj == rt.ignorecase_flag.as_ptr() {
                true
            } else if ffi::Py_TYPE(flags_obj) == &raw mut ffi::PyLong_Type {
                let mut overflow: std::ffi::c_int = 0;
                let v = ffi::PyLong_AsLongAndOverflow(flags_obj, &mut overflow);
                if overflow != 0 || (v == -1 && !ffi::PyErr_Occurred().is_null()) {
                    ffi::PyErr_Clear();
                    return call_slow(rt, args, nargs, kwnames);
                }
                if v == 0 {
                    false
                } else if (v as i64) == rt.ignorecase_int {
                    true
                } else {
                    return call_slow(rt, args, nargs, kwnames);
                }
            } else {
                return call_slow(rt, args, nargs, kwnames);
            }
        };

        let scope_active = ACTIVE_SCOPE_DEPTH.load(Ordering::Relaxed) > 0;
        let pat_ptr = pat_obj as usize;

        // Check Rust cache first (never hold lock across Python calls).
        enum Lookup {
            Reject,
            Call(Py<PyAny>),
            NeedScopeCheck,
            Miss,
        }

        let lookup = {
            let mut guard = caches().lock().unwrap_or_else(|e| e.into_inner());
            let cache = if ignore_case {
                &mut guard.i
            } else {
                &mut guard.z
            };
            if let Some(entry) = cache.get_mut(pat_ptr, pat_str) {
                if scope_active && entry.has_noncap_group {
                    Lookup::NeedScopeCheck
                } else if !entry.filter.may_match_str(text_str) {
                    Lookup::Reject
                } else {
                    let py = Python::assume_attached();
                    Lookup::Call(entry.fm.clone_ref(py))
                }
            } else {
                Lookup::Miss
            }
        };

        let lookup = match lookup {
            Lookup::NeedScopeCheck => {
                // Fast C ContextVar lookup: if no scope in this context or entry
                // is verified clean for `(scope_id, scope_gen)`, stay in Rust!
                let Some((scope_id, scope_gen)) = read_active_scope_tag(rt) else {
                    return call_slow(rt, args, nargs, kwnames);
                };
                let mut guard = caches().lock().unwrap_or_else(|e| e.into_inner());
                let cache = if ignore_case {
                    &mut guard.i
                } else {
                    &mut guard.z
                };
                if let Some(entry) = cache.get_mut(pat_ptr, pat_str) {
                    if scope_id == 0
                        || (entry.verified_clean_scope_id == scope_id
                            && entry.verified_clean_gen == scope_gen)
                    {
                        if !entry.filter.may_match_str(text_str) {
                            Lookup::Reject
                        } else {
                            let py = Python::assume_attached();
                            Lookup::Call(entry.fm.clone_ref(py))
                        }
                    } else {
                        Lookup::NeedScopeCheck
                    }
                } else {
                    Lookup::Miss
                }
            }
            other => other,
        };

        match lookup {
            Lookup::Reject => {
                let none = ffi::Py_None();
                ffi::Py_INCREF(none);
                none
            }
            Lookup::Call(fm) => ffi::PyObject_CallOneArg(fm.as_ptr(), str_obj),
            Lookup::NeedScopeCheck => call_slow(rt, args, nargs, kwnames),
            Lookup::Miss => {
                if scope_active && pat_str.contains("(?:") {
                    return call_slow(rt, args, nargs, kwnames);
                }
                let getter = if ignore_case {
                    rt.get_fm_i.as_ptr()
                } else {
                    rt.get_fm_0.as_ptr()
                };
                let fm_ptr = ffi::PyObject_CallOneArg(getter, pat_obj);
                if fm_ptr.is_null() {
                    return std::ptr::null_mut();
                }
                let py = Python::assume_attached();
                let filter = PatternFilter::compile(pat_str, ignore_case);
                let hit = filter.may_match_str(text_str);
                let has_noncap_group = pat_str.contains("(?:");
                let key_py = Py::<PyAny>::from_borrowed_ptr(py, pat_obj);
                let fm_py = Py::<PyAny>::from_owned_ptr(py, fm_ptr);
                let fm_for_call = if hit { Some(fm_py.clone_ref(py)) } else { None };
                let entry = CachedEntry {
                    key: key_py.clone_ref(py),
                    fm: fm_py,
                    filter,
                    has_noncap_group,
                    verified_clean_scope_id: 0,
                    verified_clean_gen: 0,
                };
                {
                    let mut guard = caches().lock().unwrap_or_else(|e| e.into_inner());
                    let cache = if ignore_case {
                        &mut guard.i
                    } else {
                        &mut guard.z
                    };
                    cache.insert(py, key_py, pat_str.to_owned(), entry);
                }
                match fm_for_call {
                    Some(fm) => ffi::PyObject_CallOneArg(fm.as_ptr(), str_obj),
                    None => {
                        let none = ffi::Py_None();
                        ffi::Py_INCREF(none);
                        none
                    }
                }
            }
        }
    }
}

#[cfg(feature = "python")]
#[repr(transparent)]
struct SyncMethodDef(ffi::PyMethodDef);

#[cfg(feature = "python")]
unsafe impl Sync for SyncMethodDef {}

#[cfg(feature = "python")]
static FULLMATCH_METHOD_DEF: SyncMethodDef = SyncMethodDef(ffi::PyMethodDef {
    ml_name: c"regex_fullmatch".as_ptr(),
    ml_meth: ffi::PyMethodDefPointer {
        PyCFunctionFastWithKeywords: regex_fullmatch_fastcall,
    },
    ml_flags: ffi::METH_FASTCALL | ffi::METH_KEYWORDS,
    ml_doc: c"Fast prefiltered fullmatch dispatcher with exact stdlib parity.".as_ptr(),
});

#[cfg(feature = "python")]
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn init_regex_prefilter(
    py: Python<'_>,
    stdlib_re: &Bound<'_, PyModule>,
    factory: &Bound<'_, PyAny>,
    factory_code: &Bound<'_, PyAny>,
    entrypoint: &Bound<'_, PyAny>,
    entrypoint_code: &Bound<'_, PyAny>,
    ignorecase_flag: &Bound<'_, PyAny>,
    ignorecase_int: i64,
    active_scope_cv: &Bound<'_, PyAny>,
    get_fm_i: &Bound<'_, PyAny>,
    get_fm_0: &Bound<'_, PyAny>,
    fullmatch_slow: &Bound<'_, PyAny>,
) -> PyResult<()> {
    let rt = PrefilterRuntime {
        stdlib_re_dict: stdlib_re.dict().unbind(),
        factory: factory.clone().unbind(),
        factory_code: factory_code.clone().unbind(),
        entrypoint: entrypoint.clone().unbind(),
        entrypoint_code: entrypoint_code.clone().unbind(),
        ignorecase_flag: ignorecase_flag.clone().unbind(),
        ignorecase_int,
        active_scope_cv: active_scope_cv.clone().unbind(),
        get_fm_i: get_fm_i.clone().unbind(),
        get_fm_0: get_fm_0.clone().unbind(),
        fullmatch_slow: fullmatch_slow.clone().unbind(),
        key_compile: pyo3::intern!(py, "compile").clone().into_any().unbind(),
        key_priv_compile: pyo3::intern!(py, "_compile").clone().into_any().unbind(),
        key_code: pyo3::intern!(py, "__code__").clone().into_any().unbind(),
        key_scope_id: pyo3::intern!(py, "scope_id").clone().into_any().unbind(),
        key_scope_gen: pyo3::intern!(py, "scope_gen").clone().into_any().unbind(),
    };
    let _ = RUNTIME.set(rt);
    let _ = caches();
    Ok(())
}

#[cfg(feature = "python")]
#[pyfunction]
fn regex_prefilter_scope_enter() -> u64 {
    ACTIVE_SCOPE_DEPTH.fetch_add(1, Ordering::Relaxed);
    NEXT_SCOPE_ID.fetch_add(1, Ordering::Relaxed)
}

#[cfg(feature = "python")]
#[pyfunction]
fn regex_prefilter_scope_exit() {
    let _ = ACTIVE_SCOPE_DEPTH.fetch_update(Ordering::Relaxed, Ordering::Relaxed, |v| {
        Some(v.saturating_sub(1))
    });
}

#[cfg(feature = "python")]
#[pyfunction]
fn regex_prefilter_next_gen() -> u64 {
    NEXT_SCOPE_GEN.fetch_add(1, Ordering::Relaxed)
}

#[cfg(feature = "python")]
#[pyfunction]
fn regex_prefilter_mark_clean(
    py: Python<'_>,
    pattern: &Bound<'_, PyAny>,
    fm: &Bound<'_, PyAny>,
    ignore_case: bool,
    scope_id: u64,
    scope_gen: u64,
) {
    let ptr = pattern.as_ptr() as usize;
    let Ok(pat_str) = pattern.extract::<&str>() else {
        return;
    };
    {
        let mut guard = caches().lock().unwrap_or_else(|e| e.into_inner());
        let cache = if ignore_case {
            &mut guard.i
        } else {
            &mut guard.z
        };
        if let Some(entry) = cache.get_mut(ptr, pat_str) {
            entry.verified_clean_scope_id = scope_id;
            entry.verified_clean_gen = scope_gen;
            return;
        }
    }
    let filter = PatternFilter::compile(pat_str, ignore_case);
    let has_noncap_group = pat_str.contains("(?:");
    let key_py = pattern.clone().unbind();
    let entry = CachedEntry {
        key: key_py.clone_ref(py),
        fm: fm.clone().unbind(),
        filter,
        has_noncap_group,
        verified_clean_scope_id: scope_id,
        verified_clean_gen: scope_gen,
    };
    let mut guard = caches().lock().unwrap_or_else(|e| e.into_inner());
    let cache = if ignore_case {
        &mut guard.i
    } else {
        &mut guard.z
    };
    cache.insert(py, key_py, pat_str.to_owned(), entry);
}

#[cfg(feature = "python")]
#[pyfunction]
fn regex_prefilter_purge() {
    let mut guard = caches().lock().unwrap_or_else(|e| e.into_inner());
    guard.i.clear();
    guard.z.clear();
}

#[cfg(feature = "python")]
#[pyfunction]
fn regex_prefilter_active_scope_depth() -> usize {
    ACTIVE_SCOPE_DEPTH.load(Ordering::Relaxed)
}

#[cfg(feature = "python")]
#[pyfunction]
fn regex_prefilter_clean_match(
    py: Python<'_>,
    pattern: &Bound<'_, PyAny>,
    string: &Bound<'_, PyAny>,
    ignore_case: bool,
    scope_id: u64,
    scope_gen: u64,
) -> PyResult<Option<Py<PyAny>>> {
    let ptr = pattern.as_ptr() as usize;
    let Some(pat_str) = (unsafe { py_str_utf8(pattern.as_ptr()) }) else {
        return Ok(None);
    };
    let Some(text_str) = (unsafe { py_str_utf8(string.as_ptr()) }) else {
        return Ok(None);
    };
    enum Hit {
        NotClean,
        Reject,
        Call(Py<PyAny>),
    }
    let hit = {
        let mut guard = caches().lock().unwrap_or_else(|e| e.into_inner());
        let cache = if ignore_case {
            &mut guard.i
        } else {
            &mut guard.z
        };
        match cache.get_mut(ptr, pat_str) {
            Some(entry)
                if entry.verified_clean_scope_id == scope_id
                    && entry.verified_clean_gen == scope_gen =>
            {
                if !entry.filter.may_match_str(text_str) {
                    Hit::Reject
                } else {
                    Hit::Call(entry.fm.clone_ref(py))
                }
            }
            _ => Hit::NotClean,
        }
    };
    match hit {
        Hit::NotClean => Ok(None),
        Hit::Reject => Ok(Some(py.None())),
        Hit::Call(fm) => {
            let res = fm.call1(py, (string,))?;
            Ok(Some(res))
        }
    }
}

#[cfg(feature = "python")]
pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("REGEX_PREFILTER_ABI", 1)?;
    module.add_class::<RegexPrefilter>()?;
    module.add_class::<RegexPrefilterSet>()?;
    module.add_class::<ActiveRefPrefilter>()?;
    module.add_function(wrap_pyfunction!(init_regex_prefilter, module)?)?;
    module.add_function(wrap_pyfunction!(regex_prefilter_scope_enter, module)?)?;
    module.add_function(wrap_pyfunction!(regex_prefilter_scope_exit, module)?)?;
    module.add_function(wrap_pyfunction!(regex_prefilter_next_gen, module)?)?;
    module.add_function(wrap_pyfunction!(regex_prefilter_mark_clean, module)?)?;
    module.add_function(wrap_pyfunction!(regex_prefilter_clean_match, module)?)?;
    module.add_function(wrap_pyfunction!(regex_prefilter_purge, module)?)?;
    module.add_function(wrap_pyfunction!(
        regex_prefilter_active_scope_depth,
        module
    )?)?;
    let func_ptr = unsafe {
        ffi::PyCFunction_NewEx(
            &raw const FULLMATCH_METHOD_DEF.0 as *mut ffi::PyMethodDef,
            std::ptr::null_mut(),
            module.name()?.as_ptr(),
        )
    };
    if func_ptr.is_null() {
        return Err(PyErr::fetch(module.py()));
    }
    let func = unsafe { Bound::from_owned_ptr(module.py(), func_ptr) };
    module.setattr("regex_fullmatch", func)?;
    Ok(())
}

// ---------------------------------------------------------------------------
// Pure-Rust unit tests (runnable with `rustc --test` with zero dependencies)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn literal_prefix_suffix_required_and_lengths() {
        let f = PatternFilter::compile(
            r"Whenever (?:this creature|it) enters, draw (?P<n>\d+) cards?\.",
            true,
        );
        assert!(!f.unfiltered);
        assert!(!f.impossible);
        assert_eq!(f.prefix, b"whenever ");
        assert_eq!(f.suffix, b".");
        assert!(f.required.iter().any(|r| r == b" enters, draw "));
        assert!(f.required.iter().any(|r| r == b" card"));
        assert!(f.may_match_str("Whenever this creature enters, draw 2 cards."));
        assert!(f.may_match_str("whenever it enters, draw 1 card."));
        assert!(!f.may_match_str("When this creature enters, draw 2 cards."));
        assert!(!f.may_match_str("Whenever this creature dies, draw 2 cards."));
        assert!(!f.may_match_str("Whenever this creature enters, draw 2 cards!"));
    }

    #[test]
    fn unicode_special_folds_never_false_negative() {
        let f = PatternFilter::compile(r"silk", true);
        assert!(f.may_match_str("silk"));
        assert!(f.may_match_str("SILK"));
        assert!(f.may_match_str("\u{017F}ilk")); // long s
        assert!(f.may_match_str("s\u{0130}l\u{212A}")); // dotted I + Kelvin sign
        assert!(f.may_match_str("s\u{0131}lk")); // dotless i
        assert!(!f.may_match_str("milk"));
        assert!(!f.may_match_str("silks"));
        assert!(!f.may_match_str("s\u{2014}lk"));
    }

    #[test]
    fn dead_fail_alternative_and_impossible_pattern() {
        let f = PatternFilter::compile(r"(?:(?!)|this creature) deals \d+ damage\.", true);
        assert!(!f.impossible);
        assert_eq!(f.prefix, b"this creature deals ");
        assert!(f.may_match_str("This creature deals 3 damage."));
        assert!(!f.may_match_str("Other creature deals 3 damage."));

        let imp = PatternFilter::compile(r"Target (?!)\.", true);
        assert!(imp.impossible);
        assert!(!imp.may_match_str("Target ."));
    }

    #[test]
    fn leading_alternation_prefix_alts() {
        let f = PatternFilter::compile(r"(?:If|As|During) .+?\.", true);
        assert!(!f.unfiltered);
        assert!(f.prefix.is_empty());
        assert_eq!(
            f.prefix_alts,
            vec![b"as".to_vec(), b"if".to_vec(), b"during".to_vec()]
        );
        assert!(f.may_match_str("If you do, draw."));
        assert!(f.may_match_str("During your turn."));
        assert!(!f.may_match_str("Whenever you attack."));
    }

    #[test]
    fn batch_prefilter_set_indexes_first_byte() {
        let pats = vec![
            r"Whenever .+ deals \d+ damage\.".to_string(),
            r"At the beginning of .+ draw a card\.".to_string(),
            r"Target creature gets \+\d+/\+\d+\.".to_string(),
            r"(?:If|As) .+ enters\.".to_string(),
            r".*flying".to_string(),
        ];
        let set = CorePrefilterSet::new(&pats, true);
        assert_eq!(
            set.candidates("Whenever this creature deals 3 damage."),
            vec![0]
        );
        assert_eq!(set.candidates("It has flying"), vec![4]);
        assert_eq!(set.candidates("As it enters."), vec![3]);
        assert_eq!(set.candidates("Draw a card."), Vec::<usize>::new());
        assert_eq!(set.candidates("\u{017F}omething flying"), vec![4]);
    }

    #[test]
    fn inline_flag_safety() {
        let f_icase = PatternFilter::compile(r"(?i)alpha", false);
        assert!(f_icase.unfiltered);
        assert!(f_icase.may_match_str("ALPHA"));

        let f_verbose = PatternFilter::compile(r"(?x) a l p h a", true);
        assert!(f_verbose.unfiltered);
        assert!(f_verbose.may_match_str("alpha"));

        let f_scoped_neg_i = PatternFilter::compile(r"(?-i:Alpha)", true);
        assert!(!f_scoped_neg_i.unfiltered);
        assert!(f_scoped_neg_i.may_match_str("Alpha"));
        assert!(f_scoped_neg_i.may_match_str("alpha")); // sound over-approx
    }

    #[test]
    fn brace_quantifier_and_literal_brace() {
        let f_mana = PatternFilter::compile(r"\{[WUBRG]\}: Add \{C\}\.", true);
        assert!(!f_mana.unfiltered);
        assert_eq!(f_mana.prefix, b"{");
        assert_eq!(f_mana.suffix, b"}: add {c}.");
        assert!(f_mana.may_match_str("{W}: Add {C}."));
        assert!(!f_mana.may_match_str("{W}: Draw a card."));

        let f_rep = PatternFilter::compile(r"a{2,4}b", true);
        assert_eq!(f_rep.min_len, 3);
        assert_eq!(f_rep.max_len, Some(5));
        assert!(f_rep.may_match_str("aab"));
        assert!(f_rep.may_match_str("aaaab"));
        assert!(!f_rep.may_match_str("ab"));
        assert!(!f_rep.may_match_str("aaaaab"));
    }

    #[test]
    fn literal_brace_without_quantifier_syntax() {
        let f = PatternFilter::compile(r"{foo}", false);
        assert!(!f.unfiltered);
        assert_eq!(f.prefix, b"{foo}");
        assert!(f.may_match_str("{foo}"));
        assert!(!f.may_match_str("foo"));
    }

    #[test]
    fn active_ref_classify_soundness() {
        // Test the exact same logic used by ActiveRefPrefilter::classify.
        let full = PatternFilter::compile(
            r"(?:Ant-Man, Scott Lang|Ant-Man|this creature) deals \d+ damage\.",
            true,
        );
        let pruned = PatternFilter::compile(r"(?:this creature) deals \d+ damage\.", true);
        let needles: Vec<Vec<u8>> = vec![b"ant-man, scott lang".to_vec(), b"ant-man".to_vec()];
        let classify = |text: &str| -> u8 {
            let raw = text.as_bytes();
            if text.is_ascii() {
                if !full.may_match_ascii(raw) {
                    return 0;
                }
                if needles.iter().any(|n| contains_ascii_icase(raw, n)) {
                    return 2;
                }
                if !pruned.may_match_ascii(raw) {
                    return 0;
                }
                1
            } else {
                if has_special_unicode_fold(text) {
                    return 3;
                }
                if !full.may_match_str(text) {
                    return 0;
                }
                let mut norm = Vec::new();
                normalize_unicode_icase(text, &mut norm);
                if needles.iter().any(|n| contains_bytes(&norm, n)) {
                    return 2;
                }
                if !pruned.may_match_normalized(&norm) {
                    return 0;
                }
                1
            }
        };
        assert_eq!(classify("Draw a card."), 0);
        assert_eq!(classify("this creature deals 3 damage."), 1);
        assert_eq!(classify("Ant-Man deals 3 damage."), 2);
        assert_eq!(classify("Other creature deals 3 damage."), 0);
        assert_eq!(classify("Ant-Man attacks\u{017F}"), 3);
        assert_eq!(classify("this creature deals 3 damage\u{2014}now."), 0);
    }

    #[test]
    fn conditional_and_backref_stay_sound() {
        let f_cond = PatternFilter::compile(r"(a)?(?(1)b|c)", false);
        assert!(!f_cond.unfiltered);
        assert!(f_cond.may_match_str("ab"));
        assert!(f_cond.may_match_str("c"));
        assert!(!f_cond.may_match_str("abc"));

        let f_back = PatternFilter::compile(r"(?P<x>[a-z]+) (?P=x)", false);
        assert!(!f_back.unfiltered);
        assert!(f_back.may_match_str("foo foo"));
        assert_eq!(f_back.max_len, None);
    }
}
