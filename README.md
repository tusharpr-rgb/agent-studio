# Agent Studio

Single-window Windows desktop AI coding agent. Electron + React window, Python engine as a local background
process, models through your AI Gateway (`http://127.0.0.1:4000/v1`) or any OpenAI-compatible provider.

## Install (Hinglish)
1. GitHub > **Actions** > latest **Windows installer** run > **Artifacts** > `AgentStudio-Windows-Installer` download karo.
2. Zip kholo, `AgentStudio-Setup-0.1.0.exe` chalao. Installer signed nahi hai, isliye SmartScreen warning aayegi:
   *More info > Run anyway* (sirf tabhi jab file aapne apne hi repo se li ho).
3. AI Gateway chalu rakho, app kholo, *Open project*, model chuno, kaam likho.
4. Browser check ke liye Microsoft Edge (Windows mein pehle se hota hai), git features ke liye Git chahiye.
   Project chalane ke liye uske tools (Node, Python, database) PC par hone chahiye.

## Develop
    pip install -r backend/requirements.txt pytest
    cd app && npm ci && npm start
    python -m pytest backend/tests

## Safety limits, stated plainly
- File tools are locked to the open project and refuse `.env`, keys and credential stores.
- Terminal commands are **not sandboxed**. Obvious secret access is refused and every agent command needs your
  approval, but a command you approve runs with your own Windows permissions. Read it before approving.
- "Allow for this session" means exactly that: for file edits, or mouse/keyboard, you will not be asked again.
- Screenshots in Computer Control mode are sent to your model provider. Sensitive-window blocking is by window
  title only and cannot catch everything, so close private windows first.
