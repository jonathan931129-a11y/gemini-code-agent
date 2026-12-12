from __future__ import annotations

import io
import re
import shutil
import urllib.request
import zipfile
from pathlib import Path

from .config import get_app_home


def get_external_skills_dir() -> Path:
    d = get_app_home() / "external_skills"
    d.mkdir(parents=True, exist_ok=True)
    return d


# 50 external popular Agent Skills (SKILL.md standard) curated from 2026 community leaderboards
EXTERNAL_POPULAR_SKILLS: list[dict[str, str]] = [
    {
        "name": "mattpocock-grill-prd",
        "category": "Ingeniería & Arquitectura",
        "source": "mattpocock/skills",
        "description": "Cuestiona supuestos del plan, redacta PRDs claros y divide entregas antes de escribir código.",
        "body": "1. Haz 5 preguntas difíciles sobre bordes, fallos y alcance antes de codificar.\n2. Redacta un PRD corto: Objetivo, No-Objetivos, Flujo, Criterios de aceptación.\n3. Divide en tareas verificables de 1 solo PR.",
    },
    {
        "name": "cloudflare-security-audit",
        "category": "Seguridad",
        "source": "cloudflare/skills",
        "description": "Auditoría de seguridad ofensiva: mapea superficie de ataque, busca vulnerabilidades y verifica hallazgos.",
        "body": "1. Lista todos los endpoints, entradas de usuario, auth y almacenamiento.\n2. Revisa SSRF, XSS, SQLi, IDOR, deserialización y secretos expuestos.\n3. Clasifica por severidad (Crítica/Alta/Media) con prueba reproducible y parche exacto.",
    },
    {
        "name": "vercel-react-best-practices",
        "category": "Frontend & Web",
        "source": "vercel-labs/agent-skills",
        "description": "Patrones de alto rendimiento para React y Next.js: Server Components, bundle size y waterfall elimination.",
        "body": "1. Evita fetch en cascada: paraleliza con Promise.all o Server Components.\n2. Usa dynamic imports para librerías pesadas.\n3. Minimiza 'use client' a hojas interactivas y memoiza solo donde haya re-renders medidos.",
    },
    {
        "name": "supabase-postgres-best-practices",
        "category": "Bases de Datos",
        "source": "supabase/agent-skills",
        "description": "Optimización PostgreSQL/Supabase: índices, políticas RLS, migraciones seguras y análisis EXPLAIN.",
        "body": "1. Verifica RLS (Row Level Security) en cada tabla pública.\n2. Crea índices B-Tree/GIN en columnas de filtro, JOIN y políticas RLS.\n3. Evita N+1 y usa transacciones cortas + pooling.",
    },
    {
        "name": "andrej-karpathy-coding",
        "category": "Ingeniería & Arquitectura",
        "source": "multica-ai/andrej-karpathy-skills",
        "description": "Disciplina de programación minimalista: cambios quirúrgicos, cero sobre-ingeniería y verificación real.",
        "body": "1. Lee los archivos afectados antes de proponer cambios.\n2. Mantén diffs mínimos: no refactorices código no relacionado.\n3. Verifica cada cambio ejecutando tests o compilación real.",
    },
    {
        "name": "ecc-harness-optimizer",
        "category": "Agentes & IA",
        "source": "affaan-m/ECC",
        "description": "Optimización de contexto, memoria de proyecto, investigación previa y reducción de tokens en agentes.",
        "body": "1. Resume contexto largo en checkpoints acotados.\n2. Investiga símbolos y definiciones antes de editar.\n3. Evita repetir llamadas fallidas sin cambiar parámetros.",
    },
    {
        "name": "coreyhaines-marketing-cro",
        "category": "Marketing & Negocio",
        "source": "coreyhaines31/marketingskills",
        "description": "Optimización de conversión (CRO), copywriting persuasivo, propuestas de valor y embudos de venta.",
        "body": "1. Titular orientado a beneficio medible en < 8 palabras.\n2. Elimina fricción del CTA y añade prueba social verificable.\n3. Estructura: Dolor -> Mecanismo -> Prueba -> Oferta sin riesgo.",
    },
    {
        "name": "seo-ai-search-audit",
        "category": "Marketing & Negocio",
        "source": "coreyhaines31/marketingskills",
        "description": "Auditoría SEO técnica y de visibilidad en buscadores IA: meta tags, schema JSON-LD, Core Web Vitals.",
        "body": "1. Revisa H1 único, canonical, robots.txt, sitemap.xml y OpenGraph.\n2. Añade Schema.org JSON-LD acorde al contenido.\n3. Detecta enlaces rotos, imágenes sin alt y contenido duplicado.",
    },
    {
        "name": "impeccable-ui-design",
        "category": "Frontend & Web",
        "source": "community/impeccable",
        "description": "Diseño UI/UX premium con jerarquía tipográfica, espaciado 8px, contraste y cero estética genérica.",
        "body": "1. Define paleta con 1 acento + neutros en escala 8px.\n2. Usa jerarquía clara de pesos tipográficos y estados hover/focus.\n3. Evita tarjetas vacías o gradientes saturados innecesarios.",
    },
    {
        "name": "remotion-programmatic-video",
        "category": "Media & Contenido",
        "source": "remotion-dev/skills",
        "description": "Creación de videos programáticos en React/TypeScript con animaciones por frame y render MP4.",
        "body": "1. Estructura composiciones con useCurrentFrame() y spring()/interpolate().\n2. Separa escenas en componentes reutilizables a 30/60 fps.\n3. Renderiza con npx remotion render.",
    },
    {
        "name": "playwright-e2e-pro",
        "category": "Testing & QA",
        "source": "community/playwright-skill",
        "description": "Pruebas E2E robustas con Playwright: Page Object Model, fixtures, trazas y captura de errores.",
        "body": "1. Usa selectores semánticos (getByRole, getByLabel) en lugar de CSS frágil.\n2. Espera por respuestas de red o visibilidad, nunca sleeps fijos.\n3. Activa trace: 'on-first-retry' para depurar fallos.",
    },
    {
        "name": "systematic-debugging",
        "category": "Testing & QA",
        "source": "obra/superpowers",
        "description": "Depuración sistemática: reproduce primero, formula hipótesis falsable y verifica la causa raíz.",
        "body": "1. Reproduce el fallo con un comando o test mínimo.\n2. Lee el stack trace completo y revisa cambios recientes.\n3. Aplica un cambio mínimo y confirma que el test pasa.",
    },
    {
        "name": "verification-before-completion",
        "category": "Testing & QA",
        "source": "obra/superpowers",
        "description": "Prohíbe reportar una tarea como terminada sin ejecutar y leer la salida real de tests/build.",
        "body": "1. Ejecuta build, linter y suite de pruebas tras la última edición.\n2. Lee el código de salida y los errores reales.\n3. Reporta solo lo verificado en esta ejecución.",
    },
    {
        "name": "deep-security-audit",
        "category": "Seguridad",
        "source": "karanb192/awesome-claude-skills",
        "description": "Mapeo de superficie de ataque, modelos de amenaza STRIDE y verificación de vulnerabilidades.",
        "body": "1. Traza flujos de datos desde fuentes no confiables hasta sinks críticos.\n2. Evalúa autenticación, autorización y límites de tasa.\n3. Verifica cada hallazgo con evidencia en archivo y línea.",
    },
    {
        "name": "deep-secret-dependency-scan",
        "category": "Seguridad",
        "source": "karanb192/awesome-claude-skills",
        "description": "Escaneo local de secretos hardcodeados, claves API, dependencias vulnerables y permisos inseguros.",
        "body": "1. Busca patrones de API keys, tokens JWT, contraseñas y .env rastreados.\n2. Revisa pip-audit / npm audit / cargo audit.\n3. Propón rotación de secretos y .gitignore.",
    },
    {
        "name": "ai-code-review-triage",
        "category": "Ingeniería & Arquitectura",
        "source": "karanb192/awesome-claude-skills",
        "description": "Revisión de PR en 3 pasadas: bugs lógicos, contexto/contratos de llamadas y seguridad/rendimiento.",
        "body": "1. Pasada 1: Bugs lógicos, nulls, condiciones de carrera.\n2. Pasada 2: Impacto en callers y tipos.\n3. Pasada 3: Seguridad, logs y cobertura de tests.",
    },
    {
        "name": "what-could-break-impact",
        "category": "Ingeniería & Arquitectura",
        "source": "karanb192/awesome-claude-skills",
        "description": "Análisis de impacto antes de editar: rastrea consumidores, datos persistidos y reglas duplicadas.",
        "body": "1. Busca todas las referencias al símbolo o tabla a modificar.\n2. Verifica compatibilidad hacia atrás de APIs y esquemas.\n3. Define un check concreto para cada consumidor crítico.",
    },
    {
        "name": "tastegate-ui-qa",
        "category": "Frontend & Web",
        "source": "karanb192/awesome-claude-skills",
        "description": "Verificación visual de interfaces web: contraste WCAG, desbordamientos, responsive y layout.",
        "body": "1. Inspecciona en viewports 1440px y 375px.\n2. Comprueba contraste >= 4.5:1 y ausencia de scroll horizontal.\n3. Valida estados vacíos, carga y error.",
    },
    {
        "name": "codebase-overview-map",
        "category": "Ingeniería & Arquitectura",
        "source": "truefoundry/skills",
        "description": "Mapa compacto de arquitectura del repositorio para orientarse sin gastar miles de tokens.",
        "body": "1. Lista carpetas principales, punto de entrada y flujo de datos.\n2. Documenta convenciones de nombres y comandos de test/build.\n3. Guarda el mapa en .gemini-code/REPO_MAP.md.",
    },
    {
        "name": "planning-task-breakdown",
        "category": "Productividad",
        "source": "collectivebrain/skills",
        "description": "Convierte especificaciones en tareas ordenadas con dependencias y criterios de aceptación.",
        "body": "1. Extrae requisitos funcionales y no funcionales.\n2. Ordena tareas por dependencias técnicas.\n3. Asigna criterio binario (Hecho / No hecho) a cada tarea.",
    },
    {
        "name": "firebase-security-rules-auditor",
        "category": "Seguridad",
        "source": "collectivebrain/skills",
        "description": "Audita reglas de Firestore y Cloud Storage desde la perspectiva de un atacante.",
        "body": "1. Revisa allow read, write: if true o falta de request.auth.\n2. Valida ownership (request.auth.uid == resource.data.ownerId).\n3. Verifica validación de tipos y tamaños en writes.",
    },
    {
        "name": "cloudflare-wrangler-ops",
        "category": "Cloud & DevOps",
        "source": "cloudflare/skills",
        "description": "Desarrollo, previews y despliegue de Workers, Pages, D1 y KV con Wrangler CLI.",
        "body": "1. Valida wrangler.toml y bindings (KV, D1, R2).\n2. Prueba localmente con wrangler dev antes de deploy.\n3. Revisa logs en vivo con wrangler tail.",
    },
    {
        "name": "n8n-workflow-architect",
        "category": "Automatización",
        "source": "czlonkowski/n8n-skills",
        "description": "Diseño y depuración de flujos n8n: webhooks, nodos HTTP, expresiones y manejo de errores.",
        "body": "1. Usa Error Trigger workflows para alertas.\n2. Valida expresiones {{ $json.campo }} y paginación.\n3. Exporta e inspecciona JSON del flujo antes de activar.",
    },
    {
        "name": "hookdeck-webhook-debugger",
        "category": "Backend & APIs",
        "source": "hookdeck/webhook-skills",
        "description": "Implementación segura de webhooks: firmas HMAC, idempotencia, reintentos y colas.",
        "body": "1. Verifica firma HMAC sobre el raw body antes de parsear JSON.\n2. Responde 200 rápido y procesa en cola.\n3. Usa event_id para garantizar idempotencia.",
    },
    {
        "name": "sentry-error-triage",
        "category": "Testing & QA",
        "source": "getsentry/sentry-for-ai",
        "description": "Triaje de errores de producción: agrupa stack traces, identifica regresiones y propone parches.",
        "body": "1. Prioriza por frecuencia, usuarios afectados y release reciente.\n2. Correlaciona breadcrumbs y variables de entorno.\n3. Genera test unitario que reproduzca el fallo.",
    },
    {
        "name": "nuwa-cognitive-distill",
        "category": "Agentes & IA",
        "source": "alchaincyf/nuwa-skill",
        "description": "Destila modelos mentales, heurísticas de decisión y estilo de expertos en guías reutilizables.",
        "body": "1. Extrae principios de decisión y anti-patrones del experto.\n2. Formula reglas 'Si X -> Haz Y' verificables.\n3. Empaqueta como skill portable.",
    },
    {
        "name": "gamedev-godot-unity",
        "category": "Videojuegos & 3D",
        "source": "gamedev-skills/awesome-gamedev-agent-skills",
        "description": "Patrones de arquitectura para Godot (GDScript/C#) y Unity: físicas, señales, escenas y rendimiento.",
        "body": "1. Usa _physics_process para movimiento rígido y señales para desacoplar.\n2. Evita GetComponent/Find en Update(); cachea referencias.\n3. Usa Object Pooling para proyectiles y partículas.",
    },
    {
        "name": "sprite-gen-atlas",
        "category": "Videojuegos & 3D",
        "source": "awesome-skills/sprite-gen",
        "description": "Generación y limpieza de sprites 2D, canales alfa y hojas de animación (sprite sheets/atlases).",
        "body": "1. Normaliza tamaño de frame (ej. 64x64) y punto pivote.\n2. Limpia bordes con alpha premultiplicado.\n3. Exporta atlas PNG + JSON de metadatos.",
    },
    {
        "name": "scrollytelling-brand-site",
        "category": "Frontend & Web",
        "source": "karanb192/awesome-claude-skills",
        "description": "Sitios web narrativos con animaciones al hacer scroll, presupuestos de rendimiento y QA.",
        "body": "1. Anima solo transform y opacity para mantener 60fps.\n2. Respeta prefers-reduced-motion.\n3. Optimiza assets WebP/AVIF y lazy loading.",
    },
    {
        "name": "secure-code-guardian",
        "category": "Seguridad",
        "source": "karanb192/awesome-claude-skills",
        "description": "Controles OWASP Top 10: autenticación, RBAC, validación estricta y cabeceras de seguridad.",
        "body": "1. Valida y sanitiza toda entrada en el servidor con esquemas tipados.\n2. Aplica principio de menor privilegio en rutas y consultas.\n3. Configura CSP, HSTS y cookies HttpOnly/SameSite.",
    },
    {
        "name": "unthrottled-route-check",
        "category": "Seguridad",
        "source": "karanb192/awesome-claude-skills",
        "description": "Detecta rutas API que llaman a LLMs o pasarelas de pago sin rate limiting ni autenticación.",
        "body": "1. Escanea handlers POST/PUT que llamen a OpenAI/Gemini/Anthropic/Stripe.\n2. Verifica middleware de auth + rate limit por IP/usuario.\n3. Añade límites de tamaño de payload.",
    },
    {
        "name": "working-memory-checkpoint",
        "category": "Agentes & IA",
        "source": "karanb192/awesome-claude-skills",
        "description": "Guarda checkpoints compactos de estado, decisiones y archivos modificados entre sesiones largas.",
        "body": "1. Resume objetivo, archivos tocados, tests corridos y próximo paso en < 250 palabras.\n2. Guarda en .gemini-code/checkpoint.md.\n3. Léelo al retomar la tarea.",
    },
    {
        "name": "wreck-it-chaos-qa",
        "category": "Testing & QA",
        "source": "karanb192/awesome-claude-skills",
        "description": "Pruebas exploratorias y de caos en apps web locales: inputs extremos, doble clic y red lenta.",
        "body": "1. Prueba campos vacíos, Unicode, strings largos y doble submit.\n2. Simula fallos 500 y latencia de red.\n3. Documenta pasos exactos para reproducir.",
    },
    {
        "name": "browser-use-autonomous",
        "category": "Automatización",
        "source": "browser-use/skills",
        "description": "Navegación autónoma, extracción de datos dinámicos SPA y automatización de formularios.",
        "body": "1. Prefiere APIs/JSON internos antes de raspar DOM.\n2. Usa selectores estables y respeta rate limits.\n3. Captura screenshot ante cualquier error.",
    },
    {
        "name": "nextjs-app-router-pro",
        "category": "Frontend & Web",
        "source": "vercel-labs/agent-skills",
        "description": "Arquitectura Next.js App Router: layouts, Server Actions, caché revalidateTag y streaming.",
        "body": "1. Usa Server Actions con validación Zod y revalidatePath/Tag.\n2. Envuelve lecturas lentas en <Suspense>.\n3. Maneja error.tsx y loading.tsx por segmento.",
    },
    {
        "name": "tailwind-design-tokens",
        "category": "Frontend & Web",
        "source": "community/tailwind-skill",
        "description": "Sistemas de diseño en Tailwind CSS: tokens semánticos, modo oscuro y componentes accesibles.",
        "body": "1. Define variables CSS para colores de superficie, texto y acento.\n2. Usa clases utilitarias consistentes sin valores mágicos repetidos.\n3. Verifica estados focus-visible.",
    },
    {
        "name": "python-fastapi-pro",
        "category": "Backend & APIs",
        "source": "community/fastapi-skill",
        "description": "APIs asíncronas con FastAPI, Pydantic v2, inyección de dependencias y tests con httpx.",
        "body": "1. Separa schemas Pydantic, routers y capa de servicios.\n2. Usa async def solo con drivers async reales (asyncpg/httpx).\n3. Cubre endpoints con TestClient / AsyncClient.",
    },
    {
        "name": "docker-compose-architect",
        "category": "Cloud & DevOps",
        "source": "community/docker-skill",
        "description": "Orquestación multi-contenedor con Docker Compose: healthchecks, volúmenes, redes y multi-stage.",
        "body": "1. Usa builds multi-stage para imágenes ligeras y usuario no-root.\n2. Define healthcheck y depends_on: condition: service_healthy.\n3. Nunca hornees secretos en el Dockerfile.",
    },
    {
        "name": "kubernetes-helm-ops",
        "category": "Cloud & DevOps",
        "source": "community/k8s-skill",
        "description": "Manifiestos Kubernetes y charts Helm: probes, requests/limits, HPA y diagnóstico de pods.",
        "body": "1. Configura livenessProbe, readinessProbe y resource limits.\n2. Usa kubectl describe pod y logs --previous para CrashLoopBackOff.\n3. Gestiona secretos con ExternalSecrets o SealedSecrets.",
    },
    {
        "name": "terraform-iac-audit",
        "category": "Cloud & DevOps",
        "source": "community/terraform-skill",
        "description": "Infraestructura como código con Terraform: módulos, estado remoto, IAM mínimo y plan audit.",
        "body": "1. Usa remote state con locking y nunca subas .tfstate a Git.\n2. Revisa terraform plan antes de apply buscando destrucciones.\n3. Aplica políticas IAM de mínimo privilegio.",
    },
    {
        "name": "github-actions-ci-cd",
        "category": "Cloud & DevOps",
        "source": "community/gh-actions-skill",
        "description": "Pipelines CI/CD en GitHub Actions: caché de dependencias, matriz multi-SO, releases y permisos.",
        "body": "1. Define permissions mínimas en cada workflow.\n2. Fija versiones de actions por tag o SHA.\n3. Usa actions/cache y artifacts con retención acotada.",
    },
    {
        "name": "openapi-contract-gen",
        "category": "Backend & APIs",
        "source": "community/openapi-skill",
        "description": "Diseño API-first con OpenAPI 3.1: esquemas reutilizables, códigos de error RFC 7807 y SDKs.",
        "body": "1. Documenta todos los códigos 2xx/4xx/5xx y ejemplos.\n2. Usa Problem Details (application/problem+json) para errores.\n3. Valida el spec con spectral/redocly.",
    },
    {
        "name": "graphql-federation-pro",
        "category": "Backend & APIs",
        "source": "community/graphql-skill",
        "description": "Esquemas GraphQL escalables, prevención de N+1 con DataLoader, paginación Relay y límites de profundidad.",
        "body": "1. Usa DataLoader por request para evitar consultas N+1.\n2. Limita profundidad y complejidad de queries.\n3. Implementa paginación cursor-based (edges/pageInfo).",
    },
    {
        "name": "redis-caching-patterns",
        "category": "Bases de Datos",
        "source": "community/redis-skill",
        "description": "Patrones con Redis: cache-aside, TTL con jitter, rate limiting por ventana deslizante y locks.",
        "body": "1. Siempre define TTL + jitter para evitar cache stampede.\n2. Usa nombres de clave con namespace: app:entidad:id.\n3. Prefiere pipelines/Lua para operaciones atómicas.",
    },
    {
        "name": "rag-vector-pipeline",
        "category": "Agentes & IA",
        "source": "community/rag-skill",
        "description": "Pipelines RAG en producción: chunking semántico, búsqueda híbrida BM25+vector, reranking y evals.",
        "body": "1. Usa chunks de 300-600 tokens con solapamiento y metadatos de fuente.\n2. Combina búsqueda léxica + vectorial y aplica reranker.\n3. Mide Recall@K y fidelidad con un set de evaluación.",
    },
    {
        "name": "a11y-wcag-auditor",
        "category": "Frontend & Web",
        "source": "community/a11y-skill",
        "description": "Auditoría de accesibilidad WCAG 2.2 AA: navegación por teclado, roles ARIA, foco y contraste.",
        "body": "1. Todo elemento interactivo debe ser alcanzable con Tab/Enter/Space.\n2. Usa HTML semántico antes que ARIA manual.\n3. Verifica contraste >= 4.5:1 en texto normal y 3:1 en grande.",
    },
    {
        "name": "i18n-localization-pro",
        "category": "Frontend & Web",
        "source": "community/i18n-skill",
        "description": "Internacionalización completa: extracción de claves, pluralización ICU, fechas/monedas y RTL.",
        "body": "1. Extrae todo texto visible a diccionarios por locale.\n2. Usa Intl.NumberFormat y Intl.DateTimeFormat.\n3. Nunca concatenes fragmentos traducidos; usa variables en el mensaje.",
    },
    {
        "name": "changelog-semver-release",
        "category": "Productividad",
        "source": "community/release-skill",
        "description": "Genera CHANGELOG.md, notas de release y bump SemVer a partir de Conventional Commits.",
        "body": "1. Agrupa commits por feat, fix, perf, breaking changes.\n2. Incrementa MAJOR/MINOR/PATCH según SemVer.\n3. Incluye guía breve de migración si hay breaking changes.",
    },
    {
        "name": "stripe-billing-webhooks",
        "category": "Backend & APIs",
        "source": "community/stripe-skill",
        "description": "Integración de Stripe Checkout, suscripciones, portales de cliente y webhooks idempotentes.",
        "body": "1. Verifica stripe-signature con el endpoint secret.\n2. Sincroniza estado de suscripción vía webhooks, no solo redirect.\n3. Usa Idempotency-Key en creación de cobros.",
    },
    {
        "name": "agenttrace-cost-audit",
        "category": "Agentes & IA",
        "source": "karanb192/awesome-claude-skills",
        "description": "Auditoría de sesiones de agentes: tokens por turno, latencia, tool calls fallidas y ahorro de costes.",
        "body": "1. Identifica prompts inflados y herramientas llamadas en bucle.\n2. Aplica carga progresiva de skills y cacheo de resultados.\n3. Enruta tareas simples a modelos rápidos/gratuitos.",
    },
    {
        "name": "planning-with-files",
        "category": "Agentes & IA",
        "source": "snyk/planning-with-files",
        "description": "Planificación persistente estilo Manus: task_plan.md, regla de 2 acciones y actualización tras cada paso.",
        "body": "1. Crea task_plan.md antes de tareas complejas.\n2. Regla de 2 acciones: guarda hallazgos clave en disco cada 2 búsquedas/lecturas.\n3. Relee el plan antes de decisiones importantes y registra errores para no repetirlos.",
    },
    {
        "name": "sql-query-optimizer",
        "category": "Bases de Datos",
        "source": "gaetanocastaldo88/awesome-claude-skills",
        "description": "Analiza planes EXPLAIN, recomienda índices compuestos/parciales y reescribe SQL lento.",
        "body": "1. Ejecuta EXPLAIN ANALYZE para localizar Seq Scan o sort spills.\n2. Reemplaza SELECT * y subconsultas correlacionadas por JOIN/CTE.\n3. Sugiere índices cubrientes según filtros WHERE y ORDER BY.",
    },
    {
        "name": "data-profiling-eda",
        "category": "Datos & BI",
        "source": "BehiSecc/awesome-claude-skills",
        "description": "Análisis exploratorio (EDA) automático: distribuciones, nulos, outliers, cardinalidad y correlaciones.",
        "body": "1. Calcula conteo de filas, % de nulos, valores únicos y percentiles.\n2. Detecta outliers (IQR/Z-score) y sesgos de fecha.\n3. Resume hallazgos accionables antes de modelar en Power BI o Python.",
    },
    {
        "name": "bi-dashboard-spec",
        "category": "Datos & BI",
        "source": "BehiSecc/awesome-claude-skills",
        "description": "Especificación profesional de dashboards BI: mapa de KPIs, jerarquía visual, filtros y tipo de gráfico óptimo.",
        "body": "1. Define 3-5 KPIs ejecutivos arriba a la izquierda (patrón F/Z).\n2. Asigna gráfico por pregunta: tendencia=línea, ranking=barras horizontales, composición=stacked.\n3. Documenta medidas DAX requeridas y granularidad de filtros.",
    },
    {
        "name": "csv-data-summarizer",
        "category": "Datos & BI",
        "source": "ComposioHQ/awesome-claude-skills",
        "description": "Resume automáticamente archivos CSV grandes con métricas clave, segmentaciones y anomalías.",
        "body": "1. Detecta columnas numéricas, fechas y categorías automáticamente.\n2. Genera tabla resumen por top categorías y evolución temporal.\n3. Señala inconsistencias de formato o duplicados.",
    },
    {
        "name": "anomaly-forecast-detect",
        "category": "Datos & BI",
        "source": "BehiSecc/awesome-claude-skills",
        "description": "Detección de anomalías en series temporales, atribución de causa raíz y proyección de escenarios.",
        "body": "1. Separa tendencia, estacionalidad y residuo en la serie.\n2. Marca puntos fuera de banda (+/- 2.5 sigma) con fecha y magnitud.\n3. Presenta escenario conservador, probable y optimista.",
    },
    {
        "name": "data-contract-validator",
        "category": "Datos & BI",
        "source": "BehiSecc/awesome-claude-skills",
        "description": "Valida contratos de datos, esquemas esperados, tipos, unicidad y reglas de calidad antes de ETL/BI.",
        "body": "1. Verifica nombres de columnas, tipos y nulabilidad obligatoria.\n2. Comprueba llaves primarias sin duplicados ni huérfanos.\n3. Falla rápido con reporte claro si el origen rompe el contrato.",
    },
    {
        "name": "llm-output-evals",
        "category": "Agentes & IA",
        "source": "BehiSecc/awesome-claude-skills",
        "description": "Banco de evaluación multi-IA (Mesa de IAs): mide precisión, adherencia a formato, latencia y fallos.",
        "body": "1. Define casos dorados de entrada -> salida esperada.\n2. Evalúa tasa de éxito en herramientas, alucinaciones y latencia p95.\n3. Ajusta el enrutamiento de modelos según puntaje real.",
    },
    {
        "name": "snyk-code-secrets-fix",
        "category": "Seguridad",
        "source": "snyk/claude-skills",
        "description": "Detecta vulnerabilidades en código, dependencias vulnerables y secretos antes de hacer commit/push.",
        "body": "1. Revisa dependencias (requirements.txt, package.json) contra CVEs.\n2. Bloquea tokens/keys antes de git commit.\n3. Propone parche mínimo compatible sin romper APIs.",
    },
    {
        "name": "github-pr-review-gate",
        "category": "Ingeniería & Arquitectura",
        "source": "snyk/github-pr-review",
        "description": "Flujo estricto de revisión de Pull Requests en GitHub con comentarios por archivo/línea y aprobación.",
        "body": "1. Revisa diff completo buscando regresiones y tests faltantes.\n2. Prepara comentarios concretos con archivo, línea y sugerencia.\n3. Pide confirmación explícita antes de publicar la revisión.",
    },
    {
        "name": "pro-workflow-worktrees",
        "category": "Productividad",
        "source": "rohitg00/pro-workflow",
        "description": "Flujo profesional con memoria autocorrectiva, ramas/worktrees paralelos y checklist de cierre.",
        "body": "1. Aísla experimentos grandes en git worktree o rama dedicada.\n2. Registra aprendizajes repetidos en memory.md.\n3. Cierra cada sesión con compileall + tests + git status limpio.",
    },
    {
        "name": "skills-janitor-audit",
        "category": "Agentes & IA",
        "source": "rohitg00/awesome-claude-code-toolkit",
        "description": "Audita, deduplica y optimiza el catálogo de skills instaladas para evitar solapamientos y ahorrar tokens.",
        "body": "1. Detecta skills con descripciones ambiguas o duplicadas.\n2. Fusiona capacidades complementarias en una sola skill limpia.\n3. Verifica que cada skill tenga disparadores claros.",
    },
]


def _render_skill_md(item: dict[str, str]) -> str:
    return (
        f"---\n"
        f"name: {item['name']}\n"
        f"description: {item['description']}\n"
        f"category: {item['category']}\n"
        f"source: {item['source']}\n"
        f"---\n\n"
        f"# {item['name']}\n\n"
        f"**Categoría:** {item['category']} | **Origen:** `{item['source']}`\n\n"
        f"## Instrucciones operativas\n{item['body']}\n"
    )


def _parse_skill_md(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    name = path.parent.name
    desc = ""
    category = "Externa (SKILL.md)"
    source = "local"
    fm_match = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, re.S)
    body = text
    if fm_match:
        fm, body = fm_match.group(1), fm_match.group(2)
        for line in fm.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                k, v = k.strip().lower(), v.strip().strip('"').strip("'")
                if k == "name" and v:
                    name = v
                elif k == "description" and v:
                    desc = v
                elif k == "category" and v:
                    category = v
                elif k == "source" and v:
                    source = v
    if not desc:
        for ln in body.splitlines():
            clean = ln.strip().lstrip("#").strip()
            if clean:
                desc = clean[:180]
                break
    return {
        "name": name,
        "description": desc or "Skill externa en formato SKILL.md",
        "category": category,
        "source": source,
        "path": str(path),
        "body": body.strip(),
    }


def ensure_external_skills() -> list[dict[str, str]]:
    """Instala/actualiza las 50 skills externas populares en ~/.gemini-code/external_skills/<slug>/SKILL.md y lista todas."""
    ext_dir = get_external_skills_dir()
    for item in EXTERNAL_POPULAR_SKILLS:
        folder = ext_dir / item["name"]
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / "SKILL.md"
        if not target.exists():
            target.write_text(_render_skill_md(item), encoding="utf-8")

    catalog: list[dict[str, str]] = []
    for skill_md in sorted(ext_dir.glob("*/SKILL.md")):
        catalog.append(_parse_skill_md(skill_md))
    return catalog


def install_external_skill(source: str) -> str:
    """Instala una skill externa SKILL.md desde carpeta local, archivo .zip/.skill, URL raw o repo GitHub owner/repo."""
    src = (source or "").strip()
    if not src:
        return "Error: indica una ruta local, URL de SKILL.md o repositorio GitHub (ej. anthropics/skills)."

    ext_dir = get_external_skills_dir()
    local_p = Path(src).expanduser()

    # 1. Local directory containing SKILL.md
    if local_p.is_dir():
        found = list(local_p.rglob("SKILL.md"))
        if not found:
            return f"No se encontró ningún SKILL.md en {local_p}"
        installed = []
        for smd in found[:30]:
            meta = _parse_skill_md(smd)
            slug = re.sub(r"[^a-zA-Z0-9_-]", "-", meta["name"]).lower()
            dest = ext_dir / slug
            if dest.exists():
                shutil.rmtree(dest, ignore_errors=True)
            shutil.copytree(smd.parent, dest)
            installed.append(slug)
        return f"Instaladas {len(installed)} skills desde carpeta local: {', '.join(installed)}"

    # 2. Local .zip or .skill archive
    if local_p.is_file() and local_p.suffix.lower() in {".zip", ".skill"}:
        installed = []
        with zipfile.ZipFile(local_p, "r") as zf:
            skill_paths = [n for n in zf.namelist() if n.endswith("SKILL.md")]
            if not skill_paths:
                return f"El archivo {local_p.name} no contiene ningún SKILL.md."
            for sp in skill_paths[:30]:
                raw = zf.read(sp).decode("utf-8", errors="ignore")
                slug = Path(sp).parent.name or local_p.stem
                slug = re.sub(r"[^a-zA-Z0-9_-]", "-", slug).lower()
                dest = ext_dir / slug
                dest.mkdir(parents=True, exist_ok=True)
                (dest / "SKILL.md").write_text(raw, encoding="utf-8")
                installed.append(slug)
        return f"Instaladas {len(installed)} skills desde {local_p.name}: {', '.join(installed)}"

    # 3. Direct raw SKILL.md URL
    if src.startswith(("http://", "https://")) and src.endswith("SKILL.md"):
        req = urllib.request.Request(src, headers={"User-Agent": "gemini-code/1.0"})
        raw = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", errors="replace")
        slug = re.sub(r"[^a-zA-Z0-9_-]", "-", Path(src).parent.name or "custom-skill").lower()
        dest = ext_dir / slug
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "SKILL.md").write_text(raw, encoding="utf-8")
        return f"Skill '{slug}' instalada desde {src}"

    # 4. GitHub owner/repo or https://github.com/owner/repo
    gh_match = re.match(r"^(?:https?://github\.com/)?([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git|/tree/.*)?/?$", src)
    if gh_match:
        repo = gh_match.group(1)
        last_err = ""
        for branch in ("main", "master"):
            zip_url = f"https://github.com/{repo}/archive/refs/heads/{branch}.zip"
            try:
                req = urllib.request.Request(zip_url, headers={"User-Agent": "gemini-code/1.0"})
                data = urllib.request.urlopen(req, timeout=30).read()
                installed = []
                with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
                    for sp in [n for n in zf.namelist() if n.endswith("SKILL.md")][:50]:
                        raw = zf.read(sp).decode("utf-8", errors="ignore")
                        slug = Path(sp).parent.name or repo.split("/")[-1]
                        slug = re.sub(r"[^a-zA-Z0-9_-]", "-", slug).lower()
                        dest = ext_dir / slug
                        dest.mkdir(parents=True, exist_ok=True)
                        (dest / "SKILL.md").write_text(raw, encoding="utf-8")
                        installed.append(slug)
                if installed:
                    return f"Instaladas {len(installed)} skills desde GitHub ({repo}@{branch}): {', '.join(installed[:15])}"
                return f"El repositorio {repo} no contiene archivos SKILL.md."
            except Exception as e:
                last_err = str(e)
        return f"No se pudo descargar {repo} desde GitHub: {last_err}"

    return f"Origen no reconocido: {src}"
