# Gameplay scripting contract (revision 2)

The source branch adds a bounded, additive contract to the existing 0.1.0 Lua
package API. The normal retail session is read-only with respect to game
state. Trusted mod scripts execute inside the game; this is not a sandbox.
Older cooperating hosts keep their original two string effects and may not
provide a roster. Check capabilities rather than assuming a host layout.

## Read gameplay data

Within a package's `on_load(api)` and event callbacks:

| API | Result |
| --- | --- |
| `api.get_capabilities()` | `contract`, `resources`, `resource_changes`, `allied_roster`, `run_stats`, `items`, `effects`, `effect_session`, `effects_enabled`. |
| `api.get_resources()` | Copied finite numeric fields: `coins`, `rolls` (remaining ordinary spins), `credits` (free-price balance), `hearts`, `rerolls`, `essence`, `cost`. Missing fields are unavailable, not zero. |
| `api.get_run_stats()` | `active`, `waves`, `spins`, `used`, `seconds` for the current or most recently completed run. |
| `api.get_allies()` | Optional snapshot: `total`, `living`, `wounded`, `hp`, `max_hp`, and `units` (up to 64). Each row has `position`, `hp`, `max_hp`, `living`, `wounded`. |

All results are copies. A unit position is not a persistent identity.
The roster is unavailable unless the host recognizes the full dense roster
and the run is active. HP totals concern living units. The timer is approximate
active game-update time, with individual frame contributions capped at one
second. Game fields and roster layout are candidate mappings; only the
pre-battle spin counter has been directly confirmed on retail so far.

## Subscribe to changes

Existing events include `run.started`, `run.ended`, `wave.started`,
`spin.started`, `spin.finished`, `host.frame`, `host.menu_changed`, and
`inventory.changed`. The additive events are:

| Event | Payload |
| --- | --- |
| `resources.changed` | `changes`: array of `name`, `previous`, `value`, `available`, `delta`. Delta is omitted unless both values are finite and the difference is finite. |
| `allies.changed` | `available`, optional copied `roster`. Emitted for roster availability and positional HP changes. |
| `item.used` | `owner`, `key`, `effect`, optional `amount`, remaining `quantity`. Emitted after an accepted effect and inventory debit. |

Changes are sampled, not a record of every intermediate game transaction.
A run start establishes its baseline; run end includes final `stats`.
Use panel and inventory events rather than polling from an independent loop.

## Register configurable items

```lua
return {
    on_load = function(api)
        local caps = api.get_capabilities and api.get_capabilities()
        if not caps or not caps.effects or not caps.effects.grant_coins then
            api.panel("Supplies", "Requires the retail descriptor API")
            return
        end
        api.register_item("pouch", "Supply pouch", 2,
                          {kind="grant_coins", amount=50})
        api.subscribe("spin.finished", function()
            api.give_item("pouch")
        end)
    end
}
```

The retail host advertises these descriptor kinds:

| Kind | Amount | Required host state |
| --- | --- | --- |
| `grant_coins` | Integer 1–100 | Active idle spin phase, recognized integer coin field; total at most 1,000,000. |
| `free_spins` | Integer 1–5 | Active idle spin phase, recognized integer remaining-spin and free-credit fields; each total at most 999. Both increase by the same amount or neither changes. |
| `heal_allies` | Omit | Active battle with known wave and valid roster; living wounded units only. |

The legacy strings `"free_spins"` (five free spins and five free credits) and `"heal_allies"` remain
supported. Item registrations are mod-owned, bounded to 64 items per session,
with a maximum quantity of 1–99 per item. Items are earned only in an active
run, are not autosaved to stock data by SBSE, and reset at run end.
Use an item deliberately through the native F10 menu. A rejection does not
consume it. There is no general game-table setter in this contract.

Observation sessions may earn and display inventory while all effects are
blocked. Effect-enabled launches require an isolated identity and a prior
successful effect-blocked isolation receipt, unchanged recognized stock saves,
and explicit offline confirmation. The player must enable the mode in F10;
guard or callback integrity loss blocks writes again. These are local
precautions, not guarantees about Steam APIs or arbitrary trusted Lua.

## Example and verification

Install **Quartermaster** through the source manager's In-game Lua dashboard.
Its settings control the pouch's coin amount and token's free-spin amount.
It awards a pouch every three observed completed spins and a token every five.
The mod works as an inventory/display example even in observation mode.

Synthetic regression fixtures exercise installed packages, copied snapshots,
resource and roster events, run statistics, reward bounds, observation-mode
refusal, isolated-mode candidate writes and exactly-once inventory spending.
Synthetic results do not establish the real game's interpretation of coins,
credits, HP or isolated identity. The published preview remains unchanged.

## Optional cheat controls

The retail adapter now advertises `caps.cheats` separately from item effects.
The direct local-cheat mode uses a distinct runtime gate with approved normal
save-directory checks. `caps.cheats_enabled` reports whether cheat commands
are armed; `caps.effects_enabled` remains the inventory item-effect permission.
Normal auto-load is observation-only; isolated item effects still require
the original receipt and identity checks.
The built-in `sbse.cheats` package registers controls during load with
`api.register_cheat(key, label, kind, amount)`. Only the native menu can invoke
a registered control; item awards are unaffected. The `cheat.used` event
reports `kind`, optional `amount`, and `automatic` (whether a maintenance
write occurred from the frame loop rather than the menu). A separate
`run_stats.cheats` counter tracks accepted changes. See [cheat menu](cheat-menu.md).
