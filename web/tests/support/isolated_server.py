"""Run the browser journeys in their dedicated loopback process."""

from contextlib import ExitStack
from functools import partial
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
    with ExitStack() as stack, patch("server.site_controls.MATCH_LIMIT", 512):
        if os.environ.get("MTG_E2E_INTERACTIONS") == "1":
            sys.path.insert(0, str(root / "tests"))
            from server.app import create_app
            from interaction_server import interaction_app
            stack.enter_context(patch("server.app.create_app", partial(interaction_app, create_app, stack)))
        serve()


if __name__ == "__main__":
    main()
