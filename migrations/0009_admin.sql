-- =====================================================================
-- Migration 0009 : espace administrateur (connexion, journal, paramètres)   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Principes :
-- - Mot de passe jamais stocké en clair : empreinte scrypt (sel aléatoire) calculée par le backend.
-- - Session : seule l'empreinte SHA-256 du jeton est en base ; le jeton reste dans le cookie du navigateur.
-- - Journal en ajout seul : le rôle de gestion ne peut ni le modifier ni le supprimer.
-- - Paramètres modifiables sans toucher au code (cahier, cas « Paramétrer l'agent ») : moteur du LLM et modèles.
-- - Rôle `assistant_gestion` : seulement ce que la page admin modifie ; jamais les contacts des demandes,
--   jamais le schéma `afi`. scripts/migrer.py y ajoute POSTGRES_GESTION_USER (.env).
-- =====================================================================

CREATE TABLE assistant.admin_comptes (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    identifiant         text NOT NULL UNIQUE CHECK (identifiant ~ '^[a-z0-9._-]{3,40}$'),
    nom_affiche         text NOT NULL CHECK (btrim(nom_affiche) <> ''),
    mot_de_passe        text NOT NULL CHECK (mot_de_passe ~ '^scrypt\$\d+\$\d+\$\d+\$[0-9a-f]{32}\$[0-9a-f]{128}$'),
    actif               boolean NOT NULL DEFAULT true,
    cree_le             timestamptz NOT NULL DEFAULT now(),
    derniere_connexion  timestamptz
);

CREATE TABLE assistant.admin_sessions (
    jeton_sha256  text PRIMARY KEY CHECK (jeton_sha256 ~ '^[0-9a-f]{64}$'),
    compte_id     bigint NOT NULL REFERENCES assistant.admin_comptes (id) ON DELETE CASCADE,
    cree_le       timestamptz NOT NULL DEFAULT now(),
    expire_le     timestamptz NOT NULL,
    CHECK (expire_le > cree_le)
);
CREATE INDEX admin_sessions_compte ON assistant.admin_sessions (compte_id);

CREATE TABLE assistant.journal_admin (
    id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    compte    text NOT NULL,
    action    text NOT NULL CHECK (action ~ '^[a-z_]{3,40}$'),
    objet     text NOT NULL,                 -- ex. « categorie », « document », « parametre »
    objet_id  text,
    avant     jsonb,
    apres     jsonb,
    le        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX journal_admin_le ON assistant.journal_admin (le DESC);

CREATE TABLE assistant.parametres (
    cle         text PRIMARY KEY CHECK (cle IN ('llm_moteur', 'ollama_model', 'gemini_model')),
    valeur      text NOT NULL CHECK (btrim(valeur) <> '' AND length(valeur) <= 120),
    modifie_par text NOT NULL,
    modifie_le  timestamptz NOT NULL DEFAULT now(),
    CHECK (cle <> 'llm_moteur' OR valeur IN ('ollama', 'gemini'))
);

-- Lecture : le backend (outils, banc) lit les paramètres, jamais les comptes ni les sessions.
GRANT SELECT ON assistant.parametres TO assistant_lecture;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'assistant_gestion') THEN
        CREATE ROLE assistant_gestion NOLOGIN;
    END IF;
END;
$$;

GRANT USAGE ON SCHEMA assistant TO assistant_gestion;
GRANT SELECT ON
    assistant.sources, assistant.documents, assistant.document_versions, assistant.document_chunks,
    assistant.fichiers, assistant.services, assistant.parcours, assistant.parcours_versions,
    assistant.parcours_elements, assistant.formulaires, assistant.formulaire_variantes,
    assistant.parcours_formulaires, assistant.besoins_non_couverts, assistant.regles_orientation,
    assistant.demarches_externes, assistant.categories, assistant.document_categories,
    assistant.journal_admin, assistant.parametres, assistant.admin_comptes, assistant.admin_sessions
TO assistant_gestion;
-- Demandes : référence, service, date et statut seulement ; jamais `valeurs` ni les contacts.
GRANT SELECT (id, reference, parcours_id, formulaire_id, langue, statut, envoyee_le) ON assistant.demandes
TO assistant_gestion;

GRANT INSERT, UPDATE ON assistant.categories TO assistant_gestion;
GRANT INSERT, DELETE ON assistant.document_categories TO assistant_gestion;
GRANT INSERT, UPDATE ON assistant.parametres TO assistant_gestion;
GRANT INSERT ON assistant.journal_admin TO assistant_gestion;
GRANT UPDATE (derniere_connexion) ON assistant.admin_comptes TO assistant_gestion;
GRANT INSERT, DELETE ON assistant.admin_sessions TO assistant_gestion;
