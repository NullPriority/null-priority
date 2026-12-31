"""Equipped and enchanted creatures have independent declared-attack grants."""

import json
import native_database_fixture as native_fixture
from dataclasses import replace
import unittest

from attachment_damage_fixture import AttachmentDamageFixture
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.created_token_counter_model import ATTACHMENT_COUNT_COUNTER_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.granted_attack_attachment_counters import ATTACK_ATTACHMENT_CONTEXT
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject


COMMUNICATOR = "Starfleet Communicator"


class GrantedAttackAttachmentCounterTests(AttachmentDamageFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='granted-attack-attachment.sqlite3',
        sources=('bound-effect-program-cards.json', 'granted-attack-attachment-cards.json'),
        deck_name='Granted attack attachment witnesses',
        land='Generic Bound Plains',
    )

    def attach_fixture(self, game, attachment, body):
        attach_objects(game.state.cards, attachment, body, source_timestamp=attachment.zone_timestamp)

    def attacker(self, game, name='Grizzly Bears'):
        body = self.add(game.engine, name)
        body.acquired_control_turn_count = -1
        return body

    def attached_attack_items(self, game):
        return [item for item in game.state.stack if ATTACK_ATTACHMENT_CONTEXT in item.context]

    def squirrels(self, game):
        squirrels = [card for card in game.state.cards.values() if card.is_token and card.zone == 'battlefield']
        self.assertEqual(len(squirrels), len({card.logical_object_id for card in squirrels}))
        for squirrel in squirrels:
            data = game.engine._copyable_characteristics(squirrel)
            self.assertEqual(('1', '1'), (str(data['power']), str(data['toughness'])))
            self.assertEqual(['G'], list(data['colors']))
            self.assertIn('squirrel', data['type_line'].casefold())
            self.assertEqual('A', squirrel.controller)
        return squirrels

    def test_cast_aura_creates_an_ordinary_squirrel_without_counting_itself(self):
        game = self.session(1221001)
        body = self.attacker(game)
        aura = self.add(game.engine, 'Animal Friend', zone='hand')
        self.ready(game, {'C': 1, 'G': 1})
        self.assert_closed(game, aura)
        self.attach_cast(game, aura, body)
        self.attack_for(game, 'A', [(body, 'B')])
        item, = self.attached_attack_items(game)
        binding = item.context[ATTACK_ATTACHMENT_CONTEXT]
        self.assertEqual(body.logical_object_id, binding['attacker']['logical_object_id'])
        self.assertEqual(aura.logical_object_id, binding['grantor']['logical_object_id'])
        self.assertFalse(item.targets)
        game = self.replay(game, load=True)
        self.settle(game)
        squirrel, = self.squirrels(game)
        self.assertFalse(squirrel.counters)
        self.private(game)
        self.replay(game, load=True)

    def test_each_grant_survives_and_excludes_only_its_own_aura_after_removal(self):
        game = self.session(1221002)
        body = self.attacker(game)
        removed = self.add(game.engine, 'Animal Friend', ref='removed-grantor')
        remaining = self.add(game.engine, 'Animal Friend', ref='remaining-grantor')
        equipment = self.add(game.engine, 'Bonesplitter')
        resonator = self.add(game.engine, 'Strionic Resonator')
        disenchant = self.add(game.engine, 'Disenchant', seat='B', zone='hand')
        for seat in 'AB':
            self.add(game.engine, 'Plains', seat=seat, ref=f'first-plains-{seat}')
            self.add(game.engine, 'Plains', seat=seat, ref=f'second-plains-{seat}')
        for attachment in (removed, remaining, equipment):
            self.attach_fixture(game, attachment, body)
        self.ready(game, {})
        self.attack(game, [(body, 'B')])
        grants = self.attached_attack_items(game)
        self.assertEqual({removed.object_id, remaining.object_id},
                         {item.context[ATTACK_ATTACHMENT_CONTEXT]['grantor']['object_id'] for item in grants})
        self.assertEqual(2, len(grants))
        self.cast(game, 'B', disenchant, [removed.ref])
        self.resolve_top(game)
        self.assertEqual('graveyard', game.state.cards[removed.object_id].zone)
        self.assertTrue(all(item.context[ATTACK_ATTACHMENT_CONTEXT]['last_known'] is None for item in grants))
        original = next(item for item in grants
                        if item.context[ATTACK_ATTACHMENT_CONTEXT]['grantor']['object_id'] == removed.object_id)
        self.activate(game, 'A', resonator, [original.ref])
        self.resolve_top(game)
        copied = game.state.stack[-1]
        self.assertEqual('triggered_ability', copied.kind)
        self.assertEqual(original.ref, copied.context['copied_from_stack'])
        self.assertEqual(original.context[ATTACK_ATTACHMENT_CONTEXT], copied.context[ATTACK_ATTACHMENT_CONTEXT])
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual([1, 2, 2], sorted(card.counters['+1/+1'] for card in self.squirrels(game)))
        self.private(game)
        self.replay(game, load=True)

    def test_original_attacker_lki_and_actual_token_replacements_after_one_one_entry(self):
        game = self.session(1221003)
        body = self.attacker(game, 'Centaur Courser')
        aura = self.add(game.engine, 'Animal Friend')
        equipment = self.add(game.engine, 'Bonesplitter', ref='remaining-equipment')
        gone = self.add(game.engine, 'Bonesplitter', ref='destroyed-equipment')
        self.add(game.engine, 'Doubling Season')
        observer = self.add(game.engine, 'Generic Small Entry Observer')
        blink = self.add(game.engine, 'Flicker of Fate', zone='hand')
        disenchant = self.add(game.engine, 'Disenchant', seat='B', zone='hand')
        for seat in 'AB':
            self.add(game.engine, 'Plains', seat=seat, ref=f'first-plains-{seat}')
            self.add(game.engine, 'Plains', seat=seat, ref=f'second-plains-{seat}')
        for attachment in (aura, equipment, gone):
            self.attach_fixture(game, attachment, body)
        self.ready(game, {})
        self.attack_for(game, 'A', [(body, 'B')])
        original = body.logical_object_id
        self.cast(game, 'B', disenchant, [gone.ref])
        self.resolve_top(game)
        self.cast(game, 'A', blink, [body.ref])
        self.resolve_top(game)
        current = game.state.cards[body.object_id]
        self.assertEqual('battlefield', current.zone)
        self.assertNotEqual(original, current.logical_object_id)
        self.assertFalse(current.attachments)
        trigger, = self.attached_attack_items(game)
        pinned = trigger.context[ATTACK_ATTACHMENT_CONTEXT]['last_known']
        self.assertEqual({aura.object_id, equipment.object_id}, {row['object_id'] for row in pinned})
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual([2, 2], sorted(card.counters['+1/+1'] for card in self.squirrels(game)))
        if game.state.pending_decision.kind == 'trigger.order':
            refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
            self.assertEqual(2, len(refs))
            result = game.act('pilot:A', {'action_id': 'order', 'triggers': refs})
            self.assertTrue(result.ok, result.summary)
        entry_triggers = [item for item in game.state.stack if item.source_object_id == observer.object_id]
        self.assertEqual(2, len(entry_triggers), 'Entry observer sees power 1 before counters make it 3')
        self.private(game)
        self.replay(game, load=True)

    def test_closed_provider_grammar_rejects_foreign_name_and_wrong_trigger(self):
        card = self.db.lookup('Animal Friend', fuzzy=False)
        mutations = (
            card.oracle_text.replace('other than Animal Friend', 'other than Bonesplitter'),
            card.oracle_text.replace('this creature attacks', 'this creature blocks'),
            card.oracle_text.replace('1/1 green Squirrel', '2/2 green Squirrel'),
        )
        for text in mutations:
            result = compile_oracle_card(replace(card, oracle_text=text),
                capability_registry=self.registry, capability_profile='commander_review')
            self.assertTrue(result.material_residuals, text)
        game = self.session(1221005)
        aura = self.add(game.engine, 'Animal Friend', zone='hand')
        program, = (program for program in game.engine.semantics.programs_for_oracle(aura.oracle_id)
                    if program.event == 'creature.attacks')
        without_grant = dict(program.provenance)
        del without_grant['granted_only']
        for mutated in (replace(program, event_condition=None), replace(program, provenance=without_grant)):
            binding = bind_semantic_program_runtime(
                mutated, capability_registry=self.registry, profile='commander_review',
            )
            self.assertFalse(binding['strict'])
        dependencies = tuple(cap for cap in program.capability_dependencies
                             if cap != ATTACHMENT_COUNT_COUNTER_CAPABILITY)
        reduced = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile='commander_review').to_dict())
        binding = bind_semantic_program_runtime(
            reduced, capability_registry=self.registry, profile='commander_review',
        )
        self.assertIn('capability:undeclared_runtime_dependency:' + ATTACHMENT_COUNT_COUNTER_CAPABILITY,
                      binding['blockers'])

    def test_phased_attacker_uses_its_last_observable_attachments(self):
        game = self.session(1221004)
        body = self.attacker(game, 'Blink Dog')
        aura = self.add(game.engine, 'Animal Friend')
        equipment = self.add(game.engine, 'Bonesplitter')
        for index in range(4):
            self.add(game.engine, 'Plains', ref=f'phase-payment-{index}')
        for attachment in (aura, equipment):
            self.attach_fixture(game, attachment, body)
        self.ready(game, {})
        self.attack_for(game, 'A', [(body, 'B')])
        self.activate(game, 'A', body)
        self.resolve_top(game)
        self.assertTrue(game.state.cards[body.object_id].phased_out)
        trigger, = self.attached_attack_items(game)
        pinned = trigger.context[ATTACK_ATTACHMENT_CONTEXT]['last_known']
        self.assertEqual({aura.object_id, equipment.object_id}, {row['object_id'] for row in pinned})
        game = self.replay(game, load=True)
        self.settle(game)
        squirrel, = self.squirrels(game)
        self.assertEqual({'+1/+1': 1}, dict(squirrel.counters))
        self.replay(game, load=True)

    def _communicator_game(self, seed):
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry

        if "db" not in self.__dict__:
            self.db = CardDatabase(resolve_pinned_card_db())
            self.addCleanup(self.db.close)
            commander = "Isamaru, Hound of Konda"
            self.deck = DeckDefinition("Equipment grant", [
                DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
            ], [commander])
        game = self.session(seed)
        for oid in tuple(game.state.players["A"].zones["hand"]):
            game.engine.move_card(oid, "library", log=False)
        return game

    def _communicator_scene(self, seed, others=1, *, grants=1, provider="A"):
        game = self._communicator_game(seed)
        attacker = self.attacker(game)
        hosts = [self.add(game.engine, "Grizzly Bears", ref=f"other-{i}") for i in range(others)]
        equipment = []
        for index, host in enumerate([attacker] * grants + hosts):
            source = self.add(game.engine, COMMUNICATOR, seat=provider, ref=f"instrument-{index}")
            self.attach_fixture(game, source, host)
            equipment.append(source)
        self.assert_closed(game, equipment[0])
        return game, attacker, hosts, equipment

    def _land_choice(self, game, maximum):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        schema = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
        self.assertEqual(("cards", 0, maximum, True),
                         (schema["field"], schema["minimum"], schema["maximum"], schema["optional"]))
        return set(schema["legal_refs"])

    def _drawn(self, game, seat="A"):
        return game.state.players[seat].stats.get("cards_drawn_by_turn", {}).get(str(game.state.turn_sequence), 0)

    def test_communicator_registration_requires_the_grant_child_and_complete_bound_sequence(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.preflight import semantic_preflight
        from quorune.deck import DeckDefinition, DeckEntry

        game = self._communicator_game(6121100)
        card = self.add(game.engine, COMMUNICATOR, zone="hand")
        record = self.db.lookup(COMMUNICATOR, fuzzy=False)
        self.assertEqual(("d5560aaa-7459-498f-b3c5-e096d8c75b51", "{3}", "Artifact — Communicator Equipment"),
                         (record.oracle_id, record.mana_cost, record.type_line))
        self.assertFalse(record.colors)
        self.assertIn("The value of X in the granted ability is calculated only once, as the ability resolves.",
                      {r.comment for r in self.db.rulings(record)})
        row, = semantic_preflight(self.db, DeckDefinition("Communicator", [DeckEntry(COMMUNICATOR)], []))["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])
        self.assert_closed(game, card)
        exact = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", exact.status, exact.material_residuals)
        nodes = [node for face in exact.faces for node in face.nodes]
        self.assertEqual([1, 2, 2, 3], [n.span.line for n in nodes])
        self.assertEqual(["static_ability", "granted_triggered_ability"], [n.kind for n in nodes[1:3]])
        full = compile_best_available_card_program(
            self.db, record, semantic_registry=game.engine.semantics,
            capability_registry=self.registry, capability_profile="commander_review",
        )
        registered = {p.key for p in game.engine.semantics.programs_for_oracle(record.oracle_id)}
        self.assertEqual(registered, {p.key for p in full.abilities})
        self.assertEqual({"ability:catalog:front:ab3", "static:front:n3", "trigger:front:n1",
                          "static:front:n2", "trigger:front:n2:granted"}, {p.ability_id for p in full.abilities})
        child, = (p for p in full.abilities if p.event == "creature.attacks")
        self.assertIs(child.provenance["granted_only"], True)
        self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, child.event_condition)
        draw, offer = child.effects
        self.assertEqual(("draw", "put_cards_from_hand"), (draw["op"], offer["op"]))
        selection = offer["selection"]
        self.assertIs(selection["tapped"], True)
        self.assertEqual(["land"], list(selection["query"]["types_all"]))
        for missing in ("static:front:n2", child.ability_id):
            reduced = type(full).create(
                compiler_version=full.compiler_version, oracle_id=full.oracle_id, card_name=full.card_name,
                faces=full.faces, oracle_source_hash=full.oracle_source_hash, rulings_source_hash=full.rulings_source_hash,
                abilities=tuple(p for p in full.abilities if p.ability_id != missing), provenance=full.provenance,
            )
            binding = bind_card_program_runtime(reduced, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict_capability_ready"])
            self.assertIn("incomplete_communicator_attack_grant", binding["blockers"])
        for dependency in ("equipment.grant.attack_draw_and_lands_by_communicators",
                           "continuous.attached.fixed_characteristics", "zone.move.private_hand_collection",
                           "zone.move.fixed_private_hand_choice", "zone.change.destination_replacement",
                           "zone.entry.tapped_state", "zone.draw.library_to_hand"):
            self.assertIn(dependency, child.capability_dependencies)
            kept = tuple(dep for dep in child.capability_dependencies if dep != dependency)
            reduced = replace(child, capability_dependencies=kept,
                              capability_closure=self.registry.closure(kept, profile="commander_review").to_dict())
            binding = bind_semantic_program_runtime(reduced, capability_registry=self.registry, profile="commander_review")
            self.assertIn("capability:undeclared_runtime_dependency:" + dependency, binding["blockers"])
        for mutant in (replace(child, event_condition=None),
                       replace(child, provenance={**child.provenance, "granted_only": False}),
                       replace(child, effects=[offer, draw]), replace(child, effects=[draw]),
                       replace(child, effects=[{**draw, "count": "$x"}, offer]),
                       replace(child, effects=[{**draw, "optional": True}, offer]),
                       replace(child, effects=[draw, {**offer, "selection": {**selection, "maximum": 2}}]),
                       replace(child, effects=[draw, {**offer, "selection": {**selection, "tapped": False}}])):
            self.assertFalse(bind_semantic_program_runtime(
                mutant, capability_registry=self.registry, profile="commander_review",
            )["strict"])
        for before, after in (("other creatures", "creatures"), ("this creature attacks", "this creature blocks"),
                              ("up to X", "up to three"), ("battlefield tapped", "battlefield")):
            changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
            result = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
            self.assertTrue(result.material_residuals, changed.oracle_text)

    def test_communicator_omitting_host_count_suppresses_draw_and_land_choice_then_restores(self):
        from unittest.mock import patch
        from quorune.record import authoritative_state_hash
        from quorune.rules import communicator_attack

        game, attacker, _, _ = self._communicator_scene(6121190, others=2)
        lands = [self.add(game.engine, name, zone="library", ref=f"attack-land-{index}")
                 for index, name in enumerate(("Forest", "Island"))]
        self.ready(game, {})
        self.attack(game, [(attacker, "B")])
        self.assertEqual(1, self.trigger_count(game, attacker))
        initial = self._drawn(game)
        omitted = self.replay(game, load=True)
        restored = self.replay(game, load=True)

        def resolve_and_choose(session):
            self.assertEqual({land.ref for land in lands}, self._land_choice(session, 2))
            self.assertEqual(initial + 2, self._drawn(session))
            self.private(session)
            self.choose_as(session, "A", cards=[lands[0].ref])
            self.assertIsNone(self.resolve(session))
            moved, held = (session.state.cards[land.object_id] for land in lands)
            self.assertEqual(("battlefield", True, "hand"), (moved.zone, moved.tapped, held.zone))
            return authoritative_state_hash(session.state)

        expected = resolve_and_choose(game)
        # Leave the trigger and its two instructions in place but lose the qualifying hosts.
        with patch.object(communicator_attack, "_count_other_hosts", return_value=0) as missing_count:
            self.assertIsNone(self.resolve(omitted))
            missing_count.assert_called_once()
            self.assertEqual("A", missing_count.call_args.args[1])
        self.assertFalse(omitted.state.stack)
        self.assertEqual(initial, self._drawn(omitted))
        self.assertEqual(["library", "library"], [omitted.state.cards[land.object_id].zone for land in lands])
        self.assertNotEqual(expected, authoritative_state_hash(omitted.state))
        self.assertEqual(expected, resolve_and_choose(restored))
        self.replay(restored, load=True)

    def test_communicator_verified_grant_withdrawals_are_distinct_from_copy_and_equip(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from common import ROOT, resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.rules.capabilities import DEFAULT_CAPABILITY_REGISTRY, read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        with CardDatabase(resolve_pinned_card_db()) as db:
            card = db.lookup(COMMUNICATOR, fuzzy=False)
        grant = "equipment.grant.attack_draw_and_lands_by_communicators"
        suppliers = {
            "attachment.aura.typed_restriction", "continuous.attached.fixed_characteristics",
            "trigger.placement.apnap", "zone.change.destination_replacement", "zone.draw.library_to_hand",
            "zone.entry.tapped_state", "zone.move.fixed_private_hand_choice", "zone.move.private_hand_collection",
        }
        siblings = {"stack.copy.cast_event_spell": 1, "attachment.equip.fixed_mana": 3}
        self.assertEqual(suppliers, set(self.registry.capability(grant)["dependencies"]))
        raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        tests = set(discover_tests(ROOT).values())

        def compile_with(registry):
            return compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")

        original = compile_with(self.registry)
        self.assertEqual("exact", original.status, original.material_residuals)
        for dependency in sorted({grant, *suppliers, *siblings}):
            with self.subTest(withdrawn=dependency):
                changed = deepcopy(raw)
                row = next(r for r in changed["capabilities"] if r["id"] == dependency)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Withhold one equipment authority"],
                           dependency_fail_closed_status="not_run")
                denied = build_verified_capability_registry(
                    changed, declaration_source=declarations, discovered_test_ids=tests,
                )
                ir = compile_with(denied)
                self.assertNotEqual("exact", ir.status)
                marker = f"status:{dependency}:blocked"
                blocked_lines = {r.span.line for r in ir.material_residuals if any(marker in b for b in r.blockers)}
                self.assertIn(siblings.get(dependency, 2), blocked_lines, ir.material_residuals)
                self.assertFalse(any("evidence_index:unverified" in b
                                     for r in ir.material_residuals for b in r.blockers))
                if dependency in siblings:
                    self.assertTrue(denied.closure((grant,), profile="commander_review").trusted)
                    self.assertEqual(["static_ability", "granted_triggered_ability"],
                                     [n.kind for n in ir.faces[0].nodes if n.span.line == 2 and n.exact])
                elif dependency == grant:
                    self.assertEqual({1, 3}, {n.span.line for n in ir.faces[0].nodes if n.exact})
        self.assertEqual(original.semantic_hash, compile_with(self.registry).semantic_hash)

    def test_communicator_cast_trigger_copies_the_original_spell_without_recasting(self):
        game = self._communicator_game(6121101)
        spell = self.add(game.engine, COMMUNICATOR, zone="hand")
        self.add(game.engine, "Parallel Lives")
        self.ready(game, {"C": 3})
        self.cast(game, "A", spell)
        original, trigger = game.state.stack
        self.assertEqual((spell.object_id, "triggered_ability", "spell.cast", "A"),
                         (original.card_object_id, trigger.kind, trigger.context["event"], trigger.controller))
        self.assertFalse(trigger.targets)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(2, len(game.state.stack))
        self.assertEqual(original.ref, game.state.stack[0].ref)
        self.assertEqual(("spell_copy", "A"), (game.state.stack[-1].kind, game.state.stack[-1].controller))
        self.resolve_top(game)
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        copy, = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual(("token", "A", None), (copy.object_kind, copy.controller, copy.attached_to))
        self.assertEqual({"communicator", "equipment"}, game.engine._effective_type_parts(copy)[1])
        self.assertIsNone(self.resolve(game))
        permanent = game.state.cards[spell.object_id]
        self.assertEqual(("battlefield", None), (permanent.zone, permanent.attached_to))
        self.assertNotEqual(copy.zone_timestamp, permanent.zone_timestamp)
        self.assertEqual(1, sum(c.is_token for c in game.state.cards.values()))
        self.replay(game, load=True)

    def test_communicator_counter_windows_and_direct_entry_keep_the_two_spells_independent(self):
        for index, (target, original_zone, tokens) in enumerate((
                ("cast trigger", "battlefield", 0), ("original", "graveyard", 1),
                ("copy", "battlefield", 0), ("direct entry", "battlefield", 0))):
            with self.subTest(target=target):
                game = self._communicator_game(6121110 + index)
                direct = target == "direct entry"
                original = self.add(game.engine, COMMUNICATOR, zone="graveyard" if direct else "hand")
                if direct:
                    returner = self.add(game.engine, "Refurbish", zone="hand")
                    self.ready(game, {"C": 3, "W": 1})
                    self.cast(game, "A", returner, [original.ref])
                    self.resolve_top(game)
                    self.assertFalse(game.state.stack)
                else:
                    answer = self.add(game.engine, "Stifle" if target == "cast trigger" else "Counterspell",
                                      seat="B", zone="hand")
                    game.state.players["B"].mana_pool["U"] = 2
                    self.ready(game, {"C": 3})
                    self.cast(game, "A", original)
                    if target == "copy":
                        self.resolve_top(game)
                        self.assertEqual("spell_copy", game.state.stack[-1].kind)
                    self.cast(game, "B", answer, [game.state.stack[0 if target == "original" else -1].ref])
                    self.resolve_top(game)
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                self.assertEqual(original_zone, game.state.cards[original.object_id].zone)
                self.assertEqual(tokens, sum(c.is_token and c.zone == "battlefield" for c in game.state.cards.values()))
                self.replay(game, load=True)

    def test_communicator_token_and_original_equip_independently_and_revalidate_targets(self):
        game = self._communicator_game(6121120)
        source = self.add(game.engine, COMMUNICATOR, zone="hand")
        first = self.attacker(game)
        other = self.add(game.engine, "Grizzly Bears", ref="second-recipient")
        victim = self.add(game.engine, "Grizzly Bears", ref="lost-recipient")
        opponent = self.add(game.engine, "Grizzly Bears", seat="B", ref="their-recipient")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        self.ready(game, {"C": 7})
        self.cast_for(game, "A", source, reserve={"C": 4})
        self.assertIsNone(self.resolve(game))
        token, = [c for c in game.state.cards.values() if c.is_token]
        self.priority(game, "A")

        def command(gear, target):
            current = game.state.cards[gear.object_id]
            equip, = (a for a in game.engine._activated_abilities(current) if a.builtin_semantic_key == "builtin:equip")
            return {"action_id": f"activate:{current.ref}:{equip.ability_id}", "pay": "auto", "targets": [target.ref]}

        reject(self, game, "pilot:B", command(source, first))
        reject(self, game, "pilot:A", command(source, opponent))
        self.activate(game, "A", source, [first.ref])
        self.assertEqual(3, game.state.players["A"].mana_pool["C"])
        self.assertIsNone(game.state.cards[source.object_id].attached_to)
        self.priority(game, "A")
        reject(self, game, "pilot:A", command(token, other))
        self.assertIsNone(self.resolve(game))
        self.activate(game, "A", token, [other.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((first.object_id, other.object_id),
                         tuple(game.state.cards[g.object_id].attached_to for g in (source, token)))
        self.activate(game, "A", source, [victim.ref])
        self.cast(game, "B", bounce, [victim.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[victim.object_id].zone)
        self.assertEqual(first.object_id, game.state.cards[source.object_id].attached_to)
        self.activate(game, "A", token, [first.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(first.object_id, game.state.cards[token.object_id].attached_to)
        self.assertFalse(game.state.cards[other.object_id].attachments)
        self.priority(game, "A")
        reject(self, game, "pilot:A", command(source, other))
        self.attack(game, [(first, "B")])
        self.assertEqual(2, self.trigger_count(game, first))
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_communicator_attack_belongs_to_the_recipient_and_stacks_per_attachment(self):
        game, attacker, hosts, gear = self._communicator_scene(6121130, grants=2, provider="B")
        walker = self.add(game.engine, "Chandra Nalaar", seat="C")
        walker.counters["loyalty"] = 6
        destroy = self.add(game.engine, "Disenchant", seat="C", zone="hand")
        self.add(game.engine, "Plains", seat="C", ref="answer-white")
        self.add(game.engine, "Plains", seat="C", ref="answer-generic")
        self.ready(game, {})
        self.attack(game, [(attacker, walker.ref)])
        self.assertEqual(2, len(game.state.stack))
        self.assertEqual(2, len({i.stack_id for i in game.state.stack}))
        self.assertEqual(1, len({i.semantic_key for i in game.state.stack}))
        self.assertTrue(all(i.controller == "A" and i.source_object_id == attacker.object_id and not i.targets
                            for i in game.state.stack))
        self.assertTrue(all(game.state.cards[g.object_id].controller == "B" for g in gear))
        before = self._drawn(game)
        foreign = self._drawn(game, "B")
        self._land_choice(game, 1)
        self.choose_as(game, "A", cards=[])
        self.assertEqual(1, self.trigger_count(game, attacker))
        self.cast(game, "C", destroy, [gear[-1].ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[hosts[0].object_id].attachments)
        self.assertEqual(before + 1, self._drawn(game))
        self.assertEqual(foreign, self._drawn(game, "B"))
        self.private(game)
        self.replay(game, load=True)

        game, attacker, _, _ = self._communicator_scene(6121131)
        self.add(game.engine, "Dress Down")
        self.ready(game, {})
        self.attack(game, [(attacker, "B")])
        self.assertEqual(0, self.trigger_count(game, attacker))
        self.replay(game, load=True)

        game, _, _, _ = self._communicator_scene(6121132)
        boar = self.attacker(game, "Ilharg, the Raze-Boar")
        entering = self.add(game.engine, "Grizzly Bears", zone="hand", ref="attacking-entrant")
        self.ready(game, {})
        self.attack(game, [(boar, "B")])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.choose_as(game, "A", card=entering.ref)
        self.choose_as(game, "A", choice="C")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("C", game.state.combat.attackers[entering.object_id])
        self.assertFalse(self.trigger_count(game, entering))
        self.replay(game, load=True)

    def test_communicator_trigger_survives_detachment_and_rechecks_other_current_hosts(self):
        game, attacker, others, gear = self._communicator_scene(6121140, others=2)
        duplicate = self.add(game.engine, COMMUNICATOR, ref="extra-on-same-host")
        self.attach_fixture(game, duplicate, others[0])
        foreign = self.add(game.engine, "Grizzly Bears", seat="C", ref="their-bear")
        self.attach_fixture(game, self.add(game.engine, COMMUNICATOR, ref="their-equipment"), foreign)
        self.add(game.engine, COMMUNICATOR, ref="unattached-equipment")
        self.attach_fixture(game, self.add(game.engine, "Bonesplitter"), attacker)
        destroy = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        gone = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        for seat, name in (("B", "Plains"), ("B", "Wastes"), ("C", "Island")):
            self.add(game.engine, name, seat=seat)
        self.ready(game, {})
        self.attack(game, [(attacker, "B")])
        self.assertEqual(1, self.trigger_count(game, attacker))
        self.cast(game, "B", destroy, [gear[0].ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[gear[0].object_id].zone)
        self.cast(game, "C", gone, [others[1].ref])
        self.resolve_top(game)
        self.assertIsNone(game.state.cards[gear[-1].object_id].attached_to)
        game = self.replay(game, load=True)
        before = self._drawn(game)
        self._land_choice(game, 1)
        self.assertEqual(before + 1, self._drawn(game))
        self.choose_as(game, "A", cards=[])
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

        game, attacker, _, equipment = self._communicator_scene(6121141)
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        attach = self.add(game.engine, "Magnetic Theft", seat="B", zone="hand")
        self.add(game.engine, "Mountain", seat="B")
        self.add(game.engine, "Plains")
        self.ready(game, {})
        self.attack(game, [(attacker, "D")])
        identity = game.state.cards[attacker.object_id].logical_object_id
        self.cast(game, "A", blink, [attacker.ref])
        self.resolve_top(game)
        returned = game.state.cards[attacker.object_id]
        self.assertNotEqual(identity, returned.logical_object_id)
        self.assertFalse(returned.attachments)
        self.priority(game, "B")
        result = game.act("pilot:B", {"action_id": "cast:" + attach.ref, "pay": "auto",
                          "targets": {"target_0": [equipment[0].ref], "target_1": [returned.ref]}})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertEqual(returned.object_id, game.state.cards[equipment[0].object_id].attached_to)
        self._land_choice(game, 2)
        self.choose_as(game, "A", cards=[])
        self.replay(game, load=True)

        game, attacker, _, _ = self._communicator_scene(6121142, others=0)
        borrowed = self.add(game.engine, "Grizzly Bears", seat="B", ref="borrowed-host")
        grant = self.add(game.engine, COMMUNICATOR, seat="B", ref="foreign-instrument")
        self.attach_fixture(game, grant, borrowed)
        phase = self.add(game.engine, "Blink Dog")
        self.attach_fixture(game, self.add(game.engine, COMMUNICATOR, ref="phasing-instrument"), phase)
        borrow = self.add(game.engine, "Act of Treason", zone="hand")
        raise_alarm = self.add(game.engine, "Raise the Alarm", zone="hand")
        spare = self.add(game.engine, COMMUNICATOR, ref="spare")
        for index in range(4):
            self.add(game.engine, "Plains", ref=f"dog-cost-{index}")
        self.ready(game, {"C": 4, "R": 1, "W": 1})
        self.cast_for(game, "A", borrow, [borrowed.ref], reserve={"C": 2, "W": 1})
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", raise_alarm, reserve={"C": 1})
        self.assertIsNone(self.resolve(game))
        token = next(c for c in game.state.cards.values() if c.is_token)
        self.activate(game, "A", spare, [token.ref])
        self.assertIsNone(self.resolve(game))
        self.attack(game, [(attacker, "C")])
        self.activate(game, "A", phase)
        self.resolve_top(game)
        self.assertTrue(game.state.cards[phase.object_id].phased_out)
        self.assertEqual(("A", "B"), (game.state.cards[borrowed.object_id].controller,
                                      game.state.cards[grant.object_id].controller))
        self._land_choice(game, 2)
        self.choose_as(game, "A", cards=[])
        self.replay(game, load=True)

    def test_communicator_count_is_frozen_through_replaced_draw_and_private_replay(self):
        game, attacker, hosts, _ = self._communicator_scene(6121150, others=2)
        self.add(game.engine, "Abundance")
        first = self.add(game.engine, "Forest", zone="library", ref="replaced-hand-land")
        next_land = self.add(game.engine, "Island", zone="library", ref="revealed-land")
        held = self.add(game.engine, "Plains", zone="hand", ref="unrevealed-held-land")
        self.ready(game, {})
        self.attack(game, [(attacker, "C")])
        before = self._drawn(game)
        self.assertEqual("draw.replacement", self.resolve(game).kind)
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        replacement, = [option["id"] for option in options if option["id"] != "draw"]
        self.choose_as(game, "A", choice=replacement)
        self.assertEqual("draw.library_kind", game.state.pending_decision.kind)
        self.choose_as(game, "A", category="land")
        self.assertEqual("hand", game.state.cards[next_land.object_id].zone)
        self.assertEqual("draw.replacement", game.state.pending_decision.kind)
        self.assertEqual(before, self._drawn(game))
        # An isolated saved-state perturbation distinguishes a frozen count from a live recount.
        changed = self.replay(game, load=True)
        changed.engine.move_card(hosts[0].object_id, "hand", semantic_events=False, log=False)
        self.choose_as(changed, "A", choice="draw")
        self.assertIn(first.ref, self._land_choice(changed, 2))
        game = self.replay(game, load=True)
        self.choose_as(game, "A", choice="draw")
        self.assertEqual({held.ref, first.ref, next_land.ref}, self._land_choice(game, 2))
        self.assertEqual(before + 1, self._drawn(game))
        for seat in "BCD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(first.ref, packet)
            self.assertNotIn(held.ref, packet)
        game = self.replay(game, load=True)
        self.choose_as(game, "A", cards=[held.ref, first.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[next_land.object_id].zone)
        self.assertTrue(all(game.state.cards[c.object_id].tapped for c in (held, first)))
        self.replay(game, load=True)

        game, attacker, _, _ = self._communicator_scene(6121151)
        self.add(game.engine, "Thought Reflection")
        self.ready(game, {})
        self.attack(game, [(attacker, "B")])
        before = self._drawn(game)
        legal = self._land_choice(game, 1)
        self.assertEqual(2, len(legal))
        self.assertEqual(before + 2, self._drawn(game))
        reject(self, game, "pilot:A", {"action_id": "choose", "cards": sorted(legal)})
        self.choose_as(game, "A", cards=[])
        self.replay(game, load=True)

    def test_communicator_private_hand_selection_after_draw_is_bounded_and_atomic(self):
        game, attacker, _, _ = self._communicator_scene(6121160)
        held = self.add(game.engine, "Plains", zone="hand", ref="land-in-hand")
        drawn = self.add(game.engine, "Dryad Arbor", zone="library", ref="new-land-creature")
        back = self.add(game.engine, "Bala Ged Recovery // Bala Ged Sanctuary", zone="hand")
        foreign = self.add(game.engine, "Island", zone="hand", seat="B", ref="foreign-land")
        self.ready(game, {})
        self.attack(game, [(attacker, "B")])
        self.assertEqual({held.ref, drawn.ref}, self._land_choice(game, 1))
        for seat in "BCD":
            view = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(view["decision"])
            self.assertNotIn(held.ref, json.dumps(view))
            self.assertNotIn(drawn.ref, json.dumps(view))
        for seat, refs in (("B", [held.ref]), ("A", [back.ref]), ("A", [foreign.ref]),
                           ("A", [held.ref, held.ref]), ("A", [held.ref, drawn.ref])):
            reject(self, game, "pilot:" + seat, {"action_id": "choose", "cards": refs})
        stale = self.replay(game, load=True)
        stale.engine.move_card(held.object_id, "library", log=False)
        stale.engine.move_card(held.object_id, "hand", log=False)
        self.assertNotEqual(held.logical_object_id, stale.state.cards[held.object_id].logical_object_id)
        reject(self, stale, "pilot:A", {"action_id": "choose", "cards": [held.ref]})
        self.choose_as(game, "A", cards=[drawn.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[held.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[drawn.object_id].zone)
        self.assertTrue(game.state.cards[drawn.object_id].tapped)
        self.replay(game, load=True)

    def test_communicator_enters_selected_lands_together_with_replacements_and_replay(self):
        game, attacker, _, _ = self._communicator_scene(6121170, others=2)
        for name in ("Field of the Dead", "Mountain", "Swamp", "Island", "Forest"):
            self.add(game.engine, name)
        first = self.add(game.engine, "Blood Crypt", zone="hand", ref="first-entry")
        second = self.add(game.engine, "Breeding Pool", zone="hand", ref="second-entry")
        game.state.players["A"].land_plays_remaining = 0
        self.ready(game, {})
        self.attack(game, [(attacker, "B")])
        self._land_choice(game, 2)
        group = (first, second)
        before = game.state.players["A"].life
        self.choose_as(game, "A", cards=[second.ref, first.ref])
        for pay in (True, False):
            self.assertEqual("semantic.choice", game.state.pending_decision.kind)
            self.assertTrue(all(game.state.cards[c.object_id].zone == "hand" for c in group))
            self.assertEqual(before, game.state.players["A"].life)
            for seat in "BCD":
                self.assertNotIn(first.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
            game = self.replay(game, load=True)
            self.choose_as(game, "A", pay=pay)
        self.assertEqual("trigger.order", self.resolve(game).kind)
        refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
        self.assertEqual(2, len(refs))
        result = game.act("pilot:A", {"action_id": "order", "triggers": refs})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, sum(c.printed_name == "Zombie Token" for c in game.state.cards.values()))
        self.assertEqual(before - 2, game.state.players["A"].life)
        self.assertEqual(0, game.state.players["A"].land_plays_remaining)
        self.assertEqual(1, len({game.state.cards[c.object_id].zone_timestamp for c in group}))
        for c in group:
            entered = game.state.cards[c.object_id]
            self.assertEqual(("battlefield", "A", True), (entered.zone, entered.controller, entered.tapped))
        self.replay(game, load=True)

        game, attacker, _, _ = self._communicator_scene(6121171, others=2)
        vesuva = self.add(game.engine, "Vesuva", zone="hand")
        other = self.add(game.engine, "Forest", zone="hand", ref="another-land")
        model = self.add(game.engine, "Island", seat="B", ref="island-model")
        self.ready(game, {})
        self.attack(game, [(attacker, "B")])
        self._land_choice(game, 2)
        self.choose_as(game, "A", cards=[vesuva.ref, other.ref])
        self.assertEqual("replacement.order", self.resolve(game).kind)
        self.assertEqual(["hand", "hand"], [game.state.cards[c.object_id].zone for c in (vesuva, other)])
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        copy = next(row["id"] for row in options if model.ref in row["id"] and not row.get("decline"))
        self.choose_as(game, "A", replacement=copy)
        self.assertIsNone(self.resolve(game))
        left, right = [game.state.cards[c.object_id] for c in (vesuva, other)]
        self.assertEqual(left.zone_timestamp, right.zone_timestamp)
        self.assertIn("island", game.engine._effective_type_parts(left)[1])
        self.assertTrue(left.tapped and right.tapped)
        self.replay(game, load=True)

    def test_communicator_zero_no_land_and_empty_library_keep_normal_draw_semantics(self):
        for index, case in enumerate(("zero", "nonland", "empty", "prevented")):
            with self.subTest(case=case):
                game, attacker, _, _ = self._communicator_scene(6121180 + index, others=int(case != "zero"))
                if case == "zero":
                    self.add(game.engine, "Plains", zone="hand", ref="already-held")
                if case == "nonland":
                    self.add(game.engine, "Grizzly Bears", zone="library", ref="not-a-land")
                if case in {"empty", "prevented"}:
                    for oid in tuple(game.state.players["A"].zones["library"]):
                        game.engine.move_card(oid, "exile", semantic_events=False, log=False)
                if case == "prevented":
                    self.add(game.engine, "Omen Machine")
                    self.add(game.engine, "Forest", zone="hand", ref="prevention-land")
                self.ready(game, {})
                self.attack(game, [(attacker, "B")])
                self.assertEqual(1, self.trigger_count(game, attacker))
                before = self._drawn(game)
                if case == "prevented":
                    self.assertEqual({"prevention-land"}, self._land_choice(game, 1))
                    self.choose_as(game, "A", cards=[])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(case != "empty", game.state.players["A"].in_game)
                if case != "empty":
                    self.assertEqual(before + int(case == "nonland"), self._drawn(game))
                self.replay(game, load=True)
