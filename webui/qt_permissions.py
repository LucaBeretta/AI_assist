"""Refuse camera, microphone and other browser permissions in pywebview's Qt windows.

On Linux pywebview may use Qt WebEngine. Its Qt backend adds Chromium's
``--use-fake-ui-for-media-stream`` flag, which grants the camera and microphone to
every page without asking, and its permission handler grants them too. AI Assist's
pages never use browser media: the quiet-time microphone check is native Windows code
(``quiet_audio.py``), not the page. So every permission request is refused here.

``install(webview)`` wraps pywebview's backend choice; once the Qt backend is loaded
(before its first window), the flag is filtered out and the handler replaced. It does
nothing on Windows and macOS or when another backend is chosen, and never stops the
app from starting: if pywebview has changed shape, it logs once and carries on.
"""

import logging
import os
import sys


log = logging.getLogger(__name__)

FAKE_MEDIA_FLAG = "--use-fake-ui-for-media-stream"
FLAGS_VARIABLE = "QTWEBENGINE_CHROMIUM_FLAGS"
_DENIED_BY_USER = 2  # QWebEnginePage.PermissionDeniedByUser in Qt 5 bindings
_warned = False


def _warn_once(message, exc_info=True):
    global _warned
    if not _warned:
        _warned = True
        log.warning(message, exc_info=exc_info)


def applies(platform=None):
    """Linux (and OpenBSD) are the systems where pywebview chooses Qt."""
    platform = sys.platform if platform is None else platform
    return platform.startswith(("linux", "openbsd"))


def strip_flag(value):
    return " ".join(part for part in (value or "").split() if part != FAKE_MEDIA_FLAG)


def scrub_environment(environ=None, argv=None):
    """Remove the flag from the Chromium flags variable and from the program arguments."""
    environ = os.environ if environ is None else environ
    argv = sys.argv if argv is None else argv
    if FAKE_MEDIA_FLAG in (environ.get(FLAGS_VARIABLE) or "").split():
        cleaned = strip_flag(environ[FLAGS_VARIABLE])
        if cleaned:
            environ[FLAGS_VARIABLE] = cleaned
        else:
            del environ[FLAGS_VARIABLE]
    argv[:] = [part for part in argv if part != FAKE_MEDIA_FLAG]


def _filtered_append(original):
    if getattr(original, "_ai_assist_filtered", False) is True:
        return original

    def environ_append(key, *values, **options):
        if key == FLAGS_VARIABLE:
            values = [value for value in values if value != FAKE_MEDIA_FLAG]
        if values:
            original(key, *values, **options)
    environ_append._ai_assist_filtered = True
    return environ_append


def _denied_policy(page_class):
    policy = getattr(page_class, "PermissionPolicy", None)
    denied = getattr(policy, "PermissionDeniedByUser", None)
    return denied if denied is not None else getattr(page_class, "PermissionDeniedByUser", _DENIED_BY_USER)


def deny_feature(page, url, feature):
    """Replacement for pywebview's handler: refuse every feature, whatever it is."""
    try:
        page.setFeaturePermission(url, feature, _denied_policy(type(page)))
    except Exception:
        _warn_once("Could not refuse a browser permission request")


def deny_permission(permission):
    """Qt 6.8+ ``permissionRequested``: refuse the QWebEnginePermission."""
    try:
        permission.deny()
    except Exception:
        _warn_once("Could not refuse a browser permission request")


def patch_qt_backend(module):
    """Patch pywebview's Qt backend module. Returns True when the handler was replaced."""
    try:
        if hasattr(module, "environ_append"):
            module.environ_append = _filtered_append(module.environ_append)
        scrub_environment()
        page_class = module.BrowserView.WebPage
        if getattr(page_class, "_ai_assist_denies", False) is True:
            return True
        page_class.onFeaturePermissionRequested = deny_feature
        original_init = page_class.__init__

        def __init__(self, *args, **kwargs):
            original_init(self, *args, **kwargs)
            signal = getattr(self, "permissionRequested", None)
            if signal is not None:
                try:
                    signal.connect(deny_permission)
                except Exception:
                    _warn_once("Could not watch browser permission requests")
        page_class.__init__ = __init__
        page_class._ai_assist_denies = True
        return True
    except Exception:
        _warn_once("Could not turn off camera and microphone access in Qt windows")
        return False


def _is_qt_backend(module):
    return getattr(module, "__name__", "") == "webview.platforms.qt"


def install(webview, platform=None):
    """Wrap ``webview.initialize`` so the Qt backend is patched as soon as it is chosen."""
    if not applies(platform):
        return False
    try:
        loaded = sys.modules.get("webview.platforms.qt")
        if loaded is not None:
            patch_qt_backend(loaded)
        initialize = getattr(webview, "initialize", None)
        if initialize is None:
            _warn_once("Could not watch pywebview's choice of window backend", exc_info=False)
            return False
        if getattr(initialize, "_ai_assist_wrapped", False) is True:
            return True

        def wrapped(*args, **kwargs):
            backend = initialize(*args, **kwargs)
            if _is_qt_backend(backend):
                patch_qt_backend(backend)
            return backend
        wrapped._ai_assist_wrapped = True
        webview.initialize = wrapped
        return True
    except Exception:
        _warn_once("Could not turn off camera and microphone access in Qt windows")
        return False
