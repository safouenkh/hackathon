-- =====================================================================
-- Migration 0018 : fiche promoteur de chaque conversation, estimée par l'IA   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Demande de Safouen (29/11/2026) : pour chaque conversation, l'admin voit une fiche du promoteur (besoin, secteur,
-- résumé, questions sans réponse, sentiment, stade du projet).
--
-- Principes (décisions du 29/11) :
-- - Les faits (critères des outils, réponses de l'entretien, besoins non couverts notés) restent calculés à la
--   lecture, sans modèle. Seule l'estimation de l'IA (résumé, sentiment, stade…) est gardée ici, marquée comme telle.
-- - Un appel au modèle seulement quand l'admin clique « Générer / actualiser » ; la fiche garde le nombre de messages
--   lus pour dire quand elle n'est plus à jour. Rien n'est généré automatiquement (coût et quota maîtrisés).
-- - Le modèle ne lit que les textes déjà enregistrés, où les données personnelles sont déjà masquées.
-- - La fiche suit la conversation : supprimée avec elle (conservation des visiteurs, suppression par le promoteur).
-- =====================================================================

CREATE TABLE assistant.conversation_fiches (
    conversation_id  uuid PRIMARY KEY REFERENCES assistant.conversations (id) ON DELETE CASCADE,
    fiche            jsonb NOT NULL CHECK (jsonb_typeof(fiche) = 'object'),
    messages_lus     integer NOT NULL CHECK (messages_lus >= 0),
    modele           text NOT NULL CHECK (length(modele) BETWEEN 1 AND 100),
    genere_par       text NOT NULL CHECK (length(genere_par) BETWEEN 1 AND 100),
    genere_le        timestamptz NOT NULL DEFAULT now()
);

GRANT SELECT, INSERT, UPDATE ON assistant.conversation_fiches TO assistant_gestion;
