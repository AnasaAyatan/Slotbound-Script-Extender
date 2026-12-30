# Runs only checked-in original example mods in an independent Lua interpreter.
# Does not launch Slotbound, access Steam, change game files or touch saves.
[CmdletBinding()]
param(
    [ValidateSet('lua51','luajit21')]
    [string] $Engine = 'luajit21',
    [string] $PythonExe,
    [switch] $RequirePinnedDependency
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $root
try {
    if ($PythonExe) {
        $python = (Get-Item -LiteralPath $PythonExe).FullName
        if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Python executable not found.' }
    } else {
        $python = Join-Path $root '.venv\Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
            & py -3.13 -m venv .venv
            if ($LASTEXITCODE -ne 0) { throw 'Could not create the development environment.' }
        }
    }
    function Test-PinnedLupa {
        # Apostrophes survive legacy Windows PowerShell's native argument
        # handling; embedded double quotation marks do not.
        & $python -c "import importlib.util,sys; sys.exit(0 if importlib.util.find_spec('lupa') and __import__('lupa').__version__ == '2.6' else 1)"
        return ($LASTEXITCODE -eq 0)
    }
    if (-not (Test-PinnedLupa)) {
        if ($RequirePinnedDependency) { throw 'Pinned Lua dependency missing or invalid.' }
        & $python -m pip install --only-binary=:all: -r requirements-dev-lua.txt
        if ($LASTEXITCODE -ne 0 -or -not (Test-PinnedLupa)) { throw 'Lua dependency installation failed.' }
    }
    Write-Host '=== SBSE VERSION ===' -ForegroundColor Cyan
    Get-Content -LiteralPath 'packaging/preview-version.txt'
    Write-Host '=== REVIEW ORIGINAL EXAMPLE PACKAGES ===' -ForegroundColor Cyan
    $output = & $python -m src.runtime.package_runner --examples --engine $Engine
    if ($LASTEXITCODE -ne 0) {
        $output | Write-Host
        throw 'Package review failed.'
    }
    $review = ($output -join [Environment]::NewLine) | ConvertFrom-Json
    $output | Write-Host
    if ($review.status -ne 'review_required' -or $review.runtime_allowed -ne $false -or
        $review.game_loaded -ne $false -or $review.approval_sha256 -notmatch '^[a-f0-9]{64}$' -or
        ($review.load_order -join ',') -ne 'sbse.example-core,sbse.example-hello') {
        throw 'Unexpected original example package review.'
    }
    Write-Host '=== EXECUTE ORIGINAL LUA EXAMPLES ===' -ForegroundColor Cyan
    $result = & $python -m src.runtime.package_runner --examples --engine $Engine --execute --expect $review.approval_sha256
    $exit = $LASTEXITCODE
    $result | Write-Host
    if ($exit -ne 0) { throw 'Independent package execution failed.' }
    $receipt = ($result -join [Environment]::NewLine) | ConvertFrom-Json
    if ($receipt.status -ne 'package_execution_passed' -or
        $receipt.game_loaded -ne $false -or $receipt.runtime_allowed -ne $false) {
        throw 'Unexpected independent lifecycle receipt.'
    }
    Write-Host 'PASS: Original installed Lua entrypoints loaded and shut down; the game was not launched.' -ForegroundColor Green
}
finally {
    Pop-Location
}
