"""Use only the practice seat's legal offers and its public view of the table."""

from __future__ import annotations


def academy_action(topic, packet, normal):
    decision = packet["decision"]
    if decision.get("actor") != "B" or packet.get("principal") != "pilot:B":
        return None
    state = packet["state"]
    ctx = decision["ctx"]
    kind = decision["kind"]

    def find(seat, name):
        return next((card["id"] for card in state["players"][seat].get("bf", ())
                     if card.get("n") == name), None)

    if kind == "semantic.choice" and topic == "response" and ctx.get("operation") == "offer_optional_effect":
        for action in decision["legal_actions"]:
            if action["id"] == "choose" and "decline" in action.get("choice_schema", {}).get("legal_values", ()):
                return "choose", {"choice": "decline"}
        return None
    if normal is None:
        return None
    if kind == "combat.blockers" and topic in {"keywords", "strike"}:
        blocker, attacker = ("Runeclaw Bear", "Runeclaw Bear") if topic == "keywords" else (
            "Typhoid Rats", "Knight of Meadowgrain")
        source, target = find("B", blocker), find("A", attacker)
        if source and target and target in ctx["legal_blocks"].get(source, []):
            return "block", {"blocks": {source: target}}
    if kind == "combat.attackers" and topic == "copy":
        flyer = find("B", "Hellkite Punisher")
        if flyer and "A" in ctx["declaration_constraints"]["domains"].get(flyer, []):
            return "attack", {"attackers": {flyer: "A"}}
    if kind == "priority" and not state.get("stack"):
        hand = {c["id"]: c["n"] for c in state["players"]["B"]["hand"]}
        for action in decision["legal_actions"]:
            if action["action"] != "cast":
                continue
            name = hand.get(action.get("card"))
            if topic == "response" and name == "Hatred" and state["turn"]["step"] == "declare_blockers":
                target = find("B", "Savannah Lions")
                if target and state["players"]["B"]["life"] > 34:
                    return action["id"], {"x": 34, "targets": [target]}
            if topic == "attachments" and name == "Unsummon" and find("A", "Holy Strength"):
                target = find("A", "Runeclaw Bear")
                if target:
                    return action["id"], {"targets": [target]}
    return normal
