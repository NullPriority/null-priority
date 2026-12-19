from __future__ import annotations

import copy
import os
from pathlib import Path
import unittest

from common import load_assets, make_session, register_current_fixture_programs, set_fixture_turn
from quorune.carddb import CardDatabase, CardRecord
from quorune.combat_evasion import CombatantEvasionCharacteristics, combat_evasion_verdict
from quorune.commander_cast_counts import command_zone_tax, physical_cast_count, record_commander_cast
from quorune.errors import GameRuleError
from quorune.model import CardInstance, GameState
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.copied_flip_faces import current_flipped_status
from quorune.rules.p2_gy_command import (
    AnyGraveyardReanimateRequest,
    AttachedGraveyardReanimateRequest,
    DEFAULT_PAGE_COUNTER,
    GraveyardExileConditionalFlipRequest,
    GraveyardSelfToLibraryTopRequest,
    PlayerCommanderReturnRequest,
    SacrificeXReanimateRequest,
    SharedXModalChoice,
    StateCounterThresholdExileTrigger,
    activate_counter_cost_draw,
    activate_counter_cost_scry,
    commit_sacrifice_x_reanimate_activation,
    profane_style_shared_x_modal_spec,
    resolve_any_graveyard_reanimate,
    resolve_attached_graveyard_reanimate,
    resolve_counter_threshold_exile_and_gain_life,
    resolve_graveyard_exile_conditional_flip,
    resolve_graveyard_self_to_library_top,
    resolve_player_commander_return,
    resolve_sacrifice_x_reanimate,
    resolve_shared_x_modal,
    should_trigger_counter_threshold,
    validate_any_graveyard_reanimate,
    validate_attached_graveyard_reanimate,
    validate_graveyard_exile_conditional_flip,
    validate_graveyard_self_to_library_top,
    validate_player_commander_return,
    validate_sacrifice_x_reanimate,
    validate_shared_x_modal_choice,
)

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)
TARGET_CARDS = (
    "Profane Command",
    "Champion of Stray Souls",
    "Nezumi Graverobber // Nighteyes the Desecrator",
    "Leadership Vacuum",
    "Mazemind Tome",
    "Unfinished Business",
)


_CACHED_ASSETS = None
_PREPARED_RULES = {}


def _get_assets():
    global _CACHED_ASSETS
    if _CACHED_ASSETS is None:
        _CACHED_ASSETS = load_assets()
    return _CACHED_ASSETS


def _fresh_4p_session(seed: int = 42):
    db, mishra, zimone = _get_assets()
    session = make_session(
        db, mishra, zimone, players=4, seed=seed,
        prepared_rules_by_players=_PREPARED_RULES,
    )
    return session, session.engine, db


def _assert_deterministic_replay(test_case, seed: int, fn):
    """Run fn twice from byte-identical initial GameState snapshots and assert matching hashes."""
    session, engine, db = _fresh_4p_session(seed=seed)
    snapshot = copy.deepcopy(engine.state.to_dict())
    hash1 = fn(session, engine, db)
    session.engine.state = GameState.from_dict(copy.deepcopy(snapshot))
    session.projector.state = session.engine.state
    hash2 = fn(session, session.engine, db)
    test_case.assertEqual(hash1, hash2)


def _fresh_4p_engine(seed: int = 42):
    _, engine, db = _fresh_4p_session(seed=seed)
    return engine, db


def _ensure_engine_test_registry(engine):
    if hasattr(engine, "_p2_test_records"):
        return
    engine._p2_test_records = {}
    engine._p2_test_card_data = {}
    orig_eff = engine._effective_card_data
    orig_card_record = engine.card_record
    orig_by_oid = engine.card_db.by_oracle_id

    def _wrapped_eff(c, *args, **kwargs):
        if c.object_id in engine._p2_test_card_data:
            data = dict(engine._p2_test_card_data[c.object_id])
            if c.active_face and "faces_map" in data and c.active_face in data["faces_map"]:
                data.update(data["faces_map"][c.active_face])
            return data
        return orig_eff(c, *args, **kwargs)

    def _wrapped_card_record(c):
        if c.oracle_id in engine._p2_test_records:
            return engine._p2_test_records[c.oracle_id]
        return orig_card_record(c)

    def _wrapped_by_oid(oid):
        if oid in engine._p2_test_records:
            return engine._p2_test_records[oid]
        return orig_by_oid(oid)

    engine._effective_card_data = _wrapped_eff
    engine.card_record = _wrapped_card_record
    # Bind a shallow wrapper proxy so we don't mutate the shared CardDatabase across tests.
    class _DbProxy:
        def __getattr__(self, item):
            return getattr(engine._p2_base_db, item)

        def by_oracle_id(self, oid):
            if oid in engine._p2_test_records:
                return engine._p2_test_records[oid]
            return engine._p2_base_db.by_oracle_id(oid)

        def require_oracle_id(self, oid):
            if oid in engine._p2_test_records:
                return None
            return engine._p2_base_db.require_oracle_id(oid)

    engine._p2_base_db = engine.card_db
    engine.card_db = _DbProxy()


def _place_card(
    engine,
    *,
    seat: str,
    zone: str,
    ref: str,
    name: str,
    oracle_id: str,
    type_line: str,
    mana_value: int = 0,
    power: str | None = None,
    toughness: str | None = None,
    colors: tuple[str, ...] = (),
    keywords: tuple[str, ...] = (),
    is_commander: bool = False,
    tapped: bool = False,
    entered_turn: int = 0,
    annotations: dict | None = None,
    oracle_text: str = "",
) -> CardInstance:
    _ensure_engine_test_registry(engine)
    object_id = f"obj:{ref}"
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=seat,
        controller=seat,
        zone=zone,
        is_commander=is_commander,
        tapped=tapped,
        entered_battlefield_turn_sequence=entered_turn,
        zone_timestamp=engine._next_zone_timestamp(),
        annotations=dict(annotations or {}),
    )
    engine.state.cards[object_id] = card
    engine.state.players[seat].zones[zone].append(object_id)

    engine._p2_test_records[oracle_id] = CardRecord(
        oracle_id=oracle_id,
        name=name,
        mana_cost=f"{{{mana_value}}}" if mana_value else "",
        mana_value=float(mana_value),
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        loyalty=None,
        defense=None,
        colors=tuple(colors),
        color_identity=tuple(colors),
        keywords=tuple(keywords),
        produced_mana=(),
        layout="normal",
        released_at="2020-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )
    engine._p2_test_card_data[object_id] = {
        "name": name,
        "oracle_id": oracle_id,
        "type_line": type_line,
        "mana_value": mana_value,
        "power": power,
        "toughness": toughness,
        "colors": list(colors),
        "keywords": list(keywords),
        "oracle_text": oracle_text,
    }
    return card


def _place_real_flip_card(engine, pinned_db: CardDatabase, *, seat: str, ref: str) -> CardInstance:
    rec = pinned_db.lookup("Nezumi Graverobber // Nighteyes the Desecrator")
    assert rec is not None
    _ensure_engine_test_registry(engine)
    engine._p2_test_records[rec.oracle_id] = rec
    card = _place_card(
        engine,
        seat=seat,
        zone="battlefield",
        ref=ref,
        name=rec.faces[0]["name"],
        oracle_id=rec.oracle_id,
        type_line=rec.faces[0]["type_line"],
        mana_value=int(rec.mana_value or 2),
        power=rec.faces[0]["power"],
        toughness=rec.faces[0]["toughness"],
        colors=tuple(rec.colors),
        oracle_text=rec.faces[0]["oracle_text"],
    )
    # Restore real flip CardRecord (overwritten by _place_card synthetic normal record).
    engine._p2_test_records[rec.oracle_id] = rec
    card.active_face = rec.faces[0]["name"]
    engine._p2_test_card_data[card.object_id]["faces_map"] = {
        rec.faces[0]["name"]: {
            "name": rec.faces[0]["name"],
            "type_line": rec.faces[0]["type_line"],
            "power": rec.faces[0]["power"],
            "toughness": rec.faces[0]["toughness"],
            "oracle_text": rec.faces[0]["oracle_text"],
        },
        rec.faces[1]["name"]: {
            "name": rec.faces[1]["name"],
            "type_line": rec.faces[1]["type_line"],
            "power": rec.faces[1]["power"],
            "toughness": rec.faces[1]["toughness"],
            "oracle_text": rec.faces[1]["oracle_text"],
        },
    }
    return card


def _assert_private_hand_hidden(test_case, session, viewer: str, owner: str):
    pkt = session.packet(viewer, full=True)
    # Verify viewer packet never reveals owner's private hand card names or library order.
    pub_players = pkt.get("players", {})
    if isinstance(pub_players, dict):
        row = pub_players.get(owner, {})
        for card_row in row.get("hand", []) if isinstance(row, dict) else ():
            if isinstance(card_row, dict):
                test_case.assertNotIn("n", card_row)
                test_case.assertNotIn("name", card_row)
    elif isinstance(pub_players, list):
        for row in pub_players:
            if isinstance(row, dict) and row.get("seat") == owner:
                for card_row in row.get("hand", ()):
                    if isinstance(card_row, dict):
                        test_case.assertNotIn("n", card_row)
                        test_case.assertNotIn("name", card_row)


def _private_hand_and_lib_visible_to(view, target_seat: str) -> tuple[list, list]:
    players = view.get("players", {})
    row = players.get(target_seat, {})
    return list(row.get("hand", [])), list(row.get("library", []))


class P2GyCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pinned_db = CardDatabase(PINNED_DB) if Path(PINNED_DB).exists() else None

    def test_pinned_db_oracle_compile_smoke(self):
        if self.pinned_db is None:
            self.skipTest("Pinned candidate287 DB not present")
        for name in TARGET_CARDS:
            rec = self.pinned_db.lookup(name)
            self.assertIsNotNone(rec, f"Missing {name} in pinned DB")
            ir = compile_oracle_card(rec)
            self.assertIn(ir.status, {"unresolved", "partial", "exact", "complete"})

    # ------------------------------------------------------------------
    # 1. Shared-X modal spell (Profane Command #201)
    # ------------------------------------------------------------------

    def test_shared_x_modal_positive_printed_order_and_fear_evasion(self):
        def run_once(session, engine, _db):
            spec = profane_style_shared_x_modal_spec()
            p2_life_before = engine.state.players["B"].life
            gy_mv3 = _place_card(
                engine, seat="A", zone="graveyard", ref="gy_mv3", name="Small Bear",
                oracle_id="oid:mv3", type_line="Creature — Bear", mana_value=3, power="2", toughness="2",
            )
            _place_card(
                engine, seat="A", zone="graveyard", ref="gy_mv4", name="Big Beast",
                oracle_id="oid:mv4", type_line="Creature — Beast", mana_value=4, power="4", toughness="4",
            )
            bf_a = _place_card(
                engine, seat="A", zone="battlefield", ref="bf_a", name="Elf A",
                oracle_id="oid:elf_a", type_line="Creature — Elf", mana_value=1, power="3", toughness="3",
            )
            bf_b = _place_card(
                engine, seat="C", zone="battlefield", ref="bf_b", name="Knight B",
                oracle_id="oid:knight_b", type_line="Creature — Knight", mana_value=2, power="2", toughness="2",
            )

            # Negative: MV=4 rejected for X=3
            bad_mv = SharedXModalChoice(
                actor="A", declared_x=3, chosen_modes=("lose_life", "reanimate_mv_le_x"),
                mode_targets=(("lose_life", ("B",)), ("reanimate_mv_le_x", ("gy_mv4",))),
            )
            with self.assertRaises(GameRuleError):
                validate_shared_x_modal_choice(engine, spec, bad_mv)

            # Negative: wrong mode count / >X fear targets / hexproof player
            with self.assertRaises(GameRuleError):
                validate_shared_x_modal_choice(
                    engine, spec,
                    SharedXModalChoice("A", 3, ("lose_life",), (("lose_life", ("B",)),)),
                )
            with self.assertRaises(GameRuleError):
                validate_shared_x_modal_choice(
                    engine, spec,
                    SharedXModalChoice(
                        "A", 1, ("lose_life", "grant_fear_eot"),
                        (("lose_life", ("B",)), ("grant_fear_eot", ("bf_a", "bf_b"))),
                    ),
                )
            with self.assertRaises(GameRuleError):
                validate_shared_x_modal_choice(
                    engine, spec,
                    SharedXModalChoice(
                        "A", 2, ("lose_life", "shrink_eot"),
                        (("lose_life", ("B",)), ("shrink_eot", ("bf_a",))),
                    ),
                    hexproof_seats=frozenset({"B"}),
                )

            # Positive 1: lose X life + reanimate MV<=X
            choice1 = SharedXModalChoice(
                actor="A", declared_x=3, chosen_modes=("reanimate_mv_le_x", "lose_life"),
                mode_targets=(("reanimate_mv_le_x", ("gy_mv3",)), ("lose_life", ("B",))),
                event_id="pc1",
            )
            ordered = validate_shared_x_modal_choice(engine, spec, choice1)
            self.assertEqual(("lose_life", "reanimate_mv_le_x"), ordered)
            res1 = resolve_shared_x_modal(engine, spec, choice1)
            self.assertFalse(res1.fizzled)
            self.assertEqual(("lose_life", "reanimate_mv_le_x"), res1.executed_modes)
            self.assertEqual(p2_life_before - 3, engine.state.players["B"].life)
            self.assertEqual("battlefield", gy_mv3.zone)
            self.assertEqual("A", gy_mv3.controller)

            # Positive 2: reversed input order still executes shrink_eot before grant_fear_eot
            choice2 = SharedXModalChoice(
                actor="A", declared_x=2, chosen_modes=("grant_fear_eot", "shrink_eot"),
                mode_targets=(("grant_fear_eot", ("bf_a", "bf_b")), ("shrink_eot", ("bf_a",))),
                event_id="pc2",
            )
            res2 = resolve_shared_x_modal(engine, spec, choice2)
            self.assertFalse(res2.fizzled)
            self.assertEqual(("shrink_eot", "grant_fear_eot"), res2.executed_modes)
            self.assertEqual(("bf_a",), res2.shrunk_refs)
            self.assertEqual(("bf_a", "bf_b"), res2.granted_keyword_refs)

            # Fear combat evasion check (CR 702.36)
            attacker = CombatantEvasionCharacteristics(
                keywords=frozenset({"fear"}), colors=frozenset(), card_types=frozenset({"creature"}), power=2,
            )
            non_black = CombatantEvasionCharacteristics(
                keywords=frozenset(), colors=frozenset({"G"}), card_types=frozenset({"creature"}), power=2,
            )
            black = CombatantEvasionCharacteristics(
                keywords=frozenset(), colors=frozenset({"B"}), card_types=frozenset({"creature"}), power=2,
            )
            artifact = CombatantEvasionCharacteristics(
                keywords=frozenset(), colors=frozenset(), card_types=frozenset({"artifact", "creature"}), power=2,
            )
            self.assertFalse(combat_evasion_verdict(attacker, non_black, frozenset()).allowed)
            self.assertTrue(combat_evasion_verdict(attacker, black, frozenset()).allowed)
            self.assertTrue(combat_evasion_verdict(attacker, artifact, frozenset()).allowed)

            # Privacy: B view does not expose A's private hand cards
            _assert_private_hand_hidden(self, session, "B", "A")
            return authoritative_state_hash(engine.state)

        _assert_deterministic_replay(self, 101, run_once)

    def test_shared_x_modal_fizzle_and_zero_target_edge(self):
        engine, _ = _fresh_4p_engine(seed=102)
        spec = profane_style_shared_x_modal_spec()
        gy_c = _place_card(
            engine, seat="A", zone="graveyard", ref="gy_c", name="Zombie",
            oracle_id="oid:z", type_line="Creature — Zombie", mana_value=2, power="2", toughness="2",
        )
        bf_c = _place_card(
            engine, seat="B", zone="battlefield", ref="bf_c", name="Goblin",
            oracle_id="oid:g", type_line="Creature — Goblin", mana_value=1, power="1", toughness="1",
        )
        # Move both out before resolution -> all targets illegal -> fizzles.
        choice = SharedXModalChoice(
            actor="A", declared_x=2, chosen_modes=("reanimate_mv_le_x", "shrink_eot"),
            mode_targets=(("reanimate_mv_le_x", ("gy_c",)), ("shrink_eot", ("bf_c",))),
        )
        validate_shared_x_modal_choice(engine, spec, choice)
        engine.move_card(gy_c.object_id, "exile", reason="test")
        engine.move_card(bf_c.object_id, "graveyard", reason="test")
        res = resolve_shared_x_modal(engine, spec, choice)
        self.assertTrue(res.fizzled)
        self.assertEqual((), res.executed_modes)

        # Duplicate mode rejected at construction (CR 700.2).
        with self.assertRaises(ValueError):
            SharedXModalChoice("A", 1, ("lose_life", "lose_life"), (("lose_life", ("B",)),))

        # 0-target grant_fear_eot with X=0 does not fizzle.
        p2_life = engine.state.players["B"].life
        c0 = SharedXModalChoice(
            actor="A", declared_x=0, chosen_modes=("lose_life", "grant_fear_eot"),
            mode_targets=(("lose_life", ("B",)), ("grant_fear_eot", ())),
        )
        res0 = resolve_shared_x_modal(engine, spec, c0)
        self.assertFalse(res0.fizzled)
        self.assertEqual(p2_life, engine.state.players["B"].life)

    # ------------------------------------------------------------------
    # 2. Variable-sacrifice reanimation & graveyard-to-library-top
    #    (Champion of Stray Souls #205)
    # ------------------------------------------------------------------

    def test_champion_sacrifice_x_and_self_library_top(self):
        def run_once(_session, engine, _db):
            set_fixture_turn(engine, 3)
            champ = _place_card(
                engine, seat="A", zone="battlefield", ref="champ", name="Champion",
                oracle_id="oid:champ", type_line="Creature — Skeleton Warrior", mana_value=6,
                power="4", toughness="4", entered_turn=1,
            )
            sac1 = _place_card(
                engine, seat="A", zone="battlefield", ref="sac1", name="Token 1",
                oracle_id="oid:s1", type_line="Creature — Skeleton", mana_value=1, power="1", toughness="1",
            )
            sac2 = _place_card(
                engine, seat="A", zone="battlefield", ref="sac2", name="Token 2",
                oracle_id="oid:s2", type_line="Creature — Skeleton", mana_value=1, power="1", toughness="1",
            )
            gy1 = _place_card(
                engine, seat="A", zone="graveyard", ref="gy1", name="Dead 1",
                oracle_id="oid:d1", type_line="Creature — Soldier", mana_value=2, power="2", toughness="2",
            )
            gy2 = _place_card(
                engine, seat="A", zone="graveyard", ref="gy2", name="Dead 2",
                oracle_id="oid:d2", type_line="Creature — Wizard", mana_value=3, power="2", toughness="3",
            )

            # Negative: cannot target a creature being sacrificed (ruling!)
            with self.assertRaises(GameRuleError):
                validate_sacrifice_x_reanimate(
                    engine,
                    SacrificeXReanimateRequest("A", "champ", ("sac1",), ("sac1",)),
                )
            # Negative: cannot sacrifice Champion itself ("other creatures")
            with self.assertRaises(GameRuleError):
                validate_sacrifice_x_reanimate(
                    engine,
                    SacrificeXReanimateRequest("A", "champ", ("gy1",), ("champ",)),
                )
            # Negative: summoning sick without haste
            sick = _place_card(
                engine, seat="A", zone="battlefield", ref="sick_champ", name="Sick Champion",
                oracle_id="oid:sick", type_line="Creature — Skeleton", mana_value=6,
                power="4", toughness="4", entered_turn=3,
            )
            with self.assertRaises(GameRuleError):
                validate_sacrifice_x_reanimate(
                    engine,
                    SacrificeXReanimateRequest("A", sick.ref, ("gy1",), ("sac1",)),
                )
            # Negative: self-return rejected while on battlefield
            with self.assertRaises(GameRuleError):
                validate_graveyard_self_to_library_top(
                    engine,
                    GraveyardSelfToLibraryTopRequest("A", "champ"),
                )

            # Positive: X=2 sacrifice cost paid AFTER target validation
            req = SacrificeXReanimateRequest("A", "champ", ("gy1", "gy2"), ("sac1", "sac2"))
            sacked = commit_sacrifice_x_reanimate_activation(engine, req)
            self.assertEqual(("sac1", "sac2"), sacked)
            self.assertTrue(champ.tapped)
            self.assertEqual("graveyard", sac1.zone)
            self.assertEqual("graveyard", sac2.zone)

            # Cannot activate again while tapped
            with self.assertRaises(GameRuleError):
                validate_sacrifice_x_reanimate(engine, req)

            res = resolve_sacrifice_x_reanimate(engine, req, sacrificed_refs=sacked)
            self.assertFalse(res.fizzled)
            self.assertEqual(("gy1", "gy2"), res.reanimated_refs)
            self.assertEqual("battlefield", gy1.zone)
            self.assertEqual("battlefield", gy2.zone)

            # Move Champion to graveyard and use self-to-library-top ability
            engine.move_card(champ.object_id, "graveyard", reason="died")
            # Negative: opponent cannot activate owner's graveyard self-return
            with self.assertRaises(GameRuleError):
                validate_graveyard_self_to_library_top(
                    engine,
                    GraveyardSelfToLibraryTopRequest("B", "champ"),
                )
            lib_req = GraveyardSelfToLibraryTopRequest("A", "champ", champ.logical_object_id)
            validate_graveyard_self_to_library_top(engine, lib_req)
            lib_res = resolve_graveyard_self_to_library_top(engine, lib_req)
            self.assertTrue(lib_res.moved)
            self.assertEqual(champ.object_id, engine.state.players["A"].zones["library"][-1])
            return authoritative_state_hash(engine.state)

        _assert_deterministic_replay(self, 201, run_once)

    def test_champion_fizzle_keeps_sacrifices_dead(self):
        engine, _ = _fresh_4p_engine(seed=202)
        set_fixture_turn(engine, 3)
        _place_card(
            engine, seat="A", zone="battlefield", ref="champ", name="Champion",
            oracle_id="oid:champ", type_line="Creature — Skeleton Warrior", mana_value=6,
            power="4", toughness="4", entered_turn=1,
        )
        sac = _place_card(
            engine, seat="A", zone="battlefield", ref="sac", name="Fodder",
            oracle_id="oid:sac", type_line="Creature — Rat", mana_value=1, power="1", toughness="1",
        )
        gy = _place_card(
            engine, seat="A", zone="graveyard", ref="gy", name="Target",
            oracle_id="oid:gy", type_line="Creature — Bear", mana_value=2, power="2", toughness="2",
        )
        req = SacrificeXReanimateRequest("A", "champ", ("gy",), ("sac",))
        sacked = commit_sacrifice_x_reanimate_activation(engine, req)
        engine.move_card(gy.object_id, "exile", reason="gravehate")
        res = resolve_sacrifice_x_reanimate(engine, req, sacrificed_refs=sacked)
        self.assertTrue(res.fizzled)
        self.assertEqual("graveyard", sac.zone)

    # ------------------------------------------------------------------
    # 3. Opponent-graveyard exile + conditional flip & any-GY reanimate
    #    (Nezumi Graverobber // Nighteyes the Desecrator #225)
    # ------------------------------------------------------------------

    def test_nezumi_graverobber_exile_flip_and_reanimate_from_opponent_gy(self):
        if self.pinned_db is None:
            self.skipTest("Pinned candidate287 DB not present")

        def run_once(_session, engine, _db):
            nezumi = _place_real_flip_card(engine, self.pinned_db, seat="A", ref="nezumi")
            own_gy = _place_card(
                engine, seat="A", zone="graveyard", ref="p1_gy", name="Own Card",
                oracle_id="oid:own", type_line="Sorcery", mana_value=1,
            )
            p2_c1 = _place_card(
                engine, seat="B", zone="graveyard", ref="p2_c1", name="Opp Spell",
                oracle_id="oid:p2c1", type_line="Instant", mana_value=1,
            )
            p2_c2 = _place_card(
                engine, seat="B", zone="graveyard", ref="p2_c2", name="Opp Dragon",
                oracle_id="oid:p2c2", type_line="Creature — Dragon", mana_value=5, power="5", toughness="5",
            )
            p3_c1 = _place_card(
                engine, seat="C", zone="graveyard", ref="p3_c1", name="P3 Angel",
                oracle_id="oid:p3c1", type_line="Creature — Angel", mana_value=4, power="4", toughness="4",
            )
            # p4's graveyard is empty — must NOT trigger flip when exiling from p2!
            self.assertEqual([], engine.state.players["D"].zones["graveyard"])

            # Negative: cannot target own graveyard
            with self.assertRaises(GameRuleError):
                validate_graveyard_exile_conditional_flip(
                    engine, GraveyardExileConditionalFlipRequest("A", nezumi.ref, own_gy.ref),
                )
            # Negative: cannot use flipped ability before flipping
            with self.assertRaises(GameRuleError):
                validate_any_graveyard_reanimate(
                    engine, AnyGraveyardReanimateRequest("A", nezumi.ref, p3_c1.ref, requires_flipped=True),
                )

            # Exile 1 of 2 cards in p2's GY -> does NOT flip
            r1 = resolve_graveyard_exile_conditional_flip(
                engine, GraveyardExileConditionalFlipRequest("A", nezumi.ref, p2_c1.ref, nezumi.logical_object_id),
            )
            self.assertFalse(r1.fizzled)
            self.assertFalse(r1.flipped)
            self.assertEqual("exile", p2_c1.zone)
            self.assertFalse(current_flipped_status(engine, nezumi))

            # Exile last card in p2's GY -> FLIPS!
            r2 = resolve_graveyard_exile_conditional_flip(
                engine, GraveyardExileConditionalFlipRequest("A", nezumi.ref, p2_c2.ref, nezumi.logical_object_id),
            )
            self.assertFalse(r2.fizzled)
            self.assertTrue(r2.flipped)
            self.assertTrue(current_flipped_status(engine, nezumi))
            self.assertEqual("Nighteyes the Desecrator", nezumi.active_face)

            # Negative: front ability rejected once flipped
            with self.assertRaises(GameRuleError):
                validate_graveyard_exile_conditional_flip(
                    engine, GraveyardExileConditionalFlipRequest("A", nezumi.ref, p3_c1.ref),
                )

            # Positive: Nighteyes reanimates P3's Angel under P1's control
            reanim_req = AnyGraveyardReanimateRequest("A", nezumi.ref, p3_c1.ref, requires_flipped=True)
            validate_any_graveyard_reanimate(engine, reanim_req)
            r3 = resolve_any_graveyard_reanimate(engine, reanim_req)
            self.assertFalse(r3.fizzled)
            self.assertEqual("battlefield", p3_c1.zone)
            self.assertEqual("A", p3_c1.controller)
            self.assertEqual("C", p3_c1.owner)
            return authoritative_state_hash(engine.state)

        _assert_deterministic_replay(self, 301, run_once)

    def test_nezumi_graverobber_fizzle_does_not_flip_empty_gy(self):
        if self.pinned_db is None:
            self.skipTest("Pinned candidate287 DB not present")
        engine, _ = _fresh_4p_engine(seed=302)
        nezumi = _place_real_flip_card(engine, self.pinned_db, seat="A", ref="nezumi")
        p2_only = _place_card(
            engine, seat="B", zone="graveyard", ref="p2_only", name="Only Card",
            oracle_id="oid:only", type_line="Instant", mana_value=1,
        )
        req = GraveyardExileConditionalFlipRequest("A", nezumi.ref, p2_only.ref, nezumi.logical_object_id)
        validate_graveyard_exile_conditional_flip(engine, req)
        engine.move_card(p2_only.object_id, "exile", reason="other_effect")
        self.assertEqual([], engine.state.players["B"].zones["graveyard"])
        res = resolve_graveyard_exile_conditional_flip(engine, req)
        self.assertTrue(res.fizzled)
        self.assertFalse(res.flipped)
        self.assertFalse(current_flipped_status(engine, nezumi))

    # ------------------------------------------------------------------
    # 4. Targeted-player commander return (Leadership Vacuum #210)
    # ------------------------------------------------------------------

    def test_leadership_vacuum_multiplayer_no_tax_and_draw_privacy(self):
        def run_once(session, engine, _db):
            # Ensure P2 owns cmd2 (cast once already -> tax 2) and controls stolen cmd3 owned by P3.
            cmd2 = _place_card(
                engine, seat="B", zone="battlefield", ref="cmd2", name="P2 Commander",
                oracle_id="oid:cmd2", type_line="Legendary Creature — Wizard", mana_value=4,
                power="3", toughness="3", is_commander=True, keywords=("Hexproof",),
            )
            record_commander_cast(engine.state, "B", cmd2)
            cmd3 = _place_card(
                engine, seat="C", zone="battlefield", ref="cmd3", name="P3 Commander",
                oracle_id="oid:cmd3", type_line="Legendary Creature — Knight", mana_value=3,
                power="3", toughness="3", is_commander=True,
            )
            cmd3.controller = "B"  # stolen by p2!
            p1_hand_before = len(engine.state.players["A"].zones["hand"])

            # Negative: hexproof target player fails validation & fizzles without draw
            with self.assertRaises(GameRuleError):
                validate_player_commander_return(
                    engine, PlayerCommanderReturnRequest("A", "B", 1),
                    hexproof_seats=frozenset({"B"}),
                )
            fizzled = resolve_player_commander_return(
                engine, PlayerCommanderReturnRequest("A", "B", 1),
                hexproof_seats=frozenset({"B"}),
            )
            self.assertTrue(fizzled.fizzled)
            self.assertEqual(p1_hand_before, len(engine.state.players["A"].zones["hand"]))

            # Positive: returns both commanders to their respective OWNERS' command zones, even with Hexproof!
            req = PlayerCommanderReturnRequest("A", "B", draw_count=1)
            validate_player_commander_return(engine, req)
            res = resolve_player_commander_return(engine, req)
            self.assertFalse(res.fizzled)
            self.assertEqual(("cmd2", "cmd3"), res.returned_refs)
            self.assertEqual("command", cmd2.zone)
            self.assertIn(cmd2.object_id, engine.state.players["B"].zones["command"])
            self.assertEqual("command", cmd3.zone)
            self.assertIn(cmd3.object_id, engine.state.players["C"].zones["command"])
            # Tax MUST NOT increment (still 1 cast -> tax 2, not 4!)
            self.assertEqual(1, physical_cast_count(engine.state, "B", cmd2))
            self.assertEqual(2, command_zone_tax(engine.state, "B", cmd2))
            # P1 drew 1 card
            self.assertEqual(p1_hand_before + 1, len(engine.state.players["A"].zones["hand"]))

            # Zero commanders controlled still draws 1 card!
            res_empty = resolve_player_commander_return(
                engine, PlayerCommanderReturnRequest("A", "D", draw_count=1),
            )
            self.assertFalse(res_empty.fizzled)
            self.assertEqual((), res_empty.returned_refs)
            self.assertEqual(p1_hand_before + 2, len(engine.state.players["A"].zones["hand"]))

            # Privacy: B's projection hides the identity of A's drawn cards.
            _assert_private_hand_hidden(self, session, "B", "A")
            return authoritative_state_hash(engine.state)

        _assert_deterministic_replay(self, 401, run_once)

    # ------------------------------------------------------------------
    # 5. Counter-cost activated scry/draw & state-trigger exile
    #    (Mazemind Tome #211)
    # ------------------------------------------------------------------

    def test_mazemind_tome_scry_draw_and_state_trigger(self):
        def run_once(session, engine, _db):
            tome = _place_card(
                engine, seat="A", zone="battlefield", ref="tome", name="Tome",
                oracle_id="oid:tome", type_line="Artifact — Book", mana_value=2,
            )
            top_before = engine.state.players["A"].zones["library"][-1]
            # 1st activation: scry bottom
            c1, looked1 = activate_counter_cost_scry(engine, actor="A", source_ref="tome", put_on_bottom=True)
            self.assertEqual(1, c1)
            self.assertEqual(1, len(looked1))
            self.assertTrue(tome.tapped)
            self.assertEqual(top_before, engine.state.players["A"].zones["library"][0])
            # Negative: cannot activate while tapped
            with self.assertRaises(GameRuleError):
                activate_counter_cost_scry(engine, actor="A", source_ref="tome", put_on_bottom=False)
            # Negative: non-controller cannot activate
            tome.tapped = False
            with self.assertRaises(GameRuleError):
                activate_counter_cost_draw(engine, actor="B", source_ref="tome")
            # 2nd activation: scry keep top
            top2 = engine.state.players["A"].zones["library"][-1]
            c2, _ = activate_counter_cost_scry(engine, actor="A", source_ref="tome", put_on_bottom=False)
            self.assertEqual(2, c2)
            self.assertEqual(top2, engine.state.players["A"].zones["library"][-1])
            tome.tapped = False
            # 3rd activation: draw
            hand_before = len(engine.state.players["A"].zones["hand"])
            c3, _ = activate_counter_cost_draw(engine, actor="A", source_ref="tome")
            self.assertEqual(3, c3)
            self.assertEqual(hand_before + 1, len(engine.state.players["A"].zones["hand"]))
            self.assertFalse(should_trigger_counter_threshold(engine, source_ref="tome"))
            # 4th activation: triggers threshold!
            tome.tapped = False
            c4, _ = activate_counter_cost_draw(engine, actor="A", source_ref="tome")
            self.assertEqual(4, c4)
            self.assertTrue(should_trigger_counter_threshold(engine, source_ref="tome"))
            # CR 603.8: no duplicate trigger while live instance is on stack
            self.assertFalse(
                should_trigger_counter_threshold(
                    engine,
                    source_ref="tome",
                    active_trigger_incarnations=frozenset({(tome.object_id, tome.logical_object_id)}),
                )
            )
            life_before = engine.state.players["A"].life
            res = resolve_counter_threshold_exile_and_gain_life(
                engine,
                StateCounterThresholdExileTrigger("A", "tome", tome.logical_object_id, DEFAULT_PAGE_COUNTER, 4, 4),
            )
            self.assertTrue(res.exiled)
            self.assertEqual(4, res.life_gained)
            self.assertEqual("exile", tome.zone)
            self.assertEqual(life_before + 4, engine.state.players["A"].life)
            # Privacy check: opponent projection hides drawn/library cards
            _assert_private_hand_hidden(self, session, "C", "A")
            return authoritative_state_hash(engine.state)

        _assert_deterministic_replay(self, 501, run_once)

    def test_mazemind_tome_left_battlefield_no_life_gain(self):
        engine, _ = _fresh_4p_engine(seed=502)
        tome = _place_card(
            engine, seat="A", zone="battlefield", ref="tome", name="Tome",
            oracle_id="oid:tome", type_line="Artifact — Book", mana_value=2,
        )
        tome.counters["page"] = 4
        inc = tome.logical_object_id
        life_before = engine.state.players["A"].life
        engine.move_card(tome.object_id, "graveyard", reason="naturalize")
        res = resolve_counter_threshold_exile_and_gain_life(
            engine, StateCounterThresholdExileTrigger("A", "tome", inc, "page", 4, 4),
        )
        self.assertFalse(res.exiled)
        self.assertEqual(0, res.life_gained)
        self.assertEqual(life_before, engine.state.players["A"].life)

    # ------------------------------------------------------------------
    # 6. Sequential creature + Aura/Equipment reanimation
    #    (Unfinished Business #219)
    # ------------------------------------------------------------------

    def test_unfinished_business_aura_and_equipment_rules(self):
        def run_once(_session, engine, db):
            cre = _place_card(
                engine, seat="A", zone="graveyard", ref="cre", name="Knight",
                oracle_id="oid:cre", type_line="Creature — Knight", mana_value=3, power="2", toughness="2",
            )
            aura_rec = db.lookup("All That Glitters")
            self.assertIsNotNone(aura_rec)
            register_current_fixture_programs(db, engine.semantics, (aura_rec,))
            good_aura = CardInstance(
                object_id="obj:good_aura",
                ref="good_aura",
                oracle_id=aura_rec.oracle_id,
                printed_name=aura_rec.name,
                owner="A",
                controller="A",
                zone="graveyard",
                zone_timestamp=engine._next_zone_timestamp(),
            )
            engine.state.cards[good_aura.object_id] = good_aura
            engine.state.players["A"].zones["graveyard"].append(good_aura.object_id)
            bad_aura = _place_card(
                engine, seat="A", zone="graveyard", ref="bad_aura", name="Land Aura",
                oracle_id="oid:ba", type_line="Enchantment — Aura", mana_value=2,
                annotations={"enchant_type": "land"},
            )
            good_eq = _place_card(
                engine, seat="A", zone="graveyard", ref="good_eq", name="Sword",
                oracle_id="oid:eq", type_line="Artifact — Equipment", mana_value=3,
            )
            bad_eq = _place_card(
                engine, seat="A", zone="graveyard", ref="bad_eq", name="Ward Sword",
                oracle_id="oid:beq", type_line="Artifact — Equipment", mana_value=3,
                annotations={"cannot_attach_refs": ["cre"]},
            )
            _place_card(
                engine, seat="A", zone="graveyard", ref="not_att", name="Rock",
                oracle_id="oid:rock", type_line="Artifact", mana_value=2,
            )

            # Negative: >2 attachments, non-aura/equipment, duplicate target
            with self.assertRaises(GameRuleError):
                validate_attached_graveyard_reanimate(
                    engine,
                    AttachedGraveyardReanimateRequest("A", "cre", ("good_aura", "good_eq", "bad_eq")),
                )
            with self.assertRaises(GameRuleError):
                validate_attached_graveyard_reanimate(
                    engine,
                    AttachedGraveyardReanimateRequest("A", "cre", ("not_att",)),
                )
            with self.assertRaises(GameRuleError):
                validate_attached_graveyard_reanimate(
                    engine,
                    AttachedGraveyardReanimateRequest("A", "cre", ("good_aura", "good_aura")),
                )

            # Positive 1: legal Aura + legal Equipment both attach reciprocally
            req1 = AttachedGraveyardReanimateRequest("A", "cre", ("good_aura", "good_eq"))
            validate_attached_graveyard_reanimate(engine, req1)
            res1 = resolve_attached_graveyard_reanimate(engine, req1)
            self.assertFalse(res1.fizzled)
            self.assertEqual("cre", res1.reanimated_creature_ref)
            self.assertEqual(("good_aura", "good_eq"), res1.attached_refs)
            self.assertEqual(cre.object_id, good_aura.attached_to)
            self.assertEqual(cre.object_id, good_eq.attached_to)
            self.assertIn(good_aura.object_id, cre.attachments)
            self.assertIn(good_eq.object_id, cre.attachments)

            # Positive 2: illegal Aura stays in graveyard, illegal Equipment enters unattached!
            engine.move_card(cre.object_id, "graveyard", reason="reset")
            req2 = AttachedGraveyardReanimateRequest("A", "cre", ("bad_aura", "bad_eq"))
            validate_attached_graveyard_reanimate(engine, req2)
            res2 = resolve_attached_graveyard_reanimate(engine, req2)
            self.assertFalse(res2.fizzled)
            self.assertEqual("battlefield", cre.zone)
            self.assertEqual("graveyard", bad_aura.zone)
            self.assertEqual(("bad_aura",), res2.remaining_aura_refs)
            self.assertEqual("battlefield", bad_eq.zone)
            self.assertIsNone(bad_eq.attached_to)
            self.assertEqual(("bad_eq",), res2.unattached_equipment_refs)
            return authoritative_state_hash(engine.state)

        _assert_deterministic_replay(self, 601, run_once)

    def test_unfinished_business_creature_removed_before_resolution(self):
        engine, _ = _fresh_4p_engine(seed=602)
        cre = _place_card(
            engine, seat="A", zone="graveyard", ref="cre", name="Knight",
            oracle_id="oid:cre", type_line="Creature — Knight", mana_value=3, power="2", toughness="2",
        )
        aura = _place_card(
            engine, seat="A", zone="graveyard", ref="aura", name="Aura",
            oracle_id="oid:a", type_line="Enchantment — Aura", mana_value=2,
        )
        eq = _place_card(
            engine, seat="A", zone="graveyard", ref="eq", name="Sword",
            oracle_id="oid:e", type_line="Artifact — Equipment", mana_value=2,
        )
        req = AttachedGraveyardReanimateRequest("A", "cre", ("aura", "eq"))
        validate_attached_graveyard_reanimate(engine, req)
        engine.move_card(cre.object_id, "exile", reason="gravehate")
        res = resolve_attached_graveyard_reanimate(engine, req)
        self.assertFalse(res.fizzled)
        self.assertIsNone(res.reanimated_creature_ref)
        self.assertEqual("graveyard", aura.zone)
        self.assertEqual(("aura",), res.remaining_aura_refs)
        self.assertEqual("battlefield", eq.zone)
        self.assertIsNone(eq.attached_to)
        self.assertEqual(("eq",), res.unattached_equipment_refs)


if __name__ == "__main__":
    unittest.main()
