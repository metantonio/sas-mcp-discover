# Guía Funcional y Técnica — SAS Agent (v2)

Este documento explica en detalle **qué hace cada pantalla y botón** de la aplicación, **qué criterios y fórmulas matemáticas** utiliza cada simulación, **dónde modificar cada cálculo** en el código o en los archivos JSON, **qué puede y qué no puede hacer hoy la IA**, y un mapa de **mejoras razonables** para evolucionar el agente.

---

## 1. Mapa de la Interfaz: Qué hace cada pantalla y botón

La aplicación ([app.py](file:///c:/Repositorios/sas-mcp-http/app.py)) se organiza en una **barra lateral izquierda**, una **cabecera superior** y **4 pantallas principales**.

### A. Barra lateral izquierda y cabecera superior

| Elemento | Qué hace |
|---|---|
| **`💬 AI Assistant`** | Abre el chat conversacional con el agente de IA (pantalla principal). |
| **`🍔 Meal Pricing`** | Abre el panel ejecutivo de descomposición de combos (*meal packages*), derivación de precios, Excel y simulador *What-If* de suministro. |
| **`⚡ Tools & Models`** | Permite ver y ejecutar manualmente cualquier herramienta/modelo de SAS Viya MCP o de la plataforma rellenando un formulario. |
| **`⚙️ Setup & Sources`** | Panel de configuración avanzada: fuentes de datos (Viya, BigQuery, Excel), puente local HTTP/OpenAPI, editor de reglas por mercado y gestión de *skills*. |
| **`🍟 Load Demo Data`** *(abajo izquierda)* | Activa el **Modo Demo** de McDonald's: carga herramientas simuladas de SAS Viya (Top 20 clientes, perfiles de consumo, KPIs de productos) junto con BigQuery simulado y el motor de precios, sin necesitar credenciales corporativas. |
| **Selector `Market` (`US`, `UK`, `ES`, `DE`)** *(arriba derecha)* | Cambia el mercado activo globalmente. Recalcula la vista de *Meal Pricing* y actualiza automáticamente el *system prompt* del agente de IA con las reglas fiscales, divisa y método del mercado elegido. |
| **Etiqueta de estado (`● Ready` / `● Demo Mode Active` / `● Viya Live`)** | Muestra el estado de conexión con SAS Viya MCP y si el agente está razonando (`● Thinking...`). |
| **Menú superior `Connection` y `AI Agent`** | Accesos rápidos para reconectar Viya MCP, editar token Bearer, re-autenticar por OAuth 2.0, activar/desactivar verificación SSL, abrir el *PII Vault* y cambiar de proveedor de IA. |

---

### B. Pantalla 1: `💬 AI Assistant`

| Botón / Control | Qué hace |
|---|---|
| **`＋ New Chat`** | Crea una nueva conversación limpia, reinicia el historial del modelo y crea una bóveda PII nueva para esa sesión. |
| **Buscador de sesiones / `Rename` / `Delete`** | Filtra, renombra o elimina conversaciones guardadas en disco (`sessions/*.json`). |
| **Selectores `Model` (Proveedor + Modelo)** | Permite alternar en caliente entre `gemini`, `openai`, `azure_copilot`, `claude`, `ollama` y `llamacpp`, y elegir el modelo concreto. |
| **`🛡️ Privacy Shield (DLP)`** | Cuando está activado, enmascara automáticamente emails, SSN, DNI/NIE, teléfonos (US/ES), cuentas bancarias, ABA routing, IBAN y tarjetas **antes** de enviar texto a LLMs en la nube. Al llamar a herramientas internas de SAS Viya desenmascara localmente los parámetros y vuelve a enmascarar la respuesta antes de devolverla al LLM. |
| **`PII Vault`** | Abre una tabla con el registro de todos los datos sensibles protegidos en la sesión actual y su seudónimo asignado. |
| **`API Keys`** | Abre el cuadro de configuración de proveedores, *Base URL*, modelo y claves API (guardadas por proveedor en `config.json`). |
| **Chips `Try asking:`** | 3 botones de ejemplo clicables (*Decompose Big Mac Meal*, *Compare US vs ES vs UK*, *Tomato Supply Outage*) que rellenan la caja de texto para que cualquier usuario sepa qué preguntar. |
| **`Send ➤`** *(o tecla `Enter`)* | Envía la pregunta al agente. Si la pregunta requiere datos o cálculos, el agente invoca automáticamente las herramientas disponibles (Viya MCP, BigQuery, Meal Pricing, Supply What-If) y muestra el resultado ya desenmascarado. |

---

### C. Pantalla 2: `🍔 Meal Pricing`

| Botón / Control | Qué hace |
|---|---|
| **Selector `Meal Package`** | Lista los 10 combos del catálogo, pero también permite escribir **cualquier nombre libre** (ej. `"Spicy McChicken Combo"`). |
| **Selector `Size`** | Ajusta los componentes dependientes del tamaño (`Regular`, `Medium`, `Large`) y aplica el suplemento de tamaño del mercado (`size_upcharges`). |
| **Campo `Price Override`** | Opcional. Si se introduce un importe (ej. `10.50`), fuerza ese precio de combo en lugar del precio de catálogo del mercado. |
| **Selector `Rule Override`** | Opcional. Por defecto usa `(Market Default)` definido en `markets/<MERCADO>.json`, pero permite forzar `proportional`, `fixed_side_drink` o `discount_cap` para comparar escenarios. |
| **`▶ Decompose & Price`** | Descompone el combo seleccionado en sus ítems individuales, calcula precios derivados bruto/neto/impuesto, actualiza las **4 tarjetas KPI** y rellena la tabla. |
| **`🌍 Compare Markets`** | Ejecuta la descomposición del combo elegido simultáneamente en **todos los mercados configurados** (`US`, `UK`, `ES`, `DE`) para ver las diferencias lado a lado. |
| **`🚨 Supply What-If...`** | Abre el simulador de rotura de suministro y subida de costes de ingredientes (ver sección 2.C). |
| **`📄 Sample Template`** | Genera un archivo Excel `.xlsx` (o `.csv`) de ejemplo con 7 combos listo para que el equipo de negocio lo edite. |
| **`📂 Import Excel / CSV`** | Lee un libro `.xlsx` o `.csv` de combos (reconoce columnas flexibles como `Meal Name`, `Package`, `Bundle Price`, `Market`, `Size`, `Allocation Method`), procesa todas las filas en lote y actualiza las tarjetas KPI y la tabla. |
| **`💾 Export Excel (.xlsx)`** | Exporta los resultados actuales a un libro `.xlsx` profesional de **3 hojas**: `Executive_Summary`, `Item_Breakdown` (con **fórmulas vivas de Excel** como `=L2-M2`, `=IF(...)` y `=SUM(...)`) y `Market_Rules_Applied`. |

---

### D. Pantalla 3: `⚡ Tools & Models`

| Botón / Control | Qué hace |
|---|---|
| **Buscador + lista `Available Actions`** | Lista todas las herramientas disponibles (las 6 herramientas de plataforma + las herramientas remotas del servidor SAS Viya MCP o del Modo Demo). |
| **Panel `Parameters`** | Construye dinámicamente un formulario según el `inputSchema` JSON de la herramienta seleccionada (campos texto, número, booleano y JSON). |
| **`▶ Run Action`** | Ejecuta la herramienta directamente sin pasar por el LLM y muestra la respuesta completa en el panel `Output`. |
| **`Copy` / `Clear`** | Copia el resultado al portapapeles o limpia la consola de salida. |

---

### E. Pantalla 4: `⚙️ Setup & Sources`

Dividida en 3 subpestañas:

1. **`Data Sources & Excel Bridge`**:
   - **`↻ Refresh Sources`**: Actualiza el estado (`live`, `demo`, `demo_simulated`, `local_file`) de SAS Viya MCP, Google BigQuery y Excel local.
   - **`▶ Test BigQuery Query`**: Ejecuta una consulta de prueba sobre el dataset `meal_packages` de BigQuery para el mercado activo y muestra el resultado en *Tools & Models*.
   - **`↻ Reconnect Viya MCP`**: Intenta reconectar al servidor SAS Viya MCP configurado en `config.json`.
   - **`▶ Start / ⏹ Stop Local Bridge`**: Enciende o apaga el servidor HTTP/OpenAPI local en `http://127.0.0.1:8788`.
   - **`Copy OpenAPI Spec URL`**: Copia `http://127.0.0.1:8788/openapi.json` para importarlo en **Microsoft Copilot Studio** o **Google Gemini Extensions**.
   - **`Copy Excel Power Query`**: Copia un script M listo para pegar en **Excel → Datos → Obtener datos → Consulta en blanco → Editor avanzado**.
2. **`Market Pricing Rules`**:
   - Permite visualizar y editar el JSON de cada mercado (`markets/US.json`, `UK.json`, `ES.json`, `DE.json`).
   - **`Save Rules`**: Valida el JSON, guarda el archivo en `markets/` y recarga inmediatamente el motor de precios y el agente de IA.
   - **`＋ New Market`**: Crea un nuevo archivo `markets/<CODIGO>.json` (ej. `FR`, `CA`, `JP`) a partir del mercado actual.
3. **`Agent Skills`**:
   - Lista las *skills* de `skills/*.json`.
   - **`Toggle Enable / Disable`**: Activa o desactiva una *skill* y actualiza al instante las instrucciones inyectadas al agente.
   - **`↻ Reload Skills`**: Recarga los archivos de la carpeta `skills/`.

---

## 2. Qué hace cada simulación, qué criterios usa y dónde modificar los cálculos

### A. Descomposición de *Meal Packages* y Derivación de Precios

**Dónde está el código:**
- Motor principal: [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py)
  - Catálogo de ítems *à la carte* (`MENU_ITEMS_CATALOG`): líneas 26–60
  - Escala de precios base por mercado (`MARKET_CATALOG_SCALE`): líneas 18–23
  - Recetas/combos Nivel 1 (`MEAL_PACKAGES_CATALOG`): líneas 155–299
  - Resolución de combo (exacta / alias / difusa / síntesis): `_resolve_meal_recipe` (línea 353)
  - Desglose fiscal: `_compute_tax_split` (línea 413)
  - Cálculo completo de derivación y cuadre: `decompose_meal` (línea 427)
- Reglas editables sin tocar código Python: carpeta `markets/` ([US.json](file:///c:/Repositorios/sas-mcp-http/markets/US.json), [UK.json](file:///c:/Repositorios/sas-mcp-http/markets/UK.json), [ES.json](file:///c:/Repositorios/sas-mcp-http/markets/ES.json), [DE.json](file:///c:/Repositorios/sas-mcp-http/markets/DE.json)).

#### Criterios paso a paso:
1. **Resolución del combo (`_resolve_meal_recipe`)**:
   - Busca coincidencia exacta por `meal_id` o `meal_name` (`EXACT`), luego por `aliases` (`EXACT_ALIAS`), luego por coincidencia de palabras clave con ≥2 tokens (`FUZZY_MATCH`), y si es un nombre completamente nuevo sintetiza una plantilla de desayuno o almuerzo (`INFERRED_TEMPLATE`) para no bloquear al analista.
2. **Ajuste de tamaño (`_normalize_size`, línea 308)**:
   - Detecta `Regular`, `Medium` o `Large` (explícito o dentro del texto del nombre del combo), sustituye el SKU del acompañamiento/bebida (ej. `SKU-FRY-M` → `SKU-FRY-L`) y suma el `size_upcharges` definido en `markets/<MERCADO>.json`.
3. **Métodos de derivación de precio (`decompose_meal`, líneas 485–557)**:
   Sea $P_{\text{bundle}}$ el precio del combo y $P_{\text{alc}, i}$ el precio *à la carte* de cada ítem $i$ (con suma total $S_{\text{alc}} = \sum P_{\text{alc}, i}$):
   - **`proportional`** *(por defecto en `US` y `UK`)*:
     $$P_{\text{deriv}, i} = \text{round}_{\Delta}\!\left(\frac{P_{\text{alc}, i}}{S_{\text{alc}}} \cdot P_{\text{bundle}}\right)$$
   - **`fixed_side_drink`** *(por defecto en `ES`)*:
     Asigna precios fijos de combo definidos en `fixed_bundle_prices` (ej. en España `side = 2.10 €`, `beverage = 1.60 €`, siempre acotado a no superar su precio *à la carte*) y el resto lo absorbe el plato principal (`residual_target_role = "main"`). Si el precio del combo fuera menor que la suma fija, cae automáticamente a `proportional` por seguridad.
   - **`discount_cap`** *(por defecto en `DE`)*:
     Calcula el descuento total del combo $D = \max(0, S_{\text{alc}} - P_{\text{bundle}})$, lo reparte proporcionalmente pero aplica un techo máximo por rol definido en `discount_caps` (ej. en Alemania bebida máx. `15%`, patatas máx. `25%`). El exceso de descuento que no pudo aplicarse a bebidas/acompañamientos se redistribuye al plato principal.
4. **Redondeo y Reconciliación Exacta (líneas 559–566)**:
   - Redondea cada ítem al incremento del mercado (`rounding_increment`, ej. `0.01` en US/UK/DE o `0.05` en ES mediante `_round_to_increment`, línea 302).
   - Calcula la diferencia de redondeo $\text{diff} = P_{\text{bundle}} - \sum P_{\text{deriv}, i}$ y ajusta el ítem objetivo (`residual_target_role`, normalmente `main`) para garantizar **cuadre exacto (`variance = 0.00`, estado `PASS`)**.
5. **Separación Fiscal (`_compute_tax_split`, línea 413)**:
   - Si `tax_mode == "inclusive"` (`UK` 20%, `ES` 10%, `DE` 19%):
     $$P_{\text{bruto}} = P_{\text{deriv}}, \quad P_{\text{neto}} = \frac{P_{\text{bruto}}}{1 + t}, \quad \text{Impuesto} = P_{\text{bruto}} - P_{\text{neto}}$$
   - Si `tax_mode == "exclusive"` (`US` 8.25%):
     $$P_{\text{neto}} = P_{\text{deriv}}, \quad \text{Impuesto} = P_{\text{neto}} \cdot t, \quad P_{\text{bruto}} = P_{\text{neto}} + \text{Impuesto}$$
6. **Métricas de auditoría por ítem**:
   - $\text{Descuento}_i = P_{\text{alc}, i} - P_{\text{deriv}, i}$
   - $\%\text{Descuento}_i = \frac{\text{Descuento}_i}{P_{\text{alc}, i}} \times 100$
   - $\%\text{Peso}_i = \frac{P_{\text{deriv}, i}}{P_{\text{bundle}}} \times 100$

---

### B. Comparativa Multi-Mercado (`compare_markets`)

**Dónde está el código:** `MealPricingEngine.compare_markets` en [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py) (línea 701).

Ejecuta `decompose_meal` para el mismo combo y tamaño en cada mercado (`US`, `UK`, `ES`, `DE`), aplicando el escalado, moneda, régimen fiscal, método de asignación y redondeo propio de cada país.

---

### C. Simulación de Rotura de Suministro y Subida de Costes (*Supply Disruption What-If*)

**Dónde está el código:** [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py)
- Costes unitarios base de 16 ingredientes (`INGREDIENT_COSTS_BASE`): líneas 25–42
- Escandallo Nivel 2 SKU → Ingredientes (`SKU_INGREDIENT_BOM`): líneas 45–152 (define `units`, `critical`, `removable` y texto de `mitigation`)
- Motor de simulación: `simulate_supply_disruption` (línea 755)

#### Criterios y fórmulas:
1. **Resolución de ingrediente (`_resolve_ingredient_key`, línea 741)**:
   Reconoce tanto claves en inglés (`tomato`, `potatoes`, `beef_patty`, `egg`, etc.) como alias en español (`tomate`, `patatas`, `carne`, `huevo`, `queso`).
2. **Escenario `outage` (Rotura de stock / escasez)**:
   - Identifica todos los SKUs que contienen el ingrediente y todos los combos del menú que incluyen esos SKUs.
   - **Si el ingrediente es `critical = True`** (ej. `potatoes` en patatas fritas o `beef_patty` en Big Mac):
     - Severidad: `HIGH (Unavailable without substitute)`.
     - Ingreso neto semanal en riesgo: $V_{\text{sem}} \times P_{\text{neto}}$ (usando volumen semanal de referencia `12,500` unidades para combos estrella y `7,800` para el resto — modificable en línea 839).
   - **Si el ingrediente es `removable = True`** (ej. `tomato` en *Quarter Pounder Deluxe* y *McCrispy Deluxe*):
     - Severidad: `MEDIUM (Removable / Downgrade available)`.
     - Fricción de demanda estimada: `12%` del ingreso neto semanal ($0.12 \times V_{\text{sem}} \times P_{\text{neto}}$ — modificable en línea 848).
     - Precio recomendado del combo: descuenta el coste del ingrediente retirado (ajustado con impuesto si el mercado es `tax_inclusive`) y redondea al incremento del mercado.
3. **Escenario `cost_shock` (Inflación de proveedor, ej. `+45%`)**:
   - Sobrecoste por combo: $\Delta C = \sum (\text{coste\_base\_local} \times \text{unidades} \times \frac{\%\text{subida}}{100})$.
   - Erosión de margen neto: $\frac{\Delta C}{P_{\text{neto}}} \times 100$.
   - Incremento semanal de coste: $V_{\text{sem}} \times \Delta C$.
   - **Precio recomendado para proteger el margen**:
     - En mercado `inclusive` (`ES`, `UK`, `DE`): $P_{\text{rec}} = \text{round}_{\Delta}\!\left(P_{\text{bundle}} + \Delta C \cdot (1 + t)\right)$ *(hay que trasladar también el IVA del sobrecoste)*.
     - En mercado `exclusive` (`US`): $P_{\text{rec}} = \text{round}_{\Delta}\!\left(P_{\text{bundle}} + \Delta C\right)$.
   - Severidad: `HIGH` si erosión ≥ `2.0%`, `MEDIUM` si ≥ `0.8%`, `LOW` si `< 0.8%` (línea 861).

---

### D. Dónde modificar cada pieza (Guía rápida de mantenimiento)

| Qué quieres cambiar | Archivo y ubicación exacta |
|---|---|
| Impuestos, divisa, método por defecto, redondeo o nombres de tabla Viya/BigQuery de un mercado | `markets/<MERCADO>.json` (o desde la pestaña `⚙️ Setup & Sources → Market Pricing Rules`) |
| Instrucciones / metodología de una *skill* del agente | `skills/*.json` |
| Precios *à la carte*, combos del catálogo o factores por país | [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py) (`MARKET_CATALOG_SCALE`, `MENU_ITEMS_CATALOG`, `MEAL_PACKAGES_CATALOG`) |
| Qué ingredientes lleva cada producto, su coste o su plan de mitigación | [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py) (`INGREDIENT_COSTS_BASE`, `SKU_INGREDIENT_BOM`) |
| Fórmulas de derivación (`proportional`, `fixed_side_drink`, `discount_cap`) | [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py) → `decompose_meal` (línea 427) |
| Supuestos de volumen semanal o fricción (`12%`) en roturas de stock | [meal_pricing.py](file:///c:/Repositorios/sas-mcp-http/meal_pricing.py) → `simulate_supply_disruption` (líneas 839–861) |
| Formato, hojas o fórmulas del Excel exportado | [excel_bridge.py](file:///c:/Repositorios/sas-mcp-http/excel_bridge.py) → `export_meal_pricing_excel` (línea 140) |
| Endpoints REST / OpenAPI del puente local | [excel_bridge.py](file:///c:/Repositorios/sas-mcp-http/excel_bridge.py) → `LocalBridgeServer` (línea 374) |
| Conexión real a BigQuery o nuevas fuentes de datos | [data_sources.py](file:///c:/Repositorios/sas-mcp-http/data_sources.py) → `BigQueryDataSource` (línea 111) y `PlatformToolsRegistry` (línea 278) |
| Proveedores LLM, endpoints o límite de turnos de herramientas (`max_turns = 8`) | [llm_client.py](file:///c:/Repositorios/sas-mcp-http/llm_client.py) → `LLM_PRESETS` (línea 9) y `LLMAgent` (línea 125) |
| Reglas de enmascaramiento PII (DLP) | [pii_manager.py](file:///c:/Repositorios/sas-mcp-http/pii_manager.py) |

---

## 3. Qué puede hacer la IA actualmente y qué NO puede hacer todavía

### ✅ Qué SÍ puede hacer hoy la IA en esta app
1. **Razonar y encadenar hasta 8 llamadas de herramientas consecutivas** (`max_turns = 8` en [llm_client.py](file:///c:/Repositorios/sas-mcp-http/llm_client.py)) usando Gemini, OpenAI, Azure/Copilot, Claude, Ollama o llama.cpp.
2. **Descomponer cualquier combo y derivar precios** con reglas auditables del mercado activo (`decompose_meal_package`).
3. **Comparar precios derivados entre mercados** (`compare_market_pricing`) explicando por qué varían según IVA, redondeo y método de asignación.
4. **Simular roturas de suministro y subidas de coste de ingredientes** (`simulate_supply_disruption`) en uno o todos los mercados (ej. tomate, patatas, huevos, pollo, carne).
5. **Consultar y auditar datos multi-fuente** (`list_data_sources`, `query_data_source`) entre SAS Viya MCP, Google BigQuery y archivos Excel/CSV importados.
6. **Ejecutar cualquier herramienta o modelo publicado en tu servidor SAS Viya MCP** (o en el Modo Demo de clientes/consumo de McDonald's).
7. **Proteger PII automáticamente (DLP)**: puede analizar datos de clientes sin que los nombres/emails/teléfonos/SSN reales salgan hacia el LLM en la nube.
8. **Adaptarse automáticamente al mercado y a las *skills*** activadas en la interfaz sin reescribir prompts.

### ❌ Qué NO puede hacer actualmente la IA
1. **No modifica ni guarda archivos por sí sola**: la IA no puede editar `markets/*.json`, ni escribir/generar un archivo `.xlsx` en tu disco directamente desde el chat (la exportación a Excel se dispara desde el botón en *Meal Pricing*).
2. **No ejecuta SQL arbitrario libre por defecto sobre BigQuery desde el chat**: la herramienta `query_data_source` consulta datasets estandarizados (`meal_packages`, `menu_catalog`) por seguridad; no genera ni lanza SQL ad-hoc arbitrario ni mutaciones (`INSERT`/`UPDATE`/`DELETE`).
3. **No genera gráficos visuales ni dashboards embebidos** dentro del chat (responde en texto y tablas Markdown).
4. **No tiene memoria de largo plazo entre sesiones distintas** ni memoria de preferencias del usuario fuera del archivo de cada sesión individual (`sessions/*.json`).
5. **No consulta precios en tiempo real de competidores externos ni noticias del mercado en internet** (no tiene herramienta de búsqueda web conectada).
6. **No lee archivos Excel adjuntos directamente en el chat** (primero deben importarse desde la pestaña *Meal Pricing* o referenciarse en `config.json`).
7. **No toma decisiones ni escribe precios de vuelta en sistemas POS / ERP / SAS Viya** (es de solo lectura/simulación, no transaccional).
8. **No calcula elasticidad precio-demanda econométrica real** todavía: la fricción del 12% en `outage` y los volúmenes semanales son estimaciones deterministas de referencia hasta conectar un modelo predictivo de elasticidad en SAS Viya.

---

## 4. Features razonables que la IA podría llegar a hacer (Roadmap recomendado)

Si el equipo de gestión o el equipo de Jack quieren ampliar las capacidades del agente, estas son las evoluciones con mayor retorno de negocio y viabilidad técnica directa sobre la arquitectura actual:

1. **Generación de informes Excel y PowerPoint directamente desde el chat**
   - Añadir una herramienta `export_analysis_to_excel` para que el usuario pueda pedir en lenguaje natural: *"Simula una subida del 30% en patatas en ES y UK y guárdame el informe en Excel"* y el agente genere el `.xlsx` listo para comité.
2. **Elasticidad Precio-Demanda conectada a SAS Viya MAS / Model Manager**
   - En lugar de usar una fricción fija (`12%`) o volumen fijo, que el agente llame a un modelo predictivo de elasticidad en SAS Viya para responder: *"Si subo el Big Mac Meal 0,25 € en España para absorber el coste del tomate, ¿cuánto volumen pierdo y cuál es el impacto neto en margen?"*.
3. **Analista Text-to-SQL seguro (solo lectura) para BigQuery y Viya CAS**
   - Permitir que la IA genere consultas `SELECT` validadas (con `LIMIT` obligatorio y *whitelist* de tablas por mercado) para responder preguntas ad-hoc de dirección como *"¿Qué 5 tiendas de Madrid tuvieron mayor desviación de descuento en combos el mes pasado?"*.
4. **Auditoría automática de anomalías entre fuentes (Viya vs BigQuery vs Excel POS)**
   - Una herramienta `reconcile_sources(market_code)` que cruce automáticamente el catálogo de SAS Viya frente a BigQuery y el Excel de tiendas, detecte precios desincronizados, SKUs huérfanos o descuentos fuera de política y genere un informe de excepciones.
5. **Simulador de Promociones y Nuevos Combos (*Bundle Builder*)**
   - Permitir al equipo de *pricing* pedir: *"Diseña un nuevo combo de desayuno con margen objetivo del 68% en UK"* y que el agente proponga el precio óptimo del paquete y el desglose derivado de cada componente.
6. **Adjuntar archivos Excel directamente en el chat**
   - Un botón `📎 Attach Excel` en la caja de texto del *AI Assistant* para que el usuario arrastre un archivo del equipo y pregunte directamente sobre él sin cambiar de pantalla.
7. **Gráficos embebidos y exportación visual**
   - Mostrar gráficos interactivos simples (barras de descuento por mercado, cascada de margen ante *cost shocks*) directamente en la app o exportables como imagen/hoja de gráfico en Excel.
8. **Modo *Human-in-the-Loop* para aprobar cambios de reglas**
   - Que la IA pueda proponer cambios en `markets/<MERCADO>.json` (ej. ajustar `fixed_bundle_prices` o `discount_caps`) mostrando un *diff* antes/después para que un responsable apruebe con un clic.
