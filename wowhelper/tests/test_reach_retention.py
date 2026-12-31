"""Keep the failure evidence only for the bounded set of goals it belongs to."""
import navmap


def two_parts(length, isolated):
    m = navmap.NavMap.__new__(navmap.NavMap)
    count = length + isolated
    m.gadj = [[(n + 1, 1.)] if n + 1 < length else [] for n in range(count)]
    m.gx = list(range(count))
    m.gy = [0.] * count
    m.gcov = [True] * count
    return m


def test_unreachable_targets_release_their_dead_nodes_when_evicted():
    length = 300
    m = two_parts(length, 30)
    for node in range(length, length + 30):
        assert not m._fp_reach_any({node}, [0])
        cache = m._reach_cache
        assert cache["fp_dead"].keys() <= cache["of"].keys()
        assert sum(map(len, cache["fp_dead"].values())) <= navmap.REACH_KEEP * length
    assert [next(iter(key[2])) for key in cache["of"]] == list(range(length + 30 - navmap.REACH_KEEP, length + 30))


def test_full_reverse_search_evicts_traces_and_releases_promoted_goal():
    m = two_parts(30, navmap.REACH_KEEP + 2)
    for j in range(30, 30 + navmap.REACH_KEEP):
        assert not m._fp_reach_any({j}, [0])
    assert m.goal_reach_set({30 + navmap.REACH_KEEP}) == frozenset({30 + navmap.REACH_KEEP})
    assert (False, False, frozenset({30})) not in m._reach_cache["fp_dead"]
    before = list(m._reach_cache["of"])
    assert m.goal_reach_set({31}) == frozenset({31})
    assert list(m._reach_cache["of"]) == before
    assert (False, False, frozenset({31})) not in m._reach_cache["fp_dead"]
    assert m._fp_reach_any({31}, [31])
    assert not m._fp_reach_any({31}, [0])


def test_success_never_allocates_a_dead_set_and_direction_stays_asymmetric():
    m = two_parts(20, 1)
    for j in range(20):
        assert m._fp_reach_any({j}, [0])
    assert not m._reach_cache.get("fp_dead")
    assert not m._fp_reach_any({0}, [19])
    assert m._fp_reach_any({0}, [0])
    assert not m._fp_reach_any({0}, [18])
    assert m._reach_cache["fp_dead"][(False, False, frozenset({0}))] == {18, 19}


def test_build_generation_and_verified_filter_isolate_failures():
    m = two_parts(10, 1)
    m.gcov[3] = False
    assert not m._fp_reach_any({5}, [0], verified_only=True)
    assert m._fp_reach_any({5}, [0])
    assert m.goal_reach_set({5}, verified_only=True) == frozenset({3, 4, 5})
    m.gadj = [list(row) for row in m.gadj]
    m.gadj[0].append((10, 1.))
    assert m._fp_reach_any({10}, [0]) and not m._fp_reach_any({0}, [10])
