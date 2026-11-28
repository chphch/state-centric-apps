-- Immich 1.105.1 on PostgreSQL 16: the tables its own migrations make, with no rows (pg_dump --schema-only of the
-- database immich_env.py up makes), owned by the app's database role immich_owner.
-- Made by apps/immich/1.105.1/pg_env.py dump; rebuild with `pg_env.py up` then `pg_env.py dump`. Step 2 of a port
-- runs it in each new database before pg.emit(create=False): rule_checker.py --setup <this file> --base public.
-- It needs pgvecto.rs (the `vectors` extension, preloaded with shared_preload_libraries=vectors.so) and
-- PL/Python (plpython3u, for the port's immich_encode_text): a server built from plain postgres:16
-- refuses its CREATE EXTENSION vectors; the release's database image has both.
-- pg_dump's psql-only lines (\restrict, \unrestrict) are left out so a driver can run it; RESET ALL at the end puts
-- back the session settings pg_dump changes (search_path, check_function_bodies, row_security).
DO $owner$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'immich_owner') THEN
  CREATE ROLE immich_owner NOLOGIN; END IF; END $owner$;
--
-- PostgreSQL database dump
--

-- Dumped from database version 16.8 (Debian 16.8-1.pgdg120+1)
-- Dumped by pg_dump version 16.8 (Debian 16.8-1.pgdg120+1)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: vectors; Type: SCHEMA; Schema: -; Owner: postgres
--

CREATE SCHEMA vectors;


ALTER SCHEMA vectors OWNER TO postgres;

--
-- Name: plpython3u; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS plpython3u WITH SCHEMA pg_catalog;


--
-- Name: EXTENSION plpython3u; Type: COMMENT; Schema: -; Owner: 
--

COMMENT ON EXTENSION plpython3u IS 'PL/Python3U untrusted procedural language';


--
-- Name: cube; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS cube WITH SCHEMA public;


--
-- Name: EXTENSION cube; Type: COMMENT; Schema: -; Owner: 
--

COMMENT ON EXTENSION cube IS 'data type for multidimensional cubes';


--
-- Name: earthdistance; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS earthdistance WITH SCHEMA public;


--
-- Name: EXTENSION earthdistance; Type: COMMENT; Schema: -; Owner: 
--

COMMENT ON EXTENSION earthdistance IS 'calculate great-circle distances on the surface of the Earth';


--
-- Name: pg_trgm; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;


--
-- Name: EXTENSION pg_trgm; Type: COMMENT; Schema: -; Owner: 
--

COMMENT ON EXTENSION pg_trgm IS 'text similarity measurement and index searching based on trigrams';


--
-- Name: unaccent; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA public;


--
-- Name: EXTENSION unaccent; Type: COMMENT; Schema: -; Owner: 
--

COMMENT ON EXTENSION unaccent IS 'text search dictionary that removes accents';


--
-- Name: uuid-ossp; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS "uuid-ossp" WITH SCHEMA public;


--
-- Name: EXTENSION "uuid-ossp"; Type: COMMENT; Schema: -; Owner: 
--

COMMENT ON EXTENSION "uuid-ossp" IS 'generate universally unique identifiers (UUIDs)';


--
-- Name: vectors; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS vectors WITH SCHEMA vectors;

-- the owner role's grants that up gives (immich_env.extensions_sql)
GRANT USAGE ON SCHEMA vectors TO immich_owner;
GRANT SELECT ON ALL TABLES IN SCHEMA vectors TO immich_owner;


--
-- Name: EXTENSION vectors; Type: COMMENT; Schema: -; Owner: 
--

COMMENT ON EXTENSION vectors IS 'vectors: Vector database plugin for Postgres, written in Rust, specifically designed for LLM';


--
-- Name: f_concat_ws(text, text[]); Type: FUNCTION; Schema: public; Owner: immich_owner
--

CREATE FUNCTION public.f_concat_ws(text, text[]) RETURNS text
    LANGUAGE sql IMMUTABLE PARALLEL SAFE
    AS $_$SELECT array_to_string($2, $1)$_$;


ALTER FUNCTION public.f_concat_ws(text, text[]) OWNER TO immich_owner;

--
-- Name: f_unaccent(text); Type: FUNCTION; Schema: public; Owner: immich_owner
--

CREATE FUNCTION public.f_unaccent(text) RETURNS text
    LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
    RETURN public.unaccent('public.unaccent'::regdictionary, $1);


ALTER FUNCTION public.f_unaccent(text) OWNER TO immich_owner;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: activity; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.activity (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    "createdAt" timestamp with time zone DEFAULT now() NOT NULL,
    "updatedAt" timestamp with time zone DEFAULT now() NOT NULL,
    "albumId" uuid NOT NULL,
    "userId" uuid NOT NULL,
    "assetId" uuid,
    comment text,
    "isLiked" boolean DEFAULT false NOT NULL,
    CONSTRAINT "CHK_2ab1e70f113f450eb40c1e3ec8" CHECK ((((comment IS NULL) AND ("isLiked" = true)) OR ((comment IS NOT NULL) AND ("isLiked" = false))))
);


ALTER TABLE public.activity OWNER TO immich_owner;

--
-- Name: albums; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.albums (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    "ownerId" uuid NOT NULL,
    "albumName" character varying DEFAULT 'Untitled Album'::character varying NOT NULL,
    "createdAt" timestamp with time zone DEFAULT now() NOT NULL,
    "albumThumbnailAssetId" uuid,
    "updatedAt" timestamp with time zone DEFAULT now() NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    "deletedAt" timestamp with time zone,
    "isActivityEnabled" boolean DEFAULT true NOT NULL,
    "order" character varying DEFAULT 'desc'::character varying NOT NULL
);


ALTER TABLE public.albums OWNER TO immich_owner;

--
-- Name: COLUMN albums."albumThumbnailAssetId"; Type: COMMENT; Schema: public; Owner: immich_owner
--

COMMENT ON COLUMN public.albums."albumThumbnailAssetId" IS 'Asset ID to be used as thumbnail';


--
-- Name: albums_assets_assets; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.albums_assets_assets (
    "albumsId" uuid NOT NULL,
    "assetsId" uuid NOT NULL
);


ALTER TABLE public.albums_assets_assets OWNER TO immich_owner;

--
-- Name: albums_shared_users_users; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.albums_shared_users_users (
    "albumsId" uuid NOT NULL,
    "usersId" uuid NOT NULL,
    role character varying DEFAULT 'editor'::character varying NOT NULL
);


ALTER TABLE public.albums_shared_users_users OWNER TO immich_owner;

--
-- Name: api_keys; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.api_keys (
    name character varying NOT NULL,
    key character varying NOT NULL,
    "userId" uuid NOT NULL,
    "createdAt" timestamp with time zone DEFAULT now() NOT NULL,
    "updatedAt" timestamp with time zone DEFAULT now() NOT NULL,
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL
);


ALTER TABLE public.api_keys OWNER TO immich_owner;

--
-- Name: asset_faces; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.asset_faces (
    "assetId" uuid NOT NULL,
    "personId" uuid,
    embedding vectors.vector(512) NOT NULL,
    "imageWidth" integer DEFAULT 0 NOT NULL,
    "imageHeight" integer DEFAULT 0 NOT NULL,
    "boundingBoxX1" integer DEFAULT 0 NOT NULL,
    "boundingBoxY1" integer DEFAULT 0 NOT NULL,
    "boundingBoxX2" integer DEFAULT 0 NOT NULL,
    "boundingBoxY2" integer DEFAULT 0 NOT NULL,
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL
);


ALTER TABLE public.asset_faces OWNER TO immich_owner;

--
-- Name: asset_job_status; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.asset_job_status (
    "assetId" uuid NOT NULL,
    "facesRecognizedAt" timestamp with time zone,
    "metadataExtractedAt" timestamp with time zone
);


ALTER TABLE public.asset_job_status OWNER TO immich_owner;

--
-- Name: asset_stack; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.asset_stack (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    "primaryAssetId" uuid NOT NULL
);


ALTER TABLE public.asset_stack OWNER TO immich_owner;

--
-- Name: assets; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.assets (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    "deviceAssetId" character varying NOT NULL,
    "ownerId" uuid NOT NULL,
    "deviceId" character varying NOT NULL,
    type character varying NOT NULL,
    "originalPath" character varying NOT NULL,
    "previewPath" character varying,
    "fileCreatedAt" timestamp with time zone NOT NULL,
    "fileModifiedAt" timestamp with time zone NOT NULL,
    "isFavorite" boolean DEFAULT false NOT NULL,
    duration character varying,
    "thumbnailPath" character varying DEFAULT ''::character varying,
    "encodedVideoPath" character varying DEFAULT ''::character varying,
    checksum bytea NOT NULL,
    "isVisible" boolean DEFAULT true NOT NULL,
    "livePhotoVideoId" uuid,
    "updatedAt" timestamp with time zone DEFAULT now() NOT NULL,
    "createdAt" timestamp with time zone DEFAULT now() NOT NULL,
    "isArchived" boolean DEFAULT false NOT NULL,
    "originalFileName" character varying NOT NULL,
    "sidecarPath" character varying,
    thumbhash bytea,
    "isOffline" boolean DEFAULT false NOT NULL,
    "libraryId" uuid NOT NULL,
    "isExternal" boolean DEFAULT false NOT NULL,
    "deletedAt" timestamp with time zone,
    "localDateTime" timestamp with time zone NOT NULL,
    "stackId" uuid
);


ALTER TABLE public.assets OWNER TO immich_owner;

--
-- Name: audit; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.audit (
    id integer NOT NULL,
    "entityType" character varying NOT NULL,
    "entityId" uuid NOT NULL,
    action character varying NOT NULL,
    "ownerId" uuid NOT NULL,
    "createdAt" timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE public.audit OWNER TO immich_owner;

--
-- Name: audit_id_seq; Type: SEQUENCE; Schema: public; Owner: immich_owner
--

CREATE SEQUENCE public.audit_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.audit_id_seq OWNER TO immich_owner;

--
-- Name: audit_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: immich_owner
--

ALTER SEQUENCE public.audit_id_seq OWNED BY public.audit.id;


--
-- Name: exif; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.exif (
    "assetId" uuid NOT NULL,
    make character varying,
    model character varying,
    "exifImageWidth" integer,
    "exifImageHeight" integer,
    "fileSizeInByte" bigint,
    orientation character varying,
    "dateTimeOriginal" timestamp with time zone,
    "modifyDate" timestamp with time zone,
    "lensModel" character varying,
    "fNumber" double precision,
    "focalLength" double precision,
    iso integer,
    latitude double precision,
    longitude double precision,
    city character varying,
    state character varying,
    country character varying,
    description text DEFAULT ''::text NOT NULL,
    fps double precision,
    "exposureTime" character varying,
    "livePhotoCID" character varying,
    "timeZone" character varying,
    "projectionType" character varying,
    "profileDescription" character varying,
    colorspace character varying,
    "bitsPerSample" integer,
    "autoStackId" character varying
);


ALTER TABLE public.exif OWNER TO immich_owner;

--
-- Name: geodata_places; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.geodata_places (
    id integer NOT NULL,
    name character varying(200) NOT NULL,
    longitude double precision NOT NULL,
    latitude double precision NOT NULL,
    "countryCode" character(2) NOT NULL,
    "admin1Code" character varying(20),
    "admin2Code" character varying(80),
    "modificationDate" date NOT NULL,
    "earthCoord" public.earth GENERATED ALWAYS AS (public.ll_to_earth(latitude, longitude)) STORED,
    "admin1Name" character varying,
    "admin2Name" character varying,
    "alternateNames" character varying
);


ALTER TABLE public.geodata_places OWNER TO immich_owner;

--
-- Name: libraries; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.libraries (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    name character varying NOT NULL,
    "ownerId" uuid NOT NULL,
    type character varying NOT NULL,
    "importPaths" text[] NOT NULL,
    "exclusionPatterns" text[] NOT NULL,
    "createdAt" timestamp with time zone DEFAULT now() NOT NULL,
    "updatedAt" timestamp with time zone DEFAULT now() NOT NULL,
    "deletedAt" timestamp with time zone,
    "refreshedAt" timestamp with time zone,
    "isVisible" boolean DEFAULT true NOT NULL
);


ALTER TABLE public.libraries OWNER TO immich_owner;

--
-- Name: memories; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.memories (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    "createdAt" timestamp with time zone DEFAULT now() NOT NULL,
    "updatedAt" timestamp with time zone DEFAULT now() NOT NULL,
    "deletedAt" timestamp with time zone,
    "ownerId" uuid NOT NULL,
    type character varying NOT NULL,
    data jsonb NOT NULL,
    "isSaved" boolean DEFAULT false NOT NULL,
    "memoryAt" timestamp with time zone NOT NULL,
    "seenAt" timestamp with time zone
);


ALTER TABLE public.memories OWNER TO immich_owner;

--
-- Name: memories_assets_assets; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.memories_assets_assets (
    "memoriesId" uuid NOT NULL,
    "assetsId" uuid NOT NULL
);


ALTER TABLE public.memories_assets_assets OWNER TO immich_owner;

--
-- Name: migrations; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.migrations (
    id integer NOT NULL,
    "timestamp" bigint NOT NULL,
    name character varying NOT NULL
);


ALTER TABLE public.migrations OWNER TO immich_owner;

--
-- Name: migrations_id_seq; Type: SEQUENCE; Schema: public; Owner: immich_owner
--

CREATE SEQUENCE public.migrations_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.migrations_id_seq OWNER TO immich_owner;

--
-- Name: migrations_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: immich_owner
--

ALTER SEQUENCE public.migrations_id_seq OWNED BY public.migrations.id;


--
-- Name: move_history; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.move_history (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    "entityId" character varying NOT NULL,
    "pathType" character varying NOT NULL,
    "oldPath" character varying NOT NULL,
    "newPath" character varying NOT NULL
);


ALTER TABLE public.move_history OWNER TO immich_owner;

--
-- Name: partners; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.partners (
    "sharedById" uuid NOT NULL,
    "sharedWithId" uuid NOT NULL,
    "createdAt" timestamp with time zone DEFAULT now() NOT NULL,
    "updatedAt" timestamp with time zone DEFAULT now() NOT NULL,
    "inTimeline" boolean DEFAULT false NOT NULL
);


ALTER TABLE public.partners OWNER TO immich_owner;

--
-- Name: person; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.person (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    "createdAt" timestamp with time zone DEFAULT now() NOT NULL,
    "updatedAt" timestamp with time zone DEFAULT now() NOT NULL,
    "ownerId" uuid NOT NULL,
    name character varying DEFAULT ''::character varying NOT NULL,
    "thumbnailPath" character varying DEFAULT ''::character varying NOT NULL,
    "isHidden" boolean DEFAULT false NOT NULL,
    "birthDate" date,
    "faceAssetId" uuid,
    CONSTRAINT "CHK_b0f82b0ed662bfc24fbb58bb45" CHECK (("birthDate" <= CURRENT_DATE))
);


ALTER TABLE public.person OWNER TO immich_owner;

--
-- Name: sessions; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.sessions (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    token character varying NOT NULL,
    "createdAt" timestamp with time zone DEFAULT now() NOT NULL,
    "updatedAt" timestamp with time zone DEFAULT now() NOT NULL,
    "userId" uuid NOT NULL,
    "deviceType" character varying DEFAULT ''::character varying NOT NULL,
    "deviceOS" character varying DEFAULT ''::character varying NOT NULL
);


ALTER TABLE public.sessions OWNER TO immich_owner;

--
-- Name: shared_link__asset; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.shared_link__asset (
    "assetsId" uuid NOT NULL,
    "sharedLinksId" uuid NOT NULL
);


ALTER TABLE public.shared_link__asset OWNER TO immich_owner;

--
-- Name: shared_links; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.shared_links (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    description character varying,
    "userId" uuid NOT NULL,
    key bytea NOT NULL,
    type character varying NOT NULL,
    "createdAt" timestamp with time zone DEFAULT now() NOT NULL,
    "expiresAt" timestamp with time zone,
    "allowUpload" boolean DEFAULT false NOT NULL,
    "albumId" uuid,
    "allowDownload" boolean DEFAULT true NOT NULL,
    "showExif" boolean DEFAULT true NOT NULL,
    password character varying
);


ALTER TABLE public.shared_links OWNER TO immich_owner;

--
-- Name: smart_info; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.smart_info (
    "assetId" uuid NOT NULL,
    tags text[],
    objects text[],
    "smartInfoTextSearchableColumn" tsvector GENERATED ALWAYS AS (to_tsvector('english'::regconfig, public.f_concat_ws(' '::text, (COALESCE(tags, ARRAY[]::text[]) || COALESCE(objects, ARRAY[]::text[]))))) STORED NOT NULL
);


ALTER TABLE public.smart_info OWNER TO immich_owner;

--
-- Name: smart_search; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.smart_search (
    "assetId" uuid NOT NULL,
    embedding vectors.vector(512) NOT NULL
);


ALTER TABLE public.smart_search OWNER TO immich_owner;

--
-- Name: socket_io_attachments; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.socket_io_attachments (
    id bigint NOT NULL,
    created_at timestamp with time zone DEFAULT now(),
    payload bytea
);


ALTER TABLE public.socket_io_attachments OWNER TO immich_owner;

--
-- Name: socket_io_attachments_id_seq; Type: SEQUENCE; Schema: public; Owner: immich_owner
--

CREATE SEQUENCE public.socket_io_attachments_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.socket_io_attachments_id_seq OWNER TO immich_owner;

--
-- Name: socket_io_attachments_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: immich_owner
--

ALTER SEQUENCE public.socket_io_attachments_id_seq OWNED BY public.socket_io_attachments.id;


--
-- Name: system_config; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.system_config (
    key character varying NOT NULL,
    value character varying
);


ALTER TABLE public.system_config OWNER TO immich_owner;

--
-- Name: system_metadata; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.system_metadata (
    key character varying NOT NULL,
    value jsonb DEFAULT '{}'::jsonb NOT NULL
);


ALTER TABLE public.system_metadata OWNER TO immich_owner;

--
-- Name: tag_asset; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.tag_asset (
    "assetsId" uuid NOT NULL,
    "tagsId" uuid NOT NULL
);


ALTER TABLE public.tag_asset OWNER TO immich_owner;

--
-- Name: tags; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.tags (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    type character varying NOT NULL,
    name character varying NOT NULL,
    "userId" uuid NOT NULL,
    "renameTagId" uuid
);


ALTER TABLE public.tags OWNER TO immich_owner;

--
-- Name: COLUMN tags."renameTagId"; Type: COMMENT; Schema: public; Owner: immich_owner
--

COMMENT ON COLUMN public.tags."renameTagId" IS 'The new renamed tagId';


--
-- Name: users; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.users (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    email character varying NOT NULL,
    password character varying DEFAULT ''::character varying NOT NULL,
    "createdAt" timestamp with time zone DEFAULT now() NOT NULL,
    "profileImagePath" character varying DEFAULT ''::character varying NOT NULL,
    "isAdmin" boolean DEFAULT false NOT NULL,
    "shouldChangePassword" boolean DEFAULT true NOT NULL,
    "deletedAt" timestamp with time zone,
    "oauthId" character varying DEFAULT ''::character varying NOT NULL,
    "updatedAt" timestamp with time zone DEFAULT now() NOT NULL,
    "storageLabel" character varying,
    "memoriesEnabled" boolean DEFAULT true NOT NULL,
    name character varying DEFAULT ''::character varying NOT NULL,
    "avatarColor" character varying,
    "quotaSizeInBytes" bigint,
    "quotaUsageInBytes" bigint DEFAULT '0'::bigint NOT NULL,
    status character varying DEFAULT 'active'::character varying NOT NULL
);


ALTER TABLE public.users OWNER TO immich_owner;

--
-- Name: audit id; Type: DEFAULT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.audit ALTER COLUMN id SET DEFAULT nextval('public.audit_id_seq'::regclass);


--
-- Name: migrations id; Type: DEFAULT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.migrations ALTER COLUMN id SET DEFAULT nextval('public.migrations_id_seq'::regclass);


--
-- Name: socket_io_attachments id; Type: DEFAULT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.socket_io_attachments ALTER COLUMN id SET DEFAULT nextval('public.socket_io_attachments_id_seq'::regclass);


--
-- Name: audit PK_1d3d120ddaf7bc9b1ed68ed463a; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.audit
    ADD CONSTRAINT "PK_1d3d120ddaf7bc9b1ed68ed463a" PRIMARY KEY (id);


--
-- Name: activity PK_24625a1d6b1b089c8ae206fe467; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.activity
    ADD CONSTRAINT "PK_24625a1d6b1b089c8ae206fe467" PRIMARY KEY (id);


--
-- Name: asset_job_status PK_420bec36fc02813bddf5c8b73d4; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.asset_job_status
    ADD CONSTRAINT "PK_420bec36fc02813bddf5c8b73d4" PRIMARY KEY ("assetId");


--
-- Name: sessions PK_48cb6b5c20faa63157b3c1baf7f; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.sessions
    ADD CONSTRAINT "PK_48cb6b5c20faa63157b3c1baf7f" PRIMARY KEY (id);


--
-- Name: libraries PK_505fedfcad00a09b3734b4223de; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.libraries
    ADD CONSTRAINT "PK_505fedfcad00a09b3734b4223de" PRIMARY KEY (id);


--
-- Name: api_keys PK_5c8a79801b44bd27b79228e1dad; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.api_keys
    ADD CONSTRAINT "PK_5c8a79801b44bd27b79228e1dad" PRIMARY KEY (id);


--
-- Name: smart_info PK_5e3753aadd956110bf3ec0244ac; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.smart_info
    ADD CONSTRAINT "PK_5e3753aadd956110bf3ec0244ac" PRIMARY KEY ("assetId");


--
-- Name: person PK_5fdaf670315c4b7e70cce85daa3; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.person
    ADD CONSTRAINT "PK_5fdaf670315c4b7e70cce85daa3" PRIMARY KEY (id);


--
-- Name: shared_links PK_642e2b0f619e4876e5f90a43465; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.shared_links
    ADD CONSTRAINT "PK_642e2b0f619e4876e5f90a43465" PRIMARY KEY (id);


--
-- Name: asset_faces PK_6df76ab2eb6f5b57b7c2f1fc684; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.asset_faces
    ADD CONSTRAINT "PK_6df76ab2eb6f5b57b7c2f1fc684" PRIMARY KEY (id);


--
-- Name: asset_stack PK_74a27e7fcbd5852463d0af3034b; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.asset_stack
    ADD CONSTRAINT "PK_74a27e7fcbd5852463d0af3034b" PRIMARY KEY (id);


--
-- Name: albums_shared_users_users PK_7df55657e0b2e8b626330a0ebc8; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.albums_shared_users_users
    ADD CONSTRAINT "PK_7df55657e0b2e8b626330a0ebc8" PRIMARY KEY ("albumsId", "usersId");


--
-- Name: albums PK_7f71c7b5bc7c87b8f94c9a93a00; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.albums
    ADD CONSTRAINT "PK_7f71c7b5bc7c87b8f94c9a93a00" PRIMARY KEY (id);


--
-- Name: migrations PK_8c82d7f526340ab734260ea46be; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.migrations
    ADD CONSTRAINT "PK_8c82d7f526340ab734260ea46be" PRIMARY KEY (id);


--
-- Name: shared_link__asset PK_9b4f3687f9b31d1e311336b05e3; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.shared_link__asset
    ADD CONSTRAINT "PK_9b4f3687f9b31d1e311336b05e3" PRIMARY KEY ("assetsId", "sharedLinksId");


--
-- Name: users PK_a3ffb1c0c8416b9fc6f907b7433; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT "PK_a3ffb1c0c8416b9fc6f907b7433" PRIMARY KEY (id);


--
-- Name: memories PK_aaa0692d9496fe827b0568612f8; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.memories
    ADD CONSTRAINT "PK_aaa0692d9496fe827b0568612f8" PRIMARY KEY (id);


--
-- Name: system_config PK_aab69295b445016f56731f4d535; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.system_config
    ADD CONSTRAINT "PK_aab69295b445016f56731f4d535" PRIMARY KEY (key);


--
-- Name: move_history PK_af608f132233acf123f2949678d; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.move_history
    ADD CONSTRAINT "PK_af608f132233acf123f2949678d" PRIMARY KEY (id);


--
-- Name: exif PK_c0117fdbc50b917ef9067740c44; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.exif
    ADD CONSTRAINT "PK_c0117fdbc50b917ef9067740c44" PRIMARY KEY ("assetId");


--
-- Name: geodata_places PK_c29918988912ef4036f3d7fbff4; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.geodata_places
    ADD CONSTRAINT "PK_c29918988912ef4036f3d7fbff4" PRIMARY KEY (id);


--
-- Name: albums_assets_assets PK_c67bc36fa845fb7b18e0e398180; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.albums_assets_assets
    ADD CONSTRAINT "PK_c67bc36fa845fb7b18e0e398180" PRIMARY KEY ("albumsId", "assetsId");


--
-- Name: assets PK_da96729a8b113377cfb6a62439c; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.assets
    ADD CONSTRAINT "PK_da96729a8b113377cfb6a62439c" PRIMARY KEY (id);


--
-- Name: tags PK_e7dc17249a1148a1970748eda99; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.tags
    ADD CONSTRAINT "PK_e7dc17249a1148a1970748eda99" PRIMARY KEY (id);


--
-- Name: tag_asset PK_ef5346fe522b5fb3bc96454747e; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.tag_asset
    ADD CONSTRAINT "PK_ef5346fe522b5fb3bc96454747e" PRIMARY KEY ("assetsId", "tagsId");


--
-- Name: partners PK_f1cc8f73d16b367f426261a8736; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.partners
    ADD CONSTRAINT "PK_f1cc8f73d16b367f426261a8736" PRIMARY KEY ("sharedById", "sharedWithId");


--
-- Name: system_metadata PK_fa94f6857470fb5b81ec6084465; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.system_metadata
    ADD CONSTRAINT "PK_fa94f6857470fb5b81ec6084465" PRIMARY KEY (key);


--
-- Name: memories_assets_assets PK_fcaf7112a013d1703c011c6793d; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.memories_assets_assets
    ADD CONSTRAINT "PK_fcaf7112a013d1703c011c6793d" PRIMARY KEY ("memoriesId", "assetsId");


--
-- Name: asset_stack REL_91704e101438fd0653f582426d; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.asset_stack
    ADD CONSTRAINT "REL_91704e101438fd0653f582426d" UNIQUE ("primaryAssetId");


--
-- Name: assets UQ_16294b83fa8c0149719a1f631ef; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.assets
    ADD CONSTRAINT "UQ_16294b83fa8c0149719a1f631ef" UNIQUE ("livePhotoVideoId");


--
-- Name: users UQ_97672ac88f789774dd47f7c8be3; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT "UQ_97672ac88f789774dd47f7c8be3" UNIQUE (email);


--
-- Name: users UQ_b309cf34fa58137c416b32cea3a; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT "UQ_b309cf34fa58137c416b32cea3a" UNIQUE ("storageLabel");


--
-- Name: move_history UQ_entityId_pathType; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.move_history
    ADD CONSTRAINT "UQ_entityId_pathType" UNIQUE ("entityId", "pathType");


--
-- Name: move_history UQ_newPath; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.move_history
    ADD CONSTRAINT "UQ_newPath" UNIQUE ("newPath");


--
-- Name: shared_links UQ_sharedlink_key; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.shared_links
    ADD CONSTRAINT "UQ_sharedlink_key" UNIQUE (key);


--
-- Name: tags UQ_tag_name_userId; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.tags
    ADD CONSTRAINT "UQ_tag_name_userId" UNIQUE (name, "userId");


--
-- Name: smart_search smart_search_pkey; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.smart_search
    ADD CONSTRAINT smart_search_pkey PRIMARY KEY ("assetId");


--
-- Name: socket_io_attachments socket_io_attachments_id_key; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.socket_io_attachments
    ADD CONSTRAINT socket_io_attachments_id_key UNIQUE (id);


--
-- Name: IDX_427c350ad49bd3935a50baab73; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_427c350ad49bd3935a50baab73" ON public.albums_shared_users_users USING btree ("albumsId");


--
-- Name: IDX_4bd1303d199f4e72ccdf998c62; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_4bd1303d199f4e72ccdf998c62" ON public.albums_assets_assets USING btree ("assetsId");


--
-- Name: IDX_4d66e76dada1ca180f67a205dc; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_4d66e76dada1ca180f67a205dc" ON public.assets USING btree ("originalFileName");


--
-- Name: IDX_5b7decce6c8d3db9593d6111a6; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_5b7decce6c8d3db9593d6111a6" ON public.shared_link__asset USING btree ("assetsId");


--
-- Name: IDX_6942ecf52d75d4273de19d2c16; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_6942ecf52d75d4273de19d2c16" ON public.memories_assets_assets USING btree ("assetsId");


--
-- Name: IDX_8d3efe36c0755849395e6ea866; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_8d3efe36c0755849395e6ea866" ON public.assets USING btree (checksum);


--
-- Name: IDX_984e5c9ab1f04d34538cd32334; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_984e5c9ab1f04d34538cd32334" ON public.memories_assets_assets USING btree ("memoriesId");


--
-- Name: IDX_activity_like; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE UNIQUE INDEX "IDX_activity_like" ON public.activity USING btree ("assetId", "userId", "albumId") WHERE ("isLiked" = true);


--
-- Name: IDX_asset_faces_assetId_personId; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_asset_faces_assetId_personId" ON public.asset_faces USING btree ("assetId", "personId");


--
-- Name: IDX_asset_id_stackId; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_asset_id_stackId" ON public.assets USING btree (id, "stackId");


--
-- Name: IDX_auto_stack_id; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_auto_stack_id" ON public.exif USING btree ("autoStackId");


--
-- Name: IDX_bf339a24070dac7e71304ec530; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_bf339a24070dac7e71304ec530" ON public.asset_faces USING btree ("personId", "assetId");


--
-- Name: IDX_c9fab4aa97ffd1b034f3d6581a; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_c9fab4aa97ffd1b034f3d6581a" ON public.shared_link__asset USING btree ("sharedLinksId");


--
-- Name: IDX_day_of_month; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_day_of_month" ON public.assets USING btree (EXTRACT(day FROM ("localDateTime" AT TIME ZONE 'UTC'::text)));


--
-- Name: IDX_e590fa396c6898fcd4a50e4092; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_e590fa396c6898fcd4a50e4092" ON public.albums_assets_assets USING btree ("albumsId");


--
-- Name: IDX_e99f31ea4cdf3a2c35c7287eb4; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_e99f31ea4cdf3a2c35c7287eb4" ON public.tag_asset USING btree ("tagsId");


--
-- Name: IDX_f48513bf9bccefd6ff3ad30bd0; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_f48513bf9bccefd6ff3ad30bd0" ON public.albums_shared_users_users USING btree ("usersId");


--
-- Name: IDX_f8e8a9e893cb5c54907f1b798e; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_f8e8a9e893cb5c54907f1b798e" ON public.tag_asset USING btree ("assetsId");


--
-- Name: IDX_geodata_gist_earthcoord; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_geodata_gist_earthcoord" ON public.geodata_places USING gist ("earthCoord");


--
-- Name: IDX_live_photo_cid; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_live_photo_cid" ON public.exif USING btree ("livePhotoCID");


--
-- Name: IDX_month; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_month" ON public.assets USING btree (EXTRACT(month FROM ("localDateTime" AT TIME ZONE 'UTC'::text)));


--
-- Name: IDX_originalPath_libraryId; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_originalPath_libraryId" ON public.assets USING btree ("originalPath", "libraryId");


--
-- Name: IDX_ownerId_createdAt; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_ownerId_createdAt" ON public.audit USING btree ("ownerId", "createdAt");


--
-- Name: IDX_sharedlink_albumId; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_sharedlink_albumId" ON public.shared_links USING btree ("albumId");


--
-- Name: IDX_sharedlink_key; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_sharedlink_key" ON public.shared_links USING btree (key);


--
-- Name: IDX_tag_asset_assetsId_tagsId; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX "IDX_tag_asset_assetsId_tagsId" ON public.tag_asset USING btree ("assetsId", "tagsId");


--
-- Name: UQ_assets_owner_library_checksum; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE UNIQUE INDEX "UQ_assets_owner_library_checksum" ON public.assets USING btree ("ownerId", "libraryId", checksum);


--
-- Name: clip_index; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX clip_index ON public.smart_search USING vectors (embedding vectors.vector_cos_ops) WITH (options='[indexing.hnsw]
m = 16
ef_construction = 300');


--
-- Name: exif_city; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX exif_city ON public.exif USING btree (city);


--
-- Name: face_index; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX face_index ON public.asset_faces USING vectors (embedding vectors.vector_cos_ops) WITH (options='[indexing.hnsw]
m = 16
ef_construction = 300');


--
-- Name: idx_asset_file_created_at; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX idx_asset_file_created_at ON public.assets USING btree ("fileCreatedAt");


--
-- Name: idx_geodata_places_admin1_name; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX idx_geodata_places_admin1_name ON public.geodata_places USING gin (public.f_unaccent(("admin1Name")::text) public.gin_trgm_ops);


--
-- Name: idx_geodata_places_admin2_alternate_names; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX idx_geodata_places_admin2_alternate_names ON public.geodata_places USING gin (public.f_unaccent(("alternateNames")::text) public.gin_trgm_ops);


--
-- Name: idx_geodata_places_admin2_name; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX idx_geodata_places_admin2_name ON public.geodata_places USING gin (public.f_unaccent(("admin2Name")::text) public.gin_trgm_ops);


--
-- Name: idx_geodata_places_name; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX idx_geodata_places_name ON public.geodata_places USING gin (public.f_unaccent((name)::text) public.gin_trgm_ops);


--
-- Name: idx_originalfilename_trigram; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX idx_originalfilename_trigram ON public.assets USING gin (public.f_unaccent(("originalFileName")::text) public.gin_trgm_ops);


--
-- Name: si_tags; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX si_tags ON public.smart_info USING gin (tags);


--
-- Name: smart_info_text_searchable_idx; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX smart_info_text_searchable_idx ON public.smart_info USING gin ("smartInfoTextSearchableColumn");


--
-- Name: asset_faces FK_02a43fd0b3c50fb6d7f0cb7282c; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.asset_faces
    ADD CONSTRAINT "FK_02a43fd0b3c50fb6d7f0cb7282c" FOREIGN KEY ("assetId") REFERENCES public.assets(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: albums FK_05895aa505a670300d4816debce; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.albums
    ADD CONSTRAINT "FK_05895aa505a670300d4816debce" FOREIGN KEY ("albumThumbnailAssetId") REFERENCES public.assets(id) ON UPDATE CASCADE ON DELETE SET NULL;


--
-- Name: shared_links FK_0c6ce9058c29f07cdf7014eac66; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.shared_links
    ADD CONSTRAINT "FK_0c6ce9058c29f07cdf7014eac66" FOREIGN KEY ("albumId") REFERENCES public.albums(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: libraries FK_0f6fc2fb195f24d19b0fb0d57c1; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.libraries
    ADD CONSTRAINT "FK_0f6fc2fb195f24d19b0fb0d57c1" FOREIGN KEY ("ownerId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assets FK_16294b83fa8c0149719a1f631ef; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.assets
    ADD CONSTRAINT "FK_16294b83fa8c0149719a1f631ef" FOREIGN KEY ("livePhotoVideoId") REFERENCES public.assets(id) ON UPDATE CASCADE ON DELETE SET NULL;


--
-- Name: activity FK_1af8519996fbfb3684b58df280b; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.activity
    ADD CONSTRAINT "FK_1af8519996fbfb3684b58df280b" FOREIGN KEY ("albumId") REFERENCES public.albums(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: person FK_2bbabe31656b6778c6b87b61023; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.person
    ADD CONSTRAINT "FK_2bbabe31656b6778c6b87b61023" FOREIGN KEY ("faceAssetId") REFERENCES public.asset_faces(id) ON DELETE SET NULL;


--
-- Name: assets FK_2c5ac0d6fb58b238fd2068de67d; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.assets
    ADD CONSTRAINT "FK_2c5ac0d6fb58b238fd2068de67d" FOREIGN KEY ("ownerId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: activity FK_3571467bcbe021f66e2bdce96ea; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.activity
    ADD CONSTRAINT "FK_3571467bcbe021f66e2bdce96ea" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: asset_job_status FK_420bec36fc02813bddf5c8b73d4; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.asset_job_status
    ADD CONSTRAINT "FK_420bec36fc02813bddf5c8b73d4" FOREIGN KEY ("assetId") REFERENCES public.assets(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: albums_shared_users_users FK_427c350ad49bd3935a50baab737; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.albums_shared_users_users
    ADD CONSTRAINT "FK_427c350ad49bd3935a50baab737" FOREIGN KEY ("albumsId") REFERENCES public.albums(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: albums_assets_assets FK_4bd1303d199f4e72ccdf998c621; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.albums_assets_assets
    ADD CONSTRAINT "FK_4bd1303d199f4e72ccdf998c621" FOREIGN KEY ("assetsId") REFERENCES public.assets(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: person FK_5527cc99f530a547093f9e577b6; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.person
    ADD CONSTRAINT "FK_5527cc99f530a547093f9e577b6" FOREIGN KEY ("ownerId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: memories FK_575842846f0c28fa5da46c99b19; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.memories
    ADD CONSTRAINT "FK_575842846f0c28fa5da46c99b19" FOREIGN KEY ("ownerId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: sessions FK_57de40bc620f456c7311aa3a1e6; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.sessions
    ADD CONSTRAINT "FK_57de40bc620f456c7311aa3a1e6" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: shared_link__asset FK_5b7decce6c8d3db9593d6111a66; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.shared_link__asset
    ADD CONSTRAINT "FK_5b7decce6c8d3db9593d6111a66" FOREIGN KEY ("assetsId") REFERENCES public.assets(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: smart_info FK_5e3753aadd956110bf3ec0244ac; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.smart_info
    ADD CONSTRAINT "FK_5e3753aadd956110bf3ec0244ac" FOREIGN KEY ("assetId") REFERENCES public.assets(id) ON DELETE CASCADE;


--
-- Name: shared_links FK_66fe3837414c5a9f1c33ca49340; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.shared_links
    ADD CONSTRAINT "FK_66fe3837414c5a9f1c33ca49340" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: memories_assets_assets FK_6942ecf52d75d4273de19d2c16f; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.memories_assets_assets
    ADD CONSTRAINT "FK_6942ecf52d75d4273de19d2c16f" FOREIGN KEY ("assetsId") REFERENCES public.assets(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: api_keys FK_6c2e267ae764a9413b863a29342; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.api_keys
    ADD CONSTRAINT "FK_6c2e267ae764a9413b863a29342" FOREIGN KEY ("userId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: partners FK_7e077a8b70b3530138610ff5e04; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.partners
    ADD CONSTRAINT "FK_7e077a8b70b3530138610ff5e04" FOREIGN KEY ("sharedById") REFERENCES public.users(id) ON DELETE CASCADE;


--
-- Name: activity FK_8091ea76b12338cb4428d33d782; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.activity
    ADD CONSTRAINT "FK_8091ea76b12338cb4428d33d782" FOREIGN KEY ("assetId") REFERENCES public.assets(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: asset_stack FK_91704e101438fd0653f582426dc; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.asset_stack
    ADD CONSTRAINT "FK_91704e101438fd0653f582426dc" FOREIGN KEY ("primaryAssetId") REFERENCES public.assets(id);


--
-- Name: tags FK_92e67dc508c705dd66c94615576; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.tags
    ADD CONSTRAINT "FK_92e67dc508c705dd66c94615576" FOREIGN KEY ("userId") REFERENCES public.users(id);


--
-- Name: asset_faces FK_95ad7106dd7b484275443f580f9; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.asset_faces
    ADD CONSTRAINT "FK_95ad7106dd7b484275443f580f9" FOREIGN KEY ("personId") REFERENCES public.person(id) ON UPDATE CASCADE ON DELETE SET NULL;


--
-- Name: memories_assets_assets FK_984e5c9ab1f04d34538cd32334e; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.memories_assets_assets
    ADD CONSTRAINT "FK_984e5c9ab1f04d34538cd32334e" FOREIGN KEY ("memoriesId") REFERENCES public.memories(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: assets FK_9977c3c1de01c3d848039a6b90c; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.assets
    ADD CONSTRAINT "FK_9977c3c1de01c3d848039a6b90c" FOREIGN KEY ("libraryId") REFERENCES public.libraries(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: albums FK_b22c53f35ef20c28c21637c85f4; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.albums
    ADD CONSTRAINT "FK_b22c53f35ef20c28c21637c85f4" FOREIGN KEY ("ownerId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: exif FK_c0117fdbc50b917ef9067740c44; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.exif
    ADD CONSTRAINT "FK_c0117fdbc50b917ef9067740c44" FOREIGN KEY ("assetId") REFERENCES public.assets(id) ON DELETE CASCADE;


--
-- Name: shared_link__asset FK_c9fab4aa97ffd1b034f3d6581ab; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.shared_link__asset
    ADD CONSTRAINT "FK_c9fab4aa97ffd1b034f3d6581ab" FOREIGN KEY ("sharedLinksId") REFERENCES public.shared_links(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: partners FK_d7e875c6c60e661723dbf372fd3; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.partners
    ADD CONSTRAINT "FK_d7e875c6c60e661723dbf372fd3" FOREIGN KEY ("sharedWithId") REFERENCES public.users(id) ON DELETE CASCADE;


--
-- Name: albums_assets_assets FK_e590fa396c6898fcd4a50e40927; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.albums_assets_assets
    ADD CONSTRAINT "FK_e590fa396c6898fcd4a50e40927" FOREIGN KEY ("albumsId") REFERENCES public.albums(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: tag_asset FK_e99f31ea4cdf3a2c35c7287eb42; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.tag_asset
    ADD CONSTRAINT "FK_e99f31ea4cdf3a2c35c7287eb42" FOREIGN KEY ("tagsId") REFERENCES public.tags(id);


--
-- Name: assets FK_f15d48fa3ea5e4bda05ca8ab207; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.assets
    ADD CONSTRAINT "FK_f15d48fa3ea5e4bda05ca8ab207" FOREIGN KEY ("stackId") REFERENCES public.asset_stack(id) ON UPDATE CASCADE ON DELETE SET NULL;


--
-- Name: albums_shared_users_users FK_f48513bf9bccefd6ff3ad30bd06; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.albums_shared_users_users
    ADD CONSTRAINT "FK_f48513bf9bccefd6ff3ad30bd06" FOREIGN KEY ("usersId") REFERENCES public.users(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: tag_asset FK_f8e8a9e893cb5c54907f1b798e9; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.tag_asset
    ADD CONSTRAINT "FK_f8e8a9e893cb5c54907f1b798e9" FOREIGN KEY ("assetsId") REFERENCES public.assets(id) ON UPDATE CASCADE ON DELETE CASCADE;


--
-- Name: smart_search smart_search_assetId_fkey; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.smart_search
    ADD CONSTRAINT "smart_search_assetId_fkey" FOREIGN KEY ("assetId") REFERENCES public.assets(id) ON DELETE CASCADE;


--
-- PostgreSQL database dump complete
--

RESET ALL;
