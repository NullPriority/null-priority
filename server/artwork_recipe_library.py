"""Private saved tools and scoped deck recipes for the artwork studio."""

from __future__ import annotations

from dataclasses import dataclass
import json
from time import time
from typing import Annotated, Callable, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends
from pydantic import StringConstraints

from quorune.card_printing import CardPrinting

from . import artwork_type_policy as typography
from .deck_artwork import ArtworkConflict, ArtworkDeck, ArtworkNotFound, ArtworkStore, checked_theme_brief, recipe_destination, recipe_item
from .request_auth import HexId32, Sha256Hex, StrictModel, _csrf, private_json

def _public_face(item: str, **fields) -> dict:
    oracle, number = recipe_destination(item)
    return {"oracle": oracle, **({"copy_number": number} if number is not None else {}), **fields}


RECIPE_SCHEMA = """
CREATE TABLE IF NOT EXISTS art_recipe_ingredients (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL, category TEXT NOT NULL, direction TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS art_recipe_ingredient_owner ON art_recipe_ingredients(owner);
CREATE TABLE IF NOT EXISTS art_saved_recipes (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL, brief TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS art_saved_recipe_owner ON art_saved_recipes(owner);
CREATE TABLE IF NOT EXISTS art_creator_templates (
  recipe TEXT PRIMARY KEY REFERENCES art_saved_recipes(id) ON DELETE CASCADE,
  creator TEXT NOT NULL, example TEXT NOT NULL, public INTEGER NOT NULL CHECK(public IN (0,1)), preview BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS art_creator_public ON art_creator_templates(public);
CREATE TABLE IF NOT EXISTS art_deck_recipe_assignments (
  owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL, scope TEXT NOT NULL,
  name TEXT NOT NULL, brief TEXT NOT NULL, sample TEXT,
  PRIMARY KEY(owner, deck, digest, scope)
);
CREATE TABLE IF NOT EXISTS art_recipe_runs (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL,
  scope TEXT NOT NULL, brief TEXT NOT NULL, lease TEXT, lease_until REAL, stopped INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS art_recipe_run_deck ON art_recipe_runs(owner,deck,digest);
CREATE TABLE IF NOT EXISTS art_recipe_run_faces (
  run TEXT NOT NULL REFERENCES art_recipe_runs(id) ON DELETE CASCADE, oracle TEXT NOT NULL, face INTEGER NOT NULL,
  candidate TEXT, state TEXT NOT NULL DEFAULT 'waiting',
  PRIMARY KEY(run, oracle, face)
);
CREATE TABLE IF NOT EXISTS art_recipe_run_inputs (
  run TEXT NOT NULL REFERENCES art_recipe_runs(id) ON DELETE CASCADE,
  item TEXT NOT NULL, input TEXT NOT NULL,
  PRIMARY KEY(run, item)
);
CREATE TABLE IF NOT EXISTS art_recipe_run_printings (
  run TEXT NOT NULL REFERENCES art_recipe_runs(id) ON DELETE CASCADE,
  oracle TEXT NOT NULL, face INTEGER NOT NULL, specification TEXT NOT NULL,
  PRIMARY KEY(run, oracle, face)
);
"""
IngredientCategory = Literal["medium", "composition", "frame", "panel", "lettering", "overlap", "palette", "lighting", "surface"]
RecipeScope = Literal["all", "creatures", "lands", "spells", "artifacts", "enchantments", "tokens"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Identifier = HexId32
Brief = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class IngredientRequest(StrictModel):
    name: Name
    category: IngredientCategory
    direction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class SavedRecipeRequest(StrictModel):
    name: Name
    brief: Brief


class RecipeAssignmentRequest(SavedRecipeRequest):
    deck_revision: Sha256Hex
    scope: RecipeScope
    sample: Identifier | None = None


def recipe_matches(scope: RecipeScope, type_line: str) -> bool:
    types = type_line.partition("—")[0].lower().split()
    return {
        "all": True,
        "creatures": "creature" in types and "token" not in types,
        "lands": "land" in types,
        "spells": "instant" in types or "sorcery" in types,
        "artifacts": "artifact" in types and "creature" not in types and "token" not in types,
        "enchantments": "enchantment" in types and "creature" not in types and "token" not in types,
        "tokens": "token" in types,
    }[scope]


class ArtworkAlreadyCovered(ArtworkConflict):
    """The destination gained art while waiting for a worker."""


@dataclass(frozen=True)
class MissingArtwork:
    """Match saved destinations independent of a proposed recipe or base printing."""

    copies: dict[str, int]
    shared: set[str]

    def _key(self, oracle, face):
        return oracle, 0 if oracle in self.shared else face

    def covered(self, db, deck, faces):
        # Restrict the worker's last check to the Oracle being reserved.
        requested = recipe_destination(faces[0][0])[0] if len(faces) == 1 else None
        rows = db.execute("""
            SELECT f.oracle, f.face, NULL AS number
              FROM art_profiles p JOIN art_revision_faces f ON f.revision=p.selected
             WHERE (p.owner,p.deck,p.digest)=(?1,?2,?3) AND (?5 IS NULL OR f.oracle=?5)
            UNION ALL
            SELECT f.oracle, f.face, f.copy_number
              FROM art_profiles p JOIN art_revision_copy_faces f ON f.revision=p.selected
             WHERE (p.owner,p.deck,p.digest)=(?1,?2,?3) AND (?5 IS NULL OR f.oracle=?5)
            UNION ALL
            SELECT c.oracle, c.face, t.copy_number
              FROM art_candidates c
              LEFT JOIN art_candidate_copy_targets t ON t.candidate=c.id
              LEFT JOIN art_candidate_presentations p ON p.candidate=c.id
              LEFT JOIN art_generation_progress g ON g.candidate=c.id
             WHERE (c.owner,c.deck,c.digest)=(?1,?2,?3) AND (?5 IS NULL OR c.oracle=?5) AND (
                   (c.status='pending' AND g.expires_at>?4)
                OR (c.asset IS NOT NULL AND (
                       c.approved OR (c.status='failed' AND g.failure IS NOT NULL
                                      AND c.origin IN ('generation','feedback'))
                    OR (c.status='ready' AND p.kind='full_card'
                        AND NOT EXISTS(SELECT 1 FROM art_overart_blanks b WHERE b.candidate=c.id)
                        AND NOT EXISTS(SELECT 1 FROM art_overart_sources s WHERE s.candidate=c.id))
                ))
             )
        """, (*deck.key, time(), requested))
        occupied = {}
        for oracle, face, number in rows:
            occupied.setdefault(self._key(oracle, face), set()).add(number)
        covered = set()
        for item, face in faces:
            oracle, number = recipe_destination(item)
            slots = occupied.get(self._key(oracle, face), set())
            if None in slots or number in slots or (number is None and len(slots) >= self.copies[oracle]):
                covered.add((item, face))
        return covered


@dataclass(frozen=True)
class ArtworkRecipeLibrary:
    store: ArtworkStore

    def read(self, deck: ArtworkDeck) -> dict:
        with self.store.connection() as db:
            ingredients = [dict(row) for row in db.execute(
                "SELECT id,name,category,direction FROM art_recipe_ingredients WHERE owner=? ORDER BY name,id",
                (deck.owner,),
            )]
            recipes = [dict(row) for row in db.execute(
                "SELECT id,name,brief FROM art_saved_recipes WHERE owner=? ORDER BY name,id", (deck.owner,),
            )]
            assignments = [dict(row) for row in db.execute(
                "SELECT scope,name,brief,sample FROM art_deck_recipe_assignments "
                "WHERE (owner,deck,digest)=(?,?,?) ORDER BY scope", deck.key,
            )]
        return {"ingredients": ingredients, "recipes": recipes, "assignments": assignments}

    def ingredient(self, deck: ArtworkDeck, request: IngredientRequest) -> str:
        with self.store.connection(write=True) as db:
            identifier = uuid4().hex
            db.execute("INSERT INTO art_recipe_ingredients VALUES (?,?,?,?,?)",
                       (identifier, deck.owner, request.name, request.category, " ".join(request.direction.split())))
        return identifier

    def recipe(self, deck: ArtworkDeck, request: SavedRecipeRequest) -> str:
        brief = checked_theme_brief(request.brief)
        with self.store.connection(write=True) as db:
            identifier = uuid4().hex
            db.execute("INSERT INTO art_saved_recipes VALUES (?,?,?,?)", (identifier, deck.owner, request.name, brief))
        return identifier

    def assign(self, deck: ArtworkDeck, request: RecipeAssignmentRequest) -> None:
        if request.deck_revision != deck.digest:
            raise ArtworkConflict("The deck revision changed. Reopen the artwork workspace.")
        brief = checked_theme_brief(request.brief)
        with self.store.connection(write=True) as db:
            if request.sample:
                row = self.store._candidate(db, deck, request.sample)
                if row["status"] != "ready" or not row["approved"]:
                    raise ArtworkConflict("Approve the sample draft before using it for the deck.")
            db.execute(
                """INSERT INTO art_deck_recipe_assignments VALUES (?,?,?,?,?,?,?)
                   ON CONFLICT(owner,deck,digest,scope) DO UPDATE SET
                     name=excluded.name,brief=excluded.brief,sample=excluded.sample""",
                (*deck.key, request.scope, request.name, brief, request.sample),
            )

    def assignments(self, deck: ArtworkDeck) -> list[dict]:
        return self.read(deck)["assignments"]

    def current_run(self, db, deck: ArtworkDeck):
        return db.execute("SELECT * FROM art_recipe_runs WHERE (owner,deck,digest)=(?,?,?) "
                          "ORDER BY rowid DESC LIMIT 1", deck.key).fetchone()

    def queue_status(self, deck: ArtworkDeck) -> dict | None:
        with self.store.connection() as db:
            run = self.current_run(db, deck)
            if run is None:
                return None
            counts = {row["state"]: row["amount"] for row in db.execute(
                "SELECT state, COUNT(*) AS amount FROM art_recipe_run_faces WHERE run=? GROUP BY state", (run["id"],),
            )}
            faces = [_public_face(row["oracle"], face=row["face"], state=row["state"], candidate=row["candidate"])
                     for row in db.execute(
                "SELECT oracle, face, state, candidate FROM art_recipe_run_faces WHERE run=? ORDER BY rowid", (run["id"],),
            )]
            leased = bool(run["lease"] and run["lease_until"] > time())
            return {"id": run["id"], "scope": run["scope"], "counts": counts, "faces": faces,
                    "active": leased and not bool(run["stopped"]), "stopping": leased and bool(run["stopped"])}

    def preview(self, deck: ArtworkDeck, faces: list[tuple[str, int]], brief: str,
                sources: dict[tuple[str, int], CardPrinting], shared: set[str], *,
                missing: MissingArtwork | None = None) -> dict:
        """Use the queue planner without acquiring a lease or dispatching a render."""
        with self.store.connection() as db:
            rows = self._plan(db, deck, faces, brief, sources, shared, "", brief, missing)
        return {"faces": [_public_face(oracle, face=face, state=state,
                                       **({"candidate": candidate} if candidate else {}))
                          for _, oracle, face, candidate, state in rows]}

    def _plan(self, db, deck, faces, brief, source_printings, shared_prints, run, selected_recipe, missing=None):
        if missing is not None:
            covered = missing.covered(db, deck, faces)
            return [(run, item, face, None, "skipped" if (item, face) in covered else "waiting")
                    for item, face in faces]
        matching = set()
        drafts = {}
        shared = shared_prints or set()
        if selected_recipe is not None:
            drafts, changed = self.store.ready_recipe_drafts(db, deck, brief, source_printings or {})
            matches = typography.cache_filter(db, deck, brief)
            matching = self.store.matching_recipe_faces(db, deck, brief) - changed
            for row in db.execute("""
                SELECT f.oracle, f.face, f.copy_number, f.asset
                FROM art_profiles p JOIN art_revision_copy_faces f ON f.revision=p.selected
                WHERE (p.owner,p.deck,p.digest)=(?,?,?) AND f.recipe_brief=?
            """, (*deck.key, brief)):
                if not matches(row["asset"]):
                    continue
                key = (recipe_item(row["oracle"], row["copy_number"]), row["face"])
                printing = (source_printings or {}).get(key)
                if not printing or db.execute("""
                    SELECT 1 FROM art_candidates c JOIN art_candidate_source_printings s ON s.candidate=c.id
                    WHERE (c.owner,c.deck,c.digest,c.oracle,c.face,c.asset)=(?,?,?,?,?,?) AND s.specification=?
                """, (*deck.key, row["oracle"], row["face"], row["asset"], json.dumps(printing.to_dict()))).fetchone():
                    matching.add(key)
            changed_prints = {oracle for oracle, _ in changed if oracle in shared}
            matching = {key for key in matching if key[0] not in changed_prints}
        applied_prints = {oracle for oracle, _ in matching if oracle in shared}
        alternate_drafts = {oracle: (face, candidate) for (oracle, face), candidate in drafts.items() if oracle in shared}
        pending = {(recipe_item(row["oracle"], row["copy_number"]), row["face"]) for row in db.execute("""
            SELECT c.oracle, c.face, t.copy_number FROM art_candidates c
            LEFT JOIN art_candidate_copy_targets t ON t.candidate=c.id
            WHERE (c.owner,c.deck,c.digest)=(?,?,?) AND c.status='pending'
        """, deck.key)} if selected_recipe else set()
        busy_shared = {oracle for oracle, _ in pending if oracle in shared}
        planned = []
        for oracle, face in faces:
            key = (oracle, face)
            candidate = drafts.get(key)
            if key in matching or oracle in applied_prints or key in pending or oracle in busy_shared:
                planned.append((run, oracle, face, None, "skipped"))
                continue
            if not candidate and key not in (source_printings or {}) and oracle in alternate_drafts:
                # Keep the exact face ID of drafts created before the rail grouped shared prints.
                face, candidate = alternate_drafts[oracle]
            planned.append((run, oracle, face, candidate, "ready" if candidate else "waiting"))
        return planned

    def queue(self, deck: ArtworkDeck, scope: RecipeScope, faces: list[tuple[str, int]], *,
              selected_recipe: str | None = None,
              source_printings: dict[tuple[str, int], CardPrinting] | None = None,
              shared_prints: set[str] | None = None,
              missing: MissingArtwork | None = None) -> tuple[str, str | None]:
        if missing is not None and not selected_recipe:
            raise ArtworkConflict("Choose a recipe for the missing cards.")
        self.expire_if_needed(deck)
        with self.store.connection(write=True) as db:
            existing = self.current_run(db, deck)
            if existing and existing["lease"] and existing["lease_until"] > time():
                raise ArtworkConflict("A recipe batch is already running or finishing.")
            assignment = db.execute(
                "SELECT brief FROM art_deck_recipe_assignments WHERE (owner,deck,digest,scope)=(?,?,?,?)",
                (*deck.key, scope),
            ).fetchone()
            if assignment is None and selected_recipe is None:
                raise ArtworkConflict("Save a recipe for this deck group first.")
            brief = selected_recipe if selected_recipe is not None else assignment["brief"]
            lease = uuid4().hex
            profile = typography.recipe_profile(brief, typography.current(db, deck)).model_dump_json()
            if (selected_recipe is None and existing and existing["scope"] == scope and existing["brief"] == brief
                    and db.execute("SELECT 1 FROM art_run_typography WHERE run=? AND profile=?",
                                   (existing["id"], profile)).fetchone()):
                prior = db.execute(
                    "SELECT 1 FROM art_recipe_run_faces WHERE run=? AND state IN ('waiting','failed','working')",
                    (existing["id"],),
                ).fetchone()
                if prior is None:
                    raise ArtworkConflict("This recipe is already finished for the group.")
                run = existing["id"]
                db.execute("UPDATE art_recipe_run_faces SET state='waiting' WHERE run=? AND state IN ('working','failed')", (run,))
                db.execute("UPDATE art_recipe_runs SET lease=?,lease_until=?,stopped=0 WHERE id=?",
                           (lease, time() + 600, run))
                return run, lease
            if not faces or len(faces) > 512:
                raise ArtworkConflict("Choose a group with 1 to 512 available card faces.")
            run = uuid4().hex
            planned = self._plan(db, deck, faces, brief, source_printings, shared_prints, run, selected_recipe, missing)
            if all(row[-1] != "waiting" for row in planned):
                lease = None
            db.execute("INSERT INTO art_recipe_runs VALUES(?,?,?,?,?,?,?,?,0)",
                       (run, *deck.key, scope, brief, lease, time() + 600 if lease else None))
            db.execute("INSERT INTO art_run_typography VALUES(?,?)", (run, profile))
            db.executemany("INSERT INTO art_recipe_run_faces(run,oracle,face,candidate,state) VALUES (?,?,?,?,?)", planned)
            if source_printings:
                db.executemany("INSERT INTO art_recipe_run_printings VALUES (?,?,?,?)", [
                    (run, oracle, face, json.dumps(printing.to_dict())) for (oracle, face), printing in source_printings.items()
                ])
            return run, lease

    def queue_items(self, db, deck: ArtworkDeck, items: dict[str, str], *, replace_run: bool) -> tuple[str, str | None]:
        """Queue independent recipe inputs, preserving the active run during an individual retry."""
        current = self.current_run(db, deck)
        leased = current is not None and current["lease"] and current["lease_until"] > time()
        if leased and (replace_run or current["stopped"]):
            raise ArtworkConflict("A recipe batch is already running or finishing.")
        if replace_run or current is None:
            if current is not None:
                db.execute("DELETE FROM art_recipe_runs WHERE id=?", (current["id"],))
            run = uuid4().hex
            db.execute("INSERT INTO art_recipe_runs (id,owner,deck,digest,scope,brief) VALUES(?,?,?,?,?,?)",
                       (run, *deck.key, "all", ""))
        else:
            run = current["id"]
            if not leased:
                db.execute("UPDATE art_recipe_run_faces SET state='interrupted' WHERE run=? AND state='working'", (run,))
                db.execute("UPDATE art_recipe_run_faces SET state='cancelled' WHERE run=? AND state='waiting'", (run,))
        for item, inputs in items.items():
            cursor = db.execute(
                """INSERT INTO art_recipe_run_faces (run,oracle,face) VALUES (?,?,0)
                   ON CONFLICT(run,oracle,face) DO UPDATE SET state='waiting',candidate=NULL
                   WHERE state NOT IN ('waiting','working')""", (run, item),
            )
            if not cursor.rowcount:
                raise ArtworkConflict("This template is already queued.")
            db.execute("INSERT OR REPLACE INTO art_recipe_run_inputs VALUES (?,?,?)", (run, item, inputs))
        if leased:
            return run, None
        lease = uuid4().hex
        db.execute("UPDATE art_recipe_runs SET lease=?,lease_until=?,stopped=0 WHERE id=?",
                   (lease, time() + 600, run))
        return run, lease

    def item_input(self, run: str, item: str) -> str:
        with self.store.connection() as db:
            return db.execute("SELECT input FROM art_recipe_run_inputs WHERE (run,item)=(?,?)",
                              (run, item)).fetchone()["input"]

    @staticmethod
    def item_run_active(db, run: str, lease: str) -> bool:
        return db.execute("SELECT 1 FROM art_recipe_runs WHERE id=? AND lease=? AND stopped=0 AND lease_until>?",
                          (run, lease, time())).fetchone() is not None

    @staticmethod
    def settle_item(db, run: str, lease: str, item: str, face: int, candidate: str | None, state: str) -> None:
        db.execute("UPDATE art_recipe_run_faces SET state=?,candidate=? WHERE (run,oracle,face)=(?,?,?) "
                   "AND EXISTS(SELECT 1 FROM art_recipe_runs WHERE id=? AND lease=?)",
                   (state, candidate, run, item, face, run, lease))

    def release_if_idle(self, run: str, lease: str) -> bool:
        with self.store.connection(write=True) as db:
            if self.item_run_active(db, run, lease) and db.execute(
                "SELECT 1 FROM art_recipe_run_faces WHERE run=? AND state='waiting'", (run,),
            ).fetchone():
                return False
            db.execute("UPDATE art_recipe_runs SET lease=NULL,lease_until=NULL WHERE id=? AND lease=?", (run, lease))
            return True

    def source_printing(self, run: str, oracle: str, face: int) -> CardPrinting | None:
        with self.store.connection() as db:
            row = db.execute("SELECT specification FROM art_recipe_run_printings WHERE (run,oracle,face)=(?,?,?)",
                             (run, oracle, face)).fetchone()
        return CardPrinting.from_dict(json.loads(row["specification"])) if row else None

    def expire_if_needed(self, deck: ArtworkDeck) -> None:
        with self.store.connection(write=True) as db:
            run = self.current_run(db, deck)
            if run and run["lease"] and run["lease_until"] <= time():
                db.execute("UPDATE art_recipe_runs SET lease=NULL,lease_until=NULL WHERE id=?", (run["id"],))
                db.execute("UPDATE art_recipe_run_faces SET state='failed' WHERE run=? AND state='working'", (run["id"],))

    def next_face(self, deck: ArtworkDeck, run: str, lease: str) -> tuple[str, str, int] | None:
        with self.store.connection(write=True) as db:
            current = self.current_run(db, deck)
            if (not current or (current["id"], current["lease"], current["stopped"]) != (run, lease, 0)
                    or not current["lease_until"] or current["lease_until"] <= time()):
                return None
            row = db.execute("SELECT oracle,face FROM art_recipe_run_faces WHERE run=? AND state='waiting' "
                             "ORDER BY rowid LIMIT 1", (run,)).fetchone()
            if row is None:
                return None
            db.execute("UPDATE art_recipe_runs SET lease_until=? WHERE id=?", (time() + 600, run))
            db.execute("UPDATE art_recipe_run_faces SET state='working' WHERE (run,oracle,face)=(?,?,?)",
                       (run, row["oracle"], row["face"]))
            return current["brief"], row["oracle"], row["face"]

    def require_missing(self, missing, deck, run, lease, item, face, db):
        """Use the same write transaction that reserves the pending render."""
        if not self.item_run_active(db, run, lease):
            raise ArtworkConflict("This recipe run is no longer active.")
        if missing.covered(db, deck, [(item, face)]):
            raise ArtworkAlreadyCovered("This card already has artwork or a pending render.")

    def settle_face(self, run: str, lease: str, oracle: str, face: int, candidate: str | None, ok: bool,
                    *, skipped: bool = False) -> None:
        state = "skipped" if skipped else "ready" if ok else "failed"
        with self.store.connection(write=True) as db:
            self.settle_item(db, run, lease, oracle, face, candidate, state)

    def stop(self, deck: ArtworkDeck, *, cancel_waiting: bool = False,
             expected: tuple[str, str] | None = None) -> None:
        with self.store.connection(write=True) as db:
            current = self.current_run(db, deck)
            if current and (expected is None or (current["id"], current["lease"]) == expected):
                db.execute("UPDATE art_recipe_runs SET stopped=1 WHERE id=?", (current["id"],))
                if cancel_waiting:
                    db.execute("UPDATE art_recipe_run_faces SET state='cancelled' WHERE run=? AND state='waiting'",
                               (current["id"],))

    def renew(self, run: str, lease: str) -> bool:
        with self.store.connection(write=True) as db:
            return bool(db.execute(
                "UPDATE art_recipe_runs SET lease_until=? WHERE id=? AND lease=? AND lease_until>?",
                (time() + 600, run, lease, time()),
            ).rowcount)

    def release(self, run: str, lease: str) -> None:
        with self.store.connection(write=True) as db:
            db.execute("UPDATE art_recipe_runs SET lease=NULL,lease_until=NULL WHERE id=? AND lease=?", (run, lease))

    def remove(self, deck: ArtworkDeck, kind: Literal["ingredients", "recipes"], item: str) -> None:
        with self.store.connection(write=True) as db:
            query = ("DELETE FROM art_recipe_ingredients WHERE owner=? AND id=?" if kind == "ingredients"
                     else "DELETE FROM art_saved_recipes WHERE owner=? AND id=?")
            if db.execute(query, (deck.owner, item)).rowcount != 1:
                raise ArtworkNotFound("This saved item is unavailable.")


def register_recipe_library(router: APIRouter, store: ArtworkStore, owned_deck: Callable) -> None:
    library = ArtworkRecipeLibrary(store)
    write = [Depends(_csrf)]

    @router.get("/recipes")
    def read(owned=Depends(owned_deck)):
        return private_json(library.read(owned.key))

    @router.post("/recipes/ingredients", dependencies=write)
    def add_ingredient(body: IngredientRequest, owned=Depends(owned_deck)):
        identifier = library.ingredient(owned.key, body)
        return private_json({**library.read(owned.key), "created_ingredient": identifier}, status=201)

    @router.post("/recipes/saved", dependencies=write)
    def save_recipe(body: SavedRecipeRequest, owned=Depends(owned_deck)):
        try:
            library.recipe(owned.key, body)
        except ValueError as exc:
            return private_json({"detail": str(exc)}, status=422)
        return private_json(library.read(owned.key), status=201)

    @router.put("/recipes/assignment", dependencies=write)
    def assign_recipe(body: RecipeAssignmentRequest, owned=Depends(owned_deck)):
        try:
            library.assign(owned.key, body)
        except ValueError as exc:
            if isinstance(exc, (ArtworkConflict, ArtworkNotFound)):
                raise
            return private_json({"detail": str(exc)}, status=422)
        return private_json(library.read(owned.key))

    @router.delete("/recipes/{kind}/{item}", dependencies=write)
    def remove_item(kind: Literal["ingredients", "recipes"], item: Identifier, owned=Depends(owned_deck)):
        library.remove(owned.key, kind, item)
        return private_json(library.read(owned.key))
