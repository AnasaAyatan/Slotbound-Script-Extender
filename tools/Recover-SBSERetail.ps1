# Remove a provably owned temporary loader after an interrupted launch.
# Never starts/stops a process or removes a different loader.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string] $StageDirectory,
    [string] $PythonExe,
    [switch] $RemoveOwnedLoader
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$expectedDll = '6f707d32ff022f155584340bfb19cd93205cb47234e8bec80ccfc747222dfea2'
function Assert-Ordinary([string]$path, [bool]$directory=$false) {
    $item = Get-Item -LiteralPath $path -Force
    if ($item.PSIsContainer -ne $directory -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Linked or unexpected recovery path.'
    }
    $parent = if ($directory) { $item.Parent } else { $item.Directory }
    while ($parent) {
        if ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Linked recovery ancestor.' }
        $parent = $parent.Parent
    }
    return $item
}
function Read-LocalJson([string]$path) {
    $item = Assert-Ordinary $path
    if ($item.Length -gt 1048576) { throw 'Recovery metadata too large.' }
    return (Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json)
}
$stage = (Assert-Ordinary $StageDirectory $true).FullName
$plan = Read-LocalJson (Join-Path $stage 'prepared.json')
$owner = Read-LocalJson (Join-Path $stage 'loader-owned.json')
if ($plan.status -ne 'prepared' -or $plan.build_id -ne '27477013' -or
    $plan.token -notmatch '^[a-f0-9]{32}$' -or $owner.token -cne $plan.token -or
    $owner.sha256 -cne $expectedDll -or $owner.created_ticks -notmatch '^[0-9]{1,19}$' -or
    $owner.modified_ticks -notmatch '^[0-9]{1,19}$') { throw 'Invalid ownership record.' }
$receiptPath = Join-Path $stage 'receipt.json'
if (Test-Path -LiteralPath $receiptPath) {
    $receipt = Read-LocalJson $receiptPath
    if ($receipt.loader_cleanup -eq 'removed') { throw 'This session already removed its loader.' }
}
$recoveredPath = Join-Path $stage 'loader-recovered.json'
if (Test-Path -LiteralPath $recoveredPath) { throw 'This ownership record was already recovered.' }
$game = (Assert-Ordinary $plan.game $true).FullName
if ($stage.StartsWith($game + '\',[StringComparison]::OrdinalIgnoreCase) -or $stage -eq $game) {
    throw 'Recovery stage cannot be inside the game installation.'
}
$manifest = (Assert-Ordinary $plan.manifest).FullName
$loader = Join-Path $game 'winmm.dll'
$mutexKey = ([BitConverter]::ToString(
    [Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($game.ToUpperInvariant()))
)).Replace('-','')
$mutex = [Threading.Mutex]::new($false,("Local\SBSE-Retail-$mutexKey"))
$locked = $false
try {
    try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
    if (!$locked) { throw 'Another SBSE retail launch is active.' }
    if (Get-Process -Name Slotbound -ErrorAction SilentlyContinue) { throw 'Close Slotbound first.' }
    $checkArgs = @('-I','-B',(Join-Path $PSScriptRoot '..\src\compatibility\check.py'),'--manifest',$manifest)
    if ($PythonExe) { $raw = & $PythonExe @checkArgs } else { $raw = & py -3.13 @checkArgs }
    if ($LASTEXITCODE -ne 0) { throw 'Installation preflight refused.' }
    $base = ($raw -join "`n") | ConvertFrom-Json
    if ($base.status -ne 'baseline_match' -or $base.build_id -ne $plan.build_id -or $base.game_directory -ne $game) {
        throw 'Installation does not match the recorded build.'
    }
    $item = Assert-Ordinary $loader
    if ([string]$item.CreationTimeUtc.Ticks -ne [string]$owner.created_ticks -or
        [string]$item.LastWriteTimeUtc.Ticks -ne [string]$owner.modified_ticks -or
        (Get-FileHash -LiteralPath $loader -Algorithm SHA256).Hash -ne $expectedDll) {
        throw 'Loader differs from the ownership record; nothing removed.'
    }
    if (Get-Process -Name Slotbound -ErrorAction SilentlyContinue) { throw 'Slotbound opened during recovery.' }
    if ($RemoveOwnedLoader) {
        # Consume the ownership marker first. A failure is deliberately not
        # retried automatically: the user must review the remaining file.
        $marker = [ordered]@{ token = $plan.token; status = 'removal_requested'; utc = [DateTime]::UtcNow.ToString('o') } | ConvertTo-Json -Compress
        $stream = [IO.File]::Open($recoveredPath,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
        try {
            $bytes = [Text.Encoding]::UTF8.GetBytes($marker)
            $stream.Write($bytes,0,$bytes.Length)
            $stream.Flush($true)
        } finally { $stream.Dispose() }
        Remove-Item -LiteralPath $loader
        [ordered]@{ status='owned_loader_removed'; path=$loader } | ConvertTo-Json -Compress
    } else {
        [ordered]@{ status='owned_loader_detected'; path=$loader } | ConvertTo-Json -Compress
    }
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
