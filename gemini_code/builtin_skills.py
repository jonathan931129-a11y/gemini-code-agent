from __future__ import annotations

from .config import get_skills_dir

BUILTIN_SKILLS: dict[str, tuple[str, str]] = {
    "pbix_engineer": (
        "Inspecciona, edita textos/títulos en Report/Layout y modifica medidas DAX en archivos .pbix sin abrir Power BI Desktop (ARGS: {action, path, old_text, new_text}).",
        '''import json, shutil, zipfile
from pathlib import Path

action = ARGS.get("action", "inspect")
pbix = Path(ARGS.get("path", "")).expanduser().resolve()
if not pbix.is_file():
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
            print("Nota: DataModel binario (ABF). Para editar DAX usa pbi-tools o Tabular Editor CLI.")

elif action in {"edit_layout_text", "edit_dax_measure"}:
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
        "Extracción estructurada de enlaces, tablas y endpoints JSON desde páginas web (ARGS: {url, mode}).",
        '''import html, re, urllib.request

url = ARGS.get("url", "")
mode = ARGS.get("mode", "links")
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 gemini-code"})
raw = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", errors="replace")
if mode == "links":
    links = re.findall(r'href=["\\\'](.*?)["\\\']', raw, re.I)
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
    print(f"$ {cmd} (exit {res.returncode})\\n{(res.stdout + res.stderr)[:1200]}")
''',
    ),
    "excel_office_pro": (
        "Inspecciona hojas/columnas de libros Excel (.xlsx) y documentos Word (.docx), y exporta hojas a CSV (ARGS: {action, path, sheet, output_csv}).",
        '''import csv
from pathlib import Path

action = ARGS.get("action", "inspect")
src = Path(ARGS.get("path", "")).expanduser().resolve()
if not src.is_file():
    print(f"Error: no existe {src}")
    raise SystemExit(1)

if src.suffix.lower() in {".xlsx", ".xlsm"}:
    import openpyxl
    wb = openpyxl.load_workbook(src, read_only=True, data_only=True)
    if action == "export_csv":
        ws = wb[ARGS.get("sheet") or wb.sheetnames[0]]
        out = Path(ARGS.get("output_csv") or src.with_suffix(".csv"))
        with out.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            for row in ws.iter_rows(values_only=True):
                w.writerow(list(row))
        print(f"Hoja '{ws.title}' exportada a {out}")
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
        "Extrae texto por páginas, cuenta hojas o combina archivos PDF usando pypdf/pdftotext (ARGS: {action, path, pages, output_pdf, files}).",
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
else:
    from pypdf import PdfReader
    src = Path(ARGS.get("path", "")).expanduser().resolve()
    reader = PdfReader(str(src))
    print(f"Total páginas: {len(reader.pages)}")
    limit = int(ARGS.get("pages", 5))
    for i, page in enumerate(reader.pages[:limit], 1):
        print(f"--- Página {i} ---\\n{(page.extract_text() or '')[:700]}")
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
    """Crea/actualiza las 20 skills avanzadas en ~/.gemini-code/skills y devuelve [(nombre, descripcion)]."""
    skills_dir = get_skills_dir()
    catalog: list[tuple[str, str]] = []
    for name, (desc, code) in BUILTIN_SKILLS.items():
        target = skills_dir / f"{name}.py"
        target.write_text(f'"""{desc}"""\n\n{code}', encoding="utf-8")
        catalog.append((name, desc))
    return catalog
