"""Contrôle après rédaction (PROTOTYPE pour le rôle 1, exigence BNF1).

Vérifie qu'une réponse rédigée par le LLM n'apporte ni nombre ni balise absents des sorties
des outils du tour. Ne juge pas le style : il signale seulement, pour que l'agent régénère
ou bascule sur une réponse neutre.
"""
from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from typing import Any

BALISE_RE = re.compile(r"\[\[(?:ZONE|LOT|CHOIX|PDF):[^\]]*\]\]")
# Carte de questions ajoutée par le code (app.processing.questions) : ce sont des questions, pas des faits.
_CARTE_RE = re.compile(r"\[\[QUESTION:[^\]\n]*\]\]")
# 218 540 / 218540 / 3,5 / 1.800 ; espaces fines et insécables acceptées comme séparateur de milliers
_NOMBRE_RE = re.compile(r"(?<![\w.,/])\d{1,3}(?:[   ]\d{3})+(?:[.,]\d+)?(?![\w])|(?<![\w.,/])\d+(?:[.,]\d+)?(?![\w])")
_PUCE_RE = re.compile(r"(?m)^\s*\d{1,2}[.)]\s")
_DATE_RE = re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b")
_CHIFFRES_ARABES = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_MODIFICATEURS = re.compile(
    r"(?i)(plus de|moins de|environ|près de|proche de|autour de|aux alentours de|à peu près|au moins|"
    r"approximativement|presque|quasiment|"
    r"more than|less than|about|around|approximately|roughly|nearly|almost|"
    r"etwa|ungefähr|rund|fast|mehr als|weniger als|yaklaşık|neredeyse|"
    r"أكثر من|أقل من|حوالي|تقريبا|تقريباً|barcha)\s+(\d[\d   .,]*)")


def _interpretations(jeton: str) -> set[float]:
    """Valeurs possibles d'un nombre écrit (« 3,500 » peut valoir 3.5 ou 3500)."""
    brut = re.sub(r"[   ]", "", jeton)
    vals: set[float] = set()
    for dec, mil in ((",", "."), (".", ",")):
        t = brut.replace(mil, "")
        try:
            vals.add(round(float(t.replace(dec, ".")), 6))
        except ValueError:
            pass
    try:
        vals.add(round(float(re.sub(r"[.,]", "", brut)), 6))
    except ValueError:
        pass
    return vals


def nombres_du_texte(texte: str) -> list[str]:
    t = (texte or "").translate(_CHIFFRES_ARABES)
    t = BALISE_RE.sub(" ", t)          # les nombres des balises sont contrôlés avec les balises
    t = _CARTE_RE.sub(" ", t)
    t = _PUCE_RE.sub(" ", t)           # « 1. », « 2) » : numérotation de liste
    t = _DATE_RE.sub(" ", t)
    return [m.group(0).strip() for m in _NOMBRE_RE.finditer(t)]


def valeurs_des_sources(*sources: Any) -> set[float]:
    """Tous les nombres présents dans les sorties d'outils (valeurs et nombres cités dans les textes)."""
    vals: set[float] = set()

    def parcourir(x: Any) -> None:
        if isinstance(x, bool) or x is None:
            return
        if isinstance(x, (int, float)):
            vals.add(round(float(x), 6))
        elif isinstance(x, str):
            for n in nombres_du_texte(x):
                vals.update(_interpretations(n))
        elif isinstance(x, dict):
            for v in x.values():
                parcourir(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                parcourir(v)

    for s in sources:
        parcourir(s)
    return vals


_MOT_ARABE_RE = re.compile(r"[؀-ۿ]+")


def lettres_arabes_hors_outils(reponse: str, sorties_outils: list[dict]) -> list[str]:
    """Mots en lettres arabes d'une réponse en arabizi, sauf ceux recopiés des outils (noms de lots, de zones)."""
    t = _CARTE_RE.sub(" ", BALISE_RE.sub(" ", reponse or ""))
    source = json.dumps(sorties_outils, ensure_ascii=False)
    return [m for m in dict.fromkeys(_MOT_ARABE_RE.findall(t)) if m not in source]


def motifs_anciens_regimes() -> list[str]:
    """Motifs des régimes remplacés (assistant.regimes_juridiques) ; base injoignable : aucun (contrôle plus strict)."""
    try:
        from app.db import get_engine
        from app.processing import regimes
        with get_engine().connect() as c:
            return [r.motif.pattern for r in regimes.anciens(c)]
    except Exception:                       # noqa: BLE001 - sans motif, une mention n'excuse aucun chiffre ancien
        return []


def controler(reponse: str, sorties_outils: list[dict], balises_outils: set[str],
              textes_autorises: list[str] = (), arabizi: bool = False,
              valeurs_anciennes: set[float] = frozenset(), motifs_anciens: list[str] | None = None) -> dict[str, Any]:
    """Résultat du contrôle : nombres non trouvés, chiffres modifiés, balises inventées ; pour une réponse
    attendue en arabizi, mots en lettres arabes (DATA2, ar-TN-structured_sql-2) ; chiffres venus seulement de
    l'ancien code (loi 93-120) sans que la réponse le dise (trou-27, 28/11).
    `sorties_outils` ne contient pas les anciennes règles : leurs nombres sont dans `valeurs_anciennes`."""
    sources = valeurs_des_sources(sorties_outils, list(textes_autorises))
    nombres = nombres_du_texte(reponse)
    if motifs_anciens is None:
        motifs_anciens = motifs_anciens_regimes() if valeurs_anciennes else []
    cite_l_ancien_code = any(re.search(m, reponse or "", re.I) for m in motifs_anciens)
    anciens = [n for n in nombres if not (_interpretations(n) & sources) and _interpretations(n) & set(valeurs_anciennes)]
    non_trouves = [n for n in nombres if not (_interpretations(n) & sources) and n not in anciens]
    if cite_l_ancien_code:
        anciens = []
    modifies = [f"{m.group(1)} {m.group(2).strip()}" for m in _MODIFICATEURS.finditer(reponse or "")]
    inventees = [b for b in BALISE_RE.findall(reponse or "") if b not in balises_outils]
    arabes = lettres_arabes_hors_outils(reponse, sorties_outils) if arabizi else []
    return {
        "ok": not (non_trouves or modifies or inventees or arabes or anciens),
        "nombres_non_trouves": list(dict.fromkeys(non_trouves)),
        "chiffres_modifies": list(dict.fromkeys(modifies)),
        "balises_inventees": list(dict.fromkeys(inventees)),
        "lettres_arabes": arabes,
        "chiffres_ancien_regime": list(dict.fromkeys(anciens)),
    }


_SEUIL_BALISE = 0.9     # ressemblance minimale pour rétablir une balise PDF ou CHOIX abîmée


def reparer_balises(texte: str, valides: set[str]) -> tuple[str, list[tuple[str, str]]]:
    """Rétablit une balise recopiée de travers (URL percent-encodée abîmée, libellé changé).

    - LOT et ZONE : seulement si un identifiant identique existe parmi les balises des outils ;
      jamais de rapprochement « proche » (un chiffre de différence = un autre lot).
    - PDF et CHOIX : la balise des outils la plus ressemblante (au moins 90 %).
    Une balise sans équivalent reste telle quelle : le contrôle la signale comme inventée.
    """
    remplacees: list[tuple[str, str]] = []

    def corriger(m: re.Match) -> str:
        b = m.group(0)
        if b in valides:
            return b
        type_ = b[2:].split(":", 1)[0]
        candidates = [v for v in valides if v.startswith(f"[[{type_}:")]
        if type_ in ("LOT", "ZONE"):
            ident = b.split(":")[1] if b.count(":") >= 1 else ""
            memes = [v for v in candidates if v.split(":")[1] == ident]
            meilleure = memes[0] if len(memes) == 1 else None
        else:
            # autojunk=False : sinon, dès 200 caractères (URL encodées), les caractères fréquents sont ignorés et la
            # ressemblance s'effondre (cas réel du 29/11 : 89,7 % au lieu de 98,5 %).
            ressemblance = lambda v: SequenceMatcher(None, b, v, autojunk=False).ratio()  # noqa: E731
            meilleure = max(candidates, key=ressemblance, default=None)
            if meilleure and ressemblance(meilleure) < _SEUIL_BALISE:
                meilleure = None
        if meilleure is None:
            return b
        remplacees.append((b, meilleure))
        return meilleure

    return BALISE_RE.sub(corriger, texte or ""), remplacees


def message_correction(c: dict[str, Any]) -> str:
    """Message envoyé au modèle quand le contrôle trouve un défaut (une seule fois par question)."""
    court = lambda x: x if len(x) <= 80 else x[:77] + "..."
    defauts = []
    if c["nombres_non_trouves"]:
        defauts.append("nombres absents des outils : " + ", ".join(c["nombres_non_trouves"][:10]))
    if c["chiffres_modifies"]:
        defauts.append("approximations interdites : " + ", ".join(c["chiffres_modifies"][:5]))
    if c["balises_inventees"]:
        defauts.append("balises absentes des outils : " + ", ".join(court(b) for b in c["balises_inventees"][:5]))
    if c.get("chiffres_ancien_regime"):
        defauts.append("chiffres de l'ancien code d'incitation (loi 93-120, remplacé) présentés comme actuels : "
                       + ", ".join(c["chiffres_ancien_regime"][:10])
                       + " (donne la règle actuelle ; un chiffre ancien seulement pour un projet ancien, en écrivant "
                         "« loi 93-120 » et que les règles ont changé)")
    if c.get("lettres_arabes"):
        defauts.append("lettres arabes dans une réponse en arabizi : " + ", ".join(c["lettres_arabes"][:10])
                       + " (écris-les en arabizi : lettres latines et chiffres 3, 7, 9, 5, 2)")
    return ("Contrôle automatique de ta réponse précédente : " + " ; ".join(defauts) + ". Réécris-la en gardant la "
            "même langue. N'utilise que des valeurs et des balises fournies par les outils de cette conversation ; "
            "si une information manque (adresse ou téléphone de l'AFI, par exemple), appelle l'outil qui la donne "
            "(services_afi pour le contact AFI) ou dis que tu ne l'as pas.")
