# Run from an ordinary PowerShell window for static diagnostics, or
# Administrator PowerShell for opt-in Process Monitor startup capture.
[CmdletBinding()]
param(
    [switch]$CaptureStartup,
    [switch]$Live,
    [ValidateRange(10,60)]
    [int]$CaptureSeconds = 20,
    [string]$Manifest,
    [string]$ProcmonArchive,
    [switch]$SkipTests
)

$ErrorActionPreference = 'Stop'
if ($CaptureStartup -and $Live) {
    throw 'CaptureStartup already includes a live inventory.'
}
if ($ProcmonArchive -and -not $CaptureStartup) {
    throw 'ProcmonArchive requires CaptureStartup.'
}
if ($ProcmonArchive) {
    $ProcmonArchive = (Resolve-Path -LiteralPath $ProcmonArchive -ErrorAction Stop).ProviderPath
}
$root = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $root
try {
    Write-Host "=== SBSE VERSION ===" -ForegroundColor Cyan
    Get-Content -LiteralPath 'packaging/preview-version.txt'
    if (-not $SkipTests) {
        Write-Host "=== AUTOMATED TESTS ===" -ForegroundColor Cyan
        & py -3.13 -m unittest discover -s tests -q
        if ($LASTEXITCODE -ne 0) { throw 'Automated tests failed.' }
    }
    $arguments = @('-3.13', '-m', 'src.compatibility.diagnostics')
    if ($Manifest) { $arguments += @('--manifest', $Manifest) }
    if ($CaptureStartup) { $arguments += @('--capture-startup', '--capture-seconds', "$CaptureSeconds") }
    if ($ProcmonArchive) { $arguments += @('--procmon-archive', $ProcmonArchive) }
    if ($Live) { $arguments += '--live' }
    Write-Host "=== SBSE DIAGNOSTIC REPORT ===" -ForegroundColor Cyan
    & py @arguments
    $result = $LASTEXITCODE
    if ($result -ne 0) {
        Write-Warning "Diagnostic needs review (exit code $result). Send the JSON summary, not raw logs."
    }
}
finally {
    Pop-Location
}
if ($result -ne 0) { exit $result }
