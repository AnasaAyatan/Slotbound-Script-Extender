/* SBSE original one-shot Lua C ABI witness. Only a staged Slotbound trial.
 * No game symbols, offsets, package reads, gameplay API, hooks on Steam,
 * dynamic script input, or live-process injection. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>
#include <stdio.h>

typedef struct lua_State lua_State;
typedef int (*lua_CFunction)(lua_State *);
__declspec(dllimport) int lua_resume(lua_State *, int);
__declspec(dllimport) int lua_gettop(lua_State *);
__declspec(dllimport) void lua_settop(lua_State *, int);
__declspec(dllimport) int lua_status(lua_State *);
__declspec(dllimport) int lua_type(lua_State *, int);
__declspec(dllimport) int lua_cpcall(lua_State *, lua_CFunction, void *);
__declspec(dllimport) int luaL_loadbuffer(lua_State *, const char *, size_t, const char *);
__declspec(dllimport) int lua_pcall(lua_State *, int, int, int);
__declspec(dllimport) double lua_tonumber(lua_State *, int);
__declspec(dllimport) void *lua_touserdata(lua_State *, int);
extern IMAGE_DOS_HEADER __ImageBase;

static volatile LONG observed = 0;
static volatile LONG attempted = 0;
static const char witness[] = "local n = 19; return n * 7 + 4";

typedef struct {
    int passed;
} Witness;

static int witness_callback(lua_State *L) {
    Witness *result = (Witness *)lua_touserdata(L, 1);
    if (result && luaL_loadbuffer(L, witness, sizeof(witness)-1,
                                 "=SBSE_fixed_witness") == 0 &&
        lua_pcall(L, 0, 1, 0) == 0) {
        result->passed = (lua_type(L, -1) == 3 && lua_tonumber(L, -1) == 137.0);
    }
    return 0;
}

/* Require same directory for executable and bridge and the disposable trial
 * marker. Never activate in a production install or an unrelated host. */
static int trial_directory(wchar_t *directory, const wchar_t **role) {
    wchar_t executable[MAX_PATH], module[MAX_PATH], marker[MAX_PATH];
    DWORD n = GetModuleFileNameW(NULL, executable, MAX_PATH);
    DWORD m = GetModuleFileNameW((HMODULE)&__ImageBase, module, MAX_PATH);
    if (!n || n >= MAX_PATH || !m || m >= MAX_PATH) return 0;
    wchar_t *exe_name = wcsrchr(executable, L'\\');
    wchar_t *dll_name = wcsrchr(module, L'\\');
    if (!exe_name || !dll_name || _wcsicmp(dll_name+1, L"lua51.dll") != 0) return 0;
    if (_wcsicmp(exe_name+1, L"Slotbound.exe") == 0) *role = L"game";
    else if (_wcsicmp(exe_name+1, L"SBSE-LuaProbe.exe") == 0) *role = L"selftest";
    else return 0;
    *exe_name = *dll_name = L'\0';
    if (_wcsicmp(executable, module) != 0) return 0;
    const wchar_t *base = wcsrchr(module, L'\\');
    if (!base || wcsncmp(base+1, L"SBSE-NativeTrial-", 17) != 0) return 0;
    if (swprintf_s(marker, MAX_PATH, L"%ls\\sbse-native-trial.marker", module) < 0) return 0;
    DWORD attrs = GetFileAttributesW(marker);
    if (attrs == INVALID_FILE_ATTRIBUTES ||
        attrs & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT)) return 0;
    return wcscpy_s(directory, MAX_PATH, module) == 0;
}

static void write_once(const wchar_t *file, const char *json, int length) {
    DWORD written;
    if (length <= 0) return;
    HANDLE handle = CreateFileW(file, GENERIC_WRITE, FILE_SHARE_READ, NULL,
                                CREATE_NEW, FILE_ATTRIBUTE_NORMAL, NULL);
    if (handle == INVALID_HANDLE_VALUE) return;
    WriteFile(handle, json, (DWORD)length, &written, NULL);
    CloseHandle(handle);
}

/* One diagnostic per process, before any protected call. No stack contents,
 * memory addresses, game strings or script names go into the report. */
static void write_first_resume(const wchar_t *dir, const wchar_t *role, const char *gate) {
    wchar_t file[MAX_PATH];
    char json[256];
    if (swprintf_s(file, MAX_PATH, L"%ls\\SBSE-resume-%ls.json", dir, role) < 0) return;
    int length = sprintf_s(json, sizeof(json),
        "{\"schema_version\":1,\"role\":\"%ls\",\"pid\":%lu,"
        "\"first_resume\":\"%s\",\"runtime_allowed\":false}\n",
        role, (unsigned long)GetCurrentProcessId(), gate);
    write_once(file, json, length);
}

static void write_receipt(const wchar_t *dir, const wchar_t *role, int passed,
                          int before, int after, int protected_status) {
    wchar_t file[MAX_PATH];
    char json[512];
    if (swprintf_s(file, MAX_PATH, L"%ls\\SBSE-lua-%ls.json", dir, role) < 0) return;
    int length = sprintf_s(json, sizeof(json),
        "{\"schema_version\":1,\"role\":\"%ls\",\"pid\":%lu,"
        "\"status\":\"%s\",\"fixed_chunk_result_expected\":137,"
        "\"protected_status\":%d,\"stack_before\":%d,\"stack_after\":%d,"
        "\"runtime_allowed\":false,\"gameplay_modified\":false}\n",
        role, (unsigned long)GetCurrentProcessId(),
        passed ? "lua_chunk_passed" : "lua_chunk_failed",
        protected_status, before, after);
    write_once(file, json, length);
}

/* Only before the first resume of a fresh coroutine whose initial stack
 * contains exactly the entry function and its arguments. Never call on a
 * suspended coroutine. Protected execution restores stack depth and calls
 * the original resume with the original arguments and return value. */
int sbse_resume(lua_State *L, int nargs) {
    if (InterlockedCompareExchange(&attempted, 0, 0) == 0) {
        const char *skip = NULL;
        if (!L || nargs < 0 || nargs >= 1024) skip = "invalid_arguments";
        else if (lua_status(L) != 0) skip = "not_fresh";
        else if (lua_gettop(L) != nargs + 1) skip = "stack_shape";
        else if (lua_type(L, 1) != 6) skip = "entry_not_function";

        wchar_t directory[MAX_PATH];
        const wchar_t *role = NULL;
        int first = InterlockedCompareExchange(&observed, 1, 0) == 0;
        int staged = (first || !skip) && trial_directory(directory, &role);
        if (first && staged) write_first_resume(directory, role, skip ? skip : "eligible");
        /* A skipped first call does not consume the single eligible attempt. */
        if (!skip && staged && InterlockedCompareExchange(&attempted, 1, 0) == 0) {
            int before = lua_gettop(L);
            Witness result = {0};
            int status = lua_cpcall(L, witness_callback, &result);
            int after = lua_gettop(L);
            /* On a protected error the API can push an error object. */
            if (after != before) lua_settop(L, before);
            write_receipt(directory, role, status == 0 && result.passed && before == after,
                          before, after, status);
        }
    }
    return lua_resume(L, nargs);
}
