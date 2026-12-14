# Artefactos clave del proyecto

Esta carpeta guarda los modelos que no conviene perder aunque no se suban los
datasets ni todos los `outputs/` generados.

## Modelos de vuelo

| Archivo | Uso |
|---|---|
| `cansat_seg_terrain_v2.onnx` | Segmentación de terreno 5 clases @320 |
| `cansat_seg_terrain_v2_224.onnx` | Variante @224 |
| `cansat_seg_terrain_tiny_224.onnx` | Variante liviana para CPU/NPU |
| `cansat_damage3_mobilenetv2.onnx` | Daño principal xBD |
| `cansat_damage_v3_bal_ep6.onnx` | Two-stage de vuelo (RescueNet/xBD) |
| `cansat_flood_specialist_224.onnx` | Inundación |
| `cansat_fire_smoke.onnx` | Fuego/humo |
| `cansat_severity.onnx` | Severidad/colapso |
| `cansat_disaster_type.onnx` | Tipo de desastre |
| `cansat_vias_floodnet.onnx` | Especialista de vías (post-vuelo) |
| `yolov8n_visdrone.pt` | Detector de personas/vehículos |
| `yolo11n_visdrone_v2.pt` | Detector VisDrone v2 |
| `EDSR_x2.pb` | Super-resolución post-vuelo |

Los modelos se versionan con Git LFS. Para clonar:

```powershell
git lfs install
git clone https://github.com/manuysys/CANSAT.git
```

## Qué no está en GitHub

- `cansat_seg_poc/dataset/` y `datasets/`: datasets descargables (LoveDA, xBD,
  RescueNet, FloodNet, FLAME, VisDrone, etc.).
- `cansat_seg_poc/outputs/`: todos los outputs y checkpoints de entrenamiento.
- `cansat_seg_poc/venv/`, `node_modules/`, `.pio/`, `dist_pi/`.
- `video_cansat/renders/`: frames intermedios; el MP4 final sí está en
  `video_cansat/output/`.
- Backups `entrega.bak_*`.

La lista de decisiones, métricas y limitaciones está en
`../RESUMEN-LA-BASE-CANSAT.md` y `../INFORME-IA-Y-ESTACION.md`.
