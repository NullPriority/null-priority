"""Compiler-local immutable patterns; ordinary regex APIs keep stdlib ownership."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
import re as _stdlib_re
from re import (
    I, IGNORECASE, M, Match, Pattern, escape, findall, finditer, match, search,
    split, sub, subn,
)

_UNCACHED_FLAGS = int(_stdlib_re.DEBUG | _stdlib_re.TEMPLATE)
_FACTORY = _stdlib_re.compile
_FACTORY_CODE = getattr(_FACTORY, '__code__', None)
_ENTRYPOINT = _stdlib_re._compile
_ENTRYPOINT_CODE = getattr(_ENTRYPOINT, '__code__', None)
_VERBOSE_FLAG = int(_stdlib_re.VERBOSE)
_REGEX_FLAG = _stdlib_re.RegexFlag
_HAS_PLAIN_CODES = _FACTORY_CODE is not None and _ENTRYPOINT_CODE is not None
_ACTIVE_SOURCE_REFS: ContextVar[dict[str, tuple[tuple[str, ...], tuple[str, ...]]] | None] = ContextVar(
    "_ACTIVE_SOURCE_REFS", default=None,
)
_ACTIVE_RAW_REFS: ContextVar[dict[str, tuple[str, ...]] | None] = ContextVar(
    "_ACTIVE_RAW_REFS", default=None,
)
_SENTINEL_FULL = "\ue000"
_SENTINEL_SHORT = "\ue001"
_UNSAFE_CASE_B_MARKERS = (r"\b", r"\B", r"\w", r"\W", r"\d", r"\D", "[")


def _record_raw_ref(raw_active: dict[str, tuple[str, ...]], raw: str) -> None:
    if type(raw) is not str or len(raw) < 4 or not raw.isascii():
        return
    cleaned = " ".join(raw.split())
    if len(cleaned) >= 4:
        key = escape(cleaned)
        if key not in raw_active:
            raw_active[key] = (cleaned.lower(),)
            if len(raw_active) > 1:
                ordered = sorted(raw_active.items(), key=lambda kv: len(kv[0]), reverse=True)
                raw_active.clear()
                raw_active.update(ordered)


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
    token = _ACTIVE_SOURCE_REFS.set(active)
    raw_token = _ACTIVE_RAW_REFS.set(raw_active)
    try:
        yield
    finally:
        _ACTIVE_RAW_REFS.reset(raw_token)
        _ACTIVE_SOURCE_REFS.reset(token)


def register_source_reference_pattern(
    pattern: str, display_names: tuple[str, ...],
) -> None:
    """Record one closed ASCII source-reference alternation for regex reuse."""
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


def _normalize_placeholder_string(string: str, ordered: tuple[str, ...], flags: int):
    """Replace literal occurrences of ordered display names with fixed sentinels."""
    # Longest-first literal alternation; case-insensitive if flags requests it.
    sentinels = (_SENTINEL_FULL, _SENTINEL_SHORT)[:len(ordered)]
    name_pat = "|".join(escape(name) for name in ordered)
    raw_pat = _compiled(str, f"(?:{name_pat})", flags & _stdlib_re.IGNORECASE)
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
        sentinel = sentinels[0]
        for idx, name in enumerate(ordered):
            if low == name.lower():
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


def _match_with_source_refs(pattern: str, string: str, flags: int, method: str = "fullmatch", active=None, raw_active=None):
    """Reuse compiled patterns by pruning absent self-refs or normalizing them."""
    if active is None:
        active = _ACTIVE_SOURCE_REFS.get()
    if raw_active is None:
        raw_active = _ACTIVE_RAW_REFS.get()
    flag_val = flags._value_ if type(flags) is _REGEX_FLAG else (
        flags.value if isinstance(flags, _REGEX_FLAG) else flags
    )
    if ((not active and not raw_active) or "(?:" not in pattern or type(string) is not str
            or "\u017f" in string or "\u212a" in string
            or "(?x" in pattern or (type(flag_val) is int and flag_val & _VERBOSE_FLAG)):
        compiled = _compile_stock(pattern, flag_val)
        return compiled.fullmatch(string) if method == "fullmatch" else getattr(compiled, method)(string)

    s_low: str | None = None
    pruned = pattern
    matched_refs: list[tuple[str, tuple[str, ...]]] = []
    if active:
        for needle, (ordered, lowered) in active.items():
            if needle not in pruned:
                continue
            if s_low is None:
                s_low = string.lower()
            if not any(name in s_low for name in lowered):
                # Absent ASCII literal names can never match (excluding U+017F/U+212A).
                pruned = pruned.replace(needle, "(?!)")
            else:
                matched_refs.append((needle, ordered))

    if raw_active and not matched_refs:
        for needle, lowered in raw_active.items():
            if needle not in pruned:
                continue
            if s_low is None:
                s_low = string.lower()
            if not any(name in s_low for name in lowered) and _is_safe_raw_sub(pruned, needle):
                pruned = pruned.replace(needle, "(?:(?!))")

    if not matched_refs:
        compiled = _compile_stock(pruned, flag_val)
        return compiled.fullmatch(string) if method == "fullmatch" else getattr(compiled, method)(string)

    # Case B: only normalize a single active source ref when safe (no char classes / boundaries / sentinels / inline flags).
    if (method == "fullmatch"
            and len(matched_refs) == 1
            and _SENTINEL_FULL not in string and _SENTINEL_SHORT not in string
            and _SENTINEL_FULL not in pruned and _SENTINEL_SHORT not in pruned
            and "(?i" not in pruned and "(?a" not in pruned and "(?u" not in pruned
            and "(?L" not in pruned and "(?s" not in pruned and "(?m" not in pruned
            and r"\b" not in pruned and r"\B" not in pruned and r"\w" not in pruned
            and r"\W" not in pruned and r"\d" not in pruned and r"\D" not in pruned
            and "[" not in pruned
            and _stdlib_re.compile is _FACTORY
            and _stdlib_re._compile is _ENTRYPOINT
            and _HAS_PLAIN_CODES
            and _FACTORY.__code__ is _FACTORY_CODE
            and _ENTRYPOINT.__code__ is _ENTRYPOINT_CODE):
        needle, ordered = matched_refs[0]
        remainder_low = pruned.replace(needle, "").lower()
        if (len(ordered) <= 2
                and not any(name.lower() in remainder_low for name in ordered)
                and type(flag_val) is int and not (flag_val & _UNCACHED_FLAGS)):
            norm = _normalize_placeholder_string(string, ordered, flag_val)
            if norm is not None:
                norm_string, pos_map, replacements, sentinels = norm
                placeholder = "(?:" + "|".join(sentinels) + ")"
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
            or factory.__code__ is not _FACTORY_CODE
            or _ENTRYPOINT.__code__ is not _ENTRYPOINT_CODE):
        if (factory is not _FACTORY or getattr(factory, '__code__', None) is not _FACTORY_CODE
                or _stdlib_re._compile is not _ENTRYPOINT
                or getattr(_ENTRYPOINT, '__code__', None) is not _ENTRYPOINT_CODE):
            return factory(pattern, flags)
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
    pat_type = type(pattern)
    if pat_type is str or pat_type is bytes:
        return _compiled(pat_type, pattern, flags)
    if isinstance(pattern, Pattern):
        return _compiled(pat_type, pattern, flags)
    return factory(pattern, flags)


def compile(pattern, flags=0):
    """Retain only stock immutable patterns; defer scoped self-ref patterns."""
    if isinstance(pattern, str) and "(?:" in pattern:
        active = _ACTIVE_SOURCE_REFS.get()
        raw_active = _ACTIVE_RAW_REFS.get()
        matched = {k: v for k, v in active.items() if k in pattern} if active else {}
        matched_raw = {k: v for k, v in raw_active.items() if k in pattern} if raw_active else {}
        if matched or matched_raw:
            return _LazySourceRefPattern(pattern, flags, matched, matched_raw)
    return _compile_stock(pattern, flags)


def fullmatch(pattern, string, flags=0):
    if type(pattern) is str and "(?:" in pattern:
        active = _ACTIVE_SOURCE_REFS.get()
        raw_active = _ACTIVE_RAW_REFS.get()
        if active or raw_active:
            return _match_with_source_refs(pattern, string, flags, "fullmatch", active, raw_active)
    return _compile_stock(pattern, flags).fullmatch(string)


def purge():
    _compiled.cache_clear()
    _stdlib_re.purge()


def __getattr__(name):
    # A module facade must not acquire the standard package's search path.
    if name == '__path__':
        raise AttributeError(name)
    return getattr(_stdlib_re, name)
