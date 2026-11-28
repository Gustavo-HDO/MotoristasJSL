# Gera dist\ControleVencimentos.exe (arquivo único, sem precisar de Python na estação).
# Uso:  .\build.ps1        (ou dê dois cliques em build.bat)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$Nome = "ControleVencimentos"
$Venv = Join-Path $PSScriptRoot ".venv-build"
$Py = Join-Path $Venv "Scripts\python.exe"

function Etapa($texto) { Write-Host "`n==> $texto" -ForegroundColor Cyan }

Etapa "Preparando ambiente de build (.venv-build)"
if (-not (Test-Path $Py)) {
    python -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw "Não foi possível criar o ambiente virtual. O Python está instalado?" }
}
& $Py -m pip install --quiet --upgrade pip
& $Py -m pip install --quiet -r requirements.txt pyinstaller pillow
if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar dependências." }

Etapa "Rodando os testes"
& $Py -m unittest discover -s tests
if ($LASTEXITCODE -ne 0) { throw "Os testes falharam; o .exe não foi gerado." }

Etapa "Gerando ícone"
& $Py tools\gerar_icone.py
if ($LASTEXITCODE -ne 0) { throw "Falha ao gerar o ícone." }

Etapa "Empacotando com PyInstaller"
& $Py -m PyInstaller main.py `
    --name $Nome `
    --onefile `
    --windowed `
    --noconfirm `
    --clean `
    --icon assets\app.ico `
    --add-data "assets\app.ico;assets" `
    --add-data "assets\logo_jsl.png;assets" `
    --exclude-module PIL `
    --exclude-module numpy `
    --exclude-module pandas
if ($LASTEXITCODE -ne 0) { throw "Falha no PyInstaller." }

$Exe = Join-Path $PSScriptRoot "dist\$Nome.exe"
$Tamanho = "{0:N1} MB" -f ((Get-Item $Exe).Length / 1MB)
Write-Host "`nPronto: $Exe ($Tamanho)" -ForegroundColor Green
Write-Host "Copie esse arquivo para as estações de trabalho; não precisa instalar nada."
