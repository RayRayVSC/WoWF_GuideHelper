"""The Stormwind Keep quest can turn guards into hostile elites.
No unattended entry. NPC IDs may also appear on other maps.
"""
THRONE = frozenset(("1748", "1749", "7410", "14981", "15008", "15351", "263349"))


def throne(n):
    return getattr(n, "map_id", None) == 1453 and str(getattr(n, "npc_id", "")) in THRONE


def batch_selection(map_id, targets, allowed, force):
    # force is the driver's single named visit. Campaigns (including
    # campaign --ids and --revisit) cannot answer the menu's second prompt.
    if map_id != 1453 or force:
        return allowed
    all_ids = {t["npc_id"] for t in targets}
    if not all_ids.intersection(THRONE):
        return allowed
    return (all_ids if allowed is None else allowed) - THRONE
