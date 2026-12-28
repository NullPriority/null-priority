"""Offline API and storage checks for owner-confirmed missing artwork."""

from functools import partial
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from common import DB_PATH
from artwork_authorization import grant_artwork
from quorune import CardDatabase, DeckDefinition, deck_list_fingerprint
from quorune.carddb import PrintedCardFace
from quorune.deck import DeckEntry
from server.artwork_recipe_library import ArtworkAlreadyCovered, ArtworkRecipeLibrary, MissingArtwork
from server.deck_artwork import ArtworkConflict, ArtworkDeck, ArtworkPresentation, ArtworkStore, recipe_item
from server.deck_artwork_media import portrait_face_digest
from server.deck_artwork_routes import register_deck_artwork_routes
from server.store import ServerStore


def _pixels(color):
    output = BytesIO()
    Image.new("RGB", (1, 1), color).save(output, format="PNG")
    return output.getvalue()


class MissingArtworkTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

    def test_discard_preview_confirm_and_bulk_apply_stay_private(self):
        catalog = self.enterContext(CardDatabase(DB_PATH))
        storage = ServerStore(self.root / "server.sqlite3")
        owner, token = storage.create_guest("Artwork owner")
        peer, foreign = storage.create_guest("Other player")
        grant_artwork(storage, owner["guest_id"])
        names = ("Forest", "Sol Ring", "Counterspell")
        definition = DeckDefinition("Artwork tests", [DeckEntry(name) for name in names], [])
        saved = storage.save_library_deck(owner["guest_id"], definition,
                                          fingerprint=deck_list_fingerprint(definition), previous_id=None)
        key = ArtworkDeck.from_deck(owner["guest_id"], saved["id"], definition)
        base = f"/api/v1/me/decks/{saved['id']}/artwork"
        route = base + "/recipes/queue"
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=storage, card_db=catalog)
        file = self.root / "original.png"
        file.write_bytes(_pixels("green"))
        app.state.images = SimpleNamespace(get=AsyncMock(return_value=(file, "image/png")))
        generated = _pixels("blue")
        provider = SimpleNamespace(generate_full_card=Mock(return_value=generated),
                                   edit_full_card=Mock(return_value=generated))
        self.enterContext(patch("server.artwork_admission.HostSampler.__call__", return_value=(24, 50, .2)))
        self.enterContext(patch("server.deck_artwork_routes.fit_generated_portrait", return_value=generated))
        self.enterContext(patch("server.deck_artwork_routes.portrait_text_matches", return_value=True))
        with patch("server.deck_artwork_routes.windows_portrait_reader", return_value=Mock()):
            art = register_deck_artwork_routes(app, self.root / "art.sqlite3", provider=provider, render_workers=1)
        client = self.enterContext(TestClient(app))
        auth = {"Authorization": f"Bearer {token}"}
        stranger = {"Authorization": f"Bearer {foreign}"}
        faces = [
            {"oracle": catalog.lookup("Forest", fuzzy=False).oracle_id, "face": 0},
            {"oracle": catalog.lookup("Sol Ring", fuzzy=False).oracle_id, "face": 0},
            {"oracle": catalog.lookup("Counterspell", fuzzy=False).oracle_id, "face": 0},
        ]
        plan = {"deck_revision": key.digest, "scope": "all", "selected_recipe": "New blue engraving",
                "faces": faces, "missing_only": True}

        def draft(face):
            oracle = face["oracle"]
            printed = client.get(f"{base}/faces/{oracle}/0", headers=auth).json()["card"]
            digest = portrait_face_digest(oracle, PrintedCardFace.from_view(printed))
            candidate, attempt, *_ = art.begin_generation(
                key, oracle, 0, "", presentation=ArtworkPresentation("full_card", digest, None),
                art_direction="Earlier brass engraving",
            )
            art.finish_generation(key, candidate, attempt, _pixels("red"))
            return {"candidate": candidate, "attempt": attempt}

        existing, discard = draft(faces[0]), draft(faces[1])
        prior = client.put(base + "/selection/ready-drafts", headers=auth, json={
            "deck_revision": key.digest, "source": None, "candidates": [existing], "override_manual_review": True,
        }).json()["revision"]
        self.assertIsNotNone(prior)
        art.remove(key, existing["candidate"])
        remove = client.post(base + "/candidates/discard-drafts", headers=auth, json={
            "deck_revision": key.digest, "candidates": [discard["candidate"]],
        })
        self.assertEqual([discard["candidate"]], remove.json()["discarded"])
        preview = client.post(route, headers=auth, json={**plan, "preview_only": True})
        self.assertEqual(200, preview.status_code, preview.text)
        self.assertEqual(["skipped", "waiting", "waiting"], [f["state"] for f in preview.json()["faces"]])
        self.assertIsNone(client.get(route, headers=auth).json()["run"])
        self.assertEqual(404, client.post(route, headers=stranger, json=plan).status_code)
        self.assertEqual(403, client.post(route, json=plan).status_code)
        for changed in ({"deck_revision": "0" * 64}, {"selected_recipe": None}, {"faces": None}):
            self.assertEqual(409, client.post(route, headers=auth, json={**plan, **changed}).status_code)
        self.assertEqual(422, client.post(route, headers=auth, json={**plan, "missing_only": "true"}).status_code)
        provider.edit_full_card.assert_not_called()
        # A different recipe arrived for the last destination after the owner's preview.
        late = draft(faces[2])
        confirmed = {**plan, "faces": faces[1:]}
        result = client.post(route, headers=auth, json=confirmed)
        self.assertEqual(202, result.status_code, result.text)
        run = client.get(route, headers=auth).json()["run"]
        self.assertEqual({"ready": 1, "skipped": 1}, run["counts"])
        fresh = run["faces"][0]["candidate"]
        self.assertNotEqual(discard["candidate"], fresh)
        self.assertEqual(202, client.post(route, headers=auth, json=confirmed).status_code)
        self.assertEqual({"skipped": 2}, client.get(route, headers=auth).json()["run"]["counts"])
        provider.edit_full_card.assert_called_once()
        provider.generate_full_card.assert_not_called()
        app.state.images.get.assert_awaited_once()
        self.assertEqual(faces[1]["oracle"], app.state.images.get.await_args.args[0])
        confirmed_images = [{"candidate": row["id"], "attempt": row["attempt"],
                             "reviewed_image_sha256": row["image_sha256"]}
                            for row in art.read(key)["candidates"]]
        self.assertEqual({fresh, late["candidate"]}, {row["candidate"] for row in confirmed_images})
        body = {"deck_revision": key.digest, "source": prior, "override_manual_review": True,
                "candidates": confirmed_images}
        apply = base + "/selection/ready-drafts"
        self.assertEqual(404, client.put(apply, headers=stranger, json=body).status_code)
        # Even identical deck lists and face slots must resolve through their own owner.
        grant_artwork(storage, peer["guest_id"])
        other = storage.save_library_deck(peer["guest_id"], definition,
                                          fingerprint=deck_list_fingerprint(definition), previous_id=None)
        other_key = ArtworkDeck.from_deck(peer["guest_id"], other["id"], definition)
        other_base = f"/api/v1/me/decks/{other['id']}/artwork"
        other_preview = client.post(other_base + "/recipes/queue", headers=stranger,
                                    json={**plan, "deck_revision": other_key.digest, "preview_only": True})
        self.assertEqual(200, other_preview.status_code, other_preview.text)
        self.assertEqual(["waiting"] * 3, [row["state"] for row in other_preview.json()["faces"]])
        other_apply = client.put(other_base + "/selection/ready-drafts", headers=stranger,
                                 json={**body, "source": None, "deck_revision": other_key.digest})
        self.assertEqual(409, other_apply.status_code)
        self.assertIsNone(art.read(other_key)["selected_revision"])
        self.assertEqual([], art.read(other_key)["candidates"])
        self.assertFalse(any(row["approved"] for row in art.read(key)["candidates"]))
        stale = [confirmed_images[0], {**confirmed_images[1], "attempt": 2}]
        self.assertEqual(409, client.put(apply, headers=auth, json={**body, "candidates": stale}).status_code)
        self.assertEqual(prior, art.read(key)["selected_revision"])
        self.assertFalse(any(row["approved"] for row in art.read(key)["candidates"]))
        response = client.put(apply, headers=auth, json=body)
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual({fresh, late["candidate"]}, {row["candidate"] for row in response.json()["applied"]})
        self.assertEqual(409, client.put(apply, headers=auth, json=body).status_code)
        current = client.get(base, headers=auth).json()
        self.assertIsNone(current["publication"]["shared_revision"])
        revisions = {row["id"]: row for row in current["revisions"]}
        selected = revisions[current["selected_revision"]]
        self.assertEqual(3, len(selected["faces"]))
        retained = (faces[0]["oracle"], 0)
        self.assertEqual(art.image(key, prior, face=retained).asset,
                         art.image(key, current["selected_revision"], face=retained).asset)
        self.assertEqual({fresh, late["candidate"]}, {c["id"] for c in current["candidates"] if c["approved"]})

    def test_missing_uses_active_default_copy_and_shared_print_coverage(self):
        store = ArtworkStore(self.root / "art.sqlite3")
        library = ArtworkRecipeLibrary(store)
        deck = ArtworkDeck("one", "cards", "a" * 64)
        policy = MissingArtwork({"land": 2, "shared": 1, "spell": 1}, {"shared"})
        one, two = [(recipe_item("land", n), 0) for n in (1, 2)]
        whole = ("land", 0)
        shared = ("shared", 0)
        spell = ("spell", 0)
        presentation = ArtworkPresentation("full_card", "a" * 64, None)

        def begin(oracle, face=0, number=None, target=deck):
            return store.begin_generation(target, oracle, face, "", presentation=presentation,
                                          copy_number=number, art_direction="Earlier recipe")[:2]

        def states(*faces):
            result = library.preview(deck, list(faces), "Another recipe", {}, {"shared"}, missing=policy)
            return [row["state"] for row in result["faces"]]

        # Foreign and old-revision assets have no authority over this workspace.
        for target in (ArtworkDeck("two", "cards", deck.digest), ArtworkDeck("one", "cards", "b" * 64)):
            store.finish_generation(target, *begin("land", target=target), _pixels("red"))
        self.assertEqual(["waiting", "waiting"], states(one, two))
        first = begin("land", number=1)
        self.assertEqual(["skipped", "waiting"], states(one, two))
        with store.connection(write=True) as db:
            db.execute("UPDATE art_generation_progress SET expires_at=0 WHERE candidate=?", (first[0],))
        self.assertEqual(["waiting"], states(one))
        store.finish_generation(deck, *first, None, failure="generation_interrupted")
        new = begin("land", number=1)
        store.finish_generation(deck, *new, _pixels("blue"))
        self.assertEqual(["skipped", "waiting", "waiting"], states(one, two, whole))
        second = begin("land", number=2)
        store.finish_generation(deck, *second, _pixels("green"))
        self.assertEqual(["skipped", "skipped", "skipped"], states(one, two, whole))
        store.remove(deck, new[0])
        store.remove(deck, second[0])
        common = begin("land")
        store.finish_generation(deck, *common, _pixels("red"))
        asset = store.image(deck, common[0]).asset
        store.review(deck, common[0], True, presentation_review=(asset, presentation.face_digest, None))
        self.assertEqual(["skipped", "skipped"], states(one, two))
        store.select_revision(deck, store.create_revision(deck, "Active", [common[0]]))
        store.remove(deck, common[0])
        store.finish_generation(deck, *begin("shared", 1), _pixels("red"))
        store.finish_generation(deck, *begin("spell"), None, failure="lettering_required", draft_png=_pixels("blue"))
        self.assertEqual(["skipped"] * 4, states(one, two, shared, spell))
        self.assertEqual("waiting", library.preview(deck, [whole], "Another recipe", {}, set())["faces"][0]["state"])

    def test_worker_rechecks_coverage_before_reserving_a_paid_render(self):
        store = ArtworkStore(self.root / "art.sqlite3")
        library = ArtworkRecipeLibrary(store)
        deck = ArtworkDeck("one", "cards", "d" * 64)
        policy = MissingArtwork({"land": 1}, set())
        face = ("land", 0)
        run, lease = library.queue(deck, "all", [face], selected_recipe="Ink", missing=policy)
        self.assertIsNotNone(lease)
        with self.assertRaises(ArtworkConflict):
            library.queue(deck, "all", [face], selected_recipe="Ink", missing=policy)
        self.assertEqual(("Ink", *face), library.next_face(deck, run, lease))
        guard = partial(library.require_missing, policy, deck, run, lease, *face)
        rival = ArtworkStore(store.path)
        candidate, attempt, *_ = rival.begin_generation(deck, *face, "", art_direction="Other theme")
        with self.assertRaises(ArtworkAlreadyCovered):
            store.begin_generation(deck, *face, "", art_direction="Ink", queued=True, reservation_check=guard)
        self.assertEqual([candidate], [row["id"] for row in store.read(deck)["candidates"]])
        rival.finish_generation(deck, candidate, attempt, None, failure="generation_interrupted")
        library.stop(deck)
        with self.assertRaises(ArtworkConflict):
            store.begin_generation(deck, *face, "", art_direction="Ink", queued=True, reservation_check=guard)
        self.assertEqual([candidate], [row["id"] for row in store.read(deck)["candidates"]])

    def test_one_explicit_confirmation_for_all_held_images_is_atomic(self):
        from server import artwork_type_policy as typography
        from server.artwork_typography import TypographyProfile

        catalog = self.enterContext(CardDatabase(DB_PATH))
        storage = ServerStore(self.root / "server.sqlite3")
        owner, token = storage.create_guest("Artwork owner")
        _, foreign = storage.create_guest("Other player")
        deck = DeckDefinition("Type review", [DeckEntry("Forest", quantity=74)], [])
        saved = storage.save_library_deck(owner["guest_id"], deck, fingerprint=deck_list_fingerprint(deck),
                                          previous_id=None)
        key = ArtworkDeck.from_deck(owner["guest_id"], saved["id"], deck)
        app = FastAPI()
        app.state.runtime = SimpleNamespace(store=storage, card_db=catalog)
        art = register_deck_artwork_routes(app, self.root / "art.sqlite3")
        client = self.enterContext(TestClient(app))
        auth = {"Authorization": f"Bearer {token}"}
        base = f"/api/v1/me/decks/{saved['id']}/artwork"
        apply = base + "/selection/ready-drafts"
        oracle = catalog.lookup("Forest", fuzzy=False).oracle_id
        card = client.get(f"{base}/faces/{oracle}/0", headers=auth).json()["card"]
        digest = portrait_face_digest(oracle, PrintedCardFace.from_view(card))
        presentation = ArtworkPresentation("full_card", digest, None)

        def draft(number):
            identifier, attempt, *_ = art.begin_generation(
                key, oracle, 0, "", presentation=presentation, copy_number=number, art_direction="Blue engravings",
            )
            art.finish_generation(key, identifier, attempt, _pixels((number, 12, 60)),
                                  typography_check={"mode": "strict", "status": "unverified"})
            return identifier

        expected = {draft(i) for i in range(1, 72)}
        approved = draft(72)
        approved_asset = art.image(key, approved).asset
        art.review(key, approved, True, presentation_review=(approved_asset, digest, None),
                   accept_text_check_warning=True)
        workspace = client.get(base, headers=auth)
        self.assertIn("no-store", workspace.headers["cache-control"])
        rows = workspace.json()["candidates"]
        eligible = [row for row in rows if row.get("image_sha256")]
        self.assertEqual(expected, {row["id"] for row in eligible})
        self.assertTrue(all(row["typography_check"]["status"] == "unverified" for row in eligible))
        self.assertTrue(all(row["text_check_warning"] for row in eligible))
        proofs = [{"candidate": row["id"], "attempt": row["attempt"], "reviewed_image_sha256": row["image_sha256"]}
                  for row in eligible]
        plain = [{"candidate": row["id"], "attempt": row["attempt"]} for row in eligible]
        data = {"deck_revision": key.digest, "source": None, "override_manual_review": True, "candidates": proofs}
        legacy = client.put(apply, headers=auth, json={**data, "candidates": plain})
        self.assertEqual(200, legacy.status_code)
        self.assertEqual(([], 71), (legacy.json()["applied"], legacy.json()["manual_review"]))
        self.assertEqual(404, client.put(apply, headers={"Authorization": f"Bearer {foreign}"}, json=data).status_code)
        self.assertEqual(403, client.put(apply, json=data).status_code)
        refused = client.put(apply, headers=auth, json={**data, "override_manual_review": False})
        self.assertEqual(409, refused.status_code)
        for replacement in (
            plain[-1], proofs[0], {**proofs[-1], "attempt": 2}, {**proofs[-1], "candidate": "0" * 32},
            {**proofs[-1], "reviewed_image_sha256": proofs[0]["reviewed_image_sha256"]},
            {"candidate": approved, "attempt": 1, "reviewed_image_sha256": approved_asset},
        ):
            rejected = client.put(apply, headers=auth, json={**data, "candidates": [*proofs[:-1], replacement]})
            self.assertEqual(409, rejected.status_code, rejected.text)
        typography.save(art, key, TypographyProfile(title_size=80))
        changed = client.get(base, headers=auth).json()["candidates"]
        self.assertEqual(expected, {row["id"] for row in changed if row.get("typography_outdated")})
        self.assertEqual(409, client.put(apply, headers=auth, json=data).status_code)
        self.assertIsNone(art.read(key)["selected_revision"])
        self.assertEqual({approved}, {row["id"] for row in art.read(key)["candidates"] if row["approved"]})
        typography.save(art, key, TypographyProfile())
        success = client.put(apply, headers=auth, json=data)
        self.assertEqual(200, success.status_code, success.text)
        result = success.json()
        self.assertEqual((71, 0), (result["overridden_review"], result["manual_review"]))
        self.assertEqual(expected, {item["candidate"] for item in result["applied"]})
        self.assertEqual(set(range(1, 72)), {item["copy_number"] for item in result["applied"]})
        refreshed = client.get(base, headers=auth).json()
        self.assertIsNone(refreshed["publication"]["shared_revision"])
        self.assertEqual(result["revision"], refreshed["selected_revision"])
        self.assertEqual([71], [len(revision["copy_faces"]) for revision in refreshed["revisions"]])
        self.assertTrue(all(row["approved"] and row["text_check_warning"] for row in refreshed["candidates"]))
        self.assertFalse(any(row.get("image_sha256") for row in refreshed["candidates"]))
        self.assertEqual(409, client.put(apply, headers=auth, json=data).status_code)
        self.assertEqual(409, client.put(apply, headers=auth, json={**data, "source": result["revision"]}).status_code)
