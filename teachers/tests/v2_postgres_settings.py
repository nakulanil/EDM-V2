"""Disposable PostgreSQL regression settings. Never use for deployment."""
import os
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
from .v2_schema_settings import *

if os.environ.get('EDM_V2_DISPOSABLE_POSTGRES') != '1':
    raise ImproperlyConfigured('Explicit disposable database opt-in required.')

BASE_DIR = Path(__file__).resolve().parents[2]
DATABASES = {'default': {
    'ENGINE': 'django.db.backends.postgresql',
    'NAME': 'edm_v2_sandbox', 'USER': 'edm_v2_test',
    'PASSWORD': 'edm-v2-disposable-only', 'HOST': '127.0.0.1', 'PORT': '55432',
    'TEST': {'NAME': 'test_edm_v2_sandbox'},
    'CONN_MAX_AGE': 0,
}}
INSTALLED_APPS = ['django.contrib.admin', 'django.contrib.auth',
    'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages',
    'django.contrib.staticfiles', 'django_apscheduler', 'teachers.apps.TeachersConfig']
MIDDLEWARE = ['django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware', 'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware', 'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware']
ROOT_URLCONF = 'oursite.urls'
ALLOWED_HOSTS = ['testserver', 'localhost', '127.0.0.1']
TIME_ZONE = 'Asia/Kolkata'
TEMPLATES = [{'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [BASE_DIR / 'templates'], 'APP_DIRS': True,
    'OPTIONS': {'context_processors': ['django.template.context_processors.request',
    'django.contrib.auth.context_processors.auth', 'django.contrib.messages.context_processors.messages']}}]
STATIC_URL = '/static/'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'test-media'
LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/teachers/dashboard/'
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
