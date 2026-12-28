"""In-process and JSON-lines subprocess policies using the canonical observation layout."""
import base64
import importlib
import json
import queue
import subprocess
import threading
from .io import vector


def load_factory(name):
    if ":" not in name:
        raise ValueError("Expected an importable module:factory")
    module, attr = name.split(":", 1)
    factory = getattr(importlib.import_module(module), attr)
    if not callable(factory):
        raise ValueError("Factory is not callable")
    return factory


def observation(value):
    if set(value) != {"main", "wrist", "state", "instruction"}:
        raise ValueError("Policy input must contain only main, wrist, state and instruction")
    vector(value["state"], 8)
    if not isinstance(value["instruction"], str) or not value["instruction"].strip():
        raise ValueError("Missing instruction")
    for name in ("main", "wrist"):
        if len(base64.b64decode(value[name], validate=True)) != 256 * 256 * 3:
            raise ValueError("Expected base64-encoded 256x256 RGB uint8 camera bytes")
    return value


def action(value):
    return vector(value, 7)


class ZeroPolicy:
    """Stationary robot with open gripper. An integration example, not a benchmark policy."""
    def reset(self, seed):
        self.seed = seed

    def act(self, obs):
        observation(obs)
        return [0., 0., 0., 0., 0., 0., -1.]

    def close(self):
        pass


class StdioPolicy:
    """One process per rollout; timed reads prevent dead inference servers hanging a batch."""
    def __init__(self, command, log, timeout=60, cwd=None):
        self.command, self.log, self.timeout = command, log, timeout
        self.cwd = cwd
        self.proc = None

    def reset(self, seed):
        self.proc = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=self.log, text=True, bufsize=1, cwd=self.cwd)
        self.lines = queue.Queue()
        def receive():
            for line in self.proc.stdout:
                self.lines.put(line)
            self.lines.put(None)
        self.reader = threading.Thread(target=receive, daemon=True)
        self.reader.start()
        self.send(dict(type="reset", seed=seed))
        if self.receive().get("ready") is not True:
            raise ValueError("Policy did not become ready")

    def send(self, value):
        self.proc.stdin.write(json.dumps(value, allow_nan=False) + "\n")
        self.proc.stdin.flush()

    def receive(self):
        try:
            line = self.lines.get(timeout=self.timeout)
        except queue.Empty:
            raise TimeoutError("Policy response deadline exceeded") from None
        if line is None:
            raise RuntimeError("Policy exited before responding; inspect policy.log")
        return json.loads(line)

    def act(self, obs):
        self.send(dict(type="observation", **observation(obs)))
        reply = self.receive()
        if reply.get("ok") is not True:
            raise ValueError("Policy response must set ok=true")
        return action(reply["action"])

    def close(self):
        if self.proc is None:
            return
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except (subprocess.TimeoutExpired, BrokenPipeError):
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()
        self.reader.join(timeout=1)
        if self.proc.returncode != 0:
            raise RuntimeError("Policy process exited abnormally; inspect policy.log")
