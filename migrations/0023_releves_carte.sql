-- =====================================================================
-- Migration 0023 : relevés de la carte publique des lots   (schéma `assistant`)
--
-- Application : .venv\Scripts\python.exe -m scripts.migrer --appliquer
--
-- Décisions de Safouen (29/11/2026, « ok lance la mise à jour de la carte ») :
-- - la carte publique de l'AFI (afi.e-industrie.gov.tn) passe AVANT le dump pour le statut et le prix d'un lot,
--   avec sa source et sa date ; un relevé n'est utilisé qu'après le clic « Appliquer » d'un agent AFI ;
-- - un lot que le dump donne disponible ou aux enchères mais absent de la carte appliquée : statut « inconnu » ;
-- - un lot d'une zone masquée sur la carte publique (zones.zone_show = 0) n'est plus proposé comme disponible.
--
-- Principes :
-- - les tables AFI (schéma `afi`) ne sont jamais modifiées : un relevé est gardé à côté, entier, et les outils lisent
--   « carte appliquée, sinon dump » ;
-- - seuls des champs publics de la carte sont gardés (zone, numéro, étape, surface, prix) : jamais un nom de
--   promoteur, un contrat ou un projet, même si la carte les envoyait ;
-- - un relevé est fait par scripts.relever_carte avec le compte propriétaire de la base, comme les autres imports ;
--   l'espace admin (`assistant_gestion`) le lance, le compare, l'applique ou le retire, rien d'autre ;
-- - retirer l'application rend la main au dump ; les relevés anciens restent pour l'historique.
-- =====================================================================

CREATE TABLE assistant.releves_carte (
    id                   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_url           text NOT NULL CHECK (source_url ~ '^https?://' AND length(source_url) <= 300),
    statut               text NOT NULL DEFAULT 'en_cours' CHECK (statut IN ('en_cours', 'termine', 'echec')),
    demande_par          text NOT NULL CHECK (length(btrim(demande_par)) BETWEEN 1 AND 100),
    debut_le             timestamptz NOT NULL DEFAULT now(),
    fin_le               timestamptz,
    robots_txt           text CHECK (robots_txt IS NULL OR robots_txt IN ('lu', 'indisponible')),
    zones                integer CHECK (zones IS NULL OR zones >= 0),
    lots                 integer CHECK (lots IS NULL OR lots >= 0),
    zones_sans_geometrie integer[] NOT NULL DEFAULT '{}',    -- zones dont la carte n'a rendu aucun lot dessiné
    bilan                jsonb,                              -- écarts avec le dump, comptés à la fin du relevé
    erreur               text CHECK (erreur IS NULL OR length(erreur) <= 500),
    applique_le          timestamptz,
    applique_par         text CHECK (applique_par IS NULL OR length(btrim(applique_par)) BETWEEN 1 AND 100),
    CHECK ((statut IN ('termine', 'echec')) = (fin_le IS NOT NULL)),
    CHECK (statut <> 'echec' OR erreur IS NOT NULL),
    CHECK (applique_le IS NULL OR statut = 'termine'),
    CHECK ((applique_le IS NULL) = (applique_par IS NULL))
);
CREATE UNIQUE INDEX releves_carte_un_en_cours ON assistant.releves_carte ((true)) WHERE statut = 'en_cours';

CREATE TABLE assistant.carte_zones (
    releve_id    bigint NOT NULL REFERENCES assistant.releves_carte (id) ON DELETE CASCADE,
    zone_id      integer NOT NULL CHECK (zone_id > 0),
    nom          text CHECK (nom IS NULL OR length(nom) <= 200),
    prix_dt_m2   numeric(12, 3) CHECK (prix_dt_m2 IS NULL OR prix_dt_m2 >= 0),
    nb_lots      integer CHECK (nb_lots IS NULL OR nb_lots >= 0),     -- nombre affiché par la carte
    PRIMARY KEY (releve_id, zone_id)
);

CREATE TABLE assistant.carte_lots (
    releve_id    bigint NOT NULL REFERENCES assistant.releves_carte (id) ON DELETE CASCADE,
    lot_id       integer NOT NULL CHECK (lot_id > 0),
    zone_id      integer NOT NULL CHECK (zone_id > 0),
    numero       text CHECK (numero IS NULL OR length(numero) <= 40),
    etape        integer,                                             -- LOT_ETAPE de la carte (même code que le dump)
    surface_m2   integer CHECK (surface_m2 IS NULL OR surface_m2 >= 0),
    prix_dt_m2   numeric(12, 3) CHECK (prix_dt_m2 IS NULL OR prix_dt_m2 >= 0),
    source       text NOT NULL CHECK (source IN ('geometrie', 'liste')),  -- lots_kml.php (tous) ou lots.php (disponibles)
    PRIMARY KEY (releve_id, lot_id)
);
CREATE INDEX carte_lots_zone ON assistant.carte_lots (releve_id, zone_id);

-- Le relevé appliqué (le plus récent appliqué) ; aucune ligne : les outils lisent le dump seul.
CREATE VIEW assistant.carte_appliquee AS
    SELECT id, source_url, fin_le, applique_le, applique_par
    FROM assistant.releves_carte
    WHERE applique_le IS NOT NULL
    ORDER BY applique_le DESC, id DESC
    LIMIT 1;

GRANT SELECT ON assistant.releves_carte, assistant.carte_zones, assistant.carte_lots, assistant.carte_appliquee
    TO assistant_lecture, assistant_gestion;
GRANT UPDATE (applique_le, applique_par) ON assistant.releves_carte TO assistant_gestion;
