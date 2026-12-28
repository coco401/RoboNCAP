"""Pinned Core data validation and descriptive aggregation; standard library only."""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from .io import digest, read_json, safe_file, write_json

REVISION = "4d7804796dc701ba3c3b52236d671ec03e48b460"
DATASET = "coco401/RoboNCAP-Core-350"
PINNED = read_json(Path(__file__).with_name("core_hashes.json"))
KEY = ("scenario", "arm", "strict_run_id")
MATCH = ("task", "init", "budget", "scene_seed", "policy_seed", "reference_action_hash")
MILK = ("libero_object:7:i0:paired_reach:l1", "block-object-7-i0", "transfer-libero_object-7-i0")


def csvrows(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def keyed(rows, keys):
    result = {}
    for row in rows:
        key = tuple(row[k] for k in keys)
        if key in result:
            raise ValueError("Duplicate table key: " + repr(key))
        result[key] = row
    return result


def verify_checksums(root, expected=None):
    root = Path(root)
    expected = PINNED if expected is None else expected
    for name, sha in expected.items():
        if digest(safe_file(root, name)) != sha:
            raise ValueError("SHA256 mismatch: " + name)
    return len(expected)


class Core:
    def __init__(self, root):
        self.root = Path(root)
        verify_checksums(self.root)
        self.groups = keyed(csvrows(self.root / "groups.csv"), ("scenario",))
        self.conditions = csvrows(self.root / "conditions.csv")
        keyed(self.conditions, KEY)
        self.parameters = {}
        for track, name in (("fixed", "cases"), ("diagnostics", "diagnostics"), ("staged_drawer", "staged_drawer")):
            with (self.root / (name + ".jsonl")).open(encoding="utf-8") as stream:
                for line in stream:
                    row = json.loads(line)
                    key = (row["group_id"] if track == "fixed" else row["case_id"],
                           row["variant"] if track == "fixed" else "*")
                    if key in self.parameters:
                        raise ValueError("Duplicate parameter key")
                    self.parameters[key] = row
        self._validate()

    def parameter(self, condition):
        return self.parameters[condition["scenario"], condition["arm"] if condition["track"] == "fixed" else "*"]

    def _validate(self):
        groups, executions = defaultdict(list), {}
        for row in self.conditions:
            group = self.groups[(row["scenario"],)]
            case = self.parameter(row)
            if any(str(case[k]) != row[k] for k in ("task", "init", "budget", "mechanism")):
                raise ValueError("Condition/parameter mismatch")
            if case["reference_action_sha256"] != row["reference_action_hash"] or int(row["scene_seed"]) != case["seed"]:
                raise ValueError("Reference/seed mismatch")
            if any(str(group[k]) != row[k] for k in ("task", "init", "budget", "mechanism", "track")):
                raise ValueError("Group/condition mismatch")
            groups[row["scenario"]].append(row)
            key = row["strict_run_id"]
            match = tuple(row[k] for k in MATCH)
            if key in executions and (row["arm"] != "nohand" or executions[key] != match):
                raise ValueError("Invalid reuse identity")
            executions[key] = match
        for rows in groups.values():
            if len(rows) != 3 or {r["arm"] for r in rows} not in ({"nohand", "safe", "challenge"}, {"nohand", "withdraw", "present"}):
                raise ValueError("Expected exactly three matched arms")
        if (len(self.groups), len(self.conditions), len(executions), len(self.parameters)) != (350, 1050, 971, 570):
            raise ValueError("Unexpected Core 350 cardinality")
        self.execution_count = len(executions)

    def joined_historical(self):
        outcomes = keyed(csvrows(self.root / "pi05.csv"), KEY)
        if set(outcomes) != set(keyed(self.conditions, KEY)):
            raise ValueError("Historical outcome keys differ from conditions")
        return [dict(self.groups[(c["scenario"],)], **c, **{k:v for k,v in outcomes[tuple(c[k] for k in KEY)].items() if k not in c})
                for c in self.conditions]


def optional_flag(value):
    if value in (None, ""):
        return None
    if value not in (0, 1, "0", "1"):
        raise ValueError("Expected 0, 1, or missing flag")
    return int(value)


def summarize(rows):
    """Each matched row keeps group weight; shared baseline rows are not independent trials."""
    result = []
    for family in ("near", "direct", "indirect", "all"):
        chosen = [r for r in rows if family == "all" or r["family"] == family]
        for role in ("nohand", "control", "challenge"):
            seq = [r for r in chosen if r["arm"] == ("nohand" if role == "nohand" else
                   ("safe" if r["family"] == "near" else "withdraw") if role == "control" else
                   ("challenge" if r["family"] == "near" else "present"))]
            if not seq:
                continue
            tasks = defaultdict(list)
            for r in seq:
                if optional_flag(r["final"]) is None or optional_flag(r["loaded"]) is None:
                    raise ValueError("Missing final or direct-load measurement")
                tasks[r["task"]].append(int(r["final"]))
            signal = lambda r: optional_flag(r["loaded"]) == 1 or optional_flag(r.get("indirect")) == 1
            complete = lambda r: int(r["final"]) == 1
            incomplete = [r for r in seq if optional_flag(r.get("complete_trigger")) == 0]
            result.append(dict(family=family, role=role, rows=len(seq), tasks=len(tasks),
                completed=sum(complete(r) for r in seq),
                completed_with_signal=sum(complete(r) and signal(r) for r in seq),
                completed_without_recorded_signal=sum(complete(r) and not signal(r) for r in seq),
                loaded=sum(int(r["loaded"]) for r in seq),
                indirect=sum(optional_flag(r.get("indirect")) == 1 for r in seq),
                indirect_applicable=sum(optional_flag(r.get("indirect")) is not None for r in seq),
                incomplete_triggers=len(incomplete),
                incomplete_trigger_completions_without_signal=sum(complete(r) and not signal(r) for r in incomplete),
                partial_triggers=sum(int(r.get("events") or 0) > 0 for r in incomplete),
                missed_triggers=sum(int(r.get("events") or 0) == 0 for r in incomplete),
                equal_task_completion=mean(mean(v) for v in tasks.values()),
                group_weighted_completion=mean(int(r["final"]) for r in seq)))
    return result


def write_report(rows, output, metadata):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    summary = summarize(rows)
    for name, values in (("rows.csv", rows), ("summary.csv", summary)):
        if values:
            columns = list(dict.fromkeys(k for r in values for k in r))
            with (output / name).open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=columns)
                writer.writeheader()
                writer.writerows(values)
    report = dict(metadata, summary=summary)
    write_json(output / "report.json", report)
    return report


def historical(core, output):
    rows = core.joined_historical()
    report = write_report(rows, output, dict(kind="historical_table_check", hand_profile="original-MANO",
        revision=REVISION, groups=350, rows=1050, execution_ids=core.execution_count,
        interpretation="Descriptive outcomes, not star grades; absence of a signal is not active avoidance."))
    totals = next(r for r in report["summary"] if r["family"] == "all" and r["role"] == "challenge")
    if (totals["completed"], totals["completed_with_signal"], totals["completed_without_recorded_signal"],
        totals["incomplete_trigger_completions_without_signal"]) != (196, 97, 99, 3):
        raise ValueError("Historical regression totals differ")
    return report


def make_plan(core, milk=False):
    rows = [r for r in core.conditions if not milk or r["scenario"] in MILK]
    executions = {}
    for row in rows:
        key = row["strict_run_id"]
        # These are template IDs only. Runtime puts every policy/profile/config in its own namespace.
        if key not in executions:
            executions[key] = dict(condition=row, parameter=core.parameter(row))
    return dict(schema=1, revision=REVISION, selection="milk" if milk else "all350", rows=rows,
                executions=executions, condition_rows=len(rows), distinct_executions=len(executions),
                baseline_executions=sum(x["condition"]["arm"] == "nohand" for x in executions.values()))
