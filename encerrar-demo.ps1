$ErrorActionPreference = 'Stop'
$pasta = Join-Path $PSScriptRoot '.demo'
if (Test-Path $pasta) {
    Set-Content -LiteralPath (Join-Path $pasta 'parar') -Value 'parar'
    Write-Host 'Encerramento solicitado. Confira o terminal da demonstracao.'
}
