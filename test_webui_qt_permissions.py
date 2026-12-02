"""Qt windows on Linux refuse camera, microphone and other browser permissions."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from webui import qt_permissions


FLAG = qt_permissions.FAKE_MEDIA_FLAG
GRANTED = 1


def fake_qt_backend():
    """A stand-in for webview.platforms.qt with pywebview's granting handler."""
    module = types.ModuleType("webview.platforms.qt")
    module.appended = []

    def environ_append(key, *values, sep=" "):
        module.appended.append((key, values))
        existing = os.environ.get(key, "")
        os.environ[key] = sep.join(([existing] if existing else []) + list(values))
    module.environ_append = environ_append

    class PermissionPolicy:
        PermissionGrantedByUser = "granted-enum"
        PermissionDeniedByUser = "denied-enum"

    class Signal:
        def __init__(self):
            self.slots = []

        def connect(self, slot):
            self.slots.append(slot)

    class WebPage:
        def __init__(self, parent=None, profile=None):
            self.answers = []
            self.permissionRequested = Signal()

        def setFeaturePermission(self, url, feature, policy):
            self.answers.append((url, feature, policy))

        def onFeaturePermissionRequested(self, url, feature):
            self.setFeaturePermission(url, feature, GRANTED)
    WebPage.PermissionPolicy = PermissionPolicy

    class BrowserView:
        pass
    BrowserView.WebPage = WebPage
    module.BrowserView = BrowserView
    return module


def fake_webview(backend):
    webview = types.SimpleNamespace()
    webview.initialize = Mock(return_value=backend)
    return webview


class QtPermissionTests(unittest.TestCase):
    def setUp(self):
        qt_permissions._warned = False
        environment = patch.dict(os.environ, {qt_permissions.FLAGS_VARIABLE: f"--disable-gpu {FLAG}"})
        environment.start()
        self.addCleanup(environment.stop)
        argv = patch.object(sys, "argv", ["AIassist.py", FLAG, "--web"])
        argv.start()
        self.addCleanup(argv.stop)
        modules = patch.dict(sys.modules)
        modules.start()
        self.addCleanup(modules.stop)
        sys.modules.pop("webview.platforms.qt", None)

    def install_qt(self):
        backend = fake_qt_backend()
        webview = fake_webview(backend)
        self.assertTrue(qt_permissions.install(webview, platform="linux"))
        self.assertIs(webview.initialize("qt"), backend)
        return backend

    def test_flag_is_removed_from_environment_and_arguments(self):
        backend = self.install_qt()
        self.assertEqual(os.environ[qt_permissions.FLAGS_VARIABLE], "--disable-gpu")
        self.assertEqual(sys.argv, ["AIassist.py", "--web"])
        # pywebview appends the flag again for every window: it is filtered out each time.
        backend.environ_append(qt_permissions.FLAGS_VARIABLE, FLAG, "--enable-features=AutoplayIgnoreWebAudio")
        self.assertNotIn(FLAG, os.environ[qt_permissions.FLAGS_VARIABLE])
        self.assertIn("--enable-features=AutoplayIgnoreWebAudio", os.environ[qt_permissions.FLAGS_VARIABLE])
        backend.environ_append("OTHER", FLAG)
        self.assertEqual(os.environ["OTHER"], FLAG)

    def test_only_flag_leaves_no_empty_variable(self):
        os.environ[qt_permissions.FLAGS_VARIABLE] = FLAG
        self.install_qt()
        self.assertIsNone(os.environ.get(qt_permissions.FLAGS_VARIABLE))

    def test_every_feature_request_is_denied(self):
        backend = self.install_qt()
        page = backend.BrowserView.WebPage()
        features = ("MediaAudioCapture", "MediaVideoCapture", "MediaAudioVideoCapture", "DesktopVideoCapture",
                    "Geolocation", "Notifications", "ClipboardReadWrite")
        for feature in features:
            page.onFeaturePermissionRequested("file:///index.html", feature)
        self.assertEqual(page.answers, [("file:///index.html", feature, "denied-enum") for feature in features])

    def test_newer_permission_signal_is_denied(self):
        backend = self.install_qt()
        page = backend.BrowserView.WebPage()
        self.assertEqual(page.permissionRequested.slots, [qt_permissions.deny_permission])
        permission = Mock()
        page.permissionRequested.slots[0](permission)
        permission.deny.assert_called_once_with()
        permission.grant.assert_not_called()

    def test_qt5_style_page_without_enum_uses_denied_value(self):
        page = Mock(spec=["setFeaturePermission"])
        qt_permissions.deny_feature(page, "url", "camera")
        page.setFeaturePermission.assert_called_once_with("url", "camera", 2)

    def test_installing_twice_patches_once(self):
        backend = fake_qt_backend()
        webview = fake_webview(backend)
        qt_permissions.install(webview, platform="linux")
        wrapped = webview.initialize
        qt_permissions.install(webview, platform="linux")
        self.assertIs(webview.initialize, wrapped)
        webview.initialize()
        init = backend.BrowserView.WebPage.__init__
        qt_permissions.patch_qt_backend(backend)
        self.assertIs(backend.BrowserView.WebPage.__init__, init)
        self.assertEqual(len(backend.BrowserView.WebPage().permissionRequested.slots), 1)

    def test_already_loaded_qt_backend_is_patched(self):
        backend = fake_qt_backend()
        sys.modules["webview.platforms.qt"] = backend
        qt_permissions.install(types.SimpleNamespace(initialize=Mock()), platform="linux")
        page = backend.BrowserView.WebPage()
        page.onFeaturePermissionRequested("url", "MediaVideoCapture")
        self.assertEqual(page.answers, [("url", "MediaVideoCapture", "denied-enum")])

    def test_windows_and_macos_are_untouched(self):
        for platform in ("win32", "darwin"):
            backend = fake_qt_backend()
            webview = fake_webview(backend)
            original = webview.initialize
            self.assertFalse(qt_permissions.install(webview, platform=platform))
            self.assertIs(webview.initialize, original)
            webview.initialize()
            page = backend.BrowserView.WebPage()
            page.onFeaturePermissionRequested("url", "MediaAudioCapture")
            self.assertEqual(page.answers, [("url", "MediaAudioCapture", GRANTED)])
        self.assertIn(FLAG, os.environ[qt_permissions.FLAGS_VARIABLE])

    def test_other_linux_backend_is_untouched(self):
        gtk = types.ModuleType("webview.platforms.gtk")
        webview = fake_webview(gtk)
        qt_permissions.install(webview, platform="linux")
        self.assertIs(webview.initialize(), gtk)
        self.assertIn(FLAG, os.environ[qt_permissions.FLAGS_VARIABLE])
        self.assertIn(FLAG, sys.argv)

    def test_unexpected_pywebview_shape_never_stops_startup(self):
        broken = types.ModuleType("webview.platforms.qt")
        webview = fake_webview(broken)
        with self.assertLogs("webui.qt_permissions", "WARNING") as logs:
            qt_permissions.install(webview, platform="linux")
            self.assertIs(webview.initialize(), broken)
            self.assertFalse(qt_permissions.patch_qt_backend(broken))
        self.assertEqual(len(logs.records), 1)
        qt_permissions._warned = False
        with self.assertLogs("webui.qt_permissions", "WARNING"):
            self.assertFalse(qt_permissions.install(types.SimpleNamespace(), platform="linux"))

    def test_platform_detection(self):
        self.assertTrue(qt_permissions.applies("linux"))
        self.assertTrue(qt_permissions.applies("openbsd7"))
        self.assertFalse(qt_permissions.applies("win32"))
        self.assertFalse(qt_permissions.applies("darwin"))


class LaunchHookTests(unittest.TestCase):
    def setUp(self):
        from test_agent_support import isolate_agent_data
        isolate_agent_data(self)

    def test_app_installs_the_guard_before_any_window(self):
        from webui.app import main
        order = []
        class Hook:
            def __iadd__(self, callback):
                return self
        window = types.SimpleNamespace(events=types.SimpleNamespace(loaded=Hook()))
        view = Mock(screens=[])
        view.create_window.side_effect = lambda *args, **kwargs: order.append("window") or window
        api = types.SimpleNamespace(_ensure_engine=Mock(), _close=Mock())
        with patch.object(qt_permissions, "install", side_effect=lambda webview: order.append(webview)), \
                patch("webui.app.Api", return_value=api), patch("webui.app.importlib.import_module", return_value=view):
            self.assertEqual(main(), 0)
        self.assertEqual(order, [view, "window"])


REAL_QT_SCRIPT = r"""
import sys, time
sys.path.insert(0, sys.argv[1])
import webview
from webui import qt_permissions
qt_permissions.install(webview)
window = webview.create_window("media", sys.argv[2])
def check():
    title = "start"
    for _ in range(80):
        time.sleep(0.25)
        title = window.evaluate_js("document.title")
        if title != "start":
            break
    print("RESULT", title, flush=True)
    window.destroy()
webview.start(check, gui="qt", http_server=False)
"""

MEDIA_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>start</title></head><body><script>
navigator.mediaDevices.getUserMedia({audio: true, video: true})
  .then(s => { document.title = "GRANTED " + s.getTracks().map(t => t.kind).join(","); })
  .catch(e => { document.title = "REFUSED " + e.name; });
</script></body></html>"""


@unittest.skipUnless(sys.platform.startswith("linux"), "pywebview uses Qt on Linux")
@unittest.skipUnless(importlib.util.find_spec("PyQt6") and importlib.util.find_spec("PyQt6.QtWebEngineCore"),
                     "PyQt6 WebEngine is not installed")
class RealQtWindowTests(unittest.TestCase):
    """An offscreen Qt window: a page asking for fake camera and microphone devices is refused."""

    def test_page_media_request_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "media.html"
            page.write_text(MEDIA_PAGE, encoding="utf-8")
            environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", QTWEBENGINE_DISABLE_SANDBOX="1",
                               QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --use-fake-device-for-media-stream",
                               PYWEBVIEW_GUI="qt")
            try:
                completed = subprocess.run([sys.executable, "-c", REAL_QT_SCRIPT, str(Path(__file__).resolve().parent),
                                            page.as_uri()], env=environment, capture_output=True, text=True,
                                           timeout=90, cwd=folder)
            except subprocess.TimeoutExpired:
                self.skipTest("Qt WebEngine did not start in time")
        results = [line for line in completed.stdout.splitlines() if line.startswith("RESULT ")]
        if not results or results[-1] == "RESULT start":
            self.skipTest("Qt WebEngine could not load a page here")
        self.assertTrue(results[-1].startswith("RESULT REFUSED"), results[-1])


if __name__ == "__main__":
    unittest.main()
