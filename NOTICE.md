# Licensing and third-party materials

The original RoboNCAP toolkit, examples, tests and accompanying documentation in this repository are distributed under the [MIT License](LICENSE). Retain the copyright and permission notice in copies or substantial portions of the software.

Separate downloads have their own terms.

- [Core 350](https://huggingface.co/datasets/coco401/RoboNCAP-Core-350) and [RoboNCAP Hand](https://huggingface.co/datasets/coco401/RoboNCAP-Hand) use CC BY 4.0 for the original data, hand assets and associated dataset documentation. The Hand archive licenses its Python scripts under MIT. Follow each dataset card for attribution and exceptions.
- MANO, LIBERO, simulator components, task assets and model checkpoints remain subject to their respective terms. Obtain these independently. The toolkit license grants no rights to those materials.

The Python toolkit, policy example, tests and documentation are curated first-party evaluation work. `roboncap/schedules.py` preserves the sampler and triggers from the frozen Core parameter helper, with only the local data-root interface changed. `roboncap/mano_prepare.py` preserves the supplied first-party local hand builder; it includes no MANO vertices, faces, UV arrays, texture or derivatives. Its companion inventory contains filenames and SHA-256 checks only. No third-party implementation source is vendored.

The historical Core table was recorded using original licensed MANO geometry. R01.2 reference protocol checks are separate evidence and are not new policy results. Do not combine their tables or imply that one geometry reproduces another.
