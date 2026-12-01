-- Tasks.org 8.7.1's mirror on PostgreSQL 16: the tables of the app's SQLite file as tasks_owner's tables, no rows.
-- Made by apps/tasksorg/8.7.1/pg_env.py dump.
DO $owner$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tasks_owner') THEN CREATE ROLE tasks_owner NOLOGIN; END IF; END $owner$;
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

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: alarms; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.alarms (
    _id bigint NOT NULL,
    task bigint NOT NULL,
    "time" bigint NOT NULL
);


ALTER TABLE public.alarms OWNER TO tasks_owner;

--
-- Name: alarms__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.alarms__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.alarms__id_seq OWNER TO tasks_owner;

--
-- Name: alarms__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.alarms__id_seq OWNED BY public.alarms._id;


--
-- Name: caldav_accounts; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.caldav_accounts (
    cda_id bigint NOT NULL,
    cda_uuid text,
    cda_name text,
    cda_url text,
    cda_username text,
    cda_password text,
    cda_error text,
    cda_repeat bigint NOT NULL,
    cda_encryption_key text,
    cda_account_type bigint NOT NULL,
    cda_collapsed bigint NOT NULL
);


ALTER TABLE public.caldav_accounts OWNER TO tasks_owner;

--
-- Name: caldav_accounts_cda_id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.caldav_accounts_cda_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.caldav_accounts_cda_id_seq OWNER TO tasks_owner;

--
-- Name: caldav_accounts_cda_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.caldav_accounts_cda_id_seq OWNED BY public.caldav_accounts.cda_id;


--
-- Name: caldav_lists; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.caldav_lists (
    cdl_id bigint NOT NULL,
    cdl_account text,
    cdl_uuid text,
    cdl_name text,
    cdl_color bigint NOT NULL,
    cdl_ctag text,
    cdl_url text,
    cdl_icon bigint
);


ALTER TABLE public.caldav_lists OWNER TO tasks_owner;

--
-- Name: caldav_lists_cdl_id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.caldav_lists_cdl_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.caldav_lists_cdl_id_seq OWNER TO tasks_owner;

--
-- Name: caldav_lists_cdl_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.caldav_lists_cdl_id_seq OWNED BY public.caldav_lists.cdl_id;


--
-- Name: caldav_tasks; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.caldav_tasks (
    cd_id bigint NOT NULL,
    cd_task bigint NOT NULL,
    cd_calendar text,
    cd_object text,
    cd_remote_id text,
    cd_etag text,
    cd_last_sync bigint NOT NULL,
    cd_deleted bigint NOT NULL,
    cd_vtodo text,
    cd_remote_parent text
);


ALTER TABLE public.caldav_tasks OWNER TO tasks_owner;

--
-- Name: caldav_tasks_cd_id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.caldav_tasks_cd_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.caldav_tasks_cd_id_seq OWNER TO tasks_owner;

--
-- Name: caldav_tasks_cd_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.caldav_tasks_cd_id_seq OWNED BY public.caldav_tasks.cd_id;


--
-- Name: filters; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.filters (
    _id bigint NOT NULL,
    title text,
    sql text,
    "values" text,
    criterion text,
    f_color bigint,
    f_icon bigint
);


ALTER TABLE public.filters OWNER TO tasks_owner;

--
-- Name: filters__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.filters__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.filters__id_seq OWNER TO tasks_owner;

--
-- Name: filters__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.filters__id_seq OWNED BY public.filters._id;


--
-- Name: geofences; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.geofences (
    geofence_id bigint NOT NULL,
    task bigint NOT NULL,
    place text,
    radius bigint NOT NULL,
    arrival bigint NOT NULL,
    departure bigint NOT NULL
);


ALTER TABLE public.geofences OWNER TO tasks_owner;

--
-- Name: geofences_geofence_id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.geofences_geofence_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.geofences_geofence_id_seq OWNER TO tasks_owner;

--
-- Name: geofences_geofence_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.geofences_geofence_id_seq OWNED BY public.geofences.geofence_id;


--
-- Name: google_task_accounts; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.google_task_accounts (
    gta_id bigint NOT NULL,
    gta_account text,
    gta_error text,
    gta_etag text,
    gta_collapsed bigint NOT NULL
);


ALTER TABLE public.google_task_accounts OWNER TO tasks_owner;

--
-- Name: google_task_accounts_gta_id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.google_task_accounts_gta_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.google_task_accounts_gta_id_seq OWNER TO tasks_owner;

--
-- Name: google_task_accounts_gta_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.google_task_accounts_gta_id_seq OWNED BY public.google_task_accounts.gta_id;


--
-- Name: google_task_lists; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.google_task_lists (
    gtl_id bigint NOT NULL,
    gtl_account text,
    gtl_remote_id text,
    gtl_title text,
    gtl_remote_order bigint NOT NULL,
    gtl_last_sync bigint NOT NULL,
    gtl_color bigint,
    gtl_icon bigint
);


ALTER TABLE public.google_task_lists OWNER TO tasks_owner;

--
-- Name: google_task_lists_gtl_id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.google_task_lists_gtl_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.google_task_lists_gtl_id_seq OWNER TO tasks_owner;

--
-- Name: google_task_lists_gtl_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.google_task_lists_gtl_id_seq OWNED BY public.google_task_lists.gtl_id;


--
-- Name: google_tasks; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.google_tasks (
    gt_id bigint NOT NULL,
    gt_task bigint NOT NULL,
    gt_remote_id text,
    gt_list_id text,
    gt_parent bigint NOT NULL,
    gt_remote_parent text,
    gt_moved bigint NOT NULL,
    gt_order bigint NOT NULL,
    gt_remote_order bigint NOT NULL,
    gt_last_sync bigint NOT NULL,
    gt_deleted bigint NOT NULL
);


ALTER TABLE public.google_tasks OWNER TO tasks_owner;

--
-- Name: google_tasks_gt_id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.google_tasks_gt_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.google_tasks_gt_id_seq OWNER TO tasks_owner;

--
-- Name: google_tasks_gt_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.google_tasks_gt_id_seq OWNED BY public.google_tasks.gt_id;


--
-- Name: notification; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.notification (
    uid bigint NOT NULL,
    task bigint NOT NULL,
    "timestamp" bigint NOT NULL,
    type bigint NOT NULL,
    location bigint
);


ALTER TABLE public.notification OWNER TO tasks_owner;

--
-- Name: notification_uid_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.notification_uid_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.notification_uid_seq OWNER TO tasks_owner;

--
-- Name: notification_uid_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.notification_uid_seq OWNED BY public.notification.uid;


--
-- Name: places; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.places (
    place_id bigint NOT NULL,
    uid text,
    name text,
    address text,
    phone text,
    url text,
    latitude double precision NOT NULL,
    longitude double precision NOT NULL,
    place_color bigint NOT NULL,
    place_icon bigint NOT NULL
);


ALTER TABLE public.places OWNER TO tasks_owner;

--
-- Name: places_place_id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.places_place_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.places_place_id_seq OWNER TO tasks_owner;

--
-- Name: places_place_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.places_place_id_seq OWNED BY public.places.place_id;


--
-- Name: tagdata; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.tagdata (
    _id bigint NOT NULL,
    "remoteId" text,
    name text,
    color bigint,
    "tagOrdering" text,
    td_icon bigint
);


ALTER TABLE public.tagdata OWNER TO tasks_owner;

--
-- Name: tagdata__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.tagdata__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.tagdata__id_seq OWNER TO tasks_owner;

--
-- Name: tagdata__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.tagdata__id_seq OWNED BY public.tagdata._id;


--
-- Name: tags; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.tags (
    _id bigint NOT NULL,
    task bigint NOT NULL,
    name text,
    tag_uid text,
    task_uid text
);


ALTER TABLE public.tags OWNER TO tasks_owner;

--
-- Name: tags__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.tags__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.tags__id_seq OWNER TO tasks_owner;

--
-- Name: tags__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.tags__id_seq OWNED BY public.tags._id;


--
-- Name: task_attachments; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.task_attachments (
    _id bigint NOT NULL,
    "remoteId" text,
    task_id text,
    name text,
    path text,
    content_type text
);


ALTER TABLE public.task_attachments OWNER TO tasks_owner;

--
-- Name: task_attachments__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.task_attachments__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.task_attachments__id_seq OWNER TO tasks_owner;

--
-- Name: task_attachments__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.task_attachments__id_seq OWNED BY public.task_attachments._id;


--
-- Name: task_list_metadata; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.task_list_metadata (
    _id bigint NOT NULL,
    "remoteId" text,
    tag_uuid text,
    filter text,
    task_ids text
);


ALTER TABLE public.task_list_metadata OWNER TO tasks_owner;

--
-- Name: task_list_metadata__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.task_list_metadata__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.task_list_metadata__id_seq OWNER TO tasks_owner;

--
-- Name: task_list_metadata__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.task_list_metadata__id_seq OWNED BY public.task_list_metadata._id;


--
-- Name: tasks; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.tasks (
    _id bigint NOT NULL,
    title text,
    importance bigint,
    "dueDate" bigint,
    "hideUntil" bigint,
    created bigint,
    modified bigint,
    completed bigint,
    deleted bigint,
    notes text,
    "estimatedSeconds" bigint,
    "elapsedSeconds" bigint,
    "timerStart" bigint,
    "notificationFlags" bigint,
    notifications bigint,
    "lastNotified" bigint,
    "snoozeTime" bigint,
    recurrence text,
    "repeatUntil" bigint,
    "calendarUri" text,
    "remoteId" text,
    collapsed bigint NOT NULL,
    parent bigint NOT NULL,
    parent_uuid text
);


ALTER TABLE public.tasks OWNER TO tasks_owner;

--
-- Name: tasks__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.tasks__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.tasks__id_seq OWNER TO tasks_owner;

--
-- Name: tasks__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.tasks__id_seq OWNED BY public.tasks._id;


--
-- Name: userActivity; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public."userActivity" (
    _id bigint NOT NULL,
    "remoteId" text,
    message text,
    picture text,
    target_id text,
    created_at bigint
);


ALTER TABLE public."userActivity" OWNER TO tasks_owner;

--
-- Name: userActivity__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public."userActivity__id_seq"
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public."userActivity__id_seq" OWNER TO tasks_owner;

--
-- Name: userActivity__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public."userActivity__id_seq" OWNED BY public."userActivity"._id;


--
-- Name: alarms _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.alarms ALTER COLUMN _id SET DEFAULT nextval('public.alarms__id_seq'::regclass);


--
-- Name: caldav_accounts cda_id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.caldav_accounts ALTER COLUMN cda_id SET DEFAULT nextval('public.caldav_accounts_cda_id_seq'::regclass);


--
-- Name: caldav_lists cdl_id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.caldav_lists ALTER COLUMN cdl_id SET DEFAULT nextval('public.caldav_lists_cdl_id_seq'::regclass);


--
-- Name: caldav_tasks cd_id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.caldav_tasks ALTER COLUMN cd_id SET DEFAULT nextval('public.caldav_tasks_cd_id_seq'::regclass);


--
-- Name: filters _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.filters ALTER COLUMN _id SET DEFAULT nextval('public.filters__id_seq'::regclass);


--
-- Name: geofences geofence_id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.geofences ALTER COLUMN geofence_id SET DEFAULT nextval('public.geofences_geofence_id_seq'::regclass);


--
-- Name: google_task_accounts gta_id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.google_task_accounts ALTER COLUMN gta_id SET DEFAULT nextval('public.google_task_accounts_gta_id_seq'::regclass);


--
-- Name: google_task_lists gtl_id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.google_task_lists ALTER COLUMN gtl_id SET DEFAULT nextval('public.google_task_lists_gtl_id_seq'::regclass);


--
-- Name: google_tasks gt_id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.google_tasks ALTER COLUMN gt_id SET DEFAULT nextval('public.google_tasks_gt_id_seq'::regclass);


--
-- Name: notification uid; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.notification ALTER COLUMN uid SET DEFAULT nextval('public.notification_uid_seq'::regclass);


--
-- Name: places place_id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.places ALTER COLUMN place_id SET DEFAULT nextval('public.places_place_id_seq'::regclass);


--
-- Name: tagdata _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tagdata ALTER COLUMN _id SET DEFAULT nextval('public.tagdata__id_seq'::regclass);


--
-- Name: tags _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tags ALTER COLUMN _id SET DEFAULT nextval('public.tags__id_seq'::regclass);


--
-- Name: task_attachments _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.task_attachments ALTER COLUMN _id SET DEFAULT nextval('public.task_attachments__id_seq'::regclass);


--
-- Name: task_list_metadata _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.task_list_metadata ALTER COLUMN _id SET DEFAULT nextval('public.task_list_metadata__id_seq'::regclass);


--
-- Name: tasks _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tasks ALTER COLUMN _id SET DEFAULT nextval('public.tasks__id_seq'::regclass);


--
-- Name: userActivity _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public."userActivity" ALTER COLUMN _id SET DEFAULT nextval('public."userActivity__id_seq"'::regclass);


--
-- Name: alarms alarms_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.alarms
    ADD CONSTRAINT alarms_pkey PRIMARY KEY (_id);


--
-- Name: caldav_accounts caldav_accounts_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.caldav_accounts
    ADD CONSTRAINT caldav_accounts_pkey PRIMARY KEY (cda_id);


--
-- Name: caldav_lists caldav_lists_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.caldav_lists
    ADD CONSTRAINT caldav_lists_pkey PRIMARY KEY (cdl_id);


--
-- Name: caldav_tasks caldav_tasks_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.caldav_tasks
    ADD CONSTRAINT caldav_tasks_pkey PRIMARY KEY (cd_id);


--
-- Name: filters filters_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.filters
    ADD CONSTRAINT filters_pkey PRIMARY KEY (_id);


--
-- Name: geofences geofences_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.geofences
    ADD CONSTRAINT geofences_pkey PRIMARY KEY (geofence_id);


--
-- Name: google_task_accounts google_task_accounts_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.google_task_accounts
    ADD CONSTRAINT google_task_accounts_pkey PRIMARY KEY (gta_id);


--
-- Name: google_task_lists google_task_lists_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.google_task_lists
    ADD CONSTRAINT google_task_lists_pkey PRIMARY KEY (gtl_id);


--
-- Name: google_tasks google_tasks_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.google_tasks
    ADD CONSTRAINT google_tasks_pkey PRIMARY KEY (gt_id);


--
-- Name: notification notification_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.notification
    ADD CONSTRAINT notification_pkey PRIMARY KEY (uid);


--
-- Name: places places_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.places
    ADD CONSTRAINT places_pkey PRIMARY KEY (place_id);


--
-- Name: tagdata tagdata_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tagdata
    ADD CONSTRAINT tagdata_pkey PRIMARY KEY (_id);


--
-- Name: tags tags_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tags
    ADD CONSTRAINT tags_pkey PRIMARY KEY (_id);


--
-- Name: task_attachments task_attachments_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.task_attachments
    ADD CONSTRAINT task_attachments_pkey PRIMARY KEY (_id);


--
-- Name: task_list_metadata task_list_metadata_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.task_list_metadata
    ADD CONSTRAINT task_list_metadata_pkey PRIMARY KEY (_id);


--
-- Name: tasks tasks_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tasks
    ADD CONSTRAINT tasks_pkey PRIMARY KEY (_id);


--
-- Name: userActivity userActivity_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public."userActivity"
    ADD CONSTRAINT "userActivity_pkey" PRIMARY KEY (_id);


--
-- Name: caldav_tasks_cd_task; Type: INDEX; Schema: public; Owner: tasks_owner
--

CREATE INDEX caldav_tasks_cd_task ON public.caldav_tasks USING btree (cd_task);


--
-- Name: geofences_geo_task; Type: INDEX; Schema: public; Owner: tasks_owner
--

CREATE INDEX geofences_geo_task ON public.geofences USING btree (task);


--
-- Name: google_tasks_gt_list_parent; Type: INDEX; Schema: public; Owner: tasks_owner
--

CREATE INDEX google_tasks_gt_list_parent ON public.google_tasks USING btree (gt_list_id, gt_parent);


--
-- Name: google_tasks_gt_task; Type: INDEX; Schema: public; Owner: tasks_owner
--

CREATE INDEX google_tasks_gt_task ON public.google_tasks USING btree (gt_task);


--
-- Name: notification_index_notification_task; Type: INDEX; Schema: public; Owner: tasks_owner
--

CREATE UNIQUE INDEX notification_index_notification_task ON public.notification USING btree (task);


--
-- Name: places_place_uid; Type: INDEX; Schema: public; Owner: tasks_owner
--

CREATE UNIQUE INDEX places_place_uid ON public.places USING btree (uid);


--
-- Name: tags_tag_task; Type: INDEX; Schema: public; Owner: tasks_owner
--

CREATE INDEX tags_tag_task ON public.tags USING btree (task);


--
-- Name: tasks_active_and_visible; Type: INDEX; Schema: public; Owner: tasks_owner
--

CREATE INDEX tasks_active_and_visible ON public.tasks USING btree (completed, deleted, "hideUntil");


--
-- Name: tasks_t_rid; Type: INDEX; Schema: public; Owner: tasks_owner
--

CREATE UNIQUE INDEX tasks_t_rid ON public.tasks USING btree ("remoteId");


--
-- PostgreSQL database dump complete
--


RESET ALL;
