"""Exercise the app's real WebView on an isolated macOS desktop."""

import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch


def wait_for(window, script, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if window.evaluate_js(script):
            return
        time.sleep(.1)
    raise AssertionError(f"Timed out waiting for the WebView: {script}")


def main():
    if sys.platform != "darwin":
        raise SystemExit("This smoke test uses an isolated macOS desktop.")

    with tempfile.TemporaryDirectory(prefix="ai-assist-native-") as folder:
        with patch.dict(os.environ, {"AI_ASSIST_DATA_DIR": folder}):
            return run_smoke(Path(folder).resolve())


def run_smoke(directory):
    import network_gate

    network_gate.install()
    import webview

    from app_core import runtime
    from webui.app import main as launch
    from webui.settings import save

    model = "smoke-test:1b"
    reply = "Native bridge smoke reply."
    failure = []
    native_start = webview.start
    save(directory, {"first_run_complete": False})

    def fake_reply(messages, model=None, on_chunk=None, **options):
        on_chunk(reply)
        return reply

    def drive(start_engine, **options):
        def scenario():
            window = webview.windows[0]
            try:
                if not window.events.loaded.wait(20):
                    raise AssertionError("The desktop page did not load.")
                start_engine()
                wait_for(window, "!document.getElementById('welcome-view').hidden")
                checks = window.evaluate_js("""(() => {
                  const notices = [...document.querySelectorAll('.ai-transparency-notice')];
                  const expected = [
                    'AI Assist is an AI system. You are interacting with AI; its responses may be inaccurate and should be reviewed.',
                    'This feature generates synthetic video from your photo and prompt. The result is AI-generated; review it before sharing.',
                    'This feature generates synthetic media (video and sometimes sound) from your description using AI. Review the result before sharing.'
                  ];
                  if (notices.length !== 6 || notices.some(item => item.getAttribute('role') !== 'note')) return false;
                  if (expected.some(text => !notices.some(item => item.getAttribute('data-i18n') === text && item.textContent.trim() === text))) return false;
                  const welcome = notices.find(item => item.closest('#welcome-view'));
                  if (!welcome || getComputedStyle(welcome).display === 'none' || welcome.getClientRects().length === 0) return false;
                  window.i18n.setLanguage('it');
                  const translated = [
                    'AI Assist è un sistema di IA. Stai interagendo con un sistema di IA; le risposte possono essere inesatte e vanno verificate.',
                    'Questa funzione genera un video sintetico dalla tua foto e dal prompt. Il risultato è generato dall’IA: controllalo prima di condividerlo.',
                    'Questa funzione genera contenuti sintetici (video e, talvolta, audio) dalla tua descrizione usando l’IA. Controlla il risultato prima di condividerlo.'
                  ];
                  if (translated.some(text => !notices.some(item => item.textContent.trim() === text))) return false;
                  window.i18n.setLanguage('en');
                  return true;
                })()""")
                if not checks:
                    raise AssertionError("The native WebView did not render and translate all accessible AI notices.")
                window.evaluate_js("window.app.showView('chat')")
                wait_for(window, "!document.getElementById('chat-view').hidden && document.querySelector('.chat-ai-notice').getClientRects().length > 0")
                window.evaluate_js("window.app.setPrompt('Verify the native chat bridge.'); document.getElementById('send').click();")
                wait_for(window, "document.getElementById('messages').textContent.includes('Native bridge smoke reply.')")
            except Exception as error:
                failure.append(error)
            finally:
                window.destroy()

        return native_start(scenario, **options)

    colibri = SimpleNamespace(default_backend="Ollama", availability=lambda: {
        "installed": False, "running": False, "models": [], "host": "http://127.0.0.1:8000/v1",
    })
    with patch.object(webview, "start", side_effect=drive), patch("webui.app.ColibriService", return_value=colibri), \
            patch.multiple(runtime, ollama_url=lambda: "http://127.0.0.1:11434",
                           ensure_ollama=lambda progress: None, list_ollama_models=lambda: [model],
                           running_details=lambda: {model: {"context_length": 4096}}, request_ollama=fake_reply):
        result = launch()
    if failure:
        raise failure[0]
    if result:
        raise RuntimeError(f"The desktop launcher exited with status {result}.")
    print("WKWebView chat smoke passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
