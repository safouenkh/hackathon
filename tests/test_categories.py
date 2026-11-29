"""Catégories de documents (migration 0008) : les outils lisent les documents des catégories que l'admin relie
à chaque outil. Les valeurs attendues viennent d'une requête SQL indépendante (type d'origine du document)."""
import pytest

from app.db import get_engine
from app.repositories import documents as repo_docs

pytestmark = pytest.mark.usefixtures("base_disponible")

# Classement de départ (migration 0008) : chaque outil lit les documents qu'il lisait avant, par type.
AVANT = {"avantages": "page_organisme", "connaissances_afi": "fiche_afi",
         "demarches_administratives": "fiche_sicad", "regles_zone": "cahier_charges"}


def _ids_du_type(c, type_document):
    from sqlalchemy import text
    return [r[0] for r in c.execute(text("SELECT id FROM assistant.documents WHERE type = :t AND actif ORDER BY id LIMIT 5000"),
                                    {"t": type_document}).all()]


@pytest.mark.parametrize("outil,type_document", AVANT.items())
def test_chaque_outil_lit_les_memes_documents_qu_avant(outil, type_document):
    with get_engine().connect() as c:
        assert repo_docs.documents_des_outils(c, [outil]) == _ids_du_type(c, type_document)


def test_outil_sans_categorie_ne_lit_rien():
    with get_engine().connect() as c:
        assert repo_docs.documents_des_outils(c, ["outil_inconnu"]) == []


def test_formulaires_classes_mais_non_cherches():
    """Les formulaires sont rangés dans leur catégorie, sans être mélangés aux passages cherchés par les outils."""
    from sqlalchemy import text
    with get_engine().connect() as c:
        formulaires = c.execute(text(
            "SELECT dc.document_id FROM assistant.document_categories dc JOIN assistant.categories k "
            "ON k.id = dc.categorie_id WHERE k.code = 'formulaires' ORDER BY 1 LIMIT 50")).scalars().all()
        assert formulaires == _ids_du_type(c, "formulaire")
        indexes = {p["document_id"] for p in repo_docs.passages_a_indexer(c)}
    assert not indexes & set(formulaires)


def test_index_contient_seulement_les_categories_des_outils():
    from sqlalchemy import text
    with get_engine().connect() as c:
        attendus = set(c.execute(text(
            "SELECT DISTINCT dv.document_id FROM assistant.document_chunks k "
            "JOIN assistant.document_versions dv ON dv.id = k.version_id JOIN assistant.documents d "
            "ON d.id = dv.document_id WHERE d.type = ANY(CAST(:t AS text[])) LIMIT 5000"),
            {"t": list(AVANT.values())}).scalars().all())
        assert {p["document_id"] for p in repo_docs.passages_a_indexer(c)} == attendus


def _capture(monkeypatch):
    from app.semantique import passages
    appels = []
    monkeypatch.setattr(passages, "rechercher", lambda *a, **k: appels.append(k) or [])
    return appels


@pytest.mark.parametrize("module,classe,args,outil", [
    ("app.processing.avantages", "SourcePassagesOrganismes", ("prime", ["APIA"]), "avantages"),
    ("app.processing.connaissances_afi", "SourceFichesAfi", ("missions", 3), "connaissances_afi"),
    ("app.processing.demarches_admin", "SourceFichesSicad", ("importer", None, 3), "demarches_administratives"),
])
def test_les_sources_filtrent_par_categorie_et_plus_par_type(monkeypatch, module, classe, args, outil):
    import importlib
    appels = _capture(monkeypatch)
    importlib.import_module(module).__dict__[classe](client=object(), enc=object(), collection="x").rechercher(*args)
    with get_engine().connect() as c:
        assert appels[0]["document_ids"] == repo_docs.documents_des_outils(c, [outil])
    assert "types_document" not in appels[0]


def test_sicad_garde_seulement_les_documents_permis(monkeypatch):
    from app.processing.demarches_admin import SourceFichesSicad
    appels = _capture(monkeypatch)
    with get_engine().connect() as c:
        un_permis = repo_docs.documents_des_outils(c, ["demarches_administratives"])[0]
        un_formulaire = _ids_du_type(c, "formulaire")[0]
    SourceFichesSicad(client=object(), enc=object(), collection="x").rechercher("q", [un_permis, un_formulaire], 3)
    assert appels[0]["document_ids"] == [un_permis]


# ---------- lieu de dépôt saisi par l'admin (élément `depot`) ----------

def _el(i, type_, texte, ordre=0, a_verifier=False):
    from app.processing.schemas import ElementDemarche
    return ElementDemarche(id=i, type=type_, groupe=None, ordre=ordre, texte=texte, a_verifier=a_verifier,
                           note_verification="à confirmer" if a_verifier else None)


def test_lieux_saisis_par_l_admin_dans_l_ordre_puis_ceux_de_la_fiche():
    from app.processing.services import _lieu_depot
    from app.semantique.ontologie import ontologie
    racines = [_el(1, "etape", "Dépôt de la demande au bureau d'ordre central de l'agence."),
               _el(2, "depot", "2. Au gouvernorat de la zone.", ordre=2),
               _el(3, "depot", "1. À l'AFI.", ordre=1),
               _el(4, "depot", "Lieu douteux.", ordre=3, a_verifier=True)]
    lieux = _lieu_depot(racines, ontologie())
    assert lieux[:2] == ["1. À l'AFI.", "2. Au gouvernorat de la zone."]
    assert "Lieu douteux." not in lieux
    assert lieux[2:] == ["Dépôt de la demande au bureau d'ordre central de l'agence."]
