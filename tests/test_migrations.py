"""Tests des migrations du schéma `assistant`, sur une base jetable.

Chaque session crée une base temporaire dans le même serveur PostgreSQL, y applique les
migrations, puis la supprime : la base `dalila` n'est jamais touchée.
"""
import uuid
from pathlib import Path

import psycopg
import pytest

from scripts import migrer

TABLES = {
    "sources", "documents", "document_versions", "ingestion_runs", "services", "parcours",
    "parcours_versions", "parcours_elements", "formulaires", "formulaire_variantes",
    "formulaire_champs", "formulaire_champ_libelles", "parcours_formulaires", "schema_migrations",
    "formulaire_sections", "formulaire_section_libelles", "formulaire_mentions", "demandes", "demande_contacts",
    "besoins_non_couverts", "document_chunks", "zone_complements", "regles_orientation", "demarches_externes", "fichiers",
    "categories", "document_categories", "admin_comptes", "admin_sessions", "journal_admin", "parametres",
    "liens_organismes", "regimes_juridiques", "decisions_passages",
    "promoteurs", "promoteur_sessions", "visiteurs", "conversations", "conversation_messages", "entretien_questions", "conversation_fiches",
    "avis_reponses", "apprentissage_parametres", "apprentissage_signaux", "apprentissage_candidats",
    "apprentissage_synonymes", "apprentissage_journal", "lectures_ocr",
    "releves_carte", "carte_zones", "carte_lots", "simulation_appels", "simulation_formulaires",
}


@pytest.fixture(scope="module")
def migree(base_jetable):
    faits = migrer.appliquer(base_jetable, role_backend=None)
    assert faits == [m.chemin.name for m in migrer.lister()]
    return base_jetable


@pytest.fixture
def conn(migree):
    """Connexion dont tout est annulé à la fin du test."""
    with psycopg.connect(migree) as c:
        yield c
        c.rollback()


def _version(conn, statut="brouillon", parcours_code=None):
    sid = conn.execute("INSERT INTO assistant.services (code, nom, ordre) VALUES (%s, 'S', 1) RETURNING id",
                       (f"s_{uuid.uuid4().hex[:8]}",)).fetchone()[0]
    pid = conn.execute("INSERT INTO assistant.parcours (service_id, code, titre, ordre) VALUES (%s, %s, 'P', 1) "
                       "RETURNING id", (sid, parcours_code or f"p-{uuid.uuid4().hex[:8]}")).fetchone()[0]
    vid = conn.execute("INSERT INTO assistant.parcours_versions (parcours_id, numero, origine, cree_par) "
                       "VALUES (%s, 1, 'admin', 'test') RETURNING id", (pid,)).fetchone()[0]
    if statut == "publie":
        _publier(conn, vid)
    return pid, vid


def _publier(conn, vid):
    conn.execute("UPDATE assistant.parcours_versions SET statut = 'publie', publie_par = 'test', "
                 "publie_le = now() WHERE id = %s", (vid,))


def _element(conn, vid, **kw):
    champs = {"type": "etape", "ordre": 1, "texte": "Dépôt de la demande", "texte_source": "Dépôt de la demande"} | kw
    cols = ", ".join(champs)
    marques = ", ".join(["%s"] * len(champs))
    return conn.execute(f"INSERT INTO assistant.parcours_elements (version_id, {cols}) VALUES (%s, {marques}) "
                        "RETURNING id", (vid, *champs.values())).fetchone()[0]


# ---------- Application des migrations ----------

def test_tables_creees_et_aucune_dans_afi(migree):
    with psycopg.connect(migree) as c:
        tables = {r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'assistant'")}
        assert tables == TABLES
        assert c.execute("SELECT count(*) FROM pg_namespace WHERE nspname = 'afi'").fetchone()[0] == 0


def test_aucune_cle_etrangere_vers_afi(migree):
    with psycopg.connect(migree) as c:
        cibles = {r[0] for r in c.execute(
            "SELECT DISTINCT n.nspname FROM pg_constraint k JOIN pg_class t ON t.oid = k.confrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace WHERE k.contype = 'f'")}
    assert cibles == {"assistant"}


def test_reapplication_ne_fait_rien(migree):
    assert migrer.appliquer(migree, role_backend=None) == []


def test_migration_modifiee_bloque(migree):
    with psycopg.connect(migree) as c:
        c.execute("UPDATE assistant.schema_migrations SET sha256 = repeat('0', 64) WHERE version = '0001'")
        with pytest.raises(migrer.MigrationModifiee):
            migrer.en_attente(c, migrer.lister())
        c.rollback()


def test_nom_de_migration_invalide_refuse(tmp_path: Path):
    (tmp_path / "1_sans_numero.sql").write_text("SELECT 1", encoding="utf-8")
    with pytest.raises(ValueError):
        migrer.lister(tmp_path)


# ---------- Versions des parcours ----------

def test_une_seule_version_publiee_par_parcours(conn):
    pid, _ = _version(conn, "publie")
    v2 = conn.execute("INSERT INTO assistant.parcours_versions (parcours_id, numero, origine, cree_par) "
                      "VALUES (%s, 2, 'admin', 'test') RETURNING id", (pid,)).fetchone()[0]
    with pytest.raises(psycopg.errors.UniqueViolation):
        _publier(conn, v2)


def test_publier_une_nouvelle_version_apres_archivage(conn):
    pid, v1 = _version(conn, "publie")
    v2 = conn.execute("INSERT INTO assistant.parcours_versions (parcours_id, numero, origine, cree_par) "
                      "VALUES (%s, 2, 'admin', 'test') RETURNING id", (pid,)).fetchone()[0]
    conn.execute("UPDATE assistant.parcours_versions SET statut = 'archive' WHERE id = %s", (v1,))
    _publier(conn, v2)
    statuts = dict(conn.execute("SELECT numero, statut FROM assistant.parcours_versions WHERE parcours_id = %s",
                                (pid,)).fetchall())
    assert statuts == {1: "archive", 2: "publie"}


def test_publication_exige_auteur_et_date(conn):
    _, vid = _version(conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("UPDATE assistant.parcours_versions SET statut = 'publie' WHERE id = %s", (vid,))


def test_import_exige_une_source(conn):
    pid, _ = _version(conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO assistant.parcours_versions (parcours_id, numero, origine, cree_par) "
                     "VALUES (%s, 2, 'import', 'test')", (pid,))


@pytest.mark.parametrize("requete", [
    "UPDATE assistant.parcours_elements SET texte = 'autre' WHERE id = %(e)s",
    "DELETE FROM assistant.parcours_elements WHERE id = %(e)s",
    "INSERT INTO assistant.parcours_elements (version_id, type, ordre, texte) VALUES (%(v)s, 'etape', 9, 'x')",
    "UPDATE assistant.parcours_versions SET note = 'x' WHERE id = %(v)s",
    "DELETE FROM assistant.parcours_versions WHERE id = %(v)s",
])
def test_version_publiee_figee(conn, requete):
    _, vid = _version(conn)
    eid = _element(conn, vid)
    _publier(conn, vid)
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute(requete, {"e": eid, "v": vid})


def test_version_archivee_figee(conn):
    _, vid = _version(conn, "publie")
    conn.execute("UPDATE assistant.parcours_versions SET statut = 'archive' WHERE id = %s", (vid,))
    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE assistant.parcours_versions SET statut = 'publie' WHERE id = %s", (vid,))


def test_brouillon_modifiable_et_supprimable(conn):
    _, vid = _version(conn)
    eid = _element(conn, vid)
    conn.execute("UPDATE assistant.parcours_elements SET texte = 'Dépôt (corrigé)' WHERE id = %s", (eid,))
    conn.execute("DELETE FROM assistant.parcours_versions WHERE id = %s", (vid,))
    assert conn.execute("SELECT count(*) FROM assistant.parcours_elements WHERE id = %s", (eid,)).fetchone()[0] == 0


# ---------- Éléments ----------

def test_modification_admin_detectee(conn):
    _, vid = _version(conn)
    e1 = _element(conn, vid, ordre=1)
    e2 = _element(conn, vid, ordre=2, texte="Texte corrigé")
    e3 = _element(conn, vid, ordre=3, texte_source=None, texte="Ajouté par l'admin")
    marque = dict(conn.execute("SELECT id, modifie_par_admin FROM assistant.parcours_elements WHERE version_id = %s",
                               (vid,)).fetchall())
    assert marque == {e1: False, e2: True, e3: True}


def test_montant_reserve_aux_frais(conn):
    _, vid = _version(conn)
    _element(conn, vid, type="frais", montant_dt=15, unite_montant="par copie", texte="15 dinars par copie")
    with pytest.raises(psycopg.errors.CheckViolation):
        _element(conn, vid, type="etape", ordre=2, montant_dt=50)


def test_point_a_verifier_exige_une_note(conn):
    _, vid = _version(conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        _element(conn, vid, a_verifier=True)


def test_sous_element_dans_la_meme_version(conn):
    _, v1 = _version(conn)
    _, v2 = _version(conn)
    parent = _element(conn, v1, type="condition")
    _element(conn, v1, type="condition", ordre=1, parent_id=parent)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _element(conn, v2, type="condition", ordre=1, parent_id=parent)


def test_doublon_de_position_refuse(conn):
    _, vid = _version(conn)
    _element(conn, vid, ordre=1)
    with pytest.raises(psycopg.errors.UniqueViolation):
        _element(conn, vid, ordre=1)


# ---------- Formulaires et provenance ----------

def test_categorie_de_donnee_controlee(conn):
    fid = conn.execute("INSERT INTO assistant.formulaires (code, titre) VALUES ('demande_test', 'T') "
                       "RETURNING id").fetchone()[0]
    conn.execute("INSERT INTO assistant.formulaire_champs (formulaire_id, code, ordre, type, categorie_donnee) "
                 "VALUES (%s, 'cin', 1, 'texte', 'non_enregistre')", (fid,))
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO assistant.formulaire_champs (formulaire_id, code, ordre, type, categorie_donnee) "
                     "VALUES (%s, 'x', 2, 'texte', 'libre')", (fid,))


def test_choix_obligatoires_pour_un_champ_a_choix(conn):
    fid = conn.execute("INSERT INTO assistant.formulaires (code, titre) VALUES ('demande_test2', 'T') "
                       "RETURNING id").fetchone()[0]
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO assistant.formulaire_champs (formulaire_id, code, ordre, type, categorie_donnee) "
                     "VALUES (%s, 'nature', 1, 'choix_unique', 'projet')", (fid,))


def test_empreinte_sha256_controlee(conn):
    src = conn.execute("INSERT INTO assistant.sources (organisation, title, ingestion_mode) "
                       "VALUES ('AFI', 'Nos services', 'manuel') RETURNING id").fetchone()[0]
    doc = conn.execute("INSERT INTO assistant.documents (source_id, cle, title, type) "
                       "VALUES (%s, 'services/test/fr.md', 'T', 'fiche_service') RETURNING id", (src,)).fetchone()[0]
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO assistant.document_versions (document_id, sha256, media_type) "
                     "VALUES (%s, 'pas-un-hash', 'text/markdown')", (doc,))


def test_role_lecture_lit_sans_ecrire(conn):
    conn.execute("SET ROLE assistant_lecture")
    assert conn.execute("SELECT count(*) FROM assistant.services").fetchone()[0] >= 0
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("INSERT INTO assistant.services (code, nom, ordre) VALUES ('x', 'x', 1)")
    conn.rollback()
    conn.execute("SET ROLE assistant_lecture")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT count(*) FROM assistant.ingestion_runs")


# ---------- 0008 : catégories ----------

def test_categories_de_depart_et_outils(conn):
    lignes = dict(conn.execute("SELECT code, outils FROM assistant.categories").fetchall())
    assert lignes["formulaires"] == [] and lignes["avantages"] == ["avantages"]
    assert lignes["informations_afi"] == ["connaissances_afi"]


def test_categorie_code_controle(conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO assistant.categories (code, nom, cree_par) VALUES ('Pas Un Code', 'X', 't')")


def test_un_document_a_plusieurs_categories_sans_doublon(conn):
    src = conn.execute("INSERT INTO assistant.sources (organisation, title, ingestion_mode) "
                       "VALUES ('AFI', 'F', 'manuel') RETURNING id").fetchone()[0]
    doc = conn.execute("INSERT INTO assistant.documents (source_id, cle, title, type) "
                       "VALUES (%s, 'f/test.pdf', 'F', 'formulaire') RETURNING id", (src,)).fetchone()[0]
    for code in ("formulaires", "services_afi"):
        conn.execute("INSERT INTO assistant.document_categories (document_id, categorie_id, ajoute_par) "
                     "SELECT %s, id, 't' FROM assistant.categories WHERE code = %s", (doc, code))
    assert conn.execute("SELECT count(*) FROM assistant.document_categories WHERE document_id = %s",
                        (doc,)).fetchone()[0] == 2
    with pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute("INSERT INTO assistant.document_categories (document_id, categorie_id, ajoute_par) "
                     "SELECT %s, id, 't' FROM assistant.categories WHERE code = 'formulaires'", (doc,))


def test_element_depot_accepte(conn):
    _, vid = _version(conn)
    _element(conn, vid, type="depot", ordre=1, texte="Au gouvernorat de la zone", texte_source=None)
    with pytest.raises(psycopg.errors.CheckViolation):
        _element(conn, vid, type="inconnu", ordre=2)


def test_role_lecture_lit_les_categories(conn):
    conn.execute("SET ROLE assistant_lecture")
    assert conn.execute("SELECT count(*) FROM assistant.categories").fetchone()[0] == 7
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("INSERT INTO assistant.categories (code, nom, cree_par) VALUES ('x_y', 'x', 't')")


# ---------- 0009 : espace admin ----------

def test_mot_de_passe_en_clair_refuse(conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO assistant.admin_comptes (identifiant, nom_affiche, mot_de_passe) "
                     "VALUES ('test-clair', 'T', 'motdepasse')")


def test_parametre_moteur_controle(conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO assistant.parametres (cle, valeur, modifie_par) VALUES ('llm_moteur', 'autre', 't')")
    conn.rollback()
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO assistant.parametres (cle, valeur, modifie_par) VALUES ('cle_inconnue', 'x', 't')")


def test_role_gestion_journal_en_ajout_seul(conn):
    conn.execute("SET ROLE assistant_gestion")
    conn.execute("INSERT INTO assistant.journal_admin (compte, action, objet) VALUES ('t', 'creer', 'categorie')")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("DELETE FROM assistant.journal_admin")
    conn.rollback()
    conn.execute("SET ROLE assistant_gestion")      # 0014 : contact consenti lisible par l'AFI, jamais modifiable
    conn.execute("SELECT valeurs FROM assistant.demande_contacts LIMIT 1").fetchall()
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("UPDATE assistant.demande_contacts SET valeurs = valeurs")
    conn.rollback()
    conn.execute("SET ROLE assistant_gestion")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("INSERT INTO assistant.admin_comptes (identifiant, nom_affiche, mot_de_passe) VALUES "
                     "('x-y-z', 'X', 'scrypt$1$1$1$' || repeat('a', 32) || '$' || repeat('b', 128))")


# ---------- 0015 : bulle du site (comptes promoteurs, conversations) ----------

def test_0015_admin_ne_lit_pas_le_mot_de_passe_et_backend_ne_desactive_pas(conn):
    conn.execute("SET ROLE assistant_gestion")
    conn.execute("SELECT id, email, actif FROM assistant.promoteurs LIMIT 1").fetchall()
    conn.execute("SELECT texte FROM assistant.conversation_messages LIMIT 1").fetchall()
    for requete in ("SELECT mot_de_passe FROM assistant.promoteurs LIMIT 1",
                    "DELETE FROM assistant.conversations",
                    "UPDATE assistant.conversation_messages SET texte = 'x'"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(requete)
        conn.rollback()
        conn.execute("SET ROLE assistant_gestion")
    conn.rollback()
    conn.execute("SET ROLE assistant_ecriture")
    for requete in ("UPDATE assistant.promoteurs SET actif = true",
                    "UPDATE assistant.conversation_messages SET texte = 'x'",
                    "SELECT count(*) FROM assistant.journal_admin"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(requete)
        conn.rollback()
        conn.execute("SET ROLE assistant_ecriture")


def test_0015_mot_de_passe_jamais_en_clair_et_proprietaire_obligatoire(conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO assistant.promoteurs (email, mot_de_passe, accord_version) "
                     "VALUES ('a@b.tn', 'motdepasse-en-clair', 'v1')")
    conn.rollback()
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("INSERT INTO assistant.conversations (titre) VALUES ('sans propriétaire')")
    conn.rollback()


# ---------- 0016 : demandes des promoteurs, suivi « consultée » ----------

def test_0016_promoteur_lit_sa_liste_sans_contenu_et_admin_marque_seulement_la_consultation(conn):
    conn.execute("SET ROLE assistant_ecriture")
    conn.execute("SELECT id, reference, parcours_id, envoyee_le, consultee_le FROM assistant.demandes "
                 "WHERE promoteur_id = 1 LIMIT 5").fetchall()
    for requete in ("SELECT valeurs FROM assistant.demandes LIMIT 1",
                    "SELECT consultee_par FROM assistant.demandes LIMIT 1",
                    "UPDATE assistant.demandes SET consultee_le = now(), consultee_par = 'x'",
                    "SELECT valeurs FROM assistant.demande_contacts LIMIT 1"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(requete)
        conn.rollback()
        conn.execute("SET ROLE assistant_ecriture")
    conn.rollback()
    conn.execute("SET ROLE assistant_gestion")
    conn.execute("UPDATE assistant.demandes SET consultee_le = now(), consultee_par = 'admin' WHERE id = -1")
    for requete in ("UPDATE assistant.demandes SET valeurs = '{}'::jsonb WHERE id = -1",
                    "UPDATE assistant.demandes SET promoteur_id = NULL WHERE id = -1",
                    "DELETE FROM assistant.demandes WHERE id = -1"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(requete)
        conn.rollback()
        conn.execute("SET ROLE assistant_gestion")


# ---------- 0019 : avis sur les réponses ; 0020 : apprentissage contrôlé ----------

def _echange(conn):
    vid = conn.execute("INSERT INTO assistant.visiteurs (jeton_sha256) VALUES (%s) RETURNING id",
                       (uuid.uuid4().hex * 2,)).fetchone()[0]
    cid = conn.execute("INSERT INTO assistant.conversations (visiteur_id) VALUES (%s) RETURNING id", (vid,)).fetchone()[0]
    q = conn.execute("INSERT INTO assistant.conversation_messages (conversation_id, role, texte) "
                     "VALUES (%s, 'utilisateur', 'attestation de non-gage') RETURNING id", (cid,)).fetchone()[0]
    r = conn.execute("INSERT INTO assistant.conversation_messages (conversation_id, role, texte) "
                     "VALUES (%s, 'dalila', 'Je ne connais pas ce service.') RETURNING id", (cid,)).fetchone()[0]
    return vid, cid, q, r


def test_0019_avis_seulement_sur_une_reponse_de_dalila_et_raison_si_negatif(conn):
    vid, cid, q, r = _echange(conn)
    conn.execute("SET ROLE assistant_ecriture")
    conn.execute("INSERT INTO assistant.avis_reponses (message_id, conversation_id, valeur, raison, commentaire) "
                 "VALUES (%s, %s, -1, 'pas_compris', 'Je parlais de l''hypothèque')", (r, cid))
    conn.execute("UPDATE assistant.avis_reponses SET valeur = 1, raison = NULL, modifie_le = now() WHERE message_id = %s", (r,))
    for requete, erreur in (
            (("INSERT INTO assistant.avis_reponses (message_id, conversation_id, valeur) VALUES (%s, %s, 1)", (q, cid)),
             psycopg.errors.CheckViolation),                                   # message de l'investisseur
            (("UPDATE assistant.avis_reponses SET raison = 'autre' WHERE message_id = %s", (r,)),
             psycopg.errors.CheckViolation),                                   # raison sur un avis positif
            (("UPDATE assistant.avis_reponses SET valeur = 2 WHERE message_id = %s", (r,)), psycopg.errors.CheckViolation),
            (("UPDATE assistant.avis_reponses SET cree_le = now() WHERE message_id = %s", (r,)),
             psycopg.errors.InsufficientPrivilege)):
        conn.execute("SAVEPOINT s")
        with pytest.raises(erreur):
            conn.execute(*requete)
        conn.execute("ROLLBACK TO SAVEPOINT s")
    conn.execute("RESET ROLE")
    conn.execute("DELETE FROM assistant.conversations WHERE id = %s", (cid,))        # l'avis suit la conversation
    assert conn.execute("SELECT count(*) FROM assistant.avis_reponses WHERE message_id = %s", (r,)).fetchone()[0] == 0


def test_0020_roles_de_l_apprentissage(conn):
    vid, cid, q, r = _echange(conn)
    conn.execute("SET ROLE assistant_ecriture")                    # la bulle note un signal, ne lit rien
    conn.execute("INSERT INTO assistant.apprentissage_signaux (message_id, conversation_id, personne, type, expression) "
                 "VALUES (%s, %s, %s, 'non_reconnu', 'attestation de non-gage')", (r, cid, f"v:{vid}"))
    for requete in ("SELECT count(*) FROM assistant.apprentissage_signaux", "SELECT count(*) FROM assistant.apprentissage_candidats"):
        conn.execute("SAVEPOINT s")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(requete)
        conn.execute("ROLLBACK TO SAVEPOINT s")
    conn.execute("RESET ROLE")
    conn.execute("SET ROLE assistant_gestion")                     # chaîne d'apprentissage et admin
    cand = conn.execute("INSERT INTO assistant.apprentissage_candidats (type, cle, expression, cible, preuves) "
                        "VALUES ('synonyme', 'attestation de non-gage', 'attestation de non-gage', "
                        "'{\"famille\": \"service\", \"code\": \"attestation_hypotheque\"}', "
                        "'{\"conversations\": 3, \"personnes\": 2}') RETURNING id").fetchone()[0]
    conn.execute("UPDATE assistant.apprentissage_candidats SET statut = 'publie', decide_le = now(), "
                 "decide_par = 'automatique' WHERE id = %s", (cand,))
    conn.execute("INSERT INTO assistant.apprentissage_synonymes (candidat_id, famille, code, libelle) "
                 "VALUES (%s, 'service', 'attestation_hypotheque', 'attestation de non-gage')", (cand,))
    conn.execute("INSERT INTO assistant.apprentissage_journal (candidat_id, action, raison, par) "
                 "VALUES (%s, 'publication', 'tous les contrôles passés', 'automatique')", (cand,))
    for requete, erreur in (
            ("UPDATE assistant.apprentissage_candidats SET statut = 'annule', decide_le = now(), decide_par = 'x' "
             "WHERE id = -1", None),
            ("UPDATE assistant.apprentissage_candidats SET statut = 'rejete', decide_le = now(), decide_par = 'x', raison = NULL",
             psycopg.errors.CheckViolation),                                  # un rejet a toujours sa raison
            ("DELETE FROM assistant.apprentissage_journal", psycopg.errors.InsufficientPrivilege),
            ("UPDATE assistant.apprentissage_journal SET raison = 'x'", psycopg.errors.InsufficientPrivilege),
            ("UPDATE assistant.apprentissage_candidats SET cible = '{}'::jsonb", psycopg.errors.InsufficientPrivilege),
            ("UPDATE assistant.apprentissage_parametres SET valeur = 0 WHERE cle = 'conversations_min'",
             psycopg.errors.CheckViolation),
            ("UPDATE assistant.apprentissage_parametres SET valeur = 1.5 WHERE cle = 'alerte_taux_negatif'",
             psycopg.errors.CheckViolation)):
        conn.execute("SAVEPOINT s")
        if erreur is None:
            conn.execute(requete)
        else:
            with pytest.raises(erreur):
                conn.execute(requete)
        conn.execute("ROLLBACK TO SAVEPOINT s")
    conn.execute("SAVEPOINT s")                                      # un libellé actif = un seul concept
    with pytest.raises(psycopg.errors.UniqueViolation):
        autre = conn.execute("INSERT INTO assistant.apprentissage_candidats (type, cle, expression, cible, preuves) "
                             "VALUES ('synonyme', 'attestation de non-gage', 'x', '{\"code\": \"autre\"}', '{}') "
                             "RETURNING id").fetchone()[0]
        conn.execute("INSERT INTO assistant.apprentissage_synonymes (candidat_id, famille, code, libelle) "
                     "VALUES (%s, 'service', 'autre', 'attestation de non-gage')", (autre,))
    conn.execute("ROLLBACK TO SAVEPOINT s")
    conn.execute("RESET ROLE")
    conn.execute("SET ROLE assistant_lecture")                    # les outils lisent seulement les synonymes publiés
    assert conn.execute("SELECT libelle FROM assistant.apprentissage_synonymes WHERE actif").fetchall() == [
        ("attestation de non-gage",)]
    conn.execute("SAVEPOINT s")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("SELECT count(*) FROM assistant.apprentissage_signaux")
    conn.execute("ROLLBACK TO SAVEPOINT s")


# ---------- 0010 : lieux de dépôt saisis par l'admin ----------

def test_role_gestion_cree_et_publie_un_brouillon_sans_toucher_au_publie(conn):
    pid, publie = _version(conn)
    e = _element(conn, publie)
    _publier(conn, publie)
    conn.execute("SET ROLE assistant_gestion")
    b = conn.execute("INSERT INTO assistant.parcours_versions (parcours_id, numero, origine, cree_par) "
                     "VALUES (%s, 2, 'admin', 'g') RETURNING id", (pid,)).fetchone()[0]
    _element(conn, b, type="depot", ordre=0, texte="Siège de l'AFI", texte_source=None)
    conn.execute("UPDATE assistant.parcours_versions SET statut = 'archive' WHERE id = %s", (publie,))
    _publier(conn, b)
    for requete in ("DELETE FROM assistant.parcours_elements WHERE id = %s",        # version figée : déclencheur
                    "DELETE FROM assistant.parcours_versions WHERE id = %s"):
        conn.execute("SAVEPOINT s")
        with pytest.raises(psycopg.errors.RaiseException):
            conn.execute(requete, (e if "elements" in requete else publie,))
        conn.execute("ROLLBACK TO SAVEPOINT s")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):                     # aucun droit de modifier un élément
        conn.execute("UPDATE assistant.parcours_elements SET texte = 'x' WHERE id = %s", (e,))


# ---------- 0021 : mémoire du promoteur, acceptation d'un nouvel accord ----------

def test_0021_backend_public_enregistre_seulement_l_accord_accepte(conn):
    conn.execute("SET ROLE assistant_ecriture")
    conn.execute("UPDATE assistant.promoteurs SET accord_version = 'v2', accord_le = now() WHERE id = -1")
    for requete in ("UPDATE assistant.promoteurs SET email = 'x@y.tn' WHERE id = -1",
                    "UPDATE assistant.promoteurs SET actif = true WHERE id = -1",
                    "UPDATE assistant.promoteurs SET mot_de_passe = 'x' WHERE id = -1"):
        conn.execute("SAVEPOINT s")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(requete)
        conn.execute("ROLLBACK TO SAVEPOINT s")


# ---------- 0022 : lectures OCR ----------

def test_0022_une_lecture_active_par_version_et_admin_demande_seulement(conn):
    src = conn.execute("INSERT INTO assistant.sources (organisation, title, ingestion_mode) "
                       "VALUES ('AFI', 'Cahier scanné', 'manuel') RETURNING id").fetchone()[0]
    did = conn.execute("INSERT INTO assistant.documents (source_id, cle, type, title) VALUES (%s, 'test/ocr', 'test', 'OCR') "
                       "RETURNING id", (src,)).fetchone()[0]
    vid = conn.execute("INSERT INTO assistant.document_versions (document_id, sha256, media_type) "
                       "VALUES (%s, %s, 'application/pdf') RETURNING id", (did, "a" * 64)).fetchone()[0]
    conn.execute("SET ROLE assistant_gestion")
    conn.execute("INSERT INTO assistant.lectures_ocr (document_id, version_id, langue, demande_par) VALUES (%s, %s, 'fr', 'admin')",
                 (did, vid))
    for requete, erreur in (
            (("INSERT INTO assistant.lectures_ocr (document_id, version_id, langue, demande_par) VALUES (%s, %s, 'ar', 'admin')",
              (did, vid)), psycopg.errors.UniqueViolation),                  # une seule lecture active par version
            (("UPDATE assistant.lectures_ocr SET statut = 'termine' WHERE version_id = %s", (vid,)),
             psycopg.errors.InsufficientPrivilege),                          # l'admin n'écrit pas le résultat
            (("INSERT INTO assistant.lectures_ocr (document_id, version_id, langue, demande_par) VALUES (%s, %s, 'de', 'x')",
              (did, vid)), psycopg.errors.CheckViolation)):
        conn.execute("SAVEPOINT s")
        with pytest.raises(erreur):
            conn.execute(*requete)
        conn.execute("ROLLBACK TO SAVEPOINT s")
    conn.execute("RESET ROLE")
    with pytest.raises(psycopg.errors.CheckViolation):          # un échec dit toujours pourquoi
        conn.execute("UPDATE assistant.lectures_ocr SET statut = 'echec', fin_le = now() WHERE version_id = %s", (vid,))


def test_0023_releve_carte_un_seul_en_cours_admin_applique_seulement(conn):
    rid = conn.execute("INSERT INTO assistant.releves_carte (source_url, demande_par) VALUES ('https://carte.test/', 'x') "
                       "RETURNING id").fetchone()[0]
    for requete, erreur in (
            ("INSERT INTO assistant.releves_carte (source_url, demande_par) VALUES ('https://carte.test/', 'y')",
             psycopg.errors.UniqueViolation),                                  # un seul relevé en cours
            ("INSERT INTO assistant.releves_carte (source_url, demande_par) VALUES ('javascript:x', 'y')",
             psycopg.errors.CheckViolation),
            (f"UPDATE assistant.releves_carte SET applique_le = now(), applique_par = 'a' WHERE id = {rid}",
             psycopg.errors.CheckViolation),                                   # jamais appliqué avant la fin
            (f"UPDATE assistant.releves_carte SET statut = 'echec', fin_le = now() WHERE id = {rid}",
             psycopg.errors.CheckViolation)):                                  # un échec dit pourquoi
        conn.execute("SAVEPOINT s")
        with pytest.raises(erreur):
            conn.execute(requete)
        conn.execute("ROLLBACK TO SAVEPOINT s")
    conn.execute("UPDATE assistant.releves_carte SET statut = 'termine', fin_le = now() WHERE id = %s", (rid,))
    conn.execute("INSERT INTO assistant.carte_lots (releve_id, lot_id, zone_id, etape, source) VALUES (%s, 1, 2, 3, 'liste')",
                 (rid,))
    assert conn.execute("SELECT count(*) FROM assistant.carte_appliquee").fetchone()[0] == 0
    conn.execute("SET ROLE assistant_gestion")
    conn.execute("UPDATE assistant.releves_carte SET applique_le = now(), applique_par = 'agent' WHERE id = %s", (rid,))
    assert conn.execute("SELECT id FROM assistant.carte_appliquee").fetchone()[0] == rid
    for requete in ("UPDATE assistant.releves_carte SET bilan = '{}' WHERE id = %s" % rid,
                    "INSERT INTO assistant.carte_lots (releve_id, lot_id, zone_id, source) VALUES (%s, 2, 2, 'liste')" % rid,
                    "DELETE FROM assistant.carte_lots WHERE releve_id = %s" % rid):
        conn.execute("SAVEPOINT s")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):        # l'admin applique, il n'écrit pas le relevé
            conn.execute(requete)
        conn.execute("ROLLBACK TO SAVEPOINT s")
    conn.execute("SET ROLE assistant_lecture")
    assert conn.execute("SELECT count(*) FROM assistant.carte_lots").fetchone()[0] == 1    # les outils le lisent
    conn.execute("RESET ROLE")
