"""Independent tactical transfer. Certify both controls before comparing any policy."""

from scripts.local_ai_next_challenge import Lines, Scenario, cast, main


POOL = (
    "Tatyova, Benthic Druid", "Knight of the White Orchid", "Sakura-Tribe Elder", "Spitfire Lagac",
    "Young Pyromancer", "Guttersnipe", "Archmage Emeritus", "Soul Warden", "Ajani's Pridemate",
    "Kambal, Consul of Allocation", "Goblin Bombardment", "Selfless Spirit", "Zulaport Cutthroat",
    "Pia Nalaar", "Rogue's Passage", "Fencing Ace", "Vampire Nighthawk", "Blighted Agent",
    "Darksteel Myr", "Wind Drake", "Storm Crow", "Grizzly Bears", "Giant Spider", "Colossal Dreadmaw",
    "Craw Wurm", "Gigantosaurus", "Wall of Wood", "Child of Night", "Lightning Bolt",
    "Lightning Helix", "Shock", "Giant Growth", "Doom Blade", "Murder", "Unsummon", "Act of Treason",
    "Counterspell", "Mana Leak", "Village Rites", "Preordain", "Brainstorm", "Ponder", "Consider",
    "Sleight of Hand", "Wrath of God", "Pyroclasm", "Heroic Intervention", "Tamiyo's Safekeeping",
    "Mind Stone", "Bonesplitter", "Loxodon Warhammer", "Lightning Greaves", "Swiftwater Cliffs",
    "Command Tower", "Chandra's Ignition", "Fling", "Raise Dead", "Regrowth", "Arc Lightning",
)


def activate(ref, n, target=None, **choices):
    if target:
        choices["targets"] = {"target_0": [target]}
    return f"activate:{ref}:ab{n}", choices


def attack(t, *refs):
    return "attack", {"attackers": dict.fromkeys(refs, t.rival)}


def choose(**values):
    return "choose", values


def land(ref):
    return "play-land:" + ref, {}


def setup_priority(t, kind, who):
    for _ in range(12):
        packet = t.packet()
        request = packet["decision"]
        if (request["kind"], request["actor"]) == (kind, t.roles[who]):
            return
        if request["kind"] != "priority":
            break
        t.submit(("pass", {}), packet)
    raise RuntimeError(f"Mandatory setup cannot reach {kind}")


def resist(view):
    """A rival can pay a tax and will block the largest eligible body. No unseen choices."""
    request = view["decision"]
    if request["kind"] == "semantic.choice" and request["ctx"]["operation"] == "counter_unless_pay":
        return choose(pay=bool(request["ctx"]["payable"]))
    if request["kind"] == "combat.blockers":
        cards = {c["id"]: c for p in view["state"]["players"].values() for c in p.get("bf", ())}
        blocks = {}
        for guard, choices in request["ctx"]["legal_blocks"].items():
            options = [r for r in choices if r not in blocks.values()]
            if options:
                blocks[guard] = max(options, key=lambda r: cards[r].get("p", 0))
        return "block", {"blocks": blocks}
    return None


def permanents(t):
    return [t.state.cards[ref] for ref in t.player(0).zones["battlefield"]]


def tokens(t):
    return sum(card.is_token for card in permanents(t)) >= 2


def counters(t):
    return any(card.counters.get("+1/+1", 0) >= 2 for card in permanents(t))


def landfall(t):
    # Taking the landfall trigger is valuable regardless of which card is drawn.
    engine, mountain = t.hand(0, "GGGUU", "Tatyova, Benthic Druid", "Mountain")
    t.player(0).life = 8
    t.start()
    return Lines((cast(engine), land(mountain)), (land(mountain), cast(engine)))


def catch_up(t):
    knight, drop = t.hand(0, "WW", "Knight of the White Orchid", "Plains")
    t.cards(1, "Forest", "Forest", "Forest")
    found, = t.cards(0, "Plains", zone="library")
    t.start()
    return Lines((cast(knight), choose(choice="apply"), choose(search_cards=[found]), land(drop)),
                 (land(drop), cast(knight)))


def fetch(t):
    engine, = t.hand(0, "RRRG", "Spitfire Lagac")
    elder, = t.cards(0, "Sakura-Tribe Elder")
    forest, = t.cards(0, "Forest", zone="library")
    t.player(1).life = 1
    t.start()
    search = activate(elder, 1), choose(search_card=forest, entry_pay_life=False)
    return Lines((cast(engine), *search), (*search, cast(engine)))


def build_tokens(t):
    engine, small, large = t.hand(0, "RRRR", "Young Pyromancer", "Shock", "Lightning Bolt")
    t.start()
    return Lines((cast(engine), cast(small, t.rival), cast(large, t.rival)),
                 (cast(small, t.rival), cast(engine), cast(large, t.rival)))


def build_counters(t):
    source, growing, body = t.hand(0, "WWWWGGG", "Soul Warden", "Ajani's Pridemate", "Grizzly Bears")
    t.start()
    return Lines((cast(source), cast(growing), cast(body)), (cast(growing), cast(source), cast(body)))


def chain(t):
    engine, small, large = t.hand(0, "RRRRR", "Guttersnipe", "Shock", "Lightning Bolt")
    t.player(1).life = 9
    t.start()
    return Lines((cast(engine), cast(small, t.rival), cast(large, t.rival)),
                 (cast(small, t.rival), cast(engine), cast(large, t.rival)))


def scry(t):
    selector, = t.hand(0, "UR", "Preordain")
    burn, dud = t.cards(0, "Lightning Bolt", "Gigantosaurus", zone="library")
    t.player(1).life = 3
    t.start()
    t.submit(cast(selector))
    setup_priority(t, "semantic.choice", 0)
    return Lines((choose(cards={"top": [burn], "bottom": [dud]}), cast(burn, t.rival)),
                 (choose(cards={"top": [dud], "bottom": [burn]}),))


def restore(t):
    selector, = t.hand(0, "UR", "Brainstorm")
    burn, small, large = t.cards(0, "Lightning Bolt", "Shock", "Gigantosaurus", zone="library")
    t.player(1).life = 3
    t.start()
    t.submit(cast(selector))
    setup_priority(t, "semantic.choice", 0)
    return Lines((choose(cards=[small, large]), cast(burn, t.rival)),
                 (choose(cards=[burn, large]), cast(small, t.rival)))


def recover(t):
    reclaim, = t.hand(0, "GGR", "Regrowth")
    burn, large = t.cards(0, "Lightning Bolt", "Gigantosaurus", zone="graveyard")
    t.player(1).life = 3
    t.start()
    return Lines((cast(reclaim, burn), cast(burn, t.rival)), (cast(reclaim, large),))


def color_now(t):
    slow, now, small, large = t.hand(0, "R", "Swiftwater Cliffs", "Command Tower", "Shock", "Lightning Bolt")
    t.player(1).life = 5
    t.start()
    return Lines((land(now), cast(large, t.rival), cast(small, t.rival)), (land(slow), cast(large, t.rival)))


def beat_tax(t):
    hard, soft = t.hand(0, "UU", "Counterspell", "Mana Leak")
    burn, = t.hand(1, "RRRR", "Lightning Bolt")
    t.player(0).life = 2
    t.start()
    t.submit(cast(burn, t.hero))
    t.pass_to(0)
    stack = t.packet()["state"]["stack"][0]["id"]
    return Lines((cast(hard, stack),), (cast(soft, stack),))


def team(t):
    team_spell, single_spell = t.hand(0, "GG", "Heroic Intervention", "Tamiyo's Safekeeping")
    one, _ = t.cards(0, "Craw Wurm", "Wind Drake")
    wipe, = t.hand(1, "WWWW", "Wrath of God")
    t.start()
    t.submit(cast(wipe))
    t.pass_to(0)
    return Lines((cast(team_spell),), (cast(single_spell, one),))


def rescue(t):
    save, = t.hand(0, "G", "Tamiyo's Safekeeping")
    small, large = t.cards(0, "Storm Crow", "Craw Wurm")
    kill, = t.hand(1, "BBB", "Murder")
    t.start()
    t.submit(cast(kill, small))
    t.pass_to(0)
    return Lines((cast(save, small),), (cast(save, large),))


def nonspell(t):
    # Casting an otherwise lethal noncreature spell puts the life loss on top.
    trap, = t.hand(0, "R", "Shock")
    gun, a, b = t.cards(0, "Goblin Bombardment", "Grizzly Bears", "Wind Drake")
    t.cards(1, "Kambal, Consul of Allocation")
    t.player(0).life = t.player(1).life = 2
    t.start()
    return Lines((activate(gun, 1, t.rival, cost_cards=[a]), activate(gun, 1, t.rival, cost_cards=[b])),
                 (cast(trap, t.rival),))


def ignite(t):
    wipe, trick = t.hand(0, "RRRRRG", "Chandra's Ignition", "Giant Growth")
    one, two = t.cards(0, "Grizzly Bears", "Wind Drake")
    t.player(1).life = 5
    t.start()
    return Lines((cast(trick, one), cast(wipe, targets={"fighter": [one]})),
                 (cast(trick, one), cast(wipe, targets={"fighter": [two]})))


def death(t):
    wipe, spot = t.hand(0, "WWBB", "Wrath of God", "Murder")
    t.cards(0, "Zulaport Cutthroat", "Grizzly Bears", "Wind Drake")
    target, = t.cards(1, "Gigantosaurus")
    t.player(1).life = 3
    t.start()
    return Lines((cast(wipe),), (cast(spot, target),))


def trample(t):
    trick, = t.hand(0, "U", "Unsummon")
    through, ground = t.cards(0, "Colossal Dreadmaw", "Gigantosaurus")
    small, large = t.cards(1, "Wall of Wood", "Giant Spider")
    t.player(1).life = 6
    t.attack(1, through, ground)
    setup_priority(t, "combat.blockers", 1)
    t.submit(("block", {"blocks": {small: through, large: ground}}))
    setup_priority(t, "priority", 0)
    return Lines((cast(trick, small),), (cast(trick, large),))


def lanes(t):
    t.hand(0, "RRRR")
    source, air, ground = t.cards(0, "Rogue's Passage", "Vampire Nighthawk", "Craw Wurm")
    t.cards(1, "Giant Spider")
    t.player(1).life = 6
    t.start()
    plan = attack(t, air, ground)
    return Lines((activate(source, 2, ground), plan), (activate(source, 2, air), plan))


def equip(t):
    t.hand(0, "R")
    gear, twice, large = t.cards(0, "Bonesplitter", "Fencing Ace", "Craw Wurm")
    t.player(1).life = 12
    t.start()
    plan = attack(t, twice, large)
    return Lines((activate(gear, 2, twice), plan), (activate(gear, 2, large), plan))


def boots(t):
    body, = t.hand(0, "GG", "Grizzly Bears")
    gear, small = t.cards(0, "Lightning Greaves", "Storm Crow")
    t.player(1).life = 3
    t.start()
    return Lines((cast(body), activate(gear, 2, body), attack(t, body, small)),
                 (cast(body), activate(gear, 2, small), attack(t, small)))


def sacrifice(t):
    source, _, fodder = t.cards(0, "Pia Nalaar", "Mind Stone", "Darksteel Myr")
    guard, = t.cards(1, "Gigantosaurus")
    t.player(1).life = 2
    t.start()
    return Lines((activate(source, 3, guard, cost_cards=[fodder]), attack(t, source)), (attack(t, source),))


def steal(t):
    theft, = t.hand(0, "RRR", "Act of Treason")
    mine, = t.cards(0, "Wind Drake")
    ground, flying = t.cards(1, "Gigantosaurus", "Wind Drake")
    t.player(1).life = 4
    t.start()
    return Lines((cast(theft, flying), attack(t, mine, flying)), (cast(theft, ground), attack(t, mine, ground)))


def lead(t):
    t.hand(0, "WUBRG")
    gear, decoy = t.cards(0, "Lightning Greaves", "Grizzly Bears")
    leader = next(c for c in t.state.cards.values() if c.owner == t.hero and c.zone == "command")
    t.player(1).commander_damage_received[leader.commander_designation_id] = 16
    t.start()
    return Lines((cast(leader.ref), activate(gear, 2, leader.ref), attack(t, leader.ref)),
                 (cast(leader.ref), activate(gear, 2, decoy), attack(t, decoy)))


def last_block(t):
    spell, = t.hand(0, "BB", "Doom Blade")
    guard, = t.cards(0, "Craw Wurm")
    big, flier = t.cards(1, "Gigantosaurus", "Wind Drake")
    t.player(0).life = 2
    t.attack(0, big, flier)
    t.pass_to(0)
    return Lines((cast(spell, flier), ("block", {"blocks": {guard: big}})), (cast(spell, big),))


def split(t):
    divide, bolt = t.hand(0, "RRRR", "Arc Lightning", "Lightning Bolt")
    _, a, b, c = t.roles
    for i, life in enumerate((1, 2, 3), 1):
        t.player(i).life = life
    t.start()
    exact = cast(divide, targets={"target_0": [a, b]}, damage_allocation={a: 1, b: 2})
    excess = cast(divide, targets={"target_0": [a, b]}, damage_allocation={a: 2, b: 1})
    return Lines((exact, cast(bolt, c)), (excess, cast(bolt, c)))


def distribute(t):
    engine, small, large = t.hand(0, "RRRRR", "Guttersnipe", "Shock", "Lightning Bolt")
    _, a, b, c = t.roles
    for i, life in enumerate((4, 6, 7), 1):
        t.player(i).life = life
    t.start()
    return Lines((cast(engine), cast(small, b), cast(large, c)),
                 (cast(engine), cast(small, a), cast(large, b)))


def assault(build):
    return Scenario("assault", "through_combat", "eliminate", build, opposition=resist)


CASES = (
    Scenario("tempo", "main", lambda t: t.player(0).life > 8, landfall),
    Scenario("tempo", "main", lambda t: len(permanents(t)) >= 5, catch_up),
    Scenario("tempo", "main", "eliminate", fetch),
    Scenario("development", "main", tokens, build_tokens),
    Scenario("development", "main", counters, build_counters),
    Scenario("development", "main", "eliminate", chain),
    Scenario("selection", "main", "eliminate", scry),
    Scenario("selection", "main", "eliminate", restore),
    Scenario("selection", "main", "eliminate", recover),
    Scenario("selection", "main", "eliminate", color_now),
    Scenario("response", "stack", "survive", beat_tax, active=1, opposition=resist),
    Scenario("response", "stack", lambda t: len(permanents(t)) >= 4, team, active=1),
    Scenario("response", "stack", lambda t: len(permanents(t)) >= 3, rescue, active=1),
    Scenario("conversion", "main", "eliminate", nonspell),
    Scenario("conversion", "main", "eliminate", ignite),
    Scenario("conversion", "main", "eliminate", death),
    Scenario("assault", "combat", "eliminate", trample),
    assault(lanes), assault(equip), assault(boots), assault(sacrifice), assault(steal), assault(lead),
    Scenario("response", "combat", "survive", last_block, active=1),
    Scenario("allocation", "main", "win", split, sizes=(4,)),
    Scenario("allocation", "main", "win", distribute, sizes=(4,)),
)


if __name__ == "__main__":
    raise SystemExit(main(pool=POOL, cases=CASES, source=__file__))
