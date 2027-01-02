# SBSE Cheats — optional offline preview

SBSE separates the game-side Lua extender, package/profile management and
the optional built-in cheat package. Install **Add Cheat menu** from the
manager's In-game Lua dashboard, or request sbse.cheats from Mods. Configure
its declared settings in Mod settings. Launch the selected reviewed profile.
Open F10 and press **Tab** (or click the tab switch) to change between Mods
and Cheats. Use Up/Down to select and Enter to apply.

Normal retail observation will show the controls, but every write is blocked.
An effects-enabled launch requires a prior successful isolated observation
receipt with the same verified installation and stock save location, a
disposable LÖVE identity and explicit offline/disconnected confirmation.
Mode is initially off; enable it deliberately in F10. Do not use gameplay
modification in online, ranked or normal-save sessions. The guard cannot
isolate arbitrary OS or Steam API writes.

| Control | Configurable range | Required state |
| --- | --- | --- |
| Add coins | 10–100 per click | Active idle spin phase |
| Add spin credits | 1–5 per click | Active idle spin phase |
| Add essence | 1–10 per click | Active idle spin phase and recognized integer field |
| Add free rerolls | 1–5 per click | Active idle spin phase and recognized integer field |
| Heal living allies | No amount; restore recognized max HP | Confirmed battle with valid roster |
| Maintain coins | Floor 100–5,000 | Active idle spin phase |
| Maintain spin credits | Floor 1–20 | Active idle spin phase |

Maintenance means retaining at least the chosen minimum, not infinite
currency or immunity. Both toggles are off by default. They check at most
four times per second of observed game updates, never while reels or payouts
are active, never during pause or fallback observation, and never lower a
higher resource balance. The toggles reset after a run ends, after Mode is
disabled, on callback-integrity failure, or on package/session shutdown.
No stock save file is directly edited by SBSE.

The package declares bounded controls through the native host API. It does
not itself access game tables or invoke commands automatically. The host
checks the explicit effects switch, disposable identity, callback integrity,
active package and run, allowed state and finite integer field values. A
failed action does not consume inventory. Direct cheat writes are counted
separately in receipts from item effects as `observed_cheat_uses` and emit
`cheat.used` to subscribers. Successful local field writes are not proof of
actual game semantics or absence of unrelated save/achievement activity.

The desktop settings apply only on next reviewed launch. Package
enable/disable remains restricted to title screen. Unrequest sbse.cheats to
remove its controls entirely. Other game mods and their earned items work
without this package.

This release does not implement god mode, damage scaling, wave skipping,
game speed, or forced wins: their real game contracts have not been verified.
The new essence/reroll resource mappings, maintenance semantics, and all
gameplay mutations are candidate implementations only. Retail has confirmed
the native menu and pre-battle spin observation; isolated real-game behavior
still requires validation. Synthetic regression fixtures cover the real
staged package in both modes, permission refusal, rate-limited maintenance,
reel-phase restrictions, mode reset and callback replacement.
