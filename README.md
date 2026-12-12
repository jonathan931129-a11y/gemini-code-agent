# gemini-code-agent (GUI + Único `.exe`)

Agente de IA de escritorio estilo Claude Code con interfaz gráfica fluida (`CustomTkinter`), compilable en un **único ejecutable `.exe`** que al abrirse por primera vez te pide tus tokens (`GEMINI_API_KEY` y opcionalmente `GITHUB_TOKEN`), los guarda localmente en `~/.gemini-code/.env` y queda listo para programar tu equipo, otros dispositivos conectados (SSH, ADB, USB/Serial) y autorreprogramarse.

## Cómo obtener tu `.exe` único en 2 minutos (usando tu GitHub)

1. Descomprime `gemini-code-agent.zip` y sube la carpeta a un repositorio nuevo en tu GitHub (`jonathan931129-a11y`):
   ```bash
   git init
   git add .
   git commit -m "Versión GUI en un solo ejecutable"
   git branch -M main
   git remote add origin https://github.com/jonathan931129-a11y/gemini-code-agent.git
   git push -u origin main
   ```
2. En GitHub, abre la pestaña **Actions** → entra a la ejecución **Build Single-File GUI Executable** → descarga el artefacto **`gemini-code-windows-exe`** (contiene tu `gemini-code.exe` único).
3. Haz doble clic en `gemini-code.exe`:
   - La primera vez abrirá la ventana **Configura tus Tokens**.
   - Pega tu `GEMINI_API_KEY` (y opcionalmente tu `GITHUB_TOKEN`), pulsa **Guardar y comenzar** y ya queda todo guardado para los siguientes usos.

> Si prefieres compilarlo directamente en tu PC con Windows: ejecuta `pip install -r requirements.txt` y luego `python build_exe.py` (el `.exe` quedará en `dist/gemini-code.exe`).
