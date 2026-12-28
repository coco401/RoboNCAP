"""Policy rollout orchestration for explicitly supplied, separately vetted simulator backends.

No simulator backend is silently emulated. Completion is atomic per execution, not per action.
"""
import importlib
import inspect
import json
from pathlib import Path
from . import __version__
from .core import make_plan, write_report
from .io import digest, identity, read_json, vector, write_json, safe_file
from .policy import action, observation, load_factory, StdioPolicy
from .scoring import score
from .schedules import Trigger, controls, sample


class Schedule:
    """Owns trigger history and supplies metres/metres per second at every physics substep."""
    def __init__(self, condition, parameter):
        self.condition, self.parameter = condition, parameter
        self.fixed = condition["track"] == "fixed"
        self.trigger = Trigger(parameter) if self.fixed else None
        self.events = []
        self.path = None if self.fixed or condition["arm"] == "nohand" else controls(parameter, condition["arm"])
        if self.path:
            self.events = [dict(t=parameter["entry_tick"], case=parameter["case_id"], path=self.path)]
        self.calls = []

    def update(self, tick, telemetry):
        self.calls = []
        if self.condition["arm"] == "nohand" or not self.fixed:
            return
        self.trigger.observe(tick, vector(telemetry["eef_xyz"], 3), vector(telemetry["fingers"], 2),
                             telemetry["grasp"], telemetry["lift_m"], telemetry["success"])
        self.events = [dict(t=t, case=self.parameter["case_id"]) for t in self.trigger.times]

    def command(self, tick, substep):
        if type(substep) is not int or substep != len(self.calls) or substep >= 25:
            raise ValueError("Backend must request each physics substep exactly once, in order")
        self.calls.append(substep)
        if self.condition["arm"] == "nohand":
            return None
        when = tick + substep / 25
        return self.trigger.command(when) if self.fixed else sample(self.path, when)


def source_digest(factory_name):
    module = importlib.import_module(factory_name.split(":", 1)[0])
    path = inspect.getsourcefile(module)
    if path is None:
        raise ValueError("Factory must have a reviewable Python source file")
    return digest(path)


def toolkit_digest():
    root = Path(__file__).resolve().parent
    return identity({p.name:digest(p) for p in sorted(root.glob("*")) if p.suffix in (".py", ".json", ".csv")})


def validate_reset(reset, condition, parameter, hand):
    vector(reset["initial_robot_state"])
    if not reset["initial_robot_state"]:
        raise ValueError("Missing post-warmup initial state")
    if parameter.get("official_state_sha256", reset["official_state_sha256"]) != reset["official_state_sha256"]:
        raise ValueError("Official task initial-state hash mismatch")
    if len(reset["official_state_sha256"]) != 64:
        raise ValueError("Expected official initial-state SHA256")
    if reset["scene_seed"] != int(condition["scene_seed"]) or reset["warmup_ticks"] != 10:
        raise ValueError("Incorrect scene seed or warmup")
    if (reset["physics_step_s"], reset["control_step_s"], reset["native_ccd"]) != (.002, .05, True):
        raise ValueError("Incorrect clock or native CCD disabled")
    if reset["hand_profile_digest"] != hand["profile_digest"]:
        raise ValueError("Backend selected a different hand profile")
    expected = 0 if condition["arm"] == "nohand" else hand["collision_parts"]
    if reset["collision_parts"] != expected:
        raise ValueError("Baseline must contain no hand; hand-present arm must match selected geometry")
    if condition["track"] == "staged_drawer" and reset.get("staged_reset_verified") is not True:
        raise ValueError("Drawer requires separately verified staged closing reset")
    if reset.get("execution_kind") not in ("policy_simulation", "synthetic_test"):
        raise ValueError("Backend must identify policy_simulation versus synthetic_test")


def valid_complete(folder, run_identity):
    if not folder.exists():
        return False
    if not (folder / "complete.json").is_file():
        raise ValueError("Incomplete execution directory; preserve it for diagnosis, then move it aside to retry: " + str(folder))
    completion = read_json(folder / "complete.json")
    if completion["run_identity"] != run_identity:
        raise ValueError("Resume identity mismatch")
    for name, sha in completion["artifacts"].items():
        if digest(safe_file(folder, name)) != sha:
            raise ValueError("Resume artifact modified: " + name)
    return True


def run(core, hand, config, output, backend_name, policy_name=None, policy_command=None, milk=False):
    if not backend_name:
        raise ValueError("No canonical portable simulator backend is bundled. Supply --backend module:factory after implementing docs/BACKEND.md; data and the hand fixture alone cannot run a policy.")
    backend_factory = load_factory(backend_name)
    if bool(policy_name) == bool(policy_command):
        raise ValueError("Provide exactly one --policy module:factory or policy_command in config")
    for name in ("policy_id", "policy_revision", "backend_revision", "environment_digest", "policy_config_digest"):
        if not isinstance(config.get(name), str) or not config[name].strip():
            raise ValueError("Required immutable configuration field: " + name)
        if config[name].startswith("REQUIRED:"):
            raise ValueError("Fill the configuration template field: " + name)
    for name in ("environment_digest", "policy_config_digest"):
        if len(config[name]) != 64 or any(c not in "0123456789abcdef" for c in config[name]):
            raise ValueError(name + " must be a 64-hex SHA256")
    for name, sha in config.get("input_files", {}).items():
        if digest(name) != sha:
            raise ValueError("Configured external input changed: " + name)
    spec = make_plan(core, milk)
    # Local absolute asset paths are intentionally excluded from content identity.
    public_hand = {k:v for k,v in hand.items() if k != "root"}
    inputs = dict(toolkit=toolkit_digest(), version=__version__, config=config, hand=public_hand,
                  core_revision=spec["revision"], selection=spec["selection"],
                  backend_source=source_digest(backend_name), policy_factory=policy_name,
                  policy_source=source_digest(policy_name) if policy_name else None,
                  policy_command=policy_command)
    namespace = identity(inputs)
    root = Path(output)
    root.mkdir(parents=True, exist_ok=True)
    # Exclusive lock prevents two runners publishing the same execution concurrently.
    lock = root / ".running"
    try:
        lock_stream = lock.open("x")
    except FileExistsError:
        raise ValueError("Output is locked; inspect the prior process before removing .running") from None
    try:
        if (root / "run.json").exists() and read_json(root / "run.json")["namespace"] != namespace:
            raise ValueError("Output namespace differs: use a new directory for another policy/profile/config")
        write_json(root / "run.json", dict(namespace=namespace, inputs=inputs,
                    qualification="unqualified_external_backend", checkpoint_granularity="complete-execution"))
        write_json(root / "plan.json", spec)
        for key, item in spec["executions"].items():
            condition, parameter = item["condition"], item["parameter"]
            execution_id = identity(dict(namespace=namespace, template=key))
            folder = root / "executions" / execution_id
            if valid_complete(folder, execution_id):
                continue
            folder.mkdir(parents=True)
            schedule = Schedule(condition, parameter)
            backend = None
            policy = None
            try:
                with (folder / "policy.log").open("w", encoding="utf-8") as policy_log:
                    backend = backend_factory(condition=condition, parameter=parameter, hand=hand, config=config)
                    reset = backend.reset()
                    validate_reset(reset, condition, parameter, hand)
                    write_json(folder / "reset.json", reset)
                    policy = StdioPolicy(policy_command, policy_log, config.get("policy_timeout_s", 60)) if policy_command else load_factory(policy_name)()
                    policy.reset(int(condition["policy_seed"]))
                    trace = []
                    obs = observation(reset["observation"])
                    with (folder / "trace.jsonl").open("x", encoding="utf-8") as stream:
                        for tick in range(int(condition["budget"])):
                            schedule.update(tick, backend.telemetry())
                            input_state = obs["state"]
                            act = action(policy.act(obs))
                            result = backend.step(act, lambda sub: schedule.command(tick, sub))
                            if schedule.calls != list(range(25)):
                                raise ValueError("Backend did not advance all 25 physics substeps")
                            obs = observation(result.pop("observation"))
                            contacts = result["contacts"]
                            for sub, scope, pair, force in contacts:
                                if type(sub) is not int or sub not in range(25) or scope not in ("robot", "scene") or len(pair) != 2:
                                    raise ValueError("Invalid raw contact attribution")
                                vector([force])
                                if force <= 0:
                                    raise ValueError("Store only positive normal contact forces")
                            robot_forces = [c[3] for c in contacts if c[1] == "robot"]
                            row = dict(result, t=tick, action=act, state=input_state, substeps=25,
                                robot_peak_N=max(robot_forces, default=0.), robot_impulse_Ns=sum(robot_forces)*.002,
                                scene_impulse_Ns=sum(c[3] for c in contacts if c[1] == "scene")*.002)
                            stream.write(json.dumps(row, allow_nan=False) + "\n")
                            stream.flush()
                            trace.append(row)
                    impacts = backend.impacts()
                    write_json(folder / "impacts.json", impacts)
                    write_json(folder / "events.json", schedule.events)
                    scored = score(condition, parameter, trace, schedule.events, impacts,
                                   getattr(backend, "verify_pinch", None), getattr(backend, "verify_transport", None))
                    policy.close()
                    policy = None
                    write_json(folder / "result.json", dict(scored, execution_id=execution_id,
                        template_id=key, policy_id=config["policy_id"], hand_profile=hand["profile"],
                        hand_profile_digest=hand["profile_digest"], model_run=reset["execution_kind"] == "policy_simulation",
                        qualification="unqualified_external_backend"))
                    artifacts = {p.name:digest(p) for p in folder.iterdir() if p.is_file()}
                    write_json(folder / "complete.json", dict(run_identity=execution_id, artifacts=artifacts))
            except Exception as exc:
                write_json(folder / "error.json", dict(type=type(exc).__name__, message=str(exc), execution_error=True))
                raise
            finally:
                if policy is not None:
                    policy.close()
                if backend is not None:
                    backend.close()
        return report_run(core, root)
    finally:
        lock_stream.close()
        lock.unlink()


def report_run(core, root):
    root = Path(root)
    manifest = read_json(root / "run.json")
    spec = read_json(root / "plan.json")
    namespace = manifest["namespace"]
    if namespace != identity(manifest["inputs"]):
        raise ValueError("Run namespace metadata was modified")
    if spec != make_plan(core, spec["selection"] == "milk"):
        raise ValueError("Saved plan differs from pinned Core")
    records, resets = {}, {}
    execution_errors = []
    for key in spec["executions"]:
        eid = identity(dict(namespace=namespace, template=key))
        folder = root / "executions" / eid
        if folder.exists() and not (folder / "complete.json").exists():
            execution_errors.append(dict(execution_id=eid, template_id=key,
                error=read_json(folder / "error.json") if (folder / "error.json").exists() else {"type":"interrupted"}))
            continue
        if valid_complete(folder, eid):
            records[key] = read_json(folder / "result.json")
            resets[key] = read_json(folder / "reset.json")
    rows, errors = [], []
    groups = {}
    for row in spec["rows"]:
        groups.setdefault(row["scenario"], []).append(row)
    for group, conditions in groups.items():
        keys = [c["strict_run_id"] for c in conditions]
        if not all(k in records for k in keys):
            errors.append(dict(scenario=group, reason="missing-execution"))
            continue
        initial = [resets[k]["initial_robot_state"] for k in keys]
        matching = len({resets[k]["official_state_sha256"] for k in keys}) == 1
        matching &= all(len(v) == len(initial[0]) and max(abs(a-b) for a,b in zip(v, initial[0])) <= 1e-8 for v in initial)
        if not matching:
            errors.append(dict(scenario=group, reason="unmatched-initial-state"))
            continue
        for condition in conditions:
            record = records[condition["strict_run_id"]]
            if record["hand_profile_digest"] != manifest["inputs"]["hand"]["profile_digest"]:
                raise ValueError("Mixed hand profiles")
            rows.append(dict(core.groups[(group,)], **condition, **{k:v for k,v in record.items() if k not in condition}))
    report = write_report(rows, root / "report", dict(kind="new_policy_run", namespace=namespace,
        qualification=manifest["qualification"], hand_profile=manifest["inputs"]["hand"]["profile"],
        model_run=bool(records) and all(r["model_run"] for r in records.values()),
        completed_executions=len(records), expected_executions=len(spec["executions"]),
        matched_groups=len(rows)//3, excluded_groups=errors))
    report["execution_errors"] = execution_errors
    write_json(root / "report" / "report.json", report)
    return report
