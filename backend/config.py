import os
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, quote_plus
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
if os.path.basename(BASE_DIR).lower() == 'backend':
    PROJECT_ROOT = os.path.dirname(BASE_DIR)
else:
    PROJECT_ROOT = BASE_DIR

CA_FILE = os.path.join(BASE_DIR, "ca.pem")


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-community-energy-2026')
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # MySQL connection parameters
    MYSQL_USER = os.environ.get('MYSQL_USER', 'root')
    MYSQL_PASSWORD = os.environ.get('MYSQL_PASSWORD', '')
    MYSQL_HOST = os.environ.get('MYSQL_HOST', 'localhost')
    MYSQL_PORT = os.environ.get('MYSQL_PORT', '3306')
    MYSQL_DB = os.environ.get('MYSQL_DB', 'community_renewable_energy')

    @classmethod
    def get_database_uri(cls):
        # 1. Direct explicit URI
        explicit_uri = os.environ.get('DATABASE_URI', '').strip()
        if explicit_uri:
            uri = explicit_uri
            if uri.startswith("mysql://"):
                uri = uri.replace("mysql://", "mysql+pymysql://", 1)
            if uri.startswith("mysql+pymysql://") and "aivencloud" in uri:
                if os.path.isfile(CA_FILE):
                    cls.SQLALCHEMY_ENGINE_OPTIONS = {
                        "connect_args": {"ssl": {"ca": CA_FILE}},
                        "pool_pre_ping": True,
                        "pool_recycle": 280
                    }
            return uri

        # 2. Try MySQL connection if parameters provided
        if cls.MYSQL_HOST:
            try:
                import pymysql
                port = int(cls.MYSQL_PORT) if str(cls.MYSQL_PORT).isdigit() else 3306
                conn = pymysql.connect(
                    host=cls.MYSQL_HOST,
                    user=cls.MYSQL_USER,
                    password=cls.MYSQL_PASSWORD,
                    port=port,
                    connect_timeout=1
                )
                with conn.cursor() as cursor:
                    cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{cls.MYSQL_DB}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
                conn.select_db(cls.MYSQL_DB)
                conn.close()
                pwd_part = f":{cls.MYSQL_PASSWORD}" if cls.MYSQL_PASSWORD else ""
                return f"mysql+pymysql://{cls.MYSQL_USER}{pwd_part}@{cls.MYSQL_HOST}:{cls.MYSQL_PORT}/{cls.MYSQL_DB}?charset=utf8mb4"
            except Exception as e:
                sqlite_path = os.path.join(PROJECT_ROOT, 'community_energy.db')
                print(f"[Database Notice] MySQL not active ({e}). Using SQLite fallback at: {sqlite_path}")

        # 3. Fallback to SQLite
        sqlite_path = os.path.join(PROJECT_ROOT, 'community_energy.db')
        if os.environ.get('VERCEL'):
            tmp_db = '/tmp/community_energy.db'
            if not os.path.exists(tmp_db) and os.path.exists(sqlite_path):
                import shutil
                try:
                    shutil.copy2(sqlite_path, tmp_db)
                except Exception:
                    pass
            if os.path.exists(tmp_db):
                sqlite_path = tmp_db
        return f"sqlite:///{sqlite_path}"


Config.SQLALCHEMY_DATABASE_URI = Config.get_database_uri()
