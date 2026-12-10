# Token-minimal flow

Principle: Muse makes creative decisions once, in one structured manifest;
deterministic VM software executes everything else.

1. One Muse creative pass emits title, description, tags, thumbnail text,
   4–5 chapters, Argo/Brownie script turns, Mosaic briefs, and Manim
   archetype + parameters.
2. A validator checks schema, word counts, branding, and the no-captions rule.
3. Chapter audio is generated and measured exactly. Only failed chapters are
   regenerated. Any music sting is baked into the chapter audio at this
   stage, before Mosaic and Manim: Mosaic builds its graphics over the full
   input duration, so a sting added later at merge would have no Mosaic
   coverage. The sting-inclusive file and its exact duration are the ground
   zero both panes follow.
4. A local orchestrator runs Mosaic, Manim, merge, Assemble Master, and QA in
   the background with hashes, idempotency, and compact `status.json`.
5. Mosaic uses one cached prompt template; captions are disabled.
6. Manim uses parameterized archetypes; no bespoke code generation per chapter.
7. QA is deterministic, with one contact sheet for a single visual check.
8. YouTube metadata comes from the manifest. One approval checkpoint precedes
   public posting.

## Intro/outro scene

Front-facing colorful Argo/Brownie (`assets/turn-transition.mp4`) open the
video, gradually turning toward each other into side profile while Argo
welcomes the audience and announces Brownie, with the episode title
overlaid on the artwork (X/LinkedIn clicks land directly on the
presentation, so the title must be in the video); the side pose then fades
(~2.5s after the ~7s turn) into the center microphone / white panel-less
talking-points+graphics layout as the content starts rolling. The closing
reverses it: layout fades back to the side pose and the dogs turn back to
front-facing for the sign-off, with a sweet "Thank you" overlay. Body and thumbnail artwork remain dark ASCII
on white; only start/end get the full colorful artwork. Deterministic
overlay in `scripts/intro_outro.py`, applied by Assemble Master when the
manifest carries `"intro_outro": {"enabled": true}` (holds/fade
parameterizable there). Audio and duration are unchanged.

Target steady state: under roughly 15k Muse tokens per finished video,
excluding initial build/debug and Mosaic's separate service cost.
