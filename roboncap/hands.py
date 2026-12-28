"""Explicit local hand selection. This module never downloads licensed MANO material."""
from pathlib import Path
from .io import digest, identity, read_json, safe_file
from . import mano_prepare

R012_ARCHIVE_SHA256 = "caa1fc6a2d8814ffa5ec3f1acf123e346e50a17bbb89e22ec736c67f524c5246"
R012_COLLISION_SHA256 = "aa5bac60d51b8ab0b09fbae1585a0615ee44df941bc3deb7506d17e52be8372c"
HAND_REVISION = "05c3c6a395471939db4a8294ee4b79a81756285e"


def r012(root):
    root = Path(root).resolve()
    if root.is_symlink():
        raise ValueError("Use a real hand directory")
    hashes = {}
    for line in safe_file(root, "SHA256SUMS").read_text(encoding="utf-8-sig").splitlines():
        sha, name = line.split("  ", 1)
        if name in hashes:
            raise ValueError("Duplicate hand checksum path")
        if digest(safe_file(root, name)) != sha:
            raise ValueError("R01.2 checksum mismatch: " + name)
        hashes[name] = sha
    if "mujoco/hand_r012.xml" not in hashes:
        raise ValueError("Not a standalone R01.2 hand package")
    if R012_COLLISION_SHA256 not in hashes.values():
        raise ValueError("Canonical 58-part collision file is missing")
    if hashes != read_json(Path(__file__).with_name("r012_hashes.json")):
        raise ValueError("R01.2 package manifest differs from the reviewed archive")
    return dict(profile="RoboNCAP-Hand-R01.2", profile_digest=identity(hashes), files=len(hashes),
                root=str(root), geometry_hashes=hashes, collision_parts=58, articulated_collision=False,
                dynamics="kinematic-inspection-fixture", historical_policy_results=False)


def select(name, root):
    if name == "r012":
        return r012(root)
    if name == "mano":
        count = mano_prepare.verify(Path(root))
        hashes = {str(k).replace("\\", "/"):v for k,v in mano_prepare.manifest().items()}
        return dict(profile="original-MANO-sleeveless-wrist-128", profile_digest=identity(hashes),
                    files=count, root=str(Path(root).resolve()), geometry_hashes=hashes,
                    collision_parts=128, articulated_collision=False,
                    dynamics="assets-only-finite-mass-integration-required", historical_policy_results=True)
    raise ValueError("Select exactly r012 or mano; there is no fallback")


def smoke(name, root):
    metadata = select(name, root)
    if name != "r012":
        raise ValueError("MANO verification passed; no standalone MANO MJCF is supplied. See docs/MANO.md.")
    import mujoco
    import numpy as np
    if mujoco.__version__ != "3.8.1":
        raise ValueError("Requires mujoco==3.8.1")
    model = mujoco.MjModel.from_xml_path(str(Path(root) / "mujoco/hand_r012.xml"))
    data = mujoco.MjData(model)
    if (model.nq, model.nv, model.nmocap, model.nmesh, model.ngeom) != (0, 0, 1, 60, 60):
        raise ValueError("Unexpected R01.2 fixture topology")
    collision = (model.geom_contype != 0) | (model.geom_conaffinity != 0)
    if int(collision.sum()) != 58:
        raise ValueError("Expected exactly 58 fixed-open collision geoms")
    mujoco.mj_forward(model, data)
    data.mocap_pos[0, 0] += .1
    for _ in range(10):
        mujoco.mj_step(model, data)
    if not np.isfinite(data.xpos).all():
        raise ValueError("Non-finite hand state")
    return dict(metadata, smoke="load-and-ten-steps-only", nq=model.nq,
                collision_geoms=int(collision.sum()), policy_run=False)
