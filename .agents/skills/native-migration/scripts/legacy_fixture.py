"""Generate a private paired stock Game Record v3 replay fixture.

Run from an existing stock Python environment, supplying its verified native
extension path and build hash. Only the receipt path is printed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import unittest


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build_scry_fork_reference(database, pack, output: Path) -> dict:
    """Save a real held Opt from the pinned complete interaction deck and normal commands."""
    from common import keep_all
    from quorune import CommanderSession, GameConfig
    from quorune.deck import DeckDefinition, DeckEntry

    cards = {row["id"]: row["name"] for row in pack["cards"]}
    (registered,) = [row for row in pack["decks"] if row["name"] == "Jedit Board Control"]
    commander = cards[registered["commander"]]
    main = [DeckEntry(cards[row["card"]], row["quantity"]) for row in registered["main"]]
    deck = DeckDefinition(registered["name"], [DeckEntry(commander, 1, "commander"), *main], [commander])
    # Chosen once for a normal opening with one Island and Opt in the first
    # pilot's seven; the actual registered stock game checks both facts.
    seed = 39
    config = GameConfig(
        seed=seed, starting_life=40, auto_pass_empty_priority=False,
        manual_active_main_phase=True, semantic_policy="trusted_only",
    )
    session = CommanderSession.create(database, {"A": deck, "B": deck}, config=config, seed=seed, first_player="A")
    keep_all(session)
    state = session.state
    initial_hand = [state.cards[key].printed_name for key in state.players["A"].zones["hand"]]
    if "Island" not in initial_hand or "Opt" not in initial_hand:
        raise ValueError("registered natural fork opening did not contain the pinned Island/Opt pair")

    def action(seat, kind, name=None, **fields):
        principal = f"pilot:{seat}"
        current = session.packet(principal, full=True)["decision"]
        if current is None:
            raise ValueError("stock fork has no authorized current decision")
        offers = current["ctx"]["legal"]["actions"]
        if name is None:
            (chosen,) = [row for row in offers if row["id"] == kind]
        else:
            current_zone = "battlefield" if kind == "activate" else "hand"
            live = session.state
            available = [live.cards[key].ref for key in live.players[seat].zones[current_zone]
                         if live.cards[key].printed_name == name]
            if not available:
                raise ValueError("recorded stock source is not in its expected zone")
            exact = available[0]
            (chosen,) = [row for row in offers if row.get("action") == kind
                         and (row.get("source") == exact or row.get("card") == exact
                              or exact in row["id"].split(":"))]
        result = session.act(principal, {"action_id": chosen["id"], **fields})
        if not result.ok:
            raise ValueError(f"authorized stock {kind} failed: {result.summary}")

    for _ in range(12):
        state = session.state
        if state.active_player == "A" and state.phase == "precombat_main" and state.step == "main" and state.priority_player == "A":
            break
        if state.priority_player is None:
            raise ValueError("stock setup encountered a nonpriority choice before main")
        action(state.priority_player, "pass")
    else:
        raise ValueError("stock fork opening did not reach the claimed first main phase")

    identity = state.game_id
    frames = {}

    def capture(label):
        path = output / label / identity
        session.save(path, include_review=False)
        frames[label] = {"directory": path.as_posix(), "checkpoint_sha256": digest(path / "checkpoint.json")}

    action("A", "play_land", "Island")
    action("A", "activate", "Island")
    capture("ready")
    action("A", "cast", "Opt", pay="auto")
    action("A", "pass")
    action("B", "pass")
    pending = session.state.pending_decision
    if pending is None or pending.kind != "semantic.choice" or pending.actors != ["A"]:
        raise ValueError("stock Opt did not reach an actual held private Scry")
    (choose,) = pending.payload_by_actor["A"]["legal_actions"]
    schema = choose["choice_schema"]
    if schema["shape"] != "ordered_partition" or schema["destination"] != "library_bottom" or len(schema["legal_refs"]) != 1:
        raise ValueError("stock Opt held domain differs from the exact one-card Scry contract")
    capture("held")
    accepted = session.act("pilot:A", {"action_id": "choose", "cards": {"top": [], "bottom": schema["legal_refs"]}})
    if not accepted.ok or session.state.stack:
        raise ValueError("stock Opt did not finish its authored Scry and draw")
    capture("after")
    return {"id": identity, "case": "scry-fork", "registered_deck": registered["name"], "frames": frames}


def write_receipt(result: dict, output: Path, stock_digest: str, pack: Path) -> Path:
    receipt = output / "reference-fixture.json"
    result.update(stock_extension=stock_digest, source_pack_sha256=digest(pack))
    receipt.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return receipt


def build_reference(
    *,
    repo: Path,
    pack: Path,
    db: Path,
    output: Path,
    extension: Path,
    extension_sha256: str,
    case: str = "pass",
) -> Path:
    repo = repo.resolve(strict=True)
    pack = pack.resolve(strict=True)
    db = db.resolve(strict=True)
    extension = extension.resolve(strict=True)
    output = output.resolve()
    trusted_digest = extension_sha256.lower()
    if digest(extension) != trusted_digest:
        raise ValueError("stock extension hash differs from the verified build receipt")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("fixture output must be a new or empty private directory")

    # Load the verified stock file even when another native extension is
    # installed beside the worktree. Reference test helpers come from repo.
    sys.path[:0] = [str(extension.parent), str(repo), str(repo / "tests")]
    from test_native_game_certification import PythonReferenceWitness, reference_deck
    from quorune.carddb import CardDatabase
    from quorune.native_rules import native

    if Path(native.__file__).resolve(strict=True) != extension or digest(extension) != trusted_digest:
        raise ValueError("the reference engine loaded a different stock extension")

    output.mkdir(parents=True, exist_ok=True)
    reference_pack = json.loads(pack.read_bytes())
    if case == "scry-fork":
        with CardDatabase(str(db)) as database:
            result = build_scry_fork_reference(database, reference_pack, output)
        return write_receipt(result, output, trusted_digest, pack)
    with CardDatabase(str(db)) as database:
        game = PythonReferenceWitness(
            unittest.TestCase(),
            database,
            reference_deck(reference_pack),
            2,
        )
        identity = game.session.state.game_id
        if case == "pass":
            before = output / "before" / identity
            stock_after = output / "stock-after" / identity
            game.session.save(before, include_review=False)
            game.play(0, "pass")
            game.session.save(stock_after, include_review=False)
            result = {
                "id": identity,
                "before": before.as_posix(),
                "stock_after": stock_after.as_posix(),
                "before_checkpoint_sha256": digest(before / "checkpoint.json"),
                "after_checkpoint_sha256": digest(stock_after / "checkpoint.json"),
            }
        elif case in ("cast-response", "cast-resolution"):
            def capture(label, frames):
                path = output / label / identity
                game.session.save(path, include_review=False)
                frames[label] = {
                    "directory": path.as_posix(),
                    "checkpoint_sha256": digest(path / "checkpoint.json"),
                }

            frames = {}
            game.play(0, "play_land", source="Mountain")
            capture("a-land", frames)
            game.play(0, "activate", source="Mountain")
            capture("a-mana", frames)
            game.play(0, "cast", source="Lightning Bolt", target=1)
            capture("a-cast", frames)
            game.play(0, "pass")
            capture("offer-b", frames)
            game.play(1, "activate", source="Mountain")
            capture("b-mana", frames)
            game.play(1, "cast", source="Lightning Bolt", target=0)
            capture("b-cast", frames)
            if case == "cast-resolution":
                def pass_next(label):
                    # ReferenceWitness.play checks the seat's actual issued Pass.
                    active = game.session.state.priority_player
                    if active not in game.seats:
                        raise ValueError("the reference frame has no live priority owner")
                    game.play(game.seats.index(active), "pass")
                    capture(label, frames)

                pass_next("pass-b-after-response")
                pass_next("resolve-top-bolt")
                top = game.session.state
                if len(top.stack) != 1 or top.players["A"].life != 37 or top.players["B"].life != 40:
                    raise ValueError("the response did not resolve above the earlier spell")
                pass_next("pass-first-after-top")
                pass_next("resolve-lower-bolt")
                lower = game.session.state
                if lower.stack or lower.players["A"].life != 37 or lower.players["B"].life != 37:
                    raise ValueError("the earlier spell did not resolve independently")
                pass_next("pass-first-empty")
                pass_next("advance-empty")
                ready = game.session.state
                if ready.phase != "combat" or ready.step != "beginning_combat" or ready.stack:
                    raise ValueError("the empty priority round did not begin combat")
                seat = ready.priority_player
                principal = f"pilot:{seat}"
                packet = game.session.packet(principal, full=True)
                offers = packet["decision"]["ctx"]["legal"]["actions"]
                (concede,) = [offer for offer in offers if offer["id"] == "concede"]
                reply = game.session.act(principal, {
                    "action_id": concede["id"],
                    "choices": {"confirm_concede": True},
                })
                if not reply.ok or not game.session.state.game_over:
                    raise ValueError("the confirmed reference concession did not end the match")
                capture("terminal-concession", frames)
            result = {"id": identity, "frames": frames}
        else:
            raise ValueError("unrecognized legacy fixture case")

    return write_receipt(result, output, trusted_digest, pack)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("repo", "pack", "db", "output", "stock-extension"):
        parser.add_argument(f"--{option}", required=True, type=Path)
    parser.add_argument("--stock-extension-sha256", required=True)
    parser.add_argument("--case", choices=("pass", "cast-response", "cast-resolution", "scry-fork"), default="pass")
    args = parser.parse_args()
    receipt = build_reference(
        repo=args.repo,
        pack=args.pack,
        db=args.db,
        output=args.output,
        extension=args.stock_extension,
        extension_sha256=args.stock_extension_sha256,
        case=args.case,
    )
    print(receipt)


if __name__ == "__main__":
    main()
