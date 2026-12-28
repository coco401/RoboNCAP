# Validation scope for this private export

The delivery report beside the standalone repository contains exact local commands, output paths, commit/ZIP identities and results. The repository itself deliberately contains no generated reports, private asset paths, source archives or execution logs.

The public dataset revisions supersede the private review metadata. All 14 files were downloaded without Hugging Face credentials and checked against local SHA-256 digests. Only README, provenance and checksum records changed within the Core package and the Hand ZIP.

Verified locally:

- Python 3.12 standard-library offline commands and installed CLI.
- Exact nine Core file hashes, 350 groups / 1,050 condition rows / 971 execution IDs, 570 joined parameter records and all parameter path sampling.
- Historical challenge totals 196 completed, 97 completed with a signal, 99 completed without recorded signal, including three incomplete-trigger completions without a signal.
- Nine milk rows / seven execution templates, 271 + 700 complete-plan baseline/hand-present executions, matched state exclusion, profile isolation and content-validated resume in a synthetic harness test.
- Timed JSON-lines policy example and invalid action/path/checksum/resume cases.
- Exact R01.2 archive and 81-file manifest, MuJoCo 3.8.1 fixture load with 58 fixed collision proxies, 60 geoms and `nq=0`, mocap move and ten finite steps.
- Exact two MANO input hashes, installer/Core inventory equality, deterministic generation and verification of all 132 local files. Those inputs/outputs stayed outside Git and ZIP.

Not verified or supplied:

- A real robot/task policy evaluation, model inference or new reference trajectory run. No model, Slurm or evaluation jobs were submitted.
- Portable canonical LIBERO/robosuite installation, camera/controller semantics, full runtime robot resets, R01.2 finite-mass task assembly, staged drawer runtime reset, original triangle-surface verifier or the 17-case carried-object transport scorer added after the inspected earlier matched split. Missing transport scoring fails explicitly, including in the real milk integration.
- A complete authorized converter/texture path from official MANO model parameters to the exact benchmark OBJ/PNG inputs.
- Authenticated downloads, Linux/macOS runtime portability, GPU rendering or a second physical machine.
- A public release or license for this private evaluation toolkit. The two Hugging Face datasets state their own terms.

The tests in `tests/fake_backend.py` simulate the **harness protocol**, not task physics, policy performance or event detector validity. They report `execution_kind=synthetic_test`; their generated outputs are temporary and not shipped. The historical check parses existing results and is explicitly labelled `historical_table_check`. The hand smoke output sets `policy_run=false`.
