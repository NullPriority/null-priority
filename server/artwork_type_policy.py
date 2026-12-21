"""Private deck settings and immutable per-render type specimens."""
from __future__ import annotations

import base64
from hashlib import sha256
import inspect
import json
from time import time

from .artwork_typography import TypographyProfile, reference_png, typography_prompt, validate_typography
from .artwork_studio_direction import ArtworkDirection

SCHEMA = """
CREATE TABLE IF NOT EXISTS art_typography (
  owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL, profile TEXT NOT NULL,
  PRIMARY KEY(owner,deck,digest),
  FOREIGN KEY(owner,deck,digest) REFERENCES art_profiles(owner,deck,digest) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS art_candidate_typography (
  candidate TEXT PRIMARY KEY REFERENCES art_candidates(id) ON DELETE CASCADE,
  profile TEXT NOT NULL, report TEXT
);
CREATE TABLE IF NOT EXISTS art_asset_typography (
  owner TEXT NOT NULL, deck TEXT NOT NULL, digest TEXT NOT NULL,
  asset TEXT NOT NULL REFERENCES art_assets(hash) ON DELETE CASCADE, profile TEXT NOT NULL,
  PRIMARY KEY(owner,deck,digest,asset,profile),
  FOREIGN KEY(owner,deck,digest) REFERENCES art_profiles(owner,deck,digest) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS art_run_typography (
  run TEXT PRIMARY KEY REFERENCES art_recipe_runs(id) ON DELETE CASCADE, profile TEXT NOT NULL
);
"""


def current(db, deck):
    row = db.execute("SELECT profile FROM art_typography WHERE (owner,deck,digest)=(?,?,?)", deck.key).fetchone()
    return TypographyProfile.model_validate_json(row[0]) if row else TypographyProfile()


def save(store, deck, profile):
    from .deck_artwork import ArtworkConflict
    with store.connection(write=True) as db:
        if db.execute("SELECT 1 FROM art_recipe_runs WHERE (owner,deck,digest)=(?,?,?) "
                      "AND lease IS NOT NULL AND lease_until>?", (*deck.key, time())).fetchone():
            raise ArtworkConflict("Finish or stop the active recipe run before changing typography.")
        db.execute("INSERT OR IGNORE INTO art_profiles(owner,deck,digest) VALUES(?,?,?)", deck.key)
        db.execute("INSERT INTO art_typography VALUES(?,?,?,?) ON CONFLICT(owner,deck,digest) "
                   "DO UPDATE SET profile=excluded.profile", (*deck.key, profile.model_dump_json()))


def view(profile):
    encoded = base64.b64encode(reference_png(profile)).decode("ascii")
    return {"profile": profile.model_dump(), "reference_url": "data:image/png;base64," + encoded}


def recipe_profile(brief, fallback):
    return ArtworkDirection.from_brief(brief).typography or fallback


def pin(db, deck, candidate, theme):
    # Store the selected mode before resolving Auto. Auto and an explicit mode
    # are distinct recipes even when both currently render as Strict.
    profile = recipe_profile(theme, current(db, deck))
    db.execute("INSERT OR REPLACE INTO art_candidate_typography(candidate,profile) VALUES(?,?)",
               (candidate, profile.model_dump_json()))


def pinned(store, deck, candidate):
    with store.connection() as db:
        row = store._candidate(db, deck, candidate)
        saved = db.execute("SELECT profile FROM art_candidate_typography WHERE candidate=?", (candidate,)).fetchone()
        direction = ArtworkDirection.from_brief(row["theme"])
        chosen = TypographyProfile.model_validate_json(saved[0]) if saved else direction.typography or current(db, deck)
        return chosen.resolved(direction.integrated_lettering)


def matches_profile(row, active):
    return recipe_profile(row["theme"], active) == (
        TypographyProfile.model_validate_json(row["typography_profile"])
    )


def cache_filter(db, deck, brief):
    direction = ArtworkDirection.from_brief(brief)
    profile = direction.typography or current(db, deck)
    allow_legacy = (direction.typography is None and not direction.integrated_lettering
                    and not db.execute("SELECT 1 FROM art_typography WHERE (owner,deck,digest)=(?,?,?)", deck.key).fetchone())
    rows = db.execute("SELECT asset,profile FROM art_asset_typography WHERE (owner,deck,digest)=(?,?,?)", deck.key)
    known, matches = set(), set()
    key = profile.model_dump_json()
    for asset, value in rows:
        known.add(asset)
        if value == key:
            matches.add(asset)
    def matches_asset(asset, pinned_profile=None):
        if pinned_profile is not None:
            return pinned_profile == key
        return asset in matches or (allow_legacy and asset not in known)

    return matches_asset


def record(db, deck, candidate, asset, report):
    if report is None:
        return
    db.execute("UPDATE art_candidate_typography SET report=? WHERE candidate=?", (json.dumps(report), candidate))
    db.execute("INSERT OR IGNORE INTO art_profiles(owner,deck,digest) VALUES(?,?,?)", deck.key)
    db.execute("INSERT OR IGNORE INTO art_asset_typography SELECT ?,?,?,?,profile "
               "FROM art_candidate_typography WHERE candidate=?", (*deck.key, asset, candidate))


def render(call, profile, prompt, **kwargs):
    # Older adapters may only support a text prompt. Never mislabel their original printing as a specimen.
    supported = "typography_png" in inspect.signature(call).parameters
    if supported:
        kwargs["typography_png"] = reference_png(profile)
    guide = ("The final attached PNG is the typography specimen only. " if supported else
             "Apply the numerical type guide without a specimen image. ")
    result = call(prompt=prompt + "\n\n" + guide + typography_prompt(profile), **kwargs)
    return result, supported


def proof(profile, png, face, name, *, attached=True, reading=None):
    report = validate_typography(profile, png, face, name, reading=reading)
    report["reference_sha256"] = sha256(reference_png(profile)).hexdigest()
    if not attached:
        report["warnings"].append("The image provider accepted text instructions only. Verify the lettering manually.")
        report["status"] = "unverified"
    return report


def needs_review(report):
    return report and report["mode"] == "strict" and report["status"] != "pass"
