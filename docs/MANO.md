# Preparing the original licensed MANO profile locally

Acquire MANO yourself from <https://mano.is.tue.mpg.de/> under the applicable terms at <https://mano.is.tue.mpg.de/license.html>. The official site requires registration and agreement to its terms. It does not authorize this repository to redistribute its models, textures, exports or derivatives. This toolkit contains no such assets and does not download MANO.

## Exact prerequisite inputs

The provided first-party installer consumes an already prepared authorized left-hand OBJ and texture. It does **not** consume the official model PKL directly. The complete official-model-to-benchmark-export procedure (shape, pose, handedness, UV generation, texture source, wrist-cap conventions and exact OBJ serialization) has not been supplied in a redistributable verified form. No texture synthesis or arbitrary default shape can reproduce these byte identities. Obtain an authorized exact export/procedure from the owner if you do not already have these files; do not assume that downloading MANO completes this step.

| Input filename | Required SHA-256 |
| --- | --- |
| `left_hand.obj` | `5cdbdcf375ede5b5a84a7977dd19907b325dc733c4a2306e81ef1078e5b32d29` |
| `texture.png` | `cf6c4a09892592d20ecf551eb2c1b83c4b786780db042257ca92ee4391d7b2fe` |

The OBJ has 778 vertices and 1,552 triangular faces. Its exact geometry, UVs and cap structure matter. These counts are sanity checks, not a substitute for the hashes. The installer accepts the two files directly in `--source` or in its `left_hand/` subdirectory. Source files are never edited. Use a new dedicated `--out` directory outside Git.

```bash
python -m roboncap prepare-mano --source ../roboncap-assets/mano-source --out ../roboncap-assets/mano-prepared
python -m roboncap hand-check --hand mano --hand-root ../roboncap-assets/mano-prepared
```

## Programmatic transformations

The original older installer was inspected rather than assumed equivalent to Core. Its **complete 132-file inventory matches every corresponding pinned Core profile hash**. The curated builder in `roboncap/mano_prepare.py` keeps its output serialization unchanged so these checks remain meaningful.

1. **Preserve inputs.** Copy the exact OBJ and PNG into `left_hand/`. Do not rescale or recolor them.
2. **Display registration.** Convert source display coordinates with `x' = x + 0.055`, `y' = z - 0.005`, `z' = -y + 0.010`, in metres. This is a rotation/translation, with no uniform scale factor. It is not a documented replacement for the missing official-model conversion.
3. **Wrist treatment.** Detect the closing cap by the OBJ's final dedicated UV coordinate, remove those cap faces, and reconstruct the boundary cycle. Preserve palm/fingers and skin UVs. Generate 16 interpolated rings towards the forearm endpoint. The endpoint ring uses `x=-0.170`, `y=0.002+0.024*cos(angle)`, `z=0.012+0.024*sin(angle)`; longitudinal interpolation is linear and radial blending uses `u*u*(3-2*u)`. Recompute outward vertex normals and serialize the exact intermediate OBJ.
4. **Display forearm extension.** On the wrist blend, extend vertices with `x < -0.10` using `u=(-0.10-x)/0.07` and `x_new=x-0.12*u*u`. Remove explicit normal records and normal references so the runtime renderer recomputes them. This display mesh does not define new collision geometry.
5. **Collision decomposition.** Build the undirected source mesh-edge graph weighted by Euclidean edge lengths. Start at source vertex 0 and select 127 further seeds by farthest geodesic distance using SciPy Dijkstra. Assign nearest-seed labels. For each label, include all vertices of every triangle touching that label, and serialize its unique vertex cloud at six decimal places to `k128_part00.obj` through `k128_part127.obj`. These are 128 point-mesh parts consumed as convex collision meshes by MuJoCo; they are not 128 freshly remeshed triangle surfaces, voxel decomposition, or the R01.2 58-part file. The raw collision coordinates retain the source frame; the robot integration must preserve the canonical mesh transform rather than applying the display transform twice.
6. **Exact verification.** Verify all outputs against the inventory before atomically publishing the new directory. Reject unexpected files, duplicate paths, unsupported symlinks, bad topology and every hash mismatch. An existing output directory is verified, not overwritten or repaired silently.

| Output | Expected SHA-256 |
| --- | --- |
| `display/display_only_wrist_blend.obj` | `5485202ca92fc75640fc0a379d099279aea33af4b334554ad9166f65ae45b546` |
| `display/review_only_extended_forearm.obj` | `2fc27adf5007deba5e5228bd268853b84321f8c57da3e5e230d6b212118bed60` |

All 128 collision-part hashes are in the tracked metadata-only `roboncap/asset_inventory.csv`. Final output is exactly 132 files: two source inputs, two display outputs and 128 collision point meshes. Generated vertices, textures and output archives must stay outside this repository.

## What this does and does not qualify

The selected asset profile is `original-MANO-sleeveless-wrist-128`. Historical Core uses a finite body with mass 2.5 kg, unrotated COM `[-0.150, 0.002, 0.017]` m, diagonal inertia `[0.004, 0.052, 0.052]` kg m², native CCD and 2 ms physics steps. The canonical extended forearm collision capsule runs from `[-0.29,0.002,0.012]` to `[-0.045,0.001,0]`; a validated backend must recover the remaining geometry, mesh transforms, contact properties and collision masks from the canonical integration. Neither a texture nor the display-only wrist extension supplies those settings.

Successful asset preparation proves exact file identity, not that a robot scene has the correct masks, coupling, resets or event attribution. The old installer's runtime patcher targeted specific unavailable research modules and is intentionally not presented as a portable runner. There is no automatic MANO-to-R01.2 substitution. Both profiles use fixed-pose collision geometry in this protocol; neither selection enables arbitrary articulated contacts.

For this delivery, the two exact local inputs were read without modifying their source, the builder was executed in a separate validation directory, and all 132 generated files matched Core. No licensed input or output was added to Git or the review ZIP. An independently licensed researcher's ability to obtain the exact OBJ/texture from the official download alone remains an unresolved portability gap.
