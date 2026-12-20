"""Generic CR 702.134c (Mentor) & CR 702.149c (Training) listener tests."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import (
    keep_all,
    load_assets,
    make_session,
    pass_current,
    register_current_fixture_programs,
)
from quorune.ability_fragments import (
    CombatKeywordTriggerKind,
    CombatKeywordTriggerSpec,
    ability_fragment_to_dict,
)
from quorune.attack_counter_triggers import (
    TRAINING_PLACED_COUNTERS_FIELD,
    TRAINING_RESOLVED_EVENT,
    AttackCounterTriggerOccurrence,
    AttackerPowerSnapshot,
    TrainingQualification,
    TrainingResolvedOccurrence,
    attack_counter_trigger_stack_item,
    dispatch_resolved_training,
    record_training_placed_counters,
    training_self_listener_condition,
)
from quorune.attack_transition_model import AttackObjectIdentity
from quorune.carddb import CardRecord
from quorune.mentor import MENTOR_RESOLVED_EVENT
from quorune.model import CardInstance, CombatState
from quorune.oracle_ir import compile_oracle_card
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.stack_counter import counter_stack_item

CAP_MENTORS = "trigger.event.creature.mentors"
CAP_TRAINS = "trigger.event.creature.trains"


def _augmented_registry() -> CapabilityRegistry:
    """Return an in-memory registry adding ready-to-wire Mentor/Training event caps."""
    reg_path = (
        Path(__file__).resolve().parents[1]
        / "quorune"
        / "rules"
        / "capability-registry.json"
    )
    raw = read_capability_registry_document(reg_path)
    for cap_id, rules, summary, components, test_ids in (
        (
            CAP_MENTORS,
            ["603.2", "603.3", "702.134", "702.134a", "702.134c"],
            "Generic listeners observing a resolving Mentor triggered ability.",
            [
                "quorune.mentor.MENTOR_RESOLVED_EVENT",
                "quorune.mentor.dispatch_resolved_mentor",
                "quorune.compiler.keyword_event_effect_nodes._completion_listener",
            ],
            [
                "tests.test_rules_kw_mentor_training.KwMentorTrainingLiveTests.test_kw_mt_mentor_live_normal_solemnity_departure_fizzle_countered",
                "tests.test_rules_kw_mentor_training.KwMentorTrainingLiveTests.test_kw_mt_mentor_live_copy_control_change_privacy_and_replay",
            ],
        ),
        (
            CAP_TRAINS,
            ["603.2", "603.3", "702.149", "702.149a", "702.149c"],
            "Generic listeners observing a resolving Training ability that puts +1/+1 counters.",
            [
                "quorune.attack_counter_triggers.TRAINING_RESOLVED_EVENT",
                "quorune.attack_counter_triggers.dispatch_resolved_training",
                "quorune.attack_counter_triggers.training_self_listener_condition",
                "quorune.compiler.keyword_event_effect_nodes._completion_listener",
            ],
            [
                "tests.test_rules_kw_mentor_training.KwMentorTrainingLiveTests.test_kw_mt_training_live_normal_doubling_solemnity_departure_countered",
                "tests.test_rules_kw_mentor_training.KwMentorTrainingLiveTests.test_kw_mt_training_live_copy_control_change_privacy_and_replay",
            ],
        ),
    ):
        if any(c["id"] == cap_id for c in raw["capabilities"]):
            continue
        raw["capabilities"].append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": rules,
                "supported_profiles": [
                    "traditional",
                    "commander_duel",
                    "commander_review",
                ],
                "dependencies": ["trigger.placement.apnap"],
                "implementation_components": components,
                "applicability": {
                    "summary": summary,
                    "inputs": ["Resolved Mentor or Training stack occurrence"],
                    "outputs": ["Normalized semantic trigger batch"],
                    "exclusions": ["Countered or fizzled abilities"],
                },
                "required_evidence": [
                    "positive",
                    "negative",
                    "interaction",
                    "multiplayer",
                    "privacy",
                    "replay",
                ],
                "positive_tests": list(test_ids),
                "negative_tests": list(test_ids),
                "interaction_tests": list(test_ids),
                "multiplayer_tests": list(test_ids),
                "privacy_tests": list(test_ids),
                "replay_tests": list(test_ids),
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "In-memory test registry fixture.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "In-memory test registry fixture.",
                "blockers": [],
            }
        )
    registry = CapabilityRegistry(raw)
    registry.mark_evidence_verified(
        hashlib.sha256(
            json.dumps(raw, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
    )
    return registry


def _record(
    name: str,
    type_line: str,
    oracle_text: str,
    *,
    keywords: tuple[str, ...] = (),
    power: str = "2",
    toughness: str = "2",
) -> CardRecord:
    slug = "".join(ch if ch.isalnum() else "-" for ch in name.casefold()).strip("-")
    return CardRecord(
        oracle_id=f"kw-mt-{slug}",
        name=name,
        mana_cost="{2}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=keywords,
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class _FixtureCardDB:
    """Thin read-only CardDatabase wrapper adding synthetic test records."""

    def __init__(self, base, records):
        self._base = base
        self._by_id = {rec.oracle_id: rec for rec in records}
        self._by_name = {rec.name.casefold(): rec for rec in records}

    def by_oracle_id(self, oracle_id: str) -> CardRecord:
        if oracle_id in self._by_id:
            return self._by_id[oracle_id]
        return self._base.by_oracle_id(oracle_id)

    def require_oracle_id(self, oracle_id: str) -> None:
        if oracle_id in self._by_id:
            return
        self._base.require_oracle_id(oracle_id)

    def lookup(self, name: str, *args, **kwargs) -> CardRecord:
        rec = self._by_name.get(str(name).casefold())
        if rec is not None:
            return rec
        return self._base.lookup(name, *args, **kwargs)

    def rulings_for(self, oracle_id: str):
        if oracle_id in self._by_id:
            return []
        return self._base.rulings_for(oracle_id)

    def __getattr__(self, name: str):
        return getattr(self._base, name)


def _combat_session(db, mishra, zimone, seed: int, *, prepared=None):
    session = make_session(
        db,
        mishra,
        zimone,
        players=4,
        seed=seed,
        prepared_rules_by_players=prepared,
        auto_pass_empty=False,
    )
    keep_all(session)
    engine = session.engine
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    engine.state.priority_player = None
    engine.state.priority_passes = []
    engine.state.phase_index = 5
    engine.state.phase = "combat"
    engine.state.step = "declare_attackers"
    engine.state.combat = CombatState()
    session.commands.clear()
    session.decisions.clear()
    return session


def _seed_registered_permanent(
    engine,
    db,
    record: CardRecord,
    *,
    ref: str,
    seat: str = "A",
    registry: CapabilityRegistry,
    power: int | None = None,
    toughness: int | None = None,
    kinds: tuple[CombatKeywordTriggerKind, ...] = (),
) -> CardInstance:
    register_current_fixture_programs(
        db,
        engine.semantics,
        (record,),
        capability_registry=registry,
        profile=engine.state.config.review_profile,
    )
    card = CardInstance(
        object_id=f"kw-mt-obj:{ref}",
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        zone_timestamp=engine.state.event_sequence + 1,
        known_to=list(engine.seats),
        revealed_to=list(engine.seats),
    )
    if power is not None:
        card.annotations["temporary_base_power"] = str(power)
    if toughness is not None:
        card.annotations["temporary_base_toughness"] = str(toughness)
    if kinds:
        card.annotations["ability_fragments"] = [
            ability_fragment_to_dict(CombatKeywordTriggerSpec(kind=kind, amount=1))
            for kind in kinds
        ]
    engine.state.cards[card.object_id] = card
    engine.state.players[seat].zones["battlefield"].append(card.object_id)
    return card


def _seed_combat_creature(
    engine,
    db,
    record: CardRecord,
    *,
    seat: str = "A",
    power: int,
    toughness: int = 4,
    kinds: tuple[CombatKeywordTriggerKind, ...] = (),
    registry: CapabilityRegistry,
) -> CardInstance:
    register_current_fixture_programs(
        db,
        engine.semantics,
        (record,),
        capability_registry=registry,
        profile=engine.state.config.review_profile,
    )
    ref = engine._next_ref("C")
    card = CardInstance(
        object_id=f"kw-mt-creature:{ref}",
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        zone_timestamp=engine.state.event_sequence + 1,
        temporary_keywords=["Haste"],
        known_to=list(engine.seats),
        revealed_to=list(engine.seats),
    )
    if kinds and kinds[0].value.casefold() not in {k.casefold() for k in record.keywords}:
        # Explicit override for negative test (e.g., Dethrone on a Training creature).
        card.annotations["ability_fragments"] = [
            ability_fragment_to_dict(CombatKeywordTriggerSpec(kind=kind, amount=1))
            for kind in kinds
        ]
    engine.state.cards[card.object_id] = card
    engine.state.players[seat].zones["battlefield"].append(card.object_id)
    return card


def _seed_plain_attacker(engine, name: str, *, power: int, toughness: int = 4, seat: str = "A") -> CardInstance:
    ref = engine.create_token(
        seat,
        name=name,
        characteristics={
            "type_line": "Creature — Test",
            "power": str(power),
            "toughness": str(toughness),
        },
        temporary_keywords=("Haste",),
    )[0]
    return engine._resolve_object(seat, ref, zones={"battlefield"})


def _seed_db_permanent(engine, db, name: str, *, ref: str, seat: str = "A") -> CardInstance:
    record = db.lookup(name)
    register_current_fixture_programs(
        db, engine.semantics, (record,), profile=engine.state.config.review_profile
    )
    card = CardInstance(
        object_id=f"kw-mt-db:{ref}",
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        zone_timestamp=engine.state.event_sequence + 1,
        known_to=list(engine.seats),
        revealed_to=list(engine.seats),
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[seat].zones["battlefield"].append(card.object_id)
    return card


def _order_triggers_if_needed(session) -> None:
    while (
        session.state.pending_decision is not None
        and session.state.pending_decision.kind == "trigger.order"
    ):
        decision = session.state.pending_decision
        actor = decision.actors[0]
        refs = [row["id"] for row in decision.payload_by_actor[actor]["triggers"]]
        result = session.act(f"pilot:{actor}", {"a": "order", "triggers": refs})
        if not result.ok:
            raise AssertionError(result.summary)


def _resolve_stack(session) -> None:
    steps = 0
    while session.state.stack or (
        session.state.pending_decision is not None
        and session.state.pending_decision.kind in {"trigger.order", "semantic.target"}
    ):
        steps += 1
        if steps > 120:
            raise AssertionError("Stack resolution did not settle")
        decision = session.state.pending_decision
        if decision is None:
            session.engine._grant_priority(session.state.active_player)
            decision = session.state.pending_decision
        if decision is None:
            break
        if decision.kind == "trigger.order":
            _order_triggers_if_needed(session)
            continue
        if decision.kind == "semantic.target":
            actor = decision.actors[0]
            payload = decision.payload_by_actor.get(actor, {})
            candidates = payload.get("candidates") or payload.get("options") or ()
            if not candidates:
                raise AssertionError(f"Expected target candidate in {payload}")
            first = candidates[0]
            ref = first["id"] if isinstance(first, dict) else first
            result = session.act(
                f"pilot:{actor}", {"action_id": "choose", "targets": [ref]}
            )
            if not result.ok:
                raise AssertionError(result.summary)
            continue
        if decision.kind == "priority":
            pass_current(session)
            continue
        raise AssertionError(f"Unexpected decision kind {decision.kind}")


class KwMentorTrainingCompilerAndModelTests(unittest.TestCase):
    """Compiler fail-closed gating, augmented exact lowering, and incarnation guards."""

    def _registry_without_kw_mt(self, *cap_ids: str) -> CapabilityRegistry:
        from pathlib import Path
        reg_path = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"
        raw = read_capability_registry_document(reg_path)
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in set(cap_ids)]
        registry = CapabilityRegistry(raw)
        registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
        return registry

    def test_kw_mt_training_compiler_fail_closed_and_exact_with_capability(self):
        default_reg = self._registry_without_kw_mt(CAP_TRAINS)
        aug_reg = _augmented_registry()
        cases = (
            (
                "When this creature trains, draw a card.",
                training_self_listener_condition(),
                f"{TRAINING_RESOLVED_EVENT}-self-draw-v1",
            ),
            (
                "Whenever this creature trains, draw a card.",
                training_self_listener_condition(),
                f"{TRAINING_RESOLVED_EVENT}-self-draw-v1",
            ),
            (
                "Whenever a creature trains, draw a card.",
                None,
                f"{TRAINING_RESOLVED_EVENT}-draw-v1",
            ),
        )
        for text, expected_cond, expected_tmpl in cases:
            with self.subTest(text=text):
                card = _record(
                    "KW MT Trainee",
                    "Creature — Soldier",
                    f"Training\n{text}",
                    keywords=("Training",),
                    power="1",
                    toughness="1",
                )
                blocked = compile_oracle_card(
                    card,
                    capability_registry=default_reg,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", blocked.status)
                self.assertTrue(
                    any(
                        f"capability:missing:{CAP_TRAINS}" in res.blockers
                        for res in blocked.faces[0].residuals
                    )
                )

                exact = compile_oracle_card(
                    card,
                    capability_registry=aug_reg,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", exact.status)
                listener_nodes = [
                    n for n in exact.faces[0].nodes if n.event == TRAINING_RESOLVED_EVENT
                ]
                self.assertEqual(1, len(listener_nodes))
                node = listener_nodes[0]
                self.assertTrue(node.exact)
                self.assertEqual(expected_cond, node.event_condition)
                self.assertEqual(expected_tmpl, node.template_id)
                self.assertIn(CAP_TRAINS, node.capability_dependencies)
                self.assertEqual(
                    ({"op": "draw", "player": "$controller", "count": 1, "private": True},),
                    node.effects,
                )

    def test_kw_mt_mentor_compiler_fail_closed_and_exact_with_capability(self):
        default_reg = self._registry_without_kw_mt(CAP_MENTORS)
        aug_reg = _augmented_registry()
        self_cond = training_self_listener_condition()
        cases = (
            ("When this creature mentors, draw a card.", self_cond, f"{MENTOR_RESOLVED_EVENT}-self-draw-v1"),
            ("Whenever this creature mentors, draw a card.", self_cond, f"{MENTOR_RESOLVED_EVENT}-self-draw-v1"),
            ("When this creature mentors a creature, draw a card.", self_cond, f"{MENTOR_RESOLVED_EVENT}-self-draw-v1"),
            ("Whenever this creature mentors another creature, draw a card.", self_cond, f"{MENTOR_RESOLVED_EVENT}-self-draw-v1"),
            ("Whenever a creature mentors another creature, draw a card.", None, f"{MENTOR_RESOLVED_EVENT}-draw-v1"),
        )
        for text, expected_cond, expected_tmpl in cases:
            with self.subTest(text=text):
                card = _record(
                    "KW MT Mentor",
                    "Creature — Soldier",
                    f"Mentor\n{text}",
                    keywords=("Mentor",),
                    power="4",
                    toughness="4",
                )
                blocked = compile_oracle_card(
                    card,
                    capability_registry=default_reg,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", blocked.status)
                self.assertTrue(
                    any(
                        f"capability:missing:{CAP_MENTORS}" in res.blockers
                        for res in blocked.faces[0].residuals
                    )
                )

                exact = compile_oracle_card(
                    card,
                    capability_registry=aug_reg,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", exact.status)
                listener_nodes = [
                    n for n in exact.faces[0].nodes if n.event == MENTOR_RESOLVED_EVENT
                ]
                self.assertEqual(1, len(listener_nodes))
                node = listener_nodes[0]
                self.assertTrue(node.exact)
                self.assertEqual(expected_cond, node.event_condition)
                self.assertEqual(expected_tmpl, node.template_id)
                self.assertIn(CAP_MENTORS, node.capability_dependencies)

    def test_kw_mt_record_training_counters_rejects_incarnation_mismatch(self):
        source = AttackObjectIdentity("obj-tr-inc", "log-tr-old", "C1")
        other = AttackObjectIdentity("obj-big", "log-big", "C2")
        qual = TrainingQualification(
            source=source,
            attacker_powers=(
                AttackerPowerSnapshot(source, 2),
                AttackerPowerSnapshot(other, 4),
            ),
        )
        occ = AttackCounterTriggerOccurrence.create(
            transition_id="tx-inc",
            kind=CombatKeywordTriggerKind.TRAINING,
            controller="A",
            source=source,
            qualification=qual,
            instance_index=0,
        )
        item = attack_counter_trigger_stack_item(
            occ, ref="S1", stack_id="st-inc", visibility=["A", "B"]
        )
        item.context["currently_resolving"] = True

        host = mock.Mock()
        host.state.stack = [item]
        # Card on battlefield now has a DIFFERENT logical_object_id (flickered).
        host.state.cards = {"obj-tr-inc": mock.Mock(logical_object_id="log-tr-new")}
        result = mock.Mock(
            subject_kind="permanent",
            subject_id="obj-tr-inc",
            counter_name="+1/+1",
            placed=1,
            committed_transition=mock.Mock(incarnation="log-tr-new"),
        )
        record_training_placed_counters(host, (result,))
        self.assertNotIn(TRAINING_PLACED_COUNTERS_FIELD, item.context)

        # Matching incarnation records normally.
        host.state.cards = {"obj-tr-inc": mock.Mock(logical_object_id="log-tr-old")}
        result_ok = mock.Mock(
            subject_kind="permanent",
            subject_id="obj-tr-inc",
            counter_name="+1/+1",
            placed=1,
            committed_transition=mock.Mock(incarnation="log-tr-old"),
        )
        record_training_placed_counters(host, (result_ok,))
        self.assertEqual(1, item.context[TRAINING_PLACED_COUNTERS_FIELD])

        # dispatch_resolved_training also sees manual .self subscribers.
        host.semantics.programs_for_event.side_effect = (
            lambda ev: [object()] if ev == f"{TRAINING_RESOLVED_EVENT}.self" else []
        )
        resolved = dispatch_resolved_training(host, item, placed_plus_one_counters=1)
        self.assertIsInstance(resolved, TrainingResolvedOccurrence)
        host._dispatch_semantic_event.assert_called_once()


class KwMentorTrainingLiveTests(unittest.TestCase):
    """Live 4-player GameEngine tests with real compiled & registered listener programs."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.aug_registry = _augmented_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def _training_records(self):
        self_rec = _record(
            "KW MT Self Trainee",
            "Creature — Human Soldier",
            "Training\nWhen this creature trains, draw a card.",
            keywords=("Training",),
            power="2",
            toughness="2",
        )
        watch_rec = _record(
            "KW MT Training Watcher",
            "Enchantment",
            "Whenever a creature trains, draw a card.",
        )
        return self_rec, watch_rec

    def _mentor_records(self):
        self_rec = _record(
            "KW MT Self Mentor",
            "Creature — Human Soldier",
            "Mentor\nWhen this creature mentors, draw a card.",
            keywords=("Mentor",),
            power="4",
            toughness="4",
        )
        watch_rec = _record(
            "KW MT Mentor Watcher",
            "Enchantment",
            "Whenever a creature mentors another creature, draw a card.",
        )
        return self_rec, watch_rec

    def _fixture_db(self, *records):
        return _FixtureCardDB(self.db, records)

    def test_kw_mt_training_live_normal_doubling_solemnity_departure_countered(self):
        prepared = {}
        self_rec, watch_rec = self._training_records()
        dethrone_rec = _record(
            "KW MT Dethrone Attacker",
            "Creature — Human Rogue",
            "Dethrone",
            keywords=("Dethrone",),
            power="2",
            toughness="2",
        )
        db = self._fixture_db(self_rec, watch_rec, dethrone_rec)
        cases = (
            ("normal", None, CombatKeywordTriggerKind.TRAINING, 1, 2),
            ("doubling_season", "Doubling Season", CombatKeywordTriggerKind.TRAINING, 2, 2),
            ("solemnity", "Solemnity", CombatKeywordTriggerKind.TRAINING, 0, 0),
            ("departed", "gone", CombatKeywordTriggerKind.TRAINING, 0, 0),
            ("countered", "countered", CombatKeywordTriggerKind.TRAINING, 0, 0),
            ("dethrone", "Dethrone", CombatKeywordTriggerKind.DETHRONE, 1, 0),
        )
        for idx, (label, effect, kind, expected_counters, expected_draws) in enumerate(cases):
            with self.subTest(case=label):
                session = _combat_session(
                    db, self.mishra, self.zimone, 702149700 + idx, prepared=prepared
                )
                engine = session.engine
                if effect == "Dethrone":
                    engine.state.players["B"].life = 60
                elif effect and effect not in {"gone", "countered"}:
                    _seed_db_permanent(engine, db, effect, ref=f"kw-mt-tr-eff-{idx}")
                _seed_registered_permanent(
                    engine,
                    db,
                    watch_rec,
                    ref=f"kw-mt-tr-watch-{idx}",
                    seat="A",
                    registry=self.aug_registry,
                )
                source = _seed_combat_creature(
                    engine,
                    db,
                    dethrone_rec if kind is CombatKeywordTriggerKind.DETHRONE else self_rec,
                    seat="A",
                    power=2,
                    kinds=(kind,),
                    registry=self.aug_registry,
                )
                other = _seed_plain_attacker(engine, "Big Partner", power=4)
                hand_before = len(engine.state.players["A"].zones["hand"])

                engine._issue_attackers()
                self.assertTrue(
                    session.act(
                        "pilot:A",
                        {"a": "attack", "atk": {source.ref: "B", other.ref: "B"}},
                    ).ok
                )
                self.assertEqual(1, len(session.state.stack))
                item = session.state.stack[-1]
                if effect == "gone":
                    engine.move_card(source.object_id, "graveyard")
                if effect == "countered":
                    counter_stack_item(engine, item.ref, countered_by="B")
                else:
                    _resolve_stack(session)

                self.assertNotIn(TRAINING_PLACED_COUNTERS_FIELD, item.context)
                hand_after = len(engine.state.players["A"].zones["hand"])
                self.assertEqual(expected_draws, hand_after - hand_before)
                if effect != "gone":
                    self.assertEqual(
                        expected_counters,
                        engine.state.cards[source.object_id].counters.get("+1/+1", 0),
                    )

    def test_kw_mt_training_live_copy_control_change_privacy_and_replay(self):
        prepared = {}
        self_rec, _ = self._training_records()
        db = self._fixture_db(self_rec)
        session = _combat_session(
            db, self.mishra, self.zimone, 702149750, prepared=prepared
        )
        engine = session.engine
        active = _seed_combat_creature(
            engine,
            db,
            self_rec,
            seat="A",
            power=2,
            kinds=(CombatKeywordTriggerKind.TRAINING,),
            registry=self.aug_registry,
        )
        bystander_copy = _seed_combat_creature(
            engine,
            db,
            self_rec,
            seat="A",
            power=2,
            kinds=(CombatKeywordTriggerKind.TRAINING,),
            registry=self.aug_registry,
        )
        other = _seed_plain_attacker(engine, "Big Partner", power=4)
        hand_a_before = len(engine.state.players["A"].zones["hand"])
        hand_b_before = len(engine.state.players["B"].zones["hand"])

        engine._issue_attackers()
        # Only `active` and `other` attack; `bystander_copy` stays back.
        self.assertTrue(
            session.act(
                "pilot:A",
                {"a": "attack", "atk": {active.ref: "B", other.ref: "B"}},
            ).ok
        )
        self.assertEqual(1, len(session.state.stack))
        # B gains control of `active` before Training resolves (CR 603.3a keeps trigger on A).
        engine.change_control(active.object_id, "B", reason="kw-mt control change test")
        _resolve_stack(session)

        # A drew 0 (bystander copy did NOT trigger, and B controls `active` now).
        self.assertEqual(hand_a_before, len(engine.state.players["A"].zones["hand"]))
        # B drew 1 card from `active`'s self listener under B's control.
        self.assertEqual(hand_b_before + 1, len(engine.state.players["B"].zones["hand"]))
        self.assertEqual(1, engine.state.cards[active.object_id].counters.get("+1/+1", 0))
        self.assertEqual(0, engine.state.cards[bystander_copy.object_id].counters.get("+1/+1", 0))

        # Hidden-info / privacy check: B's drawn card is hidden from A, C, and D.
        b_drawn_id = engine.state.players["B"].zones["hand"][-1]
        b_drawn_ref = engine.state.cards[b_drawn_id].ref
        b_pkt = session.packet("pilot:B", full=True)
        b_hand_refs = {entry["id"] for entry in b_pkt["state"]["players"]["B"]["hand"]}
        self.assertIn(b_drawn_ref, b_hand_refs)
        for opp in ("A", "C", "D"):
            opp_pkt = session.packet(f"pilot:{opp}", full=True)
            opp_view_of_b = opp_pkt["state"]["players"]["B"]
            self.assertNotIn(
                "hand",
                opp_view_of_b,
                f"Opponent {opp} must not receive B's private hand",
            )
            self.assertNotIn(
                b_drawn_ref,
                json.dumps(opp_view_of_b.get("known_hand", [])),
                f"Opponent {opp} must not see B's private drawn card",
            )

        # Exact JSON checkpoint roundtrip & command-replay check (clean command stream).
        env = checkpoint_envelope(session.state)
        self.assertEqual(env, json.loads(json.dumps(env)))
        rep_session = _combat_session(
            db, self.mishra, self.zimone, 702149751, prepared=prepared
        )
        rep_engine = rep_session.engine
        r_active = _seed_combat_creature(
            rep_engine, db, self_rec, seat="A", power=2,
            kinds=(CombatKeywordTriggerKind.TRAINING,), registry=self.aug_registry,
        )
        _seed_combat_creature(
            rep_engine, db, self_rec, seat="A", power=2,
            kinds=(CombatKeywordTriggerKind.TRAINING,), registry=self.aug_registry,
        )
        r_other = _seed_plain_attacker(rep_engine, "Big Partner", power=4)
        rep_engine._issue_attackers()
        rep_session.initial_checkpoint = checkpoint_envelope(rep_session.state)
        self.assertTrue(
            rep_session.act(
                "pilot:A",
                {"a": "attack", "atk": {r_active.ref: "B", r_other.ref: "B"}},
            ).ok
        )
        _resolve_stack(rep_session)
        expected_hash = authoritative_state_hash(rep_session.state)
        with tempfile.TemporaryDirectory() as tmp:
            rec_dir = Path(tmp) / "kw-mt-training-replay"
            rep_session.save(rec_dir)
            replay = replay_record(rec_dir, db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_kw_mt_mentor_live_normal_solemnity_departure_fizzle_countered(self):
        prepared = {}
        self_rec, watch_rec = self._mentor_records()
        db = self._fixture_db(self_rec, watch_rec)
        cases = (
            ("normal", None, 1, 2),
            ("solemnity_still_triggers", "Solemnity", 0, 2),
            ("source_departed_watcher_only", "source_gone", 1, 1),
            ("target_departed_fizzles", "target_gone", 0, 0),
            ("countered", "countered", 0, 0),
        )
        for idx, (label, effect, expected_counters, expected_draws) in enumerate(cases):
            with self.subTest(case=label):
                session = _combat_session(
                    db, self.mishra, self.zimone, 702134700 + idx, prepared=prepared
                )
                engine = session.engine
                if effect and effect not in {"source_gone", "target_gone", "countered"}:
                    _seed_db_permanent(engine, db, effect, ref=f"kw-mt-mn-eff-{idx}")
                _seed_registered_permanent(
                    engine,
                    db,
                    watch_rec,
                    ref=f"kw-mt-mn-watch-{idx}",
                    seat="A",
                    registry=self.aug_registry,
                )
                mentor = _seed_combat_creature(
                    engine,
                    db,
                    self_rec,
                    seat="A",
                    power=4,
                    kinds=(CombatKeywordTriggerKind.MENTOR,),
                    registry=self.aug_registry,
                )
                student = _seed_plain_attacker(engine, "Student", power=2)
                hand_before = len(engine.state.players["A"].zones["hand"])

                engine._issue_attackers()
                self.assertTrue(
                    session.act(
                        "pilot:A",
                        {"a": "attack", "atk": {mentor.ref: "B", student.ref: "B"}},
                    ).ok
                )
                self.assertEqual(1, len(session.state.stack))
                item = session.state.stack[-1]
                decision = session.state.pending_decision
                if decision is not None and decision.kind == "semantic.target":
                    self.assertTrue(
                        session.act(
                            "pilot:A", {"action_id": "choose", "targets": [student.ref]}
                        ).ok
                    )
                if effect == "source_gone":
                    engine.move_card(mentor.object_id, "graveyard")
                elif effect == "target_gone":
                    engine.move_card(student.object_id, "graveyard")

                if effect == "countered":
                    counter_stack_item(engine, item.ref, countered_by="B")
                else:
                    _resolve_stack(session)

                hand_after = len(engine.state.players["A"].zones["hand"])
                self.assertEqual(expected_draws, hand_after - hand_before)
                if effect != "target_gone":
                    self.assertEqual(
                        expected_counters,
                        engine.state.cards[student.object_id].counters.get("+1/+1", 0),
                    )

    def test_kw_mt_mentor_live_copy_control_change_privacy_and_replay(self):
        prepared = {}
        self_rec, _ = self._mentor_records()
        db = self._fixture_db(self_rec)
        session = _combat_session(
            db, self.mishra, self.zimone, 702134750, prepared=prepared
        )
        engine = session.engine
        active = _seed_combat_creature(
            engine,
            db,
            self_rec,
            seat="A",
            power=4,
            kinds=(CombatKeywordTriggerKind.MENTOR,),
            registry=self.aug_registry,
        )
        bystander_copy = _seed_combat_creature(
            engine,
            db,
            self_rec,
            seat="A",
            power=4,
            kinds=(CombatKeywordTriggerKind.MENTOR,),
            registry=self.aug_registry,
        )
        student = _seed_plain_attacker(engine, "Student", power=2)
        hand_a_before = len(engine.state.players["A"].zones["hand"])
        hand_b_before = len(engine.state.players["B"].zones["hand"])

        engine._issue_attackers()
        self.assertTrue(
            session.act(
                "pilot:A",
                {"a": "attack", "atk": {active.ref: "B", student.ref: "B"}},
            ).ok
        )
        self.assertEqual(1, len(session.state.stack))
        decision = session.state.pending_decision
        if decision is not None and decision.kind == "semantic.target":
            self.assertTrue(
                session.act(
                    "pilot:A", {"action_id": "choose", "targets": [student.ref]}
                ).ok
            )
        # B gains control of `active` before Mentor resolves.
        engine.change_control(active.object_id, "B", reason="kw-mt control change test")
        _resolve_stack(session)

        self.assertEqual(hand_a_before, len(engine.state.players["A"].zones["hand"]))
        self.assertEqual(hand_b_before + 1, len(engine.state.players["B"].zones["hand"]))
        self.assertEqual(1, engine.state.cards[student.object_id].counters.get("+1/+1", 0))
        self.assertEqual(0, engine.state.cards[bystander_copy.object_id].counters.get("+1/+1", 0))

        # Hidden-info / privacy check: B's drawn card is hidden from A, C, and D.
        b_drawn_id = engine.state.players["B"].zones["hand"][-1]
        b_drawn_ref = engine.state.cards[b_drawn_id].ref
        b_pkt = session.packet("pilot:B", full=True)
        b_hand_refs = {entry["id"] for entry in b_pkt["state"]["players"]["B"]["hand"]}
        self.assertIn(b_drawn_ref, b_hand_refs)
        for opp in ("A", "C", "D"):
            opp_pkt = session.packet(f"pilot:{opp}", full=True)
            opp_view_of_b = opp_pkt["state"]["players"]["B"]
            self.assertNotIn(
                "hand",
                opp_view_of_b,
                f"Opponent {opp} must not receive B's private hand",
            )
            self.assertNotIn(
                b_drawn_ref,
                json.dumps(opp_view_of_b.get("known_hand", [])),
                f"Opponent {opp} must not see B's private drawn card",
            )

        # Exact JSON checkpoint roundtrip & command-replay check (clean command stream).
        env = checkpoint_envelope(session.state)
        self.assertEqual(env, json.loads(json.dumps(env)))
        rep_session = _combat_session(
            db, self.mishra, self.zimone, 702134751, prepared=prepared
        )
        rep_engine = rep_session.engine
        r_active = _seed_combat_creature(
            rep_engine, db, self_rec, seat="A", power=4,
            kinds=(CombatKeywordTriggerKind.MENTOR,), registry=self.aug_registry,
        )
        _seed_combat_creature(
            rep_engine, db, self_rec, seat="A", power=4,
            kinds=(CombatKeywordTriggerKind.MENTOR,), registry=self.aug_registry,
        )
        r_student = _seed_plain_attacker(rep_engine, "Student", power=2)
        rep_engine._issue_attackers()
        rep_session.initial_checkpoint = checkpoint_envelope(rep_session.state)
        self.assertTrue(
            rep_session.act(
                "pilot:A",
                {"a": "attack", "atk": {r_active.ref: "B", r_student.ref: "B"}},
            ).ok
        )
        if (
            rep_session.state.pending_decision is not None
            and rep_session.state.pending_decision.kind == "semantic.target"
        ):
            self.assertTrue(
                rep_session.act(
                    "pilot:A", {"action_id": "choose", "targets": [r_student.ref]}
                ).ok
            )
        _resolve_stack(rep_session)
        expected_hash = authoritative_state_hash(rep_session.state)
        with tempfile.TemporaryDirectory() as tmp:
            rec_dir = Path(tmp) / "kw-mt-mentor-replay"
            rep_session.save(rec_dir)
            replay = replay_record(rec_dir, db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])


if __name__ == "__main__":
    unittest.main()
