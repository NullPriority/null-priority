from __future__ import annotations

import unittest
from tests.test_transmute import (
    CardDatabase,
    DeckDefinition,
    DeckEntry,
    Path,
    ROOT,
    authoritative_state_hash,
    bound_witnesses,
    build_fixture_database,
    load_default_capability_registry,
    tempfile,
)


class TransmuteRuntimeTests(unittest.TestCase):
    add=bound_witnesses.BoundEffectProgramRuntimeTests.add

    ready=bound_witnesses.BoundEffectProgramRuntimeTests.ready

    checkpoint=bound_witnesses.BoundEffectProgramRuntimeTests.checkpoint

    resolve=bound_witnesses.BoundEffectProgramRuntimeTests.resolve

    replay=bound_witnesses.BoundEffectProgramRuntimeTests.replay

    def session(self,seed):
        from quorune.semantics import SemanticRegistry
        from quorune.oracle_ir import register_generated_programs
        session=bound_witnesses.BoundEffectProgramRuntimeTests.session(self,seed)
        session.engine.semantics=SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(self.db,session.engine.semantics,tuple(self.db.iter_cards()),
            trust_level='provisional',capability_registry=self.registry,capability_profile='commander_review',
            promote_exact_runtime_handlers=True,promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,promote_exact_capability_declarations=True)
        return session

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'transmute.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/transmute-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Generic Transmute Deck',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temporary.cleanup()

    def prepare(self,session,name='Tolaria West'):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        source=self.add(session.engine,name,zone='hand',ref='transmute-source')
        self.ready(session,source,{'U':2,'C':1})
        program=compile_best_available_card_program(self.db,self.db.lookup(name),semantic_registry=session.engine.semantics,
            capability_registry=self.registry,capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        action=next(r for r in actions if r['id'].startswith('activate:'+source.ref+':'))
        return source,action['id']

    def test_transmute_survives_public_zone_changes_without_becoming_activatable(self):
        for index, zone in enumerate(("graveyard", "exile", "battlefield")):
            with self.subTest(zone=zone):
                session = self.session(70253110 + index)
                source, action = self.prepare(session)
                engine = session.engine
                engine.permissions.invalidate_current()
                engine.state.pending_decision = None
                engine.state.priority_passes = []
                engine.move_card(source.object_id, zone, log=False, semantic_events=False)
                current = session.state.cards[source.object_id]
                self.assertEqual(current.zone, zone)
                retained = [
                    ability for ability in engine._activated_abilities(current)
                    if ability.discard_source and ability.sorcery_speed
                ]
                self.assertEqual(len(retained), 1)
                self.assertEqual(retained[0].zones, ("hand",))
                engine._grant_priority("A")
                engine.pump()
                actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                self.assertNotIn(action, {row["id"] for row in actions})
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:A", {"action_id": action, "pay": "auto"}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
