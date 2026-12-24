# Réinstaller Dalila

Nettoyage du 24 décembre 2026 : le `.venv`, Ollama et les modèles Hugging Face ont été supprimés du PC pour libérer de la place. Ce dossier permet de tout remettre.

## 1. Tout réinstaller en un clic

Sous Windows, double-cliquez sur `reinstallation\INSTALLER_TOUT.bat`.

Chemin complet sur le PC de Safouen : `C:\Users\USER\Desktop\Hackathon\reinstallation\INSTALLER_TOUT.bat`

- Prévoyez une connexion Internet et au moins 21 Go libres. Au débit mesuré le 24/12/2026 (environ 2 Mo/s), comptez environ 1 h 30 à 2 h.
- Si Windows demande une autorisation pour installer Python ou Ollama, acceptez-la.
- La fin est annoncée par « TOUT EST INSTALLE ». En cas d'arrêt, corrigez la cause affichée et relancez : ce qui est déjà fait est gardé.
- Gardez le dossier `reinstallation` en entier : le script a besoin des fichiers qui l'accompagnent.

## 2. Ce que le script installe

| Élément | Version | Taille |
|---|---|---|
| Python (seulement s'il manque) | 3.11 | — |
| PyTorch CUDA et torchvision | 2.11.0+cu128 et 0.26.0+cu128 | `.venv` complet : 5,3 Go |
| Bibliothèques Python du projet | 156, dans `requirements-exact.txt` | comprises dans `.venv` |
| Modèles OCR (RapidOCR) | 2 fichiers, copiés depuis `modeles-rapidocr` | 13 Mo |
| Modèles Hugging Face | 7 dépôts (section 4) | 3,8 Go |
| Ollama | dernière version (0.40.19 avant) | 3,3 Go |
| Modèle Ollama | `qwen3.5:4b` | 3,1 Go |

Il n'y a pas de CUDA Toolkit à installer : les bibliothèques CUDA 12.8 arrivent avec PyTorch. Il faut seulement garder le pilote NVIDIA.

## 3. Installation à la main, si le script ne marche pas

Dans PowerShell, à la racine du projet :

```powershell
# Python 3.11
winget install --id Python.Python.3.11 -e

# Environnement .venv et PyTorch CUDA
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install torch==2.11.0+cu128 torchvision==0.26.0+cu128 --index-url https://download.pytorch.org/whl/cu128

# Autres bibliothèques, puis le projet
# Garder --no-deps : sinon, pip peut remplacer PyTorch CUDA par la version sans carte graphique
.\.venv\Scripts\python.exe -m pip install --no-deps -r reinstallation\requirements-exact.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .

# Modèles OCR
Copy-Item reinstallation\modeles-rapidocr\*.onnx .venv\Lib\site-packages\rapidocr\models

# Modèles Hugging Face
.\.venv\Scripts\python.exe reinstallation\telecharger_modeles.py

# Ollama, puis rouvrir PowerShell avant de télécharger le modèle
winget install --id Ollama.Ollama -e
ollama pull qwen3.5:4b

# Vérifier PyTorch : la réponse doit être True
.\.venv\Scripts\python.exe -c "import torch; print(torch.cuda.is_available())"
```

## 4. Modèles Hugging Face

| Modèle | Rôle dans Dalila | Taille |
|---|---|---|
| [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) | Recherche dans les documents | 2,2 Go |
| [Systran/faster-whisper-small](https://huggingface.co/Systran/faster-whisper-small) | Reconnaissance vocale | 464 Mo |
| [Systran/faster-whisper-base](https://huggingface.co/Systran/faster-whisper-base) | Reconnaissance vocale rapide | 142 Mo |
| [TheBiggyBang/whisper-small-tunisian-derja-ct2](https://huggingface.co/TheBiggyBang/whisper-small-tunisian-derja-ct2) | Reconnaissance du tunisien | 239 Mo |
| [docling-project/docling-models](https://huggingface.co/docling-project/docling-models) | Tableaux des PDF | 342 Mo |
| [docling-project/docling-layout-heron](https://huggingface.co/docling-project/docling-layout-heron) | Mise en page des PDF | 164 Mo |
| [rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices) | Voix arabe, français, anglais, allemand, turc | 302 Mo |

OmniVoice (voix tunisienne expérimentale) n'est pas dans la liste : seul son fichier README avait été téléchargé. Pour l'installer, suivez `Dalila_Language\README.md`.

## 5. Autres liens officiels

- [Python 3.11.9](https://www.python.org/downloads/release/python-3119/)
- [PyTorch CUDA 12.8](https://download.pytorch.org/whl/cu128)
- [Ollama](https://ollama.com/download/windows) et [qwen3.5](https://ollama.com/library/qwen3.5)

## 6. Ce qui n'a pas été supprimé

- Le code, le fichier `.env`, les documents et le dossier `stockage`.
- Les bases PostgreSQL et Qdrant, dans Docker Desktop. Ne supprimez pas leurs volumes : ce script ne les recrée pas.
- L'environnement du service de voix, `Dalila_Language\.venv`. Le script le recrée s'il manque.
- Node.js et les pages web (dossier `frontend`).

## 7. Relancer Dalila après la réinstallation

```powershell
docker compose up -d
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000
```

Puis ouvrez <http://127.0.0.1:8000/sante>. Les autres étapes sont dans le [README du projet](../README.md).
