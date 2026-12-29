"""Play an isolated, unattended Commander Campaign through the actual guest API.

The test visitor uses projected human-seat grants and the same local policy as
the opponent. This is a repeatable integration exercise, not a human playtest.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import ExitStack
from copy import deepcopy
import os
from pathlib import Path
from time import perf_counter, process_time, sleep, time_ns
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from scripts.local_ai_eval import distribution, offline, peak_mib, source_fingerprints
from scripts.tooling_io import write_json

URL = "/api/v1/campaign"


def next_stop(state, route):
    options = state["choices"]
    if state["phase"] == "opportunity":
        liberate = [c for c in options if c["kind"] == "liberation"]
        if liberate and (route == "liberate" or route == "mixed" and len(liberate) >= 2):
            return liberate[0]
        return next(c for c in options if c["kind"] == "raid")
    return options[0]


def change_deck(state, catalog, seen):
    """Swap one owned spell while keeping its primary role and curve close."""
    cards = catalog["cards"]
    deck = deepcopy(state["loadouts"][state["selected"]]["deck"])
    library = deck["cards"]
    starter = catalog["starters"][state["starter"]]
    possible = set(starter["reserves"]) | set(starter["compatible"])
    choices = []
    for new in possible.intersection(state["collection"]) - set(library) - seen:
        for old in library:
            if old in seen or cards[old]["basic"] or cards[new]["role"] != cards[old]["role"]:
                continue
            difference = abs(cards[new]["mv"] - cards[old]["mv"])
            if difference <= 2:
                choices.append((new in starter["reserves"], difference, old, new))
    if not choices:
        return None
    _, _, old, new = min(choices)
    library[old] -= 1
    if not library[old]:
        del library[old]
    library[new] = 1
    seen.update((old, new))
    return dict(op="save_loadout", name="Siege", deck=deck, flex=[new])


class Visitor:
    def __init__(self, client, catalog, headers, save):
        self.client, self.catalog, self.headers, self.save = client, catalog, headers, save
        self.used = set()
        self.edits = 0

    @property
    def state(self):
        return self.save["state"]

    def change(self, op, **fields):
        data = {k: self.save[k] for k in ("campaign_id", "revision")}
        data["action"] = {"op": op, **fields}
        response = self.client.post(URL, headers=self.headers, json=data)
        response.raise_for_status()
        self.save = response.json()

    def prepare(self):
        for pack in self.state["packs"]:
            if not pack["presented"]:
                self.change("present", id=pack["id"])
        if offer := self.state["pending"]:
            self.change("claim", id=offer["id"], cards=offer["options"][:offer["count"]])
        if not self.state["complete"]:
            edit = change_deck(self.state, self.catalog, self.used)
            if edit:
                self.change(**edit)
                self.edits += 1

    def recruit(self, target, use_siege):
        before = self.state
        if target not in before["alliance_choices"]:
            raise ValueError("Choose an offered ally for this starter")
        self.change("recruit", starter=target)
        if self.state["starter"] != target or self.state["gold"] != before["gold"]:
            raise AssertionError("Recruitment changed gold or selected the wrong commander")
        if use_siege:
            if not self.state["bridges"].get(target, {}).get("available"):
                raise ValueError("This active deck does not have a verified adaptation")
            self.change("select_loadout", name="Siege")
        # Exercise both identities while the map is unresolved.
        self.change("lead", starter=before["starter"])
        if before["loadouts"] != self.state["loadouts"] or before["choices"] != self.state["choices"]:
            raise AssertionError("Changing commanders altered the original deck or the map")
        self.change("lead", starter=target)

    def play(self, args, row):
        from quorune.local_ai_profile import profiled_enricher, starting_list
        from quorune.protocol import PROTOCOL_VERSION
        from server.campaign_content import deck_definition
        from server.local_ai import _choose, _new_seat, _pilot_for_level

        game = self.save["game_id"]
        runtime = self.client.app.state.runtime
        actor = self.client.portal.call(runtime.actor, game)
        own = starting_list(deck_definition(self.catalog, self.state["loadouts"][self.state["selected"]]["deck"]))
        enrich = profiled_enricher(runtime.card_db, actor.service.session.engine.semantics,
                                   lambda seat: own if seat == "A" else None)
        pilot = _new_seat(_pilot_for_level, 5)
        started, cpu = perf_counter(), process_time()
        latencies, round_trips = [], []
        moves, per_turn = Counter(), Counter()
        path = "/api/v1/games/" + game
        result = "timeout"
        previous, retries, count = None, 0, 0
        while perf_counter() - started < args.timeout:
            life = self.client.portal.call(actor.inspect)
            if life["game_over"]:
                result = "draw" if life["draw"] else "win" if life["winner"] == "A" else "loss"
                break
            if life["status"] != "active" or life["commands"] >= args.commands:
                result = life["status"] if life["status"] != "active" else "limit"
                row["pause_kind"] = (life.get("pause_reason") or {}).get("kind")
                break
            if "pilot:A" not in life["pending_principals"]:
                sleep(.075)
                continue
            granted = perf_counter()
            response = self.client.get(path + "/state?full=true", headers=self.headers)
            response.raise_for_status()
            packet = response.json()["packet"]
            decision = packet.get("decision")
            if not decision or packet["principal"] != "pilot:A":
                sleep(.05)
                continue
            before = perf_counter()
            reply, memory, _ = _choose(pilot, packet, enrich, previous)
            latencies.append((perf_counter() - before) * 1000)
            row["fallback"] += int(reply.automatic_fallback)
            row["continuations"] += pilot.pilot.last_metrics["continuations"]
            count += 1
            commit = self.client.post(path + "/commands", headers=self.headers, json={
                "protocol_version": PROTOCOL_VERSION, "game_id": game, "command_id": f"visitor-{count}",
                "decision_id": decision["id"], "action_id": reply.action_id, "capability": decision["cap"],
                "expected_view_revision": packet["view_revision"], "choices": reply.choices,
            })
            commit.raise_for_status()
            receipt = commit.json()["receipt"]
            delta = (perf_counter() - granted) * 1000
            round_trips.append(delta)
            per_turn[life["turn_sequence"]] += delta
            if not receipt["ok"]:
                row["rejected"] += 1
                retries += 1
                if retries > 1:
                    result = "rejected"
                    break
                previous = "command declined"
                continue
            moves[decision["kind"]] += 1
            pilot.memory, previous, retries = memory, None, 0
            if count % 32 == 0:
                print("  Turn", life["turn_sequence"], "commands", life["commands"], flush=True)
        row.update(outcome=result, wall_s=round(perf_counter() - started, 2), cpu_s=round(process_time() - cpu, 2),
                   commands=life["commands"], turns=life["turn_sequence"], decisions=dict(moves),
                   peak_mib=peak_mib(), visitor_ms=distribution(latencies), round_trip_ms=distribution(round_trips),
                   visitor_turn_ms=distribution(per_turn.values()))


def exercise(client, args, folder, blocked):
    headers = {"X-Commander-Tab": "a" * 32}
    result = client.post("/api/v1/guests", headers=headers, json={"display_name": "Campaign playtest"})
    result.raise_for_status()
    headers["X-CSRF-Token"] = result.json()["csrf_token"]
    catalog = client.get(URL + "/catalog")
    catalog.raise_for_status()
    visitor = Visitor(client, catalog.json(), headers, client.get(URL, headers=headers).json())
    if args.ally and args.starter not in visitor.catalog["allies"].get(args.ally, {}).get("origins", ()):
        raise ValueError("The selected starter cannot recruit this ally")
    report = dict(source=source_fingerprints(), seed=args.seed, route=args.route, starter=args.starter,
                  games=[], blocked=0, complete=False, edits=0)
    with patch("server.campaign_service.secrets", SimpleNamespace(randbits=lambda n: args.seed)):
        visitor.change("new", starter=args.starter)
    visitor.prepare()
    for i in range(args.encounters):
        if i == 2 and args.ally:
            visitor.recruit(args.ally, args.siege)
        option = next_stop(visitor.state, args.route)
        assisted = option["kind"] == "boss" and i >= 7
        row = dict(step=visitor.state["step"], starter=visitor.state["starter"],
                   loadout=visitor.state["selected"], kind=option["kind"], assisted=assisted,
                   packages=[] if assisted else option["doctrines"], rejected=0, fallback=0, continuations=0)
        report["games"].append(row)
        print(i + 1, option["title"], "assisted" if assisted else "", flush=True)
        started = perf_counter()
        try:
            visitor.change("commit", choice_id=option["id"], assisted=assisted)
            row["setup_s"] = round(perf_counter() - started, 2)
            visitor.play(args, row)
            if row["outcome"] not in ("win", "draw", "loss"):
                break
            visitor.change("sync")
            if visitor.state["last_result"]["outcome"] != row["outcome"]:
                raise AssertionError("Settlement did not match the terminal state")
            before = visitor.save
            visitor.change("sync")
            if before != visitor.save:
                raise AssertionError("Duplicate settlement")
            visitor.prepare()
            row.update(gold=visitor.state["gold"], packs=len(visitor.state["packs"]),
                       occupied=len(visitor.state["boss"]["doctrines"]))
            report.update(complete=visitor.state["complete"], edits=visitor.edits)
            if report["complete"]:
                break
        except Exception as exc:
            row.update(outcome="exception", error=type(exc).__name__)
            raise
        finally:
            report["blocked"] = len(blocked)
            write_json(folder / "report.json", report, atomic=True)
            print("  ", row.get("outcome"), row.get("commands"), row.get("wall_s"), flush=True)
    return int(not report["complete"] or bool(blocked) or any(r["rejected"] or r["fallback"] for r in report["games"]))


def main(argv=None):
    from fastapi.testclient import TestClient
    from server import ServerSettings, create_app

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=os.getenv("MTG_CARD_DB"))
    parser.add_argument("--out", type=Path, default=Path("local/campaign-playthrough"))
    parser.add_argument("--route", choices=("mixed", "liberate", "raid"), default="mixed")
    parser.add_argument("--starter", default="goreclaw")
    parser.add_argument("--ally", help="Optional eligible ally to recruit after the second expedition")
    parser.add_argument("--siege", action="store_true", help="Use the adapted deck after recruitment")
    parser.add_argument("--seed", type=int, default=530701)
    parser.add_argument("--encounters", type=int, default=9)
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--commands", type=int, default=4000)
    args = parser.parse_args(argv)
    if args.siege and not args.ally:
        parser.error("--siege needs an ally")
    if not args.db or not args.db.is_file() or not 1 <= args.encounters <= 20 or min(args.timeout, args.commands) <= 0:
        parser.error("Choose a card database and positive bounds (at most 20 encounters).")
    folder = args.out.resolve() / str(time_ns())
    folder.mkdir(parents=True)
    print(folder, flush=True)
    static = folder / "static"
    static.mkdir()
    (static / "index.html").write_text("<title>Chapter test</title>", encoding="utf-8")
    settings = ServerSettings(card_db=args.db.resolve(), database=folder / "server.sqlite3", game_root=folder / "games",
                              image_cache=folder / "images", static_dir=static, card_snapshot_dir=folder / "snapshots")
    blocked = []
    with ExitStack() as stack:
        stack.enter_context(patch("server.data.CardImageCache.prefetch", new_callable=AsyncMock))
        stack.enter_context(patch("server.app.prepare_first_duel", new_callable=AsyncMock))
        for method in ("choose", "catalog"):
            stack.enter_context(patch("server.codex_pilot_provider.CodexPilotProvider." + method,
                                      side_effect=AssertionError("Unexpected provider use")))
        client = stack.enter_context(TestClient(create_app(settings)))
        stack.enter_context(offline(blocked))
        return exercise(client, args, folder, blocked)


if __name__ == "__main__":
    raise SystemExit(main())
