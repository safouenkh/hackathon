-- =====================================================================
-- Migration 0022 : lecture OCR des PDF scannés   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Décision de Safouen (29/11/2026, « oui vas-y pour tout ») : un PDF sans texte (scanné) déposé dans l'admin ou lu
-- depuis un lien est lu par OCR, en local (aucun document ne sort de la machine), dans un processus séparé de l'API ;
-- le texte est indexé tout de suite avec l'avertissement « texte non relu », et les pages mal lues sont marquées
-- « à vérifier ». Les 23 cahiers du paquet GraphRAG ne sont lus qu'à titre de comparaison (rien n'est remplacé).
--
-- Principes :
-- - Une lecture remplit le texte d'une version qui n'en a pas (full_text NULL) : la version reste celle du fichier
--   déposé ; la provenance dit « texte obtenu par OCR (moteur, langue, date), non relu ».
-- - Une seule lecture en attente ou en cours par version (index unique partiel).
-- - L'espace admin (`assistant_gestion`) demande une lecture et suit son état ; il ne l'écrit pas. Le travail est fait
--   par scripts.lire_ocr avec le compte propriétaire de la base, comme les autres imports.
-- =====================================================================

CREATE TABLE assistant.lectures_ocr (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id       bigint NOT NULL REFERENCES assistant.documents (id) ON DELETE CASCADE,
    version_id        bigint NOT NULL REFERENCES assistant.document_versions (id) ON DELETE CASCADE,
    langue            text NOT NULL CHECK (langue IN ('fr', 'ar')),
    statut            text NOT NULL DEFAULT 'en_attente' CHECK (statut IN ('en_attente', 'en_cours', 'termine', 'echec')),
    moteur            text CHECK (moteur IS NULL OR length(moteur) <= 100),
    pages             integer CHECK (pages IS NULL OR pages >= 0),
    pages_a_verifier  integer[] NOT NULL DEFAULT '{}',
    score_moyen       real CHECK (score_moyen IS NULL OR score_moyen BETWEEN 0 AND 1),
    passages          integer CHECK (passages IS NULL OR passages >= 0),
    duree_s           real CHECK (duree_s IS NULL OR duree_s >= 0),
    erreur            text CHECK (erreur IS NULL OR length(erreur) <= 500),
    demande_par       text NOT NULL CHECK (length(btrim(demande_par)) BETWEEN 1 AND 100),
    demande_le        timestamptz NOT NULL DEFAULT now(),
    debut_le          timestamptz,
    fin_le            timestamptz,
    CHECK ((statut IN ('termine', 'echec')) = (fin_le IS NOT NULL)),
    CHECK (statut <> 'echec' OR erreur IS NOT NULL)
);
CREATE UNIQUE INDEX lectures_ocr_une_active ON assistant.lectures_ocr (version_id)
    WHERE statut IN ('en_attente', 'en_cours');
CREATE INDEX lectures_ocr_file ON assistant.lectures_ocr (statut, demande_le);

-- Espace admin : demander une lecture (insertion) et suivre l'état ; rien d'autre.
GRANT SELECT, INSERT ON assistant.lectures_ocr TO assistant_gestion;
