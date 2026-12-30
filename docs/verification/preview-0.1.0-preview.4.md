# SBSE 0.1.0-preview.4 verification

Date: 2026-12-21

Implementation: 6a3a578363cff71b9cdd78e867cf38557154a715

The user's Windows transcript reports 210 tests, 209 passing and one skipped (symlink creation is not permitted). The live read-only inventory reports live_baseline_match and baseline_match for Steam build 27477013; all five cataloged on-disk fingerprints matched before and after observation. The actual process image and all four expected library paths matched the Steam installation. Observed version resources: LÖVE 11.5 r2, SDL2 2.28.5.0, Steam API 08.02.21.95; lua51.dll has no version string. No runtime adapter, session isolation or loaded-image byte verification was established. The report explicitly denies runtime and states that the tool did not launch or modify the process.

GitHub Actions 50795555351 succeeded, including Windows and Linux Python/Lua tests and the cross-platform reproducibility comparison. No actual game files were distributed.

The engine and process identification milestone is complete; repeating identical inventory checks will not establish a supported Lua entrypoint or a safe isolated modded session. The remaining integration work is to establish a viable loading contract and independently validate it on the actual build, before registering gameplay capabilities. A non-injected companion window over the running game is a separate possible interim UI route, not proof of in-process scripting or a replacement for the eventual extender.
