"""Compare a confirmation page with the real snapshot-reader decision on a small local graph."""
from pathlib import Path
import gc
import pickle
import time

import pytest

from test_menu_cold_eta import menu, draw, navmap, navsnap
import navsnap_delta

BUILD_FIXTURE = navmap.NavMap.build


@pytest.mark.parametrize("menu", [True], indirect=True)
@pytest.mark.parametrize("change", ["append", "truncate_observation", "rewrite_observation",
                                    "truncate_cache", "replace_cache", "compatible_replacement"])
def test_menu_agrees_with_reader(menu, monkeypatch, change):
    _, _, city = menu
    track = Path(city.path("walked.tsv"))
    if change == "truncate_observation":
        track.write_bytes(track.read_bytes().splitlines(True)[0])
    elif change == "rewrite_observation":
        data = track.read_bytes()
        assert b"exec:eta" in data
        track.write_bytes(data.replace(b"exec:eta", b"exec:new"))
    else:
        city.log_water([(51, 51, 2)], "swim", "late")
        if change == "truncate_cache":
            Path(city.cache_path()).write_bytes(b"cut")
        elif change == "replace_cache":
            header = {"key": dict(city._cache_key(), map=1000), "inputs": city._input_sig(), "guards": {}}
            Path(city.cache_path()).write_bytes(pickle.dumps(header) + b"other checkpoint")
        elif change == "compatible_replacement":
            checkpoint = navmap.NavMap(1453, scale=(17.7, 11.8))
            checkpoint.build_cache_autosave = False
            BUILD_FIXTURE(checkpoint, full=True)
            checkpoint.save_build_cache()
            # Exercise admission above the large-city threshold with this tiny real checkpoint.
            monkeypatch.setattr(navsnap_delta, "MATCHED_SMALL_CACHE_BYTES", 0)

    # Enable the driver's real incremental reader. No named locks in this private fixture.
    reader = navmap.NavMap(1453, scale=(17.7, 11.8))
    reader.build_cache_autosave = False
    navsnap.enable(reader, lambda line: None, reader.dir)
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF", "1")
    monkeypatch.setattr(navsnap, "_lock_for_full_load", lambda *a, **kw: True)
    monkeypatch.setattr(navsnap, "_free_gb", lambda: 32.)
    available = navsnap._restore_incremental(reader) is not None
    vars(reader).clear()
    del reader
    gc.collect()
    assert available is (change in ("append", "compatible_replacement"))
    visible = "197" in draw(menu, "travel")
    print(change, "reader_can_increment", available, "cold_notice", visible)
    assert visible is not available


@pytest.mark.parametrize("count", [16, 192, 640])
def test_missing_tram_wrapper_probes_bounded(menu, monkeypatch, count):
    m, _, city = menu
    city.log_water([(51, 51, 2)], "swim", "late")
    ledger = Path(m.paths.runs_file(False))
    with ledger.open("a", encoding="ascii") as f:
        for i in range(count):
            f.write("2026-12-11 19:30:01\t2026-12-11 19:31:01\t1453\ttravel_tram\ttravel\t"
                    "menu_travel_tram_1211_%06d.txt\n" % i)
    original, probed = Path.open, []
    def counted(path, *args, **kwargs):
        if path.name.startswith("menu_travel_tram"):
            probed.append(path.name)
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "open", counted)
    start = time.perf_counter()
    draw(menu, "travel")
    print("ledger", count, "wrapper_probes", len(probed), "screen_ms", round((time.perf_counter()-start)*1000, 2))
    assert len(probed) <= 8


@pytest.mark.parametrize("menu", [True], indirect=True)
def test_confirm_never_scans_large_folded_prefix(menu, monkeypatch):
    city = navmap.NavMap(1453, scale=(17.7, 11.8))
    city.build_cache_autosave = False
    keys, attrs = set(vars(city)), navsnap.pre_attrs(city)
    track = Path(city.path("walked.tsv"))
    # Padding is ignored by the parser, so this remains a two-point map.
    with track.open("ab") as out:
        out.write(b"#" * 80000 + b"\n")
    BUILD_FIXTURE(city, full=True)
    city.save_build_cache()
    navsnap.write_snapshot(city, keys, attrs, navsnap.cache_stat(city), say=lambda line: None)
    with track.open("ab") as out:
        out.write(b"#another ignored row\n")
    reads = []
    original_crc = navmap.NavMap._prefix_crc
    def check(name, size):
        reads.append((name, size))
        return original_crc(name, size)
    monkeypatch.setattr(navmap.NavMap, "_prefix_crc", staticmethod(check))
    assert "197" not in draw(menu, "travel")
    assert sum(size for _, size in reads) <= 65536
    assert all(Path(name) != track for name, size in reads)
