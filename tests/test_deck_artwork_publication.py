from __future__ import annotations

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from threading import Event, Lock
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
import zlib

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from quorune import CardDatabase, DeckDefinition, deck_list_fingerprint
from quorune.carddb import PrintedCardFace, build_card_database
from quorune.card_printing import CardPrinting
from quorune.deck import DeckEntry
from quorune.match_artwork_subject import MatchArtworkSubject
from scripts.build_test_database import build_fixture_database
from server.artwork_template_management import register_artwork_template_management
from server.deck_artwork import ArtworkCarry, ArtworkDeck, ArtworkStore
from server.room_artwork_warmup import RoomArtworkWarmup
from server.deck_artwork_media import preview_cached, artwork_preview_webp, clean_artwork_png, fit_generated_portrait, portrait_face_digest, portrait_rules_symbols
from server.deck_artwork_queue import ArtworkRenderQueue
from server.deck_artwork_routes import load_reviewed_portrait_proofs, register_deck_artwork_routes
from server.deck_tokens import resolve_saved_deck_card
from server.deck_share import register_deck_share_routes
from server.deck_workspace import _register_public_deck_routes
from server.match_artwork_routes import register_match_artwork_routes
from server.request_auth import COOKIE_NAME, CSRF_COOKIE_NAME
from server.store import ServerStore


def _png(color: bytes, width: int = 1, height: int = 1) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\x00" + color * width) * height)) + chunk(b"IEND", b""))


class MatchTokenArtworkTests(unittest.TestCase):
    def test_cancelled_room_warmup_keeps_its_worker_catalog_open_until_the_scan_finishes(self):
        from common import resolve_pinned_card_db

        async def scenario():
            started, release, finished = Event(), Event(), Event()
            result = []
            with CardDatabase(resolve_pinned_card_db()) as runtime_catalog:
                def scan(catalog, deck):
                    connection = catalog.connection
                    started.set()
                    try:
                        if not release.wait(timeout=5):
                            raise TimeoutError("The shutdown test did not release the lookup")
                        result.append(connection.execute("SELECT 1").fetchone()[0])
                        return []
                    finally:
                        finished.set()

                images = SimpleNamespace(prefetch=AsyncMock())
                warmer = RoomArtworkWarmup(None, None, catalog=runtime_catalog, images=images)
                deck = DeckDefinition("Warmup", [], [])
                with patch("server.room_artwork_warmup.deck_images", side_effect=scan):
                    warm = asyncio.create_task(warmer.warm_prints("room", deck))
                    try:
                        self.assertTrue(await asyncio.to_thread(started.wait, 5))
                        warm.cancel()
                        await asyncio.sleep(0)
                        warm.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await warm
                        runtime_catalog.close()
                    finally:
                        release.set()
                        self.assertTrue(await asyncio.to_thread(finished.wait, 5))
                images.prefetch.assert_not_awaited()
            self.assertEqual([1], result)

        asyncio.run(scenario())

    def test_preload_matches_the_public_generated_token_request_only_for_its_owner(self):
        from server.match_artwork_routes import _preload
        from server.match_artwork_tokens import catalog_token_art_key
        from unittest.mock import Mock, patch
        catalog = SimpleNamespace(oracle_id="abcd1234", name="Shark", layout="token", faces=[],
                                  type_line="Token Creature — Shark", power="*", toughness="*",
                                  colors=["U"], keywords=["Flying"])
        runtime, store = Mock(), Mock()
        store.preload_faces.return_value = []
        deck = SimpleNamespace(owner="owner", deck_id="deck")
        runtime.store.saved_deck.return_value.entries = [DeckEntry("Shark", board="tokens")]
        with patch("server.deck_image_preload.resolve_saved_deck_card", return_value=catalog):
            def originals(owner):
                return json.loads(_preload(runtime, store, owner, {"D":deck}, {}).body)["originals"]
            self.assertEqual(originals("visitor"), [])
            self.assertEqual(originals("owner"), [
                "/api/v1/cards/token/image?size=png&face=0&preview=true&preview_width=976"
                "&token_name=Shark+Token&token_art=" + catalog_token_art_key(catalog)
            ])

    def test_visible_wurm_matches_deck_art_only_for_its_own_ability(self):
        from quorune.carddb import token_art_key
        from server.match_artwork_tokens import match_token_artwork

        def token(oracle, keyword):
            return SimpleNamespace(
                oracle_id=oracle, layout="token", type_line="Token Artifact Creature — Wurm", power="3",
                toughness="3", colors=(), keywords=(keyword,),
            )

        cards = {"deathtouch": token("deathtouch", "Deathtouch"), "lifelink": token("lifelink", "Lifelink")}
        catalog = SimpleNamespace(by_oracle_id=cards.__getitem__)
        game = SimpleNamespace(saved_deck=lambda *_: SimpleNamespace(entries=()))
        artwork = SimpleNamespace(
            selected_revisions=lambda *_: {"A": "approved"},
            preload_faces=lambda *_: [{"oracle": oracle, "face": 0} for oracle in cards],
        )
        deck = SimpleNamespace(owner="owner", deck_id="deck")
        key = token_art_key("Artifact Creature — Wurm", 3, 3, (), ("lifelink",))
        subject = MatchArtworkSubject("A", "custom-token:wurm", 0, token_key=key)
        seen = []
        result = match_token_artwork(game, artwork, catalog, "game", subject, deck,
                                     lambda candidate: seen.append(candidate.oracle) or "approved-pixels")
        self.assertEqual((cards["lifelink"], "approved-pixels"), result)
        self.assertEqual(["lifelink"], seen)
        self.assertIsNone(match_token_artwork(game, artwork, catalog, "game", subject, None,
                                            lambda _: self.fail("Unbound seat artwork lookup")))


class ArtworkPrintTrimTests(unittest.TestCase):
    def test_catalog_palette_conversion_preserves_colors_and_transparency(self):
        original = Image.new("P", (2, 1))
        original.putpalette([20, 40, 60, 100, 120, 140] + [0] * 762)
        original.putpixel((1, 0), 1)
        source = BytesIO()
        original.save(source, "PNG", bits=1, transparency=0)
        raw = source.getvalue()
        with self.assertRaisesRegex(ValueError, "RGB or RGBA"):
            clean_artwork_png(raw)
        with Image.open(BytesIO(clean_artwork_png(raw, normalize_palette=True))) as converted:
            self.assertEqual("RGBA", converted.mode)
            self.assertEqual((20, 40, 60, 0), converted.getpixel((0, 0)))
            self.assertEqual((100, 120, 140, 255), converted.getpixel((1, 0)))

    def test_webp_preview_preserves_aspect_and_keeps_the_original_pixels_available(self):
        original = _png(b"\x12\x34\x56", 1512, 2112)
        preview = artwork_preview_webp(original)
        thumbnail = artwork_preview_webp(original, width=488)
        with Image.open(BytesIO(preview)) as image:
            self.assertEqual(("WEBP", (976, 1363)), (image.format, image.size))
        with Image.open(BytesIO(thumbnail)) as image:
            self.assertEqual(("WEBP", (488, 682)), (image.format, image.size))
        self.assertIs(preview, artwork_preview_webp(original))
        with Image.open(BytesIO(original)) as image:
            self.assertEqual(("PNG", (1512, 2112)), (image.format, image.size))

    def test_generated_png_fits_magic_trim_with_print_density_and_no_clipping(self):
        for width, height in ((80, 120), (100, 140), (126, 176)):
            with self.subTest(size=(width, height)):
                colors = ((223, 46, 41), (23, 122, 57), (203, 116, 28), (36, 61, 187))
                source = Image.new("RGB", (width, height))
                source.paste(colors[0], (0, 0, width // 2, height // 2))
                source.paste(colors[1], (width // 2, 0, width, height // 2))
                source.paste(colors[2], (0, height // 2, width // 2, height))
                source.paste(colors[3], (width // 2, height // 2, width, height))
                buffer = BytesIO()
                source.save(buffer, format="PNG")
                result = fit_generated_portrait(buffer.getvalue())
                with Image.open(BytesIO(result)) as printed:
                    self.assertEqual((1512, 2112), printed.size)
                    self.assertEqual((609.6, 609.6), printed.info["dpi"])
                    self.assertEqual(list(colors), [printed.getpixel(point) for point in (
                        (380, 16), (1130, 16), (380, 2095), (1130, 2095),
                    )])

    def test_generated_square_is_rejected_as_a_card_portrait(self):
        with self.assertRaisesRegex(ValueError, "portrait card"):
            fit_generated_portrait(_png(b"\x01\x02\x03", 63, 63))


class ArtworkPrintedLayoutTests(unittest.TestCase):
    def test_flip_print_labels_both_orientations_even_with_title_band_style(self):
        from dataclasses import replace
        from server.deck_artwork_media import portrait_prompt

        front = PrintedCardFace("Copper Lookout", "{1}", "Creature", "Fixture front rules.", "1", "2",
                                None, None, (), 0, 2, "flip")
        reverse = replace(front, name="Indigo Lookout", mana_cost="", rules="Fixture reverse rules.", index=1)
        prompt = portrait_prompt(replace(reverse, related=(front,)), "", overframe_title_band=True)
        self.assertIn("Part 1: Copper Lookout\nOrientation: upright (0 degrees).", prompt)
        self.assertIn("Part 2: Indigo Lookout\nOrientation: upside down (180 degrees).", prompt)

    def test_flip_upload_from_either_half_uses_one_artwork_candidate(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        catalog_path = root / "flip.sqlite3"
        fixture = Path(__file__).parent / "fixtures" / "activated-self-transform-cards.json"
        build_fixture_database([fixture], catalog_path)
        catalog = self.enterContext(CardDatabase(catalog_path))
        card = catalog.lookup("Faithful Squire // Kaiso, Memory of Loyalty", fuzzy=False)
        deck = DeckDefinition("Shared flip artwork fixture", [DeckEntry(card.name)], [])
        store = ServerStore(root / "server.sqlite3")
        guest, credential = store.create_guest("Flip artwork fixture owner")
        saved = store.save_library_deck(guest["guest_id"], deck, fingerprint=deck_list_fingerprint(deck), previous_id=None)
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, card_db=catalog)
        register_deck_artwork_routes(app, root / "artwork.sqlite3")
        client = self.enterContext(TestClient(app))
        auth = {"Authorization": f"Bearer {credential}"}
        endpoint = f"/api/v1/me/decks/{saved['id']}/artwork"
        workspace = client.get(endpoint, headers=auth).json()
        self.assertTrue(workspace["cards"][0]["shared_print"])
        png = base64.b64encode(_png(b"\x34\x52\x76", 63, 88)).decode()
        body = {"deck_revision": workspace["deck_revision"], "oracle": card.oracle_id, "png": png, "kind": "full_card"}
        reverse = client.post(endpoint + "/candidates/import", headers=auth, json={**body, "face": 1})
        front = client.post(endpoint + "/candidates/import", headers=auth, json={**body, "face": 0})
        self.assertEqual(201, reverse.status_code, reverse.text)
        self.assertEqual(201, front.status_code, front.text)
        self.assertEqual(0, reverse.json()["face"])
        self.assertEqual(front.json()["candidate"], reverse.json()["candidate"])
        choices = client.get(endpoint, headers=auth).json()["candidates"]
        self.assertEqual([(0, front.json()["candidate"])], [(row["face"], row["id"]) for row in choices])

    def test_structured_parts_order_and_reverse_face_fields(self):
        from dataclasses import replace
        from server.deck_artwork_media import portrait_mana_symbols, portrait_prompt, portrait_rules_symbols, printed_layout

        base = PrintedCardFace("Fire", "{1}{R}", "Instant", "Fire deals 2 damage.", None, None, None, None, (), 0, 2, "split")
        ice = replace(base, name="Ice", mana_cost="{1}{U}", rules="Tap target permanent. Draw a card.", index=1)
        prompt = portrait_prompt(replace(ice, related=(base,)), "", integrated_lettering=True)
        self.assertLess(prompt.index("Part 1: Fire"), prompt.index("Part 2: Ice"))
        self.assertEqual("{1}{R}{1}{U}", portrait_mana_symbols(replace(ice, related=(base,))))
        self.assertEqual("", portrait_rules_symbols(replace(ice, related=(base,))))
        aftermath = replace(base, related=(replace(ice, rules="Aftermath\nDraw a card."),))
        self.assertEqual("Aftermath", printed_layout(aftermath))
        self.assertIn("quarter-turn", portrait_prompt(aftermath, ""))
        shared = "Fuse (You may cast one or both halves of this card from your hand.)"
        fuse_face = replace(base, rules=f"{base.rules}\n{shared}",
                            related=(replace(ice, rules=f"{ice.rules}\n{shared}"),))
        fuse_prompt = portrait_prompt(fuse_face, "")
        self.assertIn("Shared rules: " + shared, fuse_prompt)
        self.assertEqual(1, fuse_prompt.count(shared))
        saga_creature = replace(base, layout="saga", type_line="Enchantment Creature — Saga Dragon")
        self.assertEqual("Saga creature", printed_layout(saga_creature))
        battle = replace(base, layout="transform", type_line="Battle — Siege", defense="3", related=(ice,))
        battle_prompt = portrait_prompt(battle, "")
        self.assertIn("Separate face reference: Ice", battle_prompt)
        self.assertIn("Printed stats: 3", battle_prompt)
        self.assertNotIn(ice.rules, battle_prompt)

        for layout, kind, expected in (
            ("normal", "Legendary Planeswalker — Liliana", "Planeswalker"),
            ("saga", "Enchantment — Saga", "Saga"),
            ("leveler", "Creature — Knight", "Level up"),
            ("class", "Enchantment — Class", "Class"),
            ("case", "Enchantment — Case", "Case"),
            ("prototype", "Artifact Creature — Golem", "Prototype"),
            ("split", "Enchantment — Room", "Room"),
            ("adventure", "Creature — Giant", "Adventure"),
            ("flip", "Creature — Human", "Flip card"),
            ("modal_dfc", "Sorcery", "Double-faced card"),
        ):
            with self.subTest(layout=layout, kind=kind):
                face = replace(base, layout=layout, type_line=kind)
                self.assertEqual(expected, printed_layout(face))
                self.assertIn(f"Printed layout: {expected}.", portrait_prompt(face, ""))


class DeckArtworkPublicationTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        catalog_path = root / "cards.sqlite3"
        fixture = Path(__file__).parent / "fixtures" / "hand-library-redraw-cards.json"
        build_fixture_database([fixture], catalog_path)
        self.catalog = self.enterContext(CardDatabase(catalog_path))
        self.store = ServerStore(root / "server.sqlite3")
        owner, owner_token = self.store.create_guest("Published artwork owner")
        visitor, visitor_token = self.store.create_guest("Published artwork visitor")
        self.owner_id, self.visitor_id = owner["guest_id"], visitor["guest_id"]

        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=self.store, card_db=self.catalog)
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=None):
            register_deck_artwork_routes(app, root / "deck-artwork.sqlite3")
        self.owner = self.enterContext(TestClient(app))
        self.visitor = self.enterContext(TestClient(app))
        self.anonymous = self.enterContext(TestClient(app))
        for client, token in ((self.owner, owner_token), (self.visitor, visitor_token)):
            client.cookies.set(COOKIE_NAME, token)
            client.cookies.set(CSRF_COOKIE_NAME, "csrf-test-artwork")
        self.headers = {"X-CSRF-Token": "csrf-test-artwork"}

        self.deck = DeckDefinition("Publicly listed deck", [
            DeckEntry("Arjun, the Shifting Flame", 1, "commander"), DeckEntry("Forest", 6),
            DeckEntry("Valakut Awakening // Valakut Stoneforge"),
        ], ["Arjun, the Shifting Flame"], metadata={"source_details": "Private import details"})
        self.id = self._save(self.owner_id, self.deck, public=False)["id"]
        self.private = f"/api/v1/me/decks/{self.id}/artwork"
        self.public = f"/api/v1/public/decks/{self.id}/artwork"
        self.digest = ArtworkDeck.from_deck(self.owner_id, self.id, self.deck).digest
        self.app = app
        self.artwork_store_path = root / "deck-artwork.sqlite3"

    def _save(self, owner, deck, *, previous=None, public=None, artwork=None):
        return self.store.save_library_deck(owner, deck, fingerprint=deck_list_fingerprint(deck),
                                            previous_id=previous, public=public, artwork_carry=artwork)

    def _write(self, method, route, **kwargs):
        return self.owner.request(method, self.private + route, headers=self.headers,
                                  json={"deck_revision": self.digest, **kwargs})

    def _candidate(self, card, png, *, approved):
        card = self.catalog.lookup(card, fuzzy=False)
        response = self._write("POST", "/candidates/import", oracle=card.oracle_id, face=0,
                               png=base64.b64encode(png).decode())
        self.assertEqual(response.status_code, 201, response.text)
        candidate = response.json()["candidate"]
        if approved:
            response = self._write("PUT", f"/candidates/{candidate}/review", approved=True)
            self.assertEqual(response.status_code, 200, response.text)
        return card.oracle_id, candidate

    def _revision(self, name, candidate):
        response = self._write("POST", "/revisions", name=name, candidates=[candidate])
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["revision"]

    def _publication(self, revision, *, status=200):
        response = self._write("PUT", "/publication", revision=revision)
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def _visible_faces(self, *, client=None):
        response = (client or self.anonymous).get(self.public)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "private, no-store")
        self.assertEqual(set(response.json()), {"faces"})
        return response.json()["faces"]

    def test_match_reads_and_preloads_latest_approved_artwork_from_the_saved_deck(self):
        register_match_artwork_routes(self.app, self.artwork_store_path)
        first_png = _png(b"\x01\x02\x03")
        oracle, candidate = self._candidate("Forest", first_png, approved=True)
        revision = self._revision("First approved art", candidate)
        self._write("PUT", "/selection", revision=revision).raise_for_status()
        room, invite = self.store.create_room(self.owner_id, seed=42, player_count=2)
        room_id = room["room_id"]
        self.store.join_room(self.visitor_id, invite_code=invite, seat="B")
        frozen = DeckDefinition("Frozen seat", self.deck.entries, self.deck.commanders)
        self.store.save_deck(self.owner_id, room_id, frozen, fingerprint=deck_list_fingerprint(frozen),
                             preflight={}, saved_source_id=self.id)
        lobby = f"/api/v1/rooms/{room_id}/artwork/preload"
        manifest = self.owner.get(lobby).raise_for_status().json()
        self.assertEqual([oracle], [row["oracle"] for row in manifest["faces"]])
        self.assertEqual(976, manifest["faces"][0]["preview_width"])
        self.assertTrue(all("preview_width=976" in path for path in manifest["originals"]))
        self.assertEqual([], self.visitor.get(lobby).raise_for_status().json()["faces"])
        self.assertEqual([], self.visitor.get(lobby).raise_for_status().json()["originals"])
        warmer = RoomArtworkWarmup(self.store, self.app.state.match_artwork)
        digest = sha256(first_png).hexdigest()
        self.assertIn(digest, warmer._assets(room_id))
        asyncio.run(warmer.warm(room_id))
        self.assertTrue(preview_cached(digest, 976))
        with patch.object(warmer, "_encode") as encode:
            asyncio.run(warmer.warm(room_id))
            encode.assert_not_called()
        game = "a" * 32
        with self.store._connection(write=True) as db:
            db.execute("""INSERT INTO games(game_id, room_id, status, record_path, state_revision, created_at, updated_at)
                          VALUES (?, ?, 'active', 'record.json', 1, '2026-12-08', '2026-12-08')""", (game, room_id))

        def subject(reference, face, seat):
            if reference == "hand" and seat != "A":
                return None
            return MatchArtworkSubject("A", oracle, face, public=reference != "hand")

        self.app.state.runtime.actor = AsyncMock(return_value=SimpleNamespace(
            service=SimpleNamespace(session=SimpleNamespace(card_db=self.catalog)), artwork_subject=AsyncMock(side_effect=subject),
        ))
        path = f"/api/v1/games/{game}/artwork"

        def image(client, reference="hand", **params):
            return client.get(path + "/image", params={"reference": reference, "face": 0, **params}).raise_for_status().json()

        self.assertEqual(first_png, base64.b64decode(image(self.owner)["png"]))
        self.assertEqual(first_png, base64.b64decode(image(self.visitor, "battlefield")["png"]))
        self.assertIsNone(image(self.visitor)["png"])
        status = self.owner.get(path + "/status").raise_for_status().json()
        manifest = self.owner.get(path + "/preload").raise_for_status().json()
        self.assertEqual(status["saved_version"], manifest["version"])
        self.assertEqual(["A"], status["approved_seats"])
        self.assertEqual(3, len(manifest["originals"]))
        self.assertFalse(any(oracle[:8] in path for path in manifest["originals"]))
        [preview] = manifest["faces"]
        self.assertEqual(oracle, preview["oracle"])
        self.assertIn(revision, preview["path"])
        self.assertEqual(image(self.owner, known=preview["asset"]), {"asset": preview["asset"], "png": None})
        self.assertEqual([], self.visitor.get(path + "/preload").raise_for_status().json()["faces"])

        replacement = _png(b"\x04\x05\x06")
        _, candidate = self._candidate("Forest", replacement, approved=True)
        revision = self._revision("Replacement approved art", candidate)
        self._write("PUT", "/selection", revision=revision).raise_for_status()
        self.assertNotEqual(status["saved_version"], self.owner.get(path + "/status").raise_for_status().json()["saved_version"])
        self.assertEqual(replacement, base64.b64decode(image(self.owner, known=preview["asset"])["png"]))
        renamed = DeckDefinition("Next draft", self.deck.entries, self.deck.commanders)
        self._save(self.owner_id, renamed, previous=self.id)
        self.assertEqual(replacement, base64.b64decode(image(self.visitor, "battlefield")["png"]))
        self.assertIsNone(image(self.visitor)["png"])
        self.assertEqual([], self.visitor.get(path + "/preload").raise_for_status().json()["faces"])

    def test_one_copy_can_use_distinct_artwork_without_replacing_default_or_other_copies(self):
        oracle, default = self._candidate("Forest", _png(b"\x01\x02\x03"), approved=True)
        _, second = self._candidate("Forest", _png(b"\x04\x05\x06"), approved=True)
        _, other = self._candidate("Forest", _png(b"\x07\x08\x09"), approved=True)
        original = self._write("PUT", "/selection/face", source=None, candidate=default, oracle=oracle, face=0)
        self.assertEqual(200, original.status_code, original.text)
        base = original.json()["revision"]
        for number, candidate in ((2, second), (3, other)):
            applied = self._write("PUT", "/selection/face", source=base, candidate=candidate, oracle=oracle, face=0,
                                  copy_number=number)
            self.assertEqual(200, applied.status_code, applied.text)
            base = applied.json()["revision"]
        workspace = self.owner.get(self.private).json()
        self.assertEqual(6, next(card for card in workspace["cards"] if card["oracle"] == oracle)["copy_count"])
        selected = next(row for row in workspace["revisions"] if row["id"] == base)
        self.assertEqual([2, 3], [row["copy_number"] for row in selected["copy_faces"]])
        endpoint = self.private + f"/revisions/{base}/faces/{oracle}/0/image"
        hashes = [self.owner.get(endpoint + query).json()["image_sha256"]
                  for query in ("", "?copy_number=2", "?copy_number=3")]
        self.assertEqual(3, len(set(hashes)))
        from hashlib import sha256
        from quorune.match_artwork_subject import MatchArtworkSubject, _registered_copy
        from server.match_artwork import MatchArtworkStore

        store = MatchArtworkStore(self.artwork_store_path)
        deck = ArtworkDeck.from_deck(self.owner_id, self.id, self.deck)
        originals = {n: dict(ref=ref, oracle_id=oracle, owner=ref[0])
                     for n, ref in enumerate(("A100", "B01", "A09", "A02", "A11"))}
        self.assertEqual([], store.preload_faces({"A": deck}, {"A": base}, self.owner_id))
        for index, expected in zip((3, 2, 4, 0), (*hashes, hashes[0]), strict=True):
            subject = MatchArtworkSubject("A", oracle, 0, copy_number=_registered_copy(originals, originals[index]))
            image = store.public_image("match", subject, own_deck=deck)
            self.assertEqual(expected, sha256(image.png).hexdigest())
            self.assertIsNone(store.public_image("match", subject, image.cache_key, own_deck=deck).png)
        store.select("match", "A", deck, None)
        self.assertIsNone(store.public_image("match", MatchArtworkSubject("A", oracle, 0, copy_number=2), own_deck=deck))
        preview = self.owner.get(endpoint + "?copy_number=2&preview=true").json()
        self.assertEqual(hashes[1], preview["image_sha256"])
        self.assertNotIn("png", preview)
        with Image.open(BytesIO(base64.b64decode(preview["webp"]))) as image:
            self.assertEqual("WEBP", image.format)
        thumbnail = self.owner.get(endpoint + "?copy_number=2&preview=true&preview_width=488")
        self.assertEqual(200, thumbnail.status_code, thumbnail.text)
        self.assertEqual(hashes[1], thumbnail.json()["image_sha256"])
        self.assertIn("webp", thumbnail.json())
        self.assertEqual(404, self.owner.get(endpoint + "?copy_number=7").status_code)
        self.assertEqual(404, self.visitor.get(endpoint + "?copy_number=2").status_code)
        self.assertEqual(404, self.visitor.get(endpoint + "?copy_number=2&preview=true").status_code)
        removed = self._write("PUT", "/selection/face", source=base, candidate=None, oracle=oracle, face=0, copy_number=2)
        self.assertEqual(200, removed.status_code, removed.text)
        workspace = self.owner.get(self.private).json()
        selected = next(row for row in workspace["revisions"] if row["id"] == removed.json()["revision"])
        self.assertEqual([3], [row["copy_number"] for row in selected["copy_faces"]])

    def test_saved_token_printing_resolves_complete_face_across_workspace_and_carry(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        template = json.loads((Path(__file__).parent / "fixtures" / "hand-library-redraw-cards.json").read_text(encoding="utf-8"))
        source = template["cards"][0]
        blue = "00000000-0000-4000-8000-000000000001"
        red = "00000000-0000-4000-8000-000000000002"
        small = "00000000-0000-4000-8000-000000000003"
        blue_print = "10000000-0000-4000-8000-000000000001"
        red_print = "10000000-0000-4000-8000-000000000002"
        small_print = "10000000-0000-4000-8000-000000000003"

        def token(oracle, printing, color, power, rules):
            return {**source, "oracle_id": oracle, "id": printing, "name": "Bird",
                    "layout": "token", "type_line": "Token Creature — Bird",
                    "colors": [color], "color_identity": [color], "mana_cost": "", "cmc": 0,
                    "power": power, "toughness": power, "oracle_text": rules, "keywords": [rules],
                    "image_uris": {"normal": f"https://cards.scryfall.io/normal/front/1/0/{printing}.jpg"}}

        fixture = root / "tokens.jsonl"
        producer = {**source, "name": "Fixture Token Maker", "all_parts": [
            {"id": small_print, "name": "Bird", "type_line": "Token Creature — Bird", "component": "token"},
        ]}
        fixture.write_text("".join(json.dumps(card) + "\n" for card in (
            producer,
            token(blue, blue_print, "U", "2", "Flying"),
            token(red, red_print, "R", "2", "Haste"),
            token(small, small_print, "W", "1", "Flying"),
        )), encoding="utf-8")
        rulings = root / "rulings.jsonl"
        rulings.write_text("", encoding="utf-8")
        catalog = root / "tokens.sqlite3"
        build_card_database(fixture, rulings, catalog)
        cards = self.enterContext(CardDatabase(catalog))
        self.owner.app.state.runtime.card_db = cards
        _register_public_deck_routes(self.owner.app, lambda _cards, _names: {})
        blue_row = DeckEntry("Bird", board="tokens", printing=CardPrinting(provider_id=blue_print))
        red_row = DeckEntry("Bird", board="tokens", printing=CardPrinting(scryfall_id=red_print), token_oracle_id=red)
        unknown = DeckEntry("Bird", board="tokens")
        conflicting = DeckEntry("Bird", board="tokens", printing=CardPrinting(scryfall_id=blue_print), token_oracle_id=red)
        self.assertIsNone(resolve_saved_deck_card(cards, unknown))
        self.assertIsNone(resolve_saved_deck_card(cards, conflicting))
        deck = DeckDefinition("Exact tokens", [blue_row, red_row, unknown], [])
        deck_id = self._save(self.owner_id, deck, public=True)["id"]
        base = f"/api/v1/me/decks/{deck_id}/artwork"
        saved = self.owner.get(base)
        self.assertEqual(200, saved.status_code, saved.text)
        data = saved.json()
        self.assertEqual([(blue, [0]), (red, [1])],
                         [(row["oracle"], row["entry_indices"]) for row in data["cards"]])
        self.assertEqual(404, self.owner.get(base + f"/faces/{small}/0").status_code)
        for oracle, color, rules in ((blue, "U", "Flying"), (red, "R", "Haste")):
            result = self.owner.get(base + f"/faces/{oracle}/0")
            self.assertEqual(200, result.status_code, result.text)
            card = result.json()["card"]
            self.assertEqual(("Bird", "Token Creature — Bird", "", [color], rules, "2", "2"),
                             tuple(card[key] for key in ("name", "type_line", "mana_cost", "colors",
                                                          "oracle_text", "power", "toughness")))
        preview = self.anonymous.get(f"/api/v1/public/decks/{deck_id}?workspace=true").json()["deck"]
        self.assertEqual([blue, red, None], [row.get("token_oracle_id") for row in preview["entries"]])
        self.assertNotIn("provider_id", preview["entries"][0].get("printing", {}))
        self.assertIsNone(self.store.saved_deck(self.owner_id, deck_id).entries[0].token_oracle_id)
        carry = ArtworkCarry.from_decks("0" * 64, "0" * 32, cards,
                                      DeckDefinition("Source", [blue_row], []),
                                      DeckDefinition("Target", [red_row], []))
        self.assertEqual({}, carry.current_faces)
        self.owner.app.state.images = SimpleNamespace()
        related = DeckDefinition("Discover related tokens", [DeckEntry(producer["name"])], [])
        related_id = self._save(self.owner_id, related, public=False)["id"]
        related_url = f"/api/v1/me/decks/{related_id}/artwork"
        workspace = self.owner.get(related_url)
        self.assertEqual(200, workspace.status_code, workspace.text)
        self.assertEqual([small], [row["oracle"] for row in workspace.json()["cards"] if row["boards"] == ["tokens"]])
        self.assertEqual(200, self.owner.get(related_url + f"/faces/{small}/0").status_code)
        self.assertEqual(1, len(self.store.saved_deck(self.owner_id, related_id).entries))

    def test_reviewed_portrait_matches_exact_deck_face_and_file_and_still_requires_approval(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        card = self.catalog.lookup("Forest", fuzzy=False)
        printed = PrintedCardFace.from_view(card.presentation_face(0))
        png = _png(b"\x12\x42\x52", 63, 88)
        manifest = root / "reviewed.json"
        record = {
            "deck": self.id, "deck_revision": self.digest, "oracle": card.oracle_id, "face": 0,
            "face_digest": portrait_face_digest(card.oracle_id, printed), "image_sha256": sha256(png).hexdigest(),
            "display_name": None,
        }
        wrong_shape = _png(b"\x12\x42\x52", 63, 63)
        manifest.write_text(json.dumps([record, {**record, "image_sha256": sha256(wrong_shape).hexdigest()}]), encoding="utf-8")
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=self.store, card_db=self.catalog)
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=None):
            register_deck_artwork_routes(app, self.store.path.with_name("deck-artwork.sqlite3"),
                                         reviewed_portraits=load_reviewed_portrait_proofs(manifest))
        anonymous = self.enterContext(TestClient(app))
        owner = self.enterContext(TestClient(app))
        owner.cookies.set(COOKIE_NAME, self.owner.cookies.get(COOKIE_NAME))
        owner.cookies.set(CSRF_COOKIE_NAME, self.owner.cookies.get(CSRF_COOKIE_NAME))
        upload = {
            "deck_revision": self.digest, "oracle": card.oracle_id, "face": 0,
            "kind": "full_card", "png": base64.b64encode(png).decode(),
        }

        def write(method, suffix, body):
            return owner.request(method, self.private + suffix, headers=self.headers, json=body)

        self.assertEqual(403, anonymous.post(self.private + "/candidates/import", json=upload).status_code)
        self.assertEqual(409, write("POST", "/candidates/import", {**upload, "deck_revision": "0" * 64}).status_code)
        self.assertEqual(503, write("POST", "/candidates/import", {**upload, "display_name": "Wrong title"}).status_code)
        altered = base64.b64encode(_png(b"\x12\x42\x53", 63, 88)).decode()
        self.assertEqual(503, write("POST", "/candidates/import", {**upload, "png": altered}).status_code)
        self.assertEqual(422, write("POST", "/candidates/import",
                                    {**upload, "png": base64.b64encode(wrong_shape).decode()}).status_code)
        other = self.catalog.lookup("Arjun, the Shifting Flame", fuzzy=False)
        self.assertEqual(503, write("POST", "/candidates/import", {**upload, "oracle": other.oracle_id}).status_code)

        result = write("POST", "/candidates/import", upload)
        self.assertEqual(result.status_code, 201, result.text)
        candidate = result.json()["candidate"]
        selection = {"deck_revision": self.digest, "name": "Reviewed showcase", "candidates": [candidate]}
        self.assertEqual(409, write("POST", "/revisions", selection).status_code)
        reviewed = write("PUT", f"/candidates/{candidate}/review", {
            "deck_revision": self.digest, "approved": True, "image_sha256": sha256(clean_artwork_png(png)).hexdigest(),
            "legibility_confirmed": True, "glyphs_confirmed": True, "rules_symbols": portrait_rules_symbols(printed),
        })
        self.assertEqual(200, reviewed.status_code, reviewed.text)
        created = write("POST", "/revisions", selection)
        self.assertEqual(201, created.status_code, created.text)
        revision = {"deck_revision": self.digest, "revision": created.json()["revision"]}
        self.assertEqual(200, write("PUT", "/selection", revision).status_code)
        self._save(self.owner_id, self.deck, previous=self.id, public=True)
        self.assertEqual(200, write("PUT", "/publication", revision).status_code)
        [published] = anonymous.get(self.public).json()["faces"]
        self.assertEqual((card.oracle_id, 0, "full_card"),
                         (published["oracle"], published["face"], published["card"]["artwork_kind"]))
        self.assertEqual(clean_artwork_png(png), anonymous.get(published["image_url"]).content)

    def test_published_face_has_approved_crop_and_title_without_private_reference(self):
        from hashlib import sha256

        oracle, source = self._candidate("Forest", _png(b"\x11\x88\x44"), approved=True)
        image = self.owner.get(self.private + f"/candidates/{source}/image").json()
        crop = {"x": 75, "y": 40, "zoom": 150}
        response = self._write("POST", "/candidates/adjustment", oracle=oracle, face=0, candidate=source,
                               image_sha256=image["image_sha256"], crop=crop, display_name="Candlewood")
        self.assertEqual(201, response.status_code, response.text)
        draft = response.json()["candidate"]
        self.assertEqual(200, self._write("PUT", f"/candidates/{draft}/review", approved=True,
                                         image_sha256=sha256(base64.b64decode(image["png"])).hexdigest(),
                                         display_name="Candlewood", legibility_confirmed=True).status_code)
        revision = self._revision("Candlewood edition", draft)
        self.assertEqual(200, self._write("PUT", "/selection", revision=revision).status_code)
        self.assertEqual(self._save(self.owner_id, self.deck, previous=self.id, public=True)["id"], self.id)
        self.assertEqual(1, len(self._visible_faces(client=self.visitor)))
        self._publication(revision)
        [result] = self._visible_faces(client=self.visitor)
        self.assertEqual(("Forest", "Candlewood", crop),
                         (result["card"]["name"], result["card"]["display_name"], result["card"]["crop"]))
        self.assertEqual(base64.b64decode(image["png"]), self.visitor.get(result["image_url"]).content)
        preview = self.visitor.get(result["image_url"], headers={"Accept": "image/webp"})
        self.assertEqual("image/webp", preview.headers["content-type"])
        with Image.open(BytesIO(preview.content)) as image:
            self.assertEqual("WEBP", image.format)
        self.assertEqual(404, self.visitor.get(self.private + f"/candidates/{draft}/image").status_code)
        self._publication(None)
        self.assertEqual([], self._visible_faces())
        self.assertEqual(404, self.visitor.get(result["image_url"]).status_code)

    def test_liked_match_artwork_tracks_only_its_exact_public_revision(self):
        from server.deck_artwork_publication import published_match_revision

        oracle, approved = self._candidate("Forest", _png(b"\x00\xff\x00"), approved=True)
        selected = self._revision("Publisher choice", approved)
        self._write("PUT", "/selection", revision=selected).raise_for_status()
        self._save(self.owner_id, self.deck, previous=self.id, public=True)
        self.store.set_public_deck_like(self.visitor_id, self.id, liked=True)
        source = self.store.followed_deck_for_play(self.visitor_id, self.id, liked=True)
        room, _ = self.store.create_room(self.visitor_id, seed=23, player_count=2)
        frozen = DeckDefinition("Table snapshot", source.deck.entries, source.deck.commanders)
        self.store.save_deck(self.visitor_id, room["room_id"], frozen, fingerprint=deck_list_fingerprint(frozen),
                             preflight={}, followed_source=source)
        game = "e" * 32
        with self.store._connection(write=True) as db:
            db.execute("""INSERT INTO games(game_id, room_id, status, record_path, state_revision, created_at, updated_at)
                          VALUES (?, ?, 'active', 'record.json', 1, '2026-12-08', '2026-12-08')""", (game, room["room_id"]))
        self.assertEqual(selected, published_match_revision(self.store, self.catalog, game, "A", oracle, 0))
        self.assertIsNone(published_match_revision(self.store, self.catalog, game, "B", oracle, 0))
        self._publication(None)
        self.assertIsNone(published_match_revision(self.store, self.catalog, game, "A", oracle, 0))
        revised = DeckDefinition("Public successor", self.deck.entries, self.deck.commanders)
        carry = ArtworkCarry.from_decks(self.digest, selected, self.catalog, self.deck, revised)
        next_id = self._save(self.owner_id, revised, previous=self.id, public=True, artwork=carry)["id"]
        self.assertEqual([], self.anonymous.get(self.public.replace(self.id, next_id)).json()["faces"])

    def test_restore_previous_owner_selection_only_to_current_unpainted_successor(self):
        _, candidate = self._candidate("Forest", _png(b"\x00\xff\x00"), approved=True)
        selected = self._revision("Original forest", candidate)
        self._write("PUT", "/selection", revision=selected).raise_for_status()
        updated = DeckDefinition("Saved successor", self.deck.entries, self.deck.commanders)
        next_id = self._save(self.owner_id, updated, previous=self.id, public=True)["id"]
        root = self.private.replace(self.id, next_id)
        route = root + "/recover-previous"
        artwork = self.owner.get(root).json()
        self.assertEqual(selected, artwork["previous_selection"])
        body = {"deck_revision": artwork["deck_revision"], "previous_selection": selected}
        self.assertEqual(403, self.anonymous.post(route, headers=self.headers, json=body).status_code)
        self.assertEqual(404, self.visitor.post(route, headers=self.headers, json=body).status_code)
        self.assertEqual(403, self.owner.post(route, json=body).status_code)
        for field in body:
            stale = {**body, field: "0" * len(body[field])}
            self.assertEqual(409, self.owner.post(route, headers=self.headers, json=stale).status_code)
        result = self.owner.post(route, headers=self.headers, json=body)
        self.assertEqual(200, result.status_code, result.text)
        self.assertEqual(1, result.json()["carried"])
        self.assertNotEqual(selected, result.json()["revision"])
        restored = self.owner.get(root).json()
        self.assertEqual(result.json()["revision"], restored["selected_revision"])
        self.assertNotIn("previous_selection", restored)
        self.assertEqual(409, self.owner.post(route, headers=self.headers, json=body).status_code)
        self.assertEqual(404, self.owner.get(self.private).status_code)
        public = self.anonymous.get(self.public.replace(self.id, next_id)).json()
        self.assertEqual(["Forest"], [face["name"] for face in public["faces"]])

    def test_private_share_artwork_requires_the_same_active_link_and_selection(self):
        import re
        register_deck_share_routes(self.app)
        green = _png(b"\x00\xff\x00")
        _, candidate = self._candidate("Forest", green, approved=True)
        selected = self._revision("Owner label", candidate)
        self._write("PUT", "/selection", revision=selected).raise_for_status()
        token = self.store.update_deck_share(self.owner_id, self.id, active=True)
        path = "/shared-deck/" + token
        page = self.anonymous.get(path)
        self.assertEqual(200, page.status_code)
        self.assertNotIn("Owner label", page.text)
        key, = re.findall(r'src="(\?artwork=[0-9a-f]{32})"', page.text)
        self.assertEqual(clean_artwork_png(green), self.anonymous.get(path + key).content)
        self.assertEqual(404, self.anonymous.get(self.public).status_code)
        self.assertEqual(404, self.anonymous.get("/shared-deck/" + "0"*32 + key).status_code)
        self.store.update_deck_share(self.owner_id, self.id, active=False)
        self.assertEqual(404, self.anonymous.get(path + key).status_code)

    def test_public_decks_share_only_selected_immutable_faces_with_other_accounts(self):
        self._write("PUT", "/theme", theme="Private prompt and references")
        green = _png(b"\x00\xff\x00")
        _, kept = self._candidate("Forest", green, approved=True)
        alternative_oracle, alternative = self._candidate("Arjun, the Shifting Flame", _png(b"\x00\x00\xff"), approved=True)
        draft_oracle, draft = self._candidate("Valakut Awakening", _png(b"\xff\x00\x00"), approved=False)
        selected = self._revision("Private named edition", kept)
        other_revision = self._revision("Not selected", alternative)
        self.assertEqual(self._write("PUT", "/selection", revision=selected).status_code, 200)
        self._publication(selected, status=409)
        self.assertEqual(self.anonymous.get(self.public).status_code, 404)

        self.assertEqual(self._save(self.owner_id, self.deck, previous=self.id, public=True)["id"], self.id)
        self.assertEqual(["Forest"], [row["name"] for row in self._visible_faces()])
        self._publication(other_revision, status=409)
        body = {"deck_revision": self.digest, "revision": selected}
        self.assertEqual(self.owner.put(self.private + "/publication", json=body).status_code, 403)
        self.assertEqual(self.visitor.put(self.private + "/publication", headers=self.headers, json=body).status_code, 404)
        self.assertEqual(self.anonymous.put(self.private + "/publication", headers=self.headers, json=body).status_code, 403)
        self.assertEqual(self._write("PUT", "/publication", **{**body, "deck_revision": "0" * 64}).status_code, 409)
        self.assertEqual(self._publication(selected), {"publication": {"deck_public": True, "shared_revision": selected}})
        [published] = self._visible_faces()
        self.assertEqual(set(published), {"name", "oracle", "face", "image_url"})
        self.assertEqual(published["name"], "Forest")
        self.assertEqual(self._visible_faces(client=self.visitor), [published])
        url = published["image_url"]
        image = self.visitor.get(url)
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image.content, clean_artwork_png(green))
        self.assertEqual(image.headers["content-type"], "image/png")
        self.assertEqual(image.headers["cache-control"], "private, no-store")
        self.assertEqual(image.headers["x-content-type-options"], "nosniff")

        prefix = url.partition("/faces/")[0]
        for path in (f"{prefix}/faces/{alternative_oracle}/0/image", f"{prefix}/faces/{draft_oracle}/0/image",
                     url.replace("/0/image", "/1/image"), url.replace(self.id, "f" * 32)):
            rejected = self.visitor.get(path)
            self.assertEqual(rejected.status_code, 404, rejected.text)
            self.assertEqual(rejected.headers["cache-control"], "private, no-store")
        self.assertEqual(self.visitor.get(self.private + f"/candidates/{draft}/image").status_code, 404)
        self.assertEqual(self.visitor.get(self.private).status_code, 404)
        self._publication(selected)
        self.assertEqual(self._visible_faces(), [published])

        copied = self.store.copy_public_deck(self.visitor_id, self.id)
        copied_id = copied["id"]
        copy_definition = self.store.saved_deck(self.visitor_id, copied_id)
        self._save(self.visitor_id, copy_definition, previous=copied_id, public=True)
        copy_url = self.public.replace(self.id, copied_id)
        self.assertEqual(self.anonymous.get(copy_url).json(), {"faces": []})
        self.assertEqual(self.anonymous.get(url.replace(self.id, copied_id)).status_code, 404)
        self.assertNotIn(b"artwork", self.store.public_deck_export(self.id))

    def test_owner_can_replace_a_single_public_face_at_the_same_deck_url(self):
        old = _png(b"\x00\xff\x00")
        replacement = _png(b"\xef\xff\xff")
        oracle, first = self._candidate("Forest", old, approved=True)
        _, revised = self._candidate("Forest", replacement, approved=True)
        other_oracle, other = self._candidate("Arjun, the Shifting Flame", old, approved=True)
        revision = self._write("POST", "/revisions", name="Initial artwork", candidates=[first, other]).json()["revision"]
        self._write("PUT", "/selection", revision=revision).raise_for_status()
        self._save(self.owner_id, self.deck, previous=self.id, public=True)
        self._publication(revision)
        before = {face["oracle"]: face for face in self._visible_faces()}
        body = {"deck_revision": self.digest, "oracle": oracle, "face": 0, "source": revision, "candidate": revised}
        self.assertEqual(404, self.visitor.put(self.private + "/selection/face", headers=self.headers, json=body).status_code)
        self.assertEqual(409, self._write("PUT", "/selection/face", **{**body, "candidate": other}).status_code)
        changed = self._write("PUT", "/selection/face", **body)
        self.assertEqual(200, changed.status_code, changed.text)
        updated = changed.json()["revision"]
        self.assertNotEqual(revision, updated)
        self.assertEqual(409, self._write("PUT", "/selection/face", **body).status_code)
        after = {face["oracle"]: face for face in self._visible_faces(client=self.visitor)}
        self.assertEqual(set(before), set(after))
        self.assertEqual(404, self.visitor.get(before[oracle]["image_url"]).status_code)
        self.assertEqual(clean_artwork_png(replacement), self.visitor.get(after[oracle]["image_url"]).content)
        self.assertEqual(clean_artwork_png(old), self.visitor.get(after[other_oracle]["image_url"]).content)
        removal = self._write("PUT", "/selection/face", **{**body, "source": updated, "candidate": None})
        self.assertEqual(200, removal.status_code, removal.text)
        self.assertEqual([other_oracle], [face["oracle"] for face in self._visible_faces()])
        self._publication(None)
        self.assertEqual(self._visible_faces(), [])

    def test_revocation_cannot_be_undone_by_reselecting_or_relisting_a_deck(self):
        _, candidate = self._candidate("Forest", _png(b"\x00\xff\x00"), approved=True)
        selected = self._revision("Immutable artwork", candidate)
        self.assertEqual(self._write("PUT", "/selection", revision=selected).status_code, 200)
        self._save(self.owner_id, self.deck, previous=self.id, public=True)
        self._publication(selected)
        [first] = self._visible_faces()

        self.assertEqual(self._write("PUT", "/selection", revision=None).status_code, 200)
        self.assertEqual(self.anonymous.get(first["image_url"]).status_code, 404)
        self.assertEqual(self._write("PUT", "/selection", revision=selected).status_code, 200)
        self.assertEqual(self._visible_faces(), [])
        self._publication(selected)
        [second] = self._visible_faces()
        self.assertNotEqual(second["image_url"], first["image_url"])
        self._publication(None)
        self.assertEqual(self._visible_faces(), [])
        self.assertEqual(self.visitor.get(second["image_url"]).status_code, 404)

        self._publication(selected)
        [third] = self._visible_faces()
        self._save(self.owner_id, self.deck, previous=self.id, public=False)
        self.assertEqual(self.anonymous.get(self.public).status_code, 404)
        self.assertEqual(self.visitor.get(third["image_url"]).status_code, 404)
        self._save(self.owner_id, self.deck, previous=self.id, public=True)
        self.assertEqual(self._visible_faces(), [])
        self.assertEqual(self.visitor.get(third["image_url"]).status_code, 404)

        self._publication(selected)
        [last] = self._visible_faces()
        next_deck = DeckDefinition("New public revision", self.deck.entries, self.deck.commanders)
        carry = ArtworkCarry.from_decks(self.digest, selected, self.catalog, self.deck, next_deck)
        next_id = self._save(self.owner_id, next_deck, previous=self.id, public=True, artwork=carry)["id"]
        self.assertNotEqual(next_id, self.id)
        self.assertEqual(self.visitor.get(last["image_url"]).status_code, 404)
        self.assertEqual(["Forest"], [row["name"] for row in self.anonymous.get(self.public.replace(self.id, next_id)).json()["faces"]])
        next_artwork = self.owner.get(self.private.replace(self.id, next_id)).json()
        self.assertIsNotNone(next_artwork["selected_revision"])
        self.assertEqual(next_artwork["selected_revision"], next_artwork["publication"]["shared_revision"])


class GalleryArtworkReviewTests(unittest.TestCase):
    def test_template_batch_caps_workers_and_retries_one_entry_in_the_active_run(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        store = ServerStore(root / "server.sqlite3")
        artwork = ArtworkStore(root / "artwork.sqlite3")
        manager, key = store.create_guest("Template manager")
        with store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?, ?, ?)", (
                "a" * 32, "Template management", '["artwork.manage_templates", "deck.codex_artwork"]',
            ))
            db.execute("INSERT INTO access_grants (guest_id, role_id) VALUES (?, ?)",
                       (manager["guest_id"], "a" * 32))
        catalog_path = root / "cards.sqlite3"
        build_fixture_database([Path(__file__).parent / "fixtures" / "hand-library-redraw-cards.json"], catalog_path)
        catalog = self.enterContext(CardDatabase(catalog_path))
        forest = catalog.lookup("Forest", fuzzy=False)
        island = catalog.lookup("Island", fuzzy=False)
        reference_paths = {}
        for card, color in ((forest, b"abc"), (island, b"def")):
            path = root / (card.name + ".png")
            path.write_bytes(_png(color, 63, 88))
            reference_paths[card.oracle_id] = path
        finished = _png(b"xyz", 63, 88)
        style = root / "single.webp"
        with Image.new("RGB", (63, 88), (31, 46, 57)) as example:
            example.save(style, format="WEBP", lossless=True)
        style_calls = []
        reached_limit, release, failure = Event(), Event(), Event()
        lock = Lock()
        calls = []
        active = peak = 0

        def fake_editor(*, image, prompt):
            nonlocal active, peak
            with lock:
                calls.append((image, prompt))
                if "Fail this render" in prompt:
                    if sum("Fail this render" in seen for _, seen in calls) == 2:
                        failure.set()
                    raise ValueError("Fixture render failure")
                active += 1
                peak = max(peak, active)
                if active == 3:
                    reached_limit.set()
            try:
                # Provider admission can reorder the first jobs. Do not occupy
                # every slot while one of the two failure probes is still queued.
                if "Bulk fixture" in prompt and failure.is_set() and not release.wait(25):
                    raise TimeoutError("Fixture workers were not released")
                return finished
            finally:
                with lock:
                    active -= 1

        def fake_styled_editor(*, image, style, prompt):
            with Image.open(BytesIO(style)) as exemplar:
                style_calls.append(exemplar.getpixel((0, 0)))
            self.assertIn("gallery example’s card-wide treatment", prompt)
            return fake_editor(image=image, prompt=prompt)

        async def image(oracle, *, face, size, printing):
            self.assertEqual(0, face)
            self.assertEqual("png", size)
            self.assertEqual(ids[oracle], printing.scryfall_id)
            return reference_paths[oracle], "image/png"

        ids = {forest.oracle_id: "d391daaf-7294-4a76-bc1a-c23ef39d2e88",
               island.oracle_id: "aa99a3f3-47a2-4b3d-a9f3-17563d09b77a"}
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, card_db=catalog)
        app.state.images = SimpleNamespace(get=image)
        queue = ArtworkRenderQueue(artwork, workers=100)
        # Simulate low RAM rather than limiting remote work by the CPU count.
        queue.admission.sample = lambda: (3, 40, .5)
        register_artwork_template_management(app, artwork, queue=queue,
                                             edit_portrait=fake_editor, edit_styled_portrait=fake_styled_editor)
        self.enterContext(patch("server.artwork_template_management._STYLE_PREVIEWS", root))
        client = self.enterContext(TestClient(app))
        pool = self.enterContext(ThreadPoolExecutor(max_workers=1))
        self.addCleanup(release.set)
        self.enterContext(patch("server.artwork_template_management.fit_generated_portrait", side_effect=lambda png: png))
        admin = "/api/v1/admin/artwork/templates"
        public = "/api/v1/artwork/templates"
        auth = {"Authorization": "Bearer " + key}

        def job(template, card, brief, version=0):
            return {"template": template, "version": version, "recipe": brief, "source": {
                "oracle": card.oracle_id, "card_name": card.name, "face": 0,
                "printing": {"scryfall_id": ids[card.oracle_id]},
            }}

        def submit(jobs, collection=False, failed_run=None):
            return client.post(admin + "/queue", headers=auth, json={
                "templates": jobs, "collection": collection, "failed_run": failed_run,
            })

        single = job("single", forest, "Single fixture")
        self.assertEqual(202, submit([single]).status_code)
        single_row = client.get(admin, headers=auth).json()["templates"][0]
        public_row = client.get(public).json()["templates"][0]
        self.assertNotIn("draft", public_row)
        self.assertIsNone(public_row["published"])
        self.assertEqual(404, client.get(f'{public}/single/{single_row["draft"]}.png').status_code)
        self.assertEqual("Forest", single_row["draft_source"]["card_name"])
        self.assertEqual(reference_paths[forest.oracle_id].read_bytes(), calls[0][0])
        self.assertIn("Title: Forest", calls[0][1])
        self.assertEqual([(31, 46, 57)], style_calls)

        jobs = [job(f"template-{index}", forest, f"Bulk fixture {index}") for index in range(160)]
        jobs[0]["recipe"] = "Fail this render once"
        jobs[1]["recipe"] = "Fail this render too"
        batch = pool.submit(submit, jobs, True)
        try:
            self.assertTrue(failure.wait(15))
            self.assertTrue(reached_limit.wait(25))
            # Workers may already have admitted the next render while the
            # independent writer is committing the two failures.
            for _ in range(100):
                active_run = client.get(admin, headers=auth).json()["run"]
                if active_run["counts"].get("failed") == 2:
                    break
                release.wait(.05)
            self.assertTrue(active_run["active"])
            self.assertEqual(160, len(active_run["templates"]))
            self.assertEqual(2, active_run["counts"]["failed"])
            alternate = job("template-0", island, "Saved retry recipe")
            saved = client.put(admin + "/template-0", headers=auth, json={
                "version": 0, "name": "Retry fixture", "creative_distance": "restyle",
                "source": alternate["source"], "recipe": alternate["recipe"],
            })
            self.assertEqual(200, saved.status_code, saved.text)
            self.assertEqual(409, submit([jobs[2]], failed_run=active_run["id"]).status_code)
            retry = submit([job("template-0", forest, "Untrusted old brief", version=1),
                            job("template-1", forest, "Retry second failure")], failed_run=active_run["id"])
            self.assertEqual(202, retry.status_code, retry.text)
            self.assertEqual(active_run["id"], retry.json()["run"]["id"])
            self.assertEqual(160, len(retry.json()["run"]["templates"]))
        finally:
            release.set()
        self.assertEqual(202, batch.result(timeout=30).status_code)
        result = client.get(admin, headers=auth).json()
        self.assertEqual({"ready": 160}, result["run"]["counts"])
        self.assertFalse(result["run"]["active"])
        self.assertEqual(3, peak)
        self.assertEqual(163, len(calls))
        self.assertEqual(158, len({prompt for _, prompt in calls if "Bulk fixture" in prompt}))
        alternate_image, alternate_prompt = next((source, prompt) for source, prompt in calls if "Saved retry recipe" in prompt)
        self.assertEqual(reference_paths[island.oracle_id].read_bytes(), alternate_image)
        self.assertIn("Title: Island", alternate_prompt)
        self.assertNotIn("Untrusted old brief", alternate_prompt)
        fields = client.get(f"{admin}/source/{island.oracle_id}/0", headers=auth).json()["card"]
        self.assertEqual(island.presentation_face(0)["oracle_text"], fields["oracle_text"])
        self.assertEqual(island.presentation_face(0)["type_line"], fields["type_line"])

        approvals = [
            {"template": row["template"], "digest": row["draft"], "version": row["version"], "reviewed": True}
            for row in result["templates"] if row["template"] != "single"
        ]
        invalid = [*approvals[:-1], {**approvals[-1], "digest": "f" * 64}]
        self.assertEqual(409, client.post(admin + "/approve", headers=auth, json={"templates": invalid}).status_code)
        self.assertTrue(all(row["published"] is None for row in client.get(public).json()["templates"]))
        approved = client.post(admin + "/approve", headers=auth, json={"templates": approvals})
        self.assertEqual(200, approved.status_code, approved.text)
        rows = client.get(public).json()["templates"]
        self.assertEqual(160, sum(bool(row["published"]) for row in rows))
        self.assertEqual("Island", next(row["published_card"] for row in rows if row["template"] == "template-0"))

        reached_limit.clear()
        release.clear()
        cancelled = pool.submit(submit, [job("template-0", island, "Bulk fixture 0", version=1), *jobs[1:]], True)
        try:
            self.assertTrue(reached_limit.wait(25))
            current = client.get(admin, headers=auth).json()["run"]
            self.assertEqual(409, client.post(admin + "/discard-all", headers=auth, json={"run": None}).status_code)
            stopping = client.post(admin + "/discard-all", headers=auth, json={"run": current["id"]})
            self.assertEqual(200, stopping.status_code, stopping.text)
            self.assertTrue(stopping.json()["run"]["stopping"])
            self.assertTrue(all(row["draft"] is None for row in stopping.json()["templates"]))
            self.assertGreater(stopping.json()["run"]["counts"]["cancelled"], 0)
        finally:
            release.set()
        self.assertEqual(202, cancelled.result(timeout=30).status_code)
        self.assertFalse(client.get(admin, headers=auth).json()["run"]["active"])
        self.assertEqual(rows, client.get(public).json()["templates"])

        # A storage failure after successful generation must retain the image. The
        # next exact retry completes the failed write without a new provider call.
        from server.deck_artwork import ArtworkStorageBusy

        job_to_save = job("recovery", forest, "Checkpoint fixture")
        calls_before = len(calls)
        with patch("server.artwork_template_management._store_draft", side_effect=ArtworkStorageBusy("Busy")):
            submitted = submit([job_to_save], collection=True)
        self.assertEqual(202, submitted.status_code, submitted.text)
        interrupted = client.get(admin, headers=auth).json()["run"]
        self.assertEqual({"interrupted": 1}, interrupted["counts"])
        self.assertEqual(calls_before + 1, len(calls))
        self.assertEqual(202, submit([job_to_save], failed_run=interrupted["id"]).status_code)
        restored = client.get(admin, headers=auth).json()
        self.assertEqual({"ready": 1}, restored["run"]["counts"])
        self.assertEqual(calls_before + 1, len(calls))
        self.assertTrue(next(row for row in restored["templates"] if row["template"] == "recovery")["draft"])
        self.assertEqual(409, submit([job_to_save], failed_run=interrupted["id"]).status_code)

    def test_recipe_catalog_reloads_runtime_json_and_preserves_lettering_level(self):
        from server.artwork_studio_direction import ArtworkDirection
        from server.artwork_template_catalog import artwork_recipe_brief, load_artwork_recipes

        root = Path(self.enterContext(TemporaryDirectory()))
        app = FastAPI()
        register_artwork_template_management(app, ArtworkStore(root / "artwork.sqlite3"))
        client = self.enterContext(TestClient(app))
        url = "/api/v1/artwork/templates/recipe-catalog"
        bundled = client.get(url)
        self.assertEqual(200, bundled.status_code)
        data = bundled.json()
        preset = next(item for item in data["presets"] if item["id"] == "woven-battle-standard")
        preset["name"] = "New tapestry name"
        preset["recipe"]["letteringIntegration"] = 90
        ingredient = next(item for item in data["ingredients"] if item["id"] == preset["recipe"]["choices"]["panel"])
        ingredient["direction"] = "A scalloped rules band shares the weave."
        (root / "artwork-recipe-catalog.json").write_text(json.dumps(data), encoding="utf-8")
        updated = client.get(url, headers={"If-None-Match": bundled.headers["etag"]})
        self.assertEqual(200, updated.status_code)
        self.assertEqual("New tapestry name", next(item["name"] for item in updated.json()["presets"]
                                                   if item["id"] == preset["id"]))
        self.assertEqual(304, client.get(url, headers={"If-None-Match": updated.headers["etag"]}).status_code)
        catalog = load_artwork_recipes(root)
        entry = next(item for item in catalog.presets if item.id == preset["id"])
        ingredients = {(item.group, item.id): item.direction for item in catalog.ingredients}
        brief = artwork_recipe_brief(entry, ingredients, {})
        direction = ArtworkDirection.from_brief(brief)
        self.assertTrue(direction.integrated_lettering)
        self.assertIn("A scalloped rules band shares the weave.", direction.for_pass())
        separated = ArtworkDirection.from_brief(artwork_recipe_brief(entry, ingredients, {"lettering_integration": 0}))
        self.assertFalse(separated.integrated_lettering)
        self.assertIn("separate, calm title and rules fields", separated.for_pass())
        (root / "artwork-recipe-catalog.json").write_text('{"schema_version":1}', encoding="utf-8")
        self.assertEqual(503, client.get(url).status_code)

    def test_public_gallery_keeps_last_approval_while_an_individual_draft_changes(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        store = ServerStore(root / "server.sqlite3")
        artwork = ArtworkStore(root / "artwork.sqlite3")
        manager, manager_key = store.create_guest("Template manager")
        _, guest_key = store.create_guest("Gallery viewer")
        with store._connection(write=True) as db:
            db.execute("INSERT INTO access_roles VALUES (?, ?, ?)", (
                "a" * 32, "Template management", '["artwork.manage_templates"]',
            ))
            db.execute("INSERT INTO access_grants (guest_id, role_id) VALUES (?, ?)",
                       (manager["guest_id"], "a" * 32))
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=store, settings=SimpleNamespace(proxy_showcase_dir=root))
        register_artwork_template_management(app, artwork)
        client = self.enterContext(TestClient(app))
        admin = "/api/v1/admin/artwork/templates"
        public = "/api/v1/artwork/templates"
        template = "optical-spell-diagram"
        path = admin + "/" + template
        auth = {"Authorization": "Bearer " + manager_key}
        viewer = {"Authorization": "Bearer " + guest_key}
        self.assertEqual(403, client.get(admin, headers=viewer).status_code)
        showcase = root / "artwork-templates"
        showcase.mkdir()
        listing = showcase / "recipes.js"
        listing.write_text('window.templateGalleryRecipes = [{"id":"optical-spell-diagram"}];', encoding="utf-8")
        self.assertEqual(403, client.get(admin + "/showcase", headers=viewer).status_code)
        self.assertEqual({"templates": [template]}, client.get(admin + "/showcase", headers=auth).json())
        listing.write_text('window.templateGalleryRecipes = [{"id":"unknown-template"}];', encoding="utf-8")
        self.assertEqual(409, client.get(admin + "/showcase", headers=auth).status_code)
        body = {"version": 0, "name": "Prismatic Ink Wash", "direction": "Blue and amber washes.",
                "creative_distance": "new-scene"}
        saved = client.put(path, headers=auth, json=body)
        self.assertEqual(200, saved.status_code, saved.text)
        self.assertEqual(409, client.put(path, headers=auth, json=body).status_code)
        self.assertEqual("Prismatic Ink Wash", client.get(public).json()["templates"][0]["settings"]["name"])

        def upload(color, version=1):
            png = _png(color, 63, 88)
            response = client.put(path + "/draft", headers=auth, json={
                "version": version, "png": base64.b64encode(png).decode(),
            })
            self.assertEqual(200, response.status_code, response.text)
            return response.json()["draft"], clean_artwork_png(png)

        def approve(digest, reviewed=True, version=1):
            return client.post(path + "/approve", headers=auth, json={
                "version": version, "digest": digest, "reviewed": reviewed,
            })

        first, first_png = upload(b"\x13\x2c\x49")
        first_url = public + "/" + template + "/" + first + ".png"
        self.assertEqual(404, client.get(first_url).status_code)
        self.assertEqual(403, client.get(path + "/draft/" + first, headers=viewer).status_code)
        private = client.get(path + "/draft/" + first, headers=auth)
        self.assertEqual(first_png, base64.b64decode(private.json()["png"]))
        self.assertEqual(422, approve(first, reviewed=False).status_code)
        self.assertEqual(200, approve(first).status_code)
        self.assertEqual(first_png, client.get(first_url).content)

        second, second_png = upload(b"\x5a\x7a\x22")
        second_url = public + "/" + template + "/" + second + ".png"
        self.assertEqual(404, client.get(second_url).status_code)
        self.assertEqual(409, approve(first).status_code)
        self.assertEqual(first, client.get(public).json()["templates"][0]["published"])
        self.assertEqual(200, approve(second).status_code)
        self.assertEqual(second_png, client.get(second_url).content)
        self.assertEqual(second, client.get(public).json()["templates"][0]["published"])
        self.assertEqual(first_png, client.get(first_url).content)

        catalog_path = root / "cards.sqlite3"
        fixture = Path(__file__).parent / "fixtures" / "hand-library-redraw-cards.json"
        build_fixture_database([fixture], catalog_path)
        catalog = self.enterContext(CardDatabase(catalog_path))
        app.state.runtime.card_db = catalog
        image = AsyncMock(return_value=root / "checked.png")
        app.state.images = SimpleNamespace(get=image)
        forest = catalog.lookup("Forest", fuzzy=False)
        island = catalog.lookup("Island", fuzzy=False)
        selected_printing = {"scryfall_id": "d391daaf-7294-4a76-bc1a-c23ef39d2e88"}
        changed = {**body, "version": 1, "source": {
            "oracle": island.oracle_id[:8], "face": 0, "card_name": forest.name, "printing": selected_printing,
        }}
        self.assertEqual(422, client.put(path, headers=auth, json=changed).status_code)
        image.assert_not_awaited()
        changed["source"]["oracle"] = forest.oracle_id[:8]
        response = client.put(path, headers=auth, json=changed)
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual(forest.oracle_id, response.json()["settings"]["source"]["oracle"])
        self.assertEqual(forest.name, response.json()["settings"]["source"]["card_name"])
        image.assert_awaited_once_with(forest.oracle_id, face=0, size="png",
                                       printing=CardPrinting.from_dict(selected_printing))
        still_published = client.get(public).json()["templates"][0]
        self.assertEqual(second, still_published["published"])
        self.assertIsNone(still_published["published_card"])
        third, _ = upload(b"\x9a\x3c\x16", version=2)
        self.assertEqual(200, approve(third, version=2).status_code)
        current = client.get(public).json()["templates"][0]
        self.assertEqual(third, current["published"])
        self.assertEqual(forest.name, current["published_card"])

        discard = path + "/discard"
        old_image = public + "/" + template + "/" + third + ".png"
        self.assertEqual(404, client.get(path + "/draft/" + third + "/thumbnail", headers=auth).status_code)
        png = _png(b"new", 504, 704)
        uploaded = client.put(path + "/draft", headers=auth, json={
            "version": 2, "png": base64.b64encode(png).decode(),
        })
        fresh = uploaded.json()["draft"]
        thumb = path + "/draft/" + fresh + "/thumbnail"
        self.assertEqual(401, client.get(thumb).status_code)
        self.assertEqual(403, client.get(thumb, headers=viewer).status_code)
        response = client.get(thumb, headers=auth)
        self.assertEqual("image/webp", response.headers["content-type"])
        self.assertEqual("private, no-store", response.headers["cache-control"])
        with Image.open(BytesIO(response.content)) as thumbnail:
            self.assertEqual((252, 352), thumbnail.size)
        self.assertEqual(409, client.post(discard, headers=auth, json={"version": 2, "digest": third}).status_code)
        self.assertEqual(403, client.post(discard, headers=viewer, json={"version": 2, "digest": fresh}).status_code)
        dropped = client.post(discard, headers=auth, json={"version": 2, "digest": fresh})
        self.assertEqual(200, dropped.status_code, dropped.text)
        self.assertIsNone(dropped.json()["draft"])
        self.assertEqual(404, client.get(thumb, headers=auth).status_code)
        self.assertEqual(200, client.get(old_image).status_code)
        self.assertEqual(third, client.get(public).json()["templates"][0]["published"])

        fourth, _ = upload(b"abc", version=2)
        recipe_edit = {**body, "version": 2, "digest": fourth, "name": "Layered Indigo",
                       "subject_direction": "Use an interruption in two waves as the visual subject."}
        staged = client.put(path + "/draft/recipe", headers=auth, json=recipe_edit)
        self.assertEqual(200, staged.status_code, staged.text)
        self.assertEqual("Layered Indigo", staged.json()["draft_settings"]["name"])
        public_before = client.get(public).json()["templates"][0]
        self.assertNotIn("draft_settings", public_before)
        self.assertEqual("Prismatic Ink Wash", public_before["settings"]["name"])
        self.assertEqual(third, public_before["published"])
        self.assertEqual(409, approve(fourth, version=2).status_code)
        bulk = client.post(admin + "/approve", headers=auth, json={"templates":[
            {"template": template, "version": 3, "digest": fourth, "reviewed": True},
        ]})
        self.assertEqual(200, bulk.status_code, bulk.text)
        refreshed = bulk.json()["templates"][0]
        self.assertEqual((fourth, third), (refreshed["published"], refreshed["previous_published"]))
        self.assertEqual("Layered Indigo", refreshed["settings"]["name"])
        self.assertNotIn("digest", refreshed["settings"])
        self.assertIsNone(refreshed["draft_settings"])
        self.assertEqual(200, client.get(old_image).status_code)
        self.assertEqual(404, client.get(second_url).status_code)
        self.assertEqual(404, client.get(first_url).status_code)
        fifth, _ = upload(b"def", version=4)
        self.assertEqual(200, client.put(path + "/draft/recipe", headers=auth,
                                        json={**recipe_edit, "version": 4, "digest": fifth, "name": "Abandoned"}).status_code)
        dropped = client.post(admin + "/discard-all", headers=auth, json={"run": None})
        self.assertEqual(200, dropped.status_code, dropped.text)
        self.assertIsNone(dropped.json()["templates"][0]["draft_settings"])
        public_after = client.get(public).json()["templates"][0]
        self.assertEqual((fourth, "Layered Indigo"), (public_after["published"], public_after["settings"]["name"]))
        self.assertEqual(404, client.get(path + "/draft/" + fifth, headers=auth).status_code)
