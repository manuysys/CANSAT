# Prueba GPIO4 / IRF9540N

Proyecto PlatformIO **independiente**. No modifica el firmware de vuelo de
`cansat_seg_poc/firmware/heltec_lb135_uart`.

## Qué hace

- GPIO4 LOW al arrancar.
- LOW 5 s.
- HIGH 5 s.
- Repite indefinidamente.
- Imprime estado y tiempo por Serial a 115200.

## Compilar

```powershell
cd C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\cansat_seg_poc\firmware\gpio4_power_test
pio run
```

## Flashear (cuando se confirme el COM de la Heltec de prueba)

```powershell
pio run -t upload --upload-port COMx
pio device monitor --baud 115200 --port COMx
```

## Medición física

Raspberry Pi **desconectada**. Punta negra en GND común; punta roja en Drain
del IRF9540N.

| Estado | GPIO4 | Drain esperado | Source esperado |
|---|---|---|---|
| LOW | ~0 V | ~0 V | ~5 V |
| HIGH | ~3,3 V | ~5 V | ~5 V |

El valor de Drain en HIGH es el que decide. Si queda muy por debajo de 5 V,
no conectar la Pi: revisar BC547, resistencia de base, gate, MOSFET o
reemplazar el IRF9540N por un P-MOS logic-level.

## Diagnóstico rápido

- GPIO4 no cambia: medir GPIO4 a GND; revisar firmware/pin.
- GPIO4 cambia pero base no: resistencia de 1 kΩ o soldadura.
- Base cambia pero gate no baja: BC547/emisor/GND.
- Gate baja a ~0 V pero Drain no sube: MOSFET mal orientado, defectuoso o
  IRF9540N no conduce bien con VGS ≈ -5 V.
- Source no tiene 5 V: problema del step-up/batería, no del MOSFET.
