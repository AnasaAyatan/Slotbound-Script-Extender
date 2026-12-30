# Live Lua callback observation

The native ABI diagnostic verified the actual shipped Lua library on Windows.
The remaining technical question is whether a public Lua VM resume function
is invoked on the verified game's frame thread. Upstream LÖVE has a coroutine
resume path, but this may differ in Slotbound's customized executable.
Do not guess game addresses or assume that the generic LÖVE loop is unchanged.

## Scope and precautions

This is an optional, one-shot observation of a public exported function in a
local game process, with developer permission as reported by the project owner.
It uses Microsoft WinDbg, not a loader, patcher, memory scanner or injector.
Debugging pauses the game temporarily and may affect timing or crash the
process; use only the idle main menu, no open run and no unsaved state.
Use Steam Offline Mode and disconnect from the network after installing the
debugger. This reduces exposure during diagnosis, but does not prove modded
runs cannot later synchronize. No gameplay alteration is made. If any debugger
restriction, anti-cheat, unusual integrity warning or inability to attach
appears, stop and do not try to bypass it.

## Steps

1. While online and the game is closed, install the official debugger if needed:
   `winget install --id Microsoft.WinDbg -e`.
2. Start Steam in Offline Mode, disconnect the network, and launch the game
   normally to the main menu only. In the repository, run
   `py -3.13 -m src.compatibility.live`. Proceed only for a verified
   live baseline match corresponding to build 27477013.
3. Start WinDbg. File > Start debugging > Attach to process (F6).
   Choose exactly the verified Slotbound.exe process, normal local attach,
   not any Steam process or non-invasive attach (which cannot resume
   execution after setting a breakpoint). Do not elevate or attempt to
   bypass protection if attach is denied.
4. In the WinDbg command pane, examine public symbols:

   ```text
   lm m lua51
   x lua51!lua_resume
   ```

   If lua_resume is absent or the module identity is unexpected, detach and
   report the output. Otherwise set exactly one one-shot hardware execution
   breakpoint:

   ```text
   ba e1 /1 lua51!lua_resume
   g
   ```

   A hit pauses the target. Record only the debugger's hit message and the
   following output:

   ```text
   k 8
   ~.
   bl
   ```

   No memory dumps, register modifications, code disassembly, executable
   patching, private game symbols, or save inspection. If it does not hit in
   roughly 10 seconds, use WinDbg's Break or Ctrl+Break, then clear and detach.
5. In the paused command pane, remove breakpoints and leave the target running:

   ```text
   bc *
   .detach
   ```

   Close Slotbound normally before reconnecting. Report the public stack and
   thread summary only, redacting personal paths. Do not close an attached
   debugger without detaching.

A hit would demonstrate that a public C API is in actual use in the game and
provide candidate thread/callback evidence. It is not proof of a safe point
for loading scripts, nor proof of offline isolation. If no hit is observed,
do not switch to undocumented offsets; review the evidence before continuing.

References: [WinDbg installation](https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/),
[normal local attach](https://learn.microsoft.com/en-us/windows-hardware/drivers/debugger/windbg-user-mode-preview),
[hardware breakpoint](https://learn.microsoft.com/en-us/windows-hardware/drivers/debuggercmds/ba--break-on-access-),
[detach](https://learn.microsoft.com/en-us/windows-hardware/drivers/debuggercmds/-detach--detach-from-process-).
