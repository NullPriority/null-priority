from __future__ import annotations

from hashlib import sha256
import json
import re
import unicodedata

from quorune.carddb import PrintedCardFace


FULL_CARD_KIND = "full_card"
DISPLAY_NAME_LIMIT = 80
_SYMBOL = re.compile(r"\{([^{}]+)\}")
_PUNCTUATION_SPACING = re.compile(r"\s*([,.;:()])\s*")
_OCR_GLYPH_FRAGMENT = r"[*'’°•·+%]"


def _normal_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split())


def _stats(face: PrintedCardFace) -> str:
    if face.power is not None and face.toughness is not None:
        return f"{face.power}/{face.toughness}"
    return str(face.loyalty if face.loyalty is not None else face.defense or "")


def checked_display_name(value: str | None, canonical: str) -> str | None:
    name = _normal_text(value or "")
    if len(name) > DISPLAY_NAME_LIMIT or any(unicodedata.category(letter).startswith("C") for letter in name):
        raise ValueError("Use a single printable alternate title of up to 80 characters.")
    return name if name and name != canonical else None


_SHARED_PRINTED_LAYOUTS = {"adventure", "split", "flip"}
_LAYOUT_DIRECTIONS = {
    "Planeswalker": "Give every loyalty ability its own row with the exact signed cost. Separate passive abilities. Give starting loyalty its own numeral and omit an explanatory label.",
    "Saga": "Give each chapter a readable band in order. Preserve combined chapter numerals and chapter timing. Put opening text before the chapters.",
    "Level up": "Separate the level-up cost and base stats. Give each level range its own printed abilities and power and toughness.",
    "Class": "Keep the initial effect separate. Show every level number and unlock cost before its associated ability.",
    "Case": "Keep the initial text, To solve condition, and Solved reward in distinct regions in that order.",
    "Battle": "Show the printed defense in a distinct defense marker. Preserve Siege reminder text and keep the reverse-face reference separate.",
    "Adventure": "Give the main card and Adventure separate names, mana costs, types, and rules on the same card. Reserve stats for the creature panel.",
    "Split card": "Give both spell panels separate names, mana costs, types and rules in order. Shared text such as Fuse has its own band.",
    "Room": "Give both doors separate names, costs and abilities. Retain the Room type and any shared unlock reminder distinctly.",
    "Flip card": ("Use one portrait print with a shared illustration between opposing text blocks. "
                  "At the top, print part one upright. At the bottom, rotate every element of part two 180 degrees "
                  "as a unit, including title, type, rules, and stats. After the whole card is turned 180 degrees, "
                  "part two must be readable and spelled normally. Print the original mana cost once."),
    "Double-faced card": "Render the selected physical face only. Identify the other face in a separate reference and omit its game text.",
    "Prototype": "Keep the normal casting cost and stats. Group the prototype cost, power, and toughness in a clearly labeled inset.",
    "Aftermath": "Show both spells on the same card. Rotate the Aftermath panel by a quarter-turn inside the portrait trim, with its own name, cost, type and text.",
    "Omen": "Give the Omen spell its own named inset with its mana cost, type and full rules. Keep the main card's text and stats separate.",
    "Vehicle": "Keep the base power and toughness on the Vehicle and give Crew its own readable line.",
    "Spacecraft": "Set Station and its costs apart. Give the station threshold its own label with the exact associated abilities and any conditional stats.",
    "Spree": "Keep the casting cost separate from the optional additional costs. Align each Spree option with its own exact cost and effect.",
    "Mutate": "Keep the Mutate alternative cost and its reminder apart from the main casting cost and the ordinary rules.",
    "Fortification": "Keep Fortify and its attachment cost distinct from the other abilities. Retain the printed target wording.",
    "Cumulative upkeep": "Distinguish the printed casting cost from the repeating upkeep cost. Keep the upkeep line and remaining rules separate.",
    "Meld component": "Render the selected component, with its full printed game data and exact named meld partner. Omit the other component's game text.",
    "Transforming Saga": "Keep the numbered chapter order visible. Give the final transformation chapter its own band and retain the separate reverse name.",
    "Saga creature": "Keep each numbered chapter distinct. Print creature power and toughness in a separate marker clear of the chapter numerals.",
    "Token": "Keep the Token type and its printed rules or stats. Leave the casting cost absent.",
    "Suspend without cast cost": "Leave casting cost absent. Keep the time counters and alternate Suspend cost on a separate line.",
    "Dense hybrid mana": "Set the complete hybrid symbols at a readable size with distinct paired colors in every pip.",
    "Variable casting cost": "Keep every X in the printed mana cost. Keep the printed stats separate from any variable value created by the rules.",
}
_LAYOUT_NAMES = {"leveler": "Level up", "class": "Class", "case": "Case", "saga": "Saga", "prototype": "Prototype",
                 "adventure": "Adventure", "flip": "Flip card"}


def printed_layout(face: PrintedCardFace) -> str:
    types, _, subtypes = face.type_line.partition("—")
    if "Planeswalker" in types.split() or face.loyalty is not None:
        return "Planeswalker"
    if "Battle" in types.split() or face.defense is not None:
        return "Battle"
    if face.layout == "split":
        if "Room" in subtypes.split():
            return "Room"
        if any(part.rules.startswith("Aftermath") for part in (face, *face.related)):
            return "Aftermath"
        return "Split card"
    if face.layout == "adventure" and any(" — Omen" in part.type_line for part in (face, *face.related)):
        return "Omen"
    if "Saga" in subtypes.split():
        if face.layout == "transform":
            return "Transforming Saga"
        if "Creature" in types.split():
            return "Saga creature"
    if face.layout == "meld":
        return "Meld component"
    if face.layout == "mutate":
        return "Mutate"
    if "Token" in types.split() or face.layout == "token":
        return "Token"
    for subtype in ("Spacecraft", "Vehicle", "Fortification"):
        if subtype in subtypes.split():
            return subtype
    for ability in ("Spree", "Cumulative upkeep"):
        if face.rules.startswith(ability):
            return ability
    if not face.mana_cost and face.rules.startswith("Suspend"):
        return "Suspend without cast cost"
    if face.mana_cost.count("{X}") > 1:
        return "Variable casting cost"
    mana = _SYMBOL.findall(face.mana_cost)
    if len(mana) >= 4 and all("/" in token for token in mana):
        return "Dense hybrid mana"
    if face.layout in _LAYOUT_NAMES:
        return _LAYOUT_NAMES[face.layout]
    for subtype in ("Saga", "Class", "Case"):
        if subtype in subtypes.split():
            return subtype
    if face.layout in {"transform", "modal_dfc", "reversible_card", "meld", "double_faced_token"}:
        return "Double-faced card"
    return ""


def portrait_review_faces(face: PrintedCardFace) -> tuple[PrintedCardFace, ...]:
    if face.layout in _SHARED_PRINTED_LAYOUTS:
        return tuple(sorted((face, *face.related), key=lambda part: part.index))
    return (face,)


def portrait_mana_symbols(face: PrintedCardFace) -> str:
    return "".join(part.mana_cost for part in portrait_review_faces(face))


def portrait_shared_rules(face: PrintedCardFace) -> tuple[str, ...]:
    parts = portrait_review_faces(face)
    if face.layout != "split" or len(parts) < 2:
        return ()
    return tuple(line for line in parts[0].rules.splitlines()
                 if (line == "Fuse" or line.startswith("Fuse ("))
                 and all(line in part.rules.splitlines() for part in parts[1:]))


def _without_shared_rules(text: str, shared: tuple[str, ...]) -> str:
    return "\n".join(line for line in text.splitlines() if line not in shared)


def portrait_rules_symbols(face: PrintedCardFace) -> str:
    shared = portrait_shared_rules(face)
    blocks = [_without_shared_rules(part.rules, shared) for part in portrait_review_faces(face)]
    return "".join(match[0] for match in _SYMBOL.finditer("\n".join([*blocks, *shared])))


def _prose(value: str) -> str:
    return _PUNCTUATION_SPACING.sub(r"\1", _normal_text(value))


def _glyph(token: str, *, cost: bool = False) -> str:
    literal = re.escape(token)
    if token.isdecimal():
        # An ordinary printed numeral has to be read even when encircled.
        return rf"(?:\{{{literal}\}}|{literal})"
    numeric = re.match(r"\d+(?=/)", token)
    fragment = rf"{_OCR_GLYPH_FRAGMENT}{{1,2}}"
    if cost and token in {"W", "U", "B", "R", "G", "C"}:
        # Windows OCR can read a colored symbol's circle or outline as a
        # rounded fragment. Approval still checks the exact visible symbols.
        fragment = rf"(?:{fragment}|[0Oo]|[Aa][Ee0Oo])"
    if numeric:
        # A split glyph can appear as its numeral plus one misread symbol.
        fragment = rf"(?:{fragment}|{numeric[0]}(?:[0-9]|{_OCR_GLYPH_FRAGMENT})?)"
    plain = "" if cost else f"|{literal}"
    return rf"(?:\{{{literal}\}}{plain}|{fragment})?"


def _cost_matches(value: str, cost: str) -> bool:
    expected = r"\s*".join(_glyph(token, cost=True) for token in _SYMBOL.findall(cost))
    return re.fullmatch(expected, value.strip()) is not None


def _proxy_rules_text(face: PrintedCardFace, title: str | None) -> str:
    if not title or title == face.name or any(symbol in title for symbol in "{}") or not face.name:
        return face.rules

    def spelling(name: str) -> str:
        return "['’]".join(re.escape(part) for part in re.split("['’]", name))

    short_name = face.name.split(",", 1)[0]
    names = [spelling(face.name)]
    if short_name != face.name:
        names.append(f"(?P<short>{spelling(short_name)})")
    references = re.compile(r"(?<!\w)(?:" + "|".join(names) + r")(?!\w)")

    def print_name(match: re.Match[str]) -> str:
        before = face.rules[:match.start()]
        if re.search(r'\b(?:named|name is)\s+["“]?$', before, re.IGNORECASE):
            return match[0]
        if match.lastgroup == "short":
            after = re.match(r",\s*(\w)", face.rules[match.end():])
            if after and after[1].isupper():
                return match[0]
        return title

    return references.sub(print_name, face.rules)


def _rules_match(value: str, rules: str) -> bool:
    expected = _prose(rules)
    pattern = ""
    end = 0
    for token in _SYMBOL.finditer(expected):
        pattern += re.escape(expected[end:token.start()]) + _glyph(token[1])
        end = token.end()
    pattern += re.escape(expected[end:])
    return re.fullmatch(pattern, _prose(value)) is not None


def portrait_face_digest(oracle: str, face: PrintedCardFace) -> str:
    fields = [oracle, face.index, face.count]
    values = (face.name, face.mana_cost, face.type_line, face.rules, face.power, face.toughness, face.loyalty, face.defense)
    fields.extend(_normal_text(str(value)) if value is not None else None for value in values)
    fields.append(face.colors)
    return sha256(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def portrait_cache_key(asset: str, face_digest: str, kind: str, display_name: str | None) -> str:
    material = json.dumps([asset, face_digest, kind, display_name], ensure_ascii=False, separators=(",", ":"))
    return sha256(material.encode("utf-8")).hexdigest()


def _bracketed_type(type_line: str) -> str:
    return "[" + type_line.replace(" — ", "/", 1) + "]"


def _matches_type(value: str, face: PrintedCardFace, allow_trimmed_brackets: bool) -> bool:
    observed = _prose(value)
    compact = re.sub(r"\s*([\[\]/])\s*", r"\1", observed).casefold()
    bracketed = _bracketed_type(face.type_line).casefold()
    return observed == _prose(face.type_line) or compact == bracketed or (
        allow_trimmed_brackets and compact.removeprefix("[").removesuffix("]") == bracketed[1:-1]
    )


def _transcript_matches(lines: tuple[str, ...], face: PrintedCardFace, title: str | None, *,
                        review_isolated_mana: bool = False, flavor_text: str = "") -> bool:
    lines = tuple(_normal_text(line) for line in lines if _normal_text(line))
    if len(lines) < 2:
        return False
    printed_title = _prose(title or face.name)
    first = _prose(lines[0])
    tail = lines[1:]
    observed_cost = ""
    # Small caps can report letter case differently while leaving the name intact.
    if len(first) < len(printed_title) and printed_title.casefold().startswith(first.casefold()):
        # A mana cluster beside a two-line title may be read between the lines.
        if face.mana_cost and _cost_matches(tail[0], face.mana_cost):
            observed_cost, tail = tail[0], tail[1:]
        if not tail:
            return False
        first = _prose(first + " " + tail[0])
        tail = tail[1:]
    if first[:len(printed_title)].casefold() != printed_title.casefold():
        return False
    observed_cost += " " + first[len(printed_title):]
    if title:
        # A long alternate title can leave its mana pips beside the subtitle.
        # Windows OCR can also report the pips as a separate line.
        canonical = _prose(face.name)
        for position, line in enumerate(tail[:2]):
            normalized = _prose(line)
            if normalized[:len(canonical)].casefold() == canonical.casefold():
                observed_cost = " ".join((observed_cost, *tail[:position], normalized[len(canonical):]))
                tail = tail[position + 1:]
                break
        else:
            return False
    if face.mana_cost and tail and _cost_matches(observed_cost + " " + tail[0], face.mana_cost):
        tail = tail[1:]
    elif not _cost_matches(observed_cost, face.mana_cost) and not (
        review_isolated_mana and not observed_cost.strip() and re.search(r"\{[0-9]+\}", face.mana_cost or "")
    ):
        return False
    for index in range(1, len(tail) + 1):
        if _matches_type(" ".join(tail[:index]), face, review_isolated_mana):
            break
    else:
        return False
    rest = tail[index:]
    if stats := _stats(face):
        if not rest or _prose(rest[-1]) != _prose(stats):
            return False
        rest = rest[:-1]
    if flavor_text:
        # Flavor is an optional final paragraph. Only the approved literal quote may be separated from rules.
        prose_flavor = _prose(flavor_text).strip("“”\"").casefold()
        for amount in range(1, len(rest) + 1):
            tail_flavor = _prose(" ".join(rest[-amount:])).strip("“”\"").casefold()
            if tail_flavor == prose_flavor:
                rest = rest[:-amount]
                break
    rules = " ".join(rest)
    printed_rules = _proxy_rules_text(face, title)
    return _rules_match(rules, printed_rules) or (
        printed_rules != face.rules and _rules_match(rules, face.rules)
    )


def portrait_prompt(
    face: PrintedCardFace, theme: str, display_name: str | None = None, *, allow_bracketed_type: bool = False,
    overframe_title_band: bool = False, overframe_row_percent: int = 12,
    borderless: bool = False, preserve_frame: bool = False, flavor_text: str = "",
    integrated_lettering: bool = False,
) -> str:
    type_format = (
        f"If the requested edit calls for a bracketed type label, print exactly {_bracketed_type(face.type_line)} "
        "as the first line of the rules panel. If the attached card already has this exact label, keep it unless "
        "the edit requests a different format. Print only one type label. "
        if allow_bracketed_type and not overframe_title_band else ""
    )
    type_label = _bracketed_type(face.type_line) if overframe_title_band else face.type_line
    theme_text = f"Art direction: {theme}\n" if theme else ""
    subtitle = (f"Canonical subtitle: {face.name}\n" if display_name else "")
    title_rule = ("The alternate title can use two lines at a readable size. Put the smaller canonical subtitle directly beneath the complete alternate title in solid high-contrast lettering. "
                  if display_name else "")
    cost_layout = "Render the mana cost once to the right of the title or subtitle, using standard mana glyphs. "
    if overframe_title_band:
        cost_layout = (
            "Overframe title band layout. Keep the existing artwork and embossed title band fixed. If the "
            "source already spells the requested title exactly, retain the printed glyphs and their cap height. "
            "Keep the band fixed when asked to shift the separate subtitle and mana row. Set the entire "
            "display title across that band in one optically spaced line when it fits. Use the source's tall gold "
            "Roman small caps in the style of Matrix Regular Small Caps, with a fine ink edge and minimal shadow. "
            "Give the title the band's full usable width. Put the canonical subtitle on the left of a separate "
            "row below the title, outside the title band. Put the exact standard mana glyphs on the right of that "
            "lower row, replacing the former level-star symbols if present. Center the lower row about "
            f"{overframe_row_percent} percent down the card, allowing clearance from the embossed band. Print "
            "the mana cost only once. Print the subtitle directly on the existing artwork, with a thin "
            "glyph edge if needed for contrast. Keep the original backing and artwork visible behind the "
            "subtitle, with no added opaque plaque, label, strip, or color patch. Keep all ink and icons "
            "above the existing artwork. Keep the source's "
            "rules panel and any translucent wing detail beneath the rules ink. Set the bracketed type label "
            f"exactly as {_bracketed_type(face.type_line)} in compact ITC Stone Serif Semibold-style small caps. "
            "Use an upright Matrix Book-style serif for the complete rules, with close leading, a fine separator "
            "above any stats, and a compact right-aligned stat line. "
        )
    if preserve_frame:
        frame_layout = "keeping the existing framed or rail-free layout wherever the edit permits"
    elif borderless:
        frame_layout = "with illustration reaching trim and no outer rails"
    else:
        frame_layout = "with a distinct frame and illustration"
    design = ("Draw one complete trading card at 63 × 88 mm print trim, " + frame_layout
              + ", with a readable title and rules area and unobstructed room for stats. Keep the full card visible. ")
    layout = printed_layout(face)
    layout_text = f"Printed layout: {layout}. {_LAYOUT_DIRECTIONS[layout]}\n" if layout else ""
    if layout and face.related and face.layout not in _SHARED_PRINTED_LAYOUTS:
        layout_text += "Separate face reference: " + ", ".join(part.name for part in face.related) + ".\n"
    if integrated_lettering:
        layout_text += ("Apply the lettering treatment directly to quiet surfaces in the illustration. Build one expressive "
                        "display form and set gameplay text in a simpler solid face. Allow broad, quiet shapes around the words. "
                        "Keep every exact field, reading order and printed section boundary.\n")
    parts = portrait_review_faces(face)
    if len(parts) > 1 and (not overframe_title_band or face.layout == "flip"):
        fields = []
        shared = portrait_shared_rules(face)
        for part in parts:
            alias = display_name if part is face else None
            canonical = f"Canonical subtitle: {part.name}\n" if alias else ""
            orientation = ""
            if face.layout == "flip":
                orientation = "Orientation: upright (0 degrees).\n" if part.index == 0 else "Orientation: upside down (180 degrees).\n"
            fields.append(f"Part {part.index + 1}: {alias or part.name}\n{orientation}{canonical}Mana cost: {part.mana_cost}\n"
                          f"Type: {part.type_line}\nRules text: {_without_shared_rules(_proxy_rules_text(part, alias), shared)}\n"
                          f"Printed stats: {_stats(part)}")
        if shared:
            fields.append("Shared rules: " + "\n".join(shared))
        if flavor_text:
            fields.append(f"Optional flavor, separate from rules: {flavor_text}")
        return design + layout_text + theme_text + "\n\n".join(fields)
    return (
        design + layout_text + "Use the fields below exactly and in reading "
        "order. " + cost_layout + title_rule + type_format + "Preserve every word and punctuation mark. Use the inline mana and action glyphs indicated "
        "in braces. Omit any optional line with an empty value. Do not add branding, a footer, or other text.\n"
        + theme_text + f"Title: {display_name or face.name}\nMana cost: {face.mana_cost}\n" + subtitle
        + f"Type: {type_label}\nRules text: {_proxy_rules_text(face, display_name)}\n"
        + (f"Optional flavor, in a separate italic paragraph after the rules: {flavor_text}\n" if flavor_text else "")
        + f"Printed stats: {_stats(face)}"
    )
