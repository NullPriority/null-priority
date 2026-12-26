"""Provider policy for the controller's single independent reviewer.

A requested profile is a dispatch constraint. Only the hub's sealed inputs and
provider-native observation can establish which reviewer actually completed it.
"""
from pathlib import Path


def default_reviewer_route():
    return {"provider": "openai", "model_id": "gpt-6.3-astra", "effort": "medium"}


def validate_route_shape(route):
    """Check names and types without treating a reported model as qualified."""
    if not isinstance(route, dict):
        raise ValueError("reviewer route must be an object")
    fields = {"provider", "model_id", "effort"}
    if route.get("provider") == "claude":
        fields.add("family")
    if set(route) != fields:
        raise ValueError("invalid reviewer route")
    if not all(isinstance(v, str) and v and v == v.strip() for v in route.values()):
        raise ValueError("empty or unnormalized reviewer route")
    if route["provider"] not in {"openai", "gemini", "claude"}:
        raise ValueError("unsupported reviewer provider/family")


def validate_reviewer_route(route):
    """Preserve schema-2 plan syntax, including historical native contracts."""
    validate_route_shape(route)
    if route["provider"] == "openai":
        if route != default_reviewer_route():
            raise ValueError("OpenAI review requires Astra 6.3 Medium")
    elif route["provider"] == "gemini":
        if route["model_id"] != "gemini-helium" or route["effort"] != "high":
            raise ValueError("Gemini review requires canonical gemini-helium at high")
    else:
        if route["family"] != "opus":
            raise ValueError("unsupported reviewer provider/family")
        if route["model_id"].lower() in {"opus", "sonnet", "haiku", "default"}:
            raise ValueError("Claude review needs a resolved model ID")


def resolve_reviewer_route(requested=None, *, sealed_route=None, allow_override=False, capabilities=None):
    """Resolve one lane before dispatch. Authority comes from the controller."""
    if type(allow_override) is not bool:
        raise ValueError("invalid reviewer override authority")
    if sealed_route is not None:
        validate_reviewer_route(sealed_route)
        if requested is not None and requested != sealed_route:
            raise ValueError("cannot override a sealed reviewer route")
    route = requested if requested is not None else sealed_route
    if route is None:
        route = default_reviewer_route()
    validate_reviewer_route(route)
    if route != default_reviewer_route():
        if sealed_route is None and not allow_override:
            raise ValueError("prospective reviewer override requires explicit authority")
        # This selects policy only. The leased application gate must replay the
        # proof and authority against the successor before it can act.
        caps = role_inventory(capabilities, "certifier")
        if (route["provider"] != "gemini" or not _native_controls(caps)
                or route["effort"] not in caps["models"].get(route["model_id"], {}).get("efforts", ())):
            raise ValueError("unsupported runtime source for " + route["provider"])
    return dict(route)


def qualify_runtime(root, plan_ref, dispatch_ref, rollout_ref):
    """Read hub-pinned artifacts and return the original runtime envelope only.

    No test, verdict or card status is inferred here. The hub still normalizes
    the whole capture and reconciles its receipts against the sealed assignment.
    """
    import campaign_guard as guard
    from report_adapter import observe_codex

    root = Path(root).resolve()
    plan = guard.artifact(root, plan_ref, True)
    dispatch = guard.artifact(root, dispatch_ref, True)
    guard.validate_plan(plan)
    guard.envelope(dispatch, plan)
    guard.require(dispatch.get("cohort_id") == plan["cohort_id"] and
                  dispatch.get("plan_sha256") == plan_ref["sha256"], "stale reviewer dispatch")
    for field in ("agent_id", "invocation_id"):
        value = dispatch.get(field)
        guard.require(isinstance(value, str) and value.strip() and value == value.strip(),
                      "missing or invalid " + field)
    guard.require(dispatch["agent_id"] != plan["controller_id"] and
                  dispatch["agent_id"] not in plan["author_ids"], "reviewer is not independent")
    if plan["reviewer_route"]["provider"] == "gemini":
        from native_admission import reviewer
        guard.require("native_intent" in dispatch, "unsupported runtime source for gemini")
        return reviewer(root, plan_ref, dispatch_ref, rollout_ref)
    route = resolve_reviewer_route(sealed_route=plan["reviewer_route"])
    rollout = guard.artifact(root, rollout_ref)
    observed = observe_codex(rollout.splitlines(), dispatch)
    guard.require(observed.get("completed") is True and
                  all(observed.get(k) == v for k, v in route.items()),
                  "observed reviewer differs from sealed route")
    return dict(observed, rollout=dict(rollout_ref))


# Only the selected host supplies inventory. Presence here describes a profile,
# never an entitlement, runtime observation or cross-provider bridge.
_HOSTS = {"openai-codex": ("openai", "codex"),
          "gemini-native": ("gemini", "native"),
          "claude-native": ("claude", "native")}
_AUTHOR = ("profile-bounded", "profile-difficult")
_ALIASES = {"coordinator": ("current-session",),
            "bounded_author": _AUTHOR, "author": _AUTHOR,
            "difficult_author": ("profile-difficult",),
            "mapper": _AUTHOR, "hub": _AUTHOR,
            "bookkeeping": ("deterministic-first",),
            "certifier": ("sealed-contract",)}
_CONTROLS = {"model_id", "effort", "tier"}


def default_profile():
    return "openai-codex"


def _text(value):
    return type(value) is str and value and value.isprintable() and value == value.strip()


def _object(value, required, optional=()):
    if (type(value) is not dict or not set(required) <= value.keys()
            or value.keys() - set(required) - set(optional)):
        raise ValueError("missing or unexpected provider fields")


def validate_role_settings(role, settings):
    _object(settings, (), {"profile", "alias"} | _CONTROLS)
    if not _text(role) or role not in _ALIASES or not all(map(_text, settings.values())):
        raise ValueError("invalid role or role setting")
    if settings.get("profile", default_profile()) not in _HOSTS:
        raise ValueError("unknown host profile")
    choices = _ALIASES[role]
    if settings.get("alias", choices[0]) not in choices:
        raise ValueError("unknown or incompatible role alias")
    if role == "bookkeeping" and settings.keys() & _CONTROLS:
        raise ValueError("deterministic bookkeeping takes no model settings")


def role_inventory(capabilities, role):
    """Legacy single-host callers and explicit independently supplied lanes."""
    if capabilities is None:
        return None
    if type(capabilities) is dict and "profile" not in capabilities:
        _object(capabilities, {"operation", "certifier"})
        for value in capabilities.values():
            _inventory(value)
        return capabilities["certifier" if role == "certifier" else "operation"]
    _inventory(capabilities)
    return capabilities


def _native_controls(caps):
    return (caps is not None and caps["profile"] == "gemini-native"
            and caps.get("host") == "antigravity" and "qualification_ref" in caps)


def _inventory(caps):
    import re

    _object(caps, {"profile", "models"}, {"current", "host", "qualification_ref"})
    if "host" in caps or "qualification_ref" in caps:
        if not _native_controls(caps):
            raise ValueError("unsupported native inventory")
        _object(caps["qualification_ref"], {"path", "sha256"})
        ref = caps["qualification_ref"]
        if not _text(ref["path"]) or not re.fullmatch("[0-9a-f]{64}", str(ref["sha256"])):
            raise ValueError("invalid qualification reference")
    models = caps["models"]
    if not _text(caps["profile"]) or caps["profile"] not in _HOSTS or type(models) is not dict:
        raise ValueError("invalid capability inventory")
    for name, controls in models.items():
        if not _text(name) or (caps['profile'] == default_profile() and not re.fullmatch(
                r"gpt-\d+(?:\.\d+)*(?:-[a-z0-9]+)*", name)):
            raise ValueError("invalid model ID")
        _object(controls, {"efforts"}, {"tiers"})
        for options in controls.values():
            if (type(options) is not list or not all(map(_text, options))
                    or len(options) != len(set(options))):
                raise ValueError("invalid or duplicate native controls")
    if "current" in caps:
        _object(caps["current"], {"model_id", "effort"}, {"tier"})
        if not all(map(_text, caps["current"].values())):
            raise ValueError("invalid current session facts")


def _codex_defaults(models, alias):
    import re

    # Never manufacture a model ID. Compare live versions as numeric tuples.
    versions = {}
    for name in models:
        match = re.fullmatch(r"gpt-(6(?:\.\d+)*)-sol", name)
        if match:
            versions[name] = tuple(map(int, match[1].split(".")))
    return max(versions, key=versions.get, default=None), (
        "high" if alias == "profile-difficult" else "medium"
    )


def resolve_role(role, settings, *, capabilities=None, reviewer_route=None):
    """Translate explicit controls against controller-supplied native facts.

    The inventory is separate from the untrusted policy layers. Availability
    describes controls for planning only. It cannot certify an invocation.
    """
    validate_role_settings(role, settings)
    capabilities = role_inventory(capabilities, role)
    alias = settings.get("alias", _ALIASES[role][0])
    profile = settings.get("profile", default_profile())
    if role == "certifier":
        contract = resolve_reviewer_route(sealed_route=reviewer_route, capabilities=capabilities)
        profile = "gemini-native" if contract["provider"] == "gemini" else default_profile()
        if any(k in settings and settings[k] != contract[k] for k in ("model_id", "effort")):
            raise ValueError("role settings conflict with sealed reviewer route")
    provider, host = _HOSTS[profile]
    result = dict(profile=profile, provider=provider, host=host, role=role, alias=alias,
                  model_id=None, effort=None, tier=None, available=False, reason=None)
    if role == "bookkeeping":
        return dict(result, available=True)
    if capabilities is None or capabilities["profile"] != profile:
        return dict(result, reason="selected host inventory unavailable")
    models = capabilities["models"]
    if role == "coordinator":
        current = capabilities.get("current")
        if not current:
            return dict(result, reason="current session settings unknown")
        result.update(current)
        if any(settings[k] != current.get(k) for k in settings.keys() & _CONTROLS):
            return dict(result, reason="requested settings differ from current session")
        return dict(result, available=True)
    if profile == "gemini-native":
        if not _native_controls(capabilities):
            return dict(result, reason="native runtime observer unavailable")
        result["host"] = capabilities["host"]
        model = "gemini-helium"
        effort = contract["effort"] if role == "certifier" else settings.get(
            "effort", "high" if role in {"hub", "difficult_author"} or alias == "profile-difficult" else "medium")
        if (settings.get("model_id", model) != model or effort not in {"low", "medium", "high"}
                or "tier" in settings):
            raise ValueError("unsupported Antigravity model or effort")
    elif profile != default_profile():
        return dict(result, reason="native runtime observer unavailable")
    elif role == "certifier":
        model, effort = contract["model_id"], contract["effort"]
    else:
        model, effort = _codex_defaults(models, alias)
        model = settings.get("model_id", model)
        effort = settings.get("effort", effort)
    if model not in models:
        if "model_id" in settings:
            raise ValueError("requested model is unavailable")
        return dict(result, reason="profile model unavailable")
    if effort not in models[model]["efforts"]:
        if "effort" in settings:
            raise ValueError("requested effort is unavailable")
        return dict(result, reason="profile effort unavailable")
    if "tier" in settings and settings["tier"] not in models[model].get("tiers", ()):
        raise ValueError("requested service tier is not exposed")
    return dict(result, model_id=model, effort=effort, tier=settings.get("tier"), available=True)


def qualify_reconciled_lane(root, *, plan_ref, assignment_ref, dispatch_ref,
                            submissions_ref, observations_ref):
    """Replay a controller-selected production observation at its original pin.

    This checks one historical cohort only. It neither changes its verdict nor
    authorizes that lane for a different role, family, candidate or host.
    """
    import campaign_guard as guard

    root = Path(root).resolve()

    def read(ref):
        return guard.artifact(root, ref, True)

    plan = read(plan_ref)
    observations = read(observations_ref)
    runtime = read(observations["runtime"])
    raw = read(runtime["raw_observation"])
    observed = qualify_runtime(root, plan_ref, dispatch_ref, raw["rollout"])
    guard.require(raw == observed and runtime == dict(raw, raw_observation=runtime["raw_observation"]),
                  "runtime source mismatch")
    result = guard.reconcile(plan, read(submissions_ref), observations, root,
                             assignment=read(assignment_ref),
                             assignment_sha256=assignment_ref["sha256"],
                             plan_sha256=plan_ref["sha256"])
    guard.require(not result["errors"] and result["cohort_complete_at_candidate"],
                  "incomplete qualification cohort")
    return dict(observed, observations_sha256=observations_ref["sha256"],
                dispatch_sha256=dispatch_ref["sha256"], tier=None)


def verify_prospective_policy(root, *, authority_ref, policy_ref, predecessor_ref,
                              successor_ref, qualification):
    """Bind one prospective plan to a policy and a real prior qualification.

    The leased controller selects the authenticated authority digest separately
    from configuration. As in the guard, private receipts require a trusted hub.
    Never replace a sealed route, promote an old observation or write a seal.
    """
    import campaign_guard as guard

    root = Path(root).resolve()
    predecessor, successor, policy, authority = (
        guard.artifact(root, ref, True)
        for ref in (predecessor_ref, successor_ref, policy_ref, authority_ref)
    )
    guard.validate_plan(predecessor)
    guard.validate_plan(successor)
    guard.require(predecessor_ref["sha256"] != successor_ref["sha256"] and
                  (predecessor["run_id"], predecessor["cohort_id"]) !=
                  (successor["run_id"], successor["cohort_id"]), "fresh prospective seal required")
    is_native = successor["reviewer_route"]["provider"] == "gemini"
    _object(qualification, {"plan_ref", "native_ref"} if is_native else {
        "plan_ref", "assignment_ref", "dispatch_ref", "submissions_ref", "observations_ref"})
    guard.require(qualification["plan_ref"]["sha256"] != successor_ref["sha256"],
                  "cannot qualify a plan using its own evidence")
    guard.require(authority == {
        "action": "authorize_prospective_reviewer",
        "controller_id": successor["controller_id"],
        "run_id": successor["run_id"],
        "policy_sha256": policy_ref["sha256"],
    }, "missing explicit controller authority")
    route = successor["reviewer_route"]
    guard.require(policy == {
        "reviewer_route": route,
        "predecessor_sha256": predecessor_ref["sha256"],
        "successor_sha256": successor_ref["sha256"],
        "qualification": qualification,
    }, "incorrect prospective policy binding")
    if is_native:
        from native_admission import replay
        observed, intent = replay(root, qualification["native_ref"], purpose="probe", role="certifier")
        guard.require(intent["plan"] == qualification["plan_ref"] == predecessor_ref
                      and intent["control"]["controller_id"] == successor["controller_id"]
                      and intent["candidate"] == successor["candidate"]
                      and observed["agent_id"] not in successor["author_ids"]
                      and observed["agent_id"] != successor["controller_id"],
                      "different native qualification scope")
        validate_reviewer_route(route)
        effective = route
    else:
        effective = resolve_reviewer_route(route, allow_override=True)
        observed = qualify_reconciled_lane(root, **qualification)
    guard.require(all(observed.get(k) == v for k, v in effective.items()),
                  "qualification belongs to another reviewer lane")
    return {"policy_sha256": policy_ref["sha256"], "authority_sha256": authority_ref["sha256"],
            "predecessor_sha256": predecessor_ref["sha256"], "plan_sha256": successor_ref["sha256"],
            "reviewer_route": effective, "qualification": observed}
