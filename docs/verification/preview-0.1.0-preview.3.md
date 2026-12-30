# SBSE 0.1.0-preview.3 verification

Date: 2026-12-21

Implementation: 2e84c3ba2b0a3a134cb475f5a63b699c84a342f1

## Automated checks

GitHub Actions run 50789943475 completed successfully. Windows and Ubuntu each passed the Python suite, Lua 5.1 and LuaJIT checks, and repeated source-only preview builds. The separate cross-platform comparison job also passed. No game runtime was enabled.

## Native Windows screenshot evidence

The project owner provided two screenshots of the independent SBSE Cooperative Host Preview, one showing the original host scene (10.9 seconds active time, zero host input count) and one displaying the embedded Mods menu in the same titled preview window. The menu renders the default profile, Example Core as dependency at order 1, Example Hello as requested at order 2, and the runtime-disabled indicator. This establishes graphical startup and display of the embedded menu; screenshot evidence alone does not demonstrate the timer pause/resume, input routing or successful return sequence. Those manual interactions are still to be verified on the actual graphical host. Automated contract tests cover these behaviors at the stub interface level, not in Slotbound.

No screenshots, game files, proprietary assets, real saves or local paths are included in the packaged preview. Actual game integration remains unverified and disabled pending a viable supported or appropriately authorized loading contract.
