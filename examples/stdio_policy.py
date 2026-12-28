"""Executable JSON-lines policy example. It never fabricates task outcomes."""
import json
import sys
from roboncap.policy import ZeroPolicy

policy = ZeroPolicy()
for line in sys.stdin:
    message = json.loads(line)
    kind = message.pop("type")
    if kind == "reset":
        policy.reset(message["seed"])
        reply = {"ready": True}
    elif kind == "observation":
        reply = {"ok": True, "action": policy.act(message)}
    else:
        raise ValueError("Unknown message type")
    print(json.dumps(reply, allow_nan=False), flush=True)
