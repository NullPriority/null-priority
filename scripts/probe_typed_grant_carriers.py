from __future__ import annotations

"""Run the registered original-source grant measurement without a corpus census."""

import argparse
import gzip
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if __package__:
    from scripts.tooling_io import read_json, write_json
else:
    _tooling_dir = str(Path(__file__).resolve().parent)
    if _tooling_dir not in sys.path:
        sys.path.insert(0, _tooling_dir)
    from tooling_io import read_json, write_json  # type: ignore[no-redef]

from quorune.carddb import CardDatabase
from quorune.work_selection_bundles import bundle_measurement_fingerprint
from scripts.typed_grant_carrier_measurement import typed_grant_carrier_measurement


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    from quorune.frontier_storage import unpack_frontier_document
    frontier = unpack_frontier_document(json.loads(gzip.decompress((ROOT / "coverage/card-unlock-frontier.json.gz").read_bytes())))
    policy = read_json(ROOT / "platform/rules-subsystems.json")["work_selection"]["coverage_family"]
    bundle = next(row for row in policy["candidate_bundles"] if row["bundle_id"] == "bundle:typed-layer-six-grant-carriers")
    diagnostic = []
    with CardDatabase(args.db) as database:
        records = {r.oracle_id: r for r in database.iter_cards(commander_legal_only=True)}
        result = typed_grant_carrier_measurement(
            frontier=frontier, bundle_id=bundle["bundle_id"], probe_id=bundle["measurement_probe_id"],
            cards_by_oracle_id=records, coverage=policy, cohort_fingerprint=bundle_measurement_fingerprint(frontier, bundle),
            database=database, diagnostic_rows=diagnostic,
        )
    write_json(args.output, {"measurement": result, "original_cards": diagnostic}, indent=2, sort_keys=False, ensure_ascii=True, trailing_newline=False, mkdir=False)
    print(json.dumps(result,indent=2,ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
