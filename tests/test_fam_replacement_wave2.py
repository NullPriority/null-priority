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
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import checkpoint_envelope
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.self_graveyard_exile_model import (
    SELF_DEATH_LIBRARY_HANDLER,
    self_death_library_descriptor,
)
from quorune.semantic_runtime.self_graveyard_exile import SelfDeathLibraryHandler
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


class ReplacementFamilyWave2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition(
            "Replacement Family Wave 2 Deck",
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

    def _ready_mana(self, session, seat: str, mana: dict[str, int]) -> None:
        pool = session.engine.state.players[seat].mana_pool
        for color in ("W", "U", "B", "R", "G", "C"):
            pool[color] = mana.get(color, 0)

    def _drain_stack(self, session) -> None:
        from common import pass_current

        for _ in range(30):
            dec = session.state.pending_decision
            if dec is None:
                return
            if dec.kind == "priority":
                if not session.state.stack:
                    return
                pass_current(session)
            else:
                self.fail(f"Unexpected decision kind: {dec.kind!r}")

    def test_repl2_gravebane_zombie_goes_to_top_of_owners_library_on_death_only(self) -> None:
        session = self._session(82101)
        engine = session.engine
        zombie = add_fixture_permanent(engine, self.db, seat="A", name="Gravebane Zombie", ref="gz_src")
        # Pretend opponent B controls A's Gravebane Zombie when it dies -> must go to OWNER A's library top!
        engine.state.players["A"].zones["battlefield"].remove(zombie.object_id)
        engine.state.players["B"].zones["battlefield"].append(zombie.object_id)
        zombie.controller = "B"
        murder = self._add_card(session, "Murder", seat="A", zone="hand", ref="gz_murder")
        self._ready_mana(session, "A", {"B": 2, "C": 1})
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        res = session.act("pilot:A", {"action_id": f"cast:{murder.ref}", "targets": [zombie.ref]})
        self.assertTrue(res.ok, res.summary)
        self._drain_stack(session)

        lib_a = engine.state.players["A"].zones["library"]
        lib_b = engine.state.players["B"].zones["library"]
        self.assertEqual("library", session.state.cards[zombie.object_id].zone)
        self.assertEqual(zombie.object_id, lib_a[-1], "Gravebane Zombie must go to top of owner's library")
        self.assertNotEqual(zombie.object_id, lib_a[0])
        self.assertNotIn(zombie.object_id, lib_b)
        self.assertNotIn(zombie.object_id, engine.state.players["A"].zones["graveyard"])
        assert_fixture_replays(self, session, self.db, "gravebane_zombie_owner_top")

        # Discard from hand must go to graveyard, NOT library
        session_disc = self._session(82102)
        eng_d = session_disc.engine
        z_hand = self._add_card(session_disc, "Gravebane Zombie", seat="A", zone="hand", ref="gz_hand")
        prepare_fixture_main_phase(session_disc, "A")
        eng_d.move_card(z_hand.object_id, "graveyard", reason="discard", semantic_events=True)
        self.assertEqual("graveyard", eng_d.state.cards[z_hand.object_id].zone)

        # Exile from battlefield must go to exile, NOT library
        session_ex = self._session(82103)
        eng_e = session_ex.engine
        z_bf = add_fixture_permanent(eng_e, self.db, seat="A", name="Gravebane Zombie", ref="gz_ex")
        prepare_fixture_main_phase(session_ex, "A")
        eng_e.move_card(z_bf.object_id, "exile", reason="exile", semantic_events=True)
        self.assertEqual("exile", eng_e.state.cards[z_bf.object_id].zone)

    def test_repl2_nissas_chosen_goes_to_bottom_of_owners_library_on_death(self) -> None:
        session = self._session(82104)
        engine = session.engine
        elf = add_fixture_permanent(engine, self.db, seat="A", name="Nissa's Chosen", ref="nc_src")
        murder = self._add_card(session, "Murder", seat="A", zone="hand", ref="nc_murder")
        self._ready_mana(session, "A", {"B": 2, "C": 1})
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        res = session.act("pilot:A", {"action_id": f"cast:{murder.ref}", "targets": [elf.ref]})
        self.assertTrue(res.ok, res.summary)
        self._drain_stack(session)

        lib_a = engine.state.players["A"].zones["library"]
        self.assertEqual("library", session.state.cards[elf.object_id].zone)
        self.assertEqual(elf.object_id, lib_a[0], "Nissa's Chosen must go to bottom of owner's library")
        self.assertNotEqual(elf.object_id, lib_a[-1])
        assert_fixture_replays(self, session, self.db, "nissas_chosen_owner_bottom")

    def test_repl2_self_death_library_fail_closed_validation_and_capability(self) -> None:
        for name in ("Gravebane Zombie", "Nissa's Chosen"):
            ok, blockers = self._strict_bind_ok(name)
            self.assertTrue(ok, (name, blockers))
            ok_missing, _ = self._strict_bind_ok(name, _registry_downgrading("zone.change.destination_replacement"))
            self.assertFalse(ok_missing, name)

        with self.assertRaises(ValueError):
            self_death_library_descriptor("middle")

        handler = SelfDeathLibraryHandler()
        good = self_death_library_descriptor("top")
        self.assertEqual("top", handler.validate(good))
        for bad in (
            {**good, "position": "sideways"},
            {**good, "extra": True},
            {**good, "handler_id": SELF_DEATH_LIBRARY_HANDLER + ".bad"},
            {**good, "schema_version": True},
        ):
            with self.assertRaises(Exception):
                handler.validate(bad)

        altered = replace(
            self.db.lookup("Gravebane Zombie"),
            oracle_id="00000000-0000-4000-8000-000000820101",
            name="Altered Zombie",
            oracle_text="If this creature would die, put it into its owner's hand instead.",
        )
        ir = compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)


if __name__ == "__main__":
    unittest.main()
