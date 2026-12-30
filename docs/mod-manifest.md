# SBSE manifest v1 and dependency planning

Each package is a folder named exactly after its lowercase mod ID, with a
`mod.json` manifest and a relative Lua entrypoint. The metadata planner neither
installs packages nor loads Lua. It always reports `runtime_allowed: false`.
Planning API version `0.1.0` is a proposed contract version, not a live scripting
API or a statement of game support.

## Required fields

| Field | Meaning |
|---|---|
| `schema_version` | Integer 1 |
| `id` | Unique lowercase ID, e.g. `author.my-mod` |
| `name` | Display name |
| `version` | Numeric MAJOR.MINOR.PATCH; no prerelease or build suffix in schema v1 |
| `entrypoint` | Relative POSIX-style Lua path under the package directory |
| `requires_sbse` | Planning API version range |

## Optional fields

| Field | Meaning |
|---|---|
| `description`, `author` | Display metadata |
| `requires` | Object mapping mandatory dependencies to version ranges |
| `conflicts` | Object mapping incompatible packages to version ranges |
| `load_after` | Array of IDs; ordering applies only if both mods are selected |
| `settings` | Optional declarative per-profile settings (Preview 13+) |
| `game_builds` | Array of numeric Steam Build ID strings; intentionally omit unless a precise constraint is necessary |

Ranges support `*`, exact versions, and whitespace-separated AND clauses with
`=`, `>`, `>=`, `<`, and `<=`. Operators must not be separated from versions.
Example: `>=1.2.0 <2.0.0`. Unsupported syntax, such as OR or caret ranges, is
rejected rather than guessed. One installed version per ID is supported.

An explicit selection automatically includes its transitive mandatory
dependencies in the proposed load plan. Missing/incompatible dependencies,
conflicts, API/build constraints, and ordering cycles block the entire plan.
Independent mods are ordered lexicographically for reproducibility.
The optional ordering list does not implicitly include or enable mods.

No selection produces an empty plan. `--all` plans all installed packages.
Neither command changes package state. Malformed manifest JSON, duplicate keys,
unknown fields, invalid relative paths, linked directories/entrypoints, and
missing entrypoint files are rejected. The checker reads metadata only; Lua
scripts are not sandboxed or validated here and are not executed.

## Example

From the repository root:

```powershell
py -3.13 -m unittest discover -s tests -v
py -3.13 -m src.core.resolve_mods --mods-dir examples/mods --enable example.hello --game-build 27477013
```

The provided inert examples should produce `plan_valid`, list
`example.core` in `auto_included`, and order `example.core` before
`example.hello`. Exit code 0 indicates an internally consistent plan, not
permission or runtime compatibility. Exit code 2 means planning failed.

The build argument is caller-supplied metadata for planning. Before any future
activation, integrate this plan with the separate compatibility gate and a
verified authorized runtime adapter. An unknown build or inactive adapter
must never be bypassed by a successful plan.


## Declarative configuration (Preview 13)

Packages may define up to 24 settings in the optional `settings` object. Older
manifests without this field remain valid; older SBSE previews reject the new
field, so document Preview 13 as a requirement when distributing such packages.
The planning API version remains 0.1.0; it is not a preview-version comparator.

```json
{
  "settings": {
    "show_notice": {
      "type": "toggle", "label": "Show example notice", "default": true
    },
    "notice_count": {
      "type": "slider", "label": "Example notice count",
      "min": 1, "max": 10, "step": 1, "default": 3
    },
    "notice_style": {
      "type": "choice", "label": "Example notice style",
      "options": ["Classic", "Compact", "Detailed"], "default": "Classic"
    }
  }
}
```

Keys are 1–64 ASCII alphanumeric/dot/underscore/hyphen characters, beginning
with an alphanumeric. Labels are nonempty printable strings of at most 64
characters. Toggle values must be JSON booleans (not numbers). Sliders use
integers within -100000 through 100000, positive integer steps, at most 1000
intervals, and aligned bounds/default. Choices have 2–8 distinct values of
1–48 ASCII alphanumeric/space/dot/underscore/hyphen characters, beginning with
an alphanumeric with no trailing space; default must be one of them. Unknown
setting fields/types, invalid defaults and duplicate JSON keys are rejected.
No scripts, dynamic expressions or path inputs are accepted as controls.

Declared defaults are applied at read/handoff time; the profile stores only
overrides. Existing undeclared JSON keys are preserved (desktop/CLI legacy
configuration remains available). The native Configure screen exposes only
declared settings. Invalid declared overrides left by a package update,
legacy profile edits or a low-level CLI are flagged; the manager, profile
plan, mock plan and session handoff refuse selected packages with invalid
declared settings until corrected. Reset removes declared overrides, not
unrelated values or other profiles. Updating/removing a package does not
silently migrate or erase configuration. The actual game runtime remains
disabled.

The checked-in Example Hello package declares these three values. The
original trusted mock host uses them to vary its example log notices; package
scripts in the manager remain inert. This is not a gameplay mod.
