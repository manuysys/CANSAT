# Pendientes de cámara y puesta en marcha autónoma

**Estado al 2026-11-11:** TX flasheada; estación, enlace RX y cámara IMX500
funcionando en banco. El conector FPC de 22 pines de la Pi sigue siendo frágil
(traba negra rota y posible pegamento), así que la detección puede perderse si
se mueve el flex.

## 1. Cuando arregles el conector

Con la Pi apagada:

1. Insertá el flex en el conector de la Pi con los **contactos dorados hacia
   abajo** (hacia la placa). El lado azul queda arriba.
2. Si usás el arreglo provisorio: poné un shim fino sobre el lado azul y
   sujetalo con cinta Kapton. No pongas pegamento dentro del conector.
3. Prendé la Pi y verificá:

```bash
rpicam-hello --list-cameras
```

Tiene que aparecer algo como:

```text
0 : imx500 [4056x3040 10-bit RGGB]
```

Si no aparece, no sigas: revisá flex, orientación y conector.

## 2. Instalar la autonomía (sin WiFi)

Con la Pi accesible por consola, HDMI o USB:

```bash
cd /home/pi/cansat_seg_poc
sudo bash pi/instalar_autonomia.sh fotos
```

Eso deja el servicio `cansat-fotos` habilitado: espera 25 s y saca 3 fotos en
cada arranque, sin red.

Para el vuelo:

```bash
sudo bash pi/instalar_autonomia.sh despliegue   # pipeline completo con IA
sudo bash pi/instalar_autonomia.sh rapido      # fotos cada 2 s, IA en la PC
```

`despliegue` espera el evento `apogeo`, captura cada 2 s y corta con
`aterrizaje`. `rapido` hace lo mismo pero sin IA a bordo: prioriza cantidad de
fotos y deja el procesamiento pesado para `post_flight.py`/`demo_mision.py` en
la PC. La Pi se enciende al detectar el despegue para precalentar la cámara; si
se enciende recién en apogeo, el primer frame puede llegar tarde por el boot.
No habilita los dos servicios a la vez. Detalle, pruebas y limitaciones del
modo rápido: `docs/CAPTURA-DESCENSO-RAPIDO.md`.

Prueba manual:

```bash
sudo systemctl reset-failed cansat-fotos
sudo systemctl start cansat-fotos
systemctl status cansat-fotos --no-pager
```

Fotos:

```text
/home/pi/vuelos/<TS>/mission
/boot/firmware/vuelos_demo/<TS>/mission
```

La segunda copia se lee desde Windows al poner la microSD.

## 3. Qué buscar si hay que reemplazar el conector

- Conector de la Pi Zero: **Molex WM8828DKR-ND**, FPC de **22 pines, 0.5 mm,
  right angle**. Buscar: `Molex WM8828DKR-ND`, `22 pin 0.5mm FPC right angle
  connector`, `Raspberry Pi Zero camera connector replacement`.
- Conector del lado cámara (15 pines, 1 mm): **Amphenol SFW15R-2STE1LF**.
- Repuesto más simple: otra **Raspberry Pi Zero W** o **Zero 2 W**.
- Para el arreglo provisorio: cinta **Kapton** y una lámina fina de plástico.
  No sirve para volar; solo para banco.

## 4. WiFi y acceso

La Pi estaba en `192.168.68.61` con la red `Matute deco`. Si la llevás a otra
red, no va a aparecer hasta configurarla. Opciones sin WiFi:

- **USB NCM:** conectar el puerto USB/OTG a la PC; IP `192.168.7.2`.
- **HDMI + teclado:** entrar y configurar WiFi con `nmcli`.

```bash
nmcli device wifi list
sudo nmcli device wifi connect "NOMBRE" password "CLAVE"
hostname -I
```

Si no aparece la red, revisar que el router tenga **2.4 GHz** y WPA2; la Zero W
v1 no usa 5 GHz ni WPA3 exclusivo.

## 5. Después de recuperar las fotos

En la PC:

```bash
cd C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\EstacionTerrena_MuestreoDeDatos
python tools\auto_ingest.py
```

O importar una misión puntual:

```bash
python tools\demo_mision.py --src "E:\vuelos_demo\<TS>\mission"
```

La estación queda en `http://localhost:8000`.

## 6. Batería

El firmware nuevo emite una línea `# POWER source=usb|battery|unknown vbat=...`.
La estación muestra `USB` sin voltaje cuando la fuente es USB, y solo muestra
un voltaje cuando la fuente es `battery`. Si el hardware no tiene una señal de
detección de USB, la clasificación es heurística: para banco por USB se puede
forzar `source=usb` por firmware o ignorar el valor. Para el vuelo con batería
real, validar la lectura contra un multímetro.
