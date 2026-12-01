# FormaX Air-Gapped Local LLM & Offline Video Setup Guide (Windows 10/11)

This guide explains how to run **FormaX** with **zero third-party cloud APIs** and **zero data leakage**, covering:
1. **Option A1 — Remote Two-Laptop Testing via Tailscale** (when you and your teammate are in different locations).
2. **Option A2 — Viva-Day Offline Two-Laptop Setup via Phone Hotspot** (mobile data OFF, 100% air-gapped).
3. **Option B — Single-Laptop Standalone Setup** (8 GB RAM + NVIDIA 4 GB GPU).

---

## 1. Which Local LLM + Quantization Should You Use?

| Setup | Recommended Model | Size (`Q4_K_M`) | Context (`LOCAL_LLM_NUM_CTX`) | Best For |
| :--- | :--- | :--- | :--- | :--- |
| **Two Laptops (Friend 16+ GB RAM + GPU)** | `gemma3:4b` | ~3.3 GB | `4096` (4K) | Fast **English + Hindi (Devanagari) + Punjabi (Gurmukhi)** |
| **Two Laptops (High Reasoning Backup)** | `qwen2.5:7b` | ~4.7 GB | `4096` (4K) | Extra reasoning accuracy on 16+ GB host |
| **Single Laptop (8 GB RAM + NVIDIA 4 GB GPU)** | `qwen2.5:3b` / `gemma3:4b` | ~1.9 / ~3.3 GB | `4096` (4K) | `qwen2.5:3b` for maximum RAM margin; `gemma3:4b` for Punjabi + Hindi |

> **About "Q4 Quantized + 4K Context":**
> - Running `ollama pull gemma3:4b` **already downloads the Q4 (`Q4_K_M`) 4-bit quantized build** by default (you can confirm with `ollama show gemma3:4b`).
> - FormaX **already passes `num_ctx=4096` (4K context)** on every local request via `LOCAL_LLM_NUM_CTX=4096`. Setting `OLLAMA_CONTEXT_LENGTH="4096"` on the host laptop ensures Ollama enforces 4K globally too.

---

## 2. Option A1: Remote Two-Laptop Setup via Tailscale (Windows 10/11)

### On Your Friend's Laptop (16+ GB RAM + GPU, Model Host)
1. Install Ollama from `https://ollama.com/download/windows` and pull the Q4 model once:
   ```powershell
   ollama pull gemma3:4b
   ```
2. **Quit the background Ollama tray app** (bottom-right taskbar `^` -> right-click Ollama icon -> **Quit Ollama**) so port `11434` is free.
3. Open PowerShell **as Administrator** and allow port `11434`:
   ```powershell
   New-NetFirewallRule -DisplayName "FormaX Ollama LAN" -Direction Inbound -Protocol TCP -LocalPort 11434 -Action Allow
   ```
4. Install Tailscale from `https://tailscale.com/download/windows`, sign in, and note her `100.x.y.z` Tailscale IP (`tailscale ip -4`).
5. Start Ollama in PowerShell (keep this window open):
   ```powershell
   $env:OLLAMA_HOST="0.0.0.0:11434"
   $env:OLLAMA_CONTEXT_LENGTH="4096"
   $env:OLLAMA_MAX_LOADED_MODELS="1"
   $env:OLLAMA_NUM_PARALLEL="1"
   ollama serve
   ```

### On Your Laptop (8 GB RAM + NVIDIA 4 GB GPU, FormaX Host)
1. Install Tailscale (`https://tailscale.com/download/windows`), connect to the same tailnet (or accept her machine share), and test connectivity in PowerShell:
   ```powershell
   curl.exe http://<HER_TAILSCALE_IP>:11434/api/tags
   ```
2. Install FFmpeg (one time), then **close and reopen PowerShell** so `PATH` refreshes:
   ```powershell
   winget install Gyan.FFmpeg
   ffmpeg -version
   ```
3. Inside the FormaX project root, install dependencies:
   ```powershell
   npm install
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install -r backend\requirements.txt
   ```
4. Update `.env` in your project root:
   ```env
   LLM_PROVIDER=local
   LOCAL_LLM_RUNTIME=ollama
   LOCAL_LLM_BASE_URL=http://<HER_TAILSCALE_IP>:11434
   LOCAL_LLM_MODEL=gemma3:4b
   LOCAL_LLM_NUM_CTX=4096
   LOCAL_LLM_MAX_CONCURRENCY=1
   VIDEO_PROVIDER=local
   GEMINI_API_KEY=
   ```
5. Start FormaX in your VS Code PowerShell terminal (this automatically launches both Vite on `3000` and FastAPI via `.venv\Scripts\python.exe` on `8002`):
   ```powershell
   npm run dev
   ```
   Open `http://localhost:3000/api/health` (`"llm_provider": "local"`, `"video_provider": "local"`), open `http://localhost:3000`, claim your **Initial Admin Setup** account on first sign-in (or sign in as an Operator/Reviewer), and test generating drafts + rendering an offline MP4.

---

## 3. Option A2: Viva-Day Offline Hotspot Switch (No Internet Needed)

When you and your friend are in the same room for your evaluation panel:
1. Turn on a phone **Mobile Hotspot** with **Mobile Data turned OFF** and connect both laptops to it.
2. On Friend's Laptop, run `ipconfig` to get her hotspot IPv4 (e.g., `192.168.43.105`) and keep her `ollama serve` window running.
3. On Your Laptop, change **only** `LOCAL_LLM_BASE_URL` in `.env` to `http://192.168.43.105:11434` and restart `npm run dev`.

---

## 4. Option B1: Single-Laptop Primary Setup (16+ GB RAM + GPU, Windows 10/11)

Use this setup when running **both FormaX and Ollama (`gemma3:4b`) on a single 16+ GB RAM Windows laptop** with zero two-laptop networking overhead and full AI Security + RBAC intact:

1. **Switch Ollama to localhost-only (`127.0.0.1:11434`):**
   - Stop any earlier `ollama serve` window (`Ctrl + C`) and quit the taskbar Ollama tray app if running.
   - Verify the Q4 model is present (`ollama list` — or run `ollama pull gemma3:4b`), then start Ollama bound strictly to loopback:
     ```powershell
     $env:OLLAMA_HOST="127.0.0.1:11434"
     $env:OLLAMA_CONTEXT_LENGTH="4096"
     $env:OLLAMA_MAX_LOADED_MODELS="1"
     $env:OLLAMA_NUM_PARALLEL="1"
     ollama serve
     ```
   - *(Optional)* Disconnect Tailscale in the system tray and remove the inbound firewall rule if you opened one earlier:
     ```powershell
     Remove-NetFirewallRule -DisplayName "FormaX Ollama LAN" -ErrorAction SilentlyContinue
     ```
2. **Install development tools & FFmpeg (one time), then close and reopen PowerShell + VS Code so `PATH` refreshes:**
   ```powershell
   winget install Git.Git
   winget install OpenJS.NodeJS.LTS
   winget install Python.Python.3.11
   winget install Microsoft.VisualStudioCode
   winget install Gyan.FFmpeg
   ```
   Verify `git --version`, `node -v`, `npm -v`, `python --version`, and `ffmpeg -version`.
3. **Clone from GitHub, open in VS Code, and install dependencies (`Ctrl + ~` PowerShell terminal):**
   ```powershell
   git clone <YOUR_GITHUB_REPO_URL> C:\Projects\FormaX
   code C:\Projects\FormaX
   npm install
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install -r backend\requirements.txt
   ```
4. **Create `.env` from `.env.example` and configure localhost Ollama + full AI Security:**
   ```env
   VITE_API_URL=
   VITE_USE_MOCK=false
   VITE_MOCK_AUTH=false

   LLM_PROVIDER=local
   LOCAL_LLM_RUNTIME=ollama
   LOCAL_LLM_BASE_URL=http://127.0.0.1:11434
   LOCAL_LLM_MODEL=gemma3:4b
   LOCAL_LLM_NUM_CTX=4096
   LOCAL_LLM_MAX_CONCURRENCY=1

   VIDEO_PROVIDER=local
   GEMINI_API_KEY=

   ENABLE_PII_REDACTION=true
   RATE_LIMIT_ENABLED=true
   ```
5. **Start FormaX and test end-to-end offline:**
   - Run `npm run dev` in VS Code (`http://localhost:3000` UI + `http://127.0.0.1:8002` FastAPI).
   - Visit `http://localhost:3000/api/health`, then open `http://localhost:3000`, click **Sign in**, complete **Initial Admin Setup**, and create separate **Operator** and **Reviewer** accounts under **Users**.
   - Test PII redaction & prompt-injection defense as Operator, then sign in as Reviewer under **History** to **Edit**, **Approve**, export **`.pptx`**, and **Render MP4** with Airplane Mode ON.

---

## 5. Option B2: Single-Laptop Standalone Backup (8 GB RAM + NVIDIA 4 GB GPU)

If demoing on an 8 GB RAM laptop:
1. Install Ollama + FFmpeg, quit the Ollama tray app, and run `ollama pull qwen2.5:3b` (or `ollama pull gemma3:4b`).
2. Start Ollama in PowerShell:
   ```powershell
   $env:OLLAMA_HOST="127.0.0.1:11434"
   $env:OLLAMA_CONTEXT_LENGTH="4096"
   $env:OLLAMA_MAX_LOADED_MODELS="1"
   $env:OLLAMA_NUM_PARALLEL="1"
   ollama serve
   ```
3. Set `LOCAL_LLM_BASE_URL=http://127.0.0.1:11434` and `LOCAL_LLM_MODEL=qwen2.5:3b` (or `gemma3:4b`) in `.env`, close heavy browser tabs, turn on Airplane Mode, and run `npm run dev`.

> **Security Note:** FormaX restricts `LOCAL_LLM_BASE_URL` to loopback (`127.0.0.1` / `localhost`), private RFC1918 LAN IPs (`192.168.x.x`, `10.x.x.x`, `172.16–31.x.x`), and Tailscale peers (`100.64.0.0/10` and `*.ts.net`) to prevent accidental data leakage to external servers.

---

## 6. Panel Evaluation Defense: *"Isn't This Just Calling an API?"*

During your viva, demonstrate live with internet data turned **OFF** and highlight the 7 deterministic systems layers built around the swappable inference engine:
1. **Ingestion & Normalization:** Layout cleanup, speaker transcript parsing, and content classification before prompting.
2. **Zero-Trust Security Firewall:** Regex + entropy PII masking (`[REDACTED]`), prompt-injection scoring (`allow` / `review` / `block`), rate limiting, and audit logs.
3. **Untrusted-Content Sandboxing:** `<untrusted_source_content>` XML prompt isolation.
4. **Post-LLM Hallucination & Script Validator:** Source-window word-overlap checks, structural validation, and Devanagari/Gurmukhi Unicode verification.
5. **Human-in-the-Loop Governance:** Operator vs. Reviewer separation, SQLite persistence, and edit-invalidation locks.
6. **Offline Multi-Modal Compilers:** Programmatic `.pptx` generator (`python-pptx`) and local `Pillow + FFmpeg` MP4 synthesizer.
7. **Provider-Agnostic Strategy Pattern:** Clean toggle between `local`, `gemini`, and `template` modes.
