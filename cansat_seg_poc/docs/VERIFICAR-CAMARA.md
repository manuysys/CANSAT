# Verificar la cámara y las fotos de la Pi

**Fecha:** 2026-12-03. La Pi arranca y responde por red, pero en esta sesión el
puerto SSH 22 de la WiFi estaba cerrado. Para trabajar sin HDMI, usar USB NCM o
la partición `bootfs` de la SD.

## 1. Entrar por USB NCM

1. Conectar el cable de **datos** al puerto **USB/OTG** de la Pi Zero (el del
   centro, cerca del HDMI). **No** usar el puerto `PWR IN`.
2. En Windows debe aparecer una placa nueva: `UsbNcm Host Device`. Si no
   aparece, probar otro cable (muchos son sólo carga) y revisar el Administrador
   de dispositivos por `2e8a:0014`.
3. Asignar IP fija al adaptador nuevo (PowerShell como administrador; cambiar
   `Ethernet 2` por el nombre real):

```powershell
Get-NetAdapter
New-NetIPAddress -InterfaceAlias "Ethernet 2" -IPAddress 192.168.7.1 -PrefixLength 24
ping 192.168.7.2
ssh pi@192.168.7.2
```

La contraseña es `cansat`.

También se puede usar la WiFi de casa: la Pi estaba en `192.168.68.59` y
responde a ping, pero el puerto 22 rechazaba la conexión. Si el SSH está
habilitado pero no escucha, hay que entrar por NCM o por la SD para revisarlo.

## 2. Ver la cámara

```bash
hostname -I
cd /home/pi/cansat_seg_poc
rpicam-hello --list-cameras
```

Debe aparecer `imx500`. Si no aparece, revisar el flex de la cámara y:

```bash
dmesg | grep -i -E 'imx500|camera'
```

## 3. Iniciar el servicio de captura

El servicio `cansat-descenso-rapido` espera el evento `APOGEO` y saca una foto
cada 2 s hasta `ATERRIZAJE`. Es el modo sin IA a bordo; la IA se corre en la PC
después del vuelo.

```bash
cd /home/pi/cansat_seg_poc

# Instala la unidad, deshabilita los otros servicios de cámara y habilita éste.
sudo bash pi/instalar_autonomia.sh rapido

# Arrancarlo ahora, sin esperar al próximo boot.
sudo systemctl reset-failed cansat-descenso-rapido
sudo systemctl start cansat-descenso-rapido

systemctl is-enabled cansat-descenso-rapido
systemctl is-active cansat-descenso-rapido
journalctl -u cansat-descenso-rapido -n 80 --no-pager
```

Si queda esperando apogeo, el log debe decir que la cámara quedó lista y que
está esperando el evento. No hay que iniciar `cansat-vuelo`, `cansat-fotos` ni
`cansat-despliegue` al mismo tiempo: comparten la cámara.

## 4. Probar una foto inmediata

Esto no espera apogeo. Hay que parar el servicio para liberar la cámara:

```bash
cd /home/pi/cansat_seg_poc
sudo systemctl stop cansat-descenso-rapido

venv/bin/python pi/captura_rapida.py \
  --no-wait --max-frames 1 --no-listener \
  --out-base /tmp/cansat_prueba

find /tmp/cansat_prueba -maxdepth 4 -type f -printf '%p %s bytes\n'
```

Si la foto existe, el servicio se puede volver a arrancar:

```bash
sudo systemctl start cansat-descenso-rapido
```

## 5. Ver las fotos del vuelo

```bash
find /home/pi/vuelos -maxdepth 4 -type f -name '*.jpg' \
  -printf '%TY-%Tm-%Td %TH:%TM:%TS %s %p\n' | sort | tail -30

ls -lh /home/pi/vuelos/*/mission/full_res/ 2>/dev/null | tail -30
```

Cada misión queda en:

```text
/home/pi/vuelos/<TS>/mission/full_res/cam_000.jpg ...
/home/pi/vuelos/<TS>/mission/telemetry.csv
```

Para copiar a la PC por NCM:

```powershell
scp -r pi@192.168.7.2:/home/pi/vuelos/<TS>/mission .
```

Para copiarlas a la partición FAT32 que Windows puede leer al sacar la SD:

```bash
sudo mkdir -p /boot/firmware/vuelos_demo/<TS>
sudo cp -r /home/pi/vuelos/<TS>/mission /boot/firmware/vuelos_demo/<TS>/
sync
```

Después apagar con `sudo poweroff` y esperar el LED antes de sacar la SD.

## 6. Disparar la secuencia sin lanzar

Con el servicio activo y la Pi escuchando el UART, desde la TX por USB
(`COM4`, 115200 baudios) se pueden enviar los comandos de banco:

```text
DESPEGUE
APOGEO
ATERRIZAJE
```

El orden importa: `APOGEO` sólo se acepta en `ASCENSO` y `ATERRIZAJE` sólo en
`DESCENSO`. Para una prueba de cámara rápida es más simple usar el comando
`--no-wait` de la sección 4.

## 7. Diagnóstico rápido

| Síntoma | Revisar |
|---|---|
| No aparece USB NCM | Cable de datos, puerto USB/OTG (no PWR IN), `2e8a:0014` en Windows |
| `ssh` rechaza | `systemctl status ssh`; `sudo systemctl enable --now ssh`; firewall |
| No hay `imx500` | Flex/conector de cámara; `rpicam-hello --list-cameras` |
| Servicio reiniciándose | `journalctl -u cansat-descenso-rapido`; cámara ocupada por otro servicio |
| No hay fotos | Verificar que el servicio esté esperando apogeo o usar la prueba `--no-wait` |
| No hay red | La telemetría va por LoRa; para bajar fotos usar NCM o SD |
