"""Stage a fresh Scryfall bundle and replace only the managed Commander cache."""
from __future__ import annotations

import argparse
from contextlib import closing
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
from urllib.parse import urlparse

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from quorune import bulk, mtgjson_precons as mtg
from scripts.verify_playtest_catalog import verify_playtest_catalog


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def directory(path):
    path = path.absolute()
    require(path.is_dir() and path.resolve(strict=True) == path and not path.is_symlink()
            and not path.is_junction(), f"Expected a real directory: {path}")
    return path


def writable_parent(path):
    root = directory(path)
    for parent in (root, *root.parents):
        require(not any((parent / marker).exists() for marker in (
            "verified-release-candidate.json", ".quorune-build", "app/.quorune-build",
        )), "Refusing to modify a stamped release")
    return root


def names(folder, directories=()):
    directory(folder)
    result = set()
    for item in folder.iterdir():
        require(not item.is_symlink() and not item.is_junction()
                and (item.is_dir() if item.name in directories else item.is_file()),
                f"Unexpected or redirected member: {item}")
        result.add(item.name)
    return result


def unique_ids(values):
    ids = list(values)
    require(ids and len(ids) == len(set(ids)), "Empty or duplicate Commander precon IDs")
    return set(ids)


def validate_precons(folder, *, allow_stale=False):
    require(names(folder, {"decks"}) == {"catalog.json", "decks"}, "Unexpected precon cache contents")
    index = json.loads((folder / "catalog.json").read_bytes())
    require(index["provider"] == "mtgjson" and index["schema_version"] == 1, "Not a managed precon cache")
    require(set(index) == {"schema_version", "provider", "meta_version", "updated_at", "precons"},
            "Unrecognized precon index fields")
    ids = unique_ids(row["precon_id"] for row in index["precons"])
    files = names(folder / "decks")
    expected = {key + ".json" for key in ids}
    require(expected <= files and (allow_stale or expected == files), "Deck files differ from index")
    for filename in files:
        require(re.fullmatch(r"[A-Za-z0-9_-]{1,120}\.json", filename), "Unexpected deck file")
        data = json.loads((folder / "decks" / filename).read_bytes())
        deck = mtg.CanonicalPrecon.from_dict(data)
        require(filename == deck.precon_id + ".json" and deck.cards and
                deck.precon_id == mtg.precon_id_for_deck(deck.file_name, deck.code)
                and mtg.is_commander_precon_type(deck.deck_type) and deck.to_dict() == data,
                "Foreign or malformed deck")
    decks = mtg.load_precon_cache(folder)
    require(unique_ids(d.precon_id for d in decks) == ids, "Incomplete cache reload")
    for row, deck in zip(index["precons"], decks, strict=True):
        canonical = deck.to_dict()
        del canonical["cards"]
        require(row == canonical, "Catalog and deck metadata disagree")
    return ids


def copy_source(pair, destination):
    source, fingerprint = pair
    path = Path(source)
    require(path.is_absolute() and path.resolve(strict=True) == path and path.is_file()
            and path.name == destination.name, "Wrong reusable archive")
    shutil.copyfile(path, destination)
    require(digest(destination) == fingerprint, f"Changed archive: {path.name}")


def fetch_precons(output, timeout, reuse):
    sources = output / "sources"
    sources.mkdir()
    index = mtg._fetch_bytes(mtg.MTGJSON_DECK_LIST_URL, max_bytes=mtg._MAX_INDEX_BYTES, timeout=timeout)
    (sources / "DeckList.json").write_bytes(index)
    payload = json.loads(index.decode("utf-8-sig"))
    summaries, version = mtg.parse_deck_list_payload(payload)
    count = sum(mtg.is_commander_precon_type(row.get("type")) for row in payload["data"])
    require(version and len(summaries) == count, "Incomplete MTGJSON index")
    expected = unique_ids(mtg.precon_id_for_deck(s.file_name, s.code) for s in summaries)
    archive = sources / "AllDeckFiles.zip"
    if reuse:
        copy_source(reuse["precons"], archive)
        require(archive.stat().st_size <= mtg._MAX_ARCHIVE_BYTES, "Oversize MTGJSON archive")
    else:
        archive.write_bytes(mtg._fetch_bytes(
            mtg.MTGJSON_ALL_DECK_FILES_URL, max_bytes=mtg._MAX_ARCHIVE_BYTES,
            timeout=timeout, accept="application/zip,application/octet-stream",
        ))
    decks = mtg.import_precons_from_zip(archive)
    actual = unique_ids(d.precon_id for d in decks)
    require(actual == expected, f"MTGJSON index mismatch: missing {sorted(expected-actual)}, extra {sorted(actual-expected)}")
    require(all(d.meta_version == version for d in decks), "MTGJSON versions differ")
    cache = output / "precons"
    mtg.save_precon_cache(cache, decks, meta_version=version)
    require(validate_precons(cache) == expected, "Incomplete precon output")
    return {"version": version, "ids": sorted(expected)}


def fetch_catalog(output, timeout, reuse):
    items, payload = bulk.fetch_bulk_manifest(timeout=timeout)
    folder = output / "bulk"
    folder.mkdir()
    db = output / "catalog.sqlite3"
    for kind in ("oracle_cards", "rulings", "all_cards"):
        require(sum(row.get("type") == kind for row in payload["data"]) == 1, "Ambiguous Scryfall manifest")
        url = urlparse(items[kind].download_uri)
        prefix = kind.replace("_", "-")
        require(url.scheme == "https" and url.netloc == "data.scryfall.io" and not url.query and not url.fragment
                and re.fullmatch(rf"/{prefix}/{prefix}-[0-9]{{14}}\.jsonl\.gz", url.path),
                f"Unexpected {kind} archive URL")
        if reuse:
            copy_source(reuse[kind], folder / Path(url.path).name)
    result = bulk.build_discovered_database(db, payload, download_dir=folder, timeout=timeout)
    metadata = bulk.database_metadata(db)
    for role in ("oracle", "rulings"):
        raw = Path(result[role + "_download"])
        require(raw.parent == folder and digest(raw) == metadata[role + "_source_sha256"],
                f"{role} archive digest mismatch")
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        require(conn.execute("PRAGMA quick_check").fetchall() == [("ok",)], "SQLite integrity check failed")
        for table, field in (("cards", "card_count"), ("rulings", "ruling_count")):
            count = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            require(count > 0 and str(count) == metadata[field], f"Invalid {table} count")
    archive = bulk._download_bulk_item(items["all_cards"], folder, timeout=timeout, force=not reuse)
    with gzip.open(archive, "rb") as stream:
        rows = sum(1 for line in stream if line.strip())
    require(rows >= int(metadata["card_count"]), "Incomplete All Cards archive")
    return archive, rows


def files(output):
    require(names(output, {"bulk", "precons", "sources"}) - {"refresh.json"} ==
            {"bulk", "catalog.sqlite3", "precons", "sources"}, "Unexpected stage contents")
    require(names(output / "sources") == {"DeckList.json", "AllDeckFiles.zip"}, "Unexpected inputs")
    require("bulk-manifest.json" in names(output / "bulk"), "Missing bulk manifest")
    items = bulk.parse_bulk_manifest(json.loads((output / "bulk/bulk-manifest.json").read_bytes()))
    expected = {Path(urlparse(items[k].download_uri).path).name for k in ("oracle_cards", "rulings", "all_cards")}
    require(names(output / "bulk") == expected | {"bulk-manifest.json"}, "Incomplete or stale bulk files")
    validate_precons(output / "precons")
    return {p.relative_to(output).as_posix(): digest(p) for p in sorted(output.rglob("*"))
            if p.is_file() and p != output / "refresh.json"}


def stage(output, timeout=180, reuse=None):
    output = output.absolute()
    writable_parent(output.parent)
    output.mkdir()
    archive, rows = fetch_catalog(output, timeout, reuse)
    precons = fetch_precons(output, timeout, reuse)
    hashes = files(output)
    check = verify_playtest_catalog(output / "catalog.sqlite3", archive,
                                    expected_all_cards_sha256=hashes["bulk/" + archive.name])
    require(check["ok"], f"Scryfall verification failed: {check['errors']}")
    receipt = output / "refresh.json"
    with receipt.open("x", encoding="utf8") as stream:
        json.dump({"schema": 1, "files": hashes, "precons": precons, "catalog_check": check,
                   "printing_rows": rows}, stream, sort_keys=True, indent=2)
    return {"stage": str(output), "receipt_sha256": digest(receipt), "precons": len(precons["ids"])}


def cache_hashes(folder, *, allow_stale=False):
    validate_precons(folder, allow_stale=allow_stale)
    return {p.relative_to(folder).as_posix(): digest(p)
            for p in [folder / "catalog.json", *sorted((folder / "decks").iterdir())]}


def replace_cache(source, root, expected):
    """One writer, readers paused. Never recursively delete a caller-supplied directory."""
    target = root / "precons"
    old = cache_hashes(target, allow_stale=True) if os.path.lexists(target) else None
    work = Path(tempfile.mkdtemp(dir=root, prefix=".precons-"))
    incoming, previous = work / "incoming", work / "previous"
    (incoming / "decks").mkdir(parents=True)
    for name in cache_hashes(source):
        shutil.copyfile(source / name, incoming / name)
    require(cache_hashes(incoming) == expected, "Staged copy differs from receipt")
    if old is not None:
        require(cache_hashes(target, allow_stale=True) == old, "Active cache changed")
        target.rename(previous)
    installed = False
    try:
        require(not os.path.lexists(target), "Concurrent cache writer")
        incoming.rename(target)
        installed = True
        require(cache_hashes(target) == expected, "Cache failed verification after replacement")
        if old is not None:
            require(cache_hashes(previous, allow_stale=True) == old, "Retired cache changed")
    except BaseException:
        if installed:
            target.rename(incoming)
        if old is not None:
            require(not os.path.lexists(target), f"Recover previous cache from {previous}")
            previous.rename(target)
        raise
    if old is not None:
        for name in old:
            (previous / name).unlink()
        (previous / "decks").rmdir()
        previous.rmdir()
    work.rmdir()
    return {"cache": str(target), "precons": len(expected) - 1, "removed": sorted(set(old or {}) - set(expected))}


def read_receipt(path, fingerprint):
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == fingerprint, "Receipt hash differs")
    return json.loads(raw)


def replace_precons(staged, fingerprint, managed_root):
    staged = directory(staged)
    root = writable_parent(managed_root)
    require(not staged.is_relative_to(root) and not root.is_relative_to(staged), "Overlapping stage and cache")
    require("refresh.json" in names(staged, {"sources", "bulk", "precons"}), "Missing receipt")
    receipt = read_receipt(staged / "refresh.json", fingerprint)
    require(receipt["schema"] == 1 and receipt["catalog_check"]["ok"] is True
            and files(staged) == receipt["files"], "Invalid or changed stage")
    source = staged / "precons"
    require(sorted(validate_precons(source)) == receipt["precons"]["ids"], "Precon ID drift")
    expected = {k.removeprefix("precons/"): v for k, v in receipt["files"].items() if k.startswith("precons/")}
    lock = root / ".refresh-precons.lock"
    with lock.open("x") as stream:
        stream.write(str(os.getpid()))
    try:
        return replace_cache(source, root, expected)
    finally:
        lock.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    prepare = commands.add_parser("stage", help="Download fresh inputs to a new directory")
    prepare.add_argument("--output", required=True, type=Path)
    prepare.add_argument("--timeout", type=int, default=180)
    prepare.add_argument("--reuse", nargs=2, metavar=("ARCHIVE_RECEIPT", "SHA256"))
    activate = commands.add_parser("replace-precons", help="Swap a managed cache while readers are paused")
    activate.add_argument("--stage", required=True, type=Path)
    activate.add_argument("--receipt-sha256", required=True)
    activate.add_argument("--managed-root", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "stage":
        require(args.timeout > 0, "Timeout must be positive")
        reuse = read_receipt(Path(args.reuse[0]), args.reuse[1]) if args.reuse else None
        if args.reuse:
            require(set(reuse) == {"oracle_cards", "rulings", "all_cards", "precons"}, "Wrong source roster")
        result = stage(args.output, args.timeout, reuse)
    else:
        result = replace_precons(args.stage, args.receipt_sha256, args.managed_root)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
