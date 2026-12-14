# Demo de misión secundaria — guía para la presentación

**Objetivo:** mostrar el proceso completo:

1. La Pi saca una o varias fotos de un terreno.
2. La IA liviana corre **en la Pi/NPU** y guarda la evidencia + telemetría en la SD.
3. La misión pasa a la PC.
4. La estación muestra el **Muestreo** (qué frames eligió y con qué señal).
5. Las IAs pesadas corren **en la PC** (post-vuelo) y llenan el **Post-vuelo/Informe**: daño, inundación, fuego, severidad, máscaras, corredor y estimación de pérdidas.

La demo se puede hacer por **WiFi** (recomendado) o por **microSD**. La SD tiene una trampa: Windows no lee la partición raíz `ext4` de la Pi; por eso el script de captura exporta una copia a la partición **bootfs (FAT32)**, que sí se ve en Windows.

---

## 1. Antes de la presentación

- Pi encendida, con batería/step-up y la cámara conectada.
- Cámara apuntando a una **superficie con textura** (patio, tierra, plantas, calle). No a una pared lisa ni al techo.
- Enfoque ajustado. Si hace falta, usar `pi/camara_en_vivo.py` y mirar la nitidez.
- Estación levantada en la PC:

```powershell
cd C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\EstacionTerrena_MuestreoDeDatos
python web_server.py --port 8000
```

- Abrir `http://localhost:8000` y verificar que carga la demo sintética de 12 frames (fallback actual).
- Tener a mano los backups de la estación:

```text
outputs/mission.bak_<fecha>
entrega.bak_<fecha>
outputs/corridor_map.bak_<fecha>.jpg
```

- No hace falta GPS para esta demo. Si no hay fix, la telemetría usa lat/lon simuladas declaradas.

---

## 2. Flujo A — WiFi (recomendado)

### En la Pi

```bash
cd /home/pi/cansat_seg_poc
FRAMES=3 bash pi/demo_capture.sh
```

Eso hace:

- corre el pipeline de vuelo (cámara + NPU + UART),
- guarda en `/home/pi/vuelos/<TS>/mission`,
- exporta una copia a `/boot/firmware/vuelos_demo/<TS>/mission`,
- imprime la ruta y el comando `scp` para la PC.

La captura de 3 frames tarda ~1 minuto: el arranque de cámara/NPU es ~60 s.

### En la PC

Copiar la misión (reemplazar `<TS>` y la IP; la IP actual puede cambiar):

```powershell
scp -r pi@192.168.68.60:/home/pi/vuelos/<TS>/mission C:\CANSAT_DEMO\mission
```

Si `192.168.68.60` no responde, probar `cansat.local` o mirar la IP en la Pi con `hostname -I`.

Importar a la estación y correr las IAs pesadas:

```powershell
cd C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\EstacionTerrena_MuestreoDeDatos
python tools/demo_mision.py --src C:\CANSAT_DEMO\mission
```

El script:

1. Hace backup de la data actual de la estación.
2. Copia la misión a `outputs/mission`.
3. Corre `post_flight.py` con las IAs pesadas (sin EDSR; tarda ~10 s para 5 frames).
4. Deja `entrega/summary.json`, `entrega/masks/`, `entrega/corridor_map.jpg` y copia el corredor a `outputs/`.
5. Imprime la URL para mostrar.

La estación se actualiza sola cada 3 s; no hace falta reiniciar el servidor.

### Auto-ingesta por USB (microSD)

Para que la estación se arme sola al conectar la SD:

```powershell
cd C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\EstacionTerrena_MuestreoDeDatos
python tools/auto_ingest.py
```

Vigila las unidades extraíbles y busca `vuelos_demo\<TS>\mission`. Cuando
aparece una misión nueva, ejecuta `tools/demo_mision.py` (copia + IAs pesadas) y
la página se refresca sola. Dejarlo corriendo en una terminal aparte.

### Pestaña En vivo (3D + tira LoRa)

La pestaña **En vivo** concentra el modelo 3D del CanSat y la tira con el
último paquete del RX LoRa: altitud, presión, temperatura, humedad, RSSI/SNR,
batería, paquete, coordenadas y evento. El 3D sigue los frames procesados que
llegan por el pull de la Pi; la tira sigue el enlace crudo, a 1 Hz.

En la PC, con la RX Heltec conectada por USB:

```powershell
# terminal 1: consola de enlace (auto detecta el CP210x de la RX)
cd C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\cansat_seg_poc
python pi\web_telemetry.py --com auto --port 8765

# terminal 2: estación; /api/live proxea la consola, sin CORS
cd C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\EstacionTerrena_MuestreoDeDatos
python web_server.py --port 8000
```

Abrir **una sola URL**: `http://localhost:8000`. Si la RX no está conectada,
la tira dice `SIN PUERTO` y el resto de la estación sigue funcionando. La
página `http://localhost:8765` queda como consola técnica de respaldo.

### Vuelo de 100 s por cantidad de frames

Para un vuelo de 100 s, usar **16 frames** (medido: ~6.1 s/frame). El evento
`despegue` deja el arranque de cámara/NPU fuera de la ventana:

```bash
cd /home/pi/cansat_seg_poc
WAIT_EVENT=despegue FRAMES=16 bash pi/run_flight.sh
```

No hace falta un límite por tiempo: el vuelo termina al completar los 16
frames. Si se quiere más margen, usar `FRAMES=18`; el último frame puede quedar
después de los 100 s, pero no se pierde nada.

---

### Captura automática por despliegue

Para que la cámara ya esté caliente cuando el CanSat se mueve, usar:

```bash
cd /home/pi/cansat_seg_poc
bash pi/captura_despliegue.sh
```

El script precalienta cámara/NPU, espera el evento `despegue` del MPU6050 y
captura cada `INTERVAL` segundos (2 s por defecto) hasta el evento
`aterrizaje`, con `FRAMES` como tope de seguridad. Para banco o fotos de
tierra no usar este script: usar `FRAMES=3 bash pi/demo_capture.sh`.

> La AI Camera es exclusiva. Si `pi/camara_en_vivo.py` está abierto, la
> captura falla con `Device or resource busy`; cerrarlo antes.

## 3. Flujo B — microSD (física)

La partición raíz de la Pi es `ext4`; **Windows no la monta**. El script `demo_capture.sh` ya copia la misión a la partición **bootfs (FAT32)**.

1. En la Pi, correr la captura:

```bash
cd /home/pi/cansat_seg_poc
FRAMES=3 bash pi/demo_capture.sh
```

2. Apagar la Pi de forma segura:

```bash
sudo shutdown -h now
```

Esperar a que el LED deje de parpadear y recién ahí sacar la microSD. **No sacarla con la Pi encendida.**

3. Poner la SD en la PC. Aparece una unidad con etiqueta `bootfs` (puede ser `E:`, `F:`, etc.).

4. La misión está en:

```text
<unidad>:\vuelos_demo\<TS>\mission
```

5. Importar:

```powershell
cd C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\EstacionTerrena_MuestreoDeDatos
python tools/demo_mision.py --src "E:\vuelos_demo\<TS>\mission"
```

> Si no aparece `vuelos_demo`, revisar que el script haya podido escribir en `/boot/firmware` (permisos/espacio). La copia WiFi sigue disponible como respaldo.
>
> `tools/ingest_sd.py` también puede verificar la copia y calcular SHA-256, pero no es necesario para la demo.

---

## 4. Qué mostrar en la estación

Con la estación abierta en `http://localhost:8000`:

1. **Pestaña En vivo**
   - Modelo 3D del CanSat con el último frame procesado.
   - Arriba: `LIVE`, RSSI/SNR, altitud, presión, temperatura, humedad, batería y evento.
   - Aclarar que la tira es el último paquete crudo del RX; la IA de daño está en Análisis.
   - Si el GPS no tiene fix, decir que las coordenadas pueden ser el perfil simulado declarado.

2. **Muestreo adaptativo y trayectoria**
   - Prioridad de los frames (HIGH/MEDIUM/LOW).
   - Cobertura por clase.
   - Incertidumbre y tiempo por frame.
   - Esto demuestra que el sampler eligió los frames y que la telemetría quedó registrada.

3. **Post-vuelo / Informe**
   - `summary.json`: veredictos, daño, alertas, pérdidas estimadas.
   - `entrega/masks/`: máscaras de terreno, daño, inundación, vías.
   - `entrega/corridor_map.jpg`: corredor de descenso.
   - MoE: qué experto de daño eligió por frame.

4. **Timeline / frames**
   - Cada frame con su telemetría (altura, presión, temperatura, humedad).
   - Si hay GPS real, lat/lon reales; si no, simuladas declaradas.

---

## 5. Qué IA corre en cada lado

### En la Pi (vuelo, liviano)

- Segmentación de terreno **tiny@224** (modelo chico, corre en la Pi).
- Detección de personas/vehículos **YOLO11n en el NPU del IMX500**.
- Evidencia visual (`vis/`, `full_res/`), telemetría y salud de la Pi.
- No corre daño, inundación, fuego ni severidad: eso se hace después en la PC.

### En la PC (post-vuelo, pesado)

`post_flight.py` corre:

- Segmentación de terreno de mayor calidad (`cansat_seg_terrain_v2` o B5 si se pide).
- Daño con consenso/MoE (experto xBD y experto UAV).
- Especialista de inundación.
- Fuego/humo.
- Severidad/colapso.
- Vías para la consulta terrestre.
- Máscaras por frame, `summary.json`, corredor y estimación de pérdidas.

Tiempo medido: **~6.6 s para 5 frames** sin EDSR/B5. Con `--b5` puede tardar varios minutos; para la presentación no hace falta.

---

## 6. Guion sugerido (5–6 minutos)

1. **Mostrar el dispositivo**: Pi, cámara, batería/step-up, Heltec y sensores.
2. **Capturar**: apuntar la cámara a terreno por la ventana; correr `FRAMES=3 bash pi/demo_capture.sh`; explicar que la IA liviana corre en la Pi/NPU y guarda en la SD.
3. **Pasar a la PC**: por WiFi (`scp`) o SD/bootfs. Mostrar la carpeta `mission`.
4. **Importar**: correr `python tools/demo_mision.py --src ...`; explicar que ahora corren las IAs pesadas en la PC.
5. **Estación**: abrir `http://localhost:8000`; mostrar **En vivo** (3D + tira LoRa, 1 min), después **Análisis** (Muestreo y frames) y al final **Post-vuelo/Informe** (daño, máscaras, corredor, pérdidas).
6. **Cierre**: aclarar la separación edge/ground, el contrato de telemetría y que la demo sintética queda como respaldo si falla la cámara.

---

## 7. Fallbacks

- **La cámara sale azul o sin textura:** usar la demo sintética que ya está cargada en la estación (12 frames, inundación/sismo/incendio). No presentar esa captura como terreno real.
- **La Pi no responde por WiFi:** usar SD/bootfs o la demo sintética.
- **El post-vuelo falla:** correr el import con `--no-post` para mostrar solo el Muestreo; o restaurar un `entrega.bak_*`.
- **La estación queda vacía:** restaurar `outputs/mission.bak_*` y `entrega.bak_*`; o regenerar la demo:

```powershell
cd EstacionTerrena_MuestreoDeDatos
python tools/make_demo_mission.py
```

---

## 8. Advertencias

- **No sacar la microSD con la Pi encendida.** Apagar con `sudo shutdown -h now`.
- Windows no lee `ext4`: la copia para SD va a `bootfs` (FAT32). La raíz de la Pi no se puede abrir desde el Explorador.
- Una sola fuente de alimentación para la TX/Heltec: USB o batería/step-up, no ambas.
- La cámara tiene que estar enfocada y apuntando a terreno; una pared lisa arruina la segmentación.
- El GPS puede quedar sin fix; la telemetría usa lat/lon simuladas declaradas. No es bloqueante para esta demo.
- La estación actual muestra la **demo sintética**; el import de una captura real la reemplaza y hace backup automático.

---

## 9. Archivos de la demo

```text
cansat_seg_poc/pi/demo_capture.sh
EstacionTerrena_MuestreoDeDatos/tools/demo_mision.py
cansat_seg_poc/post_flight.py
cansat_seg_poc/pi/run_flight.sh
```

Comandos mínimos:

```bash
# Pi
cd /home/pi/cansat_seg_poc
FRAMES=3 bash pi/demo_capture.sh
```

```powershell
# PC
cd C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\EstacionTerrena_MuestreoDeDatos
python tools/demo_mision.py --src C:\CANSAT_DEMO\mission
```
