-- ListenBrainz v-2017-07-27 on PostgreSQL 16: the tables its own manage.py steps make (init_db, init_msb_db),
-- with no rows (pg_dump --schema-only of the one database lb_env.py up makes), owned by the app's database role listenbrainz.
-- Made by apps/listenbrainz/v-2017-07-27/pg_env.py dump; rebuild with `pg_env.py up` then `pg_env.py dump`. Step 2 of a port
-- runs it in each new database before pg.emit(create=False).
-- pg_dump's psql-only lines (\restrict, \unrestrict) are left out so a driver can run it; RESET ALL at the end puts
-- back the session settings pg_dump changes (search_path, check_function_bodies, row_security).
DO $owner$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'listenbrainz') THEN
  CREATE ROLE listenbrainz NOLOGIN; END IF; END $owner$;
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
-- Name: api_compat; Type: SCHEMA; Schema: -; Owner: listenbrainz
--

CREATE SCHEMA api_compat;


ALTER SCHEMA api_compat OWNER TO listenbrainz;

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
-- Name: artist_credit; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.artist_credit (
    gid uuid NOT NULL,
    name text NOT NULL,
    submitted timestamp with time zone DEFAULT now()
);


ALTER TABLE public.artist_credit OWNER TO listenbrainz;

--
-- Name: artist_credit_cluster; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.artist_credit_cluster (
    cluster_id uuid,
    artist_credit_gid uuid,
    updated timestamp with time zone NOT NULL
);


ALTER TABLE public.artist_credit_cluster OWNER TO listenbrainz;

--
-- Name: artist_credit_redirect; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.artist_credit_redirect (
    artist_credit_cluster_id uuid NOT NULL,
    artist_mbid uuid NOT NULL
);


ALTER TABLE public.artist_credit_redirect OWNER TO listenbrainz;

--
-- Name: listen; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.listen (
    id integer NOT NULL,
    user_id integer NOT NULL,
    ts timestamp with time zone NOT NULL,
    artist_msid uuid NOT NULL,
    release_msid uuid,
    recording_msid uuid NOT NULL
);


ALTER TABLE public.listen OWNER TO listenbrainz;

--
-- Name: listen_id_seq; Type: SEQUENCE; Schema: public; Owner: listenbrainz
--

CREATE SEQUENCE public.listen_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.listen_id_seq OWNER TO listenbrainz;

--
-- Name: listen_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: listenbrainz
--

ALTER SEQUENCE public.listen_id_seq OWNED BY public.listen.id;


--
-- Name: listen_json; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.listen_json (
    id integer NOT NULL,
    data jsonb NOT NULL
);


ALTER TABLE public.listen_json OWNER TO listenbrainz;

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
-- Name: recording_cluster; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.recording_cluster (
    cluster_id uuid NOT NULL,
    recording_gid uuid NOT NULL,
    updated timestamp with time zone NOT NULL
);


ALTER TABLE public.recording_cluster OWNER TO listenbrainz;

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
    data json NOT NULL,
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
-- Name: recording_redirect; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.recording_redirect (
    recording_cluster_id uuid NOT NULL,
    recording_mbid uuid NOT NULL
);


ALTER TABLE public.recording_redirect OWNER TO listenbrainz;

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
-- Name: release_cluster; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.release_cluster (
    cluster_id uuid,
    release_gid uuid,
    updated timestamp with time zone NOT NULL
);


ALTER TABLE public.release_cluster OWNER TO listenbrainz;

--
-- Name: release_redirect; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public.release_redirect (
    release_cluster_id uuid NOT NULL,
    release_mbid uuid NOT NULL
);


ALTER TABLE public.release_redirect OWNER TO listenbrainz;

--
-- Name: user; Type: TABLE; Schema: public; Owner: listenbrainz
--

CREATE TABLE public."user" (
    id integer NOT NULL,
    created timestamp with time zone DEFAULT now(),
    musicbrainz_id character varying NOT NULL,
    auth_token character varying,
    last_login timestamp with time zone,
    latest_import timestamp with time zone DEFAULT '1970-01-01 00:00:00'::timestamp without time zone NOT NULL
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
-- Name: session id; Type: DEFAULT; Schema: api_compat; Owner: listenbrainz
--

ALTER TABLE ONLY api_compat.session ALTER COLUMN id SET DEFAULT nextval('api_compat.session_id_seq'::regclass);


--
-- Name: token id; Type: DEFAULT; Schema: api_compat; Owner: listenbrainz
--

ALTER TABLE ONLY api_compat.token ALTER COLUMN id SET DEFAULT nextval('api_compat.token_id_seq'::regclass);


--
-- Name: listen id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.listen ALTER COLUMN id SET DEFAULT nextval('public.listen_id_seq'::regclass);


--
-- Name: recording id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recording ALTER COLUMN id SET DEFAULT nextval('public.recording_id_seq'::regclass);


--
-- Name: recording_json id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recording_json ALTER COLUMN id SET DEFAULT nextval('public.recording_json_id_seq'::regclass);


--
-- Name: user id; Type: DEFAULT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public."user" ALTER COLUMN id SET DEFAULT nextval('public.user_id_seq'::regclass);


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
-- Name: artist_credit artist_credit_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.artist_credit
    ADD CONSTRAINT artist_credit_pkey PRIMARY KEY (gid);


--
-- Name: listen listen_id_uniq; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.listen
    ADD CONSTRAINT listen_id_uniq UNIQUE (id);


--
-- Name: listen listen_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.listen
    ADD CONSTRAINT listen_pkey PRIMARY KEY (user_id, ts);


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
-- Name: release release_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.release
    ADD CONSTRAINT release_pkey PRIMARY KEY (gid);


--
-- Name: user user_musicbrainz_id_key; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public."user"
    ADD CONSTRAINT user_musicbrainz_id_key UNIQUE (musicbrainz_id);


--
-- Name: user user_pkey; Type: CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public."user"
    ADD CONSTRAINT user_pkey PRIMARY KEY (id);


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
-- Name: auth_token_ndx_user; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX auth_token_ndx_user ON public."user" USING btree (auth_token);


--
-- Name: cluster_id_ndx_artist_credit_cluster; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX cluster_id_ndx_artist_credit_cluster ON public.artist_credit_cluster USING btree (cluster_id);


--
-- Name: cluster_id_ndx_recording_cluster; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX cluster_id_ndx_recording_cluster ON public.recording_cluster USING btree (cluster_id);


--
-- Name: cluster_id_ndx_release_cluster; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX cluster_id_ndx_release_cluster ON public.release_cluster USING btree (cluster_id);


--
-- Name: data_recording; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX data_recording ON public.recording USING btree (data);


--
-- Name: data_sha256_ndx_recording_json; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX data_sha256_ndx_recording_json ON public.recording_json USING btree (data_sha256);


--
-- Name: gid_ndx_artist_credit_cluster; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX gid_ndx_artist_credit_cluster ON public.artist_credit_cluster USING btree (artist_credit_gid);


--
-- Name: gid_ndx_recording; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX gid_ndx_recording ON public.recording USING btree (gid);


--
-- Name: gid_ndx_recording_cluster; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX gid_ndx_recording_cluster ON public.recording_cluster USING btree (recording_gid);


--
-- Name: gid_ndx_release_cluster; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX gid_ndx_release_cluster ON public.release_cluster USING btree (release_gid);


--
-- Name: id_listen_json; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX id_listen_json ON public.listen_json USING btree (id);


--
-- Name: lower_musicbrainz_id_ndx_user; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX lower_musicbrainz_id_ndx_user ON public."user" USING btree (lower((musicbrainz_id)::text));


--
-- Name: meta_sha256_ndx_recording_json; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX meta_sha256_ndx_recording_json ON public.recording_json USING btree (meta_sha256);


--
-- Name: name_ndx_artist_credit; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX name_ndx_artist_credit ON public.artist_credit USING btree (name);


--
-- Name: title_ndx_release; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX title_ndx_release ON public.release USING btree (title);


--
-- Name: ts_ndx_listen; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX ts_ndx_listen ON public.listen USING btree (ts);


--
-- Name: user_id_ndx_listen; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE INDEX user_id_ndx_listen ON public.listen USING btree (user_id);


--
-- Name: user_id_ts_ndx_listen; Type: INDEX; Schema: public; Owner: listenbrainz
--

CREATE UNIQUE INDEX user_id_ts_ndx_listen ON public.listen USING btree (user_id, ts);


--
-- Name: session session_user_id_foreign_key; Type: FK CONSTRAINT; Schema: api_compat; Owner: listenbrainz
--

ALTER TABLE ONLY api_compat.session
    ADD CONSTRAINT session_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id);


--
-- Name: token token_user_id_foreign_key; Type: FK CONSTRAINT; Schema: api_compat; Owner: listenbrainz
--

ALTER TABLE ONLY api_compat.token
    ADD CONSTRAINT token_user_id_foreign_key FOREIGN KEY (user_id) REFERENCES public."user"(id);


--
-- Name: listen_json listen_json_id_foreign_key; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.listen_json
    ADD CONSTRAINT listen_json_id_foreign_key FOREIGN KEY (id) REFERENCES public.listen(id);


--
-- Name: recording_cluster recording_cluster_fk_recording; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recording_cluster
    ADD CONSTRAINT recording_cluster_fk_recording FOREIGN KEY (recording_gid) REFERENCES public.recording(gid);


--
-- Name: recording recording_fk_recording_json; Type: FK CONSTRAINT; Schema: public; Owner: listenbrainz
--

ALTER TABLE ONLY public.recording
    ADD CONSTRAINT recording_fk_recording_json FOREIGN KEY (data) REFERENCES public.recording_json(id);


--
-- PostgreSQL database dump complete
--

RESET ALL;
