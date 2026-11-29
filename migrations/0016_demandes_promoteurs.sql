-- =====================================================================
-- Migration 0016 : formulaires déposés par un promoteur connecté, suivi « nouveau / consulté »   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Demande de Safouen (29/11/2026) : après avoir rempli un des deux formulaires, le promoteur peut le déposer pour
-- que les admins le consultent ; il retrouve ses demandes dans la bulle (« Mes demandes »).
--
-- Principes :
-- - Une demande envoyée par un promoteur connecté porte son compte (`promoteur_id`) ; sans compte, rien ne change
--   (envoi anonyme comme avant). Le compte est pris de la session, jamais du formulaire.
-- - Ce n'est toujours pas le dépôt officiel : la page le dit ; CIN, passeport et signature ne sont jamais enregistrés
--   (déclencheur de la migration 0002, inchangé) ; aucun fichier n'est reçu.
-- - L'admin voit si une demande est nouvelle ou déjà consultée (première ouverture : date et auteur). Il ne modifie
--   toujours ni les valeurs ni le contact.
-- - Le promoteur voit seulement la liste de SES demandes (référence, démarche, date, consultée ou non), sans le
--   contenu : le backend filtre par le compte de la session.
-- - Compte supprimé un jour : la demande reste pour l'AFI, sans lien (ON DELETE SET NULL).
-- =====================================================================

ALTER TABLE assistant.demandes
    ADD COLUMN promoteur_id  bigint REFERENCES assistant.promoteurs (id) ON DELETE SET NULL,
    ADD COLUMN consultee_le  timestamptz,
    ADD COLUMN consultee_par text CHECK (consultee_par IS NULL OR length(consultee_par) BETWEEN 1 AND 100),
    ADD CHECK ((consultee_le IS NULL) = (consultee_par IS NULL));
CREATE INDEX demandes_promoteur ON assistant.demandes (promoteur_id, envoyee_le DESC) WHERE promoteur_id IS NOT NULL;

-- Backend public : « Mes demandes » (liste sans contenu). Avant : SELECT (id, reference) seulement (migration 0002).
GRANT SELECT (id, reference, parcours_id, langue, lot_ids, envoyee_le, promoteur_id, consultee_le)
    ON assistant.demandes TO assistant_ecriture;

-- Espace admin : marquer la première consultation (rien d'autre n'est modifiable).
GRANT UPDATE (consultee_le, consultee_par) ON assistant.demandes TO assistant_gestion;
