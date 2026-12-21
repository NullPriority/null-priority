"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-43`` (``p2-b2-26``).

Covers 2 ``activation.tap_untap_cost`` cards (WHO):
1. The Beast, Deathless Prince (ca187570-3634-4296-92b2-1fcd99d150e3)
   - Node 2: Whenever a creature deals combat damage to its owner, untap The Beast
     and draw a card. (CR 121.1 / 122.1d / 603.2 / 608.2c / 701.26).
   - Siblings verified exact & trusted: Node 0 (cast trigger gain control until
     end of turn + untap + menace + haste), Node 1 (enters tapped with 6 stun
     counters, CR 614.1c).
2. The Dalek Emperor (07799012-7051-400e-adde-b54b41b80c70)
   - Node 2: At the beginning of combat on your turn, each opponent faces a
     villainous choice — That player sacrifices a creature of their choice, or
     you create a 3/3 black Dalek artifact creature token with menace.
     (CR 111.1 / 507.1 / 603.2 / 701.21 / 701.55; Scryfall 2023-10-13).
   - Siblings verified exact & trusted: Node 0 (Affinity for Daleks, CR 702.18),
     Node 1 (Other Daleks you control have haste, CR 613.1f / 702.10).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from tests.common import register_current_fixture_programs, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, GameState, IdentitySnapshot
from quorune.oracle_ir import compile_oracle_card
from quorune.permissions import CapabilityManager
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_runtime.static_control_06_runtime import (
    BEAST_CAPABILITY,
    BEAST_NAME,
    BEAST_ORACLE_ID,
    BEAST_RUNTIME_DEPS,
    BEAST_TEMPLATE_ID,
    BEAST_UNTAP_OP,
    DALEK_CAPABILITY,
    DALEK_CHOICE_OP,
    DALEK_NAME,
    DALEK_ORACLE_ID,
    DALEK_RUNTIME_DEPS,
    DALEK_SACRIFICE_OP,
    DALEK_TEMPLATE_ID,
    P2_B2_26_CAPABILITIES,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch
from quorune.turn_history import roll_turn_history

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_43.json"
_TARGET_ORACLE_IDS = (BEAST_ORACLE_ID, DALEK_ORACLE_ID)


def _is_sb43_program_p2_sb_43(prog) -> bool:
    return bool(set(prog.capability_dependencies or ()) & set(P2_B2_26_CAPABILITIES))


def _build_session_p2_sb_43(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB43 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    trusted_reg = load_default_capability_registry()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_current_fixture_programs(db, sem, records, capability_registry=trusted_reg)
    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)
    session = CommanderSession._from_opening(db, decks, engine)
    for _ in range(16):
        dec = session.state.pending_decision
        if dec is None or dec.kind == "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        if dec.kind == "mulligan.declare":
            res = session.act(principals[0], {"action_id": "keep"})
        else:
            break
        if not res.ok:
            break
    return session, trusted_reg


def _attach_card_p2_sb_43(
    engine: CommanderEngine,
    record: CardRecord,
    owner: str,
    zone: str,
    *,
    controller: str | None = None,
    ref: str | None = None,
    tapped: bool = False,
    counters: dict[str, int] | None = None,
    is_token: bool = False,
) -> CardInstance:
    ctrl = controller or owner
    if not hasattr(engine, "_p2_sb43_seq"):
        engine._p2_sb43_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb43_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb43obj{engine._p2_sb43_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{owner}-{safe_name}-{object_id[:6]}-{engine._p2_sb43_seq}"  # type: ignore[attr-defined]
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        tapped=tapped,
        counters=dict(counters or {}),
        is_token=is_token,
        known_to=list(engine.seats) if is_public else [owner],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    engine.state.cards[object_id] = card
    if zone != "stack":
        engine.state.players[ctrl if zone == "battlefield" else owner].zones[zone].append(object_id)
    return card


def _add_card_p2_sb_43(
    engine: CommanderEngine,
    name_or_oid: str,
    owner: str = "A",
    zone: str = "battlefield",
    *,
    controller: str | None = None,
    by_oid: bool = False,
    ref: str | None = None,
    tapped: bool = False,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card_p2_sb_43(
        engine,
        record,
        owner,
        zone,
        controller=controller,
        ref=ref,
        tapped=tapped,
        counters=counters,
    )


def _clear_priority_p2_sb_43(engine: CommanderEngine) -> None:
    dec = engine.state.pending_decision
    if dec is not None and dec.kind == "priority":
        engine.permissions.invalidate_current()


def _resolve_until_choice_or_empty_p2_sb_43(session: CommanderSession, max_steps: int = 50) -> None:
    engine = session.engine
    for _ in range(max_steps):
        dec = session.state.pending_decision
        if dec is not None and dec.kind == "trigger.order":
            actor = dec.actors[0]
            payload = dec.payload_by_actor.get(actor, {})
            order = [t["id"] if isinstance(t, dict) else t for t in payload.get("triggers", ())]
            res = session.act(f"pilot:{actor}", {"action_id": "order", "order": order})
            if not res.ok:
                raise AssertionError(f"trigger order failed for {actor}: {res.summary}")
            continue
        if engine.state.pending_trigger_batches and (dec is None or dec.kind == "priority"):
            _clear_priority_p2_sb_43(engine)
            begin_pending_trigger_batch(engine)
            dec = session.state.pending_decision
            if dec is not None and dec.kind != "priority":
                continue
            if dec is None:
                engine._grant_priority(engine.state.active_player)
            engine.pump()
            dec = session.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return
        if not engine.state.stack:
            if not engine.state.pending_trigger_batches:
                return
            continue
        principals = session.pending_principals()
        if not principals:
            if engine.state.pending_decision is None:
                engine._grant_priority(engine.state.active_player)
            engine.pump()
            principals = session.pending_principals()
            if not principals:
                return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")


def _deal_damage_p2_sb_43(
    engine: CommanderEngine,
    source_ref: str,
    target_seat: str,
    amount: int,
    *,
    actor: str = "A",
    combat: bool = True,
) -> None:
    if not hasattr(engine, "_p2_sb43_dmg_seq"):
        engine._p2_sb43_dmg_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb43_dmg_seq += 1  # type: ignore[attr-defined]
    proposal = damage_proposal(
        engine,
        proposal_id=f"sb43-dmg-{engine._p2_sb43_dmg_seq}",  # type: ignore[attr-defined]
        actor=actor,
        source_ref=source_ref,
        target=target_seat,
        amount=amount,
        combat=combat,
        reason="combat damage" if combat else "noncombat damage",
    )
    resolve_damage_batch(engine, (proposal,))


def _advance_turn_p2_sb_43(engine: CommanderEngine, next_player: str) -> None:
    prev = engine.state.active_player
    engine.state.turn_sequence += 1
    engine.state.active_player = next_player
    engine.state.priority_player = next_player
    engine.state.turn_history = roll_turn_history(
        engine.state.turn_history,
        next_turn_sequence=engine.state.turn_sequence,
        previous_active_player=prev,
    )


def _dalek_tokens_p2_sb_43(engine: CommanderEngine, seat: str = "A") -> list[CardInstance]:
    return [
        c
        for c in engine.state.cards.values()
        if c.zone == "battlefield" and c.controller == seat and c.is_token and c.printed_name == "Dalek"
    ]


class P2Sb43RegistryAndFragmentTests(unittest.TestCase):
    def test_fragment_schema_and_both_cards_exact_p2_sb_43(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local cap-fragment absent")
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["bundle"], "p2-sb-43")
        cap_ids = {c["id"] for c in fragment["capabilities"]}
        self.assertEqual(cap_ids, set(P2_B2_26_CAPABILITIES))
        for cap in fragment["capabilities"]:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")
            for key in ("positive_tests", "negative_tests", "interaction_tests", "multiplayer_tests", "privacy_tests", "replay_tests"):
                self.assertTrue(cap[key], f"missing {key} for {cap['id']}")

        db = CardDatabase(resolve_pinned_card_db())
        reg = load_default_capability_registry()
        for name, oid, expected_tmpl in (
            (BEAST_NAME, BEAST_ORACLE_ID, BEAST_TEMPLATE_ID),
            (DALEK_NAME, DALEK_ORACLE_ID, DALEK_TEMPLATE_ID),
        ):
            rec = db.by_oracle_id(oid)
            self.assertEqual(rec.name, name)
            ir = compile_oracle_card(rec, capability_registry=reg, capability_profile="commander_review")
            self.assertEqual(ir.status, "exact", f"{name} residuals: {ir.material_residuals}")
            self.assertEqual(len(ir.material_residuals), 0)
            self.assertEqual(len(ir.faces[0].nodes), 3)
            self.assertTrue(all(n.exact for n in ir.faces[0].nodes))
            self.assertEqual(ir.faces[0].nodes[2].template_id, expected_tmpl)


class RegisteredCombatTriggerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Combat triggers", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_beast_cast_steals_attacker_then_owner_hit_removes_stun_and_draws(self):
        from quorune.haste import has_effective_haste

        game = self.session(70302122)
        beast = self.add(game.engine, BEAST_NAME, zone="hand", ref="beast")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        drawn = self.add(game.engine, "Island", zone="library", ref="private-draw")
        self.assert_closed(game, beast)
        self.prepare(game, mana={"C": 2, "B": 1, "R": 1})
        self.checkpoint(game)
        self.cast(game, "A", beast)
        self.target(game, "A", [bear.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("A", "B"), (bear.controller, bear.owner))
        self.assertTrue(has_effective_haste(game.engine, bear))
        self.assertIn("menace", {k.casefold() for k in game.engine._effective_card_data(bear)["keywords"]})
        self.assertEqual((True, 6), (beast.tapped, beast.counters["stun"]))
        self.attack(game, [(bear, "B")])
        self.until(game, lambda g: self.trigger_count(g, beast) == 1)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[beast.object_id]
        self.assertEqual((True, 5), (current.tapped, current.counters["stun"]))
        self.assertEqual("hand", game.state.cards[drawn.object_id].zone)
        for seat in "BCD":
            self.assertNotIn(drawn.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_emperor_cast_then_each_opponent_faces_a_choice(self):
        from quorune.haste import has_effective_haste

        game = self.session(70302121)
        emperor = self.add(game.engine, DALEK_NAME, zone="hand", ref="emperor")
        bears = [self.add(game.engine, "Grizzly Bears", seat="B", ref=f"bear-{i}") for i in range(2)]
        secret = self.add(game.engine, "Island", seat="D", zone="hand", ref="secret-d")
        self.assert_closed(game, emperor)
        self.prepare(game, mana={"C": 5, "B": 1, "R": 1})
        self.checkpoint(game)
        self.cast(game, "A", emperor)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda g: g.state.pending_decision.kind == "semantic.choice")
        for seat in "BCD":
            self.assertEqual(["pilot:" + seat], list(game.pending_principals()))
            packet = game.packet("pilot:" + seat, full=True)
            if seat != "D":
                self.assertNotIn(secret.ref, json.dumps(packet))
            options = packet["decision"]["legal_actions"][0]["choice_schema"]["legal_values"]
            self.assertEqual(2, len(options))
            command = {"action_id": "choose", "value": options[1 if seat == "D" else 0]}
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            result = game.act("pilot:" + seat, command)
            self.assertTrue(result.ok, result.summary)
            if seat == "B":
                game = self.replay(game, load=True)
                result = game.act("pilot:B", {"action_id": "choose", "cards": [bears[0].ref]})
                self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[bears[0].object_id].zone)
        self.assertEqual("battlefield", game.state.cards[bears[1].object_id].zone)
        token, = _dalek_tokens_p2_sb_43(game.engine, "A")
        self.assertTrue(has_effective_haste(game.engine, token))
        self.assertIn("menace", {k.casefold() for k in game.engine._effective_card_data(token)["keywords"]})
        self.assertEqual((3, 3), tuple(game.engine._numeric_stat(token.object_id, k) for k in ("power", "toughness")))
        self.replay(game, load=True)


class P2Sb43TheBeastEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())

    def test_beast_combat_damage_to_owner_removes_stun_counter_and_draws_with_privacy_p2_sb_43(self) -> None:
        session, _ = _build_session_p2_sb_43(self.db, seed=4301)
        engine = session.engine
        beast = _add_card_p2_sb_43(
            engine,
            BEAST_ORACLE_ID,
            owner="A",
            zone="battlefield",
            by_oid=True,
            tapped=True,
            counters={"stun": 6},
        )
        # B owns a creature that A controls (stolen); it deals combat damage to B (its owner).
        stolen = _add_card_p2_sb_43(
            engine,
            "Isamaru, Hound of Konda",
            owner="B",
            controller="A",
            zone="battlefield",
        )
        # Top of A's library is a known card to verify privacy from B.
        top_id = engine.state.players["A"].zones["library"][-1]
        top_card = engine.state.cards[top_id]
        before_hand = len(engine.state.players["A"].zones["hand"])

        _deal_damage_p2_sb_43(engine, stolen.ref, "B", 2, actor="A", combat=True)
        _resolve_until_choice_or_empty_p2_sb_43(session)

        # CR 122.1d: removing 1 stun counter replaces untapping; Beast stays tapped with 5 stun counters.
        self.assertTrue(beast.tapped)
        self.assertEqual(beast.counters.get("stun", 0), 5)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), before_hand + 1)
        self.assertIn(top_id, engine.state.players["A"].zones["hand"])

        # Privacy: B cannot see A's drawn card identity (opponents expose only hand_n).
        pkt_b = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        a_pkt_b = pkt_b["state"]["players"]["A"]
        self.assertNotIn("hand", a_pkt_b)
        self.assertEqual(a_pkt_b["hand_n"], before_hand + 1)
        serialized_b = json.dumps(pkt_b)
        self.assertNotIn(top_card.ref, serialized_b)
        self.assertNotIn(top_card.object_id, serialized_b)

        # Replay snapshot round-trip hash check.
        snap = engine.state.to_dict()
        restored_state = GameState.from_dict(snap)
        _ = CapabilityManager(restored_state)
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(restored_state))

    def test_beast_untaps_when_zero_stun_counters_and_draws_p2_sb_43(self) -> None:
        session, _ = _build_session_p2_sb_43(self.db, seed=4302)
        engine = session.engine
        beast = _add_card_p2_sb_43(
            engine,
            BEAST_ORACLE_ID,
            owner="A",
            zone="battlefield",
            by_oid=True,
            tapped=True,
            counters={},
        )
        # Multiplayer: C controls D's creature and hits D (its owner) -> triggers A's Beast.
        d_creature = _add_card_p2_sb_43(
            engine,
            "Isamaru, Hound of Konda",
            owner="D",
            controller="C",
            zone="battlefield",
        )
        before_hand = len(engine.state.players["A"].zones["hand"])
        _deal_damage_p2_sb_43(engine, d_creature.ref, "D", 2, actor="C", combat=True)
        _resolve_until_choice_or_empty_p2_sb_43(session)

        self.assertFalse(beast.tapped)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), before_hand + 1)

    def test_beast_does_not_trigger_on_non_owner_or_noncombat_damage_p2_sb_43(self) -> None:
        session, _ = _build_session_p2_sb_43(self.db, seed=4303)
        engine = session.engine
        beast = _add_card_p2_sb_43(
            engine,
            BEAST_ORACLE_ID,
            owner="A",
            zone="battlefield",
            by_oid=True,
            tapped=True,
            counters={"stun": 2},
        )
        a_creature = _add_card_p2_sb_43(
            engine,
            "Isamaru, Hound of Konda",
            owner="A",
            controller="A",
            zone="battlefield",
        )
        b_creature_stolen = _add_card_p2_sb_43(
            engine,
            "Isamaru, Hound of Konda",
            owner="B",
            controller="A",
            zone="battlefield",
        )
        before_hand = len(engine.state.players["A"].zones["hand"])

        # A's creature hits B (not its owner) -> no trigger.
        _deal_damage_p2_sb_43(engine, a_creature.ref, "B", 2, actor="A", combat=True)
        # B's creature deals noncombat damage to B (its owner) -> no trigger.
        _deal_damage_p2_sb_43(engine, b_creature_stolen.ref, "B", 2, actor="A", combat=False)
        # B's creature deals combat damage to C (not its owner) -> no trigger.
        _deal_damage_p2_sb_43(engine, b_creature_stolen.ref, "C", 2, actor="A", combat=True)
        _resolve_until_choice_or_empty_p2_sb_43(session)

        self.assertTrue(beast.tapped)
        self.assertEqual(beast.counters.get("stun", 0), 2)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), before_hand)

    def test_beast_departed_before_resolution_still_draws_p2_sb_43(self) -> None:
        session, _ = _build_session_p2_sb_43(self.db, seed=4304)
        engine = session.engine
        beast = _add_card_p2_sb_43(
            engine,
            BEAST_ORACLE_ID,
            owner="A",
            zone="battlefield",
            by_oid=True,
            tapped=True,
            counters={"stun": 1},
        )
        stolen = _add_card_p2_sb_43(
            engine,
            "Isamaru, Hound of Konda",
            owner="B",
            controller="A",
            zone="battlefield",
        )
        before_hand = len(engine.state.players["A"].zones["hand"])
        _deal_damage_p2_sb_43(engine, stolen.ref, "B", 2, actor="A", combat=True)
        # Trigger is queued; remove The Beast from the battlefield before resolution.
        engine.move_card(beast.object_id, "graveyard", reason="test removal", log=False)
        _resolve_until_choice_or_empty_p2_sb_43(session)

        self.assertEqual(beast.zone, "graveyard")
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), before_hand + 1)

        # Verify custom op is registered on program.
        beast_progs = [p for p in engine.semantics.programs_for_oracle(BEAST_ORACLE_ID) if _is_sb43_program_p2_sb_43(p)]
        self.assertEqual(len(beast_progs), 1)
        self.assertEqual(beast_progs[0].effects[0]["op"], BEAST_UNTAP_OP)


class P2Sb43TheDalekEmperorEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = CardDatabase(resolve_pinned_card_db())

    def test_dalek_emperor_apnap_villainous_choices_sacrifice_empty_and_token_haste_p2_sb_43(self) -> None:
        session, _ = _build_session_p2_sb_43(self.db, seed=4311)
        engine = session.engine
        _add_card_p2_sb_43(engine, DALEK_ORACLE_ID, owner="A", zone="battlefield", by_oid=True)
        # B controls 2 distinct non-legendary creatures; C controls 0 creatures; D controls 0 creatures.
        b_creatures = [
            _add_card_p2_sb_43(engine, "Grizzly Bears", owner="B", zone="battlefield"),
            _add_card_p2_sb_43(engine, "Runeclaw Bear", owner="B", zone="battlefield"),
        ]

        engine.state.phase = "combat"
        engine.state.step = "beginning_combat"
        engine._dispatch_semantic_event(
            "step.begin",
            {"phase": "combat", "step": "beginning_combat", "player": "A"},
        )
        _resolve_until_choice_or_empty_p2_sb_43(session)

        # Opponent B faces villainous choice first (APNAP order: B, C, D).
        dec_b = engine.state.pending_decision
        self.assertIsNotNone(dec_b)
        self.assertEqual(list(dec_b.actors), ["B"])
        vals_b = dec_b.payload_by_actor["B"]["legal_actions"][0]["choice_schema"]["legal_values"]
        self.assertEqual(len(vals_b), 2)
        # Verify public visibility in B's projection packet.
        pkt_b = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertIn("villainous choice", json.dumps(pkt_b).lower())
        # B chooses Option A (sacrifice).
        res = session.act("pilot:B", {"action_id": "choose", "value": vals_b[0]})
        self.assertTrue(res.ok, res.summary)

        # B must choose 1 of their 2 creatures to sacrifice.
        dec_b_sac = engine.state.pending_decision
        self.assertIsNotNone(dec_b_sac)
        self.assertEqual(list(dec_b_sac.actors), ["B"])
        legal_refs = dec_b_sac.payload_by_actor["B"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertEqual(set(legal_refs), {c.ref for c in b_creatures})
        chosen_sac = b_creatures[0].ref
        res = session.act("pilot:B", {"action_id": "choose", "cards": [chosen_sac]})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(b_creatures[0].zone, "graveyard")
        self.assertEqual(b_creatures[1].zone, "battlefield")

        # Opponent C controls 0 creatures but may STILL choose Option A (Scryfall ruling 2023-10-13).
        dec_c = engine.state.pending_decision
        self.assertIsNotNone(dec_c)
        self.assertEqual(list(dec_c.actors), ["C"])
        vals_c = dec_c.payload_by_actor["C"]["legal_actions"][0]["choice_schema"]["legal_values"]
        self.assertEqual(len(vals_c), 2)
        res = session.act("pilot:C", {"action_id": "choose", "value": vals_c[0]})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(len(_dalek_tokens_p2_sb_43(engine, "A")), 0)

        # Opponent D chooses Option B -> A creates a 3/3 black Dalek artifact creature token with menace.
        dec_d = engine.state.pending_decision
        self.assertIsNotNone(dec_d)
        self.assertEqual(list(dec_d.actors), ["D"])
        vals_d = dec_d.payload_by_actor["D"]["legal_actions"][0]["choice_schema"]["legal_values"]
        res = session.act("pilot:D", {"action_id": "choose", "value": vals_d[1]})
        self.assertTrue(res.ok, res.summary)

        _resolve_until_choice_or_empty_p2_sb_43(session)
        tokens = _dalek_tokens_p2_sb_43(engine, "A")
        self.assertEqual(len(tokens), 1)
        tok = tokens[0]
        eff = engine._effective_card_data(tok)
        self.assertIn("Artifact", eff["type_line"])
        self.assertIn("Creature", eff["type_line"])
        self.assertIn("Dalek", eff["type_line"])
        self.assertEqual(str(eff["power"]), "3")
        self.assertEqual(str(eff["toughness"]), "3")
        self.assertIn("B", eff["colors"])
        eff_keywords = {str(k).casefold() for k in eff.get("keywords", ())}
        self.assertIn("menace", eff_keywords)
        # Interaction with sibling node 1: "Other Daleks you control have haste."
        self.assertIn("haste", eff_keywords)

        # Replay snapshot round-trip hash check.
        snap = engine.state.to_dict()
        restored_state = GameState.from_dict(snap)
        _ = CapabilityManager(restored_state)
        self.assertEqual(authoritative_state_hash(engine.state), authoritative_state_hash(restored_state))

    def test_dalek_emperor_single_creature_auto_sac_and_opponent_turn_no_trigger_p2_sb_43(self) -> None:
        session, _ = _build_session_p2_sb_43(self.db, seed=4312)
        engine = session.engine
        _add_card_p2_sb_43(engine, DALEK_ORACLE_ID, owner="A", zone="battlefield", by_oid=True)
        b_only = _add_card_p2_sb_43(engine, "Isamaru, Hound of Konda", owner="B", zone="battlefield")

        # Negative: beginning of combat on opponent B's turn does NOT trigger A's Dalek Emperor.
        _advance_turn_p2_sb_43(engine, "B")
        engine.state.phase = "combat"
        engine.state.step = "beginning_combat"
        engine._dispatch_semantic_event(
            "step.begin",
            {"phase": "combat", "step": "beginning_combat", "player": "B"},
        )
        _resolve_until_choice_or_empty_p2_sb_43(session)
        self.assertEqual(b_only.zone, "battlefield")
        self.assertEqual(len(_dalek_tokens_p2_sb_43(engine, "A")), 0)

        # Positive on A's turn: B has 1 creature and chooses Option A -> auto-sacrificed.
        _advance_turn_p2_sb_43(engine, "A")
        engine.state.phase = "combat"
        engine.state.step = "beginning_combat"
        engine._dispatch_semantic_event(
            "step.begin",
            {"phase": "combat", "step": "beginning_combat", "player": "A"},
        )
        _resolve_until_choice_or_empty_p2_sb_43(session)
        dec_b = engine.state.pending_decision
        self.assertIsNotNone(dec_b)
        vals_b = dec_b.payload_by_actor["B"]["legal_actions"][0]["choice_schema"]["legal_values"]
        res = session.act("pilot:B", {"action_id": "choose", "value": vals_b[0]})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(b_only.zone, "graveyard")

        # Drain remaining opponents C and D choosing Option B.
        for expected_seat in ("C", "D"):
            dec = engine.state.pending_decision
            self.assertIsNotNone(dec)
            self.assertEqual(list(dec.actors), [expected_seat])
            vals = dec.payload_by_actor[expected_seat]["legal_actions"][0]["choice_schema"]["legal_values"]
            res = session.act(f"pilot:{expected_seat}", {"action_id": "choose", "value": vals[1]})
            self.assertTrue(res.ok, res.summary)
        _resolve_until_choice_or_empty_p2_sb_43(session)
        self.assertEqual(len(_dalek_tokens_p2_sb_43(engine, "A")), 2)

        dalek_progs = [p for p in engine.semantics.programs_for_oracle(DALEK_ORACLE_ID) if _is_sb43_program_p2_sb_43(p)]
        self.assertEqual(len(dalek_progs), 1)
        self.assertEqual(dalek_progs[0].effects[0]["op"], DALEK_CHOICE_OP)
        self.assertTrue(DALEK_SACRIFICE_OP)


if __name__ == "__main__":
    unittest.main()
