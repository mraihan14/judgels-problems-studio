# Judgels Problem Studio

Local web application for authoring, pulling, editing, and publishing courses, lessons, bundle quizzes, and programming problems for [Judgels](https://github.com/ia-toki/judgels). Includes a contest monitor with manual essay grading, `.jps` package export/import, and offline-bundled editors (TinyMCE, CodeMirror, KaTeX).

## Requirements

- Python 3
- Optional compilers for running reference solutions locally: `g++`, `gcc`, `javac`/`java`
- Optional: `tcframe` (only needed if you export `spec.cpp` files; see `install_tcframe.sh`)
- Optional: Docker access on the same host as Judgels if you use the database purge tool

## Setup

```bash
./install.sh
./run.sh
```

Open `http://localhost:5050`. You can override the bind host or port with `--host`, `--port`, or the `PORT` environment variable.

From the home page, **Buat course contoh** creates a sample course with lessons, a quiz, and programming problems so you can explore the workflow before connecting a server. Sample items are flagged and can be removed in one click.

## Overview

| Section | Purpose |
| --- | --- |
| Course / Lesson / Quiz | Rich-text authoring (TinyMCE + KaTeX), bundle quizzes, and chapter ordering |
| Problems | Statement editor, input format shorthand, GUI test cases, starter code (skeletons), reference solutions, editorials |
| Monitor | Active contests, programming and bundle scoreboards, CSV export, manual essay grading |
| Pull from Judgels | Import existing problems, quizzes, lessons, and courses from a Judgels instance |
| Export / Import | Portable `.jps` zip packages for individual items, selections, or the entire workspace |
| Settings | Judgels server URL and credentials, plus access to the database purge page |

## Key Workflows

### Starter Code (Fill-in-the-Blank Problems)

Judgels exposes starter code in the submission editor when a problem contains media files named `skeleton.<ext>` (`.cpp`, `.py`, `.java`, `.c`). In JPS, open the **Starter code** tab on a programming problem to generate them in one of three ways:

1. Write the skeleton directly (with `TODO` markers).
2. Generate input-reading boilerplate from the input format (C++, Python, or Java).
3. Derive it from a reference solution by wrapping the answer block in `JPS:BEGIN` / `JPS:END` comments.

Leaving a language empty and republishing removes that skeleton file from Judgels.

### Input Format Shorthand

Under **Problems -> Input format**, you can type a format close to how it appears in a problem statement and let JPS infer the structure and variable bounds:

- `[T]` on the first line repeats the format for `T` test cases per file.
- Uppercase names (`N`, `A`, `B`) represent scalar variables.
- `a1 a2 ... aN` or `aN` defines an array; `aNM` defines a grid; `"sN"` defines a string.
- Array generators support random values, ascending/descending sorted sequences, permutations, and custom Python functions (`def gen(rng, n, lo, hi, vars)`).

### Contest Monitoring & Essay Grading

Judgels' `EssayItemEngine` always scores essay answers as `0` and provides no API endpoint for grading them. JPS calculates bundle scoreboards locally under **Monitor**, where you can grade essay responses inline (decimal scores supported, quick buttons for `0`, half, and full credit, `Enter` advances to the next answer). Grades are stored in `workspace/essay_grades.json` and reflected in the JPS scoreboard and CSV exports; they are not pushed back to Judgels.

For `/v2/contests/submissions/bundle` responses that fail with HTTP 500 on the server, JPS uses the per-contestant `/summary` endpoint and attempts to diagnose which problem failed to load when the server still errors out. Publishing also treats commit failures on newly created problems, quizzes, or lessons as hard errors to avoid leaving uncommitted items behind.

### Pulling Existing Content

**Pull from Judgels** reads existing problems, quizzes, lessons, and courses (including chapters and item order) from a connected server. Pulled items stay linked by JID/slug, so republishing updates the original record in place instead of creating duplicates. Pulling again overwrites the local copy.

- Programming problems keep their existing test data and grading config until you explicitly regenerate them.
- Quizzes preserve original grading regexes under the advanced regex field.
- Only `Batch` and `Batch with Subtasks` grading engines are currently supported.

### Publishing

Use **Publish** on an individual item or **Publish course** to push a full course (lessons, quizzes, problems, chapters, and course metadata). Only changed content is re-uploaded, and previously published items are updated in place.

> Re-publishing a quiz deletes and recreates its items on Judgels. Avoid doing this after participants have already submitted answers.

### Export / Import (`.jps`)

`.jps` files are zip archives containing statements, media, reference solutions, starter code, and test data. You can import multiple archives at once as fresh copies (new IDs with course references remapped) or overwrite matching IDs for backup restoration, with an option to preserve Judgels links. Malformed archives and unsafe zip paths are rejected.

### Database Purge (Destructive)

Because Judgels does not expose delete endpoints for problems, lessons, chapters, or courses, the purge tool runs via `docker exec` against the MySQL and server containers (JPS must run on the same machine as Docker). It restricts deletions to an allowlist of content tables (optionally contest problem lists and submissions) while leaving accounts, settings, and contests untouched.

Before deleting, the tool counts affected rows, requires explicit confirmation, and writes SQL and file backups to `workspace/purge-backups/`.

To restore from a backup:

```bash
docker exec -i judgels-db mysql -uroot -p<password> judgels < purge-<timestamp>.sql
```

Then extract `purge-<timestamp>-folder.tar.gz` back into the Judgels server data directory.

## Project Layout

```text
app.py                Flask entry point and routes
studio_core.py        Workspace storage, problem editing, runner, test case generation
studio_publish.py     Judgels API client and publishing workflow
studio_pull.py        Read/import existing content from Judgels
studio_monitor.py     Contest statistics, scoreboards, and manual essay grading
studio_notation.py    Input format shorthand parser
studio_transfer.py    .jps archive export and import
studio_purge.py       Docker-backed database purge with backups
studio_examples.py    Sample course generator
templates/            Jinja2 HTML templates
static/               CSS, JS, and vendored TinyMCE / CodeMirror / KaTeX
examples/             Sample PDF and solutions (C, C++, Java, Python)
tests/                Unit tests and mock Judgels servers
workspace/            Local data and backups (gitignored)
```

## Notes and Limitations

- Tested against local mock servers modeled after Judgels source code, not yet verified end-to-end against every live Judgels deployment. If a read endpoint returns an unexpected shape, raw HTTP errors are surfaced directly.
- Uploaded reference solutions and custom generators are executed **without sandboxing** on the local machine. By default, the server binds to `127.0.0.1`.
- Interactive problems and custom checkers are not supported.
- Manual essay grades stay local to JPS and are not written back to Judgels.
- TinyMCE is vendored under GPLv2+.
