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
from quorune.rules.connive_capability_shapes import fixed_connive_node_capabilities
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


class Batch7Wave3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition(
            "Batch 7 Wave 3 Deck",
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
        for _ in range(35):
            decision = session.state.pending_decision
            if decision is None:
                return
            if decision.kind == "priority":
                if not session.state.stack:
                    return
                pass_current(session)
            elif decision.kind == "trigger.order":
                principal = session.pending_principals()[0]
                ctx = session.packet(principal, full=True)["decision"]["ctx"]
                triggers = ctx.get("triggers") or ctx.get("items") or []
                res = session.act(principal, {"action_id": "order", "order": [row["id"] for row in triggers]})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision kind: {decision.kind!r}")
        self.fail("Stack did not finish resolving")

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

    def _find_action(self, session, seat: str, prefix: str) -> str:
        actions = session.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        matches = [row["id"] for row in actions if row["id"].startswith(prefix)]
        self.assertTrue(matches, f"No action with prefix {prefix!r} in {[r['id'] for r in actions]}")
        return matches[0]

    # ------------------------------------------------------------------
    # 1. Trenchpost
    # ------------------------------------------------------------------
    def test_trenchpost_mills_target_player_for_each_controlled_locus(self) -> None:
        session = self._session(73101)
        engine = session.engine
        trench = add_fixture_permanent(engine, self.db, seat="A", name="Trenchpost", ref="tp_src")
        add_fixture_permanent(engine, self.db, seat="A", name="Cloudpost", ref="tp_cloud")
        add_fixture_permanent(engine, self.db, seat="A", name="Plains", ref="tp_plains")
        add_fixture_permanent(engine, self.db, seat="B", name="Cloudpost", ref="tp_opp_locus")
        self._ready_mana(session, "A", {"C": 3})
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        before_gy = len(engine.state.players["B"].zones["graveyard"])
        before_lib = len(engine.state.players["B"].zones["library"])
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        mill_act = next(
            row["id"] for row in actions
            if row["id"].startswith(f"activate:{trench.ref}:") and "mill" in row.get("label", "").casefold()
        )
        res = session.act("pilot:A", {"action_id": mill_act, "targets": ["B"]})
        self.assertTrue(res.ok, res.summary)
        self._drain_stack(session)

        # A controls exactly 2 Loci (Trenchpost + Cloudpost); Plains and B's Cloudpost do not count.
        self.assertEqual(before_gy + 2, len(engine.state.players["B"].zones["graveyard"]))
        self.assertEqual(before_lib - 2, len(engine.state.players["B"].zones["library"]))
        assert_fixture_replays(self, session, self.db, "trenchpost_two_loci")

    def test_trenchpost_fail_closed_missing_capability_and_altered_text(self) -> None:
        ok, blockers = self._strict_bind_ok("Trenchpost")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Trenchpost", _registry_downgrading("quantity_expression.public_query_effect_amount"),
        )
        self.assertFalse(ok_missing)
        ok_mill, _ = self._strict_bind_ok(
            "Trenchpost", _registry_downgrading("zone.mill.fixed"),
        )
        self.assertFalse(ok_mill)

        altered = replace(
            self.db.lookup("Trenchpost"),
            oracle_id="00000000-0000-4000-8000-000000b70301",
            name="Altered Trenchpost",
            oracle_text="{3}, {T}: Target player mills a card for each Locus in exile.",
        )
        ir = compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)

    # ------------------------------------------------------------------
    # 2. Villainous Hideout
    # ------------------------------------------------------------------
    def test_villainous_hideout_connives_controlled_villain_nonland_and_land(self) -> None:
        # Case A: discarding a nonland card puts a +1/+1 counter on the Villain.
        session = self._session(73102)
        engine = session.engine
        hideout = add_fixture_permanent(engine, self.db, seat="A", name="Villainous Hideout", ref="vh_src")
        villain = add_fixture_permanent(engine, self.db, seat="A", name="Kree Commandos", ref="vh_vil")
        bear = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="vh_bear")
        opp_villain = add_fixture_permanent(engine, self.db, seat="B", name="Kree Commandos", ref="vh_opp_vil")
        nonland = self._add_card(session, "Grizzly Bears", seat="A", zone="hand", ref="vh_disc_nl")
        self._ready_mana(session, "A", {"C": 3})
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        connive_act = next(
            row["id"] for row in actions
            if row["id"].startswith(f"activate:{hideout.ref}:") and "connive" in row.get("label", "").casefold()
        )
        # Cannot target non-Villain or opponent's Villain.
        denied_bear = session.act("pilot:A", {"action_id": connive_act, "targets": [bear.ref]})
        self.assertFalse(denied_bear.ok)
        denied_opp = session.act("pilot:A", {"action_id": connive_act, "targets": [opp_villain.ref]})
        self.assertFalse(denied_opp.ok)

        res = session.act("pilot:A", {"action_id": connive_act, "targets": [villain.ref]})
        self.assertTrue(res.ok, res.summary)
        # Wait for the connive ability to resolve and present the discard choice.
        discarded = False
        for _ in range(10):
            dec = session.state.pending_decision
            if dec is None:
                break
            if dec.kind == "priority":
                pass_current(session)
            elif dec.kind == "semantic.choice":
                pick = session.act("pilot:A", {"action_id": "choose", "cards": [nonland.ref]})
                self.assertTrue(pick.ok, pick.summary)
                discarded = True
                break
            else:
                self.fail(f"Unexpected decision: {dec.kind!r}")
        self.assertTrue(discarded)
        self._drain_stack(session)
        self.assertEqual(1, engine.state.cards[villain.object_id].counters.get("+1/+1", 0))
        assert_fixture_replays(self, session, self.db, "villainous_hideout_nonland")

        # Case B: discarding a land card adds NO +1/+1 counter.
        session_l = self._session(73103)
        eng_l = session_l.engine
        hideout_l = add_fixture_permanent(eng_l, self.db, seat="A", name="Villainous Hideout", ref="vhl_src")
        villain_l = add_fixture_permanent(eng_l, self.db, seat="A", name="Kree Commandos", ref="vhl_vil")
        land_card = self._add_card(session_l, "Plains", seat="A", zone="hand", ref="vhl_disc_land")
        self._ready_mana(session_l, "A", {"C": 3})
        prepare_fixture_main_phase(session_l, "A")
        session_l.initial_checkpoint = checkpoint_envelope(session_l.state)

        actions_l = session_l.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        connive_l = next(
            row["id"] for row in actions_l
            if row["id"].startswith(f"activate:{hideout_l.ref}:") and "connive" in row.get("label", "").casefold()
        )
        res_l = session_l.act("pilot:A", {"action_id": connive_l, "targets": [villain_l.ref]})
        self.assertTrue(res_l.ok, res_l.summary)
        for _ in range(10):
            dec = session_l.state.pending_decision
            if dec is None:
                break
            if dec.kind == "priority":
                pass_current(session_l)
            elif dec.kind == "semantic.choice":
                pick = session_l.act("pilot:A", {"action_id": "choose", "cards": [land_card.ref]})
                self.assertTrue(pick.ok, pick.summary)
                break
            else:
                self.fail(f"Unexpected decision: {dec.kind!r}")
        self._drain_stack(session_l)
        self.assertEqual(0, villain_l.counters.get("+1/+1", 0))
        assert_fixture_replays(self, session_l, self.db, "villainous_hideout_land")

    def test_villainous_hideout_fail_closed_shapes_and_capability(self) -> None:
        ok, blockers = self._strict_bind_ok("Villainous Hideout")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Villainous Hideout", _registry_downgrading("hand.connive.fixed_count"),
        )
        self.assertFalse(ok_missing)

        effect = {
            "op": "connive", "card": "$target.0", "player": "$target.current_controller.0",
            "spec": {"schema_version": 1, "count": 1},
        }
        self.assertEqual((), fixed_connive_node_capabilities(
            effects=(effect,),
            target_schema={"zones": ["battlefield"], "categories": ["permanent"], "subtypes_any": ["not-a-subtype"], "count": 1, "controller_relation": "you"},
            mechanic_ids=("fixed-connive", "cr-115-targets"),
        ))
        self.assertEqual((), fixed_connive_node_capabilities(
            effects=(effect,),
            target_schema={"zones": ["battlefield"], "categories": ["permanent"], "subtypes_any": ["villain"], "count": 1, "controller_relation": "opponent"},
            mechanic_ids=("fixed-connive", "cr-115-targets"),
        ))

    # ------------------------------------------------------------------
    # 3. Westvale Abbey // Ormendahl, Profane Prince
    # ------------------------------------------------------------------
    def test_westvale_abbey_transforms_and_untaps_on_activation(self) -> None:
        session = self._session(73104)
        engine = session.engine
        abbey = add_fixture_permanent(engine, self.db, seat="A", name="Westvale Abbey // Ormendahl, Profane Prince", ref="abbey")
        sacs = [
            add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref=f"wa_sac_{i}")
            for i in range(5)
        ]
        self._ready_mana(session, "A", {"C": 5})
        prepare_fixture_main_phase(session, "A")
        session.initial_checkpoint = checkpoint_envelope(session.state)

        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        xform = next(
            row["id"] for row in actions
            if row["id"].startswith(f"activate:{abbey.ref}:") and "transform" in row.get("label", "").casefold()
        )
        res = session.act("pilot:A", {"action_id": xform, "cost_objects": [c.ref for c in sacs]})
        self.assertTrue(res.ok, res.summary)
        self._drain_stack(session)

        current = engine.state.cards[abbey.object_id]
        self.assertEqual("Ormendahl, Profane Prince", current.active_face)
        self.assertFalse(current.tapped)
        assert_fixture_replays(self, session, self.db, "westvale_abbey_transform")

    def test_westvale_abbey_fail_closed_missing_caps(self) -> None:
        ok, blockers = self._strict_bind_ok("Westvale Abbey // Ormendahl, Profane Prince")
        self.assertTrue(ok, blockers)
        ok_no_xform, _ = self._strict_bind_ok(
            "Westvale Abbey // Ormendahl, Profane Prince", _registry_downgrading("permanent.transform.face_change"),
        )
        self.assertFalse(ok_no_xform)
        ok_no_untap, _ = self._strict_bind_ok(
            "Westvale Abbey // Ormendahl, Profane Prince", _registry_downgrading("permanent.untap.effect"),
        )
        self.assertFalse(ok_no_untap)

    # ------------------------------------------------------------------
    # 4. Yuma, Proud Protector
    # ------------------------------------------------------------------
    def test_yuma_creates_plant_warrior_token_only_for_own_desert_graveyard(self) -> None:
        session = self._session(73105)
        engine = session.engine
        add_fixture_permanent(engine, self.db, seat="A", name="Yuma, Proud Protector", ref="yuma_src")
        own_desert = self._add_card(session, "Desert", seat="A", zone="hand", ref="yuma_own_d")
        own_plains = self._add_card(session, "Plains", seat="A", zone="hand", ref="yuma_own_p")
        opp_desert = self._add_card(session, "Desert", seat="B", zone="hand", ref="yuma_opp_d")
        prepare_fixture_main_phase(session, "A")

        # Non-Desert and opponent's Desert must NOT trigger Yuma.
        engine.move_card(own_plains.object_id, "graveyard", reason="test plains", semantic_events=True)
        engine.move_card(opp_desert.object_id, "graveyard", reason="test opp desert", semantic_events=True)
        self.assertEqual(0, len(engine.state.pending_trigger_batches))
        self._drain_stack(session)
        tokens_before = [
            engine.state.cards[oid] for oid in engine.state.players["A"].zones["battlefield"]
            if engine.state.cards[oid].is_token
        ]
        self.assertEqual(0, len(tokens_before))

        # Own Desert triggers Yuma -> 4/2 green Plant Warrior token with reach.
        engine.move_card(own_desert.object_id, "graveyard", reason="test own desert", semantic_events=True)
        self.assertEqual(1, len(engine.state.pending_trigger_batches))
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        self._drain_stack(session)

        tokens_after = [
            engine.state.cards[oid] for oid in engine.state.players["A"].zones["battlefield"]
            if engine.state.cards[oid].is_token
        ]
        self.assertEqual(1, len(tokens_after))
        data = engine._effective_card_data(tokens_after[0])
        self.assertEqual("4", str(data.get("power")))
        self.assertEqual("2", str(data.get("toughness")))
        self.assertIn("reach", {k.casefold() for k in data.get("keywords", [])})
        assert_fixture_replays(self, session, self.db, "yuma_desert_token")

    def test_yuma_fail_closed_missing_capability_and_altered_text(self) -> None:
        ok, blockers = self._strict_bind_ok("Yuma, Proud Protector")
        self.assertTrue(ok, blockers)
        ok_missing, _ = self._strict_bind_ok(
            "Yuma, Proud Protector", _registry_downgrading("trigger.event.normalized_anywhere_graveyard"),
        )
        self.assertFalse(ok_missing)

        altered = replace(
            self.db.lookup("Yuma, Proud Protector"),
            oracle_id="00000000-0000-4000-8000-000000b70304",
            name="Altered Yuma",
            oracle_text="Whenever a Bogusland card is put into your graveyard from anywhere, create a 4/2 green Plant Warrior creature token with reach.",
        )
        ir = compile_oracle_card(altered, capability_registry=self.caps, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)


if __name__ == "__main__":
    unittest.main()
