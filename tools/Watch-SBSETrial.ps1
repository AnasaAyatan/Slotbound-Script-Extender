# Read-only Windows observation. The Python launcher keeps the child process
# handle and exit code. This script never starts, stops or interacts with a game.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][int]$ChildId,
    [Parameter(Mandatory=$true)][string]$StagedImage,
    [Parameter(Mandatory=$true)][string]$InstalledImage,
    [ValidateRange(1,90)][int]$Seconds = 90
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$directory = [System.IO.Path]::GetDirectoryName($StagedImage)
$expected = @('lua51.dll', 'sbse_original_lua51.dll', 'love.dll')
$seen = @{}
$other = @{}
$report = [ordered]@{
    samples = 0
    staged_image_seen = $false
    child_image_mismatch = $false
    staged_window_seen = $false
    other_window_seen = $false
    module_inventory_read = $false
    path_read_error = $false
    module_path_mismatch = $false
}
# In handshake mode the launcher waits for readiness before creating the child.
if ($ChildId -eq 0) {
    if ([System.Diagnostics.Process]::GetProcessesByName('Slotbound').Length -gt 0) {
        throw 'Close Slotbound before starting the observer.'
    }
    [Console]::Out.WriteLine('SBSE_READY')
    [Console]::Out.Flush()
    $ChildId = [int][Console]::ReadLine()
}
if ($ChildId -le 0) { throw 'Expected a positive child process ID.' }
$clock = [System.Diagnostics.Stopwatch]::StartNew()
$goneAt = $null
do {
    $present = $false
    foreach ($item in [System.Diagnostics.Process]::GetProcessesByName('Slotbound')) {
        try {
            $isChild = $item.Id -eq $ChildId
            # A separate installed copy can outlive the staged child.
            $present = $true
            try {
                $image = $item.MainModule.FileName
                if (-not $image) { throw 'Image path unavailable' }
            } catch {
                $report.path_read_error = $true
                if (-not $isChild) { $other['unknown'] = $true }
                continue
            }
            $hasWindow = $item.MainWindowHandle -ne [IntPtr]::Zero
            if (-not $isChild) {
                $kind = 'other'
                if ($image -eq $InstalledImage) { $kind = 'installed' }
                if ($image -eq $StagedImage) { $kind = 'staged' }
                $other[$kind] = $true
                if ($hasWindow) { $report.other_window_seen = $true }
                continue
            }
            if ($image -ne $StagedImage) {
                $report.child_image_mismatch = $true
                continue
            }
            $report.staged_image_seen = $true
            if ($hasWindow) { $report.staged_window_seen = $true }
            if ($seen.Count -lt $expected.Count) {
                try {
                    foreach ($module in $item.Modules) {
                        $name = $module.ModuleName.ToLowerInvariant()
                        if ($name -notin $expected) { continue }
                        if ($module.FileName -eq [System.IO.Path]::Combine($directory, $name)) {
                            $seen[$name] = $true
                        } else {
                            $report.module_path_mismatch = $true
                        }
                    }
                    $report.module_inventory_read = $true
                } catch {
                    # A process can disappear while Windows lists modules.
                    # Keep earlier observations and retry if it is still alive.
                }
            }
        } catch {
            $report.path_read_error = $true
        } finally {
            $item.Dispose()
        }
    }
    $report.samples++
    if ($present) {
        $goneAt = $null
    } elseif ($null -eq $goneAt) {
        $goneAt = $clock.ElapsedMilliseconds
    } elseif ($clock.ElapsedMilliseconds - $goneAt -ge 5000) {
        break
    }
    if ($clock.ElapsedMilliseconds -lt 1000) {
        Start-Sleep -Milliseconds 25
    } else {
        Start-Sleep -Milliseconds 200
    }
} while ($clock.Elapsed.TotalSeconds -lt $Seconds)
$report['staged_modules'] = @($seen.Keys | Sort-Object)
$report['other_slotbound_images'] = @($other.Keys | Sort-Object)
ConvertTo-Json -InputObject $report -Depth 4 -Compress
