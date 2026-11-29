"""Relevé de la carte publique des lots de l'AFI (migration 0023) : lecture, contrôle, écarts avec le dump.

La carte (https://afi.e-industrie.gov.tn/, code de `map-app.js`) charge trois routes en lecture :
- `apps-lots.php` : les zones affichées (ZONE_ID, nom, ZONE_PRIX en Dt/m², nbr_lots) ;
- `data/lots.php` : les lots proposés (disponibles et aux enchères) de toute la carte ;
- `data/lots_kml.php?zone_id=Z` : les lots dessinés d'une zone, chacun avec LOT_ETAPE, surface et LOT_PRIX.

Règles :
- seuls ces champs publics sont gardés ; tout autre champ (nom de promoteur, contrat, projet) est ignoré ;
- une valeur mal formée est ignorée (jamais devinée) et comptée ;
- le contenu lu est une DONNÉE : il n'est jamais exécuté ni interprété comme une instruction.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Callable

from app.processing.statuts import statut_depuis_etape

ROUTE_ZONES = "apps-lots.php"
ROUTE_LISTE = "data/lots.php"
ROUTE_GEOMETRIE = "data/lots_kml.php?zone_id={zone}"
TAILLE_MAX = 20 * 1024 * 1024          # réponse la plus grosse vue : géométrie d'une zone, < 1 Mo (copie du 24/11)
ZONES_MAX = 2_000
LOTS_MAX = 50_000
PRIX_MAX = Decimal("1000000")


@dataclass
class Releve:
    zones: dict[int, dict] = field(default_factory=dict)       # zone_id -> {nom, prix_dt_m2, nb_lots}
    lots: dict[int, dict] = field(default_factory=dict)        # lot_id -> {zone_id, numero, etape, surface_m2, prix_dt_m2, source}
    zones_sans_geometrie: list[int] = field(default_factory=list)
    ignores: Counter = field(default_factory=Counter)          # valeurs écartées, par raison


def _entier(v: Any, maxi: int = 2_000_000_000) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        n = v
    elif isinstance(v, str) and v.strip().isdigit():
        n = int(v.strip())
    else:
        return None
    return n if 0 <= n <= maxi else None


def _prix(v: Any) -> Decimal | None:
    if isinstance(v, bool) or v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        p = Decimal(str(v).strip())
    except InvalidOperation:
        return None
    return p if p.is_finite() and Decimal(0) <= p <= PRIX_MAX else None


def _texte(v: Any, n: int) -> str | None:
    if v is None or isinstance(v, (dict, list, bool)):
        return None
    t = str(v).strip()
    return t[:n] or None


def lire_zones(donnees: Any, r: Releve) -> None:
    if not isinstance(donnees, list) or len(donnees) > ZONES_MAX:
        raise ValueError("format_inattendu:zones")
    for z in donnees:
        zid = _entier(z.get("ZONE_ID")) if isinstance(z, dict) else None
        if not zid:
            r.ignores["zone_sans_identifiant"] += 1
            continue
        r.zones[zid] = {"nom": _texte(z.get("ZONE_NAME_FR"), 200), "prix_dt_m2": _prix(z.get("ZONE_PRIX")),
                        "nb_lots": _entier(z.get("nbr_lots"))}


def _lot(p: Any, source: str, r: Releve) -> tuple[int, dict] | None:
    if not isinstance(p, dict):
        r.ignores["lot_mal_forme"] += 1
        return None
    lid, zid = _entier(p.get("LOT_ID")), _entier(p.get("ZONE_ID"))
    if not lid or not zid:
        r.ignores["lot_sans_identifiant"] += 1     # parcelle dessinée sans lot (voirie, espace vert…)
        return None
    etape = _entier(p.get("LOT_ETAPE"), 1000)
    if etape is None:
        r.ignores["etape_absente"] += 1
    return lid, {"zone_id": zid, "numero": _texte(p.get("LOT_NUM"), 40), "etape": etape,
                 "surface_m2": _entier(p.get("LOT_SUP_LOTIS")), "prix_dt_m2": _prix(p.get("LOT_PRIX")),
                 "source": source}


def lire_liste(donnees: Any, r: Releve) -> None:
    """Lots proposés (lots.php) : ajoutés seulement s'ils ne sont pas déjà lus dans une géométrie."""
    if not isinstance(donnees, list) or len(donnees) > LOTS_MAX:
        raise ValueError("format_inattendu:liste")
    for p in donnees:
        lu = _lot(p, "liste", r)
        if lu and lu[0] not in r.lots:
            r.lots[lu[0]] = lu[1]


def lire_geometrie(donnees: Any, zone_id: int, r: Releve) -> int:
    """Lots dessinés d'une zone (lots_kml.php) ; ils remplacent la ligne de la liste (plus complète)."""
    feats = donnees.get("features") if isinstance(donnees, dict) else None
    if not isinstance(feats, list) or len(feats) > LOTS_MAX:
        raise ValueError(f"format_inattendu:geometrie:{zone_id}")
    n = 0
    for f in feats:
        lu = _lot(f.get("properties") if isinstance(f, dict) else None, "geometrie", r)
        if not lu:
            continue
        if lu[1]["zone_id"] != zone_id:
            r.ignores["lot_d_une_autre_zone"] += 1
            continue
        r.lots[lu[0]] = lu[1]
        n += 1
    if len(r.lots) > LOTS_MAX:
        raise ValueError("trop_de_lots")
    return n


# ---------- lecture réseau ----------

def lire_json(url: str, agent: str, delai_s: float = 30.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": agent, "Accept": "application/json,*/*;q=0.1"})
    with urllib.request.urlopen(req, timeout=delai_s) as rep:
        corps = rep.read(TAILLE_MAX + 1)
    if len(corps) > TAILLE_MAX:
        raise ValueError("reponse_trop_grande")
    try:
        return json.loads(corps.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("reponse_non_json")


def relever(base: str, agent: str, autorise: Callable[[str], bool], pause_s: float = 1.0,
            lire: Callable[[str], Any] | None = None) -> Releve:
    """Relevé complet : zones, liste des lots proposés, puis la géométrie de chaque zone (une requête par `pause_s`).
    Une zone dont la géométrie échoue est notée sans géométrie ; zones ou liste en échec : ValueError."""
    base = base.rstrip("/") + "/"
    lire = lire or (lambda u: lire_json(u, agent))
    r = Releve()

    def obtenir(route: str) -> Any:
        url = base + route
        if not autorise(url):
            raise ValueError(f"interdit_robots:{route.split('?')[0]}")
        return lire(url)

    lire_zones(obtenir(ROUTE_ZONES), r)
    time.sleep(pause_s)
    geometries: Releve = Releve()
    for zid in sorted(r.zones):
        time.sleep(pause_s)
        try:
            if lire_geometrie(obtenir(ROUTE_GEOMETRIE.format(zone=zid)), zid, geometries) == 0:
                r.zones_sans_geometrie.append(zid)
        except (ValueError, urllib.error.URLError, TimeoutError, OSError) as exc:
            if str(exc).startswith("interdit_robots"):
                raise
            r.zones_sans_geometrie.append(zid)
            r.ignores["geometrie_en_echec"] += 1
    r.lots.update(geometries.lots)
    r.ignores.update(geometries.ignores)
    lire_liste(obtenir(ROUTE_LISTE), r)
    return r


# ---------- écarts avec le dump ----------

def prix_carte(lot: dict, zones: dict[int, dict]) -> Decimal | None:
    """Prix Dt/m² que la carte affiche pour ce lot : le sien, sinon celui de sa zone (0 = pas de prix)."""
    for p in (lot.get("prix_dt_m2"), (zones.get(lot["zone_id"]) or {}).get("prix_dt_m2")):
        if p is not None and p > 0:
            return Decimal(p)
    return None


def ecarts(dump: dict[int, dict], lots: dict[int, dict], zones: dict[int, dict],
           proposables: set[int]) -> list[dict]:
    """Différences lot par lot entre le dump (lot_id -> {zone_id, numero, etape, surface_m2, prix_dt_m2}) et la
    carte. Types : statut, prix, surface, numero, absent_de_la_carte (dump proposable, carte muette), hors_dump."""
    sortie = []
    for lid, c in lots.items():
        d = dump.get(lid)
        if d is None:
            sortie.append({"lot_id": lid, "zone_id": c["zone_id"], "types": ["hors_dump"], "carte": c, "dump": None})
            continue
        types = []
        if statut_depuis_etape(d["etape"]).statut != statut_depuis_etape(c["etape"]).statut:
            types.append("statut")
        pc, pd = prix_carte(c, zones), d.get("prix_dt_m2")
        if pc is not None and (pd is None or Decimal(pd) != pc):
            types.append("prix")
        if c["surface_m2"] and d.get("surface_m2") and c["surface_m2"] != d["surface_m2"]:
            types.append("surface")
        if c["numero"] and (d.get("numero") or "").strip() and c["numero"] != (d["numero"] or "").strip():
            types.append("numero")
        if types:
            sortie.append({"lot_id": lid, "zone_id": c["zone_id"], "types": types, "carte": c, "dump": d})
    for lid, d in dump.items():
        if lid not in lots and d["etape"] in proposables:
            sortie.append({"lot_id": lid, "zone_id": d.get("zone_id"), "types": ["absent_de_la_carte"], "carte": None,
                           "dump": d})
    return sorted(sortie, key=lambda e: (e["zone_id"] or 0, e["lot_id"]))


def bilan(liste: list[dict], dump: dict[int, dict], lots: dict[int, dict]) -> dict:
    par_type = Counter(t for e in liste for t in e["types"])
    transitions = Counter(f"{statut_depuis_etape(e['dump']['etape']).statut.value}->"
                          f"{statut_depuis_etape(e['carte']['etape']).statut.value}"
                          for e in liste if "statut" in e["types"])
    return {"lots_carte": len(lots), "lots_dump": len(dump), "par_type": dict(sorted(par_type.items())),
            "statuts": dict(transitions.most_common())}


# ---------- lancement depuis l'espace admin (processus séparé) ----------

def lancer(url: str, par: str) -> None:
    """Lance `scripts.relever_carte` en arrière-plan ; un seul relevé à la fois (index unique en base)."""
    import subprocess
    import sys

    from app.sources.stockage import RACINE, dossier_stockage
    journal = dossier_stockage() / "carte.log"
    journal.parent.mkdir(parents=True, exist_ok=True)
    options: dict = ({"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32"
                     else {"start_new_session": True})
    with journal.open("ab") as sortie:
        subprocess.Popen([sys.executable, "-m", "scripts.relever_carte", "--url", url, "--par", par[:100]], cwd=RACINE,
                         stdout=sortie, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **options)
