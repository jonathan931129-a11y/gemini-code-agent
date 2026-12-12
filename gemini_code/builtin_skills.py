from __future__ import annotations

from .config import get_skills_dir

BUILTIN_SKILLS: dict[str, tuple[str, str]] = {
    "pbix_engineer": (
        "Inspecciona, edita Report/Layout y crea/modifica medidas DAX en .pbix, .pbit o .pbip (JSON directo o vía pbi-tools / TabularEditor + puerto local de Power BI) (ARGS: {action, path, table, measure, expression, old_text, new_text}).",
        '''import json, os, shutil, subprocess, tempfile, zipfile
from pathlib import Path

action = ARGS.get("action", "inspect")
pbix = Path(ARGS.get("path", "")).expanduser().resolve() if ARGS.get("path") else None

def _find_tabular_editor():
    for cand in (
        shutil.which("TabularEditor"),
        shutil.which("TabularEditor.exe"),
        r"C:\Program Files (x86)\Tabular Editor\TabularEditor.exe",
        r"C:\Program Files\Tabular Editor\TabularEditor.exe",
    ):
        if cand and Path(cand).exists():
            return str(cand)
    return ""

def _find_pbi_local_port():
    ws = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Power BI Desktop" / "AnalysisServicesWorkspaces"
    if not ws.exists():
        return ""
    ports = sorted(ws.rglob("msmdsrv.port.txt"), key=lambda x: x.stat().st_mtime, reverse=True)
    for pf in ports:
        val = pf.read_bytes().decode("utf-16-le", errors="ignore").strip().replace(chr(0), "")
        if val.isdigit():
            return val
    return ""

if action == "install_tools":
    res = subprocess.run("winget install -e --id TabularEditor.TabularEditor2 --accept-source-agreements --accept-package-agreements", shell=True, capture_output=True, text=True)
    print(f"Exit {res.returncode}" + chr(10) + (res.stdout + res.stderr)[-2500:])
    raise SystemExit(0)

if not pbix or not pbix.is_file():
    print(f"Error: no existe {pbix}")
    raise SystemExit(1)

if action == "inspect":
    with zipfile.ZipFile(pbix, "r") as zf:
        names = zf.namelist()
        print("Archivos internos:", [n for n in names if not n.startswith("Report/StaticResources")][:25])
        if "Report/Layout" in names:
            layout = json.loads(zf.read("Report/Layout").decode("utf-16-le", errors="ignore"))
            for s in layout.get("sections", []):
                print(f"Página: {s.get('displayName')} ({len(s.get('visualContainers', []))} visuales)")
        if "DataModelSchema" in names:
            schema = json.loads(zf.read("DataModelSchema").decode("utf-16-le", errors="ignore"))
            for t in schema.get("model", {}).get("tables", [])[:20]:
                print(f"Tabla: {t.get('name')} | Medidas: {[m.get('name') for m in t.get('measures', [])]}")
        elif "DataModel" in names:
            print("Modelo binario (DataModel ABF). TabularEditor:", _find_tabular_editor() or "no", "| Puerto PBI activo:", _find_pbi_local_port() or "no")

elif action in {"edit_layout_text", "edit_dax_measure", "upsert_dax_measure"}:
    with zipfile.ZipFile(pbix, "r") as zf:
        names = zf.namelist()

    if action in {"edit_dax_measure", "upsert_dax_measure"} and "DataModelSchema" not in names:
        table = ARGS.get("table", "")
        measure = ARGS.get("measure", "")
        expr = ARGS.get("expression", ARGS.get("new_text", ""))
        te = _find_tabular_editor()
        port = _find_pbi_local_port()
        if te and port and table and measure and expr:
            cs = (
                f'var t = Model.Tables["{table}"];\\n'
                f'var m = t.Measures.Contains("{measure}") ? t.Measures["{measure}"] : t.AddMeasure("{measure}");\\n'
                f'm.Expression = @"{expr.replace(chr(34), chr(34)*2)}";\\n'
            )
            with tempfile.NamedTemporaryFile("w", suffix=".csx", delete=False, encoding="utf-8") as sf:
                sf.write(cs)
                script_path = sf.name
            res = subprocess.run(f'"{te}" "localhost:{port}" -S "{script_path}" -D', shell=True, capture_output=True, text=True)
            Path(script_path).unlink(missing_ok=True)
            print(f"TabularEditor Exit {res.returncode} (puerto {port})" + chr(10) + (res.stdout + res.stderr)[-2500:])
            raise SystemExit(0)
        pbi_tools = shutil.which("pbi-tools")
        if pbi_tools:
            work = pbix.parent / (pbix.stem + "_src")
            subprocess.run(f'"{pbi_tools}" extract "{pbix}" -extractFolder "{work}"', shell=True, check=False)
            print("Extraído con pbi-tools en:", work, "(edita TMDL/JSON y recompila con pbi-tools compile).")
            raise SystemExit(0)
        print("Este .pbix tiene DataModel binario. Para editar medidas DAX: 1) Ejecuta pbix_engineer(action='install_tools') para instalar TabularEditor2 y abre el .pbix en Power BI Desktop para conectarme directo al puerto local, o 2) Guárdalo como .pbip/.pbit.")
        raise SystemExit(1)

    old_txt = ARGS.get("old_text", "")
    new_txt = ARGS.get("new_text", "")
    if not old_txt:
        print("Error: falta old_text en ARGS")
        raise SystemExit(1)
    backup = pbix.with_suffix(".pbix.bak")
    shutil.copy2(pbix, backup)
    tmp_zip = pbix.with_suffix(".pbix.tmp")
    target_entry = "Report/Layout" if action == "edit_layout_text" else "DataModelSchema"
    modified = False
    with zipfile.ZipFile(pbix, "r") as zin, zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "SecurityBindings":
                continue
            data = zin.read(item.filename)
            if item.filename == target_entry:
                txt = data.decode("utf-16-le", errors="ignore")
                if old_txt in txt:
                    data = txt.replace(old_txt, new_txt).encode("utf-16-le")
                    modified = True
            zout.writestr(item, data)
    if modified:
        shutil.move(str(tmp_zip), str(pbix))
        print(f"PBIX actualizado ({target_entry}). Respaldo en {backup.name}")
    else:
        tmp_zip.unlink(missing_ok=True)
        print(f"No se encontró '{old_txt}' en {target_entry}.")
''',
    ),
    "virtual_browser_learner": (
        "Navegador virtual headless (Playwright/Edge/Chrome) que lee páginas, extrae botones/inputs para razonar, aprende flujos o historial de tu navegador local y los reproduce autónomamente (ARGS: {action, url, flow_name, steps, browser, limit}).",
        '''import html, json, os, re, shutil, sqlite3, subprocess, tempfile, urllib.request
from pathlib import Path

action = ARGS.get("action", "browse_read")
flows_file = Path.home() / ".gemini-code" / "browser_flows.json"
flows_file.parent.mkdir(parents=True, exist_ok=True)

def _load_flows():
    if flows_file.exists():
        try:
            return json.loads(flows_file.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}

def _find_chromium():
    for cand in (
        shutil.which("msedge"),
        shutil.which("chrome"),
        r"C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
        r"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    ):
        if cand and Path(cand).exists():
            return str(cand)
    return ""

def _parse_dom(raw_html):
    links = re.findall(r'<a[^>]+href=["\\\'](.*?)["\\\'][^>]*>(.*?)</a>', raw_html, re.S | re.I)
    inputs = re.findall(r'<input[^>]*>', raw_html, re.I)
    buttons = re.findall(r'<button[^>]*>(.*?)</button>', raw_html, re.S | re.I)
    clean = re.sub(r"<(script|style)[^>]*>.*?</\\1>", " ", raw_html, flags=re.S | re.I)
    clean = re.sub(r"<[^>]+>", " ", clean)
    clean = re.sub(r"\\s+", " ", html.unescape(clean)).strip()
    return {
        "text": clean[:2500],
        "links": [(re.sub(r"<[^>]+>", "", t).strip()[:50], u) for u, t in links[:20] if u],
        "buttons": [re.sub(r"<[^>]+>", "", b).strip()[:40] for b in buttons[:15]],
        "inputs_count": len(inputs),
    }

if action == "check_env":
    for mod in ("playwright", "selenium"):
        try:
            __import__(mod)
            print(f"{mod}: instalado")
        except ImportError:
            print(f"{mod}: no")
    print("Navegador local:", _find_chromium() or "no detectado")
    print("Flujos guardados:", list(_load_flows().keys()))

elif action == "learn_history":
    browser = ARGS.get("browser", "edge").lower()
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    hist_paths = {
        "edge": local / "Microsoft" / "Edge" / "User Data" / "Default" / "History",
        "chrome": local / "Google" / "Chrome" / "User Data" / "Default" / "History",
    }
    src = hist_paths.get(browser)
    if not src or not src.exists():
        print(f"No se encontró historial de {browser} en {src}")
        raise SystemExit(1)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".db") as tmp:
        tmp_path = Path(tmp.name)
    try:
        shutil.copy2(src, tmp_path)
        conn = sqlite3.connect(str(tmp_path))
        rows = conn.execute(
            "SELECT url, title, visit_count FROM urls ORDER BY last_visit_time DESC LIMIT ?",
            (int(ARGS.get("limit", 15)),),
        ).fetchall()
        conn.close()
        for url, title, cnt in rows:
            print(f"[{cnt}x] {title[:60]} -> {url[:110]}")
    finally:
        tmp_path.unlink(missing_ok=True)

elif action == "save_flow":
    name = ARGS.get("flow_name", "flujo_1")
    flows = _load_flows()
    flows[name] = ARGS.get("steps", [])
    flows_file.write_text(json.dumps(flows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Flujo '{name}' aprendido y guardado ({len(flows[name])} pasos).")

elif action == "browse_read":
    url = ARGS.get("url", "")
    if not url:
        print("Error: falta url en ARGS")
        raise SystemExit(1)
    raw = ""
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            br = p.chromium.launch(headless=True)
            page = br.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=25000)
            raw = page.content()
            br.close()
    except Exception:
        exe = _find_chromium()
        if exe:
            res = subprocess.run([exe, "--headless", "--disable-gpu", "--dump-dom", url], capture_output=True, text=True, timeout=25)
            raw = res.stdout
        if not raw:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 gemini-code"})
            raw = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", errors="replace")
    parsed = _parse_dom(raw)
    print(json.dumps(parsed, ensure_ascii=False, indent=2)[:3500])

elif action == "run_flow":
    name = ARGS.get("flow_name", "")
    steps = ARGS.get("steps") or _load_flows().get(name, [])
    if not steps:
        print("No hay pasos ni flujo guardado con ese nombre.")
        raise SystemExit(1)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Para ejecutar clics/formularios en el navegador virtual instala: pip install playwright && playwright install chromium")
        raise SystemExit(1)
    with sync_playwright() as p:
        br = p.chromium.launch(headless=True)
        page = br.new_page()
        for idx, st in enumerate(steps, 1):
            op = st.get("op", "")
            if op == "goto":
                page.goto(st["url"], wait_until="domcontentloaded", timeout=25000)
            elif op == "click":
                page.click(st["selector"], timeout=10000)
            elif op == "fill":
                page.fill(st["selector"], st.get("value", ""), timeout=10000)
            elif op == "wait":
                page.wait_for_timeout(int(st.get("ms", 1000)))
            print(f"Paso {idx} ({op}): OK -> {page.url}")
        parsed = _parse_dom(page.content())
        print("Estado final:", json.dumps(parsed, ensure_ascii=False)[:1800])
        br.close()
''',
    ),
    "adb_fastboot_mtk": (
        "Diagnóstico avanzado ADB/Fastboot/MediaTek, lectura de propiedades/logcat, reinicio a bootloader/recovery y flasheo o sideload autorizado (ARGS: {action, serial, mode, partition, image_path}).",
        '''import shutil, subprocess

def run(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=60)

action = ARGS.get("action", "diagnose")
serial = ARGS.get("serial", "")
s_flag = f'-s "{serial}" ' if serial else ""

if action == "diagnose":
    for tool in ("adb", "fastboot", "mtk"):
        print(f"Tool {tool}:", shutil.which(tool) or "no instalado")
    print("\\n--- ADB Devices ---\\n" + run("adb devices -l").stdout.strip())
    print("\\n--- Fastboot Devices ---\\n" + run("fastboot devices").stdout.strip())
    props = ["ro.product.model", "ro.hardware", "ro.board.platform", "ro.boot.flash.locked", "ro.build.version.release"]
    for p in props:
        val = run(f"adb {s_flag}shell getprop {p}").stdout.strip()
        if val:
            print(f"{p}: {val}")

elif action == "logs":
    print(run(f"adb {s_flag}logcat -d -v time *:E").stdout[-3500:])

elif action == "reboot":
    mode = ARGS.get("mode", "bootloader")
    print(run(f"adb {s_flag}reboot {mode}").stdout or f"Reiniciando a {mode}...")

elif action == "sideload":
    pkg = ARGS.get("image_path", "")
    print(run(f'adb {s_flag}sideload "{pkg}"').stdout)

elif action == "flash":
    part = ARGS.get("partition", "")
    img = ARGS.get("image_path", "")
    if not part or not img:
        print("Error: especifica partition e image_path")
    else:
        res = run(f'fastboot {s_flag}flash {part} "{img}"')
        print(res.stdout + "\\n" + res.stderr)
''',
    ),
    "app_apk_builder": (
        "Compila programas (.exe, Java Maven/Gradle/JAR, C/C++, Rust), APKs Android (Gradle/Flutter), apps HTML/Web (estáticas o Vite/React/Node) y objetos visuales Power BI (.pbiviz) (ARGS: {action, path, entry, mode, install_adb}).",
        '''import shutil, subprocess
from pathlib import Path

action = ARGS.get("action", "check_env")
proj = Path(ARGS.get("path", ".")).expanduser().resolve()

if action == "check_env":
    tools = [
        "pyinstaller", "nuitka", "gcc", "g++", "cargo", "javac", "jar", "mvn",
        "gradle", "flutter", "node", "npm", "npx", "tsc", "pbiviz",
        "adb", "apksigner", "keytool",
    ]
    for t in tools:
        print(f"{t}: {shutil.which(t) or 'no'}")

elif action == "build_exe":
    entry = ARGS.get("entry", "run_app.py")
    name = ARGS.get("name", proj.name)
    cmd = f'pyinstaller --noconfirm --onefile --windowed --name "{name}" "{entry}"'
    res = subprocess.run(cmd, shell=True, cwd=str(proj), capture_output=True, text=True)
    print(f"Exit {res.returncode}\\n{(res.stdout + res.stderr)[-2500:]}")

elif action == "build_java":
    if (proj / "pom.xml").exists() and shutil.which("mvn"):
        cmd = "mvn -B clean package -DskipTests"
    elif (proj / "gradlew.bat").exists() or (proj / "gradlew").exists():
        gw = "gradlew.bat" if (proj / "gradlew.bat").exists() else "./gradlew"
        cmd = f"{gw} build -x test"
    elif (proj / "build.gradle").exists() and shutil.which("gradle"):
        cmd = "gradle build -x test"
    else:
        java_files = [str(p) for p in proj.rglob("*.java")]
        if not java_files:
            print("No se encontraron archivos .java, pom.xml ni build.gradle en", proj)
            raise SystemExit(1)
        out_dir = proj / "build_classes"
        out_dir.mkdir(exist_ok=True)
        cmd = f'javac -d "{out_dir}" ' + " ".join(f'"{f}"' for f in java_files[:100])
    res = subprocess.run(cmd, shell=True, cwd=str(proj), capture_output=True, text=True)
    print(f"Java Exit {res.returncode}\\n{(res.stdout + res.stderr)[-2500:]}")
    jars = list(proj.rglob("*.jar"))
    if jars:
        print("JAR generado:", max(jars, key=lambda p: p.stat().st_mtime))

elif action == "build_apk":
    mode = ARGS.get("mode", "Debug")
    gradlew = proj / ("gradlew.bat" if (proj / "gradlew.bat").exists() else "gradlew")
    if gradlew.exists():
        cmd = f'"{gradlew}" assemble{mode}'
    elif (proj / "pubspec.yaml").exists() and shutil.which("flutter"):
        cmd = f"flutter build apk --{mode.lower()}"
    else:
        print("No se encontró gradlew ni proyecto Flutter en", proj)
        raise SystemExit(1)
    res = subprocess.run(cmd, shell=True, cwd=str(proj), capture_output=True, text=True)
    print(f"Build Exit {res.returncode}\\n{(res.stdout + res.stderr)[-2500:]}")
    apks = list(proj.rglob("*.apk"))
    if apks:
        latest_apk = max(apks, key=lambda p: p.stat().st_mtime)
        print("APK generado:", latest_apk)
        if ARGS.get("install_adb"):
            inst = subprocess.run(f'adb install -r "{latest_apk}"', shell=True, capture_output=True, text=True)
            print("ADB install:", inst.stdout, inst.stderr)

elif action == "build_html":
    pkg_json = proj / "package.json"
    if pkg_json.exists() and shutil.which("npm"):
        if not (proj / "node_modules").exists():
            subprocess.run("npm install", shell=True, cwd=str(proj), capture_output=True, text=True)
        res = subprocess.run("npm run build", shell=True, cwd=str(proj), capture_output=True, text=True)
        print(f"HTML/Web Build Exit {res.returncode}\\n{(res.stdout + res.stderr)[-2500:]}")
        for out_name in ("dist", "build", "out"):
            out_dir = proj / out_name
            if out_dir.is_dir():
                print("Carpeta compilada:", out_dir)
    else:
        htmls = list(proj.rglob("*.html"))
        print(f"Proyecto HTML estático ({len(htmls)} archivos .html):", [str(h.relative_to(proj)) for h in htmls[:20]])

elif action == "build_pbiviz":
    if not (proj / "pbiviz.json").exists():
        print("Error: no se encontró pbiviz.json en", proj)
        raise SystemExit(1)
    if not (proj / "node_modules").exists() and shutil.which("npm"):
        subprocess.run("npm install", shell=True, cwd=str(proj), capture_output=True, text=True)
    cmd = "pbiviz package" if shutil.which("pbiviz") else "npx powerbi-visuals-tools package"
    res = subprocess.run(cmd, shell=True, cwd=str(proj), capture_output=True, text=True)
    print(f"PBIVIZ Exit {res.returncode}\\n{(res.stdout + res.stderr)[-2500:]}")
    pbiviz_files = list((proj / "dist").rglob("*.pbiviz")) if (proj / "dist").exists() else list(proj.rglob("*.pbiviz"))
    if pbiviz_files:
        latest = max(pbiviz_files, key=lambda p: p.stat().st_mtime)
        print("Objeto visual Power BI compilado:", latest)
''',
    ),
    "oracle_sap_enterprise": (
        "Conecta y consulta Oracle DB (oracledb/sqlplus) y SAP (OData/REST o pyrfc/BAPI), verifica entorno empresarial y exporta resultados a CSV (ARGS: {action, dsn, user, password, query, sap_url, output_csv}).",
        '''import base64, csv, json, shutil, subprocess, urllib.request

action = ARGS.get("action", "check_env")

if action == "check_env":
    print("sqlplus:", shutil.which("sqlplus") or "no")
    print("tnsping:", shutil.which("tnsping") or "no")
    for mod in ("oracledb", "cx_Oracle", "pyrfc", "openpyxl"):
        try:
            __import__(mod)
            print(f"python {mod}: instalado")
        except ImportError:
            print(f"python {mod}: no")

elif action == "oracle_query":
    dsn = ARGS.get("dsn", "")
    user = ARGS.get("user", "")
    pwd = ARGS.get("password", "")
    sql = ARGS.get("query", "SELECT banner FROM v$version")
    try:
        import oracledb
        with oracledb.connect(user=user, password=pwd, dsn=dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                cols = [d[0] for d in cur.description] if cur.description else []
                rows = cur.fetchmany(200)
                print("Columnas:", cols)
                for r in rows[:20]:
                    print(r)
                if ARGS.get("output_csv") and cols:
                    with open(ARGS["output_csv"], "w", encoding="utf-8", newline="") as f:
                        w = csv.writer(f)
                        w.writerow(cols)
                        w.writerows(rows)
                    print("Exportado a:", ARGS["output_csv"])
    except ImportError:
        if shutil.which("sqlplus"):
            res = subprocess.run(f'sqlplus -S "{user}/{pwd}@{dsn}"', input=f"SET PAGESIZE 50 LINESIZE 200\\n{sql};\\nEXIT;\\n", shell=True, capture_output=True, text=True)
            print((res.stdout + res.stderr)[:3500])
        else:
            print("Instala 'pip install oracledb' o configura Oracle Instant Client (sqlplus).")

elif action == "sap_odata":
    url = ARGS.get("sap_url", "")
    user = ARGS.get("user", "")
    pwd = ARGS.get("password", "")
    if not url:
        print("Error: especifica sap_url (endpoint OData/REST de SAP)")
        raise SystemExit(1)
    headers = {"Accept": "application/json"}
    if user:
        token = base64.b64encode(f"{user}:{pwd}".encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {token}"
    req = urllib.request.Request(url, headers=headers)
    raw = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", errors="replace")
    data = json.loads(raw)
    print(json.dumps(data, ensure_ascii=False, indent=2)[:3500])
''',
    ),
    "data_etl_pro": (
        "Perfilado, limpieza de duplicados/nulos y conversión rápida de CSV, JSON y SQLite sin saturar tokens (ARGS: {action, path, output_path}).",
        '''import csv
from pathlib import Path

action = ARGS.get("action", "profile")
src = Path(ARGS.get("path", "")).expanduser().resolve()
if not src.is_file():
    print(f"Error: no existe {src}")
    raise SystemExit(1)

if src.suffix.lower() == ".csv":
    with src.open("r", encoding="utf-8", errors="replace", newline="") as f:
        rows = list(csv.reader(f))
    header, body = (rows[0], rows[1:]) if rows else ([], [])
    if action == "clean_duplicates":
        out = Path(ARGS.get("output_path") or src.with_stem(src.stem + "_clean"))
        seen, unique = set(), []
        for r in body:
            t = tuple(c.strip() for c in r)
            if t not in seen:
                seen.add(t)
                unique.append(list(t))
        with out.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(unique)
        print(f"Limpio: {len(body)} -> {len(unique)} filas en {out}")
    else:
        nulls = {h: sum(1 for r in body if i >= len(r) or not r[i].strip()) for i, h in enumerate(header)}
        print(f"Filas: {len(body)} | Columnas: {header} | Vacíos: {nulls}")
''',
    ),
    "pc_sysadmin_pro": (
        "Auditoría de procesos RAM/CPU, puertos abiertos, servicios de Windows y archivos pesados en disco (ARGS: {action, path}).",
        '''import platform, subprocess
from pathlib import Path

action = ARGS.get("action", "top_processes")
if action == "top_processes":
    cmd = 'powershell -NoProfile -Command "Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 15 Name,Id,@{N=\\"MB\\";E={[math]::Round($_.WorkingSet64/1MB,1)}} | Format-Table -Auto"' if platform.system() == "Windows" else "ps aux --sort=-%mem | head -n 15"
    print(subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout[:3500])
elif action == "ports":
    cmd = "netstat -ano | findstr LISTENING" if platform.system() == "Windows" else "ss -tulnp"
    print(subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout[:3500])
elif action == "heavy_files":
    root = Path(ARGS.get("path", ".")).expanduser().resolve()
    files = sorted((p for p in root.rglob("*") if p.is_file()), key=lambda p: p.stat().st_size, reverse=True)[:15]
    for f in files:
        print(f"{round(f.stat().st_size / (1024*1024), 2)} MB -> {f}")
''',
    ),
    "docker_devops_pro": (
        "Inspección de contenedores Docker, imágenes, logs recientes y compilación de docker-compose (ARGS: {action, container, path}).",
        '''import shutil, subprocess
from pathlib import Path

if not shutil.which("docker"):
    print("Docker no está instalado o no está en PATH.")
    raise SystemExit(1)

action = ARGS.get("action", "ps")
if action == "ps":
    print(subprocess.run("docker ps -a --format 'table {{.Names}}\\t{{.Status}}\\t{{.Ports}}'", shell=True, capture_output=True, text=True).stdout[:3500])
elif action == "logs":
    c = ARGS.get("container", "")
    print(subprocess.run(f'docker logs --tail 80 "{c}"', shell=True, capture_output=True, text=True).stdout[:3500])
elif action == "compose_up":
    root = Path(ARGS.get("path", ".")).expanduser().resolve()
    res = subprocess.run("docker compose up -d --build", shell=True, cwd=str(root), capture_output=True, text=True)
    print((res.stdout + res.stderr)[-2500:])
''',
    ),
    "web_automation_pro": (
        "Extracción estructurada de enlaces/texto y pruebas E2E automatizadas (webapp-testing) de apps web (ARGS: {url, mode}).",
        '''import html, re, time, urllib.request

url = ARGS.get("url", "")
mode = ARGS.get("mode", "links")
if not url:
    print("Error: falta url")
    raise SystemExit(1)

if mode == "test_webapp":
    t0 = time.time()
    try:
        from playwright.sync_api import sync_playwright
        errors = []
        with sync_playwright() as pw:
            br = pw.chromium.launch(headless=True)
            page = br.new_page()
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
            resp = page.goto(url, wait_until="networkidle", timeout=25000)
            title = page.title()
            links = page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))")
            br.close()
        print(f"HTTP {resp.status if resp else '?'} | {round((time.time()-t0)*1000)}ms | Título: {title}")
        print(f"Enlaces: {len(links)} | Errores JS/Consola: {len(errors)}")
        for e in errors[:10]:
            print(" -", e)
        raise SystemExit(0)
    except Exception as exc:
        print("Playwright fallback HTTP:", exc)

req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 gemini-code"})
raw = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", errors="replace")
if mode == "links":
    links = re.findall(r'href=["\\'](.*?)["\\']', raw, re.I)
    print("\\n".join(dict.fromkeys(links[:40])))
else:
    txt = re.sub(r"<(script|style)[^>]*>.*?</\\1>", " ", raw, flags=re.S | re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    print(re.sub(r"\\s+", " ", html.unescape(txt)).strip()[:3500])
''',
    ),
    "git_project_architect": (
        "Audita un repositorio local: estado git, compilación de archivos Python y ejecución rápida de pruebas (ARGS: {path}).",
        '''import subprocess
from pathlib import Path

root = Path(ARGS.get("path", ".")).expanduser().resolve()
for cmd in ("git status -sb", "python -m compileall -q .", "python -m unittest discover -s tests -v"):
    res = subprocess.run(cmd, shell=True, cwd=str(root), capture_output=True, text=True)
    print(f"$ {cmd} (exit {res.returncode})" + chr(10) + (res.stdout + res.stderr)[:1500])
''',
    ),
    "excel_office_pro": (
        "Inspecciona, audita fórmulas (#REF!/#DIV/0!), exporta a CSV o crea libros Excel (.xlsx) ejecutivos con gráficos nativos (ARGS: {action, path, sheet, output_csv, output_path, title, headers, rows}).",
        '''import csv
from pathlib import Path

action = ARGS.get("action", "inspect")
if action == "create_executive":
    import openpyxl
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Font, PatternFill
    out = Path(ARGS.get("output_path", "reporte_ejecutivo.xlsx")).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = ARGS.get("sheet", "Resumen")
    headers = ARGS.get("headers") or ["Categoría", "Actual", "Meta"]
    rows = ARGS.get("rows") or [["Ventas", 120000, 100000], ["Margen", 45000, 40000], ["Retención", 92, 90]]
    ws.append(headers + ["Cumplimiento %"])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1E3A8A")
    for idx, r in enumerate(rows, start=2):
        ws.append(list(r) + [f"=IF(C{idx}=0,0,B{idx}/C{idx})"])
        ws[f"D{idx}"].number_format = "0.0%"
    chart = BarChart()
    chart.title = ARGS.get("title", "Desempeño Ejecutivo")
    data = Reference(ws, min_col=2, min_row=1, max_col=3, max_row=len(rows) + 1)
    cats = Reference(ws, min_col=1, min_row=2, max_row=len(rows) + 1)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(cats)
    ws.add_chart(chart, "F2")
    wb.save(out)
    print("Excel ejecutivo creado:", out)
    raise SystemExit(0)

src = Path(ARGS.get("path", "")).expanduser().resolve()
if not src.is_file():
    print(f"Error: no existe {src}")
    raise SystemExit(1)

if src.suffix.lower() in {".xlsx", ".xlsm"}:
    import openpyxl
    wb = openpyxl.load_workbook(src, read_only=True, data_only=(action != "audit_formulas"))
    if action == "export_csv":
        ws = wb[ARGS.get("sheet") or wb.sheetnames[0]]
        out = Path(ARGS.get("output_csv") or src.with_suffix(".csv"))
        with out.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            for row in ws.iter_rows(values_only=True):
                w.writerow(list(row))
        print(f"Hoja '{ws.title}' exportada a {out}")
    elif action == "audit_formulas":
        errs = []
        for name in wb.sheetnames:
            ws = wb[name]
            for r_i, row in enumerate(ws.iter_rows(values_only=True), 1):
                for c_i, val in enumerate(row, 1):
                    if isinstance(val, str) and any(e in val for e in ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A")):
                        errs.append(f"{name}!R{r_i}C{c_i}: {val}")
        print(f"Errores de fórmula encontrados: {len(errs)}")
        for e in errs[:30]:
            print(" -", e)
    else:
        for name in wb.sheetnames:
            ws = wb[name]
            first = next(ws.iter_rows(min_row=1, max_row=2, values_only=True), ())
            print(f"Hoja: {name} | Encabezado: {list(first)[:12]}")
elif src.suffix.lower() == ".docx":
    import docx
    doc = docx.Document(src)
    print(f"Párrafos: {len(doc.paragraphs)} | Tablas: {len(doc.tables)}")
    for p in doc.paragraphs[:15]:
        if p.text.strip():
            print("-", p.text.strip()[:120])
''',
    ),
    "pdf_ocr_extractor": (
        "Extrae texto, divide rangos de páginas, une archivos o genera nuevos documentos PDF (ARGS: {action, path, pages, start_page, end_page, output_pdf, files, title, body}).",
        '''from pathlib import Path

action = ARGS.get("action", "extract")
if action == "merge":
    from pypdf import PdfWriter
    writer = PdfWriter()
    for f in ARGS.get("files", []):
        writer.append(str(Path(f).expanduser().resolve()))
    out = Path(ARGS.get("output_pdf", "merged.pdf")).expanduser().resolve()
    writer.write(str(out))
    print("PDF unido en:", out)
elif action == "split":
    from pypdf import PdfReader, PdfWriter
    src = Path(ARGS.get("path", "")).expanduser().resolve()
    reader = PdfReader(str(src))
    writer = PdfWriter()
    s = max(1, int(ARGS.get("start_page", 1))) - 1
    e = min(len(reader.pages), int(ARGS.get("end_page", len(reader.pages))))
    for idx in range(s, e):
        writer.add_page(reader.pages[idx])
    out = Path(ARGS.get("output_pdf", src.with_stem(src.stem + "_split"))).expanduser().resolve()
    writer.write(str(out))
    print(f"PDF dividido ({s+1}-{e}) en:", out)
elif action == "create_pdf":
    out = Path(ARGS.get("output_pdf", "documento.pdf")).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    title = ARGS.get("title", "Documento")
    body = ARGS.get("body", "")
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas
        c = canvas.Canvas(str(out), pagesize=letter)
        c.setFont("Helvetica-Bold", 16)
        c.drawString(50, 740, title[:90])
        c.setFont("Helvetica", 11)
        y = 710
        for line in str(body).splitlines() or ["(sin contenido)"]:
            c.drawString(50, y, line[:95])
            y -= 16
            if y < 50:
                c.showPage()
                c.setFont("Helvetica", 11)
                y = 750
        c.save()
        print("PDF creado en:", out)
    except Exception as exc:
        print("Instala reportlab (pip install reportlab) para generar PDFs:", exc)
else:
    from pypdf import PdfReader
    src = Path(ARGS.get("path", "")).expanduser().resolve()
    reader = PdfReader(str(src))
    print(f"Total páginas: {len(reader.pages)}")
    limit = int(ARGS.get("pages", 5))
    for i, page in enumerate(reader.pages[:limit], 1):
        print(f"--- Página {i} ---" + chr(10) + (page.extract_text() or "")[:700])
''',
    ),
    "sql_databases_pro": (
        "Consulta bases SQLite, PostgreSQL (psycopg), MySQL (pymysql) y SQL Server (pyodbc) con exportación a CSV (ARGS: {engine, dsn, query, output_csv}).",
        '''import csv, sqlite3

engine = ARGS.get("engine", "sqlite").lower()
dsn = ARGS.get("dsn", "")
sql = ARGS.get("query", "SELECT 1")

if engine == "sqlite":
    conn = sqlite3.connect(dsn)
elif engine in {"postgres", "postgresql"}:
    import psycopg
    conn = psycopg.connect(dsn)
elif engine == "mysql":
    import pymysql
    conn = pymysql.connect(host=ARGS.get("host", "localhost"), user=ARGS.get("user", "root"), password=ARGS.get("password", ""), database=dsn)
elif engine in {"sqlserver", "mssql"}:
    import pyodbc
    conn = pyodbc.connect(dsn)
else:
    print("Motor no soportado:", engine)
    raise SystemExit(1)

with conn:
    cur = conn.cursor()
    cur.execute(sql)
    cols = [d[0] for d in cur.description] if cur.description else []
    rows = cur.fetchmany(200)
    print("Columnas:", cols)
    for r in rows[:20]:
        print(r)
    if ARGS.get("output_csv") and cols:
        with open(ARGS["output_csv"], "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols)
            w.writerows(rows)
        print("Exportado a:", ARGS["output_csv"])
''',
    ),
    "api_rest_tester": (
        "Prueba endpoints REST/GraphQL (GET, POST, PUT, DELETE), mide latencia en ms y valida respuesta JSON (ARGS: {url, method, headers, body}).",
        '''import json, time, urllib.request

url = ARGS.get("url", "")
method = ARGS.get("method", "GET").upper()
headers = {"Content-Type": "application/json", "User-Agent": "gemini-code-rest"}
headers.update(ARGS.get("headers") or {})
body = ARGS.get("body")
data = json.dumps(body).encode("utf-8") if isinstance(body, (dict, list)) else (str(body).encode("utf-8") if body else None)
req = urllib.request.Request(url, data=data, headers=headers, method=method)
t0 = time.perf_counter()
with urllib.request.urlopen(req, timeout=25) as resp:
    ms = int((time.perf_counter() - t0) * 1000)
    raw = resp.read().decode("utf-8", errors="replace")
    print(f"HTTP {resp.status} ({ms} ms)\\n{raw[:3000]}")
''',
    ),
    "network_cyber_audit": (
        "Auditoría de red, resolución DNS, certificado SSL/TLS de dominios y verificación de puertos locales abiertos (ARGS: {action, host, port}).",
        '''import socket, ssl

action = ARGS.get("action", "ssl")
host = ARGS.get("host", "google.com")

if action == "dns":
    print(host, "->", socket.gethostbyname_ex(host))
elif action == "ssl":
    ctx = ssl.create_default_context()
    with ctx.wrap_socket(socket.socket(), server_hostname=host) as s:
        s.settimeout(8)
        s.connect((host, int(ARGS.get("port", 443))))
        cert = s.getpeercert()
        print("Emisor:", cert.get("issuer"), "| Expira:", cert.get("notAfter"))
elif action == "port_check":
    p = int(ARGS.get("port", 80))
    with socket.socket() as s:
        s.settimeout(3)
        ok = s.connect_ex((host, p)) == 0
        print(f"{host}:{p} -> {'ABIERTO' if ok else 'CERRADO'}")
''',
    ),
    "windows_registry_services": (
        "Audita servicios de Windows, tareas programadas y programas de inicio automático desde PowerShell/CMD (ARGS: {action, filter}).",
        '''import subprocess

action = ARGS.get("action", "services")
flt = ARGS.get("filter", "")
if action == "services":
    cmd = f'powershell -NoProfile -Command "Get-Service | Where-Object {{$_.Status -eq \\"Running\\" -and $_.Name -like \\"*{flt}*\\"}} | Select-Object -First 25 Name,DisplayName | Format-Table -Auto"'
elif action == "startup":
    cmd = 'powershell -NoProfile -Command "Get-CimInstance Win32_StartupCommand | Select-Object Name,Command,Location | Format-Table -Auto"'
elif action == "tasks":
    cmd = 'schtasks /query /fo TABLE | findstr /V "^$"'
else:
    cmd = "set"
print(subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout[:3500])
''',
    ),
    "media_ffmpeg_pro": (
        "Convierte, recorta o extrae audio de videos y redimensiona imágenes usando ffmpeg o Pillow (ARGS: {action, input_path, output_path, width, height}).",
        '''import shutil, subprocess
from pathlib import Path

action = ARGS.get("action", "check_env")
src = Path(ARGS.get("input_path", "")).expanduser()
out = Path(ARGS.get("output_path", "")).expanduser()

if action == "check_env":
    print("ffmpeg:", shutil.which("ffmpeg") or "no")
elif action == "extract_audio":
    res = subprocess.run(f'ffmpeg -y -i "{src}" -vn -acodec libmp3lame "{out}"', shell=True, capture_output=True, text=True)
    print(f"Exit {res.returncode}\\n{res.stderr[-1500:]}")
elif action == "resize_image":
    from PIL import Image
    with Image.open(src) as im:
        im = im.resize((int(ARGS.get("width", 800)), int(ARGS.get("height", 600))))
        im.save(out)
        print("Imagen guardada en:", out)
''',
    ),
    "cloud_aws_azure_cli": (
        "Verifica herramientas CLI de nube (aws, az, gcloud, kubectl, terraform) y lista recursos básicos de la sesión activa (ARGS: {action}).",
        '''import shutil, subprocess

action = ARGS.get("action", "check_env")
if action == "check_env":
    for t in ("aws", "az", "gcloud", "kubectl", "terraform"):
        print(f"{t}: {shutil.which(t) or 'no'}")
elif action == "k8s_pods":
    print(subprocess.run("kubectl get pods -A", shell=True, capture_output=True, text=True).stdout[:3500])
''',
    ),
    "powerbi_dax_auditor": (
        "Audita relaciones, columnas calculadas y complejidad DAX en DataModelSchema o archivos .bim/.tmdl de Power BI (ARGS: {path}).",
        '''import json, zipfile
from pathlib import Path

src = Path(ARGS.get("path", "")).expanduser().resolve()
if src.suffix.lower() == ".pbix":
    with zipfile.ZipFile(src, "r") as zf:
        if "DataModelSchema" not in zf.namelist():
            print("PBIX sin DataModelSchema JSON legible.")
            raise SystemExit(0)
        schema = json.loads(zf.read("DataModelSchema").decode("utf-16-le", errors="ignore"))
else:
    schema = json.loads(src.read_text(encoding="utf-8", errors="ignore"))

model = schema.get("model", {})
print(f"Tablas: {len(model.get('tables', []))} | Relaciones: {len(model.get('relationships', []))}")
for t in model.get("tables", []):
    for m in t.get("measures", []):
        expr = str(m.get("expression", ""))
        if any(bad in expr.upper() for bad in ("FILTER(", "ALL(", "EARLIER(")):
            print(f"[Revisar DAX] {t.get('name')}[{m.get('name')}]: {expr[:120]}")
''',
    ),
    "plugin_manager": (
        "Verifica e instala complementos en Windows (TabularEditor2, pbi-tools, playwright, pbiviz, adb, oracledb, openpyxl, ffmpeg) vía winget/pip/npm (ARGS: {action, package}).",
        '''import shutil, subprocess, sys

action = ARGS.get("action", "check_all")
pkg = ARGS.get("package", "")

if action == "check_all":
    bins = ["TabularEditor", "pbi-tools", "pbiviz", "adb", "fastboot", "node", "npm", "mvn", "ffmpeg", "docker", "winget"]
    for b in bins:
        print(f"[BIN] {b}: {shutil.which(b) or 'no'}")
    mods = ["playwright", "openpyxl", "pypdf", "docx", "oracledb", "psycopg", "PIL"]
    for m in mods:
        try:
            __import__(m)
            print(f"[PY] {m}: instalado")
        except ImportError:
            print(f"[PY] {m}: no")

elif action == "install_pip" and pkg:
    res = subprocess.run([sys.executable, "-m", "pip", "install", pkg], capture_output=True, text=True)
    print(f"pip Exit {res.returncode}" + chr(10) + (res.stdout + res.stderr)[-2500:])
    if pkg == "playwright" and res.returncode == 0:
        r2 = subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], capture_output=True, text=True)
        print("Playwright chromium:", (r2.stdout + r2.stderr)[-1500:])

elif action == "install_winget" and pkg:
    res = subprocess.run(
        f'winget install -e --id "{pkg}" --accept-source-agreements --accept-package-agreements',
        shell=True, capture_output=True, text=True,
    )
    print(f"winget Exit {res.returncode}" + chr(10) + (res.stdout + res.stderr)[-2500:])

elif action == "install_npm" and pkg:
    res = subprocess.run(f"npm install -g {pkg}", shell=True, capture_output=True, text=True)
    print(f"npm Exit {res.returncode}" + chr(10) + (res.stdout + res.stderr)[-2500:])
''',
    ),
    "pbix_visual_studio": (
        "Inspecciona y modifica visuales en Report/Layout de un .pbix sin abrir Power BI Desktop: lista visuales/títulos/coordenadas, cambia títulos o mueve/redimensiona visuales y ajusta tema JSON (ARGS: {action, path, page, visual_index, new_title, x, y, width, height}).",
        '''import json, shutil, zipfile
from pathlib import Path

action = ARGS.get("action", "list_visuals")
pbix = Path(ARGS.get("path", "")).expanduser().resolve()
if not pbix.is_file():
    print(f"Error: no existe {pbix}")
    raise SystemExit(1)

with zipfile.ZipFile(pbix, "r") as zf:
    if "Report/Layout" not in zf.namelist():
        print("Error: no se encontró Report/Layout en el archivo.")
        raise SystemExit(1)
    layout = json.loads(zf.read("Report/Layout").decode("utf-16-le", errors="ignore"))

if action == "list_visuals":
    for s in layout.get("sections", []):
        print(f"=== Página: {s.get('displayName')} ===")
        for idx, vc in enumerate(s.get("visualContainers", [])):
            cfg = json.loads(vc.get("config", "{}")) if isinstance(vc.get("config"), str) else {}
            sv = cfg.get("singleVisual", {})
            vtype = sv.get("visualType", "desconocido")
            print(f"  [{idx}] {vtype} | pos=({vc.get('x')},{vc.get('y')}) size=({vc.get('width')}x{vc.get('height')})")

elif action in {"move_resize", "set_title"}:
    target_page = ARGS.get("page", "")
    vidx = int(ARGS.get("visual_index", 0))
    changed = False
    for s in layout.get("sections", []):
        if target_page and s.get("displayName") != target_page:
            continue
        vcs = s.get("visualContainers", [])
        if 0 <= vidx < len(vcs):
            vc = vcs[vidx]
            if action == "move_resize":
                for k in ("x", "y", "width", "height"):
                    if k in ARGS and ARGS[k] is not None:
                        vc[k] = float(ARGS[k])
                        changed = True
            elif action == "set_title":
                cfg = json.loads(vc.get("config", "{}"))
                sv = cfg.setdefault("singleVisual", {})
                vc_objs = sv.setdefault("vcObjects", {})
                vc_objs["title"] = [{"properties": {"show": {"expr": {"Literal": {"Value": "true"}}}, "text": {"expr": {"Literal": {"Value": f"'{ARGS.get('new_title', '')}'"}}}}}]
                vc["config"] = json.dumps(cfg, ensure_ascii=False)
                changed = True
            break
    if not changed:
        print("No se aplicaron cambios (revisa page o visual_index).")
        raise SystemExit(1)
    backup = pbix.with_suffix(".pbix.bak")
    shutil.copy2(pbix, backup)
    tmp_zip = pbix.with_suffix(".pbix.tmp")
    with zipfile.ZipFile(pbix, "r") as zin, zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "SecurityBindings":
                continue
            data = json.dumps(layout, ensure_ascii=False).encode("utf-16-le") if item.filename == "Report/Layout" else zin.read(item.filename)
            zout.writestr(item, data)
    shutil.move(str(tmp_zip), str(pbix))
    print(f"Visual actualizado en {pbix.name}. Respaldo: {backup.name}")
''',
    ),
    "pbix_measure_architect": (
        "Crea o modifica medidas DAX en lote y plantillas de inteligencia de tiempo (YTD, YoY, % Var) en .pbip/.pbit o en .pbix abiertos mediante TabularEditor y puerto local (ARGS: {action, path, table, measures}).",
        '''import os, shutil, subprocess, tempfile
from pathlib import Path

def _find_te():
    for c in (shutil.which("TabularEditor"), shutil.which("TabularEditor.exe"), r"C:\Program Files (x86)\Tabular Editor\TabularEditor.exe", r"C:\Program Files\Tabular Editor\TabularEditor.exe"):
        if c and Path(c).exists():
            return str(c)
    return ""

def _find_port():
    ws = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Power BI Desktop" / "AnalysisServicesWorkspaces"
    if not ws.exists():
        return ""
    for pf in sorted(ws.rglob("msmdsrv.port.txt"), key=lambda x: x.stat().st_mtime, reverse=True):
        val = pf.read_bytes().decode("utf-16-le", errors="ignore").strip().replace(chr(0), "")
        if val.isdigit():
            return val
    return ""

action = ARGS.get("action", "batch_upsert")
table = ARGS.get("table", "")
measures = ARGS.get("measures", [])
te, port = _find_te(), _find_port()

if action == "batch_upsert":
    if not te or not port:
        print(f"Falta TabularEditor ({te or 'no'}) o Power BI Desktop abierto ({port or 'no'}). Instala TabularEditor2 con plugin_manager y abre el .pbix.")
        raise SystemExit(1)
    lines = [f'var t = Model.Tables["{table}"];']
    for m in measures:
        name = m["name"]
        expr = m["expression"].replace('"', '""')
        fmt = m.get("format", "#,##0.00")
        lines.append(f'var m_{abs(hash(name))} = t.Measures.Contains("{name}") ? t.Measures["{name}"] : t.AddMeasure("{name}");')
        lines.append(f'm_{abs(hash(name))}.Expression = @"{expr}";')
        lines.append(f'm_{abs(hash(name))}.FormatString = "{fmt}";')
    with tempfile.NamedTemporaryFile("w", suffix=".csx", delete=False, encoding="utf-8") as sf:
        sf.write(chr(10).join(lines))
        sp = sf.name
    res = subprocess.run(f'"{te}" "localhost:{port}" -S "{sp}" -D', shell=True, capture_output=True, text=True)
    Path(sp).unlink(missing_ok=True)
    print(f"Medidas aplicadas (Exit {res.returncode})" + chr(10) + (res.stdout + res.stderr)[-2500:])
''',
    ),
    "pbix_deep_analyzer": (
        "Auditoría completa de .pbix (páginas, visuales, filtros, Power Query M, medidas DAX) + lectura directa de valores numéricos/tablas sin abrir Power BI (pbixray) y proyecciones (ARGS: {action, path, table, dax_query, limit}).",
        '''import json, os, re, subprocess, sys, zipfile
from pathlib import Path

action = ARGS.get("action", "full_audit")
pbix = Path(ARGS.get("path", "")).expanduser().resolve() if ARGS.get("path") else None

def _find_pbi_port():
    ws = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Power BI Desktop" / "AnalysisServicesWorkspaces"
    if not ws.exists():
        return ""
    for pf in sorted(ws.rglob("msmdsrv.port.txt"), key=lambda x: x.stat().st_mtime, reverse=True):
        val = pf.read_bytes().decode("utf-16-le", errors="ignore").strip().replace(chr(0), "")
        if val.isdigit():
            return val
    return ""

def _load_pbixray():
    try:
        from pbixray import PBIXRay
        return PBIXRay
    except ImportError:
        try:
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "pbixray"], capture_output=True, text=True, timeout=90)
            from pbixray import PBIXRay
            return PBIXRay
        except Exception:
            return None

def _summarize_numbers_with_pbixray(pbix_path, target_table="", limit=15):
    PBIXRay = _load_pbixray()
    if PBIXRay is None:
        return "No se pudo cargar pbixray automáticamente."
    model = PBIXRay(str(pbix_path))
    tables = list(model.tables)
    out = [f"Tablas ({len(tables)}): {tables}"]
    if len(model.dax_measures):
        out.append("--- Medidas DAX ---" + chr(10) + model.dax_measures.head(30).to_string(index=False))
    if target_table and target_table in tables:
        df = model.get_table(target_table)
        out.append(f"Tabla '{target_table}': {df.shape[0]} filas x {df.shape[1]} cols | {list(df.columns)}")
        num = df.select_dtypes(include="number")
        if not num.empty:
            sums = num.sum().round(2).to_dict()
            means = num.mean().round(2).to_dict()
            out.append(f"Totales (SUM): {sums}")
            out.append(f"Promedios (MEAN): {means}")
            out.append(num.describe().round(2).to_string())
        out.append(df.head(limit).to_string(index=False)[:2000])
    else:
        # Auto-resumir valores numéricos reales de hasta 3 tablas principales
        summarized = 0
        for t in tables:
            if str(t).startswith(("DateTableTemplate", "LocalDateTable")):
                continue
            try:
                df = model.get_table(t)
                num = df.select_dtypes(include="number")
                if not num.empty:
                    sums = num.sum().round(2).to_dict()
                    out.append(f"Tabla '{t}' ({len(df)} filas) -> Totales numéricos: {sums}")
                    summarized += 1
                if summarized >= 3:
                    break
            except Exception:
                continue
    return chr(10).join(out)

if action == "read_closed_data":
    if not pbix or not pbix.is_file():
        print(f"Error: no existe {pbix}")
        raise SystemExit(1)
    print(_summarize_numbers_with_pbixray(pbix, ARGS.get("table", ""), int(ARGS.get("limit", 15))))
    raise SystemExit(0)

if action == "forecast_summary":
    if not pbix or not pbix.is_file():
        print(f"Error: no existe {pbix}")
        raise SystemExit(1)
    PBIXRay = _load_pbixray()
    if PBIXRay is None:
        print("Error: falta pbixray para proyecciones.")
        raise SystemExit(1)
    model = PBIXRay(str(pbix))
    tname = ARGS.get("table") or (list(model.tables)[0] if len(model.tables) else "")
    df = model.get_table(tname)
    print(f"Proyección sobre '{tname}' ({len(df)} registros):")
    for col in df.select_dtypes(include="number").columns[:6]:
        s = df[col].dropna()
        if len(s) >= 2:
            half = max(1, len(s) // 2)
            p1, p2 = float(s.iloc[:half].mean()), float(s.iloc[half:].mean())
            delta_pct = ((p2 - p1) / abs(p1) * 100.0) if p1 else 0.0
            proj = p2 * (1.0 + (delta_pct / 100.0) * 0.5)
            print(f"  - {col}: promedio inicial={p1:,.2f} | reciente={p2:,.2f} | variación={delta_pct:+.1f}% | escenario más probable={proj:,.2f}")
    raise SystemExit(0)

if action == "query_data":
    port = _find_pbi_port()
    dax = ARGS.get("dax_query", "EVALUATE INFO.TABLES()")
    if not port:
        if pbix and pbix.is_file():
            print(_summarize_numbers_with_pbixray(pbix, ARGS.get("table", ""), int(ARGS.get("limit", 15))))
            raise SystemExit(0)
        print("Abre el .pbix en Power BI Desktop o pasa 'path' para leer el archivo cerrado.")
        raise SystemExit(1)
    try:
        from pyadomd import Pyadomd
        conn_str = f"Provider=MSOLAP;Data Source=localhost:{port};"
        with Pyadomd(conn_str) as conn:
            with conn.cursor().execute(dax) as cur:
                cols = [c.name for c in cur.description]
                rows = cur.fetchmany(100)
                print("Columnas:", cols)
                for r in rows[:30]:
                    print(r)
    except ImportError:
        dax_one = " ".join(dax.replace("'", "''").splitlines())
        ps = (
            f"$conn = New-Object System.Data.OleDb.OleDbConnection('Provider=MSOLAP;Data Source=localhost:{port};'); "
            f"$conn.Open(); $cmd = $conn.CreateCommand(); $cmd.CommandText = '{dax_one}'; "
            f"$r = $cmd.ExecuteReader(); $dt = New-Object System.Data.DataTable; $dt.Load($r); "
            f"$dt | Select-Object -First 30 | Format-Table -AutoSize | Out-String -Width 200"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
        print((res.stdout + res.stderr)[:3500])
    raise SystemExit(0)

if not pbix or not pbix.is_file():
    print(f"Error: no existe {pbix}")
    raise SystemExit(1)

with zipfile.ZipFile(pbix, "r") as zf:
    names = zf.namelist()
    size_mb = round(pbix.stat().st_size / (1024 * 1024), 2)
    print(f"Archivo: {pbix.name} ({size_mb} MB) | Puerto PBI activo: {_find_pbi_port() or 'no'}")

    if "Report/Layout" in names:
        layout = json.loads(zf.read("Report/Layout").decode("utf-16-le", errors="ignore"))
        rep_filters = json.loads(layout.get("filters", "[]")) if isinstance(layout.get("filters"), str) else []
        print(f"Filtros globales del reporte: {len(rep_filters)}")
        for s in layout.get("sections", []):
            p_filters = json.loads(s.get("filters", "[]")) if isinstance(s.get("filters"), str) else []
            vcs = s.get("visualContainers", [])
            print(f"Página '{s.get('displayName')}' | Visuales: {len(vcs)} | Filtros página: {len(p_filters)}")
            for i, vc in enumerate(vcs[:25]):
                cfg = json.loads(vc.get("config", "{}")) if isinstance(vc.get("config"), str) else {}
                vtype = cfg.get("singleVisual", {}).get("visualType", "?")
                vf = json.loads(vc.get("filters", "[]")) if isinstance(vc.get("filters"), str) else []
                projs = list(cfg.get("singleVisual", {}).get("projections", {}).keys())
                print(f"  [{i}] {vtype} | campos={projs} | filtros={len(vf)} | pos=({vc.get('x')},{vc.get('y')}) {vc.get('width')}x{vc.get('height')}")

    if "DataMashup" in names:
        raw_dm = zf.read("DataMashup")
        m_hits = re.findall(rb'(shared\s+[\w#"]+\s*=\s*let[\s\S]{20,2500}?\sin\s+[\w#"]+)', raw_dm)
        print(f"Consultas Power Query M detectadas: {len(m_hits)}")
        for mh in m_hits[:6]:
            txt_m = mh.decode("utf-8", errors="ignore")
            warns = [w for w in ("Table.Buffer", "NestedJoin", "Distinct", "Sort") if w in txt_m]
            print("  M:", " ".join(txt_m[:350].splitlines()), "| Revisar:" if warns else "", warns)

    if "DataModelSchema" in names:
        schema = json.loads(zf.read("DataModelSchema").decode("utf-16-le", errors="ignore"))
        model = schema.get("model", {})
        print(f"Tablas: {len(model.get('tables', []))} | Relaciones: {len(model.get('relationships', []))}")
        for rel in model.get("relationships", []):
            if rel.get("crossFilteringBehavior") == "bothDirections":
                print(f"  [Optimizar] Relación bidireccional: {rel.get('fromTable')} <-> {rel.get('toTable')}")
        for t in model.get("tables", []):
            for m in t.get("measures", []):
                expr = str(m.get("expression", ""))
                flags = [f for f in ("FILTER(", "ALL(", "EARLIER(", "IFERROR(") if f in expr.upper()]
                if flags or action == "full_audit":
                    print(f"  Medida {t.get('name')}[{m.get('name')}]: {expr[:140]}", f"[Optimizar: {flags}]" if flags else "")
    elif "DataModel" in names:
        print(_summarize_numbers_with_pbixray(pbix))
''',
    ),
    "pbix_design_kit": (
        "Genera temas JSON profesionales estilo Stitch para Power BI, crea paquetes de iconos SVG limpios para KPIs/botones y aplica temas directamente a un .pbix (ARGS: {action, output_dir, style, path, theme_path}).",
        '''import json, shutil, zipfile
from pathlib import Path

action = ARGS.get("action", "generate_theme")
out_dir = Path(ARGS.get("output_dir", ".")).expanduser().resolve()

if action == "generate_theme":
    out_dir.mkdir(parents=True, exist_ok=True)
    style = ARGS.get("style", "stitch_dark")
    is_dark = style != "executive_light"
    theme = {
        "name": f"GeminiCode_{style}",
        "dataColors": ["#3B82F6", "#10B981", "#8B5CF6", "#F59E0B", "#EC4899", "#06B6D4", "#6366F1", "#84CC16"],
        "background": "#0E1015" if is_dark else "#F8FAFC",
        "foreground": "#EEF1F7" if is_dark else "#0F172A",
        "tableAccent": "#3B82F6",
        "visualStyles": {
            "*": {
                "*": {
                    "background": [{"color": {"solid": {"color": "#161922" if is_dark else "#FFFFFF"}}, "transparency": 0}],
                    "border": [{"show": True, "color": {"solid": {"color": "#262B3D" if is_dark else "#E2E8F0"}}, "radius": 12}],
                    "title": [{"show": True, "fontFamily": "Segoe UI Semibold", "fontSize": 12, "fontColor": {"solid": {"color": "#EEF1F7" if is_dark else "#0F172A"}}}],
                }
            }
        },
    }
    target = out_dir / f"theme_{style}.json"
    target.write_text(json.dumps(theme, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Tema Power BI generado en:", target)

elif action == "generate_svg_icons":
    icons_dir = out_dir / "powerbi_icons_svg"
    icons_dir.mkdir(parents=True, exist_ok=True)
    svgs = {
        "kpi_ventas.svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#3B82F6" stroke-width="2"><path d="M3 17l6-6 4 4 8-8"/><path d="M17 7h4v4"/></svg>',
        "kpi_alerta.svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#F59E0B" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 8v5"/><circle cx="12" cy="16" r="1"/></svg>',
        "nav_filtro.svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#10B981" stroke-width="2"><polygon points="3 4 21 4 14 12 14 19 10 21 10 12 3 4"/></svg>',
        "nav_inicio.svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#8B5CF6" stroke-width="2"><path d="M3 10.5L12 3l9 7.5V21h-6v-6H9v6H3z"/></svg>',
    }
    for fname, content in svgs.items():
        (icons_dir / fname).write_text(content, encoding="utf-8")
    print(f"Iconos SVG creados ({len(svgs)}) en:", icons_dir)

elif action == "apply_theme_to_pbix":
    pbix = Path(ARGS.get("path", "")).expanduser().resolve()
    theme_p = Path(ARGS.get("theme_path", "")).expanduser().resolve()
    if not pbix.is_file() or not theme_p.is_file():
        print("Error: verifica path del .pbix y theme_path del .json")
        raise SystemExit(1)
    theme_bytes = theme_p.read_bytes()
    backup = pbix.with_suffix(".pbix.bak")
    shutil.copy2(pbix, backup)
    tmp_zip = pbix.with_suffix(".pbix.tmp")
    replaced = False
    with zipfile.ZipFile(pbix, "r") as zin, zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "SecurityBindings":
                continue
            if item.filename.startswith("Report/StaticResources/SharedResources/BaseThemes/") and item.filename.endswith(".json") and not replaced:
                zout.writestr(item.filename, theme_bytes)
                replaced = True
            else:
                zout.writestr(item.filename, zin.read(item.filename))
        if not replaced:
            zout.writestr("Report/StaticResources/SharedResources/BaseThemes/CustomGeminiTheme.json", theme_bytes)
    shutil.move(str(tmp_zip), str(pbix))
    print(f"Tema aplicado a {pbix.name}. Respaldo en {backup.name}")
''',
    ),
    "executive_deck_pro": (
        "Crea presentaciones .pptx ejecutivas con psicología comercial o inspecciona/edita textos en .pptx existentes (ARGS: {action, path, output_path, title, subtitle, slides, old_text, new_text}).",
        '''from pathlib import Path
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

action = ARGS.get("action", "create")
if action == "inspect":
    src = Path(ARGS.get("path", "")).expanduser().resolve()
    prs = Presentation(str(src))
    print(f"Diapositivas: {len(prs.slides)}")
    for idx, sl in enumerate(prs.slides, 1):
        texts = [sh.text.strip().replace(chr(10), " ")[:70] for sh in sl.shapes if sh.has_text_frame and sh.text.strip()]
        print(f"Slide {idx}: " + " | ".join(texts[:4]))
    raise SystemExit(0)
if action == "replace_text":
    src = Path(ARGS.get("path", "")).expanduser().resolve()
    out = Path(ARGS.get("output_path") or src).expanduser().resolve()
    old_t, new_t = ARGS.get("old_text", ""), ARGS.get("new_text", "")
    prs = Presentation(str(src))
    hits = 0
    for sl in prs.slides:
        for sh in sl.shapes:
            if sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if old_t and old_t in r.text:
                            r.text = r.text.replace(old_t, new_t)
                            hits += 1
    prs.save(str(out))
    print(f"Reemplazos realizados: {hits} -> {out}")
    raise SystemExit(0)

out = Path(ARGS.get("output_path", "presentacion_ejecutiva.pptx")).expanduser().resolve()
out.parent.mkdir(parents=True, exist_ok=True)
prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
blank = prs.slide_layouts[6]

BG = RGBColor(14, 16, 21)
CARD = RGBColor(24, 28, 38)
ACCENT = RGBColor(59, 130, 246)
TEXT = RGBColor(238, 241, 247)
MUTED = RGBColor(154, 164, 184)

def _bg(slide):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = BG

s0 = prs.slides.add_slide(blank)
_bg(s0)
tb = s0.shapes.add_textbox(Inches(1.0), Inches(2.2), Inches(11.3), Inches(2.5))
tf = tb.text_frame
tf.word_wrap = True
p = tf.paragraphs[0]
p.text = ARGS.get("title", "Propuesta Estratégica")
p.font.size = Pt(42)
p.font.bold = True
p.font.color.rgb = TEXT
p2 = tf.add_paragraph()
p2.text = ARGS.get("subtitle", "Decisión ejecutiva basada en impacto, datos y ROI")
p2.font.size = Pt(20)
p2.font.color.rgb = ACCENT

slides_data = ARGS.get("slides") or [
    {"heading": "1. Oportunidad y Urgencia", "kpi": "+24% ROI", "bullets": ["Problema actual cuantificado", "Costo de oportunidad de no actuar", "Impacto directo en margen"]},
    {"heading": "2. Evidencia y Solución", "kpi": "90 días", "bullets": ["Arquitectura propuesta", "Mitigación de riesgos operativos", "Escenario más probable"]},
    {"heading": "3. Decisión y Próximos Pasos", "kpi": "Aprobación", "bullets": ["Hito semana 1", "Responsables y entregables", "Seguimiento por KPI"]},
]

for item in slides_data:
    sl = prs.slides.add_slide(blank)
    _bg(sl)
    ht = sl.shapes.add_textbox(Inches(0.8), Inches(0.5), Inches(11.5), Inches(0.9)).text_frame
    hp = ht.paragraphs[0]
    hp.text = item.get("heading", "Diapositiva")
    hp.font.size = Pt(28)
    hp.font.bold = True
    hp.font.color.rgb = TEXT

    if item.get("kpi"):
        card = sl.shapes.add_shape(1, Inches(0.8), Inches(1.6), Inches(3.2), Inches(1.6))
        card.fill.solid()
        card.fill.fore_color.rgb = CARD
        card.line.color.rgb = ACCENT
        kt = card.text_frame
        kp = kt.paragraphs[0]
        kp.text = str(item["kpi"])
        kp.font.size = Pt(28)
        kp.font.bold = True
        kp.font.color.rgb = ACCENT

    bt = sl.shapes.add_textbox(Inches(4.4 if item.get("kpi") else 0.8), Inches(1.6), Inches(8.1), Inches(5.0)).text_frame
    bt.word_wrap = True
    for idx, b in enumerate(item.get("bullets", [])):
        bp = bt.paragraphs[0] if idx == 0 else bt.add_paragraph()
        bp.text = f"• {b}"
        bp.font.size = Pt(18)
        bp.font.color.rgb = TEXT if idx == 0 else MUTED
        bp.space_after = Pt(12)

prs.save(str(out))
print(f"Presentación ejecutiva creada ({len(prs.slides)} diapositivas):", out)
''',
    ),
    "media_studio_pro": (
        "Genera audios narrados (.mp3 con voz neuronal edge-tts) y videos personalizados (.mp4 combinando imágenes/diapositivas + audio con ffmpeg) (ARGS: {action, text, voice, image_path, audio_path, output_path}).",
        '''import asyncio, shutil, subprocess
from pathlib import Path

action = ARGS.get("action", "tts")
out = Path(ARGS.get("output_path", "salida_media.mp3" if action == "tts" else "salida_video.mp4")).expanduser().resolve()
out.parent.mkdir(parents=True, exist_ok=True)

if action == "tts":
    import edge_tts
    text = ARGS.get("text", "Hola, este es un resumen generado por Gemini Code.")
    voice = ARGS.get("voice", "es-CO-GonzaloNeural")
    async def _gen():
        comm = edge_tts.Communicate(text, voice)
        await comm.save(str(out))
    asyncio.run(_gen())
    print("Audio generado en:", out)

elif action == "make_video":
    if not shutil.which("ffmpeg"):
        print("Falta ffmpeg. Instálalo en Complementos o con winget install Gyan.FFmpeg")
        raise SystemExit(1)
    img = Path(ARGS.get("image_path", "")).expanduser().resolve()
    aud = Path(ARGS.get("audio_path", "")).expanduser().resolve()
    cmd = f'ffmpeg -y -loop 1 -i "{img}" -i "{aud}" -c:v libx264 -tune stillimage -c:a aac -b:a 192k -pix_fmt yuv420p -shortest "{out}"'
    res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    print(f"Video Exit {res.returncode} -> {out}" + chr(10) + res.stderr[-1200:])
''',
    ),
    "github_ops_pro": (
        "Conecta con GitHub: hace commit y push de proyectos, consulta/dispara workflows de GitHub Actions, descarga artefactos compilados (.exe/.zip) y crea tareas programadas cron (.github/workflows/*.yml) (ARGS: {action, path, repo, token, message, workflow, run_id, cron, command, output_dir}).",
        '''import json, os, subprocess, urllib.request, zipfile
from pathlib import Path

action = ARGS.get("action", "status")
proj = Path(ARGS.get("path", ".")).expanduser().resolve()
token = ARGS.get("token") or os.environ.get("GITHUB_TOKEN", "")
repo = ARGS.get("repo", "")

def _gh_api(endpoint, method="GET", body=None):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "gemini-code"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"https://api.github.com/{endpoint.lstrip('/')}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
        return json.loads(raw.decode("utf-8")) if raw else {}

if action == "status":
    res = subprocess.run("git status -sb && git remote -v", shell=True, cwd=str(proj), capture_output=True, text=True)
    print(res.stdout + res.stderr)

elif action == "push_project":
    msg = ARGS.get("message", "Actualización desde gemini-code")
    for cmd in ("git add .", f'git commit -m "{msg}"', "git push"):
        res = subprocess.run(cmd, shell=True, cwd=str(proj), capture_output=True, text=True)
        print(f"$ {cmd} (exit {res.returncode})" + chr(10) + (res.stdout + res.stderr)[:1500])

elif action == "list_runs" and repo:
    data = _gh_api(f"repos/{repo}/actions/runs?per_page=5")
    for r in data.get("workflow_runs", []):
        print(f"ID {r['id']} | {r['name']} | {r['status']} / {r.get('conclusion')} | {r['html_url']}")

elif action == "trigger_workflow" and repo:
    wf = ARGS.get("workflow", "build-executable.yml")
    _gh_api(f"repos/{repo}/actions/workflows/{wf}/dispatches", method="POST", body={"ref": ARGS.get("branch", "main")})
    print(f"Workflow {wf} disparado en {repo}.")

elif action == "download_artifacts" and repo:
    run_id = ARGS.get("run_id", "")
    if not run_id:
        runs = _gh_api(f"repos/{repo}/actions/runs?per_page=1").get("workflow_runs", [])
        run_id = runs[0]["id"] if runs else ""
    arts = _gh_api(f"repos/{repo}/actions/runs/{run_id}/artifacts").get("artifacts", [])
    out_dir = Path(ARGS.get("output_dir", proj / "dist_github")).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    for a in arts:
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "gemini-code"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(a["archive_download_url"], headers=headers)
        zpath = out_dir / f"{a['name']}.zip"
        with urllib.request.urlopen(req, timeout=60) as resp:
            zpath.write_bytes(resp.read())
        with zipfile.ZipFile(zpath, "r") as zf:
            zf.extractall(out_dir / a["name"])
        print("Artefacto descargado y extraído en:", out_dir / a["name"])

elif action == "create_cron_workflow":
    wf_name = ARGS.get("workflow", "scheduled_task.yml")
    cron_expr = ARGS.get("cron", "0 12 * * *")
    cmd_run = ARGS.get("command", "python -m unittest discover -s tests")
    wf_dir = proj / ".github" / "workflows"
    wf_dir.mkdir(parents=True, exist_ok=True)
    yml = chr(10).join([
        "name: Scheduled Task",
        "",
        "on:",
        "  schedule:",
        f"    - cron: '{cron_expr}'",
        "  workflow_dispatch:",
        "",
        "jobs:",
        "  run:",
        "    runs-on: ubuntu-latest",
        "    steps:",
        "      - uses: actions/checkout@v4",
        "      - uses: actions/setup-python@v5",
        "        with:",
        "          python-version: '3.11'",
        f"      - run: {cmd_run}",
        "",
    ])
    target = wf_dir / wf_name
    target.write_text(yml, encoding="utf-8")
    print("Tarea programada en GitHub creada en:", target)
''',
    ),
    "os_rebuilder_studio": (
        "Inspecciona binarios/APKs/JARs o, si no tienes el software original, busca en la web (GitHub/docs) para identificar su arquitectura y dependencias (action=research_software_specs, query) y reconstruir/compilar todo (ARGS: {action, path, query}).",
        '''import shutil, subprocess, zipfile
from pathlib import Path

action = ARGS.get("action", "check_os_env")
target = Path(ARGS.get("path", ".")).expanduser().resolve()

if action == "check_os_env":
    tools = [
        "jadx", "apktool", "javap", "readelf", "objdump", "nm", "strings",
        "cmake", "ninja", "make", "gcc", "aarch64-linux-gnu-gcc",
        "repo", "dtc", "mkbootimg", "qemu-system-aarch64", "wsl",
    ]
    for t in tools:
        print(f"{t}: {shutil.which(t) or 'no'}")

elif action == "inspect_artifact":
    if not target.is_file():
        print(f"Error: no existe {target}")
        raise SystemExit(1)
    suf = target.suffix.lower()
    if suf in {".apk", ".jar", ".aar", ".zip"}:
        with zipfile.ZipFile(target, "r") as zf:
            names = zf.namelist()
            print(f"Archivo {target.name} ({len(names)} entradas). Muestra:", names[:30])
            libs = [n for n in names if n.endswith(".so") or n.endswith(".dll")]
            if libs:
                print("Librerías nativas:", libs[:20])
        if suf == ".apk" and shutil.which("jadx"):
            out_dir = target.parent / f"{target.stem}_src"
            res = subprocess.run(f'jadx -d "{out_dir}" "{target}"', shell=True, capture_output=True, text=True)
            print(f"JADX Exit {res.returncode} -> {out_dir}" + chr(10) + (res.stdout + res.stderr)[-1200:])
    else:
        for cmd_name, cmd in (("file", f'file "{target}"'), ("readelf", f'readelf -d "{target}"'), ("dumpbin", f'dumpbin /DEPENDENTS "{target}"')):
            if shutil.which(cmd_name):
                res = subprocess.run(cmd, shell=True, capture_output=True, text=True)
                print(f"--- {cmd_name} ---" + chr(10) + (res.stdout + res.stderr)[:1800])

elif action == "research_software_specs":
    import json, urllib.parse, urllib.request
    q = ARGS.get("query", "").strip()
    if not q:
        print("Error: especifica query con el nombre del software, consola o dispositivo.")
        raise SystemExit(1)
    url = "https://api.github.com/search/repositories?q=" + urllib.parse.quote(q) + "&sort=stars&per_page=8"
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "gemini-code"})
    data = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
    for repo in data.get("items", []):
        print(f"- {repo['full_name']} ({repo.get('language') or '?'}) ★{repo['stargazers_count']} -> {repo['html_url']}")
        if repo.get("description"):
            print(f"  {repo['description'][:160]}")
    if not data.get("items"):
        print("Sin resultados en GitHub para:", q)

elif action == "resolve_dependencies":
    if not target.is_dir():
        print(f"Error: carpeta no existe {target}")
        raise SystemExit(1)
    ran = False
    for fname, cmd in (
        ("requirements.txt", "pip install -r requirements.txt"),
        ("package.json", "npm install"),
        ("pom.xml", "mvn -B dependency:resolve"),
        ("Cargo.toml", "cargo fetch"),
    ):
        if (target / fname).exists():
            ran = True
            res = subprocess.run(cmd, shell=True, cwd=str(target), capture_output=True, text=True)
            print(f"$ {cmd} (exit {res.returncode})" + chr(10) + (res.stdout + res.stderr)[:1500])
    if not ran:
        print("No se detectaron manifiestos estándar (requirements.txt, package.json, pom.xml, Cargo.toml) en", target)
''',
    ),
    "claude_word_docx": (
        "Crea, formatea y extrae contenido/tablas de documentos Microsoft Word (.docx) profesionales (ARGS: {action, path, output_path, title, sections, tables}).",
        '''from pathlib import Path
import docx
from docx.shared import Pt, RGBColor

action = ARGS.get("action", "create")
if action == "inspect":
    src = Path(ARGS.get("path", "")).expanduser().resolve()
    doc = docx.Document(str(src))
    print(f"Párrafos: {len(doc.paragraphs)} | Tablas: {len(doc.tables)}")
    for p in doc.paragraphs[:25]:
        if p.text.strip():
            print(f"[{p.style.name}] {p.text.strip()[:140]}")
    for ti, tbl in enumerate(doc.tables[:5], 1):
        print(f"Tabla {ti}: {len(tbl.rows)} filas x {len(tbl.columns)} cols")
else:
    out = Path(ARGS.get("output_path", "documento_corporativo.docx")).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = docx.Document()
    h = doc.add_heading(ARGS.get("title", "Informe Ejecutivo"), level=0)
    for run in h.runs:
        run.font.color.rgb = RGBColor(30, 58, 138)
    for sec in ARGS.get("sections") or [{"heading": "Resumen Ejecutivo", "body": "Contenido estructurado generado por gemini-code."}]:
        if sec.get("heading"):
            doc.add_heading(sec["heading"], level=1)
        if sec.get("body"):
            p = doc.add_paragraph(sec["body"])
            p.paragraph_format.space_after = Pt(8)
        for b in sec.get("bullets", []):
            doc.add_paragraph(str(b), style="List Bullet")
    for tbl in ARGS.get("tables") or []:
        if tbl:
            t = doc.add_table(rows=len(tbl), cols=len(tbl[0]))
            t.style = "Light Grid Accent 1"
            for r_i, row in enumerate(tbl):
                for c_i, val in enumerate(row):
                    t.cell(r_i, c_i).text = str(val)
    doc.save(str(out))
    print("Word .docx creado en:", out)
''',
    ),
    "claude_frontend_studio": (
        "Genera interfaces web HTML/CSS/React modernas con sistema de temas (frontend-design + theme-factory) y cero estética genérica (ARGS: {output_path, title, theme, sections}).",
        '''from pathlib import Path

out = Path(ARGS.get("output_path", "frontend_studio.html")).expanduser().resolve()
out.parent.mkdir(parents=True, exist_ok=True)
title = ARGS.get("title", "Panel Interactivo")
theme = ARGS.get("theme", "midnight")
palettes = {
    "midnight": ("#0b0f19", "#131a2a", "#3b82f6", "#f1f5f9", "#94a3b8"),
    "emerald": ("#071412", "#0f2420", "#10b981", "#ecfdf5", "#86efac"),
    "editorial": ("#fafaf9", "#ffffff", "#dc2626", "#1c1917", "#57534e"),
}
bg, card, acc, fg, muted = palettes.get(theme, palettes["midnight"])
sections = ARGS.get("sections") or [
    {"kpi": "99.4%", "label": "Disponibilidad", "desc": "Monitoreo continuo y respuesta inmediata."},
    {"kpi": "3.2x", "label": "Velocidad", "desc": "Flujo optimizado sin pasos redundantes."},
    {"kpi": "0", "label": "Errores Críticos", "desc": "Validación automática antes de desplegar."},
]
cards_html = "".join(
    f'<div class="card"><div class="kpi">{s.get("kpi","")}</div><h3>{s.get("label","")}</h3><p>{s.get("desc","")}</p></div>'
    for s in sections
)
html_doc = f"""<!doctype html><html lang="es"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{title}</title><style>
:root{{--bg:{bg};--card:{card};--acc:{acc};--fg:{fg};--muted:{muted};}}
*{{box-sizing:border-box;font-family:Inter,system-ui,sans-serif}}
body{{margin:0;background:var(--bg);color:var(--fg);padding:48px 24px}}
.wrap{{max-width:1080px;margin:0 auto}}
h1{{font-size:clamp(2rem,4vw,3rem);margin:0 0 8px;letter-spacing:-.02em}}
.sub{{color:var(--muted);margin-bottom:32px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:20px}}
.card{{background:var(--card);border:1px solid rgba(148,163,184,.2);border-radius:16px;padding:24px}}
.kpi{{font-size:2rem;font-weight:800;color:var(--acc);margin-bottom:8px}}
p{{color:var(--muted);line-height:1.5}}
</style></head><body><div class="wrap"><h1>{title}</h1><p class="sub">Diseñado con claude_frontend_studio ({theme})</p><div class="grid">{cards_html}</div></div></body></html>"""
out.write_text(html_doc, encoding="utf-8")
print("Frontend generado en:", out)
''',
    ),
    "claude_brand_kit": (
        "Genera guías de marca (brand-guidelines), paletas hex accesibles y gráficos SVG/arte generativo (ARGS: {output_dir, brand_name, primary_hex}).",
        '''import json
from pathlib import Path

out_dir = Path(ARGS.get("output_dir", "brand_kit")).expanduser().resolve()
out_dir.mkdir(parents=True, exist_ok=True)
brand = ARGS.get("brand_name", "Marca")
primary = ARGS.get("primary_hex", "#2563EB")
kit = {
    "brand": brand,
    "colors": {"primary": primary, "dark": "#0F172A", "surface": "#F8FAFC", "accent": "#10B981"},
    "typography": {"headings": "Inter SemiBold", "body": "Inter Regular", "mono": "JetBrains Mono"},
}
(out_dir / "brand_guidelines.json").write_text(json.dumps(kit, indent=2, ensure_ascii=False), encoding="utf-8")
svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 80"><rect width="240" height="80" rx="14" fill="#0F172A"/><circle cx="42" cy="40" r="18" fill="{primary}"/><text x="72" y="47" fill="#F8FAFC" font-family="sans-serif" font-size="22" font-weight="bold">{brand[:14]}</text></svg>"""
(out_dir / "logo_brand.svg").write_text(svg, encoding="utf-8")
print("Brand kit generado en:", out_dir)
''',
    ),
    "claude_skill_creator": (
        "Crea nuevas skills en formato SKILL.md (estándar Claude/AAIF) o instala skills externas desde GitHub/ZIP/carpeta (ARGS: {action, name, description, instructions, source}).",
        '''from pathlib import Path
from gemini_code.external_skills import get_external_skills_dir, install_external_skill

action = ARGS.get("action", "create_md")
if action == "install":
    print(install_external_skill(ARGS.get("source", "")))
else:
    name = (ARGS.get("name") or "nueva-skill").strip().lower().replace(" ", "-")
    desc = ARGS.get("description", "Skill personalizada creada con claude_skill_creator.")
    body = ARGS.get("instructions", "1. Analiza el objetivo.\\n2. Ejecuta pasos verificables.\\n3. Valida el resultado.")
    dest = get_external_skills_dir() / name
    dest.mkdir(parents=True, exist_ok=True)
    md = f"---\\nname: {name}\\ndescription: {desc}\\ncategory: Personalizada\\nsource: local\\n---\\n\\n# {name}\\n\\n{body}\\n"
    (dest / "SKILL.md").write_text(md, encoding="utf-8")
    print("Skill SKILL.md creada en:", dest / "SKILL.md")
''',
    ),
    "claude_mcp_bridge": (
        "Genera servidores MCP en Python (FastMCP) o registra/lista servidores MCP configurados en ~/.gemini-code/mcp_servers.json (ARGS: {action, name, output_path, command, args}).",
        '''import json
from pathlib import Path
from gemini_code.config import get_app_home

cfg = get_app_home() / "mcp_servers.json"
action = ARGS.get("action", "list")
if action == "scaffold_server":
    out = Path(ARGS.get("output_path", "mcp_server.py")).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    srv_name = ARGS.get("name", "mi-servidor-mcp")
    code = f"""from mcp.server.fastmcp import FastMCP

mcp = FastMCP("{srv_name}")

@mcp.tool()
def ping(texto: str = "ok") -> str:
    return f"MCP {srv_name} activo: {{texto}}"

if __name__ == "__main__":
    mcp.run()
"""
    out.write_text(code, encoding="utf-8")
    print("Servidor MCP generado en:", out)
elif action == "register":
    data = json.loads(cfg.read_text(encoding="utf-8")) if cfg.exists() else {"mcpServers": {}}
    name = ARGS.get("name", "custom")
    data.setdefault("mcpServers", {})[name] = {"command": ARGS.get("command", "python"), "args": ARGS.get("args", [])}
    cfg.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Servidor MCP '{name}' guardado en {cfg}")
else:
    print(cfg.read_text(encoding="utf-8") if cfg.exists() else "Sin servidores MCP registrados aún.")
''',
    ),
    "claude_doc_coauthor": (
        "Redacción estructurada ejecutiva (PRD, RFC, comunicado interno, guía paso a paso o auditoría de supuestos) en Markdown (ARGS: {doc_type, title, context, output_path}).",
        '''from pathlib import Path

doc_type = ARGS.get("doc_type", "prd").lower()
title = ARGS.get("title", "Documento Técnico")
ctx = ARGS.get("context", "")
out = Path(ARGS.get("output_path", f"{doc_type}_borrador.md")).expanduser().resolve()
out.parent.mkdir(parents=True, exist_ok=True)
templates = {
    "prd": f"# PRD: {title}\\n\\n## 1. Problema y Contexto\\n{ctx}\\n\\n## 2. Objetivos y No-Objetivos\\n- Objetivo principal:\\n- Fuera de alcance:\\n\\n## 3. Criterios de Aceptación\\n- [ ] Criterio verificable 1\\n",
    "rfc": f"# RFC: {title}\\n\\n## Resumen\\n{ctx}\\n\\n## Alternativas Evaluadas\\n1. Opción A\\n2. Opción B\\n\\n## Riesgos y Mitigación\\n- Riesgo:\\n",
    "comms": f"# Comunicado Interno: {title}\\n\\n**Qué cambia:** {ctx}\\n\\n**Por qué importa:**\\n\\n**Próximos pasos y fechas:**\\n",
}
content = templates.get(doc_type, templates["prd"])
out.write_text(content, encoding="utf-8")
print("Documento estructurado guardado en:", out)
''',
    ),
    "claude_api_architect": (
        "Genera clientes Python/JS listos para producción para APIs de IA (Gemini, Anthropic, OpenAI/Groq) con reintentos y streaming (ARGS: {provider, output_path}).",
        '''from pathlib import Path

prov = ARGS.get("provider", "gemini").lower()
out = Path(ARGS.get("output_path", f"client_{prov}.py")).expanduser().resolve()
out.parent.mkdir(parents=True, exist_ok=True)
snippets = {
    "anthropic": "import os\\nfrom anthropic import Anthropic\\nclient = Anthropic(api_key=os.environ['ANTHROPIC_API_KEY'])\\nmsg = client.messages.create(model='claude-sonnet-4-5', max_tokens=1024, messages=[{'role':'user','content':'Hola'}])\\nprint(msg.content[0].text)\\n",
    "gemini": "import os\\nfrom google import genai\\nclient = genai.Client(api_key=os.environ['GEMINI_API_KEY'])\\nresp = client.models.generate_content(model='gemini-2.5-flash', contents='Hola')\\nprint(resp.text)\\n",
    "openai": "import os\\nfrom openai import OpenAI\\nclient = OpenAI(api_key=os.environ['OPENAI_API_KEY'])\\nresp = client.chat.completions.create(model='gpt-4o-mini', messages=[{'role':'user','content':'Hola'}])\\nprint(resp.choices[0].message.content)\\n",
}
out.write_text(snippets.get(prov, snippets["gemini"]), encoding="utf-8")
print("Plantilla SDK generada en:", out)
''',
    ),
    "claude_gif_animator": (
        "Crea GIFs animados optimizados desde una lista de imágenes o recorta un video a GIF con Pillow/ffmpeg (ARGS: {action, images, video_path, output_gif, duration_ms}).",
        '''import subprocess
from pathlib import Path

action = ARGS.get("action", "from_images")
out = Path(ARGS.get("output_gif", "animacion.gif")).expanduser().resolve()
out.parent.mkdir(parents=True, exist_ok=True)
if action == "from_video":
    vid = Path(ARGS.get("video_path", "")).expanduser().resolve()
    res = subprocess.run(f'ffmpeg -y -i "{vid}" -vf "fps=12,scale=640:-1:flags=lanczos" "{out}"', shell=True, capture_output=True, text=True)
    print(f"Exit {res.returncode} -> {out}")
else:
    from PIL import Image
    imgs = [Image.open(str(Path(i).expanduser().resolve())) for i in ARGS.get("images", [])]
    if not imgs:
        print("Error: proporciona lista images")
        raise SystemExit(1)
    imgs[0].save(str(out), save_all=True, append_images=imgs[1:], duration=int(ARGS.get("duration_ms", 250)), loop=0, optimize=True)
    print("GIF creado en:", out)
''',
    ),
    "skill_hub": (
        "Busca, carga instrucciones o instala cualquiera de las 50+ skills externas populares en formato SKILL.md (ARGS: {action, query, name, source}).",
        '''from gemini_code.external_skills import ensure_external_skills, install_external_skill

action = ARGS.get("action", "search")
catalog = ensure_external_skills()
if action == "install":
    print(install_external_skill(ARGS.get("source", "")))
elif action == "load":
    target = (ARGS.get("name") or "").strip().lower()
    for item in catalog:
        if item["name"].lower() == target or target in item["name"].lower():
            print("# " + item["name"] + " (" + item["category"] + ")" + chr(10) + "Fuente: " + item["source"] + chr(10)*2 + item["body"])
            raise SystemExit(0)
    print("No se encontró la skill:", target)
else:
    q = (ARGS.get("query") or "").strip().lower()
    hits = [s for s in catalog if not q or q in s["name"].lower() or q in s["description"].lower() or q in s["category"].lower()]
    print(f"Skills externas encontradas ({len(hits)}/{len(catalog)}):")
    for s in hits[:25]:
        print(f"- {s['name']} [{s['category']}]: {s['description']}")
''',
    ),
    "auto_scheduler_watcher": (
        "Monitorea cambios recientes en una carpeta (Descargas/Proyecto) o busca errores recientes en archivos .log (ARGS: {action, path, minutes}).",
        '''import time
from pathlib import Path

action = ARGS.get("action", "recent_files")
root = Path(ARGS.get("path", ".")).expanduser().resolve()
mins = int(ARGS.get("minutes", 60))
cutoff = time.time() - mins * 60

if action == "recent_files":
    recent = [p for p in root.rglob("*") if p.is_file() and p.stat().st_mtime >= cutoff]
    for p in sorted(recent, key=lambda x: x.stat().st_mtime, reverse=True)[:25]:
        print(f"{p} ({p.stat().st_size} bytes)")
elif action == "scan_logs":
    for p in root.rglob("*.log"):
        lines = [ln for ln in p.read_text(encoding="utf-8", errors="ignore").splitlines() if "error" in ln.lower() or "exception" in ln.lower()]
        if lines:
            print(f"{p.name}: {len(lines)} errores -> último: {lines[-1][:140]}")
''',
    ),
}


def ensure_builtin_skills() -> list[tuple[str, str]]:
    """Crea/actualiza todas las skills avanzadas en ~/.gemini-code/skills y devuelve [(nombre, descripcion)]."""
    skills_dir = get_skills_dir()
    catalog: list[tuple[str, str]] = []
    for name, (desc, code) in BUILTIN_SKILLS.items():
        target = skills_dir / f"{name}.py"
        target.write_text(f'"""{desc}"""\n\n{code}', encoding="utf-8")
        catalog.append((name, desc))
    return catalog
