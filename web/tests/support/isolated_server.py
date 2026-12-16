"""Run the browser journeys in their dedicated loopback process."""

import os
from pathlib import Path
import sys
from unittest.mock import patch


def main() -> None:
    root = Path(__file__).resolve().parents[3]
    sandbox = Path(os.environ["MTG_E2E_RUNTIME_RESOLVED"]).resolve()
    if sandbox != Path(os.environ["MTG_SERVER_DATA"]).resolve() or not sandbox.is_relative_to(root / "local"):
        raise RuntimeError("Browser fixtures require an isolated local runtime")
    sys.path.insert(0, str(root))
    from server.__main__ import main as serve

    # Playwright retains unfinished games across unrelated journeys for
    # traces and replay. Give this disposable process space for the entire
    # suite. Production and the 20-slot concurrency tests use the real limit.
    sys.argv = ["server", "--host", "127.0.0.1", "--port", os.environ["MTG_E2E_SERVER_PORT"],
                "--no-open", "--no-build-browser"]
    with patch("server.site_controls.MATCH_LIMIT", 512):
        serve()


if __name__ == "__main__":
    main()
