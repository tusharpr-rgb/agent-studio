# Setup: shuru se (Windows 10/11)

## 1. Ek baar ke tools
PowerShell kholo aur chalao:

    winget install Python.Python.3.12
    winget install OpenJS.NodeJS.LTS
    winget install Git.Git

Phir PC restart karo (ya kam se kam naya PowerShell kholo).

## 2. Installer banao
1. `agent-studio.zip` ko Extract All karo, jaise `D:\agent-studio` mein.
2. `BUILD-WINDOWS.bat` par double-click. Internet chahiye, kaafi download hoga.
3. Ant mein `app\release` khulega. `AgentStudio-Setup-0.1.0.exe` chalao.
4. SmartScreen warning (installer signed nahi hai): *More info > Run anyway*.

"Cannot create symbolic link" error aaye to Settings mein *Developer Mode* on karke dobara chalao.

## 3. Pehli baar
1. AI Gateway (LiteLLM, port 4000) pehle chalu karo, jaise CLI agent ke liye karte ho.
2. Agent Studio kholo > **Providers** > Local AI Gateway > **Edit / add key** > `LITELLM_MASTER_KEY` daalo > Save.
3. **Models**: apna model chuno. Backup ke liye dusre model par **+ Fallback**.
4. **Projects > Open folder**: `D:\AI-Agent-Workspace` (ho to apne aap khulta hai).
5. Agent panel mein likho: `Explain this project`.

## 4. PC control
1. Upar mode mein **Computer Control** chuno, vision wala model lo (Models > Test vision).
2. Pehle chhota kaam do: `Notepad kholo aur "hello" likho`.
3. Har step par approval aayega. *Allow for this session* se mouse/keyboard ke liye baar-baar nahi puchega.
4. Rokna: **Ctrl+Alt+S**, chhoti red bar ka **Stop**, ya mouse screen ke kone mein le jao.

Kya nahi karega: password daalna, UAC/admin prompt, dusri monitor. Banking, password manager aur private
windows band rakho, kyunki screenshots model provider ko jaate hain.
File tools sirf khule project folder mein chalte hain; baaki PC mouse/keyboard se chalta hai.
