# LoveDA Segmentation Pipeline - CanSat

> ## 📌 Estado del proyecto (2026-09-18)
> Este README describe **sólo la fase 1** (dataset LoveDA). El proyecto completo
> es un pipeline de misión con 60+ scripts; la documentación viva está en:
>
> | Documento | Qué contiene |
> |---|---|
> | [`../INFORME-IA-Y-ESTACION.md`](../INFORME-IA-Y-ESTACION.md) | **Informe completo con evidencias** (IA + estación): datasets, modelos, técnicas, lo que NO funcionó |
> | [`docs/ALINEACION-DPD.md`](docs/ALINEACION-DPD.md) | Cada requisito del DPD → implementación → estado |
> | [`docs/DATASETS-Y-TECNICAS.md`](docs/DATASETS-Y-TECNICAS.md) | Datasets (RescueNet, FLAME…) y técnicas de mejora |
> | [`MODELS.yaml`](MODELS.yaml) | **Qué modelo vuela**, con métricas medidas y hash |
> | [`docs/decisiones.yaml`](docs/decisiones.yaml) | Decisiones de diseño (fuente del informe) |
> | [`docs/reporte_pruebas.md`](docs/reporte_pruebas.md) | Informe generado con números medidos |
> | [`docs/CONVERSION-IMX500.md`](docs/CONVERSION-IMX500.md) | Conversión a `.rpk` (F4, PC Linux con Edge-MDT) |
> | [`docs/PI-USB-NCM.md`](docs/PI-USB-NCM.md) | Red por USB (NCM) para usar la Pi sin WiFi: servicio, IP 192.168.7.2 y pasos en Windows/Linux |
> | [`docs/PROCESO-LANZAMIENTO.md`](docs/PROCESO-LANZAMIENTO.md) | **Proceso completo**: prueba de mesa vs lanzamiento oficial, auto-apagado, checklists y comandos web |
> | [`docs/ENERGIA-Y-FASES.md`](docs/ENERGIA-Y-FASES.md) | Modos, Ve/Pi, precalentamiento, fases y apagado de seguridad |
> | [`docs/CAPTURA-DESCENSO-RAPIDO.md`](docs/CAPTURA-DESCENSO-RAPIDO.md) | Servicio de cámara, fotos del descenso y procesamiento post-vuelo |
> | [`pi/guia_pi.md`](pi/guia_pi.md) | Puesta a punto de la Raspberry + AI Camera |
>
> **Modelo de vuelo (terreno)**: `outputs/cansat_seg_terrain_v2_224.onnx`
> (mIoU **0.4996** y la mitad de cómputo que 320; el de 320, `cansat_seg_terrain_v2.onnx`,
> da 0.5219 si sobra tiempo de frame).
> **Daño two-stage de vuelo**: `outputs/cansat_damage_v3_bal.onnx`
> (IoU de dañado **0.735** en el dominio UAV).
> **Entrada**: `python mission_pipeline.py --camera --no-damage --det-backend imx500`.
> **Perfiles**: `--perfil rapido` agrupa lo mínimo de la Pi (terreno@224 +
> detección + estrés, sin daño/flood/fuego/severidad ni TTA/CRF/vis) y **no
> emite veredicto de daño**; `--perfil completo` (default) es el validado.
>
> ### Datasets y licencias
> | Dataset | Uso | Licencia | Restricción |
> |---|---|---|---|
> | LoveDA (Zenodo 5706578) | Segmentación de terreno (5 clases) | **CC BY 4.0** | Atribución |
> | xBD / xView2 | Modelos de daño estructural | **CC BY-NC-SA 4.0** | **No comercial + ShareAlike**: los pesos de daño son obra derivada |
> | RescueNet | Daño/severidad en el dominio UAV (el de vuelo) | investigación | Uso académico |
> | FloodNet (Kaggle) | Especialista de inundación | sin declarar en la ficha | Verificar antes de distribuir |
> | fire-smoke-seg (FLAME) | Fuego/humo (extensión) | **CC BY 4.0** | Atribución |
> | VisDrone | Fine-tune del detector de personas | términos del challenge | Verificar |
> | Esri World Imagery | `baseline.png` del siamés | términos de ArcGIS Online | Verificar |
> | EDSR (`models/EDSR_x2.pb`) | Super-resolución post-vuelo | ver repo de origen (Saafke/EDSR_Tensorflow) | Verificar |
>
> Los modelos entrenados **solo con LoveDA** (terreno) no tienen la
> restricción no-comercial; los de **daño** (xBD) sí. Ver `docs/reporte_pruebas.md` §6.

Pipeline de procesamiento del dataset LoveDA para segmentación semántica en el proyecto CanSat.

## Flujo de Trabajo

```
1. download_loveda.py    → Descarga Train.zip y Val.zip desde Zenodo
2. remap_loveda.py       → Remapea máscaras a 5 clases personalizadas
3. verify_dataset.py     → Verifica integridad del dataset
4. visualize_masks.py    → Genera visualizaciones para revisión
```

## Ejecución Rápida

```bash
# Opción 1: Ejecutar todo el pipeline de una vez
run_pipeline.bat

# Opción 2: Ejecutar paso a paso
venv\Scripts\activate
python download_loveda.py
python remap_loveda.py
python verify_dataset.py
python visualize_masks.py
```

## Estructura de Directorios

```
cansat_seg_poc/
├── dataset/
│   ├── loveda_raw/          # Datos originales sin modificar
│   │   ├── Train/
│   │   │   ├── Rural/
│   │   │   │   ├── images_png/
│   │   │   │   └── masks_png/
│   │   │   └── Urban/
│   │   │       ├── images_png/
│   │   │       └── masks_png/
│   │   └── Val/
│   │       ├── Rural/
│   │       └── Urban/
│   ├── loveda_remapped/     # Máscaras transformadas a 5 clases
│   │   ├── Train/
│   │   │   ├── Rural/
│   │   │   │   ├── images_png/
│   │   │   │   └── masks_png/
│   │   │   └── Urban/
│   │   └── Val/
│   ├── visualizations/      # Visualizaciones para revisión
│   └── downloads/           # Archivos ZIP descargados
├── download_loveda.py       # Descarga desde Zenodo
├── remap_loveda.py          # Remapea clases
├── verify_dataset.py        # Verifica integridad
├── visualize_masks.py       # Genera visualizaciones
├── requirements.txt         # Dependencias
└── run_pipeline.bat         # Script de ejecución
```

## Detalles de Cada Script

### 1. download_loveda.py

Descarga el dataset LoveDA desde el registro oficial de Zenodo.

**Fuente:** https://zenodo.org/records/5706578

**Archivos descargados:**
- `Train.zip` (~4.0 GB, MD5: de2b196043ed9b4af1690b3f9a7d558f)
- `Val.zip` (~2.4 GB, MD5: 84cae2577468ff0b5386758bb386d31d)

**Características:**
- ✅ Soporte para reanudación de descargas (HTTP Range)
- ✅ Detección de archivos ya descargados
- ✅ Verificación de integridad MD5
- ✅ NO descarga Test.zip (solo Train y Val)

**Salida:** `dataset/loveda_raw/`

---

### 2. remap_loveda.py

Remapea las máscaras originales de LoveDA (8 clases) a nuestras 5 clases personalizadas.

**Mapeo aplicado:**

| LoveDA | Nombre Original | → | Nuestra Clase | Índice |
|--------|----------------|---|---------------|--------|
| 0 | no-data | → | ignore | 255 |
| 1 | background | → | other | 4 |
| 2 | building | → | building | 1 |
| 3 | road | → | bare_ground | 3 |
| 4 | water | → | water | 2 |
| 5 | barren | → | bare_ground | 3 |
| 6 | forest | → | vegetation | 0 |
| 7 | agriculture | → | vegetation | 0 |
| 255 | sin dato | → | ignore | 255 |

**Nuestras 5 clases:**
- 0: vegetation (forest + agriculture)
- 1: building
- 2: water
- 3: bare_ground (road + barren)
- 4: other (background)
- 255: ignore (no-data)

**Salida:** `dataset/loveda_remapped/`

---

### 3. verify_dataset.py

Verifica la integridad del dataset remapeado:

- ✓ Todas las imágenes tienen su máscara correspondiente
- ✓ Todas las máscaras tienen su imagen correspondiente
- ✓ Los valores únicos son correctos (0-4 y 255)
- ✓ No hay máscaras vacías (todo 255)
- ✓ Distribución de clases balanceada
- ✓ Porcentaje de píxeles ignore

**Salida:** Reporte de verificación en consola

---

### 4. visualize_masks.py

Genera visualizaciones del dataset remapeado para revisión visual.

**Para cada imagen genera:**
1. Imagen original
2. Máscara coloreada (5 clases)
3. Overlay (imagen + máscara con transparencia)

**Colores de visualización:**
- Verde: vegetation
- Rojo: building
- Azul: water
- Marrón: bare_ground
- Gris: other
- Negro: ignore

**Salida:** `dataset/visualizations/` (mínimo 10 visualizaciones)

---

## Dependencias

Todas las dependencias están en `requirements.txt`:

```
numpy>=1.24.0
Pillow>=10.0.0
matplotlib>=3.7.0
requests>=2.31.0
tqdm>=4.65.0
```

El entorno virtual (`venv/`) ya tiene todas las dependencias instaladas.

## Notas Importantes

### Sobre Test.zip

**NO se descarga Test.zip** porque:
1. El dataset de test no tiene máscaras públicas (solo imágenes)
2. Se usa para evaluación en competencias oficiales
3. Para entrenamiento solo necesitamos Train y Val

### Sobre EarthVQA

El benchmark del parser de la Consulta Terrestre usa los QA de EarthVQA
(`tools/bench_parser_earthvqa.py`). Resultado medido (Val, 57 202 preguntas =
51 distintas): **cobertura 41.4 %** (Basic Counting 85.7 %, Basic Judging
85.7 %, Reasoning-based Judging 16.3 %, resto 0 % por estar fuera de la
ontología de 5 clases) y **precisión 100 % de mapeo (15/15) y de rechazo
(36/36)** sobre el inventario completo etiquetado a mano. NO mide exactitud de
respuesta VQA. El QA está gated en Hugging Face
(https://huggingface.co/datasets/Kingdrone-Junjue/EarthVLSet): hay que aceptar
las condiciones con una cuenta y bajar `Val_QA.json` (≈7.5 MB) a
`dataset/earthvqa/` (no se versiona; licencia académica, no comercial).

### Verificación Visual Antes de Entrenar

Es **crítico** revisar las visualizaciones generadas por `visualize_masks.py` antes de proceder con el entrenamiento:

1. Abrir `dataset/visualizations/`
2. Revisar que las máscaras coloreadas correspondan a las imágenes
3. Verificar que las clases estén correctamente asignadas
4. Confirmar que no hay errores en el remapeo

Si las visualizaciones son correctas, el dataset está listo para entrenamiento.

## Solución de Problemas

### Error de descarga
```
[ERROR] Falló la descarga
```
- Verifica tu conexión a internet
- El script soporta reanudación, ejecútalo de nuevo
- Si persiste, verifica que Zenodo esté accesible

### MD5 no coincide
```
[ERROR] MD5 no coincide!
```
- El archivo se corrompió durante la descarga
- El script lo elimina automáticamente
- Ejecuta de nuevo para re-descargar

### No se encontraron pares imagen-máscara
```
[ERROR] No se encontraron pares
```
- Verifica que `dataset/loveda_raw/` tenga la estructura correcta
- Asegúrate de haber ejecutado `download_loveda.py` primero

### Máscaras vacías
```
[WARN] X máscaras completamente vacías
```
- Revisa las visualizaciones de esas máscaras
- Puede ser normal si hay imágenes sin datos anotados

## Próximos Pasos

Después de completar este pipeline:

1. ✅ Revisar visualizaciones en `dataset/visualizations/`
2. ⏭️ Preparar dataloaders para PyTorch
3. ⏭️ Entrenar modelo de segmentación
4. ⏭️ Evaluar en Val set
5. ⏭️ (Opcional) Aceptar el gating de EarthVQA y correr `python tools/bench_parser_earthvqa.py`
6. ⏭️ (Opcional) Descargar Test.zip para evaluación final
