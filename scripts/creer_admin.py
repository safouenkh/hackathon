"""Crée (ou réinitialise) un compte de l'espace administrateur.

Usage (depuis la racine du projet, .env rempli, migrations appliquées) :
    .venv\\Scripts\\python.exe -m scripts.creer_admin safouen "Safouen"
Le mot de passe est demandé au clavier (jamais affiché, jamais écrit sur le disque) ; 12 caractères au moins.
Connexion avec le compte administrateur PostgreSQL (POSTGRES_ADMIN_USER) : le compte de la page admin ne peut
pas créer de comptes.
"""
from __future__ import annotations

import argparse
import getpass
import re
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.admin.securite import hacher_mot_de_passe  # noqa: E402
from app.config import get_settings  # noqa: E402

LONGUEUR_MIN = 12


def creer(conninfo: str, identifiant: str, nom: str, mot_de_passe: str) -> str:
    if not re.fullmatch(r"[a-z0-9._-]{3,40}", identifiant):
        raise ValueError("identifiant : 3 à 40 caractères parmi a-z 0-9 . _ -")
    if len(mot_de_passe) < LONGUEUR_MIN:
        raise ValueError(f"mot de passe : {LONGUEUR_MIN} caractères au moins")
    with psycopg.connect(conninfo) as c:
        existe = c.execute("SELECT 1 FROM assistant.admin_comptes WHERE identifiant = %s", (identifiant,)).fetchone()
        c.execute("INSERT INTO assistant.admin_comptes (identifiant, nom_affiche, mot_de_passe) VALUES (%s, %s, %s) "
                  "ON CONFLICT (identifiant) DO UPDATE SET nom_affiche = EXCLUDED.nom_affiche, "
                  "mot_de_passe = EXCLUDED.mot_de_passe, actif = true", (identifiant, nom, hacher_mot_de_passe(mot_de_passe)))
        if existe:   # nouveau mot de passe : les sessions ouvertes avec l'ancien sont fermées
            c.execute("DELETE FROM assistant.admin_sessions s USING assistant.admin_comptes k "
                      "WHERE k.id = s.compte_id AND k.identifiant = %s", (identifiant,))
        c.execute("INSERT INTO assistant.journal_admin (compte, action, objet, objet_id) VALUES ('scripts.creer_admin', "
                  "%s, 'compte', %s)", ("reinitialiser" if existe else "creer", identifiant))
    return "réinitialisé" if existe else "créé"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("identifiant")
    p.add_argument("nom", help="nom affiché dans la page admin")
    a = p.parse_args()
    mdp = getpass.getpass("Mot de passe : ")
    if mdp != getpass.getpass("Encore une fois : "):
        print("Les deux saisies diffèrent.", file=sys.stderr)
        return 1
    try:
        etat = creer(get_settings().conninfo(admin=True), a.identifiant.lower(), a.nom, mdp)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Compte {a.identifiant.lower()} {etat}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
