"""Count baseline dependencies and actual compiled uses without awarding any native credit."""

from collections import Counter, defaultdict

import case_map


class CapabilityDemand:
    """Consume each checked_groups result once, after the projection validates."""

    def __init__(self, summary):
        self.source = summary
        self.source_sha = case_map.sha(summary)
        self.manifest, self.rows = case_map.baseline(summary)
        self.seen = set()
        self.counts = defaultdict(Counter)
        missing = {d for x in self.rows.values() for d in x["dependencies"] if d not in self.rows}
        if missing:
            raise ValueError(f"Unknown frozen capability dependencies: {sorted(missing)}")
        self.closure = {key: case_map.reach(self.rows, [key]) for key in self.rows}
        for identity in self.rows:
            self.counts["baseline_dependents"].update(self.closure[identity])

    def record(self, cards, projection):
        issues = {row["oracle_id"]: row for row in projection["issues"]}
        ids = {card["oracle_id"] for card in cards}
        if len(ids) != len(cards) or ids.intersection(self.seen):
            raise ValueError("Repeated card in capability demand analysis")
        if len(issues) != len(projection["issues"]) or not issues.keys() <= ids:
            raise ValueError("Inconsistent capability demand projection")
        self.seen.update(ids)
        for card in cards:
            issue = issues.get(card["oracle_id"])
            blocked = {entry["key"] for entry in issue["ability_issues"]} if issue else set()
            strict = card.get("runtime_binding", {}).get("strict_capability_ready") is True
            uses = defaultdict(set)
            for node in card.get("program", {}).get("abilities", []):
                runtime = node["runtime"]
                if runtime["trust_level"] != "trusted" or runtime["requires_arbiter"] is not False:
                    continue
                caps = set(node["capability_dependencies"])
                if missing := caps.difference(self.rows):
                    raise ValueError(
                        f"Trusted ability outside the supplied registry on {card['oracle_id']}: {sorted(missing)}"
                    )
                gap = node["semantic_key"] in blocked
                origin = "strict" if strict else "sibling"
                uses[origin + ("_rejected" if gap else "_translated")].update(caps)
                if strict and gap and len(blocked) == 1:
                    uses["strict_only_rejection"].update(caps)
            for field, direct in uses.items():
                self.counts[field + "_direct"].update(direct)
                self.counts[field + "_reachable"].update(set().union(*(self.closure[k] for k in direct)))

    def summary(self):
        if (case_map.sha(self.source) != self.source_sha
                or case_map.sha(self.source.with_name(self.manifest["ledger"])) != self.manifest["sha256"]):
            raise ValueError("Frozen capability baseline changed during analysis")
        return {
            "baseline_summary_sha256": self.source_sha,
            "cards_checked": len(self.seen),
            "unit": ("Distinct cards per use field. baseline_dependents counts registry rows. "
                     "Reachability includes self."),
            "meaning": ("Structural uses of trusted abilities. A sibling belongs to an incompletely bound card. "
                        "strict_only_rejection means a strictly bound card has one rejected ability. "
                        "A shared dependency need not be the cause of a rejection. No runtime or admission credit."),
            "baseline_commit": self.manifest["head"],
            "baseline_ledger_sha256": self.manifest["sha256"],
            "capabilities": {
                key: {field: nums[key] for field, nums in sorted(self.counts.items()) if nums[key]}
                for key in sorted(self.rows)
            },
        }
