-- ---------------------------------------------------------------------------
-- GeoNearby — initialisation de la base PostGIS
-- ---------------------------------------------------------------------------
-- Exécuté automatiquement par l'image `postgis/postgis` au premier démarrage
-- du conteneur (monté dans /docker-entrypoint-initdb.d/).
-- ---------------------------------------------------------------------------

-- PostGIS : types geography/geometry et fonctions spatiales (ST_DWithin...).
CREATE EXTENSION IF NOT EXISTS postgis;

-- Statistiques d'optimisation du planificateur sur les index spatiaux.
CREATE EXTENSION IF NOT EXISTS postgis_topology;

-- Recherche floue sur les noms de services (améliore l'autocomplétion).
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- Identifiants uniques (UUID) pour de futures clés publiques.
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Index trigramme sur les noms de services : accélère les recherches ILIKE.
-- La table peut ne pas exister lors de la toute première exécution (les
-- migrations ne sont pas encore passées) : on protège donc l'instruction.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_name = 'services_service'
    ) THEN
        CREATE INDEX IF NOT EXISTS service_name_trgm_idx
            ON services_service USING gin (name gin_trgm_ops);
    END IF;
END
$$;

-- Journalise la version installée (visible dans les logs du conteneur).
DO $$
BEGIN
    RAISE NOTICE 'GeoNearby : PostGIS % initialisé.', postgis_version();
END
$$;
