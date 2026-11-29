-- =====================================================================
-- Migration 0017 : banque de questions de l'entretien guidé   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
-- Remplissage  : .venv\Scripts\python.exe -m scripts.importer_entretien   (fichier entretien/questions.json)
--
-- Demande de Safouen (29/11/2026) : Dalila mène un entretien de 10 questions au plus et remet une étude imprimable.
-- Banque validée par Safouen le 29/11/2026 (docs/entretien_questions.md).
--
-- Principes :
-- - Rien en dur : questions, choix, libellés (fr, ar, en) et conditions sont ici ; le code ne garde que la logique
--   (choisir les questions dont la condition est remplie, dans l'ordre de priorité, 10 au plus).
-- - Condition (jsonb) : {} = toujours ; {"code": c, "parmi": [...]} ; {"code": c, "sauf": [...]} ;
--   {"tous": [conditions]} ; {"un_de": [conditions]}. Valeurs = valeurs des choix (stables), jamais des libellés.
-- - Aucune question sur l'identité (contrôlé aussi par l'outil poser_questions).
-- - Chaque ligne garde sa source (document de la banque) et à quoi elle sert (argument d'un outil).
-- =====================================================================

CREATE TABLE assistant.entretien_questions (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code         text NOT NULL UNIQUE CHECK (code ~ '^[a-z][a-z0-9_]{1,29}$'),
    priorite     integer NOT NULL CHECK (priorite > 0),
    type         text NOT NULL CHECK (type IN ('choix', 'choix_multiple', 'texte', 'nombre')),
    libelles     jsonb NOT NULL CHECK (jsonb_typeof(libelles) = 'object' AND libelles ? 'fr'),
    choix        jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(choix) = 'array'),
    unite        text CHECK (unite IS NULL OR length(unite) <= 15),
    condition    jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(condition) = 'object'),
    sert_a       text NOT NULL CHECK (length(btrim(sert_a)) > 0),
    source       text NOT NULL CHECK (length(btrim(source)) > 0),
    actif        boolean NOT NULL DEFAULT true,
    modifie_par  text NOT NULL,
    modifie_le   timestamptz NOT NULL DEFAULT now(),
    CHECK ((type IN ('choix', 'choix_multiple')) = (jsonb_array_length(choix) >= 2)),
    CHECK (jsonb_array_length(choix) <= 8)
);

-- Outils de Dalila (lecture seule) et espace admin (lecture ; activer, désactiver, reformuler, réordonner).
GRANT SELECT ON assistant.entretien_questions TO assistant_lecture;
GRANT SELECT ON assistant.entretien_questions TO assistant_gestion;
GRANT UPDATE (priorite, libelles, choix, condition, actif, modifie_par, modifie_le)
    ON assistant.entretien_questions TO assistant_gestion;
