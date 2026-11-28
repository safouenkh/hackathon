-- =====================================================================
-- Migration 0010 : l'admin saisit les lieux de dépôt d'une démarche       (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Principes :
-- - L'admin ne modifie jamais une version publiée : il crée un brouillon (copie de la version publiée),
--   y saisit les lieux de dépôt (éléments `depot`, migration 0008), puis le publie. Les déclencheurs de la
--   migration 0001 refusent toujours toute modification d'une version publiée ou archivée.
-- - Publier = archiver la version publiée puis publier le brouillon, dans une seule transaction, avec le
--   journal (backend/app/repositories/admin.py).
-- - Abandonner un brouillon le supprime ; une version publiée ou archivée ne se supprime pas (déclencheur).
-- =====================================================================

GRANT INSERT, DELETE ON assistant.parcours_versions TO assistant_gestion;
GRANT UPDATE (statut, note, publie_par, publie_le) ON assistant.parcours_versions TO assistant_gestion;
GRANT INSERT, DELETE ON assistant.parcours_elements TO assistant_gestion;
