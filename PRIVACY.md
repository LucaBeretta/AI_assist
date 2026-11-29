# AI Assist Privacy Notice (pre-release draft)

**Owner:** Luca Beretta. **Audience:** EU users. This draft describes current owner policy and repository-observed behavior; it is not legal advice or a final public privacy notice. Review it against release configuration and applicable law before publication.

## Product and architecture

AI Assist is a local-first desktop productivity, coding, and creative tool. Its HTML/CSS/JavaScript interface runs in pywebview and talks to a Python application core through a local native bridge. Local Ollama and Colibri are supported. ComfyUI and Infinite are optional local creative integrations. Luca Beretta is the provider of the integrating desktop AI system; Ollama, Colibri, Hugging Face, and user-configured cloud APIs are separate providers for underlying models or services.

The initial EU distribution is planned to be free as source and/or desktop packages. Freemium or paid features may be introduced later. AI Assist is intended for productivity, coding, and creative content; it is not intended for Annex III high-risk decisions or Article 5 prohibited practices.

## Local-first data handling

Chats, shared memory, settings, logs, attachments, and generated outputs are stored on the user's device according to the app's feature-specific behavior. Users can delete chats, shared memory, logs, and ComfyUI/Infinite outputs. Incognito chats are excluded from chat persistence; transient LAN peer sessions are not persisted by AI Assist. No central telemetry collection or model training on user data is intended today.

Some operations can transmit data when explicitly configured or approved. Remote/cloud model requests can send prompts and selected context to the configured provider. ComfyUI runs locally but retains the uploaded photo in its input folder and generated video in its output folder. LAN pairing and sharing are optional and require separate user actions; pairing alone does not enable chat or usage sharing. Model downloads, update checks, Vercel publishing, and opt-in feedback have their own approval or consent controls. Review the selected provider's terms before sending data to a third-party service.

## AI transparency and generated media

The first-run page and chat display an accessible notice in English or Italian that AI Assist is an AI system and responses may be inaccurate. The ComfyUI photo-to-video and Infinite generation views disclose that outputs are synthetic AI-generated media and should be reviewed before sharing. These are user-facing transparency notices under the project's Article 50(1) and Article 50(4) implementation plan. They do not replace machine-readable marking or provenance metadata requirements.

Current media-generation code returns and saves producer output bytes without adding a separate AI Assist provenance tag or verifying that an embedded tag exists. Any existing metadata in those bytes is retained by direct copy, but tag presence and Article 50(2) sufficiency are not established. This remains a documented engineering/legal review item.

## Security and approval gates

Network access is approval-gated and intended to fail closed. LAN sharing is off at launch and requires explicit enabling; AI sharing and usage sharing require separate controls. Developer shell commands run with the user's permissions and are not OS-sandboxed. Blender and Infinite integrations also retain documented residual risks. User confirmation gates mitigate but do not eliminate those risks; current acceptance is limited to pre-release.

Changes to intended purpose, data use, retention, remote services, or risk mitigations require owner review. Before a paid launch that adds billing, cloud accounts, or hosted APIs, complete a formal Privacy Policy, Terms of Service, DPIA review, and legal counsel review. These remain prerequisites, not completed work.

## Contact and revision

Product owner: Luca Beretta. This notice must be reviewed against deployed features, storage paths, service providers, and legal advice before being finalized for public use.
