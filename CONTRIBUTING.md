# Contributing

A change is **one edit and one commit**. The workflows check it and regenerate every output.
Never edit a generated document by hand; change the source file instead. ACHIEVE is the system of record
for an evaluation. The workbook is retired. A release from before the retirement keeps its workbook download.

## The routine

1. Edit the criterion file (`criteria/<sheet>/<ID>.yaml`), `scoring.yaml`, a register or a sheet
   introduction (`criteria/sheets.yaml`). VS Code with the YAML extension checks the fields as you type.
2. Run `python scripts/check.py` (optional locally; CI always runs it).
3. Commit with a structured message (below) and push.
4. Check the workflow run: it must be green. Download the generated web scorecard from the run if needed.
5. When a revision is ready for the Project Workstreams, tag a release candidate (see *Releasing*).

For a larger revision, work on a branch (for example `next-release`) and merge it into `main` when the
the Project Workstreams have reviewed it. Every pushed branch gets its own scorecard preview on the landing page, so the Project Workstreams
can try the changes before they are merged; the preview disappears when the branch is deleted.

## Commit messages

```
type(scope): what changed (reason or Project Workstreams reference)
```

| type | Use for | Example |
| --- | --- | --- |
| `feat` | A criterion or sub-item added | `feat(TS2): add TS2-14 status history timestamps` |
| `fix` | A correction | `fix(TS1-16): correct validator guide reference to TS0-07` |
| `docs` | Guide or introduction text only, no scoring effect | `docs(L3): clarify reconciliation steps` |
| `policy` | Thresholds, weights, critical flags, approval record | `policy!: raise Level 2 threshold to 0.90 (Project Workstreams res. 2026-14)` |
| `retire` | A criterion retired, moved or merged | `retire(L4)!: retire L4-12 (Project Workstreams decision 2026-09)` |
| `feat(testdata)` / `fix(testdata)` | Test-data rules in `testdata/` (see *Test data*) | `feat(testdata): add Section A (TD-A01, TD-A02)` |
| `chore` / `ci` / `build` | Repository housekeeping, workflows, scripts | `ci: cache pip downloads` |

Add `!` after the type when the change affects scoring (weights, critical flags, thresholds, items
added or removed). The change log groups commits by type.

## Adding a criterion

1. Create `criteria/<sheet>/<NEW-ID>.yaml` using the **next unused ID**. Copy an existing file of the
   same scoring type as a starting point.
2. Set `status: active` and `added_in:` the release it will appear in (for example `1.1.0`).
3. Add the ID to the sheet's `order` list in `criteria/sheets.yaml` where it should appear.
4. Commit: `feat(<sheet>): add <ID> <short title>`.

Scoring types:

| `scoring` | Result is entered on | Score |
| --- | --- | --- |
| `binary` | the criterion (Met / Not Met / Not Tested / N/A) | 1 if Met |
| `tier` | the criterion (Fully integrated / Standalone - manual encoding / Not Met / Not Tested) | 1 / 0.5 / 0 |
| `count` | each sub-item | share of applicable sub-items Met |
| `all-or-nothing` | each sub-item | 1 only if every applicable sub-item is Met |

`critical`: `yes` (must be Met), `subs` (the ★ sub-items decide), `no`. A sub-item with
`critical: true` is a ★ item: Not Met or N/A makes its criterion a critical failure.

## Removing a criterion — never delete the file

IDs are never deleted, renumbered or reused.

```yaml
status: retired          # or moved / merged
retired_in: 1.1.0
reason: Official conformance suite removed until a PHeReF test kit exists
replaced_by: TS0-07      # only for moved / merged
```

Commit: `retire(<sheet>)!: retire <ID> (<decision reference>)`. The criterion disappears from the sheets
and scoring and is listed in the Retired / Moved IDs table. To retire a sub-item, add
`status: retired`, `retired_in` and `reason` to that sub-item.

## Moving a criterion to another level

Retire the old ID with `status: moved` and `replaced_by: <new ID>`, then add the new criterion (with a
new ID) in the other sheet with a `history` entry pointing to the old ID.

## Policy changes

Thresholds and pass rules are DOH policy. Change `scoring.yaml` only after the Project Workstreams decision, cite the
decision in the commit message, and when the thresholds are approved set `policy.status: Approved`
with `approved_by`, `date_approved` and `reference` filled in (the check fails otherwise).

## Releasing

```bash
git tag v1.0.0-rc1 -m "Release candidate 1 for Project Workstreams review"
git push origin v1.0.0-rc1
```

The release workflow builds the web scorecard, the change summary (compared with the previous tag) and the
change log, and publishes them as a GitHub Release. Tags with `-rc` are marked as pre-releases.
After Project Workstreams approval, tag the final version (`v1.0.0`) on the approved commit.

After each push, the publish workflow can tell ACHIEVE (an HMAC-signed `POST`) that a version was published.
It needs the repository variable `ACHIEVE_WEBHOOK_URL` and the secret `CRITERIA_WEBHOOK_SECRET`. Without them,
it skips the step and the publish stays green (see `docs/maintainer-setup.md`, section 3a).

## Certificates

The certificate proof of concept is retired. ACHIEVE issues and verifies certificates from its own template.
The web scorecard has no Certificate page and no register of issued certificates. The Printed Report stays:
the Evaluation Report of ACHIEVE follows its layout.

The Verify page (`#verify/<number>`) says where to verify a certificate. The address is `ACHIEVE_VERIFY_URL`
in `scripts/common.py`, or the repository variable of the same name that the publishing workflow passes on.
Without an address the page says "ACHIEVE". The QR code of a printed proof-of-concept certificate opens this
page. A release from before the retirement keeps its certificate pages.

## Test data

ACHIEVE generates the values of each test run from the rules in `testdata/`. A file holds rules, not
values. Edit a rule in one commit: `feat(testdata): <what changed>`.

| File | Content | Schema |
| --- | --- | --- |
| `testdata/identifiers.yaml` | The identifier ranges (PhilSys, PhilHealth, item tag, referral). `placeholder: true` marks a range that the DOH has not issued. | `schema/testdata.schema.json` |
| `testdata/A.yaml` | Section A. The test referral (TD-A01), the three referrals for one patient (TD-A02), the vascular chain in three arcs (TD-A03 to TD-A07, TD-A13 to TD-A20), its variants (TD-A08 to TD-A12) and their updates (TD-A21, TD-A22). The registrant acts only as its own facility. | the same |
| `testdata/B.yaml`, `testdata/C.yaml` | Sections B and C. Slots, a template, one row for each referral and the expected report values. | the same |
| `testdata/D.yaml` | Section D. One exception for each scenario (TD-D01 to TD-D22). | the same |

- An element path is an element ID in `ig/index.json`, as in `registers/traceability.yaml`. A field with `trace`
  MUST use an element of that TR- entry. The rules contain no FHIRPath.
- A `valueset` generator MUST name a ValueSet of the pinned IGs or of FHIR core.
- A literal `value` in `expected` MUST be the value that the plan rows give. `check.py` calculates it.
  An `avg_minutes` entry has no value.
- A guide that cites `TD-D<nn>` or `C1` to `C6` MUST cite an item that exists. A `TD-` ID is never reused.
- The datetime anchors are `reveal` (the time at which the run starts), `month_start`, `month_end` and `action`. An `action` time is the
  time at which a step runs: ACHIEVE seeds a hop, sends a referral or changes a Task, or the registrant does. It is known only at run
  time. Its offset is not negative. An action time is later than the reveal time and later than every time of an earlier step of the
  same arc. A registrant-typed time is near the reveal, as in TD-A01. A step that comes after a registrant action uses `action`.
- The registrant's EMR assigns the identifiers of a referral and a Task that it sends. A scenario with `awaits: send` has no
  `referral.identifier` and no `task.identifier`. The tag stays in the chief complaint text. A `same` value that points to an item
  that the registrant sends means the SHR resource that ACHIEVE matched by the tag of that item.
- `after: <scenario id>` names an earlier scenario of Section A. The scenario is due only when the step of that scenario is done. For
  `awaits: send` and `update`, done means that the registrant transaction is matched. For `none` and `receive`, done means that the
  write of ACHIEVE to the SHR succeeded. A scenario with a `same` value that points to an item of a scenario that has `after`, that the
  registrant sends or that the registrant updates MUST have `after` too, so the order runs through the whole arc. When the `same` value
  points to a scenario that the registrant sends, `after` is that scenario.
- An identifier `pattern` MUST follow the format of the pinned PH Core: PhilSys `1234-5678-9101-1213` (four groups of
  four digits), PhilHealth `63-584789845-5` (two, nine and one digits). A `layout` with a `separator` MUST have `groups`.
  The groups MUST add up to the characters of the layout, and the `example` MUST follow them.
- `check.py` gives a warning for a placeholder range. It gives an error for a placeholder range on a release
  tag. A tag with `-rc` is not a release tag.
- `python tests/test_testdata.py` tests these rules. After you change a pin in `dependencies.yaml`, run
  `python scripts/ig_index.py` again: the index holds the ValueSets and the identifier systems.

## Help, terms and documents in the web scorecard

The web scorecard links every criterion to its terms, registers and guides. Nothing is written by
hand in the tool: it is generated from the files below, so editing one file updates every view.

| To change | Edit | Shows up as |
| --- | --- | --- |
| A term's meaning | `registers/glossary.yaml` | Underlined term in criteria text → popover; Reference › Glossary |
| An abbreviation | `registers/abbreviations.yaml` | Dotted acronym → popover; Reference › Abbreviations |
| A TB-, SRC-, TR- or IND- entry | the matching file in `registers/` | ID → popover with "Used by"; register page |
| A REF- or BREF- key (PHeReF data dictionary) | nothing: `python scripts/ig_index.py` reads it from the pinned PHeReF | ID → popover with "Used by"; register page |
| Help next to a control (ⓘ) | `registers/form-help.yaml` | ⓘ popover on Result, Scoring, Critical, Weight, Validation role, summary |
| System Profile sections, field labels, help and choices; team roles, agencies and sign-off order | `criteria/profile.yaml` | System Profile page: hint under each field, ⓘ popover, ✎ Edit on each section; one row per person on the Printed Report sign-off (keep `key` unchanged; saved evaluations use it) |
| Printed report: background and scope paragraphs | `criteria/report.yaml` | Printed report › Background, Scope and Coverage |
| Developer's / Validator's guide, Evidence | the criterion's YAML (`developer_guide`, `validator_guide`, `evidence`) | Guide drawer (buttons under each criterion) |
| Traces | the criterion's `traces` | Guide drawer › Traces, and "Used by" on the register entry |
| Technical Reference Guide prose | `docs/reference-guide/reference-guide.md` | Reference (one page per chapter; the register tables appear where the guide has a `<!-- register: KEY -->` marker, see `docs/README.md`) |

How terms are linked:

- Acronyms (FHIR, NHFR), CamelCase names (ServiceRequest) and multi-word phrases in a glossary term
  are linked automatically, once per criterion. Ordinary single words are not, so text is not flooded.
- To link another spelling, add `aliases: [Patient ID, PIN]` to the glossary entry.
- To stop a term being linked, add `link: false`.
- To attach a term to a criterion that does not mention it, add `terms: [Referral Hub]` to the criterion.
- `see:` in `form-help.yaml` and `terms:` in a criterion must name a glossary term, abbreviation,
  register ID or criterion ID; the check fails otherwise.

### Edit links (✎) on every item

Every criterion card, sheet heading, guide drawer tab, help popover, glossary term, abbreviation,
register entry, ID prefix and document chapter has a ✎ button (hover to reveal it on reference lists).
It knows the exact file and lines the item comes from and offers three actions:

| Action | What it does | Who it suits |
| --- | --- | --- |
| ✎ Edit on GitHub | Opens the file in GitHub's editor on the branch being viewed (releases open `main`). Without write access GitHub makes a fork and a pull request. | Editors |
| ⌗ Show the lines | Opens the file at the exact lines, in the exact commit the page was built from. | Anyone checking where text lives |
| ✉ Suggest a change | Opens a change request (issue) with the item, its location and its current text filled in. | Project Workstream reviewers |

A criterion's ✎ menu also lists every field and sub-item with its own lines and ✉ link, and the
guide drawer shows the source of the tab you are reading (Developer's guide, Validator's guide…).
Line numbers are computed at build time, so they never need maintaining. Edit links appear only on
the published site (they need the repository address that GitHub Actions provides).

## What the checks enforce

- every file matches its schema (`schema/`)
- IDs are unique across active, retired and legacy IDs; sub-item IDs start with their criterion's ID
- `count` / `all-or-nothing` criteria have sub-items; `binary` / `tier` criteria do not
- `critical: subs` has at least one ★ sub-item
- retired criteria have `retired_in` and `reason`; `replaced_by` points to an existing ID
- trace IDs (TR-, TB-, SRC-) exist in the registers
- every TR- entry has an `ig_trace` whose requirement keys (REF-n for the forward referral, BREF-n for the back-referral), profiles and elements exist in the
  PH Core and PHeReF versions pinned in `dependencies.yaml` (read from `ig/index.json`; after changing a
  pin, run `python scripts/ig_index.py`); every criterion a TR- entry cites exists and is active; every
  critical criterion of sheets L2B and L2C has a TR- entry or is listed under `coverage_exempt` with a reason
- every active criterion has `automation.mode_default` (`form`, `manual`, `automated` or `observed`); a sub-item without one inherits it; `kit_version` is a range such as `>=0.3,<0.4` with the lower bound below the upper bound; when a criterion pins `kit_version`, every automated sub-item (or the criterion, if it has none) lists `kit_tests`; `kit_tests` appear only on automated items of a criterion that pins `kit_version` (`tests/test_automation.py`)
- the test-data files in `testdata/` match `schema/testdata.schema.json`; every element, trace, ValueSet and `same` reference resolves; every literal expected value equals the value that the plan rows give; every `TD-D` and `C1` to `C6` that a criterion or an entry of `registers/traceability.yaml` cites exists; a placeholder identifier range is an error on a release tag
- in Section A, an `after` key names an earlier scenario, an `awaits: send` scenario has no referral or Task identifier, a `same` value that points to a sent item has the matching `after` key, a `same` value that points to a scenario with `after` or to an update has an `after` key too, no action offset is negative, and no step that comes after an action time uses the `reveal` anchor
- every file carries a license: content CC BY 4.0, code GPL-3.0-or-later (`reuse lint`; new folders need an entry in `REUSE.toml`)
- every sheet has a threshold; an Approved policy has its approval details
- `tool/scoring.js` scores the test scenarios of `tests/scenarios.yaml` with the recorded results (`python tests/test_scoring.py --record` records them
  again after an intended scoring change)
- `see:` entries in `registers/form-help.yaml` and criterion `terms:` resolve to a glossary term, abbreviation, register ID or criterion ID
- every `<!-- register: KEY -->` marker in the Technical Reference Guide names a known register, and each register appears once
- sheet `tab` names in `criteria/sheets.yaml` are unique
