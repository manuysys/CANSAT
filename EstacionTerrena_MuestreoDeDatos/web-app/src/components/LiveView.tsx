/* Vista "En vivo": el 3D del CanSat, la tira del enlace RX y la telemetría
 * del descenso en tarjetas y gráficos.
 *
 * Las fotos y todo el análisis de imagen/IA viven en la pestaña Análisis.
 * El 3D sigue los frames de outputs/mission (pull de la Pi); la tira sigue el
 * último paquete crudo del RX LoRa (proxy /api/live). Son dos ritmos distintos
 * a propósito: la IA puede tardar ~6 s/frame y el enlace llega a 1 Hz. */
import { lazy, Suspense } from 'react'
import { Radio, Satellite } from 'lucide-react'
import { SensorsPanel } from '@/components/SensorsPanel'
import { GpsPanel } from '@/components/GpsPanel'
import { FlightModeControl } from '@/components/FlightModeControl'
import { LiveRail } from '@/components/LiveRail'
import { useLive } from '@/hooks/useLive'
import { liveMissionPhase } from '@/lib/missionState'

const DescentScene = lazy(() =>
  import('@/components/scene/DescentScene').then(m => ({ default: m.DescentScene })),
)

function SceneFallback() {
  return (
    <div className="flex h-[360px] animate-pulse flex-col overflow-hidden rounded-xl border border-border/60 bg-card/40 md:h-[440px]">
      <div className="border-b border-border/50 px-5 py-2.5">
        <div className="h-3 w-48 rounded bg-muted/40" />
      </div>
      <div className="grid flex-1 place-items-center font-mono text-[10.5px] text-muted-foreground/60">
        cargando motor 3d…
      </div>
    </div>
  )
}

export function LiveView() {
  const live = useLive()
  const ageS = live.lastPacketAt === null
    ? null
    : Math.max(0, (Date.now() - live.lastPacketAt) / 1000)
  const fresh = ageS !== null && ageS <= 5
  const phase = fresh
    ? liveMissionPhase(live.data?.fase ?? live.status?.fase ?? live.pi?.uart?.fase ?? null)
    : null
  // El encabezado también es guía visual: si no hay paquetes recientes no se
  // afirma "descenso" ni se reutiliza el estado de la misión anterior.
  const title = !fresh
    ? 'Esperando telemetría'
    : phase?.id === 'pre'
      ? 'CanSat en pre-vuelo'
      : phase?.id === 'ascenso'
        ? 'CanSat en ascenso'
        : phase?.id === 'descenso'
          ? 'CanSat en descenso'
          : phase?.id === 'aterrizado'
            ? 'CanSat aterrizado'
            : 'CanSat en vuelo'
  const detail = !fresh
    ? 'sin paquetes recientes del RX LoRa · revisá la consola de enlace y la alimentación de la TX'
    : phase?.id === 'pre'
      ? 'pre-vuelo · enlace RX LoRa a 1 Hz · sensores y cámara en espera'
      : `${phase?.label ?? 'vuelo'} · 3D y sensores del enlace RX LoRa a 1 Hz`

  return (
    <div className="live-page mission-page flex flex-col gap-5">
      <div className="mission-section-heading">
        <div><span>01 / en vivo</span><h2>{title}</h2></div>
        <p>{detail}</p>
      </div>

      <FlightModeControl />

      <LiveRail state={live} />

      <Suspense fallback={<SceneFallback />}>
        <DescentScene telemetry={live} />
      </Suspense>

      <SensorsPanel live={live} />

      <GpsPanel live={live} />

      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 rounded-xl border border-border/50 bg-muted/10 px-4 py-2.5 font-mono text-[10px] text-muted-foreground">
        <span className="flex items-center gap-1.5"><Satellite className="size-3 text-[#3ddc84]" /> 3D y frames: pull de la Pi cada 3 s</span>
        <span className="flex items-center gap-1.5"><Radio className="size-3 text-[#3ddc84]" /> enlace: RX directo, 1 Hz</span>
        <span className="text-muted-foreground/60">Fotos y análisis de IA: pestaña Análisis.</span>
      </div>
    </div>
  )
}
