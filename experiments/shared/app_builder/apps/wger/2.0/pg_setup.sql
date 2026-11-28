-- wger 2.0 on PostgreSQL 16: the tables its own steps make, with no rows (pg_dump --schema-only of the
-- database wger_env.py up makes), owned by the app's database role wger_owner.
-- Made by apps/wger/2.0/pg_env.py dump; rebuild with `pg_env.py up` then `pg_env.py dump`. Step 2 of a port runs
-- it in each new database before pg.emit(create=False): rule_checker.py --setup <this file> --base public.
-- pg_dump's psql-only lines (\restrict, \unrestrict) are left out so a driver can run it; RESET ALL at the end puts
-- back the session settings pg_dump changes (search_path, check_function_bodies, row_security).
DO $owner$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wger_owner') THEN
  CREATE ROLE wger_owner NOLOGIN; END IF; END $owner$;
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
-- Name: auth_group; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.auth_group (
    id integer NOT NULL,
    name character varying(150) NOT NULL
);


ALTER TABLE public.auth_group OWNER TO wger_owner;

--
-- Name: auth_group_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.auth_group_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.auth_group_id_seq OWNER TO wger_owner;

--
-- Name: auth_group_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.auth_group_id_seq OWNED BY public.auth_group.id;


--
-- Name: auth_group_permissions; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.auth_group_permissions (
    id integer NOT NULL,
    group_id integer NOT NULL,
    permission_id integer NOT NULL
);


ALTER TABLE public.auth_group_permissions OWNER TO wger_owner;

--
-- Name: auth_group_permissions_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.auth_group_permissions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.auth_group_permissions_id_seq OWNER TO wger_owner;

--
-- Name: auth_group_permissions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.auth_group_permissions_id_seq OWNED BY public.auth_group_permissions.id;


--
-- Name: auth_permission; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.auth_permission (
    id integer NOT NULL,
    name character varying(255) NOT NULL,
    content_type_id integer NOT NULL,
    codename character varying(100) NOT NULL
);


ALTER TABLE public.auth_permission OWNER TO wger_owner;

--
-- Name: auth_permission_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.auth_permission_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.auth_permission_id_seq OWNER TO wger_owner;

--
-- Name: auth_permission_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.auth_permission_id_seq OWNED BY public.auth_permission.id;


--
-- Name: auth_user; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.auth_user (
    id integer NOT NULL,
    password character varying(128) NOT NULL,
    last_login timestamp with time zone,
    is_superuser boolean NOT NULL,
    username character varying(150) NOT NULL,
    first_name character varying(150) NOT NULL,
    last_name character varying(150) NOT NULL,
    email character varying(254) NOT NULL,
    is_staff boolean NOT NULL,
    is_active boolean NOT NULL,
    date_joined timestamp with time zone NOT NULL
);


ALTER TABLE public.auth_user OWNER TO wger_owner;

--
-- Name: auth_user_groups; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.auth_user_groups (
    id integer NOT NULL,
    user_id integer NOT NULL,
    group_id integer NOT NULL
);


ALTER TABLE public.auth_user_groups OWNER TO wger_owner;

--
-- Name: auth_user_groups_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.auth_user_groups_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.auth_user_groups_id_seq OWNER TO wger_owner;

--
-- Name: auth_user_groups_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.auth_user_groups_id_seq OWNED BY public.auth_user_groups.id;


--
-- Name: auth_user_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.auth_user_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.auth_user_id_seq OWNER TO wger_owner;

--
-- Name: auth_user_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.auth_user_id_seq OWNED BY public.auth_user.id;


--
-- Name: auth_user_user_permissions; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.auth_user_user_permissions (
    id integer NOT NULL,
    user_id integer NOT NULL,
    permission_id integer NOT NULL
);


ALTER TABLE public.auth_user_user_permissions OWNER TO wger_owner;

--
-- Name: auth_user_user_permissions_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.auth_user_user_permissions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.auth_user_user_permissions_id_seq OWNER TO wger_owner;

--
-- Name: auth_user_user_permissions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.auth_user_user_permissions_id_seq OWNED BY public.auth_user_user_permissions.id;


--
-- Name: authtoken_token; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.authtoken_token (
    key character varying(40) NOT NULL,
    created timestamp with time zone NOT NULL,
    user_id integer NOT NULL
);


ALTER TABLE public.authtoken_token OWNER TO wger_owner;

--
-- Name: config_gymconfig; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.config_gymconfig (
    id integer NOT NULL,
    default_gym_id integer
);


ALTER TABLE public.config_gymconfig OWNER TO wger_owner;

--
-- Name: config_gymconfig_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.config_gymconfig_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.config_gymconfig_id_seq OWNER TO wger_owner;

--
-- Name: config_gymconfig_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.config_gymconfig_id_seq OWNED BY public.config_gymconfig.id;


--
-- Name: config_languageconfig; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.config_languageconfig (
    id integer NOT NULL,
    item character varying(2) NOT NULL,
    show boolean NOT NULL,
    language_id integer NOT NULL,
    language_target_id integer NOT NULL
);


ALTER TABLE public.config_languageconfig OWNER TO wger_owner;

--
-- Name: config_languageconfig_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.config_languageconfig_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.config_languageconfig_id_seq OWNER TO wger_owner;

--
-- Name: config_languageconfig_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.config_languageconfig_id_seq OWNED BY public.config_languageconfig.id;


--
-- Name: core_daysofweek; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.core_daysofweek (
    id integer NOT NULL,
    day_of_week character varying(9) NOT NULL
);


ALTER TABLE public.core_daysofweek OWNER TO wger_owner;

--
-- Name: core_daysofweek_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.core_daysofweek_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.core_daysofweek_id_seq OWNER TO wger_owner;

--
-- Name: core_daysofweek_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.core_daysofweek_id_seq OWNED BY public.core_daysofweek.id;


--
-- Name: core_language; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.core_language (
    id integer NOT NULL,
    short_name character varying(2) NOT NULL,
    full_name character varying(30) NOT NULL
);


ALTER TABLE public.core_language OWNER TO wger_owner;

--
-- Name: core_language_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.core_language_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.core_language_id_seq OWNER TO wger_owner;

--
-- Name: core_language_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.core_language_id_seq OWNED BY public.core_language.id;


--
-- Name: core_license; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.core_license (
    id integer NOT NULL,
    full_name character varying(60) NOT NULL,
    short_name character varying(15) NOT NULL,
    url character varying(200)
);


ALTER TABLE public.core_license OWNER TO wger_owner;

--
-- Name: core_license_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.core_license_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.core_license_id_seq OWNER TO wger_owner;

--
-- Name: core_license_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.core_license_id_seq OWNED BY public.core_license.id;


--
-- Name: core_repetitionunit; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.core_repetitionunit (
    id integer NOT NULL,
    name character varying(100) NOT NULL
);


ALTER TABLE public.core_repetitionunit OWNER TO wger_owner;

--
-- Name: core_repetitionunit_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.core_repetitionunit_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.core_repetitionunit_id_seq OWNER TO wger_owner;

--
-- Name: core_repetitionunit_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.core_repetitionunit_id_seq OWNED BY public.core_repetitionunit.id;


--
-- Name: core_usercache; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.core_usercache (
    id integer NOT NULL,
    last_activity date,
    user_id integer NOT NULL
);


ALTER TABLE public.core_usercache OWNER TO wger_owner;

--
-- Name: core_usercache_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.core_usercache_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.core_usercache_id_seq OWNER TO wger_owner;

--
-- Name: core_usercache_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.core_usercache_id_seq OWNED BY public.core_usercache.id;


--
-- Name: core_userprofile; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.core_userprofile (
    id integer NOT NULL,
    is_temporary boolean NOT NULL,
    show_comments boolean NOT NULL,
    show_english_ingredients boolean NOT NULL,
    workout_reminder_active boolean NOT NULL,
    workout_reminder integer NOT NULL,
    workout_duration integer NOT NULL,
    last_workout_notification date,
    timer_active boolean NOT NULL,
    timer_pause integer NOT NULL,
    age integer,
    height integer,
    gender character varying(1),
    sleep_hours integer,
    work_hours integer,
    work_intensity character varying(1),
    sport_hours integer,
    sport_intensity character varying(1),
    freetime_hours integer,
    freetime_intensity character varying(1),
    calories integer,
    weight_unit character varying(2) NOT NULL,
    gym_id integer,
    notification_language_id integer NOT NULL,
    user_id integer NOT NULL,
    ro_access boolean NOT NULL,
    num_days_weight_reminder integer NOT NULL,
    birthdate date,
    added_by_id integer,
    can_add_user boolean NOT NULL
);


ALTER TABLE public.core_userprofile OWNER TO wger_owner;

--
-- Name: core_userprofile_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.core_userprofile_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.core_userprofile_id_seq OWNER TO wger_owner;

--
-- Name: core_userprofile_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.core_userprofile_id_seq OWNED BY public.core_userprofile.id;


--
-- Name: core_weightunit; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.core_weightunit (
    id integer NOT NULL,
    name character varying(100) NOT NULL
);


ALTER TABLE public.core_weightunit OWNER TO wger_owner;

--
-- Name: core_weightunit_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.core_weightunit_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.core_weightunit_id_seq OWNER TO wger_owner;

--
-- Name: core_weightunit_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.core_weightunit_id_seq OWNED BY public.core_weightunit.id;


--
-- Name: django_content_type; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.django_content_type (
    id integer NOT NULL,
    app_label character varying(100) NOT NULL,
    model character varying(100) NOT NULL
);


ALTER TABLE public.django_content_type OWNER TO wger_owner;

--
-- Name: django_content_type_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.django_content_type_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.django_content_type_id_seq OWNER TO wger_owner;

--
-- Name: django_content_type_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.django_content_type_id_seq OWNED BY public.django_content_type.id;


--
-- Name: django_migrations; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.django_migrations (
    id integer NOT NULL,
    app character varying(255) NOT NULL,
    name character varying(255) NOT NULL,
    applied timestamp with time zone NOT NULL
);


ALTER TABLE public.django_migrations OWNER TO wger_owner;

--
-- Name: django_migrations_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.django_migrations_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.django_migrations_id_seq OWNER TO wger_owner;

--
-- Name: django_migrations_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.django_migrations_id_seq OWNED BY public.django_migrations.id;


--
-- Name: django_session; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.django_session (
    session_key character varying(40) NOT NULL,
    session_data text NOT NULL,
    expire_date timestamp with time zone NOT NULL
);


ALTER TABLE public.django_session OWNER TO wger_owner;

--
-- Name: django_site; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.django_site (
    id integer NOT NULL,
    domain character varying(100) NOT NULL,
    name character varying(50) NOT NULL
);


ALTER TABLE public.django_site OWNER TO wger_owner;

--
-- Name: django_site_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.django_site_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.django_site_id_seq OWNER TO wger_owner;

--
-- Name: django_site_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.django_site_id_seq OWNED BY public.django_site.id;


--
-- Name: easy_thumbnails_source; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.easy_thumbnails_source (
    id integer NOT NULL,
    storage_hash character varying(40) NOT NULL,
    name character varying(255) NOT NULL,
    modified timestamp with time zone NOT NULL
);


ALTER TABLE public.easy_thumbnails_source OWNER TO wger_owner;

--
-- Name: easy_thumbnails_source_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.easy_thumbnails_source_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.easy_thumbnails_source_id_seq OWNER TO wger_owner;

--
-- Name: easy_thumbnails_source_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.easy_thumbnails_source_id_seq OWNED BY public.easy_thumbnails_source.id;


--
-- Name: easy_thumbnails_thumbnail; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.easy_thumbnails_thumbnail (
    id integer NOT NULL,
    storage_hash character varying(40) NOT NULL,
    name character varying(255) NOT NULL,
    modified timestamp with time zone NOT NULL,
    source_id integer NOT NULL
);


ALTER TABLE public.easy_thumbnails_thumbnail OWNER TO wger_owner;

--
-- Name: easy_thumbnails_thumbnail_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.easy_thumbnails_thumbnail_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.easy_thumbnails_thumbnail_id_seq OWNER TO wger_owner;

--
-- Name: easy_thumbnails_thumbnail_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.easy_thumbnails_thumbnail_id_seq OWNED BY public.easy_thumbnails_thumbnail.id;


--
-- Name: easy_thumbnails_thumbnaildimensions; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.easy_thumbnails_thumbnaildimensions (
    id integer NOT NULL,
    thumbnail_id integer NOT NULL,
    width integer,
    height integer,
    CONSTRAINT easy_thumbnails_thumbnaildimensions_height_check CHECK ((height >= 0)),
    CONSTRAINT easy_thumbnails_thumbnaildimensions_width_check CHECK ((width >= 0))
);


ALTER TABLE public.easy_thumbnails_thumbnaildimensions OWNER TO wger_owner;

--
-- Name: easy_thumbnails_thumbnaildimensions_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.easy_thumbnails_thumbnaildimensions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.easy_thumbnails_thumbnaildimensions_id_seq OWNER TO wger_owner;

--
-- Name: easy_thumbnails_thumbnaildimensions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.easy_thumbnails_thumbnaildimensions_id_seq OWNED BY public.easy_thumbnails_thumbnaildimensions.id;


--
-- Name: exercises_equipment; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_equipment (
    id integer NOT NULL,
    name character varying(50) NOT NULL
);


ALTER TABLE public.exercises_equipment OWNER TO wger_owner;

--
-- Name: exercises_equipment_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.exercises_equipment_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.exercises_equipment_id_seq OWNER TO wger_owner;

--
-- Name: exercises_equipment_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.exercises_equipment_id_seq OWNED BY public.exercises_equipment.id;


--
-- Name: exercises_exercise; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_exercise (
    id integer NOT NULL,
    license_author character varying(50),
    status character varying(2) NOT NULL,
    description text NOT NULL,
    name character varying(200) NOT NULL,
    creation_date date,
    language_id integer NOT NULL,
    license_id integer NOT NULL,
    uuid uuid NOT NULL,
    name_original character varying(200) NOT NULL,
    exercise_base_id integer
);


ALTER TABLE public.exercises_exercise OWNER TO wger_owner;

--
-- Name: exercises_exercise_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.exercises_exercise_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.exercises_exercise_id_seq OWNER TO wger_owner;

--
-- Name: exercises_exercise_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.exercises_exercise_id_seq OWNED BY public.exercises_exercise.id;


--
-- Name: exercises_exercisebase; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_exercisebase (
    id integer NOT NULL,
    license_author character varying(50),
    status character varying(2) NOT NULL,
    category_id integer NOT NULL,
    license_id integer NOT NULL,
    variations_id integer,
    uuid uuid NOT NULL
);


ALTER TABLE public.exercises_exercisebase OWNER TO wger_owner;

--
-- Name: exercises_exercisebase_equipment; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_exercisebase_equipment (
    id integer NOT NULL,
    exercisebase_id integer NOT NULL,
    equipment_id integer NOT NULL
);


ALTER TABLE public.exercises_exercisebase_equipment OWNER TO wger_owner;

--
-- Name: exercises_exercisebase_equipment_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.exercises_exercisebase_equipment_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.exercises_exercisebase_equipment_id_seq OWNER TO wger_owner;

--
-- Name: exercises_exercisebase_equipment_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.exercises_exercisebase_equipment_id_seq OWNED BY public.exercises_exercisebase_equipment.id;


--
-- Name: exercises_exercisebase_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.exercises_exercisebase_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.exercises_exercisebase_id_seq OWNER TO wger_owner;

--
-- Name: exercises_exercisebase_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.exercises_exercisebase_id_seq OWNED BY public.exercises_exercisebase.id;


--
-- Name: exercises_exercisebase_muscles; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_exercisebase_muscles (
    id integer NOT NULL,
    exercisebase_id integer NOT NULL,
    muscle_id integer NOT NULL
);


ALTER TABLE public.exercises_exercisebase_muscles OWNER TO wger_owner;

--
-- Name: exercises_exercisebase_muscles_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.exercises_exercisebase_muscles_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.exercises_exercisebase_muscles_id_seq OWNER TO wger_owner;

--
-- Name: exercises_exercisebase_muscles_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.exercises_exercisebase_muscles_id_seq OWNED BY public.exercises_exercisebase_muscles.id;


--
-- Name: exercises_exercisebase_muscles_secondary; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_exercisebase_muscles_secondary (
    id integer NOT NULL,
    exercisebase_id integer NOT NULL,
    muscle_id integer NOT NULL
);


ALTER TABLE public.exercises_exercisebase_muscles_secondary OWNER TO wger_owner;

--
-- Name: exercises_exercisebase_muscles_secondary_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.exercises_exercisebase_muscles_secondary_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.exercises_exercisebase_muscles_secondary_id_seq OWNER TO wger_owner;

--
-- Name: exercises_exercisebase_muscles_secondary_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.exercises_exercisebase_muscles_secondary_id_seq OWNED BY public.exercises_exercisebase_muscles_secondary.id;


--
-- Name: exercises_exercisecategory; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_exercisecategory (
    id integer NOT NULL,
    name character varying(100) NOT NULL
);


ALTER TABLE public.exercises_exercisecategory OWNER TO wger_owner;

--
-- Name: exercises_exercisecategory_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.exercises_exercisecategory_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.exercises_exercisecategory_id_seq OWNER TO wger_owner;

--
-- Name: exercises_exercisecategory_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.exercises_exercisecategory_id_seq OWNED BY public.exercises_exercisecategory.id;


--
-- Name: exercises_exercisecomment; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_exercisecomment (
    id integer NOT NULL,
    comment character varying(200) NOT NULL,
    exercise_id integer NOT NULL
);


ALTER TABLE public.exercises_exercisecomment OWNER TO wger_owner;

--
-- Name: exercises_exercisecomment_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.exercises_exercisecomment_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.exercises_exercisecomment_id_seq OWNER TO wger_owner;

--
-- Name: exercises_exercisecomment_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.exercises_exercisecomment_id_seq OWNED BY public.exercises_exercisecomment.id;


--
-- Name: exercises_exerciseimage; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_exerciseimage (
    id integer NOT NULL,
    license_author character varying(50),
    status character varying(2) NOT NULL,
    image character varying(100) NOT NULL,
    is_main boolean NOT NULL,
    exercise_id integer NOT NULL,
    license_id integer NOT NULL,
    uuid uuid NOT NULL
);


ALTER TABLE public.exercises_exerciseimage OWNER TO wger_owner;

--
-- Name: exercises_exerciseimage_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.exercises_exerciseimage_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.exercises_exerciseimage_id_seq OWNER TO wger_owner;

--
-- Name: exercises_exerciseimage_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.exercises_exerciseimage_id_seq OWNED BY public.exercises_exerciseimage.id;


--
-- Name: exercises_muscle; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_muscle (
    id integer NOT NULL,
    name character varying(50) NOT NULL,
    is_front boolean NOT NULL
);


ALTER TABLE public.exercises_muscle OWNER TO wger_owner;

--
-- Name: exercises_muscle_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.exercises_muscle_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.exercises_muscle_id_seq OWNER TO wger_owner;

--
-- Name: exercises_muscle_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.exercises_muscle_id_seq OWNED BY public.exercises_muscle.id;


--
-- Name: exercises_variation; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_variation (
    id integer NOT NULL
);


ALTER TABLE public.exercises_variation OWNER TO wger_owner;

--
-- Name: exercises_variation_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.exercises_variation_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.exercises_variation_id_seq OWNER TO wger_owner;

--
-- Name: exercises_variation_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.exercises_variation_id_seq OWNED BY public.exercises_variation.id;


--
-- Name: gym_adminusernote; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.gym_adminusernote (
    id integer NOT NULL,
    timestamp_created timestamp with time zone NOT NULL,
    timestamp_edited timestamp with time zone NOT NULL,
    note text NOT NULL,
    member_id integer NOT NULL,
    user_id integer NOT NULL
);


ALTER TABLE public.gym_adminusernote OWNER TO wger_owner;

--
-- Name: gym_adminusernote_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.gym_adminusernote_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.gym_adminusernote_id_seq OWNER TO wger_owner;

--
-- Name: gym_adminusernote_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.gym_adminusernote_id_seq OWNED BY public.gym_adminusernote.id;


--
-- Name: gym_contract; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.gym_contract (
    id integer NOT NULL,
    timestamp_created timestamp with time zone NOT NULL,
    timestamp_edited timestamp with time zone NOT NULL,
    amount numeric(12,2) NOT NULL,
    payment character varying(2) NOT NULL,
    is_active boolean NOT NULL,
    date_start date,
    date_end date,
    email character varying(254),
    zip_code character varying(10),
    city character varying(30),
    street character varying(30),
    phone character varying(20),
    profession character varying(50),
    note text,
    contract_type_id integer,
    member_id integer NOT NULL,
    user_id integer NOT NULL
);


ALTER TABLE public.gym_contract OWNER TO wger_owner;

--
-- Name: gym_contract_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.gym_contract_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.gym_contract_id_seq OWNER TO wger_owner;

--
-- Name: gym_contract_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.gym_contract_id_seq OWNED BY public.gym_contract.id;


--
-- Name: gym_contract_options; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.gym_contract_options (
    id integer NOT NULL,
    contract_id integer NOT NULL,
    contractoption_id integer NOT NULL
);


ALTER TABLE public.gym_contract_options OWNER TO wger_owner;

--
-- Name: gym_contract_options_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.gym_contract_options_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.gym_contract_options_id_seq OWNER TO wger_owner;

--
-- Name: gym_contract_options_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.gym_contract_options_id_seq OWNED BY public.gym_contract_options.id;


--
-- Name: gym_contractoption; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.gym_contractoption (
    id integer NOT NULL,
    name character varying(25) NOT NULL,
    description text,
    gym_id integer NOT NULL
);


ALTER TABLE public.gym_contractoption OWNER TO wger_owner;

--
-- Name: gym_contractoption_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.gym_contractoption_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.gym_contractoption_id_seq OWNER TO wger_owner;

--
-- Name: gym_contractoption_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.gym_contractoption_id_seq OWNED BY public.gym_contractoption.id;


--
-- Name: gym_contracttype; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.gym_contracttype (
    id integer NOT NULL,
    name character varying(25) NOT NULL,
    description text,
    gym_id integer NOT NULL
);


ALTER TABLE public.gym_contracttype OWNER TO wger_owner;

--
-- Name: gym_contracttype_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.gym_contracttype_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.gym_contracttype_id_seq OWNER TO wger_owner;

--
-- Name: gym_contracttype_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.gym_contracttype_id_seq OWNED BY public.gym_contracttype.id;


--
-- Name: gym_gym; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.gym_gym (
    id integer NOT NULL,
    name character varying(60) NOT NULL,
    phone character varying(20),
    email character varying(254),
    owner character varying(100),
    zip_code character varying(10),
    city character varying(30),
    street character varying(30)
);


ALTER TABLE public.gym_gym OWNER TO wger_owner;

--
-- Name: gym_gym_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.gym_gym_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.gym_gym_id_seq OWNER TO wger_owner;

--
-- Name: gym_gym_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.gym_gym_id_seq OWNED BY public.gym_gym.id;


--
-- Name: gym_gymadminconfig; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.gym_gymadminconfig (
    id integer NOT NULL,
    overview_inactive boolean NOT NULL,
    gym_id integer NOT NULL,
    user_id integer NOT NULL
);


ALTER TABLE public.gym_gymadminconfig OWNER TO wger_owner;

--
-- Name: gym_gymadminconfig_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.gym_gymadminconfig_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.gym_gymadminconfig_id_seq OWNER TO wger_owner;

--
-- Name: gym_gymadminconfig_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.gym_gymadminconfig_id_seq OWNED BY public.gym_gymadminconfig.id;


--
-- Name: gym_gymconfig; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.gym_gymconfig (
    id integer NOT NULL,
    weeks_inactive integer NOT NULL,
    gym_id integer NOT NULL,
    show_name boolean NOT NULL,
    CONSTRAINT gym_gymconfig_weeks_inactive_check CHECK ((weeks_inactive >= 0))
);


ALTER TABLE public.gym_gymconfig OWNER TO wger_owner;

--
-- Name: gym_gymconfig_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.gym_gymconfig_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.gym_gymconfig_id_seq OWNER TO wger_owner;

--
-- Name: gym_gymconfig_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.gym_gymconfig_id_seq OWNED BY public.gym_gymconfig.id;


--
-- Name: gym_gymuserconfig; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.gym_gymuserconfig (
    id integer NOT NULL,
    include_inactive boolean NOT NULL,
    gym_id integer NOT NULL,
    user_id integer NOT NULL
);


ALTER TABLE public.gym_gymuserconfig OWNER TO wger_owner;

--
-- Name: gym_gymuserconfig_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.gym_gymuserconfig_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.gym_gymuserconfig_id_seq OWNER TO wger_owner;

--
-- Name: gym_gymuserconfig_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.gym_gymuserconfig_id_seq OWNED BY public.gym_gymuserconfig.id;


--
-- Name: gym_userdocument; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.gym_userdocument (
    id integer NOT NULL,
    timestamp_created timestamp with time zone NOT NULL,
    timestamp_edited timestamp with time zone NOT NULL,
    document character varying(100) NOT NULL,
    original_name character varying(128) NOT NULL,
    name character varying(60) NOT NULL,
    note text,
    member_id integer NOT NULL,
    user_id integer NOT NULL
);


ALTER TABLE public.gym_userdocument OWNER TO wger_owner;

--
-- Name: gym_userdocument_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.gym_userdocument_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.gym_userdocument_id_seq OWNER TO wger_owner;

--
-- Name: gym_userdocument_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.gym_userdocument_id_seq OWNED BY public.gym_userdocument.id;


--
-- Name: mailer_cronentry; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.mailer_cronentry (
    id integer NOT NULL,
    email character varying(254) NOT NULL,
    log_id integer NOT NULL
);


ALTER TABLE public.mailer_cronentry OWNER TO wger_owner;

--
-- Name: mailer_cronentry_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.mailer_cronentry_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.mailer_cronentry_id_seq OWNER TO wger_owner;

--
-- Name: mailer_cronentry_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.mailer_cronentry_id_seq OWNED BY public.mailer_cronentry.id;


--
-- Name: mailer_log; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.mailer_log (
    id integer NOT NULL,
    date date NOT NULL,
    subject character varying(100) NOT NULL,
    body text NOT NULL,
    gym_id integer NOT NULL,
    user_id integer NOT NULL
);


ALTER TABLE public.mailer_log OWNER TO wger_owner;

--
-- Name: mailer_log_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.mailer_log_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.mailer_log_id_seq OWNER TO wger_owner;

--
-- Name: mailer_log_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.mailer_log_id_seq OWNED BY public.mailer_log.id;


--
-- Name: manager_day; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_day (
    id integer NOT NULL,
    description character varying(100) NOT NULL,
    training_id integer NOT NULL
);


ALTER TABLE public.manager_day OWNER TO wger_owner;

--
-- Name: manager_day_day; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_day_day (
    id integer NOT NULL,
    day_id integer NOT NULL,
    daysofweek_id integer NOT NULL
);


ALTER TABLE public.manager_day_day OWNER TO wger_owner;

--
-- Name: manager_day_day_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.manager_day_day_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.manager_day_day_id_seq OWNER TO wger_owner;

--
-- Name: manager_day_day_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.manager_day_day_id_seq OWNED BY public.manager_day_day.id;


--
-- Name: manager_day_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.manager_day_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.manager_day_id_seq OWNER TO wger_owner;

--
-- Name: manager_day_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.manager_day_id_seq OWNED BY public.manager_day.id;


--
-- Name: manager_schedule; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_schedule (
    id integer NOT NULL,
    name character varying(100) NOT NULL,
    start_date date NOT NULL,
    is_active boolean NOT NULL,
    is_loop boolean NOT NULL,
    user_id integer NOT NULL
);


ALTER TABLE public.manager_schedule OWNER TO wger_owner;

--
-- Name: manager_schedule_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.manager_schedule_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.manager_schedule_id_seq OWNER TO wger_owner;

--
-- Name: manager_schedule_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.manager_schedule_id_seq OWNED BY public.manager_schedule.id;


--
-- Name: manager_schedulestep; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_schedulestep (
    id integer NOT NULL,
    duration integer NOT NULL,
    "order" integer NOT NULL,
    schedule_id integer NOT NULL,
    workout_id integer NOT NULL
);


ALTER TABLE public.manager_schedulestep OWNER TO wger_owner;

--
-- Name: manager_schedulestep_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.manager_schedulestep_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.manager_schedulestep_id_seq OWNER TO wger_owner;

--
-- Name: manager_schedulestep_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.manager_schedulestep_id_seq OWNED BY public.manager_schedulestep.id;


--
-- Name: manager_set; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_set (
    id integer NOT NULL,
    "order" integer,
    sets integer NOT NULL,
    exerciseday_id integer NOT NULL
);


ALTER TABLE public.manager_set OWNER TO wger_owner;

--
-- Name: manager_set_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.manager_set_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.manager_set_id_seq OWNER TO wger_owner;

--
-- Name: manager_set_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.manager_set_id_seq OWNED BY public.manager_set.id;


--
-- Name: manager_setting; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_setting (
    id integer NOT NULL,
    reps integer NOT NULL,
    "order" integer NOT NULL,
    comment character varying(100) NOT NULL,
    exercise_id integer NOT NULL,
    set_id integer NOT NULL,
    weight numeric(6,2),
    repetition_unit_id integer NOT NULL,
    weight_unit_id integer NOT NULL,
    rir character varying(3)
);


ALTER TABLE public.manager_setting OWNER TO wger_owner;

--
-- Name: manager_setting_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.manager_setting_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.manager_setting_id_seq OWNER TO wger_owner;

--
-- Name: manager_setting_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.manager_setting_id_seq OWNED BY public.manager_setting.id;


--
-- Name: manager_workout; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_workout (
    id integer NOT NULL,
    creation_date date NOT NULL,
    comment character varying(100) NOT NULL,
    user_id integer NOT NULL
);


ALTER TABLE public.manager_workout OWNER TO wger_owner;

--
-- Name: manager_workout_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.manager_workout_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.manager_workout_id_seq OWNER TO wger_owner;

--
-- Name: manager_workout_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.manager_workout_id_seq OWNED BY public.manager_workout.id;


--
-- Name: manager_workoutlog; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_workoutlog (
    id integer NOT NULL,
    reps integer NOT NULL,
    weight numeric(5,2) NOT NULL,
    date date NOT NULL,
    exercise_id integer NOT NULL,
    user_id integer NOT NULL,
    workout_id integer NOT NULL,
    repetition_unit_id integer NOT NULL,
    weight_unit_id integer NOT NULL,
    rir character varying(3)
);


ALTER TABLE public.manager_workoutlog OWNER TO wger_owner;

--
-- Name: manager_workoutlog_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.manager_workoutlog_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.manager_workoutlog_id_seq OWNER TO wger_owner;

--
-- Name: manager_workoutlog_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.manager_workoutlog_id_seq OWNED BY public.manager_workoutlog.id;


--
-- Name: manager_workoutsession; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_workoutsession (
    id integer NOT NULL,
    date date NOT NULL,
    notes text,
    impression character varying(2) NOT NULL,
    time_start time without time zone,
    time_end time without time zone,
    user_id integer NOT NULL,
    workout_id integer NOT NULL
);


ALTER TABLE public.manager_workoutsession OWNER TO wger_owner;

--
-- Name: manager_workoutsession_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.manager_workoutsession_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.manager_workoutsession_id_seq OWNER TO wger_owner;

--
-- Name: manager_workoutsession_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.manager_workoutsession_id_seq OWNED BY public.manager_workoutsession.id;


--
-- Name: nutrition_ingredient; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.nutrition_ingredient (
    id integer NOT NULL,
    license_author character varying(50),
    status character varying(2) NOT NULL,
    creation_date date NOT NULL,
    update_date date NOT NULL,
    name character varying(200) NOT NULL,
    energy integer NOT NULL,
    protein numeric(6,3) NOT NULL,
    carbohydrates numeric(6,3) NOT NULL,
    carbohydrates_sugar numeric(6,3),
    fat numeric(6,3) NOT NULL,
    fat_saturated numeric(6,3),
    fibres numeric(6,3),
    sodium numeric(6,3),
    language_id integer NOT NULL,
    license_id integer NOT NULL,
    brand character varying(200),
    code character varying(200),
    common_name character varying(200),
    last_imported timestamp with time zone,
    source_name character varying(200),
    source_url character varying(200),
    category_id integer
);


ALTER TABLE public.nutrition_ingredient OWNER TO wger_owner;

--
-- Name: nutrition_ingredient_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.nutrition_ingredient_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.nutrition_ingredient_id_seq OWNER TO wger_owner;

--
-- Name: nutrition_ingredient_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.nutrition_ingredient_id_seq OWNED BY public.nutrition_ingredient.id;


--
-- Name: nutrition_ingredientcategory; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.nutrition_ingredientcategory (
    id integer NOT NULL,
    name character varying(100) NOT NULL
);


ALTER TABLE public.nutrition_ingredientcategory OWNER TO wger_owner;

--
-- Name: nutrition_ingredientcategory_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.nutrition_ingredientcategory_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.nutrition_ingredientcategory_id_seq OWNER TO wger_owner;

--
-- Name: nutrition_ingredientcategory_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.nutrition_ingredientcategory_id_seq OWNED BY public.nutrition_ingredientcategory.id;


--
-- Name: nutrition_ingredientweightunit; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.nutrition_ingredientweightunit (
    id integer NOT NULL,
    gram integer NOT NULL,
    amount numeric(5,2) NOT NULL,
    ingredient_id integer NOT NULL,
    unit_id integer NOT NULL
);


ALTER TABLE public.nutrition_ingredientweightunit OWNER TO wger_owner;

--
-- Name: nutrition_ingredientweightunit_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.nutrition_ingredientweightunit_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.nutrition_ingredientweightunit_id_seq OWNER TO wger_owner;

--
-- Name: nutrition_ingredientweightunit_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.nutrition_ingredientweightunit_id_seq OWNED BY public.nutrition_ingredientweightunit.id;


--
-- Name: nutrition_logitem; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.nutrition_logitem (
    id integer NOT NULL,
    datetime timestamp with time zone NOT NULL,
    comment text,
    amount numeric(6,2) NOT NULL,
    ingredient_id integer NOT NULL,
    plan_id integer NOT NULL,
    weight_unit_id integer
);


ALTER TABLE public.nutrition_logitem OWNER TO wger_owner;

--
-- Name: nutrition_logitem_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.nutrition_logitem_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.nutrition_logitem_id_seq OWNER TO wger_owner;

--
-- Name: nutrition_logitem_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.nutrition_logitem_id_seq OWNED BY public.nutrition_logitem.id;


--
-- Name: nutrition_meal; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.nutrition_meal (
    id integer NOT NULL,
    "order" integer NOT NULL,
    "time" time without time zone,
    plan_id integer NOT NULL
);


ALTER TABLE public.nutrition_meal OWNER TO wger_owner;

--
-- Name: nutrition_meal_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.nutrition_meal_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.nutrition_meal_id_seq OWNER TO wger_owner;

--
-- Name: nutrition_meal_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.nutrition_meal_id_seq OWNED BY public.nutrition_meal.id;


--
-- Name: nutrition_mealitem; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.nutrition_mealitem (
    id integer NOT NULL,
    "order" integer NOT NULL,
    amount numeric(6,2) NOT NULL,
    ingredient_id integer NOT NULL,
    meal_id integer NOT NULL,
    weight_unit_id integer
);


ALTER TABLE public.nutrition_mealitem OWNER TO wger_owner;

--
-- Name: nutrition_mealitem_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.nutrition_mealitem_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.nutrition_mealitem_id_seq OWNER TO wger_owner;

--
-- Name: nutrition_mealitem_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.nutrition_mealitem_id_seq OWNED BY public.nutrition_mealitem.id;


--
-- Name: nutrition_nutritionplan; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.nutrition_nutritionplan (
    id integer NOT NULL,
    creation_date date NOT NULL,
    description character varying(80) NOT NULL,
    has_goal_calories boolean NOT NULL,
    language_id integer NOT NULL,
    user_id integer NOT NULL
);


ALTER TABLE public.nutrition_nutritionplan OWNER TO wger_owner;

--
-- Name: nutrition_nutritionplan_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.nutrition_nutritionplan_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.nutrition_nutritionplan_id_seq OWNER TO wger_owner;

--
-- Name: nutrition_nutritionplan_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.nutrition_nutritionplan_id_seq OWNED BY public.nutrition_nutritionplan.id;


--
-- Name: nutrition_weightunit; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.nutrition_weightunit (
    id integer NOT NULL,
    name character varying(200) NOT NULL,
    language_id integer NOT NULL
);


ALTER TABLE public.nutrition_weightunit OWNER TO wger_owner;

--
-- Name: nutrition_weightunit_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.nutrition_weightunit_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.nutrition_weightunit_id_seq OWNER TO wger_owner;

--
-- Name: nutrition_weightunit_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.nutrition_weightunit_id_seq OWNED BY public.nutrition_weightunit.id;


--
-- Name: weight_weightentry; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.weight_weightentry (
    id integer NOT NULL,
    date date NOT NULL,
    weight numeric(5,2) NOT NULL,
    user_id integer NOT NULL
);


ALTER TABLE public.weight_weightentry OWNER TO wger_owner;

--
-- Name: weight_weightentry_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.weight_weightentry_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.weight_weightentry_id_seq OWNER TO wger_owner;

--
-- Name: weight_weightentry_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.weight_weightentry_id_seq OWNED BY public.weight_weightentry.id;


--
-- Name: auth_group id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_group ALTER COLUMN id SET DEFAULT nextval('public.auth_group_id_seq'::regclass);


--
-- Name: auth_group_permissions id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_group_permissions ALTER COLUMN id SET DEFAULT nextval('public.auth_group_permissions_id_seq'::regclass);


--
-- Name: auth_permission id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_permission ALTER COLUMN id SET DEFAULT nextval('public.auth_permission_id_seq'::regclass);


--
-- Name: auth_user id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user ALTER COLUMN id SET DEFAULT nextval('public.auth_user_id_seq'::regclass);


--
-- Name: auth_user_groups id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_groups ALTER COLUMN id SET DEFAULT nextval('public.auth_user_groups_id_seq'::regclass);


--
-- Name: auth_user_user_permissions id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_user_permissions ALTER COLUMN id SET DEFAULT nextval('public.auth_user_user_permissions_id_seq'::regclass);


--
-- Name: config_gymconfig id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.config_gymconfig ALTER COLUMN id SET DEFAULT nextval('public.config_gymconfig_id_seq'::regclass);


--
-- Name: config_languageconfig id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.config_languageconfig ALTER COLUMN id SET DEFAULT nextval('public.config_languageconfig_id_seq'::regclass);


--
-- Name: core_daysofweek id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_daysofweek ALTER COLUMN id SET DEFAULT nextval('public.core_daysofweek_id_seq'::regclass);


--
-- Name: core_language id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_language ALTER COLUMN id SET DEFAULT nextval('public.core_language_id_seq'::regclass);


--
-- Name: core_license id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_license ALTER COLUMN id SET DEFAULT nextval('public.core_license_id_seq'::regclass);


--
-- Name: core_repetitionunit id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_repetitionunit ALTER COLUMN id SET DEFAULT nextval('public.core_repetitionunit_id_seq'::regclass);


--
-- Name: core_usercache id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_usercache ALTER COLUMN id SET DEFAULT nextval('public.core_usercache_id_seq'::regclass);


--
-- Name: core_userprofile id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_userprofile ALTER COLUMN id SET DEFAULT nextval('public.core_userprofile_id_seq'::regclass);


--
-- Name: core_weightunit id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_weightunit ALTER COLUMN id SET DEFAULT nextval('public.core_weightunit_id_seq'::regclass);


--
-- Name: django_content_type id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_content_type ALTER COLUMN id SET DEFAULT nextval('public.django_content_type_id_seq'::regclass);


--
-- Name: django_migrations id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_migrations ALTER COLUMN id SET DEFAULT nextval('public.django_migrations_id_seq'::regclass);


--
-- Name: django_site id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_site ALTER COLUMN id SET DEFAULT nextval('public.django_site_id_seq'::regclass);


--
-- Name: easy_thumbnails_source id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.easy_thumbnails_source ALTER COLUMN id SET DEFAULT nextval('public.easy_thumbnails_source_id_seq'::regclass);


--
-- Name: easy_thumbnails_thumbnail id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.easy_thumbnails_thumbnail ALTER COLUMN id SET DEFAULT nextval('public.easy_thumbnails_thumbnail_id_seq'::regclass);


--
-- Name: easy_thumbnails_thumbnaildimensions id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.easy_thumbnails_thumbnaildimensions ALTER COLUMN id SET DEFAULT nextval('public.easy_thumbnails_thumbnaildimensions_id_seq'::regclass);


--
-- Name: exercises_equipment id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_equipment ALTER COLUMN id SET DEFAULT nextval('public.exercises_equipment_id_seq'::regclass);


--
-- Name: exercises_exercise id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercise ALTER COLUMN id SET DEFAULT nextval('public.exercises_exercise_id_seq'::regclass);


--
-- Name: exercises_exercisebase id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase ALTER COLUMN id SET DEFAULT nextval('public.exercises_exercisebase_id_seq'::regclass);


--
-- Name: exercises_exercisebase_equipment id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_equipment ALTER COLUMN id SET DEFAULT nextval('public.exercises_exercisebase_equipment_id_seq'::regclass);


--
-- Name: exercises_exercisebase_muscles id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_muscles ALTER COLUMN id SET DEFAULT nextval('public.exercises_exercisebase_muscles_id_seq'::regclass);


--
-- Name: exercises_exercisebase_muscles_secondary id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_muscles_secondary ALTER COLUMN id SET DEFAULT nextval('public.exercises_exercisebase_muscles_secondary_id_seq'::regclass);


--
-- Name: exercises_exercisecategory id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisecategory ALTER COLUMN id SET DEFAULT nextval('public.exercises_exercisecategory_id_seq'::regclass);


--
-- Name: exercises_exercisecomment id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisecomment ALTER COLUMN id SET DEFAULT nextval('public.exercises_exercisecomment_id_seq'::regclass);


--
-- Name: exercises_exerciseimage id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exerciseimage ALTER COLUMN id SET DEFAULT nextval('public.exercises_exerciseimage_id_seq'::regclass);


--
-- Name: exercises_muscle id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_muscle ALTER COLUMN id SET DEFAULT nextval('public.exercises_muscle_id_seq'::regclass);


--
-- Name: exercises_variation id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_variation ALTER COLUMN id SET DEFAULT nextval('public.exercises_variation_id_seq'::regclass);


--
-- Name: gym_adminusernote id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_adminusernote ALTER COLUMN id SET DEFAULT nextval('public.gym_adminusernote_id_seq'::regclass);


--
-- Name: gym_contract id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contract ALTER COLUMN id SET DEFAULT nextval('public.gym_contract_id_seq'::regclass);


--
-- Name: gym_contract_options id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contract_options ALTER COLUMN id SET DEFAULT nextval('public.gym_contract_options_id_seq'::regclass);


--
-- Name: gym_contractoption id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contractoption ALTER COLUMN id SET DEFAULT nextval('public.gym_contractoption_id_seq'::regclass);


--
-- Name: gym_contracttype id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contracttype ALTER COLUMN id SET DEFAULT nextval('public.gym_contracttype_id_seq'::regclass);


--
-- Name: gym_gym id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gym ALTER COLUMN id SET DEFAULT nextval('public.gym_gym_id_seq'::regclass);


--
-- Name: gym_gymadminconfig id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymadminconfig ALTER COLUMN id SET DEFAULT nextval('public.gym_gymadminconfig_id_seq'::regclass);


--
-- Name: gym_gymconfig id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymconfig ALTER COLUMN id SET DEFAULT nextval('public.gym_gymconfig_id_seq'::regclass);


--
-- Name: gym_gymuserconfig id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymuserconfig ALTER COLUMN id SET DEFAULT nextval('public.gym_gymuserconfig_id_seq'::regclass);


--
-- Name: gym_userdocument id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_userdocument ALTER COLUMN id SET DEFAULT nextval('public.gym_userdocument_id_seq'::regclass);


--
-- Name: mailer_cronentry id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.mailer_cronentry ALTER COLUMN id SET DEFAULT nextval('public.mailer_cronentry_id_seq'::regclass);


--
-- Name: mailer_log id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.mailer_log ALTER COLUMN id SET DEFAULT nextval('public.mailer_log_id_seq'::regclass);


--
-- Name: manager_day id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_day ALTER COLUMN id SET DEFAULT nextval('public.manager_day_id_seq'::regclass);


--
-- Name: manager_day_day id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_day_day ALTER COLUMN id SET DEFAULT nextval('public.manager_day_day_id_seq'::regclass);


--
-- Name: manager_schedule id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_schedule ALTER COLUMN id SET DEFAULT nextval('public.manager_schedule_id_seq'::regclass);


--
-- Name: manager_schedulestep id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_schedulestep ALTER COLUMN id SET DEFAULT nextval('public.manager_schedulestep_id_seq'::regclass);


--
-- Name: manager_set id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_set ALTER COLUMN id SET DEFAULT nextval('public.manager_set_id_seq'::regclass);


--
-- Name: manager_setting id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_setting ALTER COLUMN id SET DEFAULT nextval('public.manager_setting_id_seq'::regclass);


--
-- Name: manager_workout id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workout ALTER COLUMN id SET DEFAULT nextval('public.manager_workout_id_seq'::regclass);


--
-- Name: manager_workoutlog id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workoutlog ALTER COLUMN id SET DEFAULT nextval('public.manager_workoutlog_id_seq'::regclass);


--
-- Name: manager_workoutsession id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workoutsession ALTER COLUMN id SET DEFAULT nextval('public.manager_workoutsession_id_seq'::regclass);


--
-- Name: nutrition_ingredient id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_ingredient ALTER COLUMN id SET DEFAULT nextval('public.nutrition_ingredient_id_seq'::regclass);


--
-- Name: nutrition_ingredientcategory id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_ingredientcategory ALTER COLUMN id SET DEFAULT nextval('public.nutrition_ingredientcategory_id_seq'::regclass);


--
-- Name: nutrition_ingredientweightunit id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_ingredientweightunit ALTER COLUMN id SET DEFAULT nextval('public.nutrition_ingredientweightunit_id_seq'::regclass);


--
-- Name: nutrition_logitem id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_logitem ALTER COLUMN id SET DEFAULT nextval('public.nutrition_logitem_id_seq'::regclass);


--
-- Name: nutrition_meal id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_meal ALTER COLUMN id SET DEFAULT nextval('public.nutrition_meal_id_seq'::regclass);


--
-- Name: nutrition_mealitem id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_mealitem ALTER COLUMN id SET DEFAULT nextval('public.nutrition_mealitem_id_seq'::regclass);


--
-- Name: nutrition_nutritionplan id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_nutritionplan ALTER COLUMN id SET DEFAULT nextval('public.nutrition_nutritionplan_id_seq'::regclass);


--
-- Name: nutrition_weightunit id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_weightunit ALTER COLUMN id SET DEFAULT nextval('public.nutrition_weightunit_id_seq'::regclass);


--
-- Name: weight_weightentry id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.weight_weightentry ALTER COLUMN id SET DEFAULT nextval('public.weight_weightentry_id_seq'::regclass);


--
-- Name: auth_group auth_group_name_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_group
    ADD CONSTRAINT auth_group_name_key UNIQUE (name);


--
-- Name: auth_group_permissions auth_group_permissions_group_id_permission_id_0cd325b0_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT auth_group_permissions_group_id_permission_id_0cd325b0_uniq UNIQUE (group_id, permission_id);


--
-- Name: auth_group_permissions auth_group_permissions_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT auth_group_permissions_pkey PRIMARY KEY (id);


--
-- Name: auth_group auth_group_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_group
    ADD CONSTRAINT auth_group_pkey PRIMARY KEY (id);


--
-- Name: auth_permission auth_permission_content_type_id_codename_01ab375a_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_permission
    ADD CONSTRAINT auth_permission_content_type_id_codename_01ab375a_uniq UNIQUE (content_type_id, codename);


--
-- Name: auth_permission auth_permission_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_permission
    ADD CONSTRAINT auth_permission_pkey PRIMARY KEY (id);


--
-- Name: auth_user_groups auth_user_groups_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_groups
    ADD CONSTRAINT auth_user_groups_pkey PRIMARY KEY (id);


--
-- Name: auth_user_groups auth_user_groups_user_id_group_id_94350c0c_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_groups
    ADD CONSTRAINT auth_user_groups_user_id_group_id_94350c0c_uniq UNIQUE (user_id, group_id);


--
-- Name: auth_user auth_user_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user
    ADD CONSTRAINT auth_user_pkey PRIMARY KEY (id);


--
-- Name: auth_user_user_permissions auth_user_user_permissions_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_user_permissions
    ADD CONSTRAINT auth_user_user_permissions_pkey PRIMARY KEY (id);


--
-- Name: auth_user_user_permissions auth_user_user_permissions_user_id_permission_id_14a6b632_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_user_permissions
    ADD CONSTRAINT auth_user_user_permissions_user_id_permission_id_14a6b632_uniq UNIQUE (user_id, permission_id);


--
-- Name: auth_user auth_user_username_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user
    ADD CONSTRAINT auth_user_username_key UNIQUE (username);


--
-- Name: authtoken_token authtoken_token_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.authtoken_token
    ADD CONSTRAINT authtoken_token_pkey PRIMARY KEY (key);


--
-- Name: authtoken_token authtoken_token_user_id_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.authtoken_token
    ADD CONSTRAINT authtoken_token_user_id_key UNIQUE (user_id);


--
-- Name: config_gymconfig config_gymconfig_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.config_gymconfig
    ADD CONSTRAINT config_gymconfig_pkey PRIMARY KEY (id);


--
-- Name: config_languageconfig config_languageconfig_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.config_languageconfig
    ADD CONSTRAINT config_languageconfig_pkey PRIMARY KEY (id);


--
-- Name: core_daysofweek core_daysofweek_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_daysofweek
    ADD CONSTRAINT core_daysofweek_pkey PRIMARY KEY (id);


--
-- Name: core_language core_language_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_language
    ADD CONSTRAINT core_language_pkey PRIMARY KEY (id);


--
-- Name: core_license core_license_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_license
    ADD CONSTRAINT core_license_pkey PRIMARY KEY (id);


--
-- Name: core_repetitionunit core_repetitionunit_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_repetitionunit
    ADD CONSTRAINT core_repetitionunit_pkey PRIMARY KEY (id);


--
-- Name: core_usercache core_usercache_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_usercache
    ADD CONSTRAINT core_usercache_pkey PRIMARY KEY (id);


--
-- Name: core_usercache core_usercache_user_id_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_usercache
    ADD CONSTRAINT core_usercache_user_id_key UNIQUE (user_id);


--
-- Name: core_userprofile core_userprofile_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_userprofile
    ADD CONSTRAINT core_userprofile_pkey PRIMARY KEY (id);


--
-- Name: core_userprofile core_userprofile_user_id_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_userprofile
    ADD CONSTRAINT core_userprofile_user_id_key UNIQUE (user_id);


--
-- Name: core_weightunit core_weightunit_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_weightunit
    ADD CONSTRAINT core_weightunit_pkey PRIMARY KEY (id);


--
-- Name: django_content_type django_content_type_app_label_model_76bd3d3b_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_content_type
    ADD CONSTRAINT django_content_type_app_label_model_76bd3d3b_uniq UNIQUE (app_label, model);


--
-- Name: django_content_type django_content_type_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_content_type
    ADD CONSTRAINT django_content_type_pkey PRIMARY KEY (id);


--
-- Name: django_migrations django_migrations_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_migrations
    ADD CONSTRAINT django_migrations_pkey PRIMARY KEY (id);


--
-- Name: django_session django_session_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_session
    ADD CONSTRAINT django_session_pkey PRIMARY KEY (session_key);


--
-- Name: django_site django_site_domain_a2e37b91_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_site
    ADD CONSTRAINT django_site_domain_a2e37b91_uniq UNIQUE (domain);


--
-- Name: django_site django_site_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_site
    ADD CONSTRAINT django_site_pkey PRIMARY KEY (id);


--
-- Name: easy_thumbnails_source easy_thumbnails_source_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.easy_thumbnails_source
    ADD CONSTRAINT easy_thumbnails_source_pkey PRIMARY KEY (id);


--
-- Name: easy_thumbnails_source easy_thumbnails_source_storage_hash_name_481ce32d_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.easy_thumbnails_source
    ADD CONSTRAINT easy_thumbnails_source_storage_hash_name_481ce32d_uniq UNIQUE (storage_hash, name);


--
-- Name: easy_thumbnails_thumbnail easy_thumbnails_thumbnai_storage_hash_name_source_fb375270_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.easy_thumbnails_thumbnail
    ADD CONSTRAINT easy_thumbnails_thumbnai_storage_hash_name_source_fb375270_uniq UNIQUE (storage_hash, name, source_id);


--
-- Name: easy_thumbnails_thumbnail easy_thumbnails_thumbnail_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.easy_thumbnails_thumbnail
    ADD CONSTRAINT easy_thumbnails_thumbnail_pkey PRIMARY KEY (id);


--
-- Name: easy_thumbnails_thumbnaildimensions easy_thumbnails_thumbnaildimensions_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.easy_thumbnails_thumbnaildimensions
    ADD CONSTRAINT easy_thumbnails_thumbnaildimensions_pkey PRIMARY KEY (id);


--
-- Name: easy_thumbnails_thumbnaildimensions easy_thumbnails_thumbnaildimensions_thumbnail_id_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.easy_thumbnails_thumbnaildimensions
    ADD CONSTRAINT easy_thumbnails_thumbnaildimensions_thumbnail_id_key UNIQUE (thumbnail_id);


--
-- Name: exercises_equipment exercises_equipment_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_equipment
    ADD CONSTRAINT exercises_equipment_pkey PRIMARY KEY (id);


--
-- Name: exercises_exercise exercises_exercise_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercise
    ADD CONSTRAINT exercises_exercise_pkey PRIMARY KEY (id);


--
-- Name: exercises_exercisebase_equipment exercises_exercisebase_e_exercisebase_id_equipmen_413d5df3_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_equipment
    ADD CONSTRAINT exercises_exercisebase_e_exercisebase_id_equipmen_413d5df3_uniq UNIQUE (exercisebase_id, equipment_id);


--
-- Name: exercises_exercisebase_equipment exercises_exercisebase_equipment_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_equipment
    ADD CONSTRAINT exercises_exercisebase_equipment_pkey PRIMARY KEY (id);


--
-- Name: exercises_exercisebase_muscles exercises_exercisebase_m_exercisebase_id_muscle_i_acf886ae_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_muscles
    ADD CONSTRAINT exercises_exercisebase_m_exercisebase_id_muscle_i_acf886ae_uniq UNIQUE (exercisebase_id, muscle_id);


--
-- Name: exercises_exercisebase_muscles_secondary exercises_exercisebase_m_exercisebase_id_muscle_i_d191af76_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_muscles_secondary
    ADD CONSTRAINT exercises_exercisebase_m_exercisebase_id_muscle_i_d191af76_uniq UNIQUE (exercisebase_id, muscle_id);


--
-- Name: exercises_exercisebase_muscles exercises_exercisebase_muscles_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_muscles
    ADD CONSTRAINT exercises_exercisebase_muscles_pkey PRIMARY KEY (id);


--
-- Name: exercises_exercisebase_muscles_secondary exercises_exercisebase_muscles_secondary_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_muscles_secondary
    ADD CONSTRAINT exercises_exercisebase_muscles_secondary_pkey PRIMARY KEY (id);


--
-- Name: exercises_exercisebase exercises_exercisebase_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase
    ADD CONSTRAINT exercises_exercisebase_pkey PRIMARY KEY (id);


--
-- Name: exercises_exercisecategory exercises_exercisecategory_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisecategory
    ADD CONSTRAINT exercises_exercisecategory_pkey PRIMARY KEY (id);


--
-- Name: exercises_exercisecomment exercises_exercisecomment_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisecomment
    ADD CONSTRAINT exercises_exercisecomment_pkey PRIMARY KEY (id);


--
-- Name: exercises_exerciseimage exercises_exerciseimage_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exerciseimage
    ADD CONSTRAINT exercises_exerciseimage_pkey PRIMARY KEY (id);


--
-- Name: exercises_muscle exercises_muscle_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_muscle
    ADD CONSTRAINT exercises_muscle_pkey PRIMARY KEY (id);


--
-- Name: exercises_variation exercises_variation_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_variation
    ADD CONSTRAINT exercises_variation_pkey PRIMARY KEY (id);


--
-- Name: gym_adminusernote gym_adminusernote_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_adminusernote
    ADD CONSTRAINT gym_adminusernote_pkey PRIMARY KEY (id);


--
-- Name: gym_contract_options gym_contract_options_contract_id_contractopti_cc8c0ae3_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contract_options
    ADD CONSTRAINT gym_contract_options_contract_id_contractopti_cc8c0ae3_uniq UNIQUE (contract_id, contractoption_id);


--
-- Name: gym_contract_options gym_contract_options_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contract_options
    ADD CONSTRAINT gym_contract_options_pkey PRIMARY KEY (id);


--
-- Name: gym_contract gym_contract_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contract
    ADD CONSTRAINT gym_contract_pkey PRIMARY KEY (id);


--
-- Name: gym_contractoption gym_contractoption_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contractoption
    ADD CONSTRAINT gym_contractoption_pkey PRIMARY KEY (id);


--
-- Name: gym_contracttype gym_contracttype_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contracttype
    ADD CONSTRAINT gym_contracttype_pkey PRIMARY KEY (id);


--
-- Name: gym_gym gym_gym_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gym
    ADD CONSTRAINT gym_gym_pkey PRIMARY KEY (id);


--
-- Name: gym_gymadminconfig gym_gymadminconfig_gym_id_user_id_713e2dec_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymadminconfig
    ADD CONSTRAINT gym_gymadminconfig_gym_id_user_id_713e2dec_uniq UNIQUE (gym_id, user_id);


--
-- Name: gym_gymadminconfig gym_gymadminconfig_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymadminconfig
    ADD CONSTRAINT gym_gymadminconfig_pkey PRIMARY KEY (id);


--
-- Name: gym_gymadminconfig gym_gymadminconfig_user_id_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymadminconfig
    ADD CONSTRAINT gym_gymadminconfig_user_id_key UNIQUE (user_id);


--
-- Name: gym_gymconfig gym_gymconfig_gym_id_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymconfig
    ADD CONSTRAINT gym_gymconfig_gym_id_key UNIQUE (gym_id);


--
-- Name: gym_gymconfig gym_gymconfig_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymconfig
    ADD CONSTRAINT gym_gymconfig_pkey PRIMARY KEY (id);


--
-- Name: gym_gymuserconfig gym_gymuserconfig_gym_id_user_id_ebdc4a10_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymuserconfig
    ADD CONSTRAINT gym_gymuserconfig_gym_id_user_id_ebdc4a10_uniq UNIQUE (gym_id, user_id);


--
-- Name: gym_gymuserconfig gym_gymuserconfig_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymuserconfig
    ADD CONSTRAINT gym_gymuserconfig_pkey PRIMARY KEY (id);


--
-- Name: gym_gymuserconfig gym_gymuserconfig_user_id_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymuserconfig
    ADD CONSTRAINT gym_gymuserconfig_user_id_key UNIQUE (user_id);


--
-- Name: gym_userdocument gym_userdocument_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_userdocument
    ADD CONSTRAINT gym_userdocument_pkey PRIMARY KEY (id);


--
-- Name: mailer_cronentry mailer_cronentry_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.mailer_cronentry
    ADD CONSTRAINT mailer_cronentry_pkey PRIMARY KEY (id);


--
-- Name: mailer_log mailer_log_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.mailer_log
    ADD CONSTRAINT mailer_log_pkey PRIMARY KEY (id);


--
-- Name: manager_day_day manager_day_day_day_id_daysofweek_id_68740f96_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_day_day
    ADD CONSTRAINT manager_day_day_day_id_daysofweek_id_68740f96_uniq UNIQUE (day_id, daysofweek_id);


--
-- Name: manager_day_day manager_day_day_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_day_day
    ADD CONSTRAINT manager_day_day_pkey PRIMARY KEY (id);


--
-- Name: manager_day manager_day_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_day
    ADD CONSTRAINT manager_day_pkey PRIMARY KEY (id);


--
-- Name: manager_schedule manager_schedule_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_schedule
    ADD CONSTRAINT manager_schedule_pkey PRIMARY KEY (id);


--
-- Name: manager_schedulestep manager_schedulestep_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_schedulestep
    ADD CONSTRAINT manager_schedulestep_pkey PRIMARY KEY (id);


--
-- Name: manager_set manager_set_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_set
    ADD CONSTRAINT manager_set_pkey PRIMARY KEY (id);


--
-- Name: manager_setting manager_setting_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_setting
    ADD CONSTRAINT manager_setting_pkey PRIMARY KEY (id);


--
-- Name: manager_workout manager_workout_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workout
    ADD CONSTRAINT manager_workout_pkey PRIMARY KEY (id);


--
-- Name: manager_workoutlog manager_workoutlog_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workoutlog
    ADD CONSTRAINT manager_workoutlog_pkey PRIMARY KEY (id);


--
-- Name: manager_workoutsession manager_workoutsession_date_user_id_a113c330_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workoutsession
    ADD CONSTRAINT manager_workoutsession_date_user_id_a113c330_uniq UNIQUE (date, user_id);


--
-- Name: manager_workoutsession manager_workoutsession_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workoutsession
    ADD CONSTRAINT manager_workoutsession_pkey PRIMARY KEY (id);


--
-- Name: nutrition_ingredient nutrition_ingredient_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_ingredient
    ADD CONSTRAINT nutrition_ingredient_pkey PRIMARY KEY (id);


--
-- Name: nutrition_ingredientcategory nutrition_ingredientcategory_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_ingredientcategory
    ADD CONSTRAINT nutrition_ingredientcategory_pkey PRIMARY KEY (id);


--
-- Name: nutrition_ingredientweightunit nutrition_ingredientweightunit_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_ingredientweightunit
    ADD CONSTRAINT nutrition_ingredientweightunit_pkey PRIMARY KEY (id);


--
-- Name: nutrition_logitem nutrition_logitem_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_logitem
    ADD CONSTRAINT nutrition_logitem_pkey PRIMARY KEY (id);


--
-- Name: nutrition_meal nutrition_meal_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_meal
    ADD CONSTRAINT nutrition_meal_pkey PRIMARY KEY (id);


--
-- Name: nutrition_mealitem nutrition_mealitem_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_mealitem
    ADD CONSTRAINT nutrition_mealitem_pkey PRIMARY KEY (id);


--
-- Name: nutrition_nutritionplan nutrition_nutritionplan_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_nutritionplan
    ADD CONSTRAINT nutrition_nutritionplan_pkey PRIMARY KEY (id);


--
-- Name: nutrition_weightunit nutrition_weightunit_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_weightunit
    ADD CONSTRAINT nutrition_weightunit_pkey PRIMARY KEY (id);


--
-- Name: weight_weightentry weight_weightentry_creation_date_user_id_3105b209_uniq; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.weight_weightentry
    ADD CONSTRAINT weight_weightentry_creation_date_user_id_3105b209_uniq UNIQUE (date, user_id);


--
-- Name: weight_weightentry weight_weightentry_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.weight_weightentry
    ADD CONSTRAINT weight_weightentry_pkey PRIMARY KEY (id);


--
-- Name: auth_group_name_a6ea08ec_like; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_group_name_a6ea08ec_like ON public.auth_group USING btree (name varchar_pattern_ops);


--
-- Name: auth_group_permissions_group_id_b120cbf9; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_group_permissions_group_id_b120cbf9 ON public.auth_group_permissions USING btree (group_id);


--
-- Name: auth_group_permissions_permission_id_84c5c92e; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_group_permissions_permission_id_84c5c92e ON public.auth_group_permissions USING btree (permission_id);


--
-- Name: auth_permission_content_type_id_2f476e4b; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_permission_content_type_id_2f476e4b ON public.auth_permission USING btree (content_type_id);


--
-- Name: auth_user_groups_group_id_97559544; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_user_groups_group_id_97559544 ON public.auth_user_groups USING btree (group_id);


--
-- Name: auth_user_groups_user_id_6a12ed8b; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_user_groups_user_id_6a12ed8b ON public.auth_user_groups USING btree (user_id);


--
-- Name: auth_user_user_permissions_permission_id_1fbb5f2c; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_user_user_permissions_permission_id_1fbb5f2c ON public.auth_user_user_permissions USING btree (permission_id);


--
-- Name: auth_user_user_permissions_user_id_a95ead1b; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_user_user_permissions_user_id_a95ead1b ON public.auth_user_user_permissions USING btree (user_id);


--
-- Name: auth_user_username_6821ab7c_like; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_user_username_6821ab7c_like ON public.auth_user USING btree (username varchar_pattern_ops);


--
-- Name: authtoken_token_key_10f0b77e_like; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX authtoken_token_key_10f0b77e_like ON public.authtoken_token USING btree (key varchar_pattern_ops);


--
-- Name: config_gymconfig_default_gym_id_f5ed381f; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX config_gymconfig_default_gym_id_f5ed381f ON public.config_gymconfig USING btree (default_gym_id);


--
-- Name: config_languageconfig_language_id_54819185; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX config_languageconfig_language_id_54819185 ON public.config_languageconfig USING btree (language_id);


--
-- Name: config_languageconfig_language_target_id_145e39e9; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX config_languageconfig_language_target_id_145e39e9 ON public.config_languageconfig USING btree (language_target_id);


--
-- Name: core_userprofile_added_by_id_f7852c62; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX core_userprofile_added_by_id_f7852c62 ON public.core_userprofile USING btree (added_by_id);


--
-- Name: core_userprofile_gym_id_81d7c76c; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX core_userprofile_gym_id_81d7c76c ON public.core_userprofile USING btree (gym_id);


--
-- Name: core_userprofile_notification_language_id_a672c21b; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX core_userprofile_notification_language_id_a672c21b ON public.core_userprofile USING btree (notification_language_id);


--
-- Name: django_session_expire_date_a5c62663; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX django_session_expire_date_a5c62663 ON public.django_session USING btree (expire_date);


--
-- Name: django_session_session_key_c0390e0f_like; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX django_session_session_key_c0390e0f_like ON public.django_session USING btree (session_key varchar_pattern_ops);


--
-- Name: django_site_domain_a2e37b91_like; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX django_site_domain_a2e37b91_like ON public.django_site USING btree (domain varchar_pattern_ops);


--
-- Name: easy_thumbnails_source_name_5fe0edc6; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX easy_thumbnails_source_name_5fe0edc6 ON public.easy_thumbnails_source USING btree (name);


--
-- Name: easy_thumbnails_source_name_5fe0edc6_like; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX easy_thumbnails_source_name_5fe0edc6_like ON public.easy_thumbnails_source USING btree (name varchar_pattern_ops);


--
-- Name: easy_thumbnails_source_storage_hash_946cbcc9; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX easy_thumbnails_source_storage_hash_946cbcc9 ON public.easy_thumbnails_source USING btree (storage_hash);


--
-- Name: easy_thumbnails_source_storage_hash_946cbcc9_like; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX easy_thumbnails_source_storage_hash_946cbcc9_like ON public.easy_thumbnails_source USING btree (storage_hash varchar_pattern_ops);


--
-- Name: easy_thumbnails_thumbnail_name_b5882c31; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX easy_thumbnails_thumbnail_name_b5882c31 ON public.easy_thumbnails_thumbnail USING btree (name);


--
-- Name: easy_thumbnails_thumbnail_name_b5882c31_like; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX easy_thumbnails_thumbnail_name_b5882c31_like ON public.easy_thumbnails_thumbnail USING btree (name varchar_pattern_ops);


--
-- Name: easy_thumbnails_thumbnail_source_id_5b57bc77; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX easy_thumbnails_thumbnail_source_id_5b57bc77 ON public.easy_thumbnails_thumbnail USING btree (source_id);


--
-- Name: easy_thumbnails_thumbnail_storage_hash_f1435f49; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX easy_thumbnails_thumbnail_storage_hash_f1435f49 ON public.easy_thumbnails_thumbnail USING btree (storage_hash);


--
-- Name: easy_thumbnails_thumbnail_storage_hash_f1435f49_like; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX easy_thumbnails_thumbnail_storage_hash_f1435f49_like ON public.easy_thumbnails_thumbnail USING btree (storage_hash varchar_pattern_ops);


--
-- Name: exercises_exercise_exercise_base_id_fed73edf; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercise_exercise_base_id_fed73edf ON public.exercises_exercise USING btree (exercise_base_id);


--
-- Name: exercises_exercise_language_id_9675c687; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercise_language_id_9675c687 ON public.exercises_exercise USING btree (language_id);


--
-- Name: exercises_exercise_license_id_290b152f; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercise_license_id_290b152f ON public.exercises_exercise USING btree (license_id);


--
-- Name: exercises_exercisebase_category_id_a377cf1e; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercisebase_category_id_a377cf1e ON public.exercises_exercisebase USING btree (category_id);


--
-- Name: exercises_exercisebase_equipment_equipment_id_aac4aff3; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercisebase_equipment_equipment_id_aac4aff3 ON public.exercises_exercisebase_equipment USING btree (equipment_id);


--
-- Name: exercises_exercisebase_equipment_exercisebase_id_046a02c9; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercisebase_equipment_exercisebase_id_046a02c9 ON public.exercises_exercisebase_equipment USING btree (exercisebase_id);


--
-- Name: exercises_exercisebase_license_id_7d658f59; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercisebase_license_id_7d658f59 ON public.exercises_exercisebase USING btree (license_id);


--
-- Name: exercises_exercisebase_mus_exercisebase_id_884f68a3; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercisebase_mus_exercisebase_id_884f68a3 ON public.exercises_exercisebase_muscles_secondary USING btree (exercisebase_id);


--
-- Name: exercises_exercisebase_muscles_exercisebase_id_58b633aa; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercisebase_muscles_exercisebase_id_58b633aa ON public.exercises_exercisebase_muscles USING btree (exercisebase_id);


--
-- Name: exercises_exercisebase_muscles_muscle_id_e4d9ce3b; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercisebase_muscles_muscle_id_e4d9ce3b ON public.exercises_exercisebase_muscles USING btree (muscle_id);


--
-- Name: exercises_exercisebase_muscles_secondary_muscle_id_81024593; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercisebase_muscles_secondary_muscle_id_81024593 ON public.exercises_exercisebase_muscles_secondary USING btree (muscle_id);


--
-- Name: exercises_exercisebase_variations_id_89b3afab; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercisebase_variations_id_89b3afab ON public.exercises_exercisebase USING btree (variations_id);


--
-- Name: exercises_exercisecomment_exercise_id_eb0d3b5c; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercisecomment_exercise_id_eb0d3b5c ON public.exercises_exercisecomment USING btree (exercise_id);


--
-- Name: exercises_exerciseimage_exercise_id_7c503db1; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exerciseimage_exercise_id_7c503db1 ON public.exercises_exerciseimage USING btree (exercise_id);


--
-- Name: exercises_exerciseimage_license_id_4555b3b2; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exerciseimage_license_id_4555b3b2 ON public.exercises_exerciseimage USING btree (license_id);


--
-- Name: gym_adminusernote_member_id_24a7b47b; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX gym_adminusernote_member_id_24a7b47b ON public.gym_adminusernote USING btree (member_id);


--
-- Name: gym_adminusernote_user_id_bef12328; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX gym_adminusernote_user_id_bef12328 ON public.gym_adminusernote USING btree (user_id);


--
-- Name: gym_contract_contract_type_id_55ebffb0; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX gym_contract_contract_type_id_55ebffb0 ON public.gym_contract USING btree (contract_type_id);


--
-- Name: gym_contract_member_id_cb05d103; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX gym_contract_member_id_cb05d103 ON public.gym_contract USING btree (member_id);


--
-- Name: gym_contract_options_contract_id_5b098f28; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX gym_contract_options_contract_id_5b098f28 ON public.gym_contract_options USING btree (contract_id);


--
-- Name: gym_contract_options_contractoption_id_68308264; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX gym_contract_options_contractoption_id_68308264 ON public.gym_contract_options USING btree (contractoption_id);


--
-- Name: gym_contract_user_id_3f882c08; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX gym_contract_user_id_3f882c08 ON public.gym_contract USING btree (user_id);


--
-- Name: gym_contractoption_gym_id_ef4874e2; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX gym_contractoption_gym_id_ef4874e2 ON public.gym_contractoption USING btree (gym_id);


--
-- Name: gym_contracttype_gym_id_e1a0c451; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX gym_contracttype_gym_id_e1a0c451 ON public.gym_contracttype USING btree (gym_id);


--
-- Name: gym_gymadminconfig_gym_id_8050d8bc; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX gym_gymadminconfig_gym_id_8050d8bc ON public.gym_gymadminconfig USING btree (gym_id);


--
-- Name: gym_gymuserconfig_gym_id_f1715c96; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX gym_gymuserconfig_gym_id_f1715c96 ON public.gym_gymuserconfig USING btree (gym_id);


--
-- Name: gym_userdocument_member_id_47cfe247; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX gym_userdocument_member_id_47cfe247 ON public.gym_userdocument USING btree (member_id);


--
-- Name: gym_userdocument_user_id_9c8a8a22; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX gym_userdocument_user_id_9c8a8a22 ON public.gym_userdocument USING btree (user_id);


--
-- Name: mailer_cronentry_log_id_b43641d8; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX mailer_cronentry_log_id_b43641d8 ON public.mailer_cronentry USING btree (log_id);


--
-- Name: mailer_log_gym_id_489f7baf; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX mailer_log_gym_id_489f7baf ON public.mailer_log USING btree (gym_id);


--
-- Name: mailer_log_user_id_8b47aa72; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX mailer_log_user_id_8b47aa72 ON public.mailer_log USING btree (user_id);


--
-- Name: manager_day_day_day_id_d2fd4621; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_day_day_day_id_d2fd4621 ON public.manager_day_day USING btree (day_id);


--
-- Name: manager_day_day_daysofweek_id_a097affd; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_day_day_daysofweek_id_a097affd ON public.manager_day_day USING btree (daysofweek_id);


--
-- Name: manager_day_training_id_bd781f1d; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_day_training_id_bd781f1d ON public.manager_day USING btree (training_id);


--
-- Name: manager_schedule_user_id_6c65e79f; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_schedule_user_id_6c65e79f ON public.manager_schedule USING btree (user_id);


--
-- Name: manager_schedulestep_schedule_id_0a8262a2; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_schedulestep_schedule_id_0a8262a2 ON public.manager_schedulestep USING btree (schedule_id);


--
-- Name: manager_schedulestep_workout_id_c68e4258; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_schedulestep_workout_id_c68e4258 ON public.manager_schedulestep USING btree (workout_id);


--
-- Name: manager_set_exerciseday_id_a96d302e; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_set_exerciseday_id_a96d302e ON public.manager_set USING btree (exerciseday_id);


--
-- Name: manager_setting_exercise_id_a7c23b32; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_setting_exercise_id_a7c23b32 ON public.manager_setting USING btree (exercise_id);


--
-- Name: manager_setting_set_id_11a9b465; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_setting_set_id_11a9b465 ON public.manager_setting USING btree (set_id);


--
-- Name: manager_setting_unit_id_1cfc3155; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_setting_unit_id_1cfc3155 ON public.manager_setting USING btree (repetition_unit_id);


--
-- Name: manager_setting_weight_unit_id_f25385df; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_setting_weight_unit_id_f25385df ON public.manager_setting USING btree (weight_unit_id);


--
-- Name: manager_workout_user_id_1bcc96b8; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_workout_user_id_1bcc96b8 ON public.manager_workout USING btree (user_id);


--
-- Name: manager_workoutlog_exercise_id_4fc6ad4d; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_workoutlog_exercise_id_4fc6ad4d ON public.manager_workoutlog USING btree (exercise_id);


--
-- Name: manager_workoutlog_unit_id_258e6789; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_workoutlog_unit_id_258e6789 ON public.manager_workoutlog USING btree (repetition_unit_id);


--
-- Name: manager_workoutlog_user_id_be10a42f; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_workoutlog_user_id_be10a42f ON public.manager_workoutlog USING btree (user_id);


--
-- Name: manager_workoutlog_weight_unit_id_a880a41d; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_workoutlog_weight_unit_id_a880a41d ON public.manager_workoutlog USING btree (weight_unit_id);


--
-- Name: manager_workoutlog_workout_id_d7868f17; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_workoutlog_workout_id_d7868f17 ON public.manager_workoutlog USING btree (workout_id);


--
-- Name: manager_workoutsession_user_id_f139302c; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_workoutsession_user_id_f139302c ON public.manager_workoutsession USING btree (user_id);


--
-- Name: manager_workoutsession_workout_id_25f3551b; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_workoutsession_workout_id_25f3551b ON public.manager_workoutsession USING btree (workout_id);


--
-- Name: nutrition_ingredient_category_id_43a6b274; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_ingredient_category_id_43a6b274 ON public.nutrition_ingredient USING btree (category_id);


--
-- Name: nutrition_ingredient_code_0dc1cb48; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_ingredient_code_0dc1cb48 ON public.nutrition_ingredient USING btree (code);


--
-- Name: nutrition_ingredient_code_0dc1cb48_like; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_ingredient_code_0dc1cb48_like ON public.nutrition_ingredient USING btree (code varchar_pattern_ops);


--
-- Name: nutrition_ingredient_language_id_650dc6fd; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_ingredient_language_id_650dc6fd ON public.nutrition_ingredient USING btree (language_id);


--
-- Name: nutrition_ingredient_license_id_410f89b7; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_ingredient_license_id_410f89b7 ON public.nutrition_ingredient USING btree (license_id);


--
-- Name: nutrition_ingredientweightunit_ingredient_id_ec533519; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_ingredientweightunit_ingredient_id_ec533519 ON public.nutrition_ingredientweightunit USING btree (ingredient_id);


--
-- Name: nutrition_ingredientweightunit_unit_id_905eb0f7; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_ingredientweightunit_unit_id_905eb0f7 ON public.nutrition_ingredientweightunit USING btree (unit_id);


--
-- Name: nutrition_logitem_ingredient_id_69e31cbd; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_logitem_ingredient_id_69e31cbd ON public.nutrition_logitem USING btree (ingredient_id);


--
-- Name: nutrition_logitem_plan_id_4f8488c2; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_logitem_plan_id_4f8488c2 ON public.nutrition_logitem USING btree (plan_id);


--
-- Name: nutrition_logitem_weight_unit_id_a35d1180; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_logitem_weight_unit_id_a35d1180 ON public.nutrition_logitem USING btree (weight_unit_id);


--
-- Name: nutrition_meal_plan_id_bd672c4d; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_meal_plan_id_bd672c4d ON public.nutrition_meal USING btree (plan_id);


--
-- Name: nutrition_mealitem_ingredient_id_9a9bceab; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_mealitem_ingredient_id_9a9bceab ON public.nutrition_mealitem USING btree (ingredient_id);


--
-- Name: nutrition_mealitem_meal_id_6bb23edc; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_mealitem_meal_id_6bb23edc ON public.nutrition_mealitem USING btree (meal_id);


--
-- Name: nutrition_mealitem_weight_unit_id_6130b1e9; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_mealitem_weight_unit_id_6130b1e9 ON public.nutrition_mealitem USING btree (weight_unit_id);


--
-- Name: nutrition_nutritionplan_language_id_38c4966c; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_nutritionplan_language_id_38c4966c ON public.nutrition_nutritionplan USING btree (language_id);


--
-- Name: nutrition_nutritionplan_user_id_ea6367cd; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_nutritionplan_user_id_ea6367cd ON public.nutrition_nutritionplan USING btree (user_id);


--
-- Name: nutrition_weightunit_language_id_40d084b4; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_weightunit_language_id_40d084b4 ON public.nutrition_weightunit USING btree (language_id);


--
-- Name: weight_weightentry_user_id_29fb3d1e; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX weight_weightentry_user_id_29fb3d1e ON public.weight_weightentry USING btree (user_id);


--
-- Name: auth_group_permissions auth_group_permissio_permission_id_84c5c92e_fk_auth_perm; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT auth_group_permissio_permission_id_84c5c92e_fk_auth_perm FOREIGN KEY (permission_id) REFERENCES public.auth_permission(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_group_permissions auth_group_permissions_group_id_b120cbf9_fk_auth_group_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT auth_group_permissions_group_id_b120cbf9_fk_auth_group_id FOREIGN KEY (group_id) REFERENCES public.auth_group(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_permission auth_permission_content_type_id_2f476e4b_fk_django_co; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_permission
    ADD CONSTRAINT auth_permission_content_type_id_2f476e4b_fk_django_co FOREIGN KEY (content_type_id) REFERENCES public.django_content_type(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_user_groups auth_user_groups_group_id_97559544_fk_auth_group_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_groups
    ADD CONSTRAINT auth_user_groups_group_id_97559544_fk_auth_group_id FOREIGN KEY (group_id) REFERENCES public.auth_group(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_user_groups auth_user_groups_user_id_6a12ed8b_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_groups
    ADD CONSTRAINT auth_user_groups_user_id_6a12ed8b_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_user_user_permissions auth_user_user_permi_permission_id_1fbb5f2c_fk_auth_perm; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_user_permissions
    ADD CONSTRAINT auth_user_user_permi_permission_id_1fbb5f2c_fk_auth_perm FOREIGN KEY (permission_id) REFERENCES public.auth_permission(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_user_user_permissions auth_user_user_permissions_user_id_a95ead1b_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_user_permissions
    ADD CONSTRAINT auth_user_user_permissions_user_id_a95ead1b_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: authtoken_token authtoken_token_user_id_35299eff_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.authtoken_token
    ADD CONSTRAINT authtoken_token_user_id_35299eff_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: config_gymconfig config_gymconfig_default_gym_id_f5ed381f_fk_gym_gym_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.config_gymconfig
    ADD CONSTRAINT config_gymconfig_default_gym_id_f5ed381f_fk_gym_gym_id FOREIGN KEY (default_gym_id) REFERENCES public.gym_gym(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: config_languageconfig config_languageconfi_language_target_id_145e39e9_fk_core_lang; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.config_languageconfig
    ADD CONSTRAINT config_languageconfi_language_target_id_145e39e9_fk_core_lang FOREIGN KEY (language_target_id) REFERENCES public.core_language(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: config_languageconfig config_languageconfig_language_id_54819185_fk_core_language_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.config_languageconfig
    ADD CONSTRAINT config_languageconfig_language_id_54819185_fk_core_language_id FOREIGN KEY (language_id) REFERENCES public.core_language(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: core_usercache core_usercache_user_id_68533d1f_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_usercache
    ADD CONSTRAINT core_usercache_user_id_68533d1f_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: core_userprofile core_userprofile_added_by_id_f7852c62_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_userprofile
    ADD CONSTRAINT core_userprofile_added_by_id_f7852c62_fk_auth_user_id FOREIGN KEY (added_by_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: core_userprofile core_userprofile_gym_id_81d7c76c_fk_gym_gym_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_userprofile
    ADD CONSTRAINT core_userprofile_gym_id_81d7c76c_fk_gym_gym_id FOREIGN KEY (gym_id) REFERENCES public.gym_gym(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: core_userprofile core_userprofile_notification_languag_a672c21b_fk_core_lang; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_userprofile
    ADD CONSTRAINT core_userprofile_notification_languag_a672c21b_fk_core_lang FOREIGN KEY (notification_language_id) REFERENCES public.core_language(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: core_userprofile core_userprofile_user_id_5141ad90_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.core_userprofile
    ADD CONSTRAINT core_userprofile_user_id_5141ad90_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: easy_thumbnails_thumbnail easy_thumbnails_thum_source_id_5b57bc77_fk_easy_thum; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.easy_thumbnails_thumbnail
    ADD CONSTRAINT easy_thumbnails_thum_source_id_5b57bc77_fk_easy_thum FOREIGN KEY (source_id) REFERENCES public.easy_thumbnails_source(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: easy_thumbnails_thumbnaildimensions easy_thumbnails_thum_thumbnail_id_c3a0c549_fk_easy_thum; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.easy_thumbnails_thumbnaildimensions
    ADD CONSTRAINT easy_thumbnails_thum_thumbnail_id_c3a0c549_fk_easy_thum FOREIGN KEY (thumbnail_id) REFERENCES public.easy_thumbnails_thumbnail(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercise exercises_exercise_exercise_base_id_fed73edf_fk_exercises; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercise
    ADD CONSTRAINT exercises_exercise_exercise_base_id_fed73edf_fk_exercises FOREIGN KEY (exercise_base_id) REFERENCES public.exercises_exercisebase(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercise exercises_exercise_language_id_9675c687_fk_core_language_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercise
    ADD CONSTRAINT exercises_exercise_language_id_9675c687_fk_core_language_id FOREIGN KEY (language_id) REFERENCES public.core_language(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercise exercises_exercise_license_id_290b152f_fk_core_license_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercise
    ADD CONSTRAINT exercises_exercise_license_id_290b152f_fk_core_license_id FOREIGN KEY (license_id) REFERENCES public.core_license(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercisebase exercises_exerciseba_category_id_a377cf1e_fk_exercises; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase
    ADD CONSTRAINT exercises_exerciseba_category_id_a377cf1e_fk_exercises FOREIGN KEY (category_id) REFERENCES public.exercises_exercisecategory(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercisebase_equipment exercises_exerciseba_equipment_id_aac4aff3_fk_exercises; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_equipment
    ADD CONSTRAINT exercises_exerciseba_equipment_id_aac4aff3_fk_exercises FOREIGN KEY (equipment_id) REFERENCES public.exercises_equipment(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercisebase_equipment exercises_exerciseba_exercisebase_id_046a02c9_fk_exercises; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_equipment
    ADD CONSTRAINT exercises_exerciseba_exercisebase_id_046a02c9_fk_exercises FOREIGN KEY (exercisebase_id) REFERENCES public.exercises_exercisebase(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercisebase_muscles exercises_exerciseba_exercisebase_id_58b633aa_fk_exercises; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_muscles
    ADD CONSTRAINT exercises_exerciseba_exercisebase_id_58b633aa_fk_exercises FOREIGN KEY (exercisebase_id) REFERENCES public.exercises_exercisebase(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercisebase_muscles_secondary exercises_exerciseba_exercisebase_id_884f68a3_fk_exercises; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_muscles_secondary
    ADD CONSTRAINT exercises_exerciseba_exercisebase_id_884f68a3_fk_exercises FOREIGN KEY (exercisebase_id) REFERENCES public.exercises_exercisebase(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercisebase_muscles_secondary exercises_exerciseba_muscle_id_81024593_fk_exercises; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_muscles_secondary
    ADD CONSTRAINT exercises_exerciseba_muscle_id_81024593_fk_exercises FOREIGN KEY (muscle_id) REFERENCES public.exercises_muscle(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercisebase_muscles exercises_exerciseba_muscle_id_e4d9ce3b_fk_exercises; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase_muscles
    ADD CONSTRAINT exercises_exerciseba_muscle_id_e4d9ce3b_fk_exercises FOREIGN KEY (muscle_id) REFERENCES public.exercises_muscle(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercisebase exercises_exerciseba_variations_id_89b3afab_fk_exercises; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase
    ADD CONSTRAINT exercises_exerciseba_variations_id_89b3afab_fk_exercises FOREIGN KEY (variations_id) REFERENCES public.exercises_variation(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercisebase exercises_exercisebase_license_id_7d658f59_fk_core_license_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisebase
    ADD CONSTRAINT exercises_exercisebase_license_id_7d658f59_fk_core_license_id FOREIGN KEY (license_id) REFERENCES public.core_license(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercisecomment exercises_exerciseco_exercise_id_eb0d3b5c_fk_exercises; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisecomment
    ADD CONSTRAINT exercises_exerciseco_exercise_id_eb0d3b5c_fk_exercises FOREIGN KEY (exercise_id) REFERENCES public.exercises_exercise(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exerciseimage exercises_exerciseim_exercise_id_7c503db1_fk_exercises; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exerciseimage
    ADD CONSTRAINT exercises_exerciseim_exercise_id_7c503db1_fk_exercises FOREIGN KEY (exercise_id) REFERENCES public.exercises_exercisebase(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exerciseimage exercises_exerciseimage_license_id_4555b3b2_fk_core_license_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exerciseimage
    ADD CONSTRAINT exercises_exerciseimage_license_id_4555b3b2_fk_core_license_id FOREIGN KEY (license_id) REFERENCES public.core_license(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_adminusernote gym_adminusernote_member_id_24a7b47b_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_adminusernote
    ADD CONSTRAINT gym_adminusernote_member_id_24a7b47b_fk_auth_user_id FOREIGN KEY (member_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_adminusernote gym_adminusernote_user_id_bef12328_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_adminusernote
    ADD CONSTRAINT gym_adminusernote_user_id_bef12328_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_contract gym_contract_contract_type_id_55ebffb0_fk_gym_contracttype_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contract
    ADD CONSTRAINT gym_contract_contract_type_id_55ebffb0_fk_gym_contracttype_id FOREIGN KEY (contract_type_id) REFERENCES public.gym_contracttype(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_contract gym_contract_member_id_cb05d103_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contract
    ADD CONSTRAINT gym_contract_member_id_cb05d103_fk_auth_user_id FOREIGN KEY (member_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_contract_options gym_contract_options_contract_id_5b098f28_fk_gym_contract_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contract_options
    ADD CONSTRAINT gym_contract_options_contract_id_5b098f28_fk_gym_contract_id FOREIGN KEY (contract_id) REFERENCES public.gym_contract(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_contract_options gym_contract_options_contractoption_id_68308264_fk_gym_contr; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contract_options
    ADD CONSTRAINT gym_contract_options_contractoption_id_68308264_fk_gym_contr FOREIGN KEY (contractoption_id) REFERENCES public.gym_contractoption(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_contract gym_contract_user_id_3f882c08_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contract
    ADD CONSTRAINT gym_contract_user_id_3f882c08_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_contractoption gym_contractoption_gym_id_ef4874e2_fk_gym_gym_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contractoption
    ADD CONSTRAINT gym_contractoption_gym_id_ef4874e2_fk_gym_gym_id FOREIGN KEY (gym_id) REFERENCES public.gym_gym(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_contracttype gym_contracttype_gym_id_e1a0c451_fk_gym_gym_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_contracttype
    ADD CONSTRAINT gym_contracttype_gym_id_e1a0c451_fk_gym_gym_id FOREIGN KEY (gym_id) REFERENCES public.gym_gym(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_gymadminconfig gym_gymadminconfig_gym_id_8050d8bc_fk_gym_gym_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymadminconfig
    ADD CONSTRAINT gym_gymadminconfig_gym_id_8050d8bc_fk_gym_gym_id FOREIGN KEY (gym_id) REFERENCES public.gym_gym(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_gymadminconfig gym_gymadminconfig_user_id_953f843f_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymadminconfig
    ADD CONSTRAINT gym_gymadminconfig_user_id_953f843f_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_gymconfig gym_gymconfig_gym_id_419527be_fk_gym_gym_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymconfig
    ADD CONSTRAINT gym_gymconfig_gym_id_419527be_fk_gym_gym_id FOREIGN KEY (gym_id) REFERENCES public.gym_gym(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_gymuserconfig gym_gymuserconfig_gym_id_f1715c96_fk_gym_gym_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymuserconfig
    ADD CONSTRAINT gym_gymuserconfig_gym_id_f1715c96_fk_gym_gym_id FOREIGN KEY (gym_id) REFERENCES public.gym_gym(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_gymuserconfig gym_gymuserconfig_user_id_8fde15e5_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_gymuserconfig
    ADD CONSTRAINT gym_gymuserconfig_user_id_8fde15e5_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_userdocument gym_userdocument_member_id_47cfe247_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_userdocument
    ADD CONSTRAINT gym_userdocument_member_id_47cfe247_fk_auth_user_id FOREIGN KEY (member_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: gym_userdocument gym_userdocument_user_id_9c8a8a22_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.gym_userdocument
    ADD CONSTRAINT gym_userdocument_user_id_9c8a8a22_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: mailer_cronentry mailer_cronentry_log_id_b43641d8_fk_mailer_log_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.mailer_cronentry
    ADD CONSTRAINT mailer_cronentry_log_id_b43641d8_fk_mailer_log_id FOREIGN KEY (log_id) REFERENCES public.mailer_log(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: mailer_log mailer_log_gym_id_489f7baf_fk_gym_gym_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.mailer_log
    ADD CONSTRAINT mailer_log_gym_id_489f7baf_fk_gym_gym_id FOREIGN KEY (gym_id) REFERENCES public.gym_gym(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: mailer_log mailer_log_user_id_8b47aa72_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.mailer_log
    ADD CONSTRAINT mailer_log_user_id_8b47aa72_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_day_day manager_day_day_day_id_d2fd4621_fk_manager_day_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_day_day
    ADD CONSTRAINT manager_day_day_day_id_d2fd4621_fk_manager_day_id FOREIGN KEY (day_id) REFERENCES public.manager_day(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_day_day manager_day_day_daysofweek_id_a097affd_fk_core_daysofweek_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_day_day
    ADD CONSTRAINT manager_day_day_daysofweek_id_a097affd_fk_core_daysofweek_id FOREIGN KEY (daysofweek_id) REFERENCES public.core_daysofweek(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_day manager_day_training_id_bd781f1d_fk_manager_workout_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_day
    ADD CONSTRAINT manager_day_training_id_bd781f1d_fk_manager_workout_id FOREIGN KEY (training_id) REFERENCES public.manager_workout(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_schedule manager_schedule_user_id_6c65e79f_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_schedule
    ADD CONSTRAINT manager_schedule_user_id_6c65e79f_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_schedulestep manager_schedulestep_schedule_id_0a8262a2_fk_manager_s; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_schedulestep
    ADD CONSTRAINT manager_schedulestep_schedule_id_0a8262a2_fk_manager_s FOREIGN KEY (schedule_id) REFERENCES public.manager_schedule(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_schedulestep manager_schedulestep_workout_id_c68e4258_fk_manager_workout_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_schedulestep
    ADD CONSTRAINT manager_schedulestep_workout_id_c68e4258_fk_manager_workout_id FOREIGN KEY (workout_id) REFERENCES public.manager_workout(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_set manager_set_exerciseday_id_a96d302e_fk_manager_day_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_set
    ADD CONSTRAINT manager_set_exerciseday_id_a96d302e_fk_manager_day_id FOREIGN KEY (exerciseday_id) REFERENCES public.manager_day(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_setting manager_setting_exercise_id_a7c23b32_fk_exercises_exercise_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_setting
    ADD CONSTRAINT manager_setting_exercise_id_a7c23b32_fk_exercises_exercise_id FOREIGN KEY (exercise_id) REFERENCES public.exercises_exercise(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_setting manager_setting_repetition_unit_id_7ff9cd36_fk_core_repe; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_setting
    ADD CONSTRAINT manager_setting_repetition_unit_id_7ff9cd36_fk_core_repe FOREIGN KEY (repetition_unit_id) REFERENCES public.core_repetitionunit(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_setting manager_setting_set_id_11a9b465_fk_manager_set_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_setting
    ADD CONSTRAINT manager_setting_set_id_11a9b465_fk_manager_set_id FOREIGN KEY (set_id) REFERENCES public.manager_set(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_setting manager_setting_weight_unit_id_f25385df_fk_core_weightunit_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_setting
    ADD CONSTRAINT manager_setting_weight_unit_id_f25385df_fk_core_weightunit_id FOREIGN KEY (weight_unit_id) REFERENCES public.core_weightunit(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_workout manager_workout_user_id_1bcc96b8_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workout
    ADD CONSTRAINT manager_workout_user_id_1bcc96b8_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_workoutlog manager_workoutlog_exercise_id_4fc6ad4d_fk_exercises; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workoutlog
    ADD CONSTRAINT manager_workoutlog_exercise_id_4fc6ad4d_fk_exercises FOREIGN KEY (exercise_id) REFERENCES public.exercises_exercise(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_workoutlog manager_workoutlog_repetition_unit_id_40e7c9af_fk_core_repe; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workoutlog
    ADD CONSTRAINT manager_workoutlog_repetition_unit_id_40e7c9af_fk_core_repe FOREIGN KEY (repetition_unit_id) REFERENCES public.core_repetitionunit(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_workoutlog manager_workoutlog_user_id_be10a42f_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workoutlog
    ADD CONSTRAINT manager_workoutlog_user_id_be10a42f_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_workoutlog manager_workoutlog_weight_unit_id_a880a41d_fk_core_weig; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workoutlog
    ADD CONSTRAINT manager_workoutlog_weight_unit_id_a880a41d_fk_core_weig FOREIGN KEY (weight_unit_id) REFERENCES public.core_weightunit(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_workoutlog manager_workoutlog_workout_id_d7868f17_fk_manager_workout_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workoutlog
    ADD CONSTRAINT manager_workoutlog_workout_id_d7868f17_fk_manager_workout_id FOREIGN KEY (workout_id) REFERENCES public.manager_workout(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_workoutsession manager_workoutsessi_workout_id_25f3551b_fk_manager_w; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workoutsession
    ADD CONSTRAINT manager_workoutsessi_workout_id_25f3551b_fk_manager_w FOREIGN KEY (workout_id) REFERENCES public.manager_workout(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_workoutsession manager_workoutsession_user_id_f139302c_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_workoutsession
    ADD CONSTRAINT manager_workoutsession_user_id_f139302c_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_ingredient nutrition_ingredient_category_id_43a6b274_fk_nutrition; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_ingredient
    ADD CONSTRAINT nutrition_ingredient_category_id_43a6b274_fk_nutrition FOREIGN KEY (category_id) REFERENCES public.nutrition_ingredientcategory(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_ingredientweightunit nutrition_ingredient_ingredient_id_ec533519_fk_nutrition; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_ingredientweightunit
    ADD CONSTRAINT nutrition_ingredient_ingredient_id_ec533519_fk_nutrition FOREIGN KEY (ingredient_id) REFERENCES public.nutrition_ingredient(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_ingredient nutrition_ingredient_language_id_650dc6fd_fk_core_language_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_ingredient
    ADD CONSTRAINT nutrition_ingredient_language_id_650dc6fd_fk_core_language_id FOREIGN KEY (language_id) REFERENCES public.core_language(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_ingredient nutrition_ingredient_license_id_410f89b7_fk_core_license_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_ingredient
    ADD CONSTRAINT nutrition_ingredient_license_id_410f89b7_fk_core_license_id FOREIGN KEY (license_id) REFERENCES public.core_license(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_ingredientweightunit nutrition_ingredient_unit_id_905eb0f7_fk_nutrition; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_ingredientweightunit
    ADD CONSTRAINT nutrition_ingredient_unit_id_905eb0f7_fk_nutrition FOREIGN KEY (unit_id) REFERENCES public.nutrition_weightunit(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_logitem nutrition_logitem_ingredient_id_69e31cbd_fk_nutrition; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_logitem
    ADD CONSTRAINT nutrition_logitem_ingredient_id_69e31cbd_fk_nutrition FOREIGN KEY (ingredient_id) REFERENCES public.nutrition_ingredient(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_logitem nutrition_logitem_plan_id_4f8488c2_fk_nutrition; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_logitem
    ADD CONSTRAINT nutrition_logitem_plan_id_4f8488c2_fk_nutrition FOREIGN KEY (plan_id) REFERENCES public.nutrition_nutritionplan(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_logitem nutrition_logitem_weight_unit_id_a35d1180_fk_nutrition; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_logitem
    ADD CONSTRAINT nutrition_logitem_weight_unit_id_a35d1180_fk_nutrition FOREIGN KEY (weight_unit_id) REFERENCES public.nutrition_ingredientweightunit(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_meal nutrition_meal_plan_id_bd672c4d_fk_nutrition_nutritionplan_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_meal
    ADD CONSTRAINT nutrition_meal_plan_id_bd672c4d_fk_nutrition_nutritionplan_id FOREIGN KEY (plan_id) REFERENCES public.nutrition_nutritionplan(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_mealitem nutrition_mealitem_ingredient_id_9a9bceab_fk_nutrition; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_mealitem
    ADD CONSTRAINT nutrition_mealitem_ingredient_id_9a9bceab_fk_nutrition FOREIGN KEY (ingredient_id) REFERENCES public.nutrition_ingredient(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_mealitem nutrition_mealitem_meal_id_6bb23edc_fk_nutrition_meal_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_mealitem
    ADD CONSTRAINT nutrition_mealitem_meal_id_6bb23edc_fk_nutrition_meal_id FOREIGN KEY (meal_id) REFERENCES public.nutrition_meal(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_mealitem nutrition_mealitem_weight_unit_id_6130b1e9_fk_nutrition; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_mealitem
    ADD CONSTRAINT nutrition_mealitem_weight_unit_id_6130b1e9_fk_nutrition FOREIGN KEY (weight_unit_id) REFERENCES public.nutrition_ingredientweightunit(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_nutritionplan nutrition_nutritionp_language_id_38c4966c_fk_core_lang; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_nutritionplan
    ADD CONSTRAINT nutrition_nutritionp_language_id_38c4966c_fk_core_lang FOREIGN KEY (language_id) REFERENCES public.core_language(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_nutritionplan nutrition_nutritionplan_user_id_ea6367cd_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_nutritionplan
    ADD CONSTRAINT nutrition_nutritionplan_user_id_ea6367cd_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_weightunit nutrition_weightunit_language_id_40d084b4_fk_core_language_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_weightunit
    ADD CONSTRAINT nutrition_weightunit_language_id_40d084b4_fk_core_language_id FOREIGN KEY (language_id) REFERENCES public.core_language(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: weight_weightentry weight_weightentry_user_id_29fb3d1e_fk_auth_user_id; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.weight_weightentry
    ADD CONSTRAINT weight_weightentry_user_id_29fb3d1e_fk_auth_user_id FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- PostgreSQL database dump complete
--

RESET ALL;
