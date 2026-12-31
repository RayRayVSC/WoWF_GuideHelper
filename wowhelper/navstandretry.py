"""A rejected destination floor is specific to that stand, before any motion."""


def next_proven(driver, nid, options, index, before, status, detail, budget):
    if (status != "failed" or not detail.startswith("unreached: level_unknown_goal:")
            or not driver.menu_handoff or not driver.cfg.get("talk_no_look")
            or str(getattr(driver.ex, "keep_npc", "")) != str(nid)
            or before != (driver.leg_no, tuple(driver.pos[:2]))
            or index+1 >= len(options) or driver.budget_left(budget)):
        return False
    # Both come from this NPC's already floor-filtered list, not a generated
    # approach. The entire normal route and interaction checks still follow.
    a,b = options[index:index+2]
    return (all(o.get("why","").startswith("proven standing spot") for o in (a,b))
            and tuple(a["goal"]) != tuple(b["goal"]))


def key_order(driver, options, nid, label):
    """Prefer an already allowed window stand with floor proof and a confirmed key."""
    if (nid != "270581" or len(options)<2 or not driver.cfg.get("spot_bearing_memory", True)
            or str(getattr(driver.ex, "keep_npc", "")) != nid
            or not driver.cfg.get("level_goal_proof_line", True)):
        return options
    import navmap
    m = driver.m
    for i,o in enumerate(options):
        if not o.get("why","").startswith("proven standing spot"):
            break
        g = o["goal"]
        if not m.in_levels(*g):
            return options
        proof = m.level_proof_lines(*g)
        if not proof:
            continue
        bearing = driver.learned_bearing(nid, g, 0.03, one_press_only=True)
        if not bearing or not bearing.get("one_press"):
            continue
        nodes, _ = m.level_goal(*m.to_yd(*g), min(o["snap"],navmap.LEVEL_GOAL_YD), proof=proof)
        if not nodes:
            continue
        if i == 0:
            return options
        driver.log("%s: testing proven stand %.4f,%.4f first (verified single key, recorded floor)" %
                   (label,g[0],g[1]))
        return [o]+options[:i]+options[i+1:]
    return options
