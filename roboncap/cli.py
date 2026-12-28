"""Commands documented in README; offline commands require only Python 3.12."""
import argparse
import json
import sys
from pathlib import Path
from .core import Core, historical, make_plan, PINNED, REVISION, DATASET
from .io import digest, read_json, write_json


def external(path):
    path = Path(path).resolve()
    repo = Path(__file__).resolve().parent.parent
    if path.is_relative_to(repo):
        raise ValueError("Keep downloaded assets and generated outputs outside the repository")
    return path


def parser():
    p = argparse.ArgumentParser(prog="roboncap", description="Private-review Core 350 toolkit")
    sub = p.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="Verify pinned local Core files and reproduce historical tables")
    check.add_argument("--core", required=True, type=Path)
    check.add_argument("--out", required=True, type=Path)
    plan = sub.add_parser("plan", help="Build matched condition/execution plan; does not run a policy")
    plan.add_argument("--core", required=True, type=Path)
    plan.add_argument("--selection", choices=("milk", "all350"), default="milk")
    plan.add_argument("--out", required=True, type=Path)
    hand = sub.add_parser("hand-check", help="Validate an explicitly selected local profile")
    hand.add_argument("--hand", required=True, choices=("r012", "mano"))
    hand.add_argument("--hand-root", required=True, type=Path)
    hand.add_argument("--smoke", action="store_true", help="R01.2 MuJoCo fixture load and ten steps")
    mano = sub.add_parser("prepare-mano", help="Build exact local assets from authorized OBJ and texture")
    mano.add_argument("--source", required=True, type=Path)
    mano.add_argument("--out", required=True, type=Path)
    fetch = sub.add_parser("fetch", help="Optional Hugging Face download; downloads public, pinned datasets")
    fetch.add_argument("--kind", required=True, choices=("core", "hand"))
    fetch.add_argument("--revision", help="Optional exact pinned commit; reviewed Core and hand defaults are immutable")
    fetch.add_argument("--out", required=True, type=Path)
    run = sub.add_parser("run", help="Run own policy through an external simulator backend")
    run.add_argument("--core", required=True, type=Path)
    run.add_argument("--hand", required=True, choices=("r012", "mano"))
    run.add_argument("--hand-root", required=True, type=Path)
    run.add_argument("--backend", help="Importable simulator module:factory; see docs/BACKEND.md")
    run.add_argument("--policy", help="Importable in-process module:factory")
    run.add_argument("--config", required=True, type=Path)
    run.add_argument("--selection", choices=("milk", "all350"), default="milk")
    run.add_argument("--out", required=True, type=Path)
    report = sub.add_parser("report", help="Revalidate complete artifacts and aggregate matched new runs")
    report.add_argument("--core", required=True, type=Path)
    report.add_argument("--run", required=True, type=Path)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "check":
            result = historical(Core(args.core), external(args.out))
        elif args.command == "plan":
            result = make_plan(Core(args.core), args.selection == "milk")
            write_json(external(args.out), result)
            result = {k:v for k,v in result.items() if k not in ("rows", "executions")}
        elif args.command == "hand-check":
            from .hands import select, smoke
            result = smoke(args.hand, external(args.hand_root)) if args.smoke else select(args.hand, external(args.hand_root))
            result = {k:v for k,v in result.items() if k not in ("root", "geometry_hashes")}
        elif args.command == "prepare-mano":
            from .mano_prepare import install
            result = dict(verified_files=install(external(args.source), external(args.out)))
        elif args.command == "fetch":
            from huggingface_hub import snapshot_download
            output = external(args.out)
            if args.kind == "core":
                if args.revision and args.revision != REVISION:
                    raise ValueError("Core requires pinned revision " + REVISION)
                snapshot_download(DATASET, repo_type="dataset", revision=REVISION, local_dir=output,
                                  allow_patterns=list(PINNED) + ["SHA256SUMS"])
                Core(output)
            else:
                from .hands import R012_ARCHIVE_SHA256, HAND_REVISION
                if args.revision and args.revision != HAND_REVISION:
                    raise ValueError("Hand requires reviewed revision " + HAND_REVISION)
                snapshot_download(
                    "coco401/RoboNCAP-Hand", repo_type="dataset", revision=HAND_REVISION,
                    local_dir=output,
                    allow_patterns=["RoboNCAP-Hand-R01.2.zip", "README.md", "RoboNCAP-Hand-L.glb", "SHA256SUMS"],
                )
                if digest(output / "RoboNCAP-Hand-R01.2.zip") != R012_ARCHIVE_SHA256:
                    raise ValueError("Hand archive differs from reviewed R01.2 package")
            result = dict(download_verified=True, kind=args.kind)
        elif args.command == "run":
            from .execution import run
            from .hands import select
            config = read_json(args.config)
            result = run(Core(args.core), select(args.hand, external(args.hand_root)), config, external(args.out),
                         args.backend, args.policy, config.get("policy_command"), args.selection == "milk")
        elif args.command == "report":
            from .execution import report_run
            result = report_run(Core(args.core), external(args.run))
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, OSError, ImportError, KeyError, TypeError, RuntimeError) as exc:
        print("RoboNCAP: " + str(exc), file=sys.stderr)
        return_code = 2
        raise SystemExit(return_code) from None
