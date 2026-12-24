"""Remet les modèles Hugging Face de Dalila dans le cache, aux versions exactes utilisées avant le nettoyage.

Usage : python telecharger_modeles.py [filtre]   (ex. « piper » ne prend que les voix Piper)
"""
import sys
from pathlib import Path

from huggingface_hub import snapshot_download
from huggingface_hub.constants import HF_HUB_CACHE

VOIX = ["ar/ar_JO/kareem/medium/*", "fr/fr_FR/siwis/medium/*", "en/en_US/lessac/medium/*",
        "de/de_DE/thorsten/medium/*", "tr/tr_TR/dfki/medium/*"]
# (dépôt, version exacte, nom de branche ou d'étiquette attendu par les bibliothèques, fichiers utiles)
MODELES = [
    ("BAAI/bge-m3", "5617a9f61b028005a4858fdac845db406aefb181", "main",
     ["*.json", "pytorch_model.bin", "sentencepiece.bpe.model", "colbert_linear.pt", "sparse_linear.pt"]),
    ("Systran/faster-whisper-base", "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66", "main",
     ["config.json", "model.bin", "tokenizer.json", "vocabulary.*"]),
    ("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120", "main",
     ["config.json", "model.bin", "tokenizer.json", "vocabulary.*"]),
    ("TheBiggyBang/whisper-small-tunisian-derja-ct2", "4ea515fe3223e66f4a771b0c7059995e74eb5bfb", "main",
     ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]),
    ("docling-project/docling-layout-heron", "8f39ad3c0b4c58e9c2d2c84a38465abf757272d8", "main", None),
    ("docling-project/docling-models", "fc0f2d45e2218ea24bce5045f58a389aed16dc23", "v2.3.0", None),
    ("rhasspy/piper-voices", "5b44ec7bab7c5822cfec48fbd5aa99db71a823d6", None,
     [v + ".onnx" for v in VOIX] + [v + ".onnx.json" for v in VOIX]),
]

filtre = sys.argv[1].lower() if len(sys.argv) > 1 else ""
erreurs = 0
for depot, version, nom, fichiers in MODELES:
    if filtre not in depot.lower():
        continue
    print(f"--> {depot}", flush=True)
    try:
        dossier = Path(snapshot_download(depot, revision=version, allow_patterns=fichiers, token=False))
        if nom:  # permet aux bibliothèques de retrouver le modèle par « main » ou « v2.3.0 », même hors ligne
            ref = Path(HF_HUB_CACHE) / f"models--{depot.replace('/', '--')}" / "refs" / nom
            ref.parent.mkdir(parents=True, exist_ok=True)
            ref.write_text(version, encoding="utf-8")
        taille = sum(f.stat().st_size for f in dossier.rglob("*") if f.is_file()) / 2**20
        print(f"    OK, {taille:.0f} Mo", flush=True)
    except Exception as e:  # on continue avec les autres modèles, puis on signale l'échec
        erreurs += 1
        print(f"    ECHEC : {e}", flush=True)
sys.exit(1 if erreurs else 0)
