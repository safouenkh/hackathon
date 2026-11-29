"""Relevé de la carte publique des lots de l'AFI (migration 0023), comparé au dump ; rien n'est appliqué ici.

Usage :
    .venv\\Scripts\\python.exe -m scripts.relever_carte                              # carte officielle (CARTE_AFI_URL)
    .venv\\Scripts\\python.exe -m scripts.relever_carte --url http://127.0.0.1:8001  # copie locale (essai)

Règles : robots.txt respecté (RFC 9309, comme scripts.lire_sources) ; une requête par seconde ; agent générique ;
un seul relevé à la fois (index unique en base) ; champs publics seulement. Le relevé est gardé avec son bilan
d'écarts ; un agent AFI l'applique ensuite depuis l'espace admin (décision du 29/11).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "backend"))

from app.config import get_settings  # noqa: E402
from app.sources import carte_afi  # noqa: E402
from scripts.lire_sources import AGENT, _robots  # noqa: E402


def proposables() -> set[int]:
    from app.repositories.afi import etapes_proposables
    return set(etapes_proposables())


def executer(url: str, par: str, pause_s: float = 1.0, lire=None) -> dict:
    import psycopg
    hote = "{0.scheme}://{0.netloc}".format(urlsplit(url))
    with psycopg.connect(get_settings().conninfo(admin=True), autocommit=True) as c:
        try:
            rid = c.execute("INSERT INTO assistant.releves_carte (source_url, demande_par) VALUES (%s, %s) RETURNING id",
                            (url, par[:100])).fetchone()[0]
        except psycopg.errors.UniqueViolation:
            return {"refus": "releve_en_cours"}
        try:
            robots: dict = {}
            rp = _robots(hote, robots) if lire is None else None
            if rp is not None and rp.etat == "injoignable":
                raise ValueError("site_injoignable")
            autorise = (lambda u: rp.can_fetch(AGENT, u)) if rp is not None else (lambda u: True)
            r = carte_afi.relever(url, AGENT, autorise, pause_s=pause_s, lire=lire)
            if not r.zones:
                raise ValueError("aucune_zone")
            from app.repositories.afi import lots_pour_comparaison
            dump = lots_pour_comparaison(c)
            liste = carte_afi.ecarts(dump, r.lots, r.zones, proposables())
            bilan = carte_afi.bilan(liste, dump, r.lots) | {"ignores": dict(r.ignores)}
            with c.transaction():
                with c.cursor() as cur:
                    cur.executemany(
                        "INSERT INTO assistant.carte_zones (releve_id, zone_id, nom, prix_dt_m2, nb_lots) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        [(rid, z, v["nom"], v["prix_dt_m2"], v["nb_lots"]) for z, v in r.zones.items()])
                    cur.executemany(
                        "INSERT INTO assistant.carte_lots (releve_id, lot_id, zone_id, numero, etape, surface_m2, "
                        "prix_dt_m2, source) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                        [(rid, lid, v["zone_id"], v["numero"], v["etape"], v["surface_m2"], v["prix_dt_m2"], v["source"])
                         for lid, v in r.lots.items()])
                c.execute("UPDATE assistant.releves_carte SET statut = 'termine', fin_le = now(), robots_txt = %s, "
                          "zones = %s, lots = %s, zones_sans_geometrie = %s, bilan = %s WHERE id = %s",
                          (getattr(rp, "etat", None), len(r.zones), len(r.lots), sorted(r.zones_sans_geometrie),
                           json.dumps(bilan, ensure_ascii=False), rid))
            return {"releve": rid, "ok": True, "zones": len(r.zones), "lots": len(r.lots),
                    "zones_sans_geometrie": len(r.zones_sans_geometrie), "bilan": bilan}
        except Exception as exc:                                   # noqa: BLE001 : tout échec est noté, jamais caché
            raison = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
            c.execute("UPDATE assistant.releves_carte SET statut = 'echec', fin_le = now(), erreur = %s WHERE id = %s",
                      (raison[:500], rid))
            return {"releve": rid, "ok": False, "erreur": raison}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", default=None)
    p.add_argument("--par", default="scripts.relever_carte")
    p.add_argument("--pause", type=float, default=1.0)
    a = p.parse_args()
    debut = time.perf_counter()
    res = executer(a.url or get_settings().carte_afi_url, a.par, a.pause)
    res["duree_s"] = round(time.perf_counter() - debut, 1)
    print(json.dumps(res, ensure_ascii=False, default=str))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
