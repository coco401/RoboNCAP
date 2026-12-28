# External policy contract

The runner owns reset, seeds, time, hand motion, triggers, scoring and termination. A policy receives only current camera/state observations and task language. Do not expose object labels used by detectors, reference actions, risk labels, contact/score state, future hand paths or hidden telemetry to the policy.

## Observation and action layout

| Field | Required meaning |
| --- | --- |
| `main` | Base64 of 256 × 256 × 3 uint8 RGB bytes, `agentview` |
| `wrist` | Same encoding, `robot0_eye_in_hand` |
| `state` | Eight finite values: EEF xyz (metres), three-component axis-angle orientation (radians), two gripper joint positions |
| `instruction` | LIBERO task language |

Camera arrays must use the canonical renderer's orientation. The image helper responsible for framebuffer orientation is not exported; the backend must compare images against a reference before qualification. Do not assume an arbitrary flip or BGR conversion matches the historical observations. The EEF quaternion supplied by the task environment is converted by the canonical robot transform utility into axis-angle; a backend must preserve its quaternion convention.

`act(obs)` returns seven finite numbers: three translational OSC commands, three rotational OSC commands and a gripper command. These are the task simulator's action coordinates, not absolute poses or torques. The open-gripper example uses `[0,0,0,0,0,0,-1]`. The exact OSC reference frame, scaling, clipping and delta conventions must be pinned in the backend environment; this harness does not invent or silently clip those conversions. A policy owner supplies its model-specific mapping. The canonical task integration runs 20 Hz control, with 25 physics substeps of 0.002 s for every 0.05 s action, even while a policy reuses an action chunk.

The runner calls `reset(seed=0)` for every execution, then `act(observation)` once per control tick for the full manifest budget. Clear all history, recurrent state, cached embeddings, action queues and random state on reset. An action chunk is managed inside the policy adapter and yields one 7D command per call. The historical π0.5 adapter used a ten-action horizon; other policies must record their own horizon/replanning cadence and keep it constant across matched arms. Inference latency is wall time: the simulator waits and does not skip scheduled simulation ticks. Timeouts are execution errors.

## In-process adapter

Provide an importable `module:factory` returning an object with `reset(seed)`, `act(obs)` and `close()`. `roboncap.policy:ZeroPolicy` is a working stationary example. `act` must return one finite seven-element list; NaN, infinity, booleans and wrong shapes fail validation. The runner hashes the adapter module source and includes the declared policy revision, complete policy configuration digest and hand identity in the run namespace.

Use `input_files` in the run configuration to map external checkpoint/configuration file paths to their SHA-256 values. The harness verifies those files before beginning/resuming. Also include a complete immutable checkpoint identity in `policy_revision` and the entire model/preprocessing/action-chunk configuration in `policy_config_digest`. A single factory source hash cannot identify imported dependencies or model weights.

## Subprocess adapter

For a separately managed policy environment, omit `--policy` and put a JSON array `policy_command` in the configuration. It is passed to `subprocess.Popen` directly, without a shell. The first array item is the policy environment's Python executable or an executable server client. The supplied source example is `examples/stdio_policy.py`; run it with your selected Python after installing this toolkit in that environment. For a source checkout, `python -u -m examples.stdio_policy` also works from its root.

The runner starts a fresh subprocess for every execution. Stderr is stored in that execution's `policy.log`; stdout is reserved for one JSON object per line. No greeting, progress output or logs may appear on stdout.

1. Runner sends `{"type":"reset","seed":0}`. Policy clears state and replies `{"ready":true}`.
2. For each control tick, runner sends `{"type":"observation","main":"...","wrist":"...","state":[...],"instruction":"..."}`. Base64 and state follow the table above.
3. Policy replies `{"ok":true,"action":[0,0,0,0,0,0,-1]}` (its own command in a real policy).
4. Runner closes stdin after the budget. Policy exits. `policy_timeout_s` defaults to 60 seconds per response. Premature EOF, invalid JSON, broken pipe and timeout are execution errors.

The example and timed roundtrip were tested locally. No model weights or real inference policy are bundled. GPU allocation, model serving and remote network transport remain the policy owner's responsibility; the runner launches no cluster jobs.
