# Windows PowerShell 5.1 or PowerShell 7. Reviewed retail profile launcher.
[CmdletBinding()]
param(
    [string] $Manifest,
    [string] $PythonExe,
    [string] $LovelyZip,
    [switch] $Launch,
    [switch] $ObserveGameplay,
    [switch] $Managed,
    [string] $StageDirectory,
    [switch] $ReviewProfile,
    [switch] $Profile,
    [string] $StateDir,
    [string] $ApprovalSha256,
    [switch] $Isolated,
    [switch] $ConfirmOffline,
    [string] $SaveDir,
    [switch] $EnableEffects,
    [string] $IsolationProof
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$expectedZip = '7f481f984ab8ee633c90ce18220c88a2da8f93ca86b6c3e3ff70a725c05807ab'
$expectedDll = '6f707d32ff022f155584340bfb19cd93205cb47234e8bec80ccfc747222dfea2'
$url = 'https://github.com/ethangreen-dev/lovely-injector/releases/download/v0.10.0/lovely-x86_64-pc-windows-msvc.zip'
if (Get-Process -Name Slotbound -ErrorAction SilentlyContinue) { throw 'Close Slotbound before the test.' }
if ($StageDirectory) {
    if (!$Launch -or $ReviewProfile -or !$Managed) { throw 'A supplied stage is for a managed launch only.' }
    $stageItem = Get-Item -LiteralPath $StageDirectory -ErrorAction Stop
    if (!$stageItem.PSIsContainer -or ($stageItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        @(Get-ChildItem -LiteralPath $stageItem.FullName -Force).Count -ne 0) {
        throw 'Choose an empty, non-linked managed stage directory.'
    }
    $stage = $stageItem.FullName
} else {
    $stage = Join-Path $env:TEMP ('SBSE-Retail-' + [guid]::NewGuid().ToString('N'))
    [void](New-Item -ItemType Directory -Path $stage)
}
$runner = Join-Path $PSScriptRoot 'prepare_retail.py'
$argsList = @('-I','-B',$runner)
if ($ReviewProfile) { $argsList += '--review-profile' } else { $argsList += @('--stage',$stage) }
if ($StateDir) { $argsList += @('--state-dir',$StateDir) }
if ($Profile) { $argsList += '--profile' }
if ($ApprovalSha256) { $argsList += @('--expect',$ApprovalSha256) }
if ($Isolated) {
    if (!$ConfirmOffline -or !$SaveDir -or !$LovelyZip) {
        throw 'Isolation requires Steam offline/disconnected, -ConfirmOffline, -SaveDir and a cached -LovelyZip.'
    }
    $argsList += @('--isolate','--confirm-offline','--save-dir',$SaveDir)
}
if ($EnableEffects) {
    if (!$Isolated -or !$IsolationProof) { throw 'Effects require isolated mode and an approved prior isolation receipt.' }
    $argsList += @('--enable-effects','--isolation-proof',$IsolationProof)
}
if ($Manifest) { $argsList += @('--manifest',$Manifest) }
if ($PythonExe) { $raw = & $PythonExe @argsList } else { $raw = & py -3.13 @argsList }
$code = $LASTEXITCODE
$raw | Write-Host
if ($code -ne 0) { throw 'Installation preflight refused. See output above.' }
$plan = ($raw -join "`n") | ConvertFrom-Json
if ($ReviewProfile) { Remove-Item -LiteralPath $stage; return }
if ($plan.build_id -ne '27477013' -or $plan.status -ne 'prepared' -or $plan.effects_allowed -ne [bool]$EnableEffects -or $plan.isolation_requested -ne [bool]$Isolated) {
    throw 'Invalid prepared trial.'
}
if (!$Launch) {
    Write-Host "Prepared only: $stage. Re-run with -Launch for a real in-game test."
    return
}
# No automatic gameplay actions. The title-only test does not intentionally
# change save files; normal game startup/shutdown can still write its own data.
if ($Isolated) {
    Write-Warning 'Disposable LOVE save identity; no stock saves copied. Steam offline/disconnected is YOUR confirmation. Direct OS/Steam API writes are not isolated.'
    if ($EnableEffects) { Write-Warning 'Experimental effects; initially OFF. Enable in native F10 menu only in this disposable run.' }
} elseif ($ObserveGameplay) {
    Write-Warning 'Gameplay observation uses the normal Steam profile. Back up your saves and use only a disposable unranked run. SBSE effects are blocked.'
} else {
    Write-Warning 'Title-screen trial only: do not start or overwrite a saved run. This uses the normal Steam profile, not an isolated save.'
}
$steam = Get-Process -Name steam -ErrorAction SilentlyContinue | Select-Object -First 1
if (!$steam -or !$steam.Path) { throw 'Start Steam first.' }
$steamExe = $steam.Path
if (!$LovelyZip) {
    $LovelyZip = Join-Path $stage 'lovely.zip'
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $LovelyZip -TimeoutSec 120
}
if ((Get-FileHash -LiteralPath $LovelyZip -Algorithm SHA256).Hash -ne $expectedZip) {
    throw 'Lovely release archive SHA-256 mismatch.'
}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$candidate = Join-Path $stage 'winmm.dll'
$archive = [IO.Compression.ZipFile]::OpenRead((Resolve-Path -LiteralPath $LovelyZip).Path)
try {
    $entry = $archive.GetEntry('winmm.dll')
    if (!$entry) { throw 'Lovely archive does not contain winmm.dll.' }
    [IO.Compression.ZipFileExtensions]::ExtractToFile($entry,$candidate,$false)
} finally { $archive.Dispose() }
if ((Get-FileHash -LiteralPath $candidate -Algorithm SHA256).Hash -ne $expectedDll) {
    throw 'Lovely DLL SHA-256 mismatch.'
}
$loader = Join-Path $plan.game 'winmm.dll'
$mutexKey = ([BitConverter]::ToString(
    [Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($plan.game.ToUpperInvariant()))
)).Replace('-','')
$mutex = [Threading.Mutex]::new($false,("Local\SBSE-Retail-$mutexKey"))
$locked = $false
$installed = $false
$cleanup = "unknown"
$loaderCreated = $null
$loaderModified = $null
$launchFailure = $null
try {
    try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
    if (!$locked) { throw 'Another SBSE retail trial is active.' }
    if (Get-Process -Name Slotbound -ErrorAction SilentlyContinue) { throw 'Slotbound opened during preflight.' }
    if ((Test-Path -LiteralPath $loader) -or (Test-Path -LiteralPath (Join-Path $plan.game 'version.dll'))) {
        throw 'Another loader is installed. No files were replaced.'
    }
    # Recheck all five executable/data fingerprints immediately before publishing.
    $checkArgs = @('-I','-B',(Join-Path $PSScriptRoot '..\src\compatibility\check.py'),'--manifest',$plan.manifest)
    if ($PythonExe) { $base = & $PythonExe @checkArgs } else { $base = & py -3.13 @checkArgs }
    if ($LASTEXITCODE -ne 0) { throw 'Game changed during preflight.' }
    $base = ($base -join "`n") | ConvertFrom-Json
    if ($base.status -ne 'baseline_match' -or $base.build_id -ne $plan.build_id -or $base.game_directory -ne $plan.game) {
        throw 'Game changed during preflight.'
    }
    if ($Isolated) {
        $auditArgs = @('-I','-B',(Join-Path $PSScriptRoot 'retail_receipt.py'),'--stage',$stage,'--check-backup')
        if ($PythonExe) { & $PythonExe @auditArgs } else { & py -3.13 @auditArgs }
        if ($LASTEXITCODE -ne 0) { throw 'Stock saves changed after backup; refused.' }
    }
    [IO.File]::Copy($candidate,$loader,$false)
    $installed = $true
    $loaderCreated = [IO.File]::GetCreationTimeUtc($loader)
    $loaderModified = [IO.File]::GetLastWriteTimeUtc($loader)
    # Persist ownership before starting Steam. If the launcher is interrupted
    # after this point, the recovery helper may remove only this exact DLL.
    $ownerPath = Join-Path $stage 'loader-owned.json'
    $owner = [ordered]@{
        token = [string]$plan.token
        sha256 = $expectedDll
        created_ticks = [string]$loaderCreated.Ticks
        modified_ticks = [string]$loaderModified.Ticks
    } | ConvertTo-Json -Compress
    $ownerStream = [IO.File]::Open($ownerPath,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try {
        $ownerBytes = [Text.Encoding]::UTF8.GetBytes($owner)
        $ownerStream.Write($ownerBytes,0,$ownerBytes.Length)
        $ownerStream.Flush($true)
    } finally { $ownerStream.Dispose() }
    if ($Managed) {
        Write-Host 'Starting Slotbound through Steam. Press F10 for native mods. Quit the game normally to finalize the session.'
    } else {
        Write-Host 'Starting Slotbound via Steam. At the title screen press F10, then Esc. Close Slotbound normally.'
    }
    if ($ObserveGameplay -and !$Managed) { Write-Host 'Play a disposable match: complete at least three spins and start a wave; inspect F10 again before quitting.' }
    Write-Host "Evidence directory: $stage"
    Start-Process -FilePath $steamExe -ArgumentList @('-applaunch','4459590','--disable-console','--mod-dir',('"' + $plan.mods + '"'))
    $deadline = (Get-Date).AddSeconds(90)
    do {
        Start-Sleep -Milliseconds 500
        $game = Get-Process -Name Slotbound -ErrorAction SilentlyContinue | Select-Object -First 1
    } until ($game -or (Get-Date) -ge $deadline)
    if (!$game) { throw 'Slotbound process did not appear. Check Steam and the Lovely logs.' }
    $expectedExe = Join-Path $plan.game 'Slotbound.exe'
    if ($game.Path -ne $expectedExe) { throw 'Unexpected Slotbound process path.' }
    while (Get-Process -Id $game.Id -ErrorAction SilentlyContinue) {
        Start-Sleep -Milliseconds 750
    }
} catch {
    $launchFailure = $_.Exception.Message
    Write-Warning ("Retail launch ended: " + $launchFailure)
} finally {
    try {
        if ($installed) {
            $cleanup = "not_removed"
            if (Get-Process -Name Slotbound -ErrorAction SilentlyContinue) {
                Write-Warning "Close Slotbound and remove ONLY this trial DLL after verifying its SHA-256: $loader ; expected $expectedDll"
            } elseif ((Test-Path -LiteralPath $loader -PathType Leaf) -and
                -not ((Get-Item -LiteralPath $loader -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -and
                (Get-FileHash -LiteralPath $loader -Algorithm SHA256).Hash -eq $expectedDll -and
                [IO.File]::GetCreationTimeUtc($loader) -eq $loaderCreated -and
                [IO.File]::GetLastWriteTimeUtc($loader) -eq $loaderModified) {
                Remove-Item -LiteralPath $loader
                $cleanup = "removed"
                # The marker is retained as a historical record; recovery
                # additionally refuses a stage with a removed receipt.
                Write-Host 'Temporary Lovely loader removed.'
            } else { Write-Warning 'Loader missing or changed; no file removed.' }
        }
    } finally {
        if ($locked) { $mutex.ReleaseMutex() }
        $mutex.Dispose()
    }
}
# Use the standard-library receipt reader rather than serializing Get-Content
# results, which can include giant PowerShell provider object graphs in 5.1.
$receiptArgs = @('-I','-B',(Join-Path $PSScriptRoot 'retail_receipt.py'),
    '--stage',$stage,'--cleanup',$cleanup,'--finalize')
if ($ObserveGameplay) { $receiptArgs += '--gameplay' }
if ($Managed) { $receiptArgs += '--managed' }
if ($PythonExe) { & $PythonExe @receiptArgs } else { & py -3.13 @receiptArgs }
$receiptCode = $LASTEXITCODE
if ($launchFailure) { exit 2 }
exit $receiptCode
