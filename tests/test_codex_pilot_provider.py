from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import Mock, patch

from server import codex_artwork_provider as transport
from server import codex_pilot_provider as owner


_THREAD = "019b0000-0000-7000-8000-000000000001"
_TURN = "019b0000-0000-7000-8000-000000000002"
_FOREIGN = "019b0000-0000-7000-8000-000000000003"
_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["action_index", "choices_json"],
           "properties": {"action_index": {"type": "integer"}, "choices_json": {"type": "string"}}}


class Transcript:
    def __init__(self, work, *, fast=True, thread_change=None, text=None, extra_event=None, thread=_THREAD):
        self.work = work
        self.thread = thread
        self.fast = fast
        self.thread_change = thread_change or {}
        self.text = text or '{"action_index": 0, "choices_json": "{}"}'
        self.extra_event = extra_event
        self.calls = []
        self.begin_attempt = Mock(return_value=True)

    def request(self, method, params, *, events=None):
        self.calls.append((method, params))
        if method == "model/list":
            return {"data": [{"model": "test-model", "displayName": "Test model", "hidden": False,
                              "supportedReasoningEfforts": [{"reasoningEffort": "low"}, {"reasoningEffort": "high"}],
                              "defaultServiceTier": None, "serviceTiers": [
                                  {"id": "ultrafast", "name": "Ultrafast"},
                              ] if self.fast else []}], "nextCursor": None}
        if method in {"thread/start", "thread/resume"}:
            return {"thread": {"id": self.thread, "ephemeral": False}, "model": "test-model", "modelProvider": "openai",
                    "reasoningEffort": params["config"]["model_reasoning_effort"], "serviceTier": params["serviceTier"],
                    "approvalPolicy": "never", "sandbox": {"type": "readOnly", "networkAccess": False},
                    "cwd": str(self.work), **self.thread_change}
        if method == "turn/start":
            if self.extra_event:
                events.append(self.extra_event)
            events.append({"method": "item/completed", "params": {"threadId": self.thread, "turnId": _TURN,
                           "item": {"type": "agentMessage", "text": self.text, "phase": "final_answer"}}})
            return {"turn": {"id": _TURN, "status": "inProgress"}}
        raise AssertionError(method)

    def receive(self):
        return {"method": "turn/completed", "params": {"threadId": self.thread,
                "turn": {"id": _TURN, "status": "completed", "error": None}}}


class CodexPilotProviderTests(unittest.TestCase):
    def setUp(self):
        base = TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.work = Path(base.name).resolve()
        self.provider = owner.CodexPilotProvider(self.work / "codex.exe", project_parent=self.work)
        feature_probe = patch.object(owner, "_runner_feature_names", return_value=owner._PILOT_DISABLED_FEATURES)
        feature_probe.start()
        self.addCleanup(feature_probe.stop)

    def use(self, **kwargs):
        project = self.provider.project_dir
        app = Transcript(project, **kwargs)

        @contextmanager
        def session():
            yield app, project, self.work, b"test-account", owner._PILOT_DISABLED_FEATURES

        self.provider._session = session
        return app

    def choose(self, **kwargs):
        return self.provider.choose(**{"prompt": "fixture", "schema": _SCHEMA, "model": "test-model",
                                       "reasoning_effort": "high", "ultrafast": False, "thread_id": None, **kwargs})

    def test_pilot_import_requires_unique_card_evidence_and_counts_repeated_reports_once(self):
        from scripts.import_pilot_usage import identify, match_game, totals

        when = "2026-01-01T01:00:00+00:00"
        row = dict(id=_THREAD, model="test", tokens_used=10)
        path = self.work / "game"
        game = dict(path=path, model="test", seat="D", thread_id=None,
                    created_at="2026-01-01T00:00:00", updated_at="2026-01-01T02:00:00")
        data = {"seat": "D", "game": {"players": {"D": {"cmd": [
            {"id": "D01", "cid": "12345678"}, {"id": "D02", "cid": "87654321"}]}}}}
        cache = {path: {"D01": "12345678-extra", "D02": "87654321-extra"}}
        self.assertIsNone(match_game(row, [game, game], when, data, cache))
        self.assertEqual(game, match_game(row, [game], when, data, cache))
        self.assertIsNone(identify("Some unrelated review"))
        file = self.work / "sessions" / ("rollout-test-" + _THREAD + ".jsonl")
        file.parent.mkdir()
        event = '{"type":"event_msg","payload":{"type":"token_count","info":{"total_token_usage":{"total_tokens":10}}}}'
        file.write_text((event + "\n") * 2, encoding="utf-8")
        self.assertEqual(1, totals(dict(row, rollout_path=str(file)), self.work)[1])

    def test_usage_sink_receives_only_matched_turn_totals_and_settings(self):
        sink = self.provider.usage_sink = Mock()
        self.use(extra_event={"method": "thread/tokenUsage/updated", "params": {
            "threadId": _THREAD, "turnId": _TURN, "tokenUsage": {
                "total": {"totalTokens": 71}, "last": {"totalTokens": 44}}}})
        self.choose(conversation=("game", "B", 0))
        self.assertEqual({"totalTokens": 71}, sink.call_args.args[2])
        self.assertEqual(44, sink.call_args.kwargs["context_size"])
        self.assertEqual("high", sink.call_args.kwargs["effort"])
        self.assertEqual("game", sink.call_args.kwargs["kind"])

    def test_legacy_constructor_uses_one_stable_project_under_the_operator_home(self):
        with patch.object(owner.Path, "home", return_value=self.work):
            first = owner.CodexPilotProvider(self.provider.binary)
            second = owner.CodexPilotProvider(self.work / "another-release" / "codex.exe")
        self.assertEqual(self.work / "Null Priority Pilots", first.project_dir)
        self.assertEqual(first.project_dir, second.project_dir)

    def test_native_catalog_exact_tier_and_standard_and_ultrafast_calls(self):
        app = self.use()
        self.assertEqual([{"id": "test-model", "label": "Test model", "reasoning_efforts": ["low", "high"],
                           "ultrafast": True}], self.provider.catalog())
        self.assertEqual(({"action_index": 0, "choices_json": "{}"}, _THREAD), self.choose())
        self.assertEqual("thread/start", app.calls[-2][0])
        self.assertFalse(app.calls[-2][1]["ephemeral"])
        self.assertEqual(owner.PILOT_INSTRUCTIONS, app.calls[-2][1]["baseInstructions"])
        self.assertEqual("default", app.calls[-2][1]["serviceTier"])
        self.assertEqual("default", app.calls[-1][1]["serviceTier"])
        self.assertEqual(("high", "test-model", _SCHEMA), tuple(app.calls[-1][1][key] for key in
                         ("effort", "model", "outputSchema")))
        self.choose(ultrafast=True, thread_id=_THREAD, reasoning_effort="low")
        self.assertEqual("thread/resume", app.calls[-2][0])
        self.assertEqual(_THREAD, app.calls[-2][1]["threadId"])
        self.assertIs(True, app.calls[-2][1]["excludeTurns"])
        self.assertEqual(owner.PILOT_INSTRUCTIONS, app.calls[-2][1]["baseInstructions"])
        self.assertEqual("ultrafast", app.calls[-2][1]["serviceTier"])
        self.assertEqual("ultrafast", app.calls[-1][1]["serviceTier"])
        self.assertEqual("low", app.calls[-1][1]["effort"])
        self.choose(thread_id=_THREAD)
        self.assertEqual("default", app.calls[-2][1]["serviceTier"])
        self.assertEqual("default", app.calls[-1][1]["serviceTier"])

    def test_deck_advice_uses_a_fresh_no_tool_contract_without_changing_pilot_instructions(self):
        schema = {"type": "object", "additionalProperties": False, "required": ["review"],
                  "properties": {"review": {"type": "string"}}}
        app = self.use(text='{"review":"{}"}')
        self.assertEqual(({"review": "{}"}, _THREAD), self.choose(deck_task=True, schema=schema))
        _, thread = app.calls[-2]
        self.assertIn("Commander deck", thread["baseInstructions"])
        self.assertIn("Use no tools.", thread["baseInstructions"])
        self.assertEqual("read-only", thread["sandbox"])
        self.assertEqual(schema, app.calls[-1][1]["outputSchema"])
        self.assertEqual(owner._DECK_EVENT_LIMIT, app.begin_attempt.call_args.kwargs["event_limit"])
        with self.assertRaises(owner.CodexPilotProviderError):
            self.choose(deck_task=True, schema=schema, thread_id=_THREAD)
        self.assertNotIn("thread/resume", [method for method, _ in app.calls])

        pilot = self.use()
        self.choose()
        self.assertIn("Choose one game action", pilot.calls[-2][1]["baseInstructions"])
        pilot.begin_attempt.assert_not_called()

    def test_deck_advice_can_complete_after_more_events_than_a_pilot_turn_allows(self):
        schema = {"type": "object", "additionalProperties": False, "required": ["review"],
                  "properties": {"review": {"type": "string"}}}

        def with_stream(text):
            transcript = self.use(text=text)
            process = Mock()
            process.poll.return_value = None
            app = transport._AppServer(process, monotonic() + 10)
            app.incoming = Mock()
            app.incoming.get.return_value = transcript.receive()

            def receive_after_deltas():
                app.events = transport._EVENT_LIMIT
                return app.receive()

            transcript.begin_attempt = app.begin_attempt
            transcript.receive = receive_after_deltas
            return app

        report = "x" * (transport._EVENT_LIMIT + owner._FINAL_LIMIT)
        deck_stream = with_stream('{"review":"' + report + '"}')
        self.assertEqual(({"review": report}, _THREAD), self.choose(deck_task=True, schema=schema))
        self.assertGreater(deck_stream.events, transport._EVENT_LIMIT)
        deck_stream.events = owner._DECK_EVENT_LIMIT
        with self.assertRaises(owner.ArtworkGenerationError):
            deck_stream.receive()

        pilot_stream = with_stream('{"action_index":0,"choices_json":"{}"}')
        with self.assertRaises(owner.CodexPilotProviderError) as captured:
            self.choose()
        self.assertEqual("turn/completed", captured.exception.stage)
        self.assertEqual(transport._EVENT_LIMIT, pilot_stream.event_limit)

    def test_structured_response_retains_a_separate_exact_limit_for_pilot_text(self):
        payload = '{"choices_json":"' + ("x" * owner._FINAL_LIMIT) + '"}'
        with self.assertRaises(owner.CodexPilotProviderError) as captured:
            owner._structured_response(payload, {"choices_json": str})
        self.assertEqual("response_size", captured.exception.kind)
        oversized = '{"review":"' + ("x" * owner._DECK_FINAL_LIMIT) + '"}'
        with self.assertRaises(owner.CodexPilotProviderError):
            owner._structured_response(oversized, {"review": str}, max_bytes=owner._DECK_FINAL_LIMIT)

    def test_seat_threads_share_one_project_while_provider_scratch_stays_private(self):
        project = self.work / "Null Priority Pilots"
        profile_home = self.work / "managed-profile"
        profile_home.mkdir()
        self.provider.binary.touch()

        class ManagedTranscript(Transcript):
            start = Mock()
            send = Mock()
            close = Mock()

            def request(self, method, params, *, events=None):
                if method not in {"initialize", "account/read", "config/read"}:
                    return super().request(method, params, events=events)
                self.calls.append((method, params))
                if method == "initialize":
                    return {}
                if method == "account/read":
                    return {"account": {"type": "chatgpt"}}
                return {"config": {"model_provider": "openai", "web_search": "disabled", "features": {
                    name: False for name in (*owner._DISABLED_FEATURES, *owner._TOOL_FEATURES)
                }}}

        applications = [ManagedTranscript(project, thread=thread) for thread in (_THREAD, _FOREIGN, _THREAD)]
        with (patch.object(owner.subprocess, "Popen") as launch,
              patch.object(owner, "_AppServer", side_effect=applications),
              patch.dict(owner.os.environ, {"CODEX_HOME": str(profile_home), "OPENAI_API_KEY": "synthetic-secret"})):
            first = self.choose()[1]
            second = self.choose()[1]
            self.provider = owner.CodexPilotProvider(self.work / "codex.exe", project_parent=self.work)
            resumed = self.choose(thread_id=first)[1]

        self.assertEqual((_THREAD, _FOREIGN, _THREAD), (first, second, resumed))
        self.assertEqual(3, launch.call_count)
        scratch = [call.kwargs["cwd"] for call in launch.call_args_list]
        self.assertEqual(3, len(set(scratch)))
        for path, call in zip(scratch, launch.call_args_list, strict=True):
            self.assertNotEqual(project, path)
            self.assertFalse(path.is_relative_to(project))
            self.assertFalse(path.exists())
            self.assertEqual(str(profile_home), call.kwargs["env"]["CODEX_HOME"])
            self.assertNotIn("OPENAI_API_KEY", call.kwargs["env"])
        for app, method in zip(applications, ("thread/start", "thread/start", "thread/resume"), strict=True):
            self.assertEqual([str(project), str(project)], [
                params["cwd"] for name, params in app.calls if name in {"config/read", method}
            ])
        self.assertEqual(_THREAD, applications[-1].calls[-2][1]["threadId"])
        self.assertEqual([], list(project.iterdir()))

    def test_verified_worker_reuses_only_one_conversation_and_retires_idle(self):
        project = self.provider.project_dir
        self.provider.binary.touch()
        app = Transcript(project)
        app.start = Mock()
        app.send = Mock()
        app.close = Mock()
        app.begin_attempt = Mock(return_value=True)
        original = app.request
        account = {"type": "chatgpt", "email": "isolated@example.invalid"}

        def request(method, params, *, events=None):
            if method not in {"initialize", "account/read", "config/read"}:
                return original(method, params, events=events)
            app.calls.append((method, params))
            if method == "initialize":
                return {}
            if method == "account/read":
                return {"account": account}
            return {"config": {"model_provider": "openai", "web_search": "disabled", "features": {
                name: False for name in (*owner._DISABLED_FEATURES, *owner._TOOL_FEATURES)
            }}}

        app.request = request
        key = ("game-1", "A", 0)
        with (patch.object(owner.subprocess, "Popen") as launch,
              patch.object(owner, "_AppServer", return_value=app),
              patch.dict(owner.os.environ, {"CODEX_HOME": str(self.work)})):
            self.choose(conversation=key)
            first = len(app.calls)
            app.close.assert_not_called()
            self.choose(thread_id=_THREAD, conversation=key, warm_prompt="compact frame")
            self.assertEqual(["account/read", "config/read", "turn/start"], [call[0] for call in app.calls[first:]])
            self.assertEqual("compact frame", app.calls[-1][1]["input"][0]["text"])
            launch.assert_called_once()
            app.begin_attempt.assert_called_once()
            app.close.assert_not_called()

            with self.assertRaisesRegex(owner.CodexPilotProviderError, "environment changed"):
                account["email"] = "different@example.invalid"
                self.choose(thread_id=_THREAD, conversation=key)
            self.assertEqual(2, sum(call[0] == "turn/start" for call in app.calls))
            app.close.assert_called_once()

            self.choose(thread_id=_THREAD, conversation=("game-2", "B", 1), warm_prompt="unused compact frame")
            self.assertEqual("fixture", app.calls[-1][1]["input"][0]["text"])
            self.assertEqual(2, launch.call_count)
            self.provider.retire_game("game-2")
            self.assertEqual(2, app.close.call_count)
        self.provider.close()

    def test_compaction_rejects_compact_response_but_allows_a_full_frame(self):
        app = Transcript(self.work, extra_event={
            "method": "item/completed",
            "params": {"threadId": _THREAD, "turnId": _TURN, "item": {"type": "contextCompaction"}},
        })
        for require_frame in (False, True):
            early = []
            app.request("turn/start", {}, events=early)
            if require_frame:
                with self.assertRaisesRegex(owner.CodexPilotProviderError, "retry with the full view"):
                    owner._completed_text(app, early, _THREAD, _TURN, require_frame=True)
            else:
                self.assertEqual((app.text, True), owner._completed_text(app, early, _THREAD, _TURN))

    def test_unexpected_idle_turn_event_discards_worker_before_next_prompt(self):
        self.provider.project_dir.mkdir()
        app = self.use()
        app.begin_attempt = Mock(return_value=True)
        original = app.request

        def request(method, params, *, events=None):
            if method == "account/read":
                events.append({"method": "item/started", "params": {
                    "threadId": _THREAD, "turnId": _TURN, "item": {"type": "commandExecution"},
                }})
                return {"account": {"type": "chatgpt"}}
            if method == "config/read":
                return {"config": {"model_provider": "openai", "web_search": "disabled", "features": {
                    name: False for name in (*owner._DISABLED_FEATURES, *owner._TOOL_FEATURES)
                }}}
            return original(method, params, events=events)

        app.request = request
        with patch.dict(owner.os.environ, {"CODEX_HOME": str(self.work)}):
            self.choose(conversation=("isolated-game", "A", 0))
            with self.assertRaisesRegex(owner.CodexPilotProviderError, "unexpected event"):
                self.choose(thread_id=_THREAD, conversation=("isolated-game", "A", 0))
        self.assertEqual(1, sum(call[0] == "turn/start" for call in app.calls))
        self.provider.close()

    def test_invalid_availability_never_starts_a_turn(self):
        for settings in ({"ultrafast": True}, {"reasoning_effort": "maximum"}, {"model": "other-model"}):
            with self.subTest(settings=settings):
                app = self.use(fast=False)
                with self.assertRaises(owner.CodexPilotProviderError):
                    self.choose(**settings)
                self.assertEqual(["model/list"], [method for method, _ in app.calls])

    def test_pinned_global_instructions_only(self):
        path = self.work / "AGENTS.md"
        path.write_bytes(b"Approved host preferences")
        approved = owner.sha256(path.read_bytes()).hexdigest()
        with patch.dict(owner.os.environ, {"QUORUNE_CODEX_PILOT_AGENTS_SHA256": approved}):
            self.use(thread_change={"instructionSources": [str(path)]})
            self.choose()
            for paths in ([str(path), "other"], ["other"], [str(path)]):
                if paths == [str(path)]:
                    path.write_bytes(b"Changed")
                app = self.use(thread_change={"instructionSources": paths})
                with self.assertRaises(owner.CodexPilotProviderError):
                    self.choose()
                self.assertNotIn("turn/start", [name for name, _ in app.calls])

    def test_wrong_thread_effort_model_or_tier_never_starts_a_turn(self):
        for change in ({"thread": {"id": _FOREIGN, "ephemeral": False}}, {"model": "different-model"},
                       {"serviceTier": "ultrafast"}, {"reasoningEffort": "low"},
                       {"sandbox": {"type": "readOnly", "networkAccess": True}},
                       {"cwd": str(self.work)}, {"instructionSources": ["unexpected"]}):
            with self.subTest(change=change):
                app = self.use(thread_change=change)
                with self.assertRaises(owner.CodexPilotProviderError):
                    self.choose(thread_id=_THREAD)
                self.assertEqual(["model/list", "thread/resume"], [method for method, _ in app.calls])

    def test_only_the_exact_matching_thread_rejection_can_replace_a_saved_chat(self):
        for request_id, code, message, replace in (
            (1, -32600, f"no rollout found for thread id {_THREAD}", True),
            (1, -32600, f"thread not found: {_THREAD}", True),
            (1, -32600, f"thread not found: {_FOREIGN}", False),
            (1, -32600, "private provider configuration", False),
            (1, -32000, f"thread not found: {_THREAD}", False),
            (2, -32600, f"thread not found: {_THREAD}", False),
        ):
            with self.subTest(request_id=request_id, code=code, replace=replace):
                app = self.use()
                original = app.request
                wire = object.__new__(owner._AppServer)
                wire.request_id = 0

                def request(method, params, *, events=None):
                    if method == "thread/resume":
                        return wire.request(method, params, events=events)
                    return original(method, params, events=events)

                error = {"id": request_id, "error": {"code": code, "message": message}}
                with (patch.object(wire, "send"), patch.object(wire, "receive", return_value=error),
                      patch.object(app, "request", side_effect=request),
                      self.assertRaises(owner.CodexPilotProviderError) as caught):
                    self.choose(thread_id=_THREAD)
                self.assertEqual("thread/resume", caught.exception.stage)
                self.assertEqual("thread_local" if replace else "transport", caught.exception.kind)
                self.assertIs(replace, caught.exception.renew_thread)
                self.assertNotIn(message, str(caught.exception))
                self.assertEqual(["model/list"], [method for method, _ in app.calls])

    def test_only_context_exhaustion_on_the_expected_turn_can_replace_a_chat(self):
        for code, thread, replace in (
            ("contextWindowExceeded", _THREAD, True),
            ("contextWindowExceeded", _FOREIGN, False),
            ("usageLimitExceeded", _THREAD, False),
            ("unauthorized", _THREAD, False),
            ("serverOverloaded", _THREAD, False),
            ("sessionBudgetExceeded", _THREAD, False),
        ):
            with self.subTest(code=code, thread=thread):
                app = self.use()
                completion = {
                    "method": "turn/completed",
                    "params": {"threadId": thread, "turn": {
                        "id": _TURN, "status": "failed",
                        "error": {"codexErrorInfo": code, "message": "private error payload"},
                    }},
                }
                with (patch.object(app, "receive", return_value=completion),
                      self.assertRaises(owner.CodexPilotProviderError) as caught):
                    self.choose(thread_id=_THREAD)
                self.assertEqual("turn/completed", caught.exception.stage)
                self.assertIs(replace, caught.exception.renew_thread)
                self.assertNotIn("private error payload", str(caught.exception))

    def test_tools_crossed_instances_reroutes_and_structured_extensions_fail_closed(self):
        for event in (
            {"method": "item/started", "params": {"threadId": _THREAD, "turnId": _TURN,
                                                  "item": {"type": "mcpToolCall"}}},
            {"method": "item/agentMessage/delta", "params": {"threadId": _THREAD, "turnId": _FOREIGN}},
            {"method": "item/agentMessage/delta", "params": {"threadId": _FOREIGN, "turnId": _TURN}},
            {"method": "model/rerouted", "params": {}},
            {"method": "item/commandExecution/outputDelta", "params": {}},
            {"method": "turn/plan/updated", "params": {}},
            {"method": "item/completed", "params": {"threadId": _THREAD, "turnId": _TURN,
                                                    "item": {"type": "plan"}}},
        ):
            with self.subTest(event=event):
                self.use(extra_event=event)
                with self.assertRaises(owner.CodexPilotProviderError):
                    self.choose()
        for text in ('{"action_index": true, "choices_json":"{}"}', '{"action_index":0, "choices_json":"{}", "x":1}',
                     '{"action_index":0, "action_index":1, "choices_json":"{}"}',
                     '{"action_index":NaN, "choices_json":"{}"}', '```json\n{}\n```'):
            with self.subTest(text=text):
                self.use(text=text)
                with self.assertRaises(owner.CodexPilotProviderError):
                    self.choose()

    def test_closed_schema_and_valid_text_are_required_before_opening_transport(self):
        app = self.use()
        for settings in ({"schema": {**_SCHEMA, "additionalProperties": True}},
                         {"schema": {**_SCHEMA, "required": ["action_index"]}},
                         {"prompt": " "}, {"prompt": "\ud800"}, {"thread_id": "not-an-id"}):
            with self.subTest(settings=list(settings)):
                with self.assertRaises(owner.CodexPilotProviderError):
                    self.choose(**settings)
        self.assertEqual([], app.calls)

    def test_large_pilot_rpc_bypasses_only_the_artwork_request_cap(self):
        from server.codex_artwork_provider import _AppServer
        from server.openai_artwork_provider import ArtworkGenerationError

        class Delivered:
            def put(self, packet, *, timeout):
                self.body, delivered = packet
                delivered.set_result(None)

        params = {"input": [{"type": "text", "text": "x" * 75_000}]}
        deadline = owner.monotonic() + 5
        artwork_app = _AppServer(Mock(), deadline)
        with self.assertRaisesRegex(ArtworkGenerationError, "supported size"):
            artwork_app.send("turn/start", params)
        pilot_app = _AppServer(Mock(), deadline, max_request_bytes=None)
        pilot_app.outgoing = Delivered()
        pilot_app.send("turn/start", params, request_id=1)
        self.assertEqual(params, owner.json.loads(pilot_app.outgoing.body)["params"])

    def test_large_decision_reaches_the_verified_transport(self):
        app = self.use()
        # The escaped JSON wire form is over the old 56 KiB guard.
        prompt = "☺" * 10_000
        self.choose(prompt=prompt)
        request = next(args for method, args in app.calls if method == "turn/start")
        self.assertEqual(prompt, request["input"][0]["text"])

    def test_child_arguments_managed_configuration_and_environment(self):
        (self.work / "config.toml").write_text("[mcp_servers.fixture]\ncommand='unused'\n", encoding="utf-8")
        args = owner._text_arguments(self.work / "codex.exe", self.work, owner._PILOT_DISABLED_FEATURES)
        self.assertNotIn("--enable", args)
        self.assertIn("mcp_servers.fixture.enabled=false", args)
        disabled = {args[index + 1] for index, value in enumerate(args) if value == "--disable"}
        self.assertTrue(set((*owner._DISABLED_FEATURES, *owner._TOOL_FEATURES)) <= disabled)
        config = {"model_provider": "openai", "web_search": "disabled", "features": dict.fromkeys(disabled, False),
                  "mcp_servers": {"fixture": {"enabled": False}}}
        owner._check_settings(config)
        for change in ({"openai_base_url": "https://external.invalid/v1"},
                       {"mcp_servers": {"fixture": {"enabled": True}}},
                       {"features": {**config["features"], "image_generation": True}}):
            with self.subTest(change=list(change)):
                with self.assertRaises(owner.CodexPilotProviderError):
                    owner._check_settings({**config, **change})
        with patch.dict(owner.os.environ, {"OPENAI_API_KEY": "unused-fixture", "QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE": "unused"}):
            environment = owner._child_environment(self.work)
        self.assertEqual(str(self.work), environment["CODEX_HOME"])
        self.assertNotIn("OPENAI_API_KEY", environment)
        self.assertNotIn("QUORUNE_ARTWORK_CODEX_PAIRING_CODE_FILE", environment)

    def test_launch_uses_default_stdio_and_only_supported_feature_flags(self):
        discovered = owner._parse_feature_inventory(
            "shell_tool   stable true\napps   under development  true\nguardianv2.thread_context   removed false\n"
        )
        self.assertIn("guardianv2.thread_context", discovered)
        disabled = discovered & owner._PILOT_DISABLED_FEATURES
        args = owner._text_arguments(self.work / "codex.exe", self.work, disabled)
        self.assertEqual([str(self.work / "codex.exe"), "app-server"], args[:2])
        self.assertNotIn("--stdio", args)
        self.assertNotIn("--listen", args)
        self.assertEqual({"apps", "shell_tool"}, {args[i + 1] for i, value in enumerate(args) if value == "--disable"})
        config = {"model_provider": "openai", "web_search": "disabled",
                  "features": {"shell_tool": False, "apps": False}}
        owner._check_settings(config, disabled_features=disabled)
        with self.assertRaisesRegex(owner.CodexPilotProviderError, "safeguards"):
            owner._check_settings({**config, "features": {**config["features"], "image_generation": True}},
                                  disabled_features=disabled)
        with self.assertRaisesRegex(owner.CodexPilotProviderError, "safeguards"):
            owner._check_settings({**config, "features": {"apps": False}}, disabled_features=disabled)
        for bad in ("", "shell_tool no-status", "apps stable false\napps stable true"):
            with self.subTest(bad=bad), self.assertRaises(owner.CodexPilotProviderError):
                owner._parse_feature_inventory(bad)

    def test_non_chatgpt_session_stops_before_catalog_or_turn(self):
        self.provider.binary.touch()
        app = Mock()
        app.request.side_effect = [{}, {"account": {"type": "apiKey", "private": "synthetic-detail"}}]
        with (patch.object(owner.subprocess, "Popen") as launch, patch.object(owner, "_AppServer", return_value=app),
              patch.dict(owner.os.environ, {"CODEX_HOME": str(self.work), "OPENAI_API_KEY": "unused"})):
            with self.assertRaisesRegex(owner.CodexPilotProviderError, "managed ChatGPT sign-in") as rejected:
                self.provider.catalog()
        self.assertNotIn("synthetic-detail", str(rejected.exception))
        self.assertEqual(["initialize", "account/read"], [call.args[0] for call in app.request.call_args_list])
        self.assertNotIn("OPENAI_API_KEY", launch.call_args.kwargs["env"])
        app.close.assert_called_once()
