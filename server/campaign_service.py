"""Campaign orchestration. Only the serialized match owner supplies duel results."""
from __future__ import annotations

import asyncio
from copy import deepcopy
import secrets
from uuid import uuid4
from weakref import WeakValueDictionary

from quorune.card_programs.adapters import CardProgramSourceMismatch
from quorune.record import database_fingerprint
from quorune.runtime import BROWSER_RESUMABLE_PAUSE_KINDS

from . import campaign_match as matches
from . import campaign_state as chapter
from .campaign_content import edition
from . import campaign_store as saves
from .game_stream_routes import GameRulesBuildRequired
from .store import require_session
from .store_errors import CardSnapshotUnavailable, StoreConflict


def _require_action(action, required, optional=()):
    if (not set(required).issubset(action) or set(action) - {"op", *required, *optional}
            or any(type(action[k]) is not bool for k in optional if k in action)):
        raise chapter.CampaignError("This command does not match a campaign action.")


def _payload(current, *, issue=None):
    if issue:
        status = "interrupted"
    elif not current.state:
        status = "new"
    elif current.room:
        status = "playing" if current.game else "committed"
    else:
        status = "complete" if current.state.get("complete") else "ready"
    return {"campaign_id": current.campaign_id, "revision": current.revision, "status": status,
            "game_id": current.game, "issue": issue}


def _store_progress(store, owner, token, current, proposed, fingerprint):
    with saves.transaction(store, owner, token, current) as (_, saved, _now):
        saved.campaign_id = proposed["campaign_id"]
        saved.state = proposed
        saved.catalog_hash = fingerprint
        saved.content_version = proposed["content_version"]


def _load(runtime):
    from .campaign_content import catalog, load_content
    db = runtime.card_db
    fingerprint = database_fingerprint(db)["metadata_hash"]
    content = load_content(db)
    if (not fingerprint or content["rules"].get("id") != saves.RULES
            or content["rules"].get("life") != 40 or content["rules"].get("first_player") != "A"
            or content["rules"].get("free_mulligans") != 0 or content["rules"].get("skip_first_draw") is not True):
        raise StoreConflict("This chapter requires the current campaign catalog and duel rules.")
    return content, catalog(content), fingerprint


class CampaignService:
    def __init__(self, runtime):
        self.runtime = runtime
        self.store = runtime.store
        self._content = None
        self._prepare = asyncio.Lock()
        self._owners = WeakValueDictionary()
        self._admissions = asyncio.Semaphore(2)

    async def load(self):
        if self._content is None:
            async with self._prepare:
                if self._content is None:
                    self._content = await asyncio.to_thread(_load, self.runtime)
        return self._content

    async def get(self, owner, token):
        content, _, fingerprint = await self.load()
        current = await asyncio.to_thread(saves.read, self.store, owner, token)
        return self._view(current, content, fingerprint)

    @staticmethod
    def _view(current, content, fingerprint, issue=None):
        content = edition(content, current.content_version)
        if not issue and current.catalog_hash and current.catalog_hash != fingerprint and not current.game:
            issue = "The catalog changed. Review the same cards under the installed catalog to continue."
        if not issue and current.game_status == "aborted":
            issue = "The duel was interrupted. Resume from the same encounter without spending the expedition."
        result = _payload(current, issue=issue)
        result["state"] = chapter.view(current.state, content) if current.state else None
        return result

    async def execute(self, owner, token, campaign_id, revision, action):
        content, _, fingerprint = await self.load()
        if not isinstance(action.get("op"), str):
            raise chapter.CampaignError("Choose a campaign action.")
        # Coalesce local races. The SQLite revision check remains authoritative
        # across processes and re-authenticates after any slow deck review.
        async with self._owners.setdefault(owner, asyncio.Lock()):
            current = await asyncio.to_thread(saves.read, self.store, owner, token)
            current.check(campaign_id, revision)
            book = content if action["op"] == "new" else edition(content, current.content_version)
            issue = await self._change(current, owner, token, action, book, fingerprint)
            after = await asyncio.to_thread(saves.read, self.store, owner, token)
            return self._view(after, content, fingerprint, issue)

    async def _change(self, current, owner, token, action, content, fingerprint):
        op = action["op"]
        if op == "new":
            _require_action(action, {"starter"}, {"confirm"})
            if current.room or (current.state and not current.state["complete"] and not action.get("confirm")):
                raise StoreConflict("Finish the encounter and confirm before starting a new campaign.")
            proposed = chapter.new_campaign(content, uuid4().hex, secrets.randbits(63), action["starter"])
        elif op in ("sync", "resume"):
            _require_action(action, set(), {"restart"} if op == "resume" else ())
            return await self._reconcile(current, owner, token, action, content, fingerprint)
        else:
            if not current.state:
                raise StoreConflict("Choose a commander before taking a campaign action.")
            if current.catalog_hash != fingerprint:
                raise StoreConflict("Confirm the catalog review before changing your deck.")
            proposed = deepcopy(current.state)
            if op == "commit":
                _require_action(action, {"choice_id"}, {"assisted"})
                chapter.commit_encounter(proposed, content, action["choice_id"], assisted=action.get("assisted", False))
                async with self._admissions:
                    await matches.launch(self.runtime, owner, token, current, proposed, content, fingerprint)
                return None
            chapter.apply_action(proposed, content, action)
        if proposed == current.state:
            return None
        if op == "recruit":
            await self._admit_ally(proposed, content)
        elif op in ("new", "mentor", "save_loadout", "restore_starter", "select_loadout", "lead"):
            await matches.check(self.runtime, content, chapter.player_deck(proposed), proposed["campaign_id"])
        await asyncio.to_thread(_store_progress, self.store, owner, token, current, proposed, fingerprint)
        return None

    async def _admit_ally(self, proposed, content):
        """Validate the new ally's Field and any distinct Siege before spending a choice."""
        campaign_id = proposed["campaign_id"]
        await matches.check(self.runtime, content, proposed["loadouts"]["Field"]["deck"], campaign_id)
        if (siege := chapter.recruited_siege(proposed)) is None:
            return
        try:
            await matches.check(self.runtime, content, siege, campaign_id)
        except (ValueError, CardProgramSourceMismatch, KeyError) as exc:
            if proposed["selected"] == "Siege":
                raise StoreConflict("Siege failed review. No ally was recruited. Try the full Field kit.") from exc
            chapter.drop_bridge(proposed, content)

    async def _refresh(self, original, owner, token):
        """The game result may change while we wait. It must still be the same game and save."""
        updated = await asyncio.to_thread(saves.read, self.store, owner, token)
        updated.check(original.campaign_id, original.revision)
        if (updated.room, updated.game) != (original.room, original.game):
            raise StoreConflict("The active encounter changed. Reopen the campaign.")
        return updated

    async def _reconcile(self, current, owner, token, action, content, fingerprint):
        restart = action.get("restart", False)
        changed = current.catalog_hash != fingerprint
        if not current.state:
            return None
        if not current.room:
            if changed and restart:
                await self._recheck(current, content)
                await asyncio.to_thread(_store_progress, self.store, owner, token, current, current.state, fingerprint)
            return None
        if current.rules != saves.RULES:
            raise StoreConflict("This encounter needs its original duel rules. Your save is unchanged.")
        needs_retirement = False
        if current.game and not current.result and current.game_status != "aborted":
            issue = await self._match_status(current, owner, token)
            current = await self._refresh(current, owner, token)
            if not current.result and current.game_status == "complete":
                raise StoreConflict("This finished game needs its result recovered. It cannot be replayed.")
            if not current.result:
                # Keep using the match's pinned catalog whenever it can still
                # be opened. A new installed catalog is not a reason to abort.
                if not issue or not restart:
                    return issue
                needs_retirement = current.game_status != "aborted"
        if current.result:
            await asyncio.to_thread(saves.settle, self.store, owner, token, current, content)
            return None
        if action["op"] == "sync":
            return None
        if (changed or current.game) and not restart:
            raise StoreConflict("Confirm the restart from the locked encounter.")
        async with self._admissions:
            if changed:
                await self._recheck(current, content)
            checked = await matches.prepare(self.runtime, current.campaign_id, current.state, content)
            if needs_retirement:
                await self._retire(current, owner, token)
                current = await self._refresh(current, owner, token)
                if current.result or current.game_status != "aborted":
                    raise StoreConflict("The game changed before the restart. Check its outcome.")
            await matches.launch(self.runtime, owner, token, current, deepcopy(current.state), content,
                                 fingerprint, checked=checked)
        return None

    async def _recheck(self, current, content):
        from .campaign_content import validate_deck
        chapter.view(current.state, content)
        checked = set()
        for deck in chapter.saved_decks(current.state):
            key = saves.encode(deck)
            if key not in checked:
                await asyncio.to_thread(validate_deck, self.runtime.card_db, content, deck)
                checked.add(key)

    async def _match_status(self, current, owner, token):
        try:
            life = await self.runtime.game_summary(current.game, owner, token=token)
        except CardSnapshotUnavailable:
            return "The earlier card catalog is unavailable. Review both decks to restart this encounter."
        except GameRulesBuildRequired:
            return "The game rules changed. Restart this encounter with the same decks and seed."
        if life["status"] == "paused":
            reason = (life.get("pause_reason") or {}).get("kind")
            if reason not in BROWSER_RESUMABLE_PAUSE_KINDS:
                return "The rules engine paused play. Restart this encounter without losing progress."
        return None

    async def _retire(self, current, owner, token):
        def admit():
            with self.store._connection() as db:
                require_session(db, owner, token)
                if not db.execute("""
                    SELECT 1 FROM campaign_saves s JOIN games g ON g.room_id=s.current_room
                    WHERE s.owner=? AND s.campaign_id=? AND s.current=1 AND s.revision=?
                    AND g.game_id=? AND g.status IN ('active','paused')
                """, (owner, current.campaign_id, current.revision, current.game)).fetchone():
                    raise StoreConflict("This encounter has already changed.")
        await self.runtime.abandon_game(current.game, "Restart interrupted campaign encounter",
                                        admit=admit, missing_catalog_restart=True)
