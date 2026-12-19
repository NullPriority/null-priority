from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import (
    add_fixture_permanent,
    assert_fixture_replays,
    make_rules_fixture_session,
    prepare_fixture_main_phase,
    register_current_fixture_programs,
)
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.entry_reveal_templates import entry_reveal_spec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.entry_reveal import ENTRY_REVEAL_CAPABILITY, EntryRevealSpec
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import checkpoint_envelope
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.semantics import SemanticRegistry


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)


def _registry_downgrading(capability_id: str) -> CapabilityRegistry:
    raw = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
    found = False
    for entry in raw["capabilities"]:
        if entry["id"] == capability_id:
            entry["status"] = "implemented"
            found = True
    if not found:
        raise AssertionError(f"Unknown capability {capability_id}")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "caps.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        return CapabilityRegistry.from_path(path)


class ReplacementFamilyWave1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition(
            "Replacement Family Wave 1 Deck",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 39),
            ],
            ["Isamaru, Hound of Konda"],
        )
        cls.caps = load_default_capability_registry()
        cls.prepared = {}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _session(self, seed: int):
        return make_rules_fixture_session(
            self.db,
            self.deck,
            self.deck,
            seed=seed,
            players=2,
            prepared_rules_by_players=self.prepared,
        )

    def _add_card(self, session, name: str, *, seat: str, zone: str, ref: str) -> CardInstance:
        engine = session.engine
        record = self.db.lookup(name)
        register_current_fixture_programs(
            self.db, engine.semantics, (record,),
            capability_registry=self.caps,
            profile=engine.state.config.review_profile,
        )
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def _strict_bind_ok(self, name: str, registry: CapabilityRegistry | None = None) -> tuple[bool, tuple[str, ...]]:
        caps = registry if registry is not None else self.caps
        record = self.db.lookup(name)
        program = compile_best_available_card_program(
            self.db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=caps,
            capability_profile="commander_review",
        )
        bound = bind_card_program_runtime(program, capability_registry=caps, profile="commander_review")
        return bool(bound["strict_capability_ready"]), tuple(bound.get("blockers") or ())

    def _choose_replacement_containing(self, session, needle: str) -> None:
        decision = session.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual("replacement.order", decision.kind)
        principal = session.pending_principals()[0]
        ctx = session.packet(principal, full=True)["decision"]["ctx"]
        options = ctx.get("options") or ctx.get("effects") or ctx.get("legal_actions") or []
        chosen = None
        for row in options:
            label = str(row.get("label") or "") if isinstance(row, dict) else str(row)
            if needle in label:
                chosen = row.get("id") or row.get("effect_id") if isinstance(row, dict) else row
                break
        self.assertIsNotNone(chosen, f"Could not find replacement matching {needle!r} in {options!r}")
        res = session.act(principal, {"action_id": "choose", "replacement": chosen})
        self.assertTrue(res.ok, res.summary)

    def _play_land_and_choose(self, session, land: CardInstance, *, choice_needle: str | None = None) -> None:
        res = session.act("pilot:A", {"action_id": f"play-land:{land.ref}"})
        if not res.ok:
            res = session.act("pilot:A", {"action_id": "play_land", "card": land.ref})
        self.assertTrue(res.ok, res.summary)
        for _ in range(10):
            dec = session.state.pending_decision
            if dec is None:
                return
            if dec.kind == "priority":
                return
            if dec.kind == "replacement.order":
                principal = session.pending_principals()[0]
                ctx = session.packet(principal, full=True)["decision"]["ctx"]
                options = ctx.get("options") or ctx.get("effects") or ctx.get("legal_actions") or []
                labels = [str(row.get("label") or "") for row in options if isinstance(row, dict)]
                if any("choose color" in lbl for lbl in labels):
                    self._choose_replacement_containing(session, "choose color W")
                else:
                    self._choose_replacement_containing(session, choice_needle or "without revealing")
            elif dec.kind == "semantic.choice":
                pick = session.act("pilot:A", {"action_id": "choose", "option": "W"})
                self.assertTrue(pick.ok, pick.summary)
            else:
                self.fail(f"Unexpected decision kind: {dec.kind!r}")

    def test_repl1_fortified_beachhead_enters_tapped_without_soldier_and_untapped_with_control_or_reveal(self) -> None:
        # Case A: neither Soldier in hand nor on battlefield -> enters tapped
        session_tapped = self._session(81101)
        land_a = self._add_card(session_tapped, "Fortified Beachhead", seat="A", zone="hand", ref="fb_a")
        prepare_fixture_main_phase(session_tapped, "A")
        session_tapped.initial_checkpoint = checkpoint_envelope(session_tapped.state)
        self._play_land_and_choose(session_tapped, land_a)
        cur_a = session_tapped.state.cards[land_a.object_id]
        self.assertEqual("battlefield", cur_a.zone)
        self.assertTrue(cur_a.tapped)
        assert_fixture_replays(self, session_tapped, self.db, "fortified_beachhead_tapped")

        # Case B: control a Soldier (no Soldier in hand) -> enters untapped
        session_ctrl = self._session(81102)
        land_b = self._add_card(session_ctrl, "Fortified Beachhead", seat="A", zone="hand", ref="fb_b")
        add_fixture_permanent(session_ctrl.engine, self.db, seat="A", name="Elite Vanguard", ref="fb_sold_bf")
        prepare_fixture_main_phase(session_ctrl, "A")
        session_ctrl.initial_checkpoint = checkpoint_envelope(session_ctrl.state)
        self._play_land_and_choose(session_ctrl, land_b)
        cur_b = session_ctrl.state.cards[land_b.object_id]
        self.assertEqual("battlefield", cur_b.zone)
        self.assertFalse(cur_b.tapped)
        assert_fixture_replays(self, session_ctrl, self.db, "fortified_beachhead_control_soldier")

        # Case C: opponent controls a Soldier (you do not) -> still enters tapped
        session_opp = self._session(81103)
        land_c = self._add_card(session_opp, "Fortified Beachhead", seat="A", zone="hand", ref="fb_c")
        add_fixture_permanent(session_opp.engine, self.db, seat="B", name="Elite Vanguard", ref="fb_opp_sold")
        prepare_fixture_main_phase(session_opp, "A")
        session_opp.initial_checkpoint = checkpoint_envelope(session_opp.state)
        self._play_land_and_choose(session_opp, land_c)
        cur_c = session_opp.state.cards[land_c.object_id]
        self.assertEqual("battlefield", cur_c.zone)
        self.assertTrue(cur_c.tapped)
        assert_fixture_replays(self, session_opp, self.db, "fortified_beachhead_opp_soldier_tapped")

        # Case D: Soldier in hand (none on battlefield) -> reveal enters untapped
        session_rev = self._session(81104)
        land_d = self._add_card(session_rev, "Fortified Beachhead", seat="A", zone="hand", ref="fb_d")
        sold_d = self._add_card(session_rev, "Elite Vanguard", seat="A", zone="hand", ref="fb_sold_hand")
        prepare_fixture_main_phase(session_rev, "A")
        session_rev.initial_checkpoint = checkpoint_envelope(session_rev.state)
        self._play_land_and_choose(session_rev, land_d, choice_needle="Reveal Elite Vanguard")
        cur_d = session_rev.state.cards[land_d.object_id]
        self.assertEqual("battlefield", cur_d.zone)
        self.assertFalse(cur_d.tapped)
        self.assertEqual(set(session_rev.engine.seats), set(session_rev.state.cards[sold_d.object_id].known_to))
        assert_fixture_replays(self, session_rev, self.db, "fortified_beachhead_reveal_soldier")

    def test_repl1_temple_of_the_dragon_queen_controls_dragon_and_enters_untapped(self) -> None:
        # Case A: control a Dragon -> enters untapped and lets you choose color
        session_yes = self._session(81105)
        land_y = self._add_card(session_yes, "Temple of the Dragon Queen", seat="A", zone="hand", ref="tdq_y")
        add_fixture_permanent(session_yes.engine, self.db, seat="A", name="Shivan Dragon", ref="tdq_drag_bf")
        prepare_fixture_main_phase(session_yes, "A")
        session_yes.initial_checkpoint = checkpoint_envelope(session_yes.state)
        self._play_land_and_choose(session_yes, land_y)
        cur_y = session_yes.state.cards[land_y.object_id]
        self.assertEqual("battlefield", cur_y.zone)
        self.assertFalse(cur_y.tapped)
        assert_fixture_replays(self, session_yes, self.db, "temple_dragon_queen_control_untapped")

        # Case B: no Dragon anywhere -> enters tapped
        session_no = self._session(81106)
        land_n = self._add_card(session_no, "Temple of the Dragon Queen", seat="A", zone="hand", ref="tdq_n")
        prepare_fixture_main_phase(session_no, "A")
        session_no.initial_checkpoint = checkpoint_envelope(session_no.state)
        self._play_land_and_choose(session_no, land_n)
        cur_n = session_no.state.cards[land_n.object_id]
        self.assertEqual("battlefield", cur_n.zone)
        self.assertTrue(cur_n.tapped)
        assert_fixture_replays(self, session_no, self.db, "temple_dragon_queen_tapped")

    def test_repl1_entry_reveal_v2_fail_closed_validation_and_capability(self) -> None:
        for name in ("Fortified Beachhead", "Temple of the Dragon Queen"):
            ok, blockers = self._strict_bind_ok(name)
            self.assertTrue(ok, (name, blockers))
            ok_missing, _ = self._strict_bind_ok(name, _registry_downgrading(ENTRY_REVEAL_CAPABILITY))
            self.assertFalse(ok_missing, name)

        # Mismatched subtypes fail closed
        bad_text = (
            "As this land enters, you may reveal a Soldier card from your hand. "
            "This land enters tapped unless you revealed a Soldier card this way or you control a Dragon."
        )
        self.assertIsNone(entry_reveal_spec(bad_text, source_name="Fortified Beachhead"))
        bad_text_2 = (
            "As this land enters, you may reveal a Soldier card from your hand. "
            "This land enters tapped unless you revealed a Dragon card this way or you control a Soldier."
        )
        self.assertIsNone(entry_reveal_spec(bad_text_2, source_name="Fortified Beachhead"))

        # Schema version mismatches / closed fields
        good = entry_reveal_spec(
            "As this land enters, you may reveal a Soldier card from your hand. "
            "This land enters tapped unless you revealed a Soldier card this way or you control a Soldier.",
            source_name="Fortified Beachhead",
        )
        self.assertIsNotNone(good)
        self.assertEqual(2, good.schema_version)
        self.assertTrue(good.unless_controls_subtype)
        data = good.to_dict()
        self.assertEqual(good, EntryRevealSpec.from_dict(data))
        with self.assertRaises(ValueError):
            EntryRevealSpec.from_dict({**data, "unless_controls_subtype": False})
        with self.assertRaises(ValueError):
            EntryRevealSpec.from_dict({**data, "schema_version": 1})
        with self.assertRaises(ValueError):
            EntryRevealSpec.from_dict({**data, "extra": True})

        altered = replace(
            self.db.lookup("Fortified Beachhead"),
            oracle_id="00000000-0000-4000-8000-000000810101",
            name="Altered Beachhead",
            oracle_text=(
                "As this land enters, you may reveal a Soldier card from your hand. "
                "This land enters tapped unless you revealed a Soldier card this way or an opponent controls a Soldier.\n"
                "{T}: Add {W} or {U}."
            ),
        )
        ir = compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)


if __name__ == "__main__":
    unittest.main()
