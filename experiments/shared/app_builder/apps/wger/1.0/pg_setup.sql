-- wger 1.0 on PostgreSQL 16: the tables its own steps make, with no rows (pg_dump --schema-only of the
-- database wger_env.py up makes), owned by the app's database role wger_owner.
-- Made by apps/wger/1.0/pg_env.py dump; rebuild with `pg_env.py up` then `pg_env.py dump`. Step 2 of a port runs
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
    name character varying(80) NOT NULL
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
    name character varying(50) NOT NULL,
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
    username character varying(30) NOT NULL,
    first_name character varying(30) NOT NULL,
    last_name character varying(30) NOT NULL,
    email character varying(75) NOT NULL,
    password character varying(128) NOT NULL,
    is_staff boolean NOT NULL,
    is_active boolean NOT NULL,
    is_superuser boolean NOT NULL,
    last_login timestamp with time zone NOT NULL,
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
-- Name: django_admin_log; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.django_admin_log (
    id integer NOT NULL,
    action_time timestamp with time zone NOT NULL,
    user_id integer NOT NULL,
    content_type_id integer,
    object_id text,
    object_repr character varying(200) NOT NULL,
    action_flag smallint NOT NULL,
    change_message text NOT NULL,
    CONSTRAINT django_admin_log_action_flag_check CHECK ((action_flag >= 0))
);


ALTER TABLE public.django_admin_log OWNER TO wger_owner;

--
-- Name: django_admin_log_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.django_admin_log_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.django_admin_log_id_seq OWNER TO wger_owner;

--
-- Name: django_admin_log_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.django_admin_log_id_seq OWNED BY public.django_admin_log.id;


--
-- Name: django_content_type; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.django_content_type (
    id integer NOT NULL,
    name character varying(100) NOT NULL,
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
-- Name: exercises_exercise; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_exercise (
    id integer NOT NULL,
    category_id integer NOT NULL,
    description text NOT NULL,
    name character varying(200) NOT NULL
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
-- Name: exercises_exercise_muscles; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_exercise_muscles (
    id integer NOT NULL,
    exercise_id integer NOT NULL,
    muscle_id integer NOT NULL
);


ALTER TABLE public.exercises_exercise_muscles OWNER TO wger_owner;

--
-- Name: exercises_exercise_muscles_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.exercises_exercise_muscles_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.exercises_exercise_muscles_id_seq OWNER TO wger_owner;

--
-- Name: exercises_exercise_muscles_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.exercises_exercise_muscles_id_seq OWNED BY public.exercises_exercise_muscles.id;


--
-- Name: exercises_exercisecategory; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_exercisecategory (
    id integer NOT NULL,
    name character varying(100) NOT NULL,
    language_id integer NOT NULL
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
    exercise_id integer NOT NULL,
    comment character varying(200) NOT NULL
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
-- Name: exercises_language; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.exercises_language (
    id integer NOT NULL,
    short_name character varying(2) NOT NULL,
    full_name character varying(30) NOT NULL
);


ALTER TABLE public.exercises_language OWNER TO wger_owner;

--
-- Name: exercises_language_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.exercises_language_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.exercises_language_id_seq OWNER TO wger_owner;

--
-- Name: exercises_language_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.exercises_language_id_seq OWNED BY public.exercises_language.id;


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
-- Name: manager_day; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_day (
    id integer NOT NULL,
    training_id integer NOT NULL,
    description character varying(100) NOT NULL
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
-- Name: manager_daysofweek; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_daysofweek (
    id integer NOT NULL,
    day_of_week character varying(9) NOT NULL
);


ALTER TABLE public.manager_daysofweek OWNER TO wger_owner;

--
-- Name: manager_daysofweek_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.manager_daysofweek_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.manager_daysofweek_id_seq OWNER TO wger_owner;

--
-- Name: manager_daysofweek_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.manager_daysofweek_id_seq OWNED BY public.manager_daysofweek.id;


--
-- Name: manager_set; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_set (
    id integer NOT NULL,
    exerciseday_id integer NOT NULL,
    "order" integer,
    sets integer NOT NULL
);


ALTER TABLE public.manager_set OWNER TO wger_owner;

--
-- Name: manager_set_exercises; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_set_exercises (
    id integer NOT NULL,
    set_id integer NOT NULL,
    exercise_id integer NOT NULL
);


ALTER TABLE public.manager_set_exercises OWNER TO wger_owner;

--
-- Name: manager_set_exercises_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.manager_set_exercises_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.manager_set_exercises_id_seq OWNER TO wger_owner;

--
-- Name: manager_set_exercises_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.manager_set_exercises_id_seq OWNED BY public.manager_set_exercises.id;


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
    set_id integer NOT NULL,
    exercise_id integer NOT NULL,
    reps integer NOT NULL,
    "order" integer NOT NULL,
    comment character varying(100) NOT NULL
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
-- Name: manager_trainingschedule; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_trainingschedule (
    id integer NOT NULL,
    creation_date date NOT NULL,
    comment text NOT NULL,
    user_id integer NOT NULL
);


ALTER TABLE public.manager_trainingschedule OWNER TO wger_owner;

--
-- Name: manager_trainingschedule_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.manager_trainingschedule_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.manager_trainingschedule_id_seq OWNER TO wger_owner;

--
-- Name: manager_trainingschedule_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.manager_trainingschedule_id_seq OWNED BY public.manager_trainingschedule.id;


--
-- Name: manager_userprofile; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.manager_userprofile (
    id integer NOT NULL,
    user_id integer NOT NULL,
    show_comments boolean NOT NULL,
    show_english_ingredients boolean NOT NULL
);


ALTER TABLE public.manager_userprofile OWNER TO wger_owner;

--
-- Name: manager_userprofile_id_seq; Type: SEQUENCE; Schema: public; Owner: wger_owner
--

CREATE SEQUENCE public.manager_userprofile_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


ALTER SEQUENCE public.manager_userprofile_id_seq OWNER TO wger_owner;

--
-- Name: manager_userprofile_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: wger_owner
--

ALTER SEQUENCE public.manager_userprofile_id_seq OWNED BY public.manager_userprofile.id;


--
-- Name: nutrition_ingredient; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.nutrition_ingredient (
    id integer NOT NULL,
    language_id integer NOT NULL,
    name character varying(200) NOT NULL,
    energy integer NOT NULL,
    protein double precision NOT NULL,
    carbohydrates double precision NOT NULL,
    carbohydrates_sugar double precision,
    fat double precision NOT NULL,
    fat_saturated double precision,
    fibres double precision,
    sodium double precision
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
-- Name: nutrition_meal; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.nutrition_meal (
    id integer NOT NULL,
    plan_id integer NOT NULL,
    "order" integer NOT NULL,
    "time" time without time zone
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
    meal_id integer NOT NULL,
    "order" integer NOT NULL,
    amount_gramm integer NOT NULL,
    ingredient_id integer NOT NULL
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
    user_id integer NOT NULL,
    language_id integer NOT NULL,
    creation_date date NOT NULL,
    description text NOT NULL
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
-- Name: weight_weightentry; Type: TABLE; Schema: public; Owner: wger_owner
--

CREATE TABLE public.weight_weightentry (
    id integer NOT NULL,
    creation_date date NOT NULL,
    weight double precision NOT NULL,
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
-- Name: django_admin_log id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_admin_log ALTER COLUMN id SET DEFAULT nextval('public.django_admin_log_id_seq'::regclass);


--
-- Name: django_content_type id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_content_type ALTER COLUMN id SET DEFAULT nextval('public.django_content_type_id_seq'::regclass);


--
-- Name: django_site id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_site ALTER COLUMN id SET DEFAULT nextval('public.django_site_id_seq'::regclass);


--
-- Name: exercises_exercise id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercise ALTER COLUMN id SET DEFAULT nextval('public.exercises_exercise_id_seq'::regclass);


--
-- Name: exercises_exercise_muscles id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercise_muscles ALTER COLUMN id SET DEFAULT nextval('public.exercises_exercise_muscles_id_seq'::regclass);


--
-- Name: exercises_exercisecategory id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisecategory ALTER COLUMN id SET DEFAULT nextval('public.exercises_exercisecategory_id_seq'::regclass);


--
-- Name: exercises_exercisecomment id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisecomment ALTER COLUMN id SET DEFAULT nextval('public.exercises_exercisecomment_id_seq'::regclass);


--
-- Name: exercises_language id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_language ALTER COLUMN id SET DEFAULT nextval('public.exercises_language_id_seq'::regclass);


--
-- Name: exercises_muscle id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_muscle ALTER COLUMN id SET DEFAULT nextval('public.exercises_muscle_id_seq'::regclass);


--
-- Name: manager_day id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_day ALTER COLUMN id SET DEFAULT nextval('public.manager_day_id_seq'::regclass);


--
-- Name: manager_day_day id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_day_day ALTER COLUMN id SET DEFAULT nextval('public.manager_day_day_id_seq'::regclass);


--
-- Name: manager_daysofweek id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_daysofweek ALTER COLUMN id SET DEFAULT nextval('public.manager_daysofweek_id_seq'::regclass);


--
-- Name: manager_set id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_set ALTER COLUMN id SET DEFAULT nextval('public.manager_set_id_seq'::regclass);


--
-- Name: manager_set_exercises id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_set_exercises ALTER COLUMN id SET DEFAULT nextval('public.manager_set_exercises_id_seq'::regclass);


--
-- Name: manager_setting id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_setting ALTER COLUMN id SET DEFAULT nextval('public.manager_setting_id_seq'::regclass);


--
-- Name: manager_trainingschedule id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_trainingschedule ALTER COLUMN id SET DEFAULT nextval('public.manager_trainingschedule_id_seq'::regclass);


--
-- Name: manager_userprofile id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_userprofile ALTER COLUMN id SET DEFAULT nextval('public.manager_userprofile_id_seq'::regclass);


--
-- Name: nutrition_ingredient id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_ingredient ALTER COLUMN id SET DEFAULT nextval('public.nutrition_ingredient_id_seq'::regclass);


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
-- Name: weight_weightentry id; Type: DEFAULT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.weight_weightentry ALTER COLUMN id SET DEFAULT nextval('public.weight_weightentry_id_seq'::regclass);


--
-- Name: auth_group auth_group_name_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_group
    ADD CONSTRAINT auth_group_name_key UNIQUE (name);


--
-- Name: auth_group_permissions auth_group_permissions_group_id_permission_id_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT auth_group_permissions_group_id_permission_id_key UNIQUE (group_id, permission_id);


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
-- Name: auth_permission auth_permission_content_type_id_codename_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_permission
    ADD CONSTRAINT auth_permission_content_type_id_codename_key UNIQUE (content_type_id, codename);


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
-- Name: auth_user_groups auth_user_groups_user_id_group_id_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_groups
    ADD CONSTRAINT auth_user_groups_user_id_group_id_key UNIQUE (user_id, group_id);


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
-- Name: auth_user_user_permissions auth_user_user_permissions_user_id_permission_id_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_user_permissions
    ADD CONSTRAINT auth_user_user_permissions_user_id_permission_id_key UNIQUE (user_id, permission_id);


--
-- Name: auth_user auth_user_username_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user
    ADD CONSTRAINT auth_user_username_key UNIQUE (username);


--
-- Name: django_admin_log django_admin_log_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_admin_log
    ADD CONSTRAINT django_admin_log_pkey PRIMARY KEY (id);


--
-- Name: django_content_type django_content_type_app_label_model_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_content_type
    ADD CONSTRAINT django_content_type_app_label_model_key UNIQUE (app_label, model);


--
-- Name: django_content_type django_content_type_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_content_type
    ADD CONSTRAINT django_content_type_pkey PRIMARY KEY (id);


--
-- Name: django_session django_session_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_session
    ADD CONSTRAINT django_session_pkey PRIMARY KEY (session_key);


--
-- Name: django_site django_site_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_site
    ADD CONSTRAINT django_site_pkey PRIMARY KEY (id);


--
-- Name: exercises_exercise_muscles exercises_exercise_muscles_exercise_id_muscle_id_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercise_muscles
    ADD CONSTRAINT exercises_exercise_muscles_exercise_id_muscle_id_key UNIQUE (exercise_id, muscle_id);


--
-- Name: exercises_exercise_muscles exercises_exercise_muscles_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercise_muscles
    ADD CONSTRAINT exercises_exercise_muscles_pkey PRIMARY KEY (id);


--
-- Name: exercises_exercise exercises_exercise_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercise
    ADD CONSTRAINT exercises_exercise_pkey PRIMARY KEY (id);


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
-- Name: exercises_language exercises_language_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_language
    ADD CONSTRAINT exercises_language_pkey PRIMARY KEY (id);


--
-- Name: exercises_muscle exercises_muscle_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_muscle
    ADD CONSTRAINT exercises_muscle_pkey PRIMARY KEY (id);


--
-- Name: manager_day_day manager_day_day_day_id_daysofweek_id_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_day_day
    ADD CONSTRAINT manager_day_day_day_id_daysofweek_id_key UNIQUE (day_id, daysofweek_id);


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
-- Name: manager_daysofweek manager_daysofweek_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_daysofweek
    ADD CONSTRAINT manager_daysofweek_pkey PRIMARY KEY (id);


--
-- Name: manager_set_exercises manager_set_exercises_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_set_exercises
    ADD CONSTRAINT manager_set_exercises_pkey PRIMARY KEY (id);


--
-- Name: manager_set_exercises manager_set_exercises_set_id_exercise_id_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_set_exercises
    ADD CONSTRAINT manager_set_exercises_set_id_exercise_id_key UNIQUE (set_id, exercise_id);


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
-- Name: manager_trainingschedule manager_trainingschedule_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_trainingschedule
    ADD CONSTRAINT manager_trainingschedule_pkey PRIMARY KEY (id);


--
-- Name: manager_userprofile manager_userprofile_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_userprofile
    ADD CONSTRAINT manager_userprofile_pkey PRIMARY KEY (id);


--
-- Name: manager_userprofile manager_userprofile_user_id_key; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_userprofile
    ADD CONSTRAINT manager_userprofile_user_id_key UNIQUE (user_id);


--
-- Name: nutrition_ingredient nutrition_ingredient_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_ingredient
    ADD CONSTRAINT nutrition_ingredient_pkey PRIMARY KEY (id);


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
-- Name: weight_weightentry weight_weightentry_pkey; Type: CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.weight_weightentry
    ADD CONSTRAINT weight_weightentry_pkey PRIMARY KEY (id);


--
-- Name: auth_group_permissions_group_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_group_permissions_group_id ON public.auth_group_permissions USING btree (group_id);


--
-- Name: auth_group_permissions_permission_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_group_permissions_permission_id ON public.auth_group_permissions USING btree (permission_id);


--
-- Name: auth_permission_content_type_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_permission_content_type_id ON public.auth_permission USING btree (content_type_id);


--
-- Name: auth_user_groups_group_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_user_groups_group_id ON public.auth_user_groups USING btree (group_id);


--
-- Name: auth_user_groups_user_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_user_groups_user_id ON public.auth_user_groups USING btree (user_id);


--
-- Name: auth_user_user_permissions_permission_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_user_user_permissions_permission_id ON public.auth_user_user_permissions USING btree (permission_id);


--
-- Name: auth_user_user_permissions_user_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX auth_user_user_permissions_user_id ON public.auth_user_user_permissions USING btree (user_id);


--
-- Name: django_admin_log_content_type_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX django_admin_log_content_type_id ON public.django_admin_log USING btree (content_type_id);


--
-- Name: django_admin_log_user_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX django_admin_log_user_id ON public.django_admin_log USING btree (user_id);


--
-- Name: django_session_expire_date; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX django_session_expire_date ON public.django_session USING btree (expire_date);


--
-- Name: exercises_exercise_category_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercise_category_id ON public.exercises_exercise USING btree (category_id);


--
-- Name: exercises_exercise_muscles_exercise_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercise_muscles_exercise_id ON public.exercises_exercise_muscles USING btree (exercise_id);


--
-- Name: exercises_exercise_muscles_muscle_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercise_muscles_muscle_id ON public.exercises_exercise_muscles USING btree (muscle_id);


--
-- Name: exercises_exercisecategory_language_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercisecategory_language_id ON public.exercises_exercisecategory USING btree (language_id);


--
-- Name: exercises_exercisecomment_exercise_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX exercises_exercisecomment_exercise_id ON public.exercises_exercisecomment USING btree (exercise_id);


--
-- Name: manager_day_day_day_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_day_day_day_id ON public.manager_day_day USING btree (day_id);


--
-- Name: manager_day_day_daysofweek_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_day_day_daysofweek_id ON public.manager_day_day USING btree (daysofweek_id);


--
-- Name: manager_day_training_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_day_training_id ON public.manager_day USING btree (training_id);


--
-- Name: manager_set_exerciseday_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_set_exerciseday_id ON public.manager_set USING btree (exerciseday_id);


--
-- Name: manager_set_exercises_exercise_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_set_exercises_exercise_id ON public.manager_set_exercises USING btree (exercise_id);


--
-- Name: manager_set_exercises_set_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_set_exercises_set_id ON public.manager_set_exercises USING btree (set_id);


--
-- Name: manager_setting_exercise_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_setting_exercise_id ON public.manager_setting USING btree (exercise_id);


--
-- Name: manager_setting_set_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_setting_set_id ON public.manager_setting USING btree (set_id);


--
-- Name: manager_trainingschedule_user_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX manager_trainingschedule_user_id ON public.manager_trainingschedule USING btree (user_id);


--
-- Name: nutrition_ingredient_language_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_ingredient_language_id ON public.nutrition_ingredient USING btree (language_id);


--
-- Name: nutrition_meal_plan_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_meal_plan_id ON public.nutrition_meal USING btree (plan_id);


--
-- Name: nutrition_mealitem_ingredient_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_mealitem_ingredient_id ON public.nutrition_mealitem USING btree (ingredient_id);


--
-- Name: nutrition_mealitem_meal_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_mealitem_meal_id ON public.nutrition_mealitem USING btree (meal_id);


--
-- Name: nutrition_nutritionplan_language_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_nutritionplan_language_id ON public.nutrition_nutritionplan USING btree (language_id);


--
-- Name: nutrition_nutritionplan_user_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX nutrition_nutritionplan_user_id ON public.nutrition_nutritionplan USING btree (user_id);


--
-- Name: weight_weightentry_user_id; Type: INDEX; Schema: public; Owner: wger_owner
--

CREATE INDEX weight_weightentry_user_id ON public.weight_weightentry USING btree (user_id);


--
-- Name: auth_group_permissions auth_group_permissions_permission_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT auth_group_permissions_permission_id_fkey FOREIGN KEY (permission_id) REFERENCES public.auth_permission(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_user_groups auth_user_groups_group_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_groups
    ADD CONSTRAINT auth_user_groups_group_id_fkey FOREIGN KEY (group_id) REFERENCES public.auth_group(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_user_user_permissions auth_user_user_permissions_permission_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_user_permissions
    ADD CONSTRAINT auth_user_user_permissions_permission_id_fkey FOREIGN KEY (permission_id) REFERENCES public.auth_permission(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_permission content_type_id_refs_id_728de91f; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_permission
    ADD CONSTRAINT content_type_id_refs_id_728de91f FOREIGN KEY (content_type_id) REFERENCES public.django_content_type(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_day_day day_id_refs_id_e3b200fe; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_day_day
    ADD CONSTRAINT day_id_refs_id_e3b200fe FOREIGN KEY (day_id) REFERENCES public.manager_day(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: django_admin_log django_admin_log_content_type_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_admin_log
    ADD CONSTRAINT django_admin_log_content_type_id_fkey FOREIGN KEY (content_type_id) REFERENCES public.django_content_type(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: django_admin_log django_admin_log_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.django_admin_log
    ADD CONSTRAINT django_admin_log_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercise_muscles exercise_id_refs_id_22ac475a; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercise_muscles
    ADD CONSTRAINT exercise_id_refs_id_22ac475a FOREIGN KEY (exercise_id) REFERENCES public.exercises_exercise(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_setting exercise_id_refs_id_4352a518; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_setting
    ADD CONSTRAINT exercise_id_refs_id_4352a518 FOREIGN KEY (exercise_id) REFERENCES public.exercises_exercise(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_set_exercises exercise_id_refs_id_b5a64c1e; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_set_exercises
    ADD CONSTRAINT exercise_id_refs_id_b5a64c1e FOREIGN KEY (exercise_id) REFERENCES public.exercises_exercise(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercise exercises_exercise_category_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercise
    ADD CONSTRAINT exercises_exercise_category_id_fkey FOREIGN KEY (category_id) REFERENCES public.exercises_exercisecategory(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercise_muscles exercises_exercise_muscles_muscle_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercise_muscles
    ADD CONSTRAINT exercises_exercise_muscles_muscle_id_fkey FOREIGN KEY (muscle_id) REFERENCES public.exercises_muscle(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercisecategory exercises_exercisecategory_language_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisecategory
    ADD CONSTRAINT exercises_exercisecategory_language_id_fkey FOREIGN KEY (language_id) REFERENCES public.exercises_language(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: exercises_exercisecomment exercises_exercisecomment_exercise_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.exercises_exercisecomment
    ADD CONSTRAINT exercises_exercisecomment_exercise_id_fkey FOREIGN KEY (exercise_id) REFERENCES public.exercises_exercise(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_group_permissions group_id_refs_id_3cea63fe; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_group_permissions
    ADD CONSTRAINT group_id_refs_id_3cea63fe FOREIGN KEY (group_id) REFERENCES public.auth_group(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_day_day manager_day_day_daysofweek_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_day_day
    ADD CONSTRAINT manager_day_day_daysofweek_id_fkey FOREIGN KEY (daysofweek_id) REFERENCES public.manager_daysofweek(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_day manager_day_training_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_day
    ADD CONSTRAINT manager_day_training_id_fkey FOREIGN KEY (training_id) REFERENCES public.manager_trainingschedule(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_set manager_set_exerciseday_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_set
    ADD CONSTRAINT manager_set_exerciseday_id_fkey FOREIGN KEY (exerciseday_id) REFERENCES public.manager_day(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_setting manager_setting_set_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_setting
    ADD CONSTRAINT manager_setting_set_id_fkey FOREIGN KEY (set_id) REFERENCES public.manager_set(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_trainingschedule manager_trainingschedule_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_trainingschedule
    ADD CONSTRAINT manager_trainingschedule_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_userprofile manager_userprofile_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_userprofile
    ADD CONSTRAINT manager_userprofile_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_ingredient nutrition_ingredient_language_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_ingredient
    ADD CONSTRAINT nutrition_ingredient_language_id_fkey FOREIGN KEY (language_id) REFERENCES public.exercises_language(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_meal nutrition_meal_plan_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_meal
    ADD CONSTRAINT nutrition_meal_plan_id_fkey FOREIGN KEY (plan_id) REFERENCES public.nutrition_nutritionplan(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_mealitem nutrition_mealitem_ingredient_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_mealitem
    ADD CONSTRAINT nutrition_mealitem_ingredient_id_fkey FOREIGN KEY (ingredient_id) REFERENCES public.nutrition_ingredient(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_mealitem nutrition_mealitem_meal_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_mealitem
    ADD CONSTRAINT nutrition_mealitem_meal_id_fkey FOREIGN KEY (meal_id) REFERENCES public.nutrition_meal(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_nutritionplan nutrition_nutritionplan_language_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_nutritionplan
    ADD CONSTRAINT nutrition_nutritionplan_language_id_fkey FOREIGN KEY (language_id) REFERENCES public.exercises_language(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: nutrition_nutritionplan nutrition_nutritionplan_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.nutrition_nutritionplan
    ADD CONSTRAINT nutrition_nutritionplan_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: manager_set_exercises set_id_refs_id_707c5909; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.manager_set_exercises
    ADD CONSTRAINT set_id_refs_id_707c5909 FOREIGN KEY (set_id) REFERENCES public.manager_set(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_user_groups user_id_refs_id_831107f1; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_groups
    ADD CONSTRAINT user_id_refs_id_831107f1 FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: auth_user_user_permissions user_id_refs_id_f2045483; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.auth_user_user_permissions
    ADD CONSTRAINT user_id_refs_id_f2045483 FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- Name: weight_weightentry weight_weightentry_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: wger_owner
--

ALTER TABLE ONLY public.weight_weightentry
    ADD CONSTRAINT weight_weightentry_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.auth_user(id) DEFERRABLE INITIALLY DEFERRED;


--
-- PostgreSQL database dump complete
--

RESET ALL;
