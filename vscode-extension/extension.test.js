const assert = require("node:assert/strict");
const Module = require("node:module");
const test = require("node:test");

let registeredProvider;
const vscode = {
  env: { language: "en" },
  l10n: { t: (message) => vscode.l10n.bundle?.[message] || message },
  Uri: { file: (filename) => filename },
  workspace: {
    workspaceFolders: [],
    getConfiguration() {
      return {
        get(_name, fallback) {
          return fallback;
        },
        update() {
          return Promise.resolve();
        }
      };
    }
  },
  window: {
    registerWebviewViewProvider(_id, provider) {
      registeredProvider = provider;
      return { dispose() {} };
    }
  },
  commands: {
    registerCommand() {
      return { dispose() {} };
    },
    executeCommand() {
      return Promise.resolve();
    }
  }
};

const originalLoad = Module._load;
Module._load = function (request, parent, isMain) {
  if (request === "vscode") return vscode;
  return originalLoad.call(this, request, parent, isMain);
};
const extension = require("./extension");
Module._load = originalLoad;

function activateProvider() {
  extension.activate({
    extensionPath: __dirname,
    subscriptions: [],
    workspaceState: {
      get(_key, fallback) {
        return fallback;
      },
      update() {
        return Promise.resolve();
      }
    }
  });
  return registeredProvider;
}

test("the chat prompt is described by a localized AI notice", () => {
  const provider = activateProvider();
  const webview = { cspSource: "vscode-webview:", asWebviewUri: (uri) => uri };
  const english = "You are interacting with an AI system. Verify its outputs before using them.";
  const italian = require("./l10n/bundle.l10n.it.json");
  try {
    for (const [language, bundle] of [["en", undefined], ["it", italian]]) {
      vscode.env.language = language;
      vscode.l10n.bundle = bundle;
      const html = provider.html(webview);
      assert.match(html, /id="prompt"[^>]+aria-describedby="ai-interaction-notice"/);
      assert.ok(html.includes(`lang="${language}">${bundle?.[english] || english}</p>`));
      assert.doesNotMatch(html, /\{\{aiNotice(?:Language)?\}\}/);
    }
  } finally {
    vscode.env.language = "en";
    delete vscode.l10n.bundle;
  }
});

test("a rejected turn posts a non-running state to the webview", async () => {
  const messages = [];
  activateProvider();
  registeredProvider.view = { webview: { postMessage: (message) => messages.push(message) } };
  registeredProvider.models = ["qwen3:8b"];
  registeredProvider.model = "qwen3:8b";
  vscode.workspace.workspaceFolders = [];

  await registeredProvider.startTurn("Show me this project");

  const state = messages.filter((message) => message.type === "state").at(-1);
  assert.equal(state.running, false);
  assert.equal(messages.some((message) => message.type === "status" && message.error), true);
});
