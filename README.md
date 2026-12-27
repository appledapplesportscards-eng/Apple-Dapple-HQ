# Apple Dapple HQ for Mac

Run the dashboard, Python backend and 69 agent roles on your own Mac. One local Ollama model handles 60 specialist roles and nine JARVIS roles. A separate prompt reviews drafts. These roles run on demand. They do not need 69 model downloads or a Paperclip account.

## 1. Get HQ

**Received a ZIP?** Double-click it in Finder. Move the extracted folder to your home folder and name it `AI_Business_Stack`. Use a new folder. Keep any existing installation separate. Skip the Git step.

**Using GitHub?** Accept the private repository invitation first. Open Terminal and run this once. If prompted, install Apple Command Line Tools and sign in to GitHub using your own account.

```bash
git clone https://github.com/appledapplesportscards-eng/Apple-Dapple-HQ.git "$HOME/AI_Business_Stack"
```

## 2. Install and start

Install [Python 3.13 or newer](https://www.python.org/downloads/macos/) and [Ollama for Mac](https://ollama.com/download/mac). Open Ollama once and finish its setup. Open a new Terminal window. Run both lines.

```bash
cd "$HOME/AI_Business_Stack"
bash setup.sh
```

The first run needs internet access and several GB of free storage for Qwen 3.5 2B. Setup builds the apple-dapple model if missing, checks the dashboard and runs two real chat tests. Wait for both draft and QA checks and the Ready message. Leave Terminal open.

## 3. Try it

Open [the local dashboard](http://127.0.0.1:8766/). Use the server URL. Opening the HTML directly skips the backend. Find **Assign a task**, select **JARVIS**, and enter “Plan a three-step checklist for my first card show.” Look for a draft and QA review. Try **Site Auditor** with “Summarize this finding in one sentence. Two links are broken.” Auto-select routes tasks based on their wording.

Press **Control-C** in Terminal to stop HQ. Next time, open Ollama and run the following.

```bash
cd "$HOME/AI_Business_Stack"
python3 -B orchestrator/server.py
```

## If you get stuck

- **404 on GitHub** — Sign in to the invited account and accept the invite, or use the ZIP.
- **Model offline** — Open Ollama, run `ollama list`, then rerun `bash setup.sh`. If an unrelated model already uses the name apple-dapple, setup preserves it. Review the Modelfile before replacing anything.
- **Address already in use** — Check [HQ health](http://127.0.0.1:8766/health). Close the earlier HQ session before starting another.
- **Check your copy** — From the project folder, run `python3 -B verify.py --chat`. For offline unit tests use `python3 -B -m unittest discover -s tests`.
- **Update a Git clone** — Stop the server, run `git pull --ff-only` from the project folder and rerun setup. Keep private files out of commits.

## Make it yours

Core chat needs no paid API key. The server creates a fresh .local-token. Keep HQ on localhost. Some tools can access local apps or send drafts when configured. Review their settings and replace sample branding, location and business prompts before use. If you need external services, copy config.example.env to .env only if missing, run `chmod 600 .env`, and supply your own credentials. Never share your configured working folder.

[Module notes](MODULES.md) cover optional voice, OCR, media, mobile and account integrations. Some controls reference apps, private artwork, templates or legacy reports from the original Mac. Those resources, private records, automation history, model weights and account connections are excluded. The dashboard setup checklist reflects the source machine. Use the verification commands above to check this installation.

### Optional Paperclip task board

Install Node.js 24 and npm. In a second Terminal run these commands from the HQ folder.

```bash
cd paperclip
npm install --no-save paperclipai@2026.1221.0
bash start.command
```

Open http://127.0.0.1:3100/ and create your own workspace. For a process agent use the absolute Python path from `command -v python3` as the executable. Supply two arguments, the absolute path to `paperclip/hq_agent.py` and an exact role name such as `JARVIS` or `Site Auditor`. Keep a multiword name together as one argument. Use Paperclip's own agent credentials. With HQ running, assign a sample task and check for a draft in review. The adapter can change issue status and add comments. Test it in a fresh workspace. No existing company, schedules, tasks or keys are imported. This optional integration has not been tested on a fresh Mac.
