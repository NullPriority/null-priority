from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import (
    assert_fixture_replays,
    make_rules_fixture_session,
    pass_current,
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
from quorune.rules.resolution_condition_shapes import resolution_condition_node_capabilities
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


class ReplacementFamilyWave3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition(
            "Replacement Family Wave 3 Deck",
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

    def _ready_mana(self, session, seat: str, mana: dict[str, int]) -> None:
        pool = session.engine.state.players[seat].mana_pool
        for color in ("W", "U", "B", "R", "G", "C"):
            pool[color] = mana.get(color, 0)

    def _drain_stack(self, session) -> None:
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

    def test_repl3_zukos_conviction_unkicked_returns_to_hand_and_replays(self) -> None:
        session = self._session(83101)
        spell = self._add_card(session, "Zuko's Conviction", seat="A", zone="hand", ref="zc_u")
        gy = self._add_card(session, "Grizzly Bears", seat="A", zone="graveyard", ref="zc_gy_u")
        self._ready_mana(session, "A", {"B": 1})
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        res = session.act("pilot:A", {"action_id": f"cast:{spell.ref}", "targets": [gy.ref]})
        self.assertTrue(res.ok, res.summary)
        self._drain_stack(session)

        cur = session.state.cards[gy.object_id]
        self.assertEqual("hand", cur.zone)
        self.assertNotIn(gy.object_id, session.state.players["A"].zones["battlefield"])
        assert_fixture_replays(self, session, self.db, "zukos_conviction_unkicked")

    def test_repl3_zukos_conviction_kicked_puts_onto_battlefield_tapped_and_replays(self) -> None:
        session = self._session(83102)
        spell = self._add_card(session, "Zuko's Conviction", seat="A", zone="hand", ref="zc_k")
        gy = self._add_card(session, "Grizzly Bears", seat="A", zone="graveyard", ref="zc_gy_k")
        self._ready_mana(session, "A", {"B": 1, "C": 4})
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        res = session.act(
            "pilot:A",
            {"action_id": f"cast:{spell.ref}", "targets": [gy.ref], "cost_option": "kicked", "pay": "auto"},
        )
        self.assertTrue(res.ok, res.summary)
        self._drain_stack(session)

        cur = session.state.cards[gy.object_id]
        self.assertEqual("battlefield", cur.zone)
        self.assertTrue(cur.tapped, "Kicked Zuko's Conviction must return the creature tapped")
        self.assertEqual("A", cur.controller)
        assert_fixture_replays(self, session, self.db, "zukos_conviction_kicked")

    def test_repl3_zukos_conviction_fail_closed_capabilities_and_altered_text(self) -> None:
        ok, blockers = self._strict_bind_ok("Zuko's Conviction")
        self.assertTrue(ok, blockers)
        for cap in (
            "zone.reanimate.fixed_target",
            "resolution.effect.fixed_cast_fact",
            "resolution.effect.fixed_public_self_replacement",
            "target.revalidate_resolution",
        ):
            with self.subTest(cap=cap):
                ok_missing, _ = self._strict_bind_ok("Zuko's Conviction", _registry_downgrading(cap))
                self.assertFalse(ok_missing, cap)

        record = self.db.lookup("Zuko's Conviction")
        ir = compile_oracle_card(record, capability_registry=self.caps, capability_profile="commander_review")
        node = next(n for n in ir.faces[0].nodes if n.effects)
        # Mutated target schema (opponent's graveyard / count 2) must fail closed
        self.assertFalse(resolution_condition_node_capabilities(
            effects=node.effects, target_schema={**node.target_schema, "count": 2}, mechanic_ids=node.mechanics,
        ))
        self.assertFalse(resolution_condition_node_capabilities(
            effects=node.effects, target_schema={**node.target_schema, "owner_relation": "any"},
            mechanic_ids=node.mechanics,
        ))

        altered = replace(
            record,
            oracle_id="00000000-0000-4000-8000-000000830101",
            name="Altered Conviction",
            oracle_text=(
                "Kicker {4}\n"
                "Return target creature card from your graveyard to your hand. "
                "If this spell was kicked, instead put that card onto the battlefield under an opponent's control."
            ),
        )
        self.assertNotEqual(
            "exact",
            compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review").status,
        )


if __name__ == "__main__":
    unittest.main()
