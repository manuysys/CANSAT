# Material de presentación · La Base Cansat

## Análisis IA de la foto externa

Fuente: `analisis_ia/entrada.jpg` (`IMAGEN_ANALISIS_IA.jpeg`). Es un frame
aéreo de otro grupo, **no una captura de la misión**.

Archivos:

- `analisis_ia/reporte_ia.png` — hoja lista para presentación.
- `analisis_ia/deteccion_conf_020.jpg` — YOLOv8n VisDrone, conf 0.20, 1280 px:
  **2 personas / 7 vehículos**.
- `analisis_ia/deteccion_conf_035.jpg` — mismo modelo, conf 0.35:
  **0 personas / 6 vehículos**.
- `analisis_ia/segmentacion_pipeline.jpg` — overlay del pipeline completo.
- `analisis_ia/deteccion.json` — cajas y parámetros del detector.
- `analisis_ia/reporte_ia.json` — parámetros, métricas y advertencias.

### Lectura correcta

El pipeline marca **OOD (fuera de distribución)** y **bruma densa**. En esta
imagen la segmentación de terreno y el diagnóstico de incendio/estrés **no son
confiables**: la foto tiene un color amarillo muy fuerte y no se parece al
dominio de entrenamiento. La salida más defendible es la detección de vehículos
a conf 0.35; las dos “personas” de conf 0.20 desaparecen al subir el umbral y
deben revisarse a mano.

## Telemetría

- `telemetria/telemetria_paquetes.csv` — **sólo los dos paquetes observados**
  (pkt 9 y pkt 91), con los valores aportados.
- `telemetria/telemetria_observada.png` — gráficos con los dos valores
  observados y una línea punteada que sólo los une; no hay muestras intermedias.
- `telemetria/telemetria_escenario_prueba.png` — interpolación de ensayo,
  marcada en pantalla como **“VALORES INTERMEDIOS NO MEDIDOS”**. No debe
  presentarse como registro real.

No se generaron datos intermedios con apariencia de medición real.
