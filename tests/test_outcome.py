"""Unit tests for the death rule (python -m pytest tests)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import analyze  # noqa: E402

H = 3600
BORN = 1_800_000_000


def series(active_hours, vol=1000.0):
    return [[BORN + h * H + q * 900, vol / 4] for h in active_hours for q in range(4)]


def test_dies_after_gap():
    dur, ev, res = analyze.outcome(series([0, 1, 2]), BORN, BORN + 40 * H, 500)
    assert (dur, ev, res) == (3.0, 1, 0)


def test_censored_when_recently_active():
    dur, ev, _ = analyze.outcome(series([0, 1, 30]), BORN, BORN + 40 * H, 500)
    assert (dur, ev) == (31.0, 0)


def test_resurrection_flagged():
    _, _, res = analyze.outcome(series([0, 30]), BORN, BORN + 80 * H, 500)
    assert res == 1


def test_stillborn():
    assert analyze.outcome(series([0], vol=100), BORN, BORN + 30 * H, 500) == (0.25, 1, 0)
    assert analyze.outcome(series([0], vol=100), BORN, BORN + 5 * H, 500) == (0.25, 0, 0)


def test_follow_up_schedule():
    import importlib.util
    spec = importlib.util.spec_from_file_location("fu", Path(__file__).resolve().parents[1] / "scripts" / "follow_up.py")
    fu = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fu)
    H = 3600
    born = 1_000_000
    assert fu.due_at(None, born) == born + 26 * H                     # first look after the gap
    dead = {"fetched_at": born + 30 * H, "vol15": [[born, 900.0]]}
    assert fu.due_at(dead, born) == born + 74 * H                     # one resurrection check
    final = {"fetched_at": born + 80 * H, "vol15": [[born, 900.0]]}
    assert fu.due_at(final, born) is None                             # then final
    alive = {"fetched_at": born + 30 * H, "vol15": [[born + 29 * H, 900.0]]}
    assert fu.due_at(alive, born) == born + 45 * H                    # living: every half its age
    old = {"fetched_at": born + 260 * H, "vol15": [[born + 259 * H, 900.0]]}
    assert fu.due_at(old, born) is None                               # past the 250 h window
