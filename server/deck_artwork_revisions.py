from __future__ import annotations

"""Generation, face-apply, and revision-carry workflows extracted from ArtworkStore."""

from collections.abc import Callable
import json
import sqlite3
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .artwork_frames import ArtworkCrop
    from .deck_artwork import ArtworkCarry, ArtworkDeck, ArtworkPresentation, ArtworkStore


def _retry_generation_attempt(
    db: sqlite3.Connection, store: ArtworkStore, deck: ArtworkDeck, candidate: str, queued: bool,
) -> tuple[str, int, str, str, str]:
    from . import deck_artwork as _da

    row = store._candidate(db, deck, candidate)
    if row["origin"] != "generation" or store._generation_state(row)["status"] == "pending":
        raise _da.ArtworkConflict("This candidate cannot be retried right now.")
    attempt = row["attempt"] + 1
    db.execute(
        """UPDATE art_candidates SET status='pending', approved=0, attempt=?, asset=NULL WHERE id=?""",
        (attempt, candidate),
    )
    db.execute("UPDATE art_candidate_presentations SET reviewed_asset=NULL WHERE candidate=?", (candidate,))
    db.execute("DELETE FROM art_candidate_text_warnings WHERE candidate=?", (candidate,))
    proofs = db.execute(
        "SELECT role,asset FROM art_candidate_layer_proofs WHERE candidate=?",
        (candidate,),
    ).fetchall()
    # On a failed lettering pass, spend only one new request using the saved composite.
    if row["status"] != "failed" or not any(proof["role"] == "composite" for proof in proofs):
        db.execute("DELETE FROM art_candidate_layer_proofs WHERE candidate=?", (candidate,))
        for proof in proofs:
            store._delete_orphan(db, proof["asset"])
    if row["presentation_kind"] == "full_card":
        _da.typography.pin(db, deck, candidate, row["theme"])
    store._start_generation_attempt(db, candidate, queued)
    store._delete_orphan(db, row["asset"])
    return candidate, attempt, row["theme"], row["reference"], row["subject"]


def begin_generation(
    store: ArtworkStore,
    deck: ArtworkDeck,
    oracle: str,
    face: int,
    subject: str,
    *,
    candidate: str | None = None,
    presentation: ArtworkPresentation | None = None,
    feedback_face_digest: str | None = None,
    crop: ArtworkCrop | None = None,
    overart_blank: bool = False,
    overart_bleed: bool = False,
    use_original_printing: bool = False,
    art_direction: str | None = None,
    layered: bool = False,
    studio_adjustment: tuple[str, bytes] | None = None,
    source_png: bytes | None = None,
    source_printing: dict | None = None,
    flavor: str = "",
    submission_id: str | None = None,
    pending_limit: int | None = None,
    queued: bool = False,
    copy_number: int | None = None,
    reservation_check: Callable[[sqlite3.Connection], None] | None = None,
) -> tuple[str, int, str, str, str]:
    from . import deck_artwork as _da

    with store.connection(write=True) as db:
        if reservation_check is not None:
            reservation_check(db)
        if pending_limit is not None:
            pending = db.execute(
                "SELECT COUNT(*) FROM art_candidates c JOIN art_generation_progress p ON p.candidate=c.id "
                "WHERE c.owner=? AND c.status='pending' AND p.expires_at>?",
                (deck.owner, _da.time()),
            ).fetchone()[0]
            if pending >= pending_limit:
                raise _da.ArtworkQueueFull(
                    f"Wait for one of your {pending_limit} pending artwork renders to finish."
                )
        if candidate is not None:
            return _retry_generation_attempt(db, store, deck, candidate, queued)
        profile = store._profile(db, deck)
        theme = art_direction if art_direction is not None else profile["theme"] if profile else ""
        reference = profile["reference"] if profile else ""
        if not theme and feedback_face_digest is None:
            raise _da.ArtworkConflict("Save a deck theme before generating artwork.")
        candidate = submission_id or _da.uuid4().hex
        if submission_id and db.execute("SELECT 1 FROM art_candidates WHERE id=?", (submission_id,)).fetchone():
            raise _da.ArtworkConflict("This artwork generation request has already started.")
        origin = "feedback" if feedback_face_digest is not None else "generation"
        db.execute(
            """INSERT INTO art_candidates(id,owner,deck,digest,oracle,face,origin,theme,subject,attempt,status)
               VALUES(?,?,?,?,?,?,?,?,?,1,'pending')""",
            (candidate, *deck.key, oracle, face, origin, theme, subject),
        )
        store._add_presentation(db, candidate, presentation, crop=crop)
        store._write_candidate_reference(db, candidate, reference)
        if presentation and presentation.kind == "full_card":
            _da.typography.pin(db, deck, candidate, theme)
        if copy_number is not None:
            db.execute("INSERT INTO art_candidate_copy_targets VALUES(?,?)", (candidate, copy_number))
        if use_original_printing or source_png is not None or source_printing:
            db.execute(
                "INSERT INTO art_candidate_printing_references(candidate,asset) VALUES(?,?)",
                (candidate, store._asset(db, source_png) if source_png is not None else None),
            )
        if flavor:
            db.execute("INSERT INTO art_candidate_flavor VALUES (?,?)", (candidate, flavor))
        if source_printing:
            db.execute(
                "INSERT INTO art_candidate_source_printings VALUES(?,?)",
                (candidate, json.dumps(source_printing)),
            )
        if studio_adjustment is not None:
            focus, source_png = studio_adjustment
            db.execute(
                "INSERT INTO art_studio_adjustments VALUES (?,?,?)",
                (candidate, focus, store._asset(db, source_png)),
            )
        if layered:
            db.execute("INSERT INTO art_candidate_studio_layers VALUES (?)", (candidate,))
        if overart_blank:
            db.execute("INSERT INTO art_overart_blanks VALUES (?)", (candidate,))
            if overart_bleed:
                db.execute("INSERT INTO art_overart_bleed VALUES (?)", (candidate,))
        if feedback_face_digest is not None:
            db.execute("INSERT INTO art_candidate_face_pins VALUES(?,?)", (candidate, feedback_face_digest))
        store._start_generation_attempt(db, candidate, queued)
    return candidate, 1, theme, reference, subject


def _replace_selected_copy_face(
    db: sqlite3.Connection,
    store: ArtworkStore,
    deck: ArtworkDeck,
    revision: str | None,
    edited: sqlite3.Row | None,
    oracle: str,
    face: int,
    face_digest: str,
    name: str,
    copy_number: int,
    indexed: dict,
    frame,
) -> str | None:
    prior_copy = db.execute(
        "SELECT asset FROM art_revision_copy_faces WHERE (revision,oracle,face,copy_number)=(?,?,?,?)",
        (revision, oracle, face, copy_number),
    ).fetchone()
    if edited is None and prior_copy is None:
        return revision
    updated = store.write_revision(db, deck, name, list(indexed.values()), frame=frame, copy_from=revision)
    if edited is None:
        db.execute(
            "DELETE FROM art_revision_copy_faces WHERE (revision,oracle,face,copy_number)=(?,?,?,?)",
            (updated, oracle, face, copy_number),
        )
    else:
        db.execute(
            "INSERT OR REPLACE INTO art_revision_copy_faces VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                updated,
                oracle,
                face,
                copy_number,
                edited["asset"],
                edited["presentation_kind"],
                face_digest,
                edited["display_name"],
                edited["crop_specification"],
                store._revision_recipe(edited),
            ),
        )
    if not indexed and not db.execute(
        "SELECT 1 FROM art_revision_copy_faces WHERE revision=?",
        (updated,),
    ).fetchone():
        db.execute("DELETE FROM art_revisions WHERE id=?", (updated,))
        updated = None
    store._write_selection(db, deck, updated)
    return updated


def replace_selected_face(
    store: ArtworkStore,
    deck: ArtworkDeck,
    revision: str | None,
    candidate: str | None,
    oracle: str,
    face: int,
    face_digest: str,
    name: str,
    *,
    edits_only: bool = False,
    copy_number: int | None = None,
) -> str | None:
    from . import deck_artwork as _da

    with store.connection(write=True) as db:
        profile = store._profile(db, deck)
        if (profile["selected"] if profile is not None else None) != revision:
            raise _da.ArtworkConflict("The selected artwork changed. Open the current revision first.")
        if revision is not None:
            store._revision(db, deck, revision)
        review = store.reviewed_edit if edits_only else store.reviewed_face
        edited = review(db, deck, candidate, oracle, face, face_digest) if candidate is not None else None
        if edited is not None:
            target = db.execute(
                "SELECT copy_number FROM art_candidate_copy_targets WHERE candidate=?",
                (candidate,),
            ).fetchone()
            if target and target["copy_number"] != copy_number:
                raise _da.ArtworkConflict("Apply this draft to its numbered copy.")
        indexed = store._selected_faces(db, revision)
        frame = store._revision_frame(db, revision) if revision else None
        if copy_number is not None:
            return _replace_selected_copy_face(
                db, store, deck, revision, edited, oracle, face, face_digest, name, copy_number, indexed, frame,
            )
        original = indexed.get((oracle, face))
        if original is None:
            if edits_only:
                raise _da.ArtworkConflict("The selected artwork does not contain this card face.")
            if edited is None:
                return revision
        if edited is None:
            del indexed[(oracle, face)]
        else:
            fields = ("asset", "presentation_kind", "presentation_digest", "display_name", "crop_specification")
            if (
                original is not None
                and all(original[field] == edited[field] for field in fields)
                and store._revision_recipe(original) == store._revision_recipe(edited)
            ):
                return revision
            indexed[(oracle, face)] = edited
        has_copies = db.execute("SELECT 1 FROM art_revision_copy_faces WHERE revision=?", (revision,)).fetchone()
        updated = (
            store.write_revision(db, deck, name, list(indexed.values()), frame=frame, copy_from=revision)
            if indexed or has_copies
            else None
        )
        store._write_selection(db, deck, updated)
        return updated


def apply_ready_faces(
    store: ArtworkStore,
    deck: ArtworkDeck,
    revision: str | None,
    candidates: list[tuple[str, int]],
    face_review: Callable[[str, int, str], tuple[str, bool]],
    *,
    override_manual_review: bool = False,
    reviewed_images: dict[str, str] | None = None,
) -> dict:
    """Apply one reviewed draft per face and copy in one immutable revision."""
    from . import deck_artwork as _da

    with store.connection(write=True) as db:
        profile = store._profile(db, deck)
        if (profile["selected"] if profile is not None else None) != revision:
            raise _da.ArtworkConflict("The selected artwork changed. Open the current revision first.")
        if revision is not None:
            store._revision(db, deck, revision)
        if reviewed_images is not None:
            if not override_manual_review or len(reviewed_images) != len(candidates):
                raise _da.ArtworkConflict("Confirm the entire list of reviewed drafts before applying.")
            eligible = {row["id"]: row["image_sha256"] for row in store._read_candidates(db, deck, revision)
                        if row.get("image_sha256") and not row.get("typography_outdated")}
            if any(candidate not in eligible or reviewed_images.get(candidate) != eligible[candidate]
                   for candidate, _ in candidates):
                raise _da.ArtworkConflict("A reviewed draft changed. Refresh the list before applying.")
        selected = store._selected_faces(db, revision)
        applied = []
        manual = overridden = 0
        seen = set()
        approved = []
        copies = []
        active_type = _da.typography.current(db, deck)
        for candidate, attempt in candidates:
            row = store._candidate(db, deck, candidate)
            target = db.execute(
                "SELECT copy_number FROM art_candidate_copy_targets WHERE candidate=?",
                (candidate,),
            ).fetchone()
            number = target["copy_number"] if target else None
            face = row["oracle"], row["face"]
            destination = (*face, number)
            if destination in seen:
                raise _da.ArtworkConflict("Choose one draft per card face and copy.")
            seen.add(destination)
            if row["status"] != "ready" or row["approved"] or row["attempt"] != attempt or not row["asset"]:
                raise _da.ArtworkConflict("A draft changed. Refresh the workspace before applying.")
            if row["presentation_kind"] != "full_card" or row["overart_blank"] or row["overart_source"]:
                raise _da.ArtworkConflict("Apply all requires complete card drafts.")
            digest, layout_needs_review = face_review(*face, row["theme"])
            if row["presentation_digest"] != digest:
                raise _da.ArtworkConflict("A draft no longer matches its saved card face.")
            if row["typography_profile"] and not _da.typography.matches_profile(row, active_type):
                manual += 1
                continue
            typography_warning = (
                row["typography_report"] and _da.typography.needs_review(json.loads(row["typography_report"]))
            )
            if typography_warning and reviewed_images is None:
                manual += 1
                continue
            if row["text_check_warning"] or layout_needs_review or typography_warning:
                if not override_manual_review:
                    manual += 1
                    continue
                overridden += 1
            entry = {"candidate": candidate, "oracle": face[0], "face": face[1]}
            if number is None:
                selected[face] = row
            else:
                entry["copy_number"] = number
                copies.append(
                    (
                        *destination,
                        row["asset"],
                        row["presentation_kind"],
                        digest,
                        row["display_name"],
                        row["crop_specification"],
                        store._revision_recipe(row),
                    )
                )
            approved.append((row["asset"], candidate))
            applied.append(entry)
        if applied:
            db.executemany("UPDATE art_candidate_presentations SET reviewed_asset=? WHERE candidate=?", approved)
            db.executemany("UPDATE art_candidates SET approved=1 WHERE id=?", [(row["candidate"],) for row in applied])
            frame = store._revision_frame(db, revision) if revision else None
            name = "Apply all with review override" if overridden else "Apply all verified drafts"
            revision = store.write_revision(db, deck, name, list(selected.values()), frame=frame, copy_from=revision)
            db.executemany(
                "INSERT OR REPLACE INTO art_revision_copy_faces VALUES(?,?,?,?,?,?,?,?,?,?)",
                [(revision, *copy) for copy in copies],
            )
            store._write_selection(db, deck, revision)
        return {"revision": revision, "applied": applied, "manual_review": manual, "overridden_review": overridden}


def _copy_carried_revision(
    db: sqlite3.Connection,
    source: ArtworkDeck,
    target: ArtworkDeck,
    plan: ArtworkCarry,
    revision: str,
    name: str,
    retained: list[sqlite3.Row],
    copies: list[sqlite3.Row],
) -> None:
    db.execute("INSERT INTO deck_artwork.art_revisions VALUES(?,?,?,?,?)", (revision, *target.key, name))
    # Carrying a selection must never reverse an explicit withdrawal.
    db.execute(
        """
        INSERT OR IGNORE INTO deck_artwork_opt_out(deck_id)
        SELECT ? WHERE EXISTS (SELECT 1 FROM deck_artwork_opt_out WHERE deck_id=?)
          OR EXISTS (SELECT 1 FROM deck_artwork.art_publication_tokens
                     WHERE (owner,deck,digest)=(?,?,?) AND token='withdrawn')
        """,
        (target.deck_id, source.deck_id, *source.key),
    )
    db.execute(
        """
        INSERT INTO deck_artwork.art_revision_frames(revision, specification)
        SELECT ?, specification FROM deck_artwork.art_revision_frames WHERE revision=?
        """,
        (revision, plan.artwork_revision),
    )
    db.executemany(
        "INSERT INTO deck_artwork.art_revision_faces VALUES(?,?,?,?)",
        [(revision, row["oracle"], row["face"], row["asset"]) for row in retained],
    )
    db.executemany(
        "INSERT INTO deck_artwork.art_revision_face_recipes VALUES(?,?,?,?)",
        [(revision, row["oracle"], row["face"], row["recipe_brief"]) for row in retained if row["recipe_brief"]],
    )
    db.executemany(
        "INSERT INTO deck_artwork.art_revision_face_presentations VALUES(?,?,?,?,?,?)",
        [
            (revision, row["oracle"], row["face"], row["kind"], row["face_digest"], row["display_name"])
            for row in retained
            if row["kind"] is not None
        ],
    )
    db.executemany(
        "INSERT INTO deck_artwork.art_revision_face_pins VALUES(?,?,?,?)",
        [
            (revision, row["oracle"], row["face"], row["face_digest"])
            for row in retained
            if row["kind"] is None
        ],
    )
    db.executemany(
        "INSERT INTO deck_artwork.art_revision_face_crops VALUES(?,?,?,?)",
        [
            (revision, row["oracle"], row["face"], row["crop_specification"])
            for row in retained
            if row["crop_specification"] is not None
        ],
    )
    db.executemany(
        "INSERT INTO deck_artwork.art_revision_copy_faces VALUES(?,?,?,?,?,?,?,?,?,?)",
        [(revision, *tuple(row)[1:]) for row in copies],
    )
    db.execute(
        """INSERT INTO deck_artwork.art_profiles(owner, deck, digest, selected) VALUES(?,?,?,?)
           ON CONFLICT(owner, deck, digest) DO UPDATE SET selected=excluded.selected""",
        (*target.key, revision),
    )


def carry_selected(
    db: sqlite3.Connection,
    source: ArtworkDeck,
    target: ArtworkDeck,
    plan: ArtworkCarry,
) -> dict:
    """Copy immutable approved references inside the library save transaction."""
    from . import deck_artwork as _da

    if source.owner != target.owner or source.digest != plan.deck_revision or source.deck_id == target.deck_id:
        raise _da.ArtworkConflict("Artwork carry requires the exact previous saved revision and a new deck revision.")
    selected = db.execute(
        """SELECT r.name, p.selected FROM deck_artwork.art_revisions r
           LEFT JOIN deck_artwork.art_profiles p ON p.owner=r.owner AND p.deck=r.deck AND p.digest=r.digest
           WHERE r.owner=? AND r.deck=? AND r.digest=? AND r.id=?""",
        (*source.key, plan.artwork_revision),
    ).fetchone()
    if selected is None:
        raise _da.ArtworkNotFound("Artwork revision not found.")
    if selected["selected"] != plan.artwork_revision:
        raise _da.ArtworkConflict("The selected artwork changed. Reopen the deck before carrying it forward.")

    retained = []
    off_deck = unverified = 0
    for row in db.execute(
        """SELECT f.oracle, f.face, f.asset, portrait.kind, portrait.display_name,
                  COALESCE(portrait.face_digest, pin.face_digest) AS face_digest,
                  crop.specification AS crop_specification, recipe.brief AS recipe_brief
           FROM deck_artwork.art_revision_faces f
           LEFT JOIN deck_artwork.art_revision_face_recipes recipe
             ON (recipe.revision,recipe.oracle,recipe.face)=(f.revision,f.oracle,f.face)
           LEFT JOIN deck_artwork.art_revision_face_presentations portrait
             ON portrait.revision=f.revision AND portrait.oracle=f.oracle AND portrait.face=f.face
           LEFT JOIN deck_artwork.art_revision_face_pins pin
             ON pin.revision=f.revision AND pin.oracle=f.oracle AND pin.face=f.face
           LEFT JOIN deck_artwork.art_revision_face_crops crop
             ON crop.revision=f.revision AND crop.oracle=f.oracle AND crop.face=f.face
           WHERE f.revision=? ORDER BY f.oracle, f.face""",
        (plan.artwork_revision,),
    ):
        expected = plan.current_faces.get((row["oracle"], row["face"]))
        if expected is None:
            off_deck += 1
        elif row["face_digest"] != expected:
            unverified += 1
        else:
            retained.append(row)

    copies = []
    for row in db.execute("SELECT * FROM deck_artwork.art_revision_copy_faces WHERE revision=?", (plan.artwork_revision,)):
        expected = plan.current_faces.get((row["oracle"], row["face"]))
        if expected is None or plan.copy_counts.get(row["oracle"], 0) < max(2, row["copy_number"]):
            off_deck += 1
        elif row["presentation_digest"] != expected:
            unverified += 1
        else:
            copies.append(row)
    revision = _da.uuid4().hex if retained or copies else None
    if revision:
        _copy_carried_revision(db, source, target, plan, revision, selected["name"], retained, copies)
    return {
        "revision": revision,
        "carried": len(retained) + len(copies),
        "off_deck": off_deck,
        "unverified": unverified,
    }
