from __future__ import annotations

"""Pure source-line normalization before the existing activated cost parser."""

import re


def strip_inline_reminder_and_granted_text(line: str) -> str:
    """Keep only activated abilities printed on the source itself.

    Parenthetical reminder text and quoted abilities granted to other objects
    can contain colons, but neither is an activated ability of this card.
    Basic land types receive their mana abilities from the intrinsic type
    owner rather than from their parenthesized Oracle reminder.
    """

    _, colon, effect_text = line.partition(":")
    preserve_token_declaration = bool(
        colon and re.search(
            r"(?:^\s*Create .+? creature tokens? with [\"“]This token can't (?:block|be blocked)\."
            r"|\bcreate a Treasure token and a 1/1 colorless Pilot creature token with [\"“]"
            r"This token crews Vehicles as though its power were 2 greater\.)",
            effect_text,
            re.IGNORECASE,
        )
    )
    if colon and "colorless artifact token named" in effect_text.casefold():
        from .fixed_token_production import mana_life_token_name

        preserve_token_declaration |= mana_life_token_name(effect_text) is not None
    if colon and "gains" in effect_text.casefold() and "rounded down" in effect_text.casefold():
        from .combat_prevention_draw_model import matches_combat_prevention_draw_grant

        preserve_token_declaration |= matches_combat_prevention_draw_grant(effect_text)
    if colon and "legendary card" in effect_text.casefold():
        from .native_rules import native
        native_legendary_graveyard_play_text = native.native_legendary_graveyard_play_text

        cost = line.partition(":")[0]
        preserve_token_declaration |= native_legendary_graveyard_play_text(
            " ".join(cost.split()), " ".join(effect_text.split()),
        )
    if colon and re.search(
        r'\bloses banding and all ["“]bands with other["”] abilities until end of turn\.',
        effect_text,
        re.IGNORECASE,
    ):
        preserve_token_declaration = True
    result: list[str] = []
    parenthetical_depth = 0
    quoted = False
    for character in line:
        if character in {'"', "“", "”"} and parenthetical_depth == 0:
            quoted = not quoted
            if preserve_token_declaration:
                result.append(character)
            continue
        if quoted:
            if preserve_token_declaration:
                result.append(character)
            continue
        if character == "(":
            parenthetical_depth += 1
            continue
        if character == ")" and parenthetical_depth:
            parenthetical_depth -= 1
            continue
        if parenthetical_depth == 0:
            result.append(character)
    return "".join(result).strip()


def extract_quoted_spans(line: str) -> tuple[tuple[int, int, str], ...]:
    """Return ordered top-level double-quoted spans outside reminders.

    Each entry is (start, end, inner_text) indexed into `line`, covering the
    opening through closing quote inclusive. Nested single-quoted clauses
    (such as granted tap activations inside an emblem quote) remain intact
    inside `inner_text`.
    """

    spans: list[tuple[int, int, str]] = []
    parenthetical_depth = 0
    quote_start: int | None = None
    for index, character in enumerate(line):
        if character in {'"', "“", "”"} and parenthetical_depth == 0:
            if quote_start is None:
                quote_start = index
            else:
                spans.append((quote_start, index + 1, line[quote_start + 1 : index]))
                quote_start = None
            continue
        if quote_start is not None:
            continue
        if character == "(":
            parenthetical_depth += 1
            continue
        if character == ")" and parenthetical_depth:
            parenthetical_depth -= 1
    return tuple(spans)


def normalize_ability_line_lossless(
    line: str,
) -> tuple[str, str, tuple[tuple[int, int, str], ...]]:
    """Return (normalized_line, original_line, ordered_quote_spans).

    Preserves quote and reminder shielding in `normalized_line` for outer cost
    parsing and pinned catalog identities while exposing the unmodified line
    and ordered quoted child spans for lossless residual/evidence consumers.
    """

    return strip_inline_reminder_and_granted_text(line), line, extract_quoted_spans(line)


def normalized_ability_line(raw_line: str) -> tuple[str, str | None]:
    line = raw_line.strip()
    line = strip_inline_reminder_and_granted_text(line)
    for keyword, effect in (
        ("Cycling", "Draw a card."),
        (
            "Equip",
            "Attach this Equipment to target creature you control. "
            "Activate only as a sorcery.",
        ),
    ):
        match = re.fullmatch(
            rf"{keyword}\s+(?P<cost>(?:\{{[^{{}}]+\}})+)",
            line,
            re.IGNORECASE,
        )
        if match:
            discard = ", Discard this card" if keyword == "Cycling" else ""
            return f"{match.group('cost')}{discard}: {effect}", keyword
    return line, None


def forecast_cost_without_source_reveal(prefix: str, cost_text: str) -> tuple[str, bool]:
    if prefix != 'forecast':return cost_text, False
    match = re.fullmatch(r'(?:(?P<cost>.+?),\s*)?Reveal this (?:card|creature) from your hand', cost_text.strip(), re.I)
    return ((match['cost'] or '').strip(), True) if match else (cost_text, False)
