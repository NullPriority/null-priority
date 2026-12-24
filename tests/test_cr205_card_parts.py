"""Independent controls for November CR parts of a card.

The CR groups below are proposed assertion mappings only. Variant type lines,
physical layout, and support for specific named cards need separate review.
"""

from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from quorune.characteristic_evaluation import render_layered_type_line, type_parts
from quorune.compiler import oracle_source_text as source
from quorune.continuous_effects import Layer
from quorune.object_query import ObjectQueryResult
from quorune.rules.casting.public_conditions import legendary_spell_cast_is_legal
from quorune.rules.face_characteristic_values import printed_face_colors
from quorune.rules.legendary_sorcery import missing_legendary_enabler


class _CastTable:
    """Record all effective reads so that a private read fails even on denial."""

    def __init__(self):
        self.state = SimpleNamespace(
            cards={},
            players={seat: SimpleNamespace(zones={"battlefield": []}) for seat in "ABCD"},
        )
        self.reads = []

    def add(self, key, line, controller="A", *, owner="A", zone="battlefield", phased=False):
        self.state.cards[key] = SimpleNamespace(
            owner=owner, controller=controller, zone=zone, phased_out=phased,
            object_id=key, current_line=line,
        )
        if zone == "battlefield":
            self.state.players[controller].zones["battlefield"].append(key)

    def transfer(self, key, controller):
        permanent = self.state.cards[key]
        if permanent.zone == "battlefield":
            self.state.players[permanent.controller].zones["battlefield"].remove(key)
            self.state.players[controller].zones["battlefield"].append(key)
        permanent.controller = controller

    def _effective_card_data(self, card, *, maximum_layer=None):
        self.reads.append((card.object_id, maximum_layer))
        return {"type_line": card.current_line}


class LegendaryCastControls(unittest.TestCase):
    def check_pair(self, table, expected, reads):
        before = deepcopy(table.state)
        row = ObjectQueryResult(
            "spell", "s", "Test", "B", "A", "hand",
            types=("sorcery",), supertypes=("legendary",),
        )
        for decision, expected_layer in (
            (lambda: legendary_spell_cast_is_legal(table, "A", "Legendary Sorcery"), Layer.TYPE),
            (lambda: not missing_legendary_enabler(table, "A", row), None),
            (lambda: legendary_spell_cast_is_legal(table, "A", "Legendary Instant"), Layer.TYPE),
        ):
            table.reads.clear()
            self.assertIs(expected, decision())
            self.assertEqual([(key, expected_layer) for key in reads], table.reads)
            self.assertEqual(before, table.state)

    def test_legendary_cast_control_transfer_and_phasing(self):
        # 205.4e. The actor need not own the enabler or the proposed spell.
        table = _CastTable()
        table.add("hidden", "Legendary Creature", zone="hand")
        table.add("other", "Legendary Planeswalker", controller="C")
        table.add("gone", "Legendary Creature", zone="graveyard")
        table.add("transferred", "Legendary Creature", owner="D", controller="B")
        self.check_pair(table, False, ())
        permanent = table.state.cards["transferred"]
        table.transfer("transferred", "A")
        self.check_pair(table, True, ("transferred",))
        permanent.phased_out = True
        self.check_pair(table, False, ())
        permanent.phased_out = False
        permanent.current_line = "Legendary Planeswalker — Jace"
        self.check_pair(table, True, ("transferred",))
        table.transfer("transferred", "D")
        self.check_pair(table, False, ())

    def test_legendary_cast_cannot_combine_two_enablers(self):
        # 205.4e. Check the conjunction on one permanent in both scan orders.
        for order in (("a", "b"), ("b", "a")):
            with self.subTest(order=order):
                table = _CastTable()
                lines = {"a": "Legendary Artifact", "b": "Creature — Wizard"}
                for key in order:
                    table.add(key, lines[key])
                self.check_pair(table, False, order)
                table.state.cards["a"].current_line = "Legendary Artifact Creature"
                self.check_pair(table, True, order[:order.index("a") + 1])
                table.state.cards["a"].current_line = "Legendary Land"
                self.check_pair(table, False, order)

    def test_legendary_cast_adapter_does_not_widen_versioned_prohibition(self):
        table = _CastTable()
        table.add("unused", "Legendary Creature")
        for line in ("Instant", "Sorcery", "Legendary Artifact", "Legendary Creature"):
            self.assertTrue(legendary_spell_cast_is_legal(table, "A", line))
        row = ObjectQueryResult(
            "spell", "s", "Test", "A", "A", "hand",
            types=("instant",), supertypes=("legendary",),
        )
        self.assertFalse(missing_legendary_enabler(table, "A", row))
        self.assertEqual([], table.reads)
        table.state.cards.clear()
        for player in table.state.players.values():
            player.zones["battlefield"].clear()
        self.assertFalse(legendary_spell_cast_is_legal(table, "A", "Legendary Instant"))


class CardPartControls(unittest.TestCase):
    def test_typed_subtype_partitions(self):
        # 205.3j/k/p/q. Exercise the supported lines, including a shared spell type.
        groups = {
            "Planeswalker": ("Ajani", "Jace", "Teferi"),
            "Instant": ("Adventure", "Arcane", "Lesson", "Omen", "Trap"),
            "Sorcery": ("Adventure", "Arcane", "Lesson", "Omen", "Trap"),
            "Dungeon": ("Undercity",),
            "Battle": ("Siege",),
        }
        for kind, names in groups.items():
            self.assertEqual(({kind.lower()}, set(), set()), type_parts(kind))
            for name in names:
                with self.subTest(kind=kind, name=name):
                    line = f"{kind} — {name}"
                    expected = ({kind.lower()}, {name.lower()}, set())
                    parts = type_parts(line)
                    self.assertEqual(expected, parts)
                    parts[1].clear()
                    self.assertEqual(expected, type_parts(line))

    def test_layered_supertype_independence(self):
        # 205.4a-c/g. Change only one partition between successive projections.
        state = {
            "card_types": ("land",), "subtypes": ("forest",),
            "supertypes": ("basic", "snow"),
        }
        self.assertEqual("Basic Snow Land — Forest", render_layered_type_line(state))
        state["supertypes"] = ("snow",)
        self.assertEqual(({"land"}, {"forest"}, {"snow"}),
                         type_parts(render_layered_type_line(state)))
        state.update(card_types=("artifact", "creature"), subtypes=("golem",))
        self.assertEqual(({"artifact", "creature"}, {"golem"}, {"snow"}),
                         type_parts(render_layered_type_line(state)))
        state["supertypes"] = ("legendary", "world")
        self.assertEqual(({"artifact", "creature"}, {"golem"}, {"legendary", "world"}),
                         type_parts(render_layered_type_line(state)))
        self.assertEqual({"ongoing"}, type_parts("Ongoing Scheme")[2])
        self.assertEqual(set(), type_parts("Land — Forest")[2])

    def test_indicator_is_not_decorative_color(self):
        # 204.2. A costless face may have several indicator colors.
        face = {"mana_cost": "", "color_indicator": ["G", "U"], "color_identity": ["R"]}
        baseline = deepcopy(face)
        result = printed_face_colors(face)
        self.assertEqual(["U", "G"], result)
        result.clear()
        self.assertEqual(baseline, face)
        self.assertEqual(["U", "G"], printed_face_colors(face))
        self.assertEqual([], printed_face_colors(dict(face, color_indicator=[])))
        self.assertEqual(["W", "U", "G"], printed_face_colors(dict(face, mana_cost="{W}")))

    def test_reminder_boundaries_match_reference(self):
        # 207.1, 207.2, 207.2a. Nested, adjacent and inline groups have distinct boundaries.
        cases = (
            ("(Draw a card.)", True, ""),
            ("(A (nested) rule.) (Another.)", True, ""),
            ("Flying (This creature can fly.)", False, "Flying"),
            ("(Reminder.) Draw a card.", False, "Draw a card."),
            ("Draw a card.", False, "Draw a card."),
            ("(Reminder.) Draw a card. (More.)", False, "Draw a card."),
        )
        fallback = SimpleNamespace(
            is_standalone_parenthetical_reminder=lambda _: None,
            without_parenthetical_reminder=lambda _: None,
        )
        for backend in (source._quorune_rules_native, fallback):
            with patch.object(source, "_quorune_rules_native", backend):
                for line, standalone, functional in cases:
                    with self.subTest(line=line):
                        self.assertIs(standalone, source.is_standalone_parenthetical_reminder(line))
                        self.assertEqual(functional, source.without_parenthetical_reminder(line))
                for malformed in ("(Draw a card.", "(Draw.) )", "((Draw.)", ")("):
                    self.assertFalse(source.is_standalone_parenthetical_reminder(malformed))

    def test_ability_and_flavor_words_preserve_functional_body(self):
        # 207.2c/d. Neither prefix should consume a condition in the body.
        body = "Whenever a land you control enters, draw a card."
        for prefix in ("Landfall", "A New Dawn"):
            self.assertEqual(body, source.without_ability_word_label(f"{prefix} — {body}"))
        self.assertEqual(body, source.without_ability_word_label(body))
        for prefix in ("Whenever a land enters", "If you control a Forest", "To solve"):
            self.assertIsNone(source.without_ability_word_label(f"{prefix} — Draw a card."))

    def test_query_basic_and_snow_do_not_follow_names_or_subtypes(self):
        from quorune.object_query import ObjectQuerySpec, object_matches_query

        basic = ObjectQuerySpec(types_all=("land",), supertypes_all=("basic",))
        nonbasic = ObjectQuerySpec(types_all=("land",), excluded_supertypes=("basic",))
        snow = ObjectQuerySpec(supertypes_all=("snow",))
        nonsnow = ObjectQuerySpec(excluded_supertypes=("snow",))
        for name, line, expected in (
            ("Forest", "Land — Forest", (False, True, False, True)),
            ("Snow-Covered Forest", "Basic Land — Forest", (True, False, False, True)),
            ("Forest", "Basic Snow Land — Forest", (True, False, True, False)),
            ("Other", "Snow Land", (False, True, True, False)),
            ("Snow", "Creature — Elemental", (False, False, False, True)),
            ("Other", "Snow Artifact", (False, False, True, False)),
        ):
            with self.subTest(name=name, line=line):
                types, subs, supers = type_parts(line)
                row = ObjectQueryResult(
                    "id", "ref", name, "B", "C", "battlefield",
                    types=tuple(types), subtypes=tuple(subs), supertypes=tuple(supers),
                )
                self.assertEqual(expected, tuple(
                    object_matches_query(row, spec) for spec in (basic, nonbasic, snow, nonsnow)
                ))

    def test_legend_and_world_conflicts_use_distinct_groups(self):
        # 205.4d/f. Legends group by controller and current name. Worlds span players.
        from quorune.rules.legend_rule import LegendRulePermanentSnapshot, detect_legend_conflicts
        from quorune.state_based_actions import PermanentSnapshot, evaluate_permanent_state_based_actions

        def snapshot(key, seat, stamp, line, name):
            types, _, supers = type_parts(line)
            row = ObjectQueryResult(
                key, key, "Printed " + key, "D", seat, "battlefield",
                types=tuple(types), supertypes=tuple(sorted(supers)),
            )
            return (
                LegendRulePermanentSnapshot(row, name, ()),
                PermanentSnapshot(
                    key, controller=seat, world="world" in supers,
                    world_timestamp=stamp if "world" in supers else None,
                ),
            )

        shared = "Legendary World Enchantment"
        rows = (
            snapshot("a", "A", 1, shared, "Same"),
            snapshot("b", "A", 2, "Legendary Artifact", "Same"),
            snapshot("c", "C", 3, shared, "Same"),
            snapshot("d", "A", 4, "World Enchantment", "Same"),
            snapshot("e", "A", 5, "Legendary Creature", "Other"),
        )
        for ordered in (rows, rows[::-1]):
            legends, worlds = zip(*ordered)
            group, = detect_legend_conflicts(legends, player_order=("C", "A", "B", "D"))
            self.assertEqual(("A", ("a", "b")), (group.controller, group.object_ids))
            self.assertEqual(("a", "c"), evaluate_permanent_state_based_actions(worlds).world_rule)
            tied = snapshot("z", "B", 4, "World Enchantment", "Other")[1]
            self.assertEqual(("a", "c", "d", "z"),
                             evaluate_permanent_state_based_actions((*worlds, tied)).world_rule)


class PrintedCharacteristicsControls(unittest.TestCase):
    @staticmethod
    def record(**changes):
        from quorune.carddb import CardRecord

        fields = dict(
            oracle_id="card", name="Grounded", mana_cost="{G}", mana_value=1.0,
            type_line="Creature — Bird", oracle_text="", power="1", toughness="1",
            loyalty=None, defense=None, colors=("G",), color_identity=("G",),
            keywords=(), produced_mana=(), layout="normal", released_at="2026-01-01",
            legalities={}, faces=(), raw={},
        )
        return CardRecord(**{**fields, **changes})

    @staticmethod
    def card(**changes):
        from quorune.model import CardInstance

        fields = dict(
            object_id="id", ref="ref", oracle_id="card", printed_name="Grounded",
            owner="A", controller="A", zone="hand",
        )
        return CardInstance(**{**fields, **changes})

    def test_physical_printing_never_grants_flying(self):
        # 200.2, 203.1, 206.1, 207.1/2b/3. Compare whole execution inputs.
        from quorune.carddb_characteristics import base_card_characteristics

        card = self.card()
        baseline = base_card_characteristics(card, self.record())
        self.assertEqual([], baseline["keywords"])
        self.assertEqual("", baseline["executable_oracle_text"])
        for field, value in (
            ("illustration_id", "Flying"),
            ("artist", "Flying"),
            ("flavor_text", "Flying"),
            ("watermark", "Flying"),
            ("set", "fly"),
            ("rarity", "mythic"),
            ("collector_number", "100"),
        ):
            with self.subTest(field=field):
                changed = self.record(raw={field: value})
                self.assertEqual(baseline, base_card_characteristics(card, changed))
        printed = self.record(oracle_text="Flying", keywords=("Flying",))
        granted = base_card_characteristics(card, printed)
        self.assertEqual("Flying", granted["executable_oracle_text"])
        self.assertEqual(["Flying"], granted["keywords"])

    def test_token_projection_excludes_printing_fields(self):
        # 200.2/3. A token has characteristics without a physical printing.
        from quorune.carddb_characteristics import base_card_characteristics

        values = {
            "type_line": "Creature — Bird", "power": "1", "toughness": "2",
            "colors": ["U"], "oracle_text": "Flying", "keywords": ["Flying"],
            "artist": "Private", "collector_number": "987", "set": "abc",
            "illustration_id": "art", "flavor_text": "Vigilance", "watermark": "guild",
        }
        token = self.card(
            is_token=True, zone="battlefield", annotations={"token_characteristics": values},
        )
        projected = base_card_characteristics(token, None)
        for field in ("type_line", "power", "toughness", "colors", "oracle_text", "keywords"):
            self.assertEqual(values[field], projected[field])
        for field in ("artist", "collector_number", "set", "illustration_id", "flavor_text", "watermark"):
            self.assertNotIn(field, projected)
        projected["keywords"].append("Vigilance")
        self.assertEqual(["Flying"], base_card_characteristics(token, None)["keywords"])

    def test_active_face_selects_one_set_of_printed_parts(self):
        # 200.1/2, 204.2, 209.1. Values must not bleed through the other face.
        from quorune.carddb_characteristics import base_card_characteristics

        front = dict(
            name="Grounded", mana_cost="{G}", type_line="Creature — Bird",
            oracle_text="Reach", power="1", toughness="1",
        )
        back = dict(
            name="Ascended", type_line="Legendary Planeswalker — Jace",
            color_indicator=["U", "W"], oracle_text="+1: Scry 1.", loyalty="4",
        )
        record = self.record(layout="transform", faces=(front, back))
        before = deepcopy(record)
        for face, expected in (
            ("Grounded", ("Grounded", "{G}", "1", "1", None, ["G"], "Reach")),
            ("Ascended", ("Ascended", "", None, None, "4", ["W", "U"], "+1: Scry 1.")),
            ("Grounded", ("Grounded", "{G}", "1", "1", None, ["G"], "Reach")),
        ):
            card = self.card(zone="battlefield", active_face=face)
            projected = base_card_characteristics(card, record)
            self.assertEqual(expected, tuple(projected[key] for key in (
                "name", "mana_cost", "power", "toughness", "loyalty", "colors", "oracle_text",
            )))
        self.assertEqual(before, record)


class LoyaltyEntryControls(unittest.TestCase):
    def test_printed_loyalty_entry_and_new_object_activation_budget(self):
        # 209.1/2. A second ability on the same permanent shares its budget.
        from common import find_fixture_card, keep_all, load_assets, make_session
        from quorune.model import StackItem

        db, mishra, zimone = load_assets()
        self.addCleanup(db.close)
        session = make_session(db, mishra, zimone, players=2, seed=60602)
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        state = engine.state
        state.pending_decision = None
        state.active_player = state.priority_player = "A"
        state.phase, state.step = "precombat_main", "main"
        state.stack.clear()
        state.priority_passes = []
        walker = find_fixture_card(engine, "A", "Daretti, Scrap Savant")
        engine.move_card(walker.object_id, "hand", controller="A", log=False)
        self.assertEqual(3, int(engine._effective_card_data(walker)["loyalty"]))
        self.assertEqual(0, walker.counters.get("loyalty", 0))
        engine.move_card(walker.object_id, "battlefield", controller="A", log=False)
        self.assertEqual(3, walker.counters["loyalty"])
        plus, minus, _ = engine._activated_abilities(walker)
        self.assertEqual((2, -2), (plus.loyalty_delta, minus.loyalty_delta))
        self.assertEqual(("payable", None), engine._ability_availability("A", walker, plus))
        blocker = StackItem(
            stack_id="stack", ref="stack", kind="spell", controller="B", label="Pending",
        )
        state.stack.append(blocker)
        self.assertEqual(("unavailable", "loyalty_timing"),
                         engine._ability_availability("A", walker, plus))
        self.assertEqual(3, walker.counters["loyalty"])
        self.assertEqual([blocker], state.stack)
        state.stack.clear()
        engine._activate("A", {"source": walker.ref, "ability": plus.ability_id})
        self.assertEqual(5, walker.counters["loyalty"])
        state.stack.clear()
        self.assertEqual(("unavailable", "loyalty_already_activated"),
                         engine._ability_availability("A", walker, minus))
        self.assertEqual(5, walker.counters["loyalty"])
        engine.move_card(walker.object_id, "exile", controller="A", log=False)
        self.assertEqual(0, walker.counters.get("loyalty", 0))
        self.assertEqual(3, int(engine._effective_card_data(walker)["loyalty"]))
        engine.move_card(walker.object_id, "battlefield", controller="A", log=False)
        self.assertEqual(3, walker.counters["loyalty"])
        state.pending_decision = None
        state.priority_player = "A"
        new_plus = engine._activated_abilities(walker)[0]
        self.assertEqual(("payable", None), engine._ability_availability("A", walker, new_plus))


class CardPartBoundaryControls(unittest.TestCase):
    def test_legendary_reminders_require_matching_spell_and_keep_source_spans(self):
        # 205.4e, 207.2a. Bind structural meaning to the type line alone.
        for kind in ("instant", "sorcery"):
            reminder = (
                f"(You may cast a legendary {kind} only if you control "
                "a legendary creature or planeswalker.)"
            )
            other = "Instant" if kind == "sorcery" else "Sorcery"
            functional = "Draw a card."
            raw = reminder + "\r\n  " + functional
            for line, recognized in (
                ("Legendary " + kind.title(), True),
                ("Legendary " + other, False),
                (kind.title(), False),
                ("Legendary Artifact", False),
            ):
                with self.subTest(kind=kind, line=line):
                    self.assertIs(recognized, source.is_nonexecuting_standalone_reminder(
                        reminder, type_line=line,
                    ))
                    rows = list(source.material_source_lines(raw, type_line=line))
                    self.assertEqual(1 if recognized else 2, len(rows))
                    if not recognized:
                        self.assertEqual((reminder, ""), rows[0][:2])
                    original, body, span = rows[-1]
                    self.assertEqual((functional, functional), (original, body))
                    self.assertEqual((2, raw.index(functional), len(raw)),
                                     (span.line, span.start, span.end))
                    self.assertEqual(original, raw[span.start:span.end])
            for changed in (
                reminder.replace("planeswalker", "artifact"),
                reminder.replace("only if", "even if"),
                reminder + " " + functional,
            ):
                self.assertFalse(source.is_nonexecuting_standalone_reminder(
                    changed, type_line="Legendary " + kind.title(),
                ))

    def test_siege_reminder_requires_a_transforming_siege(self):
        # 205.3q and 207.2a. An arbitrary battle must not lose unsupported prose.
        reminder = (
            "(As a Siege enters, choose an opponent to protect it. You and others can attack it. "
            "When it's defeated, exile it, then cast it transformed.)"
        )
        for layout, line, retained in (
            ("transform", "Battle — Siege", False),
            ("normal", "Battle — Siege", True),
            ("transform", "Battle", True),
            ("transform", "Creature — Siege", True),
        ):
            with self.subTest(layout=layout, line=line):
                rows = list(source.material_source_lines(reminder, layout=layout, type_line=line))
                self.assertEqual([reminder] if retained else [], [row[0] for row in rows])

    def test_commander_legality_uses_oracle_status_across_printings(self):
        # 206.1/4. A different physical copy cannot override a ban or lose legality.
        from datetime import date
        from quorune.card_printing import CardPrinting
        from quorune.deck import DeckDefinition, DeckEntry, DeckLoader

        for status in ("legal", "banned", "not_legal"):
            record = PrintedCharacteristicsControls.record(legalities={"commander": status})
            loader = DeckLoader(SimpleNamespace(lookup={record.name: record}.__getitem__))
            for printing in (
                None,
                CardPrinting(set_code="lea", collector_number="1"),
                CardPrinting(set_code="m21", collector_number="100", language="fr"),
            ):
                with self.subTest(status=status, printing=printing):
                    deck = DeckDefinition("Printings", [DeckEntry(record.name, printing=printing)], [])
                    before = deepcopy(deck)
                    issues = loader.commander_legality_issues(deck, as_of=date(2026, 11, 6))
                    self.assertEqual(before, deck)
                    if status == "legal":
                        self.assertEqual([], issues)
                    else:
                        issue, = issues
                        self.assertEqual(("commander_illegal", status, record.name, False),
                                         (issue["code"], issue["legality"], issue["card"],
                                          issue["confirmable"]))


class CardPartGrounding(unittest.TestCase):
    """Inventory witnesses only. No runtime or variant admission follows from these."""

    def test_card_part_headings_and_direct_children(self):
        import json
        from common import ROOT
        from pinned_heading import check_heading

        sections = {
            "200": ("General", 3, "c910d474dcd724bff83ddedeb06bf1eceaf9fb3af7c76bb282be057f36e6dffa"),
            "203": ("Illustration", 1, "c659a0d0edc26cd3f94c4cd097b65ffd1bd0fbcaa291fbb09604749dc2c5122c"),
            "204": ("Color Indicator", 2, "3e30dfa9788841e7acf12001eb31fc8aa1141cd29938242059938119933a5f74"),
            "206": ("Expansion Symbol", 5, "9115f227475e4e45b2c327dd9885649f7b6c125a82673f572f8f37114d56f059"),
            "207": ("Text Box", 5, "dc7ec1ed1293da95dc997cb502bdb3023399a25dc1e658f3080038b916305970"),
            "209": ("Loyalty", 2, "cfa3d938c034534e07bbe485e8a7eb6cc4a7f50251a44532bbd82c2f4c1585b1"),
            "211": ("Hand Modifier", 1, "0bedb1fb93f8c0de13010b06a0ad14bc9eae59a74c285541696ff5e511b2386b"),
        }
        index = json.loads((ROOT / "rules/rule-index.json").read_text(encoding="utf-8"))
        pin = "524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829"
        self.assertEqual(pin, index["source_sha256"])
        for key, (title, count, digest) in sections.items():
            with self.subTest(key=key):
                row, = (row for row in index["rules"] if row["rule_id"] == key)
                self.assertEqual(pin, row["source_sha256"])
                self.assertEqual(digest, row["text_sha256"])
                self.assertIsNone(row["parent_rule_id"])
                self.assertEqual({"id": key, "title": title}, row["section"])
                children = [r for r in index["rules"] if r["parent_rule_id"] == key]
                self.assertCountEqual([f"{key}.{n}" for n in range(1, count + 1)],
                                      [r["rule_id"] for r in children])
                for child in children:
                    self.assertIn(key, child["dependency_ids"])
                    self.assertEqual(row["section"], child["section"])
        check_heading(self, "205.4", "abcdefgh", 1454, 10,
                      "2d394b70944060de40b1f533b13ac4699027300d8c26d201f956ac2da928c569")

    def test_nonmechanical_definition_sources(self):
        import json
        from common import ROOT

        # Key each distinct printed convention to its full November text.
        definitions = {
            # Circular indicator by the type line, distinct from a casting cost.
            "204.1": "3a502fa38d895f9af136c9b03075d4e8d9aedc59a8ec7b1eddacebaec677b4cf",
            # Planar names include multiword names. Tokenized word matches are insufficient.
            "205.3n": "7fd4af03b354a975bc1aec18c9aafe79047ca3d81ee9a8595cf27e5237c369cc",
            # Phenomenon, scheme, vanguard and conspiracy have no subtypes.
            "205.3r": "1053a4d88191d44dd0db05f7f0e23ba4181867190e7e5c82d130728339b58275",
            # Symbol rarity conventions include historical and special-print exceptions.
            "206.2": "08e7f2f854939e4879a13f74cc459abf968324f718d49d5a5d6078632fcfdfeb",
            # Expansion archive reference.
            "206.5": "e1cbd228f26fb92f480d70de5ae177d6854457a5c29c154f9089f757eb0e507e",
        }
        index = json.loads((ROOT / "rules/rule-index.json").read_text(encoding="utf-8"))
        self.assertEqual("524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829",
                         index["source_sha256"])
        for key, digest in definitions.items():
            with self.subTest(key=key):
                row, = (r for r in index["rules"] if r["rule_id"] == key)
                parent = "205.3" if key.startswith("205.") else key.split(".")[0]
                self.assertEqual(index["source_sha256"], row["source_sha256"])
                self.assertEqual((parent, [parent], digest),
                                 (row["parent_rule_id"], row["dependency_ids"], row["text_sha256"]))


class SubtypeCorrelationControls(unittest.TestCase):
    def test_exact_november_type_sets_and_library_selection(self):
        # 205.3j/k. Independent list includes types without available printings.
        from quorune.compiler.fixed_library_selection_templates import _term_predicates
        from quorune.object_query import ObjectQuerySpec
        from quorune.type_subtype_vocabulary import (
            CORRELATED_CARD_TYPE_SUBTYPES, PLANESWALKER_SUBTYPES, correlated_subtypes,
        )

        walkers = """
            Ajani Aminatou Angrath Arlinn Arzakon Ashiok Bahamut Basri Bolas Calix
            Chandra Comet Dack Dakkon Daretti Davriel Dellian Dihada Domri Dovin
            Dyfed Ellywick Elminster Elspeth Estrid Feroz Freyalise Garruk Gideon
            Greensleeves Grist Guff Huatli Jace Jared Jaya Jeska Kaito Karn Kasmina
            Kaya Kiora Koth Liliana Lolth Lukka Minsc Mordenkainen Nahiri Narset Niko
            Nissa Nixilis Oko Quintorius Ral Rowan Saheeli Samut Sarkhan Serra Sifa
            Sivitri Sorin Szat Tamiyo Tasha Teferi Teyo Tezzeret Thomil Tibalt Tyvar
            Ugin Urza Venser Vivien Vraska Vronos Will Windgrace Worzel Wrenn Xenagos
            Yanggu Yanling Zariel
        """.split()
        spells = "Adventure Arcane Lesson Omen Trap".split()
        # Full CR 205.3j set lives in CORRELATED_CARD_TYPE_SUBTYPES; compiler/admission
        # keeps the narrower Commander-pool PLANESWALKER_SUBTYPES set.
        self.assertCountEqual([name.lower() for name in walkers], CORRELATED_CARD_TYPE_SUBTYPES["planeswalker"])
        non_commander_walkers = CORRELATED_CARD_TYPE_SUBTYPES["planeswalker"] - PLANESWALKER_SUBTYPES
        mixed = walkers + spells + ["Siege", "Undercity", "Unknown Planet"]
        self.assertEqual(set(walkers), correlated_subtypes(mixed, ("Planeswalker",)))
        for kind in ("Instant", "Sorcery"):
            self.assertEqual(set(spells), correlated_subtypes(mixed, (kind,)))
        for name in walkers + spells + ["Siege"]:
            with self.subTest(name=name):
                if name.lower() in non_commander_walkers:
                    self.assertIsNone(_term_predicates(f"a {name} card"))
                else:
                    expected = ObjectQuerySpec(zones=("library",), subtypes_any=(name.lower(),))
                    self.assertEqual((expected.to_dict(),), _term_predicates(f"a {name} card"))
        for rejected in ("Unknown Planet", "Worzell", "New Phyrexia", "Undercity", "Sieges"):
            self.assertIsNone(_term_predicates(rejected))

    def test_every_planar_term_reconstructs_the_pinned_inventory(self):
        # Rebuild the complete clause using the November ordering convention.
        # A missing term, an extra term, or a broken multiword split changes the digest.
        import hashlib
        from quorune.type_subtype_vocabulary import PLANAR_SUBTYPES

        def digest(terms):
            names = [
                name.title().replace("'S", "’s")
                for name in sorted(terms, key=lambda term: term.removeprefix("the "))
            ]
            body = (
                "Planes have their own unique set of subtypes; these subtypes are called "
                "planar types. The planar types are " + ", ".join(names[:-1])
                + ", and " + names[-1] + "."
            )
            return hashlib.sha256(body.encode("utf-8")).hexdigest()

        expected = "7fd4af03b354a975bc1aec18c9aafe79047ca3d81ee9a8595cf27e5237c369cc"
        self.assertEqual(expected, digest(PLANAR_SUBTYPES))
        self.assertNotEqual(expected, digest(PLANAR_SUBTYPES - {"new earth"}))
        self.assertNotEqual(expected, digest(PLANAR_SUBTYPES | {"planet"}))

    def test_planar_and_variant_boundaries(self):
        from quorune.type_subtype_vocabulary import (
            CARD_TYPE_SUBTYPES, PLANAR_SUBTYPES, correlated_subtypes,
        )

        # 205.3n/p/q/r. Preserve the supplied spelling of actual correlated values.
        planes = (
            "The Abyss", "Alfava Metraxis", "Androzani Minor", "Bolas’s Meditation Realm",
            "The Dalek Asylum", "Horsehead Nebula", "The Library", "New Earth",
            "New Phyrexia", "Outside Mutter’s Spiral", "Serra's Realm", "Unknown Planet",
            "Earth", "Phyrexia", "Time", "Spacecraft", "Zhalfir",
        )
        suspects = (*planes, "New", "Serra", "Realm", "Planet", "Undercity", "Siege")
        # CR 311.3 permits at most one recognized planar subtype on a Plane.
        with self.assertRaisesRegex(ValueError, "single recognized planar subtype"):
            correlated_subtypes(suspects, ("PLANE",))
        for plane in planes:
            with self.subTest(plane=plane):
                self.assertEqual({plane}, correlated_subtypes(
                    (plane, "New", "Serra", "Realm", "Planet", "Undercity", "Siege"), ("PLANE",),
                ))
        self.assertEqual({"Undercity"}, correlated_subtypes(suspects, ("dungeon",)))
        self.assertEqual({"Siege"}, correlated_subtypes(suspects, ("battle",)))
        self.assertEqual({"Undercity", "Siege"},
                         correlated_subtypes(suspects, ("dungeon", "battle")))
        for kind in ("phenomenon", "scheme", "vanguard", "conspiracy"):
            self.assertEqual(set(), correlated_subtypes(suspects, (kind,)))
        self.assertTrue(PLANAR_SUBTYPES.isdisjoint({"new", "unknown", "planet", "realm"}))
        self.assertTrue({"plane", "dungeon"}.isdisjoint(CARD_TYPE_SUBTYPES))

    def test_type_replacement_keeps_only_correlated_terms_in_rust_and_reference(self):
        # 205.3j/k/n/p/q/r, 205.4b. Require a real native result, then force
        # the independent operation-by-operation path over the same proposal.
        from quorune import continuous_native
        from quorune.continuous_effects import (
            CharacteristicState, ContinuousEffect, ContinuousOperation,
            evaluate_continuous_effects,
        )

        def evaluate(base, operation, *, expects_native=False):
            plan = (ContinuousEffect("replace", "source", Layer.TYPE, "4", 1, (operation,)),)
            native = continuous_native.evaluate_static_layers(
                deepcopy(base), plan, {}, (), track_temporary_pt=False,
            )
            self.assertIsNotNone(native)
            with patch.object(continuous_native, "evaluate_static_layers", return_value=None) as bulk:
                reference = evaluate_continuous_effects(deepcopy(base), plan)
                # evaluate_continuous_effects routes subtype-correlated TYPE
                # changes through the canonical Python owner rather than bulk native.
                if expects_native:
                    bulk.assert_called_once()
                else:
                    bulk.assert_not_called()
            self.assertEqual(reference, native)
            return native.characteristics

        for kind, kept in (
            ("Planeswalker", {"Arzakon", "Worzel"}), ("Dungeon", {"Undercity"}),
            ("Plane", {"New Phyrexia"}), ("Battle", {"Siege"}),
            ("Sorcery", {"Trap"}), ("Instant", {"Trap"}), ("Vanguard", set()),
        ):
            with self.subTest(kind=kind):
                base = CharacteristicState(
                    "Mixed", controller="A", card_types={"Artifact"}, supertypes={"Snow"},
                    subtypes={"Arzakon", "Worzel", "Undercity", "New Phyrexia",
                              "Siege", "Trap"},
                )
                result = evaluate(base, ContinuousOperation("set_types", [kind]))
                self.assertEqual([kind], result["card_types"])
                self.assertEqual(["Snow"], result["supertypes"])
                self.assertEqual(kept, set(result["subtypes"]))
        with self.assertRaisesRegex(ValueError, "single recognized planar subtype"):
            evaluate_continuous_effects(
                CharacteristicState(
                    "Mixed", controller="A", card_types={"Artifact"},
                    subtypes={"New Phyrexia", "Serra's Realm"},
                ),
                (ContinuousEffect("replace", "source", Layer.TYPE, "4", 1,
                                  (ContinuousOperation("set_types", ["Plane"]),)),),
            )
        base = CharacteristicState(
            "Mixed", controller="A", card_types={"Creature", "Planeswalker"},
            supertypes={"Legendary"}, subtypes={"Thomil", "Wizard"},
            power=1, toughness=1,
        )
        result = evaluate(base, ContinuousOperation("remove_planeswalker_card_type"))
        self.assertEqual(["Creature"], result["card_types"])
        self.assertEqual(["Wizard"], result["subtypes"])
        self.assertEqual(["Legendary"], result["supertypes"])
        result = evaluate(base, ContinuousOperation("remove_types", ["Legendary"], "supertypes"),
                          expects_native=True)
        self.assertEqual([], result["supertypes"])
        self.assertEqual(["Creature", "Planeswalker"], result["card_types"])
        self.assertEqual(["Thomil", "Wizard"], result["subtypes"])


class LegendaryCastIntegration(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Reuse the exact original-card fixture without inheriting its test methods.
        from test_fixed_public_zone_moves import LegendarySpellExileNativeTests

        LegendarySpellExileNativeTests.setUpClass.__func__(cls)

    def test_offer_and_proposal_recheck_after_phasing_then_replay(self):
        from quorune.record import authoritative_state_hash
        from quorune.rules.casting.model import CastProposalError, CastProposalRequest
        from quorune.rules.casting.proposal import build_cast_offer, build_cast_proposal
        from quorune.semantic_runtime.static_cast_rules import static_cast_prohibition_reason

        session = self.session(2050405)
        engine = session.engine
        blast = self.add(engine, "Urza's Ruinous Blast", zone="hand")
        enabler = self.add(engine, "Isamaru, Hound of Konda")
        opponent = self.add(engine, "Karn, Scion of Urza", seat="B")
        # Supply starting loyalty so CR 704.5i does not move Karn to the graveyard.
        opponent.counters["loyalty"] = int(engine.card_db.lookup("Karn, Scion of Urza", fuzzy=False).loyalty)
        artifact = self.add(engine, "Sol Ring", seat="C")
        self.assert_closed(session, blast)
        self.prepare(session, mana={"C": 4, "W": 1})
        self.assertEqual("payable", build_cast_offer(engine, "A", blast).status)
        request = CastProposalRequest("A", blast.ref, ("hand",))

        # The active player cannot rely on an earlier offer or another seat's walker.
        enabler.phased_out = True
        self.prepare(session, mana={"C": 4, "W": 1})
        before = authoritative_state_hash(session.state)
        self.assertEqual("legendary_sorcery_missing_enabler",
                         static_cast_prohibition_reason(engine, "A", blast))
        self.assertEqual("legendary_spell_cast_restriction",
                         build_cast_offer(engine, "A", blast).reason)
        with self.assertRaises(CastProposalError) as denied:
            build_cast_proposal(engine, request)
        self.assertEqual("legendary_spell_cast_restriction", denied.exception.reason)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual("hand", blast.zone)
        self.assertEqual([], session.state.stack)

        enabler.phased_out = False
        self.prepare(session, mana={"C": 4, "W": 1})
        self.assertIsNone(static_cast_prohibition_reason(engine, "A", blast))
        self.assertEqual("payable", build_cast_offer(engine, "A", blast).status)
        self.checkpoint(session)
        self.cast(session, "A", blast)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[blast.object_id].zone)
        self.assertEqual("exile", session.state.cards[artifact.object_id].zone)
        for legend in (enabler, opponent):
            self.assertEqual("battlefield", session.state.cards[legend.object_id].zone)
        self.replay(session, load=True)

    def test_legacy_static_version_cannot_disable_proposal_restriction(self):
        from quorune.record import authoritative_state_hash
        from quorune.rules.casting.model import CastProposalError, CastProposalRequest
        from quorune.rules.casting.proposal import build_cast_offer, build_cast_proposal
        from quorune.semantic_runtime.static_cast_rules import static_cast_prohibition_reason

        session = self.session(2050406)
        engine = session.engine
        blast = self.add(engine, "Urza's Ruinous Blast", zone="hand")
        self.add(engine, "The One Ring")
        self.add(engine, "Isamaru, Hound of Konda", seat="C")
        self.prepare(session, mana={"C": 4, "W": 1})
        session.state.legendary_sorcery_rule_version = None
        before = authoritative_state_hash(session.state)
        self.assertIsNone(static_cast_prohibition_reason(engine, "A", blast))
        self.assertEqual("legendary_spell_cast_restriction",
                         build_cast_offer(engine, "A", blast).reason)
        with self.assertRaises(CastProposalError) as rejected:
            build_cast_proposal(engine, CastProposalRequest("A", blast.ref, ("hand",)))
        self.assertEqual("legendary_spell_cast_restriction", rejected.exception.reason)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session.state.legendary_sorcery_rule_version = 1
        self.assertEqual("legendary_sorcery_missing_enabler",
                         static_cast_prohibition_reason(engine, "A", blast))
