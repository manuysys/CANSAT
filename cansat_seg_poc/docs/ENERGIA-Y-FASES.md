# Energía, despegue, apogeo y aterrizaje

**Fecha:** 2026-11-11. Firmware de vuelo en
`cansat_seg_poc/firmware/heltec_lb135_uart/src/main.cpp`.

## 1. Control de energía

La Heltec queda siempre alimentada. El pin **Ve/Vext** del header J2 es una
salida conmutada de **3,3 V (máx. ~350 mA)** para la OLED y sensores externos;
**no es un riel de 5 V y no debe alimentar la Raspberry Pi**. El pin 5 V del J2
es el 5 V de USB (si la Heltec está alimentada por USB); la Pi debe tomar sus
5 V del step-up.

Supuestos por defecto:

| Parámetro | Valor | Cómo cambiarlo |
|---|---|---|
| GPIO de Ve | `36` (Vext_Ctrl de la Heltec V3) | `-DVE_PIN=<gpio>` |
| Polaridad | activo BAJO | `-DVE_ACTIVO_BAJO=0` si es activo alto |
| Pi | 5 V del step-up; no usar Ve como fuente | conectar directo al riel de 5 V |
| Switch de 5 V para la Pi | **GPIO7 = J3 pin 18** (opcional, MOSFET aparte) | `-DPI_POWER_PIN=<gpio>` |
| Pi en apogeo | no; precalienta con PREPARAR | `-DPI_POWER_AT_APOGEE=1` no recomendado |
| USB detect | sin GPIO; usa USB CDC si está disponible | `-DUSB_DETECT_PIN=<gpio>` |

`PI_POWER_PIN=VE_PIN` en el código no significa “la Pi se alimenta de Ve”:
sólo describe un supuesto de conmutación. Si se usa un switch de 5 V, debe ser
un MOSFET/load-switch dimensionado para el pico de la Pi y **no** el pin Ve
como alimentación.

### Step-up con EN

Si el step-up tiene una entrada **EN** para encendido, verificá su polaridad
antes de conectarla a `Ve`. La Heltec V3 enciende Vext con **GPIO36 en LOW**;
muchos módulos step-up encienden con **EN en HIGH**. Conectarlos directo puede
invertir el control: `Ve` bajo apagaría el step-up y `Ve` alto lo encendería.

Para controlar la Pi desde el firmware, usá un **GPIO libre** para el EN del
step-up y configurá `PI_POWER_PIN` con la polaridad correcta. Si no querés
cambiar el cableado, usá un inversor o un step-up con EN activo bajo. No uses
`Ve` como entrada de potencia del step-up: `Ve` es 3,3 V / 350 mA.

Además, el step-up debe sostener al menos **1 A a 5 V**. Los módulos de 2 W
(≈480 mA) pueden arrancar la Pi en vacío y caer cuando arranca la cámara o el
sistema, produciendo un boot loop.

**Datos de referencia del vector (CONAE):** aceleración máxima ~100 m/s²,
salida de guía ~23,7 m/s y apogeo a **7,72 s**. No existe `.ork`; se toma 7,72 s
como valor real de trabajo para la seguridad del apogeo.

**Decisión:** la Pi no se enciende en el apogeo. El vuelo hasta apogeo dura
~7,72 s y el boot + apertura de cámara tarda decenas de segundos. El operador
envía **PREPARAR** en el pad: enciende **sólo la Pi/cámara** y espera 120 s de
preheat. La Pi debe estar alimentada desde el step-up de 5 V (o desde un switch
de 5 V separado); la cámara arranca y espera el apogeo. Después del preheat, el
operador envía **ARMAR**, que enciende `Ve`, GPS, BME y MPU, los inicializa y
arma el detector; recién entonces se lanza. Si la Pi tiene un MOSFET separado,
`PI_POWER_PIN` puede ser distinto, pero el encendido debe seguir siendo previo
al despegue y el switch debe soportar el pico de corriente.

El MPU6050 es el detector de despegue y cuelga de `Ve` junto con el BME280 y el
GPS: se energizan e inicializan en `ARMAR` (o en `MODO TEST` para banco). Al
arrancar sin MPU, `Ve` queda apagado hasta `MODO TEST` o `ARMAR`.

## 2. Modos y fases

Hay dos modos persistentes durante la sesión:

| Modo | Detección de despegue | Apogeo | Uso |
|---|---|---|---|
| `TEST` | MPU sensible (`UMBRAL_MOV=2 m/s²`) | MPU quieto (sin BME) | pruebas a mano en el pad |
| `LANZAMIENTO` | `|a-1g| > 20 m/s²` o giro > 5 rad/s, sostenido 200 ms | BME subida ≥10 m y caída ≥2 m; MPU de respaldo | vuelo real |

| Fase | Disparador | Acción |
|---|---|---|
| `PRE` | arranque | Ve/Pi apagados; la Pi/cámara se encienden aparte |
| `PRE` + `PREPARAR` | comando web/RX/USB | enciende sólo Pi/cámara, espera 120 s, declara `LISTO`; `sens=0` |
| `PRE` + `ARMAR` | comando web/RX/USB | enciende Ve/GPS/BME/MPU, los inicializa y arma; no espera preheat |
| `ASCENSO` | despegue detectado según el modo | evento `DESPEGUE`; reinicia BME/GPS |
| `DESCENSO` | apogeo detectado | evento `APOGEO`; la Pi captura |
| `DESCENSO` | respaldo a los 8 s | si BME y MPU no lo detectaron, fuerza `APOGEO` usando 7,72 s de referencia |
| `ATERRIZADO` | `|a|` ≈ 1 g durante 15 s en descenso | evento `ATERRIZAJE`; corta la captura |

Líneas debug (fuera del contrato de radio):

```text
# EVENTO DESPEGUE t_ms=123
# EVENTO APOGEO t_ms=456
# EVENTO ATERRIZAJE t_ms=789
# FASE ASCENSO
# MODO LANZAMIENTO prep=0 heat=1 listo=0 sens=0 power=1 pi=1
# POWER source=usb vbat=4.07
```

La línea `# MODO` incluye `power=1` cuando la Pi o `Ve` están energizados y
`power=0` cuando `ABORTAR` o un corte físico los dejó apagados. `sens=0`
significa que GPS/BME/MPU todavía no se inicializaron; `sens=1` indica detector
armado. La página usa esos campos para distinguir “Pi lista” de “ARMADO”.

Comandos aceptados por el TX (USB o por LoRa desde el RX):

```text
MODO TEST
MODO LANZAMIENTO
PREPARAR
ARMAR
ABORTAR
STATUS
GPS RESET
```

La OLED del RX muestra modo, fase, altitud, velocidad vertical, GPS, batería,
RSSI/SNR y contador de paquetes. El botón del RX: pulsación corta = TEST,
1,5 s = PREPARAR, 3 s = ABORTAR.

### Apagado manual

No hay timeout automático. La energía queda encendida hasta que se manda
`ABORTAR` (o se corta la alimentación física). Esto vale para `MODO TEST`,
`PREPARAR`, `ARMAR` y después de un aterrizaje simulado.

El apagado manual se anuncia por `# MODO ... power=0`. El próximo `MODO TEST`
vuelve a encender todo; `PREPARAR` sólo la Pi y `ARMAR` los sensores. No hace
falta reiniciar la Heltec.

Sin BME280 válido en LANZAMIENTO se usa el apogeo por MPU como respaldo; si
ninguno declara apogeo, a los 8 s se fuerza con la referencia de 7,72 s. Sin
MPU6050 no se puede detectar el despegue: el firmware lo avisa y no enciende
la carga al arrancar.

## 3. Batería y USB

El firmware distingue `source=usb|battery|unknown`:

- Si hay un GPIO de detección de VBUS, se usa ese.
- Si no hay GPIO, una lectura de batería **alta** (4.0–4.25 V) se declara
  `unknown`, porque el divisor también ve ~4.07 V cuando la placa está por USB.
  Para leer una batería llena, cablear `USB_DETECT_PIN` o compilar con una
  detección de VBUS.
- Si la lectura es baja/plausible (3.0–4.0 V), se declara batería.
- Cuando la fuente es USB o `unknown`, el campo `vbat` del paquete LB135 se
  envía en 0 y la estación no muestra un voltaje.

El ADC de VBAT sigue viendo USB a través del divisor; por eso la detección por
GPIO es importante. Validar la lectura de batería real contra un multímetro.

## 4. Prueba sugerida

1. Compilar: `pio run -e heltec_wifi_lora_32_V3` y
   `pio run -e heltec_lora_rx`.
2. En banco, con USB: enviar `MODO TEST`; verificar que Ve/Pi enciendan, que
   el GPS intente fix y que la OLED del RX muestre `TEST`. Si no hay despegue,
   `MODO TEST` debe quedar encendido sin timeout; `ABORTAR` debe cortar
   `Ve`/Pi/sensores y un nuevo `MODO TEST` debe volver a encenderlos. No debe
   apagarse solo por tiempo.
3. Sacudir/mover el MPU para simular despegue; verificar `# EVENTO DESPEGUE`
   y el cambio a `ASCENSO` en la OLED.
4. Verificar la separación de energía: `PREPARAR` debe dejar `pi=1`, `sens=0`
   y GPS/BME/MPU apagados; `ARMAR` debe pasar a `sens=1` e inicializarlos.
5. Para el vuelo real: enviar `PREPARAR`, esperar `PI/CÁMARA LISTA · FALTA
   ARMAR`, verificar que la cámara esté esperando apogeo y enviar `ARMAR`
   antes de la cuenta regresiva. El GPS se energiza con `ARMAR`.
6. Para apogeo/aterrizaje, usar el vuelo real o los comandos de banco
   `DESPEGUE`, `APOGEO`, `ATERRIZAJE`; no se debe forzar por tiempo en vuelo.
7. En la Pi: `bash pi/instalar_autonomia.sh rapido`. El servicio usa
   `Restart=always`: después de una prueba vuelve a esperar apogeo solo.
