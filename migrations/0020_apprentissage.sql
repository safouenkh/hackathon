-- =====================================================================
-- Migration 0020 : apprentissage contrôlé et sa supervision   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Demande de Safouen (29/11/2026), cas d'utilisation 12 « Superviser l'apprentissage » ; décisions du 29/11 :
-- - Un avis négatif ou une question incomprise est un SIGNAL ; une proposition (candidat) naît quand le même problème
--   revient dans au moins 3 conversations distinctes de 2 personnes différentes sur 30 jours (paramètres ci-dessous,
--   modifiables par l'admin). Alerte « à revoir » : 30 % d'avis négatifs sur 10 réponses notées au moins.
-- - Publication automatique (sans l'agent AFI) seulement de ce qui ne crée aucun fait : un synonyme (vocabulaire
--   rattaché à un concept existant de l'ontologie) ou le lien d'une question vers un passage d'une source officielle
--   déjà indexée. Jamais un prix, une disponibilité, une règle juridique ni une affirmation de visiteur
--   (AFI_Pipeline_Architecture.md §11). L'agent AFI consulte le journal et annule après coup.
-- - Synonymes publiés ici (lus par l'ontologie en plus de ontology/afi_ontology.ttl, export Turtle possible) ;
--   Fuseki n'est pas déployé : branché plus tard. Connaissances : point Qdrant marqué « appris » (id gardé ici).
--
-- Tables :
-- - apprentissage_parametres : seuils (rien en dur).
-- - apprentissage_signaux    : signaux bruts, anonymisés (texte déjà masqué), supprimés avec la conversation.
-- - apprentissage_candidats  : propositions avec leurs preuves (comptes, pas de texte d'investisseur) et contrôles.
-- - apprentissage_synonymes  : synonymes publiés (actif / annulé).
-- - apprentissage_journal    : chaque publication, rejet, annulation, blocage, avec sa raison ; ajout seul.
-- =====================================================================

CREATE TABLE assistant.apprentissage_parametres (
    cle          text PRIMARY KEY CHECK (cle IN ('conversations_min', 'personnes_min', 'fenetre_jours',
                                                 'alerte_taux_negatif', 'alerte_min_notes')),
    valeur       numeric NOT NULL,
    description  text NOT NULL,
    modifie_par  text NOT NULL,
    modifie_le   timestamptz NOT NULL DEFAULT now(),
    CHECK (CASE cle WHEN 'alerte_taux_negatif' THEN valeur > 0 AND valeur <= 1
                    WHEN 'fenetre_jours' THEN valeur BETWEEN 1 AND 365 AND valeur = trunc(valeur)
                    ELSE valeur BETWEEN 1 AND 1000 AND valeur = trunc(valeur) END)
);
INSERT INTO assistant.apprentissage_parametres (cle, valeur, description, modifie_par) VALUES
    ('conversations_min', 3, 'Conversations distinctes où le même problème revient avant une proposition', 'migration 0020'),
    ('personnes_min', 2, 'Personnes différentes (visiteurs ou promoteurs) parmi ces conversations', 'migration 0020'),
    ('fenetre_jours', 30, 'Période observée (jours)', 'migration 0020'),
    ('alerte_taux_negatif', 0.30, 'Part d''avis négatifs qui signale une réponse « à revoir »', 'migration 0020'),
    ('alerte_min_notes', 10, 'Réponses notées au minimum avant de calculer la part d''avis négatifs', 'migration 0020');

CREATE TABLE assistant.apprentissage_signaux (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    message_id       bigint NOT NULL REFERENCES assistant.conversation_messages (id) ON DELETE CASCADE,
    conversation_id  uuid NOT NULL REFERENCES assistant.conversations (id) ON DELETE CASCADE,
    personne         text NOT NULL CHECK (personne ~ '^[vp]:[0-9]{1,18}$'),       -- visiteur ou promoteur (n°)
    type             text NOT NULL CHECK (type IN ('avis_negatif', 'besoin_non_couvert', 'non_reconnu',
                                                   'reformulation', 'valeur_refusee')),
    expression       text NOT NULL CHECK (length(btrim(expression)) BETWEEN 1 AND 300),  -- déjà masquée
    detail           jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(detail) = 'object'),
    cree_le          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX apprentissage_signaux_cree_le ON assistant.apprentissage_signaux (cree_le DESC);
CREATE INDEX apprentissage_signaux_conversation ON assistant.apprentissage_signaux (conversation_id);

CREATE TABLE assistant.apprentissage_candidats (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    type          text NOT NULL CHECK (type IN ('synonyme', 'connaissance')),
    cle           text NOT NULL CHECK (length(cle) BETWEEN 1 AND 200),          -- expression normalisée
    expression    text NOT NULL CHECK (length(btrim(expression)) BETWEEN 1 AND 300),
    cible         jsonb NOT NULL CHECK (jsonb_typeof(cible) = 'object'),
    preuves       jsonb NOT NULL CHECK (jsonb_typeof(preuves) = 'object'),     -- comptes et ids, jamais de texte
    controles     jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(controles) = 'object'),
    statut        text NOT NULL DEFAULT 'propose'
                  CHECK (statut IN ('propose', 'publie', 'rejete', 'annule', 'bloque')),
    raison        text CHECK (raison IS NULL OR length(btrim(raison)) BETWEEN 1 AND 500),
    qdrant_point  text CHECK (qdrant_point IS NULL OR length(qdrant_point) <= 64),
    cree_le       timestamptz NOT NULL DEFAULT now(),
    decide_le     timestamptz,
    decide_par    text CHECK (decide_par IS NULL OR length(decide_par) BETWEEN 1 AND 100),
    UNIQUE (type, cle, cible),
    CHECK (statut NOT IN ('rejete', 'annule', 'bloque') OR raison IS NOT NULL),
    CHECK (statut = 'propose' OR (decide_le IS NOT NULL AND decide_par IS NOT NULL))
);
CREATE INDEX apprentissage_candidats_statut ON assistant.apprentissage_candidats (statut, cree_le DESC);

CREATE TABLE assistant.apprentissage_synonymes (
    candidat_id  bigint PRIMARY KEY REFERENCES assistant.apprentissage_candidats (id),
    famille      text NOT NULL CHECK (famille IN ('service', 'secteur', 'domaine_demarche')),
    code         text NOT NULL CHECK (length(code) BETWEEN 1 AND 200),
    libelle      text NOT NULL CHECK (length(btrim(libelle)) BETWEEN 2 AND 120),   -- normalisé
    actif        boolean NOT NULL DEFAULT true,
    publie_le    timestamptz NOT NULL DEFAULT now(),
    annule_le    timestamptz,
    CHECK (actif = (annule_le IS NULL))
);
-- Un libellé actif ne désigne qu'un seul concept d'une famille.
CREATE UNIQUE INDEX apprentissage_synonymes_actifs ON assistant.apprentissage_synonymes (famille, libelle) WHERE actif;

CREATE TABLE assistant.apprentissage_journal (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    candidat_id  bigint NOT NULL REFERENCES assistant.apprentissage_candidats (id),
    action       text NOT NULL CHECK (action IN ('publication', 'rejet', 'annulation', 'blocage')),
    raison       text NOT NULL CHECK (length(btrim(raison)) BETWEEN 1 AND 500),
    par          text NOT NULL CHECK (length(par) BETWEEN 1 AND 100),         -- « automatique » ou compte admin
    detail       jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(detail) = 'object'),
    le           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX apprentissage_journal_le ON assistant.apprentissage_journal (le DESC);

-- ---------------------------------------------------------------------
-- Droits
-- ---------------------------------------------------------------------

-- Backend public (bulle) : il note les signaux de chaque tour ; il ne lit rien de l'apprentissage.
GRANT INSERT ON assistant.apprentissage_signaux TO assistant_ecriture;

-- Outils de Dalila (lecture) : seulement les synonymes publiés.
GRANT SELECT ON assistant.apprentissage_synonymes TO assistant_lecture;

-- Espace admin et chaîne d'apprentissage : détecter, proposer, contrôler, publier, annuler ; journal en ajout seul.
GRANT SELECT ON assistant.apprentissage_signaux TO assistant_gestion;
GRANT SELECT ON assistant.apprentissage_parametres TO assistant_gestion;
GRANT UPDATE (valeur, modifie_par, modifie_le) ON assistant.apprentissage_parametres TO assistant_gestion;
GRANT SELECT, INSERT ON assistant.apprentissage_candidats TO assistant_gestion;
GRANT UPDATE (preuves, controles, statut, raison, qdrant_point, decide_le, decide_par)
    ON assistant.apprentissage_candidats TO assistant_gestion;
GRANT SELECT, INSERT ON assistant.apprentissage_synonymes TO assistant_gestion;
GRANT UPDATE (actif, annule_le) ON assistant.apprentissage_synonymes TO assistant_gestion;
GRANT SELECT, INSERT ON assistant.apprentissage_journal TO assistant_gestion;
