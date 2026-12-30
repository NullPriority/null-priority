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

    receipt = output / "reference-fixture.json"
    result.update(stock_extension=trusted_digest, source_pack_sha256=digest(pack))
    receipt.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("repo", "pack", "db", "output", "stock-extension"):
        parser.add_argument(f"--{option}", required=True, type=Path)
    parser.add_argument("--stock-extension-sha256", required=True)
    parser.add_argument("--case", choices=("pass", "cast-response", "cast-resolution"), default="pass")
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
