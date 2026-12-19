"""Focused tests for p2-morph-flip shared turn-face-up trigger mechanics.

Covers:
- Willbender (#226)
- Chromeshell Crab
- Kheru Spellsnatcher
- Bane of the Living (#204)

Test dimensions: positive, negative, interaction/LKI, multiplayer (4-seat),
privacy (CR 708.2/708.8), and replay hash determinism.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from common import DB_PATH, keep_all, load_fixture_decks, make_session
from quorune.carddb import CardDatabase
from quorune.errors import GameRuleError
from quorune.impulse_access import current_temporary_play_permission, temporary_play_permission_is_current
from quorune.model import CardInstance, StackItem
from quorune.morph import (
    MORPH_FACE_DOWN_ANNOTATION,
    MORPH_TURN_UP_X_ANNOTATION,
    TURN_UP_ANNOUNCED_X_FIELD,
    face_down_characteristics,
    morph_turn_up_x_annotation,
)
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.rules.p2_morph_flip_triggers import (
    BANE_OF_THE_LIVING_SPEC,
    CAPABILITY_ALL_CREATURES_MINUS_X,
    CAPABILITY_COUNTER_EXILE_FREE_CAST,
    CAPABILITY_OPTIONAL_CONTROL_EXCHANGE,
    CAPABILITY_RETARGET_SINGLE_TARGET,
    CHROMESHELL_CRAB_SPEC,
    KHERU_SPELLSNATCHER_SPEC,
    MORPH_FLIP_SPECS,
    MorphFlipTriggerBinding,
    MorphFlipTriggerKind,
    WILLBENDER_SPEC,
    build_morph_flip_trigger_items,
    collect_morph_flip_triggers,
    eligible_control_exchange_pairs,
    eligible_kheru_spell_targets,
    eligible_willbender_stack_targets,
    match_morph_flip_spec_by_text,
    project_morph_face_down_privacy,
    project_morph_flip_trigger_options,
    resolve_bane_of_the_living,
    resolve_chromeshell_control_exchange,
    resolve_kheru_spellsnatcher,
    resolve_morph_flip_trigger,
    resolve_willbender_retarget,
)


PINNED_DB = os.environ.get("QUORUNE_PINNED_CARD_DB")
PINNED_SHA = os.environ.get("QUORUNE_PINNED_ORACLE_SHA256")
FOUR_NAMES = ("Willbender", "Chromeshell Crab", "Kheru Spellsnatcher", "Bane of the Living")


def _make_card_record_dict(name: str, oracle_id: str, type_line: str, oracle_text: str, **extra) -> dict:
    return {
        "oracle_id": oracle_id,
        "name": name,
        "mana_cost": extra.get("mana_cost", "{2}"),
        "mana_value": extra.get("mana_value", 2.0),
        "type_line": type_line,
        "oracle_text": oracle_text,
        "power": extra.get("power"),
        "toughness": extra.get("toughness"),
        "colors": extra.get("colors", []),
        "color_identity": extra.get("color_identity", extra.get("colors", [])),
        "keywords": extra.get("keywords", []),
        "produced_mana": extra.get("produced_mana", []),
        "layout": "normal",
        "legalities": {"commander": "legal", "vintage": "legal", "legacy": "legal"},
        "faces": [],
    }


def _fixture_records() -> list[dict]:
    return [
        _make_card_record_dict(
            "Willbender",
            WILLBENDER_SPEC.oracle_id,
            "Creature \u2014 Human Wizard",
            (
                "Morph {1}{U} (You may cast this card face down as a 2/2 creature for {3}. "
                "Turn it face up any time for its morph cost.)\n"
                "When this creature is turned face up, change the target of target spell or ability "
                "with a single target."
            ),
            mana_cost="{1}{U}",
            mana_value=2.0,
            power="1",
            toughness="2",
            colors=["U"],
            keywords=["Morph"],
        ),
        _make_card_record_dict(
            "Chromeshell Crab",
            CHROMESHELL_CRAB_SPEC.oracle_id,
            "Creature \u2014 Crab Beast",
            (
                "Morph {4}{U} (You may cast this card face down as a 2/2 creature for {3}. "
                "Turn it face up any time for its morph cost.)\n"
                "When this creature is turned face up, you may exchange control of target creature "
                "you control and target creature an opponent controls."
            ),
            mana_cost="{4}{U}",
            mana_value=5.0,
            power="3",
            toughness="3",
            colors=["U"],
            keywords=["Morph"],
        ),
        _make_card_record_dict(
            "Kheru Spellsnatcher",
            KHERU_SPELLSNATCHER_SPEC.oracle_id,
            "Creature \u2014 Snake Wizard",
            (
                "Morph {4}{U}{U} (You may cast this card face down as a 2/2 creature for {3}. "
                "Turn it face up any time for its morph cost.)\n"
                "When this creature is turned face up, counter target spell. If that spell is countered "
                "this way, exile it instead of putting it into its owner's graveyard. You may cast that "
                "card without paying its mana cost for as long as it remains exiled."
            ),
            mana_cost="{3}{U}",
            mana_value=4.0,
            power="3",
            toughness="3",
            colors=["U"],
            keywords=["Morph"],
        ),
        _make_card_record_dict(
            "Bane of the Living",
            BANE_OF_THE_LIVING_SPEC.oracle_id,
            "Creature \u2014 Insect",
            (
                "Morph {X}{B}{B} (You may cast this card face down as a 2/2 creature for {3}. "
                "Turn it face up any time for its morph cost.)\n"
                "When this creature is turned face up, all creatures get -X/-X until end of turn."
            ),
            mana_cost="{2}{B}{B}",
            mana_value=4.0,
            power="4",
            toughness="3",
            colors=["B"],
            keywords=["Morph"],
        ),
        _make_card_record_dict(
            "Grizzly Bears",
            "00000000-0000-0000-0000-000000000001",
            "Creature \u2014 Bear",
            "",
            mana_cost="{1}{G}",
            mana_value=2.0,
            power="2",
            toughness="2",
            colors=["G"],
        ),
        _make_card_record_dict(
            "Hill Giant",
            "00000000-0000-0000-0000-000000000002",
            "Creature \u2014 Giant",
            "",
            mana_cost="{3}{R}",
            mana_value=4.0,
            power="3",
            toughness="3",
            colors=["R"],
        ),
        _make_card_record_dict(
            "Lightning Bolt",
            "00000000-0000-0000-0000-000000000003",
            "Instant",
            "Lightning Bolt deals 3 damage to any target.",
            mana_cost="{R}",
            mana_value=1.0,
            colors=["R"],
        ),
        _make_card_record_dict(
            "Sol Ring",
            "00000000-0000-0000-0000-000000000004",
            "Artifact",
            "{T}: Add {C}{C}.",
            mana_cost="{1}",
            mana_value=1.0,
        ),
    ]


class MorphFlipTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import shutil
        import sqlite3

        cls._tmp = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls._tmp.name) / "morph-flip.sqlite3"
        shutil.copy2(DB_PATH, cls.db_path)
        records = _fixture_records()
        conn = sqlite3.connect(cls.db_path)
        cols = {row[1] for row in conn.execute("PRAGMA table_info(cards)").fetchall()}
        for rec in records:
            row = {
                "oracle_id": rec["oracle_id"],
                "name": rec["name"],
                "normalized_name": rec["name"].casefold(),
                "mana_cost": rec["mana_cost"],
                "mana_value": rec["mana_value"],
                "type_line": rec["type_line"],
                "oracle_text": rec["oracle_text"],
                "power": rec["power"],
                "toughness": rec["toughness"],
                "colors_json": json.dumps(rec["colors"]),
                "color_identity_json": json.dumps(rec["color_identity"]),
                "keywords_json": json.dumps(rec["keywords"]),
                "produced_mana_json": json.dumps(rec["produced_mana"]),
                "layout": rec["layout"],
                "legalities_json": json.dumps(rec["legalities"]),
                "faces_json": json.dumps(rec["faces"]),
                "raw_json": "{}",
            }
            if "released_at" in cols:
                row["released_at"] = "2020-01-01"
            filtered = {k: v for k, v in row.items() if k in cols}
            placeholders = ", ".join("?" for _ in filtered)
            conn.execute(
                f"INSERT OR REPLACE INTO cards ({', '.join(filtered)}) VALUES ({placeholders})",
                tuple(filtered.values()),
            )
        conn.commit()
        conn.close()
        cls.db = CardDatabase(cls.db_path)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.prepared_rules_by_players = {}
        cls.records = {row["name"]: row for row in records}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.prepared_rules_by_players.clear()
        cls.db.close()
        cls._tmp.cleanup()

    def session(self, seed: int, *, players: int = 4):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )
        keep_all(session)
        return session

    def place_on_battlefield(
        self,
        session,
        *,
        name: str,
        ref: str,
        owner: str,
        controller: str | None = None,
        face_down: bool = False,
        phased_out: bool = False,
    ) -> CardInstance:
        engine = session.engine
        rec = self.records[name]
        ctrl = controller or owner
        annotations = {}
        if face_down:
            annotations[MORPH_FACE_DOWN_ANNOTATION] = dict(face_down_characteristics("morph"))
        card = CardInstance(
            object_id=ref,
            ref=ref,
            oracle_id=rec["oracle_id"],
            printed_name=name,
            owner=owner,
            controller=ctrl,
            zone="battlefield",
            zone_timestamp=engine._next_zone_timestamp(),
            face_down=face_down,
            phased_out=phased_out,
            known_to=[owner] if face_down else list(engine.seats),
            revealed_to=[] if face_down else list(engine.seats),
            annotations=annotations,
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[ctrl].zones["battlefield"].append(card.object_id)
        return card

    def place_spell_on_stack(
        self,
        session,
        *,
        name: str,
        ref: str,
        controller: str,
        targets: list[str],
        kind: str = "spell",
        uncounterable: bool = False,
    ) -> tuple[CardInstance | None, StackItem]:
        engine = session.engine
        card = None
        card_object_id = None
        if kind == "spell":
            rec = self.records[name]
            card = CardInstance(
                object_id=f"CARD-{ref}",
                ref=f"CARD-{ref}",
                oracle_id=rec["oracle_id"],
                printed_name=name,
                owner=controller,
                controller=controller,
                zone="stack",
                zone_timestamp=engine._next_zone_timestamp(),
                known_to=list(engine.seats),
                revealed_to=list(engine.seats),
            )
            engine.state.cards[card.object_id] = card
            card_object_id = card.object_id
        context: dict = {"target_groups": {"default": list(targets)}}
        if uncounterable:
            context["cant_be_countered"] = True
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind=kind,
            controller=controller,
            label=name,
            card_object_id=card_object_id,
            targets=list(targets),
            visibility=list(engine.seats),
            context=context,
        )
        engine.state.stack.append(item)
        return card, item

    def _turn_up_event(self, card: CardInstance, *, announced_x: int | None = None) -> dict:
        event = {
            "card": card.ref,
            "object_ref": card.ref,
            "object_id": card.object_id,
            "logical_object_id": card.logical_object_id,
            "controller": card.controller,
            "types": ["creature"],
        }
        if announced_x is not None:
            event[TURN_UP_ANNOUNCED_X_FIELD] = announced_x
        return event

    def _flip_face_up_direct(self, session, card: CardInstance) -> None:
        card.face_down = False
        card.known_to = list(session.engine.seats)
        card.revealed_to = list(session.engine.seats)

    # ------------------------------------------------------------------
    # Spec & Oracle DB consistency
    # ------------------------------------------------------------------
    def test_specs_match_pinned_oracle_database(self) -> None:
        self.assertEqual(4, len(MORPH_FLIP_SPECS))
        if not (PINNED_DB and PINNED_SHA):
            self.skipTest("Pinned candidate287 DB env vars not set")
        db = CardDatabase(PINNED_DB)
        for spec in MORPH_FLIP_SPECS:
            rec = db.lookup(spec.card_name)
            self.assertEqual(spec.oracle_id, rec.oracle_id, spec.card_name)
            matched = match_morph_flip_spec_by_text(rec.oracle_text, card_name=rec.name)
            self.assertEqual(spec, matched, spec.card_name)
        db.close()

    def test_match_supports_legacy_card_name_subject_and_rejects_nonmatch(self) -> None:
        legacy = "When Willbender is turned face up, change the target of target spell or ability with a single target."
        self.assertEqual(WILLBENDER_SPEC, match_morph_flip_spec_by_text(legacy, card_name="Willbender"))
        self.assertIsNone(match_morph_flip_spec_by_text(legacy, card_name="Other Card"))
        self.assertIsNone(match_morph_flip_spec_by_text("When this creature enters, draw a card."))

    # ------------------------------------------------------------------
    # Closed binding validation
    # ------------------------------------------------------------------
    def test_binding_round_trip_and_negative_validation(self) -> None:
        binding = MorphFlipTriggerBinding(
            kind=MorphFlipTriggerKind.ALL_CREATURES_MINUS_X.value,
            capability_id=CAPABILITY_ALL_CREATURES_MINUS_X,
            controller="A",
            source_ref="BANE1",
            source_object_id="BANE1",
            source_logical_object_id="log-1",
            announced_x=3,
        )
        restored = MorphFlipTriggerBinding.from_dict(binding.to_dict())
        self.assertEqual(binding, restored)

        bad_cases = [
            {**binding.to_dict(), "schema_version": 2},
            {**binding.to_dict(), "schema_version": True},
            {**binding.to_dict(), "kind": "unknown_kind"},
            {**binding.to_dict(), "capability_id": CAPABILITY_RETARGET_SINGLE_TARGET},
            {**binding.to_dict(), "controller": ""},
            {**binding.to_dict(), "announced_x": -1},
            {**binding.to_dict(), "announced_x": True},
            {**binding.to_dict(), "announced_x": None},
            {**binding.to_dict(), "extra": 123},
        ]
        for payload in bad_cases:
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    MorphFlipTriggerBinding.from_dict(payload)

        with self.assertRaises(ValueError):
            MorphFlipTriggerBinding(
                kind=MorphFlipTriggerKind.RETARGET_SINGLE_STACK_ITEM.value,
                capability_id=CAPABILITY_RETARGET_SINGLE_TARGET,
                controller="A",
                source_ref="W1",
                source_object_id="W1",
                source_logical_object_id="log-w",
                announced_x=1,
            )

    # ------------------------------------------------------------------
    # Collector guards
    # ------------------------------------------------------------------
    def test_collect_ignores_face_down_phased_out_and_stale_logical_id(self) -> None:
        session = self.session(20261201, players=4)
        willbender = self.place_on_battlefield(session, name="Willbender", ref="WB-GUARD", owner="A", face_down=True)
        self.assertEqual((), collect_morph_flip_triggers(session.engine, self._turn_up_event(willbender)))

        self._flip_face_up_direct(session, willbender)
        willbender.phased_out = True
        self.assertEqual((), collect_morph_flip_triggers(session.engine, self._turn_up_event(willbender)))

        willbender.phased_out = False
        stale_event = self._turn_up_event(willbender)
        stale_event["logical_object_id"] = "stale-incarnation"
        self.assertEqual((), collect_morph_flip_triggers(session.engine, stale_event))

        # Controller mismatch rejected
        wrong_ctrl = self._turn_up_event(willbender)
        wrong_ctrl["controller"] = "B"
        self.assertEqual((), collect_morph_flip_triggers(session.engine, wrong_ctrl))

        # Valid face-up permanent collects exactly one descriptor
        collected = collect_morph_flip_triggers(session.engine, self._turn_up_event(willbender))
        self.assertEqual(1, len(collected))
        self.assertEqual(CAPABILITY_RETARGET_SINGLE_TARGET, collected[0]["capability_id"])

    # ------------------------------------------------------------------
    # Willbender (#226)
    # ------------------------------------------------------------------
    def test_willbender_retargets_spell_and_ability_in_multiplayer(self) -> None:
        session = self.session(20261202, players=4)
        wb = self.place_on_battlefield(session, name="Willbender", ref="WB1", owner="A", face_down=True)
        bear_a = self.place_on_battlefield(session, name="Grizzly Bears", ref="BA", owner="A")
        bear_c = self.place_on_battlefield(session, name="Grizzly Bears", ref="BC", owner="C")
        bear_d = self.place_on_battlefield(session, name="Grizzly Bears", ref="BD", owner="D")

        _, spell_single = self.place_spell_on_stack(
            session, name="Lightning Bolt", ref="S-SINGLE", controller="B", targets=[bear_a.ref], kind="spell"
        )
        _, ability_single = self.place_spell_on_stack(
            session, name="Ability Single", ref="S-ABIL", controller="B", targets=[bear_a.ref], kind="activated_ability"
        )
        self.place_spell_on_stack(
            session, name="Lightning Bolt", ref="S-ZERO", controller="B", targets=[], kind="spell"
        )
        self.place_spell_on_stack(
            session, name="Lightning Bolt", ref="S-TWO", controller="B", targets=[bear_a.ref, bear_c.ref], kind="spell"
        )

        self._flip_face_up_direct(session, wb)
        event = self._turn_up_event(wb)
        self.assertEqual(("S-SINGLE", "S-ABIL"), eligible_willbender_stack_targets(session.engine))

        items = build_morph_flip_trigger_items(session.engine, event, targets_by_source={wb.ref: [spell_single.ref]})
        self.assertEqual(1, len(items))
        binding = MorphFlipTriggerBinding.from_dict(items[0].context["morph_flip_binding"])

        # Redirect P2's Bolt from P1's bear to P3's bear
        result = resolve_morph_flip_trigger(
            session.engine,
            binding,
            stack_ref=spell_single.ref,
            new_target_ref=bear_c.ref,
            legal_new_targets=(bear_a.ref, bear_c.ref, bear_d.ref),
        )
        self.assertEqual(spell_single.ref, result)
        self.assertEqual([bear_c.ref], spell_single.targets)
        self.assertFalse(spell_single.context["targets_revalidated"])

        # Redirect single-target ability too
        resolve_willbender_retarget(
            session.engine,
            binding,
            stack_ref=ability_single.ref,
            new_target_ref=bear_d.ref,
        )
        self.assertEqual([bear_d.ref], ability_single.targets)

        # Negative cases: same target (CR 115.7a), self-target (CR 115.5), illegal target, 0/2 targets
        with self.assertRaises(GameRuleError):
            resolve_willbender_retarget(session.engine, binding, stack_ref=spell_single.ref, new_target_ref=bear_c.ref)
        with self.assertRaises(GameRuleError):
            resolve_willbender_retarget(session.engine, binding, stack_ref=spell_single.ref, new_target_ref=spell_single.ref)
        with self.assertRaises(GameRuleError):
            resolve_willbender_retarget(
                session.engine,
                binding,
                stack_ref=spell_single.ref,
                new_target_ref=bear_d.ref,
                legal_new_targets=(bear_a.ref,),
            )
        with self.assertRaises(GameRuleError):
            resolve_willbender_retarget(session.engine, binding, stack_ref="S-ZERO", new_target_ref=bear_d.ref)
        with self.assertRaises(GameRuleError):
            resolve_willbender_retarget(session.engine, binding, stack_ref="S-TWO", new_target_ref=bear_d.ref)
        with self.assertRaises(GameRuleError):
            build_morph_flip_trigger_items(session.engine, event, targets_by_source={wb.ref: ["S-TWO"]})

        # Missing stack item returns cleanly
        self.assertEqual("", resolve_willbender_retarget(session.engine, binding, stack_ref="S-GONE", new_target_ref=bear_d.ref))

    # ------------------------------------------------------------------
    # Chromeshell Crab
    # ------------------------------------------------------------------
    def test_chromeshell_crab_exchange_decline_and_revalidation(self) -> None:
        session = self.session(20261203, players=4)
        crab = self.place_on_battlefield(session, name="Chromeshell Crab", ref="CRAB1", owner="A", face_down=True)
        own = self.place_on_battlefield(session, name="Grizzly Bears", ref="OWN1", owner="A")
        opp = self.place_on_battlefield(session, name="Hill Giant", ref="OPP1", owner="B")
        third = self.place_on_battlefield(session, name="Grizzly Bears", ref="P3C", owner="C")
        noncreature = self.place_on_battlefield(session, name="Sol Ring", ref="SR1", owner="B")

        self._flip_face_up_direct(session, crab)
        event = self._turn_up_event(crab)
        pairs = eligible_control_exchange_pairs(session.engine, "A")
        self.assertIn((own.ref, opp.ref), pairs)
        self.assertIn((own.ref, third.ref), pairs)
        self.assertNotIn((own.ref, noncreature.ref), pairs)
        self.assertNotIn((own.ref, crab.ref), pairs)

        # Invalid placement targets rejected
        with self.assertRaises(GameRuleError):
            build_morph_flip_trigger_items(session.engine, event, targets_by_source={crab.ref: [own.ref, crab.ref]})
        with self.assertRaises(GameRuleError):
            build_morph_flip_trigger_items(session.engine, event, targets_by_source={crab.ref: [opp.ref, third.ref]})

        items = build_morph_flip_trigger_items(session.engine, event, targets_by_source={crab.ref: [own.ref, opp.ref]})
        binding = MorphFlipTriggerBinding.from_dict(items[0].context["morph_flip_binding"])
        self.assertEqual(CAPABILITY_OPTIONAL_CONTROL_EXCHANGE, binding.capability_id)

        # Optional decline leaves control unchanged
        declined = resolve_chromeshell_control_exchange(
            session.engine, binding, own_creature_ref=own.ref, opponent_creature_ref=opp.ref, accept=False
        )
        self.assertEqual((), declined)
        self.assertEqual("A", own.controller)
        self.assertEqual("B", opp.controller)

        # Phased-out opponent creature prevents exchange (CR 701.10a / 608.2b)
        opp.phased_out = True
        self.assertEqual(
            (),
            resolve_chromeshell_control_exchange(
                session.engine, binding, own_creature_ref=own.ref, opponent_creature_ref=opp.ref
            ),
        )
        opp.phased_out = False

        # Same-controller intervention prevents exchange (CR 701.10a)
        opp.controller = "A"
        self.assertEqual(
            (),
            resolve_chromeshell_control_exchange(
                session.engine, binding, own_creature_ref=own.ref, opponent_creature_ref=opp.ref
            ),
        )
        opp.controller = "B"

        # Valid exchange swaps A <-> B and leaves C untouched
        swapped = resolve_morph_flip_trigger(
            session.engine, binding, own_creature_ref=own.ref, opponent_creature_ref=opp.ref, accept=True
        )
        self.assertEqual((own.ref, opp.ref), swapped)
        self.assertEqual("B", own.controller)
        self.assertEqual("A", opp.controller)
        self.assertEqual("C", third.controller)

    # ------------------------------------------------------------------
    # Kheru Spellsnatcher
    # ------------------------------------------------------------------
    def test_kheru_spellsnatcher_counter_exile_free_cast_and_negatives(self) -> None:
        session = self.session(20261204, players=4)
        kheru = self.place_on_battlefield(session, name="Kheru Spellsnatcher", ref="KS1", owner="A", face_down=True)
        bear_c = self.place_on_battlefield(session, name="Grizzly Bears", ref="BC", owner="C")
        bolt_card, bolt_spell = self.place_spell_on_stack(
            session, name="Lightning Bolt", ref="S-BOLT", controller="B", targets=[bear_c.ref], kind="spell"
        )
        uncounter_card, uncounter_spell = self.place_spell_on_stack(
            session, name="Lightning Bolt", ref="S-UNCNT", controller="B", targets=[bear_c.ref], kind="spell", uncounterable=True
        )
        _, copy_spell = self.place_spell_on_stack(
            session, name="Lightning Bolt", ref="S-COPY", controller="B", targets=[bear_c.ref], kind="spell_copy"
        )
        self.place_spell_on_stack(
            session, name="Triggered", ref="S-TRIG", controller="B", targets=[], kind="triggered_ability"
        )

        self._flip_face_up_direct(session, kheru)
        event = self._turn_up_event(kheru)
        eligible = eligible_kheru_spell_targets(session.engine)
        self.assertIn("S-BOLT", eligible)
        self.assertIn("S-COPY", eligible)
        self.assertNotIn("S-TRIG", eligible)

        with self.assertRaises(GameRuleError):
            build_morph_flip_trigger_items(session.engine, event, targets_by_source={kheru.ref: ["S-TRIG"]})

        items = build_morph_flip_trigger_items(session.engine, event, targets_by_source={kheru.ref: [bolt_spell.ref]})
        binding = MorphFlipTriggerBinding.from_dict(items[0].context["morph_flip_binding"])
        self.assertEqual(CAPABILITY_COUNTER_EXILE_FREE_CAST, binding.capability_id)

        # Positive: real spell countered -> exiled -> free cast permission (allow_land=False)
        outcome = resolve_morph_flip_trigger(session.engine, binding, stack_ref=bolt_spell.ref)
        self.assertEqual(
            {"countered": True, "exiled": True, "permission_granted": True, "exiled_ref": bolt_card.ref},
            outcome,
        )
        self.assertEqual("exile", bolt_card.zone)
        perm = bolt_card.annotations["temporary_play_permission"]
        self.assertEqual("A", perm["player"])
        self.assertFalse(perm["allow_land"])
        self.assertTrue(perm["allow_spell"])
        self.assertTrue(perm["without_mana_cost"])
        self.assertEqual("until_used", perm["duration"])
        self.assertEqual(bolt_card.logical_object_id, perm["linked_play_incarnation"])

        # Only controller A holds permission; persists across turns
        self.assertIsNotNone(current_temporary_play_permission(session.state, "A", bolt_card))
        for other in ("B", "C", "D"):
            self.assertIsNone(current_temporary_play_permission(session.state, other, bolt_card))
        orig_turn = session.state.turn_sequence
        session.state.turn_sequence += 3
        self.assertTrue(temporary_play_permission_is_current(session.state, "A", bolt_card, perm))
        session.state.turn_sequence = orig_turn

        # Zone change / new incarnation immediately revokes permission (CR 400.7)
        saved_zone = bolt_card.zone
        bolt_card.zone = "graveyard"
        self.assertFalse(temporary_play_permission_is_current(session.state, "A", bolt_card, perm))
        bolt_card.zone = saved_zone
        saved_logical = bolt_card.logical_object_id
        bolt_card.zone_change_counter += 1
        self.assertNotEqual(saved_logical, bolt_card.logical_object_id)
        self.assertFalse(temporary_play_permission_is_current(session.state, "A", bolt_card, perm))

        # Negative: ability rejected
        with self.assertRaises(GameRuleError):
            resolve_kheru_spellsnatcher(session.engine, binding, stack_ref="S-TRIG")

        # Negative: uncounterable spell is NOT exiled and grants NO permission
        unc_outcome = resolve_kheru_spellsnatcher(session.engine, binding, stack_ref=uncounter_spell.ref)
        self.assertEqual({"countered": False, "exiled": False, "permission_granted": False, "exiled_ref": None}, unc_outcome)
        self.assertEqual("stack", uncounter_card.zone)
        self.assertNotIn("temporary_play_permission", uncounter_card.annotations)

        # Negative: spell copy countered but NO card exiled / NO permission granted
        copy_outcome = resolve_kheru_spellsnatcher(session.engine, binding, stack_ref=copy_spell.ref)
        self.assertEqual({"countered": True, "exiled": False, "permission_granted": False, "exiled_ref": None}, copy_outcome)

        # Missing stack item returns cleanly
        gone_outcome = resolve_kheru_spellsnatcher(session.engine, binding, stack_ref="S-GONE")
        self.assertEqual({"countered": False, "exiled": False, "permission_granted": False, "exiled_ref": None}, gone_outcome)

    # ------------------------------------------------------------------
    # Bane of the Living (#204)
    # ------------------------------------------------------------------
    def test_bane_of_the_living_minus_x_lki_phased_out_and_zero_x(self) -> None:
        session = self.session(20261205, players=4)
        bane = self.place_on_battlefield(session, name="Bane of the Living", ref="BANE1", owner="A", face_down=True)
        bear_b = self.place_on_battlefield(session, name="Grizzly Bears", ref="BB", owner="B")
        giant_c = self.place_on_battlefield(session, name="Hill Giant", ref="GC", owner="C")
        phased_d = self.place_on_battlefield(session, name="Grizzly Bears", ref="PD", owner="D", phased_out=True)
        facedown_d = self.place_on_battlefield(session, name="Hill Giant", ref="FD-D", owner="D", face_down=True)
        sol_ring = self.place_on_battlefield(session, name="Sol Ring", ref="SR", owner="A")

        self._flip_face_up_direct(session, bane)
        # Non-morph turn-up with no announced_x defaults X=0 (CR 107.3c / 702.37f)
        zero_desc = collect_morph_flip_triggers(session.engine, self._turn_up_event(bane))
        zero_binding = MorphFlipTriggerBinding.from_dict(zero_desc[0]["binding"])
        self.assertEqual(0, zero_binding.announced_x)
        ce_before = len(session.state.continuous_effects)
        self.assertEqual((), resolve_bane_of_the_living(session.engine, zero_binding))
        self.assertEqual(ce_before, len(session.state.continuous_effects))

        # Invalid announced_x rejected
        for bad_x in (-1, True, "2"):
            bad_event = self._turn_up_event(bane)
            bad_event[TURN_UP_ANNOUNCED_X_FIELD] = bad_x
            with self.assertRaises(GameRuleError):
                collect_morph_flip_triggers(session.engine, bad_event)

        # Positive: Morph {X}{B}{B} with X=2 bound via morph_turn_up_x_annotation
        bane.annotations[MORPH_TURN_UP_X_ANNOTATION] = morph_turn_up_x_annotation(
            bane, method="morph", announced_x=2
        )
        event_x2 = self._turn_up_event(bane, announced_x=2)
        with self.assertRaises(GameRuleError):
            build_morph_flip_trigger_items(session.engine, event_x2, targets_by_source={bane.ref: [bear_b.ref]})

        items = build_morph_flip_trigger_items(session.engine, event_x2)
        binding = MorphFlipTriggerBinding.from_dict(items[0].context["morph_flip_binding"])
        self.assertEqual(2, binding.announced_x)

        # Simulate Bane leaving battlefield before resolution (LKI keeps locked X=2!)
        bane.zone = "graveyard"
        session.state.players["A"].zones["battlefield"].remove(bane.object_id)

        affected = resolve_morph_flip_trigger(session.engine, binding)
        self.assertEqual(tuple(sorted((bear_b.ref, giant_c.ref, facedown_d.ref))), affected)
        self.assertNotIn(phased_d.ref, affected)
        self.assertNotIn(sol_ring.ref, affected)

        # Creature entering AFTER resolution is NOT affected (CR 611.2c)
        late_bear = self.place_on_battlefield(session, name="Grizzly Bears", ref="LATE", owner="A")
        effects = [e for e in session.state.continuous_effects if e.source_id == bane.object_id]
        self.assertEqual(1, len(effects))
        locked_ids = {ident.object_id for ident in effects[0].locked_objects}
        self.assertEqual({bear_b.object_id, giant_c.object_id, facedown_d.object_id}, locked_ids)
        self.assertNotIn(late_bear.object_id, locked_ids)
        self.assertEqual(("modify_power_toughness", (-2, -2)), (effects[0].operations[0].op, effects[0].operations[0].value))

    # ------------------------------------------------------------------
    # Privacy (CR 708.2 / 708.8)
    # ------------------------------------------------------------------
    def test_face_down_privacy_and_trigger_option_projection(self) -> None:
        session = self.session(20261206, players=4)
        kheru = self.place_on_battlefield(session, name="Kheru Spellsnatcher", ref="KS-PRIV", owner="A", face_down=True)
        self.place_spell_on_stack(session, name="Lightning Bolt", ref="S-PRIV", controller="B", targets=["A"], kind="spell")

        # While face down: controller sees identity, all opponents see redacted 2/2
        ctrl_view = project_morph_face_down_privacy(session.engine, kheru, viewer_seat="A")
        self.assertFalse(ctrl_view["redacted"])
        self.assertEqual("Kheru Spellsnatcher", ctrl_view["printed_name"])
        self.assertTrue(ctrl_view["has_morph_flip_trigger"])

        for opp in ("B", "C", "D"):
            opp_view = project_morph_face_down_privacy(session.engine, kheru, viewer_seat=opp)
            self.assertTrue(opp_view["redacted"])
            self.assertNotIn("printed_name", opp_view)
            self.assertNotIn("oracle_id", opp_view)
            self.assertNotIn("has_morph_flip_trigger", opp_view)
            self.assertEqual(("2", "2", ["creature"]), (opp_view["power"], opp_view["toughness"], opp_view["types"]))

        # After turning face up: all seats see printed identity; only controller can choose targets
        self._flip_face_up_direct(session, kheru)
        desc = collect_morph_flip_triggers(session.engine, self._turn_up_event(kheru))
        binding = MorphFlipTriggerBinding.from_dict(desc[0]["binding"])
        for seat in ("A", "B", "C", "D"):
            pub = project_morph_face_down_privacy(session.engine, kheru, viewer_seat=seat)
            self.assertFalse(pub["redacted"])
            self.assertEqual("Kheru Spellsnatcher", pub["printed_name"])
            self.assertEqual(MorphFlipTriggerKind.COUNTER_SPELL_EXILE_FREE_CAST.value, pub["morph_flip_kind"])

        a_opts = project_morph_flip_trigger_options(session.engine, binding, viewer_seat="A")
        self.assertTrue(a_opts["can_choose"])
        self.assertEqual(("S-PRIV",), a_opts["eligible_targets"])
        for opp in ("B", "C", "D"):
            opp_opts = project_morph_flip_trigger_options(session.engine, binding, viewer_seat=opp)
            self.assertFalse(opp_opts["can_choose"])
            self.assertEqual((), opp_opts["eligible_targets"])

    # ------------------------------------------------------------------
    # Replay hash determinism & checkpoint round-trip
    # ------------------------------------------------------------------
    def test_replay_hash_determinism_and_checkpoint_round_trip(self) -> None:
        from copy import deepcopy
        from quorune.model import GameState

        base_session = self.session(20261299, players=4)
        bane = self.place_on_battlefield(base_session, name="Bane of the Living", ref="BANE-RH", owner="A", face_down=True)
        self.place_on_battlefield(base_session, name="Grizzly Bears", ref="BEAR-RH", owner="B")
        self.place_on_battlefield(base_session, name="Hill Giant", ref="GIANT-RH", owner="C")
        self._flip_face_up_direct(base_session, bane)
        base_env = checkpoint_envelope(base_session.state)

        def run_from_checkpoint(*, announced_x: int) -> tuple[str, dict]:
            clone_session = self.session(20261299, players=4)
            clone_session.engine.state = GameState.from_dict(deepcopy(base_env["state"]))
            clone_bane = clone_session.engine.state.cards[bane.object_id]
            clone_bane.annotations[MORPH_TURN_UP_X_ANNOTATION] = morph_turn_up_x_annotation(
                clone_bane, method="morph", announced_x=announced_x
            )
            event = self._turn_up_event(clone_bane, announced_x=announced_x)
            items = build_morph_flip_trigger_items(clone_session.engine, event)
            binding = MorphFlipTriggerBinding.from_dict(items[0].context["morph_flip_binding"])
            resolve_morph_flip_trigger(clone_session.engine, binding)
            digest = authoritative_state_hash(clone_session.engine.state)
            env = checkpoint_envelope(clone_session.engine.state)
            reloaded = GameState.from_dict(deepcopy(env["state"]))
            self.assertEqual(digest, authoritative_state_hash(reloaded))
            return digest, env

        h1, env1 = run_from_checkpoint(announced_x=2)
        h2, _ = run_from_checkpoint(announced_x=2)
        h3, _ = run_from_checkpoint(announced_x=3)
        self.assertEqual(h1, h2)
        self.assertNotEqual(h1, h3)
        self.assertEqual(h1, env1["state_hash"])


if __name__ == "__main__":
    unittest.main()
