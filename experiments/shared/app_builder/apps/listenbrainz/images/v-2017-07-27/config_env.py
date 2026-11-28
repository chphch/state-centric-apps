

# ── Appended to the tag's config.py.sample by lb_env.py's build ────────────────────────────────────────────────────
# Where this environment's services are, read from the container's environment (lb_env.py app_env). The release
# keeps its PostgreSQL state in two databases (listenbrainz, messybrainz); here both are one database owned by one
# role, as a port builds its app state inside one database. Their tables do not share a name. Listens are kept in
# InfluxDB, not PostgreSQL, as the release does.
import os as _os

_DB = "postgresql://listenbrainz:{}@{}:5432/{}".format(
    _os.environ["LB_DB_PASSWORD"], _os.environ["LB_DB_HOST"], _os.environ["LB_DB_NAME"])
SQLALCHEMY_DATABASE_URI = MESSYBRAINZ_SQLALCHEMY_DATABASE_URI = _DB
# The admin address serves only --create-db and --force, which lb_env.py does not use: the database and its
# extensions are made by lb_env.py as the server's superuser.
POSTGRES_ADMIN_URI = _DB
REDIS_HOST = _os.environ["LB_REDIS_HOST"]
RABBITMQ_HOST = _os.environ["LB_RABBITMQ_HOST"]
INFLUX_HOST = _os.environ["LB_INFLUX_HOST"]
# The InfluxDB database follows the PostgreSQL one (lb_env.py serve): a twin run's copy has its own of both.
INFLUX_DB_NAME = _os.environ.get("LB_INFLUX_DB") or _os.environ["LB_DB_NAME"]
SECRET_KEY = _os.environ["LB_SECRET_KEY"]
# The pages' LESS is compiled on request with node when this is True; the API does not use the pages.
COMPILE_LESS = False
# Nothing the app calls may leave this machine: the addresses of other services point at a closed local port.
LASTFM_API_URL = "http://127.0.0.1:9/"
ALPHA_URL = BETA_URL = "http://127.0.0.1:9"
WRITE_TO_BIGQUERY = False
