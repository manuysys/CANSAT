# Control web GPIO4 para Raspberry

Proyecto PlatformIO **independiente**. No modifica el firmware de vuelo.

- GPIO4 arranca en **LOW**.
- La Heltec levanta un AP:
  - SSID: `CANSAT-POWER`
  - Password: `cansat1234`
  - URL: `http://192.168.4.1`
- `ENCENDER` pone GPIO4 en HIGH.
- `APAGAR` lo vuelve a LOW.
- También acepta `ON`, `OFF` y `STATUS` por Serial a 115200.

## Compilar y cargar

```powershell
cd C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\cansat_seg_poc\firmware\gpio4_web_test
pio run
pio run -t upload --upload-port COMx
pio device monitor --baud 115200 --port COMx
```

## Prueba

1. No conectar la Raspberry todavía.
2. Medir GPIO4 (J3-15) y Drain con el botón APAGAR/ENCENDER.
3. Verificar Drain ≈0 V en LOW y ≈5 V en HIGH.
4. Recién después conectar la Raspberry, sin cámara primero.

## Seguridad

- No conectar el USB de la PC y el MOSFET al mismo tiempo.
- La red WiFi del test no tiene autenticación de usuario; es solo de banco.
- Después de la prueba, volver a cargar el firmware de vuelo.
