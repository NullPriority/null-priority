"""Resolve accessory token variants from the pinned catalog's relationships."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any, Sequence

from quorune.carddb import CardDatabase, CardRecord, file_sha256
from quorune.deck import DeckDefinition, DeckEntry
from quorune.util import iter_jsonl, normalize_card_name

if TYPE_CHECKING:
    from .data import CardImageCache


_TOKEN_LAYOUTS = {"token", "double_faced_token"}
_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


@dataclass(frozen=True, slots=True)
class TokenLink:
    printing_id: str
    name: str
    type_line: str


def _links(card: dict[str, Any]) -> tuple[TokenLink, ...]:
    return tuple(
        TokenLink(part["id"], part["name"], part["type_line"])
        for part in card.get("all_parts", ())
        if part.get("component") == "token"
        and _UUID.fullmatch(str(part.get("id") or ""))
        and isinstance(part.get("name"), str)
        and isinstance(part.get("type_line"), str)
        and (part["type_line"] == "Token" or part["type_line"].startswith("Token "))
    )


@lru_cache(maxsize=2)
def _token_index(source: str, expected_sha: str):
    path = Path(source)
    try:
        if not path.is_file() or file_sha256(path) != expected_sha:
            return {}, {}, {}
        parts, exact, by_type = {}, {}, {}
        for card in iter_jsonl(path):
            oracle = card.get("oracle_id")
            if not oracle:
                continue
            if card.get("layout") in _TOKEN_LAYOUTS:
                name = card.get("name")
                type_line = card.get("type_line")
                if isinstance(name, str) and isinstance(type_line, str):
                    by_type.setdefault((name, type_line), set()).add(oracle)
                if printing := card.get("id"):
                    exact[printing] = oracle
            elif linked := _links(card):
                parts[oracle] = linked
        return parts, exact, by_type
    except (OSError, ValueError):
        return {}, {}, {}


def resolve_saved_deck_card(database: CardDatabase, entry: DeckEntry) -> CardRecord | None:
    from _quorune_rules_native import resolve_saved_deck_card as resolve_native

    return resolve_native(database, entry, normalize_card_name(entry.name))


async def bind_saved_artwork_tokens(
    database: CardDatabase, entries: list[DeckEntry], images: CardImageCache,
) -> list[DeckEntry]:
    """Recover legacy token IDs from their exact saved printings for artwork only."""
    tokens = [index for index, entry in enumerate(entries)
              if entry.board == "tokens" and not entry.token_oracle_id and entry.printing is not None]
    if not tokens:
        return entries

    def unresolved():
        return [index for index in tokens if resolve_saved_deck_card(database, entries[index]) is None]

    async def bind(index: int) -> tuple[int, DeckEntry]:
        entry = entries[index]
        printing = entry.printing
        assert printing is not None
        provider_id = printing.provider_id or ""
        if not printing.scryfall_id and _UUID.fullmatch(provider_id):
            printing = replace(printing, scryfall_id=provider_id)
        try:
            oracle = await images.oracle_for_printing(printing)
        except (KeyError, OSError, ValueError):
            return index, entry
        pinned = replace(entry, token_oracle_id=oracle)
        card = await asyncio.to_thread(resolve_saved_deck_card, database, pinned)
        return index, pinned if card is not None else entry

    missing = await asyncio.to_thread(unresolved)
    if not missing:
        return entries
    repaired = list(entries)
    for index, entry in await asyncio.gather(*(bind(index) for index in missing)):
        repaired[index] = entry
    return repaired


def saved_deck_artwork_faces(database: CardDatabase, entries: Sequence[DeckEntry]) -> list[dict]:
    from _quorune_rules_native import saved_deck_artwork_faces as artwork_faces_native

    return artwork_faces_native(database, entries, normalize_card_name)


def project_saved_token_oracles(
    database: CardDatabase, entries: Sequence[DeckEntry], published: list[dict],
) -> None:
    from _quorune_rules_native import project_saved_token_oracles as project_tokens_native

    project_tokens_native(database, entries, published, normalize_card_name)


def _deck_token_links(database: CardDatabase, names: tuple[str, ...], bulk_dir: Path | None):
    metadata = database.metadata()
    source = metadata.get("oracle_source", "")
    digest = metadata.get("oracle_source_sha256", "")
    parts, exact, by_type = _token_index(source, digest)
    if not parts and bulk_dir is not None and source and digest:
        # A sealed catalog may have been built on a different host. Use only
        # the hash-matched copy in the configured bulk directory.
        relocated = bulk_dir / Path(source.replace("\\", "/")).name
        parts, exact, by_type = _token_index(str(relocated), digest)
    links: dict[TokenLink, set[str]] = {}
    for name in names:
        try:
            card = database.lookup(name, fuzzy=False)
        except KeyError:
            continue
        for link in parts.get(card.oracle_id) or _links(card.raw):
            links.setdefault(link, set()).add(card.name)
    return links, exact, by_type


_pinned_deck_token_links = lru_cache(maxsize=128)(_deck_token_links)


async def _related_tokens(database: CardDatabase, images: CardImageCache, names: list[str], bulk_dir: Path | None):
    names_key = tuple(sorted(set(names)))
    lookup = _pinned_deck_token_links if isinstance(database, CardDatabase) else _deck_token_links
    links, exact, by_type = await asyncio.to_thread(lookup, database, names_key, bulk_dir)
    candidates = {}
    unresolved = set()
    slots = asyncio.Semaphore(4)

    async def resolve(link: TokenLink, sources: set[str]) -> None:
        oracle = exact.get(link.printing_id)
        if oracle is None:
            variants = by_type.get((link.name, link.type_line), ())
            if len(variants) == 1:
                oracle = next(iter(variants))
            else:
                try:
                    async with slots:
                        oracle = await images.printing_oracle_id(link.printing_id)
                except (KeyError, OSError, ValueError):
                    unresolved.add(link.name)
                    return
        try:
            token = database.by_oracle_id(oracle)
        except KeyError:
            unresolved.add(link.name)
            return
        faces = [token.presentation_face(index) for index in range(len(token.faces) or 1)]
        if token.layout not in _TOKEN_LAYOUTS or not any(
            face["name"] == link.name and face["type_line"] == link.type_line for face in faces
        ):
            unresolved.add(link.name)
            return
        _, producers, _ = candidates.setdefault(token.oracle_id, (token, set(), faces))
        producers.update(sources)

    await asyncio.gather(*(resolve(link, sources) for link, sources in links.items()))
    tokens = sorted(candidates.values(), key=lambda item: (item[0].name.casefold(), item[0].oracle_id))
    return tokens, sorted(unresolved, key=str.casefold)


async def deck_tokens(database: CardDatabase, images: CardImageCache, names: list[str], card_summary, *, bulk_dir: Path | None = None):
    tokens, unresolved = await _related_tokens(database, images, names, bulk_dir)
    return {"tokens": [
        {"oracle_id": token.oracle_id, "name": token.name, "card": card_summary(token),
         "sources": sorted(sources, key=str.casefold), "faces": faces}
        for token, sources, faces in tokens
    ], "unresolved": unresolved}


async def artwork_deck_definition(
    database: CardDatabase, deck: DeckDefinition, images: CardImageCache, bulk_dir: Path | None,
) -> DeckDefinition:
    entries = await bind_saved_artwork_tokens(database, deck.entries, images)
    names = [entry.name for entry in entries if entry.board not in {"tokens", "maybeboard"}]
    tokens, _ = await _related_tokens(database, images, names, bulk_dir)
    if tokens:
        saved = await asyncio.to_thread(saved_deck_artwork_faces, database, [entry for entry in entries if entry.board == "tokens"])
        saved_oracles = {entry["oracle"] for entry in saved}
        additional = [DeckEntry(token.name, board="tokens", token_oracle_id=token.oracle_id)
                      for token, _, _ in tokens if token.oracle_id not in saved_oracles]
        if additional:
            entries = [*entries, *additional]
    return deck if entries is deck.entries else replace(deck, entries=entries)
