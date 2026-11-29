"""Lecture OCR des PDF scannés (migration 0022) : faux moteur Docling, vraie base ; rien n'est lu sur le réseau."""
import math
import types
import uuid

import psycopg
import pytest

from app.config import get_settings
from app.sources import ocr


class _Page:
    pass


class _FauxConv:
    """Même interface que docling DocumentConverter : convert(...).document.export_to_markdown(page_no=…)."""

    def __init__(self, pages, scores):
        self.pages, self.scores, self.appels = pages, scores, []

    def convert(self, chemin, page_range=None):
        self.appels.append((chemin, page_range))
        textes = self.pages
        doc = types.SimpleNamespace(pages={i: _Page() for i in range(1, len(textes) + 1)},
                                    export_to_markdown=lambda page_no: textes[page_no - 1])
        conf = types.SimpleNamespace(pages={i: types.SimpleNamespace(ocr_score=s) for i, s in enumerate(self.scores)})
        return types.SimpleNamespace(document=doc, confidence=conf)


ARTICLE = ("## Article 10 - Hauteur des constructions\n\nLa hauteur maximale des bâtiments industriels est fixée à "
           "douze mètres, sauf pour les installations techniques nécessaires à l'activité.")


PAGE_FLOUE = ("## Article 11 - Clôtures\n\nLes clôtures sont réalisées en maçonnerie de deux mètres de hauteur "
              "au plus, doublées d'une haie vive.")


def test_assembler_reperes_de_page_et_pages_a_verifier():
    texte, faibles, moyen = ocr.assembler({1: ARTICLE, 2: "§ .", 3: ARTICLE}, {1: 0.95, 2: None, 3: 0.42})
    assert "<!-- page 1 -->" in texte and "<!-- page 3 -->" in texte
    assert faibles == [2, 3]                       # page presque vide ; score OCR bas
    assert math.isclose(moyen, (0.95 + 0.42) / 2)
    texte, _, _ = ocr.assembler({1: "<!-- image -->\n\n" + ARTICLE}, {1: 0.9})
    assert "<!-- image -->" not in texte and texte.startswith("<!-- page 1 -->")


def test_lire_avec_un_faux_moteur_et_langue_controlee(tmp_path):
    conv = _FauxConv([ARTICLE, ARTICLE], [0.97, float("nan")])
    lu = ocr.lire(tmp_path / "x.pdf", "fr", conv=conv, pages_max=50)
    assert lu.pages == 2 and lu.pages_a_verifier == [] and lu.moteur.startswith("Docling")
    assert conv.appels == [(str(tmp_path / "x.pdf"), (1, 50))]
    with pytest.raises(ValueError):
        ocr.lire(tmp_path / "x.pdf", "de", conv=conv)


# ---------- file de lectures : vraie base, document créé puis supprimé ----------

@pytest.fixture
def pdf_scanne(base_disponible, tmp_path, monkeypatch):
    from app.sources import stockage
    monkeypatch.setattr(stockage, "dossier_stockage", lambda: tmp_path)
    monkeypatch.setattr(ocr, "chemin_verrou", lambda: tmp_path / "ocr.verrou")
    (tmp_path / "documents").mkdir()
    (tmp_path / "documents" / "scan.pdf").write_bytes(b"%PDF-1.4 faux scan")
    with psycopg.connect(get_settings().conninfo(admin=True), autocommit=True) as c:
        src = c.execute("INSERT INTO assistant.sources (organisation, title, ingestion_mode) VALUES ('AFI', 'test OCR', "
                        "'manuel') RETURNING id").fetchone()[0]
        did = c.execute("INSERT INTO assistant.documents (source_id, cle, title, type) VALUES (%s, %s, 'Scan', 'test_ocr') "
                        "RETURNING id", (src, f"test/ocr/{uuid.uuid4().hex}")).fetchone()[0]
        vid = c.execute("INSERT INTO assistant.document_versions (document_id, sha256, media_type) VALUES (%s, %s, "
                        "'application/pdf') RETURNING id", (did, uuid.uuid4().hex * 2)).fetchone()[0]
        c.execute("INSERT INTO assistant.fichiers (document_id, version_id, role, chemin, nom_origine, media_type, taille, "
                  "sha256, ajoute_par) VALUES (%s, %s, 'original', %s, 'scan.pdf', 'application/pdf', 18, %s, 'test')",
                  (did, vid, f"documents/scan-{uuid.uuid4().hex}.pdf", "b" * 64))
        chemin = c.execute("SELECT chemin FROM assistant.fichiers WHERE version_id = %s", (vid,)).fetchone()[0]
        (tmp_path / chemin).write_bytes(b"%PDF-1.4 faux scan")
        yield {"c": c, "document_id": did, "version_id": vid}
        c.execute("DELETE FROM assistant.journal_admin WHERE objet = 'document' AND objet_id = %s", (str(did),))
        c.execute("DELETE FROM assistant.document_chunks WHERE version_id = %s", (vid,))
        c.execute("DELETE FROM assistant.lectures_ocr WHERE document_id = %s", (did,))
        c.execute("DELETE FROM assistant.fichiers WHERE document_id = %s", (did,))
        c.execute("DELETE FROM assistant.document_versions WHERE id = %s", (vid,))
        c.execute("DELETE FROM assistant.documents WHERE id = %s", (did,))
        c.execute("DELETE FROM assistant.sources WHERE id = %s", (src,))


def test_file_ocr_remplit_la_version_et_marque_les_pages_peu_lisibles(pdf_scanne):
    from scripts import lire_ocr
    c, did, vid = pdf_scanne["c"], pdf_scanne["document_id"], pdf_scanne["version_id"]
    c.execute("INSERT INTO assistant.lectures_ocr (document_id, version_id, langue, demande_par) VALUES (%s, %s, 'fr', 'admin')",
              (did, vid))
    bilans = lire_ocr.traiter_file("test", conv=_FauxConv([ARTICLE, PAGE_FLOUE], [0.96, 0.35]))
    assert bilans == [{"lecture": bilans[0]["lecture"], "ok": True, "pages": 2, "passages": bilans[0]["passages"],
                       "pages_a_verifier": [2]}]
    texte, prov = c.execute("SELECT full_text, content_provenance FROM assistant.document_versions WHERE id = %s",
                            (vid,)).fetchone()
    assert "<!-- page 1 -->" in texte and "douze mètres" in texte and "OCR" in prov and "non relu" in prov
    passages = c.execute("SELECT page_from, a_verifier, raisons_verification FROM assistant.document_chunks "
                         "WHERE version_id = %s ORDER BY ordinal", (vid,)).fetchall()
    assert any(p == 1 and not av for p, av, _ in passages)
    assert all(av and "ocr_page_peu_lisible" in r for p, av, r in passages if p == 2)
    statut, faibles = c.execute("SELECT statut, pages_a_verifier FROM assistant.lectures_ocr WHERE version_id = %s",
                                (vid,)).fetchone()
    assert statut == "termine" and faibles == [2]
    # Le texte existe : une nouvelle lecture est refusée (on ne remplace jamais un texte)
    c.execute("INSERT INTO assistant.lectures_ocr (document_id, version_id, langue, demande_par) VALUES (%s, %s, 'ar', 'admin')",
              (did, vid))
    assert lire_ocr.traiter_file("test", conv=_FauxConv([ARTICLE], [0.9]))[0]["erreur"] == "texte_deja_present"


def test_file_ocr_echec_note_et_verrou(pdf_scanne):
    from scripts import lire_ocr
    c, did, vid = pdf_scanne["c"], pdf_scanne["document_id"], pdf_scanne["version_id"]
    c.execute("INSERT INTO assistant.lectures_ocr (document_id, version_id, langue, demande_par) VALUES (%s, %s, 'fr', 'admin')",
              (did, vid))
    assert lire_ocr.traiter_file("test", conv=_FauxConv(["", " "], [None, None]))[0]["erreur"] == "aucun_texte_lu"
    assert c.execute("SELECT statut, erreur FROM assistant.lectures_ocr WHERE version_id = %s", (vid,)).fetchone() == \
        ("echec", "aucun_texte_lu")
    ocr.chemin_verrou().touch()                       # un autre passage tourne : refus, rien n'est pris
    assert lire_ocr.traiter_file("test") == [{"refus": "ocr_en_cours"}]
