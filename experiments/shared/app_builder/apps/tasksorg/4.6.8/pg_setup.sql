-- Tasks.org 4.6.8's mirror on PostgreSQL 16: the tables of the app's SQLite file as tasks_owner's tables, no rows.
-- Made by apps/tasksorg/4.6.8/pg_env.py dump.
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
-- Name: history; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.history (
    _id bigint NOT NULL,
    "columnString" text,
    created_at bigint,
    new_value text,
    old_value text,
    table_id text,
    tag_id text,
    target_id text,
    task text,
    user_id text,
    "remoteId" text
);


ALTER TABLE public.history OWNER TO tasks_owner;

--
-- Name: history__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.history__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.history__id_seq OWNER TO tasks_owner;

--
-- Name: history__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.history__id_seq OWNED BY public.history._id;


--
-- Name: metadata; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.metadata (
    _id bigint NOT NULL,
    created bigint,
    deleted bigint,
    key text,
    task bigint,
    value text,
    value2 text,
    value3 text,
    value4 text,
    value5 text,
    value6 text,
    value7 text
);


ALTER TABLE public.metadata OWNER TO tasks_owner;

--
-- Name: metadata__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.metadata__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.metadata__id_seq OWNER TO tasks_owner;

--
-- Name: metadata__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.metadata__id_seq OWNED BY public.metadata._id;


--
-- Name: store; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.store (
    _id bigint NOT NULL,
    item text,
    type text,
    value text,
    value2 text,
    value3 text,
    value4 text,
    value5 text
);


ALTER TABLE public.store OWNER TO tasks_owner;

--
-- Name: store__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.store__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.store__id_seq OWNER TO tasks_owner;

--
-- Name: store__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.store__id_seq OWNED BY public.store._id;


--
-- Name: tag_metadata; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.tag_metadata (
    _id bigint NOT NULL,
    created bigint,
    deleted bigint,
    key text,
    tag_id bigint,
    tag_uuid text,
    value text,
    value2 text,
    value3 text
);


ALTER TABLE public.tag_metadata OWNER TO tasks_owner;

--
-- Name: tag_metadata__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.tag_metadata__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.tag_metadata__id_seq OWNER TO tasks_owner;

--
-- Name: tag_metadata__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.tag_metadata__id_seq OWNED BY public.tag_metadata._id;


--
-- Name: tagdata; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.tagdata (
    _id bigint NOT NULL,
    completed bigint,
    created bigint,
    deleted bigint,
    flags bigint,
    "historyFetch" bigint,
    "historyHasMore" bigint,
    "isFolder" bigint,
    "isTeam" bigint,
    "isUnread" bigint,
    "lastActivityDate" bigint,
    "lastAutosync" bigint,
    members text,
    "memberCount" bigint,
    metadata_pushed_at bigint,
    modified bigint,
    name text,
    picture text,
    "pushedAt" bigint,
    "tagDescription" text,
    "tagOrdering" text,
    tasks_pushed_at bigint,
    "taskCount" bigint,
    thumb text,
    "user" text,
    activities_pushed_at bigint,
    "userId" text,
    "remoteId" text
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
-- Name: tags_outstanding; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.tags_outstanding (
    _id bigint NOT NULL,
    "columnString" text,
    "createdAt" bigint,
    "entityId" bigint,
    "valueString" text
);


ALTER TABLE public.tags_outstanding OWNER TO tasks_owner;

--
-- Name: tags_outstanding__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.tags_outstanding__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.tags_outstanding__id_seq OWNER TO tasks_owner;

--
-- Name: tags_outstanding__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.tags_outstanding__id_seq OWNED BY public.tags_outstanding._id;


--
-- Name: task_attachment_outstanding; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.task_attachment_outstanding (
    _id bigint NOT NULL,
    "columnString" text,
    "createdAt" bigint,
    "entityId" bigint,
    "valueString" text
);


ALTER TABLE public.task_attachment_outstanding OWNER TO tasks_owner;

--
-- Name: task_attachment_outstanding__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.task_attachment_outstanding__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.task_attachment_outstanding__id_seq OWNER TO tasks_owner;

--
-- Name: task_attachment_outstanding__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.task_attachment_outstanding__id_seq OWNED BY public.task_attachment_outstanding._id;


--
-- Name: task_attachments; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.task_attachments (
    _id bigint NOT NULL,
    content_type text,
    created_at bigint,
    deleted_at bigint,
    path text,
    name text,
    "pushedAt" bigint,
    size bigint,
    task_id text,
    url text,
    user_id text,
    "remoteId" text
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
    child_tags text,
    filter text,
    is_collapsed bigint,
    "pushedAt" bigint,
    settings text,
    sort text,
    tag_uuid text,
    task_ids text,
    "remoteId" text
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
-- Name: task_list_metadata_outstanding; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.task_list_metadata_outstanding (
    _id bigint NOT NULL,
    "columnString" text,
    "createdAt" bigint,
    "entityId" bigint,
    "valueString" text
);


ALTER TABLE public.task_list_metadata_outstanding OWNER TO tasks_owner;

--
-- Name: task_list_metadata_outstanding__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.task_list_metadata_outstanding__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.task_list_metadata_outstanding__id_seq OWNER TO tasks_owner;

--
-- Name: task_list_metadata_outstanding__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.task_list_metadata_outstanding__id_seq OWNED BY public.task_list_metadata_outstanding._id;


--
-- Name: tasks; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.tasks (
    _id bigint NOT NULL,
    attachments_pushed_at bigint,
    "calendarUri" text,
    classification text,
    completed bigint,
    created bigint,
    "creatorId" text,
    deleted bigint,
    details text,
    "detailsDate" bigint,
    "dueDate" bigint,
    "elapsedSeconds" bigint,
    "estimatedSeconds" bigint,
    flags bigint,
    "hideUntil" bigint,
    "historyFetch" bigint,
    "historyHasMore" bigint,
    importance bigint,
    is_public bigint,
    is_readonly bigint,
    "lastSync" bigint,
    modified bigint,
    notes text,
    "postponeCount" bigint,
    "pushedAt" bigint,
    recurrence text,
    "notificationFlags" bigint,
    "lastNotified" bigint,
    notifications bigint,
    "snoozeTime" bigint,
    "repeatUntil" bigint,
    "socialReminder" text,
    "timerStart" bigint,
    title text,
    "user" text,
    activities_pushed_at bigint,
    "userId" text,
    "remoteId" text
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
-- Name: tasks_outstanding; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.tasks_outstanding (
    _id bigint NOT NULL,
    "columnString" text,
    "createdAt" bigint,
    "entityId" bigint,
    "valueString" text
);


ALTER TABLE public.tasks_outstanding OWNER TO tasks_owner;

--
-- Name: tasks_outstanding__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.tasks_outstanding__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.tasks_outstanding__id_seq OWNER TO tasks_owner;

--
-- Name: tasks_outstanding__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.tasks_outstanding__id_seq OWNED BY public.tasks_outstanding._id;


--
-- Name: updates; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.updates (
    _id bigint NOT NULL,
    action text,
    "actionCode" text,
    created bigint,
    message text,
    other_user text,
    other_user_id bigint,
    picture text,
    "remoteId" bigint,
    tag text,
    "tagsLocal" text,
    "targetName" text,
    task bigint,
    "taskLocal" bigint,
    "user" text,
    "userId" bigint
);


ALTER TABLE public.updates OWNER TO tasks_owner;

--
-- Name: updates__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.updates__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.updates__id_seq OWNER TO tasks_owner;

--
-- Name: updates__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.updates__id_seq OWNED BY public.updates._id;


--
-- Name: userActivity; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public."userActivity" (
    _id bigint NOT NULL,
    action text,
    created_at bigint,
    deleted_at bigint,
    message text,
    picture text,
    "pushedAt" bigint,
    target_id text,
    target_name text,
    user_uuid text,
    "remoteId" text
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
-- Name: user_activity_outstanding; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.user_activity_outstanding (
    _id bigint NOT NULL,
    "columnString" text,
    "createdAt" bigint,
    "entityId" bigint,
    "valueString" text
);


ALTER TABLE public.user_activity_outstanding OWNER TO tasks_owner;

--
-- Name: user_activity_outstanding__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.user_activity_outstanding__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.user_activity_outstanding__id_seq OWNER TO tasks_owner;

--
-- Name: user_activity_outstanding__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.user_activity_outstanding__id_seq OWNED BY public.user_activity_outstanding._id;


--
-- Name: users; Type: TABLE; Schema: public; Owner: tasks_owner
--

CREATE TABLE public.users (
    _id bigint NOT NULL,
    email text,
    first_name text,
    "lastAutosync" bigint,
    last_name text,
    name text,
    "pendingStatus" text,
    picture text,
    "pushedAt" bigint,
    status text,
    tasks_pushed_at bigint,
    "remoteId" text
);


ALTER TABLE public.users OWNER TO tasks_owner;

--
-- Name: users__id_seq; Type: SEQUENCE; Schema: public; Owner: tasks_owner
--

CREATE SEQUENCE public.users__id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.users__id_seq OWNER TO tasks_owner;

--
-- Name: users__id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: tasks_owner
--

ALTER SEQUENCE public.users__id_seq OWNED BY public.users._id;


--
-- Name: history _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.history ALTER COLUMN _id SET DEFAULT nextval('public.history__id_seq'::regclass);


--
-- Name: metadata _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.metadata ALTER COLUMN _id SET DEFAULT nextval('public.metadata__id_seq'::regclass);


--
-- Name: store _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.store ALTER COLUMN _id SET DEFAULT nextval('public.store__id_seq'::regclass);


--
-- Name: tag_metadata _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tag_metadata ALTER COLUMN _id SET DEFAULT nextval('public.tag_metadata__id_seq'::regclass);


--
-- Name: tagdata _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tagdata ALTER COLUMN _id SET DEFAULT nextval('public.tagdata__id_seq'::regclass);


--
-- Name: tags_outstanding _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tags_outstanding ALTER COLUMN _id SET DEFAULT nextval('public.tags_outstanding__id_seq'::regclass);


--
-- Name: task_attachment_outstanding _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.task_attachment_outstanding ALTER COLUMN _id SET DEFAULT nextval('public.task_attachment_outstanding__id_seq'::regclass);


--
-- Name: task_attachments _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.task_attachments ALTER COLUMN _id SET DEFAULT nextval('public.task_attachments__id_seq'::regclass);


--
-- Name: task_list_metadata _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.task_list_metadata ALTER COLUMN _id SET DEFAULT nextval('public.task_list_metadata__id_seq'::regclass);


--
-- Name: task_list_metadata_outstanding _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.task_list_metadata_outstanding ALTER COLUMN _id SET DEFAULT nextval('public.task_list_metadata_outstanding__id_seq'::regclass);


--
-- Name: tasks _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tasks ALTER COLUMN _id SET DEFAULT nextval('public.tasks__id_seq'::regclass);


--
-- Name: tasks_outstanding _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tasks_outstanding ALTER COLUMN _id SET DEFAULT nextval('public.tasks_outstanding__id_seq'::regclass);


--
-- Name: updates _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.updates ALTER COLUMN _id SET DEFAULT nextval('public.updates__id_seq'::regclass);


--
-- Name: userActivity _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public."userActivity" ALTER COLUMN _id SET DEFAULT nextval('public."userActivity__id_seq"'::regclass);


--
-- Name: user_activity_outstanding _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.user_activity_outstanding ALTER COLUMN _id SET DEFAULT nextval('public.user_activity_outstanding__id_seq'::regclass);


--
-- Name: users _id; Type: DEFAULT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.users ALTER COLUMN _id SET DEFAULT nextval('public.users__id_seq'::regclass);


--
-- Name: history history_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.history
    ADD CONSTRAINT history_pkey PRIMARY KEY (_id);


--
-- Name: metadata metadata_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.metadata
    ADD CONSTRAINT metadata_pkey PRIMARY KEY (_id);


--
-- Name: store store_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.store
    ADD CONSTRAINT store_pkey PRIMARY KEY (_id);


--
-- Name: tag_metadata tag_metadata_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tag_metadata
    ADD CONSTRAINT tag_metadata_pkey PRIMARY KEY (_id);


--
-- Name: tagdata tagdata_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tagdata
    ADD CONSTRAINT tagdata_pkey PRIMARY KEY (_id);


--
-- Name: tags_outstanding tags_outstanding_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tags_outstanding
    ADD CONSTRAINT tags_outstanding_pkey PRIMARY KEY (_id);


--
-- Name: task_attachment_outstanding task_attachment_outstanding_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.task_attachment_outstanding
    ADD CONSTRAINT task_attachment_outstanding_pkey PRIMARY KEY (_id);


--
-- Name: task_attachments task_attachments_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.task_attachments
    ADD CONSTRAINT task_attachments_pkey PRIMARY KEY (_id);


--
-- Name: task_list_metadata_outstanding task_list_metadata_outstanding_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.task_list_metadata_outstanding
    ADD CONSTRAINT task_list_metadata_outstanding_pkey PRIMARY KEY (_id);


--
-- Name: task_list_metadata task_list_metadata_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.task_list_metadata
    ADD CONSTRAINT task_list_metadata_pkey PRIMARY KEY (_id);


--
-- Name: tasks_outstanding tasks_outstanding_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tasks_outstanding
    ADD CONSTRAINT tasks_outstanding_pkey PRIMARY KEY (_id);


--
-- Name: tasks tasks_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.tasks
    ADD CONSTRAINT tasks_pkey PRIMARY KEY (_id);


--
-- Name: updates updates_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.updates
    ADD CONSTRAINT updates_pkey PRIMARY KEY (_id);


--
-- Name: userActivity userActivity_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public."userActivity"
    ADD CONSTRAINT "userActivity_pkey" PRIMARY KEY (_id);


--
-- Name: user_activity_outstanding user_activity_outstanding_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.user_activity_outstanding
    ADD CONSTRAINT user_activity_outstanding_pkey PRIMARY KEY (_id);


--
-- Name: users users_pkey; Type: CONSTRAINT; Schema: public; Owner: tasks_owner
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (_id);


--
-- Name: history_hist_tag_id; Type: INDEX; Schema: public; Owner: tasks_owner
--

CREATE INDEX history_hist_tag_id ON public.history USING btree (tag_id);


--
-- Name: metadata_md_tid; Type: INDEX; Schema: public; Owner: tasks_owner
--

CREATE INDEX metadata_md_tid ON public.metadata USING btree (task);


--
-- Name: metadata_md_tkid; Type: INDEX; Schema: public; Owner: tasks_owner
--

CREATE INDEX metadata_md_tkid ON public.metadata USING btree (task, key);


--
-- Name: store_so_id; Type: INDEX; Schema: public; Owner: tasks_owner
--

CREATE INDEX store_so_id ON public.store USING btree (type, item);


--
-- Name: tasks_t_rid; Type: INDEX; Schema: public; Owner: tasks_owner
--

CREATE UNIQUE INDEX tasks_t_rid ON public.tasks USING btree ("remoteId");


--
-- PostgreSQL database dump complete
--


RESET ALL;
