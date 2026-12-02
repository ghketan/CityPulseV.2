<#
.SYNOPSIS
    Deploy CityPulse to a Hugging Face Docker Space using the `hf` CLI.
.EXAMPLE
    .\deploy\deploy_hf.ps1 -RepoId "your-hf-username/citypulse"
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$RepoId
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")

Write-Host "Checking Hugging Face authentication..." -ForegroundColor Cyan
hf auth whoami
if ($LASTEXITCODE -ne 0) {
    throw "Not logged into Hugging Face. Run 'hf auth login' first."
}

Write-Host "Ensuring Docker Space '$RepoId' exists..." -ForegroundColor Cyan
hf repos create $RepoId --type space --sdk docker --flavor cpu-basic --exist-ok

Write-Host "Uploading CityPulse deployment files (Dockerfile, backend, frontend, artifacts)..." -ForegroundColor Cyan
Push-Location $RepoRoot
try {
    hf upload $RepoId . . `
        --repo-type space `
        --include "README.md" `
        --include "Dockerfile" `
        --include ".dockerignore" `
        --include "requirements-prod.txt" `
        --include "run.py" `
        --include "backend/**" `
        --include "frontend/**" `
        --include "artifacts/**" `
        --exclude "**/__pycache__/**" `
        --exclude "**/*.pyc" `
        --exclude "artifacts/*.log"
}
finally {
    Pop-Location
}

$SpaceSlug = ($RepoId -replace "/", "-" -replace "_", "-").ToLower()
Write-Host ""
Write-Host "Upload complete! Hugging Face is now building your Docker Space." -ForegroundColor Green
Write-Host "Space page : https://huggingface.co/spaces/$RepoId"
Write-Host "Direct URL : https://$SpaceSlug.hf.space"
