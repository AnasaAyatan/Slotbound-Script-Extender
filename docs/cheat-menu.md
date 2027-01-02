# SBSE Cheats — optional offline preview

SBSE separates the game-side Lua extender, package/profile management and
the optional built-in cheat package. Install **Add Cheat menu** from the
manager's Play dashboard (In-game Lua in earlier previews), or request sbse.cheats from Mods. Configure
its declared settings in Mod settings. Launch the selected reviewed profile.
Open F10 and press **Tab** (or click the tab switch) to change between Mods
and Cheats. Use Up/Down to select and Enter to apply.

Normal retail observation shows the controls but blocks every write.
There are two distinct opt-in ways to use the bounded cheat commands:

- **Direct Steam / local saves:** close the game, add/request SBSE Cheats,
  then choose **Play → Enable offline cheats** (previously Steam auto-load → Enable local cheats). Approve the profile
  and actual normal save directory. SBSE creates and verifies a backup of
  recognized save_fallback files. Put Steam into Offline Mode, disconnect
  network access and launch directly through Steam. In F10 / Cheats, select
  Mode and press Enter twice to acknowledge offline local play and potential
  normal-save changes. No prior isolated observation is required. Mode starts
  off each launch and resets after a run ends. The approved normal save
  directory must match LÖVE's live save directory before any cheat write.
  Earned-item effects remain blocked. Use only local/unranked games.
  SBSE cannot verify Steam's online status and does not prevent saves, Steam
  Cloud, achievement or leaderboard changes. A recognized-file backup is
  not a complete operating-system or cloud snapshot.
- **Managed isolated effects:** the original path requires a prior successful
  isolated observation receipt, the same verified installation and stock
  save location, disposable LÖVE identity, and offline/disconnected
  confirmation. In F10 select Mode and enable effects; item effects are also
  available through their bounded host. The isolation guard does not isolate
  arbitrary OS or Steam API writes.

| Control | Configurable range | Required state |
| --- | --- | --- |
| Add coins | 10–100 per click | Active idle spin phase |
| Add free spins | 1–5 per click | Active idle spin phase; both remaining spins and free credits increase |
| Add essence | 1–10 per click | Active idle spin phase and recognized integer field |
| Add core redraws | 1–5 per click | Active idle spin phase and recognized integer field |
| Heal living allies | No amount; restore recognized max HP | Confirmed battle with valid roster |
| Maintain coins | Floor 100–5,000 | Active idle spin phase |
| Maintain free spins | Floor 1–20 | Active idle spin phase; floor both remaining spins and free credits |

**Why FREE is not enough (Preview 7):** the ordinary spin allowance
(`spinsLeft`) is separate from the free-price balance (`freeSpinCredits`).
The [independent AutoBound Watch spin eligibility reference](https://github.com/acentrist/AutoBound/blob/ded9a1495cb140f1c8575defb2c330ccff92ffcd/lua/adapters/Watch/40_spins.lua#L13-L27)
corroborates this distinction, as does the retail Spins Left tooltip. Add
free spins and the reel voucher increase both counters; maintenance floors
each independently. Both counters must be recognized bounded integers; if
either is unavailable or permission is lost, neither is changed. No spin
index, paid-spin counter or wave progression is reset. Core redraws remain
a separate resource.

Maintenance means retaining at least the chosen minimum, not infinite
currency or immunity. Both toggles are off by default. They check at most
four times per second of observed game updates, never while reels or payouts
are active, never during pause or fallback observation, and never lower a
higher resource balance. The toggles reset after a run ends, after Mode is
disabled, on callback-integrity failure, or on package/session shutdown.
No stock save file is directly edited by SBSE; in local-save mode the game
itself may autosave altered gameplay values.

The package declares bounded controls through the native host API. It does
not itself access game tables or invoke commands automatically. The host
checks the explicit effects switch, approved local save directory or disposable
identity, callback integrity,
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
Retail has confirmed native direct Steam startup, cheat-menu rendering,
pre-battle spin observation, coin increases and FREE pricing. The paired
spin-count correction, remaining resource mappings and maintenance semantics
require further retail confirmation.
Synthetic regression fixtures cover the real staged package in all three modes, permission refusal, rate-limited maintenance,
reel-phase restrictions, mode reset and callback replacement.
