# La Base Cansat · video de despiece 3D

Proyecto de video técnico generado a partir de `../LaBaseCanSat.zip` (Solid Edge).
No modifica el firmware ni la estación terrena.

Cambios de esta versión:

- recubrimiento oscuro, como el CanSat real;
- Pi Zero W (no Zero 2 W);
- cámara AI, placa de distribución JST y tablero de step-up/encendido agregados
  como geometría representativa;
- zooms breves por sección y corrección del mamparo inferior;
- marca visible `La Base Cansat`.

## Flujo

1. `source/` contiene el ZIP extraído.
2. El ensamblaje se abrió con el visor local de Innerscene (no se subió el modelo)
   y se exportó a `export/cansat.glb`.
3. `scripts/build_scene.py` normaliza el modelo, corrige el mamparo de cámara,
   crea el estudio, la cámara, las luces y la animación, y guarda
   `cansat_scene.blend`.
4. `scripts/make_overlay.py` genera los rótulos y capítulos transparentes en
   `renders/overlays/`.
5. `scripts/render_animation.py` renderiza la secuencia 3D.
6. `scripts/encode_video.py` compone la secuencia 3D con los overlays y exporta
   el MP4 final.

## Corrección del mamparo

El ensamblaje original trae el mamparo de cámara guardado con su plano girado
90°: quedaba atravesando el cilindro en lugar de cerrar la base. En
`build_scene.py` se rota sobre su propio centro y se alinea con el fondo del
cuerpo. En el video se ve como una brida horizontal fina en la base.

## Render

- 1920 × 1080
- 30 fps
- 40 s
- EEVEE Next
- 8 muestras para el pase final
- MP4 H.264, `yuv420p`

## Comandos

```powershell
blender -b --python video_cansat/scripts/build_scene.py
python video_cansat/scripts/make_overlay.py
blender -b video_cansat/cansat_scene.blend --python video_cansat/scripts/render_animation.py -- C:\...\video_cansat\renders\final 1920 1080 8
python video_cansat/scripts/encode_video.py
```

## Archivos principales

- `cansat_scene.blend` — escena editable.
- `output/la_base_cansat_despiece_1080p.mp4` — video final.
- `scripts/` — generación reproducible.
- `renders/` — stills, overlays y frames intermedios.
