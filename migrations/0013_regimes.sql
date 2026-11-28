-- =====================================================================
-- Migration 0013 : ancien et nouveau régime d'incitation, décisions de l'admin   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Décisions de Safouen (28/11/2026, docs/decisions_regime_ancien.md) :
-- - remplacer, pas supprimer : un texte de l'ancien régime reste en base ; il ne sert qu'aux projets anciens et
--   pointe vers la règle qui le remplace ;
-- - la phrase « l'ancien code a été remplacé par la loi 2016-71 » vient d'une SOURCE en base, jamais du code :
--   `source_cle` désigne le document (clé stable, survit aux réimports) et `citation` la phrase exacte ; l'outil
--   vérifie à chaque lecture que la phrase figure dans la dernière version de ce document ;
-- - décision de l'admin dans une table séparée, rattachée au TEXTE du passage (empreinte SHA-256 des mots) et non
--   à l'identifiant du passage : un nouveau découpage supprime et réinsère les passages ; un passage identique
--   retrouve sa décision, un passage modifié redevient « à relire » (l'ancienne décision reste dans le journal).
-- =====================================================================

CREATE TABLE assistant.regimes_juridiques (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code          text NOT NULL UNIQUE CHECK (code ~ '^[a-z][a-z0-9_]{1,40}$'),
    intitule      text NOT NULL CHECK (btrim(intitule) <> '' AND length(intitule) <= 300),
    -- Expression régulière (syntaxe Python, sans casse) qui reconnaît un texte relevant de ce régime.
    motif         text NOT NULL CHECK (btrim(motif) <> '' AND length(motif) <= 500),
    en_vigueur    boolean NOT NULL,
    remplace_par  bigint REFERENCES assistant.regimes_juridiques (id),
    source_cle    text,                       -- assistant.documents.cle du document qui dit le remplacement
    citation      text CHECK (citation IS NULL OR length(citation) BETWEEN 20 AND 1000),
    cree_par      text NOT NULL,
    cree_le       timestamptz NOT NULL DEFAULT now(),
    modifie_par   text,
    modifie_le    timestamptz,
    CHECK ((source_cle IS NULL) = (citation IS NULL)),
    CHECK (remplace_par IS NULL OR (NOT en_vigueur AND citation IS NOT NULL)),
    CHECK (remplace_par IS DISTINCT FROM id)
);

-- Régimes connus le 28/11 : citation tirée de la fiche AFI n° 55 (afi.chatbot_connaissances, validée par l'AFI,
-- mise à jour le 23/09/2026) : « … pris sous l'ancien Code d'incitation aux investissements, remplacé depuis 2017
-- par la loi de l'investissement n° 2016-71 … ».
INSERT INTO assistant.regimes_juridiques (code, intitule, motif, en_vigueur, cree_par) VALUES
    ('loi_2016_71', 'Loi de l''investissement n° 2016-71 du 30 septembre 2016', '2016\s*-\s*71', true,
     'migration 0013 (décision du 28/11/2026)');
INSERT INTO assistant.regimes_juridiques (code, intitule, motif, en_vigueur, remplace_par, source_cle, citation, cree_par)
SELECT 'loi_93_120', 'Code d''incitation aux investissements (loi n° 93-120 du 27 décembre 1993)',
       '93\s*-\s*120|code\s+d.incitations?\s+aux\s+investissements', false, id, 'connaissance:55',
       'ancien Code d''incitation aux investissements, remplacé depuis 2017 par la loi de l''investissement n° 2016-71',
       'migration 0013 (décision du 28/11/2026)'
FROM assistant.regimes_juridiques WHERE code = 'loi_2016_71';

CREATE TABLE assistant.decisions_passages (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id           bigint NOT NULL REFERENCES assistant.documents (id),
    empreinte             text NOT NULL CHECK (empreinte ~ '^[0-9a-f]{64}$'),   -- SHA-256 des mots du passage
    extrait               text NOT NULL CHECK (length(extrait) BETWEEN 1 AND 8000),  -- texte au moment de la décision
    decision              text NOT NULL CHECK (decision IN ('regime_actuel', 'ancien_regime')),
    regime_id             bigint REFERENCES assistant.regimes_juridiques (id),
    remplace_par_document bigint REFERENCES assistant.documents (id),          -- règle actuelle qui le remplace
    note                  text CHECK (note IS NULL OR length(note) <= 1000),
    actif                 boolean NOT NULL DEFAULT true,
    decide_par            text NOT NULL,
    decide_le             timestamptz NOT NULL DEFAULT now(),
    CHECK (decision = 'ancien_regime' OR (regime_id IS NULL AND remplace_par_document IS NULL)),
    CHECK (remplace_par_document IS DISTINCT FROM document_id)
);
CREATE UNIQUE INDEX decisions_passages_une_active ON assistant.decisions_passages (document_id, empreinte) WHERE actif;

GRANT SELECT ON assistant.regimes_juridiques, assistant.decisions_passages TO assistant_lecture;
GRANT SELECT, INSERT ON assistant.regimes_juridiques, assistant.decisions_passages TO assistant_gestion;
GRANT UPDATE (intitule, motif, en_vigueur, remplace_par, source_cle, citation, modifie_par, modifie_le)
    ON assistant.regimes_juridiques TO assistant_gestion;
GRANT UPDATE (actif) ON assistant.decisions_passages TO assistant_gestion;
