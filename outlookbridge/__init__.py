"""Outlook Mail Bridge - a small OAuth2 bridge that lets classic mail clients
talk to Outlook.com / Microsoft 365 without modern-auth support.
"""

from .paths import APP_NAME, APP_VERSION

__all__ = ["APP_NAME", "APP_VERSION"]
__version__ = APP_VERSION
