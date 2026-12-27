# Apple Enterprises HQ

A source-only, local-first Mac command center with 60 specialist roles and nine JARVIS roles and independent QA review on the source machine. This ZIP contains implementation code and reproducibility metadata, not a ready-to-run clone of someone else's Mac or accounts.

## Quick start
1. Extract to **~/AI_Business_Stack** (a newly created directory, do not overwrite an existing installation).
2. Install Python 3.13+ (original deployment used Python 3.15). In Terminal, from that directory: `python3 orchestrator/server.py`. Open **http://127.0.0.1:8766/**. The server creates a new local token. Alternatively run Start_Apple_Dapple.command. Do not expose it outside loopback.
3. Install Ollama from its official distribution and the compatible model in Modelfile. Create the local model using `ollama create apple-dapple -f Modelfile`. Core may be available without model; chat requires a working local model.
4. Weather/current public information requires internet access; some optional services require account-specific keys or subscriptions. Optional modules are not automatically provisioned. Review verified-repositories.json and downloaded-repos.json for documented repo URLs and commit revisions; use the pinned requirements/ files as reference for each separately named virtual environment. Optional packages may have platform/build dependencies and licenses. Install each only if needed.
5. Copy config.example.env to .env locally only if needed; set mode 600, enter your own connection credentials, never commit it. All accounts need owner-specific setup. Live seller posting and bid API integrations have not been verified; drafting is not publishing, bidding or sending. Confirm actual account-specific actions before any live operation.

## Included
Dashboard and local orchestrator, source for available card/marketplace drafting and sourcing, private finance (blank database), prompt/image/video/podcast/tutorial, public research, OBS effects generation and preflight, optional local mobile companion, spreadsheet/document workflows, QA tests and tool integrations. Static generic PWA icons are generated freshly. Source only; no customer records, owner finance plan, credentials, migration snapshot, photos or generated data are included.

## Optional or machine-specific
- Ollama model, PyTorch/ComfyUI checkpoint and media assets are not included; use licensed weights you obtain and validate yourself.
- Voice and audio require locally obtained Whisper, Kokoro files and compatible FFmpeg. No weights or audio files distributed.
- OBS, PhotoCraft, Paperclip, Ghidra, Stream Deck, browsers, native OCR build, and repository clones must be installed and configured separately. Existing machine launch paths may require adapting. Do not interpret a launcher as installation or verification.
- Legacy report/Avery demo routes require your own authorized data; not included. Private finance starts uninitialized; see the empty examples/private-plan.example.json template and enter your own figures. Demos/private hosted links and account identifiers are deliberately replaced with setup placeholders.
- Local mobile gateway is a staged restricted companion, not public access. Create fresh owner pairing on this Mac. No CA certificates/private keys/pairing data included. Use reviewed private HTTPS only and trust the specific certificate deliberately; never bypass warnings or forward a public port.
- Missing optional services should report setup required. Original machine tests did not establish operation on a new Mac.
- Review upstream licenses before redistributing third-party code, assets or models. No third-party repositories, binaries, commercial media, or weights included.

## Tests and GitHub
Run `python3 -m compileall -q orchestrator` for syntax, then review and run synthetic tests under tests/ with a clean local configuration. Use the export manifest SHA-256 map to verify the archive. .gitignore excludes local secrets, data and model assets. Before publishing any commit, re-run a secret/PII scan. 

