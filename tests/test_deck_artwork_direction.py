"""Owner-only direction, reference input and genuine artwork route witnesses."""

import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch
import zlib

from fastapi.testclient import TestClient

from common import DB_PATH
from artwork_authorization import grant_artwork
from server import ServerSettings, create_app
from server.codex_artwork_provider import CodexArtworkProvider, CodexArtworkSettings
from server.deck_artwork_media import clean_artwork_png
from server.openai_artwork_provider import OpenAIArtworkProvider, OpenAIArtworkSettings


def png(pixels: bytes, *, comment: bytes | None = None) -> bytes:
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + (chunk(b"tEXt", b"Author\x00" + comment) if comment else b"")
        + chunk(b"IDAT", zlib.compress(b"\x00" + pixels)) + chunk(b"IEND", b"")
    )


def encoded(image: bytes) -> str:
    return base64.b64encode(image).decode("ascii")


class ArtworkDirectionTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.settings = ServerSettings(
            card_db=DB_PATH, database=root / "server.sqlite3", game_root=root / "games",
            card_snapshot_dir=root / "catalog", static_dir=root / "web",
            image_cache=root / "images", bulk_dir=root / "bulk",
        )

    def request(self, method, path, *, token=None, body=None, expected=200):
        headers = {"Authorization": "Bearer " + token} if token else {}
        reply = self.client.request(method, "/api/v1" + path, headers=headers, json=body)
        self.assertEqual(expected, reply.status_code, reply.text)
        if token:
            self.assertIn("no-store", reply.headers["Cache-Control"])
        return reply

    def guest(self, name):
        return self.request("POST", "/guests", body={"display_name": name}, expected=201).json()["access_token"]

    def saved_deck(self, owner, *, public=False):
        entries = [
            {"name": name, "quantity": amount, "board": board}
            for name, amount, board in (
                ("Yargle and Multani", 1, "commander"), ("Swamp", 96, "mainboard"),
                ("Sol Ring", 1, "mainboard"), ("Llanowar Elves", 1, "mainboard"),
                ("Cultivate", 1, "mainboard"),
            )
        ]
        result = self.request("POST", "/me/decks/draft", token=owner,
                              body={"name": "Fixture deck", "entries": entries, "public": public})
        deck = result.json()["deck"]["id"]
        path = "/me/decks/" + deck + "/artwork"
        workspace = self.request("GET", path, token=owner).json()
        return deck, path, {"deck_revision": workspace["deck_revision"]}, workspace


    def test_creator_template_visibility_and_sample_identity(self):
        from server.deck_artwork import ArtworkDeck, ArtworkStore, ArtworkPresentation
        with TestClient(create_app(self.settings)) as self.client:
            alice = self.guest("Template author")
            bob = self.guest("Template viewer")
            guest = self.request("GET", "/me", token=alice).json()["guest"]
            deck_id, path, revision, workspace = self.saved_deck(alice)
            store = ArtworkStore(self.settings.database.with_name("deck-artwork.sqlite3"))
            deck = ArtworkDeck(guest["guest_id"], deck_id, revision["deck_revision"])
            oracle = workspace["cards"][0]["oracle"]
            brief = "Warm light and paper grain"
            candidate, attempt, *_ = store.begin_generation(
                deck, oracle, 0, "", presentation=ArtworkPresentation("full_card", "a" * 64, None),
                art_direction=brief,
            )
            image = png(b"\x22\x33\x44")
            payload = {**revision, "candidate": candidate, "image_sha256": sha256(image).hexdigest(),
                       "name": "Sunrise", "brief": brief, "oracle": oracle, "face": 0, "public": False}
            create = path + "/templates"
            self.request("POST", create, token=alice, body=payload, expected=409)
            store.finish_generation(deck, candidate, attempt, image)
            for changes in ({"brief": "wrong"}, {"image_sha256": "b"*64}, {"deck_revision": "d"*64}):
                self.request("POST", create, token=alice, body={**payload, **changes}, expected=409)
            self.request("POST", create, token=bob, body=payload, expected=404)
            saved = self.request("POST", create, token=alice, body=payload, expected=201).json()
            mine = "/me/artwork/templates"
            public = "/public/artwork/templates"
            url = mine + "/" + saved["id"]
            def listing(path, token=None):
                return self.request("GET", path, token=token).json()["templates"]
            self.assertEqual([], listing(public))
            self.assertEqual([], listing(mine, bob))
            self.assertEqual(brief, listing(mine, alice)[0]["brief"])
            self.request("PUT", url, token=bob, body={"public": True}, expected=404)
            self.request("DELETE", url, token=bob, expected=404)
            self.request("PUT", url, token=alice, body={"public": True})
            shared, = listing(public + "?q=author")
            self.assertEqual("Template author", shared["creator"])
            self.assertEqual(brief, shared["brief"])
            self.assertEqual(b"RIFF", base64.b64decode(shared["preview"])[:4])
            self.assertEqual({"id","name","brief","creator","example","public","preview"}, set(shared))
            self.assertNotIn(deck_id, str(shared))
            self.assertEqual([], listing(public + "?q=unrelated"))
            self.request("PUT", url, token=alice, body={"public": False})
            self.assertEqual([], listing(public + "?template=" + saved["id"]))
            self.request("DELETE", url, token=alice)
            self.assertEqual([], listing(mine, alice))
            self.assertEqual(image, store.image(deck, candidate).png)
            store.review(deck, candidate, True, presentation_review=(payload["image_sha256"], "a"*64, None))
            rev = store.create_revision(deck, "First sample", [candidate])
            payload.pop("candidate")
            self.request("POST", create, token=alice, body={**payload, "revision": rev, "public": True}, expected=201)
            self.assertEqual(brief, listing(public)[0]["brief"])

    def test_reference_and_guide_persist_without_provider_and_stay_out_of_public_art(self):
        original = png(b"\x12\x90\xaa", comment=b"remove these private PNG metadata bytes")
        replacement = png(b"\x44\x10\xdd")
        approved = png(b"\x00\x11\x77")
        with TestClient(create_app(self.settings)) as self.client:
            owner, foreign = self.guest("Reference owner"), self.guest("Foreign artwork owner")
            deck, path, revision, workspace = self.saved_deck(owner, public=True)
            direction, public = path + "/theme/direction", "/public/decks/" + deck + "/artwork"
            self.assertFalse(workspace["generation_available"])
            proposal = self.request("GET", direction, token=owner).json()["proposal"]
            self.assertEqual({
                "commander": {"faces": 1, "examples": ["Yargle and Multani"]},
                "resources": {"faces": 2, "examples": ["Swamp", "Sol Ring"]},
                "creatures": {"faces": 1, "examples": ["Llanowar Elves"]},
                "spells": {"faces": 1, "examples": ["Cultivate"]},
            }, proposal["roles"])
            guide = {**proposal["guide"], "resources": "Carved lanterns beside drowned paths."}
            self.request("PUT", direction + "/guide", token=owner, body={**revision, "guide": guide})
            self.request("PUT", direction + "/reference", token=owner,
                         body={**revision, "notes": "Rejected bytes", "png": encoded(b"not an image")}, expected=422)
            self.request("PUT", direction + "/reference", token=owner,
                         body={**revision, "notes": "Private luminous fern note", "png": encoded(original)})
            reference = self.request("GET", direction, token=owner).json()["reference"]
            self.assertEqual(sha256(clean_artwork_png(original)).hexdigest(), reference["sha256"])
            self.assertNotIn("png", reference)
            owner_image = self.request("GET", direction + "/reference", token=owner).json()
            self.assertEqual(clean_artwork_png(original), base64.b64decode(owner_image["png"]))
            self.assertNotIn(b"private PNG metadata", base64.b64decode(owner_image["png"]))
            for suffix in ("", "/reference"):
                self.request("GET", direction + suffix, token=foreign, expected=404)
            self.request("PUT", direction + "/reference", token=foreign, body={**revision, "notes": "Foreign"}, expected=404)

            oracle = next(card["oracle"] for card in workspace["cards"] if card["name"] == "Sol Ring")
            candidate = self.request("POST", path + "/candidates/import", token=owner, expected=201,
                                     body={**revision, "oracle": oracle, "face": 0, "png": encoded(approved)}).json()
            self.request("PUT", path + f"/candidates/{candidate['candidate']}/review", token=owner,
                         body={**revision, "approved": True})
            old_revision = self.request("POST", path + "/revisions", token=owner, expected=201,
                                        body={**revision, "name": "Approved deck art", "candidates": [candidate["candidate"]]}).json()
            self.request("PUT", path + "/selection", token=owner, body={**revision, **old_revision})
            self.request("PUT", path + "/publication", token=owner, body={**revision, **old_revision})
            publication = self.request("GET", public, token=foreign).json()
            self.assertEqual(1, len(publication["faces"]), publication)
            link = publication["faces"][0]["image_url"]
            self.assertEqual(approved, self.client.get(link, headers={"Authorization": "Bearer " + foreign}).content)
            self.assertNotIn(reference["notes"], json.dumps(publication))
            self.assertNotIn(reference["sha256"], json.dumps(publication))

        with TestClient(create_app(self.settings)) as self.client:
            restored = self.request("GET", direction, token=owner).json()
            self.assertEqual((reference, guide), (restored["reference"], restored["guide"]))
            self.request("PUT", direction + "/reference", token=owner,
                         body={**revision, "notes": "Revised notes without replacing the image"})
            self.assertEqual(clean_artwork_png(original), base64.b64decode(
                self.request("GET", direction + "/reference", token=owner).json()["png"]))
            self.request("PUT", direction + "/reference", token=owner,
                         body={**revision, "notes": "New inspiration", "png": encoded(replacement)})
            self.assertEqual(replacement, base64.b64decode(
                self.request("GET", direction + "/reference", token=owner).json()["png"]))
            self.request("DELETE", direction + "/reference", token=owner, body=revision)
            after = self.request("GET", direction, token=owner).json()
            self.assertIsNone(after["reference"])
            self.assertEqual(guide, after["guide"])
            self.request("GET", direction + "/reference", token=owner, expected=404)
            self.assertEqual(approved, self.client.get(link, headers={"Authorization": "Bearer " + foreign}).content)

    def test_explicit_reference_is_delivered_byte_exact_to_sample_and_kept_out_of_bulk(self):
        image = png(b"\x11\x23\x35")
        output = png(b"\x55\x82\x99")
        transport = Mock(return_value=json.dumps({"data": [{"b64_json": encoded(output)}]}).encode())
        settings = replace(self.settings, artwork_openai=OpenAIArtworkSettings("fixture-only-key"))
        with patch("server.app.OpenAIArtworkProvider",
                   side_effect=lambda config: OpenAIArtworkProvider(config, transport=transport)):
            app = create_app(settings)
        with TestClient(app) as self.client:
            owner = self.guest("Sample owner")
            store = self.client.app.state.runtime.store
            grant_artwork(store, store.authenticate(owner)["guest_id"])
            _, path, revision, workspace = self.saved_deck(owner)
            direction = path + "/theme/direction"
            self.assertTrue(workspace["generation_available"])
            self.request("PUT", path + "/theme", token=owner, body={**revision, "theme": "Night garden"})
            proposal = self.request("GET", direction, token=owner).json()["proposal"]["guide"]
            guide = {**proposal, "palette": "Ivory and rust", "commander": "An owl-eyed guardian above the treetops.",
                     "resources": "Carved lanterns beside drowned paths.",
                     "creatures": "Watchkeepers walking the moss-covered walls.",
                     "spells": "A single burst of crimson wind."}
            self.request("PUT", direction + "/guide", token=owner, body={**revision, "guide": guide})
            notes = "Preserve the slate path and violet rim light."
            self.request("PUT", direction + "/reference", token=owner,
                         body={**revision, "png": encoded(image), "notes": notes})
            estimate = self.request("GET", path + "/batch", token=owner).json()["estimate"]
            self.assertEqual((1, 4, 0), (estimate["sample_requests"], estimate["bulk_requests"], estimate["requests_used"]))
            self.request("POST", path + "/batch/sample", token=owner, body=revision, expected=409)
            self.request("POST", path + "/batch/sample", token=owner,
                         body={**revision, "reference_image_sha256": "0" * 64}, expected=409)
            transport.assert_not_called()

            received = self.request("POST", path + "/batch/sample", token=owner, expected=202,
                                    body={**revision, "reference_image_sha256": sha256(image).hexdigest()}).json()
            batch_id = received["batch"]["id"]
            sent = json.loads(transport.call_args.args[1])
            self.assertEqual(image, base64.b64decode(sent["images"][0]["image_url"].split(",", 1)[1]))
            self.assertEqual({"reference_notes": notes}, json.loads(sent["prompt"].rsplit("\n", 1)[1]))
            self.assertIn(guide["palette"], sent["prompt"])
            self.assertIn(guide["commander"], sent["prompt"])
            self.assertNotIn(guide["spells"], sent["prompt"])
            sample = self.request("GET", path + "/batch", token=owner).json()["batch"]["commander"]
            self.request("PUT", path + f"/candidates/{sample['candidate']}/review", token=owner,
                         body={**revision, "approved": True})
            self.request("POST", path + "/batch/run", token=owner, body={**revision, "batch": batch_id}, expected=202)
            bulk = [json.loads(call.args[1]) for call in transport.call_args_list[1:]]
            self.assertEqual(4, len(bulk))
            self.assertTrue(all("images" not in request and notes not in request["prompt"] for request in bulk))
            for role in ("resources", "creatures", "spells"):
                self.assertTrue(any(guide[role] in request["prompt"] for request in bulk))
            self.assertEqual(5, self.request("GET", path + "/batch", token=owner).json()["estimate"]["requests_used"])

            self.request("DELETE", direction + "/reference", token=owner, body=revision)
            state = self.request("GET", path + "/batch", token=owner).json()
            self.assertFalse(state["batch"]["direction_current"])
            self.assertEqual(1, state["estimate"]["sample_requests"])
            self.request("POST", path + "/batch/sample", token=owner, body=revision, expected=202)
            no_reference = json.loads(transport.call_args.args[1])
            self.assertNotIn("images", no_reference)
            self.assertNotIn(notes, no_reference["prompt"])
            self.assertIn(guide["commander"], no_reference["prompt"])

    def test_codex_lettering_reference_keeps_original_and_gallery_images(self):
        from server.artwork_type_policy import render
        from server.artwork_typography import TypographyProfile, reference_png

        provider = CodexArtworkProvider(CodexArtworkSettings(Path.cwd() / "codex.exe"))
        original = png(bytes((10, 20, 30)))
        style = png(bytes((40, 50, 60)))
        profile = TypographyProfile().resolved(True)
        with patch.object(provider, "_generate", return_value=original) as generate:
            for method, images in ((provider.generate_full_card, {}),
                                   (provider.edit_full_card, {"image": original}),
                                   (provider.edit_template_card, {"image": original, "style": style})):
                _, attached = render(method, profile, "Test card", **images)
                self.assertTrue(attached)
                self.assertIn("Deck typography (strict)", generate.call_args.args[0])
                self.assertEqual(reference_png(profile), generate.call_args.kwargs["typography_png"])
                self.assertEqual(images.get("image"), generate.call_args.kwargs.get("reference_png"))
                self.assertEqual(images.get("style"), generate.call_args.kwargs.get("template_png"))

    def test_codex_reference_uses_existing_native_image_input(self):
        provider = CodexArtworkProvider(CodexArtworkSettings(Path.cwd() / "codex.exe"))
        source = png(b"\x22\x33\x44")
        with patch.object(provider, "_generate", return_value=source) as generate:
            cancel = Event()
            result = provider.generate_with_reference(theme="Slate garden", subject="Private fixture scene",
                                                      reference_png=source, notes="Echo the basalt texture", cancel=cancel)
            self.assertEqual(source, result)
            self.assertEqual(source, generate.call_args.kwargs["reference_png"])
            self.assertIn("Echo the basalt texture", generate.call_args.args[0])
            cancel.set()
            with self.assertRaises(TimeoutError):
                provider.generate_with_reference(theme="Slate garden", subject="Private fixture scene",
                                                 reference_png=source, notes="Never submitted", cancel=cancel)
            self.assertEqual(1, generate.call_count)

    def test_cancelling_reference_sample_retains_its_request_budget(self):
        image = png(b"\x25\x35\x45")
        entered, release = Event(), Event()

        def deliver(_key, body, **_options):
            self.assertIn("images", json.loads(body))
            entered.set()
            if not release.wait(5):
                raise TimeoutError("Fixture response blocked")
            return json.dumps({"data": [{"b64_json": encoded(image)}]}).encode()

        transport = Mock(side_effect=deliver)
        settings = replace(self.settings, artwork_openai=OpenAIArtworkSettings("fixture-only-key"))
        with patch("server.app.OpenAIArtworkProvider",
                   side_effect=lambda config: OpenAIArtworkProvider(config, transport=transport)):
            app = create_app(settings)
        with TestClient(app) as self.client:
            owner = self.guest("Sample cancellation owner")
            store = self.client.app.state.runtime.store
            grant_artwork(store, store.authenticate(owner)["guest_id"])
            _, path, revision, _ = self.saved_deck(owner)
            self.request("PUT", path + "/theme", token=owner, body={**revision, "theme": "A dark garden"})
            self.request("PUT", path + "/theme/direction/reference", token=owner,
                         body={**revision, "notes": "Stone shade", "png": encoded(image)})
            body = {**revision, "reference_image_sha256": sha256(image).hexdigest()}
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = pool.submit(self.request, "POST", path + "/batch/sample", token=owner, body=body, expected=202)
                try:
                    self.assertTrue(entered.wait(5))
                    active = self.request("GET", path + "/batch", token=owner).json()
                    self.request("POST", path + "/batch/cancel", token=owner,
                                 body={**revision, "batch": active["batch"]["id"]})
                finally:
                    release.set()
                pending.result(timeout=10)
            stopped = self.request("GET", path + "/batch", token=owner).json()
            self.assertEqual(("waiting", 1), (stopped["batch"]["commander"]["status"], stopped["estimate"]["requests_used"]))
            self.request("POST", path + "/batch/sample", token=owner, body=body, expected=202)
            ready = self.request("GET", path + "/batch", token=owner).json()
            self.assertEqual(("ready", 2), (ready["batch"]["commander"]["status"], ready["estimate"]["requests_used"]))
            self.assertEqual(2, transport.call_count)
