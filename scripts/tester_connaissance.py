"""Pose les questions de connaissance au banc Gemini et vérifie que la réponse contient les valeurs de la base.

    .venv\\Scripts\\python.exe -m scripts.tester_connaissance [--filtre mot] [--pause 2] [--maximum N]

Lit docs/questions_connaissance.json (généré par scripts/generer_questions_connaissance.py).
Comparaison sans accents, sans espaces ni ponctuation, en minuscules ; les chiffres arabes-indiens sont
convertis. Un groupe « a|b » est satisfait si l'une des formes est présente. Un terme « interdit » trouvé
fait échouer la question. Le résultat complet (réponse, appels d'outils) est écrit dans un fichier JSON.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "backend"))

from app.banc.controle import _interpretations, nombres_du_texte  # noqa: E402
from app.banc.gemini import creer_banc  # noqa: E402
from app.config import get_settings  # noqa: E402

_CHIFFRES = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def norme(texte: str) -> str:
    t = unicodedata.normalize("NFKD", (texte or "").translate(_CHIFFRES))
    t = "".join(ch for ch in t if not unicodedata.combining(ch)).lower()
    return re.sub(r"[\W_]+", "", t)


def valeurs_de(reponse: str) -> set[float]:
    """Nombres de la réponse, lus comme le contrôle BNF1 (« 3 122 » = 3122 ; « +216 71 124 260 » ne contient
    pas 60 : cas du 28/11, ZARZOUNA marqué OK à tort)."""
    vals: set[float] = set()
    for n in nombres_du_texte(reponse):
        vals |= _interpretations(n)
    return vals


def groupe_present(groupe: str, reponse_norm: str, valeurs: set[float] = frozenset()) -> bool:
    for alt in (a for a in groupe.split("|") if norme(a)):
        if alt.strip().isdigit():
            if float(alt) in valeurs:
                return True
        elif norme(alt) in reponse_norm:
            return True
    return False


def evaluer(cas: dict, reponse: str) -> dict:
    rn, valeurs = norme(reponse), valeurs_de(reponse)
    manquants = [g for g in cas["attendu"] if not groupe_present(g, rn, valeurs)]
    interdits = [i for i in cas.get("interdit", []) if norme(i) and norme(i) in rn]
    return {"ok": not manquants and not interdits, "manquants": manquants, "interdits_trouves": interdits}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--filtre", help="seulement les identifiants qui contiennent ce mot")
    p.add_argument("--pause", type=float, default=2.0)
    p.add_argument("--maximum", type=int)
    p.add_argument("--sortie", type=Path, default=RACINE / "docs" / "simulation")
    a = p.parse_args()

    cas = json.loads((RACINE / "docs" / "questions_connaissance.json").read_text(encoding="utf-8"))["cases"]
    cas = [c for c in cas if not a.filtre or a.filtre.lower() in c["case_id"].lower()][:a.maximum]
    banc = creer_banc(get_settings(), journal=lambda _l: None)
    resultats = []
    for c in cas:
        banc.reset()
        debut = time.perf_counter()
        reponse = banc.poser(c["question"])
        duree = time.perf_counter() - debut
        ev = evaluer(c, reponse)
        resultats.append({**c, "reponse": reponse, "duree_s": round(duree, 1), "modele": banc.modele_utilise,
                          "appels": [x["outil"] for x in banc.dernier_tour], **ev})
        etat = "OK " if ev["ok"] else "KO "
        print(f"{etat} {c['case_id']:<34} {duree:5.1f} s  {[x['outil'] for x in banc.dernier_tour]}", flush=True)
        if ev["manquants"]:
            print(f"       manque : {ev['manquants']}", flush=True)
        if ev["interdits_trouves"]:
            print(f"       interdit trouvé : {ev['interdits_trouves']}", flush=True)
        time.sleep(a.pause)

    ok = sum(r["ok"] for r in resultats)
    print(f"\n{ok}/{len(resultats)} réponses contiennent les valeurs de la base, sans terme interdit.")
    a.sortie.mkdir(parents=True, exist_ok=True)
    fichier = a.sortie / f"connaissance_{datetime.now():%Y-%m-%d_%H%M}.json"
    fichier.write_text(json.dumps(resultats, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Détail : {fichier}")


if __name__ == "__main__":
    main()
