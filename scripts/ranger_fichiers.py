"""Copie les fichiers déjà importés dans le dossier de stockage de l'application et les note en base (migration 0007).

Usage :
    .venv\\Scripts\\python.exe -m scripts.ranger_fichiers               # contrôle : rien n'est écrit
    .venv\\Scripts\\python.exe -m scripts.ranger_fichiers --appliquer   # copie et enregistre

Les fichiers d'origine ne sont ni déplacés ni modifiés. Dossier de destination : STOCKAGE_DIR (.env),
par défaut « stockage/ » à la racine du projet (hors Git, à sauvegarder avec la base).
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "backend"))

from app.config import get_settings  # noqa: E402
from app.sources.stockage import dossier_stockage, ranger  # noqa: E402


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--appliquer", action="store_true")
    a = p.parse_args()
    r = ranger(get_settings().conninfo(admin=True), appliquer=a.appliquer)
    for x in r.avertissements:
        print(f"  avertissement : {x}")
    for x in r.erreurs:
        print(f"  ERREUR : {x}")
    if not r.ok:
        print("\nÉCHEC : corriger les erreurs ci-dessus (les originaux n'ont pas été modifiés).")
        return 1
    non = Counter(c.split("/")[0] for c in r.copies)
    etat = "copiés et notés en base" if a.appliquer else "à copier (contrôle seulement, ajouter --appliquer)"
    print(f"\nOK : {len(r.copies)} fichier(s) {etat} ({r.octets / 1e6:.0f} Mo) : {non['documents']} rattaché(s) à un "
          f"document, {non['non_rattaches']} sans document ; {len(r.inchanges)} déjà rangé(s). "
          f"Dossier : {dossier_stockage()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
