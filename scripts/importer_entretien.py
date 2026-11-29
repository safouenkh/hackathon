"""Importe la banque de questions de l'entretien guidé (entretien/questions.json) dans assistant.entretien_questions.

Usage (racine du projet) :
    .venv\\Scripts\\python.exe -m scripts.importer_entretien              # contrôle et aperçu, rien n'est écrit
    .venv\\Scripts\\python.exe -m scripts.importer_entretien --appliquer  # écrit (ajoute ou met à jour par code)

Contrôles avant écriture : codes uniques, types connus, choix (2 à 8, valeurs uniques, libellé fr), conditions qui ne
visent que des codes de la banque et des valeurs de leurs choix, aucune question sur l'identité.
Une question absente du fichier n'est jamais supprimée : elle est désactivée (actif = false).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "backend"))

from app.config import get_settings  # noqa: E402
from app.processing.confidentialite import demande_identite  # noqa: E402

FICHIER = RACINE / "entretien" / "questions.json"
TYPES = {"choix", "choix_multiple", "texte", "nombre"}


def _conditions(c: dict):
    """Toutes les conditions simples {code, parmi|sauf} d'une condition composée."""
    if not c:
        return
    if "tous" in c or "un_de" in c:
        for x in c.get("tous", []) + c.get("un_de", []):
            yield from _conditions(x)
        return
    yield c


def controler(banque: dict) -> list[str]:
    erreurs = []
    qs = banque["questions"]
    par_code = {q["code"]: q for q in qs}
    if len(par_code) != len(qs):
        erreurs.append("codes en double")
    for q in qs:
        code = q["code"]
        if q["type"] not in TYPES:
            erreurs.append(f"{code} : type inconnu {q['type']}")
        if not q.get("libelles", {}).get("fr"):
            erreurs.append(f"{code} : libellé fr absent")
        choix = q.get("choix", [])
        if (q["type"] in ("choix", "choix_multiple")) != (2 <= len(choix) <= 8):
            erreurs.append(f"{code} : nombre de choix")
        if len({c["valeur"] for c in choix}) != len(choix) or any(not c["libelles"].get("fr") for c in choix):
            erreurs.append(f"{code} : choix en double ou sans libellé fr")
        if any("," in l or "،" in l for c in choix for l in c["libelles"].values()):
            erreurs.append(f"{code} : virgule dans un libellé de choix (les choix multiples sont séparés par des virgules)")
        if any(len(l) > 60 for c in choix for l in c["libelles"].values()):
            erreurs.append(f"{code} : libellé de choix de plus de 60 caractères")
        if any(len(l) > 150 for l in q["libelles"].values()):
            erreurs.append(f"{code} : question de plus de 150 caractères")
        textes = [*q["libelles"].values(), *(l for c in choix for l in c["libelles"].values())]
        if any(demande_identite(t) for t in textes):
            erreurs.append(f"{code} : question sur l'identité")
        for s in _conditions(q.get("condition", {})):
            cible = par_code.get(s.get("code"))
            if cible is None or cible["priorite"] >= q["priorite"]:
                erreurs.append(f"{code} : condition sur {s.get('code')} (inconnue ou posée après)")
                continue
            valeurs = {c["valeur"] for c in cible.get("choix", [])}
            if not set(s.get("parmi", []) + s.get("sauf", [])) <= valeurs:
                erreurs.append(f"{code} : condition avec une valeur inconnue de {s['code']}")
    return erreurs


def importer(conninfo: str, banque: dict, appliquer: bool, par: str = "import:entretien/questions.json") -> dict:
    with psycopg.connect(conninfo) as c:
        codes = [q["code"] for q in banque["questions"]]
        for q in banque["questions"]:
            c.execute("""
                INSERT INTO assistant.entretien_questions
                    (code, priorite, type, libelles, choix, unite, condition, sert_a, source, actif, modifie_par)
                VALUES (%(code)s, %(priorite)s, %(type)s, %(libelles)s, %(choix)s, %(unite)s, %(condition)s, %(sert_a)s,
                        %(source)s, true, %(par)s)
                ON CONFLICT (code) DO UPDATE SET priorite = EXCLUDED.priorite, type = EXCLUDED.type,
                    libelles = EXCLUDED.libelles, choix = EXCLUDED.choix, unite = EXCLUDED.unite,
                    condition = EXCLUDED.condition, sert_a = EXCLUDED.sert_a, source = EXCLUDED.source,
                    actif = true, modifie_par = EXCLUDED.modifie_par, modifie_le = now()""",
                {**q, "libelles": Jsonb(q["libelles"]), "choix": Jsonb(q.get("choix", [])), "unite": q.get("unite"),
                 "condition": Jsonb(q.get("condition", {})), "source": banque["source"], "par": par})
        desactivees = c.execute("UPDATE assistant.entretien_questions SET actif = false, modifie_par = %s, "
                                "modifie_le = now() WHERE NOT (code = ANY(%s)) AND actif RETURNING code",
                                (par, codes)).fetchall()
        if not appliquer:
            c.rollback()
        return {"questions": len(codes), "desactivees": [r[0] for r in desactivees], "ecrit": appliquer}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--fichier", type=Path, default=FICHIER)
    p.add_argument("--appliquer", action="store_true")
    a = p.parse_args()
    banque = json.loads(a.fichier.read_text(encoding="utf-8"))
    erreurs = controler(banque)
    if erreurs:
        print("Refusé :\n- " + "\n- ".join(erreurs))
        return 1
    r = importer(get_settings().conninfo(admin=True), banque, a.appliquer)
    print(f"{r['questions']} questions contrôlées ; désactivées : {r['desactivees'] or 'aucune'} ; "
          f"{'écrites' if r['ecrit'] else 'rien écrit (ajouter --appliquer)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
