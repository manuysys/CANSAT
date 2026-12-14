# Captura rápida del descenso (sin IA a bordo)

**Objetivo:** sacar la mayor cantidad de fotos posible durante el descenso con
la Raspberry Pi Zero W v1 + IMX500, sin WiFi y sin modelos de IA. La PC corre
después `post_flight.py` / `tools/demo_mision.py` sobre los JPEG.

Cadena:

```text
Heltec (UART /dev/serial0) → uart_listener.py → uart_state.json
                                      │
                                      ▼
                    captura_rapida.py (evento apogeo/aterrizaje)
                                      │
                                      ▼
             rpicam-still cada INTERVAL s → mission/full_res/*.jpg
                                      │
                                      ▼
             mission/telemetry.csv + mission/vis/*_evid.jpg
                                      │
                                      ▼
                    PC: post_flight.py / demo_mision.py
```

## 1. Archivos

| Archivo | Rol |
|---|---|
| `pi/captura_rapida.py` | captura, espera de eventos, telemetría y cierre limpio |
| `pi/cansat-descenso-rapido.service` | unidad systemd opcional |
| `pi/uart_listener.py` | listener existente del contrato LB135 (no se modifica) |
| `pi/instalar_autonomia.sh rapido` | instala y habilita **solo** este servicio |

La cámara es exclusiva. **No** ejecutar junto con `cansat-vuelo`,
`cansat-fotos`, `cansat-despliegue`, `camara_en_vivo.py` ni
`mission_pipeline.py`.

## 2. Salida

```text
/home/pi/vuelos/<TS>/
├── mission/
│   ├── full_res/cam_000.jpg ...        # fotos crudas
│   ├── vis/cam_000_evid.jpg ...        # hardlink/copia para corridor_map.py
│   ├── telemetry.csv                   # una fila por frame
│   └── telemetry.jsonl                 # fila + estado UART completo
├── uart_state.json                     # si el script lanza el listener
├── uart_log.jsonl
├── uart_events.jsonl
├── uart_listener.log
├── descenso_rapido.log
└── descenso_rapido.json                # resumen y métricas de captura
```

`vis/` no lleva overlay de IA: es una copia (hardlink cuando el filesystem lo
permite) para que `corridor_map.py` encuentre `<src>_evid.jpg`. Así
`post_flight.py --no-pipeline` funciona sin volver a correr el pipeline.

## 3. Instalación en la Pi (no ejecutada por este repo)

```bash
cd /home/pi/cansat_seg_poc
chmod +x pi/captura_rapida.py
sudo cp pi/cansat-descenso-rapido.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl disable --now cansat-vuelo cansat-fotos cansat-despliegue
sudo systemctl enable --now cansat-descenso-rapido
```

O, usando el instalador existente:

```bash
sudo bash pi/instalar_autonomia.sh rapido
```

El instalador detiene y deshabilita los otros servicios de cámara antes de
habilitar este. Además, el script falla con un mensaje claro si detecta la
cámara ocupada; no mata procesos de otros servicios.

## 4. Pruebas

### Sin tocar la cámara

```bash
cd /home/pi/cansat_seg_poc
venv/bin/python pi/captura_rapida.py --help
venv/bin/python pi/captura_rapida.py --dry-run
venv/bin/python pi/captura_rapida.py --dry-run --check-camera
```

`--dry-run` no crea carpetas, no abre la cámara y no lanza el listener.
`--check-camera` sí consulta `rpicam-still --list-cameras` y los procesos que
podrían estar usando la cámara.

### Un frame real (banco)

```bash
cd /home/pi/cansat_seg_poc
venv/bin/python pi/captura_rapida.py \
    --no-wait --max-frames 1 --no-listener \
    --out-base /tmp/cansat_prueba
```

Al terminar no queda ningún `rpicam-still` vivo: el subproceso se espera y, si
hay timeout o señal, se termina su grupo de procesos.

### Cámara ocupada o ausente

El script falla antes de esperar el apogeo con un mensaje explícito:

- lista los procesos que usan la cámara (`mission_pipeline.py`,
  `camara_en_vivo.py`, `rpicam-still`, etc.);
- si `rpicam-still --list-cameras` no muestra `imx500`, indica revisar el flex
  CSI/conector;
- si no existe `rpicam-still`/`libcamera-still`, recuerda
  `sudo apt install imx500-all`.

## 5. Servicio y configuración

La Pi se alimenta del **step-up de 5 V**, no de `Ve`: `Ve` es una salida de
3,3 V / ~350 mA para la OLED y sensores. El servicio de cámara arranca cuando
bootea la Pi; el precalentamiento de 120 s cubre el boot medido de la Pi y el
`WARMUP` de la cámara. No hay que encender la cámara en el apogeo: el vuelo
hasta apogeo es de pocos segundos y no alcanzaría para bootear.

Medición del 2026-11-20 en la Pi Zero W: primera captura `rpicam-still` a
2028×1520 = **4,99 s**, segunda = **2,79 s**. El `WARMUP=1` paga el primer
arranque antes de que llegue el apogeo; por eso el precalentamiento es de
120 s y no de 60 s.

La unidad ya trae:

```ini
Environment=WAIT_EVENT=apogeo
Environment=WAIT_EVENT_TIMEOUT=1800
Environment=STOP_EVENT=aterrizaje
Environment=STOP_EVENT_EXTRA=0
Environment=INTERVAL=2
Environment=FRAMES=150
Environment=MAX_SECONDS=300
Environment=MAX_AFTER_APOGEE=180
Environment=STOP_STATE_AGE=30
Environment=SHARP_MIN=20
Environment=GYRO_MAX_DPS=250
Environment=WARMUP=1
Environment=OUT_BASE=/home/pi/vuelos
Environment=WIDTH=2028
Environment=HEIGHT=1520
Environment=QUALITY=90
Environment=TIMEOUT_MS=1
Environment=SHUTTER=8000
Environment=GAIN=16
Environment=MIN_FREE_MB=200
```

Cualquier variable se puede pisar con `systemctl edit cansat-descenso-rapido`
o pasando flags al script. Los flags de CLI tienen prioridad sobre el entorno.

Cortes de seguridad:

- `FRAMES` / `MAX_FRAMES`: cantidad de fotos;
- `MAX_SECONDS`: tiempo desde apogeo;
- `MAX_AFTER_APOGEE`: tope duro independiente del evento `ATERRIZAJE`; si el
  enlace se pierde, la cámara corta igual (180 s por defecto);
- `STOP_STATE_AGE`: corta si `uart_state.json` no se actualiza en 30 s;
- `MIN_FREE_MB`: no llenar la microSD;
- `CAPTURE_TIMEOUT`: mata `rpicam-still` si se cuelga;
- `MAX_FAILURES` (default 3): errores consecutivos y aborta;
- `SIGINT`/`SIGTERM`: termina el frame en curso, cierra el listener y escribe
  `descenso_rapido.json`.

## 6. Telemetría

`mission/telemetry.csv` reutiliza el encabezado de `mission_pipeline.py`
(`t_s`, `alt_m`, `p_hpa`, `temp_c`, `src`, `lat`, `lon`, `hum_pct`, ...).
`post_flight.py` ordena por `(t_s, src)` y `corridor_map.py` usa `alt_m`/`src`.

Se agregan al final:

| Columna | Significado |
|---|---|
| `p_hPa` | alias del contrato LB135; mismo valor que `p_hpa` |
| `evento`, `fase` | último evento/fase visto en `uart_state.json` |
| `uart_t_s` | `t_s` del paquete LB135 |
| `state_age_s`, `state_stale` | antigüedad del estado UART (10 s por defecto) |
| `capture_utc`, `capture_ms` | hora UTC y duración del comando de captura |
| `usable` | 1 = nítida y con giro bajo; 0 = marcada como dudosa |
| `quality_reason` | `baja_nitidez`, `giro_alto`, `sin_metrica`, etc. |
| `gyro_mag_dps` | módulo del giroscopio en el momento de la foto |

`sharp` se calcula a bordo con la varianza del Laplaciano sobre una miniatura;
las fotos **nunca se borran** en vuelo. `usable=0` sirve para que el post-vuelo
decida no gastar IA en ellas; `sharp` también se usa para elegir los frames de
EDSR. Los campos que este modo no calcula (`veg`, `danado_pct`, `people`, etc.)
van **vacíos**, no en 0, para que el post-vuelo no los confunda con una
detección real. Si no hay estado UART, `alt_m`/`p_hpa`/`temp_c`/`lat`/`lon`/
`hum_pct` y `state_stale` quedan vacíos (no hay dato que declarar). Si el
estado existe pero está viejo, los valores se conservan y `state_stale=1`.

## 7. Procesamiento en la PC

Con la carpeta del vuelo copiada por WiFi/USB/SD:

```powershell
cd C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\EstacionTerrena_MuestreoDeDatos
python tools\demo_mision.py --src "<ruta>\<TS>"
```

o directamente:

```powershell
cd C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\cansat_seg_poc
python post_flight.py --frames "<ruta>\<TS>\mission\full_res" `
  --telemetry "<ruta>\<TS>\mission\telemetry.csv" `
  --no-pipeline --no-edsr --n 12
```

`demo_mision.py` acepta tanto `<TS>` (encuentra `mission/`) como
`<TS>\mission`. Pasa `--skip-unusable` a `post_flight.py`: las fotos marcadas
`usable=0` se conservan en disco, pero no gastan IA ni entran al resumen.

## 8. Limitaciones conocidas

- **Costo por foto:** `rpicam-still` arranca libcamera en cada disparo. Con
  2028x1520 el objetivo es ~1.5-2.5 s por foto en la Zero W v1, pero falta
  medirlo en la placa. El script mide cada captura y escribe `capture_s_*` /
  `period_s_avg` en `descenso_rapido.json`; si una foto tarda más que
  `INTERVAL`, el siguiente frame arranca inmediatamente y se registra un
  warning.
- **Resolución:** 2028x1520 prioriza cantidad. `--width 4056 --height 3040`
  da resolución nativa, pero reduce la cadencia.
- **Exposición fija:** `SHUTTER=8000`/`GAIN=16` reduce motion blur, igual que
  el vuelo con IA; en luz muy fuerte puede sobreexponer. Usar `--shutter 0
  --gain 0` para exposición automática.
- **Estabilización:** `TIMEOUT_MS=1` prioriza velocidad; el AWB puede tardar
  en asentarse en el primer disparo. Si el color sale raro, subir a 300-1000
  (cuesta ~0.3-1 s por foto).
- **Sin IA a bordo:** no hay detección de personas, daño, flood ni fuego. Todo
  eso se calcula en la PC.
- **Sin precalentamiento del NPU:** este modo no usa el NPU; el primer
  `rpicam-still` puede tardar más por la inicialización de libcamera/IMX500.
- **Transferencia sin WiFi:** el script no copia a `/boot/firmware` (FAT32)
  para no llenar bootfs. Si no hay red, copiar manualmente:
  `sudo mkdir -p /boot/firmware/vuelos_demo/<TS>` y
  `sudo cp -r /home/pi/vuelos/<TS>/mission /boot/firmware/vuelos_demo/<TS>/`;
  luego importar desde Windows.
- **Pendiente de validación en placa:** medir la cadencia real de
  `rpicam-still` con `--dry-run --check-camera` y un `--max-frames 1`. Si la
  foto tarda más que `INTERVAL`, el modo sigue siendo válido pero baja la
  cantidad de frames.
