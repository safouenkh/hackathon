-- =====================================================================
-- Migration 0021 : mémoire du promoteur — acceptation d'un nouvel accord par un compte existant   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Demande de Safouen (29/11/2026, cahier F03 et cas d'utilisation 10) : pour un promoteur connecté, Dalila relit un
-- résumé de ses conversations précédentes et de ses demandes. Ce résumé n'est pas stocké : il est reconstruit par le
-- code depuis les tables existantes à chaque nouvel agent (une conversation supprimée sort donc de la mémoire).
--
-- La mémoire exige un accord qui la mentionne (backend/app/conversation/comptes.json, `memoire_versions`). Un compte
-- créé avant doit accepter le nouveau texte dans la bulle : le backend public enregistre alors la version et la date.
-- Rien d'autre du compte n'est modifiable par ce rôle (le mot de passe, l'e-mail et l'état restent fermés).
-- =====================================================================

GRANT UPDATE (accord_version, accord_le) ON assistant.promoteurs TO assistant_ecriture;
