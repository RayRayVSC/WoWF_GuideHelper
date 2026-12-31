"""A coverage-only edit can reuse the stored points only after proving their recorded bytes still match."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_cover_only as roads

snap = roads.navsnap


def check(m, monkeypatch, conversions):
    reference = roads.fresh()
    reference.build(full=True)
    reader = roads.fresh()
    snap.enable(reader, lambda line: None, reader.dir)
    original = snap._read_coverage
    calls = []
    def count(nav, *args, **kw):
        convert = nav.to_yd
        with monkeypatch.context() as patch:
            def mapped(x, y):
                calls.append((x,y))
                return convert(x,y)
            patch.setattr(nav, "to_yd", mapped)
            return original(nav, *args, **kw)
    monkeypatch.setattr(snap, "_read_coverage", count)
    monkeypatch.setattr(roads.navmap.NavMap, "load_build_cache", lambda *a, **k: pytest.fail("opened full checkpoint"))
    reader.ensure()
    assert snap.attached(reader)
    assert reader.cover == reference.cover
    assert roads.route(reader) == roads.route(reference)
    assert len(calls) == conversions


@pytest.mark.parametrize("builder", [False, True])
def test_verified_append_converts_only_new_rows(tmp_path, monkeypatch, builder):
    source = roads.seed(tmp_path, monkeypatch, builder)
    source.log_cover([(69,77), (69,77)], "new")
    check(source, monkeypatch, 2)


@pytest.mark.parametrize("edit", ["overwrite_then_append", "truncate", "delete", "old_snapshot", "bad_guard"])
def test_fallback_reconstructs_coverage(tmp_path, monkeypatch, edit):
    source = roads.seed(tmp_path, monkeypatch, False)
    path = Path(source.path(snap.COVER_LOG))
    if edit == "delete":
        path.unlink()
        expected = 0
    elif edit == "truncate":
        path.write_bytes(b"t\tx\ty\tsrc\n1\t4\t5\tu\n")
        expected = 1
    else:
        if edit == "overwrite_then_append":
            old = path.read_bytes()
            changed = old.replace(b"52.", b"62.")
            assert changed != old and len(old) == len(changed)
            path.write_bytes(changed)
        if edit in ("old_snapshot", "bad_guard"):
            meta_path = Path(snap.current(source)[0]) / "meta.json"
            meta = json.loads(meta_path.read_bytes())
            if edit == "old_snapshot":
                meta.pop("coverage_prefix", None)
            else:
                meta["coverage_prefix"] = ["bad offset", None]
            meta_path.write_text(json.dumps(meta))
        source.log_cover([(69,77)], "new")
        expected = 2
    check(source, monkeypatch, expected)


@pytest.mark.parametrize("prefix,extra,expected", [
    (b"t\tx\ty\tsrc\r\n0\t2\t3\tu\r\n", b"# appended\r\n1\t4\t5\tv\r\n", 1),
    (b"t\tx\ty\tsrc\n0\t2\t3", b"0\tu\n1\t4\t5\tv\n", 2),
    (b"# custom\nsrc\ty\tx\nold\t3\t2\n", b"new\t5\t4\n", 2)])
def test_record_boundaries_and_headers(tmp_path, monkeypatch, prefix, extra, expected):
    seed = roads.seed(tmp_path, monkeypatch, False)
    path = Path(seed.path(snap.COVER_LOG))
    path.write_bytes(prefix)
    m = roads.fresh()
    keys, attrs = set(vars(m)), snap.pre_attrs(m)
    m.build(full=True)
    snap.write_snapshot(m, keys, attrs, snap.cache_stat(m), say=lambda s: None)
    with path.open("ab") as out:
        out.write(extra)
    check(m, monkeypatch, expected)


@pytest.mark.parametrize("builder", [False, True])
def test_log_append_while_saving_does_not_certify_unseen_points(tmp_path, monkeypatch, builder):
    roads.seed(tmp_path, monkeypatch, builder)
    m = roads.fresh()
    keys, attrs = set(vars(m)), snap.pre_attrs(m)
    m.build(full=True)
    if not hasattr(snap, "_coverage_digest"):
        pytest.skip("older writers do not emit a coverage prefix")
    digest = snap._coverage_digest
    appended = []
    def append_row(file, size):
        value = digest(file, size)
        m.log_cover([(58,55)], "during snapshot")
        appended.append(True)
        return value
    with monkeypatch.context() as patch:
        patch.setattr(snap, "_coverage_digest", append_row)
        meta = snap.write_snapshot(m, keys, attrs, snap.cache_stat(m), say=lambda s: None)
    assert appended == [True]
    assert "coverage_prefix" not in meta
    check(m, monkeypatch, 2)
