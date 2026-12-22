from __future__ import annotations

from copy import deepcopy
from typing import Any, Literal

from pydantic import Field, model_validator

from quorune import DeckLoader, parse_deck_text
from quorune.commander_pairing_model import CommanderPairingKind
from quorune.deck import DeckBoard, DeckDefinition, DeckEntry, is_moxfield_source
from quorune.deck_imports import PUBLIC_DECK_SITES, public_deck_source

from .deck_follows import SharedDeckSource
from .request_auth import StrictModel
from .store import ServerStore


class EditableDeckEntry(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(ge=1, le=2**31 - 1, strict=True)
    board: DeckBoard
    tags: list[str] = Field(default_factory=list)
    printing: dict[str, Any] | None = None


class RoomDeckChoice(StrictModel):
    """Library and catalog choices shared by human and Codex seat requests."""

    saved_deck_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    followed_deck_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    liked_deck_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    public_deck_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    precon_commander: str | None = Field(default=None, min_length=1, max_length=200)
    precon_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,120}$")

    @property
    def deck_ids(self) -> tuple[str | None, ...]:
        return self.saved_deck_id, self.followed_deck_id, self.liked_deck_id, self.public_deck_id, self.precon_id

    @property
    def is_shared(self) -> bool:
        return bool(self.followed_deck_id or self.liked_deck_id or self.public_deck_id)

    def validate_deck_choice(self, decklist: str | None, source_url: str | None, *, edited: bool = False) -> None:
        if self.precon_commander is not None and not self.precon_id:
            raise ValueError("A precon commander requires a precon")
        sources = (*self.deck_ids, (decklist or "").strip(), (source_url or "").strip(), edited)
        if sum(map(bool, sources)) != 1:
            raise ValueError("Choose a single deck source.")

    def shared_source(self, store: ServerStore, guest_id: str) -> SharedDeckSource | None:
        if self.public_deck_id:
            return store.public_deck_for_play(self.public_deck_id)
        if lineage_id := self.followed_deck_id or self.liked_deck_id:
            return store.followed_deck_for_play(guest_id, lineage_id, liked=bool(self.liked_deck_id))
        return None


class DeckRequest(RoomDeckChoice):
    name: str = Field(min_length=1, max_length=100)
    commander: str = Field(default="", max_length=200)
    commander_pairing: CommanderPairingKind | None = None
    decklist: str = Field(default="", max_length=100_000)
    import_visibility: Literal["public", "private", "session"] | None = None
    review_import: bool = Field(default=False, strict=True)
    source_url: str | None = Field(default=None, max_length=500)
    entries: list[EditableDeckEntry] | None = Field(default=None, min_length=1)
    edited_deck_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    legality_confirmation: str | None = Field(
        default=None,
        min_length=64,
        max_length=64,
        pattern=r"^[0-9a-f]{64}$",
    )

    @model_validator(mode="after")
    def validate_source(self) -> "DeckRequest":
        self.validate_deck_choice(self.decklist, self.source_url, edited=self.entries is not None)
        if self.import_visibility is not None and (any(self.deck_ids) or self.edited_deck_id):
            raise ValueError("Import visibility applies only to a new list.")
        if self.edited_deck_id is not None and self.entries is None:
            raise ValueError("An edited saved deck requires editor entries")
        if self.decklist.strip() and not self.commander.strip():
            raise ValueError("Text deck imports require a commander")
        return self


def _browser_deck_input(
    loader: DeckLoader, store: ServerStore, guest_id: str, body: DeckRequest,
    *, followed_deck: DeckDefinition | None = None, precon_deck: DeckDefinition | None = None, refresh: bool = False,
) -> DeckDefinition:
    if body.precon_id is not None:
        if precon_deck is None:
            raise ValueError("The Commander precon was not resolved for this room")
        deck = deepcopy(precon_deck)
        deck.metadata.pop("format_legality", None)
    elif body.is_shared:
        if followed_deck is None:
            raise ValueError("The shared deck was not resolved for this room")
        deck = deepcopy(followed_deck)
    elif body.saved_deck_id:
        deck = deepcopy(store.saved_deck(guest_id, body.saved_deck_id))
        deck.name = body.name.strip()
        deck.metadata.pop("format_legality", None)
    elif body.entries is not None:
        prior = store.saved_deck(guest_id, body.edited_deck_id) if body.edited_deck_id else None
        entries = [DeckEntry.from_dict(entry.model_dump()) for entry in body.entries]
        for entry in entries:
            entry.name = entry.name.strip()
            if not entry.name:
                raise ValueError("Every editor card requires a name")
            entry.tags = list(dict.fromkeys(tag.strip() for tag in entry.tags if tag.strip()))
        metadata = dict(prior.metadata) if prior else {}
        metadata.pop("format_legality", None)
        deck = DeckDefinition(
            body.name.strip(), entries, list(dict.fromkeys(entry.name for entry in entries if entry.board == "commander")),
            source=prior.source if prior else "browser-editor", metadata=metadata,
        )
        if prior and sorted(prior.commanders) == sorted(deck.commanders):
            deck.commander_pairing = prior.commander_pairing
    elif body.source_url:
        if not is_moxfield_source(body.source_url.strip()) and not public_deck_source(body.source_url):
            raise ValueError(f"Enter a public {PUBLIC_DECK_SITES} deck link")
        deck = loader.load(
            body.source_url.strip(), commander=body.commander.strip() or None, deck_name=body.name.strip(), force_refresh=refresh,
        )
    else:
        deck = parse_deck_text(
            body.decklist, name=body.name.strip(), commander=body.commander.strip(), source="browser-upload",
        )
    if not (body.source_url or "").strip():
        loader.resolve_names(deck)
    if "commander_pairing" in body.model_fields_set:
        deck.commander_pairing = body.commander_pairing
    return deck
