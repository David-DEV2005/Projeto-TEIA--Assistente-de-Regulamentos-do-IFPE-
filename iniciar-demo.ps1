param(
    [ValidateSet('chat','ensaio','api','worker','local')][string]$Modo = 'chat',
    [string]$Emails
)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $python = '.venv\hibrida\Scripts\python.exe'
    if (-not (Test-Path $python)) { $python = '.venv\Scripts\python.exe' }
    if (-not (Test-Path $python)) { throw 'Crie o ambiente virtual conforme o README.' }
    $opcoes = @()
    if ($Emails) { $opcoes = @('--emails', $Emails) }
    & $python -u -m app.demo $Modo @opcoes
    if ($LASTEXITCODE) { throw 'Falha na inicializacao. Confira a mensagem acima.' }
} finally {
    Pop-Location
}
