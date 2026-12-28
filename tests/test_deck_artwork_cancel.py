from __future__ import annotations

import asyncio
import base64
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket
import struct
from tempfile import TemporaryDirectory
from threading import Barrier, Event
from time import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, Mock, patch
import zlib
from zipfile import ZipFile

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from quorune import CardDatabase, DeckDefinition, deck_list_fingerprint
from quorune.deck import DeckEntry
from quorune.card_printing import CardPrinting
from scripts.build_test_database import build_fixture_database
from artwork_authorization import grant_artwork
from server.artwork_studio_layers import (
    _composite, _image_layer, _reveal_source, _respect_glass_panel, _rigid_highlight, apply_registered_lettering,
)
from server.deck_artwork import ArtworkConflict, ArtworkDeck, ArtworkPresentation, ArtworkStore
from server.deck_artwork_batch import BatchFace, DeckArtworkBatches, suggested_commander_title
from server.deck_artwork_routes import register_deck_artwork_routes
from server.deck_artwork_queue import ArtworkRenderQueue
from server.openai_artwork_provider import _https_image_transport
from server.store import ServerStore


_FIXTURE = Path(__file__).parent / "fixtures" / "hand-library-redraw-cards.json"


def _png(color: bytes) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00" + color)) + chunk(b"IEND", b""))


_GENERATED = _png(b"\x00\x00\xff")
_RETAINED = _png(b"\x00\xff\x00")


class _CooperativeImages:
    def __init__(self):
        self.prompts: list[tuple[str, str]] = []
        self.inflight = Event()
        self.signal_observed = Event()
        self.allow_settle = Event()

    def generate(self, *, theme, subject):
        raise AssertionError("The application must use the provider's explicit cancellation hook")

    def generate_cancelable(self, *, theme, subject, cancel):
        self.prompts.append((theme, subject))
        if len(self.prompts) == 3:
            self.inflight.set()
            if not cancel.wait(10):
                raise AssertionError("The running face should receive its own cancellation")
            self.signal_observed.set()
            if not self.allow_settle.wait(10):
                raise AssertionError("The test did not release the cancelled request")
            raise TimeoutError("The local artwork request was cancelled")
        return _GENERATED


class ArtworkConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_async_drain_rechecks_jobs_before_releasing_lease(self):
        from server.deck_artwork_queue import run_recipe_workers

        worker = AsyncMock()
        drain = AsyncMock(side_effect=[False, True])
        await asyncio.wait_for(run_recipe_workers(1, worker, Mock(return_value=True), drain), timeout=5)
        self.assertEqual(2, drain.await_count)
        self.assertEqual(2, worker.await_count)

    def test_checkpoint_is_bound_to_exact_recipe_and_verifies_bytes(self):
        from server.artwork_recovery import DraftCheckpoint

        with TemporaryDirectory() as directory:
            database = Path(directory) / "gallery.sqlite3"
            original = DraftCheckpoint(database, "run", "example", {"recipe": "a", "version": 1})
            original.save(_GENERATED, attached=False)
            self.assertEqual((_GENERATED, False), original.read())
            for run, template, recipe in (("other", "example", "a"), ("run", "other", "a"), ("run", "example", "b")):
                changed = DraftCheckpoint(database, run, template, {"recipe": recipe, "version": 1})
                self.assertIsNone(changed.read())
            original.path.write_bytes(original.path.read_bytes()[:-1])
            with self.assertRaises(ValueError):
                original.read()

    async def test_heartbeat_retries_storage_without_restarting_render(self):
        from server.deck_artwork import ArtworkStorageBusy
        from server.deck_artwork_queue import run_recipe_workers

        renewed = Event()
        calls = []

        def renew():
            calls.append("renew")
            if len(calls) == 1:
                raise ArtworkStorageBusy("Transient writer")
            renewed.set()
            return True

        async def render():
            self.assertTrue(await asyncio.to_thread(renewed.wait, 5))

        worker = AsyncMock(side_effect=render)
        release = Mock(return_value=True)
        with patch("server.deck_artwork_queue._HEARTBEAT_SECONDS", .01):
            await run_recipe_workers(1, worker, renew, release)
        worker.assert_awaited_once()
        release.assert_called_once()
        self.assertGreaterEqual(len(calls), 2)

    async def test_admission_holds_new_jobs_under_pressure_and_recovers(self):
        from server.artwork_admission import AdaptiveAdmission

        with patch("server.artwork_admission.os.cpu_count", return_value=8):
            gate = AdaptiveAdmission(500, Path.cwd())
        gate.sample = Mock(side_effect=[(16, 50, .1), (3, 50, .1), (16, 50, .1), (16, 50, .1)])
        with patch("server.artwork_admission.monotonic", side_effect=[100, 110, 110, 125, 150]):
            gate.refresh()
            initial = gate.limit
            gate.refresh()
            held = gate.limit
            self.assertLess(held, initial)
            gate.refresh()
            self.assertEqual(held, gate.limit)
            gate.refresh()
            self.assertGreater(gate.limit, held)
            self.assertLessEqual(gate.limit, gate.ceiling)

    def test_ocr_queues_across_reader_instances(self):
        from server.deck_artwork_media import _WindowsPortraitReader

        readers = [_WindowsPortraitReader(Path("unused"), "") for _ in range(3)]
        started = [Event() for _ in readers]
        release = Event()

        def scan(_exe, _command, index):
            started[index].set()
            self.assertTrue(release.wait(5))
            return index

        with patch("server.deck_artwork_media._run_windows_ocr", side_effect=scan), ThreadPoolExecutor(3) as pool:
            first = [pool.submit(readers[i], i) for i in range(2)]
            try:
                self.assertTrue(all(event.wait(2) for event in started[:2]))
                third = pool.submit(readers[2], 2)
                self.assertFalse(started[2].wait(.1))
                self.assertFalse(third.done())
            finally:
                release.set()
            self.assertEqual([0, 1, 2], [job.result() for job in [*first, third]])

    async def test_remote_baseline_holds_201st_call_and_releases_all(self):
        queue = ArtworkRenderQueue(Mock(), workers=500)
        gate = queue.admission
        gate.sample = Mock(return_value=(24, 50, .2))
        self.assertEqual((200, 500), (gate.limit, gate.ceiling))
        self.assertEqual(5, ArtworkRenderQueue(Mock(), workers=5).admission.limit)
        full, release = asyncio.Event(), asyncio.Event()
        started = 0

        async def fake_provider(call, *, limiter):
            nonlocal started
            started += 1
            self.assertEqual(500, limiter.total_tokens)
            if started == 200:
                full.set()
            await release.wait()
            return call()

        with patch("server.deck_artwork_queue.to_thread.run_sync", new=fake_provider):
            async with asyncio.TaskGroup() as group:
                tasks = [group.create_task(queue.run_provider(str, i)) for i in range(201)]
                await asyncio.wait_for(full.wait(), 5)
                self.assertEqual((200, 200), (started, gate.running))
                release.set()
            self.assertEqual([str(i) for i in range(201)], [task.result() for task in tasks])
            self.assertEqual(0, gate.running)

    async def test_expansion_requires_throughput_and_clear_proof_queue(self):
        from server.artwork_admission import AdaptiveAdmission

        gate = AdaptiveAdmission(500, Path.cwd())
        gate.sample = lambda: (24, 50, .2)
        gate.running = 199
        gate.refresh()
        self.assertEqual(200, gate.limit)
        for expected in range(225, 526, 25):
            gate.completions = 10
            gate.running = gate.limit - 1
            gate.refresh_at = 0
            gate.refresh()
            self.assertEqual(min(expected, 500), gate.limit)
        gate.proofs_pending = 16
        gate.refresh_at = 0
        gate.refresh()
        self.assertEqual(250, gate.limit)
        gate.congestion()
        self.assertEqual(250, gate.limit)

    async def test_repeated_provider_errors_slow_admission(self):
        queue = ArtworkRenderQueue(Mock(), workers=500)
        queue.admission.sample = lambda: (24, 50, .2)
        for _ in range(3):
            with self.assertRaises(TimeoutError):
                async with queue.admission:
                    raise TimeoutError
        self.assertEqual(100, queue.admission.limit)
        self.assertEqual(0, queue.admission.running)

    async def test_codex_admits_500_and_queues_the_next_render(self):
        from server.codex_artwork_provider import CodexArtworkProvider, CodexArtworkSettings

        binary = Path.cwd() / "codex.exe"
        for invalid in (0, 501, True):
            with self.assertRaises(ValueError):
                CodexArtworkSettings(binary, render_workers=invalid)
        provider = CodexArtworkProvider(CodexArtworkSettings(binary, render_workers=500))
        queue = ArtworkRenderQueue(Mock(), workers=provider.settings.render_workers)
        full, release = asyncio.Event(), asyncio.Event()
        started = 0

        async def claim(start):
            return True

        async def render():
            nonlocal started
            self.assertTrue(provider.slots.acquire(blocking=False))
            try:
                started += 1
                if started == 500:
                    full.set()
                await release.wait()
            finally:
                provider.slots.release()

        async with asyncio.TaskGroup() as group:
            for _ in range(501):
                group.create_task(queue.admit(render, claim=claim))
            await asyncio.wait_for(full.wait(), timeout=10)
            self.assertEqual(started, 500)
            self.assertFalse(provider.slots.acquire(blocking=False))
            release.set()
        self.assertEqual(started, 501)


class DeckArtworkCancellationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

    def test_deck_typography_specimens_cover_catalog_and_detect_case_and_size_drift(self):
        from hashlib import sha256
        from server.artwork_template_catalog import load_artwork_recipes, artwork_recipe_brief
        from server.artwork_studio_direction import ArtworkDirection
        from server.artwork_typography import TypographyProfile, reference_png, typography_prompt, validate_typography
        from server.deck_artwork_media import PortraitReading
        from quorune.carddb import PrintedCardFace

        catalog = load_artwork_recipes(self.root)
        ingredients = {(item.group, item.id): item.direction for item in catalog.ingredients}
        profile = TypographyProfile()
        modes = set()
        for preset in catalog.presets:
            direction = ArtworkDirection.from_brief(artwork_recipe_brief(preset, ingredients, {}))
            resolved = profile.resolved(direction.integrated_lettering)
            modes.add(resolved.mode)
            self.assertEqual("strict" if direction.integrated_lettering else "balanced", resolved.mode)
            self.assertIn("Title 72px", typography_prompt(resolved))
            self.assertEqual(reference_png(profile), reference_png(resolved))
        self.assertEqual({"balanced", "strict"}, modes)
        strict = profile.resolved(True)
        sample = reference_png(strict)
        reading = PortraitReading(sha256(sample).hexdigest(), (1008, 1408), ("MOUNTAIN", "Basic Land"),
                                  line_height=(100, 36))
        face = PrintedCardFace("Mountain", "", "Basic Land", "", None, None, None, None, (), 0, 1)
        check = validate_typography(strict, sample, face, reading=reading)
        self.assertEqual("review", check["status"])
        self.assertTrue(any("capitalization" in issue for issue in check["warnings"]))
        self.assertTrue(any("height" in issue for issue in check["warnings"]))

    def test_stat_anchor_uses_trim_and_exempts_special_panels(self):
        from hashlib import sha256
        from server.artwork_typography import TypographyProfile, reference_png, typography_prompt, validate_typography
        from server.deck_artwork_media import PortraitReading
        from quorune.carddb import PrintedCardFace

        profile = TypographyProfile().resolved(True)
        png = reference_png(profile)
        face = PrintedCardFace("Iron Vale", "", "Creature — Elf", "", "2", "2", None, None, (), 0, 1)
        self.assertIn("95.7%", typography_prompt(profile))
        self.assertIn("94.2%", typography_prompt(profile))
        for family in ("serif", "sans", "mono"):
            for size in (44, 68, 88):
                sample = reference_png(TypographyProfile(family=family, stats_size=size))
                with Image.open(io.BytesIO(sample)) as image:
                    # Isolate the actual ink of the stat from the thin guide on its left.
                    box = image.convert("L").point(lambda v: 255 if v > 200 else 0).getbbox()
                    self.assertIsNotNone(box)
                    ink = image.crop((650, 1290, 1008, 1408)).convert("L").point(lambda v: 255 if v > 200 else 0)
                    left, top, right, bottom = ink.getbbox()
                    self.assertAlmostEqual(.957, (1290 + (top + bottom) / 2) / 1408, delta=.004)
                    self.assertAlmostEqual(.942, (650 + right) / 1008, delta=.008)
                    self.assertLess(bottom, ink.height)

        def measured(x, y, card=face):
            reading = PortraitReading(sha256(png).hexdigest(), (1008, 1408), ("Iron Vale", card.type_line, "2/2"),
                                      line_y=(60, 1000, y * 1408 - 25), line_height=(55, 36, 50),
                                      line_right=(300, 430, x * 1008))
            return validate_typography(profile, png, card, reading=reading)

        aligned = measured(.942, .957)
        self.assertEqual(95.7, aligned["measurements"]["stats_center_percent"])
        self.assertFalse(any(w.startswith("Stats ") for w in aligned["warnings"]))
        high = measured(.942, .86)
        self.assertTrue(any(w.startswith("Stats sit") for w in high["warnings"]))
        centered = measured(.55, .957)
        self.assertTrue(any(w.startswith("Stats end") for w in centered["warnings"]))
        special = PrintedCardFace("Iron Vale", "", "Creature — Elf", "", "2", "2", None, None, (), 0, 1,
                                  layout="flip")
        self.assertNotIn("stats_center_percent", measured(.55, .86, special)["measurements"])
        self.assertNotIn("stats_center_percent", measured(.55, .86,
                         PrintedCardFace("Iron Vale", "", "Land", "", None, None, None, None, (), 0, 1))["measurements"])

    def test_single_and_bulk_share_deck_specimen_and_guard_strict_drafts(self):
        from common import DB_PATH
        from server.artwork_type_policy import pinned
        from server.artwork_typography import reference_png
        catalog = self.enterContext(CardDatabase(DB_PATH))
        store = ServerStore(self.root / "server.sqlite3")
        owner, token = store.create_guest("Type designer")
        grant_artwork(store, owner["guest_id"])
        deck = DeckDefinition("Proof", [DeckEntry("Forest", quantity=2), DeckEntry("Forest"), DeckEntry("Sol Ring")], [])
        saved = store.save_library_deck(owner["guest_id"], deck, fingerprint=deck_list_fingerprint(deck), previous_id=None)
        key = ArtworkDeck.from_deck(owner["guest_id"], saved["id"], deck)
        original = self.root / "original.png"
        original.write_bytes(_RETAINED)
        calls = []

        def render(*, prompt, typography_png, image=None):
            calls.append((prompt, typography_png))
            return _GENERATED

        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, card_db=catalog)
        app.state.images = SimpleNamespace(get=AsyncMock(return_value=(original, "image/png")))
        provider = SimpleNamespace(generate_full_card=render, edit_full_card=render)
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=None):
            art = register_deck_artwork_routes(app, self.root / "art.sqlite3", provider=provider)
        client = self.enterContext(TestClient(app))
        client.headers.update({"Authorization": f"Bearer {token}"})
        base = f"/api/v1/me/decks/{saved['id']}/artwork"
        endpoint = base + "/typography"
        recipe = "Template recipe:\nLettering integration: 90"
        revision = {"deck_revision": key.digest}
        profile = client.get(endpoint).json()["profile"]
        self.assertEqual("auto", profile["mode"])
        self.assertEqual(422, client.put(endpoint, json={**revision, "profile": {"title_size": 250}}).status_code)
        self.assertEqual(409, client.put(endpoint, json={"deck_revision": "0" * 64, "profile": profile}).status_code)
        profile.update(title_size=68, family="mono")
        self.assertEqual(200, client.put(endpoint, json={**revision, "profile": profile}).status_code)
        specimen = base64.b64decode(client.get(endpoint).json()["reference_url"].split(",")[1])
        plan = {**revision, "scope": "all", "selected_recipe": recipe}
        with patch("server.deck_artwork_routes.fit_generated_portrait", return_value=_GENERATED), \
                patch("server.artwork_typography._reader", return_value=None):
            single = client.post(base + "/candidates/generate", json={
                **revision, "oracle": catalog.lookup("Forest", fuzzy=False).oracle_id, "face": 0,
                "kind": "full_card", "art_direction": recipe})
            self.assertEqual(202, single.status_code, single.text)
            batch = client.post(base + "/recipes/queue", json=plan)
            self.assertEqual(202, batch.status_code, batch.text)
        self.assertEqual(2, len(calls))
        for prompt, png in calls:
            self.assertIn("Deck typography (strict)", prompt)
            self.assertIn("Title 68px", prompt)
            self.assertEqual(specimen, png)
        rows = client.get(base).json()["candidates"]
        self.assertEqual(2, len(rows))
        for row in rows:
            self.assertEqual("unverified", row["typography_check"]["status"])
            self.assertTrue(row["text_check_warning"])
        by_face = {(r["oracle"], r["face"]): art.image(key, r["id"]).presentation.face_digest for r in rows}
        result = art.apply_ready_faces(key, None, [(r["id"], r["attempt"]) for r in rows],
                                       lambda oracle, face, _: (by_face[oracle, face], True), override_manual_review=True)
        self.assertFalse(result["applied"])
        self.assertEqual(2, result["manual_review"])
        profile.update(title_size=80)
        client.put(endpoint, json={**revision, "profile": profile}).raise_for_status()
        self.assertEqual(specimen, reference_png(pinned(art, key, rows[0]["id"])))
        preview = client.post(base + "/recipes/queue", json={**plan, "preview_only": True}).json()
        self.assertEqual(["waiting", "waiting"], [f["state"] for f in preview["faces"]])

        # The native face list has entry indices, not a quantity. Combine all entries
        # exactly as the editor does, including copies that were split across printings.
        forest = catalog.lookup("Forest", fuzzy=False).oracle_id
        faces = [{"oracle": forest, "face": 0, "copy_number": n} for n in (1, 2, 3)]
        recipe_profile = {**profile, "title_size": 76, "mode": "strict"}
        spec = client.post(endpoint + "/preview", json={**revision, "profile": recipe_profile})
        self.assertEqual(profile, client.get(endpoint).json()["profile"])
        planned = {**plan, "faces": faces, "selected_recipe": recipe + "\nTypography: " + json.dumps(recipe_profile)}
        def states(payload):
            response = client.post(base + "/recipes/queue", json={**payload, "preview_only": True})
            self.assertEqual(200, response.status_code, response.text)
            return [item["state"] for item in response.json()["faces"]]

        self.assertEqual(["waiting"] * 3, states(planned))
        invalid = [{**faces[0], "copy_number": 4}]
        self.assertEqual(409, client.post(base + "/recipes/queue", json={
            **planned, "faces": invalid, "preview_only": True}).status_code)
        with patch("server.deck_artwork_routes.fit_generated_portrait", return_value=_GENERATED), \
                patch("server.artwork_typography._reader", return_value=None):
            client.post(base + "/recipes/queue", json=planned).raise_for_status()
        self.assertEqual(5, len(calls))
        for prompt, sheet in calls[-3:]:
            self.assertIn("Title 76px", prompt)
            self.assertNotIn("Typography: {", prompt)
            self.assertEqual(base64.b64decode(spec.json()["reference_url"].split(",")[1]), sheet)
        self.assertEqual(["ready"] * 3, states(planned))
        changed = {**recipe_profile, "title_size": 78}
        self.assertEqual(["waiting"] * 3, states({**planned, "selected_recipe":
                                                 recipe + "\nTypography: " + json.dumps(changed)}))

    def test_typography_mode_is_part_of_draft_and_applied_recipe_identity(self):
        from server.artwork_recipe_library import ArtworkRecipeLibrary
        from server.artwork_type_policy import save
        from server.artwork_typography import TypographyProfile

        art = ArtworkStore(self.root / "identity.sqlite3")
        library = ArtworkRecipeLibrary(art)
        deck = ArtworkDeck("owner", "deck", "f" * 64)
        brief = "Template recipe:\nLettering integration: 90"
        face = ArtworkPresentation("full_card", "a" * 64, None)
        save(art, deck, TypographyProfile())
        identifier, attempt, *_ = art.begin_generation(deck, "forest", 0, "", presentation=face, art_direction=brief)
        art.finish_generation(deck, identifier, attempt, _GENERATED, typography_check={"mode": "strict", "status": "pass"})

        def state():
            return library.preview(deck, [("forest", 0)], brief, {}, set())["faces"][0]["state"]

        self.assertEqual("ready", state())
        save(art, deck, TypographyProfile(mode="strict"))
        self.assertEqual("waiting", state())
        save(art, deck, TypographyProfile())
        art.apply_ready_faces(deck, None, [(identifier, attempt)], lambda *_: ("a" * 64, False))
        self.assertEqual("skipped", state())
        save(art, deck, TypographyProfile(mode="strict"))
        self.assertEqual("waiting", state())

    def test_numbered_printing_survives_refresh_and_cannot_replace_the_shared_input(self):
        from server.deck_artwork import ArtworkNotFound

        store = ArtworkStore(self.root / "copies.sqlite3")
        deck = ArtworkDeck("owner", "deck", "f" * 64)
        printing = {"set_code": "lea", "collector_number": "1"}
        candidate, attempt, *_ = store.begin_generation(
            deck, "swamp", 0, "", art_direction="ink", copy_number=3, source_printing=printing,
            presentation=ArtworkPresentation("full_card", "a" * 64, None),
        )
        store.finish_generation(deck, candidate, attempt, _GENERATED)
        self.assertEqual(printing, store.source_printing(deck, candidate))
        self.assertEqual(3, store.read(deck)["candidates"][0]["copy_number"])
        with store.connection() as db:
            self.assertEqual(({("swamp#3", 0): candidate}, set()), store.ready_recipe_drafts(db, deck, "ink", {}))
        result = store.apply_ready_faces(deck, None, [(candidate, attempt)], lambda *_: ("a" * 64, False))
        self.assertEqual(3, result["applied"][0]["copy_number"])
        self.assertTrue(store.read(deck)["candidates"][0]["is_selected"])
        with self.assertRaises(ArtworkNotFound):
            store.image(deck, result["revision"], face=("swamp", 0))

    def test_generate_all_skips_matching_applied_art_and_reuses_a_pending_review(self):
        from server.artwork_recipe_library import ArtworkRecipeLibrary, RecipeAssignmentRequest

        store = ArtworkStore(self.root / "recipes.sqlite3")
        library = ArtworkRecipeLibrary(store)
        deck = ArtworkDeck("owner", "deck", "d" * 64)
        recipe = "Template recipe:\nEngraved brass"
        digest = "a" * 64
        presentation = ArtworkPresentation("full_card", digest, None)

        def generate(oracle, brief, png, reference=None):
            candidate, attempt, *_ = store.begin_generation(deck, oracle, 0, "", art_direction=brief,
                                                            presentation=presentation, source_printing=reference)
            store.finish_generation(deck, candidate, attempt, png)
            return candidate

        current = generate("commander", recipe, _GENERATED)
        other = generate("different", "Other recipe", _RETAINED)
        ready = generate("new-draft", recipe, _RETAINED)
        for candidate in (current, other):
            asset = store.image(deck, candidate).asset
            store.review(deck, candidate, True, presentation_review=(asset, digest, None))
        store.select_revision(deck, store.create_revision(deck, "Installed art", [current, other]))
        # The selected asset retains its provenance even after its original draft is removed.
        store.remove(deck, current)
        self.assertNotIn("printing_recipes", store.read(deck))
        index = store.read(deck, include_recipes=True)["printing_recipes"]
        self.assertEqual(recipe, index["briefs"][index["keys"]["commander/0"]])
        self.assertEqual(index["keys"][ready], index["keys"]["commander/0"])
        self.assertEqual("Other recipe", index["briefs"][index["keys"]["different/0"]])
        faces = [("commander", 0), ("different", 0), ("new-draft", 0), ("different-printing", 0), ("pinned", 0)]
        reference = {"set_code": "m20", "collector_number": "280"}
        printing = CardPrinting.from_dict(reference)
        pinned = generate("pinned", recipe, _RETAINED, reference)
        generate("different-printing", recipe, _RETAINED)
        run, lease = library.queue(deck, "all", faces, selected_recipe=recipe, source_printings={
            ("different", 0): printing, ("different-printing", 0): printing, ("pinned", 0): printing,
        })
        self.assertEqual({"skipped": 1, "ready": 2, "waiting": 2}, library.queue_status(deck)["counts"])
        projected = library.queue_status(deck)["faces"]
        self.assertEqual(ready, projected[2]["candidate"])
        self.assertIsNone(projected[3]["candidate"])
        self.assertEqual(pinned, projected[4]["candidate"])
        self.assertEqual((recipe, "different", 0), library.next_face(deck, run, lease))
        library.release(run, lease)
        library.assign(deck, RecipeAssignmentRequest(deck_revision=deck.digest, scope="all", name="Brass", brief=recipe))
        resumed, second_lease = library.queue(deck, "all", faces)
        self.assertEqual(run, resumed)
        self.assertEqual(printing, library.source_printing(resumed, "different", 0))
        library.release(resumed, second_lease)
        generate("commander", "A newer draft with a different recipe", _RETAINED)
        generate("new-draft", "Second experiment", _GENERATED)
        plan = library.preview(deck, [("commander", 0), ("new-draft", 0)], recipe, {}, set())
        self.assertEqual(["skipped", "ready"], [face["state"] for face in plan["faces"]])
        store.begin_generation(deck, "busy", 0, "", art_direction=recipe, presentation=presentation)
        self.assertEqual("skipped", library.preview(deck, [("busy", 0)], recipe, {}, set())["faces"][0]["state"])
        run, needed = library.queue(deck, "all", [("commander", 0)], selected_recipe=recipe,
                                  source_printings={("commander", 0): printing})
        self.assertIsNotNone(needed)
        self.assertEqual({"waiting": 1}, library.queue_status(deck)["counts"])
        self.assertEqual((recipe, "commander", 0), library.next_face(deck, run, needed))

    def test_split_lands_queue_and_approve_all_seventeen_distinct_prints_atomically(self):
        from server.artwork_recipe_library import ArtworkRecipeLibrary
        from server.deck_artwork import ArtworkConflict, recipe_item, recipe_destination
        from quorune.card_printing import CardPrinting

        path = self.root / "prints.sqlite3"
        store = ArtworkStore(path)
        library = ArtworkRecipeLibrary(store)
        deck = ArtworkDeck("owner", "lands", "f" * 64)
        destinations = [(recipe_item(name, n), 0) for name, count in (("swamp", 8), ("mountain", 9))
                        for n in range(1, count + 1)]
        inputs = {key: CardPrinting(set_code="lea", collector_number=str(i))
                  for i, key in enumerate(destinations, 1)}
        run, lease = library.queue(deck, "all", destinations, selected_recipe="ink", source_printings=inputs)
        expected = {}
        candidates = []
        for i, (item, face) in enumerate(destinations, 1):
            self.assertEqual(("ink", item, face), library.next_face(deck, run, lease))
            printing = library.source_printing(run, item, face)
            self.assertEqual(inputs[item, face], printing)
            oracle, number = recipe_destination(item)
            candidate, attempt, *_ = store.begin_generation(
                deck, oracle, face, "", art_direction="ink", copy_number=number, source_printing=printing.to_dict(),
                presentation=ArtworkPresentation("full_card", "a" * 64, None),
            )
            pixels = _png(bytes([i, 10, 99]))
            store.finish_generation(deck, candidate, attempt, pixels, text_check_warning=i % 2 == 0)
            library.settle_face(run, lease, item, face, candidate, True)
            expected[oracle, number] = pixels
            candidates.append((candidate, attempt))
        self.assertEqual(list(expected), [(r["oracle"], r["copy_number"]) for r in library.queue_status(deck)["faces"]])

        def apply(rows):
            return store.apply_ready_faces(deck, None, rows, lambda *_: ("a" * 64, False), override_manual_review=True)

        with self.assertRaises(ArtworkConflict):
            apply([*candidates, candidates[0]])
        self.assertIsNone(store.read(deck)["selected_revision"])
        self.assertFalse(any(row["approved"] for row in store.read(deck)["candidates"]))
        result = apply(candidates)
        self.assertEqual(8, result["overridden_review"])
        self.assertEqual(list(expected), [(r["oracle"], r["copy_number"]) for r in result["applied"]])
        reopened = ArtworkStore(path)
        saved = reopened.read(deck)
        self.assertEqual(result["revision"], saved["selected_revision"])
        self.assertEqual(17, len(saved["revisions"][0]["copy_faces"]))
        self.assertTrue(all(row["is_selected"] for row in saved["candidates"]))
        for (oracle, number), pixels in expected.items():
            image = reopened.image(deck, result["revision"], face=(oracle, 0), copy_number=number)
            self.assertEqual(pixels, image.png)
        preview = library.preview(deck, destinations, "ink", inputs, set())
        self.assertEqual(["skipped"] * 17, [row["state"] for row in preview["faces"]])
        inputs[destinations[-1]] = CardPrinting(set_code="lea", collector_number="42")
        preview = library.preview(deck, destinations, "ink", inputs, set())
        self.assertEqual(["skipped"] * 16 + ["waiting"], [row["state"] for row in preview["faces"]])

    def test_apply_all_keeps_manual_reviews_and_selects_a_single_private_revision(self):
        from server.deck_artwork_media import portrait_face_digest
        from quorune.carddb import PrintedCardFace

        catalog_path = self.root / "cards.sqlite3"
        build_fixture_database([_FIXTURE], catalog_path)
        catalog = self.enterContext(CardDatabase(catalog_path))
        store = ServerStore(self.root / "server.sqlite3")
        owner, token = store.create_guest("Artwork apply all fixture")
        _, stranger = store.create_guest("Unrelated artwork guest")
        names = ("Forest", "Mountain", "Valakut Awakening // Valakut Stoneforge", "Swamp")
        deck = DeckDefinition("Batch approval", [DeckEntry(name) for name in names], [])
        saved = store.save_library_deck(owner["guest_id"], deck, fingerprint=deck_list_fingerprint(deck), previous_id=None)
        key = ArtworkDeck.from_deck(owner["guest_id"], saved["id"], deck)
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, card_db=catalog)
        artwork = register_deck_artwork_routes(app, self.root / "art.sqlite3")
        client = self.enterContext(TestClient(app))
        auth = {"Authorization": f"Bearer {token}"}
        endpoint = f"/api/v1/me/decks/{saved['id']}/artwork"

        def draft(card, warning=False):
            fields = client.get(f"{endpoint}/faces/{card.oracle_id}/0", headers=auth).json()["card"]
            face = PrintedCardFace.from_view(fields)
            digest = portrait_face_digest(card.oracle_id, face)
            candidate, attempt, *_ = artwork.begin_generation(
                key, card.oracle_id, 0, "", presentation=ArtworkPresentation("full_card", digest, None),
                art_direction="Blue geometric fixture",
            )
            artwork.finish_generation(key, candidate, attempt, _GENERATED, text_check_warning=warning)
            return card.oracle_id, candidate, attempt

        ordinary = draft(catalog.lookup("Forest", fuzzy=False))
        warned = draft(catalog.lookup("Mountain", fuzzy=False), warning=True)
        manual = draft(catalog.lookup("Valakut Awakening // Valakut Stoneforge", fuzzy=False))
        existing = draft(catalog.lookup("Swamp", fuzzy=False))
        original_image = artwork.image(key, existing[1])
        artwork.review(key, existing[1], True, presentation_review=(original_image.asset, original_image.presentation.face_digest, None))
        prior = artwork.create_revision(key, "Original selection", [existing[1]])
        artwork.select_revision(key, prior)
        body = {"deck_revision": key.digest, "source": prior,
                "candidates": [{"candidate": item[1], "attempt": item[2]} for item in (ordinary, warned, manual)]}
        path = endpoint + "/selection/ready-drafts"
        self.assertEqual(404, client.put(path, headers={"Authorization": f"Bearer {stranger}"}, json=body).status_code)
        outdated = {**body, "candidates": [{**body["candidates"][0], "attempt": ordinary[2] + 1}]}
        self.assertEqual(409, client.put(path, headers=auth, json=outdated).status_code)
        self.assertEqual(prior, artwork.read(key)["selected_revision"])

        result = client.put(path, headers=auth, json=body)
        self.assertEqual(200, result.status_code, result.text)
        payload = result.json()
        self.assertEqual([{"candidate": ordinary[1], "oracle": ordinary[0], "face": 0}], payload["applied"])
        self.assertEqual(2, payload["manual_review"])
        workspace = client.get(endpoint, headers=auth).json()
        self.assertEqual(payload["revision"], workspace["selected_revision"])
        self.assertIsNone(workspace["publication"]["shared_revision"])
        selected = next(row for row in workspace["revisions"] if row["id"] == payload["revision"])
        self.assertEqual({ordinary[0], existing[0]}, {row["oracle"] for row in selected["faces"]})
        self.assertEqual({ordinary[1], existing[1]}, {row["id"] for row in workspace["candidates"] if row["approved"]})
        self.assertEqual(409, client.put(path, headers=auth, json=body).status_code)
        unchanged = next(row for row in selected["faces"] if row["oracle"] == existing[0])
        override = {**body, "source": payload["revision"], "candidates": body["candidates"][1:],
                    "override_manual_review": True}
        applied = client.put(path, headers=auth, json=override)
        self.assertEqual(200, applied.status_code, applied.text)
        self.assertEqual(2, applied.json()["overridden_review"])
        self.assertEqual(0, applied.json()["manual_review"])
        current = client.get(endpoint, headers=auth).json()
        revision = next(row for row in current["revisions"] if row["id"] == current["selected_revision"])
        images = {row["oracle"]: row["image_key"] for row in revision["faces"]}
        self.assertEqual(unchanged["image_key"], images[existing[0]])
        self.assertEqual({ordinary[0], warned[0], manual[0], existing[0]}, set(images))
        warning = next(row for row in current["candidates"] if row["id"] == warned[1])
        self.assertTrue(warning["text_check_warning"])
        self.assertIsNone(current["publication"]["shared_revision"])

    def test_deck_recipe_uses_all_configured_render_workers(self):
        from common import DB_PATH

        catalog = self.enterContext(CardDatabase(DB_PATH))
        store = ServerStore(self.root / "server.sqlite3")
        owner, token = store.create_guest("Recipe concurrency fixture")
        grant_artwork(store, owner["guest_id"])
        deck = DeckDefinition("Concurrent recipe", [DeckEntry(name) for name in ("Forest", "Sol Ring", "Counterspell")], [])
        saved = store.save_library_deck(owner["guest_id"], deck, fingerprint=deck_list_fingerprint(deck), previous_id=None)
        key = ArtworkDeck.from_deck(owner["guest_id"], saved["id"], deck)
        original = self.root / "original.png"
        original.write_bytes(_RETAINED)
        self.enterContext(patch("server.artwork_admission.HostSampler.__call__", return_value=(24, 50, .2)))
        simultaneous = Barrier(3, timeout=10)

        def edit_full_card(**_):
            simultaneous.wait()
            return _GENERATED

        provider = SimpleNamespace(generate_full_card=Mock(return_value=_GENERATED),
                                   edit_full_card=Mock(side_effect=edit_full_card))
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, card_db=catalog)
        app.state.images = SimpleNamespace(get=AsyncMock(return_value=(original, "image/png")))
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=Mock()):
            register_deck_artwork_routes(app, self.root / "art.sqlite3", provider=provider, render_workers=3)
        client = self.enterContext(TestClient(app))
        auth = {"Authorization": f"Bearer {token}"}
        route = f"/api/v1/me/decks/{saved['id']}/artwork/recipes/queue"
        with patch("server.deck_artwork_routes.fit_generated_portrait", return_value=_GENERATED), \
                patch("server.deck_artwork_routes.portrait_text_matches", return_value=True):
            created = client.post(route, headers=auth, json={
                "deck_revision": key.digest, "scope": "all", "selected_recipe": "Blue geometric test fixture",
            })
        self.assertEqual(202, created.status_code, created.text)
        self.assertEqual(3, provider.edit_full_card.call_count)
        run = client.get(route, headers=auth).json()["run"]
        self.assertEqual({"ready": 3}, run["counts"])
        self.assertFalse(run["active"])
        subset = {"deck_revision": key.digest, "scope": "all", "selected_recipe": "Blue geometric test fixture",
                  "faces": [{"oracle": catalog.lookup("Sol Ring", fuzzy=False).oracle_id, "face": 0}]}
        preview = client.post(route, headers=auth, json={**subset, "preview_only": True})
        self.assertEqual(200, preview.status_code, preview.text)
        planned, = preview.json()["faces"]
        original = next(row for row in run["faces"] if row["oracle"] == planned["oracle"])
        self.assertEqual({**subset["faces"][0], "state": "ready", "candidate": original["candidate"]}, planned)
        self.assertEqual(run, client.get(route, headers=auth).json()["run"])
        self.assertEqual(3, provider.edit_full_card.call_count)
        for bad in ([], subset["faces"] * 2, [{"oracle": "0" * 32, "face": 0}]):
            self.assertIn(client.post(route, headers=auth, json={**subset, "faces": bad}).status_code, (409, 422))
        queued = client.post(route, headers=auth, json=subset)
        self.assertEqual(202, queued.status_code, queued.text)
        self.assertEqual({"ready": 1}, queued.json()["run"]["counts"])
        self.assertEqual(3, provider.edit_full_card.call_count)

        # New scenes start with each original printing. An explicitly chosen printing takes priority.
        app.state.images.get.reset_mock()
        provider.edit_full_card.reset_mock(side_effect=True)
        provider.edit_full_card.return_value = _GENERATED
        forest = catalog.lookup("Forest", fuzzy=False).oracle_id
        printing = {"set_code": "m20", "collector_number": "280", "language": "en"}
        with patch("server.deck_artwork_routes.fit_generated_portrait", return_value=_GENERATED), \
                patch("server.deck_artwork_routes.portrait_text_matches", return_value=True):
            independent = client.post(route, headers=auth, json={
                "deck_revision": key.digest, "scope": "all",
                "selected_recipe": "Template recipe:\nPalette: Blue geometric fixture.\nCreative distance: new-scene",
                "source_printings": [{"oracle": forest, "face": 0, "source_printing": printing}],
            })
        self.assertEqual(202, independent.status_code, independent.text)
        self.assertEqual({"ready": 3}, client.get(route, headers=auth).json()["run"]["counts"])
        app.state.images.get.assert_any_await(forest, face=0, size="png", printing=CardPrinting.from_dict(printing))
        self.assertEqual(3, app.state.images.get.await_count)
        provider.generate_full_card.assert_not_called()
        self.assertEqual(3, provider.edit_full_card.call_count)
        self.assertTrue(all(call.kwargs["image"] == _RETAINED for call in provider.edit_full_card.call_args_list))
        prompts = [call.kwargs["prompt"] for call in provider.edit_full_card.call_args_list]
        self.assertTrue(all("Design a new illustration" in prompt and "identifying features only" in prompt for prompt in prompts))
        for name in ("Sol Ring", "Counterspell"):
            card = catalog.lookup(name, fuzzy=False)
            self.assertIsNotNone(card)
            app.state.images.get.assert_any_await(card.oracle_id, face=0, size="png", printing=None)
            prompt = next(prompt for prompt in prompts if f"Title: {name}\n" in prompt)
            self.assertIn(f"Mana cost: {card.mana_cost}\n", prompt)
            self.assertIn(f"Type: {card.type_line}\n", prompt)
            self.assertIn(f"Rules text: {card.oracle_text}\n", prompt)

    def test_six_renders_keep_fifo_order_across_queue_heartbeats(self):
        store = ArtworkStore(self.root / "queue.sqlite3")
        deck = ArtworkDeck("owner", "deck", "digest")
        attempts = [store.begin_generation(deck, "card", 0, "", art_direction="ink", queued=True)[:2]
                    for _ in range(6)]

        async def exercise():
            queue = ArtworkRenderQueue(store)
            starts = [asyncio.Event() for _ in attempts]
            releases = [asyncio.Event() for _ in attempts]
            order = []

            async def render(index):
                order.append(index)
                self.assertEqual("rendering", store.generation_status(deck, attempts[index][0])["queue_state"])
                starts[index].set()
                await releases[index].wait()
                store.finish_generation(deck, *attempts[index], _GENERATED)

            async def run(index):
                await queue.run(deck, *attempts[index], lambda: render(index))

            tasks = [asyncio.create_task(run(index)) for index in range(5)]
            try:
                await asyncio.wait_for(asyncio.gather(starts[0].wait(), starts[1].wait()), 5)
                await asyncio.sleep(0.08)
                tasks.append(asyncio.create_task(run(5)))
                await asyncio.sleep(0.025)
                self.assertEqual({0, 1}, set(order))
                for candidate, _ in attempts[2:]:
                    status = store.generation_status(deck, candidate)
                    self.assertEqual("queued", status["queue_state"])
                    self.assertIn("queued_at", status)
                    self.assertNotIn("started_at", status)
                for first in range(4):
                    releases[first].set()
                    await asyncio.wait_for(starts[first + 2].wait(), 5)
                    self.assertEqual(list(range(2, first + 3)), order[2:])
            finally:
                for signal in releases:
                    signal.set()
                await asyncio.wait_for(asyncio.gather(*tasks), 5)

        with patch("server.deck_artwork_queue._HEARTBEAT_SECONDS", 0.015):
            asyncio.run(exercise())
        self.assertTrue(all(store.generation_status(deck, candidate)["status"] == "ready" for candidate, _ in attempts))
        interrupted, attempt, *_ = store.begin_generation(deck, "card", 0, "", art_direction="ink", queued=True)
        with patch("server.deck_artwork.time", return_value=time() + 100):
            self.assertFalse(store.claim_render(deck, interrupted, attempt, start=False))
            self.assertEqual("generation_interrupted", store.generation_status(deck, interrupted)["failure"])

    def test_recipe_library_reuses_private_ingredients_and_resumes_a_scoped_queue(self):
        from server.artwork_recipe_library import (
            ArtworkRecipeLibrary, IngredientRequest, RecipeAssignmentRequest, SavedRecipeRequest, recipe_matches,
        )
        store = ArtworkStore(self.root / "recipe-library.sqlite3")
        library = ArtworkRecipeLibrary(store)
        source = ArtworkDeck("owner", "deck", "a" * 64)
        another = ArtworkDeck("owner", "other", "b" * 64)
        foreign = ArtworkDeck("another-owner", "deck", "a" * 64)
        ingredient = library.ingredient(source, IngredientRequest(
            name="Dark silk", category="surface", direction="Show a narrow rim on the fabric.",
        ))
        brief = f"Template recipe:\nSurface [user-{ingredient}]: Show a narrow rim on the fabric."
        library.recipe(source, SavedRecipeRequest(name="Nocturne", brief=brief))
        library.assign(source, RecipeAssignmentRequest(name="Nocturne", brief=brief,
                                                       deck_revision=source.digest, scope="creatures"))
        self.assertEqual("Dark silk", library.read(another)["ingredients"][0]["name"])
        self.assertEqual(brief, library.read(another)["recipes"][0]["brief"])
        self.assertEqual([], library.read(another)["assignments"])
        self.assertEqual({"ingredients": [], "recipes": [], "assignments": []}, library.read(foreign))
        self.assertTrue(recipe_matches("creatures", "Legendary Creature — Human Soldier"))
        self.assertFalse(recipe_matches("creatures", "Basic Land — Island"))
        self.assertTrue(recipe_matches("lands", "Basic Land — Island"))
        owners = [("card-a", 0), ("card-b", 0)]
        run, lease = library.queue(source, "creatures", owners)
        self.assertEqual((brief, "card-a", 0), library.next_face(source, run, lease))
        library.settle_face(run, lease, "card-a", 0, "candidate-a", True)
        library.stop(source)
        self.assertIsNone(library.next_face(source, run, lease))
        library.release(run, lease)
        self.assertEqual({"ready": 1, "waiting": 1}, library.queue_status(source)["counts"])
        resumed, next_lease = library.queue(source, "creatures", owners)
        self.assertEqual(run, resumed)
        self.assertEqual((brief, "card-b", 0), library.next_face(source, resumed, next_lease))
        self.assertIsNone(library.queue_status(foreign))

    def test_integrated_lettering_can_generate_and_import_without_ocr_but_requires_manual_approval(self):
        from quorune.carddb import PrintedCardFace
        from server.deck_artwork_media import portrait_rules_symbols

        catalog_path = self.root / "cards.sqlite3"
        build_fixture_database([_FIXTURE], catalog_path)
        catalog = self.enterContext(CardDatabase(catalog_path))
        store = ServerStore(self.root / "server.sqlite3")
        owner, token = store.create_guest("Inscribed art reviewer")
        grant_artwork(store, owner["guest_id"])
        definition = DeckDefinition("Inscription proof", [DeckEntry.from_dict({"name": "Forest"})], [])
        saved = store.save_library_deck(owner["guest_id"], definition, fingerprint=deck_list_fingerprint(definition), previous_id=None)
        key = ArtworkDeck.from_deck(owner["guest_id"], saved["id"], definition)
        queue = io.BytesIO()
        Image.new("RGB", (63, 88), "#35543f").save(queue, format="PNG")
        png = queue.getvalue()

        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, card_db=catalog)
        provider = SimpleNamespace(generate_full_card=Mock(return_value=png))
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=None):
            artwork = register_deck_artwork_routes(app, self.root / "art.sqlite3", provider=provider)
        client = self.enterContext(TestClient(app))
        auth = {"Authorization": f"Bearer {token}"}
        base = f"/api/v1/me/decks/{saved['id']}/artwork"
        forest = catalog.lookup("Forest", fuzzy=False)
        card = {"deck_revision": key.digest, "oracle": forest.oracle_id, "face": 0, "kind": "full_card"}
        theme = "Template recipe:\nLettering [inscribed-gate-hymn-lettering]: Integrate lettering into the scene."
        self.assertEqual(409, client.post(base + "/candidates/generate", json=card, headers=auth).status_code)
        with patch("server.deck_artwork_routes.portrait_text_matches", side_effect=AssertionError("OCR must not be invoked")):
            generated = client.post(base + "/candidates/generate", json={**card, "art_direction": theme}, headers=auth)
            self.assertEqual(202, generated.status_code, generated.text)
            self.assertIn("directly to quiet surfaces", provider.generate_full_card.call_args.kwargs["prompt"])
            imported = client.post(base + "/candidates/import", json={
                **card, "art_direction": theme, "png": base64.b64encode(png).decode(),
            }, headers=auth)
            self.assertEqual(201, imported.status_code, imported.text)
            self.assertEqual(422, client.post(base + "/candidates/import", json={
                **card, "art_direction": theme, "png": base64.b64encode(_GENERATED).decode(),
            }, headers=auth).status_code)
        forest_face = PrintedCardFace.from_view(forest.presentation_face(0))
        for candidate in (generated.json()["candidate"], imported.json()["candidate"]):
            self.assertEqual("ready", artwork.generation_status(key, candidate)["status"])
            proof = client.get(base + f"/candidates/{candidate}/image", headers=auth).json()
            self.assertTrue(proof["card"]["manual_text_review"])
            review = {
                "deck_revision": key.digest, "approved": True, "image_sha256": proof["image_sha256"],
                "legibility_confirmed": True, "glyphs_confirmed": True, "mana_symbols": "",
                "rules_symbols": portrait_rules_symbols(forest_face),
            }
            path = base + f"/candidates/{candidate}/review"
            self.assertEqual(409, client.put(path, json=review, headers=auth).status_code)
            self.assertEqual(409, client.put(path, json={
                **review, "image_sha256": "0" * 64, "accept_text_check_warning": True,
            }, headers=auth).status_code)
            accepted = client.put(path, json={**review, "accept_text_check_warning": True}, headers=auth)
            self.assertEqual(200, accepted.status_code, accepted.text)

    def test_narrow_generated_art_is_recomposed_once_and_submission_is_idempotent(self):
        catalog_path = self.root / "cards.sqlite3"
        build_fixture_database([_FIXTURE], catalog_path)
        catalog = self.enterContext(CardDatabase(catalog_path))
        store = ServerStore(self.root / "server.sqlite3")
        owner, token = store.create_guest("Portrait correction artist")
        grant_artwork(store, owner["guest_id"])
        definition = DeckDefinition("Portrait correction", [DeckEntry.from_dict({"name": "Forest"})], [])
        saved = store.save_library_deck(owner["guest_id"], definition, fingerprint=deck_list_fingerprint(definition), previous_id=None)
        key = ArtworkDeck.from_deck(owner["guest_id"], saved["id"], definition)

        def png(size):
            buffer = io.BytesIO()
            Image.new("RGB", size, "#304337").save(buffer, format="PNG")
            return buffer.getvalue()

        raw = png((873, 1801))
        provider = SimpleNamespace(generate_full_card=Mock(return_value=raw),
                                   edit_full_card=Mock(return_value=png((630, 880))))
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, card_db=catalog)
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=None):
            artwork = register_deck_artwork_routes(app, self.root / "art.sqlite3", provider=provider)
        client = self.enterContext(TestClient(app))
        auth = {"Authorization": f"Bearer {token}"}
        base = f"/api/v1/me/decks/{saved['id']}/artwork"
        oracle = catalog.lookup("Forest", fuzzy=False).oracle_id
        identifier = "d" * 32
        body = {"deck_revision": key.digest, "oracle": oracle, "face": 0, "kind": "full_card",
                "submission_id": identifier,
                "art_direction": "Template recipe:\nLettering [inscribed-gate-hymn-lettering]: Texture."}
        response = client.post(base + "/candidates/generate", json=body, headers=auth)
        self.assertEqual(202, response.status_code, response.text)
        self.assertEqual(identifier, response.json()["candidate"])
        self.assertEqual("ready", artwork.generation_status(key, identifier)["status"])
        with Image.open(io.BytesIO(artwork.image(key, identifier).png)) as corrected:
            self.assertEqual((1512, 2112), corrected.size)
        provider.generate_full_card.assert_called_once()
        provider.edit_full_card.assert_called_once()
        self.assertIn("wrong canvas", provider.edit_full_card.call_args.kwargs["prompt"])
        self.assertIn("1008 pixels wide by 1408 pixels high", provider.generate_full_card.call_args.kwargs["prompt"])
        with Image.open(io.BytesIO(provider.edit_full_card.call_args.kwargs["image"])) as guide:
            self.assertEqual((1008, 1408), guide.size)
            self.assertEqual((128, 128, 128), guide.getpixel((0, 704)))
            self.assertEqual((48, 67, 55), guide.getpixel((504, 704)))
        duplicate = client.post(base + "/candidates/generate", json=body, headers=auth)
        self.assertEqual(202, duplicate.status_code, duplicate.text)
        self.assertEqual("ready", duplicate.json()["status"])
        self.assertEqual(1, provider.generate_full_card.call_count)

    def test_pending_render_limit_is_shared_by_an_owner_across_decks(self):
        store = ArtworkStore(self.root / "art.sqlite3")
        first = ArtworkDeck("owner", "first", "revision")
        second = ArtworkDeck("owner", "second", "revision")
        for _ in range(5):
            store.begin_generation(first, "forest", 0, "", art_direction="ink", pending_limit=5)
        with self.assertRaisesRegex(ArtworkConflict, "5 pending"):
            store.begin_generation(second, "forest", 0, "", art_direction="ink", pending_limit=5)
        store.begin_generation(second, "forest", 0, "", art_direction="ink", pending_limit=None)

    def test_complete_card_printing_reference_is_pinned_and_reused_on_retry(self):
        catalog_path = self.root / "cards.sqlite3"
        build_fixture_database([_FIXTURE], catalog_path)
        catalog = self.enterContext(CardDatabase(catalog_path))
        store = ServerStore(self.root / "server.sqlite3")
        owner, token = store.create_guest("Original printing artist")
        grant_artwork(store, owner["guest_id"])
        deck = DeckDefinition("Printing reference", [DeckEntry.from_dict({
            "name": "Forest", "printing": {"set_code": "m21", "collector_number": "274"},
        })], [])
        saved = store.save_library_deck(owner["guest_id"], deck, fingerprint=deck_list_fingerprint(deck), previous_id=None)
        key = ArtworkDeck.from_deck(owner["guest_id"], saved["id"], deck)
        original = self.root / "original.png"
        original.write_bytes(_RETAINED)
        cache = SimpleNamespace(get=AsyncMock(return_value=(original, "image/png")))
        provider = SimpleNamespace(generate_full_card=Mock(), edit_full_card=Mock(return_value=_GENERATED))
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, card_db=catalog)
        app.state.images = cache
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=Mock()):
            art = register_deck_artwork_routes(app, self.root / "art.sqlite3", provider=provider)
        art.theme(key, "Complete card style: Ink and geometric frame.")
        client = self.enterContext(TestClient(app))
        auth = {"Authorization": f"Bearer {token}"}
        route = f"/api/v1/me/decks/{saved['id']}/artwork"
        oracle = catalog.lookup("Forest", fuzzy=False).oracle_id
        with patch("server.deck_artwork_routes.fit_generated_portrait", return_value=_GENERATED), \
                patch("server.deck_artwork_routes.portrait_text_matches", return_value=True):
            response = client.post(route + "/candidates/generate", headers=auth, json={
                "deck_revision": key.digest, "oracle": oracle, "face": 0, "kind": "full_card", "use_original_printing": True,
            })
            self.assertEqual(202, response.status_code, response.text)
            candidate = response.json()["candidate"]
            self.assertEqual((True, _RETAINED), art.printing_reference(key, candidate))
            self.assertEqual(_GENERATED, art.image(key, candidate).png)
            self.assertEqual(_RETAINED, provider.edit_full_card.call_args.kwargs["image"])
            self.assertIn("Title: Forest", provider.edit_full_card.call_args.kwargs["prompt"])
            self.assertIn("Ink and geometric frame", provider.edit_full_card.call_args.kwargs["prompt"])
            cache.get.assert_awaited_once_with(oracle, face=0, size="png", printing=deck.entries[0].printing)
            original.write_bytes(_GENERATED)
            retry = client.post(route + f"/candidates/{candidate}/retry", headers=auth, json={"deck_revision": key.digest})
            self.assertEqual(202, retry.status_code, retry.text)
            self.assertEqual(_RETAINED, provider.edit_full_card.call_args.kwargs["image"])
            self.assertEqual(2, provider.edit_full_card.call_count)
            self.assertEqual(1, cache.get.await_count)
            provider.generate_full_card.assert_not_called()

            base = {"set_code": "m20", "collector_number": "280", "language": "en"}
            palette = Image.new("RGB", (63, 88), "#314c68").quantize(colors=2)
            palette.save(original, "PNG")
            response = client.post(route + "/candidates/generate", headers=auth, json={
                "deck_revision": key.digest, "oracle": oracle, "face": 0, "kind": "full_card", "source_printing": base,
                "art_direction": "Template recipe:\nIllustration: Refracted light.\nCreative distance: interpretive",
            })
            self.assertEqual(202, response.status_code, response.text)
            self.assertEqual("queued", response.json()["queue_state"])
            cache.get.assert_awaited_with(oracle, face=0, size="png", printing=CardPrinting.from_dict(base))
            requested, pinned = art.printing_reference(key, response.json()["candidate"])
            self.assertTrue(requested)
            self.assertEqual(pinned, provider.edit_full_card.call_args.kwargs["image"])
            with Image.open(io.BytesIO(pinned)) as pixels:
                self.assertEqual(("RGB", (63, 88), (49, 76, 104)), (pixels.mode, pixels.size, pixels.getpixel((0, 0))))
            prompt = provider.edit_full_card.call_args.kwargs["prompt"]
            self.assertIn("new visual metaphor", prompt)
            self.assertIn("Title: Forest", prompt)
            self.assertNotIn("identify the character and composition", prompt)
            self.assertNotIn("Creative distance:", prompt)

            # Change only distance, keeping the selected printing and recipe fixed.
            for distance, expected in (
                ("new-scene", "literal subject clearly visible"),
                ("recompose", "same recognizable subject in the same setting"),
                ("restyle", "Keep the same viewpoint"),
            ):
                with self.subTest(distance=distance):
                    before = provider.edit_full_card.call_count
                    response = client.post(route + "/candidates/generate", headers=auth, json={
                        "deck_revision": key.digest, "oracle": oracle, "face": 0, "kind": "full_card",
                        "source_printing": base,
                        "art_direction": "Template recipe:\nIllustration: Refracted light.\nCreative distance: " + distance,
                    })
                    self.assertEqual(202, response.status_code, response.text)
                    self.assertEqual(before + 1, provider.edit_full_card.call_count)
                    render = provider.edit_full_card.call_args.kwargs
                    self.assertEqual(pinned, render["image"])
                    self.assertIn(expected, render["prompt"])
                    self.assertNotIn("new visual metaphor", render["prompt"])
                    self.assertIn("Title: Forest", render["prompt"])

            provider.edit_template_card = Mock(return_value=_GENERATED)
            response = client.post(route + "/candidates/generate", headers=auth, json={
                "deck_revision": key.digest, "oracle": oracle, "face": 0, "kind": "full_card",
                "source_printing": base,
                "art_direction": ("Template recipe:\nFrame [paper-cut]: Paper.\nRules panel [ivory]: Ivory.\n"
                                  "Lettering [blackletter-initial]: Roman.\nCreative distance: new-scene"),
            })
            self.assertEqual(202, response.status_code, response.text)
            provider.edit_template_card.assert_called_once()
            render = provider.edit_template_card.call_args.kwargs
            self.assertEqual(pinned, render["image"])
            self.assertNotEqual(pinned, render["style"])
            self.assertIn("matching warm ivory", render["prompt"])
            self.assertIn("Image 2 is the fixed frame", render["prompt"])
            self.assertIn("literal subject", render["prompt"])

    def test_saved_distance_and_illustration_reference_agree(self):
        from server.artwork_studio_direction import ArtworkDirection
        from server.openai_artwork_provider import illustration_reference_prompt

        for label in ("Restyle", "Recompose", "New scene", "Interpretive"):
            brief = "Ink\n\nTemplate recipe:\nCreative distance: " + label
            direction = ArtworkDirection.from_brief(brief)
            self.assertEqual(label.lower().replace(" ", "-"), direction.creative_distance)
            prompt = illustration_reference_prompt(theme=brief, subject="Forest", reference="", notes="")
            self.assertIn(direction.composition_guidance, prompt)
            self.assertNotIn("new original composition", prompt)
            self.assertNotIn("Creative distance:", prompt)
        self.assertEqual("", ArtworkDirection.from_brief("Template recipe:\nPalette: Blue").composition_guidance)

    def test_correct_existing_artwork_passes_pinned_pixels_and_original_recipe(self):
        from hashlib import sha256

        catalog_path = self.root / "cards.sqlite3"
        build_fixture_database([_FIXTURE], catalog_path)
        catalog = self.enterContext(CardDatabase(catalog_path))
        store = ServerStore(self.root / "server.sqlite3")
        owner, token = store.create_guest("Artist correcting an existing card")
        grant_artwork(store, owner["guest_id"])
        deck = DeckDefinition("Corrections", [DeckEntry("Forest")], [])
        saved = store.save_library_deck(owner["guest_id"], deck, fingerprint=deck_list_fingerprint(deck), previous_id=None)
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, card_db=catalog)
        recipe = "Preserve the distinctive original blue ink treatment."
        provider = SimpleNamespace(generate_full_card=Mock(return_value=_RETAINED),
                                   edit_full_card=Mock(return_value=_GENERATED))
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=Mock()):
            artwork = register_deck_artwork_routes(app, self.root / "art.sqlite3", provider=provider)
        key = ArtworkDeck.from_deck(owner["guest_id"], saved["id"], deck)
        client = self.enterContext(TestClient(app))
        auth = {"Authorization": f"Bearer {token}"}
        route = f"/api/v1/me/decks/{saved['id']}/artwork"
        request = {"deck_revision": key.digest, "oracle": catalog.lookup("Forest", fuzzy=False).oracle_id, "face": 0}
        with patch("server.deck_artwork_routes.fit_generated_portrait", side_effect=lambda png: png), \
                patch("server.deck_artwork_routes.portrait_text_matches", return_value=True), \
                patch("server.deck_artwork_feedback.fit_generated_portrait", side_effect=lambda png: png), \
                patch("server.deck_artwork_feedback.portrait_text_matches", return_value=True):
            created = client.post(route + "/candidates/generate", headers=auth, json={
                **request, "kind": "full_card", "art_direction": recipe,
            })
            self.assertEqual(202, created.status_code, created.text)
            candidate = created.json()["candidate"]
            accepted = client.put(route + f"/candidates/{candidate}/review", headers=auth, json={
                "deck_revision": key.digest, "approved": True, "image_sha256": sha256(_RETAINED).hexdigest(),
                "legibility_confirmed": True, "glyphs_confirmed": True, "rules_symbols": "{T}{G}",
            })
            self.assertEqual(200, accepted.status_code, accepted.text)
            applied = artwork.create_revision(key, "Original saved artwork", [candidate])
            artwork.select_revision(key, applied)
            artwork.theme(key, "Unrelated current deck theme")
            image_url = route + f"/revisions/{applied}/faces/{request['oracle']}/0/image?include_recipe=true"
            self.assertEqual(sha256(recipe.encode()).hexdigest(), client.get(image_url, headers=auth).json()["recipe_sha256"])
            blocked = client.delete(route + f"/candidates/{candidate}?draft_only=true", headers=auth)
            self.assertEqual(409, blocked.status_code, blocked.text)
            drafts = []
            for source in ({"candidate": candidate}, {"revision": applied}):
                edited = client.post(route + "/candidates/feedback", headers=auth, json={
                    **request, **source, "image_sha256": sha256(_RETAINED).hexdigest(),
                    "feedback": "Replace only the distant tree with a lake.", "correction_recipe": "Fallback theme",
                })
                self.assertEqual(202, edited.status_code, edited.text)
                drafts.append(edited.json()["candidate"])
                self.assertEqual(_GENERATED, artwork.image(key, drafts[-1]).png)
                call = provider.edit_full_card.call_args.kwargs
                self.assertEqual(_RETAINED, call["image"])
                self.assertIn(recipe, call["prompt"])
                self.assertIn("Replace only the distant tree with a lake.", call["prompt"])
                self.assertNotIn("Fallback theme", call["prompt"])
                self.assertNotIn("Unrelated current deck theme", call["prompt"])

            discard_path = route + "/candidates/discard-drafts"
            _, outsider = store.create_guest("Unrelated artist")
            denied = client.post(discard_path, headers={"Authorization": f"Bearer {outsider}"},
                                 json={"deck_revision": key.digest})
            self.assertEqual(404, denied.status_code, denied.text)
            with artwork.connection(write=True) as db:
                db.execute("INSERT INTO art_recipe_runs (id,owner,deck,digest,scope,brief) VALUES(?,?,?,?,?,?)",
                           ("finished-run", *key.key, "all", recipe))
                db.execute("INSERT INTO art_recipe_run_faces (run,oracle,face,candidate,state) VALUES(?,?,?,?,?)",
                           ("finished-run", request["oracle"], 0, drafts[0], "ready"))
            stale = client.post(discard_path, headers=auth, json={"deck_revision": "0" * 64})
            self.assertEqual(409, stale.status_code, stale.text)
            scoped = client.post(discard_path, headers=auth, json={"deck_revision": key.digest, "candidates": drafts[:1]})
            self.assertEqual({"discarded": drafts[:1]}, scoped.json())
            for draft in drafts[1:]:
                self.assertEqual(200, client.get(route + f"/candidates/{draft}/image", headers=auth).status_code)
            discarded = client.post(discard_path, headers=auth, json={"deck_revision": key.digest})
            self.assertEqual(200, discarded.status_code, discarded.text)
            self.assertCountEqual(drafts[1:], discarded.json()["discarded"])
            for draft in drafts:
                self.assertEqual(404, client.get(route + f"/candidates/{draft}/image", headers=auth).status_code)
            repeated = client.post(discard_path, headers=auth, json={"deck_revision": key.digest})
            self.assertEqual({"discarded": []}, repeated.json())
            self.assertEqual(applied, client.get(route, headers=auth).json()["selected_revision"])
            self.assertEqual(_RETAINED, artwork.image(key, applied, face=(request["oracle"], 0)).png)
            with artwork.connection() as db:
                finished = db.execute("SELECT candidate,state FROM art_recipe_run_faces WHERE run=?",
                                      ("finished-run",)).fetchone()
                self.assertEqual((None, "cancelled"), tuple(finished))
                self.assertIsNone(db.execute("SELECT 1 FROM art_assets WHERE hash=?",
                                             (sha256(_GENERATED).hexdigest(),)).fetchone())

    def test_omitted_foreground_keeps_registration_without_accepting_an_opaque_png(self):
        transparent = io.BytesIO()
        Image.new("RGBA", (70, 70)).save(transparent, format="PNG")
        control = _image_layer(transparent.getvalue(), needs_alpha=True, allow_empty=True)
        with Image.open(io.BytesIO(control)) as image:
            self.assertEqual((1008, 1408), image.size)
            self.assertEqual((0, 0), image.getchannel("A").getextrema())
        opaque = io.BytesIO()
        Image.new("RGB", (70, 100), "#171823").save(opaque, format="PNG")
        with self.assertRaisesRegex(ValueError, "real alpha"):
            _image_layer(opaque.getvalue(), needs_alpha=True, allow_empty=True)

    def test_glass_calibration_follows_a_bounded_pane_without_lightening_its_frame(self):
        frame = Image.new("RGBA", (120, 170))
        paint = ImageDraw.Draw(frame)
        paint.rectangle((5, 126, 114, 165), fill="#ddaf68")
        paint.rectangle((8, 129, 111, 162), fill="#21152c")
        encoded = io.BytesIO()
        frame.save(encoded, format="PNG")
        with Image.open(io.BytesIO(_respect_glass_panel(encoded.getvalue(), 204))) as pane:
            self.assertEqual((33, 21, 44, 204), pane.getpixel((60, 146)))
            self.assertEqual((221, 175, 104, 255), pane.getpixel((6, 146)))
            self.assertEqual((0, 0, 0, 0), pane.getpixel((0, 146)))
        unbounded = io.BytesIO()
        Image.new("RGBA", (120, 170), "#21152c").save(unbounded, format="PNG")
        self.assertEqual(unbounded.getvalue(), _respect_glass_panel(unbounded.getvalue(), 204))

    def test_rigid_crossing_retains_the_source_bevel_without_exposing_the_sky(self):
        art = Image.new("RGB", (1008, 1408), "#243950")
        color = ImageDraw.Draw(art)
        color.rectangle((0, 620, 190, 624), fill="#e1ecf4")
        color.rectangle((0, 625, 190, 626), fill="#67717e")
        mask = Image.new("L", art.size)
        ImageDraw.Draw(mask).rectangle((0, 613, 190, 636), fill=255)
        actual = _rigid_highlight(art, mask)
        self.assertEqual(255, actual.getpixel((48, 622)))
        self.assertEqual(255, actual.getpixel((48, 626)))
        self.assertEqual(0, actual.getpixel((48, 630)))
        def png(image):
            data = io.BytesIO()
            image.save(data, format="PNG")
            return data.getvalue()

        frame = Image.new("RGBA", art.size, "#a87337")
        guide = Image.new("RGBA", art.size)
        guide.putalpha(mask.point(lambda value: value * 249 // 255))
        source = _reveal_source(png(art), png(frame), png(guide), expand=False, rigid=True)
        with Image.open(io.BytesIO(_composite(png(frame), source))) as result:
            self.assertEqual(art.getpixel((48, 622)), result.getpixel((48, 622)))
            self.assertEqual(art.getpixel((48, 626)), result.getpixel((48, 626)))
            self.assertEqual((168, 115, 55), result.getpixel((48, 630)))

    def test_foreground_restores_the_source_edge_and_lettering_cannot_repaint_it(self):
        def png(image):
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            return buffer.getvalue()

        base = Image.new("RGBA", (120, 168), "#243950")
        rail = Image.new("RGBA", base.size)
        guide = Image.new("RGBA", base.size)
        ImageDraw.Draw(base).line((0, 62, 88, 62), fill="#e1ecf4", width=2)
        for x in (0, 96):
            ImageDraw.Draw(rail).rectangle((x, 33, x + 18, 112), fill="#926438")
        ImageDraw.Draw(guide).line((0, 62, 13, 62), fill=(12, 5, 3, 255), width=2)
        overlay = _reveal_source(png(base), png(rail), png(guide))
        proof = _composite(_composite(png(base), png(rail)), overlay)
        with Image.open(io.BytesIO(proof)) as result:
            self.assertTrue(all(result.getpixel((x, 62)) == (225, 236, 244) for x in range(35)))
            self.assertEqual((146, 100, 56), result.getpixel((105, 62)))
        ink = Image.new("RGBA", base.size)
        ImageDraw.Draw(ink).rectangle((5, 6, 38, 13), fill="#ffffff")
        printed = apply_registered_lettering(proof, png(ink))
        with Image.open(io.BytesIO(proof)) as before, Image.open(io.BytesIO(printed)) as after:
            self.assertEqual(before.crop((0, 24, 120, 124)).tobytes(), after.crop((0, 24, 120, 124)).tobytes())
        ink.putpixel((5, 62), (255, 0, 0, 255))
        with self.assertRaisesRegex(ValueError, "title and rules"):
            apply_registered_lettering(proof, png(ink))
        with self.assertRaisesRegex(ValueError, "exactly"):
            apply_registered_lettering(proof, png(ink.resize((116, 168))))

    def test_layered_candidate_keeps_the_deck_theme_and_exposes_only_owned_proofs(self):
        catalog_path = self.root / "cards.sqlite3"
        build_fixture_database([_FIXTURE], catalog_path)
        catalog = self.enterContext(CardDatabase(catalog_path))
        store = ServerStore(self.root / "server.sqlite3")
        owner, token = store.create_guest("Studio owner")
        grant_artwork(store, owner["guest_id"])
        _, foreign = store.create_guest("Another user")
        deck = DeckDefinition("Studio", [DeckEntry("Forest", board="commander")], ["Forest"])
        saved = store.save_library_deck(
            owner["guest_id"], deck, fingerprint=deck_list_fingerprint(deck), previous_id=None,
        )
        forest = catalog.lookup("Forest", fuzzy=False).oracle_id
        key = ArtworkDeck.from_deck(owner["guest_id"], saved["id"], deck)
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, card_db=catalog)

        def render_png(image):
            data = io.BytesIO()
            image.save(data, format="PNG")
            return data.getvalue()

        paper = render_png(Image.new("RGB", (72, 100), "#25415a"))
        frame = Image.new("RGBA", (72, 100))
        frame.paste("#bd9c71", (0, 0, 72, 8))
        foreground = Image.new("RGBA", (72, 100))
        foreground.paste("#d19937", (2, 8, 14, 82))
        provider = SimpleNamespace(
            generate_full_card=Mock(return_value=paper),
            edit_full_card=Mock(side_effect=[render_png(frame), render_png(foreground)]),
        )
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=Mock()):
            art = register_deck_artwork_routes(app, self.root / "art.sqlite3", provider=provider)
        art.theme(key, "Saved deck theme")
        client = self.enterContext(TestClient(app))
        owner_headers = {"Authorization": f"Bearer {token}"}
        path = f"/api/v1/me/decks/{saved['id']}/artwork"
        recipe = (
            "Quiet brass\n\nTemplate recipe:\n"
            "Illustration [woodcut]: Use carved hatch marks.\n"
            "Style blend [watercolor]: background; Soften the distant sky with an ink wash.\n"
            "Frame [borderless]: Keep the outside trim rail-free.\n"
            "Rules panel [smoked-glass]: Use an even dark rules surface.\n"
            "Lettering [engraved]: Add an engraved serif heading.\n"
            "Overart effects [luminous-beam]: weave/bold/left; Keep one unbroken beam.\n"
            "Overart effects [soft-fog]: behind/subtle/right; Keep the blue fog at ground level."
        )
        with patch("server.deck_artwork_routes.portrait_text_matches", return_value=False):
            response = client.post(path + "/candidates/generate", headers=owner_headers, json={
                "deck_revision": key.digest, "oracle": forest, "face": 0, "kind": "full_card",
                "display_name": "Whisperwood", "art_direction": recipe, "layered": True,
            })
        self.assertEqual(202, response.status_code, response.text)
        candidate = response.json()["candidate"]
        workspace = client.get(path, headers=owner_headers).json()
        self.assertEqual("Saved deck theme", workspace["theme"])
        self.assertTrue(workspace["cards"][0]["commander"])
        self.assertTrue(workspace["candidates"][0]["layered"])
        self.assertEqual("lettering_required", workspace["candidates"][0]["failure"])

        def apply_ink(identifier, *, warning=False):
            endpoint = path + f"/candidates/{identifier}/lettering"
            ink_proof = client.get(endpoint, headers=owner_headers).json()
            self.assertEqual(404, client.get(endpoint, headers={"Authorization": f"Bearer {foreign}"}).status_code)
            with Image.open(io.BytesIO(base64.b64decode(ink_proof["png"]))) as backing:
                letters = Image.new("RGBA", backing.size)
            ImageDraw.Draw(letters).rectangle((20, 35, 140, 70), fill="#fff7e8")
            with patch("server.deck_artwork_routes.portrait_text_matches", return_value=not warning):
                result = client.put(endpoint, headers=owner_headers, json={
                    "deck_revision": key.digest, "image_sha256": ink_proof["image_sha256"],
                    "png": base64.b64encode(render_png(letters)).decode("ascii"),
                })
            self.assertEqual(200, result.status_code, result.text)
            self.assertEqual(warning, result.json().get("text_check_warning", False))
            return ink_proof

        printed_proof = apply_ink(candidate, warning=True)
        self.assertEqual("engraved", printed_proof["lettering_style"])
        art_prompt = provider.generate_full_card.call_args.kwargs["prompt"]
        frame_call, foreground_call = [call.kwargs for call in provider.edit_full_card.call_args_list]
        self.assertIn("Quiet brass", art_prompt)
        self.assertIn("carved hatch marks", art_prompt)
        self.assertIn("only for the background", art_prompt)
        self.assertIn("blue fog at ground level", art_prompt)
        self.assertNotIn("even dark rules surface", art_prompt)
        self.assertIn("even dark rules surface", frame_call["prompt"])
        self.assertIn("trim rail-free", frame_call["prompt"])
        self.assertNotIn("carved hatch marks", frame_call["prompt"])
        self.assertIn("unbroken beam", foreground_call["prompt"])
        self.assertIn("left edge", foreground_call["prompt"])
        self.assertNotIn("blue fog at ground level", foreground_call["prompt"])
        self.assertNotEqual(frame_call["image"], foreground_call["image"])
        self.assertNotIn("even dark rules surface", foreground_call["prompt"])
        self.assertNotIn("[woodcut]", art_prompt)
        layers = path + f"/candidates/{candidate}/layers"
        index = client.get(layers, headers=owner_headers)
        self.assertEqual(["illustration", "frame", "foreground", "composite"], index.json()["roles"])
        self.assertEqual(404, client.get(layers + "/frame", headers={"Authorization": f"Bearer {foreign}"}).status_code)
        proof = client.get(layers + "/frame", headers=owner_headers)
        self.assertIn("no-store", proof.headers["Cache-Control"])
        with Image.open(io.BytesIO(base64.b64decode(proof.json()["png"]))) as alpha:
            self.assertEqual((0, 255), alpha.getchannel("A").getextrema())
        self.assertEqual("ready", art.generation_status(key, candidate)["status"])
        archive_file = self.root / "studio.zip"
        art.write_deck_archive(archive_file, key, "Studio", deck.name)
        with ZipFile(archive_file) as archive:
            manifest_name = next(name for name in archive.namelist() if name.endswith("/manifest.json"))
            manifest = json.loads(archive.read(manifest_name))
            native_proofs = manifest["candidates"][0]["layer_proofs"]
            self.assertEqual({"illustration", "frame", "foreground", "composite"}, set(native_proofs))
            self.assertTrue(any(name.endswith("/" + native_proofs["frame"] + ".png") for name in archive.namelist()))
        provider.generate_full_card.reset_mock()
        provider.edit_full_card.reset_mock()
        provider.edit_full_card.side_effect = [render_png(frame), render_png(foreground)]
        response = client.post(path + "/candidates/generate", headers=owner_headers, json={
            "deck_revision": key.digest, "oracle": forest, "face": 0, "kind": "full_card", "layered": True,
        })
        self.assertEqual(202, response.status_code, response.text)
        retry_id = response.json()["candidate"]
        self.assertTrue(art.generation_status(key, retry_id)["editable_draft"])
        self.assertEqual(4, art.generation_status(key, retry_id)["layer_proofs"])
        retry = client.post(path + f"/candidates/{retry_id}/retry", headers=owner_headers,
                            json={"deck_revision": key.digest})
        self.assertEqual(202, retry.status_code, retry.text)
        apply_ink(retry_id)
        self.assertEqual("ready", art.generation_status(key, retry_id)["status"])
        self.assertEqual(1, provider.generate_full_card.call_count)
        self.assertEqual(2, provider.edit_full_card.call_count)
        starting = client.get(path + f"/candidates/{candidate}/image", headers=owner_headers).json()
        original_illustration = art.studio_layer_image(key, candidate, "illustration")
        original_frame = art.studio_layer_image(key, candidate, "frame")
        provider.edit_full_card.reset_mock()
        provider.edit_full_card.side_effect = [render_png(foreground)]
        with patch("server.deck_artwork_routes.portrait_text_matches", return_value=True):
            result = client.post(path + "/candidates/feedback", headers=owner_headers, json={
                "deck_revision": key.digest, "oracle": forest, "face": 0, "kind": "full_card",
                "candidate": candidate, "image_sha256": starting["image_sha256"],
                "focus": "foreground", "art_direction": recipe, "feedback": "Bring the existing tip forward.",
            })
        self.assertEqual(202, result.status_code, result.text)
        revised = result.json()["candidate"]
        apply_ink(revised)
        self.assertEqual("ready", art.generation_status(key, revised)["status"])
        self.assertEqual(1, provider.edit_full_card.call_count)
        edit_prompt = provider.edit_full_card.call_args_list[0].kwargs["prompt"]
        self.assertIn("Bring the existing tip forward", edit_prompt)
        self.assertNotIn("blue fog at ground level", edit_prompt)
        self.assertEqual(original_illustration, art.studio_layer_image(key, revised, "illustration"))
        self.assertEqual(original_frame, art.studio_layer_image(key, revised, "frame"))
        chart = client.get(path, headers=owner_headers).json()
        edited_row = next(row for row in chart["candidates"] if row["id"] == revised)
        self.assertTrue(edited_row["editable_layers"])
        self.assertEqual("foreground", edited_row["studio_focus"])
        self.assertEqual("Whisperwood", edited_row["display_name"])
        before_path = path + f"/candidates/{revised}/before"
        before = client.get(before_path, headers=owner_headers)
        self.assertEqual(starting["png"], before.json()["png"])
        self.assertEqual(404, client.get(before_path, headers={"Authorization": f"Bearer {foreign}"}).status_code)
        art.remove(key, candidate)
        self.assertEqual(starting["png"], client.get(before_path, headers=owner_headers).json()["png"])

    def test_applied_artwork_preserves_exact_recipe_after_candidate_deletion_and_sweep(self):
        from hashlib import sha256

        database = self.root / "artwork.sqlite3"
        store = ArtworkStore(database)
        DeckArtworkBatches(store)
        deck = ArtworkDeck("owner", "deck", "f" * 64)
        oracle = "a" * 36
        digest = "1" * 64
        original = "Synthetic original recipe: matte paper and cool shadows"
        replacement = "Synthetic replacement recipe: deep halation"
        presentation = ArtworkPresentation("full_card", digest, None)

        def make_draft(brief):
            candidate, attempt, *_ = store.begin_generation(deck, oracle, 0, "", presentation=presentation,
                                                             art_direction=brief)
            store.finish_generation(deck, candidate, attempt, _GENERATED)
            return candidate, attempt

        candidate, _ = make_draft(original)
        image = store.image(deck, candidate)
        store.review(deck, candidate, True, presentation_review=(image.asset, digest, None))
        first = store.create_revision(deck, "Approved art", [candidate])
        store.select_revision(deck, first)
        with store.connection(write=True) as db:
            db.execute("DELETE FROM art_revision_face_recipes")
        store = ArtworkStore(database)
        self.assertEqual(original, store.image(deck, first, face=(oracle, 0)).recipe_brief)

        candidate2, attempt = make_draft(replacement)
        second = store.apply_ready_faces(deck, first, [(candidate2, attempt)], lambda *_: (digest, False))["revision"]
        self.assertNotEqual(first, second)
        with store.connection() as db:
            self.assertEqual({(oracle, 0)}, store.matching_recipe_faces(db, deck, replacement))
            self.assertEqual(set(), store.matching_recipe_faces(db, deck, original))

        store.remove(deck, candidate)
        store.remove(deck, candidate2)
        store.sweep_unused(int(time()) + 366 * 86400)
        for revision, recipe in ((first, original), (second, replacement)):
            image = store.image(deck, revision, face=(oracle, 0))
            self.assertEqual((_GENERATED, recipe), (image.png, image.recipe_brief))

        archive = self.root / "deck-artwork.zip"
        store.write_deck_archive(archive, deck, "Owner", "Deck")
        with ZipFile(archive) as output:
            data = json.loads(output.read(next(name for name in output.namelist() if name.endswith("/manifest.json"))))
            recipes = {row["revision"]: (row["recipe_brief"], row["recipe_sha256"]) for row in data["revision_faces"]}
            self.assertEqual((original, sha256(original.encode()).hexdigest()), recipes[first])
            self.assertEqual((replacement, sha256(replacement.encode()).hexdigest()), recipes[second])
            self.assertEqual(1, len([name for name in output.namelist() if name.endswith(".png")]))

    def test_storage_retention_preserves_revisions_holds_and_other_owners(self):
        catalog_path = self.root / "cards.sqlite3"
        build_fixture_database([_FIXTURE], catalog_path)
        catalog = self.enterContext(CardDatabase(catalog_path))
        store = ServerStore(self.root / "server.sqlite3")
        owner, token = store.create_guest("Artwork Owner")
        _, other_token = store.create_guest("Other Player")
        deck = DeckDefinition("Brass / Observatory", [DeckEntry("Forest")], [])
        saved = store.save_library_deck(owner["guest_id"], deck, fingerprint=deck_list_fingerprint(deck), previous_id=None)
        key = ArtworkDeck.from_deck(owner["guest_id"], saved["id"], deck)
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, card_db=catalog)
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=None):
            artwork = register_deck_artwork_routes(app, self.root / "art.sqlite3")
        client = self.enterContext(TestClient(app))
        path = f"/api/v1/me/decks/{saved['id']}/artwork"
        auth = {"Authorization": f"Bearer {token}"}
        outsider = {"Authorization": f"Bearer {other_token}"}
        forest = catalog.lookup("Forest", fuzzy=False).oracle_id
        retained = artwork.add_upload(key, forest, 0, _RETAINED)
        artwork.review(key, retained, True)
        revision = artwork.create_revision(key, "Approved set", [retained])
        artwork.select_revision(key, revision)
        shared_bytes = artwork.add_upload(key, forest, 0, _RETAINED)
        expired = artwork.add_upload(key, forest, 0, _GENERATED)
        kept = artwork.add_upload(key, forest, 0, _png(b"\x11\x22\x33"))
        removable = artwork.add_upload(key, forest, 0, _png(b"\x12\x24\x36"))
        now = int(time())
        cutoff = now - 91 * 24 * 60 * 60
        with artwork.connection(write=True) as connection:
            connection.execute("UPDATE art_candidate_activity SET touched=? WHERE candidate<>?", (cutoff, removable))
        self.assertEqual(404, client.get(path + "/storage", headers=outsider).status_code)
        hold = client.put(path + f"/storage/candidates/{kept}", headers=auth,
                          json={"deck_revision": key.digest, "keep": True})
        self.assertEqual(200, hold.status_code, hold.text)
        archive = client.get(path + "/storage/archive", headers=auth)
        self.assertEqual(200, archive.status_code, archive.text[:250] if archive.status_code != 200 else "")
        with ZipFile(io.BytesIO(archive.content)) as bundle:
            root = f"artwork-owner--{owner['guest_id'][:8]}/brass-observatory--{saved['id']}"
            manifest = json.loads(bundle.read(root + "/manifest.json"))
            self.assertEqual(revision, manifest["selected_revision"])
            self.assertEqual(4, len([name for name in bundle.namelist() if name.endswith(".png")]))
        self.assertEqual(404, client.get(path + "/storage/archive", headers=outsider).status_code)
        self.assertEqual(1, artwork.sweep_unused(now))
        with artwork.connection() as connection:
            self.assertIsNone(connection.execute("SELECT 1 FROM art_candidates WHERE id=?", (expired,)).fetchone())
        self.assertEqual(_RETAINED, artwork.image(key, revision, face=(forest, 0)).png)
        self.assertEqual(_RETAINED, artwork.image(key, shared_bytes).png)
        rows = {row["id"]: row for row in client.get(path + "/storage", headers=auth).json()["unused"]}
        self.assertIsNone(rows[kept]["expires_at"])
        self.assertNotIn(retained, rows)
        refused = client.post(path + "/storage/remove-unused", headers=auth,
                              json={"deck_revision": key.digest, "candidates": [kept, removable]})
        self.assertEqual(409, refused.status_code, refused.text)
        removed = client.post(path + "/storage/remove-unused", headers=auth,
                              json={"deck_revision": key.digest, "candidates": [removable]})
        self.assertEqual({"removed": 1}, removed.json())

    def test_owner_cancels_active_face_and_resumes_with_sample_and_completed_images(self):
        provider = _CooperativeImages()
        catalog_path = self.root / "cards.sqlite3"
        build_fixture_database([_FIXTURE], catalog_path)
        catalog = self.enterContext(CardDatabase(catalog_path))
        store = ServerStore(self.root / "server.sqlite3")
        owner, token = store.create_guest("Artwork owner")
        grant_artwork(store, owner["guest_id"])
        _, outsider_token = store.create_guest("Other viewer")
        auth = {"Authorization": f"Bearer {token}"}
        outsider = {"Authorization": f"Bearer {outsider_token}"}
        commander = "Arjun, the Shifting Flame"
        deck = DeckDefinition("Private title", [
            DeckEntry(commander, 1, "commander"),
            DeckEntry("Forest", 6),
            DeckEntry("Valakut Awakening // Valakut Stoneforge"),
        ], [commander])
        saved = store.save_library_deck(
            owner["guest_id"], deck, fingerprint=deck_list_fingerprint(deck), previous_id=None,
        )
        deck_key = ArtworkDeck.from_deck(owner["guest_id"], saved["id"], deck)
        art_path = self.root / "art.sqlite3"
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, card_db=catalog)
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=None):
            register_deck_artwork_routes(app, art_path, provider=provider, batch_request_limit=4)
        client = self.enterContext(TestClient(app))
        path = f"/api/v1/me/decks/{saved['id']}/artwork"

        def post(suffix, **fields):
            return client.post(path + suffix, headers=auth, json={"deck_revision": deck_key.digest, **fields})

        def workspace():
            return client.get(path + "/batch", headers=auth).json()

        def read():
            return workspace()["batch"]

        response = client.put(path + "/theme", headers=auth, json={
            "deck_revision": deck_key.digest, "theme": "Brass observatories",
        })
        self.assertEqual(200, response.status_code, response.text)
        forest = catalog.lookup("Forest", fuzzy=False).oracle_id
        retained = post("/candidates/import", oracle=forest, face=0, png=base64.b64encode(_RETAINED).decode())
        self.assertEqual(201, retained.status_code, retained.text)
        retained_id = retained.json()["candidate"]
        proof = {"deck_revision": deck_key.digest, "approved": True}
        self.assertEqual(200, client.put(path + f"/candidates/{retained_id}/review", headers=auth, json=proof).status_code)
        revision = post("/revisions", name="Existing art", candidates=[retained_id]).json()["revision"]
        self.assertEqual(200, client.put(path + "/selection", headers=auth,
                                         json={"deck_revision": deck_key.digest, "revision": revision}).status_code)
        self.assertEqual(workspace()["estimate"], {
            "sample_requests": 1, "bulk_requests": 2, "reused_faces": 1, "exhausted_faces": 0,
            "request_limit": 4, "requests_used": 0, "requests_remaining": 4,
        })

        self.assertEqual(202, post("/batch/sample").status_code)
        sample = read()["commander"]["candidate"]
        batch_id = read()["id"]
        self.assertEqual(200, client.put(path + f"/candidates/{sample}/review", headers=auth, json=proof).status_code)

        with ThreadPoolExecutor(max_workers=1) as executor:
            running = executor.submit(post, "/batch/run", batch=batch_id)
            try:
                self.assertTrue(provider.inflight.wait(10))
                payload = {"deck_revision": deck_key.digest, "batch": batch_id}
                self.assertEqual(404, client.post(path + "/batch/cancel", headers=outsider, json=payload).status_code)
                wrong = {"deck_revision": "0" * 64, "batch": batch_id}
                self.assertEqual(409, client.post(path + "/batch/cancel", headers=auth, json=wrong).status_code)
                self.assertFalse(read()["cancelled"])
                cancelled = post("/batch/cancel", batch=batch_id)
                self.assertEqual(200, cancelled.status_code, cancelled.text)
                self.assertTrue(cancelled.json()["batch"]["cancelled"])
                self.assertTrue(cancelled.json()["batch"]["active"])
                self.assertTrue(provider.signal_observed.wait(10))
                self.assertEqual(200, post("/batch/cancel", batch=batch_id).status_code)
                self.assertEqual(409, post("/batch/run", batch=batch_id).status_code)
            finally:
                provider.allow_settle.set()
            self.assertEqual(202, running.result(timeout=12).status_code)

        cancelled = read()
        self.assertTrue(cancelled["cancelled"])
        self.assertFalse(cancelled["active"])
        self.assertEqual({"ready": 2, "skipped": 1, "waiting": 1, "running": 0, "failed": 0}, cancelled["counts"])
        self.assertEqual(cancelled, DeckArtworkBatches(ArtworkStore(art_path)).read(deck_key))
        self.assertEqual(sample, cancelled["commander"]["candidate"])
        self.assertEqual(revision, client.get(path, headers=auth).json()["selected_revision"])
        self.assertEqual(3, len(provider.prompts))
        self.assertEqual(workspace()["estimate"], {
            "sample_requests": 0, "bulk_requests": 1, "reused_faces": 1, "exhausted_faces": 0,
            "request_limit": 4, "requests_used": 3, "requests_remaining": 1,
        })

        self.assertEqual(202, post("/batch/run", batch=batch_id).status_code)
        finished = read()
        self.assertFalse(finished["cancelled"])
        self.assertEqual(sample, finished["commander"]["candidate"])
        self.assertEqual({"ready": 3, "skipped": 1, "waiting": 0, "running": 0, "failed": 0}, finished["counts"])
        self.assertEqual(4, len(provider.prompts))
        self.assertEqual(workspace()["estimate"]["requests_remaining"], 0)
        self.assertEqual(provider.prompts[2], provider.prompts[3])
        self.assertEqual({"Brass observatories"}, {theme for theme, _ in provider.prompts})
        self.assertNotIn("approved commander brief", provider.prompts[0][1])
        self.assertIn("Valakut Awakening", provider.prompts[1][1])
        self.assertIn("dramatic moment", provider.prompts[1][1])
        self.assertIn("Valakut Stoneforge", provider.prompts[2][1])
        self.assertIn("environmental scene", provider.prompts[2][1])
        for _, subject in provider.prompts[1:]:
            self.assertIn("approved commander brief", subject)
            self.assertIn("An iconic portrait", subject)
            self.assertNotIn(commander, subject)
            self.assertLessEqual(len(subject), 400)

        applied = post("/batch/apply", batch=batch_id, name="The observatory")
        self.assertEqual(200, applied.status_code, applied.text)
        selected = applied.json()["revision"]
        old_image = client.get(path + f"/revisions/{revision}/faces/{forest}/0/image", headers=auth)
        new_image = client.get(path + f"/revisions/{selected}/faces/{forest}/0/image", headers=auth)
        self.assertEqual(200, new_image.status_code, new_image.text)
        self.assertEqual(old_image.json(), new_image.json())

    def test_cancel_before_dispatch_and_at_the_boundary_for_a_noninterruptible_provider(self):
        store = ArtworkStore(self.root / "leases.sqlite3")
        batches = DeckArtworkBatches(store)
        deck = ArtworkDeck("owner", "deck", "digest")
        plan = [BatchFace(str(i), 0, f"Face {i}", f"digest-{i}", f"Subject {i}") for i in range(3)]
        store.theme(deck, "Theme")
        generate = Mock(return_value=_GENERATED)
        sample_lease = batches.sample(deck, plan, "codex")
        batch_id = batches.read(deck)["id"]
        reopened = DeckArtworkBatches(store)
        reopened.cancel(deck, batch_id)
        batches.work(deck, sample_lease, generate)
        generate.assert_not_called()
        self.assertTrue(reopened.read(deck)["cancelled"])
        self.assertEqual(reopened.workspace(deck, plan, "codex")["estimate"]["requests_used"], 0)

        batches.work(deck, batches.sample(deck, plan, "codex"), generate)
        sample = batches.read(deck)["commander"]["candidate"]
        store.review(deck, sample, True, plain_face_digest=plan[0].digest)

        def finish_current(*, theme, subject):
            self.assertEqual(("Theme", "Subject 1"), (theme, subject))
            reopened.cancel(deck, batch_id)
            return _GENERATED

        batches.work(deck, batches.resume(deck, plan, "codex", batch_id), finish_current)
        cancelled = reopened.read(deck)
        self.assertTrue(cancelled["cancelled"])
        self.assertEqual({"ready": 2, "skipped": 0, "waiting": 1, "running": 0, "failed": 0}, cancelled["counts"])
        generate.reset_mock()
        batches.work(deck, batches.resume(deck, plan, "codex", batch_id), generate)
        generate.assert_called_once_with(theme="Theme", subject="Subject 2")
        self.assertEqual(sample, reopened.read(deck)["commander"]["candidate"])

    def test_request_limit_is_checked_at_start_and_when_an_approved_face_changes_before_dispatch(self):
        store = ArtworkStore(self.root / "allowance.sqlite3")
        batches = DeckArtworkBatches(store, request_limit=2)
        deck = ArtworkDeck("owner", "deck", "digest")
        plan = [BatchFace(str(i), 0, f"Face {i}", f"digest-{i}", f"Subject {i}") for i in range(3)]
        store.theme(deck, "Theme")
        generate = Mock(return_value=_GENERATED)
        batches.work(deck, batches.sample(deck, plan, "openai"), generate)
        batch = batches.read(deck)
        store.review(deck, batch["commander"]["candidate"], True, plain_face_digest=plan[0].digest)
        batch_id = batch["id"]

        with self.assertRaisesRegex(ArtworkConflict, "needs 2 requests and has 1 remaining"):
            batches.resume(deck, plan, "openai", batch_id)
        self.assertEqual(generate.call_count, 1)
        self.assertFalse(batches.read(deck)["started"])

        retained = store.add_upload(deck, plan[2].oracle, 0, _RETAINED)
        store.review(deck, retained, True, plain_face_digest=plan[2].digest)
        lease = batches.resume(deck, plan, "openai", batch_id)
        store.review(deck, retained, False)
        batches.work(deck, lease, generate)
        generate.assert_called_with(theme="Theme", subject="Subject 1")
        self.assertEqual(generate.call_count, 2)

        reopened = DeckArtworkBatches(ArtworkStore(store.path), request_limit=2)
        self.assertEqual(reopened.workspace(deck, plan, "openai")["estimate"], {
            "sample_requests": 0, "bulk_requests": 1, "reused_faces": 0, "exhausted_faces": 0,
            "request_limit": 2, "requests_used": 2, "requests_remaining": 0,
        })
        with self.assertRaisesRegex(ArtworkConflict, "needs 1 requests and has 0 remaining"):
            reopened.resume(deck, plan, "openai", batch_id)
        self.assertEqual(generate.call_count, 2)

    def test_regenerated_commander_uses_reviewed_title_and_retains_earlier_artwork(self):
        self.assertEqual(suggested_commander_title(
            "Adventure Time with Princess Bubblegum and Marceline as Zimone and Dina", "Zimone and Dina",
        ), "Princess Bubblegum and Marceline")
        self.assertEqual(suggested_commander_title(
            "Cast Princess Bubblegum and Marceline as Zimone and Dina. Keep both faces visible.", "Zimone and Dina",
        ), "Princess Bubblegum and Marceline")
        self.assertIsNone(suggested_commander_title("Colorful woodlands and candy laboratories", "Zimone and Dina"))
        generate = Mock(side_effect=[_GENERATED, _RETAINED, _GENERATED])
        catalog_path = self.root / "cards.sqlite3"
        build_fixture_database([_FIXTURE], catalog_path)
        catalog = self.enterContext(CardDatabase(catalog_path))
        store = ServerStore(self.root / "server.sqlite3")
        owner, token = store.create_guest("Theme revision owner")
        grant_artwork(store, owner["guest_id"])
        auth = {"Authorization": f"Bearer {token}"}
        canonical = "Arjun, the Shifting Flame"
        deck = DeckDefinition("Theme revision", [DeckEntry(canonical, 1, "commander"), DeckEntry("Forest", 99)], [canonical])
        saved = store.save_library_deck(owner["guest_id"], deck, fingerprint=deck_list_fingerprint(deck), previous_id=None)
        key = ArtworkDeck.from_deck(owner["guest_id"], saved["id"], deck)
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, card_db=catalog)
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=None):
            register_deck_artwork_routes(app, self.root / "deck-artwork.sqlite3", provider=SimpleNamespace(generate=generate))
        client = self.enterContext(TestClient(app))
        path = f"/api/v1/me/decks/{saved['id']}/artwork"

        def write(method, suffix, status=200, **body):
            response = client.request(method, path + suffix, headers=auth, json={"deck_revision": key.digest, **body})
            self.assertEqual(response.status_code, status, response.text)
            return response.json()

        def workspace():
            return client.get(path + "/batch", headers=auth).json()

        def image(candidate):
            response = client.get(path + f"/candidates/{candidate}/image", headers=auth)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        def approve(candidate, media):
            write("PUT", f"/candidates/{candidate}/review", approved=True, display_name=media["card"]["display_name"],
                  image_sha256=media["image_sha256"], legibility_confirmed=True)

        limit = " ".join(["woodland"] * 200)
        write("PUT", "/theme", theme=limit, reference="Original woodland setting")
        self.assertEqual(client.get(path, headers=auth).json()["theme"], limit)
        write("PUT", "/theme", 422, theme=limit + " palette")
        write("PUT", "/theme", 422, theme=limit, reference="x" * 121)
        initial_theme = f"Cast Two Woodland Pilots as {canonical}. Keep both faces visible."
        write("PUT", "/theme", theme=initial_theme)
        self.assertEqual(client.get(path, headers=auth).json()["reference"], "Original woodland setting")
        write("POST", "/batch/sample", 202)
        self.assertEqual(generate.call_args.kwargs["reference"], "Original woodland setting")
        first_batch = workspace()["batch"]
        first_candidate = first_batch["commander"]["candidate"]
        first = image(first_candidate)
        self.assertEqual(first["card"]["name"], canonical)
        self.assertEqual(first["card"]["display_name"], "Two Woodland Pilots")
        self.assertNotIn("artwork_kind", first["card"])
        write("PUT", f"/candidates/{first_candidate}/review", 409, approved=True)
        approve(first_candidate, first)
        original = write("POST", "/revisions", 201, name="Earlier artwork", candidates=[first_candidate])["revision"]
        write("PUT", "/selection", revision=original)

        renamed = write("PUT", "/batch/sample/title", batch=first_batch["id"], sample=first_candidate,
                        display_name="Two Forest Inventors")["candidate"]
        self.assertNotEqual(renamed, first_candidate)
        edited = image(renamed)
        self.assertEqual(edited["card"]["display_name"], "Two Forest Inventors")
        self.assertEqual(edited["image_sha256"], first["image_sha256"])
        self.assertEqual(edited["png"], first["png"])
        self.assertEqual(image(first_candidate), first)
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(workspace()["estimate"]["requests_used"], 1)
        self.assertFalse(workspace()["batch"]["commander"]["approved"])

        revised_theme = ("Green laboratory with embroidered jackets\n"
                         "Frame template: enamel #18111F #D8D9EB #E868AB #F0E2F6\nRules treatment: glass")
        write("POST", "/batch/sample", 409, previous_sample=first_candidate, theme=revised_theme)
        write("POST", "/batch/sample", 202, previous_sample=renamed, theme=revised_theme, reference="Indigo laboratory",
              display_name="Forest Laboratory Partners")
        regenerated = workspace()["batch"]
        new_sample = regenerated["commander"]["candidate"]
        new_image = image(new_sample)
        self.assertEqual(new_image["card"]["display_name"], "Forest Laboratory Partners")
        self.assertNotEqual(new_image["image_sha256"], first["image_sha256"])
        self.assertEqual(new_image["card"]["oracle_text"], first["card"]["oracle_text"])
        self.assertEqual(new_image["card"]["mana_cost"], first["card"]["mana_cost"])
        self.assertEqual(new_image["card"]["type_line"], first["card"]["type_line"])
        self.assertEqual(generate.call_args.kwargs["theme"], revised_theme)
        self.assertEqual(generate.call_args.kwargs["reference"], "Indigo laboratory")
        self.assertEqual(client.get(path, headers=auth).json()["selected_revision"], original)
        approve(new_sample, new_image)
        write("POST", "/batch/run", 202, batch=regenerated["id"])
        applied = write("POST", "/batch/apply", batch=regenerated["id"], name="Revised artwork")["revision"]
        oracle = regenerated["commander"]["oracle"]
        current = client.get(path + f"/revisions/{applied}/faces/{oracle}/0/image", headers=auth).json()
        previous = client.get(path + f"/revisions/{original}/faces/{oracle}/0/image", headers=auth).json()
        self.assertEqual(current.pop("frame"), {
            "version": 1, "template": "enamel", "edge": "#18111F", "metal": "#D8D9EB",
            "inlay": "#E868AB", "paper": "#F0E2F6", "rules": "glass",
        })
        self.assertEqual(current, new_image)
        self.assertEqual(previous, first)
        self.assertEqual(generate.call_count, 3)

    def test_saved_artwork_is_private_by_default_and_original_choice_can_disable_it(self):
        from quorune.match_artwork_subject import MatchArtworkSubject
        from server.match_artwork import MatchArtworkStore

        store = MatchArtworkStore(self.root / "private-match-art.sqlite3")
        deck = ArtworkDeck("owner", "deck", "1" * 64)
        card = MatchArtworkSubject("A", "0b92ff5b-94cf-44e1-9528-f8119ac8cf48", 0)
        candidate = store.add_upload(deck, card.oracle, card.face, _RETAINED)
        store.review(deck, candidate, True)
        revision = store.create_revision(deck, "Saved proxy", [candidate])
        store.select_revision(deck, revision)

        self.assertFalse(store.status("match")["active"])
        self.assertIsNone(store.public_image("match", card))
        self.assertEqual(_RETAINED, store.public_image("match", card, own_deck=deck).png)
        self.assertIsNone(store.public_image("match", card, own_deck=ArtworkDeck("owner", "deck", "2" * 64)))
        self.assertEqual({"default_revision": revision, "original": False}, store.own_preference("match", "A", deck))
        store.select("match", "A", deck, revision)
        self.assertEqual(_RETAINED, store.public_image("match", card).png)
        store.select("match", "A", deck, None)
        self.assertTrue(store.own_preference("match", "A", deck)["original"])
        self.assertIsNone(store.public_image("match", card, own_deck=deck))
        store.select("match", "A", deck, None, use_default=True)
        self.assertEqual(_RETAINED, store.public_image("match", card, own_deck=deck).png)
        self.assertIsNone(store.public_image("match", card))

    def test_shared_deck_fallback_is_public_only_and_respects_the_seats_choice(self):
        from quorune.match_artwork_subject import MatchArtworkSubject
        from server.match_artwork import MatchArtworkStore

        store = MatchArtworkStore(self.root / "opponent-match-art.sqlite3")
        source = ArtworkDeck("publisher", "public-deck", "1" * 64)
        opponent = ArtworkDeck("opponent", "copy", "1" * 64)
        subject = MatchArtworkSubject("C", "0b92ff5b-94cf-44e1-9528-f8119ac8cf48", 0)
        public_candidate = store.add_upload(source, subject.oracle, subject.face, _RETAINED)
        store.review(source, public_candidate, True)
        shared = store.create_revision(source, "Published proxy", [public_candidate])
        self.assertEqual(_RETAINED, store.public_image("match", subject, shared_revision=shared).png)
        hidden = MatchArtworkSubject("C", subject.oracle, subject.face, public=False)
        self.assertIsNone(store.public_image("match", hidden, shared_revision=shared))
        revealed = MatchArtworkSubject("C", subject.oracle, subject.face, public=False, other_visible_hand=True)
        self.assertEqual(_RETAINED, store.public_image("match", revealed, shared_revision=shared).png)
        store.select("match", "C", opponent, None)
        self.assertIsNone(store.public_image("match", subject, shared_revision=shared))
        store.select("match", "C", opponent, None, use_default=True)
        self.assertEqual(_RETAINED, store.public_image("match", subject, shared_revision=shared).png)
        private_candidate = store.add_upload(opponent, subject.oracle, subject.face, _GENERATED)
        store.review(opponent, private_candidate, True)
        chosen = store.create_revision(opponent, "Explicit match proxy", [private_candidate])
        store.select("match", "C", opponent, chosen)
        self.assertEqual(_GENERATED, store.public_image("match", subject, shared_revision=shared).png)

    def test_approved_frame_is_immutable_and_part_of_the_match_cache_key(self):
        from quorune.match_artwork_subject import MatchArtworkSubject
        from server.match_artwork import MatchArtworkStore

        store = MatchArtworkStore(self.root / "art.sqlite3")
        deck = ArtworkDeck("owner", "deck", "1" * 64)
        oracle = "0b92ff5b-94cf-44e1-9528-f8119ac8cf48"
        front = store.add_upload(deck, oracle, 0, _RETAINED)
        back = store.add_upload(deck, oracle, 1, _GENERATED)
        store.review(deck, front, True)
        store.review(deck, back, True)
        legacy = store.create_revision(deck, "Existing unframed artwork", [front])
        self.assertIsNone(store.image(deck, legacy, face=(oracle, 0)).frame)

        template = "Frame template: enamel #18111F #D8D9EB #E868AB #F0E2F6"
        store.theme(deck, template + "\nRules treatment: over-art")
        approved = store.create_revision(deck, "Continuous illustration", [front, back])
        store.select("match", "A", deck, approved)
        face = MatchArtworkSubject("A", oracle, 0)
        first = store.public_image("match", face)
        self.assertEqual("over-art", first.frame.rules)
        self.assertEqual("#D8D9EB", first.frame.metal)
        self.assertEqual(_RETAINED, first.png)
        self.assertEqual(_GENERATED, store.public_image("match", MatchArtworkSubject("A", oracle, 1)).png)
        self.assertIsNone(store.public_image("match", MatchArtworkSubject("B", oracle, 0)))
        self.assertIsNone(store.public_image("match", face, first.cache_key).png)

        store.theme(deck, template + "\nRules treatment: glass")
        self.assertEqual(first.frame, store.image(deck, approved, face=(oracle, 0)).frame)
        self.assertEqual(first.frame, store.public_image("match", face).frame)
        revised = store.create_revision(deck, "Frosted glass", [front, back])
        store.select("match", "A", deck, revised)
        updated = store.public_image("match", face, first.cache_key)
        self.assertNotEqual(first.cache_key, updated.cache_key)
        self.assertEqual(first.png, updated.png)
        self.assertEqual("glass", updated.frame.rules)
        self.assertIsNone(store.public_image("match", face, updated.cache_key).png)

        store.select_revision(deck, approved)
        digest = "4" * 64
        edit, attempt, *_ = store.begin_generation(deck, oracle, 0, "Refine the lighting", feedback_face_digest=digest)
        store.finish_generation(deck, edit, attempt, _GENERATED)
        store.review(deck, edit, True, plain_face_digest=digest)
        replacement = store.replace_selected_illustration(deck, approved, edit, oracle, 0, digest, "Lighting edit")
        self.assertNotEqual(approved, replacement)
        self.assertEqual(first.frame, store.image(deck, replacement, face=(oracle, 0)).frame)
        self.assertEqual(_GENERATED, store.image(deck, replacement, face=(oracle, 0)).png)
        self.assertEqual(_RETAINED, store.image(deck, approved, face=(oracle, 0)).png)

    def test_crop_revision_reuses_png_and_preserves_other_faces_and_match_cache(self):
        from hashlib import sha256
        from quorune.match_artwork_subject import MatchArtworkSubject
        from server.artwork_frames import ArtworkCrop
        from server.deck_artwork import ArtworkConflict, ArtworkPresentation
        from server.match_artwork import MatchArtworkStore

        store = MatchArtworkStore(self.root / "face-placement.sqlite3")
        deck = ArtworkDeck("owner", "deck", "1" * 64)
        oracle = "0b92ff5b-94cf-44e1-9528-f8119ac8cf48"
        digest = "4" * 64
        front = store.add_upload(deck, oracle, 0, _RETAINED)
        back = store.add_upload(deck, oracle, 1, _GENERATED)
        for face in (front, back):
            store.review(deck, face, True, plain_face_digest=digest)
        original = store.create_revision(deck, "Original crop", [front, back])
        store.select_revision(deck, original)
        store.select("match", "A", deck, original)
        subject = MatchArtworkSubject("A", oracle, 0)
        before = store.public_image("match", subject)
        crop = ArtworkCrop(75, 40, 150)
        adjustment = store.add_upload(
            deck, oracle, 0, _RETAINED, crop=crop, origin="adjustment",
            presentation=ArtworkPresentation("illustration", digest, "New title"),
        )
        with self.assertRaises(ArtworkConflict):
            store.replace_selected_illustration(deck, original, adjustment, oracle, 0, digest, "Adjusted")
        store.review(deck, adjustment, True,
                     presentation_review=(sha256(_RETAINED).hexdigest(), digest, "New title"))
        updated = store.replace_selected_illustration(deck, original, adjustment, oracle, 0, digest, "Adjusted")
        self.assertIsNone(store.image(deck, original, face=(oracle, 0)).crop)
        self.assertEqual(crop, store.image(deck, updated, face=(oracle, 0)).crop)
        self.assertEqual(_GENERATED, store.image(deck, updated, face=(oracle, 1)).png)
        self.assertEqual(before, store.public_image("match", subject))
        store.select("match", "A", deck, updated)
        after = store.public_image("match", subject, before.cache_key)
        self.assertEqual((crop, "New title", _RETAINED), (after.crop, after.presentation.display_name, after.png))
        self.assertNotEqual(before.cache_key, after.cache_key)
        self.assertIsNone(store.public_image("match", subject, after.cache_key).png)

    def test_feedback_edits_exact_illustrations_and_adopts_one_face_at_a_time(self):
        generate = Mock(return_value=_RETAINED)
        cmd_edit = _png(b"\xc0\x40\x00")
        selected_edit = _png(b"\x10\xc0\x80")
        edit = Mock(side_effect=[_GENERATED, cmd_edit, _GENERATED, selected_edit])
        provider = SimpleNamespace(generate=generate, edit_illustration=edit)
        catalog_path = self.root / "cards.sqlite3"
        build_fixture_database([_FIXTURE], catalog_path)
        catalog = self.enterContext(CardDatabase(catalog_path))
        store = ServerStore(self.root / "server.sqlite3")
        owner, token = store.create_guest("Artwork editor")
        grant_artwork(store, owner["guest_id"])
        _, outsider_token = store.create_guest("Other viewer")
        auth = {"Authorization": f"Bearer {token}"}
        outsider = {"Authorization": f"Bearer {outsider_token}"}
        commander = "Arjun, the Shifting Flame"
        deck = DeckDefinition("Feedback deck", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Forest", 99),
        ], [commander])
        saved = store.save_library_deck(
            owner["guest_id"], deck, fingerprint=deck_list_fingerprint(deck), previous_id=None,
        )
        deck_key = ArtworkDeck.from_deck(owner["guest_id"], saved["id"], deck)
        commander_oracle = catalog.lookup(commander, fuzzy=False).oracle_id
        forest = catalog.lookup("Forest", fuzzy=False).oracle_id
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, card_db=catalog)
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=None):
            register_deck_artwork_routes(app, self.root / "art.sqlite3", provider=provider)
        client = self.enterContext(TestClient(app))
        path = f"/api/v1/me/decks/{saved['id']}/artwork"

        def write(method, suffix, status, *, headers=auth, **body):
            response = client.request(method, path + suffix, headers=headers, json={
                "deck_revision": deck_key.digest, **body,
            })
            self.assertEqual(status, response.status_code, response.text)
            return response.json()

        def read(suffix=""):
            response = client.get(path + suffix, headers=auth)
            self.assertEqual(200, response.status_code, response.text)
            return response.json()

        def image(candidate):
            return read(f"/candidates/{candidate}/image")

        def approve(candidate, media):
            write("PUT", f"/candidates/{candidate}/review", 200, approved=True,
                  display_name=media["card"].get("display_name"), image_sha256=media["image_sha256"],
                  legibility_confirmed=True)

        def request_edit(oracle, media, **source):
            reply = write("POST", "/candidates/feedback", 202, oracle=oracle, face=0,
                          image_sha256=media["image_sha256"], feedback="Add warmer light", **source)
            self.assertEqual("pending", reply["status"])
            candidate = reply["candidate"]
            self.assertEqual("ready", read(f"/candidates/{candidate}/status")["status"])
            self.assertEqual(base64.b64decode(media["png"]), edit.call_args.kwargs["image"])
            self.assertEqual("Add warmer light", edit.call_args.kwargs["feedback"])
            return candidate, image(candidate)

        self.assertTrue(read()["editing_available"])
        imported = write("POST", "/candidates/import", 201, oracle=forest, face=0,
                         png=base64.b64encode(_RETAINED).decode())["candidate"]
        before = image(imported)
        invalid = {"oracle": forest, "face": 0, "candidate": imported, "feedback": "Add warmer light"}
        write("POST", "/candidates/feedback", 404, headers=outsider, image_sha256=before["image_sha256"], **invalid)
        write("POST", "/candidates/feedback", 409, image_sha256="0" * 64, **invalid)
        write("POST", "/candidates/feedback", 409, image_sha256=before["image_sha256"],
              **{**invalid, "oracle": commander_oracle})
        edit.assert_not_called()
        private_edit, changed = request_edit(forest, before, candidate=imported)
        self.assertEqual("", edit.call_args.kwargs["theme"])
        self.assertEqual("Forest", edit.call_args.kwargs["subject"])
        self.assertEqual(base64.b64encode(_GENERATED).decode(), changed["png"])
        self.assertEqual(before, image(imported))
        write("POST", f"/candidates/{private_edit}/retry", 409)
        generate.assert_not_called()

        write("PUT", "/theme", 200, theme="A warm observatory", reference="Original woodland")
        write("POST", "/batch/sample", 202, display_name="The Observatory Keeper")
        batch = read("/batch")["batch"]
        old_sample = batch["commander"]["candidate"]
        sample = image(old_sample)
        self.assertEqual([old_sample], [face["candidate"] for face in batch["reviewable_faces"]])
        new_sample, edited_sample = request_edit(commander_oracle, sample, candidate=old_sample)
        self.assertEqual("A warm observatory", edit.call_args.kwargs["theme"])
        self.assertEqual("Original woodland", edit.call_args.kwargs["reference"])
        self.assertEqual("The Observatory Keeper", edited_sample["card"]["display_name"])
        self.assertEqual(base64.b64encode(cmd_edit).decode(), edited_sample["png"])
        self.assertEqual(sample["card"]["oracle_text"], edited_sample["card"]["oracle_text"])
        pin = {"batch": batch["id"], "oracle": commander_oracle, "face": 0, "source": old_sample, "candidate": new_sample}
        write("PUT", "/batch/edited-face", 409, **pin)
        approve(new_sample, edited_sample)
        batch = write("PUT", "/batch/edited-face", 200, **pin)["batch"]
        self.assertEqual(new_sample, batch["commander"]["candidate"])
        self.assertTrue(batch["commander"]["approved"])
        write("PUT", "/batch/edited-face", 409, **pin)
        self.assertEqual(sample, image(old_sample))
        write("POST", "/batch/run", 202, batch=batch["id"])
        batch = read("/batch")["batch"]
        old_land = next(face["candidate"] for face in batch["reviewable_faces"] if face["oracle"] == forest)
        new_land, edited_land = request_edit(forest, image(old_land), candidate=old_land)
        approve(new_land, edited_land)
        write("PUT", "/batch/edited-face", 200, batch=batch["id"], oracle=forest, face=0,
              source=old_land, candidate=new_land)
        response = client.delete(path + f"/candidates/{new_land}", headers=auth)
        self.assertEqual(409, response.status_code, response.text)
        revision = write("POST", "/batch/apply", 200, batch=batch["id"], name="Observatory")["revision"]
        old_face = f"/revisions/{revision}/faces/"
        self.assertEqual(edited_sample, read(old_face + f"{commander_oracle}/0/image"))
        self.assertEqual(edited_land, read(old_face + f"{forest}/0/image"))

        final_candidate, final_image = request_edit(forest, edited_land, revision=revision)
        self.assertEqual(base64.b64encode(selected_edit).decode(), final_image["png"])
        replacement = {"source": revision, "candidate": final_candidate, "oracle": forest, "face": 0}
        write("PUT", "/selection/edited-face", 409, **replacement)
        approve(final_candidate, final_image)
        revised = write("PUT", "/selection/edited-face", 200, **replacement)["revision"]
        self.assertNotEqual(revision, revised)
        self.assertEqual(revised, read()["selected_revision"])
        write("PUT", "/selection/edited-face", 409, **replacement)
        new_face = f"/revisions/{revised}/faces/"
        self.assertEqual(edited_sample, read(new_face + f"{commander_oracle}/0/image"))
        self.assertEqual(final_image, read(new_face + f"{forest}/0/image"))
        self.assertEqual(edited_land, read(old_face + f"{forest}/0/image"))
        self.assertEqual(2, generate.call_count)
        self.assertEqual(4, edit.call_count)

    def test_cancellable_transport_aborts_only_the_owned_local_socket(self):
        cancel = Event()
        reading = Event()
        shut_down = Event()
        wire = Mock()

        def shutdown(how):
            self.assertEqual(socket.SHUT_RDWR, how)
            shut_down.set()

        wire.shutdown.side_effect = shutdown
        response = Mock(status=200)
        response.getheader.return_value = None

        def wait_for_shutdown(size):
            reading.set()
            if not shut_down.wait(5):
                raise AssertionError("The local socket was not interrupted")
            raise OSError("Local request stopped")

        response.read1.side_effect = wait_for_shutdown
        connection = Mock(sock=wire)
        context = MagicMock()
        context.__enter__.return_value = response
        connection.getresponse.return_value = context
        with patch("server.openai_artwork_provider.http.client.HTTPSConnection", return_value=connection):
            with ThreadPoolExecutor(max_workers=1) as executor:
                pending = executor.submit(_https_image_transport, "test-placeholder", b"{}", timeout=10, limit=64, cancel=cancel)
                try:
                    self.assertTrue(reading.wait(5))
                finally:
                    cancel.set()
                with self.assertRaises(TimeoutError):
                    pending.result(timeout=5)
        wire.shutdown.assert_called_once_with(socket.SHUT_RDWR)
        connection.request.assert_called_once()
        connection.close.assert_called_once()
