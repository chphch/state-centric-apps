

# ── Appended to the tag's config.py.sample by lb_env.py's build ────────────────────────────────────────────────────
# Where this environment's services are, read from the container's environment (lb_env.py app_env). The release
# keeps its state in three databases (listenbrainz, listenbrainz_ts, messybrainz); here all three are one database
# owned by one role, as a port builds its app state inside one database. Their tables, types and schemas do not
# share a name, so the release's own init_db, init_msb_db and init_ts_db make them side by side.
import os as _os

_DB = "postgresql://listenbrainz:{}@{}:5432/{}".format(
    _os.environ["LB_DB_PASSWORD"], _os.environ["LB_DB_HOST"], _os.environ["LB_DB_NAME"])
SQLALCHEMY_DATABASE_URI = SQLALCHEMY_TIMESCALE_URI = MESSYBRAINZ_SQLALCHEMY_DATABASE_URI = _DB
# The admin addresses serve only --create-db and --force, which lb_env.py does not use: the database and its
# extensions are made by lb_env.py as the server's superuser.
POSTGRES_ADMIN_URI = POSTGRES_ADMIN_LB_URI = _DB
TIMESCALE_ADMIN_URI = TIMESCALE_ADMIN_LB_URI = _DB
MESSYBRAINZ_ADMIN_URI = MESSYBRAINZ_ADMIN_MSB_URI = _DB
SQLALCHEMY_BINDS = {"timescale": _DB}
REDIS_HOST = _os.environ["LB_REDIS_HOST"]
RABBITMQ_HOST = _os.environ["LB_RABBITMQ_HOST"]
SECRET_KEY = _os.environ["LB_SECRET_KEY"]
# Production behaviour (the sample's comment: "set to False in production mode"); TESTING stays True, which the
# release's mail module reads as "send no mail".
DEBUG = False
TESTING = True
# Nothing the app calls may leave this machine: the addresses of other services point at a closed local port.
API_URL = SERVER_ROOT_URL = "http://127.0.0.1:9"
LASTFM_PROXY_URL = WEBSOCKETS_SERVER_URL = "http://127.0.0.1:9"
LISTENBRAINZ_LABS_API_URL = MUSICBRAINZ_OAUTH_URL = "http://127.0.0.1:9"
LASTFM_API_URL = LIBREFM_API_URL = "http://127.0.0.1:9/"
TYPESENSE_HOST = "127.0.0.1"
TYPESENSE_PORT = 9
SMTP_SERVER = "127.0.0.1"
SMTP_PORT = 9
