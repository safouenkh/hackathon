-- =====================================================================
-- Migration 0011 : l'admin ajoute, modifie, remplace et désactive les documents   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Principes (décisions de Safouen, 28/11/2026) :
-- - Supprimer = DÉSACTIVER : un document désactivé n'est plus lu par Dalila, rien n'est effacé, on peut le
--   réactiver ; le journal garde l'auteur et la date.
-- - Remplacer un fichier = NOUVELLE VERSION : l'ancienne version, son texte, ses passages et son fichier restent.
-- - Toujours aucune table ni clé étrangère vers le schéma `afi`.
-- =====================================================================

ALTER TABLE assistant.documents
    ADD COLUMN actif       boolean NOT NULL DEFAULT true,
    ADD COLUMN modifie_par text,
    ADD COLUMN modifie_le  timestamptz;

-- Le compte de la page admin : nouveaux documents, versions, fichiers et passages ; modification des seules
-- colonnes ci-dessous ; aucune suppression.
GRANT INSERT ON assistant.sources, assistant.documents, assistant.document_versions, assistant.fichiers,
                assistant.document_chunks, assistant.ingestion_runs
TO assistant_gestion;
GRANT UPDATE (title, language, zone_id, actif, modifie_par, modifie_le) ON assistant.documents TO assistant_gestion;
GRANT SELECT ON assistant.ingestion_runs TO assistant_gestion;
GRANT UPDATE (status, error, counts, finished_at) ON assistant.ingestion_runs TO assistant_gestion;
