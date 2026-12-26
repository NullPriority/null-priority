"""Revocable, read-only views of owner-approved saved deck revisions."""

from html import escape

from fastapi import Depends, FastAPI, Path, Query
from fastapi.responses import HTMLResponse, JSONResponse, Response

from .request_auth import HEX_ID_32_PATTERN, NO_STORE, _csrf, _guest, _runtime, _translate_store_error
from .store import StoreNotFound, token_hash
from .deck_artwork_publication import shared_artwork


_BOARDS = (
    ("commander", "Commander"), ("mainboard", "Mainboard"), ("sideboard", "Sideboard"),
    ("companion", "Companion"), ("maybeboard", "Maybeboard"), ("tokens", "Tokens"),
)
_READ_ONLY_HEADERS = {
    "Cache-Control": NO_STORE,
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
}


def _shared_html(deck, artwork: list[tuple[str, str]] | None = None) -> str:
    sections = []
    for board, label in _BOARDS:
        entries = [entry for entry in deck.entries if entry.board == board]
        if not entries:
            continue
        lines = []
        for entry in entries:
            details = entry.printing.to_dict() if entry.printing else {}
            printing = " ".join(str(details[key]) for key in ("set_code", "collector_number", "language", "finish")
                                if key in details)
            notes = " · ".join(part for part in (printing, ", ".join(entry.tags)) if part)
            annotation = f"<small>{escape(notes)}</small>" if notes else ""
            lines.append(f"<li><b>{entry.quantity} ×</b><span>{escape(entry.name)}{annotation}</span></li>")
        count = sum(entry.quantity for entry in entries)
        sections.append(f"<section><h2>{label} <small>{count}</small></h2><ul>{''.join(lines)}</ul></section>")
    if artwork:
        tiles = "".join(
            f'<figure><img loading="lazy" src="?artwork={key}" alt="{escape(card)} artwork">'
            f'<figcaption>{escape(card)}</figcaption></figure>'
            for card, key in artwork
        )
        sections.insert(0, f"<details open><summary>Selected artwork ({len(artwork)})</summary><div>{tiles}</div></details>")
    name = escape(deck.name)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} · Null Priority</title>
<style>
  :root {{color-scheme:dark;font:16px system-ui,sans-serif;background:#101813;color:#f0f6ee}}
  body {{margin:0}} main {{max-width:58rem;margin:auto;padding:clamp(1rem,4vw,3rem)}}
  h1 {{margin:.25rem 0;font-size:clamp(1.55rem,5vw,2.8rem);overflow-wrap:anywhere}}
  header {{display:grid;gap:.35rem;padding-block-end:1.4rem;border-bottom:1px solid #3d5441}}
  a {{color:#c4ee9b;width:fit-content}} p {{margin:0;color:#b1c0b3}} h2 {{font-size:1rem;margin:0 0 .55rem}}
  section {{background:#19251c;border:1px solid #3d5441;border-radius:.65rem;padding:.9rem;margin-block:1rem}}
  ul {{list-style:none;padding:0;margin:0}} li {{display:grid;grid-template-columns:auto minmax(0,1fr);gap:.6rem;padding:.45rem 0}}
  li+li {{border-top:1px solid #334637}} b {{color:#c4ee9b}} small {{color:#b1c0b3}}
  li small {{display:block}} li span {{overflow-wrap:anywhere}}
  summary {{cursor:pointer;margin-block:1rem;color:#c4ee9b}}
  details div {{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,10rem),1fr));gap:1rem}}
  figure {{margin:0;max-width:15rem}} img {{width:100%;border-radius:.45rem}} figcaption {{overflow-wrap:anywhere}}
</style></head><body>
<main><header><p>Null Priority · View-only deck</p><h1>{name}</h1><a href="?download=true">Download Null Priority JSON</a></header>
{''.join(sections)}</main></body></html>"""


def register_deck_share_routes(app: FastAPI) -> None:
    @app.get("/api/v1/me/deck-editor/share/{deck_id}")
    def share_status(deck_id: str, guest=Depends(_guest), runtime=Depends(_runtime)):
        try:
            return {"active": runtime.store.deck_share_active(guest["guest_id"], deck_id)}
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc

    @app.post("/api/v1/me/deck-editor/share/{deck_id}", dependencies=[Depends(_csrf)])
    def create_share(deck_id: str, guest=Depends(_guest), runtime=Depends(_runtime)):
        try:
            token = runtime.store.update_deck_share(guest["guest_id"], deck_id, active=True)
            return {"active": True, "path": f"/shared-deck/{token}"}
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc

    @app.delete("/api/v1/me/deck-editor/share/{deck_id}", dependencies=[Depends(_csrf)])
    def revoke_share(deck_id: str, guest=Depends(_guest), runtime=Depends(_runtime)):
        try:
            runtime.store.update_deck_share(guest["guest_id"], deck_id, active=False)
            return {"active": False}
        except StoreNotFound as exc:
            raise _translate_store_error(exc) from exc

    @app.get("/shared-deck/{token}", response_class=HTMLResponse)
    def read_share(
        token: str = Path(pattern=r"^[A-Za-z0-9_-]{32}$"),
        download: bool = Query(default=False),
        artwork: str | None = Query(default=None, pattern=HEX_ID_32_PATTERN),
        runtime=Depends(_runtime),
    ):
        if artwork:
            png = shared_artwork(runtime.store, runtime.card_db, token_hash(token), image=artwork)
            if not isinstance(png, bytes):
                return Response(status_code=404, headers=_READ_ONLY_HEADERS)
            return Response(png, media_type="image/png", headers=_READ_ONLY_HEADERS)
        try:
            deck = runtime.store.shared_deck(token)
        except StoreNotFound:
            return HTMLResponse("This deck link is unavailable.", status_code=404, headers=_READ_ONLY_HEADERS)
        if download:
            return JSONResponse(
                {"format": "quorune-deck", "version": 1,
                 "deck": {"name": deck.name, "commanders": deck.commanders,
                          "entries": [entry.to_dict() for entry in deck.entries]}},
                headers={**_READ_ONLY_HEADERS, "Content-Disposition": 'attachment; filename="quorune-deck.json"'},
            )
        tiles = shared_artwork(runtime.store, runtime.card_db, token_hash(token))
        return HTMLResponse(_shared_html(deck, tiles if isinstance(tiles, list) else None), headers=_READ_ONLY_HEADERS)
