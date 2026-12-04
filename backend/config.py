import os
import shutil
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, quote_plus
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
if os.path.basename(BASE_DIR).lower() == 'backend':
    PROJECT_ROOT = os.path.dirname(BASE_DIR)
else:
    PROJECT_ROOT = BASE_DIR


def _find_ca_file():
    """Locate Aiven SSL CA certificate across root and backend directories."""
    candidates = [
        os.path.join(BASE_DIR, "ca.pem"),
        os.path.join(PROJECT_ROOT, "backend", "ca.pem"),
        os.path.join(PROJECT_ROOT, "ca.pem"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def _vercel_sqlite_uri():
    """Return a writable SQLite database URI on Vercel or local filesystem."""
    local_db = os.path.join(PROJECT_ROOT, "community_energy.db")
    if os.environ.get("VERCEL"):
        tmp_db = "/tmp/community_energy.db"
        if not os.path.exists(tmp_db) and os.path.exists(local_db):
            try:
                shutil.copy2(local_db, tmp_db)
            except Exception:
                pass
        return f"sqlite:///{tmp_db}"
    return f"sqlite:///{local_db}"


def _prepare_mysql_uri_and_options(uri):
    """Normalize MySQL URI, strip unsupported ssl-mode param, and configure SSL/pooling."""
    if uri.startswith("mysql://"):
        uri = uri.replace("mysql://", "mysql+pymysql://", 1)

    engine_options = {}
    if uri.startswith("mysql+pymysql://"):
        parts = urlsplit(uri)
        raw_query = parse_qsl(parts.query, keep_blank_values=True)
        has_ssl_mode = any(k.lower() == "ssl-mode" for k, _ in raw_query)
        filtered_query = [(k, v) for k, v in raw_query if k.lower() != "ssl-mode"]

        if not any(k.lower() == "charset" for k, _ in filtered_query):
            filtered_query.append(("charset", "utf8mb4"))

        uri = urlunsplit((
            parts.scheme,
            parts.netloc,
            parts.path,
            urlencode(filtered_query),
            parts.fragment,
        ))

        engine_options = {
            "pool_pre_ping": True,
            "pool_recycle": 280,
        }

        host_lower = (parts.hostname or "").lower()
        if has_ssl_mode or "aivencloud" in host_lower:
            ca_file = _find_ca_file()
            if ca_file:
                engine_options["connect_args"] = {"ssl": {"ca": ca_file}}
            else:
                engine_options["connect_args"] = {"ssl": {}}

    return uri, engine_options


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-community-energy-2026")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {}

    MYSQL_USER = os.environ.get("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.environ.get("MYSQL_PASSWORD", "")
    MYSQL_HOST = os.environ.get("MYSQL_HOST", "localhost")
    MYSQL_PORT = os.environ.get("MYSQL_PORT", "3306")
    MYSQL_DB = os.environ.get("MYSQL_DB", "community_renewable_energy")

    @classmethod
    def get_database_uri(cls):
        # 1. Explicit DATABASE_URI (Aiven MySQL / cloud DB / custom URI)
        explicit_uri = os.environ.get("DATABASE_URI", "").strip()
        if explicit_uri:
            uri, engine_options = _prepare_mysql_uri_and_options(explicit_uri)
            cls.SQLALCHEMY_ENGINE_OPTIONS = engine_options
            return uri

        # 2. Individual MYSQL_* parameters
        env_mysql_host = os.environ.get("MYSQL_HOST", "").strip()
        if env_mysql_host and not (os.environ.get("VERCEL") and env_mysql_host in ("localhost", "127.0.0.1")):
            encoded_pwd = quote_plus(cls.MYSQL_PASSWORD) if cls.MYSQL_PASSWORD else ""
            auth_part = f"{quote_plus(cls.MYSQL_USER)}:{encoded_pwd}" if cls.MYSQL_PASSWORD else quote_plus(cls.MYSQL_USER)
            mysql_uri = (
                f"mysql+pymysql://{auth_part}@{env_mysql_host}:{cls.MYSQL_PORT}/{cls.MYSQL_DB}?charset=utf8mb4"
            )

            # On Vercel with remote MYSQL_HOST, avoid blocking startup with extra test socket
            if os.environ.get("VERCEL"):
                uri, engine_options = _prepare_mysql_uri_and_options(mysql_uri)
                cls.SQLALCHEMY_ENGINE_OPTIONS = engine_options
                return uri

            try:
                import pymysql
                port = int(cls.MYSQL_PORT) if str(cls.MYSQL_PORT).isdigit() else 3306
                conn = pymysql.connect(
                    host=env_mysql_host,
                    user=cls.MYSQL_USER,
                    password=cls.MYSQL_PASSWORD,
                    port=port,
                    connect_timeout=1,
                )
                with conn.cursor() as cursor:
                    cursor.execute(
                        f"CREATE DATABASE IF NOT EXISTS `{cls.MYSQL_DB}` "
                        "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
                    )
                conn.select_db(cls.MYSQL_DB)
                conn.close()
                cls.SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 280}
                return mysql_uri
            except Exception as e:
                print(f"[Database Notice] MySQL not active ({e}). Using SQLite fallback.")

        # 3. Fallback to SQLite (always /tmp on Vercel)
        cls.SQLALCHEMY_ENGINE_OPTIONS = {}
        return _vercel_sqlite_uri()


Config.SQLALCHEMY_DATABASE_URI = Config.get_database_uri()
