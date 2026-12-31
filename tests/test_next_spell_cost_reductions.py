"""CR118.7a/601.2f: locked next-eligible-spell discounts, never preview consumption."""
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import scenario_protocol_fixture as scenario

from common import ROOT
from fixture_db_support import attach_fixture_db_deck
from inherited_composition_fixture import InheritedNativeFixture
from quorune.model import CardInstance
from quorune.characteristic_evaluation import type_parts
from quorune.object_predicate import ObjectQuerySpec
from quorune.continuous_effect_state import commit_continuous_effect,consume_continuous_effects,expire_end_of_turn_continuous_effects
from quorune.declaration_rule_effects import continuous_journal_effect_from_dict
from quorune.next_spell_cost_model import ResolvedNextSpellCostReduction,validate_next_spell_cost_instruction
from quorune.next_spell_costs import matching_next_spell_cost_reductions,active_next_spell_cost_reductions,consume_next_spell_rules
from quorune.compiler.next_spell_cost_templates import next_spell_cost_reduction_template
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
from native_database_fixture import finish_bound_native_database, native_database_teardown


class NextSpellCostModelTests(unittest.TestCase):
    def test_preview_preparation_and_committed_cast_consume_only_matching_controller_rules(self):
        query=ObjectQuerySpec();instant=ObjectQuerySpec(types_all=('instant',))
        rules=[ResolvedNextSpellCostReduction(key,'stack-source',index,actor,predicate,amount)
            for index,(key,actor,predicate,amount) in enumerate((('any','A',query,2),
                ('instant','A',instant,4),('other','B',query,7),('zero','A',query,0)))]
        state=SimpleNamespace(turn_sequence=1,continuous_effects=[],players={'A':SimpleNamespace(stats={
            'next_spell_improvise':True,'next_spell_uncounterable':True})})
        from quorune.rules.next_spell_payment import grant_next_spell_payment
        grant_next_spell_payment(state.players['A'].stats,1,'convoke')
        for rule in rules:commit_continuous_effect(state,rule)
        card=CardInstance('cost-card','P-cost','fixture:cost','Cost card','B','A','hand')
        host=SimpleNamespace(state=state,_type_parts=type_parts)
        before=[r.to_dict() for r in state.continuous_effects]
        with patch('quorune.compiled_cast_timing.prospective_conditional_flash_spell_data',
                return_value={'type_line':'Artifact','colors':[],'cmc':2}):
            for _ in range(3):
                self.assertEqual(['any','zero'],[r.effect_id for r in matching_next_spell_cost_reductions(host,'A',card)])
                self.assertEqual(2,sum(r.generic_reduction for r in active_next_spell_cost_reductions(host,'A',card)))
            self.assertEqual((True,True,('convoke',)),consume_next_spell_rules(host,SimpleNamespace(seat='A',type_line='Artifact'),card,preparing=True))
            self.assertEqual(before,[r.to_dict() for r in state.continuous_effects])
            self.assertEqual((True,True,('convoke',)),consume_next_spell_rules(host,SimpleNamespace(seat='A',type_line='Artifact'),card,preparing=False))
        self.assertEqual(['instant','other'],[r.effect_id for r in state.continuous_effects])
        self.assertEqual({},state.players['A'].stats)
        self.assertEqual(2,expire_end_of_turn_continuous_effects(state));self.assertEqual([],state.continuous_effects)
        historical=SimpleNamespace(continuous_effects=None)
        self.assertEqual(0,expire_end_of_turn_continuous_effects(historical));self.assertIsNone(historical.continuous_effects)

    def test_journal_codec_and_stale_consumption_reject_without_partial_mutation(self):
        rule=ResolvedNextSpellCostReduction('next','source',1,'A',ObjectQuerySpec(),0)
        self.assertEqual(rule,continuous_journal_effect_from_dict(rule.to_dict()))
        for changed in ({'schema_version':True},{'amount':True},{'amount':-1},{'controller':''},
                {'duration':'forever'},{'unknown':True}):
            with self.subTest(changed=changed),self.assertRaises(ValueError):
                continuous_journal_effect_from_dict({**rule.to_dict(),**changed})
        state=SimpleNamespace(continuous_effects=[rule])
        for ids in (('missing',),('next','next'),(False,)):
            with self.subTest(ids=ids),self.assertRaises(ValueError):consume_continuous_effects(state,ids)
            self.assertEqual([rule],state.continuous_effects)

    def test_closed_fixed_and_resolution_locked_amount_grammar(self):
        cases=('The next spell you cast this turn costs {1} less to cast.',
            'The next Giant spell you cast this turn costs {2} less to cast.',
            'The next instant or sorcery spell you cast this turn costs {X} less to cast, where X is the number of Wizards you control as this ability resolves.',
            "The next instant or sorcery spell you cast this turn costs {X} less to cast, where X is this creature's power as this ability resolves.")
        for text in cases:
            with self.subTest(text=text):
                compiled=next_spell_cost_reduction_template(text,source_name='Source',source_is_permanent=True)
                self.assertIsNotNone(compiled);validate_next_spell_cost_instruction(compiled[1][0])
        for text in ('The next two spells you cast this turn cost {1} less to cast.',
                'The next spell an opponent casts this turn costs {1} less to cast.',
                'The next spell you cast next turn costs {1} less to cast.',cases[0]+' Rewrite history.'):
            self.assertIsNone(next_spell_cost_reduction_template(text,source_name='Source',source_is_permanent=True))
        valid=next_spell_cost_reduction_template(cases[0],source_name='Source')[1][0]
        for changed in ({'amount':True},{'amount':-1},{'schema_version':True},{'actor':'B'}):
            with self.subTest(changed=changed),self.assertRaises(ValueError):validate_next_spell_cost_instruction({**valid,**changed})

    def test_verified_owner_withdrawal_retains_ordinary_draw_and_static_reducers(self):
        from test_qualified_zone_event_queries import query_record
        from quorune.oracle_ir import compile_oracle_card
        from capability_evidence_support import build_verified_capability_registry
        for owner in ('casting.cost.next_eligible_spell_reduction','casting.cost.modifier.fixed_query'):
            raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
            next(r for r in raw['capabilities'] if r['id']==owner).update(status='blocked',blockers=['next-cost owner withdrawn'])
            registry = build_verified_capability_registry(raw)
            for text,kind,expected in (('The next spell you cast this turn costs {1} less to cast.','Sorcery',False),
                    ('Draw a card.','Sorcery',True),('Artifact spells you cast cost {1} less to cast.','Creature',owner!='casting.cost.modifier.fixed_query')):
                self.assertEqual(expected,compile_oracle_card(replace(query_record(text),type_line=kind),capability_registry=registry).status=='exact')


class NextSpellUndauntedTests(InheritedNativeFixture, unittest.TestCase):
    """CR 611.2f and 702.125. Compare issued prices with committed spell characteristics."""

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db

        attach_fixture_db_deck(
            cls, resolve_pinned_card_db(), "Next matching spell",
            commander="Isamaru, Hound of Konda", land="Plains", land_count=30,
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _game(self, seed, *, zone="hand"):
        game = self.session(seed)
        source = self.add(game.engine, "Võx, Child of the Collective", zone=zone, ref="grant-source")
        self.assertEqual("7e58ea13-4041-4ef4-bc09-1e4bf79a842a", source.oracle_id)
        self.assert_closed(game, source)
        return game, source

    def _windows(self, game, actor="A"):
        from quorune.continuous_effect_state import pending_next_spell_effects

        return pending_next_spell_effects(game.state, actor)

    def _enter(self, game, source):
        self.cast(game, "A", source)
        self.assertFalse(self._windows(game))
        self.resolve_top(game)
        self.assertFalse(self._windows(game))
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertFalse(game.state.stack[-1].targets)

    def _spell(self, game, card, *, remaining, granted=True, earlier_legend=None):
        self.cast(game, "A", card)
        self.assertEqual(remaining, sum(game.state.players["A"].mana_pool.values()))
        current = game.state.cards[card.object_id]
        self.assertEqual("stack", current.zone)
        self.assertEqual(granted, "Undaunted" in game.engine._effective_card_data(current)["keywords"])
        for viewer in ("pilot:A", "pilot:B"):
            spell = game.packet(viewer, full=True)["state"]["stack"][0]
            self.assertEqual(granted, "Undaunted" in spell.get("k", []))
        pending = self.resolve(game)
        if earlier_legend is not None:
            from runtime_assertion_support import assert_rejected_action_preserves_state_hash

            self.assertEqual(("state.legend", ["A"]), (pending.kind, pending.actors))
            self.assertEqual({earlier_legend.ref, card.ref}, set(pending.payload_by_actor["A"]["keep_one"]))
            before = self._windows(game)
            self.assertEqual(1, len(before))
            keep = {"action_id": "choose", "card": card.ref}
            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", keep)
            scenario.accepted_action(self, game.act, "pilot:A", keep)
            self.assertEqual("graveyard", game.state.cards[earlier_legend.object_id].zone)
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
            self.assertEqual(before, self._windows(game))
            pending = self.resolve(game)
        self.assertIsNone(pending)
        self.assertNotIn("Undaunted", game.engine._effective_card_data(game.state.cards[card.object_id])["keywords"])

    def test_vox_source(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.next_spell_cost_model import UNDAUNTED_DEPENDENCIES
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from copy import deepcopy

        game, source = self._game(611200)
        record = self.db.by_oracle_id(source.oracle_id)
        self.assertEqual(("{4}{U}", "Legendary Artifact Creature — Borg", "3", "3"),
                         (record.mana_cost, record.type_line, record.power, record.toughness))
        self.assertTrue(any("cost increases" in row.comment for row in self.db.rulings(record)))
        profile = "commander_review"
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertTrue(node.lowerable)
        self.assertEqual(record.oracle_text, node.text)
        self.assertEqual((0, len(record.oracle_text)), (node.span.start, node.span.end))
        enter, step = node.event_condition["event_subscriptions"]
        self.assertEqual(("permanent.enter", "step.begin"), (enter["event"], step["event"]))
        self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, enter["condition"])
        self.assertCountEqual(["$source.controller", "main", "precombat_main"],
                              [term["value"] for term in step["condition"]["all"]])
        program, = game.engine.semantics.programs_for_oracle(record.oracle_id)
        effect, = program.effects
        self.assertEqual(2, len(effect["spell_queries"]))
        self.assertEqual("Undaunted", effect["keyword"])
        for change in ({"duration": "forever"}, {"amount": 3}, {"schema_version": True},
                       {"spell_queries": effect["spell_queries"][:1]}, {"keyword": "Flash"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_next_spell_cost_instruction({**effect, **change})
        # An inconsistent header fails construction. Also reject a well-formed
        # reversed subscription at the independent spell-grant authority.
        with self.subTest(change={"event": "step.begin"}):
            with self.assertRaisesRegex(ValueError, "primary event must match its first subscription"):
                replace(program, event="step.begin")
        reversed_pair = {**program.event_condition, "event_subscriptions": [step, enter]}
        for change in ({"event": "step.begin", "event_condition": reversed_pair},
                       {"event_condition": enter["condition"]},
                       {"cost_schema": {}}, {"effects": [{**effect, "keyword": "Flash"}]}):
            with self.subTest(change=change):
                denied = bind_semantic_program_runtime(replace(program, **change),
                                                        capability_registry=self.registry, profile=profile)
                self.assertFalse(denied["strict"])
        for old, new in (("the next artifact creature spell and ", ""), ("the next Spacecraft", "each Spacecraft"),
                         ("have undaunted.", "have undaunted. Invent a rule.")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            result = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=profile)
            self.assertNotEqual("exact", result.status)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        evidence = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for cap in UNDAUNTED_DEPENDENCIES:
            with self.subTest(withdrawn=cap):
                self.assertIn(cap, program.capability_dependencies)
                keep = [c for c in program.capability_dependencies if c != cap]
                stripped = replace(program, capability_dependencies=keep,
                                   capability_closure=self.registry.closure(keep, profile=profile).to_dict())
                denied = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile=profile)
                self.assertFalse(denied["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + cap, denied["blockers"])
                doc = deepcopy(raw)
                next(r for r in doc["capabilities"] if r["id"] == cap).update(
                    status="blocked", blockers=["Withheld next spell grant authority"])
                withheld = build_verified_capability_registry(
                    doc, declaration_source=evidence, discovered_test_ids=known)
                self.assertNotEqual("exact", compile_oracle_card(
                    record, capability_registry=withheld, capability_profile=profile).status)
                self.assertIn(f"status:{cap}:blocked", withheld.closure(UNDAUNTED_DEPENDENCIES, profile=profile).blockers)

        # Remove the actual cost contributor. Keep the printed trigger,
        # its two matching windows and a naturally affordable alternative.
        from test_fixed_self_cost_surfaces import FixedSelfCostSurfaceRuntimeTests

        def quoted():
            branch, permanent = self._game(611209)
            artifact = self.add(branch.engine, "Stone Golem", zone="hand")
            self.prepare(branch, mana={"U": 1, "C": 9})
            self.checkpoint(branch)
            self._enter(branch, permanent)
            self.assertIsNone(self.resolve(branch))
            self.assertEqual(2, len(self._windows(branch)))
            return FixedSelfCostSurfaceRuntimeTests.cost(self, branch, artifact)["GENERIC"]

        self.assertEqual(2, quoted())
        with patch("quorune.next_spell_costs._undaunted_prices", return_value=()) as omitted:
            self.assertEqual(5, quoted())
            self.assertTrue(omitted.called)
        self.assertEqual(2, quoted())

    def test_vox_entry(self):
        for response in ("Stifle", "Unsummon", "Counterspell"):
            with self.subTest(response=response):
                game, source = self._game(611201)
                spell = self.add(game.engine, "Stone Golem", zone="hand")
                answer = self.add(game.engine, response, zone="hand", seat="B")
                game.state.players["B"].mana_pool["U"] = 2
                scenario.prepare_checkpoint(self, game, answer, mana={"U": 1, "C": 9})
                if response == "Counterspell":
                    self.cast(game, "A", source)
                else:
                    self._enter(game, source)
                target = source.ref if response == "Unsummon" else game.state.stack[-1].ref
                self.cast(game, "B", answer, [target])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                live = response == "Unsummon"
                self.assertEqual(2 if live else 0, len(self._windows(game)))
                self._spell(game, spell, remaining=3 if live else 0, granted=live)
                self.replay(game)

    def test_vox_independent(self):
        for first in ("Stone Golem", "The Eternity Elevator"):
            with self.subTest(first=first):
                game, source = self._game(611202)
                other = "The Eternity Elevator" if first == "Stone Golem" else "Stone Golem"
                sequence = [self.add(game.engine, name, zone="hand", ref=f"candidate-{i}")
                            for i, name in enumerate((first, first, other))]
                artifact = self.add(game.engine, "Sol Ring", zone="hand")
                creature = self.add(game.engine, "Grizzly Bears", zone="hand")
                private = self.add(game.engine, "Memnite", seat="B", zone="hand", ref="other-private")
                scenario.prepare_checkpoint(self, game, *sequence, mana={"U": 1, "G": 1, "C": 15})
                self._enter(game, source)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2, len(self._windows(game)))
                self.assertFalse(self._windows(game, "B"))
                self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
                self._spell(game, artifact, remaining=11, granted=False)
                self._spell(game, creature, remaining=9, granted=False)
                self.assertEqual(2, len(self._windows(game)))
                self._spell(game, sequence[0], remaining=7)
                game = self.replay(game, load=True)
                self.assertEqual(1, len(self._windows(game)))
                self._spell(game, sequence[1], remaining=2, granted=False,
                            earlier_legend=sequence[0] if first == "The Eternity Elevator" else None)
                self.assertEqual(1, len(self._windows(game)))
                self._spell(game, sequence[2], remaining=0)
                self.assertFalse(self._windows(game))
                self.replay(game)

    def test_vox_first_main(self):
        from runtime_assertion_support import advance_journey_until

        game, source = self._game(611204, zone="battlefield")
        # Start on B's turn. Empty opening hands avoid unrelated cleanup decisions.
        for player in game.state.players.values():
            for oid in tuple(player.zones["hand"]):
                game.engine.move_card(oid, "library", log=False, semantic_events=False)
        extra = self.add(game.engine, "Relentless Assault", zone="hand")
        for index in range(4):
            self.add(game.engine, "Mountain", ref=f"payment-{index}")
        scenario.prepare_checkpoint(self, game, extra, actor="B", active="B")

        def main(seat, phase):
            advance_journey_until(
                self, game, lambda s: s.state.active_player == seat and s.state.phase == phase
                and s.state.pending_decision.kind == "priority", max_steps=256,
            )

        main("C", "precombat_main")
        self.assertFalse(self._windows(game))
        self.assertEqual(0, self.trigger_count(game, source))
        main("A", "precombat_main")
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertFalse(self._windows(game))
        self.assertIsNone(self.resolve(game))
        ids = [w.effect_id for w in self._windows(game)]
        self.assertEqual(2, len(ids))
        self.cast(game, "A", extra)
        self.assertIsNone(self.resolve(game))
        for _ in range(2):
            advance_journey_until(self, game, lambda s: s.state.phase == "combat")
            main("A", "postcombat_main")
            self.assertEqual(0, self.trigger_count(game, source))
            self.assertEqual(ids, [w.effect_id for w in self._windows(game)])
        main("B", "precombat_main")
        self.assertFalse(self._windows(game))
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game)

    def test_vox_overlap_and_stack(self):
        from quorune.continuous_effect_state import active_resolution_effects
        from quorune.next_spell_costs import attach_reserved_spell_grants
        from quorune.rules.casting.spell_context import PendingNextSpellReservation

        game, source = self._game(611205)
        spell = self.add(game.engine, "Obsianus Golem", zone="hand")
        carrier = self.add(game.engine, "Sol Ring", zone="hand", ref="overlap-carrier")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        scenario.prepare_checkpoint(self, game, blink, mana={"C": 4, "U": 1, "W": 1})
        self._enter(game, source)
        self.assertIsNone(self.resolve(game))
        # No castable card in the pin has both types. On a separate branch,
        # cast a neutral artifact normally so neither grant is already consumed.
        branch = self.replay(game, load=True)
        candidate = branch.state.cards[carrier.object_id]
        self.assert_closed(branch, candidate)
        line = "Artifact Creature — Spacecraft"
        prices = active_next_spell_cost_reductions(branch.engine, "A", candidate, line)
        self.assertEqual([3], [p.generic_reduction for p in prices])
        original = self._windows(branch)
        self.assertEqual(2, len(original))
        self.cast(branch, "A", candidate)
        self.assertFalse(any(branch.state.players["A"].mana_pool.values()))
        self.assertEqual(original, self._windows(branch))
        branch = self.replay(branch, load=True)
        candidate = branch.state.cards[carrier.object_id]
        item, = branch.state.stack
        self.assertEqual(("spell", "A", candidate.object_id, "stack"),
                         (item.kind, item.controller, item.card_object_id, candidate.zone))
        self.assertNotIn("Undaunted", branch.engine._effective_card_data(candidate)["keywords"])
        # Exercise the same typed overlap boundary on this live stack
        # incarnation, leaving both printed grants in the original game intact.
        proposal = SimpleNamespace(seat=item.controller)
        reservation = PendingNextSpellReservation.reserve(branch.engine, proposal, candidate, type_line=line)
        self.assertEqual(2, len(reservation.effects))
        attached = attach_reserved_spell_grants(reservation, branch.engine, proposal, candidate, consume=True)
        self.assertEqual(1, len(attached))
        self.assertFalse(self._windows(branch))
        self.assertEqual(1, sum(op.op == "add_ability" and op.value == "Undaunted"
                                for effect in active_resolution_effects(branch.state, candidate)
                                for op in effect.operations))
        self.assertEqual(2, len(self._windows(game)))
        self.assertEqual("hand", game.state.cards[spell.object_id].zone)

        # Re-entry creates a second effect, even though the physical card
        # and current controller are the same.
        self.cast(game, "A", blink, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, len(self._windows(game)))
        self.assertEqual(2, len({w.source_id for w in self._windows(game)}))
        self.cast(game, "A", spell)
        self.assertEqual(2, len(self._windows(game)))
        instances = [op for effect in active_resolution_effects(game.state, game.state.cards[spell.object_id])
                     for op in effect.operations if op.op == "add_ability" and op.value == "Undaunted"]
        self.assertEqual(2, len(instances))
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.replay(game)

    def test_vox_price(self):
        from quorune.impulse_access import grant_temporary_cast_permission
        from quorune.impulse_access_model import TemporaryCastPermissionGrant, ImpulseAccessDuration
        from quorune.rules.casting.static_modifiers import apply_static_reductions
        from test_squad_paid_entry_copy import SquadRuntimeTests

        for free in (False, True):
            with self.subTest(alternative_base=free):
                game, source = self._game(611206)
                tax = self.add(game.engine, "Sphere of Resistance", seat="B")
                spell = self.add(game.engine, "Sicarian Infiltrator", zone="hand")
                if free:
                    grant_temporary_cast_permission(game.engine, card=spell,
                        grant=TemporaryCastPermissionGrant(player="A", duration=ImpulseAccessDuration.END_OF_TURN,
                            not_before_turn_sequence=None, without_mana_cost=True, source="alternative-base"),
                        reason="Alternative cost before additional costs")
                scenario.prepare_checkpoint(self, game, tax, spell, mana={"C": 7, "U": 2})
                self._enter(game, source)
                self.assertIsNone(self.resolve(game))
                # No qualifying printed spell in the compact set has {C}.
                # Both the explicit colorless pip and the blue pip survive.
                mixed = {"requirements": {"GENERIC": 2, "C": 1, "U": 1}}
                apply_static_reductions(game.engine, "A", spell, mixed, program=None)
                self.assertEqual({"GENERIC": 0, "C": 1, "U": 1}, mixed["requirements"])
                action = self.action(game, "A", spell)
                base = "without_mana_cost" if free else "normal"
                option, = (o for o in action["cost_options"] if o["id"].startswith(base + "+squad:"))
                # {2}{U} or free, plus one {2} squad payment and a {1}
                # increase, then three generic off. A blue pip cannot be reduced.
                self.assertEqual({} if free else {"GENERIC": 2, "U": 1},
                                 {k: v for k, v in option["requirements"].items() if v})
                scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": action["id"], "cost_option": option["id"], "squad_count": 1, "pay": "auto",
                })
                self.assertEqual(3 if free else 0, sum(game.state.players["A"].mana_pool.values()))
                self.assertEqual(3, game.engine._effective_card_data(game.state.cards[spell.object_id])["mana_value"])
                self.assertEqual(1, len(self._windows(game)))
                SquadRuntimeTests.drain(self, game)
                self.assertEqual(1, len(self._windows(game)))
                self.replay(game)

    def test_vox_expiry_and_commit(self):
        from runtime_assertion_support import advance_journey_until, assert_rejected_action_preserves_state_hash

        game, source = self._game(611207)
        free = self.add(game.engine, "Memnite", zone="hand")
        next_creature = self.add(game.engine, "Stone Golem", zone="hand")
        counter = self.add(game.engine, "Counterspell", zone="hand", seat="B")
        game.state.players["B"].mana_pool["U"] = 2
        scenario.prepare_checkpoint(self, game, counter, mana={"C": 9, "U": 1})
        self._enter(game, source)
        self.assertIsNone(self.resolve(game))
        before = self._windows(game)
        from quorune.next_spell_costs import _undaunted_group
        with self.assertRaises(ValueError):
            _undaunted_group(replace(before[0], carry_to_permanent=True), "A")
        with self.assertRaises(ValueError):
            _undaunted_group(replace(before[1], controller="B"), "A")
        offer = self.action(game, "A", next_creature)
        for who, payment in (("pilot:A", {"C": 1}), ("pilot:B", {"C": 2})):
            assert_rejected_action_preserves_state_hash(self, game, who, {
                "action_id": offer["id"], "pay": "manual", "payment": payment,
            })
            self.assertEqual(before, self._windows(game))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": offer["id"], "pay": "auto", "cost_option": "forged-undaunted",
        })
        self.assertEqual(before, self._windows(game))
        self.cast(game, "A", free)
        self.assertEqual(1, len(self._windows(game)))
        self.assertIn("Undaunted", game.engine._effective_card_data(game.state.cards[free.object_id])["keywords"])
        self.cast(game, "B", counter, [game.state.stack[0].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[free.object_id].zone)
        self._spell(game, next_creature, remaining=0, granted=False)
        self.replay(game)

        game, source = self._game(611208, zone="battlefield")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        foreign = self.add(game.engine, "Memnite", zone="hand", seat="B")
        scenario.prepare_checkpoint(self, game, blink, bounce, actor="A", active="B", mana={"W": 1, "U": 1})
        self.cast(game, "A", blink, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(self._windows(game)))
        self.cast(game, "B", foreign)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(self._windows(game)))
        self.cast(game, "A", bounce, [game.state.cards[source.object_id].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(self._windows(game)))
        advance_journey_until(self, game, lambda s: s.state.active_player == "C")
        self.assertFalse(self._windows(game))
        self.replay(game)

    def test_vox_opponents(self):
        from test_fixed_self_cost_surfaces import FixedSelfCostSurfaceRuntimeTests

        game, source = self._game(611203)
        spell = self.add(game.engine, "Stone Golem", zone="hand")
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        scenario.prepare_checkpoint(self, game, bounce, mana={"U": 2, "C": 7})
        self._enter(game, source)
        self.assertIsNone(self.resolve(game))
        cost = FixedSelfCostSurfaceRuntimeTests.cost
        self.assertEqual(2, cost(self, game, spell)["GENERIC"])
        # Keep an actual response on the stack through the first concession.
        self.cast(game, "A", bounce, [source.ref])
        self.priority(game, "D")
        scenario.accepted_action(self, game.act, "pilot:D", {"action_id": "concede", "confirm_concede": True})
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        self.assertEqual(3, cost(self, game, spell)["GENERIC"])
        self.cast(game, "A", spell)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.priority(game, "B")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "concede", "confirm_concede": True})
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertEqual(1, len(self._windows(game)))
        self.replay(game)


class NextSpellCostNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'next-cost.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/next-spell-cost-reduction-cards.json'],path)
        finish_bound_native_database(cls, path, deck_name='Next spell cost')

    @staticmethod
    def pending(session):
        return [r for r in session.state.continuous_effects or () if isinstance(r,ResolvedNextSpellCostReduction)]

    def offered_cast(self,session,card):
        return self.action(session,'A',card)

    def hardened_witness(self,seed,*,colored_only=False):
        session=self.session(seed);source=self.add(session.engine,'Hardened Berserker');source.owner='B'
        self.add(session.engine,'Fervor');self.add(session.engine,'Island');self.add(session.engine,'Mountain',seat='B')
        removal=self.add(session.engine,'Lightning Bolt',seat='B',zone='hand')
        private=self.add(session.engine,'Counterspell',seat='B',zone='hand',ref='next-cost-private')
        if colored_only:spell=self.add(session.engine,'Reach Through Mists',zone='hand')
        else:spell=self.add(session.engine,'Think Twice',zone='hand')
        self.assert_closed(session,source);self.prepare(session);self.checkpoint(session)
        self.attack(session,[(source,'B')]);self.assertIsNone(self.resolve(session))
        self.assertEqual([1],[r.amount for r in self.pending(session)])
        for seat in 'ACD':self.assertNotIn(private.ref,json.dumps(session.packet('pilot:'+seat,full=True)))
        self.cast(session,'B',removal,[source.ref]);self.assertIsNone(self.resolve(session))
        self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
        self.assertEqual([1],[r.amount for r in self.pending(session)])
        session=self.replay(session,load=True);offered=self.offered_cast(session,spell)
        command={'action_id':offered['id'],'pay':'auto'};before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B',command).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.assertEqual([],self.pending(session),'the next matching cast must consume its pending reduction')
        self.assertIsNone(self.resolve(session));self.replay(session,load=True)

    def test_actual_hardened_reduction_survives_source_and_other_caster_then_is_used_once(self):
        self.hardened_witness(990100)

    def test_actual_colored_only_cast_consumes_a_zero_benefit_discount(self):
        self.hardened_witness(990110,colored_only=True)

    def test_actual_kaza_locks_wizard_count_and_retains_it_across_a_nonmatching_cast(self):
        session=self.session(990200);source=self.add(session.engine,'Kaza, Roil Chaser')
        wizard=self.add(session.engine,'Prodigal Sorcerer');self.add(session.engine,'Island',ref='kaza-island-one')
        self.add(session.engine,'Island',ref='kaza-island-two');self.add(session.engine,'Mountain',seat='B')
        removal=self.add(session.engine,'Lightning Bolt',seat='B',zone='hand')
        other=self.add(session.engine,'Ornithopter',zone='hand');spell=self.add(session.engine,'Concentrate',zone='hand')
        self.assert_closed(session,source);self.prepare(session);self.checkpoint(session)
        offered=next(a for a in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            if a.get('source')==source.ref and a['id'].startswith('activate:'))
        result=session.act('pilot:A',{'action_id':offered['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(session));self.assertEqual([2],[r.amount for r in self.pending(session)])
        self.cast(session,'B',removal,[wizard.ref]);self.assertIsNone(self.resolve(session))
        self.cast(session,'A',other);self.assertIsNone(self.resolve(session))
        self.assertEqual([2],[r.amount for r in self.pending(session)])
        session=self.replay(session,load=True);self.cast(session,'A',spell);self.assertEqual([],self.pending(session))
        self.assertIsNone(self.resolve(session));self.replay(session,load=True)

    def test_actual_kaza_counts_wizards_after_a_response_before_resolution(self):
        session=self.session(990250);source=self.add(session.engine,'Kaza, Roil Chaser')
        wizard=self.add(session.engine,'Prodigal Sorcerer');self.add(session.engine,'Island',ref='response-island-one')
        self.add(session.engine,'Island',ref='response-island-two');self.add(session.engine,'Mountain',seat='B')
        removal=self.add(session.engine,'Lightning Bolt',seat='B',zone='hand')
        expensive=self.add(session.engine,'Concentrate',zone='hand');cheap=self.add(session.engine,'Think Twice',zone='hand')
        self.assert_closed(session,source);self.prepare(session);self.checkpoint(session)
        offered=next(a for a in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            if a.get('source')==source.ref and a['id'].startswith('activate:'))
        result=session.act('pilot:A',{'action_id':offered['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.cast(session,'B',removal,[wizard.ref]);self.resolve_top(session)
        self.assertEqual([],self.pending(session));session=self.replay(session,load=True)
        self.assertIsNone(self.resolve(session));self.assertEqual([1],[r.amount for r in self.pending(session)])
        offered=self.offered_cast(session,cheap)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertNotIn('cast:'+expensive.ref,{a['id'] for a in actions})
        self.assertEqual([1],[r.amount for r in self.pending(session)])
        result=session.act('pilot:A',{'action_id':offered['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertEqual([],self.pending(session));self.assertIsNone(self.resolve(session));self.replay(session,load=True)

    def test_actual_maelstrom_locks_last_known_pumped_power_before_the_discount(self):
        session=self.session(990300);source=self.add(session.engine,'Maelstrom Muse')
        self.add(session.engine,'Fervor');self.add(session.engine,'Island',ref='muse-island-one')
        self.add(session.engine,'Island',ref='muse-island-two')
        self.add(session.engine,'Forest',seat='B');self.add(session.engine,'Swamp',seat='B')
        self.add(session.engine,'Mountain',seat='B')
        growth=self.add(session.engine,'Giant Growth',seat='B',zone='hand');kill=self.add(session.engine,'Infernal Grasp',seat='B',zone='hand')
        spell=self.add(session.engine,'Opportunity',zone='hand');self.assert_closed(session,source)
        self.prepare(session);self.checkpoint(session);self.attack(session,[(source,'B')])
        self.cast(session,'B',growth,[source.ref]);self.resolve_top(session)
        self.cast(session,'B',kill,[source.ref]);self.resolve_top(session)
        self.assertEqual('graveyard',session.state.cards[source.object_id].zone)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual([5],[r.amount for r in self.pending(session)],'the resolved discount must use last-known pumped power')
        offered=self.offered_cast(session,spell);before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:A',{'action_id':offered['id'],'pay':'auto'}).ok)
        self.assertEqual(before,authoritative_state_hash(session.state));self.assertEqual([5],[r.amount for r in self.pending(session)])
        self.cast(session,'A',spell,['A']);self.assertEqual([],self.pending(session));self.assertIsNone(self.resolve(session))
        self.replay(session,load=True)

    def test_actual_peerless_uses_another_controlled_warrior_attacking_alone(self):
        session=self.session(990400);source=self.add(session.engine,'Peerless Samurai')
        attacker=self.add(session.engine,'Goblin Piker');self.add(session.engine,'Fervor');self.add(session.engine,'Island')
        spell=self.add(session.engine,'Think Twice',zone='hand');self.assert_closed(session,source)
        self.prepare(session);self.checkpoint(session);self.attack(session,[(attacker,'B')])
        self.assertIsNone(self.resolve(session));self.assertEqual([1],[r.amount for r in self.pending(session)])
        self.cast(session,'A',spell);self.assertEqual([],self.pending(session));self.assertIsNone(self.resolve(session))
        self.replay(session,load=True)

    def test_actual_unused_discount_expires_through_real_turn_cleanup(self):
        session=self.session(990500);source=self.add(session.engine,'Kaza, Roil Chaser')
        for oid in tuple(session.state.players['A'].zones['hand']):session.engine.move_card(oid,'library',log=False,semantic_events=False)
        self.assert_closed(session,source);self.prepare(session);self.checkpoint(session)
        offered=next(a for a in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            if a.get('source')==source.ref and a['id'].startswith('activate:'))
        result=session.act('pilot:A',{'action_id':offered['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(session));self.assertEqual([1],[r.amount for r in self.pending(session)])
        session=self.replay(session,load=True);self.until(session,lambda s:s.state.active_player=='B')
        self.assertEqual([],self.pending(session));self.replay(session,load=True)

    def test_fresh_discount_consumption_omission_is_killed(self):
        import quorune.continuous_effect_state as owner
        observed=[]
        def omitted(state,identities):observed.extend(identities);return 0
        with patch.object(owner,'consume_continuous_effects',omitted):
            with self.assertRaisesRegex(AssertionError,'next matching cast must consume'):
                self.hardened_witness(990600)
        self.assertTrue(observed)
