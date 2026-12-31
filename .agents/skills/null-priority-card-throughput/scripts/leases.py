"""Reserve Oracle IDs and checkpoint file claims inside Journal.update.

The trusted hub supplies inherited = {"ids": [...], "writes": [...]} from
protected assignments and holds, preflights physical paths, and verifies
native and durable receipts. A string reference alone grants no authority.

A seal names key, index (zero based), source (base SHA), commit (immutable
result SHA), handoff and ack (verified durable references), and unresolved
(all remaining writes including outstanding work from earlier checkpoints).
Acknowledge each complete checkpoint before advancing from its commit.
For a newer exact integration source the trusted hub must first verify
that the sealed commit is its ancestor and supply that predecessor SHA.
Release with the final clean seal or a fresh clean repair receipt against
the final commit. Only a confirmed pre-start rejection can cancel a claim
without a seal, using {"key": key, "rejected": native_receipt_reference}.
"""
from copy import deepcopy
from pathlib import PureWindowsPath

from campaign_guard import require, sha
from campaign_planner import _name, _overlap, _paths, _strings


class LeaseConflict(ValueError):
    """Eligible work must wait for another claim."""


def paths(values):
    """Preserve canonical POSIX claims with Windows comparisons."""
    result = _paths(values)
    for path in result:
        require(not any(c in path for c in '<>"|') and
                not any(PureWindowsPath(part).is_reserved() or part == ".git"
                        for part in path.split("/")), "unsafe Windows claim")
    return result


def _ids(values):
    return {v.casefold() for v in _strings(values, "ids")}


def _portfolio_ids(portfolio):
    require(isinstance(portfolio, dict), "invalid portfolio")
    for name in ("id", "owner"):
        _name(portfolio.get(name), name)
    sha(portfolio.get("source"), 40, "portfolio source")
    steps = portfolio.get("checkpoints")
    require(isinstance(steps, list) and steps, "no checkpoints")
    ids = set()
    for step in steps:
        require(isinstance(step, dict), "invalid checkpoint")
        new = _ids(step.get("ids"))
        require(new and len(new) == len(step["ids"]) and not ids & new,
                "empty or repeated checkpoint IDs")
        ids.update(new)
        paths(step.get("writes"))
    if "oracle_ids" in portfolio:
        require(_ids(portfolio["oracle_ids"]) == ids and len(portfolio["oracle_ids"]) == len(ids),
                "checkpoints must partition the declared Oracle IDs")
    return ids


def _held(claim):
    held = paths(claim["unresolved"])
    if len(claim["seals"]) == claim["index"]:
        step = claim["portfolio"]["checkpoints"][claim["index"]]
        held.update(paths(step["writes"]))
    return held


def _receipt(key, claim, receipt, source):
    fields = {"key", "index", "source", "commit", "handoff", "ack", "unresolved"}
    require(isinstance(receipt, dict) and set(receipt) == fields, "incomplete seal")
    require(receipt["key"] == key and type(receipt["index"]) is int and
            receipt["index"] == claim["index"] and receipt["source"] == source,
            "handoff identity mismatch")
    sha(receipt["commit"], 40, "sealed commit")
    for field in ("handoff", "ack"):
        _name(receipt[field], field)
    require(paths(receipt["unresolved"]) <= _held(claim), "unclaimed unresolved write")


class LeaseBook:
    def __init__(self, state):
        self.state = state
        for field in ("claims", "closed", "rejected"):
            require(isinstance(state.setdefault(field, {}), dict), "invalid lease state")
        self.claims = state["claims"]
        self.inherited = state.get("inherited", {"ids": [], "writes": []})
        require(isinstance(self.inherited, dict) and {"ids", "writes"} <= self.inherited.keys(),
                "missing inherited protection")

    def _claim(self, key):
        _name(key, "key")
        require(key in self.claims, "unknown lease")
        return self.claims[key]

    def _conflicts(self, portfolio, index, exclude=None):
        ids = _portfolio_ids(portfolio)
        writes = paths(portfolio["checkpoints"][index]["writes"])
        reasons = []
        if ids & _ids(self.inherited["ids"]):
            reasons.append("protected IDs")
        if _overlap(writes, paths(self.inherited["writes"])):
            reasons.append("protected writes")
        for closed in self.state["closed"].values():
            if ids & _ids(closed["ids"]):
                reasons.append("sealed IDs")
                break
        for key, other in self.claims.items():
            if key == exclude:
                continue
            prior = other["portfolio"]
            if prior["id"] == portfolio["id"] or prior["owner"] == portfolio["owner"]:
                reasons.append("portfolio or owner already assigned")
            if ids & _portfolio_ids(prior):
                reasons.append("reserved IDs")
            if _overlap(writes, _held(other)):
                reasons.append("reserved writes")
        return reasons

    def conflicts(self, portfolio):
        return self._conflicts(portfolio, 0)

    def reserve(self, portfolio, lane, key):
        _name(key, "key")
        _name(lane, "lane")
        require(key not in self.state["closed"] and key not in self.state["rejected"],
                "retired lease key")
        if key in self.claims:
            claim = self.claims[key]
            require(claim["lane"] == lane and claim["portfolio"] == portfolio,
                    "lease key reused")
            return
        reasons = self.conflicts(portfolio)
        if any(c["lane"] == lane for c in self.claims.values()):
            reasons.append("lane already assigned")
        if reasons:
            raise LeaseConflict(", ".join(reasons))
        self.claims[key] = dict(portfolio=deepcopy(portfolio), lane=lane, index=0,
                                source=portfolio["source"], unresolved=[], seals=[])

    def acknowledge(self, key, receipt):
        claim = self._claim(key)
        seals = claim["seals"]
        _receipt(key, claim, receipt, claim["source"])
        if len(seals) > claim["index"]:
            require(seals[-1] == receipt, "cannot rewrite earlier seal")
            return
        seals.append(deepcopy(receipt))
        claim["unresolved"] = receipt["unresolved"].copy()

    def qualified(self, key, index, source, verified_predecessor=None):
        """Check the hub's exact-source observation against the durable seal."""
        seals = self._claim(key)["seals"]
        if type(index) is not int or index <= 0 or len(seals) != index:
            return False
        try:
            sha(source, 40, "qualified source")
        except ValueError:
            return False
        return seals[-1]["commit"] in (source, verified_predecessor)

    def advance(self, key, index, source, verified_predecessor=None):
        claim = self._claim(key)
        portfolio = claim["portfolio"]
        require(type(index) is int and index == claim["index"] + 1 and
                index < len(portfolio["checkpoints"]), "unexpected checkpoint")
        require(self.qualified(key, index, source, verified_predecessor),
                "need acknowledged predecessor and requalified source")
        reasons = self._conflicts(portfolio, index, exclude=key)
        if reasons:
            raise LeaseConflict(", ".join(reasons))
        claim.update(index=index, source=source)

    def release(self, key, receipt):
        claim = self._claim(key)
        seals = claim["seals"]
        if isinstance(receipt, dict) and set(receipt) == {"key", "rejected"}:
            require(receipt["key"] == key and not seals and not claim["unresolved"],
                    "not a pre-start rejection")
            self.state["rejected"][key] = _name(receipt["rejected"], "native rejection")
        else:
            steps = claim["portfolio"]["checkpoints"]
            require(len(seals) == len(steps), "unfinished portfolio")
            if claim["unresolved"]:
                _receipt(key, claim, receipt, seals[-1]["commit"])
                require(not receipt["unresolved"] and receipt["handoff"] != seals[-1]["handoff"]
                        and receipt["ack"] != seals[-1]["ack"], "need clean repair handoff")
            else:
                _receipt(key, claim, receipt, claim["source"])
                require(receipt == seals[-1], "final acknowledgement mismatch")
            self.state["closed"][key] = dict(ids=sorted(_portfolio_ids(claim["portfolio"])),
                                              claim=claim, release=deepcopy(receipt))
        del self.claims[key]
