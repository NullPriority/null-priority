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
