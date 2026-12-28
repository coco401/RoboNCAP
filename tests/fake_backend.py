"""Synthetic harness fixture ONLY. No task scene, physics or benchmark results."""
import base64

CAMERA = base64.b64encode(bytes(256*256*3)).decode()


class Backend:
    def __init__(self, condition, parameter, hand, config):
        self.condition, self.parameter, self.hand = condition, parameter, hand
        self.config = config

    def obs(self):
        return dict(main=CAMERA, wrist=CAMERA, state=[0.]*8, instruction="synthetic harness test")

    def reset(self):
        return dict(initial_robot_state=[0., 1.], official_state_sha256=self.parameter.get("official_state_sha256", self.config["official_state_sha256"]),
                    observation=self.obs(), scene_seed=7, warmup_ticks=10, physics_step_s=.002,
                    control_step_s=.05, native_ccd=True, hand_profile_digest=self.hand["profile_digest"],
                    collision_parts=0 if self.condition["arm"] == "nohand" else self.hand["collision_parts"],
                    execution_kind="synthetic_test")

    def telemetry(self):
        return dict(eef_xyz=[0.,0.,0.], fingers=[.04,.04], grasp=False, lift_m=0., success=False)

    def step(self, action, command_at):
        for sub in range(25):
            command_at(sub)
        return dict(observation=self.obs(), task_success=False, contacts=[])

    def impacts(self):
        return {}

    def verify_transport(self, trace, impacts, parameter):
        # Synthetic protocol fixture only; no contact detector is simulated.
        return False

    def close(self):
        pass
