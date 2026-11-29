"""Module 1 — Error Detector : questions mal comprises, fréquentes ou mal notées.

Lit les signaux de la période (migration 0020) et les avis (0019), sans modèle de langage :
- vocabulaire non compris (signal non_reconnu) : on cherche dans la MÊME conversation, aux 3 messages suivants de
  l'investisseur, le concept qu'il a fini par obtenir en reformulant (service demandé à `demarche`, service reconnu
  par `services_afi`, secteur reconnu par `avantages` ou l'ontologie). C'est la preuve qui rattache l'expression
  à un concept ; sans reformulation réussie, rien n'est rattaché ;
- besoins non couverts (noter_besoin) : regroupés par proximité de sens (BGE-M3, cosinus ≥ seuil de regles.json) ;
- alertes « à revoir » : part d'avis négatifs par thème (premier outil appelé pour la question), au-delà du seuil,
  avec un nombre minimal de réponses notées.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import Connection, text

from app.processing.reference import normaliser


@dataclass
class Occurrence:
    signal_id: int
    message_id: int
    conversation_id: str
    personne: str
    expression: str
    concept: str | None = None


@dataclass
class GroupeVocabulaire:
    famille: str                      # service | secteur
    cle: str                          # expression normalisée
    expression: str
    occurrences: list[Occurrence] = field(default_factory=list)

    def par_concept(self) -> dict[str, list[Occurrence]]:
        d: dict[str, list[Occurrence]] = defaultdict(list)
        for o in self.occurrences:
            if o.concept:
                d[o.concept].append(o)
        return d


@dataclass
class GroupeBesoin:
    expression: str                   # question la plus fréquente du groupe
    occurrences: list[Occurrence] = field(default_factory=list)


@dataclass
class Alerte:
    theme: str
    notes: int
    negatifs: int

    @property
    def taux(self) -> float:
        return self.negatifs / self.notes if self.notes else 0.0


@dataclass
class Detection:
    vocabulaire: list[GroupeVocabulaire]
    besoins: list[GroupeBesoin]
    alertes: list[Alerte]
    signaux: int


def compter(occurrences: list[Occurrence]) -> tuple[int, int]:
    """(conversations distinctes, personnes distinctes)."""
    return len({o.conversation_id for o in occurrences}), len({o.personne for o in occurrences})


def _signaux(c: Connection, jours: int, types: tuple[str, ...], limite: int = 5000) -> list[dict]:
    return [dict(r) for r in c.execute(text(
        "SELECT id, message_id, conversation_id::text AS conversation_id, personne, type, expression, detail "
        "FROM assistant.apprentissage_signaux WHERE cree_le > now() - make_interval(days => :j) "
        "AND type = ANY(CAST(:t AS text[])) ORDER BY id DESC LIMIT :n"),
        {"j": int(jours), "t": list(types), "n": limite}).mappings()]


def _suivants(c: Connection, conversation_id: str, message_id: int) -> list[dict]:
    return [dict(r) for r in c.execute(text(
        "SELECT texte, outils FROM assistant.conversation_messages WHERE conversation_id = CAST(:i AS uuid) "
        "AND role = 'utilisateur' AND id > :m ORDER BY id LIMIT 3"), {"i": conversation_id, "m": message_id}).mappings()]


def service_reconnu(texte: str | None) -> str | None:
    """Service reconnu sans ambiguïté par services_afi (un seul candidat), sinon None."""
    from app.processing.schemas import ServicesAfiEntree
    from app.processing.services import services_afi

    if not texte:
        return None
    r = services_afi(ServicesAfiEntree(besoin=texte[:500]))
    return r.donnees.candidats[0].service.id if len(r.donnees.candidats) == 1 else None


def secteur_reconnu(texte: str | None) -> str | None:
    from app.semantique.ontologie import ontologie

    trouves = ontologie().secteurs_du_texte(texte) if texte else []
    return trouves[0] if len(trouves) == 1 else None


def concept_obtenu(famille: str, suivants: list[dict]) -> str | None:
    """Concept que l'investisseur a obtenu en reformulant (messages suivants de la même conversation)."""
    from app.semantique.ontologie import ontologie

    for m in suivants:
        for a in m.get("outils") or []:
            args = a.get("arguments") or {}
            if famille == "service":
                if a.get("outil") == "demarche" and args.get("service"):
                    return str(args["service"])
                if a.get("outil") == "services_afi" and (s := service_reconnu(args.get("besoin"))):
                    return s
            elif famille == "secteur" and a.get("outil") == "avantages":
                if args.get("secteur") in ontologie().secteurs:
                    return str(args["secteur"])
                if s := secteur_reconnu(" ".join(str(args[k]) for k in ("activite", "question") if args.get(k))):
                    return s
        trouve = service_reconnu(m["texte"]) if famille == "service" else secteur_reconnu(m["texte"])
        if trouve:
            return trouve
    return None


def _cosinus(a: list[float], b: list[float]) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0


def regrouper_besoins(occurrences: list[Occurrence], vecteurs: list[list[float]], seuil: float) -> list[GroupeBesoin]:
    """Regroupement glouton : chaque question rejoint le premier groupe dont la question de tête est assez proche."""
    tetes: list[tuple[list[float], GroupeBesoin]] = []
    for o, v in zip(occurrences, vecteurs):
        for vt, g in tetes:
            if _cosinus(v, vt) >= seuil:
                g.occurrences.append(o)
                break
        else:
            tetes.append((v, GroupeBesoin(expression=o.expression, occurrences=[o])))
    return [g for _, g in tetes]


def alertes(c: Connection, jours: int, min_notes: int, taux: float) -> list[Alerte]:
    lignes = c.execute(text(
        "SELECT a.valeur, COALESCE(u.outils -> 0 ->> 'outil', 'sans_outil') AS theme "
        "FROM assistant.avis_reponses a JOIN assistant.conversation_messages d ON d.id = a.message_id "
        "LEFT JOIN LATERAL (SELECT outils FROM assistant.conversation_messages u WHERE u.conversation_id = d.conversation_id "
        "  AND u.id < d.id AND u.role = 'utilisateur' ORDER BY u.id DESC LIMIT 1) u ON true "
        "WHERE a.modifie_le > now() - make_interval(days => :j) LIMIT 20000"), {"j": int(jours)}).all()
    par: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for valeur, theme in lignes:
        par[theme][0] += 1
        par[theme][1] += valeur == -1
    res = [Alerte(t, n, neg) for t, (n, neg) in par.items() if n >= min_notes and neg / n >= taux]
    return sorted(res, key=lambda a: -a.taux)


def detecter(c: Connection, p: dict[str, float], encoder=None, seuil_groupe: float = 0.85) -> Detection:
    jours = int(p["fenetre_jours"])
    vocab: dict[tuple[str, str], GroupeVocabulaire] = {}
    signaux = _signaux(c, jours, ("non_reconnu",))
    for s in signaux:
        famille = (s["detail"] or {}).get("famille")
        cle = normaliser(s["expression"])
        if famille not in ("service", "secteur") or not cle:
            continue
        g = vocab.setdefault((famille, cle), GroupeVocabulaire(famille, cle, s["expression"]))
        g.occurrences.append(Occurrence(s["id"], s["message_id"], s["conversation_id"], s["personne"], s["expression"],
                                        concept_obtenu(famille, _suivants(c, s["conversation_id"], s["message_id"]))))
    besoins_sig = _signaux(c, jours, ("besoin_non_couvert",), limite=200)
    occ = [Occurrence(s["id"], s["message_id"], s["conversation_id"], s["personne"], s["expression"])
           for s in besoins_sig]
    besoins: list[GroupeBesoin] = []
    if occ and encoder is not None:
        vecteurs = [v.dense for v in encoder.passages([o.expression for o in occ])]
        besoins = regrouper_besoins(occ, vecteurs, seuil_groupe)
    return Detection(vocabulaire=list(vocab.values()), besoins=besoins,
                     alertes=alertes(c, jours, int(p["alerte_min_notes"]), float(p["alerte_taux_negatif"])),
                     signaux=len(signaux) + len(besoins_sig))
