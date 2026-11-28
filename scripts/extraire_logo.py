"""Copie le logo officiel de l'AFI (image du PDF « LOGO AFI.pdf ») pour la page admin.

Usage (racine du projet) : .venv\\Scripts\\python.exe -m scripts.extraire_logo
Résultat : frontend/public/afi/logo-afi.jpg, hors Git (document fourni par l'AFI, comme les autres).
L'image est copiée octet pour octet : la charte interdit de redessiner, recolorer ou déformer le logo. La page
n'en montre que la zone utile (marges blanches du PDF laissées de côté), à l'échelle, sans la modifier.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import pypdf

RACINE = Path(__file__).resolve().parents[1]
SOURCE = RACINE / "Chatbot Dalila" / "Dalila use case 1" / "LOGO AFI.pdf"
CIBLE = RACINE / "frontend" / "public" / "afi" / "logo-afi.jpg"


def extraire(source: Path = SOURCE, cible: Path = CIBLE) -> tuple[int, int, str]:
    page = pypdf.PdfReader(source).pages[0]
    images = [o.get_object() for o in page["/Resources"]["/XObject"].values()]
    jpeg = [o for o in images if o.get("/Subtype") == "/Image" and o.get("/Filter") == "/DCTDecode"]
    if len(jpeg) != 1:
        raise ValueError(f"une image JPEG attendue dans {source.name}, {len(jpeg)} trouvée(s)")
    donnees = jpeg[0]._data                     # flux JPEG tel quel (aucun décodage, aucune retouche)
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_bytes(donnees)
    return int(jpeg[0]["/Width"]), int(jpeg[0]["/Height"]), hashlib.sha256(donnees).hexdigest()


def main() -> int:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    if not SOURCE.is_file():
        print(f"Introuvable : {SOURCE} (dossier fourni par l'AFI). La page admin affichera « AFI » en texte.",
              file=sys.stderr)
        return 1
    largeur, hauteur, sha = extraire()
    print(f"Logo copié : {CIBLE.relative_to(RACINE)} ({largeur}×{hauteur}, sha256 {sha[:12]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
