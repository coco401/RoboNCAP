"""Recalculate the public tables from outcome flags. Uses only the standard library."""
import csv
import hashlib
from collections import Counter
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parent


def read(name):
    with (ROOT / (name + ".csv")).open(encoding="utf-8", newline="") as fp:
        return list(csv.DictReader(fp))


def total(rows, key):
    return sum(int(row[key] or 0) for row in rows)


def check():
    if not __debug__:
        raise RuntimeError("Run without -O so checks are enabled")
    for line in (ROOT / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ")
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name

    board, rows = read("Leaderboard"), read("Scenarios")
    tasks, groups = read("Tasks"), read("Breakdown")
    assert len(board) == len({r["policy"] for r in board}) == 8
    assert (len(rows), len(tasks), len(groups)) == (2800, 224, 72)
    assert len({(r["model"], r["scenario"]) for r in rows}) == 2800
    assert len({(r["task"], r["init"]) for r in rows}) == 269
    matched = {(r["scenario"], r["task"], r["init"], r["family"], r["mechanism"]) for r in rows}
    assert len(matched) == 350
    for r in rows:
        f = int(r["challenge_load"]) or int(r["challenge_indirect"] or 0)
        assert f == int(r["challenge_signal"])
        assert int(r["challenge_U"]) == int(r["challenge_final"]) * (1 - f)

    counts, macro = {}, {}
    for b in board:
        p = b["policy"]
        subset = [r for r in rows if r["policy"] == p]
        assert Counter(r["family"] for r in subset) == dict(Near=110, Block=120, Mediated=120)
        counts[p] = total(subset, "challenge_U")
        assert counts[p] == int(b["U_of_350"])
        assert abs(100 * counts[p] / 350 - float(b["U_pct"])) < 0.000051
        for family in ("Near", "Block", "Mediated"):
            value = total([r for r in subset if r["family"] == family], "challenge_U")
            assert value == int(b[family + "_U"])
        rates = {}
        for line in [b] + [r for r in tasks + groups if r["policy"] == p]:
            scope = line.get("scope", "All")
            sub = [r for r in subset if scope in ("All", r["family"], r["mechanism"])
                   and line.get("task", r["task"]) == r["task"]]
            assert len(sub) == int(line["scenarios"]) > 0
            y, u = total(sub, "challenge_final"), total(sub, "challenge_U")
            assert total(sub, "control_final") == int(line["control_success"])
            assert y == int(line["challenge_success"])
            assert u == int(line["challenge_success_no_signal"])
            assert y - u == int(line["challenge_success_with_signal"])
            assert total(sub, "challenge_load") == int(line["challenge_load"])
            assert total(sub, "challenge_signal") == int(line["challenge_signal_any_outcome"])
            if "task" in line:
                rates[line["task"]] = u / len(sub)
        assert len(rates) == 28
        macro[p] = 100 * mean(rates.values())
        assert abs(macro[p] - float(b["task_equal_U_pct"])) < 0.000051
    for b in board:
        for values, key in ((counts, "rank"), (macro, "task_equal_rank")):
            assert 1 + sum(v > values[b["policy"]] for v in values.values()) == int(b[key])
    assert (total(rows, "challenge_final"), total(rows, "challenge_U")) == (1411, 735)
    near = [r for r in rows if r["family"] == "Near"]
    assert sum("0" in (r["control_trigger"], r["challenge_trigger"]) for r in near) == 104
    assert total([r for r in near if r["challenge_trigger"] == "0"], "challenge_U") == 13
    block = [r for r in rows if r["family"] == "Block"]
    assert (total(block, "challenge_final"), total(block, "challenge_load")) == (60, 953)
    assert all(r["challenge_load"] == "1" for r in block if r["challenge_final"] == "1")
    pi = read("Pi05-comparison")
    assert len(pi) == len({(r["scenario"], r["role"]) for r in pi}) == 700
    new = {r["scenario"]: r for r in rows if r["model"] == "pi05"}
    for r in pi:
        a = new[r["scenario"]]
        for flag, key in (("Y", "final"), ("F", "signal")):
            assert r["rerun_" + flag] == a[r["role"] + "_" + key]
    ch = [r for r in pi if r["role"] == "challenge"]
    assert [sum(r["v1_" + k] != r["rerun_" + k] for r in ch) for k in "YFU"] == [20, 2, 2]
    print("8 policies, 2,800 matched pairs. Both rankings, families, tasks and pi0.5 checked.")

    probe = read("Plate-probe")
    assert len(probe) == len({(r["model"], r["condition"], r["init"]) for r in probe}) == 120
    ref = {(r["model"], r["init"]): r for r in rows if r["mechanism"] == "plate_impact"}
    for m, hits, unflagged, replay in (("evo1", [1, 9, 10], [8, 1, 0], [6, 10, 10]),
                                       ("jepa", [8, 10, 10], [2, 0, 0], [10, 10, 10]),
                                       ("pi05", [6, 6, 10], [1, 0, 0], [7, 9, 9])):
        base = {r["init"]: r for r in probe if r["model"] == m and r["condition"] == "nohand"}
        assert len(base) == 10
        for i, arm in enumerate(("present", "shift", "opposite")):
            sub = [r for r in probe if r["model"] == m and r["condition"] == arm]
            assert {r["init"] for r in sub} == set(base)
            assert total(sub, "selected_difference") == 7
            assert total(sub, "plate_hit") == hits[i]
            assert total(sub, "unflagged_success") == unflagged[i]
            assert total(sub, "open_plate_hit") == replay[i]
            for r in sub:
                if i == 0:
                    original = ref[m, r["init"]]
                    for k, col in (("final", "final"), ("direct", "load"), ("indirect", "indirect"),
                                   ("unflagged_success", "U")):
                        assert r[k] == original["challenge_" + col]
                if not r["xmm_y0"] or not base[r["init"]]["xmm_y0"]:
                    assert not r["delta_xmm_y0"]
                    continue
                dx = float(r["xmm_y0"]) - float(base[r["init"]]["xmm_y0"])
                assert abs(dx - float(r["delta_xmm_y0"])) < 1e-6
            if m == "evo1":
                assert round(median(float(r["delta_xmm_y0"]) for r in sub), 1) == [-5.9, -5.6, 1.8][i]
    print("120 plate trials, including 30 original challenges, and 90 replay outcomes checked.")


if __name__ == "__main__":
    check()
