/* Launch-only independent check of the generated trial bridge, against the
 * actual locally installed Lua DLL. Uses no game state or files. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <wchar.h>
typedef struct lua_State lua_State;
typedef lua_State *(*newstate_fn)(void);
typedef lua_State *(*newthread_fn)(lua_State *);
typedef int (*loadbuffer_fn)(lua_State *, const char *, size_t, const char *);
typedef int (*resume_fn)(lua_State *, int);
typedef double (*number_fn)(lua_State *, int);
typedef void (*close_fn)(lua_State *);
int wmain(void) {
    wchar_t path[MAX_PATH];
    DWORD length = GetModuleFileNameW(NULL, path, MAX_PATH);
    if (!length || length >= MAX_PATH) return 2;
    wchar_t *slash = wcsrchr(path, L'\\');
    if (!slash) return 2;
    if (wcscpy_s(slash+1, MAX_PATH-(size_t)(slash+1-path), L"lua51.dll")) return 2;
    HMODULE dll = LoadLibraryExW(path, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR |
                                               LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!dll) return 3;
    newstate_fn newstate = (newstate_fn)GetProcAddress(dll, "luaL_newstate");
    newthread_fn newthread = (newthread_fn)GetProcAddress(dll, "lua_newthread");
    loadbuffer_fn load = (loadbuffer_fn)GetProcAddress(dll, "luaL_loadbuffer");
    resume_fn resume = (resume_fn)GetProcAddress(dll, "lua_resume");
    number_fn number = (number_fn)GetProcAddress(dll, "lua_tonumber");
    close_fn close = (close_fn)GetProcAddress(dll, "lua_close");
    if (!newstate || !newthread || !load || !resume || !number || !close) return 4;
    lua_State *state = newstate();
    if (!state) return 5;
    lua_State *thread = newthread(state);
    const char source[] = "return 73";
    int ok = thread && load(thread, source, sizeof(source)-1, "=SBSE_host") == 0 &&
             resume(thread, 0) == 0 && number(thread, -1) == 73.0;
    close(state);
    FreeLibrary(dll);
    if (!ok) return 6;
    puts("Original forwarded coroutine returned 73.");
    return 0;
}
