"""Compiler-local immutable patterns; ordinary regex APIs keep stdlib ownership."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
import re as _stdlib_re
from re import (
    I, IGNORECASE, M, Match, Pattern, escape, findall, finditer, match, search,
    split, sub, subn,
)

from ..native_rules import native as _native

_ActiveRefPrefilter = _native.ActiveRefPrefilter
_RegexPrefilter = _native.RegexPrefilter
_RegexPrefilterSet = _native.RegexPrefilterSet
_prefilter_init = _native.init_regex_prefilter
_prefilter_scope_enter = _native.regex_prefilter_scope_enter
_prefilter_scope_exit = _native.regex_prefilter_scope_exit
_prefilter_next_gen = _native.regex_prefilter_next_gen
_prefilter_mark_clean = _native.regex_prefilter_mark_clean
_prefilter_purge = _native.regex_prefilter_purge
_native_fullmatch = _native.regex_fullmatch

_UNCACHED_FLAGS = int(_stdlib_re.DEBUG | _stdlib_re.TEMPLATE)
_FACTORY = _stdlib_re.compile
_FACTORY_CODE = getattr(_FACTORY, '__code__', None)
_ENTRYPOINT = _stdlib_re._compile
_ENTRYPOINT_CODE = getattr(_ENTRYPOINT, '__code__', None)
_VERBOSE_FLAG = int(_stdlib_re.VERBOSE)
_IGNORECASE_FLAG = _stdlib_re.IGNORECASE
_IGNORECASE_INT = int(_IGNORECASE_FLAG)
_REGEX_FLAG = _stdlib_re.RegexFlag
_HAS_PLAIN_CODES = _FACTORY_CODE is not None and _ENTRYPOINT_CODE is not None
_FAST_GEN_LIMIT = 2048
_FAST_PAT_0: dict[str, Pattern] = {}
_FAST_PAT_0_PREV: dict[str, Pattern] = {}
_FAST_PAT_I: dict[str, Pattern] = {}
_FAST_PAT_I_PREV: dict[str, Pattern] = {}
_FAST_FM_0: dict[str, object] = {}
_FAST_FM_0_PREV: dict[str, object] = {}
_FAST_FM_I: dict[str, object] = {}
_FAST_FM_I_PREV: dict[str, object] = {}
_RAW_SAFE_CACHE: dict[tuple[str, str], bool] = {}
_RAW_SAFE_CACHE_PREV: dict[tuple[str, str], bool] = {}
_ACTIVE_SOURCE_REFS: ContextVar[dict[str, tuple[tuple[str, ...], tuple[str, ...]]] | None] = ContextVar(
    "_ACTIVE_SOURCE_REFS", default=None,
)
_ACTIVE_RAW_REFS: ContextVar[dict[str, tuple[str, ...]] | None] = ContextVar(
    "_ACTIVE_RAW_REFS", default=None,
)
_ACTIVE_SCOPE: ContextVar["_SourceRefScope | None"] = ContextVar(
    "_ACTIVE_SCOPE", default=None,
)
_SENTINEL_FULL = "\ue000"
_SENTINEL_SHORT = "\ue001"
_SENTINEL_PLACEHOLDERS = (
    f"(?:{_SENTINEL_FULL})",
    f"(?:{_SENTINEL_FULL}|{_SENTINEL_SHORT})",
)
_SENTINEL_TUPLES = (
    (_SENTINEL_FULL,),
    (_SENTINEL_FULL, _SENTINEL_SHORT),
)


class _SourceRefScope:
    """Per-compile-unit source-reference state and pattern lookup caches."""

    __slots__ = (
        "scope_id",
        "scope_gen",
        "active",
        "raw_active",
        "active_items",
        "raw_items",
        "no_ref_fm_i",
        "no_ref_pats",
        "active_plan",
    )

    def __init__(self, active: dict, raw_active: dict, scope_id: int = 0):
        self.scope_id = scope_id
        self.scope_gen = _prefilter_next_gen()
        self.active = active
        self.raw_active = raw_active
        self.active_items: tuple = ()
        self.raw_items: tuple = tuple(raw_active.items())
        self.no_ref_fm_i: dict = {}
        self.no_ref_pats: set = set()
        self.active_plan: dict = {}

    def invalidate(self) -> None:
        self.scope_gen = _prefilter_next_gen()
        self.active_items = tuple(self.active.items())
        self.raw_items = tuple(self.raw_active.items())
        self.no_ref_fm_i.clear()
        self.no_ref_pats.clear()
        self.active_plan.clear()


_DEAD_FAIL_ALTS = ("(?!)", "(?:(?!))")


_DEAD_FAIL_ALT_CACHE: dict[str, str] = {}
_DEAD_FAIL_ALT_CACHE_PREV: dict[str, str] = {}


def _simplify_dead_fail_alts(pattern: str) -> str:
    """Drop unconditionally-failing `(?!)` / `(?:(?!))` branches from alternations.

    Transforms `(?:(?!)|X)` -> `(?:X)`, `(?:X|(?!))` -> `(?:X)`, `(?:a|(?!)|b)` -> `(?:a|b)`,
    etc., while preserving capturing groups, conditionals `(?(id)yes|no)`, character classes,
    escapes, comments, and quantified assertions (e.g. `(?!) ?` / `(?!)?`).
    """
    global _DEAD_FAIL_ALT_CACHE, _DEAD_FAIL_ALT_CACHE_PREV
    if "(?!)" not in pattern:
        return pattern
    cached = _DEAD_FAIL_ALT_CACHE.get(pattern)
    if cached is not None:
        return cached
    cached = _DEAD_FAIL_ALT_CACHE_PREV.get(pattern)
    if cached is not None:
        if len(_DEAD_FAIL_ALT_CACHE) >= _FAST_GEN_LIMIT:
            _DEAD_FAIL_ALT_CACHE_PREV = _DEAD_FAIL_ALT_CACHE
            _DEAD_FAIL_ALT_CACHE = {}
        _DEAD_FAIL_ALT_CACHE[pattern] = cached
        return cached

    n = len(pattern)

    def _parse_group(pos: int, is_conditional: bool) -> tuple[str, int]:
        branches: list[str] = []
        buf: list[str] = []
        while pos < n:
            ch = pattern[pos]
            if ch == "\\":
                buf.append(pattern[pos:pos + 2])
                pos += 2
                continue
            if ch == "[":
                start = pos
                pos += 1
                if pos < n and pattern[pos] == "^":
                    pos += 1
                if pos < n and pattern[pos] == "]":
                    pos += 1
                while pos < n:
                    c = pattern[pos]
                    if c == "\\":
                        pos += 2
                        continue
                    if c == "]":
                        pos += 1
                        break
                    pos += 1
                buf.append(pattern[start:pos])
                continue
            if ch == "(":
                if pattern.startswith("(?#", pos):
                    end = pattern.find(")", pos + 3)
                    if end < 0:
                        buf.append(pattern[pos:])
                        pos = n
                    else:
                        buf.append(pattern[pos:end + 1])
                        pos = end + 1
                    continue
                header, body_start, child_cond = _parse_group_header(pos)
                if header is None:
                    buf.append(ch)
                    pos += 1
                    continue
                inner, next_pos = _parse_group(body_start, child_cond)
                if next_pos < n and pattern[next_pos] == ")":
                    buf.append(header + inner + ")")
                    pos = next_pos + 1
                else:
                    buf.append(header + inner)
                    pos = next_pos
                continue
            if ch == ")":
                break
            if ch == "|":
                branches.append("".join(buf))
                buf.clear()
                pos += 1
                continue
            buf.append(ch)
            pos += 1
        branches.append("".join(buf))
        if not is_conditional and len(branches) > 1:
            live = [b for b in branches if b not in _DEAD_FAIL_ALTS]
            if live:
                branches = live
            else:
                branches = [branches[0]]
        return "|".join(branches), pos

    def _parse_group_header(pos: int) -> tuple[str | None, int, bool]:
        if pos + 1 >= n:
            return "(", pos + 1, False
        if pattern[pos + 1] != "?":
            return "(", pos + 1, False
        if pos + 2 >= n:
            return None, pos, False
        nxt = pattern[pos + 2]
        if nxt in (":", "=", "!", ">"):
            return pattern[pos:pos + 3], pos + 3, False
        if nxt == "<":
            if pos + 3 < n and pattern[pos + 3] in ("=", "!"):
                return pattern[pos:pos + 4], pos + 4, False
            return None, pos, False
        if nxt == "P":
            if pos + 3 < n and pattern[pos + 3] == "<":
                gt = pattern.find(">", pos + 4)
                if gt >= 0:
                    return pattern[pos:gt + 1], gt + 1, False
            return None, pos, False
        if nxt == "(":
            cp = pattern.find(")", pos + 3)
            if cp >= 0:
                return pattern[pos:cp + 1], cp + 1, True
            return None, pos, False
        # Inline flags `(?aiLmsux-imsx:...)` or standalone `(?aiLmsux)`
        j = pos + 2
        while j < n and pattern[j] in "aiLmsux-":
            j += 1
        if j < n and pattern[j] == ":":
            return pattern[pos:j + 1], j + 1, False
        if j < n and pattern[j] == ")":
            # Standalone flag group has no body; emit whole token as empty-header group
            return pattern[pos:j], j, False
        return None, pos, False

    simplified, end_pos = _parse_group(0, False)
    result = simplified + pattern[end_pos:] if end_pos < n else simplified
    if len(_DEAD_FAIL_ALT_CACHE) >= _FAST_GEN_LIMIT:
        _DEAD_FAIL_ALT_CACHE_PREV = _DEAD_FAIL_ALT_CACHE
        _DEAD_FAIL_ALT_CACHE = {}
    _DEAD_FAIL_ALT_CACHE[pattern] = result
    return result


def _is_safe_raw_sub_cached(pattern: str, needle: str) -> bool:
    global _RAW_SAFE_CACHE, _RAW_SAFE_CACHE_PREV
    key = (pattern, needle)
    cached = _RAW_SAFE_CACHE.get(key)
    if cached is not None:
        return cached
    cached = _RAW_SAFE_CACHE_PREV.get(key)
    if cached is not None:
        if len(_RAW_SAFE_CACHE) >= _FAST_GEN_LIMIT:
            _RAW_SAFE_CACHE_PREV = _RAW_SAFE_CACHE
            _RAW_SAFE_CACHE = {}
        _RAW_SAFE_CACHE[key] = cached
        return cached
    result = _is_safe_raw_sub(pattern, needle)
    if len(_RAW_SAFE_CACHE) >= _FAST_GEN_LIMIT:
        _RAW_SAFE_CACHE_PREV = _RAW_SAFE_CACHE
        _RAW_SAFE_CACHE = {}
    _RAW_SAFE_CACHE[key] = result
    return result


def _get_fm_i(pattern: str):
    global _FAST_FM_I, _FAST_FM_I_PREV
    fm = _FAST_FM_I.get(pattern)
    if fm is not None:
        return fm
    fm = _FAST_FM_I_PREV.get(pattern)
    if fm is not None:
        if len(_FAST_FM_I) >= _FAST_GEN_LIMIT:
            _FAST_FM_I_PREV = _FAST_FM_I
            _FAST_FM_I = {}
        _FAST_FM_I[pattern] = fm
        return fm
    fm = _compiled(str, pattern, _IGNORECASE_INT).fullmatch
    if len(_FAST_FM_I) >= _FAST_GEN_LIMIT:
        _FAST_FM_I_PREV = _FAST_FM_I
        _FAST_FM_I = {}
    _FAST_FM_I[pattern] = fm
    return fm


def _get_fm_0(pattern: str):
    global _FAST_FM_0, _FAST_FM_0_PREV
    fm = _FAST_FM_0.get(pattern)
    if fm is not None:
        return fm
    fm = _FAST_FM_0_PREV.get(pattern)
    if fm is not None:
        if len(_FAST_FM_0) >= _FAST_GEN_LIMIT:
            _FAST_FM_0_PREV = _FAST_FM_0
            _FAST_FM_0 = {}
        _FAST_FM_0[pattern] = fm
        return fm
    fm = _compiled(str, pattern, 0).fullmatch
    if len(_FAST_FM_0) >= _FAST_GEN_LIMIT:
        _FAST_FM_0_PREV = _FAST_FM_0
        _FAST_FM_0 = {}
    _FAST_FM_0[pattern] = fm
    return fm


def _get_pat_i(pattern: str):
    global _FAST_PAT_I, _FAST_PAT_I_PREV
    compiled = _FAST_PAT_I.get(pattern)
    if compiled is not None:
        return compiled
    compiled = _FAST_PAT_I_PREV.get(pattern)
    if compiled is not None:
        if len(_FAST_PAT_I) >= _FAST_GEN_LIMIT:
            _FAST_PAT_I_PREV = _FAST_PAT_I
            _FAST_PAT_I = {}
        _FAST_PAT_I[pattern] = compiled
        return compiled
    compiled = _compiled(str, pattern, _IGNORECASE_INT)
    if len(_FAST_PAT_I) >= _FAST_GEN_LIMIT:
        _FAST_PAT_I_PREV = _FAST_PAT_I
        _FAST_PAT_I = {}
    _FAST_PAT_I[pattern] = compiled
    return compiled


def _get_pat_0(pattern: str):
    global _FAST_PAT_0, _FAST_PAT_0_PREV
    compiled = _FAST_PAT_0.get(pattern)
    if compiled is not None:
        return compiled
    compiled = _FAST_PAT_0_PREV.get(pattern)
    if compiled is not None:
        if len(_FAST_PAT_0) >= _FAST_GEN_LIMIT:
            _FAST_PAT_0_PREV = _FAST_PAT_0
            _FAST_PAT_0 = {}
        _FAST_PAT_0[pattern] = compiled
        return compiled
    compiled = _compiled(str, pattern, 0)
    if len(_FAST_PAT_0) >= _FAST_GEN_LIMIT:
        _FAST_PAT_0_PREV = _FAST_PAT_0
        _FAST_PAT_0 = {}
    _FAST_PAT_0[pattern] = compiled
    return compiled


def _record_raw_ref(raw_active: dict[str, tuple[str, ...]], raw: str) -> bool:
    if type(raw) is not str or len(raw) < 4 or not raw.isascii():
        return False
    cleaned = " ".join(raw.split())
    if len(cleaned) >= 4:
        key = escape(cleaned)
        if key not in raw_active:
            raw_active[key] = (cleaned.lower(),)
            if len(raw_active) > 1:
                ordered = sorted(raw_active.items(), key=lambda kv: len(kv[0]), reverse=True)
                raw_active.clear()
                raw_active.update(ordered)
            return True
    return False


def _is_safe_raw_sub(pattern: str, needle: str) -> bool:
    """Return True iff every literal needle occurrence sits outside [], escapes, group headers, and quantifiers."""
    in_class = False
    meta_end: str | None = None
    i = 0
    n = len(pattern)
    m = len(needle)
    while i < n:
        if meta_end is not None:
            if pattern.startswith(needle, i):
                return False
            if pattern[i] == meta_end:
                meta_end = None
            i += 1
            continue
        if pattern.startswith(needle, i):
            if in_class:
                return False
            # Reject if preceded by an odd number of backslashes or followed by a quantifier.
            bs = 0
            j = i - 1
            while j >= 0 and pattern[j] == "\\":
                bs += 1
                j -= 1
            if bs & 1:
                return False
            if i + m < n and pattern[i + m] in "?*+{":
                return False
            i += m
            continue
        ch = pattern[i]
        if ch == "\\":
            i += 2
            continue
        if not in_class and ch == "(":
            if pattern.startswith("(?P<", i):
                meta_end = ">"
                i += 4
                continue
            if pattern.startswith("(?P=", i):
                meta_end = ")"
                i += 4
                continue
            if pattern.startswith("(?(", i) or pattern.startswith("(?#", i):
                meta_end = ")"
                i += 3
                continue
        if ch == "[" and not in_class:
            in_class = True
            i += 1
            if i < n and pattern[i] == "^":
                i += 1
            if i < n and pattern[i] == "]":
                i += 1
            continue
        if ch == "]" and in_class:
            in_class = False
        i += 1
    return True


@contextmanager
def source_reference_cache_scope(source_names: tuple[str, ...] = ()):
    """Collect ASCII SourceReferenceSpec and raw self-name patterns for one compile unit."""
    active: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {}
    raw_active: dict[str, tuple[str, ...]] = {}
    for raw in source_names:
        _record_raw_ref(raw_active, raw)
    scope_id = _prefilter_scope_enter()
    try:
        scope = _SourceRefScope(active, raw_active, scope_id)
        token = _ACTIVE_SOURCE_REFS.set(active)
        raw_token = _ACTIVE_RAW_REFS.set(raw_active)
        scope_token = _ACTIVE_SCOPE.set(scope)
        try:
            yield
        finally:
            _ACTIVE_SCOPE.reset(scope_token)
            _ACTIVE_RAW_REFS.reset(raw_token)
            _ACTIVE_SOURCE_REFS.reset(token)
    finally:
        _prefilter_scope_exit()


def register_source_reference_pattern(
    pattern: str, display_names: tuple[str, ...],
) -> None:
    """Record one closed ASCII source-reference alternation for regex reuse."""
    scope = _ACTIVE_SCOPE.get()
    if scope is not None:
        active = scope.active
        if pattern in active:
            return
        if not display_names or any(not name or not name.isascii() for name in display_names):
            return
        ordered = tuple(sorted(display_names, key=len, reverse=True))
        lowered = tuple(name.lower() for name in ordered)
        active[pattern] = (ordered, lowered)
        raw_active = scope.raw_active
        for name in ordered:
            _record_raw_ref(raw_active, name)
        scope.invalidate()
        return
    active = _ACTIVE_SOURCE_REFS.get()
    if active is None or pattern in active:
        return
    if not display_names or any(not name or not name.isascii() for name in display_names):
        return
    ordered = tuple(sorted(display_names, key=len, reverse=True))
    lowered = tuple(name.lower() for name in ordered)
    active[pattern] = (ordered, lowered)
    raw_active = _ACTIVE_RAW_REFS.get()
    if raw_active is not None:
        for name in ordered:
            _record_raw_ref(raw_active, name)


class _RestoringMatch:
    """Restore original text and character spans after placeholder matching."""

    __slots__ = ("_match", "_norm_string", "_orig_string", "_pos_map", "_replacements")

    def __init__(self, raw_match, orig_string, norm_string, pos_map, replacements):
        self._match = raw_match
        self._orig_string = orig_string
        self._norm_string = norm_string
        self._pos_map = pos_map
        self._replacements = replacements

    @property
    def re(self):
        return self._match.re

    @property
    def string(self):
        return self._orig_string

    @property
    def lastindex(self):
        return self._match.lastindex

    @property
    def lastgroup(self):
        return self._match.lastgroup

    @property
    def pos(self):
        return self._pos_map[self._match.pos]

    @property
    def endpos(self):
        return self._pos_map[self._match.endpos]

    def start(self, group=0):
        idx = self._match.start(group)
        return -1 if idx < 0 else self._pos_map[idx]

    def end(self, group=0):
        idx = self._match.end(group)
        return -1 if idx < 0 else self._pos_map[idx]

    def span(self, group=0):
        s, e = self._match.span(group)
        return (-1, -1) if s < 0 else (self._pos_map[s], self._pos_map[e])

    def group(self, *args):
        if not args:
            return self._orig_string[self.start(0):self.end(0)]
        if len(args) == 1:
            g = args[0]
            s, e = self._match.span(g)
            return None if s < 0 else self._orig_string[self._pos_map[s]:self._pos_map[e]]
        return tuple(self.group(g) for g in args)

    def groups(self, default=None):
        result = []
        for idx in range(1, self._match.re.groups + 1):
            s, e = self._match.span(idx)
            result.append(default if s < 0 else self._orig_string[self._pos_map[s]:self._pos_map[e]])
        return tuple(result)

    def groupdict(self, default=None):
        return {
            name: (default if (span := self._match.span(idx))[0] < 0
                   else self._orig_string[self._pos_map[span[0]]:self._pos_map[span[1]]])
            for name, idx in self._match.re.groupindex.items()
        }

    def __getitem__(self, group):
        return self.group(group)

    def expand(self, template):
        return self._match.expand(template)

    def __bool__(self):
        return True


def _normalize_placeholder_string(
    string: str,
    ordered: tuple[str, ...],
    flags: int,
    lowered: tuple[str, ...] | None = None,
    raw_pat=None,
):
    """Replace literal occurrences of ordered display names with fixed sentinels."""
    # Longest-first literal alternation; case-insensitive if flags requests it.
    n_ord = len(ordered)
    sentinels = _SENTINEL_TUPLES[n_ord - 1] if n_ord <= 2 else (_SENTINEL_FULL, _SENTINEL_SHORT)[:n_ord]
    if raw_pat is None:
        name_pat = "|".join(escape(name) for name in ordered)
        raw_pat = _compiled(str, f"(?:{name_pat})", flags & _IGNORECASE_INT)
    if lowered is None:
        lowered = tuple(name.lower() for name in ordered)
    parts: list[str] = []
    pos_map: list[int] = []
    replacements: list[tuple[str, str]] = []
    cursor = 0
    matched_any = False
    for m in raw_pat.finditer(string):
        ms, me = m.span()
        if ms > cursor:
            parts.append(string[cursor:ms])
            pos_map.extend(range(cursor, ms))
        text = m.group(0)
        matched_any = True
        low = text.lower()
        if n_ord == 1:
            sentinel = sentinels[0]
        elif low == lowered[0]:
            sentinel = sentinels[0]
        elif n_ord == 2 and low == lowered[1]:
            sentinel = sentinels[1]
        else:
            sentinel = sentinels[0]
            for idx, name_low in enumerate(lowered):
                if low == name_low:
                    sentinel = sentinels[idx]
                    break
        parts.append(sentinel)
        pos_map.append(ms)
        replacements.append((sentinel, text))
        cursor = me
    if not matched_any:
        return None
    if cursor < len(string):
        parts.append(string[cursor:])
        pos_map.extend(range(cursor, len(string)))
    pos_map.append(len(string))
    return "".join(parts), pos_map, replacements, sentinels


def _char_classes_safe_for_case_b(pattern: str, lowered: tuple[str, ...]) -> bool:
    """Return True iff every [...] class in pattern behaves identically on sentinels and ordered names.

    Conservative rules (falls back to exact stdlib on any complex syntax):
    - Reject escapes (\\), unclosed classes, or character ranges (-) inside classes.
    - For a positive class [chars]: no char in chars (lowercased) may appear in any lowered name
      (and no sentinel may appear in chars). Then the class matches neither name chars nor sentinels.
    - For a negated class [^chars]: no char in chars (lowercased) may appear in any lowered name
      (and no sentinel may appear in chars). Then the class matches every name char and both sentinels.
    """
    n = len(pattern)
    i = 0
    while i < n:
        ch = pattern[i]
        if ch == "\\":
            i += 2
            continue
        if ch != "[":
            i += 1
            continue
        j = i + 1
        if j < n and pattern[j] == "^":
            j += 1
        if j >= n:
            return False
        close = pattern.find("]", j + 1 if pattern[j] == "]" else j)
        if close < 0:
            return False
        body = pattern[j:close]
        if "\\" in body or "-" in body or "[" in body:
            return False
        if _SENTINEL_FULL in body or _SENTINEL_SHORT in body:
            return False
        body_low = body.lower()
        for name_low in lowered:
            for c in body_low:
                if c in name_low:
                    return False
        i = close + 1
    return True


def _build_case_b_info(pruned: str, needle: str, ordered: tuple[str, ...], lowered: tuple[str, ...]):
    """Precompute static Case B eligibility and normalization metadata for IGNORECASE fullmatch."""
    n_ord = len(ordered)
    if (n_ord > 2
            or _SENTINEL_FULL in pruned or _SENTINEL_SHORT in pruned
            or "(?i" in pruned or "(?a" in pruned or "(?u" in pruned
            or "(?L" in pruned or "(?s" in pruned or "(?m" in pruned
            or r"\b" in pruned or r"\B" in pruned or r"\w" in pruned
            or r"\W" in pruned or r"\d" in pruned or r"\D" in pruned):
        return None
    if "[" in pruned and not _char_classes_safe_for_case_b(pruned, lowered):
        return None
    remainder_low = pruned.replace(needle, "").lower()
    if lowered[0] in remainder_low or (n_ord == 2 and lowered[1] in remainder_low):
        return None
    name_pat = "|".join(escape(name) for name in ordered)
    raw_pat = _get_pat_i(f"(?:{name_pat})")
    norm_pattern = pruned.replace(needle, _SENTINEL_PLACEHOLDERS[n_ord - 1])
    norm_fm = _get_fm_i(norm_pattern)
    return (ordered, lowered, raw_pat, norm_fm)


def _match_with_source_refs_scoped(pattern: str, string, scope: _SourceRefScope):
    """Fast-path IGNORECASE fullmatch using per-scope cached ref metadata."""
    active_items = scope.active_items
    raw_items = scope.raw_items
    if (not active_items and not raw_items) or type(string) is not str:
        if not active_items and not raw_items:
            fm = _get_fm_i(pattern)
            scope.no_ref_fm_i[pattern] = fm
            _prefilter_mark_clean(pattern, fm, True, scope.scope_id, scope.scope_gen)
            return fm(string)
        return _get_fm_i(pattern)(string)

    is_ascii = string.isascii()
    if not is_ascii and ("\u017f" in string or "\u212a" in string or "\u0130" in string or "\u0131" in string):
        return _get_fm_i(pattern)(string)
    if "(?x" in pattern:
        fm = _get_fm_i(pattern)
        scope.no_ref_fm_i[pattern] = fm
        _prefilter_mark_clean(pattern, fm, True, scope.scope_id, scope.scope_gen)
        return fm(string)

    matched_active = None
    second_active = None
    for needle, val in active_items:
        if needle in pattern:
            if matched_active is None:
                matched_active = (needle, val)
            else:
                second_active = (needle, val)
                break

    if matched_active is not None:
        if second_active is None:
            needle, (ordered, lowered) = matched_active
            pruned = _simplify_dead_fail_alts(pattern.replace(needle, "(?!)"))
            pruned_fm = _get_fm_i(pruned)
            active_pf = _ActiveRefPrefilter(pattern, pruned, list(lowered), True)
            plan = [active_pf, pruned_fm, pruned, needle, ordered, lowered, None, False]
            scope.active_plan[pattern] = plan
            verdict = active_pf.classify(string)
            if verdict == 0:
                return None
            if verdict == 1:
                return pruned_fm(string)
            if verdict == 3:
                return _get_fm_i(pattern)(string)
            if is_ascii or (_SENTINEL_FULL not in string and _SENTINEL_SHORT not in string):
                case_b = _build_case_b_info(pattern, needle, ordered, lowered)
                plan[6] = case_b
                plan[7] = True
                if case_b is not None:
                    b_ord, b_low, raw_pat, norm_fm = case_b
                    norm = _normalize_placeholder_string(string, b_ord, _IGNORECASE_INT, b_low, raw_pat)
                    if norm is not None:
                        norm_string, pos_map, replacements, _ = norm
                        raw_match = norm_fm(norm_string)
                        if raw_match is None:
                            return None
                        return _RestoringMatch(raw_match, string, norm_string, pos_map, replacements)
            return _get_fm_i(pattern)(string)

        # Multiple active refs matched in pattern (rare)
        s_low = string.lower()
        pruned = pattern
        for needle, (ordered, lowered) in active_items:
            if needle not in pruned:
                continue
            if not any(name in s_low for name in lowered):
                pruned = pruned.replace(needle, "(?!)")
        pruned = _simplify_dead_fail_alts(pruned)
        return _get_fm_i(pruned)(string)

    # No active ref matched: check raw_items
    matched_raw = False
    pruned = pattern
    s_low = None
    for needle, lowered in raw_items:
        if needle not in pruned:
            continue
        matched_raw = True
        if s_low is None:
            s_low = string.lower()
        if not any(name in s_low for name in lowered) and _is_safe_raw_sub_cached(pruned, needle):
            pruned = pruned.replace(needle, "(?:(?!))")
    if not matched_raw:
        fm = _get_fm_i(pattern)
        scope.no_ref_fm_i[pattern] = fm
        _prefilter_mark_clean(pattern, fm, True, scope.scope_id, scope.scope_gen)
        return fm(string)
    pruned = _simplify_dead_fail_alts(pruned)
    return _get_fm_i(pruned)(string)


def _match_with_source_refs(pattern: str, string: str, flags: int, method: str = "fullmatch", active=None, raw_active=None):
    """Reuse compiled patterns by pruning absent self-refs or normalizing them."""
    if active is None:
        active = _ACTIVE_SOURCE_REFS.get()
    if raw_active is None:
        raw_active = _ACTIVE_RAW_REFS.get()
    if flags is _IGNORECASE_FLAG:
        flag_val = _IGNORECASE_INT
    elif type(flags) is int:
        flag_val = flags
    else:
        flag_val = flags._value_ if type(flags) is _REGEX_FLAG else (
            flags.value if isinstance(flags, _REGEX_FLAG) else flags
        )
    if ((not active and not raw_active) or "(?:" not in pattern or type(string) is not str
            or (not string.isascii() and ("\u017f" in string or "\u212a" in string or "\u0130" in string or "\u0131" in string))
            or "(?x" in pattern or (type(flag_val) is int and flag_val & _VERBOSE_FLAG)):
        compiled = _compile_stock(pattern, flag_val)
        return compiled.fullmatch(string) if method == "fullmatch" else getattr(compiled, method)(string)

    s_low: str | None = None
    pruned = pattern
    matched_refs: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = []
    if active:
        for needle, (ordered, lowered) in active.items():
            if needle not in pruned:
                continue
            if s_low is None:
                s_low = string.lower()
            if not any(name in s_low for name in lowered):
                # Absent ASCII literal names can never match (excluding U+0130/U+0131/U+017F/U+212A).
                pruned = pruned.replace(needle, "(?!)")
            else:
                matched_refs.append((needle, ordered, lowered))

    if raw_active and not matched_refs:
        for needle, lowered in raw_active.items():
            if needle not in pruned:
                continue
            if s_low is None:
                s_low = string.lower()
            if not any(name in s_low for name in lowered) and _is_safe_raw_sub_cached(pruned, needle):
                pruned = pruned.replace(needle, "(?:(?!))")

    pruned = _simplify_dead_fail_alts(pruned)

    if not matched_refs:
        compiled = _compile_stock(pruned, flag_val)
        return compiled.fullmatch(string) if method == "fullmatch" else getattr(compiled, method)(string)

    # Case B: only normalize a single active source ref when safe (no char classes / boundaries / sentinels / inline flags).
    if (method == "fullmatch"
            and len(matched_refs) == 1
            and (string.isascii() or (_SENTINEL_FULL not in string and _SENTINEL_SHORT not in string))
            and _SENTINEL_FULL not in pruned and _SENTINEL_SHORT not in pruned
            and "(?i" not in pruned and "(?a" not in pruned and "(?u" not in pruned
            and "(?L" not in pruned and "(?s" not in pruned and "(?m" not in pruned
            and r"\b" not in pruned and r"\B" not in pruned and r"\w" not in pruned
            and r"\W" not in pruned and r"\d" not in pruned and r"\D" not in pruned
            and _stdlib_re.compile is _FACTORY
            and _stdlib_re._compile is _ENTRYPOINT
            and _HAS_PLAIN_CODES
            and _FACTORY.__code__ is _FACTORY_CODE
            and _ENTRYPOINT.__code__ is _ENTRYPOINT_CODE):
        needle, ordered, lowered = matched_refs[0]
        remainder_low = pruned.replace(needle, "").lower()
        if (len(ordered) <= 2
                and not any(name_low in remainder_low for name_low in lowered)
                and ("[" not in pruned or _char_classes_safe_for_case_b(pruned, lowered))
                and type(flag_val) is int and not (flag_val & _UNCACHED_FLAGS)):
            norm = _normalize_placeholder_string(string, ordered, flag_val, lowered)
            if norm is not None:
                norm_string, pos_map, replacements, sentinels = norm
                placeholder = _SENTINEL_PLACEHOLDERS[len(sentinels) - 1]
                norm_pattern = pruned.replace(needle, placeholder)
                raw_match = _compiled(str, norm_pattern, flag_val).fullmatch(norm_string)
                if raw_match is None:
                    return None
                return _RestoringMatch(raw_match, string, norm_string, pos_map, replacements)

    compiled = _compile_stock(pruned, flag_val)
    return compiled.fullmatch(string) if method == "fullmatch" else getattr(compiled, method)(string)


class _LazySourceRefPattern:
    """Defer compiling a self-ref pattern until match text is known."""

    __slots__ = ("_pattern", "_flags", "_active", "_raw_active", "_real")

    def __init__(self, pattern: str, flags: int, active: dict, raw_active: dict | None = None):
        self._pattern = pattern
        self._flags = flags
        self._active = active
        self._raw_active = raw_active
        self._real = None

    def _compile_real(self):
        if self._real is None:
            self._real = _compile_stock(self._pattern, self._flags)
        return self._real

    def fullmatch(self, string, pos=0, endpos=None):
        if pos == 0 and endpos is None:
            return _match_with_source_refs(self._pattern, string, self._flags, "fullmatch", self._active, self._raw_active)
        return self._compile_real().fullmatch(string, pos) if endpos is None else self._compile_real().fullmatch(string, pos, endpos)

    def match(self, string, pos=0, endpos=None):
        if pos == 0 and endpos is None:
            return _match_with_source_refs(self._pattern, string, self._flags, "match", self._active, self._raw_active)
        return self._compile_real().match(string, pos) if endpos is None else self._compile_real().match(string, pos, endpos)

    def search(self, string, pos=0, endpos=None):
        if pos == 0 and endpos is None:
            return _match_with_source_refs(self._pattern, string, self._flags, "search", self._active, self._raw_active)
        return self._compile_real().search(string, pos) if endpos is None else self._compile_real().search(string, pos, endpos)

    def __getattr__(self, name):
        return getattr(self._compile_real(), name)


@lru_cache(maxsize=4096)
def _compiled(pattern_type, pattern, flags):
    return _FACTORY(pattern, flags)


def _compile_stock(pattern, flags=0):
    """Retain only stock immutable patterns; changed compile policies stay live."""
    factory = _stdlib_re.compile
    if (factory is not _FACTORY or _stdlib_re._compile is not _ENTRYPOINT
            or not _HAS_PLAIN_CODES
            or _FACTORY.__code__ is not _FACTORY_CODE
            or _ENTRYPOINT.__code__ is not _ENTRYPOINT_CODE):
        return factory(pattern, flags)
    pat_type = type(pattern)
    if pat_type is str:
        if flags is _IGNORECASE_FLAG:
            compiled = _FAST_PAT_I.get(pattern)
            if compiled is not None:
                return compiled
            return _get_pat_i(pattern)
        flag_type = type(flags)
        if flag_type is int:
            if not flags:
                compiled = _FAST_PAT_0.get(pattern)
                if compiled is not None:
                    return compiled
                return _get_pat_0(pattern)
            if flags == _IGNORECASE_INT:
                compiled = _FAST_PAT_I.get(pattern)
                if compiled is not None:
                    return compiled
                return _get_pat_i(pattern)
            if flags & _UNCACHED_FLAGS:
                return factory(pattern, flags)
            return _compiled(str, pattern, flags)
        if flag_type is _REGEX_FLAG:
            flags = flags._value_
        elif isinstance(flags, _REGEX_FLAG):
            flags = flags.value
        else:
            return factory(pattern, flags)
        if flags & _UNCACHED_FLAGS:
            return factory(pattern, flags)
        return _compiled(str, pattern, flags)
    flag_type = type(flags)
    if flag_type is _REGEX_FLAG:
        flags = flags._value_
    elif flag_type is not int:
        if isinstance(flags, _REGEX_FLAG):
            flags = flags.value
        else:
            return factory(pattern, flags)
    if flags & _UNCACHED_FLAGS:
        return factory(pattern, flags)
    if pat_type is bytes or isinstance(pattern, Pattern):
        return _compiled(pat_type, pattern, flags)
    return factory(pattern, flags)


def compile(pattern, flags=0):
    """Retain only stock immutable patterns; defer scoped self-ref patterns."""
    if type(pattern) is str and "(?:" in pattern:
        scope = _ACTIVE_SCOPE.get()
        if scope is not None:
            active_items = scope.active_items
            raw_items = scope.raw_items
            if active_items or raw_items:
                matched = {k: v for k, v in active_items if k in pattern} if active_items else {}
                matched_raw = {k: v for k, v in raw_items if k in pattern} if raw_items else {}
                if matched or matched_raw:
                    return _LazySourceRefPattern(pattern, flags, matched, matched_raw)
        else:
            active = _ACTIVE_SOURCE_REFS.get()
            raw_active = _ACTIVE_RAW_REFS.get()
            matched = {k: v for k, v in active.items() if k in pattern} if active else {}
            matched_raw = {k: v for k, v in raw_active.items() if k in pattern} if raw_active else {}
            if matched or matched_raw:
                return _LazySourceRefPattern(pattern, flags, matched, matched_raw)
    return _compile_stock(pattern, flags)


def _fullmatch_slow(pattern, string, flags=0):
    if (flags is _IGNORECASE_FLAG
            and type(pattern) is str
            and _HAS_PLAIN_CODES
            and _stdlib_re.compile is _FACTORY
            and _stdlib_re._compile is _ENTRYPOINT
            and _FACTORY.__code__ is _FACTORY_CODE
            and _ENTRYPOINT.__code__ is _ENTRYPOINT_CODE):
        if "(?:" not in pattern:
            fm = _FAST_FM_I.get(pattern)
            if fm is not None:
                return fm(string)
            return _get_fm_i(pattern)(string)
        scope = _ACTIVE_SCOPE.get()
        if scope is None:
            fm = _FAST_FM_I.get(pattern)
            if fm is not None:
                return fm(string)
            return _get_fm_i(pattern)(string)
        fm = scope.no_ref_fm_i.get(pattern)
        if fm is not None:
            _prefilter_mark_clean(pattern, fm, True, scope.scope_id, scope.scope_gen)
            return fm(string)
        plan = scope.active_plan.get(pattern)
        if plan is not None and type(string) is str:
            active_pf, pruned_fm, _pruned, needle, ordered, lowered, case_b, case_b_checked = plan
            verdict = active_pf.classify(string)
            if verdict == 0:
                return None
            if verdict == 1:
                return pruned_fm(string)
            if verdict == 2 and (string.isascii() or (_SENTINEL_FULL not in string and _SENTINEL_SHORT not in string)):
                if not case_b_checked:
                    case_b = _build_case_b_info(pattern, needle, ordered, lowered)
                    plan[6] = case_b
                    plan[7] = True
                if case_b is not None:
                    b_ord, b_low, raw_pat, norm_fm = case_b
                    norm = _normalize_placeholder_string(string, b_ord, _IGNORECASE_INT, b_low, raw_pat)
                    if norm is not None:
                        norm_string, pos_map, replacements, _ = norm
                        raw_match = norm_fm(norm_string)
                        if raw_match is None:
                            return None
                        return _RestoringMatch(raw_match, string, norm_string, pos_map, replacements)
            return _get_fm_i(pattern)(string)
        return _match_with_source_refs_scoped(pattern, string, scope)
    if (type(pattern) is str
            and type(flags) is int
            and _HAS_PLAIN_CODES
            and _stdlib_re.compile is _FACTORY
            and _stdlib_re._compile is _ENTRYPOINT
            and _FACTORY.__code__ is _FACTORY_CODE
            and _ENTRYPOINT.__code__ is _ENTRYPOINT_CODE):
        if flags == _IGNORECASE_INT:
            if "(?:" not in pattern:
                fm = _FAST_FM_I.get(pattern)
                if fm is not None:
                    return fm(string)
                return _get_fm_i(pattern)(string)
            scope = _ACTIVE_SCOPE.get()
            if scope is not None:
                fm = scope.no_ref_fm_i.get(pattern)
                if fm is not None:
                    _prefilter_mark_clean(pattern, fm, True, scope.scope_id, scope.scope_gen)
                    return fm(string)
                return _match_with_source_refs_scoped(pattern, string, scope)
            return _get_fm_i(pattern)(string)
        if not flags:
            if "(?:" not in pattern:
                fm = _FAST_FM_0.get(pattern)
                if fm is not None:
                    return fm(string)
                return _get_fm_0(pattern)(string)
            scope = _ACTIVE_SCOPE.get()
            if scope is None:
                fm = _FAST_FM_0.get(pattern)
                if fm is not None:
                    return fm(string)
                return _get_fm_0(pattern)(string)
            if pattern in scope.no_ref_pats:
                fm = _FAST_FM_0.get(pattern)
                if fm is None:
                    fm = _get_fm_0(pattern)
                _prefilter_mark_clean(pattern, fm, False, scope.scope_id, scope.scope_gen)
                return fm(string)
            active_items = scope.active_items
            raw_items = scope.raw_items
            if not active_items and not raw_items:
                scope.no_ref_pats.add(pattern)
                fm = _get_fm_0(pattern)
                _prefilter_mark_clean(pattern, fm, False, scope.scope_id, scope.scope_gen)
                return fm(string)
            return _match_with_source_refs(pattern, string, 0, "fullmatch", scope.active, scope.raw_active)
    if type(pattern) is str and "(?:" in pattern:
        active = _ACTIVE_SOURCE_REFS.get()
        raw_active = _ACTIVE_RAW_REFS.get()
        if active or raw_active:
            return _match_with_source_refs(pattern, string, flags, "fullmatch", active, raw_active)
    return _compile_stock(pattern, flags).fullmatch(string)


_prefilter_init(
    _stdlib_re,
    _FACTORY,
    _FACTORY_CODE,
    _ENTRYPOINT,
    _ENTRYPOINT_CODE,
    _IGNORECASE_FLAG,
    _IGNORECASE_INT,
    _ACTIVE_SCOPE,
    _get_fm_i,
    _get_fm_0,
    _fullmatch_slow,
)
fullmatch = _native_fullmatch
RegexPrefilter = _RegexPrefilter
RegexPrefilterSet = _RegexPrefilterSet
ActiveRefPrefilter = _ActiveRefPrefilter


def purge():
    _FAST_PAT_0.clear()
    _FAST_PAT_0_PREV.clear()
    _FAST_PAT_I.clear()
    _FAST_PAT_I_PREV.clear()
    _FAST_FM_0.clear()
    _FAST_FM_0_PREV.clear()
    _FAST_FM_I.clear()
    _FAST_FM_I_PREV.clear()
    _RAW_SAFE_CACHE.clear()
    _RAW_SAFE_CACHE_PREV.clear()
    _prefilter_purge()
    _compiled.cache_clear()
    _stdlib_re.purge()


def __getattr__(name):
    # A module facade must not acquire the standard package's search path.
    if name == '__path__':
        raise AttributeError(name)
    return getattr(_stdlib_re, name)
