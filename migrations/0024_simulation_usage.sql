-- =====================================================================
-- Migration 0024 : usage simulé pour le tableau de bord   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Demande de Safouen (29/11/2026) : « générer des données, simulation de l'utilisation comme de vraies personnes,
-- pour avoir des données complètes à présenter dans le tableau de bord ».
--
-- Principes :
-- - l'usage simulé est rangé À PART : jamais dans conversations, conversation_messages ni demandes. Les écrans
--   Conversations, Formulaires reçus, la mémoire du promoteur, l'apprentissage et Dalila ne le voient donc jamais ;
-- - seul le tableau de bord le lit, avec un bandeau « données simulées » et un bouton pour le masquer ;
-- - mêmes formes que ce que lit le tableau de bord (appel d'outil : nom et arguments ; formulaire : date, service,
--   lots), sans texte de message, sans nom ni contact ;
-- - écrit et effacé par scripts.simuler_usage avec le compte propriétaire de la base ; l'admin lit seulement.
-- =====================================================================

CREATE TABLE assistant.simulation_appels (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    lot           text NOT NULL CHECK (length(btrim(lot)) BETWEEN 1 AND 60),   -- un lot par lancement du script
    conversation  uuid NOT NULL,
    cree_le       timestamptz NOT NULL,
    outil         text NOT NULL CHECK (outil ~ '^[a-z_]{1,40}$'),
    arguments     jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(arguments) = 'object')
);
CREATE INDEX simulation_appels_quand ON assistant.simulation_appels (cree_le);

CREATE TABLE assistant.simulation_formulaires (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    lot           text NOT NULL CHECK (length(btrim(lot)) BETWEEN 1 AND 60),
    envoyee_le    timestamptz NOT NULL,
    service       text NOT NULL CHECK (length(service) BETWEEN 1 AND 60),
    lot_ids       integer[] NOT NULL DEFAULT '{}' CHECK (cardinality(lot_ids) <= 10)
);
CREATE INDEX simulation_formulaires_quand ON assistant.simulation_formulaires (envoyee_le);

GRANT SELECT ON assistant.simulation_appels, assistant.simulation_formulaires TO assistant_gestion;
