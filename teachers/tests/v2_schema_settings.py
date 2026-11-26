"""Isolated settings for V2 schema checks; never use for deployment."""
SECRET_KEY = 'test-only-not-for-production'
INSTALLED_APPS = ['django.contrib.auth', 'django.contrib.contenttypes', 'teachers.apps.TeachersConfig']
DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
USE_TZ = True
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
