# Provenance

Derived from mdIngest commit
`2b3099b53891c5d6aee6531c8cafa86c11ca2af2`
(`Issue 196: Cutroom captions dialog loads authoritative saved chunks, save guard`).

Vendored under `vendor/mdingest/`:

- `ddma/mosaic_runner.py`
- `ddma/spec_h2_composite_assembler.py`
- `ddma/spec_h_composite_longform.py`
- `ddma/manim_fresh_design.py`
- `ddma/manim_infographic_engine.py`
- `ddma/archetypes/manim_compat.py`
- selected upstream tests

The Mosaic factory prompt was copied to
`prompts/mosaic_factory_defaults.json` for adaptation.

mdIngest is MIT licensed; see `LICENSE`.

Upstream policy: never auto-pull or merge mdIngest into this repo. Review and
cherry-pick individual fixes only.
