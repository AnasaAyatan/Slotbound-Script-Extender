# SBSE 0.1.0-preview.10 Windows verification

Date: 2026-12-21

Tested source: 366d1cb1ff77afd1f3587a46e1aa4a15fd21b161.

Evidence: user-supplied Windows PowerShell transcript of the installed Steam
copy (App ID 4459590, build 27477013). Working tree status was clean.
No local paths, process addresses, save contents or proprietary files are
included here.

| Check | Result |
| --- | --- |
| Python 3.13 unittest discovery | 282 total, 279 passed, 3 skipped, 0 failures |
| On-disk compatibility | baseline_match, all five recorded SHA-256 fingerprints matched |
| Live inventory while game closed | not_running |
| Live inventory with game running | live_baseline_match (observed in two distinct process instances) |
| Final direct live diagnostic exit code | 0 |
| Process responsiveness | True |
| LÖVE file version | 11.5 r2 |
| SDL2 file version | 2.28.5.0 |
| Lua module | expected local lua51.dll observed |
| Steam API module | expected local steam_api64.dll observed |

The temporary test messages about companion exit and a synthetic failure
appeared within an otherwise successful automated test run. An initial
PowerShell wrapper reported a nonzero live-check exit code and discarded the
JSON before displaying it; the exact reason for that check is unknown.
The direct retry printed the full JSON and succeeded. The live CLI returns
0 for live_baseline_match and 2 for other statuses.

The user requested an online read-only check. Network connectivity, Steam's
online/offline state, and session isolation were not independently verified.
The diagnostic reported runtime_allowed=false, adapter_status=unverified,
session_isolation_verified=false, in_memory_code_verified=false,
game_launched=false and process_modified=false. No gameplay mod was loaded.
This result verifies observed process/module identities and matching
on-disk files, not in-memory code integrity or permission to activate mods.

GitHub Actions run 50910310084
is the existing hosted preview.10 verification reference.

Next: the documented optional offline one-shot public Lua callback
observation in [live-lua-trace.md](../live-lua-trace.md). No live runtime
adapter is enabled by this evidence. No distribution version change is
needed for this verification-only record.
