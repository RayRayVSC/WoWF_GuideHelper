"""The fingerprint of the 3D map: the same for everybody who made the map out of the same game files, another one when the
ground is another one. Small made-up files, no 3D map needed."""
import io
from pathlib import Path
import sys
import zipfile

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import nav_planner_v2 as v

MESHES = v.cm.map_spec(1453).models[:3]


def ground():
    return dict(vertices=np.arange(30, dtype=np.float32).reshape(10, 3), triangles=np.arange(9, dtype=np.int32).reshape(3, 3),
                dd_walktop=np.array([1, 0, 1], np.uint8), group_names=np.array(["street", "roof"]))


def notes(folder, last_bit=0.0):
    """what a build says about itself: its folder, its remarks, and values whose last bits depend on the processor"""
    pos = np.array([[-8950.123456789, 520.5, 96.25]]) + last_bit
    return dict(model_paths=np.array([folder + "\\raw\\stormwind.wmo"]), dd_status=np.array(["excluded:" + folder, "used"]),
                dd_pos=pos, dd_bbox=np.hstack([pos, pos]), dd_map=pos[:, :2], dd_scale=pos[0], dd_height=pos[0], dd_width=pos[0])


def packed(path, arrays, level):
    """an .npz as another zlib could have written it"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=level) as z:
        for name, a in arrays.items():
            b = io.BytesIO()
            np.save(b, a)
            z.writestr(name + ".npy", b.getvalue())


@pytest.fixture
def a(tmp_path):
    path = tmp_path / "a.npz"
    np.savez_compressed(path, **ground(), **notes("C:\\one"))
    return path


def test_the_folder_and_the_processor_do_not_count(a, tmp_path):
    b = tmp_path / "b.npz"
    np.savez_compressed(b, **notes("D:\\a much longer folder", 1.9e-12), **ground())        # in another order too
    assert len(v._map_hash(a)) == 64 and v._map_hash(a) == v._map_hash(b)
    assert v._asset_hash(a) != v._asset_hash(b)


def test_the_compression_does_not_count(a, tmp_path):
    files = [tmp_path / ("%d.npz" % n) for n in range(4)]
    np.savez(files[0], **ground(), **notes("C:\\one"))
    for path, level in zip(files[1:], (0, 1, 9)):
        packed(path, {**ground(), **notes("C:\\one")}, level)
    assert {v._map_hash(p) for p in files} == {v._map_hash(a)}
    assert len({v._asset_hash(p) for p in files + [a]}) == 5         # our own cache files go by their bytes, as before


@pytest.mark.parametrize("name", sorted(ground()))
def test_one_other_byte_in_an_array_is_seen(a, tmp_path, name):
    b, g = tmp_path / "b.npz", ground()
    raw = bytearray(g[name].tobytes())
    raw[0] ^= 1
    g[name] = np.frombuffer(bytes(raw), g[name].dtype).reshape(g[name].shape)
    np.savez_compressed(b, **g, **notes("C:\\one"))
    assert v._map_hash(b) not in (None, v._map_hash(a))


@pytest.mark.parametrize("change", [
    lambda g: g.pop("dd_walktop"), lambda g: g.update(more=np.zeros(1)), lambda g: g.update(points=g.pop("vertices")),
    lambda g: g.update(vertices=g["vertices"].reshape(3, 10)), lambda g: g.update(vertices=g["vertices"].view(np.int32))],
    ids=["gone", "new", "other_name", "other_shape", "other_type"])
def test_other_arrays_are_seen(a, tmp_path, change):
    b, g = tmp_path / "b.npz", ground()
    change(g)
    np.savez_compressed(b, **g, **notes("C:\\one"))
    assert v._map_hash(b) not in (None, v._map_hash(a))


def test_a_changed_file_is_read_again(a):
    before = v._map_hash(a)
    assert v._map_hash(a) == before
    np.savez(a, **{**ground(), "dd_walktop": np.zeros(3, np.uint8)})
    assert v._map_hash(a) not in (None, before)


def test_a_broken_file_has_no_fingerprint(a, tmp_path):
    whole, b = a.read_bytes(), tmp_path / "b.npz"
    empty = io.BytesIO()
    zipfile.ZipFile(empty, "w").close()
    for part in [b"", b"no zip at all", empty.getvalue(), whole[100:200]] + [whole[:n] for n in range(1, len(whole), 97)]:
        b.write_bytes(part)
        assert v._map_hash(b) is None
        with pytest.raises(ValueError, match="bad_grid_file"):
            v._load_grid3d_arrays(b)
    assert v._geometry(1453, b, 17.7, 11.8)["grid_sha256"] is None
    assert v._map_hash(tmp_path / "missing.npz") is None and v._map_hash(None) is None
    b.write_bytes(whole)
    assert v._map_hash(b) == v._map_hash(a)


def test_a_file_that_changes_while_it_is_read_is_refused(a, monkeypatch):
    real = zipfile.ZipFile

    def slow(path):
        z = real(path)
        with open(path, "ab") as f:
            f.write(b"x")
        return z
    with monkeypatch.context() as m:
        m.setattr(v.zipfile, "ZipFile", slow)
        with pytest.raises(OSError, match="changed while reading"):
            v._map_hash(a)
        with pytest.raises(OSError, match="changed while reading"):
            v._geometry(1453, a, 17.7, 11.8)
    assert len(v._map_hash(a)) == 64                        # and nothing of it was kept


def make_map(top, folder, tile=b"tile", **other):
    """a made-up map in the folders of a real one: the grid, the three meshes and one tile"""
    (top / "out").mkdir(parents=True)
    (top / "raw").mkdir()
    for name in ("walkgrid_dd.npz",) + MESHES:
        np.savez_compressed(top / "out" / name, **{**ground(), **notes(folder), **other.get(name[:4], {})})
    (top / "raw" / "azeroth_30_48.adt").write_bytes(tile)
    return top / "out" / "walkgrid_dd.npz"


def key(grid):
    return v.PlangateAuditor(mapid=1453, walkgrid_path=str(grid))._assets()[3]


def test_the_key_of_the_gate(tmp_path):
    one = make_map(tmp_path / "one", "C:\\one")
    here = key(one)
    assert len(here) == 64 and key(make_map(tmp_path / "two", "D:\\somewhere\\else")) == here
    other = dict(dd_walktop=np.array([1, 1, 1], np.uint8))
    for n, change in enumerate([dict(walk=other), dict(stor=other), dict(terr=other), dict(dood=other), dict(tile=b"tilf")]):
        assert key(make_map(tmp_path / str(n), "C:\\one", **change)) != here, change
    for name in ("walkgrid_dd.npz",) + MESHES:
        path = one.parent / name
        whole = path.read_bytes()
        path.write_bytes(whole[:-9])
        with pytest.raises(ValueError, match="incomplete_geometry"):
            key(one)
        path.write_bytes(whole)
    assert key(one) == here
