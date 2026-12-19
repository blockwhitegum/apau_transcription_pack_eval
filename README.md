# APAU Transcription v6.3

**[中文说明与十道题面](README.zh-CN.md)** · [Workbook](docs/APAU_扒谱任务书_v6.xlsx) · [Reviewer guide](docs/工程交接.md) · [Scoring](DESIGN_TRANSCRIPTION.md) · [Cases](docs/专家反馈与判例.md) · [Validation](audit/README.md) · [Rights](LICENSE_AND_CREDITS.md)

A **public practice set in Chinese** about preparing usable rehearsal parts. Five tasks ask for a listening report with paired melodic lines. Five ask for repaired MIDI and a report. Code, waveform analysis and spectrograms are allowed. The score reflects the submission, not the tools.

## Pick a task

| Listening · submit `report.md` | MIDI repair · also submit `fixed.mid` |
|---|---|
| [U01 · L2](tasks/U01/input/prompt.md) Which violin parts need separate bowing? | [E01 · L2](tasks/E01/input/prompt.md) Keep mallet responses distinct from decays and vocal pickups. |
| [U02 · L2](tasks/U02/input/prompt.md) Is it safe to repeat each six-bar bass part? | [E02 · L2](tasks/E02/input/prompt.md) Repair double stops and the guitar-to-vocal handoff. |
| [U03 · L2](tasks/U03/input/prompt.md) Separate the pickup from the loop start. | [E03 · L3](tasks/E03/input/prompt.md) Undo linked kick and bass quantization without inventing attacks. |
| [U04 · L3](tasks/U04/input/prompt.md) Find the first sustained note that breaks a transposition. | [E04 · L3](tasks/E04/input/prompt.md) Route syllables to two mics through unscripted handoffs. |
| [U05 · L3](tasks/U05/input/prompt.md) Should a phrase be patched after the two versions are aligned? | [E05 · L3](tasks/E05/input/prompt.md) Separate lead, guitar and bass at a three-way cue. |

The main recordings and corresponding human transcriptions come from ten projects. Seven tasks add controlled **synthetic** rehearsal variants: 46 pairs, 92 windows and 426 scored onsets. These are not new live performances. Use `mix.wav` for the primary task and `take.wav` for the independent rehearsal timeline. The E04 routing guide `stage.wav` shares the primary timeline. See [source coverage](docs/工程利用率.md).

## Run locally

Use Python 3.11. The optional webpage checks use Node.js with no third-party JavaScript dependencies.

```powershell
python -m pip install -r requirements.lock
python -B -m apau_transcription verify
python -B -m unittest discover -s tests
node tests/pages.mjs
python -B -m apau_transcription pack --audience input
python -B -m apau_transcription pack --audience listener
python -B -m apau_transcription pack --audience evaluator
```

Each command to `pack` produces ten separate ZIPs with checksums. Add `--task E04` for a single task. Extract the archive before opening the local HTML. Do not send the full checkout, workbook or reviewer materials to a candidate.

| Audience | Open after extraction | Contents |
|---|---|---|
| Candidate | `input/填写助手.html` or `input/prompt.md` | Brief, applicable audio, report template, public contract and, where applicable, draft MIDI. |
| Independent musician | `private/混音首听.html` | Candidate-side audio, role directions and a blank log. No draft, key or isolated tracks. Seal two separate CSVs before comparison. |
| Evaluator | `private/听审工作台.html` | Complete task, reference, source notes, rubric, scorer, review audio and ballot export. For all ten tasks use the [root desk](听审工作台.html) in a full checkout. |

In an evaluator ZIP, put a response under `submission/`. Run `python -I private/score.py submission --out result.json`. Each reviewer imports this result independently, then exports a ballot. Run `python -I private/score.py submission --pair first.json second.json`. The ballots refer to the exact submission and key, not just the task ID.

## What has and has not been checked

- The program awards up to 70. Each section has separate listening (4) and rehearsal-action (3.5) judgments with two independent votes. There is **no score cap for rework**. Delivery acceptance is a separate flag. The [132 cases](audit/boundaries.json) use simulated votes only.
- Four families of numeric estimates yielded 29,418 combinations including repeated priors and invalid MIDI. Their highest diagnostic value was 12.4444, assuming full credit for all musically eligible review components. On the seven tasks with rehearsals, providing a correct primary answer and using the key to select a prediction per role yielded at most 29.50.
- **The reverse control crosses 30 on all seven tasks** (U02: 38.4444) when the entire rehearsal answer is supplied instead. U05 reaches 34.956 with all locators and the four x lines supplied, then y lines selected using the key. [Details and limitations](audit/README.md).
- These are development checks, **not independent model trials** or a guarantee that a code-capable model without direct audio input will score at most 30. The public solutions, prior releases and task histories are accessible. The folder name `private/` is not an access control.
- Independent musician sign-off, genuinely unseen recordings, model retesting, native DAW round trips and clearance remain outstanding. See [release status](dist/release_status.json). Public access does not grant training or redistribution rights.
