-- =====================================================================
-- Migration 0012 : liens des organismes en base, gérés depuis l'espace admin      (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Principes :
-- - Seules les URL de cette table sont lues (cahier BF14, BNF14), comme avant avec sources-organismes/liens.json :
--   les 33 liens de ce fichier (liste donnée par Safouen le 27/11/2026) sont copiés ici, et la table devient la
--   seule liste de référence. liens.json garde les réglages d'extraction (blocs XPath) et la liste « à trouver ».
-- - Un lien ne se supprime pas : il se DÉSACTIVE (n'est plus lu ; ses documents sont désactivés par l'espace admin).
-- - L'URL ne change pas : une autre adresse est un autre lien (on ajoute le nouveau et on désactive l'ancien).
-- - « lien_seul » (raison obligatoire) : le contenu n'est jamais lu ni stocké (ex. données personnelles).
-- =====================================================================

CREATE TABLE assistant.liens_organismes (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    organisation  text NOT NULL CHECK (btrim(organisation) <> '' AND length(organisation) <= 80),
    sujet         text NOT NULL CHECK (sujet ~ '^[a-z][a-z0-9_]{1,40}$'),
    titre         text NOT NULL CHECK (btrim(titre) <> '' AND length(titre) <= 300),
    url           text NOT NULL UNIQUE CHECK (url ~ '^https?://[^\s<>"]+$' AND length(url) <= 1000),
    lien_seul     text CHECK (lien_seul IS NULL OR btrim(lien_seul) <> ''),
    actif         boolean NOT NULL DEFAULT true,
    note          text,
    cree_par      text NOT NULL,
    cree_le       timestamptz NOT NULL DEFAULT now(),
    modifie_par   text,
    modifie_le    timestamptz
);

INSERT INTO assistant.liens_organismes (organisation, sujet, titre, url, lien_seul, cree_par)
SELECT organisation, sujet, titre, url, lien_seul, 'sources-organismes/liens.json (liste du 27/11/2026)' FROM (VALUES
    ('APIA', 'idees_projets', 'Production végétale', 'https://www.apia.com.tn/production-vegetale.html', NULL),
    ('APIA', 'idees_projets', 'Production animale', 'https://www.apia.com.tn/production-animale.html', NULL),
    ('APIA', 'idees_projets', 'Agriculture intégrée', 'https://www.apia.com.tn/agriculture-integre.html', NULL),
    ('APIA', 'idees_projets', 'Première transformation', 'https://www.apia.com.tn/1ere-transformation.html', NULL),
    ('APIA', 'idees_projets', 'Services', 'https://www.apia.com.tn/services.html', NULL),
    ('APIA', 'idees_projets', 'Pêche et aquaculture', 'https://www.apia.com.tn/peche-et-aquaculture.html', NULL),
    ('APIA', 'avantages', 'Disposition générale', 'https://www.apia.com.tn/disposition-generale.html', NULL),
    ('APIA', 'avantages', 'Incitations financières', 'https://www.apia.com.tn/incitations-financieres-2.html', NULL),
    ('APIA', 'avantages', 'Incitations fiscales', 'https://www.apia.com.tn/incitations-fiscales-2.html', NULL),
    ('APIA', 'avantages', 'Prêts fonciers (2)', 'https://www.apia.com.tn/prets-fonciers-2.html', NULL),
    ('APIA', 'avantages', 'Prêts fonciers', 'https://www.apia.com.tn/prets-fonciers.html', NULL),
    ('APIA', 'avantages', 'Subvention financière', 'https://www.apia.com.tn/subvention-financiere.html', NULL),
    ('APIA', 'avantages', 'Subvention fiscale', 'https://www.apia.com.tn/subvention-fiscale.html', NULL),
    ('APIA', 'avantages', 'Activités couvertes par le code', 'https://www.apia.com.tn/activites-couvertes-par-le-code.html', NULL),
    ('APIA', 'accompagnement', 'Liste des accompagnateurs (projet pilote)', 'https://www.apia.com.tn/medias/files/encadrement-et-appui/Liste-des-AC-projet-pilote.pdf', 'Données personnelles (noms, e-mails et téléphones personnels des accompagnateurs) : seul le lien est gardé, le contenu n''est ni lu, ni stocké, ni envoyé au LLM.'),
    ('APIA', 'pepinieres', 'Pépinières d''entreprises', 'https://www.apia.com.tn/pepinieres_entreprise', NULL),
    ('APIA', 'pepinieres', 'Candidature aux pépinières d''entreprises', 'https://www.apia.com.tn/formulaires/candidature_pepinieres_entreprises', NULL),
    ('APIA', 'faq', 'FAQ', 'https://www.apia.com.tn/faq.html', NULL),
    ('APII', 'avantages', 'Nouveau cadre juridique', 'https://www.tunisieindustrie.nat.tn/fr/doc.asp?mcat=12&mrub=212', NULL),
    ('APII', 'avantages', 'Nomenclature', 'https://www.tunisieindustrie.nat.tn/fr/doc.asp?mcat=12&mrub=213', NULL),
    ('APII', 'avantages', 'Franchise douanière', 'https://www.tunisieindustrie.nat.tn/fr/doc.asp?mcat=12&mrub=214', NULL),
    ('APII', 'avantages', 'Incitations à la mise à niveau', 'https://www.tunisieindustrie.nat.tn/fr/doc.asp?mcat=12&mrub=215', NULL),
    ('APII', 'pepinieres', 'Pépinières d''entreprises', 'https://www.tunisieindustrie.nat.tn/fr/pepinieres.asp', NULL),
    ('APII', 'procedures', 'Déclaration de projet en ligne', 'https://www.tunisieindustrie.nat.tn/fr/doc.asp?mcat=16&mrub=122', NULL),
    ('APII', 'idees_projets', 'Idées de projet', 'https://www.tunisieindustrie.nat.tn/fr/idee.asp', NULL),
    ('APII', 'idees_projets', 'Guide des idées de projet (PDF)', 'https://www.tunisieindustrie.nat.tn/fr/download/IDEES/GUIDE.pdf', NULL),
    ('TIA', 'procedures', 'Step-by-step process', 'https://tia.gov.tn/investor-guide/step-by-step-prcess/', NULL),
    ('TIA', 'accompagnement', 'Dedicated services', 'https://tia.gov.tn/who-we-are/our-mission/dedicated-services/', NULL),
    ('TIA', 'avantages', 'Funding', 'https://tia.gov.tn/investor-guide/funding/', NULL),
    ('TIA', 'organisme', 'Our mission', 'https://tia.gov.tn/who-we-are/our-mission/', NULL),
    ('TIA', 'couts', 'Competitive costs', 'https://tia.gov.tn/why-tunisia/competitive-costs-2/', NULL),
    ('FIPA', 'organisme', 'Investir en Tunisie', 'https://investintunisia.tn/', NULL),
    ('FIPA', 'contact', 'Nous contacter', 'https://investintunisia.tn/nous-contacter/', NULL)
) AS l (organisation, sujet, titre, url, lien_seul);

GRANT SELECT ON assistant.liens_organismes TO assistant_lecture;
GRANT SELECT, INSERT ON assistant.liens_organismes TO assistant_gestion;
GRANT UPDATE (organisation, sujet, titre, lien_seul, actif, note, modifie_par, modifie_le)
    ON assistant.liens_organismes TO assistant_gestion;
