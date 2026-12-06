from __future__ import annotations

from dataclasses import dataclass
import re
import sqlite3
from threading import Event, Lock
from time import time
from typing import Callable
from uuid import uuid4

from quorune.carddb import CardDatabase, PrintedCardFace
from quorune.deck import DeckDefinition

from .artwork_frames import ArtworkCrop, ArtworkFrame
from .deck_artwork import ARTWORK_TEXT_LIMIT, ArtworkConflict, ArtworkDeck, ArtworkPresentation, ArtworkStore
from .deck_artwork_direction import ArtworkRole, ORIGINAL_ART, directed_subject, read_direction
from .deck_artwork_media import checked_display_name, clean_artwork_png, portrait_face_digest


_LEASE_SECONDS = 370
_MAX_FACES = 512
_MAX_ATTEMPTS = 3
DEFAULT_BATCH_REQUEST_LIMIT = _MAX_FACES
_CANCELLED_ATTEMPT = "generation_cancelled"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS art_deck_batches (
  owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL, id TEXT NOT NULL UNIQUE,
  theme TEXT NOT NULL, provider TEXT NOT NULL, started INTEGER NOT NULL DEFAULT 0,
  lease TEXT, lease_until REAL, stopping INTEGER NOT NULL DEFAULT 0, revision TEXT,
  PRIMARY KEY (owner, deck, digest)
);
CREATE TABLE IF NOT EXISTS art_deck_batch_faces (
  batch TEXT NOT NULL REFERENCES art_deck_batches(id) ON DELETE CASCADE,
  position INTEGER NOT NULL, oracle TEXT NOT NULL, face INTEGER NOT NULL, name TEXT NOT NULL,
  face_digest TEXT NOT NULL, subject TEXT NOT NULL, candidate TEXT,
  state TEXT NOT NULL DEFAULT 'waiting', attempts INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (batch, position), UNIQUE(batch, oracle, face)
);
CREATE INDEX IF NOT EXISTS art_deck_batch_faces_candidate ON art_deck_batch_faces(candidate);
CREATE TABLE IF NOT EXISTS art_deck_batch_cancellations (
  batch TEXT PRIMARY KEY REFERENCES art_deck_batches(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS art_deck_batch_sample_titles (
  batch TEXT PRIMARY KEY REFERENCES art_deck_batches(id) ON DELETE CASCADE,
  display_name TEXT
);
CREATE TABLE IF NOT EXISTS art_deck_batch_references (
  batch TEXT PRIMARY KEY REFERENCES art_deck_batches(id) ON DELETE CASCADE,
  reference TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS art_deck_batch_direction (
  batch TEXT PRIMARY KEY REFERENCES art_deck_batches(id) ON DELETE CASCADE,
  fingerprint TEXT NOT NULL
);
"""


@dataclass(frozen=True, slots=True)
class BatchFace:
    oracle: str
    face: int
    name: str
    digest: str
    subject: str
    role: ArtworkRole = "spells"
    colors: tuple[str, ...] = ()


def suggested_commander_title(theme: str, canonical: str) -> str | None:
    mapping = r"\s+as\s+" + re.escape(canonical)
    explicit = re.findall(r"(?:^|[.!?]\s+|[\r\n]+)\s*Cast\s+([^\r\n;]+?)" + mapping
                          + r"(?=[.!?](?:\s|$)|\s*$)", theme, flags=re.IGNORECASE)
    if explicit:
        titles = {row.strip().strip("\"“”") for row in explicit}
        if len(titles) != 1:
            return None
        subject = titles.pop()
    else:
        legacy = re.search(mapping + r"\s*[.!?]?\s*$", theme, re.IGNORECASE)
        if legacy is None:
            return None
        subject = re.split(r"\bwith\s+", theme[:legacy.start()], flags=re.IGNORECASE)[-1].strip().strip("\"“”")
    if any(mark in subject for mark in ";\r\n"):
        return None
    try:
        return checked_display_name(subject, canonical)
    except ValueError:
        return None


def _artwork_role(printed: PrintedCardFace, board: str) -> ArtworkRole:
    types = printed.type_line.partition("—")[0].lower().split()
    if board == "commander":
        return "commander"
    if "land" in types:
        return "resources"
    if "creature" in types or "planeswalker" in types:
        return "creatures"
    return "resources" if "artifact" in types else "spells"


def _art_direction(printed: PrintedCardFace, role: ArtworkRole) -> str:
    types = printed.type_line.partition("—")[0].lower().split()
    if role == "commander":
        direction = "An iconic portrait with a distinct silhouette and a setting that defines the deck's world."
    elif "land" in types:
        direction = "An expansive environmental scene with a distinct landmark and atmospheric depth."
    elif "artifact" in types and "creature" not in types:
        direction = "A distinctive crafted object with readable materials, detail and scale."
    elif "creature" in types or "planeswalker" in types:
        direction = "A character or creature in action, with a clear silhouette and a specific role in the scene."
    elif "instant" in types or "sorcery" in types:
        direction = "A single dramatic moment that visually communicates the action, with clear motion and contrast."
    else:
        direction = "A distinct supernatural scene with an environmental or symbolic effect."
    return (
        f"{printed.name[:76]} ({printed.type_line[:70]}). {direction} {ORIGINAL_ART}"
    )[:ARTWORK_TEXT_LIMIT]


def _with_sample_style(subject: str, sample_brief: str) -> str:
    if not sample_brief.endswith(ORIGINAL_ART):
        return subject
    # Use the scene direction without carrying over the commander's name or type.
    _, separator, brief = sample_brief.removesuffix(ORIGINAL_ART).rpartition("). ")
    if not separator or not brief.strip():
        return subject
    cue = "\nStyle only from approved commander brief: "
    remaining = ARTWORK_TEXT_LIMIT - len(subject) - len(cue)
    return subject + cue + brief.strip()[:remaining] if remaining > 0 else subject


def batch_faces(cards: CardDatabase, deck: DeckDefinition, *, require_commander: bool = True) -> list[BatchFace]:
    """Build an exact Oracle-face queue, headed by the first designated commander."""
    face_plan = []
    seen = set()
    roles = [(name, "commander") for name in deck.commanders]
    roles.extend((entry.name, entry.board) for entry in deck.entries
                 if entry.board in {"commander", "mainboard", "companion"})
    if require_commander and not deck.commanders:
        raise ArtworkConflict("Choose and save a commander before creating a themed deck batch.")
    for name, role in dict.fromkeys(roles):
        try:
            card = cards.lookup(name, fuzzy=False)
        except KeyError as exc:
            raise ArtworkConflict("A saved card is unavailable in the current catalog.") from exc
        for face in range(len(card.faces) or 1):
            key = card.oracle_id, face
            if key in seen:
                continue
            seen.add(key)
            printed = PrintedCardFace.from_view(card.presentation_face(face))
            art_role = _artwork_role(printed, role)
            face_plan.append(BatchFace(*key, printed.name, portrait_face_digest(card.oracle_id, printed),
                                       _art_direction(printed, art_role), art_role, tuple(card.color_identity)))
    if not face_plan or len(face_plan) > _MAX_FACES:
        raise ArtworkConflict("This deck has too many distinct faces for one artwork batch.")
    return face_plan


class DeckArtworkBatches:
    def __init__(self, store: ArtworkStore, *, request_limit: int = DEFAULT_BATCH_REQUEST_LIMIT):
        if type(request_limit) is not int or not 1 <= request_limit <= _MAX_FACES * _MAX_ATTEMPTS:
            raise ValueError(f"QUORUNE_ARTWORK_BATCH_REQUEST_LIMIT must be 1 through {_MAX_FACES * _MAX_ATTEMPTS}.")
        self.store = store
        self.request_limit = request_limit
        self._workers: dict[str, Event] = {}
        self._worker_lock = Lock()
        with store.connection() as db:
            db.executescript(_SCHEMA)

    @staticmethod
    def _batch(db, deck):
        return db.execute(
            """SELECT b.*, c.batch IS NOT NULL AS cancelled, COALESCE(brief.reference, '') AS reference,
                      COALESCE(direction.fingerprint, '') AS theme_direction
               FROM art_deck_batches b LEFT JOIN art_deck_batch_cancellations c ON c.batch=b.id
               LEFT JOIN art_deck_batch_references brief ON brief.batch=b.id
               LEFT JOIN art_deck_batch_direction direction ON direction.batch=b.id
               WHERE b.owner=? AND b.deck=? AND b.digest=?""",
            deck.key,
        ).fetchone()

    @staticmethod
    def _faces(db, batch):
        return db.execute("SELECT * FROM art_deck_batch_faces WHERE batch=? ORDER BY position", (batch,)).fetchall()

    def read(self, deck: ArtworkDeck) -> dict | None:
        return self.workspace(deck, None, "")["batch"]

    def workspace(self, deck: ArtworkDeck, plan: list[BatchFace] | None, provider: str) -> dict:
        with self.store.connection() as db:
            db.execute("BEGIN")
            batch = self._batch(db, deck)
            faces = self._faces(db, batch["id"]) if batch is not None else []
            profile = self.store._profile(db, deck)
            selected = profile["selected"] if profile else None
            direction_current = batch is None or batch["theme_direction"] == read_direction(db, deck).fingerprint
            active = batch is not None and batch["lease_until"] is not None and batch["lease_until"] > time()
            return {
                "batch": self._describe(db, deck, batch, faces, selected, active, direction_current)
                if batch is not None else None,
                "can_plan": plan is not None,
                "estimate": self._estimate(db, deck, plan, provider, profile, batch, faces, active,
                                           direction_current) if plan else None,
            }

    def _describe(self, db, deck, batch, faces, selected, active, direction_current):
        sample = faces[0]
        approved = self._approved_sample(db, sample) is not None
        title = self._sample_title(db, batch["id"])
        states = [sample["state"]]
        for face in faces[1:]:
            state = face["state"]
            if state not in {"ready", "running"} and not batch["revision"]:
                if self._has_retained(db, deck, selected, face):
                    state = "skipped"
                elif state == "skipped":
                    state = "waiting"
            states.append(state)
        active_sample = active and not batch["started"]
        counts = {state: states.count(state) for state in ("ready", "skipped", "waiting", "running", "failed")}
        cancelled = bool(batch["cancelled"])
        interrupted = not active and batch["lease"] is not None and not cancelled
        return {
            "id": batch["id"], "theme": batch["theme"], "reference": batch["reference"],
            "provider": batch["provider"], "total": len(faces), "direction_current": direction_current,
            "active": active, "started": bool(batch["started"]), "stopping": bool(batch["stopping"] and active),
            "interrupted": interrupted, "cancelled": cancelled, "revision": batch["revision"], "counts": counts,
            "retryable": any(state in {"waiting", "failed", "running"} and row["attempts"] < _MAX_ATTEMPTS
                             for row, state in zip(faces[1:], states[1:])),
            "commander": {"oracle": sample["oracle"], "face": sample["face"],
                          "name": sample["name"], "candidate": sample["candidate"], "approved": approved,
                          "title_configured": title is not None,
                          "suggested_display_name": suggested_commander_title(batch["theme"], sample["name"]),
                          "status": "pending" if active_sample else (
                              "failed" if interrupted and not batch["started"] else sample["state"]),
                          "retryable": sample["attempts"] < _MAX_ATTEMPTS},
            "reviewable_faces": [
                {key: row[key] for key in ("oracle", "face", "name", "candidate")} for row in faces
                if row["state"] == "ready" and row["candidate"] is not None
            ],
            "failed_faces": [{"name": row["name"], "attempts": row["attempts"]} for row, state in zip(faces, states)
                             if state == "failed" or (interrupted and state == "running")],
        }

    def _estimate(self, db, deck, plan, provider, profile, batch, faces, active, direction_current):
        selected = profile["selected"] if profile else None
        theme = profile["theme"] if profile else ""
        reference = profile["reference"] if profile else ""
        if (batch is None or (batch["theme"], batch["reference"], batch["provider"]) != (theme, reference, provider)
                or not direction_current or not self._matches(faces, plan)):
            faces, active = [], False
        sample = faces[0] if faces else None
        sample_requests = int(sample is None or self._needs_request(sample, active))
        retained = self._retained(db, deck, selected, {(item.oracle, item.face): item.digest for item in plan})
        bulk_requests = reused = exhausted = 0
        for index, item in enumerate(plan[1:], 1):
            row = faces[index] if faces else None
            if row is not None and (row["state"] == "ready" or (active and row["state"] == "running")):
                continue
            if (item.oracle, item.face) in retained:
                reused += 1
            elif row is None or self._needs_request(row, active):
                bulk_requests += 1
            else:
                exhausted += 1
        used = self._used_requests(faces)
        return {"sample_requests": sample_requests, "bulk_requests": bulk_requests, "reused_faces": reused,
                "exhausted_faces": exhausted, "request_limit": self.request_limit, "requests_used": used,
                "requests_remaining": max(0, self.request_limit - used)}

    @staticmethod
    def _needs_request(row, active):
        return row["attempts"] < _MAX_ATTEMPTS and row["state"] != "ready" and not (active and row["state"] == "running")

    @staticmethod
    def _used_requests(faces):
        return sum(row["attempts"] for row in faces)

    def _require_allowance(self, faces, needed):
        remaining = max(0, self.request_limit - self._used_requests(faces))
        if needed > remaining:
            raise ArtworkConflict(f"This artwork batch needs {needed} requests and has {remaining} remaining.")

    @staticmethod
    def _approved_sample(db, sample):
        if sample["state"] != "ready":
            return None
        return db.execute(
            """SELECT c.id, c.origin, c.subject FROM art_candidates c JOIN art_candidate_face_pins pin ON pin.candidate=c.id
               LEFT JOIN art_candidate_presentations presentation ON presentation.candidate=c.id
               WHERE c.id=? AND c.approved=1 AND c.status='ready' AND pin.face_digest=?
               AND (presentation.kind IS NULL OR (presentation.face_digest=pin.face_digest
                    AND presentation.reviewed_asset=c.asset))""",
            (sample["candidate"], sample["face_digest"]),
        ).fetchone()

    @staticmethod
    def _sample_title(db, batch_id):
        return db.execute("SELECT display_name FROM art_deck_batch_sample_titles WHERE batch=?", (batch_id,)).fetchone()

    @staticmethod
    def _set_sample_title(db, batch_id, display_name):
        db.execute("""INSERT INTO art_deck_batch_sample_titles VALUES(?,?)
                      ON CONFLICT(batch) DO UPDATE SET display_name=excluded.display_name""", (batch_id, display_name))

    @staticmethod
    def _lease(db, batch_id):
        now = time()
        if db.execute("SELECT 1 FROM art_deck_batches WHERE lease_until>?", (now,)).fetchone():
            raise ArtworkConflict("An artwork batch is already running. Try again when it pauses or completes.")
        lease = uuid4().hex
        db.execute("DELETE FROM art_deck_batch_cancellations WHERE batch=?", (batch_id,))
        db.execute("UPDATE art_deck_batches SET lease=?,lease_until=?,stopping=0 WHERE id=?",
                   (lease, now + _LEASE_SECONDS, batch_id))
        return lease

    def sample(
        self, deck: ArtworkDeck, plan: list[BatchFace], provider: str, *, revised_theme: str | None = None,
        revised_reference: str | None = None, previous_sample: str | None = None,
        display_name: str | None = None, title_explicit: bool = False, reference_image_sha256: str | None = None,
    ) -> str:
        with self.store.connection(write=True) as db:
            profile = self.store._profile(db, deck)
            direction = read_direction(db, deck)
            if direction.asset != reference_image_sha256:
                raise ArtworkConflict("The saved reference image changed. Reopen the theme before generating.")
            theme = revised_theme if revised_theme is not None else (profile["theme"] if profile else "")
            reference = revised_reference if revised_reference is not None else (profile["reference"] if profile else "")
            if not theme:
                raise ArtworkConflict("Save a deck theme before generating the commander sample.")
            current = self._batch(db, deck)
            old = self._faces(db, current["id"]) if current is not None else []
            if previous_sample is not None and (not old or old[0]["candidate"] != previous_sample or old[0]["state"] != "ready"):
                raise ArtworkConflict("The commander sample changed. Preview the latest sample before regenerating.")
            suggestion = suggested_commander_title(theme, plan[0].name)
            if current is not None:
                if current["lease_until"] is not None and current["lease_until"] > time():
                    raise ArtworkConflict("The artwork batch is already running.")
                same = ((current["theme"], current["reference"], current["provider"]) == (theme, reference, provider)
                        and current["theme_direction"] == direction.fingerprint
                        and self._matches(old, plan))
                if same and not current["started"] and (old[0]["state"] != "ready" or previous_sample is not None):
                    if old[0]["attempts"] >= _MAX_ATTEMPTS:
                        raise ArtworkConflict("The sample reached its retry limit. Save a revised theme to try again.")
                    self._require_allowance(old, 1)
                    if previous_sample is not None:
                        db.execute("UPDATE art_deck_batch_faces SET state='waiting',candidate=NULL WHERE batch=? AND position=0",
                                   (current["id"],))
                    if title_explicit:
                        self._set_sample_title(db, current["id"], display_name)
                    elif suggestion is not None and self._sample_title(db, current["id"]) is None:
                        self._set_sample_title(db, current["id"], suggestion)
                    if revised_theme is not None:
                        self.store._write_theme(db, deck, theme, reference=revised_reference)
                    return self._lease(db, current["id"])
                if same:
                    raise ArtworkConflict("This deck theme already has a commander sample.")
                # The candidates and immutable revisions outlive the active queue.
                db.execute("DELETE FROM art_deck_batches WHERE id=?", (current["id"],))
            if revised_theme is not None:
                self.store._write_theme(db, deck, theme, reference=revised_reference)
            batch = uuid4().hex
            db.execute("INSERT INTO art_deck_batches(owner,deck,digest,id,theme,provider) VALUES(?,?,?,?,?,?)",
                       (*deck.key, batch, theme, provider))
            db.executemany("""INSERT INTO art_deck_batch_faces(batch,position,oracle,face,name,face_digest,subject)
                              VALUES(?,?,?,?,?,?,?)""",
                           [(batch, i, f.oracle, f.face, f.name, f.digest, directed_subject(f, direction.guide))
                            for i, f in enumerate(plan)])
            if direction.fingerprint:
                db.execute("INSERT INTO art_deck_batch_direction VALUES(?,?)", (batch, direction.fingerprint))
            if title_explicit or suggestion is not None:
                self._set_sample_title(db, batch, display_name if title_explicit else suggestion)
            if reference:
                db.execute("INSERT INTO art_deck_batch_references VALUES(?,?)", (batch, reference))
            return self._lease(db, batch)

    def update_sample_title(
        self, deck: ArtworkDeck, plan: list[BatchFace], batch_id: str, sample_id: str, display_name: str | None,
    ) -> str:
        with self.store.connection(write=True) as db:
            batch = self._require_batch(db, deck, batch_id)
            faces = self._faces(db, batch_id)
            sample = faces[0]
            if batch["revision"] or (batch["lease_until"] is not None and batch["lease_until"] > time()):
                raise ArtworkConflict("Pause generation and preview the current commander sample before editing its title.")
            if sample["candidate"] != sample_id or sample["state"] != "ready" or not self._matches(faces, plan):
                raise ArtworkConflict("The commander sample changed. Preview the latest sample before editing its title.")
            old = self.store._candidate(db, deck, sample_id)
            if old["status"] != "ready" or old["plain_face_digest"] != sample["face_digest"]:
                raise ArtworkConflict("The commander sample is unavailable or changed.")
            self._set_sample_title(db, batch_id, display_name)
            if old["display_name"] == display_name:
                return sample_id
            candidate = uuid4().hex
            db.execute("""INSERT INTO art_candidates(id,owner,deck,digest,oracle,face,origin,theme,subject,attempt,status,asset)
                          SELECT ?,owner,deck,digest,oracle,face,origin,theme,subject,attempt,status,asset
                          FROM art_candidates WHERE id=?""", (candidate, sample_id))
            crop = ArtworkCrop.from_storage(old["crop_specification"])
            self._add_sample_presentation(db, candidate, sample["face_digest"], display_name, crop=crop)
            self.store._write_candidate_reference(db, candidate, old["reference"])
            db.execute("INSERT INTO art_candidate_face_pins VALUES(?,?)", (candidate, sample["face_digest"]))
            db.execute("UPDATE art_deck_batch_faces SET candidate=? WHERE batch=? AND position=0", (candidate, batch_id))
            return candidate

    def adopt_edited_face(
        self, deck: ArtworkDeck, batch_id: str, source: str, candidate: str,
        oracle: str, face: int, face_digest: str,
    ) -> None:
        with self.store.connection(write=True) as db:
            batch = self._require_batch(db, deck, batch_id)
            if batch["revision"] or (batch["lease_until"] is not None and batch["lease_until"] > time()):
                raise ArtworkConflict("Finish or pause generation before replacing an illustration.")
            row = db.execute(
                """SELECT state,candidate,face_digest FROM art_deck_batch_faces WHERE batch=? AND oracle=? AND face=?""",
                (batch_id, oracle, face),
            ).fetchone()
            if row is None or (row["state"], row["candidate"], row["face_digest"]) != ("ready", source, face_digest):
                raise ArtworkConflict("The themed illustration changed. Open the current face before replacing it.")
            self.store.reviewed_edit(db, deck, candidate, oracle, face, face_digest)
            db.execute(
                "UPDATE art_deck_batch_faces SET candidate=? WHERE batch=? AND oracle=? AND face=?",
                (candidate, batch_id, oracle, face),
            )

    def _add_sample_presentation(self, db, candidate, face_digest, display_name, *, crop: ArtworkCrop | None = None):
        if display_name is not None or crop is not None:
            presentation = ArtworkPresentation("illustration", face_digest, display_name)
            self.store._add_presentation(db, candidate, presentation, crop=crop)

    @staticmethod
    def _matches(rows, plan):
        return [(row["oracle"], row["face"], row["face_digest"]) for row in rows] == [
            (face.oracle, face.face, face.digest) for face in plan
        ]

    def resume(self, deck: ArtworkDeck, plan: list[BatchFace], provider: str, batch_id: str) -> str:
        with self.store.connection(write=True) as db:
            batch = self._require_batch(db, deck, batch_id)
            faces = self._faces(db, batch["id"])
            profile = self.store._profile(db, deck)
            if (profile is None or (profile["theme"], profile["reference"], provider)
                    != (batch["theme"], batch["reference"], batch["provider"])):
                raise ArtworkConflict("The theme, reference or provider changed. Generate and approve a new commander sample.")
            if batch["theme_direction"] != read_direction(db, deck).fingerprint:
                raise ArtworkConflict("The deck direction or private reference changed. Generate a new commander sample.")
            if not self._matches(faces, plan):
                raise ArtworkConflict("The saved card faces changed. Generate a new commander sample.")
            if self._approved_sample(db, faces[0]) is None:
                raise ArtworkConflict("Preview and approve the commander sample before generating the deck.")
            pending = [row for row in faces[1:] if row["state"] != "ready"
                       and not self._has_retained(db, deck, profile["selected"], row)]
            if batch["revision"] or not pending:
                raise ArtworkConflict("This batch has finished generating artwork.")
            needed = sum(row["attempts"] < _MAX_ATTEMPTS for row in pending)
            if not needed:
                raise ArtworkConflict("The unfinished faces reached their retry limit.")
            self._require_allowance(faces, needed)
            db.execute("UPDATE art_deck_batches SET started=1 WHERE id=?", (batch_id,))
            return self._lease(db, batch_id)

    def _require_batch(self, db, deck, identifier):
        batch = self._batch(db, deck)
        if batch is None or batch["id"] != identifier:
            raise ArtworkConflict("This artwork batch changed. Reopen the artwork workspace.")
        return batch

    def pause(self, deck: ArtworkDeck, batch_id: str) -> None:
        with self.store.connection(write=True) as db:
            batch = self._require_batch(db, deck, batch_id)
            db.execute("UPDATE art_deck_batches SET stopping=1 WHERE id=?", (batch["id"],))

    def cancel(self, deck: ArtworkDeck, batch_id: str) -> None:
        with self.store.connection(write=True) as db:
            batch = self._require_batch(db, deck, batch_id)
            lease = batch["lease"]
            if lease is None:
                return
            db.execute("INSERT OR IGNORE INTO art_deck_batch_cancellations(batch) VALUES(?)", (batch_id,))
        # A different process may own this lease. It still sees the persisted cancellation before taking more work.
        with self._worker_lock:
            if signal := self._workers.get(lease):
                signal.set()

    @staticmethod
    def _retained(db, deck, selected, face_pins):
        rows = {}

        def retain(row):
            key = row["oracle"], row["face"]
            if (key not in face_pins or row["presentation_digest"] in {None, face_pins[key]}):
                rows.setdefault(key, row)

        if selected:
            for row in db.execute(
                """SELECT f.*, p.kind AS presentation_kind, p.face_digest AS presentation_digest,
                          p.display_name, pin.face_digest AS plain_face_digest,
                          crop.specification AS crop_specification
                   FROM art_revision_faces f LEFT JOIN art_revision_face_presentations p
                     ON (f.revision,f.oracle,f.face)=(p.revision,p.oracle,p.face)
                   LEFT JOIN art_revision_face_pins pin
                     ON (f.revision,f.oracle,f.face)=(pin.revision,pin.oracle,pin.face)
                   LEFT JOIN art_revision_face_crops crop
                     ON (f.revision,f.oracle,f.face)=(crop.revision,crop.oracle,crop.face)
                   WHERE f.revision=?""", (selected,),
            ):
                retain(row)
        for row in db.execute(
            """SELECT c.oracle, c.face, c.asset, p.kind AS presentation_kind,
                      p.face_digest AS presentation_digest, p.display_name, pin.face_digest AS plain_face_digest,
                      crop.specification AS crop_specification
               FROM art_candidates c LEFT JOIN art_candidate_presentations p ON p.candidate=c.id
               LEFT JOIN art_candidate_crops crop ON crop.candidate=c.id
               LEFT JOIN art_candidate_face_pins pin ON pin.candidate=c.id
               WHERE c.owner=? AND c.deck=? AND c.digest=? AND c.approved=1 AND c.status='ready'
               AND (p.kind IS NULL OR p.reviewed_asset=c.asset) ORDER BY c.rowid DESC""", deck.key,
        ):
            retain(row)
        return rows

    def _next(self, deck, lease):
        with self.store.connection(write=True) as db:
            batch = self._batch(db, deck)
            if batch is None or batch["lease"] != lease or batch["lease_until"] <= time():
                return None
            faces = self._faces(db, batch["id"])
            if batch["stopping"] or batch["cancelled"]:
                return None
            # Reserve capacity by incrementing the attempt ledger in this transaction before calling the provider.
            if self._used_requests(faces) >= self.request_limit:
                return None
            sample = self._approved_sample(db, faces[0]) if batch["started"] else None
            if batch["started"] and sample is None:
                return None
            profile = self.store._profile(db, deck)
            direction = read_direction(db, deck)
            if (profile is None or (profile["theme"], profile["reference"]) != (batch["theme"], batch["reference"])
                    or batch["theme_direction"] != direction.fingerprint):
                return None
            sample_brief = faces[0]["subject"]
            if batch["started"]:
                faces = faces[1:]
                # Refresh preservation against the current owners before spending on a face.
                for row in faces:
                    if row["state"] == "ready":
                        continue
                    if not self._has_retained(db, deck, profile["selected"], row):
                        if row["attempts"] >= _MAX_ATTEMPTS:
                            continue
                        break
                    if row["state"] != "skipped":
                        db.execute("UPDATE art_deck_batch_faces SET state='skipped' WHERE batch=? AND position=?",
                                   (batch["id"], row["position"]))
                else:
                    return None
                face = row
            else:
                face = faces[0] if faces[0]["state"] != "ready" else None
            if face is None:
                return None
            if face["candidate"]:
                db.execute("UPDATE art_candidates SET status='failed' WHERE id=? AND status='pending'", (face["candidate"],))
            candidate = uuid4().hex
            attempt = face["attempts"] + 1
            subject = face["subject"]
            if sample is not None and direction.guide is None:
                approved_brief = sample["subject"] if sample["origin"] == "batch" else sample_brief
                subject = _with_sample_style(subject, approved_brief)
            db.execute("""INSERT INTO art_candidates(id,owner,deck,digest,oracle,face,origin,theme,subject,attempt,status)
                          VALUES(?,?,?,?,?,?,'batch',?,?,?,'pending')""",
                       (candidate, *deck.key, face["oracle"], face["face"], batch["theme"], subject, attempt))
            if not batch["started"] and (title := self._sample_title(db, batch["id"])) is not None:
                self._add_sample_presentation(db, candidate, face["face_digest"], title["display_name"])
            self.store._write_candidate_reference(db, candidate, batch["reference"])
            self.store._start_generation_attempt(db, candidate)
            db.execute("""UPDATE art_deck_batch_faces SET candidate=?,state='running',attempts=?
                          WHERE batch=? AND position=?""", (candidate, attempt, batch["id"], face["position"]))
            db.execute("UPDATE art_deck_batches SET lease_until=? WHERE id=?", (time() + _LEASE_SECONDS, batch["id"]))
            return candidate, face["face_digest"], batch["theme"], subject

    @staticmethod
    def _has_retained(db, deck, selected, face):
        key = face["oracle"], face["face"]
        return db.execute(
            """SELECT 1 FROM art_revision_faces f LEFT JOIN art_revision_face_presentations p
                 ON (f.revision,f.oracle,f.face)=(p.revision,p.oracle,p.face)
               WHERE f.revision=? AND f.oracle=? AND f.face=? AND (p.kind IS NULL OR p.face_digest=?)
               UNION ALL SELECT 1 FROM art_candidates c
                 LEFT JOIN art_candidate_presentations p ON p.candidate=c.id
               WHERE c.owner=? AND c.deck=? AND c.digest=? AND c.oracle=? AND c.face=?
                 AND c.approved=1 AND c.status='ready'
                 AND (p.kind IS NULL OR (p.reviewed_asset=c.asset AND p.face_digest=?))
               LIMIT 1""", (selected, *key, face["face_digest"], *deck.key, *key, face["face_digest"]),
        ).fetchone() is not None

    def _finish(self, deck, lease, candidate, digest, png, failure):
        with self.store.connection(write=True) as db:
            batch = self._batch(db, deck)
            if batch is None or batch["lease"] != lease:
                return False
            state = "ready" if png else "failed"
            db.execute("UPDATE art_candidates SET status=?,asset=? WHERE id=?",
                       (state, self.store._asset(db, png) if png else None, candidate))
            db.execute("UPDATE art_generation_progress SET failure=? WHERE candidate=?", (failure, candidate))
            if png:
                db.execute("INSERT INTO art_candidate_face_pins VALUES(?,?)", (candidate, digest))
            face_state = "waiting" if failure == _CANCELLED_ATTEMPT else state
            db.execute("UPDATE art_deck_batch_faces SET state=? WHERE batch=? AND candidate=?",
                       (face_state, batch["id"], candidate))
        return True

    def work(
        self, deck: ArtworkDeck, lease: str, generate: Callable[..., bytes],
        generate_cancelable: Callable[..., bytes] | None = None,
        generate_with_reference: Callable[..., bytes] | None = None,
        *, authorize: Callable[[], None] | None = None,
    ) -> None:
        """Use one provider slot at a time and keep only completed images."""
        cancel = Event()
        with self._worker_lock:
            self._workers[lease] = cancel
        try:
            reference_png, reference_notes = None, ""
            with self.store.connection() as db:
                db.execute("BEGIN")
                batch = self._batch(db, deck)
                reference = batch["reference"] if batch is not None and batch["lease"] == lease else ""
                if batch is not None and batch["lease"] == lease and not batch["started"]:
                    direction = read_direction(db, deck)
                    if direction.asset is not None and direction.fingerprint == batch["theme_direction"]:
                        reference_png, reference_notes = direction.image(db), direction.notes
            while work := self._next(deck, lease):
                candidate, digest, theme, subject = work
                png = None
                failure = _CANCELLED_ATTEMPT if cancel.is_set() else None
                if failure is None:
                    try:
                        if authorize is not None:
                            authorize()
                        prompt = {"theme": theme, "subject": subject}
                        if reference:
                            prompt["reference"] = reference
                        if reference_png is not None:
                            if generate_with_reference is None:
                                raise ArtworkConflict("This artwork provider cannot use a reference image.")
                            image = generate_with_reference(
                                **prompt, reference_png=reference_png, notes=reference_notes, cancel=cancel,
                            )
                        elif generate_cancelable is None:
                            image = generate(**prompt)
                        else:
                            image = generate_cancelable(**prompt, cancel=cancel)
                        if authorize is not None:
                            authorize()
                        png = clean_artwork_png(image)
                    except TimeoutError:
                        failure = _CANCELLED_ATTEMPT if cancel.is_set() else "generation_timeout"
                    except Exception:
                        failure = _CANCELLED_ATTEMPT if cancel.is_set() else "generation_failed"
                if not self._finish(deck, lease, candidate, digest, png, failure) or failure:
                    break
        finally:
            with self._worker_lock:
                self._workers.pop(lease, None)
            with self.store.connection(write=True) as db:
                db.execute("UPDATE art_deck_batches SET lease=NULL,lease_until=NULL,stopping=0 WHERE lease=?", (lease,))

    def apply(self, deck: ArtworkDeck, plan: list[BatchFace], batch_id: str, name: str) -> str:
        with self.store.connection(write=True) as db:
            batch = self._require_batch(db, deck, batch_id)
            faces = self._faces(db, batch_id)
            if batch["revision"]:
                return batch["revision"]
            if batch["lease"] is not None and batch["lease_until"] > time():
                raise ArtworkConflict("Pause generation before applying this artwork batch.")
            sample = self._approved_sample(db, faces[0])
            if not self._matches(faces, plan) or sample is None:
                raise ArtworkConflict("The deck faces or commander approval changed.")
            profile = self.store._profile(db, deck)
            kept = self._retained(db, deck, profile["selected"] if profile else None,
                                  {(face.oracle, face.face): face.digest for face in plan})
            kept[(faces[0]["oracle"], faces[0]["face"])] = self.store._candidate(db, deck, sample["id"])
            for face in faces:
                key = face["oracle"], face["face"]
                if face["position"] == 0:
                    continue
                if face["state"] == "ready":
                    candidate = self.store._candidate(db, deck, face["candidate"])
                    if candidate["origin"] in {"feedback", "adjustment"}:
                        kept[key] = self.store.reviewed_edit(db, deck, candidate["id"], *key, face["face_digest"])
                        continue
                    if key not in kept:
                        if candidate["status"] != "ready" or candidate["plain_face_digest"] != face["face_digest"]:
                            raise ArtworkConflict("The generated card face is unavailable or changed.")
                        db.execute("UPDATE art_candidates SET approved=1 WHERE id=?", (candidate["id"],))
                        kept[key] = candidate
                    continue
                if key not in kept:
                    raise ArtworkConflict("Finish the outstanding card faces before applying the batch.")
                db.execute("UPDATE art_deck_batch_faces SET state='skipped' WHERE batch=? AND position=?",
                           (batch_id, face["position"]))
            revision = self.store.write_revision(db, deck, name, list(kept.values()),
                                                 frame=ArtworkFrame.from_brief(batch["theme"]))
            db.execute("UPDATE art_profiles SET selected=? WHERE owner=? AND deck=? AND digest=?", (revision, *deck.key))
            db.execute("UPDATE art_deck_batches SET revision=? WHERE id=?", (revision, batch_id))
            return revision
