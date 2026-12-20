"""Immutable compiler patterns preserve the ordinary regex API and live inputs."""
from contextlib import redirect_stdout
import io
import re
import unittest
from unittest.mock import patch

from quorune.compiler import regex_working_set as cached


class CompilerRegexWorkingSetTests(unittest.TestCase):
    def setUp(self):
        cached.purge()

    def tearDown(self):
        cached.purge()

    def result(self, match):
        return None if match is None else (match.span(), match.groups(), match.groupdict(), match.lastindex, match.lastgroup)

    def test_string_pattern_matrix_matches_stdlib_results_and_types(self):
        patterns = [r'(?P<head>[A-Z]+)(?: (?P<tail>[0-9]+))?', r'\A.+\Z', r'a.*b', r'(?i)alpha',
                    r'(a)?(b*)', r'[\w\s]+', r'(?P<literal>\{[WUBRG]\})', r'']
        strings = ['', 'ALPHA', 'ALPHA 12', 'alpha', 'a\nb', 'abb', '{U}', 'Æther']
        for pattern in patterns:
            for text in strings:
                for flags in (0,re.I,re.S,re.M,re.ASCII,re.I|re.M):
                    with self.subTest(pattern=pattern,text=text,flags=flags):
                        expected=re.fullmatch(pattern,text,flags)
                        actual=cached.fullmatch(pattern,text,flags)
                        self.assertEqual(self.result(expected),self.result(actual))
                        if actual is not None:self.assertIsInstance(actual,re.Match)
                        compiled=cached.compile(pattern,flags)
                        self.assertIsInstance(compiled,re.Pattern)
                        self.assertEqual((pattern,re.compile(pattern,flags).flags),(compiled.pattern,compiled.flags))

    def test_current_text_is_always_matched_and_match_verdicts_are_not_cached(self):
        self.assertIsNotNone(cached.fullmatch(r'current [0-9]+','current 1'))
        self.assertIsNone(cached.fullmatch(r'current [0-9]+','different 1'))
        self.assertIsNotNone(cached.fullmatch(r'current [0-9]+','current 2'))
        self.assertEqual(1,cached._compiled.cache_info().currsize)

    def test_bytes_and_precompiled_patterns_keep_stdlib_contract(self):
        for pattern,text,flags in [(br'([A-Z]+)',b'ABC',0),(br'([A-Z]+)',b'abc',re.I),
                (re.compile(r'(?P<n>[0-9]+)'),'42',0)]:
            self.assertEqual(self.result(re.fullmatch(pattern,text,flags)),
                             self.result(cached.fullmatch(pattern,text,flags)))
        compiled=re.compile('alpha')
        self.assertIs(compiled,cached.compile(compiled))
        with self.assertRaises(ValueError):cached.compile(compiled,re.I)

    def test_flags_and_pattern_types_have_independent_keys(self):
        self.assertIsNone(cached.fullmatch('alpha','ALPHA'))
        self.assertIsNotNone(cached.fullmatch('alpha','ALPHA',re.I))
        self.assertIsNotNone(cached.fullmatch(b'alpha',b'alpha'))
        self.assertEqual(3,cached._compiled.cache_info().currsize)

    def test_invalid_patterns_and_arguments_preserve_exception_types(self):
        cases=[('(',0),('[',0),(object(),0),([],0),('x','bad'),('x',None)]
        for pattern,flags in cases:
            with self.subTest(pattern=pattern,flags=flags):
                try:re.compile(pattern,flags)
                except Exception as expected:
                    with self.assertRaises(type(expected)):cached.compile(pattern,flags)
                else:self.fail('Boundary must be invalid for stdlib')

    def test_failed_compilations_are_not_retained(self):
        for _ in range(2):
            with self.assertRaises(re.error):cached.compile('(')
        self.assertEqual(0,cached._compiled.cache_info().currsize)
        self.assertEqual(2,cached._compiled.cache_info().misses)

    def test_changed_public_factory_bypasses_cached_stock_patterns_and_recovers(self):
        original=re.compile
        cached.compile('stable')
        with patch.object(re,'compile',side_effect=RuntimeError('factory withdrawn')) as factory:
            for _ in range(2):
                with self.assertRaises(RuntimeError) as failure:cached.compile('stable')
                self.assertEqual('factory withdrawn',str(failure.exception))
            self.assertEqual(2,factory.call_count)
        self.assertEqual(original('stable').pattern,cached.compile('stable').pattern)

    def test_in_place_factory_code_change_cannot_reuse_cached_pattern(self):
        factory=re.compile
        original_code=factory.__code__
        def withdrawn(pattern,flags=0):raise RuntimeError('changed factory code')
        cached.compile('stable')
        try:
            factory.__code__=withdrawn.__code__
            with self.assertRaises(RuntimeError) as failure:cached.compile('stable')
            self.assertEqual('changed factory code',str(failure.exception))
        finally:factory.__code__=original_code
        self.assertEqual('stable',cached.compile('stable').pattern)

    def test_changed_stdlib_entrypoint_remains_live(self):
        cached.compile('stable')
        with patch.object(re,'_compile',side_effect=RuntimeError('entrypoint withdrawn')):
            with self.assertRaises(RuntimeError) as failure:cached.compile('stable')
            self.assertEqual('entrypoint withdrawn',str(failure.exception))
        self.assertEqual('stable',cached.compile('stable').pattern)

    def test_debug_requests_keep_diagnostic_output_and_do_not_enter_working_set(self):
        with redirect_stdout(io.StringIO()) as expected:
            re.compile('alpha',re.DEBUG)
        with redirect_stdout(io.StringIO()) as output:
            cached.compile('alpha',re.DEBUG)
            cached.compile('alpha',re.DEBUG)
        self.assertEqual(expected.getvalue()*2,output.getvalue())
        self.assertEqual(0,cached._compiled.cache_info().currsize)

    def test_template_requests_use_the_ordinary_warning_path(self):
        import warnings
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter('always')
            cached.compile('literal',re.TEMPLATE)
        self.assertTrue(any(w.category is DeprecationWarning for w in seen))
        self.assertEqual(0,cached._compiled.cache_info().currsize)

    def test_capacity_is_bounded_and_purge_releases_both_caches(self):
        for i in range(4120):cached.compile('literal'+str(i))
        self.assertEqual(4096,cached._compiled.cache_info().currsize)
        cached.purge()
        self.assertEqual(0,cached._compiled.cache_info().currsize)
        self.assertFalse(re._cache)
        self.assertFalse(re._cache2)

    def test_ordinary_apis_flags_and_annotations_keep_stdlib_owners(self):
        for name in ('I','IGNORECASE','M','Match','Pattern','escape','findall','finditer','match','search','split','sub','subn'):
            self.assertIs(getattr(re,name),getattr(cached,name),name)
        self.assertEqual(re.sub('alpha','beta','alpha'),cached.sub('alpha','beta','alpha'))
        with self.assertRaises(AttributeError):getattr(cached,'__path__')

    def test_source_reference_scope_prunes_and_restores_matches_exactly(self):
        from quorune.rules.source_references import SourceReferenceSpec

        with cached.source_reference_cache_scope():
            pat_hum = SourceReferenceSpec("Humbling Elder").regex_pattern
            pat_ant = SourceReferenceSpec("Ant-Man, Scott Lang").regex_pattern
            pat_nissa = SourceReferenceSpec("Nissa, Worldsoul Speaker").regex_pattern

            # Case A: absent self-ref prunes to (?!) and reuses compiled entry across cards
            expr_hum = rf"(?P<source>(?:{pat_hum}|this creature)) deals (?P<n>\d+) damage\."
            expr_nissa = rf"(?P<source>(?:{pat_nissa}|this creature)) deals (?P<n>\d+) damage\."
            m1 = cached.fullmatch(expr_hum, "this creature deals 3 damage.", re.I)
            m2 = cached.fullmatch(expr_nissa, "this creature deals 5 damage.", re.I)
            self.assertIsNotNone(m1)
            self.assertIsNotNone(m2)
            self.assertEqual(("this creature", "3"), (m1.group("source"), m1.group("n")))
            self.assertEqual(("this creature", "5"), (m2.group("source"), m2.group("n")))

            # Case B: present self-ref restores exact original text, casing, and spans
            expr_ant = rf"(?P<source>(?:{pat_ant}|this creature)) attacks, put a counter on (?P<target>.+)\."
            text = "ant-man attacks, put a counter on Ant-Man, Scott Lang."
            m = cached.fullmatch(expr_ant, text, re.I)
            self.assertIsNotNone(m)
            self.assertEqual(text, m.group(0))
            self.assertEqual((0, len(text)), m.span(0))
            self.assertEqual("ant-man", m.group("source"))
            self.assertEqual((0, 7), m.span("source"))
            self.assertEqual("Ant-Man, Scott Lang", m.group("target"))
            self.assertEqual(text[m.start("target"):m.end("target")], m.group("target"))
            self.assertEqual({"source": "ant-man", "target": "Ant-Man, Scott Lang"}, m.groupdict())
            self.assertEqual(("ant-man", "Ant-Man, Scott Lang"), m.groups())
            self.assertEqual("ant-man", m["source"])

            # Fail-safe bypasses preserve exact stdlib behavior
            for safe_text, safe_flags in (
                ("Ant-Man attacks\u017f", re.I),
                ("Ant-Man attacks\ue000", re.I),
                ("Instant-Man attacks", re.I),
            ):
                p = rf"(?P<source>{pat_ant}) attacks.*"
                self.assertEqual(
                    self.result(re.fullmatch(p, safe_text, safe_flags)),
                    self.result(cached.fullmatch(p, safe_text, safe_flags)),
                )

            # Lazy compile pattern works for .fullmatch(), .match(), .search()
            lazy = cached.compile(rf"As {pat_hum} enters, choose (?P<choice>.+)\.", re.I)
            ml = lazy.fullmatch("As Humbling Elder enters, choose a color.")
            self.assertIsNotNone(ml)
            self.assertEqual("a color", ml.group("choice"))
            self.assertIsNone(lazy.fullmatch("As Other Card enters, choose a color."))
            # Inline flag and word-boundary bypass stay exact
            wb_pat = rf"\b{pat_ant}\b attacks"
            self.assertEqual(
                self.result(re.fullmatch(wb_pat, "Ant-Man attacks", re.I)),
                self.result(cached.fullmatch(wb_pat, "Ant-Man attacks", re.I)),
            )
            inline_pat = rf"(?i){pat_ant} attacks"
            self.assertEqual(
                self.result(re.fullmatch(inline_pat, "ant-man attacks")),
                self.result(cached.fullmatch(inline_pat, "ant-man attacks")),
            )

    def test_source_reference_raw_name_pruning_is_ordered_and_safe(self):
        from quorune.rules.source_references import SourceReferenceSpec

        cached.purge()
        with cached.source_reference_cache_scope(("Nissa, Worldsoul Speaker", "Mine Security")):
            # Unregistered raw escaped names share one compiled entry when absent.
            p_nissa = rf"Untap (?:{re.escape('Nissa, Worldsoul Speaker')}|this creature)\."
            p_mine = rf"Untap (?:{re.escape('Mine Security')}|this creature)\."
            before = cached._compiled.cache_info().misses
            m1 = cached.fullmatch(p_nissa, "Untap this creature.", re.I)
            m2 = cached.fullmatch(p_mine, "Untap this creature.", re.I)
            self.assertIsNotNone(m1)
            self.assertIsNotNone(m2)
            self.assertEqual(1, cached._compiled.cache_info().misses - before)
            self.assertIsNotNone(cached.fullmatch(p_nissa, "Untap Nissa, Worldsoul Speaker.", re.I))
            self.assertIsNone(cached.fullmatch(p_nissa, "Untap Mine Security.", re.I))

            # Registered alternation must run before raw full name so shortened alias is also pruned.
            spec_nissa = SourceReferenceSpec("Nissa, Worldsoul Speaker").regex_pattern
            spec_ant = SourceReferenceSpec("Ant-Man, Scott Lang").regex_pattern
            r1 = rf"Target (?:{spec_nissa}|this creature)\."
            r2 = rf"Target (?:{spec_ant}|this creature)\."
            before_reg = cached._compiled.cache_info().misses
            self.assertIsNotNone(cached.fullmatch(r1, "Target this creature.", re.I))
            self.assertIsNotNone(cached.fullmatch(r2, "Target this creature.", re.I))
            self.assertEqual(1, cached._compiled.cache_info().misses - before_reg)

        # Unsafe raw occurrences (character class, escaped prefix, quantifier) must stay identical to stdlib.
        with cached.source_reference_cache_scope(("Abcd",)):
            for pat, text in (
                (r"(?:a|b) [Abcd]", "a A"),
                (r"(?:a|b) Abcd?", "a Abc"),
                (r"(?:a|b) \Abcd", r"a \Abcd"),
            ):
                try:
                    expected = self.result(re.fullmatch(pat, text, re.I))
                except re.error as exc:
                    with self.assertRaises(type(exc)):
                        cached.fullmatch(pat, text, re.I)
                else:
                    self.assertEqual(expected, self.result(cached.fullmatch(pat, text, re.I)))

    def test_prw2_raw_ref_never_corrupts_group_headers_or_metadata(self):
        from quorune.rules.source_references import SourceReferenceSpec

        with cached.source_reference_cache_scope(("source",)):
            SourceReferenceSpec("source")
            for pat, text in (
                (r"During your turn, (?P<source>.+?) and (?:other )?enchantment creatures you control have (?P<keywords>.+)",
                 "During your turn, this creature and other enchantment creatures you control have flying"),
                (r"(?:a|b) (?P<my_source>\w+) (?P=my_source)", "a x x"),
                (r"(?:a|b) (?P<source>x) (?(source)y|z)", "a x y"),
                (r"(?:a|b) (?#source) end", "a  end"),
                (r"(?:a|b) (?P<source>x) source", "a x source"),
                (r"(?:a|b) (?P<source>x) source", "a x other"),
            ):
                with self.subTest(pat=pat, text=text):
                    self.assertEqual(
                        self.result(re.fullmatch(pat, text, re.I)),
                        self.result(cached.fullmatch(pat, text, re.I)),
                    )

        # Self-contained regression test for all 6 previously crashing P2 cards.
        from quorune.carddb import CardRecord
        from quorune.oracle_ir import compile_oracle_card

        cards = (
            ("Hancock, Ghoulish Mayor", "{2}{B}", "Legendary Creature — Zombie Mutant Advisor", "2", "1", ("Undying",),
             "Each other creature you control that's a Zombie or Mutant gets +X/+X, where X is the number of counters on Hancock.\n"
             "Undying (When this creature dies, if it had no +1/+1 counters on it, return it to the battlefield under its owner's control with a +1/+1 counter on it.)"),
            ("Knowledge Is Power", "{3}{W}{U}", "Enchantment", None, None, (),
             "Creatures you control get +X/+X, where X is the number of cards you've drawn this turn."),
            ("Bruenor Battlehammer", "{2}{R}{W}", "Legendary Creature — Dwarf Warrior", "5", "3", (),
             "Each creature you control gets +2/+0 for each Equipment attached to it.\n"
             "You may pay {0} rather than pay the equip cost of the first equip ability you activate each turn."),
            ("Intrepid Adversary", "{1}{W}", "Creature — Human Scout", "3", "1", ("Lifelink",),
             "Lifelink\nWhen this creature enters, you may pay {1}{W} any number of times. When you pay this cost one or more times, put that many valor counters on this creature.\n"
             "Creatures you control get +1/+1 for each valor counter on this creature."),
            ("Nantuko Blightcutter", "{2}{G}", "Creature — Insect Druid", "2", "2", ("Protection", "Threshold"),
             "Protection from black\nThreshold — This creature gets +1/+1 for each black permanent your opponents control as long as there are seven or more cards in your graveyard."),
            ("Takeno, Samurai General", "{5}{W}", "Legendary Creature — Human Samurai", "3", "3", ("Bushido",),
             "Bushido 2 (Whenever this creature blocks or becomes blocked, it gets +2/+2 until end of turn.)\n"
             "Each other Samurai creature you control gets +1/+1 for each point of bushido it has."),
        )
        for name, mana_cost, type_line, power, toughness, keywords, oracle_text in cards:
            with self.subTest(card=name):
                record = CardRecord(
                    oracle_id=f"test-{name}",
                    name=name,
                    mana_cost=mana_cost,
                    mana_value=0.0,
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
                    released_at="2020-01-01",
                    legalities={},
                    faces=(),
                    raw={},
                )
                ir = compile_oracle_card(record)
                self.assertEqual(name, ir.card_name)

    def test_case_b_safe_char_classes_reuse_and_fallback_exactly(self):
        from quorune.rules.source_references import SourceReferenceSpec

        cached.purge()
        with cached.source_reference_cache_scope():
            pat_hum = SourceReferenceSpec("Humbling Elder").regex_pattern
            pat_nissa = SourceReferenceSpec("Nissa, Worldsoul Speaker").regex_pattern
            pat_urza = SourceReferenceSpec("Urza's Saga").regex_pattern
            pat_dot = SourceReferenceSpec("Dr. Who").regex_pattern

            # Positive punctuation class ['’] is safe when absent from card names -> single norm compile
            e1 = rf"Whenever {pat_hum}['’]s power changes, draw (?P<n>[^.]+)\."
            e2 = rf"Whenever {pat_nissa}['’]s power changes, draw (?P<n>[^.]+)\."
            before = cached._compiled.cache_info().misses
            m1 = cached.fullmatch(e1, "Whenever Humbling Elder's power changes, draw a card.", re.I)
            m2 = cached.fullmatch(e2, "Whenever Nissa's power changes, draw two cards.", re.I)
            self.assertIsNotNone(m1)
            self.assertIsNotNone(m2)
            self.assertEqual("a card", m1.group("n"))
            self.assertEqual("two cards", m2.group("n"))
            # Shared pruned + norm template (2) + 2 small raw_pat alternations (2); never the full card-specific patterns.
            self.assertEqual(4, cached._compiled.cache_info().misses - before)
            self.assertNotIn(e1, cached._FAST_FM_I)
            self.assertNotIn(e2, cached._FAST_FM_I)
            self.assertTrue(cached._char_classes_safe_for_case_b(e1, ("humbling elder", "humbling")))

            # Unsafe: apostrophe inside card name with ['’], dot inside card name with [^.].
            self.assertFalse(cached._char_classes_safe_for_case_b(
                rf"{pat_urza}['’]s power", ("urza's saga", "urza's")))
            self.assertFalse(cached._char_classes_safe_for_case_b(
                rf"{pat_dot} draws ([^.]+)\.", ("dr. who",)))
            # Unsafe: ranges / escapes conservatively bypass Case B.
            self.assertFalse(cached._char_classes_safe_for_case_b(r"[a-z]+", ("alpha",)))
            self.assertFalse(cached._char_classes_safe_for_case_b(r"[\w]+", ("alpha",)))
            # Exact stdlib parity even on unsafe fallback cards.
            for pat, text in (
                (rf"{pat_urza}['’]s power is (?P<n>[0-9]+)", "Urza's Saga's power is 3"),
                (rf"{pat_dot} deals (?P<n>[^.]+)\.", "Dr. Who deals 2."),
            ):
                self.assertEqual(
                    self.result(re.fullmatch(pat, text, re.I)),
                    self.result(cached.fullmatch(pat, text, re.I)),
                )

    def test_dead_fail_alt_simplification_preserves_exact_semantics(self):
        cases = [
            (r"(?:(?!)|this creature) deals \d+ damage\.", r"(?:this creature) deals \d+ damage\."),
            (r"(?:this creature|(?!)) deals \d+ damage\.", r"(?:this creature) deals \d+ damage\."),
            (r"(?:a|(?!)|b)", r"(?:a|b)"),
            (r"(?:(?:(?!))|this creature)", r"(?:this creature)"),
            (r"(?P<src>(?!)|this creature)", r"(?P<src>this creature)"),
            (r"(?:(?!)|(?!))", r"(?:(?!))"),
            (r"(?:(?!)|)", r"(?:)"),
            (r"(a)?(?(1)(?!)|x)", r"(a)?(?(1)(?!)|x)"),
            (r"(?:(?!)+|x)", r"(?:(?!)+|x)"),
            (r"(?:[a|b]|(?!))", r"(?:[a|b])"),
            (r"(?:a\|(?!)|b)", r"(?:a\|(?!)|b)"),
            (r"(?i)(?:(?!)|foo)", r"(?i)(?:foo)"),
            (r"Target (?!)\.", r"Target (?!)\."),
        ]
        probe_strings = [
            "", "a", "b", "x", "foo", "FOO", "|", "this creature deals 3 damage.",
            "Target .", "a(?!)", "a|b",
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                actual = cached._simplify_dead_fail_alts(raw)
                self.assertEqual(expected, actual)
                for text in probe_strings:
                    for flags in (0, re.I):
                        self.assertEqual(
                            self.result(re.fullmatch(raw, text, flags)),
                            self.result(re.fullmatch(actual, text, flags)),
                        )

    def test_rust_prefilter_and_batch_set_zero_false_negatives(self):
        patterns = [
            r"Whenever (?:this creature|it) enters, draw (?P<n>\d+) cards?\.",
            r"(?:If|As|During) .+?\.",
            r"silk",
            r"\{[WUBRG]\}: Add \{C\}\.",
            r"a{2,4}b",
            r"(?i)alpha",
            r"(?x) a l p h a",
            r"Target (?!)\.",
        ]
        texts = [
            "",
            "Whenever this creature enters, draw 2 cards.",
            "whenever it enters, draw 1 card.",
            "If you do, draw.",
            "During your turn.",
            "silk",
            "SILK",
            "\u017filk",
            "s\u0130l\u212a",
            "s\u0131lk",
            "{W}: Add {C}.",
            "aab",
            "aaaab",
            "alpha",
            "ALPHA",
            "Target .",
            "Creature \u2014 Human",
        ]
        pf_set = cached.RegexPrefilterSet(patterns, True)
        for text in texts:
            cands = set(pf_set.candidates(text))
            for idx, pat in enumerate(patterns):
                if re.fullmatch(pat, text, re.I) is not None:
                    self.assertIn(idx, cands, (pat, text))
                pf = cached.RegexPrefilter(pat, True)
                if re.fullmatch(pat, text, re.I) is not None:
                    self.assertTrue(pf.may_match(text), (pat, text))

        # ActiveRefPrefilter handles Unicode special folds and ASCII fast-rejects safely.
        apf = cached.ActiveRefPrefilter(
            r"(?:Ant-Man, Scott Lang|Ant-Man|this creature) deals \d+ damage\.",
            r"(?:this creature) deals \d+ damage\.",
            ["ant-man, scott lang", "ant-man"],
            True,
        )
        self.assertEqual(0, apf.classify("Draw a card."))
        self.assertEqual(1, apf.classify("this creature deals 3 damage."))
        self.assertEqual(2, apf.classify("Ant-Man deals 3 damage."))
        self.assertEqual(0, apf.classify("Other creature deals 3 damage."))
        self.assertEqual(3, apf.classify("Ant-Man deals 3 damage\u017f"))
        self.assertEqual(3, apf.classify("Ant-Man deals 3 damage\u212a"))
        self.assertEqual(3, apf.classify("Ant-Man deals 3 damage\u0130"))
        self.assertEqual(3, apf.classify("Ant-Man deals 3 damage\u0131"))

    def test_unicode_fold_edge_cases_match_stdlib(self):
        from quorune.rules.source_references import SourceReferenceSpec

        with cached.source_reference_cache_scope():
            pat_s = SourceReferenceSpec("Silk").regex_pattern
            expr = rf"(?P<source>(?:{pat_s}|this creature)) deals (?P<n>\d+) damage\."
            for text in (
                "\u017filk deals 2 damage.",
                "s\u0130l\u212a deals 3 damage.",
                "s\u0131lk deals 4 damage.",
                "Silk deals 5 damage.",
                "this creature deals 1 damage.",
                "Other deals 1 damage.",
                "Silk deals 1 damage\u2014extra",
            ):
                with self.subTest(text=text):
                    self.assertEqual(
                        self.result(re.fullmatch(expr, text, re.I)),
                        self.result(cached.fullmatch(expr, text, re.I)),
                    )
