/* Capa de red: misma API de web_server.py, sin cambios. */
import type { ConsultaResult, GalleryPayload, GradcamModelo, GradcamResult, LiveStatus, LiveTelemetryResponse, MissionPayload, PiStatus, SamplesPayload } from './types'

export async function fetchMission(signal?: AbortSignal): Promise<MissionPayload> {
  const res = await fetch('/api/mission', { cache: 'no-store', signal })
  if (!res.ok) throw new Error('HTTP ' + res.status)
  return (await res.json()) as MissionPayload
}

/** Última telemetría cruda de la consola de enlace (RX LoRa). */
export async function fetchLive(signal?: AbortSignal): Promise<LiveTelemetryResponse> {
  const res = await fetch('/api/live?t=' + Date.now(), { cache: 'no-store', signal })
  if (!res.ok) throw new Error('HTTP ' + res.status)
  return (await res.json()) as LiveTelemetryResponse
}

/** Estado del puerto serie / enlace de la consola en vivo. */
export async function fetchLiveStatus(signal?: AbortSignal): Promise<LiveStatus> {
  const res = await fetch('/api/live/status?t=' + Date.now(), { cache: 'no-store', signal })
  if (!res.ok) throw new Error('HTTP ' + res.status)
  return (await res.json()) as LiveStatus
}

/** Envía un comando al RX (USB) que lo repite por LoRa al TX. */
export async function sendLiveCommand(command: string): Promise<{
  ok: boolean
  command?: string
  detail?: string
  error?: string
}> {
  const res = await fetch('/api/live/command', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ command }),
  })
  const body = await res.json().catch(() => ({})) as {
    ok?: boolean; command?: string; detail?: string; error?: string
  }
  if (!res.ok || !body.ok) {
    throw new Error(body.error || `HTTP ${res.status}`)
  }
  return { ok: true, ...body }
}

/** Estado de la Pi (batería real por UART y fix GPS). */
export async function fetchPiStatus(signal?: AbortSignal): Promise<PiStatus> {
  const res = await fetch('/api/pi/status?t=' + Date.now(), { cache: 'no-store', signal })
  if (!res.ok) throw new Error('HTTP ' + res.status)
  return (await res.json()) as PiStatus
}

/** Galería de validación de las IAs (imágenes del repo de vuelo). */
export async function fetchGallery(signal?: AbortSignal): Promise<GalleryPayload> {
  const res = await fetch('/api/ai-gallery', { cache: 'no-store', signal })
  if (!res.ok) throw new Error('HTTP ' + res.status)
  return (await res.json()) as GalleryPayload
}

/** Campos por frame que sólo viven en el JSONL (incertidumbre, tiempos, nodata)
 *  + agregados del panel de Muestreo. */
export async function fetchSamples(signal?: AbortSignal): Promise<SamplesPayload> {
  const res = await fetch('/api/samples', { cache: 'no-store', signal })
  if (!res.ok) throw new Error('HTTP ' + res.status)
  return (await res.json()) as SamplesPayload
}

/** Consulta Terrestre simbólica. `zona` es un polígono [[lon,lat],…] opcional. */
export async function fetchConsulta(
  q: string,
  zona?: [number, number][] | null,
  signal?: AbortSignal,
): Promise<ConsultaResult> {
  const params = new URLSearchParams({ q })
  if (zona && zona.length >= 3) params.set('poly', JSON.stringify(zona))
  const res = await fetch('/api/consulta?' + params.toString(), { cache: 'no-store', signal })
  if (!res.ok) throw new Error('HTTP ' + res.status)
  return (await res.json()) as ConsultaResult
}

/** Grad-CAM: qué regiones del frame justifican el daño predicho.
 *  Devuelve el JSON incluso en 404 (error claro si falta torch/checkpoint). */
export async function fetchGradcam(
  src: string,
  modelo: GradcamModelo,
  signal?: AbortSignal,
): Promise<GradcamResult> {
  const params = new URLSearchParams({ src, modelo })
  const res = await fetch('/api/gradcam?' + params.toString(), { cache: 'no-store', signal })
  return (await res.json()) as GradcamResult
}

/** Ruta relativa del proyecto -> URL del proxy de imágenes del servidor. */
export const imgURL = (rel: string | null | undefined): string | null =>
  rel ? '/img/' + String(rel).split('/').map(encodeURIComponent).join('/') : null

/* ── Calibración: presión de referencia al nivel del mar (hPa) ── */

export async function fetchP0hPa(): Promise<number> {
  const res = await fetch('/api/p0_hPa', { cache: 'no-store' })
  if (!res.ok) throw new Error(`HTTP ${res.status} leyendo p0_hPa`)
  const body = (await res.json()) as { p0_hPa: number }
  return body.p0_hPa
}

export async function updateP0hPa(val: number): Promise<void> {
  const res = await fetch('/api/p0_hPa', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ p0_hPa: val }),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status} actualizando p0_hPa`)
}

