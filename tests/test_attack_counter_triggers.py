from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import unittest
from unittest.mock import patch

from common import keep_all, load_assets, make_session, pass_current
from common import minimal_card_record
from quorune.ability_fragments import (
    CombatKeywordTriggerKind,
    CombatKeywordTriggerSpec,
    ability_fragment_to_dict,
)
from quorune.attack_counter_triggers import (
    AttackCounterTriggerOccurrence,
    AttackPlayerLifeSnapshot,
    AttackerPowerSnapshot,
    PlayerLifeTotal,
    TrainingQualification,
    derive_attack_counter_trigger_occurrences,
)
from quorune.attack_transition_model import (
    AttackRecipient,
    AttackRecipientKind,
    AttackTransitionAssignment,
    AttackTransitionError,
    AttackTransitionEvent,
    AttackTransitionParticipant,
)
from quorune.card_programs.adapters import compile_card_program
from quorune.carddb import CardRecord
from quorune.compiler.ability_keyword_fragments import (
    AbilityKeywordFragmentLowering,
)
from quorune.model import CardInstance, CombatState
from quorune.oracle_ir import compile_oracle_card
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from card_setup_support import make_battlefield_card_instance
from engine_advance_support import clear_engine_priority


def _keyword_card(
    keyword: str,
    *,
    text: str | None = None,
) -> CardRecord:
    suffix = "105" if keyword.casefold() == "dethrone" else "149"
    return minimal_card_record(
        oracle_id=f"00000000-0000-4000-8000-000000702{suffix}",
        name=f"Generic {keyword} Fixture",
        mana_cost="{2}{G}",
        mana_value=3.0,
        type_line="Creature — Human Soldier",
        oracle_text=text if text is not None else keyword,
        power="2",
        toughness="2",
        colors=("G",),
        color_identity=("G",),
        keywords=(keyword,),
    )


def _spec(kind: CombatKeywordTriggerKind) -> CombatKeywordTriggerSpec:
    return CombatKeywordTriggerSpec(kind=kind, amount=1)


def _participant(
    object_id: str,
    reference: str,
    *,
    power: int,
    kinds: tuple[CombatKeywordTriggerKind, ...] = (),
) -> AttackTransitionParticipant:
    return AttackTransitionParticipant(
        object_id=object_id,
        logical_object_id=f"logical:{object_id}",
        reference=reference,
        controller="A",
        is_creature=True,
        trigger_specs=tuple(_spec(kind) for kind in kinds),
        power=power,
    )


def _attack_event(
    participants: tuple[AttackTransitionParticipant, ...],
    recipients: tuple[AttackRecipient, ...],
) -> AttackTransitionEvent:
    return AttackTransitionEvent.create(
        turn_sequence=3,
        priority_epoch=7,
        active_player="A",
        participants=participants,
        assignments=tuple(
            AttackTransitionAssignment(
                attacker_object_id=source.object_id,
                recipient=recipient,
            )
            for source, recipient in zip(participants, recipients, strict=True)
        ),
    )


def _player_recipient(player: str) -> AttackRecipient:
    return AttackRecipient(AttackRecipientKind.PLAYER, player, player)


def _life_snapshot() -> AttackPlayerLifeSnapshot:
    return AttackPlayerLifeSnapshot(
        (
            PlayerLifeTotal("D", 20),
            PlayerLifeTotal("B", 40),
            PlayerLifeTotal("A", 50),
            PlayerLifeTotal("C", 50),
        )
    )


class AttackCounterTriggerModelAndCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_attack_counter_snapshots_are_canonical_strict_and_reconstructable(
        self,
    ):
        first = _life_snapshot()
        second = AttackPlayerLifeSnapshot(tuple(reversed(first.totals)))
        self.assertEqual(first, second)
        self.assertEqual(first, AttackPlayerLifeSnapshot.from_dict(first.to_dict()))

        source = _participant(
            "training-source",
            "A01",
            power=2,
            kinds=(CombatKeywordTriggerKind.TRAINING,),
        )
        greater = _participant("greater", "A02", power=3)
        qualification = TrainingQualification(
            source=source.identity,
            attacker_powers=(
                AttackerPowerSnapshot(greater.identity, 3),
                AttackerPowerSnapshot(source.identity, 2),
            ),
        )
        reconstructed = TrainingQualification.from_dict(
            qualification.to_dict()
        )
        self.assertEqual(qualification, reconstructed)
        self.assertEqual(
            ["A01", "A02"],
            [value.attacker.reference for value in qualification.attacker_powers],
        )
        occurrence = AttackCounterTriggerOccurrence.create(
            transition_id="attack-transition:fixture",
            kind=CombatKeywordTriggerKind.TRAINING,
            controller="A",
            source=source.identity,
            qualification=qualification,
            instance_index=0,
        )
        self.assertEqual(
            occurrence,
            AttackCounterTriggerOccurrence.from_dict(occurrence.to_dict()),
        )

        malformed = deepcopy(first.to_dict())
        malformed["totals"][0]["life"] = True
        with self.assertRaises(AttackTransitionError):
            AttackPlayerLifeSnapshot.from_dict(malformed)
        malformed = deepcopy(qualification.to_dict())
        malformed["attacker_powers"][1]["attacker"] = "A02"
        with self.assertRaises(AttackTransitionError):
            TrainingQualification.from_dict(malformed)
        malformed = deepcopy(qualification.to_dict())
        malformed["unknown"] = 1
        with self.assertRaises(AttackTransitionError):
            TrainingQualification.from_dict(malformed)
        malformed = deepcopy(occurrence.to_dict())
        malformed["source"] = "A01"
        with self.assertRaises(AttackTransitionError):
            AttackCounterTriggerOccurrence.from_dict(malformed)

    def test_dethrone_qualifies_only_direct_attacks_against_a_most_life_player(
        self,
    ):
        source = _participant(
            "dethrone-source",
            "A01",
            power=2,
            kinds=(CombatKeywordTriggerKind.DETHRONE,) * 2,
        )
        qualifying = _attack_event((source,), (_player_recipient("C"),))
        occurrences = derive_attack_counter_trigger_occurrences(
            qualifying,
            _life_snapshot(),
        )
        self.assertEqual(2, len(occurrences))
        self.assertEqual([0, 1], [value.instance_index for value in occurrences])
        self.assertEqual(2, len({value.occurrence_id for value in occurrences}))
        self.assertEqual(
            occurrences,
            tuple(
                AttackCounterTriggerOccurrence.from_dict(value.to_dict())
                for value in occurrences
            ),
        )

        lower_life = _attack_event((source,), (_player_recipient("B"),))
        self.assertEqual(
            (),
            derive_attack_counter_trigger_occurrences(
                lower_life,
                _life_snapshot(),
            ),
        )
        planeswalker = _attack_event(
            (source,),
            (
                AttackRecipient(
                    AttackRecipientKind.PLANESWALKER,
                    "Cpw",
                    "C",
                    "logical:Cpw",
                ),
            ),
        )
        self.assertEqual(
            (),
            derive_attack_counter_trigger_occurrences(
                planeswalker,
                _life_snapshot(),
            ),
        )

        tampered = deepcopy(occurrences[0].to_dict())
        tampered["qualification"]["attacked_player"] = "B"
        with self.assertRaises(AttackTransitionError):
            AttackCounterTriggerOccurrence.from_dict(tampered)

    def test_training_requires_another_strictly_greater_attacker_and_preserves_instances(
        self,
    ):
        source = _participant(
            "training-source",
            "A01",
            power=2,
            kinds=(CombatKeywordTriggerKind.TRAINING,) * 2,
        )
        greater = _participant("greater", "A02", power=3)
        event = _attack_event(
            (source, greater),
            (_player_recipient("B"), _player_recipient("B")),
        )
        occurrences = derive_attack_counter_trigger_occurrences(
            event,
            _life_snapshot(),
        )
        self.assertEqual(2, len(occurrences))
        self.assertEqual([0, 1], [value.instance_index for value in occurrences])
        self.assertEqual(2, len({value.occurrence_id for value in occurrences}))

        equal = _participant("equal", "A02", power=2)
        equal_event = _attack_event(
            (source, equal),
            (_player_recipient("B"), _player_recipient("B")),
        )
        self.assertEqual(
            (),
            derive_attack_counter_trigger_occurrences(
                equal_event,
                _life_snapshot(),
            ),
        )
        alone = _attack_event((source,), (_player_recipient("B"),))
        self.assertEqual(
            (),
            derive_attack_counter_trigger_occurrences(alone, _life_snapshot()),
        )

    def test_dethrone_and_training_compile_with_exact_spans_and_capability_closure(
        self,
    ):
        for keyword, capability in (
            ("Dethrone", "counter.producer.dethrone"),
            ("Training", "counter.producer.training"),
        ):
            with self.subTest(keyword=keyword):
                text = f"{keyword}, {keyword.casefold()}"
                record = replace(_keyword_card(keyword), oracle_text=text)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status)
                self.assertEqual(1, len(ir.faces[0].nodes))
                self.assertEqual(
                    text.casefold(),
                    text[
                        ir.faces[0].nodes[0].span.start :
                        ir.faces[0].nodes[0].span.end
                    ].casefold(),
                )
                self.assertEqual(
                    [keyword.casefold(), keyword.casefold()],
                    [
                        handler["fragment"]["value"]["kind"]
                        for handler in ir.faces[0].nodes[0].handlers
                    ],
                )
                program = compile_card_program(
                    self.db,
                    _keyword_card(keyword),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                    trust_level="trusted",
                )
                self.assertEqual((capability,), program.capability_dependencies)
                self.assertEqual(
                    "capability_closed",
                    program.trust_closure["trust_basis"],
                )
                self.assertTrue(program.trust_closure["trusted"])

    def test_unsupported_attack_counter_wording_and_blocked_dependencies_fail_closed(
        self,
    ):
        equivalent = _keyword_card(
            "Dethrone",
            text=(
                "Whenever this creature attacks the player with the most "
                "life or tied for most life, put a +1/+1 counter on it."
            ),
        )
        ir = compile_oracle_card(
            equivalent,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)

        # CR 702.149b: trigger.event.creature.trains is promoted to trusted in
        # the shipped registry; verify it compiles exact when trusted and fails
        # closed when blocked.
        listener = _keyword_card(
            "Training",
            text="Training\nWhenever this creature trains, draw a card.",
        )
        exact_listener = compile_oracle_card(
            listener,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", exact_listener.status, exact_listener.material_residuals)
        listener_doc = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        listener_dep = next(
            row
            for row in listener_doc["capabilities"]
            if row["id"] == "trigger.event.creature.trains"
        )
        listener_dep["status"] = "blocked"
        listener_dep["blockers"] = ["test mutation"]
        blocked_listener = compile_oracle_card(
            listener,
            capability_registry=CapabilityRegistry(listener_doc),
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", blocked_listener.status)
        self.assertTrue(blocked_listener.material_residuals)

        value = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        dependency = next(
            row
            for row in value["capabilities"]
            if row["id"] == "counter.producer.fixed_effect"
        )
        dependency["status"] = "blocked"
        dependency["blockers"] = ["test mutation"]
        registry = CapabilityRegistry(value)
        for keyword, dependency_id in (
            ("Dethrone", "counter.producer.fixed_effect"),
            ("Training", "counter.producer.fixed_effect"),
        ):
            ir = compile_oracle_card(
                _keyword_card(keyword),
                capability_registry=registry,
                capability_profile="commander_review",
            )
            self.assertNotEqual("exact", ir.status)
            self.assertTrue(
                any(
                    dependency_id in blocker
                    for residual in ir.material_residuals
                    for blocker in residual.blockers
                )
            )

    def test_attack_counter_compiler_mutant_is_killed(self):
        with patch(
            "quorune.compiler.ability_keyword_fragments._lower_combat_keyword_fragments",
            return_value=AbilityKeywordFragmentLowering(),
        ):
            for keyword, handler_id in (
                ("Dethrone", "ability.trigger.dethrone.v1"),
                ("Training", "ability.trigger.training.v1"),
            ):
                ir = compile_oracle_card(
                    _keyword_card(keyword),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertFalse(
                    any(
                        handler.get("handler_id") == handler_id
                        for node in ir.faces[0].nodes
                        for handler in node.handlers
                    )
                )


class AttackCounterTriggerRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def session(self, seed: int, *, players: int = 4, prepared=None):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            prepared_rules_by_players=prepared,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        clear_engine_priority(engine, clear_passes=True)
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def permanent(
        engine,
        name: str,
        *,
        power: int,
        kinds: tuple[CombatKeywordTriggerKind, ...] = (),
        card_object: bool = False,
    ):
        fragments = [
            ability_fragment_to_dict(_spec(kind)) for kind in kinds
        ]
        ref = engine.create_token(
            "A",
            name=name,
            characteristics={
                "type_line": "Creature — Test",
                "power": str(power),
                "toughness": "4",
                "ability_fragments": fragments,
            },
            temporary_keywords=("Haste",),
        )[0]
        card = engine._resolve_object("A", ref, zones={"battlefield"})
        if card_object:
            card.is_token = False
            card.object_kind = "card"
        return card

    def database_permanent(
        self,
        engine,
        name: str,
        *,
        ref: str,
        seat: str = "A",
    ) -> CardInstance:
        record = self.db.lookup(name)
        from common import register_current_fixture_programs
        register_current_fixture_programs(self.db, engine.semantics, (record,),
                                          profile=engine.state.config.review_profile)
        card = make_battlefield_card_instance(
            engine, record, seat, ref, card_cls=CardInstance
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones["battlefield"].append(card.object_id)
        return card

    @staticmethod
    def declare(session, attacks: dict[str, str]):
        session.engine._issue_attackers()
        return session.act("pilot:A", {"a": "attack", "atk": attacks})

    @staticmethod
    def order_current_triggers(session) -> None:
        decision = session.state.pending_decision
        if decision is None or decision.kind != "trigger.order":
            return
        refs = [
            row["id"]
            for row in decision.payload_by_actor["A"]["triggers"]
        ]
        result = session.act(
            "pilot:A",
            {"a": "order", "triggers": refs},
        )
        if not result.ok:
            raise AssertionError(result.summary)

    @staticmethod
    def resolve_stack(session) -> None:
        while session.state.stack:
            for _seat in tuple(session.engine.active_seats):
                if not session.state.stack:
                    break
                pass_current(session)

    def _damage_source(self, seed, *, players=4):
        game = self.session(seed, players=players)
        card = self.database_permanent(game.engine, "Hercules, Olympian Hero", ref="hero")
        card.acquired_control_turn_count = -1
        return game, card

    @staticmethod
    def _hits(game, card, *amounts, combat=False):
        from quorune.damage import damage_proposal, resolve_damage_batch

        engine = game.engine
        hits = []
        for index, amount in enumerate(amounts):
            dealer = engine.create_token(
                "B", name=f"Dealer {index}",
                characteristics={"type_line": "Creature — Beast", "power": "2", "toughness": "2"},
            )[0]
            hits.append(damage_proposal(
                engine, proposal_id=f"hit-{dealer}", actor="B", source_ref=dealer,
                target=card.ref, amount=amount, combat=combat, reason="Damage receipt",
            ))
        result = resolve_damage_batch(engine, hits)
        # Grant priority after SBAs and trigger placement before a pilot may pass.
        engine._grant_priority(engine.state.active_player)
        return result

    @staticmethod
    def _indestructible(game, card):
        keywords = game.engine._effective_card_data(card).get("keywords", ())
        return "indestructible" in {value.casefold() for value in keywords}

    def test_firstdamage_original_binding(self):
        record = self.db.lookup("Hercules, Olympian Hero", fuzzy=False)
        self.assertEqual("ee3dfdb2-07ef-4ce2-9806-0a5b7f19aa67", record.oracle_id)
        self.assertEqual(("{3}{W}{W}", "Legendary Creature — Demigod Warrior Hero", "3", "3"),
                         (record.mana_cost, record.type_line, record.power, record.toughness))
        self.assertFalse(self.db.rulings(record))
        lines = [
            "Whenever Hercules attacks, put a +1/+1 counter on him. He gains indestructible until end of turn.",
            "Whenever Hercules is dealt damage for the first time each turn, put that many +1/+1 counters on him. "
            "(He must survive the damage to get the counters.)",
        ]
        self.assertEqual(lines, record.oracle_text.splitlines())
        registry = load_default_capability_registry()
        options = dict(capability_registry=registry, capability_profile="commander_review")
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(lines, [record.oracle_text[n.span.start:n.span.end] for n in ir.faces[0].nodes])
        program = compile_card_program(self.db, record, trust_level="trusted", **options)
        self.assertTrue(program.trust_closure["trusted"], program.trust_closure)
        attack, damage = program.abilities
        self.assertEqual(("creature.attacks", "damage.received"), (attack.event, damage.event))
        self.assertEqual(["place_counters", "grant_keyword_until_end_of_turn"], [e["op"] for e in attack.effects])
        self.assertEqual("Indestructible", attack.effects[1]["keyword"])
        self.assertEqual("committed_event_amount", damage.effects[0]["amount"]["origin"])
        for ability in (attack, damage):
            self.assertIsNone(ability.target_schema)
            self.assertTrue(all(effect["card"] == "$source.zone_object" for effect in ability.effects))

    def test_firstdamage_negative_boundary(self):
        record = self.db.lookup("Hercules, Olympian Hero", fuzzy=False)
        registry = load_default_capability_registry()
        for before, after in (("Hercules attacks", "a Bear attacks alone"),
                              ("first time", "third time"), ("on him. (", "on target Dragon. ("),
                              ("end of turn.", "your next end step.")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
                self.assertTrue(compile_oracle_card(changed, capability_registry=registry).material_residuals)

    def test_firstdamage_dependency_withdrawal(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        registry = load_default_capability_registry()
        record = self.db.lookup("Hercules, Olympian Hero", fuzzy=False)
        program = compile_card_program(self.db, record, trust_level="trusted",
                                       capability_registry=registry, capability_profile="commander_review")
        for owner in ("condition.history.fixed_public_query", "trigger.event.normalized_received_damage",
                      "quantity_expression.scalar_effect_amount"):
            with self.subTest(owner=owner):
                damage = program.abilities[1]
                self.assertIn(owner, damage.capability_dependencies)
                deps = tuple(dep for dep in damage.capability_dependencies if dep != owner)
                changed = replace(damage, capability_dependencies=deps,
                                  capability_closure=registry.closure(deps, profile="commander_review").to_dict())
                binding = bind_semantic_program_runtime(changed, capability_registry=registry, profile="commander_review")
                self.assertFalse(binding["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + owner, binding["blockers"])

    def test_firstdamage_verified_owner_withdrawals(self):
        from capability_evidence_support import build_verified_capability_registry
        from common import ROOT
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        record = self.db.lookup("Hercules, Olympian Hero", fuzzy=False)
        original = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        profile = "commander_review"
        before = compile_oracle_card(record, capability_registry=load_default_capability_registry(),
                                     capability_profile=profile)
        self.assertEqual("exact", before.status, before.material_residuals)
        # Independent expected event slots. The receipt and declaration are separate abilities.
        for owner, blocked in (
            ("trigger.event.normalized_self_attack", (True, False)),
            ("resolution.effect_sequence.fixed_source", (True, False)),
            ("permanent.indestructible.ordinary", (True, False)),
            ("trigger.event.normalized_received_damage", (False, True)),
            ("condition.history.fixed_public_query", (False, True)),
            ("quantity_expression.scalar_effect_amount", (False, True)),
            ("counter.producer.fixed_effect", (True, True)),
            ("trigger.attack_counter_indestructible_and_first_damage_counters", (False, False)),
        ):
            with self.subTest(owner=owner):
                raw = deepcopy(original)
                row = next(entry for entry in raw["capabilities"] if entry["id"] == owner)
                row.update(status="blocked", blockers=["Withdraw this owner in isolation"])
                registry = build_verified_capability_registry(
                    raw, declaration_source=declarations, discovered_test_ids=known,
                )
                after = compile_oracle_card(record, capability_registry=registry, capability_profile=profile)
                self.assertEqual(blocked, tuple(not node.exact for node in after.faces[0].nodes))
                blockers = {b for residual in after.material_residuals for b in residual.blockers}
                self.assertFalse(any("evidence_index:unverified" in reason for reason in blockers))
                if any(blocked):
                    self.assertIn(f"capability:status:{owner}:blocked", blockers)
                else:
                    self.assertEqual("exact", after.status, after.material_residuals)

    def test_firstdamage_missing_journal_rolls_back_and_restores_first_hit(self):
        from quorune.damage import damage_proposal, resolve_damage_batch

        game, card = self._damage_source(832155)
        hit = damage_proposal(game.engine, proposal_id="history", actor="A", source_ref=card.ref,
                              target=card.ref, amount=2, combat=False, reason="First receipt needs history")
        journal = game.state.turn_history
        game.state.turn_history = None
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(ValueError, "First damage requires"):
            resolve_damage_batch(game.engine, [hit])
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(game.state.pending_trigger_batches)
        game.state.turn_history = journal
        resolve_damage_batch(game.engine, [hit])
        game.engine._stabilize()
        trigger, = game.state.stack
        self.assertEqual(2, trigger.context["amount"])

    def test_firstdamage_crossed_damage_receipt_and_substituted_amount_are_rejected(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        registry = load_default_capability_registry()
        record = self.db.lookup("Hercules, Olympian Hero", fuzzy=False)
        program = compile_card_program(self.db, record, trust_level="trusted",
                                       capability_registry=registry, capability_profile="commander_review")
        attack, damage = program.abilities
        for label, changed in (
            ("dealer", replace(damage, event="damage.dealt")),
            ("recipient", replace(damage, event_condition=attack.event_condition)),
            ("fixed quantity", replace(damage, effects=({**damage.effects[0], "amount": 1},))),
            ("new incarnation", replace(damage, effects=({**damage.effects[0], "card": "$source"},))),
        ):
            with self.subTest(label=label):
                binding = bind_semantic_program_runtime(changed, capability_registry=registry, profile="commander_review")
                self.assertFalse(binding["strict"], binding)

    def test_firstdamage_attack_runtime_requires_both_results_and_their_owners(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        registry = load_default_capability_registry()
        record = self.db.lookup("Hercules, Olympian Hero", fuzzy=False)
        card = compile_card_program(self.db, record, trust_level="trusted",
                                    capability_registry=registry, capability_profile="commander_review")
        attack, damage = card.abilities
        options = dict(capability_registry=registry, profile="commander_review")
        baseline = bind_semantic_program_runtime(attack, **options)
        self.assertTrue(baseline["strict"], baseline["blockers"])
        for owner in ("resolution.effect_sequence.fixed_source", "trigger.event.normalized_self_attack",
                      "counter.producer.fixed_event_trigger", "trigger.placement.apnap",
                      "continuous.resolution.fixed_characteristics_until_end_of_turn",
                      "permanent.indestructible.ordinary"):
            with self.subTest(owner=owner):
                self.assertIn(owner, attack.capability_dependencies)
                deps = tuple(dep for dep in attack.capability_dependencies if dep != owner)
                closure = registry.closure(deps, profile="commander_review")
                self.assertTrue(closure.trusted, closure.blockers)
                stripped = replace(attack, capability_dependencies=deps, capability_closure=closure.to_dict(),
                                   provenance={**attack.provenance, "capability_closure_fingerprint": closure.fingerprint})
                binding = bind_semantic_program_runtime(stripped, **options)
                self.assertFalse(binding["strict"], binding)
                self.assertIn("capability:undeclared_runtime_dependency:" + owner, binding["blockers"])
                self.assertNotIn("capability:closure_binding_mismatch", binding["blockers"])
                self.assertNotIn("capability:closure_untrusted", binding["blockers"])

        counter, grant = attack.effects
        for label, changes in (
            ("recipient", {"event_condition": damage.event_condition}),
            ("order", {"effects": (grant, counter)}),
            ("amount", {"effects": ({**counter, "amount": True}, grant)}),
            ("duration", {"effects": (counter, {**grant, "duration": "until_end_of_next_turn"})}),
        ):
            with self.subTest(label=label):
                if label == "duration":
                    # The unsupported operation fails before binding. A conflicting
                    # duration on the real operation must also fail at runtime.
                    with self.assertRaisesRegex(ValueError, "^Unsupported semantic effect operation 'grant_keyword'$"):
                        replace(attack, effects=(counter, {**grant, "op": "grant_keyword"}))
                changed = replace(attack, **changes)
                binding = bind_semantic_program_runtime(changed, **options)
                self.assertFalse(binding["strict"], binding)
                self.assertIn(
                    "runtime_resolution_characteristics:invalid:"
                    "A source attack grant requires its original counter, keyword and declaration",
                    binding["blockers"],
                )
                self.assertNotIn("capability:closure_binding_mismatch", binding["blockers"])
                self.assertNotIn("capability:closure_untrusted", binding["blockers"])
        self.assertEqual(baseline, bind_semantic_program_runtime(attack, **options))

    def test_firstdamage_declared_attack(self):
        for index, (modifier, count) in enumerate(((None, 1), ("Solemnity", 0), ("Doubling Season", 2))):
            with self.subTest(modifier=modifier):
                game, card = self._damage_source(832100 + index)
                if modifier:
                    self.database_permanent(game.engine, modifier, ref="modifier")
                scenario.accepted_action(self, self.declare, game, {card.ref: "B"})
                self.assertEqual(1, len(game.state.stack))
                self.assertFalse(self._indestructible(game, card))
                self.resolve_stack(game)
                self.assertEqual(count, card.counters.get("+1/+1", 0))
                self.assertTrue(self._indestructible(game, card))
                clear_engine_priority(game.engine, clear_passes=True)
                game.engine._finish_cleanup()
                self.assertFalse(self._indestructible(game, card))
                self.assertEqual(count, card.counters.get("+1/+1", 0))

    def test_firstdamage_enters_attacking(self):
        game = self.session(832110)
        model = self.database_permanent(game.engine, "Hercules, Olympian Hero", ref="model", seat="B")
        other = self.permanent(game.engine, "Declared attacker", power=2)
        scenario.accepted_action(self, self.declare, game, {other.ref: "B"})
        ref, = game.engine.create_token("A", name="Attacking copy", copy_of=model.ref, tapped=True,
                                       attacking="C", reason="Enter attacking after declaration")
        copy = game.engine._resolve_object("A", ref, zones={"battlefield"})
        self.assertIn(copy.object_id, game.state.combat.attackers)
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertFalse(copy.counters)
        self.assertFalse(self._indestructible(game, copy))

    def test_firstdamage_counter_or_cancel(self):
        game, card = self._damage_source(832111, players=2)
        scenario.accepted_action(self, self.declare, game, {card.ref: "B"})
        game.engine._counter_stack_item(game.state.stack[-1].ref)
        self.assertFalse(game.state.stack)
        self.assertFalse(card.counters)
        self.assertFalse(self._indestructible(game, card))

    def test_firstdamage_privacy_rollback_replay(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game, card = self._damage_source(832112)
        game.engine._issue_attackers()
        command = {"a": "attack", "atk": {card.ref: "B"}}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"a": "attack", "atk": {"forged": "B"}})
        game.initial_checkpoint = checkpoint_envelope(game.state)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        for seat in game.engine.active_seats:
            packet = game.packet(f"pilot:{seat}", full=True)
            self.assertNotIn(card.object_id, str(packet))
            self.assertNotIn(card.logical_object_id, str(packet))
        self.resolve_stack(game)
        self.assertEqual(1, game.state.cards[card.object_id].counters["+1/+1"])
        replay = assert_saved_fixture_replay(self, game, "attack-keyword")
        self.assertEqual(authoritative_state_hash(game.state), replay["final_state_hash"])

    def test_firstdamage_first_damage(self):
        from engine_card_fixture_support import drain_stack_until_choice

        game, card = self._damage_source(832113)
        card.counters["shield"] = 1
        result = self._hits(game, card, 5)
        self.assertEqual(0, result.events[0].dealt_amount)
        self.assertFalse(game.state.stack)
        self._hits(game, card, 1, 1)
        trigger, = game.state.stack
        self.assertEqual(2, trigger.context["amount"])
        copy = game.engine._copy_stack_item(controller="B", target=trigger, targets=[], target_groups={},
                                            reason="Independent copy of damage reward")
        self.assertNotEqual(copy.ref, trigger.ref)
        self.assertEqual(2, copy.context["amount"])
        drain_stack_until_choice(game)
        self.assertEqual(4, card.counters["+1/+1"])
        self.assertFalse(self._indestructible(game, card))

    def test_firstdamage_later_damage(self):
        from engine_card_fixture_support import drain_stack_until_choice

        for index, countered in enumerate((False, True)):
            with self.subTest(countered=countered):
                game, card = self._damage_source(832120 + index)
                self._hits(game, card, 1)
                trigger, = game.state.stack
                if countered:
                    game.engine._counter_stack_item(trigger.ref)
                self._hits(game, card, 1, combat=True)
                self.assertEqual([] if countered else [trigger.ref], [item.ref for item in game.state.stack])
                drain_stack_until_choice(game)
                self.assertEqual(0 if countered else 1, card.counters.get("+1/+1", 0))

    def test_firstdamage_lethal_or_blinked(self):
        from engine_card_fixture_support import drain_stack_until_choice

        for index, mode in enumerate(("lethal", "blink", "change_control", "indestructible")):
            with self.subTest(mode=mode):
                game, card = self._damage_source(832130 + index)
                engine = game.engine
                if mode == "indestructible":
                    scenario.accepted_action(self, self.declare, game, {card.ref: "B"})
                    self.resolve_stack(game)
                    clear_engine_priority(engine, clear_passes=True)
                self._hits(game, card, 6 if mode in {"lethal", "indestructible"} else 1)
                original, = game.state.stack
                self.assertEqual("A", original.controller)
                if mode == "blink":
                    old = card.logical_object_id
                    engine.move_card(card.object_id, "exile")
                    engine.move_card(card.object_id, "battlefield", controller="A")
                    self.assertNotEqual(old, card.logical_object_id)
                    self._hits(game, card, 2)
                    self.assertEqual(2, len(game.state.stack))
                if mode == "change_control":
                    engine.change_control(card.object_id, "C", reason="Transfer before resolution")
                    self._hits(game, card, 1)
                    self.assertEqual(1, len(game.state.stack))
                self.assertEqual("graveyard" if mode == "lethal" else "battlefield", card.zone)
                drain_stack_until_choice(game)
                self.assertEqual({"lethal": 0, "blink": 2, "change_control": 1, "indestructible": 7}[mode],
                                 card.counters.get("+1/+1", 0))

    def test_firstdamage_extra_turn(self):
        from engine_card_fixture_support import drain_stack_until_choice

        game, card = self._damage_source(832138)
        engine = game.engine
        self._hits(game, card, 1)
        drain_stack_until_choice(game)
        self.assertEqual(1, card.counters["+1/+1"])
        clear_engine_priority(engine, clear_passes=True)
        engine.schedule_extra_turn("A")
        with patch.object(engine.turn_steps, "enter_step"):
            engine._finish_cleanup()
        self.assertTrue(game.state.current_turn.extra)
        self.assertEqual("A", game.state.active_player)
        self._hits(game, card, 2)
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual(2, game.state.stack[0].context["amount"])

    def test_firstdamage_owner_mutant_killed(self):
        def countered_once():
            game, card = self._damage_source(832139)
            self._hits(game, card, 1)
            trigger, = game.state.stack
            game.engine._counter_stack_item(trigger.ref)
            self._hits(game, card, 1)
            return len(game.state.stack)

        self.assertEqual(0, countered_once())
        with patch("quorune.damage_received_events._previously_damaged_permanents", return_value=frozenset()):
            self.assertEqual(1, countered_once())

    def test_firstdamage_fault_and_resume(self):
        game, card = self._damage_source(832140)
        engine = game.engine
        from quorune.damage import damage_proposal, resolve_damage_batch

        hit = damage_proposal(engine, proposal_id="rollback", actor="A", source_ref=card.ref,
                              target=card.ref, amount=1, combat=False, reason="Damage transaction")
        before = authoritative_state_hash(game.state)
        with patch("quorune.damage.enqueue_trigger_batch", side_effect=RuntimeError("fault")):
            with self.assertRaisesRegex(RuntimeError, "fault"):
                resolve_damage_batch(engine, [hit])
        self.assertEqual(before, authoritative_state_hash(game.state))
        resolve_damage_batch(engine, [hit])
        engine._stabilize()
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual(1, game.state.stack[0].context["amount"])


    def test_dethrone_uses_complete_four_player_life_snapshot_and_quantity_replacement(
        self,
    ):
        session = self.session(702_105_001)
        engine = session.engine
        engine.state.players["A"].life = 50
        engine.state.players["B"].life = 40
        engine.state.players["C"].life = 50
        engine.state.players["D"].life = 20
        self.database_permanent(
            engine,
            "Doubling Season",
            ref="dethrone-doubling-season",
        )
        source = self.permanent(
            engine,
            "Dethrone source",
            power=2,
            kinds=(CombatKeywordTriggerKind.DETHRONE,),
        )

        result = scenario.accepted_action(self, self.declare, session, {source.ref: "C"})
        self.assertEqual(1, len(session.state.stack))
        engine.state.players["C"].life = 1
        self.resolve_stack(session)

        self.assertEqual(2, source.counters["+1/+1"])

    def test_training_committed_results_distinguish_prevention_and_departure(self):
        from quorune import counter_placement_events as events

        # Reuse only the immutable prepared rules for these identical source decks.
        prepared = {}
        for i, (effect, expected) in enumerate([
            (None, 1), ("Solemnity", 0), ("Doubling Season", 2), ("gone", 0), ("Dethrone", 1)
        ]):
            with self.subTest(effect=effect):
                game = self.session(702149301 + i, prepared=prepared)
                engine = game.engine
                kind = CombatKeywordTriggerKind.TRAINING
                if effect == "Dethrone":
                    kind = CombatKeywordTriggerKind.DETHRONE
                    engine.state.players["B"].life = 60
                elif effect and effect != "gone":
                    self.database_permanent(engine, effect, ref="placement-effect")
                card = self.permanent(engine, "Source", power=2, card_object=True,
                    kinds=(kind,))
                other = self.permanent(engine, "Other", power=4)
                self.assertTrue(self.declare(game, {card.ref:"B", other.ref:"B"}).ok)
                self.assertEqual(len(game.state.stack), 1)
                occurrence = AttackCounterTriggerOccurrence.from_dict(
                    game.state.stack[-1].context["attack_counter_trigger"])
                self.assertEqual(occurrence.kind, kind)
                oid = card.object_id
                self.assertEqual(occurrence.source.object_id, oid)
                if effect == "gone":
                    engine.move_card(oid, "graveyard")
                else:
                    card.counters["+1/+1"] = 1
                with patch.object(events, "dispatch_committed_counter_events",
                                  wraps=events.dispatch_committed_counter_events) as spy, \
                     patch.object(events, "dispatch_prepared_counter_events",
                                  wraps=events.dispatch_prepared_counter_events) as consumer:
                    self.resolve_stack(game)
                rows = [(r.subject_id, r.requested, r.placed)
                        for call in spy.call_args_list for r in call.args[2]
                        if r.counter_name == "+1/+1" and r.placed > 0]
                self.assertEqual(rows, [(oid, 1, expected)] if expected else [])
                forwarded = [(r.subject_id, r.requested, r.placed)
                             for call in consumer.call_args_list for r in call.kwargs["results"]
                             if r.counter_name == "+1/+1" and r.placed > 0]
                self.assertEqual(forwarded, rows)
                if effect != "gone":
                    self.assertEqual(game.state.cards[oid].counters["+1/+1"], 1 + expected)

    def test_training_uses_declaration_power_and_quantity_replacement(self):
        session = self.session(702_149_001)
        engine = session.engine
        self.database_permanent(
            engine,
            "Doubling Season",
            ref="training-doubling-season",
        )
        source = self.permanent(
            engine,
            "Training source",
            power=2,
            kinds=(CombatKeywordTriggerKind.TRAINING,),
        )
        greater = self.permanent(engine, "Greater attacker", power=3)

        result = scenario.accepted_action(self, self.declare,
            session,
            {source.ref: "B", greater.ref: "B"},
        )
        self.assertEqual(1, len(session.state.stack))
        source.counters["+1/+1"] = 2
        self.resolve_stack(session)

        self.assertEqual(4, source.counters["+1/+1"])

    def test_attack_counter_source_identity_handles_departure_control_and_phasing(
        self,
    ):
        departed = self.session(702_105_002, players=2)
        source = self.permanent(
            departed.engine,
            "Departing Dethrone source",
            power=2,
            kinds=(CombatKeywordTriggerKind.DETHRONE,),
            card_object=True,
        )
        self.assertTrue(self.declare(departed, {source.ref: "B"}).ok)
        original_logical_id = source.logical_object_id
        departed.engine.move_card(source.object_id, "graveyard")
        departed.engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
        )
        self.assertNotEqual(original_logical_id, source.logical_object_id)
        self.resolve_stack(departed)
        self.assertEqual(0, source.counters.get("+1/+1", 0))

        controlled = self.session(702_149_002, players=2)
        training = self.permanent(
            controlled.engine,
            "Control-changing Training source",
            power=2,
            kinds=(CombatKeywordTriggerKind.TRAINING,),
        )
        greater = self.permanent(controlled.engine, "Greater attacker", power=3)
        self.assertTrue(
            self.declare(
                controlled,
                {training.ref: "B", greater.ref: "B"},
            ).ok
        )
        controlled.engine.change_control(
            training.object_id,
            "B",
            reason="focused Training regression",
        )
        self.resolve_stack(controlled)
        self.assertEqual("B", training.controller)
        self.assertEqual(1, training.counters["+1/+1"])

        phased = self.session(702_105_003, players=2)
        phased_source = self.permanent(
            phased.engine,
            "Phased Dethrone source",
            power=2,
            kinds=(CombatKeywordTriggerKind.DETHRONE,),
        )
        self.assertTrue(
            self.declare(phased, {phased_source.ref: "B"}).ok
        )
        phased_source.phased_out = True
        self.resolve_stack(phased)
        self.assertEqual(0, phased_source.counters.get("+1/+1", 0))

    def test_multiple_attack_counter_triggers_use_ordinary_ordering_and_hide_identity(
        self,
    ):
        session = self.session(702_149_003)
        engine = session.engine
        engine.state.players["C"].life = 50
        source = self.permanent(
            engine,
            "Shared attack-counter source",
            power=2,
            kinds=(
                CombatKeywordTriggerKind.DETHRONE,
                CombatKeywordTriggerKind.TRAINING,
            ),
        )
        greater = self.permanent(engine, "Ordering attacker", power=3)

        result = scenario.accepted_action(self, self.declare,
            session,
            {source.ref: "C", greater.ref: "C"},
        )
        decision = session.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual("trigger.order", decision.kind)
        self.assertEqual(["A"], decision.actors)
        batch = session.state.pending_trigger_batches[0]
        self.assertEqual(2, len(batch.items))
        self.assertEqual(
            {"Dethrone", "Training"},
            {
                label
                for item in batch.items
                for label in ("Dethrone", "Training")
                if label in item["label"]
            },
        )
        for seat in engine.active_seats:
            packet = session.packet(f"pilot:{seat}", full=True)
            packet_without_capability = deepcopy(packet)
            decision_packet = packet_without_capability.get("decision")
            if isinstance(decision_packet, dict):
                decision_packet.pop("cap", None)
            packet_text = str(packet_without_capability)
            self.assertNotIn(source.object_id, packet_text)
            self.assertNotIn(source.logical_object_id, packet_text)
            self.assertNotIn(greater.object_id, packet_text)
            self.assertNotIn(greater.logical_object_id, packet_text)

    def test_attack_counter_trigger_replays_exactly(self):
        session = self.session(702_149_004)
        engine = session.engine
        engine.state.players["C"].life = 50
        source = self.permanent(
            engine,
            "Replay attack-counter source",
            power=2,
            kinds=(
                CombatKeywordTriggerKind.DETHRONE,
                CombatKeywordTriggerKind.TRAINING,
            ),
        )
        greater = self.permanent(engine, "Replay greater attacker", power=3)
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "a": "attack",
                "atk": {source.ref: "C", greater.ref: "C"},
            },
        )
        self.order_current_triggers(session)
        self.resolve_stack(session)
        self.assertEqual(2, source.counters["+1/+1"])
        expected_hash = authoritative_state_hash(session.state)

        replay = assert_saved_fixture_replay(self, session, "attack-counter-trigger")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_firstdamage_remaining_direct_supplier_omissions(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        registry = load_default_capability_registry()
        profile = "commander_review"
        record = self.db.by_oracle_id("ee3dfdb2-07ef-4ce2-9806-0a5b7f19aa67")
        self.assertEqual("Hercules, Olympian Hero", record.name)
        card = compile_card_program(self.db, record, trust_level="trusted",
                                    capability_registry=registry, capability_profile=profile)
        attack, damage = card.abilities
        self.assertEqual(("creature.attacks", "damage.received"), (attack.event, damage.event))
        options = dict(capability_registry=registry, profile=profile)
        # The attack-shape and receiving-history tests already strip six and three
        # declarations respectively. A registry withdrawal is a separate check.
        for ability, owner in (
            (attack, "trigger.effect.fixed_event"),
            (attack, "counter.producer.fixed_effect"),
            (damage, "trigger.effect.fixed_event"),
            (damage, "counter.producer.fixed_effect"),
            (damage, "counter.producer.fixed_event_trigger"),
            (damage, "quantity_expression.declared_effect_amount"),
            (damage, "trigger.event.normalized_damage"),
            (damage, "trigger.placement.apnap"),
        ):
            with self.subTest(event=ability.event, owner=owner):
                live = bind_semantic_program_runtime(ability, **options)
                self.assertTrue(live["strict"], live["blockers"])
                self.assertIn(owner, live["required_registered_capabilities"])
                self.assertIn(owner, live["declared_capabilities"])
                remaining = tuple(dep for dep in ability.capability_dependencies if dep != owner)
                closure = registry.closure(remaining, profile=profile)
                self.assertTrue(closure.trusted, closure.blockers)
                stripped = replace(
                    ability, capability_dependencies=remaining, capability_closure=closure.to_dict(),
                    provenance={**ability.provenance, "capability_closure_fingerprint": closure.fingerprint},
                )
                denied = bind_semantic_program_runtime(stripped, **options)
                self.assertFalse(denied["strict"])
                self.assertCountEqual(remaining, denied["declared_capabilities"])
                self.assertEqual(live["required_registered_capabilities"], denied["required_registered_capabilities"])
                self.assertEqual(closure.to_dict(), denied["capability_closure"])
                self.assertEqual(["capability:undeclared_runtime_dependency:" + owner], denied["blockers"])
                self.assertEqual(live, bind_semantic_program_runtime(ability, **options))


if __name__ == "__main__":
    unittest.main()
