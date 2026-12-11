"""
Django settings for mlarchive project.

Using django-environ
https://github.com/joke2k/django-environ
"""

import base64
import json
import os
import sys
import environ
from email.utils import getaddresses
from urllib.parse import urljoin
from csp.constants import SELF, UNSAFE_INLINE

from mlarchive import __version__, __release_hash__


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_DIR = os.path.dirname(os.path.dirname(BASE_DIR))


# default api keys for reference only
_default_api_keys = {
    '/api/v1/message/import/': [],
    '/api/v1/message/import-mbox/': [],
    '/api/v1/message/search/': [],
}
_api_keys_json_str = json.dumps(_default_api_keys)
_api_keys_b64_bytes = base64.b64encode(_api_keys_json_str.encode('utf-8'))
_api_keys_b64_string = _api_keys_b64_bytes.decode('utf-8')

env = environ.Env(
    # set casting, default value
    ADMINS=(list, []),
    ALLOWED_HOSTS=(list, ['*']),
    ANONYMOUS_EXPORT_LIMIT=(int, 100),
    CELERY_BROKER_URL=(str, 'amqp://'),
    CLOUDFLARE_AUTH_EMAIL=(str, ''),
    CLOUDFLARE_AUTH_KEY=(str, ''),
    CLOUDFLARE_ZONE_ID=(str, ''),
    DATA_UPLOAD_MAX_MEMORY_SIZE=(int, 90000000),
    DATA_ROOT=(str, '/data'),
    DATABASES_HOST=(str, ''),
    DATABASES_PORT=(str, ''),
    DATABASES_NAME=(str, 'mailarch'),
    DATABASES_USER=(str, 'mailarch'),
    DATABASES_PASSWORD=(str, ''),
    DATABASES_OPTS_JSON=(str, '{}'),
    DATABASES_CONN_MAX_AGE=(int, 300),
    DATABASES_CONN_HEALTH_CHECKS=(bool, True),
    BLOB_STORE_ENDPOINT_URL=(str, 'http://blobstore:9000'),
    BLOB_STORE_SECRET_KEY=(str, 'minio_pass'),
    BLOB_STORE_ACCESS_KEY=(str, 'minio_root'),
    # "standard" retry mode is used, which does exponential backoff with a base factor of 2
    # and a cap of 20.
    BLOB_STORE_CONNECT_TIMEOUT=(int, 10),  # seconds; boto3 default is 60
    BLOB_STORE_READ_TIMEOUT=(int, 10),  # seconds; boto3 default is 60
    BLOB_STORE_MAX_ATTEMPTS=(int, 5),  # boto3 default is 3 (for "standard" retry mode)
    BLOB_STORE_BUCKET_PREFIX=(str, ''),
    BLOB_STORE_ENABLE_PROFILING=(bool, False),
    BLOBDB_HOST=(str, 'blobdb'),
    BLOBDB_PORT=(str, '5432'),
    BLOBDB_NAME=(str, 'blobdb'),
    BLOBDB_USER=(str, 'mailarch'),
    BLOBDB_PASSWORD=(str, ''),
    BLOBDB_OPTS_JSON=(str, '{}'),
    BLOBDB_CONN_MAX_AGE=(int, 300),
    BLOBDB_CONN_HEALTH_CHECKS=(bool, True),
    BLOBDB_REPLICATION_ENABLED=(bool, True),
    DATATRACKER_API_BASE_URL=(str, ''),
    DATATRACKER_PERSON_ENDPOINT_API_KEY=(str, ''),
    DATATRACKER_EMAIL_RELATED_API_KEY=(str, ''),
    DEBUG=(bool, False),
    DEBUG_TOOLBAR_ON=(bool, False),
    ELASTICSEARCH_HOST=(str, '127.0.0.1'),
    ELASTICSEARCH_PASSWORD=(str, 'changeme'),
    ELASTICSEARCH_SIGNAL_PROCESSOR=(str, 'mlarchive.archive.signals.CelerySignalProcessor'),
    TYPESENSE_HOST=(str, '127.0.0.1'),
    TYPESENSE_PORT=(str, '8108'),
    TYPESENSE_PROTOCOL=(str, 'http'),
    TYPESENSE_API_KEY=(str, 'xyz'),
    EXPORT_LIMIT=(int, 5000),
    HTAUTH_PASSWD_FILENAME=(str, ''),
    INTERNAL_IPS=(list, []),
    LOG_DIR=(str, '/var/log/mail-archive'),
    LOG_HANDLERS=(list, ['mlarchive']),
    LOG_LEVEL=(str, 'INFO'),
    MAILARCHIVE_APP_API_KEYS_JSON_B64=(str, _api_keys_b64_string),
    MAILMAN_API_PASSWORD=(str, ''),
    MAILMAN_API_URL=(str, 'https://mailman-api.ietf.org/3.1'),
    MAILMAN_API_USER=(str, ''),
    MAILMAN_CF_ACCESS_CLIENT_ID=(str, ''),
    MAILMAN_CF_ACCESS_CLIENT_SECRET=(str, ''),
    MEMCACHED_SERVICE_HOST=(str, '127.0.0.1'),
    MEMCACHED_SERVICE_PORT=(str, '11211'),
    OIDC_OP_JWKS_ENDPOINT=(str, ''),
    OIDC_OP_AUTHORIZATION_ENDPOINT=(str, ''),
    OIDC_OP_TOKEN_ENDPOINT=(str, ''),
    OIDC_OP_USER_ENDPOINT=(str, ''),
    OIDC_OP_X_END_SESSION_ENDPOINT=(str, ''),
    OIDC_RP_CLIENT_ID=(str, ''),
    OIDC_RP_CLIENT_SECRET=(str, ''),
    OIDC_RP_SIGN_ALGO=(str, ''),
    OIDC_RP_SCOPES=(str, 'openid email profile'),
    SCOUT_MONITOR=(bool, False),
    SCOUT_KEY=(str, ''),
    SCOUT_NAME=(str, 'Mailarchive'),
    SECRET_KEY=(str, ''),
    SERVER_MODE=(str, 'development'),
    STATIC_URL=(str, '/static/'),
    STATIC_FRAG=(str, '/../../static/'),
    USING_CDN=(bool, False),
)

# reading .env file
environ.Env.read_env(os.path.join(ROOT_DIR, '.env'))


# -------------------------------------
# DJANGO SETTINGS
# -------------------------------------

DEBUG = env('DEBUG')
SERVER_MODE = env('SERVER_MODE')
SECRET_KEY = env('SECRET_KEY')
ADMINS = getaddresses(env('ADMINS'))
ALLOWED_HOSTS = env('ALLOWED_HOSTS')
DATA_UPLOAD_MAX_MEMORY_SIZE = env('DATA_UPLOAD_MAX_MEMORY_SIZE')

DATABASES = {
    'default': {
        'HOST': env("DATABASES_HOST"),
        'PORT': env("DATABASES_PORT"),
        'NAME': env("DATABASES_NAME"),
        'ENGINE': 'django.db.backends.postgresql',
        'USER': env("DATABASES_USER"),
        'PASSWORD': env("DATABASES_PASSWORD"),
        'CONN_MAX_AGE': env("DATABASES_CONN_MAX_AGE"),
        'CONN_HEALTH_CHECKS': env("DATABASES_CONN_HEALTH_CHECKS"),
        'OPTIONS': json.loads(env("DATABASES_OPTS_JSON")),
    },
    'blobdb': {
        'HOST': env("BLOBDB_HOST"),
        'PORT': env("BLOBDB_PORT"),
        'NAME': env("BLOBDB_NAME"),
        'ENGINE': 'django.db.backends.postgresql',
        'USER': env("BLOBDB_USER"),
        'PASSWORD': env("BLOBDB_PASSWORD"),
        'CONN_MAX_AGE': env("BLOBDB_CONN_MAX_AGE"),
        'CONN_HEALTH_CHECKS': env("BLOBDB_CONN_HEALTH_CHECKS"),
        'OPTIONS': json.loads(env("BLOBDB_OPTS_JSON")),
    }
}

SITE_ID = 1

# Timezone
USE_TZ = True
TIME_ZONE = 'UTC'

# Internationalization
# https://docs.djangoproject.com/en/2.2/topics/i18n/
LANGUAGE_CODE = 'en-us'
USE_I18N = False

DEFAULT_AUTO_FIELD = 'django.db.models.AutoField'

INTERNAL_IPS = env('INTERNAL_IPS')

INSTALLED_APPS = [
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.admin',
    'django.contrib.admindocs',
    'django.contrib.humanize',
    'django.contrib.sites',
    'django.contrib.sitemaps',
    # External apps
    'django_bootstrap5',
    'django_celery_beat',
    'mozilla_django_oidc',
    'rangefilter',
    # IETF apps
    'mlarchive.archive.apps.ArchiveConfig',
    'mlarchive.blobdb',
]


MIDDLEWARE = [
    'django.middleware.common.CommonMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'csp.middleware.CSPMiddleware',
    'mlarchive.middleware.JsonExceptionMiddleware',
]


TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [
            BASE_DIR + '/templates',
        ],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.contrib.auth.context_processors.auth',
                'django.template.context_processors.debug',
                'django.template.context_processors.i18n',
                'django.template.context_processors.media',
                'django.template.context_processors.static',
                'django.template.context_processors.tz',
                'django.contrib.messages.context_processors.messages',
                # custom
                'django.template.context_processors.request',
                'mlarchive.context_processors.server_mode',
                'mlarchive.context_processors.revision_info',
                'mlarchive.context_processors.static_mode_enabled',
            ],
        },
    },
]

MEDIA_ROOT = ''

MEDIA_URL = ''

ROOT_URLCONF = 'mlarchive.urls'

STATIC_URL = env('STATIC_URL').format(__version__)
if '{}' in env('STATIC_FRAG'):
    STATIC_FRAG = env('STATIC_FRAG').format(__version__)
else:
    STATIC_FRAG = env('STATIC_FRAG')

STATIC_ROOT = os.path.abspath(BASE_DIR + STATIC_FRAG)

# Additional locations of static files (in addition to each app's static/ dir)
STATICFILES_DIRS = (
    os.path.join(BASE_DIR, 'static'),
    os.path.join(BASE_DIR, 'externals/static'),
)

TEST_RUNNER = 'django.test.runner.DiscoverRunner'

DATABASE_ROUTERS = ["mlarchive.blobdb.routers.BlobdbStorageRouter"]

# -------------------------------------
# BLOBSTORE SETTINGS
# -------------------------------------

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    'ml-messages': {
        "BACKEND": "mlarchive.archive.storage.StoredObjectBlobdbStorage",
        "OPTIONS": {"bucket_name": 'ml-messages'},
    },
    'ml-messages-json': {
        "BACKEND": "mlarchive.archive.storage.StoredObjectBlobdbStorage",
        "OPTIONS": {"bucket_name": 'ml-messages-json'},
    },
    'ml-messages-private': {
        "BACKEND": "mlarchive.archive.storage.StoredObjectBlobdbStorage",
        "OPTIONS": {"bucket_name": 'ml-messages-private'},
    },
    'ml-messages-removed': {
        "BACKEND": "mlarchive.archive.storage.StoredObjectBlobdbStorage",
        "OPTIONS": {"bucket_name": 'ml-messages-removed'},
    },
    'ml-messages-incoming': {
        "BACKEND": "mlarchive.archive.storage.StoredObjectBlobdbStorage",
        "OPTIONS": {"bucket_name": 'ml-messages-incoming'},
    },
    'ml-messages-filtered': {
        "BACKEND": "mlarchive.archive.storage.StoredObjectBlobdbStorage",
        "OPTIONS": {"bucket_name": 'ml-messages-filtered'},
    },
    'ml-messages-dupes': {
        "BACKEND": "mlarchive.archive.storage.StoredObjectBlobdbStorage",
        "OPTIONS": {"bucket_name": 'ml-messages-dupes'},
    },
    'ml-messages-spam': {
        "BACKEND": "mlarchive.archive.storage.StoredObjectBlobdbStorage",
        "OPTIONS": {"bucket_name": 'ml-messages-spam'},
    },
    'ml-messages-failed': {
        "BACKEND": "mlarchive.archive.storage.StoredObjectBlobdbStorage",
        "OPTIONS": {"bucket_name": 'ml-messages-failed'},
    },
    'ml-templates': {
        "BACKEND": "mlarchive.archive.storage.StoredObjectBlobdbStorage",
        "OPTIONS": {"bucket_name": 'ml-templates'},
    },
    'ml-indexes': {
        "BACKEND": "mlarchive.archive.storage.StoredObjectBlobdbStorage",
        "OPTIONS": {"bucket_name": 'ml-indexes'},
    },
}

# Storages for artifacts stored as blobs
ARTIFACT_STORAGE_NAMES: list[str] = [
    "ml-messages",
    "ml-messages-json",
    "ml-messages-private",
    "ml-messages-removed",
    "ml-messages-incoming",
    "ml-messages-filtered",
    "ml-messages-dupes",
    "ml-messages-spam",
    "ml-messages-failed",
    "ml-templates",
    "ml-indexes",
]

ENABLE_BLOBSTORAGE = True
BLOBDB_DATABASE = 'blobdb'
BLOBDB_REPLICATION = {
    "ENABLED": env('BLOBDB_REPLICATION_ENABLED'),
    "DEST_STORAGE_PATTERN": "r2-{bucket}",
    "INCLUDE_BUCKETS": ARTIFACT_STORAGE_NAMES,
    "EXCLUDE_BUCKETS": [
        "ml-messages-private",
        "ml-messages-removed",
        "ml-messages-incoming",
        "ml-messages-filtered",
        "ml-messages-dupes",
        "ml-messages-failed",
        "ml-messages-spam",
        # The worker bundles its template at build time and does not read this bucket
        # from R2. Remove this entry when it does.
        "ml-templates"],
    "VERBOSE_LOGGING": True,
}

BLOB_STORE_ENDPOINT_URL = env('BLOB_STORE_ENDPOINT_URL')
BLOB_STORE_SECRET_KEY = env('BLOB_STORE_SECRET_KEY')
BLOB_STORE_ACCESS_KEY = env('BLOB_STORE_ACCESS_KEY')
BLOB_STORE_CONNECT_TIMEOUT = env('BLOB_STORE_CONNECT_TIMEOUT')
BLOB_STORE_READ_TIMEOUT = env('BLOB_STORE_READ_TIMEOUT')
BLOB_STORE_MAX_ATTEMPTS = env('BLOB_STORE_MAX_ATTEMPTS')
BLOB_STORE_BUCKET_PREFIX = env('BLOB_STORE_BUCKET_PREFIX')
BLOB_STORE_ENABLE_PROFILING = env('BLOB_STORE_ENABLE_PROFILING')

# -------------------------------------
# ELASTICSEARCH SETTINGS
# -------------------------------------

SEARCH_RESULTS_PER_PAGE = 40

ELASTICSEARCH_INDEX_NAME = 'mail-archive'
ELASTICSEARCH_SILENTLY_FAIL = True
ES_URL = 'http://{}:9200/'.format(env('ELASTICSEARCH_HOST'))
ELASTICSEARCH_CONNECTION = {
    'URL': ES_URL,
    'INDEX_NAME': 'mail-archive',
    'http_auth': ('elastic', env('ELASTICSEARCH_PASSWORD')),
}
ELASTICSEARCH_DEFAULT_OPERATOR = 'AND'
ELASTICSEARCH_RESULTS_PER_PAGE = 40
ELASTICSEARCH_SIGNAL_PROCESSOR = env('ELASTICSEARCH_SIGNAL_PROCESSOR')


"""
Elastic field mappings

 use text field for search and keyword fields for sorting, filter, aggregations
 id and url are multifields
 https://www.elastic.co/guide/en/elasticsearch/reference/current/multi-fields.html
"""

ELASTICSEARCH_INDEX_MAPPINGS = {
    'properties': {
        'base_subject': {'type': 'alias', 'path': 'subject_base'},
        'date': {'type': 'date'},
        'django_ct': {'type': 'keyword'},
        'django_id': {'type': 'long'},
        'email_list': {'type': 'keyword'},
        'email_list_exact': {'type': 'keyword'},
        'frm': {'type': 'text'},
        'frm_name': {'type': 'keyword'},
        'frm_name_exact': {'type': 'keyword'},
        'from': {'type': 'alias', 'path': 'frm'},
        'id': {'type': 'text', 'fields': {'keyword': {'type': 'keyword', 'ignore_above': 256}}},
        'msgid': {'type': 'keyword'},
        'spam_score': {'type': 'integer'},
        'subject': {'type': 'text'},
        'subject_base': {'type': 'keyword'},
        'text': {'type': 'text'},
        'thread_date': {'type': 'date'},
        'thread_depth': {'type': 'long'},
        'thread_id': {'type': 'long'},
        'thread_order': {'type': 'long'},
        'url': {'type': 'text', 'fields': {'keyword': {'type': 'keyword', 'ignore_above': 256}}}
    }
}

# -------------------------------------
# SEARCH BACKEND SETTINGS
# -------------------------------------

TYPESENSE_SCHEMA = {
    'name': 'mail-archive',
    'fields': [
        {'name': 'django_ct',    'type': 'string'},
        {'name': 'django_id',    'type': 'int64'},
        {'name': 'date',         'type': 'int64'},
        {'name': 'email_list',   'type': 'string', 'facet': True},
        {'name': 'frm',          'type': 'string'},
        {'name': 'frm_name',     'type': 'string', 'facet': True},
        {'name': 'msgid',        'type': 'string'},
        {'name': 'subject',      'type': 'string'},
        {'name': 'subject_base', 'type': 'string'},
        {'name': 'text',         'type': 'string'},
        {'name': 'thread_date',  'type': 'int64'},
        {'name': 'thread_depth', 'type': 'int32'},
        {'name': 'thread_id',    'type': 'int64'},
        {'name': 'thread_order', 'type': 'int64'},
        {'name': 'spam_score',   'type': 'int32'},
        {'name': 'url',          'type': 'string'},
    ],
    'default_sorting_field': 'thread_date',
}

SEARCH_BACKENDS = {
    'default': {
        'ENGINE': 'typesense',
        'URL': '{}://{}:{}'.format(
            env('TYPESENSE_PROTOCOL'),
            env('TYPESENSE_HOST'),
            env('TYPESENSE_PORT'),
        ),
        'API_KEY': env('TYPESENSE_API_KEY'),
        'SCHEMA': TYPESENSE_SCHEMA,
    },
}

# SECURITY SETTINGS
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Content security policy configuration (django-csp)
CONTENT_SECURITY_POLICY = {
    "DIRECTIVES": {
        "default-src": [SELF, UNSAFE_INLINE],
        "img-src": [
            SELF,
            "data:",
            "https://online.swagger.io",
            "https://validator.swagger.io",
            "https://cdn.datatables.net",
            "https://static.ietf.org"
        ],
        "font-src": [
            SELF,
            "data:",
            "https://fonts.googleapis.com",
            "https://fonts.gstatic.com",
            "https://static.ietf.org"
        ],
        "style-src": [
            SELF,
            UNSAFE_INLINE,
            "https://cdnjs.cloudflare.com",
            "https://cdn.jsdelivr.net",
            "https://cdn.datatables.net",
            "https://static.ietf.org"
        ],
        "script-src": [
            SELF,
            UNSAFE_INLINE,
            "https://cdnjs.cloudflare.com",
            "https://cdn.datatables.net",
            "https://static.ietf.org"
        ],
        "connect-src": [
            SELF,
            "https://cdnjs.cloudflare.com",
            "https://cdn.jsdelivr.net",
            "https://raw.githubusercontent.com",
            "https://static.ietf.org"
        ]
    }
}

# Referrer Policy (built-in since Django 3.0)
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'

# ARCHIVE SETTINGS
ARCHIVE_HOST_URL = 'https://mailarchive.ietf.org'
DATA_ROOT = env('DATA_ROOT')
ARCHIVE_DIR = os.path.join(DATA_ROOT, 'archive')
INCOMING_DAYS_TO_KEEP = 90
ARCHIVE_MBOX_DIR = os.path.join(DATA_ROOT, 'archive_mbox')
CONSOLE_STATS_FILE = os.path.join(DATA_ROOT, 'log', 'console.json')

# maximum number of messages a non-superuser can export
EXPORT_LIMIT = env('EXPORT_LIMIT')
# maximum number of messages a non-authenticated user can export
ANONYMOUS_EXPORT_LIMIT = env('ANONYMOUS_EXPORT_LIMIT')
# maximum results for which we'll provide filter options
FILTER_CUTOFF = 5000

LOG_DIR = env('LOG_DIR')
LOG_FILE = os.path.join(LOG_DIR, 'mlarchive.log')

# MAILMAN SETTINGS
MAILMAN_API_URL = env('MAILMAN_API_URL')
MAILMAN_API_USER = env('MAILMAN_API_USER')
MAILMAN_API_PASSWORD = env('MAILMAN_API_PASSWORD')
MAILMAN_CF_ACCESS_CLIENT_ID = env('MAILMAN_CF_ACCESS_CLIENT_ID')
MAILMAN_CF_ACCESS_CLIENT_SECRET = env('MAILMAN_CF_ACCESS_CLIENT_SECRET')

# admin import mbox settings
IMPORT_MBOX_MAX_SIZE = 1_800_000_000  # 1.8 GB

# admin blob viewer settings.  Raw source larger than this is not rendered
# inline, the headers are shown with a link to download the blob instead
BLOB_RAW_DISPLAY_MAX_SIZE = 1_048_576  # 1 MB
BLOB_SEARCH_MAX_RESULTS = 100
# a text search scans every blob in the bucket, so in the full-archive buckets it must be
# narrowed by a name prefix
BLOB_SEARCH_NAME_REQUIRED_BUCKETS = ['ml-messages', 'ml-messages-json', 'ml-messages-private']

# API KEYS: key=endpoint, value=[api-key,]
_APP_API_KEYS_JSON = base64.b64decode(
    env('MAILARCHIVE_APP_API_KEYS_JSON_B64')
)
MAILARCHIVE_APP_API_KEYS = json.loads(_APP_API_KEYS_JSON)

# Default timeout for HTTP requests via the requests library
DEFAULT_REQUESTS_TIMEOUT = 20  # seconds

SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_SECURE = True

# number of messages to load when scrolling search results
SEARCH_SCROLL_BUFFER_SIZE = SEARCH_RESULTS_PER_PAGE
TEST_DATA_DIR = BASE_DIR + '/archive/fixtures'
USE_EXTERNAL_PROCESSOR = False
MAX_THREAD_DEPTH = 6
THREAD_ORDER_FIELDS = ('-thread__date', 'thread_id', 'thread_order')
MIME_TYPES_PATH = os.path.join(BASE_DIR, 'mime.types')

# Static Mode
STATIC_MODE_ENABLED = True
STATIC_INDEX_DIR = os.path.join(DATA_ROOT, 'static')
STATIC_INDEX_MESSAGES_PER_PAGE = 500
STATIC_INDEX_YEAR_MINIMUM = 750

# predefined spam_scores
SPAM_SCORE_NOT_SPAM = -1
SPAM_SCORE_TO_REMOVE = 1000

# spam_score bits
MARK_BITS = {'NON_ASCII_HEADER': 0b0001,
             'NO_RECVD_DATE': 0b0010,
             'NO_MSGID': 0b0100,
             'HAS_HTML_PART': 0b1000}

# MARK Flags.  0 = disabled.  Otherwise use unique integer
MARK_HTML = 10
MARK_LOAD_SPAM = 11

# Inspector configuration
INSPECTORS = {
    'ListIdSpamInspector': {'includes': ['rfc-dist', 'rfc-interest', 'ipp', 'krb-wg']},
    'ListIdExistsSpamInspector': {'includes': ['httpbisa']},
    'SpamLevelSpamInspector': {'includes': ['rfc-dist', 'rfc-interest', 'httpbisa', 'ipp', 'krb-wg', 'ietf-dkim']},
    'NoArchiveInspector': {},
    'LongMessageIDSpamInspector': {},
}

# AUTH
LOGIN_REDIRECT_URL = '/arch/'
LOGOUT_REDIRECT_URL = '/arch/'
AUTHENTICATION_BACKENDS = (
    'mlarchive.authbackend.oidc.CustomOIDCBackend',
    # 'mlarchive.archive.backends.authbackend.HtauthBackend',
)

HTAUTH_PASSWD_FILENAME = env("HTAUTH_PASSWD_FILENAME")

# Cache settings
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.memcached.PyMemcacheCache',
        'LOCATION': '{}:{}'.format(env('MEMCACHED_SERVICE_HOST'), env('MEMCACHED_SERVICE_PORT')),
        'TIMEOUT': 300,
    }
}

# Celery Settings
CELERY_BROKER_URL = env('CELERY_BROKER_URL')
CELERY_TIMEZONE = 'America/Los_Angeles'
CELERY_ENABLE_UTC = True
CELERY_DEFAULT_TASK = 'mlarchive.archive.tasks.CelerySignalHandler'
CELERY_BEAT_SCHEDULER = 'django_celery_beat.schedulers:DatabaseScheduler'
CELERY_HAYSTACK_DEFAULT_ALIAS = 'default'
CELERY_HAYSTACK_MAX_RETRIES = 1
CELERY_HAYSTACK_RETRY_DELAY = 300
CELERY_HAYSTACK_TRANSACTION_SAFE = False
CELERY_TASK_ROUTES = {
    "mlarchive.blobdb.tasks.pybob_the_blob_replicator_task": {"queue": "blobdb"},
}


# IMAP Interface
EXPORT_DIR = os.path.join(DATA_ROOT, 'export')
# NOTIFY_LIST_CHANGE_COMMAND = '/a/mailarch/scripts/call_imap_import.sh'


# DATATRACKER API
DATATRACKER_API_BASE_URL = env('DATATRACKER_API_BASE_URL')
DATATRACKER_PERSON_ENDPOINT = urljoin(DATATRACKER_API_BASE_URL, '/api/v2/person/person/')
DATATRACKER_PERSON_ENDPOINT_API_KEY = env('DATATRACKER_PERSON_ENDPOINT_API_KEY')
DATATRACKER_EMAIL_RELATED_URL = urljoin(DATATRACKER_API_BASE_URL, '/api/person/email/{email}/related/')
DATATRACKER_EMAIL_RELATED_API_KEY = env('DATATRACKER_EMAIL_RELATED_API_KEY')

# DERIVED ARTIFACTS
# Apply archive.derived refs in a Celery task. False applies them inline, on commit.
DERIVED_ARTIFACTS_ASYNC = True

# CLOUDFLARE  INTEGRATION
USING_CDN = env('USING_CDN')
CLOUDFLARE_AUTH_EMAIL = env("CLOUDFLARE_AUTH_EMAIL")
CLOUDFLARE_AUTH_KEY = env("CLOUDFLARE_AUTH_KEY")
CLOUDFLARE_ZONE_ID = env("CLOUDFLARE_ZONE_ID")
CACHE_CONTROL_MAX_AGE = 60 * 60 * 24 * 7     # one week
CF_WORKER_TEMPLATE_DIR = os.path.join(ROOT_DIR, 'workers/messages/templates')

# OIDC SETTINGS
OIDC_RP_CLIENT_ID = env('OIDC_RP_CLIENT_ID')
OIDC_RP_CLIENT_SECRET = env('OIDC_RP_CLIENT_SECRET')
OIDC_RP_SIGN_ALGO = env('OIDC_RP_SIGN_ALGO')
OIDC_RP_SCOPES = env('OIDC_RP_SCOPES')
OIDC_OP_JWKS_ENDPOINT = env('OIDC_OP_JWKS_ENDPOINT')
OIDC_OP_AUTHORIZATION_ENDPOINT = env('OIDC_OP_AUTHORIZATION_ENDPOINT')
OIDC_OP_TOKEN_ENDPOINT = env('OIDC_OP_TOKEN_ENDPOINT')
OIDC_OP_USER_ENDPOINT = env('OIDC_OP_USER_ENDPOINT')
OIDC_OP_X_END_SESSION_ENDPOINT = env('OIDC_OP_X_END_SESSION_ENDPOINT')
OIDC_OP_LOGOUT_URL_METHOD = 'mlarchive.authbackend.oidc.get_logout_url'
OIDC_STORE_ID_TOKEN = True
OIDC_USERNAME_ALGO = 'mlarchive.authbackend.oidc.generate_username'

# DJANGO DEBUG TOOLBAR SETTINGS
DEBUG_TOOLBAR_ON = env('DEBUG_TOOLBAR_ON')
if DEBUG_TOOLBAR_ON:
    INSTALLED_APPS.append('debug_toolbar')
    MIDDLEWARE.insert(0, 'debug_toolbar.middleware.DebugToolbarMiddleware')
    DEBUG_TOOLBAR_CONFIG = {'INSERT_BEFORE': '<!-- debug_toolbar_here -->'}

# SCOUTAPM
if SERVER_MODE == 'production':
    INSTALLED_APPS.insert(0, 'scout_apm.django')

SCOUT_MONITOR = env('SCOUT_MONITOR')
SCOUT_KEY = env('SCOUT_KEY')
SCOUT_NAME = env('SCOUT_NAME')
SCOUT_ERRORS_ENABLED = True
SCOUT_SHUTDOWN_MESSAGE_ENABLED = False
SCOUT_REVISION_SHA = __release_hash__[:7]
SCOUT_CORE_AGENT_DIR = '/a/core-agent/1.4.0'
SCOUT_CORE_AGENT_FULL_NAME = 'scout_apm_core-v1.4.0-x86_64-unknown-linux-musl'
SCOUT_CORE_AGENT_DOWNLOAD = False
SCOUT_CORE_AGENT_LAUNCH = False

###########
# LOGGING #
###########

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'simple': {
            'format': "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        },
        'json': {
            "class": "mlarchive.utils.jsonlogger.MailArchiveJsonFormatter",
            "style": "{",
            "format": "{asctime}{levelname}{message}{name}{pathname}{lineno}{funcName}{process}",
        }
    },
    'handlers': {
        'mlarchive':
        {
            'level': 'DEBUG',
            'formatter': 'simple',
            'class': 'logging.handlers.WatchedFileHandler',
            'filename': LOG_FILE,
        },
        'console': {
            'level': 'DEBUG',
            'class': 'logging.StreamHandler',
            'stream': sys.stdout,
        },
    },
    'loggers': {
        # Top level logger
        'mlarchive': {
            'handlers': env('LOG_HANDLERS'),
            'level': env('LOG_LEVEL'),
            'propagate': False,
        },
        # Custom logger, e.g. bin scripts, change handler to log to different file
        'mlarchive.custom': {
            'handlers': ['mlarchive'],
            'level': 'DEBUG',
            'propagate': False,
        },
        'celery': {
            'handlers': ['console'],
            'level': 'INFO',
        },
    }
}
