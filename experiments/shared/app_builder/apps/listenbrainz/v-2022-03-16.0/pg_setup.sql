-- ListenBrainz v-2022-03-16.0 on PostgreSQL 16: the tables its own manage.py steps make (init_db, init_msb_db, init_ts_db),
-- with no rows (pg_dump --schema-only of the one database lb_env.py up makes), owned by the app's database role listenbrainz.
-- Made by apps/listenbrainz/v-2022-03-16.0/pg_env.py dump; rebuild with `pg_env.py up` then `pg_env.py dump`. Step 2 of a port
-- runs it in each new database before pg.emit(create=False).
-- pg_dump's psql-only lines (\restrict, \unrestrict) are left out so a driver can run it; RESET ALL at the end puts
-- back the session settings pg_dump changes (search_path, check_function_bodies, row_security).
DO $owner$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'listenbrainz') THEN
  CREATE ROLE listenbrainz NOLOGIN; END IF; END $owner$;
--
-- PostgreSQL database dump
--

-- Dumped from database version 16.1
-- Dumped by pg_dump version 16.1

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
-- Name: timescaledb; Type: EXTENSION; Schema: -; Owner: -
--



--
-- Name: EXTENSION timescaledb; Type: COMMENT; Schema: -; Owner: 
--



--
-- Name: api_compat; Type: SCHEMA; Schema: -; Owner: listenbrainz
--

CREATE SCHEMA api_compat;


ALTER SCHEMA api_compat OWNER TO listenbrainz;

--
-- Name: playlist; Type: SCHEMA; Schema: -; Owner: listenbrainz
--

CREATE SCHEMA playlist;


ALTER SCHEMA playlist OWNER TO listenbrainz;

--
-- Name: recommendation; Type: SCHEMA; Schema: -; Owner: listenbrainz
--

CREATE SCHEMA recommendation;


ALTER SCHEMA recommendation OWNER TO listenbrainz;

--
-- Name: statistics; Type: SCHEMA; Schema: -; Owner: listenbrainz
--

CREATE SCHEMA statistics;


ALTER SCHEMA statistics OWNER TO listenbrainz;

--
-- Name: cube; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS cube WITH SCHEMA public;


--
-- Name: EXTENSION cube; Type: COMMENT; Schema: -; Owner: 
--

COMMENT ON EXTENSION cube IS 'data type for multidimensional cubes';


--
-- Name: pg_trgm; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;


--
-- Name: EXTENSION pg_trgm; Type: COMMENT; Schema: -; Owner: 
--

COMMENT ON EXTENSION pg_trgm IS 'text similarity measurement and index searching based on trigrams';


--
-- Name: uuid-ossp; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS "uuid-ossp" WITH SCHEMA public;


--
-- Name: EXTENSION "uuid-ossp"; Type: COMMENT; Schema: -; Owner: 
--

COMMENT ON EXTENSION "uuid-ossp" IS 'generate universally unique identifiers (UUIDs)';


--
-- Name: cf_recording_type; Type: TYPE; Schema: public; Owner: listenbrainz
--

CREATE TYPE public.cf_recording_type AS ENUM (
    'top_artist',
    'similar_artist'
);


ALTER TYPE public.cf_recording_type OWNER TO listenbrainz;

--
-- Name: external_service_oauth_type; Type: TYPE; Schema: public; Owner: listenbrainz
--

CREATE TYPE public.external_service_oauth_type AS ENUM (
    'spotify',
    'youtube',
    'critiquebrainz',
    'lastfm',
    'librefm'
);


ALTER TYPE public.external_service_oauth_type OWNER TO listenbrainz;

--
-- Name: mb_missing_data_source_enum; Type: TYPE; Schema: public; Owner: listenbrainz
--

CREATE TYPE public.mb_missing_data_source_enum AS ENUM (
    'cf',
    'artist_map'
);


ALTER TYPE public.mb_missing_data_source_enum OWNER TO listenbrainz;

--
-- Name: mbid_mapping_match_type_enum; Type: TYPE; Schema: public; Owner: listenbrainz
--

CREATE TYPE public.mbid_mapping_match_type_enum AS ENUM (
    'no_match',
    'low_quality',
    'med_quality',
    'high_quality',
    'exact_match'
);


ALTER TYPE public.mbid_mapping_match_type_enum OWNER TO listenbrainz;

--
-- Name: recommendation_feedback_type_enum; Type: TYPE; Schema: public; Owner: listenbrainz
--

CREATE TYPE public.recommendation_feedback_type_enum AS ENUM (
    'like',
    'love',
    'dislike',
    'hate',
    'bad_recommendation'
);


ALTER TYPE public.recommendation_feedback_type_enum OWNER TO listenbrainz;

--
-- Name: stats_range_type; Type: TYPE; Schema: public; Owner: listenbrainz
--

CREATE TYPE public.stats_range_type AS ENUM (
    'week',
    'month',
    'quarter',
    'half_yearly',
    'year',
    'all_time',
    'this_week',
    'this_month',
    'this_year'
);


ALTER TYPE public.stats_range_type OWNER TO listenbrainz;

--
-- Name: user_relationship_enum; Type: TYPE; Schema: public; Owner: listenbrainz
--

CREATE TYPE public.user_relationship_enum AS ENUM (
    'follow'
);


ALTER TYPE public.user_relationship_enum OWNER TO listenbrainz;

--
-- Name: user_stats_type; Type: TYPE; Schema: public; Owner: listenbrainz
--

CREATE TYPE public.user_stats_type AS ENUM (
    'artists',
    'releases',
    'recordings',
    'daily_activity',
    'listening_activity',
    'artist_map'
);


ALTER TYPE public.user_stats_type OWNER TO listenbrainz;

--
-- Name: user_timeline_event_type_enum; Type: TYPE; Schema: public; Owner: listenbrainz
--

CREATE TYPE public.user_timeline_event_type_enum AS ENUM (
    'recording_recommendation',
    'notification'
);


ALTER TYPE public.user_timeline_event_type_enum OWNER TO listenbrainz;

--
-- Name: array_sort(uuid[]); Type: FUNCTION; Schema: public; Owner: listenbrainz
--

CREATE FUNCTION public.array_sort(uuid[]) RETURNS uuid[]
    LANGUAGE plpgsql IMMUTABLE
    AS $_$
DECLARE
    sorted_array uuid[];
BEGIN
    SELECT ARRAY(SELECT unnest($1) ORDER BY 1) INTO sorted_array;
    RETURN sorted_array;
END
$_$;


ALTER FUNCTION public.array_sort(uuid[]) OWNER TO listenbrainz;

--
-- Name: convert_json_array_to_sorted_uuid_array(jsonb); Type: FUNCTION; Schema: public; Owner: listenbrainz
--

CREATE FUNCTION public.convert_json_array_to_sorted_uuid_array(jsonb) RETURNS uuid[]
    LANGUAGE plpgsql IMMUTABLE
    AS $_$
DECLARE
    converted_array uuid[];
BEGIN
    SELECT public.array_sort(array_agg(elements)::uuid[]) || ARRAY[]::uuid[] INTO converted_array
    FROM jsonb_array_elements_text($1) elements;
    RETURN converted_array;
END
$_$;


ALTER FUNCTION public.convert_json_array_to_sorted_uuid_array(jsonb) OWNER TO listenbrainz;

--
-- Name: unix_now(); Type: FUNCTION; Schema: public; Owner: listenbrainz
--

CREATE FUNCTION public.unix_now() RETURNS bigint
    LANGUAGE sql STABLE
    AS $$ 
                    SELECT extract(epoch from now())::BIGINT $$;


ALTER FUNCTION public.unix_now() OWNER TO listenbrainz;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: session; Type: TABLE; Schema: api_compat; Owner: listenbrainz
--

CREATE TABLE api_compat.session (
    id integer NOT NULL,
    user_id integer NOT NULL,
    sid character varying NOT NULL,
    api_key character varying NOT NULL,
    ts timestamp without time zone DEFAULT CURRENT_TIMESTAMP
);


ALTER TABLE api_compat.session OWNER TO listenbrainz;

--
-- Name: session_id_seq; Type: SEQUENCE; Schema: api_compat; Owner: listenbrainz
--

CREATE SEQUENCE api_compat.session_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE api_compat.session_id_seq OWNER TO listenbrainz;

--
-- Name: session_id_seq; Type: SEQUENCE OWNED BY; Schema: api_compat; Owner: listenbrainz
--

ALTER SEQUENCE api_compat.session_id_seq OWNED BY api_compat.session.id;


--
-- Name: token; Type: TABLE; Schema: api_compat; Owner: listenbrainz
--

CREATE TABLE api_compat.token (
    id integer NOT NULL,
    user_id integer,
    token text NOT NULL,
    api_key character varying NOT NULL,
    ts timestamp without time zone DEFAULT CURRENT_TIMESTAMP
);


ALTER TABLE api_compat.token OWNER TO listenbrainz;

--
-- Name: token_id_seq; Type: SEQUENCE; Schema: api_compat; Owner: listenbrainz
--

CREATE SEQUENCE api_compat.token_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE api_compat.token_id_seq OWNER TO listenbrainz;

--
-- Name: token_id_seq; Type: SEQUENCE OWNED BY; Schema: api_compat; Owner: listenbrainz
--

ALTER SEQUENCE api_compat.token_id_seq OWNED BY api_compat.token.id;


--
-- Name: playlist; Type: TABLE; Schema: playlist; Owner: listenbrainz
--

CREATE TABLE playlist.playlist (
    id integer NOT NULL,
    mbid uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    creator_id integer NOT NULL,
    name text NOT NULL,
    description text,
    public boolean NOT NULL,
    created timestamp with time zone DEFAULT now() NOT NULL,
    last_updated timestamp with time zone DEFAULT now() NOT NULL,
    copied_from_id integer,
    created_for_id integer,
    algorithm_metadata jsonb
);


ALTER TABLE playlist.playlist OWNER TO listenbrainz;

--
-- Name: playlist_collaborator; Type: TABLE; Schema: playlist; Owner: listenbrainz
--

CREATE TABLE playlist.playlist_collaborator (
    playlist_id integer NOT NULL,
    collaborator_id integer NOT NULL
);


ALTER TABLE playlist.playlist_collaborator OWNER TO listenbrainz;

--
-- Name: playlist_id_seq; Type: SEQUENCE; Schema: playlist; Owner: listenbrainz
--

CREATE SEQUENCE playlist.playlist_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE playlist.playlist_id_seq OWNER TO listenbrainz;

--
-- Name: playlist_id_seq; Type: SEQUENCE OWNED BY; Schema: playlist; Owner: listenbrainz
--

ALTER SEQUENCE playlist.playlist_id_seq OWNED BY playlist.playlist.id;


--
-- Name: playlist_recording; Type: TABLE; Schema: playlist; Owner: listenbrainz
--

CREATE TABLE playlist.playlist_recording (
    id integer NOT NULL,
    playlist_id integer NOT NULL,
    "position" integer NOT NULL,
    mbid uuid NOT NULL,
    added_by_id integer NOT NULL,
    created timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE playlist.playlist_recording OWNER TO listenbrainz;

--
-- Name: playlist_recording_id_seq; Type: SEQUENCE; Schema: playlist; Owner: listenbrainz
--

CREATE SEQUENCE playlist.playlist_recording_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE playlist.playlist_recording_id_seq OWNER TO listenbrainz;

--
-- Name: playlist_recording_id_seq; Type: SEQUENCE OWNED BY; Schema: playlist; Owner: listenbrainz
--

ALTER SEQUENCE playlist.playlist_recording_id_seq OWNED BY playlist.playlist_recording.id;


--
-- Name: artist_credit; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.artist_credit (
    gid uuid NOT NULL,
    name text NOT NULL,
    submitted timestamp with time zone DEFAULT now()
);


ALTER TABLE public.artist_credit OWNER TO listenbrainz;

--
-- Name: data_dump; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.data_dump (
    id integer NOT NULL,
    created timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE public.data_dump OWNER TO listenbrainz;

--
-- Name: data_dump_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.data_dump_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.data_dump_id_seq OWNER TO listenbrainz;

--
-- Name: data_dump_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.data_dump_id_seq OWNED BY public.data_dump.id;


--
-- Name: external_service_oauth; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.external_service_oauth (
    id integer NOT NULL,
    user_id integer NOT NULL,
    service public.external_service_oauth_type NOT NULL,
    access_token text NOT NULL,
    refresh_token text,
    token_expires timestamp with time zone,
    last_updated timestamp with time zone DEFAULT now(),
    scopes text[]
);


ALTER TABLE public.external_service_oauth OWNER TO listenbrainz;

--
-- Name: external_service_oauth_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.external_service_oauth_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.external_service_oauth_id_seq OWNER TO listenbrainz;

--
-- Name: external_service_oauth_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.external_service_oauth_id_seq OWNED BY public.external_service_oauth.id;


--
-- Name: listen; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.listen (
    listened_at bigint NOT NULL,
    track_name text NOT NULL,
    user_name text NOT NULL,
    user_id integer NOT NULL,
    created timestamp with time zone DEFAULT now() NOT NULL,
    data jsonb NOT NULL
);


ALTER TABLE public.listen OWNER TO listenbrainz;

--
-- Name: listen_delete_metadata; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.listen_delete_metadata (
    id integer NOT NULL,
    user_id integer NOT NULL,
    listened_at bigint NOT NULL,
    recording_msid uuid NOT NULL
);


ALTER TABLE public.listen_delete_metadata OWNER TO listenbrainz;

--
-- Name: listen_delete_metadata_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.listen_delete_metadata_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.listen_delete_metadata_id_seq OWNER TO listenbrainz;

--
-- Name: listen_delete_metadata_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.listen_delete_metadata_id_seq OWNED BY public.listen_delete_metadata.id;


--
-- Name: listen_user_metadata; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.listen_user_metadata (
    user_id integer NOT NULL,
    count bigint NOT NULL,
    min_listened_at bigint,
    max_listened_at bigint,
    created timestamp with time zone NOT NULL
);


ALTER TABLE public.listen_user_metadata OWNER TO listenbrainz;

--
-- Name: listens_importer; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.listens_importer (
    id integer NOT NULL,
    external_service_oauth_id integer,
    user_id integer NOT NULL,
    service public.external_service_oauth_type NOT NULL,
    last_updated timestamp with time zone,
    latest_listened_at timestamp with time zone,
    error_message text
);


ALTER TABLE public.listens_importer OWNER TO listenbrainz;

--
-- Name: listens_importer_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.listens_importer_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.listens_importer_id_seq OWNER TO listenbrainz;

--
-- Name: listens_importer_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.listens_importer_id_seq OWNED BY public.listens_importer.id;


--
-- Name: mbid_mapping; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.mbid_mapping (
    recording_msid uuid NOT NULL,
    recording_mbid uuid,
    match_type public.mbid_mapping_match_type_enum NOT NULL,
    last_updated timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT mbid_mapping_fields_null_check CHECK ((((match_type = 'no_match'::public.mbid_mapping_match_type_enum) AND (recording_mbid IS NULL)) OR ((match_type <> 'no_match'::public.mbid_mapping_match_type_enum) AND (recording_mbid IS NOT NULL))))
);


ALTER TABLE public.mbid_mapping OWNER TO listenbrainz;

--
-- Name: mbid_mapping_metadata; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.mbid_mapping_metadata (
    artist_credit_id integer NOT NULL,
    recording_mbid uuid NOT NULL,
    release_mbid uuid NOT NULL,
    release_name text NOT NULL,
    artist_mbids uuid[] NOT NULL,
    artist_credit_name text NOT NULL,
    recording_name text NOT NULL,
    last_updated timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT mbid_mapping_metadata_artist_mbids_check CHECK ((array_ndims(artist_mbids) = 1))
);


ALTER TABLE public.mbid_mapping_metadata OWNER TO listenbrainz;

--
-- Name: missing_musicbrainz_data; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.missing_musicbrainz_data (
    id integer NOT NULL,
    user_id integer NOT NULL,
    data jsonb NOT NULL,
    source public.mb_missing_data_source_enum NOT NULL,
    created timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE public.missing_musicbrainz_data OWNER TO listenbrainz;

--
-- Name: missing_musicbrainz_data_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.missing_musicbrainz_data_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.missing_musicbrainz_data_id_seq OWNER TO listenbrainz;

--
-- Name: missing_musicbrainz_data_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.missing_musicbrainz_data_id_seq OWNED BY public.missing_musicbrainz_data.id;


--
-- Name: pinned_recording; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.pinned_recording (
    id integer NOT NULL,
    user_id integer NOT NULL,
    recording_msid uuid,
    recording_mbid uuid,
    blurb_content text,
    pinned_until timestamp with time zone NOT NULL,
    created timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT pinned_rec_recording_msid_or_recording_mbid_check CHECK (((recording_msid IS NOT NULL) OR (recording_mbid IS NOT NULL)))
);


ALTER TABLE public.pinned_recording OWNER TO listenbrainz;

--
-- Name: pinned_recording_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.pinned_recording_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.pinned_recording_id_seq OWNER TO listenbrainz;

--
-- Name: pinned_recording_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.pinned_recording_id_seq OWNED BY public.pinned_recording.id;


--
-- Name: recommendation_feedback; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.recommendation_feedback (
    id integer NOT NULL,
    user_id integer NOT NULL,
    recording_mbid uuid NOT NULL,
    rating public.recommendation_feedback_type_enum NOT NULL,
    created timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE public.recommendation_feedback OWNER TO listenbrainz;

--
-- Name: recommendation_feedback_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.recommendation_feedback_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.recommendation_feedback_id_seq OWNER TO listenbrainz;

--
-- Name: recommendation_feedback_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.recommendation_feedback_id_seq OWNED BY public.recommendation_feedback.id;


--
-- Name: recording; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.recording (
    id integer NOT NULL,
    gid uuid NOT NULL,
    data integer NOT NULL,
    artist uuid NOT NULL,
    release uuid,
    submitted timestamp with time zone DEFAULT now()
);


ALTER TABLE public.recording OWNER TO listenbrainz;

--
-- Name: recording_feedback; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.recording_feedback (
    id integer NOT NULL,
    user_id integer NOT NULL,
    recording_msid uuid,
    recording_mbid uuid,
    score smallint NOT NULL,
    created timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT feedback_recording_msid_or_recording_mbid_check CHECK (((recording_msid IS NOT NULL) OR (recording_mbid IS NOT NULL)))
);


ALTER TABLE public.recording_feedback OWNER TO listenbrainz;

--
-- Name: recording_feedback_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.recording_feedback_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.recording_feedback_id_seq OWNER TO listenbrainz;

--
-- Name: recording_feedback_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.recording_feedback_id_seq OWNED BY public.recording_feedback.id;


--
-- Name: recording_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.recording_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.recording_id_seq OWNER TO listenbrainz;

--
-- Name: recording_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.recording_id_seq OWNED BY public.recording.id;


--
-- Name: recording_json; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.recording_json (
    id integer NOT NULL,
    data jsonb NOT NULL,
    data_sha256 character(64) NOT NULL,
    meta_sha256 character(64) NOT NULL
);


ALTER TABLE public.recording_json OWNER TO listenbrainz;

--
-- Name: recording_json_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.recording_json_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.recording_json_id_seq OWNER TO listenbrainz;

--
-- Name: recording_json_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.recording_json_id_seq OWNED BY public.recording_json.id;


--
-- Name: release; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.release (
    gid uuid NOT NULL,
    title text NOT NULL,
    submitted timestamp with time zone DEFAULT now()
);


ALTER TABLE public.release OWNER TO listenbrainz;

--
-- Name: release_color; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.release_color (
    id integer NOT NULL,
    caa_id bigint NOT NULL,
    release_mbid uuid NOT NULL,
    red smallint NOT NULL,
    green smallint NOT NULL,
    blue smallint NOT NULL,
    color public.cube,
    last_updated timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE public.release_color OWNER TO listenbrainz;

--
-- Name: release_color_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.release_color_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.release_color_id_seq OWNER TO listenbrainz;

--
-- Name: release_color_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.release_color_id_seq OWNED BY public.release_color.id;


--
-- Name: reported_users; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.reported_users (
    id integer NOT NULL,
    reporter_user_id integer NOT NULL,
    reported_user_id integer NOT NULL,
    reported_at timestamp with time zone DEFAULT now(),
    reason text
);


ALTER TABLE public.reported_users OWNER TO listenbrainz;

--
-- Name: reported_users_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.reported_users_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.reported_users_id_seq OWNER TO listenbrainz;

--
-- Name: reported_users_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.reported_users_id_seq OWNED BY public.reported_users.id;


--
-- Name: spotify_auth; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.spotify_auth (
    user_id integer NOT NULL,
    user_token character varying NOT NULL,
    token_expires timestamp with time zone,
    refresh_token character varying NOT NULL,
    last_updated timestamp with time zone,
    latest_listened_at timestamp with time zone,
    record_listens boolean DEFAULT true,
    error_message character varying,
    permission character varying NOT NULL
);


ALTER TABLE public.spotify_auth OWNER TO listenbrainz;

--
-- Name: user; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public."user" (
    id integer NOT NULL,
    created timestamp with time zone DEFAULT now(),
    musicbrainz_id character varying NOT NULL,
    auth_token character varying,
    last_login timestamp with time zone DEFAULT now() NOT NULL,
    latest_import timestamp with time zone DEFAULT '1970-01-01 00:00:00'::timestamp without time zone NOT NULL,
    gdpr_agreed timestamp with time zone,
    musicbrainz_row_id integer NOT NULL,
    login_id text DEFAULT (public.uuid_generate_v4())::text NOT NULL,
    email text
);


ALTER TABLE public."user" OWNER TO listenbrainz;

--
-- Name: user_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.user_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.user_id_seq OWNER TO listenbrainz;

--
-- Name: user_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.user_id_seq OWNED BY public."user".id;


--
-- Name: user_relationship; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.user_relationship (
    user_0 integer NOT NULL,
    user_1 integer NOT NULL,
    relationship_type public.user_relationship_enum NOT NULL,
    created timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE public.user_relationship OWNER TO listenbrainz;

--
-- Name: user_timeline_event; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.user_timeline_event (
    id integer NOT NULL,
    user_id integer,
    event_type public.user_timeline_event_type_enum,
    metadata jsonb,
    created timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE public.user_timeline_event OWNER TO listenbrainz;

--
-- Name: user_timeline_event_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.user_timeline_event_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.user_timeline_event_id_seq OWNER TO listenbrainz;

--
-- Name: user_timeline_event_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.user_timeline_event_id_seq OWNED BY public.user_timeline_event.id;


--
-- Name: cf_recording; Type: TABLE; Schema: recommendation; Owner: listenbrainz
--

CREATE TABLE recommendation.cf_recording (
    id integer NOT NULL,
    user_id integer NOT NULL,
    recording_mbid jsonb NOT NULL,
    created timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE recommendation.cf_recording OWNER TO listenbrainz;

--
-- Name: cf_recording_id_seq; Type: SEQUENCE; Schema: recommendation; Owner: listenbrainz
--

CREATE SEQUENCE recommendation.cf_recording_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE recommendation.cf_recording_id_seq OWNER TO listenbrainz;

--
-- Name: cf_recording_id_seq; Type: SEQUENCE OWNED BY; Schema: recommendation; Owner: listenbrainz
--

ALTER SEQUENCE recommendation.cf_recording_id_seq OWNED BY recommendation.cf_recording.id;


--
-- Name: recommender; Type: TABLE; Schema: recommendation; Owner: listenbrainz
--

CREATE TABLE recommendation.recommender (
    id integer NOT NULL,
    user_id integer NOT NULL,
    repository text NOT NULL,
    name text NOT NULL,
    created timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE recommendation.recommender OWNER TO listenbrainz;

--
-- Name: recommender_id_seq; Type: SEQUENCE; Schema: recommendation; Owner: listenbrainz
--

CREATE SEQUENCE recommendation.recommender_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE recommendation.recommender_id_seq OWNER TO listenbrainz;

--
-- Name: recommender_id_seq; Type: SEQUENCE OWNED BY; Schema: recommendation; Owner: listenbrainz
--

ALTER SEQUENCE recommendation.recommender_id_seq OWNED BY recommendation.recommender.id;


--
-- Name: recommender_session; Type: TABLE; Schema: recommendation; Owner: listenbrainz
--

CREATE TABLE recommendation.recommender_session (
    id integer NOT NULL,
    recommender_id integer NOT NULL,
    user_id integer NOT NULL,
    created timestamp with time zone DEFAULT now() NOT NULL,
    data jsonb
);


ALTER TABLE recommendation.recommender_session OWNER TO listenbrainz;

--
-- Name: recommender_session_id_seq; Type: SEQUENCE; Schema: recommendation; Owner: listenbrainz
--

CREATE SEQUENCE recommendation.recommender_session_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE recommendation.recommender_session_id_seq OWNER TO listenbrainz;

--
-- Name: recommender_session_id_seq; Type: SEQUENCE OWNED BY; Schema: recommendation; Owner: listenbrainz
--

ALTER SEQUENCE recommendation.recommender_session_id_seq OWNED BY recommendation.recommender_session.id;


--
-- Name: recording_session; Type: TABLE; Schema: recommendation; Owner: listenbrainz
--

CREATE TABLE recommendation.recording_session (
    last_used timestamp with time zone DEFAULT now() NOT NULL,
    recording_msid uuid NOT NULL,
    session_id integer NOT NULL
);


ALTER TABLE recommendation.recording_session OWNER TO listenbrainz;

--
-- Name: similar_user; Type: TABLE; Schema: recommendation; Owner: listenbrainz
--

CREATE TABLE recommendation.similar_user (
    user_id integer NOT NULL,
    similar_users jsonb,
    last_updated timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE recommendation.similar_user OWNER TO listenbrainz;

--
-- Name: artist; Type: TABLE; Schema: statistics; Owner: listenbrainz
--

CREATE TABLE statistics.artist (
    id integer NOT NULL,
    msid uuid NOT NULL,
    name character varying,
    release jsonb,
    recording jsonb,
    listener jsonb,
    listen_count jsonb,
    last_updated timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE statistics.artist OWNER TO listenbrainz;

--
-- Name: artist_id_seq; Type: SEQUENCE; Schema: statistics; Owner: listenbrainz
--

CREATE SEQUENCE statistics.artist_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE statistics.artist_id_seq OWNER TO listenbrainz;

--
-- Name: artist_id_seq; Type: SEQUENCE OWNED BY; Schema: statistics; Owner: listenbrainz
--

ALTER SEQUENCE statistics.artist_id_seq OWNED BY statistics.artist.id;


--
-- Name: recording; Type: TABLE; Schema: statistics; Owner: listenbrainz
--

CREATE TABLE statistics.recording (
    id integer NOT NULL,
    msid uuid NOT NULL,
    name character varying,
    listener jsonb,
    listen_count jsonb,
    last_updated timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE statistics.recording OWNER TO listenbrainz;

--
-- Name: recording_id_seq; Type: SEQUENCE; Schema: statistics; Owner: listenbrainz
--

CREATE SEQUENCE statistics.recording_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE statistics.recording_id_seq OWNER TO listenbrainz;

--
-- Name: recording_id_seq; Type: SEQUENCE OWNED BY; Schema: statistics; Owner: listenbrainz
--

ALTER SEQUENCE statistics.recording_id_seq OWNED BY statistics.recording.id;


--
-- Name: release; Type: TABLE; Schema: statistics; Owner: listenbrainz
--

CREATE TABLE statistics.release (
    id integer NOT NULL,
    msid uuid NOT NULL,
    name character varying,
    recording jsonb,
    listener jsonb,
    listen_count jsonb,
    last_updated timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE statistics.release OWNER TO listenbrainz;

--
-- Name: release_id_seq; Type: SEQUENCE; Schema: statistics; Owner: listenbrainz
--

CREATE SEQUENCE statistics.release_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE statistics.release_id_seq OWNER TO listenbrainz;

--
-- Name: release_id_seq; Type: SEQUENCE OWNED BY; Schema: statistics; Owner: listenbrainz
--

ALTER SEQUENCE statistics.release_id_seq OWNED BY statistics.release.id;


--
-- Name: sitewide; Type: TABLE; Schema: statistics; Owner: listenbrainz
--

CREATE TABLE statistics.sitewide (
    id integer NOT NULL,
    stats_range text,
    artist jsonb,
    release jsonb,
    recording jsonb,
    listening_activity jsonb,
    last_updated timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE statistics.sitewide OWNER TO listenbrainz;

--
-- Name: sitewide_id_seq; Type: SEQUENCE; Schema: statistics; Owner: listenbrainz
--

CREATE SEQUENCE statistics.sitewide_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE statistics.sitewide_id_seq OWNER TO listenbrainz;

--
-- Name: sitewide_id_seq; Type: SEQUENCE OWNED BY; Schema: statistics; Owner: listenbrainz
--

ALTER SEQUENCE statistics.sitewide_id_seq OWNED BY statistics.sitewide.id;


--
-- Name: user; Type: TABLE; Schema: statistics; Owner: listenbrainz
--

CREATE TABLE statistics."user" (
    id integer NOT NULL,
    user_id integer NOT NULL,
    stats_type public.user_stats_type,
    stats_range public.stats_range_type,
    data jsonb,
    count integer,
    from_ts bigint,
    to_ts bigint,
    last_updated timestamp with time zone DEFAULT now() NOT NULL
);


ALTER TABLE statistics."user" OWNER TO listenbrainz;

--
-- Name: user_id_seq; Type: SEQUENCE; Schema: statistics; Owner: listenbrainz
--

CREATE SEQUENCE statistics.user_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE statistics.user_id_seq OWNER TO listenbrainz;

--
-- Name: user_id_seq; Type: SEQUENCE OWNED BY; Schema: statistics; Owner: listenbrainz
--

ALTER SEQUENCE statistics.user_id_seq OWNED BY statistics."user".id;


--
-- Name: year_in_music; Type: TABLE; Schema: statistics; Owner: listenbrainz
--

CREATE TABLE statistics.year_in_music (
    user_id integer NOT NULL,
    data jsonb
);


ALTER TABLE statistics.year_in_music OWNER TO listenbrainz;

--
-- Name: session id; Type: DEFAULT; Schema: api_compat; Owner: listenbrainz
--

ALTER TABLE ONLY api_compat.session ALTER COLUMN id SET DEFAULT nextval('api_compat.session_id_seq'::regclass);


--
-- Name: token id; Type: DEFAULT; Schema: api_compat; Owner: listenbrainz
--

ALTER TABLE ONLY api_compat.token ALTER COLUMN id SET DEFAULT nextval('api_compat.token_id_seq'::regclass);


--
-- Name: playlist id; Type: DEFAULT; Schema: playlist; Owner: listenbrainz
--

ALTER TABLE ONLY playlist.playlist ALTER COLUMN id SET DEFAULT nextval('playlist.playlist_id_seq'::regclass);


--
-- Name: playlist_recording id; Type: DEFAULT; Schema: playlist; Owner: listenbrainz
--

ALTER TABLE ONLY playlist.playlist_recording ALTER COLUMN id SET DEFAULT nextval('playlist.playlist_recording_id_seq'::regclass);


--
-- Name: data_dump id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.data_dump ALTER COLUMN id SET DEFAULT nextval('public.data_dump_id_seq'::regclass);


--
-- Name: external_service_oauth id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.external_service_oauth ALTER COLUMN id SET DEFAULT nextval('public.external_service_oauth_id_seq'::regclass);


--
-- Name: listen_delete_metadata id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.listen_delete_metadata ALTER COLUMN id SET DEFAULT nextval('public.listen_delete_metadata_id_seq'::regclass);


--
-- Name: listens_importer id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.listens_importer ALTER COLUMN id SET DEFAULT nextval('public.listens_importer_id_seq'::regclass);


--
-- Name: missing_musicbrainz_data id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.missing_musicbrainz_data ALTER COLUMN id SET DEFAULT nextval('public.missing_musicbrainz_data_id_seq'::regclass);


--
-- Name: pinned_recording id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.pinned_recording ALTER COLUMN id SET DEFAULT nextval('public.pinned_recording_id_seq'::regclass);


--
-- Name: recommendation_feedback id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recommendation_feedback ALTER COLUMN id SET DEFAULT nextval('public.recommendation_feedback_id_seq'::regclass);


--
-- Name: recording id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recording ALTER COLUMN id SET DEFAULT nextval('public.recording_id_seq'::regclass);


--
-- Name: recording_feedback id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recording_feedback ALTER COLUMN id SET DEFAULT nextval('public.recording_feedback_id_seq'::regclass);


--
-- Name: recording_json id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recording_json ALTER COLUMN id SET DEFAULT nextval('public.recording_json_id_seq'::regclass);


--
-- Name: release_color id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.release_color ALTER COLUMN id SET DEFAULT nextval('public.release_color_id_seq'::regclass);


--
-- Name: reported_users id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.reported_users ALTER COLUMN id SET DEFAULT nextval('public.reported_users_id_seq'::regclass);


--
-- Name: user id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public."user" ALTER COLUMN id SET DEFAULT nextval('public.user_id_seq'::regclass);


--
-- Name: user_timeline_event id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.user_timeline_event ALTER COLUMN id SET DEFAULT nextval('public.user_timeline_event_id_seq'::regclass);


--
-- Name: cf_recording id; Type: DEFAULT; Schema: recommendation; Owner: listenbrainz
--

ALTER TABLE ONLY recommendation.cf_recording ALTER COLUMN id SET DEFAULT nextval('recommendation.cf_recording_id_seq'::regclass);


--
-- Name: recommender id; Type: DEFAULT; Schema: recommendation; Owner: listenbrainz
--

ALTER TABLE ONLY recommendation.recommender ALTER COLUMN id SET DEFAULT nextval('recommendation.recommender_id_seq'::regclass);


--
-- Name: recommender_session id; Type: DEFAULT; Schema: recommendation; Owner: listenbrainz
--

ALTER TABLE ONLY recommendation.recommender_session ALTER COLUMN id SET DEFAULT nextval('recommendation.recommender_session_id_seq'::regclass);


--
-- Name: artist id; Type: DEFAULT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics.artist ALTER COLUMN id SET DEFAULT nextval('statistics.artist_id_seq'::regclass);


--
-- Name: recording id; Type: DEFAULT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics.recording ALTER COLUMN id SET DEFAULT nextval('statistics.recording_id_seq'::regclass);


--
-- Name: release id; Type: DEFAULT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics.release ALTER COLUMN id SET DEFAULT nextval('statistics.release_id_seq'::regclass);


--
-- Name: sitewide id; Type: DEFAULT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics.sitewide ALTER COLUMN id SET DEFAULT nextval('statistics.sitewide_id_seq'::regclass);


--
-- Name: user id; Type: DEFAULT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics."user" ALTER COLUMN id SET DEFAULT nextval('statistics.user_id_seq'::regclass);


--
-- Name: session session_pkey; Type: CONSTRAINT; Schema: api_compat; Owner: listenbrainz
--

ALTER TABLE ONLY api_compat.session
    ADD CONSTRAINT session_pkey PRIMARY KEY (sid);


--
-- Name: session session_sid_uniq; Type: CONSTRAINT; Schema: api_compat; Owner: listenbrainz
--

ALTER TABLE ONLY api_compat.session
    ADD CONSTRAINT session_sid_uniq UNIQUE (sid);


--
-- Name: token token_api_key_uniq; Type: CONSTRAINT; Schema: api_compat; Owner: listenbrainz
--

ALTER TABLE ONLY api_compat.token
    ADD CONSTRAINT token_api_key_uniq UNIQUE (api_key);


--
-- Name: token token_token_uniq; Type: CONSTRAINT; Schema: api_compat; Owner: listenbrainz
--

ALTER TABLE ONLY api_compat.token
    ADD CONSTRAINT token_token_uniq UNIQUE (token);


--
-- Name: playlist playlist_pkey; Type: CONSTRAINT; Schema: playlist; Owner: listenbrainz
--

ALTER TABLE ONLY playlist.playlist
    ADD CONSTRAINT playlist_pkey PRIMARY KEY (id);


--
-- Name: playlist_recording playlist_recording_pkey; Type: CONSTRAINT; Schema: playlist; Owner: listenbrainz
--

ALTER TABLE ONLY playlist.playlist_recording
    ADD CONSTRAINT playlist_recording_pkey PRIMARY KEY (id);


--
-- Name: artist_credit artist_credit_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.artist_credit
    ADD CONSTRAINT artist_credit_pkey PRIMARY KEY (gid);


--
-- Name: external_service_oauth external_service_oauth_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.external_service_oauth
    ADD CONSTRAINT external_service_oauth_pkey PRIMARY KEY (id);


--
-- Name: listens_importer listens_importer_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.listens_importer
    ADD CONSTRAINT listens_importer_pkey PRIMARY KEY (id);


--
-- Name: mbid_mapping_metadata mbid_mapping_metadata_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.mbid_mapping_metadata
    ADD CONSTRAINT mbid_mapping_metadata_pkey PRIMARY KEY (recording_mbid);


--
-- Name: missing_musicbrainz_data missing_mb_data_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.missing_musicbrainz_data
    ADD CONSTRAINT missing_mb_data_pkey PRIMARY KEY (id);


--
-- Name: pinned_recording pinned_recording_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.pinned_recording
    ADD CONSTRAINT pinned_recording_pkey PRIMARY KEY (id);


--
-- Name: recommendation_feedback recommendation_feedback_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recommendation_feedback
    ADD CONSTRAINT recommendation_feedback_pkey PRIMARY KEY (id);


--
-- Name: recording_feedback recording_feedback_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recording_feedback
    ADD CONSTRAINT recording_feedback_pkey PRIMARY KEY (id);


--
-- Name: recording recording_gid_unique; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recording
    ADD CONSTRAINT recording_gid_unique UNIQUE (gid);


--
-- Name: recording_json recording_json_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recording_json
    ADD CONSTRAINT recording_json_pkey PRIMARY KEY (id);


--
-- Name: recording recording_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recording
    ADD CONSTRAINT recording_pkey PRIMARY KEY (id);


--
-- Name: release_color release_color_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.release_color
    ADD CONSTRAINT release_color_pkey PRIMARY KEY (id);


--
-- Name: release release_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.release
    ADD CONSTRAINT release_pkey PRIMARY KEY (gid);


--
-- Name: spotify_auth spotify_auth_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.spotify_auth
    ADD CONSTRAINT spotify_auth_pkey PRIMARY KEY (user_id);


--
-- Name: missing_musicbrainz_data user_id_unique; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.missing_musicbrainz_data
    ADD CONSTRAINT user_id_unique UNIQUE (user_id);


--
-- Name: user user_login_id_key; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public."user"
    ADD CONSTRAINT user_login_id_key UNIQUE (login_id);


--
-- Name: user user_musicbrainz_id_key; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public."user"
    ADD CONSTRAINT user_musicbrainz_id_key UNIQUE (musicbrainz_id);


--
-- Name: user user_musicbrainz_row_id_key; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public."user"
    ADD CONSTRAINT user_musicbrainz_row_id_key UNIQUE (musicbrainz_row_id);


--
-- Name: user user_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public."user"
    ADD CONSTRAINT user_pkey PRIMARY KEY (id);


--
-- Name: user_relationship user_relationship_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.user_relationship
    ADD CONSTRAINT user_relationship_pkey PRIMARY KEY (user_0, user_1, relationship_type);


--
-- Name: user_timeline_event user_timeline_event_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.user_timeline_event
    ADD CONSTRAINT user_timeline_event_pkey PRIMARY KEY (id);


--
-- Name: cf_recording rec_cf_recording_pkey; Type: CONSTRAINT; Schema: recommendation; Owner: listenbrainz
--

ALTER TABLE ONLY recommendation.cf_recording
    ADD CONSTRAINT rec_cf_recording_pkey PRIMARY KEY (id);


--
-- Name: recommender rec_recommender_pkey; Type: CONSTRAINT; Schema: recommendation; Owner: listenbrainz
--

ALTER TABLE ONLY recommendation.recommender
    ADD CONSTRAINT rec_recommender_pkey PRIMARY KEY (id);


--
-- Name: recommender_session rec_recommender_session_pkey; Type: CONSTRAINT; Schema: recommendation; Owner: listenbrainz
--

ALTER TABLE ONLY recommendation.recommender_session
    ADD CONSTRAINT rec_recommender_session_pkey PRIMARY KEY (id);


--
-- Name: cf_recording user_id_unique; Type: CONSTRAINT; Schema: recommendation; Owner: listenbrainz
--

ALTER TABLE ONLY recommendation.cf_recording
    ADD CONSTRAINT user_id_unique UNIQUE (user_id);


--
-- Name: artist artist_stats_msid_uniq; Type: CONSTRAINT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics.artist
    ADD CONSTRAINT artist_stats_msid_uniq UNIQUE (msid);


--
-- Name: recording recording_stats_msid_uniq; Type: CONSTRAINT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics.recording
    ADD CONSTRAINT recording_stats_msid_uniq UNIQUE (msid);


--
-- Name: release release_stats_msid_uniq; Type: CONSTRAINT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics.release
    ADD CONSTRAINT release_stats_msid_uniq UNIQUE (msid);


--
-- Name: artist stats_artist_pkey; Type: CONSTRAINT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics.artist
    ADD CONSTRAINT stats_artist_pkey PRIMARY KEY (id);


--
-- Name: sitewide stats_range_uniq; Type: CONSTRAINT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics.sitewide
    ADD CONSTRAINT stats_range_uniq UNIQUE (stats_range);


--
-- Name: recording stats_recording_pkey; Type: CONSTRAINT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics.recording
    ADD CONSTRAINT stats_recording_pkey PRIMARY KEY (id);


--
-- Name: release stats_release_pkey; Type: CONSTRAINT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics.release
    ADD CONSTRAINT stats_release_pkey PRIMARY KEY (id);


--
-- Name: user stats_user_pkey; Type: CONSTRAINT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics."user"
    ADD CONSTRAINT stats_user_pkey PRIMARY KEY (id);


--
-- Name: year_in_music stats_year_in_music_pkey; Type: CONSTRAINT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics.year_in_music
    ADD CONSTRAINT stats_year_in_music_pkey PRIMARY KEY (user_id);


--
-- Name: sid_api_key_ndx_session; Type: INDEX; Schema: api_compat; Owner: listenbrainz
--

CREATE UNIQUE INDEX sid_api_key_ndx_session ON api_compat.session USING btree (sid, api_key);


--
-- Name: sid_ndx_session; Type: INDEX; Schema: api_compat; Owner: listenbrainz
--

CREATE UNIQUE INDEX sid_ndx_session ON api_compat.session USING btree (sid);


--
-- Name: token_api_key_ndx_token; Type: INDEX; Schema: api_compat; Owner: listenbrainz
--

CREATE UNIQUE INDEX token_api_key_ndx_token ON api_compat.token USING btree (token, api_key);


--
-- Name: token_ndx_token; Type: INDEX; Schema: api_compat; Owner: listenbrainz
--

CREATE UNIQUE INDEX token_ndx_token ON api_compat.token USING btree (token);


--
-- Name: added_by_id_playlist_recording; Type: INDEX; Schema: playlist; Owner: listenbrainz
--

CREATE INDEX added_by_id_playlist_recording ON playlist.playlist_recording USING btree (added_by_id);


--
-- Name: collaborator_id_playlist_collaborator; Type: INDEX; Schema: playlist; Owner: listenbrainz
--

CREATE INDEX collaborator_id_playlist_collaborator ON playlist.playlist_collaborator USING btree (collaborator_id);


--
-- Name: copied_from_id_playlist; Type: INDEX; Schema: playlist; Owner: listenbrainz
--

CREATE INDEX copied_from_id_playlist ON playlist.playlist USING btree (copied_from_id);


--
-- Name: created_for_id_playlist; Type: INDEX; Schema: playlist; Owner: listenbrainz
--

CREATE INDEX created_for_id_playlist ON playlist.playlist USING btree (created_for_id);


--
-- Name: creator_id_playlist; Type: INDEX; Schema: playlist; Owner: listenbrainz
--

CREATE INDEX creator_id_playlist ON playlist.playlist USING btree (creator_id);


--
-- Name: mbid_playlist; Type: INDEX; Schema: playlist; Owner: listenbrainz
--

CREATE UNIQUE INDEX mbid_playlist ON playlist.playlist USING btree (mbid);


--
-- Name: mbid_playlist_recording; Type: INDEX; Schema: playlist; Owner: listenbrainz
--

CREATE INDEX mbid_playlist_recording ON playlist.playlist_recording USING btree (mbid);


--
-- Name: playlist_id_playlist_collaborator; Type: INDEX; Schema: playlist; Owner: listenbrainz
--

CREATE INDEX playlist_id_playlist_collaborator ON playlist.playlist_collaborator USING btree (playlist_id);


--
-- Name: playlist_id_playlist_recording; Type: INDEX; Schema: playlist; Owner: listenbrainz
--

CREATE INDEX playlist_id_playlist_recording ON playlist.playlist_recording USING btree (playlist_id);


--
-- Name: artist_mbid_array_ndx_recording_json; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX artist_mbid_array_ndx_recording_json ON public.recording_json USING btree (public.convert_json_array_to_sorted_uuid_array((data -> 'artist_mbids'::text)));


--
-- Name: artist_mbid_ndx_recording_json; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX artist_mbid_ndx_recording_json ON public.recording_json USING btree (((data ->> 'artist_mbids'::text)));


--
-- Name: artist_ndx_recording; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX artist_ndx_recording ON public.recording USING btree (artist);


--
-- Name: auth_token_ndx_user; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX auth_token_ndx_user ON public."user" USING btree (auth_token);


--
-- Name: caa_id_ndx_release_color; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX caa_id_ndx_release_color ON public.release_color USING btree (caa_id);


--
-- Name: created_ndx_listen; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX created_ndx_listen ON public.listen USING btree (created);


--
-- Name: data_recording; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX data_recording ON public.recording USING btree (data);


--
-- Name: data_sha256_ndx_recording_json; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX data_sha256_ndx_recording_json ON public.recording_json USING btree (data_sha256);


--
-- Name: event_type_ndx_user_timeline_event; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX event_type_ndx_user_timeline_event ON public.user_timeline_event USING btree (event_type);


--
-- Name: gid_ndx_recording; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX gid_ndx_recording ON public.recording USING btree (gid);


--
-- Name: last_updated_ndx_mbid_mapping; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX last_updated_ndx_mbid_mapping ON public.mbid_mapping USING btree (last_updated);


--
-- Name: latest_listened_at_ndx_listens_importer; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX latest_listened_at_ndx_listens_importer ON public.listens_importer USING btree (latest_listened_at DESC NULLS LAST);


--
-- Name: latest_listened_at_spotify_auth; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX latest_listened_at_spotify_auth ON public.spotify_auth USING btree (latest_listened_at DESC NULLS LAST);


--
-- Name: listen_listened_at_idx; Type: INDEX; Schema: public; Owner: listenbrainz
--



--
-- Name: listened_at_track_name_user_id_ndx_listen; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX listened_at_track_name_user_id_ndx_listen ON public.listen USING btree (listened_at DESC, track_name, user_id);


--
-- Name: listened_at_user_id_ndx_listen; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX listened_at_user_id_ndx_listen ON public.listen USING btree (listened_at DESC, user_id);


--
-- Name: login_id_ndx_user; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX login_id_ndx_user ON public."user" USING btree (login_id);


--
-- Name: lower_musicbrainz_id_ndx_user; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX lower_musicbrainz_id_ndx_user ON public."user" USING btree (lower((musicbrainz_id)::text));


--
-- Name: match_type_ndx_mbid_mapping; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX match_type_ndx_mbid_mapping ON public.mbid_mapping USING btree (match_type);


--
-- Name: meta_sha256_ndx_recording_json; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX meta_sha256_ndx_recording_json ON public.recording_json USING btree (meta_sha256);


--
-- Name: name_ndx_artist_credit; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX name_ndx_artist_credit ON public.artist_credit USING btree (name);


--
-- Name: rating_recommendation_feedback; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX rating_recommendation_feedback ON public.recommendation_feedback USING btree (rating);


--
-- Name: recording_mbid_ndx_mbid_mapping; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX recording_mbid_ndx_mbid_mapping ON public.mbid_mapping USING btree (recording_mbid);


--
-- Name: recording_mbid_ndx_mbid_mapping_metadata; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX recording_mbid_ndx_mbid_mapping_metadata ON public.mbid_mapping_metadata USING btree (recording_mbid);


--
-- Name: recording_mbid_ndx_recording_json; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX recording_mbid_ndx_recording_json ON public.recording_json USING btree (((data ->> 'recording_mbid'::text)));


--
-- Name: recording_msid_ndx_listen; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX recording_msid_ndx_listen ON public.listen USING btree (((((data -> 'track_metadata'::text) -> 'additional_info'::text) ->> 'recording_msid'::text)));


--
-- Name: recording_msid_ndx_mbid_mapping; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX recording_msid_ndx_mbid_mapping ON public.mbid_mapping USING btree (recording_msid);


--
-- Name: release_mbid_ndx_recording_json; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX release_mbid_ndx_recording_json ON public.recording_json USING btree (((data ->> 'release_mbid'::text)));


--
-- Name: release_mbid_ndx_release_color; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX release_mbid_ndx_release_color ON public.release_color USING btree (release_mbid);


--
-- Name: release_ndx_recording; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX release_ndx_recording ON public.recording USING btree (release);


--
-- Name: reported_user_id_ndx_reported_users; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX reported_user_id_ndx_reported_users ON public.reported_users USING btree (reported_user_id);


--
-- Name: reporter_user_id_ndx_reported_users; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX reporter_user_id_ndx_reported_users ON public.reported_users USING btree (reporter_user_id);


--
-- Name: service_ndx_external_service_oauth; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX service_ndx_external_service_oauth ON public.external_service_oauth USING btree (service);


--
-- Name: service_ndx_listens_importer; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX service_ndx_listens_importer ON public.listens_importer USING btree (service);


--
-- Name: title_ndx_release; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX title_ndx_release ON public.release USING btree (title);


--
-- Name: user_0_user_relationship_ndx; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX user_0_user_relationship_ndx ON public.user_relationship USING btree (user_0);


--
-- Name: user_1_user_relationship_ndx; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX user_1_user_relationship_ndx ON public.user_relationship USING btree (user_1);


--
-- Name: user_id_event_type_ndx_user_timeline_event; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX user_id_event_type_ndx_user_timeline_event ON public.user_timeline_event USING btree (user_id, event_type);


--
-- Name: user_id_mbid_ndx_rec_feedback; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX user_id_mbid_ndx_rec_feedback ON public.recording_feedback USING btree (user_id, recording_mbid);


--
-- Name: user_id_ndx_external_service_oauth; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX user_id_ndx_external_service_oauth ON public.external_service_oauth USING btree (user_id);


--
-- Name: user_id_ndx_listen_user_metadata; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX user_id_ndx_listen_user_metadata ON public.listen_user_metadata USING btree (user_id);


--
-- Name: user_id_ndx_listens_importer; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX user_id_ndx_listens_importer ON public.listens_importer USING btree (user_id);


--
-- Name: user_id_ndx_pinned_recording; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX user_id_ndx_pinned_recording ON public.pinned_recording USING btree (user_id);


--
-- Name: user_id_ndx_user_timeline_event; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX user_id_ndx_user_timeline_event ON public.user_timeline_event USING btree (user_id);


--
-- Name: user_id_rec_mbid_ndx_feedback; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX user_id_rec_mbid_ndx_feedback ON public.recommendation_feedback USING btree (user_id, recording_mbid);


--
-- Name: user_id_rec_msid_ndx_feedback; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX user_id_rec_msid_ndx_feedback ON public.recording_feedback USING btree (user_id, recording_msid);


--
-- Name: user_id_reports_ndx_reported_users; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX user_id_reports_ndx_reported_users ON public.reported_users USING btree (reporter_user_id, reported_user_id);


--
-- Name: user_id_service_ndx_external_service_oauth; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX user_id_service_ndx_external_service_oauth ON public.external_service_oauth USING btree (user_id, service);


--
-- Name: user_id_service_ndx_listens_importer; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX user_id_service_ndx_listens_importer ON public.listens_importer USING btree (user_id, service);


--
-- Name: user_name_search_trgm_idx; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX user_name_search_trgm_idx ON public."user" USING gist (musicbrainz_id public.gist_trgm_ops);


--
-- Name: user_id_ndx_similar_user; Type: INDEX; Schema: recommendation; Owner: listenbrainz
--

CREATE UNIQUE INDEX user_id_ndx_similar_user ON recommendation.similar_user USING btree (user_id);


--
-- Name: msid_ndx_artist_stats; Type: INDEX; Schema: statistics; Owner: listenbrainz
--

CREATE UNIQUE INDEX msid_ndx_artist_stats ON statistics.artist USING btree (msid);


--
-- Name: msid_ndx_recording_stats; Type: INDEX; Schema: statistics; Owner: listenbrainz
--

CREATE UNIQUE INDEX msid_ndx_recording_stats ON statistics.recording USING btree (msid);


--
-- Name: msid_ndx_release_stats; Type: INDEX; Schema: statistics; Owner: listenbrainz
--

CREATE UNIQUE INDEX msid_ndx_release_stats ON statistics.release USING btree (msid);


--
-- Name: user_id_ndx__user_stats; Type: INDEX; Schema: statistics; Owner: listenbrainz
--

CREATE INDEX user_id_ndx__user_stats ON statistics."user" USING btree (user_id);


--
-- Name: user_type_range_ndx_stats; Type: INDEX; Schema: statistics; Owner: listenbrainz
--

CREATE UNIQUE INDEX user_type_range_ndx_stats ON statistics."user" USING btree (user_id, stats_type, stats_range);


--
-- Name: listen ts_insert_blocker; Type: TRIGGER; Schema: public; Owner: listenbrainz
--



--
-- Name: session session_user_id_foreign_key; Type: FK CONSTRAINT; Schema: api_compat; Owner: listenbrainz
--

ALTER TABLE ONLY api_compat.session
    ADD CONSTRAINT session_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: token token_user_id_foreign_key; Type: FK CONSTRAINT; Schema: api_compat; Owner: listenbrainz
--

ALTER TABLE ONLY api_compat.token
    ADD CONSTRAINT token_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: playlist_recording playlist_id_foreign_key; Type: FK CONSTRAINT; Schema: playlist; Owner: listenbrainz
--

ALTER TABLE ONLY playlist.playlist_recording
    ADD CONSTRAINT playlist_id_foreign_key FOREIGN KEY (playlist_id) REFERENCES playlist.playlist(id) ON DELETE CASCADE;


--
-- Name: playlist_collaborator playlist_id_foreign_key; Type: FK CONSTRAINT; Schema: playlist; Owner: listenbrainz
--

ALTER TABLE ONLY playlist.playlist_collaborator
    ADD CONSTRAINT playlist_id_foreign_key FOREIGN KEY (playlist_id) REFERENCES playlist.playlist(id) ON DELETE CASCADE;


--
-- Name: external_service_oauth external_service_oauth_user_id_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.external_service_oauth
    ADD CONSTRAINT external_service_oauth_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: listens_importer listens_importer_external_service_oauth_id_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.listens_importer
    ADD CONSTRAINT listens_importer_external_service_oauth_id_foreign_key FOREIGN KEY (external_service_oauth_id) REFERENCES public.external_service_oauth(id) ON DELETE SET NULL;


--
-- Name: listens_importer listens_importer_user_id_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.listens_importer
    ADD CONSTRAINT listens_importer_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: mbid_mapping mbid_mapping_recording_mbid_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.mbid_mapping
    ADD CONSTRAINT mbid_mapping_recording_mbid_foreign_key FOREIGN KEY (recording_mbid) REFERENCES public.mbid_mapping_metadata(recording_mbid) ON DELETE CASCADE;


--
-- Name: missing_musicbrainz_data missing_mb_data_user_id_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.missing_musicbrainz_data
    ADD CONSTRAINT missing_mb_data_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: pinned_recording pinned_recording_user_id_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.pinned_recording
    ADD CONSTRAINT pinned_recording_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: recommendation_feedback recommendation_feedback_user_id_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recommendation_feedback
    ADD CONSTRAINT recommendation_feedback_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: recording_feedback recording_feedback_user_id_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recording_feedback
    ADD CONSTRAINT recording_feedback_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: recording recording_fk_recording_json; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recording
    ADD CONSTRAINT recording_fk_recording_json FOREIGN KEY (data) REFERENCES public.recording_json(id);


--
-- Name: reported_users reported_user_id_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.reported_users
    ADD CONSTRAINT reported_user_id_foreign_key FOREIGN KEY (reported_user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: reported_users reporter_user_id_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.reported_users
    ADD CONSTRAINT reporter_user_id_foreign_key FOREIGN KEY (reporter_user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: spotify_auth spotify_auth_user_id_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.spotify_auth
    ADD CONSTRAINT spotify_auth_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: user_relationship user_relationship_user_0_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.user_relationship
    ADD CONSTRAINT user_relationship_user_0_foreign_key FOREIGN KEY (user_0) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: user_relationship user_relationship_user_1_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.user_relationship
    ADD CONSTRAINT user_relationship_user_1_foreign_key FOREIGN KEY (user_1) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: user_timeline_event user_timeline_event_user_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.user_timeline_event
    ADD CONSTRAINT user_timeline_event_user_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: cf_recording cf_recording_user_id_foreign_key; Type: FK CONSTRAINT; Schema: recommendation; Owner: listenbrainz
--

ALTER TABLE ONLY recommendation.cf_recording
    ADD CONSTRAINT cf_recording_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: recommender_session recommender_session_recommender_foreign_key; Type: FK CONSTRAINT; Schema: recommendation; Owner: listenbrainz
--

ALTER TABLE ONLY recommendation.recommender_session
    ADD CONSTRAINT recommender_session_recommender_foreign_key FOREIGN KEY (recommender_id) REFERENCES recommendation.recommender(id) ON DELETE CASCADE;


--
-- Name: recommender recommender_user_id_foreign_key; Type: FK CONSTRAINT; Schema: recommendation; Owner: listenbrainz
--

ALTER TABLE ONLY recommendation.recommender
    ADD CONSTRAINT recommender_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: recording_session recording_session_recommender_session_foreign_key; Type: FK CONSTRAINT; Schema: recommendation; Owner: listenbrainz
--

ALTER TABLE ONLY recommendation.recording_session
    ADD CONSTRAINT recording_session_recommender_session_foreign_key FOREIGN KEY (session_id) REFERENCES recommendation.recommender_session(id) ON DELETE CASCADE;


--
-- Name: similar_user similar_user_user_id_foreign_key; Type: FK CONSTRAINT; Schema: recommendation; Owner: listenbrainz
--

ALTER TABLE ONLY recommendation.similar_user
    ADD CONSTRAINT similar_user_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: user user_stats_user_id_foreign_key; Type: FK CONSTRAINT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics."user"
    ADD CONSTRAINT user_stats_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- Name: year_in_music user_stats_year_in_music_user_id_foreign_key; Type: FK CONSTRAINT; Schema: statistics; Owner: listenbrainz
--

ALTER TABLE ONLY statistics.year_in_music
    ADD CONSTRAINT user_stats_year_in_music_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id) ON DELETE CASCADE;


--
-- PostgreSQL database dump complete
--

-- `listen` is a TimescaleDB hypertable in the release (admin/timescale/create_tables.sql): made one again where the
-- server has TimescaleDB; on a server without it the table stays plain, with the same columns. The function is named
-- with its schema, as pg_dump empties search_path above.
DO $ts$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'timescaledb') THEN
    CREATE EXTENSION IF NOT EXISTS timescaledb WITH SCHEMA public;
    PERFORM public.create_hypertable('public.listen'::regclass, 'listened_at'::name,
                                     chunk_time_interval => 432000::bigint);
  END IF;
END $ts$;

RESET ALL;
