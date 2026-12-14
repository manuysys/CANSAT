# La Base Cansat — Resumen completo del proyecto

> Documento de síntesis · diciembre 2026  
> Proyecto CanSat · E.E.S.T. N.° 4 “I Brigada Aérea”, El Palomar  
> Nombre visible del proyecto: **La Base Cansat**.  
> El identificador histórico **LB135** sigue apareciendo en nombres internos de archivos, protocolos y documentos antiguos.

---

## 1. Resumen ejecutivo

**La Base Cansat** es un CanSat que desciende desde aproximadamente 250 m, captura imágenes durante el vuelo y las procesa con inteligencia artificial para obtener información útil de una misión secundaria: mapa del terreno, porcentaje de cobertura, personas y vehículos, daño material, inundación, fuego/humo, severidad y estimación de personas afectadas.

El sistema está dividido en tres bloques:

1. **Vuelo:** una Heltec WiFi LoRa 32 V3 actúa como computadora de vuelo y radio; sensores BME280, MPU6050 y GPS; una Raspberry Pi Zero W con AI Camera IMX500 captura imágenes y recibe telemetría por UART.
2. **Enlace y estación:** una segunda Heltec recibe LoRa en 915 MHz y una estación web local muestra telemetría en vivo, frames, análisis y resultados.
3. **Post-vuelo:** una PC ejecuta el pipeline pesado de IA, genera máscaras, métricas, corredor, alertas, estimaciones y un informe reproducible.

La fortaleza del proyecto no es sólo “tener modelos”, sino la trazabilidad: firmware, protocolo, datos, modelos, umbrales, métricas, tests y limitaciones están documentados y versionados. Las métricas que se citan abajo provienen de validaciones sobre datasets o de mediciones de hardware; no son estimaciones inventadas.

---

## 2. Objetivo y alcance

### 2.1 Misión primaria

- Descenso controlado desde ~250 m.
- Medición de presión, temperatura, humedad y movimiento.
- Telemetría por LoRa a 1 Hz.
- Detección de despegue, apogeo y aterrizaje.
- Registro de estado, energía y eventos de vuelo.
- Operación desde la página web: `PREPARAR`, `ARMAR`, `ABORTAR`.

### 2.2 Misión secundaria (DPD)

El DPD pide, en esencia:

- construir un mapa del terreno con imágenes mejoradas por IA;
- reconocer porcentajes de vegetación, edificios, agua, suelo y otros elementos;
- detectar personas y vehículos;
- estudiar estrés ambiental;
- detectar daño material ante un desastre;
- estimar posibles pérdidas humanas según la magnitud.

El proyecto implementa cada punto con un módulo y una evidencia:

| Requisito | Implementación |
|---|---|
| Mapa del terreno | Segmentación semántica + corredor + trayectoria GPS |
| Imágenes mejoradas | EDSR x2 en post-vuelo; realce barato a bordo |
| Cobertura | 5 clases: vegetación, edificio, agua, suelo desnudo, otros |
| Personas/vehículos | YOLOv8n/YOLO11n VisDrone; NPU IMX500 en vuelo |
| Estrés ambiental | USI/GVI, bruma por imagen y humidex de sensores |
| Daño material | Modelos de daño y consenso con umbrales calibrados |
| Pérdidas humanas | Exposición + severidad/colapso medido + supuestos declarados |

---

## 3. Arquitectura del sistema

```text
                         CanSat en vuelo
 ┌──────────────────────────────────────────────────────┐
 │ Heltec WiFi LoRa 32 V3 #1                            │
 │  ├─ BME280 (presión, temperatura, humedad)            │
 │  ├─ MPU6050 (aceleración, giro, despegue/aterrizaje)  │
 │  ├─ GPS ATGM336H (UART2/NMEA)                         │
 │  ├─ LoRa 915 MHz                                      │
 │  └─ UART 115200 hacia la Raspberry Pi                 │
 │                                                      │
 │ Raspberry Pi Zero W v1 + AI Camera IMX500            │
 │  ├─ recibe estado UART (hora, altitud, GPS, clima)    │
 │  ├─ captura frames durante el descenso                │
 │  └─ guarda telemetría + imágenes en la microSD        │
 └──────────────────────────────────────────────────────┘
                          │ LoRa 915 MHz, 1 Hz
                          ▼
 ┌──────────────────────────────────────────────────────┐
 │ Heltec #2 (RX) conectada por USB a la notebook       │
 │  └─ web_telemetry.py :8765                            │
 │                                                      │
 │ web_server.py :8000                                   │
 │  └─ app React: En vivo, Análisis, Post-vuelo,         │
 │     Informe, Validación IA                            │
 └──────────────────────────────────────────────────────┘
                          │
                          ▼
 ┌──────────────────────────────────────────────────────┐
 │ PC: post_flight.py / mission_pipeline.py              │
 │  ├─ modelos ONNX (terreno, daño, flood, fuego, etc.)  │
 │  ├─ máscaras y overlays por frame                     │
 │  ├─ summary.json (contrato v3)                         │
 │  └─ Informe / Consulta Terrestre / Grad-CAM            │
 └──────────────────────────────────────────────────────┘
```

La Pi **no** se conecta directamente a los sensores ni al LoRa. La Heltec concentra los sensores y la radio; la Pi recibe la telemetría por UART y aporta cámara y cómputo.

---

## 4. Hardware y electrónica

### 4.1 Componentes principales

| Componente | Función |
|---|---|
| Heltec WiFi LoRa 32 V3 #1 | Computadora de vuelo, LoRa TX, lectura de sensores |
| Heltec WiFi LoRa 32 V3 #2 | Recepción LoRa en la estación |
| BME280 | Presión, temperatura y humedad |
| MPU6050 | Aceleración/giro; despegue, apogeo de respaldo y aterrizaje |
| GPS ATGM336H | Posición y hora por NMEA |
| Raspberry Pi Zero W v1 | Captura, almacenamiento y telemetría por UART |
| AI Camera IMX500 | Cámara CSI con NPU Sony para detección |
| 18650 + XY-J02 + step-up 5 V | Energía, carga y riel de 5 V |
| PCB de vuelo | Distribución, UART, JST, protecciones y montaje |

Sustituciones respecto del DPD, documentadas:

- **Pi Zero W v1** en lugar de Pi Zero 2 W por disponibilidad, consumo y masa. La Zero v1 (ARMv6) no corre PyTorch/ONNX Runtime; usa `cv2.dnn` para el modelo liviano.
- **AI Camera IMX500** en lugar de Camera Module 3 porque su NPU permite detección de personas sin cargar la CPU.

### 4.2 Energía

- La Heltec queda siempre alimentada.
- `Ve/Vext` es una salida conmutada de **3,3 V / ~350 mA** para OLED y sensores; **no debe alimentar la Pi**.
- La Pi y la Heltec usan un riel de **5 V** desde el step-up; el step-up debe sostener al menos **1 A**.
- La Pi necesita **precalentamiento**: `PREPARAR` la enciende sola y espera **120 s**; el vuelo hasta apogeo dura pocos segundos y no alcanzaría para bootear desde cero en el apogeo.
- Según las mediciones de banco: Pi idle 0,13 A; Pi + cámara + NPU 0,27-0,28 A (pico 0,31 A); Heltec transmitiendo 0,21 A; conjunto ~0,43 A a 5 V (~2,15 W). Con una 18650 de 3,4 Ah se estiman ~5 h de perfil de vuelo, a validar con la batería real.

### 4.3 UART y sensores

- UART **115200 8N1**, 3,3 V, TX/RX cruzados y GND común.
- El firmware y la estación usan el protocolo LB135 v2 con checksum NMEA.
- En la PCB se recomienda UART1 de la Heltec (`GPIO47/48`) para no compartir el UART0 del CP2102; el USB queda libre para depuración.
- El GPS va por UART2; BME280 y MPU6050 comparten I2C (`GPIO41/42`).
- El estado viaja también por líneas `# MODO`, `# EVENTO`, `# VBAT` y `# POWER`, fuera del contrato principal de radio.

### 4.4 Mediciones de hardware

- UART Heltec V3 + BME280 + MPU6050: **21/21** paquetes en PC.
- UART por GPIO15 en la Pi: **40/40**.
- Soak UART de 10 min: **597/597**, 0 pérdidas.
- LoRa por aire a 1 Hz: **120/120** y soak de 10 min **600/600**, 0 % de pérdida.
- GPS real: **59/60** paquetes, TTFF 2,28 s en caliente, dispersión 3,8 m.
- Soak de vuelo: 100 frames en 9,7 min, **579/579** UART, 100 % con GPS real.
- Pi: 40-42 °C, sin throttling en las pruebas de banco.

---

## 5. Firmware y operación de vuelo

### 5.1 Comandos

- `MODO TEST`: enciende sensores y Pi para banco; **sin auto-apagado**.
- `PREPARAR`: enciende **sólo Pi/cámara**, precalienta 120 s y declara `LISTO`; sensores apagados.
- `ARMAR`: enciende `Ve`, GPS, BME280 y MPU6050; inicializa y arma el detector.
- `ABORTAR`: corta `Ve`, Pi y sensores, marca `power=0`.
- `STATUS`, `GPS RESET`.

**No hay apagado automático.** La energía queda encendida hasta `ABORTAR` o corte físico. Esto evita que la Pi se apague durante una misión o una prueba, pero exige disciplina operativa.

### 5.2 Fases

| Fase | Disparador | Acción |
|---|---|---|
| `PRE` | Arranque | Pi/cámara se encienden aparte con `PREPARAR` |
| `PRE` + armado | `ARMAR` | Sensores listos y detector armado |
| `ASCENSO` | Despegue por MPU | Evento `DESPEGUE`; reinicia BME/GPS |
| `DESCENSO` | Apogeo por BME/MPU | Evento `APOGEO`; comienza captura |
| `ATERRIZADO` | Quietud ~1 g durante 15 s | Evento `ATERRIZAJE`; corta captura |

- Detección de despegue: `|a−1g| > 20 m/s²` o giro > 5 rad/s durante 200 ms.
- Apogeo: BME con subida ≥10 m y caída ≥2 m; MPU de respaldo.
- Fallback temporal: si no se detecta apogeo, se fuerza a los **8 s**, usando 7,72 s como referencia.
- La vectorización no tiene `.ork`; se usa 7,72 s y ~100 m/s² como referencias de trabajo.

### 5.3 Cámara

- Servicio `cansat-descenso-rapido.service`.
- Espera el evento **apogeo**, captura durante el descenso y corta con **aterrizaje**.
- Configuración de referencia: 2028×1520, intervalo 2 s, `WARMUP=1`, `SHUTTER=8000`, `GAIN=16`, hasta 150 frames y 300 s.
- La Pi se enciende con `PREPARAR`; no se intenta bootear en el apogeo.
- En la última prueba de cámara hubo 11 intentos: 6 capturas válidas, 1 timeout, 1 archivo corrupto y 4 archivos de 0 bytes. El problema observado fue sincronización/corte de energía, no un límite de 6 fotos. Hay correcciones de `sync` y cierre en el repo, pero su despliegue/validación en la Pi quedó pendiente.

---

## 6. Pipeline de IA

### 6.1 Flujo

`mission_pipeline.py` procesa una imagen o carpeta, asocia telemetría y produce:

- `telemetry.csv` con 34 columnas;
- `telemetry.jsonl` con incertidumbre, tiempos, OOD, detecciones y metadatos;
- overlay de evidencia (`vis/<src>_evid.jpg`);
- máscaras de clase por frame;
- `summary.json` con contrato v3;
- alertas, veredicto, estrés y estimaciones.

Perfiles:

- **completo:** terreno, detección, daño, flood, fuego/humo, severidad, tipo y postproceso.
- **rápido:** terreno, detección y estrés; sin modelos de daño, pensado para la Pi.

### 6.2 Modelos de vuelo

| Modelo | Uso | Métrica medida | Estado |
|---|---|---|---|
| `cansat_seg_terrain_v2.onnx` | Terreno 5 clases, 320 px | mIoU **0,5219** (Val 1669) | Vuela |
| `cansat_seg_terrain_v2_224.onnx` | Terreno 224 px | mIoU **0,4996**, ~2× menos cómputo | Candidato Pi |
| `cansat_seg_terrain_tiny_224.onnx` | Terreno liviano | mIoU **0,4397**; ~3 s/frame en Pi Zero W | Vuelo CPU |
| `cansat_damage3_mobilenetv2.onnx` | Daño xBD | IoU 0,107-0,215 | Vuela como votante |
| `cansat_damage_v3_bal_ep6.onnx` | Daño two-stage UAV | **0,780 RescueNet** / 0,414 xBD; umbral 10,2 % | Vuela |
| `cansat_flood_specialist_224.onnx` | Inundación | IoU flood **0,489** | Opcional |
| `cansat_fire_smoke.onnx` | Fuego/humo | Fuego **0,791-0,806**; humo 0,718-0,774 | Opcional |
| `cansat_severity.onnx` | Severidad/colapso | IoU colapso **0,633** | Opcional |
| `cansat_disaster_type.onnx` | Tipo de desastre 7 clases | Acc. val 0,989; **LOEO 0,3681** | Opcional, política `fire_only_v1` |
| `models/yolov8n_visdrone.pt` | Personas/vehículos | 254 personas vs 42 de COCO en prueba | Vuela en PC |

### 6.3 Detección y NPU

- En la PC: YOLOv8n/YOLO11n VisDrone; `mAP50-95` del v2: **0,164**.
- En la Pi: **YOLO11n en el NPU del IMX500**, ~**6,8 fps**, mAP 0,374 frente a 0,218 del SSD stock; 3/3 personas en la cadena real.
- Segmentación DeepLabV3+ en NPU: ~1,1 fps; se usa para validación/post-vuelo, no para reemplazar la detección.
- Se convirtió el tiny de terreno a `.rpk`; el NPU hace una red por vez y la detección de personas tiene prioridad.

### 6.4 Datasets

- **LoveDA** (CC BY 4.0): terreno.
- **xBD/xView2** (CC BY-NC-SA 4.0): daño satelital.
- **RescueNet**: dominio UAV y severidad.
- **FloodNet**: inundación.
- **FLAME/fire-smoke-seg** (CC BY 4.0): fuego/humo.
- **VisDrone**: personas/vehículos.
- **WorldPop**: densidad poblacional.
- **EarthVQA**: benchmark del parser de consultas, sólo para evaluación.

### 6.5 Lección de dominio

El mismo modelo de daño rinde muy distinto en satélite y UAV. El modelo de vuelo se eligió con validación en **RescueNet**, no por la métrica satelital. Los datos satelitales se usan como referencia cruzada, no como prueba de rendimiento de vuelo.

---

## 7. Estación terrena

### 7.1 Backend

`web_server.py` es un servidor **stdlib**, sin dependencias, que sirve API y frontend. Endpoints principales:

- `/api/mission`: frames + summary + archivos;
- `/api/frame/<src>`;
- `/api/samples`: incertidumbre y tiempos del JSONL;
- `/api/live`, `/api/live/status`, `/api/live/history`: consola RX;
- `/api/events`: SSE;
- `/api/consulta`: consultas simbólicas sobre máscaras;
- `/api/gradcam`: explicabilidad;
- `/api/satellite`: contexto satelital opcional y cacheado;
- `/img/<ruta>`.

### 7.2 Frontend

Aplicación React/Vite con:

- **En vivo:** escena 3D del descenso, tira LoRa con RSSI/SNR, paquete, GPS, salud de la Pi.
- **Análisis/Muestreo:** panel de sampling, prioridad de frames, cobertura, incertidumbre, simulación de telemetría claramente rotulada.
- **Post-vuelo:** daño, máscaras, corredor, frames.
- **Informe:** métricas, confianza limitada, Grad-CAM, resumen.
- **Validación IA:** comparación/curaduría de modelos.

Incluye modo sol de campo, tour, atajos, filtros, exportación, modo presentación y un fallback legacy.

### 7.3 Consulta Terrestre

Motor simbólico, sin LLM, que responde sobre las máscaras y la telemetría:

- área, conteo con buffer métrico, longitud, distancia, existencia;
- personas dentro de una zona o a menos de r metros de un objeto;
- si no entiende, responde “consulta no soportada” con sugerencias;
- georreferenciado aproximado declarado (sin heading).

Benchmark EarthVQA: cobertura 41,4 %, precisión de mapeo 100 % (15/15) y rechazo 100 % (36/36) sobre las 51 preguntas inventariadas.

---

## 8. Verificación

- Suite local de aproximadamente **400 tests**; última corrida registrada: **439 passed / 4 skipped**.
- CI en GitHub Actions con 3 jobs (vuelo, dependencias, build de la estación).
- Smoke E2E de la estación: **64 aserciones verdes**, sin errores de consola.
- Benchmarks de modelos con JSON versionado; no se usan números “de memoria”.
- Auditoría de ONNX para IMX500: opset, autocontenido y tamaños.
- `pre-commit`, ruff y `generate_report.py --check`.

---

## 9. Evidencia real y límites de esta etapa

### 9.1 Lanzamiento

El lanzamiento real se realizó. La telemetría completa no quedó persistida en disco: la consola/estación no estaba corriendo en ese momento y no se recuperó una serie temporal completa. Por eso el proyecto **no debe presentar una curva completa como si hubiera sido registrada**.

Los datos reales aportados para la presentación son dos paquetes:

| | Inicio (pkt 9) | Fin (pkt 91) |
|---|---:|---:|
| Altitud | 693,2 m | 738,0 m |
| Presión | 932,7 hPa | 927,7 hPa |
| Temperatura | 30,7 °C | 32,9 °C |
| Humedad | 42 % | 35 % |
| RSSI | −33 dBm | −97 dBm |
| SNR | 11 dB | 6 dB |

La diferencia es: altitud **+44,8 m**, presión **−5,0 hPa**, temperatura **+2,2 °C**, humedad **−7 pp**, RSSI **−64 dBm** y SNR **−5 dB**. No se inventaron muestras intermedias; los gráficos de “escenario de prueba” están rotulados como no medidos.

### 9.2 Última cámara

En la última prueba de descenso se intentaron 11 capturas: 6 válidas, 1 timeout, 1 corrupta y 4 de 0 bytes. El problema fue de sincronización/cierre y corte de energía, no un límite de 6 fotos. Las correcciones de `sync` y cierre están en el repo, pero falta confirmar su instalación y ejecución en la Pi.

### 9.3 Análisis IA de una foto externa

Se procesó `IMAGEN_ANALISIS_IA.jpeg`, una foto aérea de otro grupo:

- YOLOv8n VisDrone, conf 0,20: **2 personas / 7 vehículos**.
- Conf 0,35: **0 personas / 6 vehículos**.
- El pipeline marcó **OOD** y bruma densa; la segmentación y el diagnóstico de incendio/estrés **no son confiables** en esa imagen.
- La foto no es evidencia de la misión; se conserva como prueba del pipeline y material de presentación.

---

## 10. Limitaciones y riesgos

1. **No hay un dataset propio de vuelo** que permita calibrar el dominio real del descenso. Las métricas son de LoveDA, RescueNet, FloodNet, FLAME, VisDrone y xBD.
2. **Cambio de dominio:** terreno/daño entrenados en otras resoluciones, ángulos y cámaras; el modelo puede fallar en imágenes oblicuas, amarillas o con bruma.
3. **Cámara:** el último servicio mostró timeouts/corrupción; falta una prueba sostenida en la Pi con la versión corregida.
4. **Pi Zero W v1:** ARMv6 sin PyTorch/ONNX Runtime; el modelo de vuelo debe ser liviano y usar `cv2.dnn` o NPU. La segmentación pesada no es viable a bordo.
5. **Energía:** no hay auto-apagado; un olvido de `ABORTAR` puede agotar la batería. El step-up debe sostener la Pi con la cámara y picos de arranque.
6. **GPS:** sin fix real el contrato usa un perfil simulado declarado; no debe interpretarse como posición medida.
7. **Telemetría real incompleta:** sólo hay dos paquetes para la presentación; no una serie completa.
8. **Modelos de daño/tipo:** el tipo de desastre tiene LOEO 0,368 y la política `fire_only_v1` sólo confirma incendio; no se debe presentar como clasificador universal.
9. **Estación:** offline-first; la capa satelital es opcional y requiere red la primera vez.
10. **Video y material visual:** no son evidencia de vuelo. La simulación de la página de muestreo está rotulada como simulación.

---

## 11. Entregables actuales

- `cansat_seg_poc/`: firmware, pipeline, modelos, datasets, tests, documentación.
- `EstacionTerrena_MuestreoDeDatos/`: servidor y app web (build en `web-app/dist/`).
- `cansat_seg_poc/outputs/`: modelos y artefactos de inferencia.
- `cansat_seg_poc/docs/`: decisiones, protocolos, evidencia y reportes.
- `INFORME-IA-Y-ESTACION.md`: informe narrativo completo.
- `RESUMEN-PROYECTO.md`: inventario técnico histórico.
- `video_cansat/`: escena 3D editable, scripts y video de despiece de 40 s (`la_base_cansat_despiece_1080p.mp4`).
- `presentacion_cansat/`: análisis IA de foto externa y gráficos de telemetría.

---

## 12. Próximos pasos recomendados

1. **Persistir una misión real completa:** telemetría CSV/JSONL, frames, estado UART y resumen, antes de sacar conclusiones de vuelo.
2. **Desplegar y validar la corrección de cámara** en la Pi: `sync` por frame, cierre con `fsync`, timeout de captura y prueba de 10 frames.
3. **Medir la IA en dominio de vuelo** con frames reales a la GSD del descenso, no sólo con datasets.
4. **Calibrar umbrales** de daño/incendio y OOD con el predio real.
5. **Cerrar la validación de energía**: step-up, 18650, picos de la Pi y autonomía real.
6. **Usar el video y las piezas de presentación** como material de difusión, manteniendo separadas las evidencias reales de las reconstrucciones.

---

## 13. Pitch corto

> La Base Cansat es un CanSat con telemetría LoRa, cámara AI y una estación terrena que convierte el descenso en información: terreno, personas, vehículos, daño, inundación, fuego, severidad y estimación de impacto. Tenemos el hardware validado en banco, los modelos medidos, el pipeline trazable y una estación offline-first. Lo que falta es capitalizar un vuelo real completo para calibrar el dominio y cerrar la validación de cámara y energía.
