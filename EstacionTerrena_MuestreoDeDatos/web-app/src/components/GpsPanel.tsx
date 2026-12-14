/* GPS en vivo + mapa de trayectoria.
 *
 * Los valores actuales salen del último paquete RX (si trae fix) y caen al
 * último frame procesado. El mapa dibuja la traza de todos los frames con los
 * tiles offline y permite clickear un punto para seleccionar ese frame.
 *
 * Antes el mapa vivía en Análisis; ahora la posición es parte de "En vivo"
 * y la pestaña de imágenes queda para la evidencia y la IA. */
import { useMemo, type ReactNode } from 'react'
import { MapPin, Navigation, Satellite, Crosshair } from 'lucide-react'
import { Card } from '@/components/ui/card'
import { MapOffline } from '@/components/MapOffline'
import { useMission } from '@/store/mission'
import { displayAltitude } from '@/lib/altitude'
import { num } from '@/lib/format'
import type { LiveState } from '@/hooks/useLive'

const n = (v: unknown): number | null => {
  if (v === null || v === undefined || v === '') return null
  const x = Number(v)
  return Number.isNaN(x) ? null : x
}

function coord(v: unknown): number | null {
  const x = n(v)
  return x === null || !Number.isFinite(x) ? null : x
}

function hasFix(lat: number | null, lon: number | null): boolean {
  return lat !== null && lon !== null && (lat !== 0 || lon !== 0)
}

function GpsStat({
  icon, label, value, unit, sub, tone = 'text-foreground',
}: {
  icon: ReactNode
  label: string
  value: string
  unit?: string
  sub: string
  tone?: string
}) {
  return (
    <Card className="relative overflow-hidden border-border/60 bg-card/60 px-4 py-3.5">
      <span className="corners" />
      <div className="flex items-center justify-between gap-3">
        <span className="text-[9.5px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">{label}</span>
        <span className="text-muted-foreground/60">{icon}</span>
      </div>
      <div className={`mt-2 font-mono text-[21px] font-semibold leading-none tabular-nums ${tone}`}>
        {value}
        {unit && <span className="ml-1 text-[11px] font-normal text-muted-foreground">{unit}</span>}
      </div>
      <div className="mt-2 truncate font-mono text-[10px] text-muted-foreground/80">{sub}</div>
    </Card>
  )
}

export function GpsPanel({ live }: { live: LiveState }) {
  const frames = useMission(s => s.frames)
  const last = frames.length ? frames[frames.length - 1] : null
  const p0 = useMission(s => s.p0_hPa)
  const liveLat = useMemo(() => coord(live.data?.lat), [live.data?.lat])
  const liveLon = useMemo(() => coord(live.data?.lon), [live.data?.lon])
  const liveCoords = hasFix(liveLat, liveLon)
  const frameLat = coord(last?.lat)
  const frameLon = coord(last?.lon)
  const frameCoords = hasFix(frameLat, frameLon)
  const hasCoords = liveCoords || frameCoords
  const lat = liveCoords ? liveLat : frameLat
  const lon = liveCoords ? liveLon : frameLon
  // La Pi sabe si el TX tiene fix real (`gps_fix`). Si no hay ese dato,
  // caemos al heurístico de coordenadas distintas de 0/0.
  const piFix = live.pi?.uart?.gps_fix ?? live.data?.gps_fix ?? live.status?.gps_fix
  const knownFix = piFix === true || piFix === false ? piFix : null
  // Solo afirmamos "FIX REAL" cuando el firmware/Pi lo confirman. Si no hay
  // dato, coordenadas distintas de 0/0 NO alcanzan: el TX simula un perfil.
  const fix = knownFix === true
  const simulated = knownFix === false
  const src = knownFix === true
    ? 'GPS real (Pi)'
    : simulated
      ? 'perfil simulado'
      : liveCoords || frameCoords
        ? 'sin confirmar (posible simulado)'
        : 'sin fix GPS'
  const alt = displayAltitude({
    p_hpa: n(live.data?.p_hPa) ?? n(last?.p_hpa),
    alt_m: n(live.data?.alt_m) ?? n(last?.alt_m),
  }, p0)

  return (
    <section className="flex flex-col gap-4">
      <div className="mission-section-heading">
        <div>
          <span>03 / GPS y trayectoria</span>
          <h2>Posición del CanSat</h2>
        </div>
        <p>{simulated
          ? 'sin fix real · perfil simulado'
          : fix
            ? `fix ${src}`
            : hasCoords
              ? 'fix no confirmado · posible perfil simulado'
              : 'sin fix · lat/lon inválidas o en cero'}</p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <GpsStat
          icon={<MapPin className="size-4" />}
          label="Latitud"
          value={lat == null ? '—' : lat.toFixed(6)}
          unit="°"
          sub={fix ? `fuente: ${src}` : 'esperando coordenadas'}
          tone="text-[#7ee8b0]"
        />
        <GpsStat
          icon={<Navigation className="size-4" />}
          label="Longitud"
          value={lon == null ? '—' : lon.toFixed(6)}
          unit="°"
          sub={fix ? `fuente: ${src}` : 'esperando coordenadas'}
          tone="text-[#8bc8dc]"
        />
        <GpsStat
          icon={<Crosshair className="size-4" />}
          label="Altitud"
          value={num(alt, 1)}
          unit="m"
          sub="barométrica del último paquete/frame"
          tone="text-[#ffd08a]"
        />
        <GpsStat
          icon={<Satellite className="size-4" />}
          label="Estado GPS"
          value={knownFix === true ? 'FIX REAL' : knownFix === false ? 'SIMULADO' : 'SIN DATO'}
          sub={simulated
            ? 'el TX no tiene fix; coordenadas simuladas'
            : fix ? `actualizado por ${src}` : 'esperando confirmación de fix'}
          tone={fix ? 'text-[#3ddc84]' : 'text-[#ffb020]'}
        />
      </div>

      {simulated && (
        <div className="rounded-xl border border-[#ffb020]/35 bg-[#ffb020]/10 px-4 py-2.5 font-mono text-[10px] leading-relaxed text-[#ffd08a]">
          GPS sin fix real: el TX está enviando el perfil simulado declarado
          (lat/lon derivan linealmente con el tiempo). El mapa se muestra igual,
          pero no debe interpretarse como una posición GPS medida. Revisar antena,
          cielo abierto y conexión UART2 del ATGM336H.
        </div>
      )}

      <MapOffline variant="vivo" />

      <p className="rounded-xl border border-border/50 bg-muted/10 px-4 py-2.5 font-mono text-[10px] text-muted-foreground">
        Valores del último paquete RX; el mapa usa la traza de frames ya procesados.
        Si no hay tiles locales para la zona, cae al gráfico de dispersión GPS.
      </p>
    </section>
  )
}
