# Réinstalle tout ce qui a été supprimé de Dalila. Double-cliquer sur INSTALLER_TOUT.bat.
# Peut être relancé sans risque : ce qui est déjà installé est gardé.
param(
    [string]$Venv = '',            # autre emplacement pour l'environnement (tests)
    [switch]$SansVenv,
    [switch]$SansOllama,
    [switch]$SansModeles
)
$ErrorActionPreference = 'Stop'
$ici = $PSScriptRoot
$projet = Split-Path $ici -Parent
if (-not $Venv) { $Venv = Join-Path $projet '.venv' }
$python = Join-Path $Venv 'Scripts\python.exe'
$env:PYTHONUTF8 = '1'
$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'

function Titre($t) { Write-Host "`n=== $t ===" -ForegroundColor Cyan }
function Verifier($quoi) { if ($LASTEXITCODE -ne 0) { throw "Echec : $quoi (code $LASTEXITCODE)" } }
function Test-Py311 { $l = (& py -0 2>$null) -join ' '; return $l -match '3\.11' }
function Actualiser-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}

try {
    Titre 'Espace disque'
    $besoin = 0
    if (-not $SansVenv) { $besoin += 9 }
    if (-not $SansOllama) { $besoin += 8 }
    if (-not $SansModeles) { $besoin += 4 }
    $libre = [math]::Round((Get-PSDrive ($projet.Substring(0, 1))).Free / 1GB, 1)
    Write-Host "Libre : $libre Go. Conseille : $besoin Go."
    if ($libre -lt $besoin) { throw "Pas assez de place : liberez au moins $besoin Go, puis relancez." }

    if (-not $SansVenv) {
        Titre '1/4 Python 3.11'
        if (-not (Get-Command py -ErrorAction SilentlyContinue) -or -not (Test-Py311)) {
            winget install --id Python.Python.3.11 -e --accept-source-agreements --accept-package-agreements
            Verifier 'installation de Python 3.11'
            Actualiser-Path
        }
        & py -3.11 --version
        Verifier 'Python 3.11 introuvable (https://www.python.org/downloads/release/python-3119/)'

        Titre '2/4 Environnement du projet (.venv) et PyTorch CUDA 12.8'
        if (-not (Test-Path $python)) { & py -3.11 -m venv $Venv; Verifier 'creation de .venv' }
        & $python -m pip install torch==2.11.0+cu128 torchvision==0.26.0+cu128 --index-url https://download.pytorch.org/whl/cu128
        Verifier 'PyTorch CUDA'
        # --no-deps : la liste est complete, et aucun paquet ne peut remplacer PyTorch CUDA par la version CPU
        & $python -m pip install --no-deps -r (Join-Path $ici 'requirements-exact.txt')
        Verifier 'bibliotheques Python'
        & $python -m pip install --no-deps -e $projet
        Verifier 'projet Dalila'
        $ocr = Join-Path $Venv 'Lib\site-packages\rapidocr\models'
        New-Item -ItemType Directory -Force $ocr | Out-Null
        Copy-Item (Join-Path $ici 'modeles-rapidocr\*.onnx') $ocr -Force
        & $python -m pip check
        Verifier 'coherence des bibliotheques'
        Push-Location (Join-Path $projet 'backend')   # le code de l'application (module app) est dans backend
        try { & $python -c "import torch, fastapi, transformers, docling, rapidocr, qdrant_client, FlagEmbedding, app.main; print('PyTorch', torch.__version__, '| carte graphique :', torch.cuda.is_available())" }
        finally { Pop-Location }
        Verifier 'import des bibliotheques'

        # Service de voix : son environnement separe n'a pas ete supprime ; recree seulement s'il manque
        $langue = Join-Path $projet 'Dalila_Language'
        $pyLangue = Join-Path $langue '.venv\Scripts\python.exe'
        if ((Test-Path (Join-Path $langue 'requirements.txt')) -and -not (Test-Path $pyLangue)) {
            Titre 'Environnement du service de voix'
            & py -3.11 -m venv (Join-Path $langue '.venv'); Verifier 'creation de .venv (voix)'
            Push-Location $langue
            try { & $pyLangue -m pip install -r requirements.txt -r requirements-neural-tts.txt; Verifier 'bibliotheques de la voix' }
            finally { Pop-Location }
        }
    }

    if (-not $SansModeles) {
        Titre '3/4 Modeles Hugging Face (3,8 Go)'
        if (-not (Test-Path $python)) { throw "Il faut d'abord l'environnement .venv" }
        & $python (Join-Path $ici 'telecharger_modeles.py')
        Verifier 'modeles Hugging Face (relancez : les telechargements reprennent)'
    }

    if (-not $SansOllama) {
        Titre '4/4 Ollama et le modele qwen3.5:4b'
        $ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
        if (-not (Test-Path $ollama)) {
            winget install --id Ollama.Ollama -e --accept-source-agreements --accept-package-agreements
            Verifier 'installation d''Ollama (https://ollama.com/download/windows)'
        }
        $pret = $false
        for ($i = 0; $i -lt 30 -and -not $pret; $i++) {
            try { Invoke-RestMethod 'http://127.0.0.1:11434/api/version' -TimeoutSec 2 | Out-Null; $pret = $true }
            catch {
                if ($i -eq 5) { Start-Process $ollama -ArgumentList 'serve' -WindowStyle Hidden }
                Start-Sleep 2
            }
        }
        if (-not $pret) { throw 'Ollama ne demarre pas : ouvrez-le depuis le menu Demarrer, puis relancez.' }
        $ErrorActionPreference = 'Continue'   # ollama ecrit sa progression sur la sortie d'erreur
        & $ollama pull qwen3.5:4b
        $ErrorActionPreference = 'Stop'
        Verifier 'modele qwen3.5:4b'
        & $ollama list
    }

    Write-Host "`nTOUT EST INSTALLE." -ForegroundColor Green
    exit 0
}
catch {
    Write-Host "`nARRET : $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'Corrigez puis relancez INSTALLER_TOUT.bat : ce qui est deja fait est garde.'
    exit 1
}
