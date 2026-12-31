from pathlib import Path
from types import SimpleNamespace
import csv
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navmenu


def test_first_confirmation_before_launcher_creates_log_directory(tmp_path):
    logs = tmp_path / "logs" / "nav2"
    menu = SimpleNamespace(_plain_on=True, _departure_key_t=1600000000.25,
                           paths=SimpleNamespace(logs=str(logs)))
    npc = SimpleNamespace(map_id=1453, npc_id=2879)
    assert not logs.exists()
    for name in ("first.txt", "second.txt"):
        navmenu.Menu._record_departure(menu, npc, "visit", name)
    with (logs / "menu_departures.tsv").open(encoding="utf8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    assert [row["log_name"] for row in rows] == ["first.txt", "second.txt"]
    assert all(row["confirmed_at"].endswith(".250000") and row["npc_id"] == "2879" for row in rows)
