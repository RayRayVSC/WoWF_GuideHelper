"""Offline snapshot conversion, bounded file I/O and legacy-snapshot migration."""
from pathlib import Path
import pickle
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navmap
import navsnap
import navsnap_delta


def city(root):
    m = navmap.NavMap(9922, mapdir=str(root), scale=(2., 2.))
    m.build_cache_autosave = False
    return m


def write_city(root, incremental, monkeypatch):
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1" if incremental else "0")
    m = city(root)
    m.log_walked("exec:test", [(i, 50+i*.5, 50., "0x20007") for i in range(44)])
    keys, attrs = set(vars(m)), navsnap.pre_attrs(m)
    m.build()
    m.save_build_cache()
    result = navsnap.write_snapshot(m, keys, attrs, navsnap.cache_stat(m), say=lambda line: None)
    return m, Path(navsnap.cache_dir(m))/result["_name"], result


@pytest.mark.parametrize("incremental", [False, True])
def test_writer_and_reader_do_not_copy_whole_pickle_files(tmp_path, monkeypatch, incremental):
    def fail(*args, **kwargs):
        pytest.fail("snapshot made a whole-file bytes copy")
    monkeypatch.setattr(pickle, "dumps", fail)
    monkeypatch.setattr(pickle, "loads", fail)
    m, folder, meta = write_city(tmp_path, incremental, monkeypatch)
    assert navsnap.verify_all(folder, meta) is None
    assert (navsnap_delta.FILENAME in meta["files"]) == incremental
    # A reader of the old pickle format must still accept both files.
    with (folder/"small.pkl").open("rb") as f:
        assert pickle.load(f)["gx"] == m.gx
    if incremental:
        with (folder/navsnap_delta.FILENAME).open("rb") as f:
            assert pickle.load(f)[0] == m._cache_key()
    restored, _, _ = navsnap.load(folder, meta)
    assert restored["gx"] == m.gx and list(restored["gadj"]) == m.gadj


@pytest.mark.parametrize("file_name", ["small.pkl", "builder.pkl"])
@pytest.mark.parametrize("change", ["modified", "truncated", "trailing"])
def test_corruption_rejected_before_unpickle(tmp_path, monkeypatch, file_name, change):
    m, folder, meta = write_city(tmp_path, True, monkeypatch)
    path = folder/file_name
    data = path.read_bytes()
    damaged = {"modified": data[:-1] + bytes([data[-1] ^ 1]), "truncated": data[:-1], "trailing": data+b"x"}
    path.write_bytes(damaged[change])
    def forbidden(*a, **kw):
        pytest.fail("decoded a file before checking size and checksum")
    monkeypatch.setattr(pickle, "load", forbidden)
    monkeypatch.setattr(pickle, "loads", forbidden)
    with pytest.raises(ValueError):
        if file_name == "small.pkl":
            navsnap.load(folder, meta)
        else:
            navsnap_delta.read_base(m, folder, meta)


def test_conversion_limits_scratch_arrays_and_preserves_every_edge(monkeypatch):
    n = 533
    adj = [[((i*3+j) % n, i + j*.125) for j in range(509)] if i % 9 else [] for i in range(n)]
    kinds = {(i, j): ["walk", "portal", "jump"][j % 3] for i in range(n-1, -1, -1) for j, _ in adj[i]}
    kinds[(n+2, 1)] = "jump"
    original = np.fromiter
    def bounded(sequence, *args, **kwargs):
        # The edge outputs are allowed their native size; a two-column int64/float64 scratch vector is not.
        assert kwargs.get("count", -1) <= max(len(kinds), sum(map(len, adj))), "full-size interleaved scratch"
        return original(sequence, *args, **kwargs)
    monkeypatch.setattr(np, "fromiter", bounded)
    ip, dest, weight = navsnap.csr_of(adj, n)
    assert ip.tolist() == np.cumsum([0, *map(len, adj)]).tolist()
    assert dest.tolist() == [j for row in adj for j, _ in row]
    assert weight.tolist() == [w for row in adj for _, w in row]
    reverse, source = navsnap.rev_of(ip, dest, n)
    expected = [[] for _ in adj]
    for i, row in enumerate(adj):
        for j, _ in row:
            expected[j].append(i)
    assert [source[a:b].tolist() for a, b in zip(reverse, reverse[1:])] == expected
    out = navsnap.kinds_of(kinds, n)
    assert list(zip(out["src"].tolist(), out["dst"].tolist())) == list(kinds)
    assert [out["names"][i] for i in out["kind"]] == list(kinds.values())
    assert out["rows"] == n+3 and int(out["off"][-1]) == len(kinds)
    ordered = [(i, int(out["dst_sorted"][j]), out["names"][out["kind_sorted"][j]])
               for i, (a, b) in enumerate(zip(out["off"], out["off"][1:])) for j in range(a, b)]
    assert ordered == sorted((i, j, v) for (i, j), v in kinds.items())


@pytest.mark.parametrize("source,target", [(-1, 0), (1 << 31, 0), (0, -1), (0, 1 << 31)])
def test_overflow_and_negative_ids_rejected_before_narrowing(source, target):
    with pytest.raises(ValueError):
        navsnap.kinds_of({(source, target): "portal"}, 2)
    with pytest.raises(ValueError):
        navsnap.csr_of([[(min(source, target) if min(source, target) < 0 else max(source, target), 1.)]], 1)


def test_empty_and_duplicate_rows():
    for adj in ([], [[], []], [[(1, 2.), (1, 3.)], [], [(1, 1.25)]]):
        n = len(adj)
        ip, dst, weight = navsnap.csr_of(adj, n)
        reverse, src = navsnap.rev_of(ip, dst, n)
        assert weight.tolist() == [w for row in adj for _, w in row]
        assert src.tolist() == [i for j in range(n) for i, row in enumerate(adj) for d, _ in row if d == j]
        assert ip[-1] == reverse[-1] == len(dst)
        kinds = navsnap.kinds_of({}, n)
        assert kinds["off"].tolist() == [0]*(n+1)


def test_partial_write_keeps_published_snapshot(tmp_path, monkeypatch):
    m, folder, meta = write_city(tmp_path, True, monkeypatch)
    original = navsnap.write_checked_pickle
    def interrupt(path, value):
        if Path(path).name == navsnap_delta.FILENAME:
            Path(path).write_bytes(b"partial write")
            raise OSError("interrupted")
        return original(path, value)
    monkeypatch.setattr(navsnap, "write_checked_pickle", interrupt)
    with pytest.raises(OSError, match="interrupted"):
        navsnap.write_snapshot(m, set(meta["pre_attrs"]), meta["pre_attrs"], navsnap.cache_stat(m), say=lambda _: None)
    assert Path(navsnap.current(m)[0]) == folder and navsnap.verify_all(folder, meta) is None


@pytest.mark.parametrize("enabled,expect_refresh", [(False, False), (True, True)])
def test_learner_upgrades_a_current_legacy_snapshot_once(tmp_path, monkeypatch, enabled, expect_refresh):
    import navdrive
    monkeypatch.setattr(navmap, "NAVROOT", str(tmp_path))
    m, folder, meta = write_city(tmp_path/"9922", False, monkeypatch)
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1" if enabled else "0")
    messages = []
    m._snap = {"log": messages.append}
    assert ("no learner needed" not in navsnap.after_order(m, dry_run=True, checkpoint_full=False)) == expect_refresh
    monkeypatch.setattr(navdrive, "make_context", lambda *a, **kw: (city(m.dir), None, print, {}, m.dir, None))
    monkeypatch.setattr(navdrive, "Driver", lambda *a: None)
    monkeypatch.setattr(navsnap, "walk_in_progress", lambda: False)
    monkeypatch.setattr(navsnap, "_free_gb", lambda: 64.)
    monkeypatch.setattr(navsnap, "_lower_priority", lambda: None)
    monkeypatch.setattr(navsnap.MemWatch, "start", lambda self: self)
    cfg = {"compact_learn_mem_wait_s": 0, "_rival_fn": lambda exclude: []}
    if enabled:
        other = city(m.dir)
        navsnap.enable(other, lambda _: None, str(tmp_path))
        other.build()
        assert navsnap.attached(other) and other.plan((52, 50), (69, 50), explore=False).ok
        monkeypatch.setattr(navsnap, "_free_gb", lambda: 2.8)
        assert navsnap.learn(9922, no_save=True, cfg_over=cfg) == 3
        assert Path(navsnap.current(m)[0]) == folder
        monkeypatch.setattr(navsnap, "_free_gb", lambda: 64.)
    assert navsnap.learn(9922, no_save=True, cfg_over=cfg) == 0
    updated, new_meta, why = navsnap.current(m)
    assert why is None
    assert (navsnap_delta.FILENAME in new_meta["files"]) == expect_refresh
    assert (Path(updated) != folder) == expect_refresh
    assert navsnap.learn(9922, no_save=True, cfg_over=cfg) == 0
    assert navsnap.current(m)[0] == updated
