-- Step 3 schema (SRS section 5.1, no soil table). Safe to re-run.
-- Note: IF NOT EXISTS does not alter a table that already exists.
BEGIN;

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA IF NOT EXISTS ops;      -- sources, runs, rejected records
CREATE SCHEMA IF NOT EXISTS curated;  -- validated data
CREATE SCHEMA IF NOT EXISTS ml;       -- features, models, predictions (Steps 7-8)

CREATE TABLE IF NOT EXISTS ops.source (
    source_id  text PRIMARY KEY,
    name       text NOT NULL,
    version    text NOT NULL,
    license    text NOT NULL,
    uri        text NOT NULL
);

CREATE TABLE IF NOT EXISTS ops.ingestion_run (
    run_id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id     text NOT NULL REFERENCES ops.source,
    job           text NOT NULL,
    started_at    timestamptz NOT NULL DEFAULT now(),
    finished_at   timestamptz,
    status        text NOT NULL CHECK (status IN ('running','succeeded','failed')),
    checksum      text,
    rows_read     bigint,
    rows_inserted bigint,
    rows_rejected bigint,
    error         text
);

CREATE TABLE IF NOT EXISTS ops.quarantine (
    quarantine_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id        bigint NOT NULL REFERENCES ops.ingestion_run,
    entity        text NOT NULL,
    record_key    text NOT NULL,
    reason        text NOT NULL,
    payload       jsonb,
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS curated.site (
    site_id             text PRIMARY KEY,
    latitude            double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude           double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    coordinate_accuracy text,
    crs                 text NOT NULL DEFAULT 'EPSG:4326',
    geom geometry(Point, 4326) GENERATED ALWAYS AS
        (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)) STORED
);

CREATE TABLE IF NOT EXISTS curated.plot (
    plot_id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id         text NOT NULL REFERENCES ops.source,
    source_plot_uid   text NOT NULL,
    site_id           text NOT NULL REFERENCES curated.site,
    season            smallint NOT NULL,        -- harvest year
    yearsite_uid      text NOT NULL,
    sowing_date       date NOT NULL,
    harvest_date      date,                     -- never a model feature
    genotype_id       text NOT NULL,
    is_check_genotype boolean NOT NULL,
    spatial_check     boolean NOT NULL,
    hf_split          text NOT NULL CHECK (hf_split IN ('train','validation','test_plot',
                        'test_genotype','test_environment','test_genotype_environment')),
    plot_number       integer,
    range_no          integer,
    row_no            integer,
    lot               integer,
    geom              geometry(Point, 4326),
    UNIQUE (source_id, source_plot_uid),
    CHECK (harvest_date > sowing_date)
);

CREATE TABLE IF NOT EXISTS curated.image (
    image_id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plot_id         bigint NOT NULL REFERENCES curated.plot,
    source_id       text NOT NULL REFERENCES ops.source,
    captured_at     timestamp NOT NULL,         -- time zone UNVERIFIED
    object_uri      text NOT NULL UNIQUE,
    local_path      text,
    checksum_sha256 text CHECK (checksum_sha256 ~ '^[0-9a-f]{64}$'),
    CHECK (local_path IS NULL OR checksum_sha256 IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS image_plot_time_idx ON curated.image (plot_id, captured_at);

CREATE TABLE IF NOT EXISTS curated.trait (
    trait_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plot_id     bigint NOT NULL REFERENCES curated.plot,
    source_id   text NOT NULL REFERENCES ops.source,
    trait_name  text NOT NULL CHECK (right(trait_name, 5) <> '_blue'),
    observed_at date,
    obs_seq     smallint NOT NULL DEFAULT 1,    -- repeats on the same date
    value       double precision NOT NULL
                CHECK (value NOT IN ('NaN','Infinity','-Infinity')),
    unit        text NOT NULL,
    method_id   integer NOT NULL,
    method_name text,
    UNIQUE NULLS NOT DISTINCT (plot_id, trait_name, observed_at, method_id, obs_seq),
    CHECK (trait_name <> 'canopy_cover' OR value BETWEEN 0 AND 1),
    CHECK (trait_name NOT IN ('yield','yield_adjusted','spike_count') OR value >= 0)
);

CREATE TABLE IF NOT EXISTS curated.weather_daily (
    source_id   text NOT NULL REFERENCES ops.source,
    grid_id     text NOT NULL,                  -- station or grid cell
    site_id     text NOT NULL REFERENCES curated.site,
    date        date NOT NULL,
    variable    text NOT NULL,                  -- e.g. air_temp_2m_mean
    value       double precision CHECK (value NOT IN ('NaN','Infinity','-Infinity')),
    unit        text NOT NULL,
    n_obs       smallint NOT NULL CHECK (n_obs >= 0),
    is_complete boolean NOT NULL,
    PRIMARY KEY (source_id, grid_id, date, variable),
    CHECK (value IS NOT NULL OR NOT is_complete)
);

CREATE TABLE IF NOT EXISTS ml.model_registry (
    model_version         text PRIMARY KEY,
    task                  text NOT NULL,
    artifact_uri          text NOT NULL,
    training_data_version text NOT NULL,
    metrics               jsonb,
    created_at            timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ml.feature_snapshot (
    plot_id         bigint NOT NULL REFERENCES curated.plot,
    cutoff          date NOT NULL,
    feature_version text NOT NULL,
    features        jsonb NOT NULL,
    PRIMARY KEY (plot_id, cutoff, feature_version)
);

-- Kept apart from features so inference inputs can never include the target.
CREATE TABLE IF NOT EXISTS ml.feature_target (
    plot_id         bigint NOT NULL,
    cutoff          date NOT NULL,
    feature_version text NOT NULL,
    target          double precision NOT NULL,
    PRIMARY KEY (plot_id, cutoff, feature_version),
    FOREIGN KEY (plot_id, cutoff, feature_version) REFERENCES ml.feature_snapshot
);

CREATE TABLE IF NOT EXISTS ml.prediction (
    prediction_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    image_id      bigint REFERENCES curated.image,
    plot_id       bigint REFERENCES curated.plot,
    model_version text NOT NULL REFERENCES ml.model_registry,
    cutoff        date,
    value         jsonb NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(image_id, plot_id) = 1)
);

COMMIT;