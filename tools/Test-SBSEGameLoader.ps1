# Windows PowerShell 5.1. No admin, downloads, game launch or save access.
[CmdletBinding(DefaultParameterSetName='Steam')]
param(
    [Parameter(ParameterSetName='Steam')]
    [string] $Manifest,
    [Parameter(ParameterSetName='Fixture', Mandatory=$true)]
    [switch] $SelfTest,
    [string] $PythonExe
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$runner = Join-Path $PSScriptRoot 'test_loader.py'
if (-not (Test-Path -LiteralPath $runner -PathType Leaf)) {
    throw 'Extract the entire SBSE ZIP before running this test.'
}
$arguments = @('-I','-B',$runner)
if ($SelfTest) {
    $arguments += '--self-test'
} elseif ($Manifest) {
    $arguments += @('--manifest',(Get-Item -LiteralPath $Manifest).FullName)
}
if ($PythonExe) {
    $python = (Get-Item -LiteralPath $PythonExe).FullName
    $output = & $python @arguments
} else {
    $output = & py -3.13 @arguments
}
$code = $LASTEXITCODE
$raw = $output -join [Environment]::NewLine
Write-Output $raw
if ($code -ne 0) { exit $code }
$result = $raw | ConvertFrom-Json
$mode = if ($SelfTest) { 'fixture_lua51' } else { 'installed_lua_independent' }
if ($result.status -ne 'independent_loader_passed' -or $result.mode -ne $mode -or
    $result.in_game_execution_verified -ne $false -or $result.game_launched -ne $false -or
    $result.game_process_attached -ne $false -or $result.runtime_allowed -ne $false) {
    throw 'The test did not establish independent execution.'
}
if (-not $SelfTest) {
    Write-Host 'Independent Lua test passed. Steam startup integration remains unavailable.' -ForegroundColor Yellow
}
