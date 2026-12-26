# Standalone rebuild & validation report

**Date:** December 25, 2026 (America/Chicago)  
**Source:** [Merged PR #6](https://github.com/ryan-charette/letterboxd-distribution-designer/pull/6)  
**Base:** `2f64d77ef13f34e081ea1571eaefa004ea73e6af` (verified `main` at checkout)  
**Result:** PASS — official standalone build, full test suite, and offline Chromium smoke test.

## Artifact

| Property | Value |
| --- | --- |
| Filename | `letterboxd-distribution-designer.html` |
| Size | 204,331 bytes |
| SHA-256 | `6b7589ea21f4a7504742f4789d9bede7c31e20561bfc5ac55df1c66d75508d52` |
| Git blob SHA | `9b261eafade0a18a5cfbd1322b40c18a01ac5675` |
| Previous standalone blob | `04ab32d60931a2dacb0611764c685482474e6078` |
| Delivery mode | Open the HTML file directly; no server or network connection required. |

The repository source was retrieved at the exact merge commit using GitHub and the source/test/build files were checked against their recorded Git blob hashes. The original standalone HTML was also checked against its blob hash. The original ranking and preference-model source files remain unchanged.

The build uses the repository's own `npm run build:standalone` command (Vite production bundle followed by the HTML inliner). Two successive builds of the final source produced the same SHA-256. The generated file contains one inline module script and one inline stylesheet, with no external `src` or `href` attributes.

## Changes beyond regeneration

- Corrected one stale budget-help sentence that still claimed favorites received extra attention. It now describes information-gain selection independent of the top-four setting.
- Removed the obsolete rebuild warning in the quick-start instructions now that the generated HTML is current.
- Added one rendered-control regression test and two ranking regression tests: exhaustive discounted gain against eligible pairs and least-recent fallback when every tiny-library pair is cooling down.
- Added the optional, reproducible offline Playwright smoke test in `scripts/validate-standalone.py`.

No change was made to PR #6's ranking algorithm, data schema, stopping logic, or CSV logic; the additions validate and accurately describe those merged behaviors.

## Test execution

| Command / check | Outcome |
| --- | --- |
| `npm install --no-audit --no-fund --package-lock=false` | PASS — dependencies installed |
| `npm test` (unmodified merged source) | PASS — 19/19 after dependencies installed |
| `npm test` (final proposed changes) | PASS — 22/22; 0 failures, 0 skipped |
| `npm run build:standalone` (final proposed changes) | PASS — 29 transformed modules; generated HTML |
| Repeat official standalone build | PASS — byte-identical SHA-256 |
| Standalone HTML structure | PASS — inline script and style; no external file references |
| Offline Chromium via Playwright, direct `file://` URL | PASS — all six scenario groups, no page errors or external HTTP requests |

The first attempt to run the complete test suite before installation passed 15 ranking tests, but failed to import Vite for the rendered tests. Installation resolved that environmental blocker; the complete suite subsequently passed. The system Chromium wrapper similarly had no installed executable behind it. An isolated npm-provided headless Chromium binary enabled the actual browser checks; it is not an app dependency.

**Environment:** Node 24.24.0; npm 11.21.3; Vite 6.4.6; React and React DOM 18.3.1; Tailwind CSS 3.4.19; Playwright for Python 1.62.0; headless Chromium 158.0.8127.0. The repository has no package lockfile; resolved dependency versions reflect this run, so a later fresh dependency resolution need not produce identical bytes.

## Feature-by-feature evidence

| Requirement | Status | Validation |
| --- | --- | --- |
| Top four optional and default off | PASS | In a new offline browser session, checkbox unchecked; comparison-card membership hints and results top-four panel absent. Checked it: both hints, four-favorite panel and contender section appeared; unchecked it again. Rendered-control regression verifies checked/unchecked markup. |
| Information-gain pairing | PASS | Original exhaustive 50-film test plus additional history-aware exhaustive test (cooldown, repeat discount and identical pairs in both modes). Tiny-library least-recent fallback tested. Browser smoke compared actual presented pairs against an independently implemented exhaustive gain calculation before/after skip and answer; enabling top four kept the same active pair. |
| Saved preferences | PASS | Browser reloaded the same local file with top four enabled, then with it disabled. Quality target 99%, five-minute budget, whole-star mode, imported-rating seeding disabled and imported films survived reload. Unit tests also pass legacy migration and exact replay. |
| Skip, answer, undo | PASS | Browser skip changed the eligible pair without changing rating evidence; keyboard answer updated match counts; undo restored films and history and returned to the original pair. Unit tests cover replay and global refit boundaries. |
| Tier-only vs top-four stopping | PASS | Single-tier curve fixture was loaded into an isolated synthetic saved session of eight equally rated films. Tier-only mode stopped at the quality target; enabling top four resumed because membership remained uncertain; disabling stopped again. Export worked at the stop. |
| Time-budget stopping | PASS | Browser performed 100 actual answer clicks at the five-minute minimum budget, showing the distinct time-budget stop and disabling comparisons. CSV export remained active. Raising the budget to ten minutes resumed with all 100 answers retained. Unit tests separately verify 1,200 and 3,600 comparison budgets. |
| CSV exports | PASS | Captured and parsed actual file downloads in both modes, including a title containing commas and quotes. Top-four columns **Top Four Position** and **Top Four Membership Probability (%)** were omitted when off and included when on; ranks 1–4 populated, other positions blank, all membership probabilities within 0–100 and total approximately 400%. All non-top-four columns and values matched across the initial toggle. Verified eight rows, rank order, rank ranges, tier probabilities, and successful provisional/stopped exports. |
| Offline standalone | PASS | Opened the actual rebuilt file directly with browser network disabled. No external HTTP(S) requests or uncaught browser page errors were observed. |

## Scope and unavailable checks

- Live browser checks ran in headless Chromium only, at a 1440 × 1000 viewport. Safari/WebKit, Firefox, mobile browsers, OS-specific file-origin storage behaviors, manual visual/accessibility review, and screen-reader testing were not available/performed in this environment.
- Synthetic, non-private CSVs were used; no personal Letterboxd data was accessed. Real-library and Letterboxd site re-import acceptance were not verified.
- Large-library performance benchmarks, calibrated real-world accuracy, and long real-time sessions (as opposed to model answer-count caps) were outside this release check. The older recorded benchmarks predate the new pairing algorithm. This validation does not establish real-world ranking accuracy or guarantee that the estimates meet a given target.
- Full repository test suite and final production build were available and passed. The subsequent browser fallback resolved the missing system executable, so there are no outstanding execution blockers for the listed Chromium checks.

## Reproduce

From the repository root:

```sh
npm install --no-audit --no-fund --package-lock=false
npm test
npm run build:standalone
sha256sum letterboxd-distribution-designer.html
```

Optional end-to-end checks (requires Python Playwright and Chromium):

```sh
python -m pip install playwright
python -m playwright install chromium
python scripts/validate-standalone.py
```

Set `CHROMIUM_EXECUTABLE` to an existing compatible Chromium executable if needed. The smoke test uses an isolated browser context, synthetic CSV data, offline mode, actual local-file navigation, actual downloads, and no real Letterboxd account.
