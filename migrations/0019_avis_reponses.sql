-- =====================================================================
-- Migration 0019 : avis sur les réponses de Dalila (« Donner son avis »)   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Demande de Safouen (29/11/2026), cas d'utilisation 8 : le visiteur ou le promoteur juge une réponse utile ou pas
-- utile (pouce levé / baissé), avec une raison et un commentaire facultatifs. Un avis négatif est un SIGNAL pour
-- l'apprentissage (migration 0020) : il ne change jamais rien à lui seul.
--
-- Principes :
-- - Un avis par réponse de Dalila, modifiable ou retirable par le propriétaire de la conversation (contrôlé par l'API ;
--   la base vérifie que l'avis porte sur une réponse de Dalila, jamais sur un message de l'investisseur).
-- - Commentaire : 300 caractères au plus, données personnelles déjà remplacées par des marques (comme le chat) ;
--   `donnees_masquees` garde seulement les types retirés.
-- - L'avis suit la conversation : supprimé avec elle (conservation des visiteurs, suppression par le promoteur).
-- =====================================================================

CREATE TABLE assistant.avis_reponses (
    message_id        bigint PRIMARY KEY REFERENCES assistant.conversation_messages (id) ON DELETE CASCADE,
    conversation_id   uuid NOT NULL REFERENCES assistant.conversations (id) ON DELETE CASCADE,
    valeur            smallint NOT NULL CHECK (valeur IN (-1, 1)),
    raison            text CHECK (raison IN ('pas_compris', 'information_fausse', 'incomplete', 'autre')),
    commentaire       text CHECK (commentaire IS NULL OR length(btrim(commentaire)) BETWEEN 1 AND 300),
    donnees_masquees  text[] NOT NULL DEFAULT '{}',
    cree_le           timestamptz NOT NULL DEFAULT now(),
    modifie_le        timestamptz NOT NULL DEFAULT now(),
    CHECK (valeur = -1 OR raison IS NULL)                     -- une raison seulement pour un avis négatif
);
CREATE INDEX avis_reponses_conversation ON assistant.avis_reponses (conversation_id);
CREATE INDEX avis_reponses_negatifs ON assistant.avis_reponses (modifie_le DESC) WHERE valeur = -1;

-- L'avis porte sur une réponse de Dalila de la même conversation.
CREATE FUNCTION assistant.controler_avis_reponse() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM assistant.conversation_messages m
                   WHERE m.id = NEW.message_id AND m.role = 'dalila' AND m.conversation_id = NEW.conversation_id) THEN
        RAISE EXCEPTION 'avis : le message % n''est pas une réponse de Dalila de cette conversation', NEW.message_id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION assistant.controler_avis_reponse() FROM PUBLIC;
CREATE TRIGGER avis_reponses_controle BEFORE INSERT OR UPDATE ON assistant.avis_reponses
    FOR EACH ROW EXECUTE FUNCTION assistant.controler_avis_reponse();

-- Backend public (bulle) : donner, modifier, retirer son avis. Espace admin : lecture.
GRANT SELECT, INSERT, DELETE ON assistant.avis_reponses TO assistant_ecriture;
GRANT UPDATE (valeur, raison, commentaire, donnees_masquees, modifie_le) ON assistant.avis_reponses TO assistant_ecriture;
GRANT SELECT ON assistant.avis_reponses TO assistant_gestion;
