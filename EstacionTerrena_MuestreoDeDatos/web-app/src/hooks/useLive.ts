/* Poll de la consola de enlace en vivo (RX LoRa) cada 500 ms.
 *
 * La telemetría y el estado auxiliar (Pi / puerto serie) se piden por
 * separado: si la Pi no responde, su timeout no debe retrasar el paquete
 * LB135 que ya llegó por LoRa. Antes un Promise.all esperaba a fetchPiStatus
 * (~1,2 s) y la página parecía tener más delay del real.
 *
 * Una sola fuente compartida por toda la página: la cabecera, la tira del
 * enlace y la vista En vivo muestran el mismo paquete y la misma edad.
 */
import { useEffect, useSyncExternalStore } from 'react'
import { fetchLive, fetchLiveStatus, fetchPiStatus } from '@/lib/api'
import type { LiveData, LiveStatus, PiStatus } from '@/lib/types'

export interface LiveState {
  data: LiveData | null
  status: LiveStatus | null
  pi: PiStatus | null
  error: string | null
  loading: boolean
  lastPacketAt: number | null
}

const INICIAL: LiveState = {
  data: null,
  status: null,
  pi: null,
  error: null,
  loading: true,
  lastPacketAt: null,
}

let estado: LiveState = INICIAL
let oyentes = new Set<() => void>()
let temporizador: number | null = null
let controladorLive: AbortController | null = null
let controladorAux: AbortController | null = null
let suscriptores = 0
let intervaloMs = 500

function actualizar(cambio: (previo: LiveState) => LiveState): void {
  estado = cambio(estado)
  oyentes.forEach(oyente => oyente())
}

function suscribir(oyente: () => void): () => void {
  oyentes.add(oyente)
  return () => { oyentes.delete(oyente) }
}

function leer(): LiveState {
  return estado
}

async function cargarLive(): Promise<void> {
  if (controladorLive) return
  const ctrl = new AbortController()
  controladorLive = ctrl
  try {
    const telemetry = await fetchLive(ctrl.signal)
    if (ctrl.signal.aborted) return

    if (telemetry.ok && telemetry.data) {
      const next = telemetry.data
      // La consola expone age_s desde el último LB135. Es imprescindible:
      // al abrir la página, el backend puede conservar un paquete viejo y
      // no hay que pintarlo como si fuera telemetría recién recibida.
      const rawAge = next.age_s ?? estado.status?.age_s
      const ageS = rawAge === null || rawAge === undefined ? NaN : Number(rawAge)
      actualizar(prev => ({
        ...prev,
        data: next,
        error: null,
        loading: false,
        lastPacketAt: Number.isFinite(ageS)
          ? Date.now() - Math.max(0, ageS) * 1000
          : (next.pkt !== prev.data?.pkt ? Date.now() : prev.lastPacketAt),
      }))
    } else {
      actualizar(prev => ({
        ...prev,
        error: telemetry.error || 'sin datos de enlace',
        loading: false,
      }))
    }
  } catch (error) {
    if (ctrl.signal.aborted || (error as Error).name === 'AbortError') return
    actualizar(prev => ({
      ...prev,
      error: 'sin conexión con la consola de enlace',
      loading: false,
    }))
  } finally {
    if (controladorLive === ctrl) controladorLive = null
  }
}

function cargarAuxiliar(): void {
  if (controladorAux) return
  const ctrl = new AbortController()
  controladorAux = ctrl
  void Promise.all([
    fetchLiveStatus(ctrl.signal).catch(() => null),
    fetchPiStatus(ctrl.signal).catch(() => null),
  ]).then(([status, pi]) => {
    if (ctrl.signal.aborted) return
    if (!status && !pi) return
    actualizar(prev => ({
      ...prev,
      status: status ?? prev.status,
      pi: pi ?? prev.pi,
    }))
  }).finally(() => {
    if (controladorAux === ctrl) controladorAux = null
  })
}

async function cargar(): Promise<void> {
  await cargarLive()
  cargarAuxiliar()
}

function alVolver(): void {
  if (!document.hidden) void cargar()
}

function iniciar(ms: number): void {
  suscriptores += 1
  if (suscriptores > 1) return
  if (temporizador !== null) return
  intervaloMs = ms
  void cargar()
  temporizador = window.setInterval(() => {
    if (!document.hidden) void cargar()
  }, intervaloMs)
  document.addEventListener('visibilitychange', alVolver)
}

function detener(): void {
  suscriptores = Math.max(0, suscriptores - 1)
  if (suscriptores > 0) return
  if (temporizador !== null) {
    window.clearInterval(temporizador)
    temporizador = null
  }
  document.removeEventListener('visibilitychange', alVolver)
  controladorLive?.abort()
  controladorAux?.abort()
  controladorLive = null
  controladorAux = null
}

export function useLive(intervalMs = 500): LiveState {
  const snapshot = useSyncExternalStore(suscribir, leer, leer)

  useEffect(() => {
    iniciar(intervalMs)
    return () => detener()
  }, [intervalMs])

  return snapshot
}
