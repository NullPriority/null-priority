from __future__ import annotations

from collections import Counter, defaultdict
import csv
from html.parser import HTMLParser
import io
import json
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

from .card_printing import CardPrinting
from .deck import (
    DeckDefinition, DeckEntry, DeckParseError, _DeckExportError, _read_public_deck_export,
    _write_public_deck_cache, parse_deck_text,
)
from .https_fetch import HttpsFetchBudget
from .util import unique_preserving_order
from .version import __version__


class DeckImportError(RuntimeError):
    pass


def public_deck_source(value: str) -> tuple[str, str] | None:
    try:
        parsed = urlsplit(value.strip())
        if parsed.scheme not in {"http", "https"} or parsed.username is not None or parsed.password is not None or parsed.port is not None:
            return None
    except ValueError:
        return None
    host = (parsed.hostname or "").removeprefix("www.")
    if host == "mtggoldfish.com":
        match = re.fullmatch(r"/deck/(?:(?:download|arena_download)/)?([1-9][0-9]{0,17})/?", parsed.path)
        return ("mtggoldfish", match[1]) if match else None
    if host == "mtgtop8.com" and parsed.path.rstrip("/") in {"/event", "/mtgo"}:
        ids = parse_qs(parsed.query, keep_blank_values=True).get("d", [])
        return ("mtgtop8", ids[0]) if len(ids) == 1 and re.fullmatch(r"[1-9][0-9]{0,17}", ids[0]) else None
    if host == "mtg.wtf":
        match = re.fullmatch(r"/deck/([a-z0-9]{1,16})/([a-z0-9][a-z0-9-]{0,150})/?", parsed.path)
        return ("mtgwtf", f"{match[1]}-{match[2]}") if match else None
    if host == "archidekt.com":
        match = re.fullmatch(r"/decks/([1-9]\d*)(?:/[A-Za-z0-9_-]+)?/?", parsed.path)
        return ("archidekt", match[1]) if match else None
    if host == "tappedout.net":
        match = re.fullmatch(r"/mtg-decks/([a-zA-Z0-9_-]+)/?", parsed.path)
        return ("tappedout", match[1]) if match else None
    return None


_BOARD_NAMES = {
    "commander": "commander", "commanders": "commander", "commandzone": "commander",
    "main": "mainboard", "mainboard": "mainboard", "deck": "mainboard",
    "side": "sideboard", "sideboard": "sideboard",
    "maybe": "maybeboard", "maybeboard": "maybeboard", "considering": "maybeboard",
    "companion": "companion",
}


def _name_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def _make_deck(name: str, entries: list[DeckEntry], source: str, provider: str) -> DeckDefinition:
    if not entries:
        raise DeckParseError("The public deck export contains no card entries")
    return DeckDefinition(
        name=name,
        entries=entries,
        commanders=unique_preserving_order(entry.name for entry in entries if entry.board == "commander"),
        source=source,
        metadata={"import_provider": provider},
    )


def _finish(value: str) -> str | None:
    return {
        "foil": "foil", "etched": "etched", "nonfoil": "nonfoil",
        "normal": "nonfoil", "true": "foil", "yes": "foil", "1": "foil",
    }.get(value.strip().casefold())


def _manabox_printing(row: dict[str, str], number: int) -> CardPrinting | None:
    foil = row.get("foil", "").casefold()
    if foil not in {"", "normal", "nonfoil", "foil", "etched"}:
        raise DeckParseError(f"Unsupported ManaBox finish on line {number}")
    fields = {
        "scryfall_id": row.get("scryfallid", "").lower(),
        "set_code": row.get("setcode", "").lower(),
        "collector_number": row.get("collectornumber"),
        "language": row.get("language", "").lower(),
        "finish": _finish(foil),
    }
    supplied = {key: value for key, value in fields.items() if value}
    printing = CardPrinting.from_dict(supplied)
    # CardPrinting tolerates missing fields. Never silently lose an invalid supplied ID or printing.
    if (printing.to_dict() if printing else {}) != supplied:
        raise DeckParseError(f"Invalid ManaBox printing on line {number}")
    return printing


def parse_manabox_csv_entries(text: str) -> list[DeckEntry] | None:
    """Read one ManaBox list without assigning commander or other board roles."""
    raw = text.removeprefix("\ufeff").lstrip()
    first = re.split(r"[\r\n]", raw, maxsplit=1)[0]
    if not re.search(r'(?:^|[,;\t]) *"?manabox[ _-]*id"? *(?:[,;\t]|$)', first, re.I):
        return None
    if len(text) > 100_000 or "\x00" in raw or "\ufffd" in raw:
        raise DeckParseError("ManaBox CSV must be UTF-8 text of at most 100,000 characters")

    reader = csv.reader(io.StringIO(raw, newline=""), strict=True)
    entries = []
    group = None
    total = 0
    try:
        keys = [_name_key(key) for key in next(reader)]
        columns = set(keys)
        if (not {"name", "manaboxid", "quantity"} <= columns or "" in columns
                or len(columns) != len(keys) or ("bindername" in columns) != ("bindertype" in columns)):
            raise DeckParseError("Expected one ManaBox CSV header with Name, Quantity and ManaBox ID")
        role_columns = set(_BOARD_NAMES) | {"board", "section", "role", "partner", "partners",
                                          "zone", "category", "tokens", "deckname", "listname"}
        if any(column.removeprefix("is") in role_columns for column in columns):
            raise DeckParseError("Use the ManaBox text export to import deck sections")
        for cells in reader:
            if not cells:
                continue
            number = reader.line_num
            if len(cells) != len(keys):
                raise DeckParseError(f"Wrong number of ManaBox fields on line {number}")
            row = dict(zip(keys, cells, strict=True))
            if "bindername" in row:
                kind = row["bindertype"].strip().casefold()
                current = (kind, row["bindername"])
                if kind not in {"binder", "list", "deck"} or not current[1].strip() or group not in (None, current):
                    raise DeckParseError("Export one ManaBox binder, list or deck at a time")
                group = current
            row = {key: value.strip() for key, value in row.items()}
            title, count = row["name"], row["quantity"]
            if not title or len(title) > 200 or not title.isprintable():
                raise DeckParseError(f"Invalid ManaBox card name on line {number}")
            if not re.fullmatch(r"[1-9][0-9]{0,4}", count):
                raise DeckParseError(f"Invalid ManaBox quantity on line {number}")
            total += int(count)
            if total > 10_000 or len(entries) >= 2_000:
                raise DeckParseError("ManaBox import exceeds 2,000 entries or 10,000 cards")
            entries.append(DeckEntry(title, int(count), printing=_manabox_printing(row, number)))
    except csv.Error as exc:
        raise DeckParseError(f"Malformed ManaBox CSV on line {reader.line_num}") from exc
    if not entries:
        raise DeckParseError("The ManaBox CSV contains no cards")
    return entries


def parse_archidekt(payload: object, *, source: str) -> DeckDefinition:
    if not isinstance(payload, dict) or payload.get("private") or not isinstance(payload.get("cards"), list):
        raise DeckParseError("Expected an accessible Archidekt deck with card entries")
    category_data = {
        row["name"].casefold(): row for row in (payload.get("categories") or ())
        if isinstance(row, dict) and isinstance(row.get("name"), str)
    }
    if payload.get("customCards"):
        raise DeckParseError("This Archidekt deck includes custom cards")
    entries = []
    for row in payload["cards"]:
        if not isinstance(row, dict):
            raise DeckParseError("An Archidekt card entry is malformed")
        card = row.get("card")
        if not isinstance(card, dict):
            raise DeckParseError("An Archidekt entry is missing its card")
        raw_definition = card.get("oracleCard")
        definition = raw_definition if isinstance(raw_definition, dict) else {}
        title = str(definition.get("name") or card.get("displayName") or "").strip()
        quantity = row.get("quantity")
        if not title or type(quantity) is not int or quantity < 1:
            raise DeckParseError("An Archidekt card entry is missing its name or quantity")
        categories = [name.strip() for name in (row.get("categories") or ()) if isinstance(name, str) and name.strip()]
        boards = {_BOARD_NAMES.get(_name_key(name)) for name in categories}
        included = any(
            category_data.get(name.casefold(), {}).get("includedInDeck", True)
            for name in categories
        )
        if "commander" in boards:
            board = "commander"
        elif row.get("companion") or "companion" in boards:
            board = "companion"
        elif "sideboard" in boards:
            board = "sideboard"
        elif "maybeboard" in boards or (categories and not included):
            board = "maybeboard"
        else:
            board = "mainboard"
        raw_edition = card.get("edition")
        edition = raw_edition if isinstance(raw_edition, dict) else {}
        entries.append(DeckEntry(
            title, quantity, board,
            tags=unique_preserving_order(name for name in categories if _name_key(name) not in _BOARD_NAMES),
            printing=CardPrinting.from_dict({
                "scryfall_id": card.get("uid"),
                "set_code": edition.get("editioncode"),
                "collector_number": card.get("collectorNumber"),
                "language": definition.get("lang"),
                "finish": _finish(str(row.get("modifier") or "")),
            }),
        ))
    return _make_deck(str(payload.get("name") or "Archidekt deck"), entries, source, "archidekt")


def parse_tappedout_csv(raw: str, *, source: str, name: str) -> DeckDefinition:
    reader = csv.DictReader(io.StringIO(raw))
    headers = {_name_key(column) for column in reader.fieldnames or ()}
    if not headers.intersection({"name", "card", "cardname"}) or not headers.intersection({"qty", "quantity", "amount"}):
        raise DeckParseError("Expected a TappedOut CSV with card names and quantities")
    entries = []
    for row in reader:
        fields = {_name_key(key): value.strip() for key, value in row.items() if isinstance(key, str) and isinstance(value, str)}
        title = fields.get("name") or fields.get("card") or fields.get("cardname")
        if not title:
            raise DeckParseError("A TappedOut row is missing its card name")
        quantity_text = fields.get("qty") or fields.get("quantity") or fields.get("amount") or ""
        if not quantity_text.isdecimal() or int(quantity_text) < 1:
            raise DeckParseError("A TappedOut row has an invalid quantity")
        board_key = _name_key(fields.get("board") or fields.get("section") or "mainboard")
        board = _BOARD_NAMES.get(board_key)
        if fields.get("commander", "").casefold() in {"1", "true", "yes", "commander"}:
            board = "commander"
        if board is None:
            raise DeckParseError("A TappedOut row has an unsupported board")
        edition = fields.get("setcode") or fields.get("set") or fields.get("printing")
        entries.append(DeckEntry(
            title, int(quantity_text), board,
            tags=unique_preserving_order(tag.strip() for tag in re.split(r"[,;|]", fields.get("tags", "")) if tag.strip()),
            printing=CardPrinting.from_dict({
                "scryfall_id": fields.get("scryfallid"),
                "set_code": edition if edition and re.fullmatch(r"[A-Za-z0-9]+", edition) else None,
                "collector_number": fields.get("collectornumber") or fields.get("collector"),
                "language": fields.get("language") or fields.get("lang"),
                "finish": _finish(fields.get("finish") or fields.get("foil") or ""),
            }),
        ))
    return _make_deck(name, entries, source, "tappedout")


PUBLIC_DECK_SITES = "Moxfield, Archidekt, TappedOut, MTGGoldfish, MTGTop8, or MTG.WTF"
_LABELS = {"archidekt": "Archidekt", "tappedout": "TappedOut", "mtggoldfish": "MTGGoldfish",
           "mtgtop8": "MTGTop8", "mtgwtf": "MTG.WTF"}


def _quantity(value: str) -> int:
    if not re.fullmatch(r"[1-9][0-9]{0,4}", value) or int(value) > 10000:
        raise DeckParseError("Invalid public deck quantity")
    return int(value)


class _GoldfishExport(HTMLParser):
    """Only consume the Arena copy box. Prices, recommendations and scripts are unrelated."""

    def __init__(self):
        super().__init__()
        self.reading = False
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag == "textarea":
            self.reading = "copy-paste-box" in (dict(attrs).get("class") or "").split()

    def handle_data(self, data):
        if self.reading:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == "textarea":
            self.reading = False


def parse_goldfish(raw: str, *, source: str) -> DeckDefinition:
    page = _GoldfishExport()
    page.feed(raw)
    page.close()
    lines = [line.strip() for line in "".join(page.text).splitlines() if line.strip()]
    if page.reading or "Deck" not in lines:
        raise DeckParseError("Missing MTGGoldfish export")
    if lines[0] == "About":
        lines.pop(0)
    name = lines.pop(0)[5:].strip() if lines[0].startswith("Name ") else "MTGGoldfish deck"
    total = 0
    for line in lines:
        if line in {"Commander", "Commanders", "Deck", "Sideboard", "Companion", "Maybeboard"}:
            continue
        qty, _, title = line.partition(" ")
        total += _quantity(qty)
        if not title.strip() or total > 10000:
            raise DeckParseError("Invalid MTGGoldfish card list")
    deck = parse_deck_text("\n".join(lines), name=name, source=source)
    deck.metadata["import_provider"] = "mtggoldfish"
    return deck


def _goldfish_printings(deck: DeckDefinition, raw: str) -> None:
    # The print-specific export loses board boundaries and can reorder rows.
    # Match each unambiguous row independently. Some exports omit a card.
    by_card = defaultdict(list)
    for index, line in enumerate(raw.splitlines()):
        if index >= 20000:
            return
        if not line.strip():
            continue
        qty, _, title = line.strip().partition(" ")
        if not title or not re.fullmatch(r"[1-9][0-9]{0,4}", qty):
            return
        if len(by_card) >= 10000 or len(line) > 1000:
            return
        entry = parse_deck_text(line).entries[0]
        by_card[entry.name.casefold(), entry.quantity].append(entry.printing)
    counts = Counter((e.name.casefold(), e.quantity) for e in deck.entries)
    for entry in deck.entries:
        key = entry.name.casefold(), entry.quantity
        choices = by_card[key]
        if counts[key] == 1 and len(choices) == 1 and choices[0]:
            entry.printing = choices[0]


class _DeckPage(HTMLParser):
    """Read section headings and direct card-name text from MTGTop8 or MTG.WTF."""

    def __init__(self, provider: str):
        super().__init__()
        self.top = provider == "mtgtop8"
        self.title = ""
        self.field = ""
        self.heading = ""
        self.board = None
        self.entry = False
        self.qty = self.card = ""
        self.printing = None
        self.entries = []
        self.total = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        if tag == "title":
            self.field = "title"
        elif (self.top and tag == "div" and "O14" in classes) or (not self.top and tag == "h6"):
            self.heading = ""
            self.field = "heading"
        elif tag == "div" and ("deck_line" if self.top else "card_entry") in classes:
            if self.entry:
                raise DeckParseError("Nested public deck row")
            self.entry = True
            self.qty = self.card = ""
            self.printing = None
            self.field = "qty"
        elif self.entry and self.top and tag == "span" and "L14" in classes:
            self.field = "card"
        elif self.entry and not self.top and tag == "a":
            match = re.match(r"^/card/([a-zA-Z0-9]+)/([a-zA-Z0-9-]+)/", attributes.get("href") or "")
            if match:
                self.printing = CardPrinting.from_dict({"set_code": match[1], "collector_number": match[2]})
            self.field = "card" if (attributes.get("href") or "").startswith("/card/") else ""
        elif self.entry and self.field == "card":
            self.field = ""

    def handle_data(self, data):
        if self.field:
            setattr(self, self.field, getattr(self, self.field) + data)

    def handle_endtag(self, tag):
        if self.field == "heading" and tag == ("div" if self.top else "h6"):
            label = re.sub(r"\s*\([0-9]+\)$", "", self.heading.strip()).casefold()
            label = re.sub(r"^[0-9]+\s+", "", label)
            self.board = _BOARD_NAMES.get(_name_key(label), "mainboard")
            if label in {"display commander", "display commanders", "oversized commander", "oversized", "display cards"}:
                self.board = "skip"
            elif label in {"tokens", "token"}:
                self.board = "tokens"
            self.field = ""
        elif self.entry and tag == "div":
            self.entry = False
            self.field = ""
            if self.board == "skip":
                return
            qty = _quantity(self.qty.strip())
            self.total += qty
            if not self.board or not self.card.strip() or self.total > 10000:
                raise DeckParseError("Incomplete public deck row")
            name = self.card.strip()
            if not self.top:
                # MTG.WTF shows alternate printed names as "Alias (Oracle name)".
                alias = re.fullmatch(r".+ \(([^()]+)\)", name)
                if alias:
                    name = alias[1]
            self.entries.append(DeckEntry(name, qty, self.board, printing=self.printing))
        elif tag == "title" or (self.field == "card" and tag in {"a", "span"}):
            self.field = ""


def parse_deck_page(raw: str, *, source: str, provider: str) -> DeckDefinition:
    page = _DeckPage(provider)
    page.feed(raw)
    page.close()
    if page.entry or not page.title.strip():
        raise DeckParseError("Incomplete public deck page")
    name = page.title.split(" @ mtgtop8.com")[0] if page.top else page.title.split(" - ")[0]
    return _make_deck(name.strip(), page.entries, source, provider)


def _download(host: str, endpoint: str, timeout: float, budget: HttpsFetchBudget) -> str:
    try:
        text, _ = _read_public_deck_export(
            endpoint,
            headers={
                "Accept": "application/json,text/csv,text/plain;q=0.9,*/*;q=0.1",
                "User-Agent": f"NullPriority/{__version__} public deck import",
            },
            allowed_hosts=frozenset({host, f"www.{host}"}),
            timeout=timeout, budget=budget,
        )
    except _DeckExportError as exc:
        raise DeckImportError(str(exc)) from exc
    return text


def fetch_public_deck(
    value: str, *, cache_dir: Path | None, force_refresh: bool = False, timeout: float = 20,
) -> DeckDefinition:
    identity = public_deck_source(value)
    if identity is None:
        raise ValueError(f"Enter a public {PUBLIC_DECK_SITES} deck link")
    provider, deck_id = identity
    host, route = {
        "archidekt": ("archidekt.com", f"decks/{deck_id}/"),
        "tappedout": ("tappedout.net", f"mtg-decks/{deck_id}/"),
        "mtggoldfish": ("mtggoldfish.com", f"deck/{deck_id}"),
        "mtgtop8": ("mtgtop8.com", f"event?d={deck_id}"),
        "mtgwtf": ("mtg.wtf", "deck/" + deck_id.replace("-", "/", 1)),
    }[provider]
    source = f"https://{host}/{route}"
    if provider == "mtggoldfish":
        source = f"https://www.mtggoldfish.com/deck/{deck_id}"
    cache = cache_dir / f"{provider}-{deck_id}.json" if cache_dir is not None else None
    if cache is not None and cache.is_file() and not force_refresh:
        return DeckDefinition.from_dict(json.loads(cache.read_text(encoding="utf-8")))
    budget = HttpsFetchBudget(timeout * 2 if provider in {"mtggoldfish", "tappedout", "mtgtop8"} else timeout)
    try:
        if provider == "archidekt":
            endpoint = f"https://{host}/api/decks/{deck_id}/"
            deck = parse_archidekt(json.loads(_download(host, endpoint, timeout, budget)), source=source)
        elif provider == "mtggoldfish":
            root = "https://www.mtggoldfish.com/deck"
            raw = _download(host, f"{root}/arena_download/{deck_id}", timeout, budget)
            deck = parse_goldfish(raw, source=source)
            try:
                printing_text = _download(host, f"{root}/download/{deck_id}?output=moxfield&type=paper", timeout, budget)
                _goldfish_printings(deck, printing_text)
            except (HTTPError, URLError, UnicodeError, ValueError):
                # Printing annotations are optional. The public deck itself must be complete.
                pass
        elif provider in {"mtgtop8", "mtgwtf"}:
            endpoint = f"https://www.{host}/{route}" if provider == "mtgtop8" else source
            try:
                html = _download(host, endpoint, timeout, budget)
            except HTTPError:
                raise
            except (URLError, TimeoutError):
                if endpoint == source:
                    raise
                html = _download(host, source, timeout, budget)
            deck = parse_deck_page(html, source=source, provider=provider)
        else:
            name = deck_id.replace("-", " ")
            try:
                deck = parse_tappedout_csv(_download(host, f"{source}?fmt=csv", timeout, budget), source=source, name=name)
            except DeckParseError:
                exported = _download(host, f"{source}?fmt=txt", timeout, budget)
                if exported.lstrip().startswith("<"):
                    raise DeckParseError("The deck provider returned a page instead of a text export")
                deck = parse_deck_text(exported, name=name, source=source)
                deck.metadata["import_provider"] = provider
        budget.remaining()
        if cache is not None:
            cache.parent.mkdir(parents=True, exist_ok=True)
            _write_public_deck_cache(cache, deck.to_dict(), budget)
    except (HTTPError, URLError, TimeoutError, UnicodeError, ValueError) as exc:
        label = _LABELS[provider]
        raise DeckImportError(f"Could not import this public {label} deck. Export a text list and paste it instead.") from exc
    return deck
