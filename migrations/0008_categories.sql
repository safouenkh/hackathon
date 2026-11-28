-- =====================================================================
-- Migration 0008 : catégories de documents et lieu de dépôt des démarches   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Principes :
-- - Les catégories sont des données métier : l'admin les crée, les renomme, les désactive (phase 5).
--   Le code ne connaît aucune catégorie : un outil de recherche lit les documents des catégories qui le
--   citent dans `outils` (ex. l'outil `avantages` lit les catégories dont outils contient 'avantages').
-- - Un document peut avoir plusieurs catégories.
-- - Classement de départ : repris du type de chaque document déjà importé (28/11/2026), pour que les outils
--   lisent exactement les mêmes documents qu'avant. À relire par l'admin.
-- - Nouveau type d'élément de démarche `depot` : où déposer ou à qui adresser le dossier, dans l'ordre (ex. 1.
--   à l'AFI, 2. au gouvernorat de la zone). Ajouté par l'admin avec sa source ; jamais deviné par le code.
-- =====================================================================

CREATE TABLE assistant.categories (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code         text NOT NULL UNIQUE CHECK (code ~ '^[a-z][a-z0-9_]{1,40}$'),
    nom          text NOT NULL CHECK (btrim(nom) <> ''),
    description  text,
    outils       text[] NOT NULL DEFAULT '{}',      -- outils de Dalila qui cherchent dans cette catégorie
    ordre        integer NOT NULL DEFAULT 0 CHECK (ordre >= 0),
    actif        boolean NOT NULL DEFAULT true,
    cree_par     text NOT NULL,
    cree_le      timestamptz NOT NULL DEFAULT now(),
    modifie_par  text,
    modifie_le   timestamptz
);

CREATE TABLE assistant.document_categories (
    document_id  bigint NOT NULL REFERENCES assistant.documents (id) ON DELETE CASCADE,
    categorie_id bigint NOT NULL REFERENCES assistant.categories (id),
    ajoute_par   text NOT NULL,
    ajoute_le    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (document_id, categorie_id)
);
CREATE INDEX document_categories_categorie ON assistant.document_categories (categorie_id, document_id);

INSERT INTO assistant.categories (code, nom, description, outils, ordre, cree_par) VALUES
    ('cahiers_charges', 'Cahiers des charges',
     'Règles de construction et d''activité de chaque zone industrielle.', '{regles_zone}', 1, 'migration 0008'),
    ('avantages', 'Avantages et financement',
     'Pages des organismes (APIA, APII, FIPA, TIA) : incitations, financements, organisme à contacter.',
     '{avantages}', 2, 'migration 0008'),
    ('demarches_administratives', 'Démarches administratives',
     'Fiches SICAD : démarches hors AFI utiles au projet.', '{demarches_administratives}', 3, 'migration 0008'),
    ('informations_afi', 'Informations sur l''AFI',
     'Fiches validées par l''AFI : missions, zones, obligations de l''acquéreur, données des gouvernorats.',
     '{connaissances_afi}', 4, 'migration 0008'),
    ('services_afi', 'Services AFI', 'Fiches et pages des 8 services de l''AFI.', '{}', 5, 'migration 0008'),
    ('formulaires', 'Formulaires',
     'Formulaires officiels de l''AFI. Les services qui en ont besoin et le lieu de dépôt sont dans les démarches.',
     '{}', 6, 'migration 0008'),
    ('zones_industrielles', 'Zones industrielles', 'Données des zones (compléments à la base AFI).', '{}', 7,
     'migration 0008');

INSERT INTO assistant.document_categories (document_id, categorie_id, ajoute_par)
SELECT d.id, c.id, 'migration 0008 (type ' || d.type || ')'
FROM assistant.documents d
JOIN assistant.categories c ON c.code = CASE d.type
        WHEN 'cahier_charges' THEN 'cahiers_charges'
        WHEN 'page_organisme' THEN 'avantages'
        WHEN 'fiche_sicad'    THEN 'demarches_administratives'
        WHEN 'fiche_afi'      THEN 'informations_afi'
        WHEN 'fiche_service'  THEN 'services_afi'
        WHEN 'page_web'       THEN 'services_afi'
        WHEN 'formulaire'     THEN 'formulaires'
        WHEN 'donnees_zones'  THEN 'zones_industrielles'
     END;

-- Lieu de dépôt d'une démarche (nouveau type d'élément)
ALTER TABLE assistant.parcours_elements DROP CONSTRAINT parcours_elements_type_check;
ALTER TABLE assistant.parcours_elements ADD CONSTRAINT parcours_elements_type_check CHECK (type IN
    ('description', 'pour_qui', 'condition', 'etape', 'piece', 'frais', 'lien', 'remarque', 'depot'));

GRANT SELECT ON assistant.categories, assistant.document_categories TO assistant_lecture;
