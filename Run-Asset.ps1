#Requires -Version 7.0
# NW-ScriptId: ps-20261013-bible3d-launch
# NW-Revision: 0
[CmdletBinding()]
param(
    [ValidateSet('Demo','Plan','Build')][string]$Mode = 'Demo',
    [string]$Recipe = 'synthetic-vessel',
    [string]$BlenderPath,
    [string]$PythonPath,
    [string]$OutputPath,
    [ValidateSet('draft','study')][string]$Profile = 'draft',
    [ValidateRange(1,65535)][int]$Port = 4318,
    [switch]$NoRender,
    [switch]$NoReview
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
# This is a thin product launcher, not a repository-maintenance preflight.
# It neither mutates Git nor installs/imports private maintainer tooling.
Set-Location -LiteralPath $PSScriptRoot
if (-not $PythonPath) {
    $PythonPath = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
}
if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) { throw 'Python executable not found.' }
if ($Mode -eq 'Plan') {
    & $PythonPath -m bible3d plan --recipe $Recipe --profile $Profile
    if ($LASTEXITCODE -ne 0) { throw 'Recipe planning failed.' }
    return
}
if (-not $OutputPath) {
    $OutputPath = Join-Path $HOME ('Documents\Bible3D\runs\' + $Mode.ToLowerInvariant() + '-' + [guid]::NewGuid().ToString('N'))
}
$Arguments = @('-m','bible3d', $Mode.ToLowerInvariant(),'--out',$OutputPath)
if ($Mode -eq 'Build') {
    $Arguments += @('--recipe',$Recipe,'--profile',$Profile)
    if ($BlenderPath) { $Arguments += @('--blender',$BlenderPath) }
    if ($NoRender) { $Arguments += '--no-render' }
}
& $PythonPath @Arguments
if ($LASTEXITCODE -ne 0) { throw "Bible3D $Mode failed. Any failure evidence remains at: $OutputPath" }
Write-Host "Run directory: $OutputPath"
if (-not $NoReview) {
    & $PythonPath -m bible3d review --run $OutputPath --port $Port --open
    if ($LASTEXITCODE -ne 0) { throw 'Review server failed. The completed asset run was preserved.' }
}
