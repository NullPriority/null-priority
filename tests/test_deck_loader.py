from __future__ import annotations

from collections import Counter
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
from quorune.designated_construction import DesignatedConstructionSpec
from quorune.deck import (
    CommanderDeckConstraints,
    DeckDefinition,
    DeckEntry,
    DeckLoader,
    DeckParseError,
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
from quorune.record import authoritative_state_hash
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay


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
    def test_goldfish_preserves_commander_and_cards_missing_from_paper_export(self):
        url = "https://www.mtggoldfish.com/deck/7601404#paper"
        html = """<textarea class="copy-paste-box">About
Name Jin Sakai &amp; My Hopes
Commander
1 Jin Sakai, Ghost of Tsushima
Deck
98 Island
1 Strip Mine
Sideboard
1 Forest
</textarea>"""
        printing = "98 Island (dom) 254\n1 Jin Sakai, Ghost of Tsushima (sld) 2226\n1 Forest (dom) 266"
        transport = _DeckExportTransport((200, {}, _DeckExportBody(html.encode())),
                                         (200, {}, _DeckExportBody(printing.encode())))
        with tempfile.TemporaryDirectory() as temporary, transport.install():
            deck = fetch_public_deck(url, cache_dir=Path(temporary))
            self.assertEqual("Jin Sakai & My Hopes", deck.name)
            self.assertEqual(["Jin Sakai, Ghost of Tsushima"], deck.commanders)
            self.assertEqual(["commander", "mainboard", "mainboard", "sideboard"], [e.board for e in deck.entries])
            self.assertEqual("2226", deck.entries[0].printing.collector_number)
            self.assertEqual("Strip Mine", deck.entries[2].name)
            self.assertIsNone(deck.entries[2].printing)
            self.assertEqual(deck.to_dict(), fetch_public_deck(
                "https://mtggoldfish.com/deck/download/7601404?type=paper", cache_dir=Path(temporary)).to_dict())
        self.assertEqual(["https://www.mtggoldfish.com/deck/arena_download/7601404",
                          "https://www.mtggoldfish.com/deck/download/7601404?output=moxfield&type=paper"],
                         [call.args[0] for call in transport.requested.call_args_list])

    def test_top8_partner_boards_and_stable_source(self):
        url = "https://www.mtgtop8.com/event?e=85243&d=900346&f=cEDH"
        page = """<title>Partners @ mtgtop8.com</title>
        <div class=O14>COMMANDER</div>
        <div class="deck_line hover_tr">1 <span class=L14>Akiri, Line-Slinger</span></div>
        <div class=deck_line>1 <span class=L14>Thrasios, Triton Hero</span></div>
        <div class=O14>98 LANDS</div><div class=deck_line>98 <span class=L14>Island</span></div>
        <div class=O14>SIDEBOARD</div><div class=deck_line>1 <span class=L14>Sol Ring</span></div>"""
        with patch("quorune.deck_imports._download", return_value=page) as read:
            deck = fetch_public_deck(url, cache_dir=None)
        self.assertEqual(["Akiri, Line-Slinger", "Thrasios, Triton Hero"], deck.commanders)
        self.assertEqual("sideboard", deck.entries[-1].board)
        self.assertEqual("https://www.mtgtop8.com/event?d=900346", read.call_args.args[1])
        with patch("quorune.deck_imports._download", side_effect=[TimeoutError(), page]) as retry:
            alternate = fetch_public_deck(url, cache_dir=None)
        self.assertEqual(deck.to_dict(), alternate.to_dict())
        self.assertEqual("https://mtgtop8.com/event?d=900346", retry.call_args.args[1])
        self.assertIs(retry.call_args_list[0].args[3], retry.call_args_list[1].args[3])
        self.assertEqual(public_deck_source(url), public_deck_source("https://mtgtop8.com/mtgo?d=900346"))

    def test_mtg_wtf_ignores_display_copy_and_mana_labels(self):
        page = """<title>Sliver Swarm - Commander Masters - mtg.wtf</title>
        <h6>Commander (1)</h6><div class="card_entry">1 <span><a href="/card/cmm/707/Sliver">
        Sliver Gravemother<span class="manacost"><span>{W}</span></span></a></span></div>
        <h6>Artifact (1)</h6><div class="card_entry">1 <a href="/card/trc/484/Orb">Orb (Alhammarret&#39;s Archive)</a></div>
        <h6>Display Commander (1)</h6><div class="card_entry">1 <a href="/card/cmm/1/Copy">Copy</a></div>"""
        with patch("quorune.deck_imports._download", return_value=page):
            deck = fetch_public_deck("https://mtg.wtf/deck/cmm/sliver-swarm", cache_dir=None)
        self.assertEqual(["Sliver Gravemother"], deck.commanders)
        self.assertEqual("707", deck.entries[0].printing.collector_number)
        self.assertEqual(["Sliver Gravemother", "Alhammarret's Archive"], [entry.name for entry in deck.entries])

    def test_new_public_imports_reject_unrelated_pages_and_bad_sources(self):
        for bad in ("https://mtggoldfish.com.invalid/deck/7601404", "https://mtgtop8.com/event?e=1",
                    "https://mtgtop8.com/event?d=2&d=1", "https://mtg.wtf/deck/cmm/../outside",
                    "https://www.mtggoldfish.com:443/deck/1", "https://user@mtg.wtf/deck/cmm/test"):
            self.assertIsNone(public_deck_source(bad))
        with patch("quorune.deck_imports._download", return_value="<title>Sign in</title>"):
            for link in ("https://mtggoldfish.com/deck/12", "https://mtgtop8.com/event?d=12",
                         "https://mtg.wtf/deck/cmm/test"):
                with self.assertRaises(DeckImportError):
                    fetch_public_deck(link, cache_dir=None)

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

    def test_manabox_csv_keeps_printings_without_inventing_boards(self):
        first = "b22e2367-c416-4f42-89d4-4259d8fb509f"
        second = "0863a079-1cc2-4388-85bb-a24eae251e99"
        raw = (
            '\ufeff"Name",Set code,Set name,Collector number,Foil,Rarity,Quantity,'
            'ManaBox ID,Scryfall ID,Purchase price,Misprint,Altered,Condition,Language,Purchase price currency\r\n'
            f'"Talrand, Sky Summoner",M13,"Magic, 2013",72,normal,rare,1,123,{first},9,false,false,mint,ja,USD\r\n'
            f'Island,M21,Core,265★,etched,common,2,456,{second},,false,false,good,en,\r\n'
            'Island,M21,Core,266a,foil,common,3,789,,,false,false,good,de,\r\n'
        )
        deck = parse_deck_text(raw, name="CSV preview", source="browser-editor")
        self.assertEqual([], deck.commanders)
        self.assertEqual("browser-editor", deck.source)
        self.assertEqual([
            ("Talrand, Sky Summoner", "mainboard", 1, first, "m13", "72", "nonfoil", "ja"),
            ("Island", "mainboard", 2, second, "m21", "265★", "etched", "en"),
            ("Island", "mainboard", 3, None, "m21", "266a", "foil", "de"),
        ], [(e.name, e.board, e.quantity, e.printing.scryfall_id, e.printing.set_code,
             e.printing.collector_number, e.printing.finish, e.printing.language) for e in deck.entries])
        self.assertEqual(deck.to_dict(), DeckDefinition.from_dict(deck.to_dict()).to_dict())
        self.assertFalse(any(e.tags for e in deck.entries))
        declared = parse_deck_text(raw, commander="Talrand, Sky Summoner")
        self.assertEqual(["Talrand, Sky Summoner"], declared.commanders)
        self.assertEqual(["commander", "mainboard", "mainboard"], [e.board for e in declared.entries])
        self.assertEqual(first, declared.entries[0].printing.scryfall_id)

    def test_manabox_csv_requires_one_unambiguous_group(self):
        header = "Binder Name,Binder Type,Quantity,Name,ManaBox ID\n"
        for kind in ("deck", "binder", "list"):
            with self.subTest(kind=kind):
                raw = header + f'"Été, ""A""",{kind},1,"Thrasios, Triton Hero",1\n"Été, ""A""",{kind},2,Island,2'
                deck = parse_deck_text(raw)
                self.assertEqual(["Thrasios, Triton Hero", "Island"], [e.name for e in deck.entries])
                self.assertFalse(deck.commanders)
        for row in ("Other,deck", "My Deck,list", "My Deck,binder", ",deck", "My Deck,", "My Deck,other"):
            with self.subTest(row=row), self.assertRaises(DeckParseError):
                parse_deck_text(header + "My Deck,deck,1,Island,1\n" + row + ",2,Forest,2")

    def test_manabox_csv_rejects_malformed_or_oversize_lists_atomically(self):
        header = "Name,Quantity,ManaBox ID"
        for bad in (
            header, header + "\nIsland,1,1\nForest,0,2", header + "\nIsland,1", header + "\nIsland,1,2,surplus",
            header + '\n"Island,1,2', header + "\n,2,1", header + "\nIsland,-2,1", header + "\nIsland,1.5,1",
            header + ",Quantity\nIsland,1,2,3", header + ",Binder Name\nIsland,1,2,Lands",
            "Name,ManaBox ID\nIsland,2", header + ",Board\nIsland,1,2,commander",
            header + ",Foil\nIsland,1,2,maybe", header + ",Scryfall ID\nIsland,1,2,invalid",
            header + ",Collector number\nIsland,1,2," + "x" * 26,
            header + "\nIsland,9999,1\nForest,2,2", header + "\nIsland,1,2" * 2001,
            header + "\n" + "x" * 201 + ",1,1", header + "\nIsland,1," + "0" * 100_000,
        ):
            with self.subTest(length=len(bad), end=bad[-40:]), self.assertRaises(DeckParseError):
                parse_deck_text(bad)
        self.assertEqual(10_000, parse_deck_text(header + "\nIsland,10000,1").total_cards())
        self.assertEqual("Talrand, Sky Summoner", parse_deck_text("1 Talrand, Sky Summoner").entries[0].name)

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
    def test_reviewed_names_match_across_public_private_and_stack_views(self):
        from types import SimpleNamespace
        from quorune.carddb_characteristics import (
            library_card_rules_names, public_object_rules_names, public_stack_rules_names,
        )

        canonical = "Greymond, Avacyn's Stalwart"
        alternate = "Rick, Steadfast Leader"
        for name in (canonical, alternate):
            record = SimpleNamespace(name=name, faces=(), layout="normal")
            self.assertEqual((canonical,), library_card_rules_names(record))
            for zone in ("battlefield", "graveyard", "stack"):
                obj = SimpleNamespace(zone=zone, face_down=False, phased_out=False, annotations={})
                get_names = public_stack_rules_names if zone == "stack" else public_object_rules_names
                effective = {"name": name}
                self.assertEqual((canonical,), get_names(obj, effective, record))
                self.assertEqual(name, effective["name"])
                self.assertEqual(("Unrelated",), get_names(obj, {"name": "Unrelated"}, record))
                obj.face_down = True
                self.assertEqual((), get_names(obj, effective, record))

    def test_english_printing_evidence_rejects_cosmetic_names_and_collisions(self):
        from scripts.audit_printing_aliases import collect_aliases

        card = {"oracle_id": "one", "name": "Original"}
        printing = {**card, "id": "first", "lang": "en", "printed_name": "Alternate"}
        other = {"oracle_id": "two", "name": "Unrelated"}
        ignored = [{**printing, "lang": "fr"}, {**printing, "flavor_name": "Presentation"},
                   {**printing, "printed_name": "ORIGINAL"}]
        self.assertEqual([["one", "Original", "Alternate", ["first", "second"]]],
                         collect_aliases([card], [*ignored, {**printing, "id": "second"}, printing]))
        for cards, rows in (
            ([card], []), ([card], [printing, printing]), ([card, card], [printing]),
            ([card], [printing, {**printing, "printed_name": "Another"}]),
            ([card], [{**printing, "name": "Wrong"}]), ([other], [printing]),
            ([card, {**other, "name": "Alternate"}], [printing]),
            ([card, {**other, "card_faces": [{"name": "Alternate"}]}], [printing]),
            ([card, other], [printing, {**printing, **other, "id": "second"}]),
        ):
            with self.subTest(cards=cards, rows=rows), self.assertRaises(ValueError):
                collect_aliases(cards, rows)

    def test_printing_review_pin_rejects_remapped_and_malformed_records(self):
        from quorune import card_printing

        review = card_printing.reviewed_printing_aliases()
        rows = review["aliases"]
        for bad in ({**review, "schema_version": True}, {**review, "aliases": []},
                    {**review, "aliases": [rows[0], rows[0]]},
                    {**review, "aliases": [rows[0], [*rows[1][:3], rows[0][3]]]}):
            with self.assertRaises(ValueError):
                card_printing.validate_printing_aliases(bad)
        rows[0][:2] = rows[1][:2]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "changed.json"
            path.write_text(json.dumps(review), encoding="utf-8")
            with patch.object(card_printing, "PRINTING_ALIAS_REVIEW", path):
                with self.assertRaisesRegex(ValueError, "pin"):
                    card_printing.reviewed_printing_aliases()

    def test_printing_aliases_share_one_physical_identity_in_all_deck_paths(self):
        from server.codex_deck_review import ReviewAddition, _add_rows
        from server.room_deck_routes import StoreConflict, _validate_upload
        from quorune.runtime_alias import lookup_runtime_alias
        from quorune.entry_designations import resolve_entry_card_name
        from types import SimpleNamespace

        original = "Greymond, Avacyn's Stalwart"
        alternate = "Rick, Steadfast Leader"
        oid = "739a5220-50cd-4148-be58-1bbdeef2954e"
        cards = [
            {"oracle_id": oid, "name": original, "type_line": "Legendary Creature — Human"},
            {"oracle_id": "00000000-0000-4000-8000-000000000002", "name": "Test Leader",
             "type_line": "Legendary Creature — Human"},
            {"oracle_id": "00000000-0000-4000-8000-000000000003", "name": "Plains",
             "type_line": "Basic Land — Plains"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / "cards.json"
            fixture.write_text(json.dumps({"schema_version": 1, "cards": [
                dict(c, color_identity=["W"], layout="normal", legalities={"commander": "legal"})
                for c in cards], "rulings": []}), encoding="utf-8")
            path = root / "cards.sqlite3"
            build_fixture_database([fixture], path)
            with CardDatabase(path) as db:
                loader = DeckLoader(db)
                self.assertEqual(oid, lookup_runtime_alias(db, alternate).oracle_id)
                self.assertEqual(original, resolve_entry_card_name(db, alternate, nonland=True))
                with self.assertRaises(ValueError):
                    resolve_entry_card_name(db, alternate, nonland=False, land_only=True)
                self.assertEqual([oid], [c.oracle_id for c in db.search_card_names("Rick, Steadfast")])
                self.assertIn(alternate, db.suggest("Rick, Steadfast Leadr"))
                self.assertEqual(original, db.lookup(alternate.upper(), fuzzy=False, nameable_only=True).name)
                for a, b in ((original, alternate), (alternate, original)):
                    text_file = root / "list.txt"
                    text_file.write_text(f"1 {a} #Captain\n99 Plains\n", encoding="utf-8")
                    imported = loader.load(text_file, commander=b)
                    self.assertEqual([original], imported.commanders)
                    self.assertEqual(100, imported.total_cards())
                    self.assertEqual(["#Captain"], imported.entries[0].tags)
                    self.assertEqual([], _validate_upload(loader, imported))
                    text_file.write_text(f"1 {a}\n1 {b}\n98 Plains\n", encoding="utf-8")
                    self.assertTrue(any("Singleton" in issue for issue in
                                        loader.validate_commander_deck(loader.load(text_file, commander=b))))
                    legal = DeckDefinition("Alias", [DeckEntry(a, board="commander"), DeckEntry("Plains", 99)], [b])
                    self.assertEqual([], _validate_upload(loader, legal))
                    deck = DeckDefinition("Duplicate", [DeckEntry(a, board="commander"), DeckEntry(b),
                                                          DeckEntry("Plains", 98)], [a])
                    self.assertEqual([f"Singleton warning: 2 copies of {original}"], loader.validate_commander_deck(deck))
                    with self.assertRaisesRegex(StoreConflict, "Singleton warning"):
                        _validate_upload(loader, deck)
                    external = replace(legal, entries=[*legal.entries, DeckEntry(b, board="companion")])
                    self.assertTrue(any("shares a name" in issue for issue in loader.validate_commander_deck(external)))
                    package = SimpleNamespace(adds=[ReviewAddition(name=n, quantity=1) for n in (a, b)])
                    with self.assertRaisesRegex(ValueError, "permitted copy count"):
                        _add_rows(package, loader, ["Test Leader"], Counter())
                distinct = DeckDefinition("Distinct", [DeckEntry("Test Leader", board="commander"),
                    DeckEntry(alternate), DeckEntry("Plains", 98)], ["Test Leader"])
                self.assertEqual([], loader.validate_commander_deck(distinct))
                db.connection.executemany("INSERT INTO aliases VALUES (?, ?, ?, ?)", [
                    (alternate.lower(), alternate, oid, 100),
                    (alternate.lower(), alternate, cards[1]["oracle_id"], 80),
                ])
                with self.assertRaisesRegex(KeyError, "Ambiguous"):
                    db.lookup(alternate, fuzzy=False)
                db.connection.execute("DELETE FROM aliases WHERE normalized_alias = ?", (alternate.lower(),))
                db.connection.execute("UPDATE cards SET name = ? WHERE oracle_id = ?", ("Changed", oid))
                with self.assertRaises(KeyError):
                    db.lookup(alternate, fuzzy=False)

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
        from datetime import date

        name = "Boundary Crow"
        split = "Boundary Split // Boundary Other"
        banned = "Boundary Artifact"
        preview = "Boundary Preview"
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
            (preview, "normal", "2030-09-14", {"commander": "not_legal"}),
        ]
        oracle_ids = [f"00000000-0000-4891-8060-{index:012d}" for index in range(len(rows))]
        cards = [
            {"oracle_id": oracle_id, "name": name, "layout": layout,
             "released_at": released_at, "legalities": legalities,
             **({"card_faces": [{"name": part} for part in name.split(" // ")]}
                if layout == "split" else {})}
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
                self.assertEqual(oracle_ids[3], db.lookup(name, nameable_only=True).oracle_id)
                self.assertEqual("token", db.by_oracle_id(oracle_ids[1]).layout)
                self.assertEqual(oracle_ids[1], db.default_token_image(name, "normal")["oracle_id"])
                self.assertEqual(art_uri, db.image_uris(oracle_ids[1])[0]["normal"])

                deck.entries.append(DeckEntry(preview))
                for day, confirmable in ((13, True), (14, False)):
                    when = date(2030, 9, day)
                    expected = loader.commander_legality_issues(deck, as_of=when)
                    actual = loader.check_commander_deck(deck, as_of=when)[1]
                    self.assertEqual(expected, actual)
                    self.assertEqual([(banned, False), (preview, confirmable)],
                                     [(row["card"], row["confirmable"]) for row in actual])
                # A resolved ordinary slot is reusable only inside this check's read snapshot.
                deck.entries[:] = [DeckEntry(name)]
                self.assertEqual([], loader.check_commander_deck(deck)[1])
                with db.connection as connection:
                    connection.execute("UPDATE cards SET legalities_json = ? WHERE oracle_id = ?",
                                       (json.dumps({"commander": "banned"}), oracle_ids[0]))
                updated, = loader.check_commander_deck(deck)[1]
                self.assertEqual(("banned", False), (updated["legality"], updated["confirmable"]))


class DeckLoaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.loader = DeckLoader(cls.db)

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_combined_commander_review_preserves_diagnostics_and_overrides(self):
        from datetime import date

        leader = "Azami, Lady of Scrolls"
        basic = [DeckEntry(leader, board="commander"), DeckEntry("Island", 99)]
        today = date(2026, 1, 1)
        for entries in (
            basic, [*basic, DeckEntry("Island")], [*basic, DeckEntry("Sol Ring", board="companion")],
            [*basic, DeckEntry("Sol Ring", board="sideboard")], [*basic, DeckEntry("Island", board="tokens")],
            [basic[0], DeckEntry("Island", True)], [basic[0], DeckEntry("Mountain", 99)],
            [basic[0], DeckEntry("island", 99)], [basic[0], DeckEntry("Sol Ring", 99)],
        ):
            deck = DeckDefinition("Review", entries, [leader])
            with self.subTest(entries=entries):
                original = deck.to_dict()
                expected = (self.loader.validate_commander_deck(deck, check_legality=False),
                            self.loader.commander_legality_issues(deck, as_of=today))
                self.assertEqual(expected, self.loader.check_commander_deck(deck, as_of=today))
                self.assertEqual(original, deck.to_dict())
        deck = DeckDefinition("Review", basic, [leader])
        with patch.object(DeckLoader, "commander_legality_issues", return_value=[{"code": "withheld"}]) as read:
            self.assertEqual(([], [{"code": "withheld"}]), self.loader.check_commander_deck(deck))
            read.assert_called_once_with(deck)
        with patch.object(self.loader, "validate_commander_deck", return_value=["withheld"]) as read:
            self.assertEqual((["withheld"], []), self.loader.check_commander_deck(deck))
            read.assert_called_once_with(deck, check_legality=False)

    def test_native_commander_review_requires_exact_physical_slots_and_catalog_permission(self):
        from quorune import deck as owner

        check = owner._INVENTORY_LEGAL
        if check is None:
            self.skipTest("Requires the native Commander inventory checker")
        base = self.db.lookup("Island")
        physical = (("mainboard", base.name, 99),)
        submitted = [(*physical[0], ())]
        records = {base.name: base}
        self.assertTrue(check(submitted, physical, records))
        leader = "Azami, Lady of Scrolls"
        deck = DeckDefinition("Review", [DeckEntry(leader, board="commander"), DeckEntry(base.name, 99)], [leader])
        with patch.object(owner, "_INVENTORY_LEGAL", wraps=check) as native:
            self.assertEqual(([], []), self.loader.check_commander_deck(deck))
            native.assert_called_once()
        for status in ("banned", "not_legal", "restricted", None, "", True, 1, ["legal"]):
            with self.subTest(status=status):
                record = replace(base, legalities={"commander": status})
                self.assertIsNot(check(submitted, physical, {base.name: record}), True)
        for row in (
            ("companion", base.name, 99, ()), ("mainboard", base.name.lower(), 99, ()),
            ("mainboard", base.name, True, ()), ("mainboard", base.name, 98, ()),
            ("mainboard", base.name, 99, ("W", "U")),
        ):
            self.assertIsNot(check([row], physical, records), True)
        self.assertIsNot(check(submitted, (), records), True)
        self.assertIsNot(check(submitted, physical, {}), True)

    def test_commander_size_counts_each_physical_designation_once(self):
        for leaders in (["Azami, Lady of Scrolls"], ["Kraum, Ludevic's Opus", "Tymna the Weaver"]):
            for total in (99, 100, 101):
                with self.subTest(leaders=leaders, total=total):
                    entries = [DeckEntry(name, board="commander") for name in leaders]
                    entries += [DeckEntry("Island", total - len(leaders) - 1), DeckEntry("Island"),
                                DeckEntry("Island", board="maybeboard")]
                    deck = DeckDefinition("Size", entries, leaders)
                    expected = [] if total == 100 else [f"Deck contains {total} cards; expected 100"]
                    self.assertEqual(expected, self.loader.validate_commander_deck(deck))

    def test_commander_import_counts_distinct_rows_and_rejects_invalid_quantities(self):
        leader = {"name": "Azami, Lady of Scrolls", "quantity": 1}
        for amount in (1, "1", 2, 3):
            with self.subTest(amount=amount):
                rows = [{"name": "Island", "quantity": q} for q in (97, amount)]
                deck = parse_moxfield_json({"commanders": [leader], "mainboard": rows})
                total = 98 + int(amount)
                self.assertEqual(total, deck.total_cards())
                expected = [] if total == 100 else [f"Deck contains {total} cards; expected 100"]
                self.assertEqual(expected, self.loader.validate_commander_deck(deck))
        for amount in (0, -1, True, 1.5, "unknown", None):
            with self.subTest(amount=amount), self.assertRaises(DeckParseError):
                parse_moxfield_json({"commanders": [leader], "mainboard": [{"name": "Island", "quantity": amount}]})

    def test_commander_sideboard_rejected_before_preview_and_preserved_on_import(self):
        from server.room_deck_routes import _validate_upload, StoreConflict

        leader = "Azami, Lady of Scrolls"
        entries = [DeckEntry(leader, board="commander"), DeckEntry("Island", 99)]
        for board in ("maybeboard", "tokens", "companion", "sideboard"):
            with self.subTest(board=board):
                deck = DeckDefinition("Auxiliary", entries + [DeckEntry("Sol Ring" if board == "companion" else "Island", board=board)], [leader])
                before = json.dumps(deck.to_dict(), sort_keys=True)
                message = "Commander decks cannot use a sideboard"
                for check in (True, False):
                    self.assertEqual([message] if board == "sideboard" else [],
                                     self.loader.validate_commander_deck(deck, check_legality=check))
                if board == "sideboard":
                    with self.assertRaisesRegex(StoreConflict, message):
                        _validate_upload(self.loader, deck)
                else:
                    self.assertEqual([], _validate_upload(self.loader, deck))
                self.assertEqual(before, json.dumps(deck.to_dict(), sort_keys=True))
        for variant in ("sideboard", "Sideboard ", " SIDeBOARD"):
            payload = {"boards": {"commanders": [{"name": leader, "quantity": 1}],
                                  "mainboard": [{"name": "Island", "quantity": 99}],
                                  variant: [{"name": "Island", "quantity": 1}]}}
            imported = parse_moxfield_json(payload)
            restored = imported.to_dict()
            restored["entries"][-1]["board"] = variant
            for deck in (imported, DeckDefinition.from_dict(restored)):
                self.assertEqual("sideboard", deck.entries[-1].board)
                with self.assertRaisesRegex(StoreConflict, message):
                    _validate_upload(self.loader, deck)

    def test_printed_identity_includes_faces_and_ignores_reminder_symbols(self):
        from quorune.designated_construction import printed_identity

        base = replace(self.db.lookup("Island"), type_line="Creature", raw={}, colors=(),
                       mana_cost="{R}", oracle_text="Extort (Pay {W/B}.)", color_identity=())
        for layout, cost, second, expected in (
            ("transform", "{R}", {"color_indicator": ["U"]}, "RU"),
            ("adventure", "{G}", {"mana_cost": "{W}"}, "GW"),
            ("modal_dfc", "{R}", {"oracle_text": "{U/P}: Draw a card."}, "RU"),
        ):
            with self.subTest(layout=layout):
                card = replace(base, layout=layout, mana_cost=cost, faces=({"mana_cost": cost}, second))
                self.assertEqual(set(expected), printed_identity(card))
                self.assertEqual(set(expected), CommanderDeckConstraints.from_commanders([card]).colors)
                self.assertFalse(CommanderDeckConstraints.from_commanders([base]).permits_identity(card))
        self.assertEqual({"G", "R"}, printed_identity(replace(base, color_identity=("G",))))


    def test_commander_identity_combines_leaders_and_checks_colorless_and_multicolor(self):
        base = self.db.lookup("Island")
        for colors, required, allowed in (
            (("",), "", True), (("",), "U", False), (("U",), "", True),
            (("U",), "U", True), (("U",), "UR", False),
            (("U", "R"), "UR", True), (("U", "R"), "URG", False),
        ):
            with self.subTest(colors=colors, required=required):
                card = replace(base, type_line="Artifact", color_identity=tuple(required), colors=())
                leaders = [replace(card, color_identity=tuple(value)) for value in colors]
                self.assertEqual(allowed, CommanderDeckConstraints.from_commanders(leaders).permits_identity(card))

    def test_commander_basic_land_types_restrict_mana_even_with_incomplete_identity(self):
        base = replace(self.db.lookup("Island"), color_identity=(), produced_mana=())
        cases = [(f"Snow Land — {name}", "", color) for name, color in
                 zip(("Plains", "Island", "Swamp", "Mountain", "Forest"), "WUBRG", strict=True)]
        cases += [("Land — Island Mountain", "C", "UR"), ("Land — Island", "UG", "UG"),
                  ("Land — Gate", "WUBRG", ""), ("Basic Land", "C", ""),
                  ("Artifact // Land — Island", "U", "")]
        for line, mana, required in cases:
            with self.subTest(line=line):
                card = replace(base, type_line=line, produced_mana=tuple(mana))
                self.assertTrue(CommanderDeckConstraints(frozenset(required)).permits_identity(card))
                for color in required:
                    self.assertFalse(CommanderDeckConstraints(frozenset(required) - {color}).permits_identity(card))
        dual = replace(base, type_line="Land — Island Mountain")
        leader = self.db.lookup("Azami, Lady of Scrolls")
        db = Mock()
        db.lookup.side_effect = {leader.name: leader, dual.name: dual}.__getitem__
        deck = DeckDefinition("Dual", [DeckEntry(leader.name, board="commander"), DeckEntry(dual.name)], [leader.name])
        issues = DeckLoader(db).validate_commander_deck(deck, expected_size=2, check_legality=False)
        self.assertEqual(["Color identity warning: Island has ['R', 'U'], outside commander identity ['U']"], issues)

    def test_only_basic_lands_get_the_default_singleton_exemption(self):
        base = self.db.lookup("Island")
        for line, exempt in (("Basic Snow Land — Island", True), ("Basic Land", True),
                             ("Basic Creature", False), ("Land — Island", False),
                             ("Artifact // Basic Land — Island", False)):
            with self.subTest(line=line):
                card = replace(base, type_line=line)
                self.assertIsNone(CommanderDeckConstraints.copy_issue(card, 1))
                self.assertEqual(exempt, CommanderDeckConstraints.copy_issue(card, 2) is None)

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

    def test_manabox_commander_block_and_printings(self):
        deck = parse_deck_text(
            "\ufeff// COMMANDER\r\n1 Talrand, Sky Summoner (M13) 72 *E*\r\n\r\n"
            "2 Island (M21) 265★ *F*\n3 Island (M21) 266★ *F*\n4 Island (M21) 267"
        )
        self.assertEqual(["Talrand, Sky Summoner"], deck.commanders)
        self.assertEqual([
            ("commander", "Talrand, Sky Summoner", 1, "m13", "72", "etched"),
            ("mainboard", "Island", 2, "m21", "265★", "foil"),
            ("mainboard", "Island", 3, "m21", "266★", "foil"),
            ("mainboard", "Island", 4, "m21", "267", None),
        ], [
            (e.board, e.name, e.quantity, e.printing.set_code, e.printing.collector_number, e.printing.finish)
            for e in deck.entries
        ])

    def test_manabox_commander_block_respects_comments_and_sections(self):
        deck = parse_deck_text(
            "// Commander\n1 Thrasios, Triton Hero\n// note\n; another note\n1 Tymna the Weaver\n \t\n"
            "// Commander suggestions\n1 Fire // Ice (MH2) 290 *E* #Interaction\n"
            "Sideboard:\n\n1 Island\n// COMMANDER\nMainboard:\n1 Forest"
        )
        self.assertEqual(["Thrasios, Triton Hero", "Tymna the Weaver"], deck.commanders)
        self.assertEqual(["commander", "commander", "mainboard", "sideboard", "mainboard"],
                         [e.board for e in deck.entries])
        split = deck.entries[2]
        self.assertEqual(("Fire // Ice", "etched", ["#Interaction"]), (split.name, split.printing.finish, split.tags))

        legacy = parse_deck_text("Commander:\n1 Thrasios, Triton Hero\n\n1 Tymna the Weaver\nDeck:\n1 Island")
        self.assertEqual(deck.commanders, legacy.commanders)
        self.assertEqual("mainboard", legacy.entries[-1].board)

    def test_manabox_explicit_pair_layouts(self):
        # Import records the supplied roles. Pair eligibility belongs to Commander validation.
        pairs = (
            ("Thrasios, Triton Hero", "Tymna the Weaver"),
            ("Pir, Imaginative Rascal", "Toothy, Imaginary Friend"),
            ("Bjorna, Nightfall Alchemist", "Hargilde, Kindly Runechanter"),
            ("Wilson, Refined Grizzly", "Flaming Fist"),
            ("Rose Tyler", "The Tenth Doctor"),
        )
        layouts = (
            "// Commander\n1 {a}\n// partner note\n1 {b}\n\n98 Island",
            "// COMMANDER\n1 {a}\n\n// COMMANDER\n1 {b}\n// LANDS\n98 Island",
            "[COMMANDER]\n\n1 {a}\n\n1 {b}\n\n[LANDS]\n98 Island",
            "Commanders:\n1 {a}\n\n1 {b}\nDeck:\n98 Island",
            "1 {a} *CMDR*\n\n1 {b} *CMDR*\n98 Island",
            "// COMMANDER\n1 {a}\n\n1 {b} *CMDR*\n98 Island",
        )
        for a, b in pairs:
            for layout in layouts:
                with self.subTest(pair=(a, b), layout=layout):
                    deck = parse_deck_text(layout.format(a=a, b=b))
                    self.assertEqual([a, b], deck.commanders)
                    self.assertEqual([(a, "commander", 1), (b, "commander", 1), ("Island", "mainboard", 98)],
                                     [(e.name, e.board, e.quantity) for e in deck.entries])
                    self.assertIsNone(deck.commander_pairing)

    def test_manabox_companion_and_accessory_boards(self):
        deck = parse_deck_text(
            "\ufeff  //  CoMmAnDeR :\r\n\r\n1 Rose Tyler\r\n1 The Tenth Doctor\r\n"
            "//\tCOMPANION\r\n1 Kaheera, the Orphanguard\r\n \t\r\n97 Island\r\n"
            "// SIDEBOARD\n1 Ponder\n\n[Instants]\n1 Opt\n// MAYBEBOARD\n[Artifacts]\n1 Sol Ring\n"
            "// TOKENS\n2 Clue\n// MAINBOARD\n1 Forest"
        )
        self.assertEqual(["Rose Tyler", "The Tenth Doctor"], deck.commanders)
        self.assertEqual(["commander", "commander", "companion", "mainboard", "sideboard", "sideboard",
                          "maybeboard", "tokens", "mainboard"], [e.board for e in deck.entries])
        self.assertEqual(100, deck.total_cards())
        self.assertEqual(103, deck.total_cards(include_sideboard=True))
        lone = parse_deck_text("// COMPANION\n1 Yorion, Sky Nomad\n\n80 Island")
        self.assertEqual([], lone.commanders)
        self.assertEqual(["companion", "mainboard"], [e.board for e in lone.entries])
        companion_first = parse_deck_text(
            "// COMPANION\n1 Keruga, the Macrosage\n// COMMANDER\n1 Koma, Cosmos Serpent\n[Draw]\n1 Concentrate"
        )
        self.assertEqual(["Koma, Cosmos Serpent"], companion_first.commanders)
        self.assertEqual(["companion", "commander", "mainboard"], [e.board for e in companion_first.entries])

    def test_manabox_custom_groups_and_unmarked_roles(self):
        deck = parse_deck_text(
            "[Commander]\n1 Talrand, Sky Summoner\n[CREATURES]\n1 Delver of Secrets // Insectile Aberration\n"
            "[Card draw]\n1 Opt\n[LANDS]\n2 Island\n[Sideboard]\n1 Negate\n[Maybeboard]\n1 Counterspell"
        )
        self.assertEqual(["Talrand, Sky Summoner"], deck.commanders)
        self.assertEqual(["commander", "mainboard", "mainboard", "mainboard", "sideboard", "maybeboard"],
                         [e.board for e in deck.entries])
        self.assertEqual("Delver of Secrets // Insectile Aberration", deck.entries[1].name)
        self.assertTrue(all(e.printing is None for e in deck.entries))
        unmarked = parse_deck_text(
            "// Commander options\n1 Rose Tyler\n\n1 The Tenth Doctor\n// Sideboard ideas\n98 Island"
        )
        self.assertEqual([], unmarked.commanders)
        self.assertEqual(["mainboard"] * 3, [e.board for e in unmarked.entries])
        selected = parse_deck_text("// Lands\n3 Island (M21) 265 *F*", commander="Island")
        self.assertEqual(["Island"], selected.commanders)
        self.assertEqual([("mainboard", 2), ("commander", 1)], [(e.board, e.quantity) for e in selected.entries])
        self.assertEqual(selected.entries[0].printing, selected.entries[1].printing)

    def test_manabox_empty_leader_sections_end_at_groups_not_comments(self):
        for text in (
            "[COMMANDER]\n[CREATURES]\n1 Talrand, Sky Summoner\n[LANDS]\n99 Island",
            "// COMMANDER\n// LANDS\n99 Island",
            "[COMPANION]\n[ARTIFACTS]\n1 Sol Ring",
        ):
            with self.subTest(text=text):
                deck = parse_deck_text(text)
                self.assertEqual([], deck.commanders)
                self.assertEqual({"mainboard"}, {e.board for e in deck.entries})
        deck = parse_deck_text("// COMMANDER\n// note\n1 Talrand, Sky Summoner\n\n99 Island")
        self.assertEqual(["Talrand, Sky Summoner"], deck.commanders)

    def test_manabox_explicit_primary_preserves_pair_and_physical_rows(self):
        a, b = "Pir, Imaginative Rascal", "Toothy, Imaginary Friend"
        for first, second in ((a, b), (b, a)):
            text = f"1 {a} (BBD) 1\n// COMMANDER\n1 {first}\n1 {second}\n\n97 Island"
            for primary in (a.upper(), "  Toothy,  Imaginary Friend  "):
                with self.subTest(first=first, primary=primary):
                    deck = parse_deck_text(text, commander=primary)
                    self.assertEqual([first, second], deck.commanders)
                    self.assertEqual(["mainboard", "commander", "commander", "mainboard"],
                                     [e.board for e in deck.entries])
                    self.assertEqual(100, deck.total_cards())
        repeated = parse_deck_text(f"// COMMANDER\n1 {a}\n1 {a}\n1 {b}", commander=a)
        self.assertEqual([a, b], repeated.commanders)
        self.assertEqual([a, a, b], repeated.expanded())
        for primary in ("Island", "Unknown Leader"):
            with self.subTest(conflict=primary), self.assertRaisesRegex(DeckParseError, "declared commander"):
                parse_deck_text(f"// COMMANDER\n1 {a}\n1 {b}\n\n98 Island", commander=primary)
        unmarked = parse_deck_text("99 Island", commander="Talrand, Sky Summoner")
        self.assertEqual(["Talrand, Sky Summoner"], unmarked.commanders)
        self.assertEqual(100, unmarked.total_cards())

    def test_manabox_printing_alias_confirms_declared_primary(self):
        original, alias = "Greymond, Avacyn's Stalwart", "Rick, Steadfast Leader"
        for printed, selected in ((original, alias), (alias, original.replace("'", "’"))):
            with self.subTest(printed=printed):
                deck = parse_deck_text(f"// COMMANDER\n1 {printed}\n\n99 Plains", commander=selected)
                self.assertEqual([printed], deck.commanders)
                self.assertEqual(100, deck.total_cards())

    def test_manabox_contradictory_markers_are_rejected(self):
        for suffix in ("*F* *E*", "*e* *f* #Land"):
            with self.subTest(suffix=suffix), self.assertRaisesRegex(DeckParseError, "foil and etched"):
                parse_deck_text(f"1 Island (M21) 265 {suffix}")
        for header in ("// SIDEBOARD", "[COMPANION]", "Maybeboard:", "Tokens"):
            with self.subTest(header=header), self.assertRaisesRegex(DeckParseError, "commander marker"):
                parse_deck_text(f"{header}\n1 Talrand, Sky Summoner *CMDR* *F*")
        deck = parse_deck_text("Mainboard:\n1 Talrand, Sky Summoner *E* *CMDR*\n99 Island")
        self.assertEqual(["Talrand, Sky Summoner"], deck.commanders)
        self.assertEqual("etched", deck.entries[0].printing.finish)

    def test_manabox_text_file_resolves_aliases_without_losing_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "aliases.txt"
            path.write_text(
                "// COMMANDER\n1 Boundary Gate (ONE) 45★ *F*\n1 Boundary Guide (TWO) 73 *E*\n"
                "\n1 Boundary Gate // Boundary Guide (THR) 12",
                encoding="utf-8-sig",
            )
            db_path = Path(directory) / "cards.sqlite3"
            build_fixture_database(ROOT / "tests/fixtures/deck-alias-collision-cards.json", db_path)
            with CardDatabase(db_path) as db:
                loader = DeckLoader(db)
                deck = loader.load(path)
                # The supplied back face matches the leader even when its literal
                # name also appears on an earlier main-deck row.
                path.write_text("1 Boundary Guide\n// COMMANDER\n1 Boundary Gate", encoding="utf-8")
                confirmed = loader.load(path, commander="Boundary Guide")
                self.assertEqual(["Boundary Gate // Boundary Guide"], confirmed.commanders)
                self.assertEqual(["mainboard", "commander"], [e.board for e in confirmed.entries])
                with self.assertRaises(DeckParseError):
                    loader.load(path, commander="Unknown Leader")
        self.assertEqual(["Boundary Gate // Boundary Guide"], deck.commanders)
        self.assertEqual(["commander", "commander", "mainboard"], [e.board for e in deck.entries])
        self.assertEqual(["45★", "73", "12"], [e.printing.collector_number for e in deck.entries])
        self.assertEqual(["foil", "etched", None], [e.printing.finish for e in deck.entries])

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
        replay = assert_saved_fixture_replay(self, session, "printed-copy-limit")
        self.assertGreater(replay["commands"], 0)
        self.assertEqual(expected, replay["final_state_hash"])


class DesignatedConstructionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        folder = Path(temp.name)
        cards = []

        def add(name, line, text="", color="U", value=1):
            creature = "Creature" in line
            cards.append(dict(
                name=name, oracle_id=f"00000000-0000-4000-8000-{len(cards)+1:012d}",
                type_line=line, oracle_text=text, layout="normal", released_at="2020-01-01",
                legalities={"commander": "legal"}, colors=list(color), color_identity=list(color),
                mana_cost="{" + color + "}" if color else "", cmc=value,
                power="1" if creature else None, toughness="1" if creature else None,
                loyalty=None, defense=None, keywords=["Changeling"] if text == "Changeling" else [], produced_mana=[],
            ))

        for name, rule in (
            ("Librarian", "A deck with this commander has no maximum deck size."),
            ("Surveyor", "A deck with this commander can have any land cards."),
            ("Guide", "A deck with this commander can have Angel cards of any color identity and any basic land cards."),
            ("Smith", "A deck with this commander can have artifact creature and Equipment cards of any color identity and any basic land cards."),
            ("Weaver", "A deck with this commander can have Aura cards of any color identity and any basic land cards."),
            ("Invader", "A deck with this commander can have Phyrexian cards of any color identity and any basic land cards."),
            ("Giant", "A deck with this commander can have creature cards with mana value 7 or greater of any color identity and any basic land cards."),
            ("Scholar", "If Scholar is your commander, the color identity of instant and sorcery cards in your deck can include one color of your choice not in your commander's color identity, and your deck can have any basic land cards."),
        ):
            add(name, "Legendary Creature — Wizard", "Rulebreaker — " + rule)
        add("Ordinary", "Legendary Creature — Wizard")
        add("Island", "Basic Land — Island", color="", value=0)
        add("Forest", "Basic Land — Forest", color="", value=0)
        for name, line, color, value in (
            ("Grove", "Land — Forest", "G", 0), ("Wing", "Creature — Angel", "W", 1),
            ("Construct", "Artifact Creature — Construct", "R", 1), ("Sword", "Artifact — Equipment", "W", 1),
            ("Trinket", "Artifact", "R", 1), ("Oil", "Creature — Phyrexian", "B", 1),
            ("Charm", "Enchantment — Aura", "R", 1), ("Seven", "Creature — Cat", "G", 7),
            ("Six", "Creature — Cat", "G", 6), ("Spark", "Instant", "R", 1),
            ("Flame", "Sorcery", "R", 1), ("Fog", "Instant", "G", 1),
            ("Fury", "Instant", "RG", 2),
        ):
            add(name, line, color=color, value=value)
        add("Shape", "Creature — Shapeshifter", "Changeling", "R")
        add("Plain", "Creature — Shapeshifter", color="R")
        add("Monument", "Artifact", color="R", value=7)
        fixture = folder / "declarations.json"
        fixture.write_text(json.dumps(dict(schema_version=1, cards=cards, rulings=[])), encoding="utf-8")
        database = folder / "deck.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.addClassCleanup(cls.db.close)
        cls.loader = DeckLoader(cls.db)

    @staticmethod
    def deck(leader, *others, size=100):
        return DeckDefinition("Construction", [DeckEntry(leader, board="commander"),
            *(DeckEntry(name) for name in others), DeckEntry("Island", size - len(others) - 1)], [leader])

    def test_designation_controls_only_the_stated_permission(self):
        for leader, included, excluded in (
            ("Surveyor", "Grove", "Wing"), ("Guide", "Wing", "Grove"),
            ("Smith", "Sword", "Trinket"), ("Smith", "Construct", "Trinket"),
            ("Weaver", "Charm", "Spark"), ("Invader", "Oil", "Wing"),
            ("Giant", "Seven", "Six"), ("Giant", "Seven", "Monument"),
            ("Guide", "Shape", "Plain"), ("Invader", "Shape", "Plain"), ("Scholar", "Flame", "Six"),
        ):
            with self.subTest(leader=leader, included=included):
                self.assertEqual([], self.loader.validate_commander_deck(self.deck(leader, included, "Forest")))
                for deck in (self.deck(leader, excluded), self.deck("Ordinary", leader, included)):
                    issue, = self.loader.validate_commander_deck(deck)
                    self.assertIn("Color identity warning", issue)
                issue, = self.loader.validate_commander_deck(self.deck(leader, included, included))
                self.assertIn("Singleton", issue)
        self.assertEqual([], self.loader.validate_commander_deck(self.deck("Librarian", "Ordinary", size=101)))
        for leader, other, count in (("Ordinary", "Librarian", 101), ("Librarian", "Ordinary", 99)):
            self.assertEqual([f"Deck contains {count} cards; expected 100"],
                             self.loader.validate_commander_deck(self.deck(leader, other, size=count)))
        ordinary = self.deck("Ordinary", "Wing")
        ordinary.metadata["commander"] = "Guide"
        self.assertTrue(self.loader.validate_commander_deck(ordinary))
        self.assertTrue(self.loader.validate_commander_deck(self.deck("Librarian", "Forest")))
        self.assertTrue(self.loader.validate_commander_deck(self.deck("Librarian", size=101), expected_size=99))

    def test_shared_extra_color_is_consistent_across_loader_and_recommendations(self):
        from server.codex_deck_review import ReviewAddition, _add_rows

        for names, allowed in ((("Spark", "Flame"), True), (("Spark", "Fog"), False),
                               (("Fog", "Spark"), False), (("Fury",), False)):
            with self.subTest(names=names):
                deck = self.deck("Scholar", *names)
                self.assertEqual(allowed, not self.loader.validate_commander_deck(deck))
                counts = Counter(names[:-1])
                package = Mock(adds=[ReviewAddition(name=names[-1], quantity=1)])
                if allowed:
                    self.assertEqual(names[-1], _add_rows(package, self.loader, ["Scholar"], counts)[0][0].name)
                else:
                    with self.assertRaisesRegex(ValueError, "color identity"):
                        _add_rows(package, self.loader, ["Scholar"], counts)
                self.assertEqual(Counter(names[:-1]), counts)
        constraints = CommanderDeckConstraints.from_commanders([self.db.lookup("Guide")])
        self.assertFalse(constraints.permits_identity(self.db.lookup("Wing")))
        self.assertEqual(frozenset("U"), constraints.colors)
        self.assertFalse(constraints.invalid_inclusions([self.db.lookup("Wing")]))

    def test_designated_permission_withdrawal_and_malformed_declarations(self):
        from quorune.compiler.designated_construction import compiled_designated_construction

        card = self.db.lookup("Scholar")
        for text in (card.oracle_text.replace("Scholar", "Other"), card.oracle_text + " if permitted.",
                     card.oracle_text + "\n" + card.oracle_text):
            self.assertIsNone(compiled_designated_construction(replace(card, oracle_text=text)))
        from quorune.compiler.deck_copy_limits import compiled_deck_copy_limit
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry

        mixed = replace(card, oracle_text=card.oracle_text + "\nA deck can have any number of cards named Scholar.")
        self.assertIsNotNone(compiled_designated_construction(mixed))
        self.assertIsNotNone(compiled_deck_copy_limit(mixed))
        self.assertIsNone(compiled_designated_construction(replace(card, type_line="Creature — Wizard")))
        reg = load_default_capability_registry()
        ir = compile_oracle_card(card, capability_registry=reg, capability_profile="commander_review")
        changed = replace(card, oracle_text=self.db.lookup("Surveyor").oracle_text)
        with patch("quorune.oracle_ir.compile_oracle_card", return_value=ir):
            self.assertIsNone(compiled_designated_construction(changed))
            self.assertIsNone(compiled_designated_construction(replace(card, oracle_id="foreign")))
            with patch("quorune.rules.capabilities.load_default_capability_registry") as load:
                load.return_value.closure.return_value.trusted = False
                self.assertIsNone(compiled_designated_construction(card))
        for bad in ({"grant": True}, {"grant": "land", "all": True}, {"grant": "unknown"}):
            with self.assertRaises(ValueError):
                DesignatedConstructionSpec.from_dict(bad)
        with patch("quorune.compiler.designated_construction.designated_construction_node", return_value=None):
            self.assertEqual(["Deck contains 101 cards; expected 100"],
                             self.loader.validate_commander_deck(self.deck("Librarian", size=101)))
            self.assertTrue(self.loader.validate_commander_deck(self.deck("Guide", "Wing")))

    def test_designated_size_permission_replays_without_identity_changes(self):
        deck = self.deck("Librarian", size=101)
        self.assertEqual([], self.loader.validate_commander_deck(deck))
        session = make_session(self.db, deck, self.deck("Ordinary"), players=2, seed=903505)
        self.assertEqual(101, sum(card.owner == "A" for card in session.state.cards.values()))
        self.assertEqual({"U"}, session.engine._commander_identity("A"))
        keep_all(session)
        expected = authoritative_state_hash(session.state)
        replay = assert_saved_fixture_replay(self, session, "permissions")
        self.assertGreater(replay["commands"], 0)
        self.assertEqual(expected, replay["final_state_hash"])


    def test_physical_deck_and_review_progress_agree(self):
        from server.codex_deck_review import resolve_deck_review, commander_build_issues, _construction_issues

        def review(deck, *changes):
            engine = dict.fromkeys(("commander", "supply", "conversion", "replenishment", "support", "finish"), "test")
            packages = []
            for cut, name in changes:
                package = dict.fromkeys(("title", "job", "required_state", "first_return", "alternative", "tradeoff"), "test")
                packages.append(dict(package, confidence="conditional",
                                     cuts=[] if cut is None else [{"row": cut, "quantity": 1}],
                                     adds=[{"name": name, "quantity": 1}]))
            data = dict(brief="test", thesis="test", engine=engine, findings=[], packages=packages)
            return resolve_deck_review({"review": json.dumps(data)}, self.loader, deck)

        deck = self.deck("Librarian")
        for source in (deck, replace(deck, commanders=[])):
            result = review(source, (None, "Island"))
            self.assertEqual(101, result["validation"]["starting_count"], result["skipped_packages"])
            self.assertEqual([], commander_build_issues(result, None))
        self.assertEqual([], _construction_issues(self.loader, self.deck("Librarian", size=151)))
        self.assertFalse(review(self.deck("Ordinary"), (None, "Island"))["packages"])
        self.assertFalse(review(replace(self.deck("Ordinary"), commanders=["Librarian"]), (None, "Island"))["packages"])
        hidden = replace(deck, entries=[DeckEntry("Librarian"), DeckEntry("Island", 99)])
        self.assertFalse(review(hidden, (0, "Island"))["packages"])
        paired = self.deck("Librarian", "Ordinary", size=101)
        paired.commanders.append("Ordinary")
        self.assertIn("Deck contains 101 cards; expected 100", self.loader.validate_commander_deck(paired))
        companion = self.deck("Guide")
        companion.entries.append(DeckEntry("Wing", board="companion"))
        self.assertTrue(any("companion Wing" in i for i in _construction_issues(self.loader, companion)))
        result = review(self.deck("Scholar", "Spark"), (1, "Fog"), (2, "Flame"))
        self.assertEqual(1, len(result["packages"]), result["skipped_packages"])
        self.assertEqual("Fog", result["packages"][0]["adds"][0]["name"])
        self.assertEqual(1, len(result["skipped_packages"]))
        self.assertFalse(review(self.deck("Scholar", "Spark", "Flame"), (1, "Fog"))["packages"])


if __name__ == "__main__":
    unittest.main()
