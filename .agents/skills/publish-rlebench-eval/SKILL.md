---
name: publish-rlebench-eval
description: Publish completed RLE-Bench evaluation outputs and a multi-task, multi-seed review website as a lightweight Hugging Face Dataset and Static Space, with execution audits, video checks and remote integrity verification. Use for result publication, not launching or retrying evaluations.
---

# Publish an RLE-Bench evaluation

Use the benchmark checkout and its `.venv/bin/python`. Inspect `AGENTS.md`, dirty
changes, the frozen campaign and the reference HF publication. Keep full local
recordings intact. Publication authorization does not authorize model retries.
A user request to upload to a named organization authorizes the corresponding
Dataset and Space creation; do not ask for the same approval again.

## Audit the actual run

Read every native verdict **and every `result.json` step_results[].exception_info**.
A parent job can exit zero while a child agent fails. Evidence validity, native
success and normal process completion are separate fields. Distinguish quota,
authentication, timeout and tool/controller errors using actual logs; do not infer
failure causes from video or model narration. Keep interrupted attempts in the
index, label them visibly, and explain denominators. Never silently drop or rerun
them. Preserve simulator protocol, version, seeds, initial states, effort, service
tier, retained-workspace semantics and source identities from frozen inputs.

## Stage a separate public edition

Follow the user's reference Space/Dataset layout. Repository slugs use
`<simulator>-<scope>-kinex-v<version>-<model>-<effort>-eval`; display labels use
`Kinex(v<version>)`. Preserve machine IDs in native sessions. Reuse the same slug
for Dataset and Static Space. Multi-subtask outputs add a task grouping above
agent/episode, avoiding duplicate IDs or resource sharing across subtasks.

For the current LIBERO task02 schema, the task-owned builder is:

```sh
.venv/bin/python tasks/task02/dev/review.py "$CAMPAIGN_DIR"
.venv/bin/python tasks/task02/dev/publication.py "$CAMPAIGN_DIR" "$PUBLICATION_DIR" \
  --repo RLE-Bench/libero-long-kinex-v0.4.0-astra-low-eval
```

`publication.py` creates fresh `dataset/` and `space/` directories and refuses
existing destinations. It assumes the completed 18-row task02 campaign with
native IDs 5/6/9 and its recorded interruption; other campaigns need a task-owned
builder adapted to their actual schema/outcomes. Do not change outcomes to satisfy
this example's assertions. The shared upload helper below is simulator-independent.

Dataset: native-format sessions and tool I/O, transcripts, interaction images,
learned-resource archives/versions/diffs, owner verdicts and lightweight journals,
observation images, model XML when appropriate, edited videos, replay/media checks,
protocol/source identities, formal reports, per-episode execution analysis,
README/data-format/third-party notices, transformation and integrity manifests.
Space: static multi-task/multi-seed UI, edited videos, readable sessions, resource
previews and image galleries; route full evidence links to Dataset resolve URLs.

Exclude `model.mjb`, `states.f64`, raw camera streams, HD source replays, duplicate
owner evidence archives, credentials and caches. Inspect archive members as well
as ordinary files. Redact host-local prefixes and account labels in a **copy**;
neutralize archive ownership and reject unsafe links/traversal. Preserve native
event order and content except documented redactions. Do not invent missing
reasoning or image evidence. Check Kinex trace attachments against captured assets.
Historical nested hashes refer to original bytes; publication manifests hash the
actual public copy. Derive third-party notices from the chosen simulator sources.

Video convention: native state replay, two 768px views, 1536×896 composition,
4× simulation time, one-second initial and two-second final holds. Check native
state restoration, camera alignment, complete decoding and frame mapping. Updating
version captions uses the same HD frames, not a new model run. Keep environment
observation resolution distinct from website render resolution.

## Validate, upload and verify

Use `scripts/hf_publication.py manifest DIR` after the public tree is final, then
`validate DIR`. The helper checks hashes, file inventory, nested archives, common
credential patterns, private host paths and episode links. This is not a substitute
for inspecting the staged scope. Downloadable copies include the same validator.

Serve both staging trees locally with byte-range support. Use
`scripts/check_site.cjs SPACE_URL RECEIPT.json` with `PLAYWRIGHT_MODULE` pointing to
an installed Playwright module and `CHROMIUM_PATH` to Chromium when needed. Set
`DATASET_RESOLVE_PREFIX` and `LOCAL_DATASET_URL` to map HF evidence links to the local
Dataset server before upload. Check all episode selectors, playback, seeking,
resource previews, evidence links, interruption labels and mobile overflow. The
checker saves desktop/mobile screenshots next to its receipt. Include local
acceptance in the Dataset, then regenerate manifests before upload.

```sh
.venv/bin/python .agents/skills/publish-rlebench-eval/scripts/hf_publication.py upload \
  --dataset "$PUBLICATION_DIR/dataset" --space "$PUBLICATION_DIR/space" \
  --repo "$HF_REPO" --label 'Kinex(v0.4.0)' \
  --reference "$REFERENCE_HF_REPO" \
  --browser-receipt "$PUBLICATION_DIR/browser-local.json" \
  --receipt "$PUBLICATION_DIR/hf-upload.json"
```

Use existing HF authentication without printing secrets. Without user publication
authorization, finish and validate staging first, then ask about that concrete
result. On auth failure, stop uploads and request account access; do not change
accounts automatically. The helper refuses preexisting targets without its own
receipt. Interrupted uploads can resume only with unchanged staged hashes and the
recorded remote head. Unexpected changes require inspection, not overwrite.
HF can append exact-file LFS rules to `.gitattributes` for large journals. The
helper accepts only appended LFS rules naming files in this publication, updates
the local public manifests and commits those hashes. Other remote changes fail
verification; do not bypass a mismatch by ignoring metadata files.

Verify every remote Git blob/LFS SHA and file set; ensure the reference repos are
unchanged. Obtain the actual Space host from HF metadata rather than guessing its
hostname. Run the browser checker against that host and confirm all videos, links
and mobile layout. Report Dataset/Space/site links, exact version, outcome and
interruption counts, public sizes, checks and limitations. Do not call upload
complete from an API return alone or claim hosted playback before testing it.
