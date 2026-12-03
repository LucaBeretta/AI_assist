# Privacy in AI Assist

Luca Beretta provides AI Assist. The desktop app saves your work on this computer by default. Ollama and Colibri default to loopback addresses. Choose a local model on a local server and keep LAN sharing off when you want prompts to stay on this computer.

## What stays on this computer

- **Chats and projects.** Saved conversations can include messages, drafts, summaries, attached files, and Developer activity. The app also stores project settings, saved prompts, shared memory and Developer checkpoints. These files stay until you delete them or a feature's retention limit removes them. Chat backups are saved to a folder you choose and may include chat text, project records and attachments.
- **Incognito.** Desktop incognito chats and attachments stay in memory. Incognito excludes these chats from saved history, backups, shared memory and the feedback journal. If you choose an off-device backend, it still receives the data needed for inference.
- **Feedback and connection records.** Submitting feedback saves your rating, any correction you write and a reference to the answer or task in `task-feedback.json`. Adding that correction to shared memory is a separate choice. Keep private content out of corrections. The local Connection log records destinations and decisions and can include a command you approved. The network log rotates after it passes 1 MiB and keeps the prior log.
- **Check-ins and device usage.** Hourly check-ins start off. On supported Windows setups, an enabled check-in measures sound levels locally and uses recent saved work to prepare a report. It measures levels without saving or sending audio recordings. Optional usage sharing is a separate LAN setting.
- **Media.** AI video sends the selected photo and prompt to ComfyUI at `127.0.0.1:8188`. ComfyUI keeps the input photo and its output MP4. The MP4 can carry the generation prompt in its metadata. AI Assist keeps a playback copy and prompt in Recent clips, with up to 12 entries. The app attempts to remove its own copy when its entry leaves the list. Infinite keeps recent patches and renders in the app's `infinite` folder and prunes older runs, aiming to keep eight. Explicitly saved exports and ComfyUI's copies stay in their own folders.
- **VS Code.** The extension stores the latest 20 agent chats in VS Code's workspace storage. It uses a separate history from the desktop app and connects to a loopback Ollama address. Check the model you select for any further processing by the model service.

## When data goes to another service or device

The app's internet approval shows the destination and purpose for app-managed external requests. You can block the request. Native engines, shell commands and separate tools can make their own connections, so check their settings and permissions as well.

| When you use | Who receives what |
|---|---|
| A remote Ollama server or an Ollama cloud model | The selected backend receives prompts and requested context, which may include attachments, pinned files, shared memory and Developer tool results. Infinite sends its description to the configured Ollama server and renders locally. The receiving service controls its retention. |
| A remote Colibri server | The configured server receives your messages and that chat's history, with the context the chat adds: custom instructions, shared memory, and attached or pinned files. When Developer quality review is on, it also receives one review request with the task's requirements, results, command outcomes and excerpts of changed files. The receiving service controls its retention. |
| LAN pairing and optional sharing | Pairing exchanges device details and credentials. Separately enabled usage sharing sends the device name, CPU/RAM/GPU usage and loaded model names. Separately enabled shared AI sends supported text chat messages over pinned TLS to an authorized host. The shared AI channel permits model listing and text chat and excludes cloud models, files, tools and downloads. Pairing, usage sharing and shared AI start off on each launch. |
| Model catalog or download | Ollama and Hugging Face receive the catalog request or model identifier and ordinary connection details such as IP address. Model installation can also use the selected engine's download service. |
| App updates or dependency installation | GitHub receives the app repository and revision requests. PyPI receives package requests when the app installs dependencies. These operations use version and package information. |
| Web | The site you open receives the requested address and ordinary connection details. Searching from the address bar can send your query to Wikipedia. **Ask AI** saves the page text as a new chat attachment. Review the text and the model you select before sending it. |
| Deploy to Vercel | The Vercel CLI sends the selected web project and deployment details to Vercel. The project content can become available at a deployment URL. Manage the deployment, access and retention in your Vercel account. |

## Find or delete your data

The desktop data folder defaults to the locations below. If you set `AI_ASSIST_DATA_DIR`, use that folder instead.

| System | Desktop data folder |
|---|---|
| Windows | `%LOCALAPPDATA%\AI Assist\chats` |
| macOS or Linux | `~/.aiassist/chats` |

1. **Chat history.** In the chat's **More** menu, choose **Delete chat**. This removes the desktop chat and attempts to remove its attachment folder. Follow any warning about an attachment that could not be removed. Closing the app ends incognito sessions. Remove exported backup ZIPs separately from the folder you chose for export.
2. **Memory and saved prompts.** In **Settings → Chats & memory**, forget the shared memory or remove a saved prompt. If a memory was included in an earlier conversation, delete that chat or other copy separately.
3. **Feedback, logs and checkpoints.** Quit AI Assist. In the desktop data folder, remove `task-feedback.json` to clear the journal, `network.log` and `network.log.1` to clear saved connection logs, or `checkpoints` to discard copies used to restore Developer changes. On Windows, a windowless run can also create `%LOCALAPPDATA%\AI Assist\last-run.log`.
4. **Media.** With the app closed, remove `generated-clips` and `recent-clips.json` to clear its generated-video playback copies and recent list. Remove the relevant files from `infinite`, the ComfyUI input and output folders, and your chosen export folders separately. Use non-sensitive prompts for clips you plan to share. Keep existing provenance information when sharing a clip.
5. **Pairing or a full local reset.** Turn sharing off under **Settings → Privacy & network → LAN pairing**. To clear local pairing credentials and permissions, quit AI Assist and remove the `pairing` folder from the desktop data folder. Each peer keeps its own records. For a full desktop reset, quit the app and remove the entire desktop data folder. This also clears preferences and local project records.
6. **Other services and copies.** Remove separate copies from your project folders, VS Code workspace storage, backups, and any configured model service or Vercel account. Clearing VS Code workspace storage can also reset state belonging to other extensions. To request deletion from a service or an authorized peer that received your data, contact its operator.

Future account, billing, telemetry and other off-device features will require a documented data flow and explicit approval before release.
