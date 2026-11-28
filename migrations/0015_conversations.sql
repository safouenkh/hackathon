-- =====================================================================
-- Migration 0015 : bulle Dalila du site — comptes promoteurs, visiteurs, conversations   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Décisions de Safouen (28/11/2026) :
-- - comptes promoteurs par e-mail + mot de passe (A1 : créés par nous, le site de l'équipe n'en a pas) ;
-- - un promoteur connecté retrouve l'historique de ses conversations ;
-- - conservation : conversations des visiteurs 30 jours (après leur dernier message), celles des promoteurs
--   jusqu'à ce qu'ils les suppriment ; un compte se désactive (l'admin), il ne se supprime pas d'ici.
--
-- Principes :
-- - Mot de passe jamais en clair : empreinte scrypt (même format que les comptes admin, migration 0009).
-- - Sessions et visiteurs : seule l'empreinte SHA-256 du jeton est en base ; le jeton reste dans un cookie HttpOnly.
-- - Le texte d'un message est celui envoyé au modèle : les données personnelles reconnues sont déjà remplacées
--   par des marques ([téléphone masqué]…) ; CIN, passeport, contact se saisissent seulement sur la page formulaire.
-- - Le rôle d'écriture du backend (`assistant_ecriture`) gère comptes, sessions et conversations ; l'admin
--   (`assistant_gestion`) les lit (jamais l'empreinte du mot de passe) et peut seulement désactiver un compte.
-- =====================================================================

CREATE TABLE assistant.promoteurs (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email               text NOT NULL UNIQUE
                        CHECK (email = lower(email) AND length(email) <= 254
                               AND email ~ '^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$'),
    nom_affiche         text CHECK (nom_affiche IS NULL OR length(btrim(nom_affiche)) BETWEEN 1 AND 80),
    mot_de_passe        text NOT NULL CHECK (mot_de_passe ~ '^scrypt\$\d+\$\d+\$\d+\$[0-9a-f]{32}\$[0-9a-f]{128}$'),
    accord_version      text NOT NULL,                     -- texte accepté à l'inscription (comptes.json)
    accord_le           timestamptz NOT NULL DEFAULT now(),
    actif               boolean NOT NULL DEFAULT true,
    cree_le             timestamptz NOT NULL DEFAULT now(),
    derniere_connexion  timestamptz,
    desactive_par       text,
    desactive_le        timestamptz
);

CREATE TABLE assistant.promoteur_sessions (
    jeton_sha256  text PRIMARY KEY CHECK (jeton_sha256 ~ '^[0-9a-f]{64}$'),
    promoteur_id  bigint NOT NULL REFERENCES assistant.promoteurs (id) ON DELETE CASCADE,
    cree_le       timestamptz NOT NULL DEFAULT now(),
    expire_le     timestamptz NOT NULL,
    CHECK (expire_le > cree_le)
);
CREATE INDEX promoteur_sessions_promoteur ON assistant.promoteur_sessions (promoteur_id);

-- Navigateur sans compte (cookie anonyme). `promoteur_id` : rattaché à un compte après connexion sur ce navigateur.
CREATE TABLE assistant.visiteurs (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    jeton_sha256  text NOT NULL UNIQUE CHECK (jeton_sha256 ~ '^[0-9a-f]{64}$'),
    cree_le       timestamptz NOT NULL DEFAULT now(),
    vu_le         timestamptz NOT NULL DEFAULT now(),
    promoteur_id  bigint REFERENCES assistant.promoteurs (id) ON DELETE SET NULL
);
CREATE INDEX visiteurs_vu_le ON assistant.visiteurs (vu_le);

CREATE TABLE assistant.conversations (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    visiteur_id      bigint REFERENCES assistant.visiteurs (id) ON DELETE CASCADE,
    promoteur_id     bigint REFERENCES assistant.promoteurs (id) ON DELETE CASCADE,
    titre            text CHECK (titre IS NULL OR length(titre) <= 120),
    langue           text CHECK (langue IS NULL OR length(langue) <= 20),
    cree_le          timestamptz NOT NULL DEFAULT now(),
    mise_a_jour_le   timestamptz NOT NULL DEFAULT now(),
    CHECK (visiteur_id IS NOT NULL OR promoteur_id IS NOT NULL)
);
CREATE INDEX conversations_promoteur ON assistant.conversations (promoteur_id, mise_a_jour_le DESC);
CREATE INDEX conversations_visiteur ON assistant.conversations (visiteur_id, mise_a_jour_le DESC);
CREATE INDEX conversations_mise_a_jour ON assistant.conversations (mise_a_jour_le);

CREATE TABLE assistant.conversation_messages (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id   uuid NOT NULL REFERENCES assistant.conversations (id) ON DELETE CASCADE,
    role              text NOT NULL CHECK (role IN ('utilisateur', 'dalila')),
    texte             text NOT NULL CHECK (length(texte) BETWEEN 1 AND 20000),
    langue            text CHECK (langue IS NULL OR length(langue) <= 20),
    donnees_masquees  text[] NOT NULL DEFAULT '{}',         -- types de données personnelles retirées
    outils            jsonb NOT NULL DEFAULT '[]'::jsonb    -- [{outil, arguments}] : le besoin exprimé (profil)
                      CHECK (jsonb_typeof(outils) = 'array'),
    sources           jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(sources) = 'array'),
    a_confirmer       jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(a_confirmer) = 'array'),
    controle_ok       boolean,
    duree_ms          integer CHECK (duree_ms IS NULL OR duree_ms >= 0),
    modele            text,
    cree_le           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX conversation_messages_conversation ON assistant.conversation_messages (conversation_id, id);

-- ---------------------------------------------------------------------
-- Droits
-- ---------------------------------------------------------------------

-- Backend public (bulle) : comptes, sessions, visiteurs, conversations de leurs propriétaires.
GRANT SELECT, INSERT ON assistant.promoteurs TO assistant_ecriture;
GRANT UPDATE (derniere_connexion) ON assistant.promoteurs TO assistant_ecriture;
GRANT SELECT, INSERT, DELETE ON assistant.promoteur_sessions TO assistant_ecriture;
GRANT SELECT, INSERT, DELETE ON assistant.visiteurs TO assistant_ecriture;
GRANT UPDATE (vu_le, promoteur_id) ON assistant.visiteurs TO assistant_ecriture;
GRANT SELECT, INSERT, DELETE ON assistant.conversations TO assistant_ecriture;
GRANT UPDATE (promoteur_id, titre, langue, mise_a_jour_le) ON assistant.conversations TO assistant_ecriture;
GRANT SELECT, INSERT, DELETE ON assistant.conversation_messages TO assistant_ecriture;

-- Espace admin : lecture (sans l'empreinte du mot de passe) ; désactiver ou réactiver un compte.
GRANT SELECT (id, email, nom_affiche, accord_version, accord_le, actif, cree_le, derniere_connexion,
              desactive_par, desactive_le) ON assistant.promoteurs TO assistant_gestion;
GRANT UPDATE (actif, desactive_par, desactive_le) ON assistant.promoteurs TO assistant_gestion;
GRANT DELETE ON assistant.promoteur_sessions TO assistant_gestion;       -- désactiver ferme ses sessions
GRANT SELECT (promoteur_id, expire_le) ON assistant.promoteur_sessions TO assistant_gestion;
GRANT SELECT ON assistant.visiteurs, assistant.conversations, assistant.conversation_messages TO assistant_gestion;
