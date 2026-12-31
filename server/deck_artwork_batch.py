"""Deck artwork batch facade: workspace, sample lifecycle, and planning re-exports."""

from __future__ import annotations

from threading import Event, Lock
from time import time
from uuid import uuid4

from .artwork_frames import ArtworkCrop
from .deck_artwork import ArtworkConflict, ArtworkDeck, ArtworkPresentation, ArtworkStore
from .deck_artwork_batch_plan import (
    BatchFace,
    DEFAULT_BATCH_REQUEST_LIMIT,
    _CANCELLED_ATTEMPT,
    _LEASE_SECONDS,
    _MAX_ATTEMPTS,
    _MAX_FACES,
    _SCHEMA,
    _art_direction,
    _artwork_role,
    _with_sample_style,
    batch_faces,
    suggested_commander_title,
)
from .deck_artwork_batch_worker import _DeckArtworkBatchWorkerMixin
from .deck_artwork_direction import directed_subject, read_direction


class DeckArtworkBatches(_DeckArtworkBatchWorkerMixin):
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
