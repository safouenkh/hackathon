-- =====================================================================
-- Migration 0014 : l'espace admin lit les formulaires reçus (demandes)        (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Demande de Safouen (28/11/2026) : l'onglet « Formulaires » montre les formulaires remplis et envoyés par les
-- investisseurs ; l'admin de l'AFI y a accès.
--
-- Principes :
-- - L'accord que le client accepte sur la page formulaire (consentement.json, version 2026-11-27) dit que ses
--   coordonnées sont « transmises à l'Agence Foncière Industrielle (AFI), uniquement pour traiter cette demande et
--   me recontacter » : l'admin de l'AFI peut donc les lire. Chaque ouverture d'une demande qui a un contact est
--   écrite au journal (qui, quand, quelle demande), dans la même transaction que la lecture.
-- - Toujours en lecture seule pour l'admin : il ne modifie ni ne supprime une demande ou un contact.
-- - Les CIN, passeports et signatures ne sont toujours pas enregistrés (déclencheur de la migration 0002).
-- - Le lien d'une demande avec le compte du promoteur viendra avec le site de l'équipe (comptes promoteurs).
-- =====================================================================

-- Avant : seulement (id, reference, parcours_id, formulaire_id, langue, statut, envoyee_le) — migration 0009.
GRANT SELECT ON assistant.demandes, assistant.demande_contacts TO assistant_gestion;

-- Libellés des champs pour afficher la demande comme le formulaire officiel.
GRANT SELECT ON assistant.formulaire_champs, assistant.formulaire_champ_libelles, assistant.formulaire_sections,
                assistant.formulaire_section_libelles
TO assistant_gestion;
