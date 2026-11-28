"""Dossier de stockage : copie sans toucher aux originaux, empreintes vérifiées, base à jour."""
import pytest

from app.sources import stockage as st


def _element(source, chemin="documents/1/v1/a.pdf"):
    return st.Element(source, chemin, 1, 1, "original")


def test_copie_verifiee_et_relancable(tmp_path):
    source = tmp_path / "a.pdf"
    source.write_bytes(b"%PDF contenu")
    dest = tmp_path / "stockage"
    sha, taille, copie = st.copier(_element(source), dest, appliquer=True)
    cible = dest / "documents/1/v1/a.pdf"
    assert copie and taille == 12 and cible.read_bytes() == source.read_bytes() and sha == st.sha256_fichier(cible)
    assert source.read_bytes() == b"%PDF contenu"                        # original intact
    assert st.copier(_element(source), dest, appliquer=True)[2] is False  # relance : rien de recopié
    assert not list(dest.rglob("*.partiel"))


def test_controle_sans_appliquer_n_ecrit_rien(tmp_path):
    source = tmp_path / "a.pdf"
    source.write_bytes(b"x")
    assert st.copier(_element(source), tmp_path / "stockage", appliquer=False)[2] is True
    assert not (tmp_path / "stockage").exists()


def test_un_fichier_different_n_est_jamais_ecrase(tmp_path):
    source = tmp_path / "a.pdf"
    source.write_bytes(b"nouveau")
    cible = tmp_path / "stockage/documents/1/v1/a.pdf"
    cible.parent.mkdir(parents=True)
    cible.write_bytes(b"ancien")
    with pytest.raises(ValueError):
        st.copier(_element(source), tmp_path / "stockage", appliquer=True)
    assert cible.read_bytes() == b"ancien"


def test_empreinte_differente_refusee_et_autres_fichiers_gardes(tmp_path):
    services = tmp_path / "services"
    docs = services / "data" / "documents"
    docs.mkdir(parents=True)
    (docs / "fiche.md").write_text("modifié depuis l'import", encoding="utf-8")
    (docs / "NOTE.md").write_text("note", encoding="utf-8")
    e = st.Emplacements(projet=tmp_path, paquet=tmp_path / "p", cahiers_pdf=tmp_path / "c",
                        organismes=tmp_path / "o", services=services)
    r = st.Rapport(appliquer=False)
    versions = [{"version_id": 5, "document_id": 7, "type": "fiche_service", "sha256": "0" * 64,
                 "original_path": "services/data/documents/fiche.md", "url": None, "rang": 1}]
    elements = st.planifier(versions, e, r)
    assert not r.ok and "empreinte différente" in r.erreurs[0]
    # rien n'est ignoré : les fichiers sans document sont listés à part
    assert {x.chemin for x in elements} == {"non_rattaches/services/data/documents/NOTE.md",
                                            "non_rattaches/services/data/documents/fiche.md"}


# ---------- état réel après scripts.ranger_fichiers --appliquer ----------

@pytest.fixture
def lignes(base_disponible):
    from sqlalchemy import text
    from app.db import get_engine
    with get_engine().connect() as c:
        rows = c.execute(text("SELECT f.document_id, f.version_id, f.role, f.chemin, f.sha256, f.taille, d.type "
                              "FROM assistant.fichiers f LEFT JOIN assistant.documents d ON d.id = f.document_id "
                              "ORDER BY f.id LIMIT 100000")).mappings().all()
    if not rows or not st.dossier_stockage().is_dir():
        pytest.skip("fichiers pas encore rangés (scripts.ranger_fichiers --appliquer)")
    return [dict(r) for r in rows]


def test_chaque_fichier_note_existe_avec_la_bonne_empreinte(lignes):
    for l in lignes:
        f = st.dossier_stockage() / l["chemin"]
        assert f.is_file() and f.stat().st_size == l["taille"] and st.sha256_fichier(f) == l["sha256"], l["chemin"]


def test_chaque_cahier_a_son_pdf_et_son_texte(lignes):
    par_doc: dict[int, set[str]] = {}
    for l in lignes:
        if l["type"] == "cahier_charges":
            par_doc.setdefault(l["document_id"], set()).add((l["role"], l["chemin"].rsplit(".", 1)[1]))
    assert len(par_doc) == 23
    assert all(v == {("original", "pdf"), ("texte", "md")} for v in par_doc.values())


def test_aucun_contenu_a_donnees_personnelles(lignes):
    # PDF des accompagnateurs APIA : « lien seul », jamais stocké
    assert not [l for l in lignes if "liste-des-ac" in l["chemin"].lower()]
