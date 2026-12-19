<#
.SYNOPSIS
    KGlass Hardware & Driver - Local Third-Party Driver Backup via pnputil
    Author: K总
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$TargetDir
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

try {
    if (-not (Test-Path -LiteralPath $TargetDir)) {
        New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null
    }
    $output = & pnputil.exe /export-driver * "$TargetDir" 2>&1
    $exitCode = $LASTEXITCODE
    @{
        ok        = ($exitCode -eq 0)
        exitCode  = $exitCode
        targetDir = $TargetDir
        summary   = ($output | Select-Object -Last 6) -join "`n"
    } | ConvertTo-Json -Depth 3 -Compress
} catch {
    @{
        ok        = $false
        targetDir = $TargetDir
        error     = $_.Exception.Message
    } | ConvertTo-Json -Depth 3 -Compress
}
