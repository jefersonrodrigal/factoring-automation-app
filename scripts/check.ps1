# Executa todas as verificações de qualidade do projeto.
# Uso: .\scripts\check.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$steps = @(
    @{ Name = "Ruff (lint)";    Cmd = { uv run ruff check . } },
    @{ Name = "Ruff (format)";  Cmd = { uv run ruff format --check . } },
    @{ Name = "Mypy";           Cmd = { uv run mypy } },
    @{ Name = "Pytest";         Cmd = { uv run pytest --cov } }
)

foreach ($step in $steps) {
    Write-Host "==> $($step.Name)" -ForegroundColor Cyan
    & $step.Cmd
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Falhou: $($step.Name)" -ForegroundColor Red
        exit $LASTEXITCODE
    }
}
Write-Host "Todas as verificações passaram." -ForegroundColor Green
