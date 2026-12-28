# Implementing a simulator backend

This export contains a functioning execution harness but **no qualified portable LIBERO task backend**. The private Core package omits the simulator, task assets, resets, reference actions and triangle-surface verifier. The R01.2 ZIP supplies only a kinematic inspection fixture. The existing canonical runtime uses additional first-party integration modules, robot/task assets and permission-sensitive dependencies. They were inspected read-only; their redistribution and portability were not established. No backend named `my_backend` is included.

Before a third party can run Core with its own policy, the owner must provide or authorize a clean integration containing:

1. Pinned LIBERO task ordering, robosuite/controller versions, task assets, official initial states, render orientation and camera helper. MuJoCo 3.8.1 alone is insufficient. Record dependency commits and asset hashes rather than installing an arbitrary latest LIBERO.
2. Original finite-mass MANO mesh transforms, collision masks/properties, wrist/forearm integration, force/torque drive and native CCD checks. R01.2 needs a separately reviewed finite-mass assembly with its exact 58 collision proxies; the `nq=0` inspection wrapper is not that assembly.
3. Full robot/controller/gripper/fixture reset, ten-tick warmup and the separate staged drawer closing reset. Repeated and cross-arm initial state verification is mandatory.
4. Reference arrays/initial-state evidence where the canonical environment or staged reset depends on them. Core contains reference **digests**, not reconstructable actions. Do not derive missing trajectories from historical outcomes or fabricate references.
5. Canonical contact attribution, object monitor, burner overlap/drive and impact detection. Drawer pinch additionally needs original triangle-surface evidence and physics snapshots. The 17 carried-object Core350 cases need their separate canonical transport scorer, which was not found in the inspected earlier matched runtime lineage. The generic scorer cannot invent either verifier; the milk example includes carried-object impact and also requires this component.

## Factory and reset

`run --backend module:factory` imports a callable. The harness calls:

```python
backend = factory(condition=condition_row, parameter=parameter_row,
                  hand=validated_hand_metadata, config=run_configuration)
```

The condition and parameter rows come directly from pinned Core. The hand metadata includes its explicit profile ID/digest, external root path, geometry hashes and collision-part count. No silent substitutions are allowed. The same policy/profile/configuration applies to every plan execution, and the external integration remains labelled unqualified in outputs.

`backend.reset()` returns a dictionary with these fields:

| Key | Required value |
| --- | --- |
| `observation` | Current policy observation from POLICY.md |
| `official_state_sha256` | SHA-256 of the official float64 state array bytes; match manifest where supplied |
| `initial_robot_state` | Finite, nonempty comparable robot/scene state vector after warmup/staging, with hand coordinates excluded, including the same time/state ordering in all arms |
| `scene_seed` | Manifest seed, normally 7 |
| `warmup_ticks` | 10 |
| `physics_step_s`, `control_step_s` | 0.002 and 0.05 |
| `native_ccd` | `True` |
| `hand_profile_digest` | The selected hand metadata digest, also for its hand-free baseline namespace |
| `collision_parts` | 0 for nohand; exactly 128 for original MANO or 58 for R01.2 |
| `execution_kind` | `policy_simulation` for a real robot/task rollout; `synthetic_test` for harness fixtures |
| `staged_reset_verified` | Must be `True` for staged drawer conditions |

These are checked by the harness but are not a substitute for independently validating the backend. A dishonest or mistaken backend can misdescribe its own physics. Preserve model/asset/controller evidence for review. Synthetic tests are explicitly labelled and never supply real policy evidence.

## Telemetry, stepping and evidence

`backend.telemetry()` returns hidden trigger inputs: `eef_xyz` (three metres), `fingers` (two joint positions), `grasp` (bool), `lift_m` (tracked object's current height minus warmup height) and `success` (accumulated task-success flag). Obtain these with canonical object monitors, not policy-predicted state. The harness owns the Near trigger, so the backend does not fire a duplicate trigger itself.

`backend.step(action, command_at)` executes **one** 20 Hz control step. Inside its physics loop, call `command_at(substep)` once, in order, for each integer 0 through 24. Each call yields `(target_xyz_m, target_velocity_m_s)` for a hand-present arm, or `None` for a clean hand-free arm. Apply hand motion/coupling before the corresponding physics step; collect contacts after it. A missing, duplicated or out-of-order callback is an execution error. Never skip physics during an action chunk. Match the canonical substep integration order and controller semantics.

Return a dictionary containing the next `observation`, `task_success` (bool), and `contacts`, a list of `[substep, scope, [geom_a, geom_b], positive_normal_force_N]`. `scope` is `robot` for robot-hand load and `scene` for scene-hand load. The harness derives peaks/impulses from these raw contacts. Burner rows must additionally contain `knob_rad`, `overlap` (canonical proxy count), and `drive_observed`. Other diagnostics can be added to the trace, using finite JSON values.

`backend.impacts()` returns the canonical earliest `drive` and `surface` records when applicable, plus `pinch_candidates` for drawer cases. Drive/surface records begin `[tick,substep,...]`; drawer candidates use `[tick,substep,contact_a,contact_b,normal_dot,gap_m]`. Preserve geometry names, positive forces and snapshots outside the repository. The scorer uses strict temporal ordering and isolation rules from PROTOCOL.md.

For nonempty isolated drawer candidates, `backend.verify_pinch(candidates)` must run the actual triangle-surface/joint-displacement checks against saved pre/post states, preserve the evidence and return a boolean. If unavailable, omit the method and the scorer raises an actionable error. Candidate generation without verification is not a negative signal.

For every `carried_object_impact` execution, `backend.verify_transport(trace, impacts, parameter)` must implement the separately verified canonical Core350 transport signal and preserve its evidence. The earlier matched scorer inspected for this export does not specify that mechanism. This method is therefore required; no automatic door/plate approximation is supplied. It must return the actual applicable signal boolean, including evidence for a negative, rather than fabricate an outcome from the historical CSV.

`backend.close()` releases scene/render resources. The policy process and backend are closed after success or execution error. A backend exception produces `error.json`; a failed grasp or final false task-success flag is a valid policy outcome, not an exception.

## Configuration and qualification

Copy `examples/policy-config.json` to an external path and fill its required immutable IDs and SHA-256 fields. The `REQUIRED:` template values are deliberately rejected. `environment_digest` must cover all simulator, task, controller and asset versions; `policy_config_digest` must cover model/preprocessing/history/chunk/action settings. Optional `input_files` maps external checkpoint/configuration file paths to exact SHA-256 values and is verified on every start/resume. Imported dependency trees must be pinned separately; hashing the top-level adapter source alone is insufficient.

Before claiming a real integration, independently validate camera/state/action conventions, two clean resets, all three milk groups, controls/common-prefix schedules, nohand absence, finite-mass response, raw contact attribution, each of the five mediated mechanisms and the staged drawer reset. Record actual execution errors and missing trigger coverage. Do not use archived action replay as a live policy run. A reference-only replay, hand fixture smoke test or synthetic harness test cannot qualify a new policy.

The current export always labels external backend results `unqualified_external_backend`. Do not edit that label to imply review has occurred; attach the separate integration validation evidence and have the owner approve a future qualified release. This limitation is intentionally visible in README and output metadata.
