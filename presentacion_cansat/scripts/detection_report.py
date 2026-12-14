"""Annotate the external aerial photo with the project's VisDrone detector.

This only re-draws detections; it does not invent detections. The model is the
same YOLOv8n VisDrone checkpoint used by mission_pipeline.py.
"""
from pathlib import Path
import json
import sys

import cv2
from ultralytics import YOLO

ROOT = Path(r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT")
IMAGE = ROOT / "IMAGEN_ANALISIS_IA.jpeg"
MODEL = ROOT / "cansat_seg_poc" / "models" / "yolov8n_visdrone.pt"
OUT = ROOT / "presentacion_cansat" / "analisis_ia"
OUT.mkdir(parents=True, exist_ok=True)

PERSON = ("pedestrian", "people")
VEHICLE = ("bicycle", "car", "van", "truck", "tricycle", "awning-tricycle", "bus")


def ids_for(names, wanted):
    lower = {str(v).lower(): k for k, v in names.items()}
    return {lower[w] for w in wanted if w in lower}


def draw(img, results, names, person_ids, veh_ids, conf, label):
    people = vehicles = 0
    detections = []
    # Draw on a 1920-wide canvas so labels are legible in a presentation.
    scale = 1920 / img.shape[1]
    canvas = cv2.resize(img, (1920, int(img.shape[0] * scale)), interpolation=cv2.INTER_AREA)
    for box in results[0].boxes:
        cls = int(box.cls[0])
        cf = float(box.conf[0])
        if cls not in person_ids and cls not in veh_ids:
            continue
        if cls in person_ids:
            people += 1
            color = (70, 230, 130)       # green
            kind = "persona"
        else:
            vehicles += 1
            color = (40, 170, 255)       # amber/blue
            kind = "vehiculo"
        x1, y1, x2, y2 = (int(v * scale) for v in box.xyxy[0].tolist())
        detections.append({"tipo": kind, "clase": names.get(cls, str(cls)), "conf": round(cf, 4), "xyxy": [x1, y1, x2, y2]})
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
        text = f"{kind} {cf:.2f}"
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.52, 2)
        ty = max(th + 4, y1 - 4)
        cv2.rectangle(canvas, (x1, ty - th - 4), (x1 + tw + 6, ty + 2), (8, 12, 18), -1)
        cv2.putText(canvas, text, (x1 + 3, ty - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.52, color, 2, cv2.LINE_AA)
    # Header.
    cv2.rectangle(canvas, (0, 0), (canvas.shape[1], 72), (7, 12, 20), -1)
    cv2.putText(canvas, label, (28, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (235, 242, 250), 2, cv2.LINE_AA)
    cv2.putText(canvas, f"YOLOv8n VisDrone  |  conf {conf:.2f}  |  imgsz 1280  |  {people} personas  |  {vehicles} vehiculos",
                (28, 57), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (150, 170, 190), 1, cv2.LINE_AA)
    return canvas, people, vehicles, detections


def main():
    if not IMAGE.is_file():
        raise SystemExit(f"No existe {IMAGE}")
    if not MODEL.is_file():
        raise SystemExit(f"No existe {MODEL}")
    model = YOLO(str(MODEL))
    names = getattr(model, "names", {}) or {}
    person_ids = ids_for(names, PERSON)
    veh_ids = ids_for(names, VEHICLE)
    img = cv2.imread(str(IMAGE))
    if img is None:
        raise SystemExit("No se pudo leer la imagen")

    report = {"imagen": IMAGE.name, "modelo": MODEL.name, "persona_ids": sorted(person_ids),
              "vehiculo_ids": sorted(veh_ids), "runs": []}
    for conf in (0.20, 0.35):
        results = model.predict(img, conf=conf, imgsz=1280, verbose=False)
        canvas, people, vehicles, detections = draw(img, results, names, person_ids, veh_ids, conf,
                                                     "ANÁLISIS IA · IMAGEN AÉREA EXTERNA")
        out = OUT / f"deteccion_conf_{int(conf*100):03d}.jpg"
        cv2.imwrite(str(out), canvas, [cv2.IMWRITE_JPEG_QUALITY, 92])
        report["runs"].append({"conf": conf, "imgsz": 1280, "personas": people,
                               "vehiculos": vehicles, "detecciones": detections,
                               "salida": str(out.name)})
        print(f"conf {conf:.2f}: {people} personas, {vehicles} vehículos -> {out}")
    (OUT / "deteccion.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("JSON:", OUT / "deteccion.json")


if __name__ == "__main__":
    main()
