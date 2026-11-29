"""Accès SQL en lecture seule aux tables AFI (schéma `afi`).

Règles : requêtes fixes et paramétrées (jamais de SQL venu du LLM), LIMIT sur chaque requête,
aucune colonne personnelle ou contractuelle (le rôle de connexion ne peut de toute façon pas les lire).
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import Connection, text

from app.db import get_engine

LIMITE_REFERENTIEL = 10_000


@dataclass(frozen=True)
class LigneLot:
    lot_id: int
    zone_id_brut: str            # lots.zone_id (texte), conservé même pour un lot orphelin
    numero: str | None
    surface: int | None
    etape: int | None
    code_zone: int | None        # null si orphelin
    prix_total: int | None       # calculé en SQL : surface × prix Dt/m² retenu, si les deux sont valides
    distance_km: float | None = None  # distance de la zone à l'équipement demandé (chercher_lots)
    # Origine du statut (migration 0023) : carte (relevé appliqué), absent_carte (dump proposable, absent de la carte
    # appliquée), zone_masquee (dump proposable, zone_show = 0), dump. Les deux du milieu donnent etape = None.
    origine_statut: str = "dump"
    prix_m2: int | None = None   # prix Dt/m² retenu (carte appliquée, sinon AFI, sinon complément)
    prix_carte: bool = False     # True : prix lu sur la carte appliquée


# ---------- Référentiels (petits, stables : mis en cache pour la durée du processus) ----------

@lru_cache
def zones() -> tuple[dict, ...]:
    with get_engine().connect() as c:
        rows = c.execute(text(
            "SELECT code_zone, zone_libelle_francais, zone_libelle_arabe, gouv_id, prixunitaire, "
            "zone_lat, zone_long, zone_show, zone_devreg FROM afi.zones ORDER BY code_zone LIMIT :n"
        ), {"n": LIMITE_REFERENTIEL}).mappings().all()
    return tuple(dict(r) for r in rows)


@lru_cache
def commodites() -> tuple[dict, ...]:
    with get_engine().connect() as c:
        rows = c.execute(text(
            "SELECT id, code_zone, com_id, zc_libelle_francais, zc_unite, value "
            "FROM afi.zone_commodites ORDER BY code_zone, com_id, id LIMIT :n"
        ), {"n": LIMITE_REFERENTIEL}).mappings().all()
    return tuple(dict(r) for r in rows)


@lru_cache
def services_proximite() -> tuple[dict, ...]:
    with get_engine().connect() as c:
        rows = c.execute(text(
            "SELECT id, code_zone, categorie, nom, distance_km, source "
            "FROM afi.zone_services ORDER BY code_zone, categorie LIMIT :n"
        ), {"n": LIMITE_REFERENTIEL}).mappings().all()
    return tuple(dict(r) for r in rows)


@lru_cache
def comptes_lots_par_zone_etape() -> dict[tuple[int, int | None], int]:
    with get_engine().connect() as c:
        rows = c.execute(text(
            "SELECT z.code_zone, e.etape AS lot_etape, count(*) AS n" + _FROM_LOT +
            " WHERE z.code_zone IS NOT NULL GROUP BY 1, 2 LIMIT :n"
        ), _params(n=LIMITE_REFERENTIEL, prix_exclus=[])).all()
    return {(r.code_zone, r.lot_etape): r.n for r in rows}


def surfaces_par_zone(etapes: list[int]) -> list[tuple[int, int]]:
    """(code_zone, surface en m²) des lots à ces étapes (statut retenu comme les outils) ; surface inconnue écartée."""
    with get_engine().connect() as c:
        rows = c.execute(text(
            "SELECT z.code_zone, l.lot_sup_lotis AS surface" + _FROM_LOT +
            " WHERE z.code_zone IS NOT NULL AND e.etape = ANY(CAST(:etapes AS integer[])) AND l.lot_sup_lotis > 0"
            " LIMIT :n"), _params(etapes=etapes, n=LIMITE_REFERENTIEL, prix_exclus=[])).all()
    return [(r.code_zone, int(r.surface)) for r in rows]


@lru_cache
def commodites_par_zone() -> dict[int, tuple[dict, ...]]:
    idx: dict[int, list[dict]] = {}
    for r in commodites():
        idx.setdefault(r["code_zone"], []).append(r)
    return {k: tuple(v) for k, v in idx.items()}


@lru_cache
def services_par_zone() -> dict[int, tuple[dict, ...]]:
    idx: dict[int, list[dict]] = {}
    for r in services_proximite():
        idx.setdefault(r["code_zone"], []).append(r)
    return {k: tuple(v) for k, v in idx.items()}


@lru_cache
def complements_par_zone() -> dict[int, dict[str, dict]]:
    """Valeurs absentes de la base AFI, prises d'une autre source (migration 0003), avec cette source.
    code_zone -> champ (« prixunitaire », « com_N ») -> {valeur, cle_source, source}."""
    with get_engine().connect() as c:
        rows = c.execute(text(
            "SELECT zc.code_zone, zc.champ, zc.valeur, zc.cle_source, s.title AS source "
            "FROM assistant.zone_complements zc "
            "JOIN assistant.document_versions v ON v.id = zc.version_id "
            "JOIN assistant.documents d ON d.id = v.document_id "
            "JOIN assistant.sources s ON s.id = d.source_id "
            "WHERE d.actif "                       # document désactivé par l'admin : valeurs plus données
            "ORDER BY zc.code_zone, zc.champ LIMIT :n"), {"n": LIMITE_REFERENTIEL}).mappings().all()
    idx: dict[int, dict[str, dict]] = {}
    for r in rows:
        idx.setdefault(r["code_zone"], {})[r["champ"]] = {"valeur": r["valeur"], "cle_source": r["cle_source"],
                                                          "source": r["source"]}
    return idx


@lru_cache
def carte_appliquee() -> dict | None:
    """Relevé de la carte publique appliqué (migration 0023) : {id, source_url, date, prix_zones} ; None = dump seul.
    prix_zones : code_zone -> prix Dt/m² entier affiché par la carte (> 0)."""
    with get_engine().connect() as c:
        ca = c.execute(text("SELECT id, source_url, fin_le FROM assistant.carte_appliquee LIMIT 1")).mappings().first()
        if ca is None:
            return None
        prix = c.execute(text(
            "SELECT zone_id, prix_dt_m2 FROM assistant.carte_zones WHERE releve_id = :r AND prix_dt_m2 > 0 "
            "AND prix_dt_m2 = trunc(prix_dt_m2) ORDER BY zone_id LIMIT :n"), {"r": ca["id"], "n": LIMITE_REFERENTIEL}).all()
    return {"id": ca["id"], "source_url": ca["source_url"], "date": ca["fin_le"].date(),
            "prix_zones": {r.zone_id: int(r.prix_dt_m2) for r in prix}}


def vider_caches() -> None:
    for f in (zones, commodites, services_proximite, comptes_lots_par_zone_etape,
              commodites_par_zone, services_par_zone, complements_par_zone, carte_appliquee):
        f.cache_clear()


# ---------- Lots ----------

def etapes_proposables() -> list[int]:
    """Codes LOT_ETAPE proposés à l'investisseur (disponible, aux enchères), d'après app.processing.statuts."""
    from app.processing.schemas import StatutLot
    from app.processing.statuts import etapes_pour
    return etapes_pour([StatutLot.disponible, StatutLot.aux_encheres])[0]


# Statut et prix retenus (décisions du 29/11, migration 0023) :
# - lot présent sur la carte appliquée : son étape et son prix (le sien, sinon celui de sa zone sur la carte) ;
# - lot que le dump propose (disponible, enchères) mais absent de la carte appliquée, ou dans une zone masquée sur la
#   carte publique (zone_show = 0) : étape NULL, donc statut « inconnu » ;
# - sinon le dump, comme avant. Prix : carte, sinon AFI, sinon complément entier sourcé (migration 0003), jamais un
#   prix AFI connu pour aberrant.
_FROM_LOT = """
    FROM afi.lots l
    LEFT JOIN afi.zones z ON z.code_zone::text = l.zone_id
    LEFT JOIN assistant.zone_complements zp
           ON zp.code_zone = z.code_zone AND zp.champ = 'prixunitaire' AND zp.valeur = trunc(zp.valeur)
    LEFT JOIN assistant.carte_appliquee ca ON true
    LEFT JOIN assistant.carte_lots cl ON cl.releve_id = ca.id AND cl.lot_id = l.lot_id
    LEFT JOIN assistant.carte_zones cz ON cz.releve_id = ca.id AND cz.zone_id = z.code_zone
    CROSS JOIN LATERAL (SELECT l.lot_etape = ANY(CAST(:proposables AS integer[])) AS proposable) pr
    CROSS JOIN LATERAL (SELECT
        CASE WHEN cl.lot_id IS NOT NULL THEN cl.etape
             WHEN pr.proposable AND (ca.id IS NOT NULL OR z.zone_show = 0) THEN NULL
             ELSE l.lot_etape END AS etape,
        CASE WHEN cl.lot_id IS NOT NULL THEN 'carte'
             WHEN pr.proposable AND ca.id IS NOT NULL THEN 'absent_carte'
             WHEN pr.proposable AND z.zone_show = 0 THEN 'zone_masquee'
             ELSE 'dump' END AS origine) e
    CROSS JOIN LATERAL (SELECT
        CASE WHEN cl.prix_dt_m2 > 0 AND cl.prix_dt_m2 = trunc(cl.prix_dt_m2) THEN cl.prix_dt_m2
             WHEN cz.prix_dt_m2 > 0 AND cz.prix_dt_m2 = trunc(cz.prix_dt_m2) THEN cz.prix_dt_m2
             WHEN NOT (z.code_zone = ANY(CAST(:prix_exclus AS integer[]))) THEN
                  CASE WHEN z.prixunitaire > 0 THEN z.prixunitaire ELSE zp.valeur END END AS prix,
        (cl.prix_dt_m2 > 0 AND cl.prix_dt_m2 = trunc(cl.prix_dt_m2))
          OR (cz.prix_dt_m2 > 0 AND cz.prix_dt_m2 = trunc(cz.prix_dt_m2)) AS de_la_carte) pe
"""

_SELECT_LOT = """
    SELECT l.lot_id, l.zone_id AS zone_id_brut, l.lot_num AS numero, l.lot_sup_lotis AS surface,
           e.etape, z.code_zone, e.origine AS origine_statut,
           CASE WHEN pe.prix > 0 THEN pe.prix END AS prix_m2, coalesce(pe.de_la_carte, false) AS prix_carte,
           CASE WHEN l.lot_sup_lotis > 0 AND pe.prix > 0 THEN l.lot_sup_lotis::bigint * pe.prix END AS prix_total
""" + _FROM_LOT


def _params(**p) -> dict:
    return p | {"proposables": etapes_proposables()}


def _ligne(r) -> LigneLot:
    km = getattr(r, "km", None)
    return LigneLot(r.lot_id, r.zone_id_brut, r.numero, r.surface, r.etape, r.code_zone,
                    int(r.prix_total) if r.prix_total is not None else None,
                    float(km) if km is not None else None,
                    origine_statut=r.origine_statut, prix_m2=int(r.prix_m2) if r.prix_m2 is not None else None,
                    prix_carte=bool(r.prix_carte))


def lots_par_numero(conn: Connection, numero: str, zone_ids: list[int] | None,
                    prix_exclus: list[int]) -> list[LigneLot]:
    """Lots qui portent ce numéro (comparaison sans espaces ni casse), dans ces zones si elles sont données."""
    rows = conn.execute(text(
        _SELECT_LOT + " WHERE lower(trim(l.lot_num)) = lower(trim(:num))"
        " AND (CAST(:zones AS integer[]) IS NULL OR z.code_zone = ANY(CAST(:zones AS integer[])))"
        " ORDER BY z.code_zone NULLS LAST, l.lot_id LIMIT 50"
    ), _params(num=numero, zones=zone_ids, prix_exclus=prix_exclus)).all()
    return [_ligne(r) for r in rows]


def libelles_lots(conn: Connection, lot_ids: list[int]) -> dict[int, str]:
    """lot_id -> « Lot 37 - Ras El Morj » (même libellé que la balise LOT) ; ni prix, ni surface, ni statut."""
    if not lot_ids:
        return {}
    rows = conn.execute(text(
        "SELECT l.lot_id, l.lot_num, z.zone_libelle_francais AS zone FROM afi.lots l "
        "LEFT JOIN afi.zones z ON z.code_zone::text = l.zone_id WHERE l.lot_id = ANY(CAST(:ids AS integer[])) "
        "ORDER BY l.lot_id LIMIT 30"), {"ids": list(lot_ids)[:30]}).all()
    return {r.lot_id: f"Lot {(r.lot_num or '').strip() or r.lot_id}" + (f" - {r.zone.strip()}" if (r.zone or "").strip() else "")
            for r in rows}


def zones_des_lots(conn: Connection, lot_ids: list[int]) -> dict[int, int]:
    """lot_id -> code_zone (les lots orphelins sont absents : leur zone n'est jamais devinée)."""
    if not lot_ids:
        return {}
    return {r.lot_id: r.code_zone for r in conn.execute(text(
        "SELECT l.lot_id, z.code_zone FROM afi.lots l JOIN afi.zones z ON z.code_zone::text = l.zone_id "
        "WHERE l.lot_id = ANY(CAST(:ids AS integer[])) ORDER BY l.lot_id LIMIT 5000"), {"ids": list(lot_ids)[:5000]})}


def lots_par_ids(conn: Connection, lot_ids: list[int], prix_exclus: list[int]) -> list[LigneLot]:
    rows = conn.execute(text(
        _SELECT_LOT + " WHERE l.lot_id = ANY(CAST(:ids AS integer[])) ORDER BY l.lot_id LIMIT 50"
    ), _params(ids=lot_ids, prix_exclus=prix_exclus)).all()
    return [_ligne(r) for r in rows]


def chercher_lots(
    conn: Connection,
    *,
    etapes: list[int],
    inclure_etapes_inconnues: bool,
    etapes_connues: list[int],
    gouv_id: int | None,
    zone_ids: list[int] | None,
    surface_min: int | None,
    surface_max: int | None,
    budget_max: int | None,
    prix_exclus: list[int],
    limite: int,
    distances_zones: dict[int, float] | None = None,
    tri_par_distance: bool = False,
) -> tuple[list[LigneLot], int, int]:
    """Retourne (lots triés et limités, total correspondant, nb de lots exclus faute de prix).

    `distances_zones` (code_zone -> km), calculé en Python à partir des données AFI/OSM, est joint
    en SQL pour renvoyer la distance de chaque lot et, si demandé, trier dessus.
    """
    dz = distances_zones or {}
    params = _params(
        etapes=etapes, inconnues=inclure_etapes_inconnues, connues=etapes_connues,
        gouv=gouv_id, zones=zone_ids, smin=surface_min, smax=surface_max,
        budget=budget_max, prix_exclus=prix_exclus, limite=min(limite, 50),
        dz=list(dz), dd=[float(v) for v in dz.values()],
    )
    base = _SELECT_LOT + """
    WHERE (e.etape = ANY(CAST(:etapes AS integer[]))
           OR (CAST(:inconnues AS boolean)
               AND (e.etape IS NULL OR NOT (e.etape = ANY(CAST(:connues AS integer[]))))))
      AND (CAST(:gouv AS integer) IS NULL OR z.gouv_id = CAST(:gouv AS integer))
      AND (CAST(:zones AS integer[]) IS NULL OR z.code_zone = ANY(CAST(:zones AS integer[])))
      AND (CAST(:smin AS integer) IS NULL OR l.lot_sup_lotis >= CAST(:smin AS integer))
      AND (CAST(:smax AS integer) IS NULL OR (l.lot_sup_lotis <= CAST(:smax AS integer) AND l.lot_sup_lotis > 0))
    """
    budget_ok = "(CAST(:budget AS bigint) IS NULL OR c.prix_total <= CAST(:budget AS bigint))"
    ordre = ("d.km ASC NULLS LAST, c.prix_total ASC NULLS LAST, c.lot_id" if tri_par_distance
             else "c.prix_total ASC NULLS LAST, c.surface ASC NULLS LAST, c.lot_id")
    rows = conn.execute(text(
        f"WITH c AS ({base}) SELECT c.*, d.km FROM c "
        "LEFT JOIN unnest(CAST(:dz AS integer[]), CAST(:dd AS float8[])) AS d(code, km) ON d.code = c.code_zone "
        f"WHERE {budget_ok} ORDER BY {ordre} LIMIT :limite"
    ), params).all()
    total, sans_prix = conn.execute(text(
        f"WITH c AS ({base}) SELECT count(*) FILTER (WHERE {budget_ok}), "
        "count(*) FILTER (WHERE c.prix_total IS NULL) FROM c"
    ), params).one()
    return [_ligne(r) for r in rows], int(total), int(sans_prix)


def liste_lots(conn: Connection, *, zone_id: int | None, orphelins: bool, gouv_id: int | None,
               etapes: list[int] | None, inclure_etapes_inconnues: bool, etapes_connues: list[int],
               numero: str | None, prix_exclus: list[int], limite: int, decalage: int
               ) -> tuple[list[LigneLot], int, dict[int | None, int]]:
    """Liste des lots pour l'espace admin (lecture seule) : page de lots, total, nombre par LOT_ETAPE.
    Mêmes colonnes que les outils : aucun champ interdit (promoteur, contrat, dossier, investisseur, projet)."""
    params = _params(zone=zone_id, orph=orphelins, gouv=gouv_id, etapes=etapes,
                     inconnues=inclure_etapes_inconnues, connues=etapes_connues,
                     num=f"%{numero.strip().lower()}%" if numero and numero.strip() else None,
                     prix_exclus=prix_exclus, n=min(limite, 100), o=decalage)
    filtre_lieu = """
      AND (CAST(:zone AS integer) IS NULL OR z.code_zone = CAST(:zone AS integer))
      AND (NOT CAST(:orph AS boolean) OR z.code_zone IS NULL)
      AND (CAST(:gouv AS integer) IS NULL OR z.gouv_id = CAST(:gouv AS integer))
      AND (CAST(:num AS text) IS NULL OR lower(l.lot_num) LIKE CAST(:num AS text))"""
    filtre_etape = """
      AND (CAST(:etapes AS integer[]) IS NULL OR e.etape = ANY(CAST(:etapes AS integer[]))
           OR (CAST(:inconnues AS boolean)
               AND (e.etape IS NULL OR NOT (e.etape = ANY(CAST(:connues AS integer[]))))))"""
    rows = conn.execute(text(_SELECT_LOT + " WHERE true" + filtre_lieu + filtre_etape +
                             " ORDER BY z.code_zone NULLS FIRST, l.lot_num, l.lot_id LIMIT :n OFFSET :o"), params).all()
    total = conn.execute(text("SELECT count(*)" + _FROM_LOT + " WHERE true" + filtre_lieu + filtre_etape),
                         params).scalar_one()
    par_etape = dict(conn.execute(text(
        "SELECT e.etape, count(*)" + _FROM_LOT + " WHERE true" + filtre_lieu + " GROUP BY 1 LIMIT 100"), params).all())
    return [_ligne(r) for r in rows], int(total), par_etape


def lots_pour_comparaison(conn) -> dict[int, dict]:
    """Tous les lots du dump (lot_id -> zone, numéro, étape, surface, prix AFI de la zone > 0), pour comparer un relevé
    de la carte publique (migration 0023). `conn` : connexion SQLAlchemy ou psycopg."""
    sql = ("SELECT l.lot_id, z.code_zone, l.lot_num, l.lot_etape, l.lot_sup_lotis, z.prixunitaire FROM afi.lots l "
           "LEFT JOIN afi.zones z ON z.code_zone::text = l.zone_id ORDER BY l.lot_id LIMIT 100000")
    rows = conn.execute(text(sql) if isinstance(conn, Connection) else sql).fetchall()
    return {r[0]: {"zone_id": r[1], "numero": r[2], "etape": r[3], "surface_m2": r[4],
                   "prix_dt_m2": r[5] if r[5] is not None and r[5] > 0 else None} for r in rows}


def lot_a_un_polygone(conn: Connection, zone_id_brut: str, numero: str | None) -> bool:
    if numero is None:
        return False
    return conn.execute(text(
        "SELECT EXISTS (SELECT 1 FROM afi.lots_kml WHERE zone_id = :z AND lot_num = :n LIMIT 1)"
    ), {"z": zone_id_brut, "n": numero}).scalar_one()


def documents_zone(conn: Connection, code_zone: int) -> list[dict]:
    rows = conn.execute(text(
        "SELECT id, type, fichier, nom_original FROM afi.zone_documents "
        "WHERE zone_id = :z ORDER BY type, id LIMIT 50"
    ), {"z": code_zone}).mappings().all()
    return [dict(r) for r in rows]


# ---------- Base de connaissances ----------

def connaissances(conn: Connection, ids: list[int]) -> dict[int, dict]:
    rows = conn.execute(text(
        "SELECT id, question, reponse, mots_cles, actif, updated_at FROM afi.chatbot_connaissances "
        "WHERE id = ANY(CAST(:ids AS bigint[])) ORDER BY id LIMIT 50"
    ), {"ids": ids}).mappings().all()
    return {r["id"]: dict(r) for r in rows}
