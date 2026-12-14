# Proceso de prueba y lanzamiento oficial

**Fecha:** 2026-11-30  
**Firmware:** `cansat_seg_poc/firmware/heltec_lb135_uart/src/main.cpp`  
**Estación:** `EstacionTerrena_MuestreoDeDatos/`  
**Alcance:** operación de mesa, prueba de campo y lanzamiento real del CanSat
LB135 con enlace LoRa, captura de cámara y apagado de seguridad.

> **Regla principal:** todos los comandos de la misión se envían desde la
> página web. No se usa un script de Python para reemplazar los botones. Los
> scripts de arranque/telemetría sólo levantan los servidores y leen el puerto
> serie.

---

## 0. Qué está implementado y qué falta validar

### Implementado

- Enlace bidireccional PC → RX → LoRa → TX y ACK TX → LoRa → RX → PC.
- Modos `TEST` y `LANZAMIENTO`; `PREPARAR` enciende **sólo la Pi/cámara** y
  espera 120 s; `ARMAR` enciende `Ve`, GPS, BME y MPU e inicializa el detector.
- Encendido de `Ve` para sensores/OLED; la Pi se alimenta del step-up de 5 V o
  de un switch de 5 V separado.
- Detección de despegue por MPU, apogeo por BME con respaldo MPU y fallback
  temporal a los 8 s; aterrizaje por quietud.
- Cámara de la Pi: servicio `cansat-descenso-rapido.service`, espera el apogeo,
  captura durante el descenso y corta con `ATERRIZAJE`.
- Página web: botones `TEST`, `PREPARAR LANZAMIENTO`, `ARMAR` y `ABORTAR`, con estados
  de conexión, reintento automático, ACK y latencia.
- Apagado **sólo con `ABORTAR`**; no hay timeout automático.
- Campo `power` en `# MODO`: `1` = Pi o `Ve` energizados; `0` = todo apagado.
  El campo `sens=0/1` distingue “Pi encendida” de “sensores armados”.

### Pendiente de validar o resolver

- **Flasheo y prueba del auto-apagado:** verificado el 2026-12-03 con la TX
  correcta en `COM4`. `MODO TEST` quedó en `power=1`/`pi=1` después de 120 s y
  de 313 s; se quitó el timeout de banco para poder probar la Pi/cámara.
  `PREPARAR`/`ARMAR` conservan sus cortes de seguridad.
- **Pi:** la IP correcta de la red de casa es `192.168.68.59` (no
  `10.0.9.21`). El 2026-12-03 arrancó con `MODO TEST` y respondió a ping; el
  puerto 22 estaba cerrado, así que no se pudo verificar el servicio de cámara
  por SSH. Confirmar boot, 5 V estables y cámara antes del lanzamiento.
- **OLED del RX:** el escaneo I2C no confirmó ACK del display. No asumir que
  funciona sólo porque `display.begin()` devuelve `true`; verificar en la
  placa. La telemetría web no depende de la OLED.
- **Cámara real:** la prueba registrada fue con estado simulado; falta una
  captura real en la Pi y medir la cadencia.
- **GPS:** verificar fix real y antena en el pad; sin fix el contrato usa
  coordenadas simuladas declaradas.
- **Puertos COM:** pueden cambiar al reconectar. No confiar en `COM4`/`COM8`
  sin verificar la placa; usar el número que aparezca en la consola.
- **Vector:** no hay `.ork`; se usa 7,72 s de apogeo y ~100 m/s² como datos de
  referencia de trabajo.

---

## 1. Arquitectura de la estación

```text
Página web (Vite)
      │  /api/live, /api/live/status, /api/live/command
      ▼
web_server.py :8000  ──►  web_telemetry.py :8765
                              │ USB
                              ▼
                         RX Heltec (LoRa)
                              │ 915 MHz, SF9, BW125
                              ▼
                         TX Heltec del CanSat
                         ├── MPU6050 (despegue)
                         ├── BME280 (presión/altura)
                         ├── GPS (UART)
                         └── Ve/Pi/cámara
```

La telemetría LB135 viaja por LoRa a 1 Hz. La fase (`PRE`, `ASCENSO`,
`DESCENSO`, `ATERRIZADO`), el modo, el ACK y el estado de energía viajan en
líneas `# ...` separadas, fuera del contrato LB135.

---

## 2. Modos y tiempos

| Comando | Qué hace | Tiempo de seguridad |
|---|---|---|
| `MODO TEST` | Enciende `Ve`, GPS, BME, MPU y la Pi y arma el detector sensible para pruebas de mano. | **Sin auto-apagado**; cortar con `ABORTAR`. |
| `PREPARAR` | Enciende **sólo Pi/cámara**, arranca el precalentamiento y declara `LISTO` a los 120 s. No enciende `Ve` ni los sensores. | **No se apaga solo**; espera `ARMAR` o `ABORTAR`. |
| `ARMAR` | Enciende `Ve`, GPS, BME y MPU, los inicializa y arma el detector. No espera preheat: la Pi/cámara ya deben estar encendidas con `PREPARAR`. | **No se apaga solo**; espera `ABORTAR`. |
| `ABORTAR` | Cancela la preparación, vuelve a `TEST` y **corta Ve/Pi/sensores** antes del despegue. | No cambia una misión que ya despegó. |

> Para CONAE: la Pi necesita ~90 s de boot. **No se puede bootear dentro de
> los 10 s de cuenta regresiva.** Encendé la Pi con `PREPARAR` al menos 2
> minutos antes; a T-10 s usá `ARMAR` para energizar GPS/BME/MPU.

`ABORTAR` corta `Ve`, la Pi si tiene pin propio, el BME/GPS/MPU y marca
`power=0`. El próximo `MODO TEST` vuelve a encender todo; `PREPARAR` sólo
energiza la Pi y `ARMAR` energiza los sensores. **No hay apagado automático:
la energía queda como está hasta que mandes `ABORTAR`.**

### Estados de la página

| Estado | Significado |
|---|---|
| `CONECTANDO · intento n/30` | El POST salió; se espera un ACK nuevo del TX. |
| `SIN RESPUESTA · intento n/30` | No llegó ACK o el estado no cambió; la página reintenta sola cada ~3 s. |
| `CONECTADO · X ms` | Llegó un ACK nuevo y el TX reporta el modo/preparación esperados. |
| `PRECALENTANDO PI/CÁMARA` | `PREPARAR` está encendiendo sólo la Pi; los sensores siguen apagados. |
| `PI/CÁMARA LISTA · FALTA ARMAR` | Terminó el preheat de 120 s, pero `sens=0`; hay que presionar `ARMAR`. |
| `ARMADO · SENSORES ON` | `sens=1`: GPS/BME/MPU inicializados y detector armado. |
| `FALLÓ` | Se agotaron los 30 intentos; revisar enlace y volver a tocar el botón. |
| `APAGADO` | El TX reporta `power=0`; no hay Pi ni carga encendida. |

---

## 3. Antes de cualquier sesión (común)

### 3.1 Energía

- [ ] Batería del CanSat cargada y medida con multímetro.
- [ ] Fuente/step-up de la Pi verificada **con la Pi y la cámara conectadas**:
      debe mantenerse cerca de **5,0 V**; si cae por debajo de ~4,8 V, no
      lanzar.
- [ ] La Pi no debe reiniciarse ni parpadear el LED rojo de alimentación.
- [ ] Cable de datos USB de la RX conectado a la PC; no usar un cable sólo de
      carga.
- [ ] La Heltec del TX y la RX tienen antena LoRa conectada.

### 3.2 Firmware

Si se cambió el firmware, flashear **sólo la TX** (la RX no cambia para esta
función):

```powershell
cd C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\cansat_seg_poc\firmware\heltec_lb135_uart
pio run -e heltec_wifi_lora_32_V3 -t upload --upload-port COM8
```

Reemplazar `COM8` por el puerto real de la TX. No confiar en el número: los
puertos pueden intercambiarse al reconectar. La RX usa `heltec_lora_rx`.

### 3.3 Software de la PC

Desde la raíz `CANSAT`:

```powershell
# Terminal 1: consola de enlace (elige el COM de la RX)
python cansat_seg_poc\pi\web_telemetry.py --com COM4 --port 8765

# Terminal 2: web
cd EstacionTerrena_MuestreoDeDatos
python web_server.py --port 8000
```

Abrir `http://localhost:8000`.

- [ ] La página muestra `SIN ENLACE` o `APAGADO`, no un estado viejo.
- [ ] El puerto de la consola está abierto y el RX recibe.
- [ ] No hay otro programa usando el COM de la RX.

### 3.4 Pi y cámara

- [ ] La Pi arranca y responde por SSH o por la consola serie.
- [ ] El servicio está activo:

```bash
sudo systemctl status cansat-descenso-rapido --no-pager
```

- [ ] La cámara no está ocupada por otro servicio.
- [ ] Hay espacio libre en la microSD.
- [ ] La Pi/cámara se alimenta del step-up de 5 V (o de un switch de 5 V
      separado) y el preheat de 120 s alcanza para que el servicio quede
      esperando el apogeo.
- [ ] `PREPARAR` no enciende `Ve`; la Pi y la cámara arrancan igual.

### 3.5 Sensores y OLED

- [ ] `ARMAR` (o `MODO TEST`) enciende `Ve` y los sensores; `PREPARAR` los deja
      apagados a propósito.
- [ ] El MPU responde y se mueve sin falsos despegues con el CanSat quieto.
- [ ] El BME responde con presión realista.
- [ ] La OLED del RX muestra el modo/fase; si no enciende, registrar la
      limitación y no confiar en ella para la operación.
- [ ] La telemetría web sigue llegando aunque la OLED no funcione.

---

## 4. Sesión de prueba de mesa

**Objetivo:** validar comandos, sensores, estados, apagado manual y cámara
sin lanzar el cohete. No usar propelente ni personal cerca del área de prueba.

1. Encender la estación y abrir la página.
2. Verificar que la página no muestre una conexión confirmada vieja.
3. Presionar **TEST**.
   - Debe verse `CONECTANDO` y luego `CONECTADO`.
   - La página debe mostrar `TEST · ARMADO` y `power=1`.
   - El TX debe reportar `mpu=1`, `bme=1`, `ve=1` por consola.
4. Mover suavemente el CanSat a mano (sin golpearlo) para simular despegue.
   - Verificar `# EVENTO DESPEGUE` y el cambio de fase.
   - La cámara, si está conectada, debe recibir el evento de apogeo cuando
     corresponda.
5. Dejar el CanSat quieto para que el descenso/aterrizaje se detecte.
6. **Prueba de corte manual:** presionar `ABORTAR`.
   - La página debe pasar a `APAGADO` y `power=0`.
   - Verificar que `Ve`/Pi/sensores quedan apagados.
   - El apagado es sólo manual: `PREPARAR`/`ARMAR` no se cortan por tiempo.
7. Presionar **TEST** otra vez.
   - Debe volver a encender y armar sin reiniciar la Heltec.
   - Repetir la verificación de sensores.
8. Presionar **ABORTAR** durante un precalentamiento de prueba; verificar
   `MODO TEST` y que el comando no intente cambiar una misión en vuelo.
9. Registrar resultados en la tabla de la sección 8.

**No usar** un script de Python para enviar los comandos de la prueba. Si se
necesita un comando de banco muy específico (`DESPEGUE`, `APOGEO`,
`ATERRIZAJE`), hacerlo por la consola serie de diagnóstico y dejarlo
documentado; no forma parte del procedimiento normal de la página.

---

## 5. Sesión de lanzamiento oficial

**Objetivo:** vuelo real con la secuencia completa, desde el armado en el pad
hasta la recuperación y el post-vuelo.

### 5.1 Preparación previa (día anterior)

- [ ] Prueba de mesa completa aprobada.
- [ ] Pi arranca de forma repetible con 5 V estables y la cámara responde.
- [ ] Batería del CanSat medida y con margen para precalentamiento + vuelo.
- [ ] GPS con fix en un lugar abierto; antena sujeta.
- [ ] Servicio de cámara probado con un frame real.
- [ ] Frecuencia/región LoRa y potencia verificadas.
- [ ] Personal asignado: operador de página, seguridad, recuperación y registro.

### 5.2 Secuencia en el pad

| Momento | Acción | Verificación |
|---|---|---|
| T-15 min | Encender RX/PC y abrir la página. | `SIN ENLACE`/`APAGADO`, sin estado viejo. |
| T-10 min | Instalar el CanSat, conectar batería y antenas. | Sin cables sueltos; MPU quieto. |
| T-8 min | Verificar sensores con **MODO TEST** si hace falta. | `mpu=1`, `bme=1`, presión estable; los sensores están en `Ve`. |
| T-6 min | Presionar **PREPARAR LANZAMIENTO** y confirmar. | `CONECTANDO` → `CONECTADO`; sólo `pi=1`, `sens=0`. |
| T-4 min | Esperar el preheat de 120 s. | Estado `PRECALENTANDO PI/CÁMARA`; sensores apagados. |
| T-2 min | Verificar `PI/CÁMARA LISTA · FALTA ARMAR`. | `prep=1`, `sens=0`; cámara esperando apogeo. |
| T-1 min | Presionar **ARMAR**. | `Ve`/GPS/BME/MPU ON; la página muestra `ARMADO · SENSORES ON`. |
| T-30 s | Verificar GPS, batería y ausencia de alarmas. | Sin reinicios de Pi; RSSI estable; `sens=1`. |
| T-0 | Lanzamiento. | El TX detecta despegue; no se envía nada desde la página. |
| Ascenso | Observar telemetría y fase. | `ASCENSO`; MPU/BME actualizando. |
| Apogeo | Esperar detección automática. | `APOGEO`; referencia 7,72 s, fallback 8 s. |
| Descenso | No tocar los comandos. | Cámara capturando; `DESCENSO`. |
| Aterrizaje | Esperar quietud sostenida. | `ATERRIZAJE`; la captura se detiene; la Pi se corta 15 s después. |
| Recuperación | Apagar y recuperar la Pi/SD. | Copiar datos antes de borrar nada. |

### 5.3 Reglas durante el vuelo

- La página **no** se usa para forzar despegue, apogeo ni aterrizaje.
- `ABORTAR` sólo aplica antes del despegue. Después del despegue el firmware
  ignora los comandos de modo.
- Si la página pierde el enlace, la misión sigue a bordo: el TX no depende de
  la web para detectar despegue, apogeo o aterrizaje.
- No hay corte automático si el CanSat queda encendido en el pad. La energía
  se mantiene hasta `ABORTAR`; si se cancela la cuenta, usar `ABORTAR`.

---

## 6. Criterios de aborto antes del lanzamiento

Abortar la cuenta y apagar la carga si ocurre cualquiera de estos:

- La Pi no arranca o su LED de alimentación parpadea.
- La cámara no está disponible o el servicio no está activo.
- El MPU no responde o hay falsos despegues con el CanSat quieto.
- El BME no entrega presión/altura coherente.
- El GPS no tiene fix y el vuelo lo requiere para recuperación.
- La página no confirma `CONECTADO` después de varios reintentos y no hay
  telemetría estable.
- La batería o el step-up caen de tensión con la carga conectada.
- Cualquier cable, antena o componente está flojo.

Después de abortar: presionar **ABORTAR** si aplica, cortar la alimentación
física y no rearmar hasta corregir la causa.

---

## 7. Post-vuelo y datos

La Pi guarda en `/home/pi/vuelos/<TS>/`:

```text
mission/full_res/*.jpg       fotos crudas
mission/vis/*_evid.jpg       copias para el pipeline
mission/telemetry.csv        telemetría de la captura
mission/telemetry.jsonl      estado UART por frame
descenso_rapido.json         resumen de captura
descenso_rapido.log          log del servicio
```

Pasos:

1. Apagar la Pi de forma segura si es posible; si comparte `Ve`, no cortar
   `Ve` durante una escritura.
2. Copiar `<TS>` por WiFi, USB o SD.
3. Ejecutar en la PC:

```powershell
cd C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\EstacionTerrena_MuestreoDeDatos
python tools\demo_mision.py --src "<ruta>\<TS>"
```

4. Revisar `usable=0`: las fotos dudosas se conservan, pero no se usan para la
   IA ni el resumen.
5. Guardar el log de la estación y el CSV de telemetría junto con las fotos.

---

## 8. Registro de sesión

| Campo | Prueba | Lanzamiento oficial |
|---|---|---|
| Fecha/hora | | |
| Lugar | | |
| Operador | | |
| Puerto RX / MAC | | |
| TX MAC | | |
| Batería inicial | | |
| `MODO TEST` / `PREPARAR` / `ARMAR` confirmado | | |
| Sensores MPU/BME | | |
| Pi/cámara | | |
| GPS fix | | |
| Evento despegue | | |
| Apogeo detectado | | |
| Fotos / frames | | |
| Aterrizaje detectado | | |
| Apagado manual con `ABORTAR` probado | | |
| Observaciones | | |

---

## 9. Diagnóstico rápido

### La página no confirma la conexión

1. Verificar que `web_telemetry.py` esté escuchando en `8765` y que el COM sea
   el de la RX.
2. Verificar que el RX reciba de la TX: la consola debe mostrar `# LORA rx=`.
3. Si el POST responde pero no hay ACK, revisar que el TX esté en `PRE` y que
   el enlace LoRa tenga RSSI razonable.
4. La página reintenta 30 veces; si agota, revisar y volver a presionar el
   botón. No hace falta reiniciar la página para cada intento.

### La página muestra `APAGADO`

- Es el resultado normal del auto-apagado si no hubo despegue.
- Presionar **TEST** o **ARMAR** para volver a energizar los sensores; **PREPARAR** sólo enciende la Pi/cámara.
- Si se apaga inmediatamente, revisar que el MPU/BME no estén en corto y que
  la batería/step-up mantenga la tensión.

### La Pi parpadea y no responde

- Medir 5 V en la Pi **bajo carga**, no en vacío.
- Probar la Pi con una fuente USB estable, separada de `Ve`.
- Si con USB arranca y con el step-up reinicia, la Pi/SD/OS están bien: el
  problema es el **camino de 5 V** (step-up, cable, conector, MOSFET o `Ve`).
  No alcanza con medir 4,9 V en reposo; hay que ver el mínimo durante el boot
  con la cámara conectada.
- Si la Pi está detrás de un MOSFET controlado por `Ve`, medir drain/source y
  la caída bajo carga; para una prueba de banco se puede alimentar directo del
  step-up, nunca dejarlo así para volar sin revisar la protección.
- Si con USB sigue parpadeando, revisar la SD, el conector de alimentación y
  la propia Pi. El firmware del TX no puede provocar un reinicio de la Pi si
  `Ve` permanece estable.

### La OLED no enciende

- No bloquear el lanzamiento por la OLED: la telemetría web es la fuente
  principal.
- Verificar alimentación, SDA/SCL, dirección y reset; no confiar en
  `begin()==true` sin ACK.
- Registrar la limitación en el checklist de la sesión.

---

## 10. Diferencias resumidas: prueba vs oficial

| Tema | Prueba de mesa | Lanzamiento oficial |
|---|---|---|
| Propelente | No | Sí, según protocolo de seguridad |
| Comando inicial | `MODO TEST` | `PREPARAR LANZAMIENTO` y luego `ARMAR` |
| Detección | MPU sensible, movimiento a mano | MPU/BME, umbrales de vuelo |
| Precalentamiento | No necesario para el sensor | 120 s obligatorios antes del despegue |
| Apagado | Sólo `ABORTAR` | Sólo `ABORTAR`; sin timeout automático |
| Cámara | Puede estar simulada o conectada | Debe estar real y esperando apogeo |
| Recuperación | No aplica | Obligatoria, con copia de datos |
| Registro | Tabla de prueba | Tabla oficial + log + fotos + CSV |
