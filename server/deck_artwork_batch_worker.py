"""Worker lease, face retention, execution, and revision-apply mixin for artwork batches."""

from __future__ import annotations

from threading import Event
from time import time
from typing import Callable
from uuid import uuid4

from .artwork_frames import ArtworkFrame
from .deck_artwork import ArtworkConflict, ArtworkDeck, ArtworkStore
from .deck_artwork_batch_plan import (
    BatchFace,
    _CANCELLED_ATTEMPT,
    _LEASE_SECONDS,
    _MAX_ATTEMPTS,
    _with_sample_style,
)
from .deck_artwork_direction import read_direction
from .deck_artwork_media import clean_artwork_png


class _DeckArtworkBatchWorkerMixin:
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
            for row in ArtworkStore._selected_faces(db, selected).values():
                retain(row)
        for row in db.execute(
            """SELECT c.oracle, c.face, c.asset, c.origin, c.theme, p.kind AS presentation_kind,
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
