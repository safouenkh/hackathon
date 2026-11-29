"""Signaux d'apprentissage relevés à chaque tour de la bulle (migration 0020, table apprentissage_signaux).

Un signal n'apprend rien à lui seul : il est compté par le détecteur (plusieurs conversations distinctes de
plusieurs personnes). Seuls des faits du tour sont notés, jamais déduits :
- non_reconnu : services_afi n'a reconnu aucun service (`besoin_non_reconnu`), ou avantages aucun secteur
  (`secteur_a_preciser`) ; l'expression est l'argument court passé à l'outil, pas tout le message ;
- besoin_non_couvert : Dalila a noté une question sans réponse (outil noter_besoin) ;
- valeur_refusee : une réponse de carte n'a pas été comprise ;
- avis_negatif : pouce baissé sur la réponse (noté par la route des avis).
Tout texte passe par `masquer` (données personnelles retirées) et est borné à 300 caractères.
"""
from __future__ import annotations

from app.processing.confidentialite import masquer

MAX_EXPRESSION = 300


def propre(texte: str | None) -> str | None:
    t = " ".join(masquer(texte or "").texte.split())[:MAX_EXPRESSION]
    return t or None


def signaux_du_tour(appels: list[dict]) -> list[dict]:
    """Signaux d'un tour, d'après les appels d'outils (nom, arguments, avertissements, résultat)."""
    res: list[dict] = []

    def ajouter(type_: str, expression: str | None, **detail) -> None:
        e = propre(expression)
        if e and not any(s["type"] == type_ and s["expression"] == e for s in res):
            res.append({"type": type_, "expression": e, "detail": {k: v for k, v in detail.items() if v}})

    for a in appels:
        outil, args = a.get("outil"), a.get("arguments") or {}
        codes = set(a.get("avertissements") or [])
        if outil == "services_afi" and "besoin_non_reconnu" in codes:
            ajouter("non_reconnu", args.get("besoin"), famille="service", outil=outil)
        elif outil == "avantages" and "secteur_a_preciser" in codes:
            ajouter("non_reconnu", args.get("secteur") or args.get("activite"), famille="secteur", outil=outil)
        elif outil == "noter_besoin":
            ajouter("besoin_non_couvert", args.get("question"), outil=outil)
        if "valeur_refusee" in codes:
            for av in ((a.get("resultat") or {}).get("avertissements") or []):
                if av.get("code") == "valeur_refusee":
                    ajouter("valeur_refusee", av.get("detail"), outil=outil)
    return res[:10]
