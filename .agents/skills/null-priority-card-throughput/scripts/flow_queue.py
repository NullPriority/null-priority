"""Advisory scout queue. No leases, dispatch, execution or ledger writes."""
from collections import Counter, defaultdict, deque
from contextlib import closing
from copy import deepcopy
from datetime import date
import gzip
import hashlib
import json
import math
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import sqlite3


def _check(condition, label):
    if not condition:
        raise ValueError(label)


def _name(value):
    _check(isinstance(value, str) and value and value == value.strip(), "invalid name")
    return value


def _names(values):
    _check(isinstance(values, (list, set, tuple, frozenset)), "expected name collection")
    return {_name(v) for v in values}


def _ids(values):
    return {v.casefold() for v in _names(values)}


def _day(value):
    parsed = date.fromisoformat(value)
    _check(value == parsed.isoformat(), "expected ISO date")
    return parsed.toordinal()


def _release(record):
    if not record or record.get("reprint") is True:
        return None
    code, day = record.get("set"), record.get("released_at")
    if not code or not day:
        return None
    _day(day)
    return (day, _name(code).casefold())


def original_releases(database, oracle_sha256, *, bulk=None, bulk_sha256=None):
    """Use an immutable CardDatabase and optional pinned printings JSONL.gz."""
    uri = Path(database).resolve(strict=True).as_uri() + "?mode=ro&immutable=1"
    originals, catalog = {}, {}

    def observe(oid, row):
        if row.get("reprint") is not False or oid not in catalog:
            return
        release = _release(row)
        if release and (not catalog[oid] or release[0] <= catalog[oid]):
            originals[oid] = min(release, originals.get(oid, release))

    with closing(sqlite3.connect(uri, uri=True)) as db:
        meta = dict(db.execute("SELECT key,value FROM metadata"))
        _check(meta["schema_version"] == "2" and meta["oracle_source_sha256"] == oracle_sha256,
               "unexpected Oracle snapshot")
        for key, day, raw in db.execute("SELECT oracle_id,released_at,raw_json FROM cards"):
            oid = key.casefold()
            catalog[oid] = day
            if raw and raw != "{}":
                card = json.loads(raw)
                if card.get("oracle_id") == key and card.get("released_at") == day:
                    observe(oid, card)
        _check(len(catalog) == int(meta["card_count"]), "card count mismatch")
    if bulk is not None:
        with Path(bulk).open("rb") as stream:
            _check(hashlib.file_digest(stream, "sha256").hexdigest() == bulk_sha256,
                   "unexpected supplemental printings")
            stream.seek(0)
            with gzip.GzipFile(fileobj=stream) as lines:
                for line in lines:
                    row = json.loads(line)
                    if row.get("oracle_id"):
                        observe(row["oracle_id"].casefold(), row)
    return {oid: dict(released_at=day, set=code) for oid, (day, code) in sorted(originals.items())}


def _ancestors(path):
    while "/" in path:
        path = path.rsplit("/", 1)[0]
        yield path


def _paths(values):
    result = {}
    for path in sorted(_names(values)):
        key = path.casefold()
        p = PurePosixPath(path)
        _check(p.parts and not p.is_absolute() and str(p) == path
               and not any(c in path for c in '\\:*?[]<>"|')
               and not any(ord(c) < 32 or ord(c) == 127 for c in path)
               and not any(part.casefold() == ".git" or part.endswith((".", " "))
                           or PureWindowsPath(part).is_reserved() for part in p.parts),
               "unsafe write path: " + path)
        result.setdefault(key, path)
    return result


class _Claims:
    """Index both directions of component-boundary overlap."""
    def __init__(self):
        self.exact, self.below = defaultdict(set), defaultdict(set)

    def add(self, paths, token):
        for path in paths:
            self.exact[path].add(token)
            for parent in _ancestors(path):
                self.below[parent].add(token)

    def conflicts(self, paths):
        hits = set()
        for path in paths:
            hits.update(self.below.get(path, ()))
            hits.update(self.exact.get(path, ()))
            for parent in _ancestors(path):
                hits.update(self.exact.get(parent, ()))
        return sorted(hits)


def _precons(row):
    for deck in row.get("precons", []):
        key = _name(deck.get("precon_id", deck.get("deck_id")))
        day = deck.get("release_date", deck.get("released_at")) or ""
        # MTGJSON sometimes provides a year only. Do not invent January 1.
        if day and not re.fullmatch(r"\d{4}", day):
            _day(day)
        else:
            day = ""
        yield (key, day)


def _snapshot(cards, held, accepted, reserved, releases):
    """Merge repeated demand, never conflicting scopes or weaker eligibility."""
    groups, sources = defaultdict(list), set()
    for row in deepcopy(cards):
        oid = _name(row["oracle_id"]).casefold()
        if row.get("source_qualified") is True:
            _check(re.fullmatch("[0-9a-f]{40}", row["source"]), "invalid source")
            sources.add(row["source"])
        groups[oid].append(row)
    _check(len(sources) <= 1, "mixed sources")
    ready, deferred, evidence = {}, {}, {}
    for oid, rows in sorted(groups.items()):
        kinds = {r.get("classification", "new") for r in rows}
        _check(kinds <= {"new", "repair", "held", "absent", "complete", "special", "unknown"},
               "invalid classification")
        reason = None
        if oid in held or "held" in kinds:
            held.add(oid)
            reason = "held"
        elif oid in reserved:
            reason = "busy_id"
        elif oid in accepted:
            reason = "complete"
        elif any(r.get("source_qualified") is not True for r in rows):
            reason = "unqualified"
        elif "complete" in kinds:
            reason = "complete"
            accepted.add(oid)
        elif kinds - {"new", "repair"}:
            reason = sorted(kinds - {"new", "repair"})[0]
        elif any(r.get("eligible") is not True for r in rows):
            reason = "ineligible"
        if reason:
            deferred[oid] = dict(reason=reason, demand_count=len(rows))
            continue

        scopes = set()
        decks, dates, releases_seen = {}, set(), set()
        if oid in releases and (rel := _release(releases[oid])):
            releases_seen.add(rel)
        for row in rows:
            _check(row["priority"] in ("P1", "P2", "P3"), "invalid priority")
            for flag in ("urgent", "repair", "prerequisite", "integrated", "family_complete"):
                _check(type(row.get(flag, False)) is bool, flag)
            age, rank = row.get("age_minutes", 0), row.get("rank", 2**63)
            _check(type(age) in (int, float) and math.isfinite(age) and age >= 0, "age")
            _check(type(rank) is int and rank >= 0, "rank")
            scopes.add((_name(row["owner"]), _name(row["route"]), _name(row.get("queue", "default")),
                        row.get("repair", False) or row.get("classification") == "repair"))
            for deck, day in _precons(row):
                _check(deck not in decks or decks[deck] == day, "conflicting deck dates")
                decks[deck] = day
            if row["priority"] == "P2" and row.get("released_at") and not row.get("precons"):
                _day(row["released_at"])
                dates.add(row["released_at"])
            if rel := _release(row.get("original_release")):
                releases_seen.add(rel)
        if len(scopes) > 1 or len(releases_seen) > 1:
            deferred[oid] = dict(reason="conflicting_evidence", demand_count=len(rows))
            continue
        owner, route, queue, repair = scopes.pop()
        data = dict(oracle_id=oid, source=rows[0]["source"], owner=owner, route=route,
                    priority=min(r["priority"] for r in rows), repair=repair, queue=queue,
                    urgent=any(r.get("urgent") for r in rows),
                    prerequisite=any(r.get("prerequisite") for r in rows),
                    rank=min(r.get("rank", 2**63) for r in rows),
                    age=max(r.get("age_minutes", 0) for r in rows),
                    decks=sorted(decks, key=lambda k: (-(_day(decks[k]) if decks[k] else 0), k)),
                    product=max(dates | set(decks.values()), default=""),
                    release=next(iter(releases_seen), None),
                    requires=sorted(set().union(*(_ids(r.get("requires", [])) for r in rows))),
                    paths=_paths([p for r in rows for p in _names(r["write_paths"])]))
        for field in ("fixtures", "generated_owners", "tests", "hub_intents", "review"):
            data[field] = sorted(set().union(*(_names(r.get(field, [])) for r in rows)))
        data["mechanics"] = sorted({_name(r.get("mechanic", route)) for r in rows})
        _check(oid not in data["requires"], "self prerequisite")
        ready[oid] = data
        evidence[oid] = sorted(rows, key=lambda r: json.dumps(r, sort_keys=True, allow_nan=False))
    return groups, ready, deferred, evidence

def _inherit(rows):
    todo = deque(rows)
    while todo:
        row = rows[todo.popleft()]
        for dep in row["requires"]:
            if dep in rows:
                parent = rows[dep]
                parent["prerequisite"] = True
                if parent["priority"] > row["priority"] or row["urgent"] and not parent["urgent"]:
                    parent["priority"] = min(parent["priority"], row["priority"])
                    parent["urgent"] |= row["urgent"]
                    todo.append(dep)


def _order(row, threshold):
    tier = row["priority"]
    release = row["release"] if tier == "P3" else None
    day = _day(row["product"]) if tier == "P2" and row["product"] else 0
    aged = row["age"] >= threshold
    return (tier, not row["prerequisite"], not row["urgent"], -day, row["rank"],
            not row["repair"], not aged, -row["age"] if aged else 0,
            release is None, release or (), -row["age"], row["oracle_id"])


def _group(row):
    tier = row["priority"]
    deck = row["decks"][0] if row["decks"] and tier == "P2" else ""
    original = row["release"] if tier == "P3" and not row["urgent"] else None
    return (tier, row["prerequisite"], row["urgent"], row["owner"], row["route"],
            row["queue"], row["repair"], tuple(row["requires"]), tuple(row["fixtures"]),
            tuple(row["generated_owners"]), deck, row["product"] if tier == "P2" else "", original)


def _families(rows):
    """Connected components of exact writes within one compatible scope."""
    parent, seen = {}, {}

    def root(key):
        while key != parent[key]:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    for row in rows:
        key = row["oracle_id"]
        parent[key] = key
        for path in row["paths"]:
            other = root(seen.setdefault(path, key))
            left = root(key)
            parent[max(left, other)] = min(left, other)
    return {key: root(key) for key in parent}


def _chunks(rows, size, order):
    families = _families(rows)
    def affinity(row):
        key = row["oracle_id"]
        # Keep linked writes together, then cluster by mechanic. Aged cards
        # retain their place ahead of ordinary work in the same priority band.
        rank = order(row)
        family = families[key]
        shared = counts[family] > 1
        return (rank[:8], not shared, family if shared else "", row["mechanics"], rank)

    counts = Counter(families.values())
    ordered = sorted(rows, key=affinity)
    for start in range(0, len(ordered), size):
        yield sorted(ordered[start:start + size], key=order)


def _packet(chunk, evidence, proven):
    head = chunk[0]
    ids = [r["oracle_id"] for r in chunk]
    packet = {key: head[key] for key in ("source", "priority", "owner", "route", "queue",
              "urgent", "prerequisite", "repair", "requires", "fixtures", "generated_owners")}
    paths = _paths([p for r in chunk for p in r["paths"].values()])
    release = {r["release"] for r in chunk if r["priority"] == "P3"}
    original = next(iter(release)) if len(release) == 1 else None
    packet.update(oracle_ids=ids, write_paths=sorted(paths.values()),
                  precons=sorted({d for r in chunk for d in r["decks"]}),
                  product_date=head["product"] or None,
                  release=dict(released_at=original[0], set=original[1]) if original else None,
                  canary=head["route"] not in proven,
                  author_writes_tests=True, author_runs_tests=False,
                  cards=[item for oid in ids for item in evidence[oid]])
    for field in ("mechanics", "tests", "hub_intents", "review"):
        packet[field] = sorted({item for r in chunk for item in r[field]})
    packet["packet_id"] = hashlib.sha256(json.dumps(packet, sort_keys=True, allow_nan=False,
                                                   separators=(",", ":")).encode()).hexdigest()
    return packet


def plan(cards, config, *, busy=(), accepted=(), held=()):
    """Build an advisory inventory from one source-qualified snapshot."""
    authors = config.get("authors", 12)
    size = config.get("packet_size", 5)
    rounds = config.get("rounds", 2)
    threshold = config.get("aging_minutes", 60)
    _check(all(type(n) is int and n > 0 for n in (authors, size, rounds, threshold))
           and rounds >= 2, "invalid queue limits")
    target = authors * rounds
    low = config.get("low_water", authors + (authors + 1) // 2)
    _check(type(low) is int and authors < low <= target, "invalid refill threshold")
    proven = _names(config.get("proven_routes", []))
    protection, reserved, owners = _Claims(), set(), set()
    protection.add(_paths(["quorune/compiler/p2_face_registry.py"]), "hub_registry")
    for field in ("protected_paths", "protected_writes"):
        protection.add(_paths(config.get(field, [])), "protected_write")
    for active in busy:
        reserved.update(_ids(active["oracle_ids"]))
        protection.add(_paths(active["write_paths"]), "busy_write")
        owners.add(_name(active["owner"]).casefold())
    held = _ids(held) | _ids(config.get("protected_ids", []))
    accepted = _ids(accepted)
    mapping = config.get("original_releases", {})
    releases = {_name(k).casefold(): v for k, v in mapping.items()}
    _check(len(releases) == len(mapping), "ambiguous release IDs")
    as_of, observed = config.get("as_of"), config.get("release_as_of")
    age = _day(as_of) - _day(observed) if observed and as_of else None
    _check(age is None or age >= 0, "future release snapshot")
    groups, rows, deferred, evidence = _snapshot(cards, held, accepted, reserved, releases)
    accepted -= held | reserved
    _inherit(rows)

    def order(row):
        return _order(row, threshold)

    grouped = defaultdict(list)
    unknown, undated = [], []
    for row in sorted(rows.values(), key=order):
        oid = row["oracle_id"]
        if row["priority"] == "P3" and not row["release"]:
            unknown.append(oid)
        if row["priority"] == "P2" and not row["product"]:
            undated.append(oid)
        missing = sorted(set(row["requires"]) - accepted)
        blocks = protection.conflicts(row["paths"])
        if row["owner"].casefold() in owners:
            blocks.append("busy_owner")
        if row["owner"].casefold() == "hub":
            blocks.append("hub_only")
        if missing or blocks:
            deferred[oid] = dict(reason="prerequisites" if missing else blocks[0],
                                 missing=missing, blocks=blocks, priority=row["priority"],
                                 demand_count=len(groups[oid]))
        else:
            grouped[_group(row)].append(row)

    chunks = [c for family in grouped.values() for c in _chunks(family, size, order)]
    packets, backlog = [], []
    claims, assigned, canaries, writers = _Claims(), {}, {}, {}
    for chunk in sorted(chunks, key=lambda c: order(c[0])):
        packet = _packet(chunk, evidence, proven)
        owner = packet["owner"].casefold()
        paths = _paths(packet["write_paths"])
        blockers = claims.conflicts(paths)
        if any(parent in paths for path in paths for parent in _ancestors(path)):
            packet["reason"] = "resolve_ancestor_claim"
        elif blockers:
            packet.update(reason="shared_write", after=blockers)
        elif owner in assigned:
            packet.update(reason="owner_pending", after=[assigned[owner]])
        elif len(packets) >= target:
            packet["reason"] = "stock_full"
        if "reason" in packet:
            backlog.append(packet)
            continue
        assigned[owner] = packet["packet_id"]
        claims.add(paths, packet["packet_id"])
        writers.update(dict.fromkeys(paths, packet["owner"]))
        if packet["canary"]:
            packet["test_canary_id"] = canaries.setdefault(packet["route"], packet["oracle_ids"][0])
        packets.append(packet)

    ready = len(packets)
    count = sum(len(p["oracle_ids"]) for p in packets)
    stock = dict(target=target, low_water=low, ready=ready, ready_cards=count,
                 shortfall=target-ready, card_shortfall=target*size-count,
                 replenish=ready <= low or count <= low*size)
    return dict(packets=packets, backlog=backlog, deferred=deferred, stock=stock,
                unknown_releases=sorted(unknown), undated_precons=sorted(undated),
                input_count=sum(map(len, groups.values())), unique_count=len(groups),
                release_as_of=observed, evidence_age_days=age, write_owners=writers, advisory_only=True)
