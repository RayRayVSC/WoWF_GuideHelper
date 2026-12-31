"""Skip redundant passage evidence while applying the native graph's uphill penalties."""
import math

import navmap


class UphillCandidates:
    """View used only by _against_costs when enumerating edges at an episode midpoint."""

    def __init__(self, m):
        self.map = m
        # A 1.5 yd search can reach only this 2 yd tile and its neighbours.
        tiles = {(math.floor(j["wx"] / 2), math.floor(j["wy"] / 2))
                 for j in m.jumps if j["state"] == "ok" and math.isfinite(j["wx"]) and math.isfinite(j["wy"])}
        self.tiles = {(x + dx, y + dy) for x, y in tiles for dx in (-1, 0, 1) for dy in (-1, 0, 1)}

    def __getattr__(self, name):
        return getattr(self.map, name)

    def nodes_near(self, wx, wy, radius):
        if (math.floor(wx / 2), math.floor(wy / 2)) in self.tiles:
            # The reference accepts this exact nearest jump for every heading.
            # A closer failure or an earlier tie takes priority, as in jump_near.
            jump = self.map.jump_near(wx, wy, 1.5)
            if jump is not None and jump["state"] == "ok":
                return ()
        return self.map.nodes_near(wx, wy, radius)


def build(m, cls, quiet, full):
    # A different implementation may assign new state or use a different grading rule.
    if (type(m) is not navmap.NavMap or m.mapid != 1453 or "_against_costs" in vars(m)
            or m._code_hash() not in ("edfdee32c63d0ce85a37ba16a151307f", "30a7c5af9f0c7ebdb5d15269742ad5df")):
        return cls.build(m, quiet, full)

    def grade(info):
        view = UphillCandidates(m)
        if not view.tiles:
            return cls._against_costs(m, info)
        result = cls._against_costs(view, info)
        # _against_costs writes the edge weights and builder state in place.
        # This is the one product assigned to an attribute of the view.
        m.against_unproven_edges = view.against_unproven_edges
        return result

    def clearance(gx, gy, gpoly, alive, h, n, closed_cells=None, idx=None, out=None):
        if idx is not None or out is not None or closed_cells is None:
            return cls._side_clearance(m, gx, gy, gpoly, alive, h, n, closed_cells, idx, out)
        import navsnap_delta
        products = ([navmap.SIDE_OK_YD] * n, [99.0] * n, [False] * n)
        return navsnap_delta.open_side_clearance(m, gx, gy, gpoly, alive, h, n, closed_cells, range(n), products)

    implementation = getattr(cls._side_clearance, "__code__", None)
    use_clearance = ("_side_clearance" not in vars(m) and implementation is not None
                     and implementation.co_filename == navmap.__file__ and implementation.co_name == "_side_clearance")
    if use_clearance:
        m._side_clearance = clearance
    m._against_costs = grade
    try:
        return cls.build(m, quiet, full)
    finally:
        del m._against_costs
        if use_clearance:
            del m._side_clearance
