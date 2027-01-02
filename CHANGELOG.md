# Changelog

## 0.3.0 — stable retail release

- Promote the RC1 desktop, native F10 menu, installer and offline mod workflow to the stable Windows distribution.
- Native cheats were confirmed working in-game by the project owner after RC1; Windows verification passed.
- Publish full and native-only versioned ZIPs with SHA-256 checksums. Existing preview installations and profiles are retained.
- Compatibility remains limited to reviewed Steam build 27477013; local effects can modify normal saves.

## 0.3.0-rc.1

- Play-first desktop navigation, concise mod management and human-readable package details; advanced sessions and recovery remain accessible.
- Native F10 tabs, clearer status and action rows, all seven cheat controls on the first page, and fast keyboard navigation.
- One-step verified versioned installation and manager launch; shorter quick start, documentation index and retained historical research.
- Preserves Preview 7's reviewed loader, save backup and paired spin allowance/credit behavior. The project owner subsequently confirmed that RC1 cheats worked in-game.

## 0.3.0-retail-preview.7 (development)

- Fix ordinary spin allowance: free-spin grants, reel vouchers and maintenance now update both remaining spins and free-price credits, with paired bounds and phase checks.
- Distinguish Spins Left, Free credits and Core redraws in native F10 and expose optional remaining-spin resource snapshots. Existing packages and settings remain compatible.
- Retail observed the earlier coin increase and free pricing; the spin allowance correction passed fixtures; the owner subsequently reported that Preview 7 worked in-game.

## 0.3.0-retail-preview.6 (development)

- Added explicitly approved direct-Steam local cheat mode with recognized-save backup and live approved-save path checks. No prior isolated receipt is required for the seven bounded cheats; normal auto-load remains observation-only and inventory effects remain isolated-only.
- Direct Steam native F10 and cheat-menu rendering were observed in retail Windows. Actual local cheat writes remain candidate behavior; regression fixtures test the activation, write gates, save path loss and run reset.

## 0.3.0-retail-preview.5 (development)

- Added opt-in Steam auto-load, explicit approved-profile replacement and owned-loader removal/recovery. Direct Steam launches remain effect-blocked.
- Added a startup guard for the reviewed executable location, build and fingerprints. Actual direct Steam startup remains unverified.

## 0.3.0-preview.2

- Add a source-level startup module for a cooperating Slotbound build. Check
  session identity and the host's approval of the exact profile before loading.
- Add Windows PowerShell 5.1 tests for the installed interpreter, startup,
  simulated events, F10, item use, isolation loss and shutdown.
- Keep Steam build 27477013 classified as having no verified startup call.

## 0.3.0-preview.1

- Export reviewed manager profiles for Lua API v1 and cooperating LÖVE builds.
- Route phase, spin and wave events to packages and add bounded run inventory.
- Add Field provisions, native menus, HUD and explicit opt-in item effects.
- Keep normal Steam launches separate. Build 27477013 has no verified Lua loader.

## SBSE Companion 0.2.0

- Run approved Lua 5.1 panels from the manager, with a separate worker, bounded callbacks, and explicit approval for each session. Add the F10 window connection and optional HUD.
- Include editable session clock and manual wave tracker packages, a mod author guide and a Windows player ZIP. Exclude native trials and game content.
- The original-file control for 27477013 exited after 189 ms. A separate installed instance appeared. After closing, the backup file exactly matched the previous primary save. The new primary differed. No game-side Lua execution was demonstrated.
- Wait for other observed Slotbound instances within the existing time limit. Report exact save rotation matches while still flagging changed saves.

## Earlier developer previews

- Preview.24 adds an offline stock control for the preview.23 exit with code 1 and missing game receipts. The control stages the same reviewed files with the original Lua DLL under its shipped name. It skips compilation and never runs the SBSE probe.
- Start the PowerShell observer before either launch. Report child lifetime and bounded startup message categories without including raw output. Keep the existing save backup, verification and disabled runtime.

- Preview.23 adds an opt-in offline test that builds a fresh copy, checks saves before and after, and reports the staged process exit, observed windows, selected DLL paths and other Slotbound instances. PowerShell observes for a bounded interval and never terminates a game.
- Report the first staged Lua resume separately from the fixed calculation. Check both receipts against the process that produced them. Keep the existing eligibility conditions and disabled gameplay runtime.
- Preview.22 on build 27477013 passed the independent 148-export test. The game receipt was missing. Both recognized saves matched the backup after the attempt and no matching crash event was reported. The original launch did not record a window or exit code.

- Implement a source-only staged native Lua witness with exact reviewed DLL fingerprints, export parity, a fixed protected Lua chunk, and an independent actual-DLL selftest before manual offline game testing. The game and its installed files are not modified by preparation; actual game-side receipt pending.

- Add bounded, read-only discovery of explicit extension/session launch-option markers and named extension export candidates in the reviewed main executable. No game launch, package extraction, or runtime authorization.

- Combine the real reviewed Lua package host and persistent native manager in a single explicit callback session contract. Stop installed scripts before profile/package changes and require a new approval after changes; refuse unsupported game host kinds.
- Regression-test ordered shutdown through the existing manager transport and package/profile store in both Lua interpreters, with actual installed ZIP entrypoints and the original native menu.
- Verified preview.19 installed Lua example receipt on the user's Windows machine (both packages stopped, package_execution_passed, no game loaded). Correct legacy PowerShell native string quoting in the dependency check and execute the complete wrapper in Windows CI to prevent recurrence.


- Connect the real package/profile resolver to explicit, digest-approved Lua entrypoint execution in a separate independent host.
- Add a reusable package activation module, runnable ZIP example mods, lifecycle reports and regression tests for code/config changes, dependency failures and interpreter selection.
- Retain game runtime denial; no new startup tracing, callback guessing or menu preview.

- Established project requirements.
- Completed initial installation audit.
- Identified LOVE 11.5 and Windows x64.
- Established unified, update-resilient development direction.
- Added read-only Steam build and fingerprint recognition with fail-closed results.
- Added versioned build catalog and 12 synthetic compatibility tests.
- Verified the compatibility gate against the local Windows Steam installation.
- Added strict mod manifest schema v1, deterministic dependency planning, and two inert example packages.
- Added 29 manifest and resolver tests (41 cumulative).
- Verified schema v1 and dependency planning on the local Windows installation (41 tests passed).
- Added persistent profiles, per-mod configuration, atomic state writes, and profile-based dependency planning.
- Added 26 profile tests (67 cumulative).
- Verified profile persistence and dependency planning on Windows (67 tests passed).
- Added bounded ZIP validation, staged package installation, version-checked updates, retained removals, and pending-transaction protection.
- Added 28 package tests (95 cumulative).
- Verified ZIP installation, dependency planning, and retained removal in the Windows CLI demonstration.
- Fixed platform-dependent ZIP path fixture construction; a dedicated raw-backslash regression test preserves local and central header names, and traversal cases use isolated stores. All 96 tests passed locally and with Windows-style ZIP normalization emulated; Windows retest pending.
- Verified the corrected 96-test package suite on native Windows.
- Added explicit package history restoration, rollback and safe interrupted-transaction recovery.
- Added verified save snapshots and non-overwriting export of recognized save files; no live save restore.
- Added 30 recovery and save-backup tests (126 cumulative).
- Verified the 126-test recovery and save-backup suite and recovery smoke checks on native Windows.
- Added an original mock-only Lua SDK, dependency-aware lifecycle, event subscriptions, state/config snapshots, and callback error isolation.
- Added a resolver-backed trusted example harness, 5 mock plan tests (131 Python tests cumulative), and 17 Lua runtime tests. Tested with independent Lua 5.4; Windows Lua 5.1/LuaJIT verification pending.
- Verified 131 Python tests and 17 mock runtime tests on each of native Windows Lua 5.1 and LuaJIT 2.1; the game compatibility scan remained baseline-match with execution denied.
- Added the original desktop manager preview with named profiles, dependency-aware requests, local ZIP operations, configuration, compatibility scans, retained-package recovery, and verified save export.
- Added isolated synthetic demo workspaces and 23 manager service tests (154 Python tests cumulative). Graphical Windows verification pending.
- Verified the 154-test manager suite and graphical desktop startup on native Windows; dependency order displayed correctly.
- Added a portable Lua native menu model and original LÖVE 11.5 renderer, a reproducible source-only preview archive, and a sequenced demo-only data mailbox connected to existing manager services.
- Added 13 Python native preview tests (167 cumulative), 8 Lua menu tests, and a Lua/Python action round trip; tested using an independent Lua 5.4 interpreter and graphics contract stub. Windows Lua and actual LÖVE graphical verification pending.
- Verified the 167-test Python suite, both Windows Lua interpreters, native menu tests and action round trips; native LÖVE window opened successfully and showed the expected dependency order.
- Added source-only development preview version 0.1.0-preview.1 with deterministic archive layout, per-file SHA-256 manifest, sidecar verification, and 12 tests (179 Python tests cumulative).
- Configured pinned GitHub Actions workflows for Windows/Linux tests and cross-platform preview reproducibility; private CI artifacts only. Documented current integration limitations and developer inquiry.
- Fixed the GitHub Actions YAML parsing failure by making the binary-only pip command a block scalar. Validated workflow YAML locally.
- Added public PE loader metadata and Steam installation integration readiness probe; reports actual architecture, direct imports, selected public Lua/LuaJIT/LÖVE API names, visible extension candidates, and unknown-build fingerprints, while keeping runtime disabled. Added 17 synthetic tests (196 Python tests cumulative).
- Bumped the reproducible source-only development preview to 0.1.0-preview.2. Native game-integration probe results pending.

- Verified the Windows integration probe against the audited build: x64 LuaJIT family, no visible extension candidates, execution denied; 195 Python passes and one skipped symlink test.
- Corrected Windows CI test expectations to compare canonical paths rather than DOS short-name aliases.
- Added a cooperative original LÖVE host overlay with F10 toggle, modal input routing, graphics-state restoration, screen-target guard, and fault isolation; added 10 Lua contract tests.
- Bumped the source-only developer preview to 0.1.0-preview.3. Cooperative graphical verification on Windows pending.

- Recorded native Windows user tests: 196 Python tests (one symlink skip) and both Lua interpreter suites including the cooperative overlay. Verified the running game loads its local LÖVE 11.5 r2, SDL 2.28.5, Lua and Steam API libraries; exact LuaJIT revision not confirmed from version resources.
- Added a Windows process/module inventory with dual on-disk baseline checks, path matching, explicit denial of game runtime, and 14 fixture tests (210 cumulative).
- Bumped the source-only developer preview to 0.1.0-preview.4; live CLI verification pending.

- Verified the Windows live inventory against Steam build 27477013 (209 Python tests passed, one symlink skip); Windows/Linux CI and cross-platform archive comparison passed.
- Added an original game-attached Windows companion over the real game window with F10 toggle, focus-sensitive positioning, no process injection, and automatic shutdown; reuses the existing SBSE manager and local storage. Game-side script execution remains disabled.
- Added 28 window-policy and boundary tests (238 Python tests cumulative) and bumped the source-only developer preview to 0.1.0-preview.5. Actual Windows GUI behavior awaits local verification.

- User screenshot confirmed the external SBSE window rendered over the actual running Slotbound game. Windows/Linux CI and cross-platform archive comparisons passed for preview.5.
- Fixed observed clipping at the bottom of the desktop/companion Mods tab by reserving control and status rows and allocating flexible table/detail panes on all tabs. Reduced vertical spacing, wrapped path/status labels at actual width, and increased the large-window panel size while keeping it within the game client area.
- Added four headless layout-contract tests and an opt-in real Tk geometry test; bumped the source-only preview to 0.1.0-preview.6. Windows visual verification of the layout fix remains pending.

- Verified preview.6 layout on Windows: configuration buttons, mod details and status line were visible over Slotbound; Windows/Linux CI and cross-platform archive comparison passed.
- Added a read-only runtime session handoff with dependency order, profile configuration, full package-content fingerprints, game baseline evidence, and change detection. Added 22 synthetic tests (265 cumulative) and bumped the developer preview to 0.1.0-preview.7. Runtime remains denied until a game-side adapter and offline isolation are verified.

- Windows verification of preview.7 exposed intermittent false positives comparing path and open-handle metadata; a successful handoff separately confirmed the audited game build and dependency order, but repeated tests and handoff were unreliable. Preview.8 uses read-only handle-to-handle checks before/after hashing and reopening, retaining hardlink and identity checks. Added three regressions (268 Python tests cumulative); Windows verification pending.

- Verified preview.8 twice on native Windows (268 tests, three skips, no failures), with identical session plan hashes. Windows/Linux CI and reproducible archive comparison passed.
- Documented the project owner's report of developer permission to proceed with documentation. Added the opt-in native ABI diagnostic for the exact audited Lua DLL, in an independent process, using public C API bindings and one trusted SBSE SDK lifecycle test. Added 14 Python tests (282 cumulative), plus LuaJIT source validation in CI. Bumped preview to 0.1.0-preview.9; the actual DLL diagnostic requires native Windows verification. Live game entry point and offline session isolation remain unresolved.

- Native Windows diagnostic verified on the audited build: Lua 5.1 / LuaJIT 2.1.1700008891 (20199), x64 Windows, original SDK lifecycle and stack cleanup passed. 282 Python tests (three skips) passed on the user's PC. Ubuntu CI passed including the original diagnostic Lua source. Hosted Windows CI identified an unresolved temporary directory alias in the wrong-architecture fixture; normalized that fixture and bumped the source-only preview to 0.1.0-preview.10. No ABI worker behavior changed.
- Documented a bounded, opt-in live callback observation with WinDbg using a public Lua API and one-shot hardware execution breakpoint, without modifying game files or gameplay values. Actual observation pending.

- Verified the live Lua resume observation and recorded the non-ZIP game package result separately in verification documents. Added native persistent package/profile mode with real local request, removal, recovery, backup verification, compatibility scan and refresh actions, separate from the synthetic demo. Added eight Python and three Lua regression tests, explicit mode mismatch and stale-view guards, and bumped the source-only developer preview to 0.1.0-preview.11. Game-side integration remains unresolved.

- Added persistent native ZIP drag-and-drop with bounded staging, archive/manifest validation, explicit install/update review, SHA-256 confirmation, cancellation, stale-review checks and retained transactional updates. Added 10 Python tests (300 cumulative), three Lua UI tests and a DroppedFile-to-Python round trip. Bumped the source-only developer preview to 0.1.0-preview.12. Actual graphical drag/drop on Windows remains pending; the Slotbound runtime stays disabled.

- Recorded user screenshots for preview.12 on Windows: native startup and baseline scan, installed Example Core 1.1.0 with requested profile state, retained removal and successful restore. Same-version restoration correctly refused an overwrite. A manual earlier-version rollback was not shown; automated rollback tests passed.
- Added optional declarative manifest settings (toggles, integer stepped sliders and dropdown choices), a persistent native Configure page, per-profile overrides and declared defaults, validation, individual/all reset and stale-hit guards. Existing undeclared JSON values are retained. Invalid declared overrides block selected package plans/handoffs until resolved. Added 17 Python tests (317 cumulative), five Lua menu tests (46 cumulative) and a configuration round trip. Updated original mock example notices and bumped source-only developer preview to 0.1.0-preview.13. Real graphical configuration and game-side integration remain outstanding.

- Recorded the user's preview.13 graphical settings/reset verification on Windows. Replaced the unsupported choice indicator glyph with ASCII.
- Added persistent native Profiles and Diagnostics tabs, generated empty/copy profiles, confirmed inactive-profile deletion, observed build fingerprints, explicit-source save backup with a fail-closed Windows process check, and verified export to unique directories without live restore. Added seven Python and four Lua menu tests (324 Python and 50 Lua cumulative), extended the cross-language round trip, and bumped the source-only preview to 0.1.0-preview.14. Native Windows graphical verification pending; game-side runtime remains disabled.

- Preview.14 Windows screenshots confirmed profile creation/switching, save-backup page rendering, exact Steam baseline and five fingerprints, and the ASCII settings indicator. New snapshot/export and inactive deletion were not confirmed by those screenshots.
- Added cooperative adapter contract v1, explicit lifecycle, built-in trusted diagnostic plugin, synthetic host frame/menu events, and independent LÖVE lifecycle receipt. Receipt validation fails closed on faults, mismatches and incomplete manual tests. Added eight Python and eleven Lua tests (332 Python, 61 Lua cumulative). Bumped to 0.1.0-preview.15; live Slotbound loading and offline isolation remain unverified.

- Preview.15 independent adapter verified on Windows; 332 Python tests (three skips) and the operator receipt recorded in docs/verification/preview-0.1.0-preview.15.md.
- Added bounded read-only Process Monitor startup CSV analyzer, candidate classification, external path redaction, before/after baseline comparison, 12 Python regression tests (344 cumulative), and capture instructions for the actual unmodified game. Bumped to 0.1.0-preview.16. Actual trace evidence is pending; no game loader or runtime permission is inferred.

- Consolidated installation, update impact, engine and live process observations into a single privacy-reduced diagnostic report; new/unreviewed builds remain blocked, even if fingerprints match a prior build. Added a reusable PowerShell test/diagnostic wrapper and an explicitly consented Windows startup capture using signed Microsoft Process Monitor, bounded CSV filtering and temporary workspace cleanup. Added 38 new tests (382 cumulative) including Windows PowerShell syntax and mocked command contracts and bumped the source-only developer preview to 0.1.0-preview.17. Actual Windows capture remains unverified; no game-side loader or offline isolation is asserted.

- Recorded the user's native preview.17 verification: 382 Python tests (three skips), all five audited fingerprints matched, PE/LuaJIT evidence observed; elevated automated startup capture returned a generic refusal, so no startup or loader evidence was recorded. Preview.18 replaces the missing-name-sensitive PowerShell query, adds stage-specific privacy-reduced failure reporting and a signature-checked local Microsoft ZIP fallback, and tests the real PowerShell process inventory on Windows CI. Added 12 tests (394 cumulative); real startup capture remains unverified.
