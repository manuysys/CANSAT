/* Contrato de datos de la misión (solo lectura), tipado para el frontend. */

import type { Summary } from './summarySchema'

export type { Alerta, Summary, SummaryArchivos } from './summarySchema'

export type SamplePri = 'HIGH' | 'MEDIUM' | 'LOW'
/* Buckets que la UI ofrece como TABS del detalle (subconjunto de FrameFiles).
 * ⚠ No es lo mismo que FrameFiles: `full_res` y `thumb` existen en el contrato
 *   y en el servidor pero no se muestran como tabs (serían 6 tabs). Si algún
 *   día se quieren ofrecer, ampliar acá Y en vocab.ts IMG_TABS, y actualizar
 *   smoke-v4.mjs (hoy espera 4 tabs en cap_0000 y 2 en cap_0001). */
export type ImgKey = 'vis' | 'ens_seg' | 'enhanced' | 'high_res'
export type ViewId = 'vivo' | 'vuelo' | 'post' | 'informe' | 'validacion'
export type SortKey = 't_s' | 'alt_m' | 'danado_pct' | 'sample_score'

export interface FrameFiles {
  vis: string | null
  high_res: string | null
  full_res: string | null
  thumb: string | null
  ens_seg: string | null
  enhanced: string | null
  /* Contrato v3: máscaras de clase por frame (Consulta Terrestre). */
  masks_terreno: string | null
  masks_dano2: string | null
  masks_flood: string | null
  masks_vias: string | null
}

export interface Frame {
  t_s: number | null
  alt_m: number | null
  p_hpa: number | null
  temp_c: number | null
  veg: number | null
  bui: number | null
  wat: number | null
  bare: number | null
  oth: number | null
  dom: number | string | null
  usi: number | null
  ndvi: number | null
  verdict: string | null
  people: number | null
  vehicles: number | null
  danado_pct: number | null
  aff_m2: number | null
  diag: string | null
  alert: number | null
  sharp: number | null
  src: string
  sample_pri: SamplePri | string | null
  sample_score: number | null
  /* Evidencias asociadas al frame (las completa el server con el contrato v3). */
  files?: FrameFiles | null
  /* Índice original en la telemetría (se completa al aplicar el payload). */
  _idx?: number | null
  /* Extensiones DPD */
  lat?: number | null
  lon?: number | null
  hum_pct?: number | null
  area_m2?: number | null
  personas_afectadas?: number | null
  perdidas_est?: number | null
  /* F3: fuego/humo */
  fire_pct?: number | null
  smoke_pct?: number | null
  /* Estrés ambiental: bruma por imagen + calor por sensores */
  haze_pct?: number | null
  humidex?: number | null
  stress_idx?: number | null
  /* Severidad: fracción de colapso medida (null = supuesto) */
  colapso_pct?: number | null
  /* Euler (roll/pitch/yaw en grados) del MPU6050 integrado. */
  euler?: { roll: number | null; pitch: number | null; yaw: number | null } | null
  /* MPU6050 crudo: giro (°/s) y altitud propia del sensor, cuando el
     firmware los incluye en el CSV. */
  gx?: number | null
  gy?: number | null
  gz?: number | null
  alt_mpu6050?: number | null
  /* Último evento de vuelo incluido por el firmware (apogeo, etc.). */
  evento?: string | null
}

/** Un frame del JSONL: campos que no están en el CSV. */
export interface SampleExtra {
  uncert?: number | null
  ms_seg?: number | null
  ms_dmg?: number | null
  ms_total?: number | null
  nodata_pct?: number | null
  danado2_edif_pct?: number | null
  sharp_ok?: boolean | null
  area_m2?: number | null
  supuestos?: Record<string, number> | null
  /* Contrato v3: trazabilidad de fuentes y modelos por frame */
  colapso_fuente?: string | null
  pop_fuente?: string | null
  ocupacion_fuente?: string | null
  /* U4: densidad poblacional del frame (WorldPop por GPS o supuesto) */
  pop_density?: number | null
  /* U3: último evento de vuelo visto por el MPU6050 (despegue/aterrizaje) */
  evento_vuelo?: string | null
  tipo_desastre?: string | null
  tipo_conf?: number | null
  /* Política fire_only_v1: solo incendio confirmado es predicción válida */
  tipo_estado?: string | null
  tipo_politica?: string | null
  tipo_top1_crudo?: string | null
  tipo_top1_conf_cruda?: number | null
  tipo_umbral_incendio?: number | null
  tipo_es_confiable?: boolean | null
  tipo_modelo_hash?: string | null
  tipo_notas?: string | null
  /* OOD/drift: proxy de fuera-de-distribución por frame (cansat/ood.py). */
  ood_score?: number | null
  ood_flag?: boolean | null
  model_ids?: Record<string, string> | null
  quant?: string | null
}

export interface SamplesResumen {
  n_frames?: number
  ms_total_mediana?: number | null
  ms_total_p95?: number | null
  uncert_p50?: number | null
  uncert_p95?: number | null
  nodata_p95?: number | null
  prioridad?: Record<string, number>
  n_borrosos?: number
}

export interface SamplesPayload {
  ok: boolean
  samples: Record<string, SampleExtra>
  resumen: SamplesResumen
}

export interface MissionPayload {
  ok: boolean
  n_frames: number
  frames: Frame[]
  summary: Summary | null
  assets: { corridor_map: string | null }
  buckets: Record<string, boolean>
  /* Calibración altimétrica: presión al nivel del mar (hPa) usada por
     pressure_to_altitude(). Valor enviado por el servidor + override de UI. */
  p0_hPa?: number | null
}

/* ── Consulta Terrestre (motor simbólico del repo de vuelo) ─────────────── */

export interface ConsultaFrame {
  src: string
  valor: number
  unidad: string
  area_frame_m2?: number
  lat?: number | null
  lon?: number | null
  /* Polígonos [ [ [lon, lat], … ], … ] del resultado en ese frame. */
  poligonos?: number[][][]
  /* Posiciones de personas [[lon, lat], …] (punto de apoyo del bbox). */
  personas_geo?: number[][]
  areas_m2?: Array<number | undefined>
}

export type ConsultaTotal =
  | number
  | { fraccion?: number; longitud_a_m?: number; longitud_afectada_m?: number }
  | { min_m?: number | null; media_m?: number | null }
  | { frames_con_presencia?: number; de?: number }

/* Grad-CAM: explicabilidad del modelo de daño para un frame. */
export type GradcamModelo = 'dano2' | 'dano'

export interface GradcamResult {
  ok: boolean
  src?: string
  modelo?: string
  cached?: boolean
  url?: string
  fuente?: string
  clase?: number | null
  ms?: number
  generado?: string
  error?: string
  detalle?: string
}

export interface ConsultaResult {
  ok?: boolean
  consulta_espacial?: boolean
  consulta: string
  soportada: boolean
  plantilla?: string
  operacion?: string
  unidades?: string
  total?: ConsultaTotal
  n_frames?: number
  por_frame?: ConsultaFrame[]
  motivo?: string
  sugerencias?: string[]
  georref?: string | null
  limitaciones?: string[]
  region_declarada?: boolean
  fuente_personas?: string
  nota_personas?: string
  error?: string
}

/* Consola de enlace en vivo (pi/web_telemetry.py vía /api/live). */

export interface LiveEuler {
  roll?: number | null
  pitch?: number | null
  yaw?: number | null
}

export interface LiveData {
  n?: number
  pkt?: number
  t_s?: number | null
  alt_m?: number | null
  p_hPa?: number | null
  temp_C?: number | null
  hum_pct?: number | null
  lat?: number | null
  lon?: number | null
  rssi?: number | null
  snr?: number | null
  vbat?: number | null
  /* Fuente de energía declarada por el firmware: "usb" evita mostrar una
     batería falsa; "battery" habilita el voltaje. */
  vbat_src?: string | null
  /* Fase de vuelo declarada (pre/ascenso/descenso/aterrizado). */
  fase?: string | null
  /* Modo y estado de preparación declarados por el TX por LoRa. */
  modo?: string | null
  preparado?: number | null
  preheat?: number | null
  listo?: number | null
  /* 1 = GPS/BME/MPU inicializados y detector armado. */
  sensores?: number | null
  /* 1 = carga/Pi encendidos; 0 = apagado por timeout o comando. */
  power?: number | null
  /* 1 = switch de 5 V de la Pi encendido; 0 = apagado. */
  pi_power?: number | null
  /* Antigüedad del último paquete LB135 según la consola de enlace. */
  age_s?: number | null
  gx?: number | null
  gy?: number | null
  gz?: number | null
  euler?: LiveEuler | string | null
  gps_fix?: boolean | null
  personas?: number | null
  vehiculos?: number | null
  vcode?: number | string | null
  alert?: number | null
  danado_pct?: number | null
  checksum_ok?: boolean | null
  rx_wall?: string | null
}

export interface LiveEvent {
  evento: string
  t_ms?: number | null
  rx_wall?: string | null
}

export interface LiveStatus {
  ok: boolean
  port?: string
  baud?: number
  connected?: boolean
  error?: string | null
  has_data?: boolean
  pkt?: number | null
  rssi?: number | null
  snr?: number | null
  vbat?: number | null
  vbat_src?: string | null
  fase?: string | null
  modo?: string | null
  preparado?: number | null
  preheat?: number | null
  listo?: number | null
  sensores?: number | null
  power?: number | null
  pi_power?: number | null
  /* Último ACK y su antigüedad: confirman el comando, no sólo que se envió. */
  ack?: string | null
  ack_n?: number | null
  ack_age_s?: number | null
  /* Antigüedad del último LB135; null si todavía no hay paquetes. */
  age_s?: number | null
  gps_fix?: boolean | null
  count?: number
  lineas?: number
  evento?: LiveEvent | null
}

export interface LiveTelemetryResponse {
  ok: boolean
  data?: LiveData | null
  error?: string
}

/** Estado del listener UART de la Pi (servidor_vivo.py /status). */
export interface PiUartStatus {
  vbat_v?: number | null
  /* "usb" | "battery" | "unknown"; null si el firmware no lo declara. */
  vbat_src?: string | null
  /* Fase de vuelo declarada por el firmware. */
  fase?: string | null
  gps_fix?: boolean | null
  gps_n?: number | null
  evento?: string | null
  evento_ms?: number | null
  gx?: number | null
  gy?: number | null
  gz?: number | null
  euler?: LiveEuler | string | null
  rx_wall?: string | null
}

export interface PiStatus {
  ok: boolean
  error?: string
  dir?: string
  n_frames?: number
  uart?: PiUartStatus | null
}

export interface GalleryItem {
  src: string
  titulo: string
  categoria: string
  descripcion: string
}

export interface GalleryPayload {
  ok: boolean
  items: GalleryItem[]
}
