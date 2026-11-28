-- =====================================================================
-- Migration 0007 : fichiers rangés dans le dossier de l'application (stockage/)   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Principes :
-- - Toujours aucune table ni clé étrangère vers le schéma `afi`.
-- - Le fichier reste sur disque (hors Git) ; la base garde son chemin RELATIF au dossier de stockage,
--   son empreinte SHA-256 et le document (et la version) auquel il appartient.
-- - Un fichier sans document (note de lecture, par ex.) est gardé et listé : rien n'est ignoré.
-- - L'espace admin (catégories, connexion, journal) passe en 0008.
-- =====================================================================

CREATE TABLE assistant.fichiers (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id    bigint REFERENCES assistant.documents (id),
    version_id     bigint REFERENCES assistant.document_versions (id),
    role           text NOT NULL CHECK (role IN ('original', 'texte', 'annexe')),
    chemin         text NOT NULL UNIQUE                          -- « documents/12/v1/nom.pdf »
                   CHECK (chemin !~ '^([/\\]|[A-Za-z]:)' AND chemin !~ '(^|[/\\])\.\.([/\\]|$)'),
    nom_origine    text NOT NULL,
    media_type     text NOT NULL,
    taille         bigint NOT NULL CHECK (taille >= 0),
    sha256         text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    importe_de     text,                                         -- chemin d'origine (relatif au projet)
    ajoute_par     text NOT NULL,
    ajoute_le      timestamptz NOT NULL DEFAULT now(),
    CHECK (version_id IS NULL OR document_id IS NOT NULL)
);
CREATE INDEX fichiers_document ON assistant.fichiers (document_id, version_id);

GRANT SELECT ON assistant.fichiers TO assistant_lecture;
