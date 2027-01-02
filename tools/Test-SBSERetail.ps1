# Windows PowerShell 5.1 or PowerShell 7. First live, observation-only trial.
[CmdletBinding()]
param(
    [string] $Manifest,
    [string] $PythonExe,
    [string] $LovelyZip,
    [switch] $Launch,
    [switch] $ObserveGameplay
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$expectedZip = '7f481f984ab8ee633c90ce18220c88a2da8f93ca86b6c3e3ff70a725c05807ab'
$expectedDll = '6f707d32ff022f155584340bfb19cd93205cb47234e8bec80ccfc747222dfea2'
$url = 'https://github.com/ethangreen-dev/lovely-injector/releases/download/v0.10.0/lovely-x86_64-pc-windows-msvc.zip'
if (Get-Process -Name Slotbound -ErrorAction SilentlyContinue) { throw 'Close Slotbound before the test.' }
$stage = Join-Path $env:TEMP ('SBSE-Retail-' + [guid]::NewGuid().ToString('N'))
[void](New-Item -ItemType Directory -Path $stage)
$runner = Join-Path $PSScriptRoot 'prepare_retail.py'
$argsList = @('-I','-B',$runner,'--stage',$stage)
if ($Manifest) { $argsList += @('--manifest',$Manifest) }
if ($PythonExe) { $raw = & $PythonExe @argsList } else { $raw = & py -3.13 @argsList }
$code = $LASTEXITCODE
$raw | Write-Host
if ($code -ne 0) { throw 'Installation preflight refused. See output above.' }
$plan = ($raw -join "`n") | ConvertFrom-Json
if ($plan.build_id -ne '27477013' -or $plan.status -ne 'prepared' -or $plan.effects_allowed) {
    throw 'Invalid prepared trial.'
}
if (!$Launch) {
    Write-Host "Prepared only: $stage. Re-run with -Launch for a real in-game test."
    return
}
# No automatic gameplay actions. The title-only test does not intentionally
# change save files; normal game startup/shutdown can still write its own data.
if ($ObserveGameplay) {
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
$loaderCreated = $null
$loaderModified = $null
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
    [IO.File]::Copy($candidate,$loader,$false)
    $installed = $true
    $loaderCreated = [IO.File]::GetCreationTimeUtc($loader)
    $loaderModified = [IO.File]::GetLastWriteTimeUtc($loader)
    Write-Host 'Starting Slotbound via Steam. At the title screen press F10, then Esc. Close Slotbound normally.'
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
} finally {
    try {
        if ($installed) {
            if (Get-Process -Name Slotbound -ErrorAction SilentlyContinue) {
                Write-Warning "Close Slotbound and remove ONLY this trial DLL after verifying its SHA-256: $loader ; expected $expectedDll"
            } elseif ((Test-Path -LiteralPath $loader -PathType Leaf) -and
                (Get-FileHash -LiteralPath $loader -Algorithm SHA256).Hash -eq $expectedDll -and
                [IO.File]::GetCreationTimeUtc($loader) -eq $loaderCreated -and
                [IO.File]::GetLastWriteTimeUtc($loader) -eq $loaderModified) {
                Remove-Item -LiteralPath $loader
                Write-Host 'Temporary Lovely loader removed.'
            } else { Write-Warning 'Loader missing or changed; no file removed.' }
        }
    } finally {
        if ($locked) { $mutex.ReleaseMutex() }
        $mutex.Dispose()
    }
}
$events = @()
if (Test-Path -LiteralPath $plan.evidence -PathType Leaf) {
    $events = @(Get-Content -LiteralPath $plan.evidence | Where-Object { $_ -match ('^' + $plan.token + ' [a-z_]+ [0-9]+$') })
}
$names = @($events | ForEach-Object { ($_ -split ' ')[1] })
$boot = $names -contains 'boot'
$ready = $names -contains 'ready'
$frame = $names -contains 'frame'
$menu = $names -contains 'menu_open' -and $names -contains 'menu_draw' -and $names -contains 'menu_close'
$clean = $names -contains 'shutdown'
$waves = @($events | Where-Object { $_ -match ' wave [0-9]+$' })
$spins = @($events | Where-Object { $_ -match ' spin [0-9]+$' })
$waveCount = if ($waves.Count) { [int](($waves[-1] -split ' ')[2]) } else { 0 }
$spinCount = if ($spins.Count) { [int](($spins[-1] -split ' ')[2]) } else { 0 }
$diagnostic = $null
if (Test-Path -LiteralPath ($plan.evidence + '.error') -PathType Leaf) {
    $diagnostic = Get-Content -LiteralPath ($plan.evidence + '.error') -Raw
}
$success = $boot -and $ready -and $frame -and $menu -and $clean -and ($names -notcontains 'adapter_error')
[ordered]@{
    status = $(if ($success) {'retail_title_trial_passed'} else {'retail_trial_incomplete'})
    build_id = $plan.build_id
    startup_hook = $boot
    starter_activated = $ready
    game_frame_observed = $frame
    f10_render_and_close = $menu
    clean_shutdown = $clean
    effects_allowed = $false
    in_game_execution_verified = ($ready -and $frame)
    gameplay_effects_verified = $false
    observed_wave_starts = $waveCount
    observed_spin_completions = $spinCount
    diagnostic = $diagnostic
    evidence = $events
    directory = $stage
} | ConvertTo-Json -Depth 4
if (!$success) { exit 2 }
