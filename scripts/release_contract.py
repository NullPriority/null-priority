"""Read-only compatibility and package gates for a local binary-only change."""

from __future__ import annotations

from contextlib import closing
import hashlib
import http.client
import json
from pathlib import Path
import re
import sqlite3

from release_slots import data_path, direct, inventory, key, read, require, sha, simple, slots


def production_flags(build: str) -> dict[str, str]:
    require(re.fullmatch(r"[a-f0-9]{40}", build), "Exact source build required")
    return {"QUORUNE_BUILD_ID": build, "VITE_TABLETOP_ENABLED": "1",
            "VITE_TABLETOP_DUAL_RENDERER": "0", "VITE_GUEST_RETURN": "1"}


def check_browser(record, files):
    proof = record["production_browser"]
    dist = {name[9:]: digest for name, digest in files.items() if name.startswith("web/dist/")}
    require(proof["environment"] == production_flags(record["build"])
            and proof["suite"] == "@browser-production-root" and proof["passed"] is True
            and proof["distribution"] == key(dist) and proof["tree"] == record["source_tree"]
            and re.fullmatch("[a-f0-9]{64}", proof["report_sha256"]), "Uncertified production browser")


def browser_only(root: Path, old: dict, new: dict) -> bool:
    """Both receipts and all their files must have passed verify first."""
    if old["build"] != new["build"]:
        return False
    def package(target):
        proof = root / "releases" / target["slot"] / "verified-release-candidate.json"
        require(sha(proof) == target["receipt"], "Hot refresh receipt changed")
        record = read(proof)
        binary = {row["path"]: row["sha256"] for row in record["file_checks"]
                  if not row["path"].startswith("app/web/dist/")}
        return record["source_tree"], binary

    return package(old) == package(new)


def storage_contract(store: Path) -> dict:
    """Bounded by schema size, independent of artwork, game and account row counts."""
    direct(store, directory=True)
    direct(store / "games", directory=True)
    result = {}
    for name in ("server", "deck-artwork", "game-performance", "coverage-requests"):
        path = direct(store / f"{name}.sqlite3")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            db.execute("PRAGMA query_only = ON")
            db.execute("BEGIN")
            schema = db.execute(
                "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"
            ).fetchall()
            require(schema, "Empty storage schema")
            result[name] = key([schema, db.execute("PRAGMA user_version").fetchone()])
            if name == "server":
                versions = [v for v, in db.execute("SELECT version FROM server_schema_migrations ORDER BY version")]
                require(versions and versions == list(range(1, versions[-1] + 1)), "Invalid migration chain")
                result["migrations"] = versions
    return result


def check_store(store: Path, expected: dict) -> None:
    require(storage_contract(store) == expected, "Incompatible storage. Use the offline migration procedure")


def identity(root: Path, state: dict | None = None) -> dict:
    data = data_path(root, state or {})
    return {path.name: [s.st_dev, s.st_ino] for path in
            [data, direct(data / "games", directory=True),
             *(direct(data / f"{prefix}.sqlite3")
               for prefix in ("server", "deck-artwork", "game-performance", "coverage-requests"))]
            for s in (path.stat(),)}


def verify(root: Path, target: dict, state: dict) -> dict:
    """The detached receipt digest is an operator input, never inferred from a directory."""
    slot = simple(target["slot"])
    package = slots(root)[slot]
    proof = package / "verified-release-candidate.json"
    require(sha(proof) == target["receipt"], "Wrong release receipt")
    record = read(proof)
    build = target["build"]
    require(record["verified"] is True and re.fullmatch("[a-f0-9]{40}", build)
            and record["build"] == record["source_commit"] == build
            and re.fullmatch("[a-f0-9]{40}", record["source_tree"]), "Wrong release identity")
    verification = record["verification"]
    require(re.fullmatch("[a-f0-9]{64}", verification["approval_sha256"])
            and {"operator_cutover", "independent_review", "pilot_standby_and_rollback",
                 "http_browser_probe", "installation_and_native", "catalog_and_precons",
                 "backup_restore_rehearsal", "compatible_storage", "rollback_rehearsal"}
            <= set(verification["checks"]), "Incomplete acceptance evidence")
    require(record["storage"] == state["storage"] and record["catalog_sha256"] == state["catalog"]
            and record["precons_sha256"] == state["precons"] and re.fullmatch("[a-f0-9]{64}", state["precons"])
            and Path(record["durable_store"]) == data_path(root, state)
            and record["compatibility"] == state["compatibility"]
            and re.fullmatch("[a-f0-9]{64}", state["compatibility"]), "Requires an offline upgrade")
    require(sha(root / "private/settings.py") == state["settings"]
            and identity(root, state) == state["identity"], "Settings or durable files were replaced")
    check_store(data_path(root, state), state["storage"])
    app = package / "app"
    files = inventory(app)
    sealed = {row["path"]: row["sha256"] for row in record["file_checks"]}
    require(len(sealed) == len(record["file_checks"]) and key(sealed) == verification["manifest"]
            and {"app/" + path: digest for path, digest in files.items()} == sealed,
            "Package inventory differs from reviewed files")
    require(direct(app / ".quorune-build").read_text("ascii").strip() == build
            and files["_quorune_rules_native.pyd"] == record["native_sha256"]
            and {"server/release_runtime.py", ".venv/Scripts/python.exe", "web/dist/index.html"} <= files.keys(),
            "Missing runtime assets")
    require(not any(path.lower().endswith((".pth", ".pyc", ".pyo", ".egg-link")) for path in files),
            "Unverified import hooks or cached bytecode")
    check_browser(record, files)
    probes = {"/": files["web/dist/index.html"]}
    for path in record["browser_probes"]:
        require(re.fullmatch(r"/assets/[a-zA-Z0-9_.-]+\.(js|css)", path), "Invalid browser probe")
        probes[path] = files["web/dist" + path]
    require(any(p.endswith(".js") for p in probes), "Missing browser asset check")
    return probes


def probe(port: int, build: str, assets: dict) -> None:
    """No proxies, credentials or redirects. Recheck the actual loopback listener."""
    def get(path: str, maximum: int) -> bytes:
        with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=2)) as client:
            client.request("GET", path, headers={"Cache-Control": "no-cache"})
            response = client.getresponse()
            data = response.read(maximum + 1)
            require(response.status == 200 and len(data) <= maximum, "Bad local response")
            return data

    health = json.loads(get("/api/v1/health", 8192))
    require(health.get("build") == build and health.get("status") == "ok"
            and health.get("authority") == "server" and health.get("protocol") == "3.0", "Wrong healthy build")
    for path, digest in assets.items():
        require(hashlib.sha256(get(path, 32 << 20)).hexdigest() == digest, "Wrong browser asset")
