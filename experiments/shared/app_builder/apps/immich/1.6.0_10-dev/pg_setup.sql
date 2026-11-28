-- Immich 1.6.0_10-dev on PostgreSQL 16: the tables its own migrations make, with no rows (pg_dump --schema-only of the
-- database immich_env.py up makes), owned by the app's database role immich_owner.
-- Made by apps/immich/1.6.0_10-dev/pg_env.py dump; rebuild with `pg_env.py up` then `pg_env.py dump`. Step 2 of a port
-- runs it in each new database before pg.emit(create=False): rule_checker.py --setup <this file> --base public.
-- pg_dump's psql-only lines (\restrict, \unrestrict) are left out so a driver can run it; RESET ALL at the end puts
-- back the session settings pg_dump changes (search_path, check_function_bodies, row_security).
DO $owner$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'immich_owner') THEN
  CREATE ROLE immich_owner NOLOGIN; END IF; END $owner$;
--
-- PostgreSQL database dump
--


-- Dumped from database version 16.16 (Debian 16.16-1.pgdg13+1)
-- Dumped by pg_dump version 16.16 (Debian 16.16-1.pgdg13+1)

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
-- Name: uuid-ossp; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS "uuid-ossp" WITH SCHEMA public;


--
-- Name: EXTENSION "uuid-ossp"; Type: COMMENT; Schema: -; Owner: 
--

COMMENT ON EXTENSION "uuid-ossp" IS 'generate universally unique identifiers (UUIDs)';


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: assets; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.assets (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    "deviceAssetId" character varying NOT NULL,
    "userId" character varying NOT NULL,
    "deviceId" character varying NOT NULL,
    type character varying NOT NULL,
    "originalPath" character varying NOT NULL,
    "resizePath" character varying,
    "createdAt" character varying NOT NULL,
    "modifiedAt" character varying NOT NULL,
    "isFavorite" boolean DEFAULT false NOT NULL,
    "mimeType" character varying,
    duration character varying
);


ALTER TABLE public.assets OWNER TO immich_owner;

--
-- Name: device_info; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.device_info (
    id integer NOT NULL,
    "userId" character varying NOT NULL,
    "deviceId" character varying NOT NULL,
    "deviceType" character varying NOT NULL,
    "notificationToken" character varying,
    "createdAt" timestamp without time zone DEFAULT now() NOT NULL,
    "isAutoBackup" boolean DEFAULT false NOT NULL
);


ALTER TABLE public.device_info OWNER TO immich_owner;

--
-- Name: device_info_id_seq; Type: SEQUENCE; Schema: public; Owner: immich_owner
--

CREATE SEQUENCE public.device_info_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.device_info_id_seq OWNER TO immich_owner;

--
-- Name: device_info_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: immich_owner
--

ALTER SEQUENCE public.device_info_id_seq OWNED BY public.device_info.id;


--
-- Name: exif; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.exif (
    id integer NOT NULL,
    "assetId" uuid NOT NULL,
    make character varying,
    model character varying,
    "imageName" character varying,
    "exifImageWidth" integer,
    "exifImageHeight" integer,
    "fileSizeInByte" integer,
    orientation character varying,
    "dateTimeOriginal" timestamp with time zone,
    "modifyDate" timestamp with time zone,
    "lensModel" character varying,
    "fNumber" double precision,
    "focalLength" double precision,
    iso integer,
    "exposureTime" double precision,
    latitude double precision,
    longitude double precision,
    city character varying,
    state character varying,
    country character varying,
    exif_text_searchable_column tsvector GENERATED ALWAYS AS (to_tsvector('english'::regconfig, (((((((((((((COALESCE(make, ''::character varying))::text || ' '::text) || (COALESCE(model, ''::character varying))::text) || ' '::text) || (COALESCE(orientation, ''::character varying))::text) || ' '::text) || (COALESCE("lensModel", ''::character varying))::text) || ' '::text) || (COALESCE(city, ''::character varying))::text) || ' '::text) || (COALESCE(state, ''::character varying))::text) || ' '::text) || (COALESCE(country, ''::character varying))::text))) STORED
);


ALTER TABLE public.exif OWNER TO immich_owner;

--
-- Name: exif_id_seq; Type: SEQUENCE; Schema: public; Owner: immich_owner
--

CREATE SEQUENCE public.exif_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.exif_id_seq OWNER TO immich_owner;

--
-- Name: exif_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: immich_owner
--

ALTER SEQUENCE public.exif_id_seq OWNED BY public.exif.id;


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
-- Name: smart_info; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.smart_info (
    id integer NOT NULL,
    "assetId" uuid NOT NULL,
    tags text[],
    objects text[]
);


ALTER TABLE public.smart_info OWNER TO immich_owner;

--
-- Name: smart_info_id_seq; Type: SEQUENCE; Schema: public; Owner: immich_owner
--

CREATE SEQUENCE public.smart_info_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.smart_info_id_seq OWNER TO immich_owner;

--
-- Name: smart_info_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: immich_owner
--

ALTER SEQUENCE public.smart_info_id_seq OWNED BY public.smart_info.id;


--
-- Name: typeorm_metadata; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.typeorm_metadata (
    type character varying NOT NULL,
    database character varying,
    schema character varying,
    "table" character varying,
    name character varying,
    value text
);


ALTER TABLE public.typeorm_metadata OWNER TO immich_owner;

--
-- Name: users; Type: TABLE; Schema: public; Owner: immich_owner
--

CREATE TABLE public.users (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    email character varying NOT NULL,
    password character varying NOT NULL,
    salt character varying NOT NULL,
    "createdAt" timestamp without time zone DEFAULT now() NOT NULL
);


ALTER TABLE public.users OWNER TO immich_owner;

--
-- Name: device_info id; Type: DEFAULT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.device_info ALTER COLUMN id SET DEFAULT nextval('public.device_info_id_seq'::regclass);


--
-- Name: exif id; Type: DEFAULT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.exif ALTER COLUMN id SET DEFAULT nextval('public.exif_id_seq'::regclass);


--
-- Name: migrations id; Type: DEFAULT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.migrations ALTER COLUMN id SET DEFAULT nextval('public.migrations_id_seq'::regclass);


--
-- Name: smart_info id; Type: DEFAULT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.smart_info ALTER COLUMN id SET DEFAULT nextval('public.smart_info_id_seq'::regclass);


--
-- Name: smart_info PK_0beace66440e9713f5c40470e46; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.smart_info
    ADD CONSTRAINT "PK_0beace66440e9713f5c40470e46" PRIMARY KEY (id);


--
-- Name: exif PK_28663352d85078ad0046dafafaa; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.exif
    ADD CONSTRAINT "PK_28663352d85078ad0046dafafaa" PRIMARY KEY (id);


--
-- Name: migrations PK_8c82d7f526340ab734260ea46be; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.migrations
    ADD CONSTRAINT "PK_8c82d7f526340ab734260ea46be" PRIMARY KEY (id);


--
-- Name: users PK_a3ffb1c0c8416b9fc6f907b7433; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT "PK_a3ffb1c0c8416b9fc6f907b7433" PRIMARY KEY (id);


--
-- Name: device_info PK_b1c15a80b0a4e5f4eebadbdd92c; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.device_info
    ADD CONSTRAINT "PK_b1c15a80b0a4e5f4eebadbdd92c" PRIMARY KEY (id);


--
-- Name: assets PK_da96729a8b113377cfb6a62439c; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.assets
    ADD CONSTRAINT "PK_da96729a8b113377cfb6a62439c" PRIMARY KEY (id);


--
-- Name: exif REL_c0117fdbc50b917ef9067740c4; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.exif
    ADD CONSTRAINT "REL_c0117fdbc50b917ef9067740c4" UNIQUE ("assetId");


--
-- Name: smart_info UQ_5e3753aadd956110bf3ec0244ac; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.smart_info
    ADD CONSTRAINT "UQ_5e3753aadd956110bf3ec0244ac" UNIQUE ("assetId");


--
-- Name: assets UQ_b599ab0bd9574958acb0b30a90e; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.assets
    ADD CONSTRAINT "UQ_b599ab0bd9574958acb0b30a90e" UNIQUE ("deviceAssetId", "userId", "deviceId");


--
-- Name: device_info UQ_ebad78f36b10d15fbea8560e107; Type: CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.device_info
    ADD CONSTRAINT "UQ_ebad78f36b10d15fbea8560e107" UNIQUE ("userId", "deviceId");


--
-- Name: IDX_5e3753aadd956110bf3ec0244a; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE UNIQUE INDEX "IDX_5e3753aadd956110bf3ec0244a" ON public.smart_info USING btree ("assetId");


--
-- Name: IDX_c0117fdbc50b917ef9067740c4; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE UNIQUE INDEX "IDX_c0117fdbc50b917ef9067740c4" ON public.exif USING btree ("assetId");


--
-- Name: exif_text_searchable_idx; Type: INDEX; Schema: public; Owner: immich_owner
--

CREATE INDEX exif_text_searchable_idx ON public.exif USING gin (exif_text_searchable_column);


--
-- Name: smart_info FK_5e3753aadd956110bf3ec0244ac; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.smart_info
    ADD CONSTRAINT "FK_5e3753aadd956110bf3ec0244ac" FOREIGN KEY ("assetId") REFERENCES public.assets(id) ON DELETE CASCADE;


--
-- Name: exif FK_c0117fdbc50b917ef9067740c44; Type: FK CONSTRAINT; Schema: public; Owner: immich_owner
--

ALTER TABLE ONLY public.exif
    ADD CONSTRAINT "FK_c0117fdbc50b917ef9067740c44" FOREIGN KEY ("assetId") REFERENCES public.assets(id) ON DELETE CASCADE;


--
-- PostgreSQL database dump complete
--

RESET ALL;
