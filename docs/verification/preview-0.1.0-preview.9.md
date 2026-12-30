# SBSE 0.1.0-preview.9 verification

Date: 2026-12-21

Implementation: 811694df865151f36b25caa36013460d40ffa76a

The user's native Windows PowerShell run successfully pulled preview.9 and ran
282 Python tests (279 passed, three skips, no errors or failures). An opt-in
independent process loaded the audited Lua DLL from Steam build 27477013
(SHA-256 94fb3e3d4b1f6acce0110e46aadf1ecab1fa17c4ed1ab34caef3c5c2121c208e).
It reported Lua 5.1, LuaJIT 2.1.1700008891, version number 20199, x64 Windows,
original SBSE SDK lifecycle passed and balanced Lua stack. Original SDK source
hash in that Windows checkout was
f5171504aee6bc2dddfc5401c45d9e07ad53267c75c30c5657b46edcc642ec6c.
The status was abi_verified_independent, runtime_allowed false, game_launched
false, game_process_attached false. This proves the installed Lua DLL can
execute the original SDK on its own state, not that the game has loaded SBSE.

GitHub Actions 50908747836
passed Ubuntu tests including the LuaJIT diagnostic source, but hosted Windows
CI failed one wrong-architecture test fixture because a temporary directory
alias was not normalized. Preview.10 resolves the fixture directory; the
working ABI diagnostic is unchanged. Full Windows CI comparison is pending.
No user logs, proprietary files or game assets are included.
