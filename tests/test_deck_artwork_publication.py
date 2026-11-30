from __future__ import annotations

import base64
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from fastapi import FastAPI
from fastapi.testclient import TestClient

from quorune import CardDatabase, DeckDefinition, deck_list_fingerprint
from quorune.deck import DeckEntry
from scripts.build_test_database import build_fixture_database
from server.deck_artwork import ArtworkCarry, ArtworkDeck
from server.deck_artwork_media import clean_artwork_png
from server.deck_artwork_routes import register_deck_artwork_routes
from server.request_auth import COOKIE_NAME, CSRF_COOKIE_NAME
from server.store import ServerStore


def _png(color: bytes) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00" + color)) + chunk(b"IEND", b""))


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
        self.assertEqual([], self._visible_faces(client=self.visitor))
        self._publication(revision)
        [result] = self._visible_faces(client=self.visitor)
        self.assertEqual(("Forest", "Candlewood", crop),
                         (result["card"]["name"], result["card"]["display_name"], result["card"]["crop"]))
        self.assertEqual(base64.b64decode(image["png"]), self.visitor.get(result["image_url"]).content)
        self.assertEqual(404, self.visitor.get(self.private + f"/candidates/{draft}/image").status_code)
        self._publication(None)
        self.assertEqual([], self._visible_faces())
        self.assertEqual(404, self.visitor.get(result["image_url"]).status_code)

    def test_opt_in_only_shares_the_selected_immutable_faces_with_other_accounts(self):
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
        self.assertEqual(self._visible_faces(), [])
        self._publication(other_revision, status=409)
        body = {"deck_revision": self.digest, "revision": selected}
        self.assertEqual(self.owner.put(self.private + "/publication", json=body).status_code, 403)
        self.assertEqual(self.visitor.put(self.private + "/publication", headers=self.headers, json=body).status_code, 404)
        self.assertEqual(self.anonymous.put(self.private + "/publication", headers=self.headers, json=body).status_code, 403)
        self.assertEqual(self._write("PUT", "/publication", **{**body, "deck_revision": "0" * 64}).status_code, 409)
        self.assertEqual(self._publication(selected), {"publication": {"deck_public": True, "shared_revision": selected}})
        [published] = self._visible_faces()
        self.assertEqual(set(published), {"name", "image_url"})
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
        self.assertEqual(self.anonymous.get(self.public.replace(self.id, next_id)).json(), {"faces": []})
        next_artwork = self.owner.get(self.private.replace(self.id, next_id)).json()
        self.assertIsNotNone(next_artwork["selected_revision"])
        self.assertIsNone(next_artwork["publication"]["shared_revision"])
