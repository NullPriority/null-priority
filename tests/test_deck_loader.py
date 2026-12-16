from __future__ import annotations

from dataclasses import replace
from http import HTTPStatus
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.request import HTTPHandler, HTTPSHandler, ProxyHandler, build_opener
from urllib.response import addinfourl

from quorune.carddb import CardDatabase, build_card_database
from quorune.deck import (
    DeckDefinition,
    DeckEntry,
    DeckLoader,
    MoxfieldFetchError,
    extract_moxfield_id,
    fetch_moxfield_deck,
    is_moxfield_source,
    parse_deck_text,
    parse_moxfield_json,
)
from quorune.deck_imports import DeckImportError, fetch_public_deck, parse_archidekt, parse_tappedout_csv, public_deck_source
from common import ROOT, keep_all, load_assets, make_session
from scripts.build_test_database import build_fixture_database
from quorune.deck_copy_limits import DECK_COPY_LIMIT_CAPABILITY, DECK_COPY_LIMIT_EVENT
from quorune.record import authoritative_state_hash, replay_record


class _DeckExportBody(BytesIO):
    def __init__(self, data: bytes):
        super().__init__(data)
        self.read_sizes: list[int] = []

    def read(self, size: int = -1) -> bytes:
        self.read_sizes.append(size)
        return super().read(size)

    def read1(self, size: int = -1) -> bytes:
        self.read_sizes.append(size)
        return super().read1(size)


class _DeckExportTransport(HTTPSHandler, HTTPHandler):
    def __init__(self, *responses):
        super().__init__()
        self.requested = Mock(side_effect=responses)

    def http_open(self, request):
        raise AssertionError("The public deck transport must use HTTPS")

    def https_open(self, request):
        status, headers, body = self.requested(request.full_url)
        response = addinfourl(body, headers, request.full_url, status)
        response.msg = HTTPStatus(status).phrase
        return response

    def install(self):
        return patch("quorune.deck.urllib.request.build_opener", side_effect=self.opener)

    def opener(self, redirect_policy):
        # Keep the standard HTTP status/redirect processors and replace only network I/O.
        return build_opener(ProxyHandler({}), redirect_policy, self)


class PublicDeckImportTests(unittest.TestCase):
    def test_archidekt_preserves_board_tags_and_printing(self):
        printing = "00000000-0000-4891-8060-00000000da01"
        payload = {
            "name": "Fixture", "private": False,
            "categories": [{"name": "Ramp", "includedInDeck": True}, {"name": "Possibles", "includedInDeck": False}],
            "cards": [
                {"quantity": 1, "categories": ["Commander"], "modifier": "Foil",
                 "card": {"uid": printing, "collectorNumber": "16", "edition": {"editioncode": "otc"},
                          "oracleCard": {"name": "Test Commander", "lang": "en"}}},
                {"quantity": 99, "categories": ["Ramp"], "card": {"oracleCard": {"name": "Island"}}},
                {"quantity": 1, "categories": ["Possibles"], "card": {"oracleCard": {"name": "Consider"}}},
            ],
        }
        deck = parse_archidekt(payload, source="https://archidekt.com/decks/1234/")
        self.assertEqual(["Test Commander"], deck.commanders)
        self.assertEqual(100, deck.total_cards())
        self.assertEqual(["Ramp"], deck.entries[1].tags)
        self.assertEqual("maybeboard", deck.entries[2].board)
        self.assertEqual((printing, "otc", "16", "en", "foil"), (
            deck.entries[0].printing.scryfall_id, deck.entries[0].printing.set_code,
            deck.entries[0].printing.collector_number, deck.entries[0].printing.language, deck.entries[0].printing.finish,
        ))

    def test_tappedout_csv_preserves_quoted_names_and_rejects_provider_errors(self):
        raw = 'Board,Qty,Name,Set,Collector Number,Foil,Tags\nCommander,1,"Krenko, Tin Street Kingpin",WAR,137,Yes,Ramp|Tokens\nMain,99,Mountain,DMU,272,No,\n'
        deck = parse_tappedout_csv(raw, source="https://tappedout.net/mtg-decks/public-list/", name="Public list")
        self.assertEqual(["Krenko, Tin Street Kingpin"], deck.commanders)
        self.assertEqual(["Ramp", "Tokens"], deck.entries[0].tags)
        self.assertEqual("foil", deck.entries[0].printing.finish)
        self.assertEqual(100, deck.total_cards())
        self.assertIsNone(public_deck_source("https://tappedout.net.attacker.invalid/mtg-decks/public-list/"))
        self.assertIsNone(public_deck_source("https://trusted@archidekt.com/decks/123/"))
        with patch("quorune.deck_imports._download", side_effect=TimeoutError):
            with self.assertRaisesRegex(DeckImportError, "Export a text list"):
                fetch_public_deck("https://tappedout.net/mtg-decks/public-list/", cache_dir=None)

    def test_moxfield_retains_legacy_api_fallback_redirect_and_cache(self):
        deck_id = "fixture-deck-001"
        fallback = f"https://api2.moxfield.com/v2/decks/all/{deck_id}"
        legacy = f"https://api.moxfield.com/v2/decks/all/{deck_id}"
        redirect_body = _DeckExportBody(b"redirect body")
        payload = b'{"name":"Fixture","mainboard":{"forest":{"quantity":1,"card":{"name":"Forest"}}}}'
        transport = _DeckExportTransport(
            (503, {}, _DeckExportBody(b"unavailable")),
            (302, {"Location": legacy}, redirect_body),
            (200, {"Content-Type": "application/json"}, _DeckExportBody(payload)),
        )
        with tempfile.TemporaryDirectory() as directory, transport.install():
            deck = fetch_moxfield_deck(deck_id, cache_dir=directory)
            cached = fetch_moxfield_deck(deck_id, cache_dir=directory)

        self.assertEqual(["Forest"], deck.expanded())
        self.assertEqual(deck.entries, cached.entries)
        self.assertEqual(fallback, deck.metadata["moxfield_endpoint"])
        self.assertEqual(
            [f"https://api2.moxfield.com/v3/decks/all/{deck_id}", fallback, legacy],
            [call.args[0] for call in transport.requested.call_args_list],
        )
        self.assertTrue(redirect_body.closed)
        self.assertEqual([], redirect_body.read_sizes)

    def test_failed_moxfield_refresh_preserves_the_previous_valid_cache(self):
        deck_id = "fixture-deck-001"

        def response(name, content_type):
            payload = {
                "name": name,
                "mainboard": {"forest": {"quantity": 1, "card": {"name": "Forest"}}},
            }
            return 200, {"Content-Type": content_type}, _DeckExportBody(json.dumps(payload).encode("utf-8"))

        def export_response():
            unavailable = [(503, {}, _DeckExportBody(b"unavailable")) for _ in range(3)]
            return _DeckExportTransport(*unavailable, response("Refreshed", "text/plain"))

        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            cache_path = directory / f"moxfield-{deck_id}.json"
            initial = _DeckExportTransport(response("Cached deck", "application/json"))
            with initial.install():
                self.assertEqual("Cached deck", fetch_moxfield_deck(deck_id, cache_dir=directory).name)
            previous_bytes = cache_path.read_bytes()
            staged_paths = []
            replace = Path.replace

            def blocked(staged, destination):
                staged_paths.append(staged)
                self.assertEqual(cache_path, destination)
                self.assertEqual(directory, staged.parent)
                self.assertNotEqual(cache_path, staged)
                self.assertEqual(previous_bytes, cache_path.read_bytes())
                replacement = json.loads(staged.read_bytes())
                self.assertEqual("json", replacement["kind"])
                self.assertEqual("Refreshed", replacement["payload"]["name"])
                raise PermissionError("Fixture atomic publication was blocked")

            failed_refresh = export_response()
            with (
                failed_refresh.install(),
                patch.object(Path, "replace", autospec=True, side_effect=blocked),
                self.assertRaisesRegex(PermissionError, "atomic publication was blocked"),
            ):
                fetch_moxfield_deck(deck_id, cache_dir=directory, force_refresh=True)
            self.assertEqual(4, failed_refresh.requested.call_count)
            self.assertEqual(previous_bytes, cache_path.read_bytes())
            self.assertEqual([cache_path], list(directory.iterdir()))
            with patch("quorune.deck._read_public_deck_export", side_effect=AssertionError("Cache missed")):
                self.assertEqual("Cached deck", fetch_moxfield_deck(deck_id, cache_dir=directory).name)

            def remember(staged, destination):
                staged_paths.append(staged)
                return replace(staged, destination)

            with export_response().install(), patch.object(Path, "replace", autospec=True, side_effect=remember):
                self.assertEqual("Refreshed", fetch_moxfield_deck(deck_id, cache_dir=directory, force_refresh=True).name)
            self.assertEqual(2, len(set(staged_paths)))
            self.assertEqual("Refreshed", json.loads(cache_path.read_bytes())["payload"]["name"])
            self.assertEqual([cache_path], list(directory.iterdir()))

    def test_moxfield_refuses_redirects_outside_its_https_api_hosts(self):
        deck_id = "fixture-deck-001"
        for target in (
            "https://archidekt.com/api/decks/12/",
            f"http://api.moxfield.com/v2/decks/all/{deck_id}",
            f"https://api.moxfield.com:4443/v2/decks/all/{deck_id}",
        ):
            with self.subTest(target=target):
                bodies = [_DeckExportBody(b"redirect body") for _ in range(4)]
                transport = _DeckExportTransport(*[(302, {"Location": target}, body) for body in bodies])
                with transport.install(), self.assertRaisesRegex(MoxfieldFetchError, "redirected outside"):
                    fetch_moxfield_deck(deck_id)
                self.assertEqual(4, transport.requested.call_count)
                self.assertNotIn(target, [call.args[0] for call in transport.requested.call_args_list])
                self.assertTrue(all(body.closed and not body.read_sizes for body in bodies))

    def test_moxfield_caps_export_bytes_before_decoding_and_keeps_fallback(self):
        oversized = _DeckExportBody(b" " * 128 + b"\xff")
        valid_payload = b'{"mainboard":{"forest":{"quantity":1,"card":{"name":"Forest"}}}}'
        valid = _DeckExportBody(valid_payload)
        transport = _DeckExportTransport(
            (200, {"Content-Type": "application/json"}, oversized),
            (200, {"Content-Type": "application/json"}, valid),
        )
        with transport.install(), patch("quorune.deck._MAX_DECK_EXPORT_BYTES", 128):
            self.assertEqual(["Forest"], fetch_moxfield_deck("fixture-deck-001").expanded())
        self.assertEqual([129], oversized.read_sizes)
        self.assertEqual([129, 129 - len(valid_payload)], valid.read_sizes)
        self.assertEqual(2, transport.requested.call_count)

    def test_moxfield_redirect_shares_budget_and_prevents_expired_fallback(self):
        from urllib.error import HTTPError

        clock = Mock(return_value=100.0)
        opener = Mock()
        intermediate = _DeckExportBody(b"inert redirect")
        unavailable = _DeckExportBody(b"inert unavailable")
        target = "https://api.moxfield.com/v2/decks/all/fixture-deck-001"

        def open(request, *, timeout):
            if request.full_url == target:
                clock.return_value = 108.0
                raise HTTPError(target, 503, "Unavailable", {}, unavailable)
            self.assertEqual(1, opener.open.call_count)
            clock.return_value = 107.0
            raise HTTPError(request.full_url, 302, "Found", {"Location": target}, intermediate)

        opener.open.side_effect = open
        with (
            patch("quorune.https_fetch.monotonic", clock),
            patch("quorune.https_fetch.urllib.request.build_opener", return_value=opener),
            self.assertRaisesRegex(MoxfieldFetchError, "exceeded its time budget"),
        ):
            fetch_moxfield_deck("fixture-deck-001", timeout=2)
        self.assertEqual([2, 1], [call.kwargs["timeout"] for call in opener.open.call_args_list])
        self.assertTrue(intermediate.closed and unavailable.closed)
        self.assertEqual([[], []], [intermediate.read_sizes, unavailable.read_sizes])

    def test_archidekt_late_body_and_serialization_keep_existing_cache(self):
        source = "https://archidekt.com/decks/12/"
        row = {"quantity": 1, "categories": ["Main"], "card": {"oracleCard": {"name": "Island"}}}
        original = parse_archidekt({"name": "Prior", "cards": [row]}, source=source)
        raw = json.dumps({"name": "New", "cards": [row]}).encode()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            cache = root / "archidekt-12.json"
            baseline = json.dumps(original.to_dict()).encode()
            for late_phase in ("body", "serialization"):
                with self.subTest(late_phase=late_phase):
                    cache.write_bytes(baseline)
                    clock = Mock(return_value=100.0)
                    opener = Mock()
                    body = _DeckExportBody(raw)
                    body.headers = {}
                    opener.open.return_value = body
                    read = body.read1

                    def read_body(size):
                        chunk = read(size)
                        if late_phase == "body":
                            clock.return_value = 120.0
                        return chunk

                    def serialize(payload):
                        clock.return_value = 120.0
                        return json.dumps(payload)

                    with (
                        patch.object(body, "read1", side_effect=read_body),
                        patch("quorune.deck.stable_json", side_effect=serialize),
                        patch("quorune.https_fetch.monotonic", clock),
                        patch("quorune.https_fetch.urllib.request.build_opener", return_value=opener),
                        self.assertRaises(DeckImportError),
                    ):
                        fetch_public_deck(source, cache_dir=root, force_refresh=True)
                    opener.open.assert_called_once()
                    self.assertTrue(body.closed)
                    self.assertEqual(baseline, cache.read_bytes())
                    self.assertEqual([cache], list(root.iterdir()))
                    self.assertEqual("Prior", fetch_public_deck(source, cache_dir=root).name)

    def test_archidekt_and_tappedout_retain_their_own_redirect_hosts(self):
        cases = (
            (
                "https://archidekt.com/decks/12/",
                "/api/decks/12/?export=1",
                "https://archidekt.com/api/decks/12/?export=1",
                b'{"cards":[{"quantity":1,"categories":["Main"],"card":{"oracleCard":{"name":"Island"}}}]}',
                "Island",
            ),
            (
                "https://tappedout.net/mtg-decks/fixture/",
                "https://www.tappedout.net/mtg-decks/fixture/?fmt=csv",
                "https://www.tappedout.net/mtg-decks/fixture/?fmt=csv",
                b"Board,Qty,Name\nMain,1,Forest\n",
                "Forest",
            ),
        )
        for source, redirect, followed_url, body, card in cases:
            with self.subTest(source=source):
                redirect_body = _DeckExportBody(b"redirect body")
                transport = _DeckExportTransport(
                    (307, {"Location": redirect}, redirect_body),
                    (200, {}, _DeckExportBody(body)),
                )
                with tempfile.TemporaryDirectory() as temporary, transport.install():
                    cache_dir = Path(temporary)
                    deck = fetch_public_deck(source, cache_dir=cache_dir)
                    self.assertEqual([card], deck.expanded())
                    self.assertEqual(deck.to_dict(), fetch_public_deck(source, cache_dir=cache_dir).to_dict())
                    cached, = cache_dir.iterdir()
                    self.assertEqual(deck.to_dict(), json.loads(cached.read_bytes()))
                self.assertEqual(2, transport.requested.call_count)
                self.assertEqual(followed_url, transport.requested.call_args.args[0])
                self.assertTrue(redirect_body.closed)
                self.assertEqual([], redirect_body.read_sizes)

    def test_sibling_import_keeps_policy_error_and_rejects_cross_provider_redirect(self):
        redirect = "https://api2.moxfield.com/v3/decks/all/fixture-deck-001"
        transport = _DeckExportTransport((302, {"Location": redirect}, _DeckExportBody(b"redirect body")))
        with transport.install(), self.assertRaisesRegex(DeckImportError, "redirected outside"):
            fetch_public_deck("https://archidekt.com/decks/12/", cache_dir=None)
        self.assertEqual(1, transport.requested.call_count)

    def test_deck_export_redirect_loop_closes_body_without_another_get(self):
        redirect_body = _DeckExportBody(b"redirect body")
        transport = _DeckExportTransport((302, {"Location": "/api/decks/12/"}, redirect_body))
        with transport.install(), self.assertRaisesRegex(DeckImportError, "redirected too many times"):
            fetch_public_deck("https://archidekt.com/decks/12/", cache_dir=None)
        self.assertEqual(1, transport.requested.call_count)
        self.assertTrue(redirect_body.closed)
        self.assertEqual([], redirect_body.read_sizes)


class CardAliasResolutionTests(unittest.TestCase):
    def test_deck_front_face_alias_prefers_game_card_over_art_series(self):
        front = "Boundary Gate"
        game_name = f"{front} // Boundary Guide"
        art_name = f"{front} // {front}"
        game_id = "00000000-0000-4891-8060-00000000da01"
        art_id = "00000000-0000-4891-8060-00000000da02"
        with tempfile.TemporaryDirectory() as directory:
            db_path = Path(directory) / "cards.sqlite3"
            build_fixture_database(ROOT / "tests/fixtures/deck-alias-collision-cards.json", db_path)

            with CardDatabase(db_path) as db:
                loader = DeckLoader(db)
                deck = DeckDefinition("Front-face alias", [DeckEntry(front.casefold(), 1)], [])
                loader.resolve_names(deck)
                self.assertEqual(game_name, deck.entries[0].name)
                self.assertEqual([], loader.commander_legality_issues(deck))
                self.assertEqual(game_id, db.lookup("Boundary Gate // Boundary Guide", fuzzy=False).oracle_id)
                self.assertEqual(game_id, db.lookup("Boundary Guide", fuzzy=False).oracle_id)
                self.assertEqual([game_id], [card.oracle_id for card in db.search_card_names("Boundary Guide")])
                self.assertEqual(art_id, db.lookup("Boundary Gate // Boundary Gate", fuzzy=False).oracle_id)
                explicit_art = DeckDefinition("Art entry", [DeckEntry(art_name, 1)], [])
                loader.resolve_names(explicit_art)
                issue, = loader.commander_legality_issues(explicit_art)
                self.assertEqual("commander_illegal", issue["code"])

    def test_exact_alias_prefers_deck_identity_before_format_validation(self):
        name = "Boundary Crow"
        split = "Boundary Split // Boundary Other"
        banned = "Boundary Artifact"
        art_uri = "https://cards.example/crow.png"
        rows = [
            (name, "normal", "2020-01-01", {"commander": "legal"}),
            (name, "token", "2024-01-01", {}),
            (name, "front_card", "2023-01-01", {}),
            (name, "planar", "2022-01-01", {}),
            (split, "split", "2020-01-01", {"modern": "restricted"}),
            (split, "split", "2024-01-01", {"commander": "not_legal"}),
            (banned, "normal", "2024-01-01", {"commander": "banned"}),
            (banned, "normal", "2022-01-01", {"commander": "legal"}),
            (banned, "emblem", "2025-01-01", {}),
            ("Boundary Tie", "normal", "2024-01-01", {}),
            ("Boundary Tie", "normal", "2024-01-01", {}),
        ]
        oracle_ids = [f"00000000-0000-4891-8060-{index:012d}" for index in range(len(rows))]
        cards = [
            {"oracle_id": oracle_id, "name": name, "layout": layout,
             "released_at": released_at, "legalities": legalities}
            for oracle_id, (name, layout, released_at, legalities) in zip(oracle_ids, rows, strict=True)
        ]
        cards[1]["image_uris"] = {"normal": art_uri}

        with tempfile.TemporaryDirectory() as directory:
            cards_path = Path(directory) / "aliases.jsonl"
            cards_path.write_text("".join(json.dumps(card) + "\n" for card in cards), encoding="utf-8")
            rulings_path = Path(directory) / "rulings.jsonl"
            rulings_path.write_text("", encoding="utf-8")
            db_path = Path(directory) / "cards.sqlite3"
            build_card_database(cards_path, rulings_path, db_path)
            db = CardDatabase(db_path)
            with db:
                for submitted, expected in (
                    (name.casefold(), oracle_ids[0]),
                    (split, oracle_ids[4]),
                    ("Boundary Other", oracle_ids[4]),
                    (banned, oracle_ids[6]),
                    ("Boundary Tie", oracle_ids[9]),
                ):
                    with self.subTest(submitted=submitted):
                        self.assertEqual(expected, db.lookup(submitted, fuzzy=False).oracle_id)

                loader = DeckLoader(db)
                deck = DeckDefinition("Identity test", [DeckEntry(name), DeckEntry(banned)], [])
                loader.resolve_names(deck)
                issue, = loader.commander_legality_issues(deck)
                self.assertEqual(("commander_illegal", "banned"), (issue["code"], issue["legality"]))
                self.assertEqual(oracle_ids[1], db.lookup(name, prefer_deck_cards=False).oracle_id)
                self.assertEqual(oracle_ids[2], db.lookup(name, nameable_only=True).oracle_id)
                self.assertEqual("token", db.by_oracle_id(oracle_ids[1]).layout)
                self.assertEqual(oracle_ids[1], db.default_token_image(name, "normal")["oracle_id"])
                self.assertEqual(art_uri, db.image_uris(oracle_ids[1])[0]["normal"])


class DeckLoaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.loader = DeckLoader(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_review_and_setup_agree_on_physical_commander_designations(self):
        from quorune.commander_pairing import validated_commander_counts

        leader = "Azami, Lady of Scrolls"
        other = "Talrand, Sky Summoner"
        invalid = (
            ([DeckEntry("Island", 100)], "Every designated commander"),
            ([DeckEntry("Island", 100), DeckEntry(leader, board="sideboard")],
             "Every designated commander"),
            ([DeckEntry("Island", 98), DeckEntry(leader), DeckEntry(other, board="commander")],
             "Commander-board entries"),
        )
        for entries, expected in invalid:
            with self.subTest(entries=entries):
                deck = DeckDefinition("Physical mismatch", entries, [leader])
                with self.assertRaisesRegex(ValueError, expected) as caught:
                    validated_commander_counts(self.db, None, deck, strict_profile="commander_review")
                self.assertIn(str(caught.exception), self.loader.validate_commander_deck(deck))

        for quantity in (0, -1, True, 1.5, "1"):
            with self.subTest(quantity=quantity):
                deck = DeckDefinition("Malformed quantity", [DeckEntry(leader, quantity, "commander"),
                                                              DeckEntry("Island", 99)], [leader])
                with self.assertRaisesRegex(ValueError, "positive integer") as caught:
                    validated_commander_counts(self.db, None, deck, strict_profile="commander_review")
                self.assertIn(str(caught.exception), self.loader.validate_commander_deck(deck))

        for board, names in (("commander", []), ("commander", [leader]), ("mainboard", [leader])):
            with self.subTest(board=board, names=names):
                deck = DeckDefinition("Physical match", [DeckEntry(leader, board=board),
                                                          DeckEntry("Island", 99)], names)
                original = deck.to_dict()
                self.assertEqual([], self.loader.validate_commander_deck(deck))
                self.assertEqual({leader: 1}, validated_commander_counts(
                    self.db, None, deck, strict_profile="commander_review"))
                self.assertEqual(original, deck.to_dict())
                wrong_color = replace(deck, entries=[deck.entries[0], DeckEntry("Mountain", 99)])
                self.assertTrue(any(issue.startswith("Color identity warning: Mountain")
                                    for issue in self.loader.validate_commander_deck(wrong_color)))

    def test_bundled_decks_are_complete_commander_lists(self):
        self.assertEqual(100, self.mishra.total_cards())
        self.assertEqual(100, self.zimone.total_cards())
        self.assertEqual(["Mishra, Eminent One"], self.mishra.commanders)
        self.assertEqual(["Zimone and Dina"], self.zimone.commanders)

    def test_parse_nested_moxfield_v3_shape(self):
        payload = {
            "name": "Example",
            "boards": {
                "commanders": {
                    "cards": {
                        "Mishra, Eminent One": {
                            "quantity": 1,
                            "card": {"name": "Mishra, Eminent One"},
                        }
                    }
                },
                "mainboard": {
                    "cards": {
                        "Sol Ring": {
                            "quantity": 1,
                            "card": {"name": "Sol Ring"},
                            "tags": ["Mana-Fast"],
                        },
                        "Island": {
                            "quantity": 3,
                            "card": {"name": "Island"},
                        },
                    }
                },
            },
        }
        deck = parse_moxfield_json(payload, source="https://www.moxfield.com/decks/example")
        self.assertEqual(["Mishra, Eminent One"], deck.commanders)
        by_name = {entry.name: entry for entry in deck.entries}
        self.assertEqual(3, by_name["Island"].quantity)
        self.assertEqual(["Mana-Fast"], by_name["Sol Ring"].tags)

    def test_plain_text_tags_do_not_change_card_name(self):
        deck = parse_deck_text(
            "Commander:\n1 Zimone and Dina\nMainboard:\n1 Sol Ring #Mana-Fast\n1 Forest #Land-Mana\n"
        )
        names = {entry.name for entry in deck.entries}
        self.assertIn("Sol Ring", names)
        self.assertNotIn("Sol Ring #Mana-Fast", names)

    def test_tokens_section_keeps_unknown_reference_without_counting_it_in_the_deck(self):
        deck = parse_deck_text("Mainboard:\n1 Island\nTokens:\n2 Construct Token Reference (TDOM) 1")
        self.loader.resolve_names(deck)
        self.assertEqual(1, deck.total_cards())
        self.assertEqual(["Island"], deck.expanded())
        token = deck.entries[1]
        self.assertEqual(("tokens", "Construct Token Reference", 2), (token.board, token.name, token.quantity))
        self.assertEqual("1", token.printing.collector_number)

    def test_moxfield_board_retains_same_name_printings_and_finish(self):
        # The v3 board/card fields are from a live public Moxfield import.
        # A second real Scryfall printing exercises the same-name copy split.
        first = "5205f782-e6af-4152-a15f-080935017e4b"
        second = "0863a079-1cc2-4388-85bb-a24eae251e99"
        payload = {"boards": {"mainboard": {"cards": {
            "kOzVw": {"quantity": 4, "finish": "nonFoil", "card": {
                "id": "kOzVw", "name": "Swamp", "scryfall_id": first,
                "set": "brc", "cn": "33", "lang": "en",
            }},
            "second-print": {"quantity": 3, "finish": "foil", "card": {
                "id": "second-print", "name": "Swamp", "scryfall_id": second,
                "set": "m21", "cn": "268", "lang": "en",
            }},
        }}}}
        deck = parse_moxfield_json(payload)
        self.assertEqual(7, deck.total_cards())
        self.assertEqual(["Swamp"] * 7, deck.expanded())
        self.assertEqual([first, second], [entry.printing.scryfall_id for entry in deck.entries])
        self.assertEqual(["nonFoil", "foil"], [entry.printing.finish for entry in deck.entries])
        projected = deck.to_dict()
        self.assertEqual(projected, type(deck).from_dict(projected).to_dict())
        self.assertEqual("33", projected["entries"][0]["printing"]["collector_number"])

    def test_plain_text_set_and_collector_number_are_retained(self):
        deck = parse_deck_text("4 Swamp (BRC) 33\n3 Swamp (M21) 268 *F*")
        first, second = deck.entries
        self.assertEqual(("brc", "33"), (first.printing.set_code, first.printing.collector_number))
        self.assertEqual(("m21", "268", "foil"), (
            second.printing.set_code, second.printing.collector_number, second.printing.finish,
        ))

    def test_moxfield_commander_markers_foil_and_tags_round_trip(self):
        text = (
            "Commander:\n1 Thrasios, Triton Hero (C16) 46 *F* *CMDR*\n"
            "1 Tymna the Weaver (C16) 48 *CMDR* *F*\n\n"
            "Mainboard:\n1 Wandering Archaic // Explore the Vastlands (STX) 6 #Engine-Converter #!Test\n"
            "97 Swamp (M21) 268 *F* #Land-Mana"
        )
        deck = parse_deck_text(text)
        self.assertEqual(["Thrasios, Triton Hero", "Tymna the Weaver"], deck.commanders)
        self.assertEqual(["commander", "commander", "mainboard", "mainboard"], [row.board for row in deck.entries])
        self.assertEqual(["foil", "foil", None, "foil"], [row.printing.finish for row in deck.entries])
        self.assertEqual(["46", "48", "6", "268"], [row.printing.collector_number for row in deck.entries])
        self.assertEqual("Wandering Archaic // Explore the Vastlands", deck.entries[2].name)
        self.assertEqual(["#Engine-Converter", "#!Test"], deck.entries[2].tags)
        self.assertEqual(["#Land-Mana"], deck.entries[3].tags)
        self.assertFalse(deck.entries[0].tags or deck.entries[1].tags)
        marked = parse_deck_text("1 Thrasios, Triton Hero (C16) 46 *CMDR* *F*\n99 Swamp")
        self.assertEqual(["Thrasios, Triton Hero"], marked.commanders)

    def test_moxfield_source_parsing_is_host_and_path_aware(self):
        public_id = "g5vtVfRuS0W5KxZuYqZHGQ"
        self.assertEqual(
            public_id,
            extract_moxfield_id(
                f"https://moxfield.com/decks/{public_id}?utm_source=test"
            ),
        )
        self.assertEqual(
            public_id,
            extract_moxfield_id(f"www.moxfield.com/decks/{public_id}/primer"),
        )
        self.assertTrue(is_moxfield_source(public_id))
        self.assertFalse(
            is_moxfield_source(f"https://example.invalid/moxfield.com/decks/{public_id}")
        )
        with self.assertRaises(ValueError):
            extract_moxfield_id(f"https://moxfield.com/users/{public_id}")

    def test_declared_non_commander_format_is_rejected(self):
        deck = DeckDefinition(
            name="Not Commander",
            entries=[DeckEntry("Island", 99), DeckEntry("Zimone and Dina", 1, "commander")],
            commanders=["Zimone and Dina"],
            metadata={"format": "modern"},
        )
        issues = self.loader.validate_commander_deck(deck, check_color_identity=False)
        self.assertIn("expected 'commander'", issues[0])

    def test_recommended_additions_and_submitted_lists_agree_on_deck_constraints(self):
        from collections import Counter
        from server.codex_deck_review import ReviewAddition, _add_rows

        red = "Krenko, Tin Street Kingpin"
        blue = "Azami, Lady of Scrolls"
        for commander, land, card, existing, adding, allowed in (
            (red, "Mountain", "Seven Dwarves", 5, 2, True),
            (red, "Mountain", "Seven Dwarves", 6, 2, False),
            (blue, "Island", "Persistent Petitioners", 8, 2, True),
            (blue, "Island", "Mountain", 0, 1, False),
            (red, "Mountain", "Mountain", 1, 2, True),
            (red, "Mountain", "Seven Dwarves", 0, 1, True),
            (blue, "Island", "Seven Dwarves", 0, 1, False),
        ):
            with self.subTest(commander=commander, card=card, existing=existing, adding=adding):
                package = Mock(adds=[ReviewAddition(name=card, quantity=1) for _ in range(adding)])
                counts = Counter({card: existing})
                if allowed:
                    added, _ = _add_rows(package, self.loader, [commander], counts)
                    self.assertEqual([(card, adding)], [(row.name, row.quantity) for row in added])
                else:
                    with self.assertRaisesRegex(ValueError, "permitted copy count|color identity"):
                        _add_rows(package, self.loader, [commander], counts)
                self.assertEqual({card: existing}, dict(counts))
                deck = DeckDefinition("Same constraints", [
                    DeckEntry(commander, board="commander"), DeckEntry(card, existing + adding),
                    DeckEntry(land, 99 - existing - adding),
                ], [commander])
                issues = self.loader.validate_commander_deck(deck)
                self.assertEqual(allowed, not issues, issues)

    def test_printed_copy_limits_apply_to_resolved_names_and_preserve_other_checks(self):
        cases = (
            ("Persistent Petitioners", 2, "Island", "Azami, Lady of Scrolls", None),
            ("Seven Dwarves", 7, "Mountain", "Krenko, Tin Street Kingpin", None),
            ("Seven Dwarves", 8, "Mountain", "Krenko, Tin Street Kingpin", 7),
            ("Nazgûl", 9, "Swamp", "Drana, Kalastria Bloodchief", None),
            ("Nazgûl", 10, "Swamp", "Drana, Kalastria Bloodchief", 9),
        )
        for name, count, land, commander, rejected_limit in cases:
            with self.subTest(card=name, copies=count):
                deck = DeckDefinition("Printed copy limit", [DeckEntry(commander, 1, "commander"),
                    DeckEntry(name, count - 1), DeckEntry(name.casefold(), 1), DeckEntry(land, 99 - count)], [commander])
                expected = [] if rejected_limit is None else [f"Deck has {count} copies of {name}. Its printed limit is {rejected_limit}."]
                self.assertEqual(expected, self.loader.validate_commander_deck(deck))

        invalid = DeckDefinition("Independent restrictions", [DeckEntry("Azami, Lady of Scrolls", 1, "commander"),
            DeckEntry("Rat Colony", 2), DeckEntry("Sol Ring", 2), DeckEntry("Island", 95)], ["Azami, Lady of Scrolls"])
        issues = self.loader.validate_commander_deck(invalid)
        self.assertIn("Singleton warning: 2 copies of Sol Ring", issues)
        self.assertTrue(any(issue.startswith("Color identity warning: Rat Colony") for issue in issues))

    def test_printed_copy_limit_originals_have_trusted_pregame_bindings(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
        from quorune.compiler.deck_copy_limits import compiled_deck_copy_limit
        from quorune.oracle_ir import compile_oracle_card, register_generated_programs
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry

        expected = {"Nazgûl": 9, "Persistent Petitioners": None, "Rat Colony": None,
            "Relentless Rats": None, "Seven Dwarves": 7, "Tempest Hawk": None}
        registry = load_default_capability_registry()
        options = dict(capability_registry=registry, capability_profile="commander_review")
        semantics = SemanticRegistry()
        cards = tuple(self.db.lookup(name) for name in expected)
        register_generated_programs(self.db, semantics, cards, **options, promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True, promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
        for card in cards:
            with self.subTest(card=card.name):
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                declaration, = (node for face in ir.faces for node in face.nodes if node.event == DECK_COPY_LIMIT_EVENT)
                self.assertEqual("deck", declaration.active_zone)
                self.assertEqual((), declaration.effects)
                self.assertTrue(card.oracle_text.splitlines()[declaration.span.line - 1].startswith("A deck can have "))
                self.assertEqual(expected[card.name], compiled_deck_copy_limit(card).maximum)
                program = compile_best_available_card_program(self.db, card, semantic_registry=semantics, **options)
                binding = bind_card_program_runtime(program, capability_registry=registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
                setup, = semantics.programs_for_oracle(card.oracle_id, active_zone="deck", event=DECK_COPY_LIMIT_EVENT)
                self.assertEqual([DECK_COPY_LIMIT_CAPABILITY], setup.capability_dependencies)
                changed = replace(setup, capability_dependencies=[], capability_closure=None)
                rejected = bind_semantic_program_runtime(changed, capability_registry=registry, profile="commander_review")
                self.assertIn("capability:undeclared_runtime_dependency:" + DECK_COPY_LIMIT_CAPABILITY, rejected["blockers"])

    def test_printed_copy_limit_rejects_foreign_names_open_clauses_and_duplicates(self):
        from quorune.compiler.deck_copy_limits import compiled_deck_copy_limit
        from quorune.deck_copy_limits import DeckCopyLimitSpec

        original = self.db.lookup("Seven Dwarves")
        for text in (
            "A deck can have up to seven cards named Other Dwarves.",
            "A deck can have up to 0 cards named Seven Dwarves.",
            "A deck can have any number of cards named Seven Dwarves while you control a Dwarf.",
            "A deck can have up to seven cards named Seven Dwarves.\nA deck can have any number of cards named Seven Dwarves.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(compiled_deck_copy_limit(replace(original, oracle_text=text)))
        for malformed in ({"card_name": "Seven Dwarves", "maximum": True},
                {"card_name": "Seven Dwarves", "maximum": 7, "extra": True}):
            with self.assertRaises(ValueError):
                DeckCopyLimitSpec.from_dict(malformed)

    def test_printed_copy_limit_compiler_omission_restores_singleton_conflict(self):
        commander = "Azami, Lady of Scrolls"
        deck = DeckDefinition("Copy limit mutation", [DeckEntry(commander, 1, "commander"),
            DeckEntry("Persistent Petitioners", 2), DeckEntry("Island", 97)], [commander])
        self.assertEqual([], self.loader.validate_commander_deck(deck))
        with patch("quorune.compiler.deck_copy_limits.printed_deck_copy_limit_node", return_value=None):
            self.assertEqual(["Singleton warning: 2 copies of Persistent Petitioners"], self.loader.validate_commander_deck(deck))

    def test_valid_printed_copy_limit_deck_starts_and_replays_with_both_copies(self):
        commander = "Azami, Lady of Scrolls"
        name = "Persistent Petitioners"
        deck = DeckDefinition("Valid duplicate deck", [DeckEntry(commander, 1, "commander"),
            DeckEntry(name, 2), DeckEntry("Island", 97)], [commander])
        self.assertEqual([], self.loader.validate_commander_deck(deck))
        session = make_session(self.db, deck, self.mishra, players=2, seed=903_505)
        record = self.db.lookup(name)
        copies = [card for card in session.state.cards.values() if card.owner == "A" and card.oracle_id == record.oracle_id]
        self.assertEqual(2, len(copies))
        declaration, = session.engine.semantics.programs_for_oracle(record.oracle_id,
            active_zone="deck", event=DECK_COPY_LIMIT_EVENT)
        self.assertEqual("trusted", declaration.trust_level)
        keep_all(session)
        expected = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / "printed-copy-limit"
            session.save(directory)
            replay = replay_record(directory, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertGreater(replay["commands"], 0)
        self.assertEqual(expected, replay["final_state_hash"])


if __name__ == "__main__":
    unittest.main()
