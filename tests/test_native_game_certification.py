"""Architecture receipt checks and opt-in real native/reference certification."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
PROOF_DIRECTORY = os.environ.get("NP_NATIVE_CERT_RECEIPT_DIR")
PACK_PATH = os.environ.get("NP_NATIVE_CERT_PACK")
REFERENCE_DB = os.environ.get("NP_NATIVE_CERT_REFERENCE_DB")
MODULE_PATH = {
    "reconcile": ROOT / ".agents/skills/native-migration/scripts/reconcile_native.py",
    "boundary": ROOT / "rust/migration/verify_native_game.py",
    "linux": ROOT / ".agents/skills/native-migration/scripts/standalone_linux.py",
    "state_schema": ROOT / "rust/migration/state_schema.py",
    "state_compatibility": ROOT / "rust/migration/state_compatibility.py",
}


def load_tool(name):
    spec = importlib.util.spec_from_file_location(f"native_certification_{name}", MODULE_PATH[name])
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NativeSourceVocabularyTests(unittest.TestCase):
    def test_canonical_crate_sources_supply_markers_and_vocabulary(self):
        compatibility = load_tool("state_compatibility")
        schema = load_tool("state_schema")
        report = compatibility.rules_profile_sync_report()
        summary = schema.rules_profile_sync_summary()
        self.assertEqual(
            (report["state_markers"], report["config_markers"],
             report["total_markers"], report["unpinned_markers"]),
            (72, 6, 78, 0),
        )
        self.assertEqual(report["marker_table_sha256"], summary["marker_table_sha256"])
        self.assertEqual(report["native_vocabulary"], summary["native_vocabulary"])
        vocabulary = report["native_vocabulary"]
        for required, key in (
            (compatibility.EXPECTED_BASE_CARD_TYPES, "card_types"),
            (compatibility.EXPECTED_BASE_KEYWORDS, "keywords"),
            (compatibility.EXPECTED_BASE_FACE_DOWN_FORMS, "face_down_forms"),
        ):
            self.assertLessEqual(set(required), set(vocabulary[key]))

    def test_explicit_combined_and_split_sources_preserve_their_own_vocabulary(self):
        compatibility = load_tool("state_compatibility")
        schema = load_tool("state_schema")

        def enum_source(name, variants):
            rows = ("".join(word.title() for word in value.split("_")) for value in variants)
            return "pub enum " + name + " {\n" + "".join("    " + row + ",\n" for row in rows) + "}\n"

        with TemporaryDirectory() as raw:
            directory = Path(raw)
            cards = directory / "cards.rs"
            keywords = directory / "keywords.rs"
            forms = directory / "forms.rs"
            combined = directory / "combined.rs"
            cards.write_text(enum_source("CardType", compatibility.EXPECTED_BASE_CARD_TYPES), encoding="utf-8")
            keywords.write_text(enum_source(
                "Keyword", (*compatibility.EXPECTED_BASE_KEYWORDS, "custom_relocation"),
            ), encoding="utf-8")
            forms.write_text(enum_source("FaceDownForm", compatibility.EXPECTED_BASE_FACE_DOWN_FORMS), encoding="utf-8")
            combined.write_text(cards.read_text(encoding="utf-8") + keywords.read_text(encoding="utf-8"), encoding="utf-8")
            legacy = compatibility.load_native_vocabulary(combined, forms)
            split = compatibility.load_native_vocabulary(cards, forms, keywords_path=keywords)
            self.assertEqual(legacy, split)
            self.assertIn("custom_relocation", split["keywords"])
            self.assertEqual(split, schema.rules_profile_sync_summary(
                artifacts_path=cards, object_forms_path=forms, keywords_path=keywords,
            )["native_vocabulary"])
            with self.assertRaisesRegex(ValueError, "missing pub enum Keyword"):
                compatibility.load_native_vocabulary(cards, forms)

    def test_missing_marker_table_is_rejected_without_a_parser_crash(self):
        compatibility = load_tool("state_compatibility")
        with TemporaryDirectory() as raw:
            source = Path(raw) / "reexport.rs"
            source.write_text("pub use canonical::StateMarker;\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing StateMarker or ConfigMarker"):
                compatibility.load_rules_profile_marker_table(source)


class NativeCertificationLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tool = load_tool("reconcile")
        self.source = {"commit": "1" * 40, "tree": "2" * 40}
        self.baseline = {"sha256": "3" * 64}
        self.binary = "4" * 64
        self.identity = "fixture.capability"
        self.profiles = ["commander_duel", "commander_review"]
        self.row = {"status": "trusted", "supported_profiles": self.profiles}
        self.original = {self.identity: {"baseline": self.row}}
        self.candidate = {self.identity: self.row.copy()}
        self.case = {
            "id": "witness",
            "result": "passed",
            "coverage": "full",
            "capability_ids": [self.identity],
            "profiles": self.profiles,
        }
        self.receipts = {
            "a" * 64: {
                "kind": "native-boundary", "result": "passed", "binary_sha256": self.binary,
                "selected_graph": {"python_packages": []},
                "linkage": {"python_libraries": []},
                "strict_execution": {"result": "passed"},
            },
            "b" * 64: {
                "kind": "standalone-isolation", "result": "passed", "binary_sha256": self.binary,
                "python_unavailable": True, "completed_scenarios": 2, "attempted_rules_fallbacks": 0,
            },
            "c" * 64: {
                "kind": "native-semantic", "result": "passed", "binary_sha256": self.binary,
                "cases": [self.case.copy()],
            },
            "d" * 64: {
                "kind": "application", "result": "passed", "production_path": True, "shared_core": True,
                "cases": [self.case.copy()],
            },
        }
        self.review = {
            "schema_version": 1,
            "baseline_ledger_sha256": self.baseline["sha256"],
            "source": self.source,
            "reviewer": "independent fixture reviewer",
            "dependency_receipt": "a" * 64,
            "isolation_receipt": "b" * 64,
            "capabilities": [{
                "id": self.identity,
                "profiles": self.profiles,
                "semantic_receipt": "c" * 64,
                "application_receipt": "d" * 64,
                "rationale": "Synthetic complete evidence for reconciliation control.",
            }],
        }

    def credits(self, review):
        return self.tool.reviewed_credits(
            self.baseline, self.source, self.original, self.candidate, self.receipts, review,
        )

    def test_evidence_stays_uncredited_until_review_and_full_scope(self):
        self.assertEqual({}, self.credits(None))
        self.assertEqual({self.identity}, self.credits(self.review).keys())
        self.receipts["c" * 64]["cases"][0]["coverage"] = "slice"
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.credits(self.review)

    def test_retiring_a_profile_cannot_shrink_the_baseline(self):
        self.candidate[self.identity]["supported_profiles"] = ["commander_duel"]
        with self.assertRaisesRegex(ValueError, "supported profile"):
            self.credits(self.review)

    def test_sanitized_host_and_other_executable_do_not_establish_isolation(self):
        isolation = self.receipts["b" * 64]
        isolation["python_unavailable"] = False
        with self.assertRaisesRegex(ValueError, "Standalone boundary"):
            self.credits(self.review)
        isolation["python_unavailable"] = True
        isolation["binary_sha256"] = "5" * 64
        with self.assertRaisesRegex(ValueError, "another executable"):
            self.credits(self.review)

    def test_stale_receipt_and_duplicate_json_keys_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
            self.tool.read_json(b'{"result":"failed","result":"passed"}')
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "receipt.json"
            stale = {
                "schema_version": 1,
                "kind": "native-semantic",
                "source": {"commit": "0" * 40, "tree": "7" * 40},
                "result": "passed",
            }
            path.write_text(json.dumps(stale), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "candidate source"):
                self.tool.load_receipts([path], self.source)

    def test_python_linkage_markers_distinguish_platform_library_names(self):
        tool = load_tool("boundary")
        for value in ("python3.dll", "PYTHON312.DLL", "libpython3.12.so.1.0", "libpypy3-c.so"):
            self.assertRegex(value, tool.PYTHON_LIBRARY)
        for value in ("KERNEL32.dll", "libc.so.6", "libgcc_s.so.1", "bcrypt.dll"):
            self.assertNotRegex(value, tool.PYTHON_LIBRARY)
        for value in ("pyo3", "pyo3-ffi", "cpython", "rustpython-vm", "python3-dll-a"):
            self.assertRegex(value, tool.PYTHON_PACKAGE)
        self.assertNotRegex("np-rules-native", tool.PYTHON_PACKAGE)


    def test_linux_graph_inspects_embedded_dependency_rows(self):
        tool = load_tool("linux")
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "tree.txt"
            graph = (
                "np-native-cli v0.1.0 (/source/rust/native-cli) [native-game]\n"
                "└── ring v0.17.14 []\n"
                "    [build-dependencies]\n"
                "    └── cc v1.14.0 []\n"
            )
            path.write_text(graph, encoding="utf-8")
            actual = tool.graph_evidence(path)
            self.assertEqual(["cc", "np-native-cli", "ring"], actual["package_names"])
            path.write_text(graph + "        └── pyo3-build-config v0.27.2 []\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "pyo3-build-config"):
                tool.graph_evidence(path)

    def test_linux_trace_requires_successful_runner_exec_and_rejects_failed_reentry_attempts(self):
        tool = load_tool("linux")
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "trace.1"
            initial = 'execve("/app/np_native", ["/app/np_native"], 0x0) = 0\n'
            thread = "clone(child_stack=NULL, flags=CLONE_VM|CLONE_THREAD) = 5\n"
            network = "socket(AF_UNIX, SOCK_STREAM, 0) = -1 EAFNOSUPPORT\n"
            denied = 'execve("/usr/bin/python", ["python"], 0x0) = -1 ENOENT\n'
            path.write_text(initial + thread, encoding="utf-8")
            self.assertEqual(0, tool.trace_result([path])["attempted_rules_fallbacks"])
            for mutation in (initial + network, initial + denied, initial.replace("= 0", "= -1 ENOENT")):
                path.write_text(mutation, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "launch or possible host re-entry"):
                    tool.trace_result([path])


def phase_name(phase, step):
    return step if phase == "combat" else phase


def seat_index(value):
    return None if value is None else ord(value) - ord("A")


class NativeAdapterWitness:
    def __init__(self, case, catalog, start):
        self.case = case
        self.game = catalog.restore(start)

    def packet(self, seat=None):
        return json.loads(self.game.observe(seat))

    def row(self, label):
        state = self.packet()["state"]
        players = list(state["players"].values())
        turn = state["turn"]
        return {
            "label": label,
            "phase": phase_name(turn["phase"], turn["step"]),
            "active": seat_index(turn["active"]),
            "priority": seat_index(turn["priority"]),
            "life": [row["life"] for row in players],
            "hand_sizes": [row["hand_n"] for row in players],
            "red_mana": [row["mana"].get("R", 0) for row in players],
            "battlefield": [[card["n"] for card in row["bf"]] for row in players],
            "graveyard": [[card["n"] for card in row["gy"]] for row in players],
            "stack": [[seat_index(row["ctl"]), row["n"]] for row in state["stack"]],
        }

    def play(self, actor, action, *, source=None, target=None):
        packet = self.packet(actor)
        decision = packet["decision"]
        self.case.assertIsNotNone(decision, f"No native decision for {actor}")
        self.case.assertEqual(chr(ord("A") + actor), decision["actor"])
        offers = [offer for offer in decision["legal_actions"] if offer["action"] == action]
        if source is not None:
            player = packet["state"]["players"][decision["actor"]]
            zone = "bf" if action == "activate" else "hand"
            (card,) = [row for row in player[zone] if row["n"] == source]
            offers = [offer for offer in offers if offer.get("source") == card["id"]]
        (offer,) = offers
        choices = {}
        if target is not None:
            target_label = chr(ord("A") + target)
            (target_slot,) = [
                field for field in offer["form"]["fields"]
                if any(row["value"] == target_label for row in field.get("options", ()))
            ]
            choices[target_slot["name"]] = [target_label]
        command = {
            "expected_revision": packet["state"]["rev"],
            "decision_id": int(decision["id"]),
            "offer_id": int(offer["id"]),
            "choices": choices,
        }
        if action == "cast" and actor == 0:
            before = self.game._snapshot()
            rejected = json.loads(self.game.submit(1, json.dumps(command).encode()))
            self.case.assertEqual({"ok": False, "code": "foreign_pilot"}, rejected)
            self.case.assertEqual(before, self.game._snapshot())
        result = json.loads(self.game.submit(actor, json.dumps(command).encode()))
        self.case.assertTrue(result["ok"], result)
        self.case.assertEqual(command["expected_revision"] + 1, result["revision"])


class PythonReferenceWitness:
    def __init__(self, case, database, deck, seats):
        from common import keep_all, prepare_fixture_main_phase, reset_rules_fixture_session
        from quorune import CommanderSession, GameConfig
        from quorune.turn_step_owner import TURN_STEPS

        self.case = case
        self.seats = [chr(ord("A") + index) for index in range(seats)]
        config = GameConfig(
            seed=19357,
            starting_life=40,
            auto_pass_empty_priority=False,
            manual_active_main_phase=True,
            semantic_policy="trusted_only",
        )
        self.session = CommanderSession.create(
            database, {seat: deck for seat in self.seats}, config=config, seed=19357, first_player="A",
        )
        keep_all(self.session)
        reset_rules_fixture_session(self.session)
        engine = self.session.engine
        for seat in self.seats:
            for object_id in tuple(self.session.state.players[seat].zones["hand"]):
                engine.move_card(object_id, "library", log=False, semantic_events=False)
        for seat, name, zone in (
            ("A", "Mountain", "hand"),
            ("A", "Lightning Bolt", "hand"),
            ("B", "Mountain", "battlefield"),
            ("B", "Lightning Bolt", "hand"),
            ("B", "Grizzly Bears", "hand"),
        ):
            source = self.find(seat, name, "library")
            engine.move_card(source.object_id, zone, log=False, semantic_events=False)
        self.session.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        prepare_fixture_main_phase(self.session, "A")

    def find(self, seat, name, zone):
        cards = self.session.state.cards
        return next(
            cards[object_id] for object_id in self.session.state.players[seat].zones[zone]
            if cards[object_id].printed_name == name
        )

    def row(self, label):
        state = self.session.state
        players = [state.players[seat] for seat in self.seats]
        return {
            "label": label,
            "phase": phase_name(state.phase, state.step),
            "active": seat_index(state.active_player),
            "priority": seat_index(state.priority_player),
            "life": [row.life for row in players],
            "hand_sizes": [len(row.zones["hand"]) for row in players],
            "red_mana": [row.mana_pool.get("R", 0) for row in players],
            "battlefield": [[state.cards[key].printed_name for key in row.zones["battlefield"]] for row in players],
            "graveyard": [[state.cards[key].printed_name for key in row.zones["graveyard"]] for row in players],
            "stack": [[seat_index(row.controller), state.cards[row.card_object_id].printed_name] for row in state.stack],
        }

    def play(self, actor, action, *, source=None, target=None):
        seat = self.seats[actor]
        principal = f"pilot:{seat}"
        packet = self.session.packet(principal, full=True)
        self.case.assertIsNotNone(packet["decision"], f"No reference decision for {actor}")
        offers = packet["decision"]["ctx"]["legal"]["actions"]
        if source is None:
            (offer,) = [item for item in offers if item["id"] == action]
        else:
            card = self.find(seat, source, "battlefield" if action == "activate" else "hand")
            (offer,) = [
                item for item in offers
                if item.get("action") == action
                and (item.get("source") == card.ref or item.get("card") == card.ref
                     or card.ref in item["id"].split(":"))
            ]
        command = {"action_id": offer["id"]}
        if action == "cast":
            command.update(targets=[self.seats[target]], pay="auto")
        result = self.session.act(principal, command)
        self.case.assertTrue(result.ok, (action, result.summary))


def scripted_exchange(witness, seats):
    rows = [witness.row("start")]

    def step(label, actor, action, **kwargs):
        witness.play(actor, action, **kwargs)
        rows.append(witness.row(label))

    def pass_round(first):
        for offset in range(seats):
            witness.play((first + offset) % seats, "pass")

    step("a_land", 0, "play_land", source="Mountain")
    step("a_mana", 0, "activate", source="Mountain")
    step("a_cast", 0, "cast", source="Lightning Bolt", target=1)
    step("offer_b", 0, "pass")
    step("b_mana", 1, "activate", source="Mountain")
    step("b_cast", 1, "cast", source="Lightning Bolt", target=0)
    pass_round(1)
    rows.append(witness.row("response_resolved"))
    pass_round(0)
    rows.append(witness.row("original_resolved"))
    pass_round(0)
    rows.append(witness.row("beginning_combat"))
    return rows


def reference_deck(pack):
    from quorune.deck import DeckDefinition, DeckEntry

    card_names = {card["id"]: card["name"] for card in pack["cards"]}
    expected = {"Mountain", "Grizzly Bears", "Lightning Bolt"}
    definition = next(
        row for row in pack["decks"]
        if expected <= {card_names[entry["card"]] for entry in row["main"]}
    )
    commander = card_names[definition["commander"]]
    main = [DeckEntry(card_names[entry["card"]], entry["quantity"]) for entry in definition["main"]]
    return DeckDefinition(definition["name"], [DeckEntry(commander, 1, "commander"), *main], [commander])


@unittest.skipUnless(
    PROOF_DIRECTORY and PACK_PATH and REFERENCE_DB,
    "requires centrally prepared M1 bundle, native fixture receipts and pinned reference database",
)
class NativeGameDifferentialWitnessTests(unittest.TestCase):
    def test_application_adapter_and_python_reference_match_real_bolt_witness(self):
        from quorune.carddb import CardDatabase
        from quorune.native_rules import native

        pack = Path(PACK_PATH).read_bytes()
        root = Path(PROOF_DIRECTORY)
        references = {row["seats"]: row["steps"] for row in json.loads(
            (root / "native-bolt-transcript.json").read_bytes()
        )}
        self.assertEqual({2, 4}, references.keys())
        catalog = native.NativeGameCatalog(pack)
        deck = reference_deck(json.loads(pack))
        with CardDatabase(REFERENCE_DB) as database:
            for player_count in (2, 4):
                with self.subTest(seats=player_count):
                    start = (root / f"strict-start-{player_count}.json").read_bytes()
                    adapter = NativeAdapterWitness(self, catalog, start)
                    owner_hand = adapter.packet(1)["state"]["players"]["B"]["hand"]
                    (sentinel,) = [row for row in owner_hand if row["n"] == "Grizzly Bears"]
                    for packet in (adapter.packet(), adapter.packet(0)):
                        self.assertNotIn(sentinel["id"], json.dumps(packet))
                        self.assertNotIn("Grizzly Bears", json.dumps(packet))
                        self.assertNotIn('"incarnation"', json.dumps(packet))
                    native_rows = scripted_exchange(adapter, player_count)
                    self.assertEqual(references[player_count], native_rows)

                    reference = PythonReferenceWitness(self, database, deck, player_count)
                    private_ref = reference.find("B", "Grizzly Bears", "hand").ref
                    for principal in ("spectator", "pilot:A"):
                        packet = reference.session.packet(principal, full=True)
                        self.assertNotIn(private_ref, json.dumps(packet))
                    self.assertEqual(native_rows, scripted_exchange(reference, player_count))


if __name__ == "__main__":
    unittest.main()
