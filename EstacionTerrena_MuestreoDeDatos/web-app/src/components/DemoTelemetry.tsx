/* Telemetría de ejemplo para entender la evolución del vuelo.
 *
 * Es una simulación local: no lee /api/live ni toca el store de la misión.
 * El ciclo muestra cuatro momentos cada 3 s:
 *   normal en tierra → RSSI bajo/temperatura alta → apogeo → impacto.
 * Los valores tienen un jitter suave cada 500 ms para que no parezcan una
 * foto fija. No debe usarse como evidencia de la misión. */
import { useEffect, useState } from 'react'
import { motion } from 'motion/react'
import { Activity, Gauge, MapPin, MountainSnow, Radio, Thermometer } from 'lucide-react'
import { Card } from '@/components/ui/card'
import { num } from '@/lib/format'

const STEP_MS = 3000
const JITTER_MS = 500

interface DemoStep {
  id: string
  phase: string
  short: string
  detail: string
  rssi: number
  temp: number
  pressure: number
  altitude: number
  accel: number
  color: string
}

const STEPS: DemoStep[] = [
  {
    id: 'normal',
    phase: 'NORMAL',
    short: 'Normal',
    detail: 'Equipo en tierra, enlace estable y todos los sensores respondiendo.',
    rssi: -58,
    temp: 31,
    pressure: 700,
    altitude: 0,
    accel: 9.8,
    color: '#3ddc84',
  },
  {
    id: 'rssi-bajo',
    phase: 'RSSI BAJO',
    short: 'RSSI bajo',
    detail: 'Misma posición, pero el enlace cae y la temperatura sube.',
    rssi: -86,
    temp: 35,
    pressure: 700,
    altitude: 0,
    accel: 9.8,
    color: '#ffb020',
  },
  {
    id: 'apogeo',
    phase: 'APOGEO',
    short: 'Apogeo',
    detail: 'Mayor altitud y presión por debajo de la base de 700 hPa.',
    rssi: -70,
    temp: 27.5,
    pressure: 666,
    altitude: 420,
    accel: 0.7,
    color: '#3f8fd1',
  },
  {
    id: 'impacto',
    phase: 'IMPACTO',
    short: 'Caída / impacto',
    detail: 'Sin paracaídas: los valores cambian recién cuando toca el suelo.',
    rssi: -96,
    temp: 34,
    pressure: 700,
    altitude: 0,
    accel: 48,
    color: '#ff4d5e',
  },
]

function jitter(base: number, amplitude: number, phase: number, tick: number): number {
  return base
    + Math.sin((tick + phase) * 1.37) * amplitude
    + Math.cos((tick * 0.57 + phase) * 2.11) * amplitude * 0.35
}

function Metric({
  icon: Icon, label, value, unit, sub, tone = 'text-foreground',
}: {
  icon: typeof Radio
  label: string
  value: string
  unit?: string
  sub: string
  tone?: string
}) {
  return (
    <div className="rounded-lg border border-border/45 bg-background/35 px-3 py-2.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[9.5px] font-semibold uppercase tracking-[0.13em] text-muted-foreground">{label}</span>
        <Icon className="size-3.5 text-muted-foreground/55" strokeWidth={1.7} />
      </div>
      <div className="mt-1.5 flex items-baseline gap-1">
        <span className={`font-mono text-[19px] font-semibold leading-none tabular-nums ${tone}`}>{value}</span>
        {unit ? <span className="font-mono text-[10px] text-muted-foreground">{unit}</span> : null}
      </div>
      <div className="mt-1.5 truncate font-mono text-[9.5px] text-muted-foreground/80">{sub}</div>
    </div>
  )
}

export function DemoTelemetry() {
  const [step, setStep] = useState(0)
  const [tick, setTick] = useState(0)

  useEffect(() => {
    const stepTimer = window.setInterval(() => {
      setStep(current => (current + 1) % STEPS.length)
    }, STEP_MS)
    const jitterTimer = window.setInterval(() => {
      setTick(current => current + 1)
    }, JITTER_MS)
    return () => {
      window.clearInterval(stepTimer)
      window.clearInterval(jitterTimer)
    }
  }, [])

  const current = STEPS[step]
  const rssi = jitter(current.rssi, 1.1, 1, tick)
  const temp = jitter(current.temp, 0.16, 2, tick)
  const pressure = jitter(current.pressure, 0.25, 3, tick)
  const altitude = Math.max(0, jitter(current.altitude, 1.6, 4, tick))
  const accel = Math.max(0, jitter(current.accel, current.accel > 20 ? 2.4 : 0.12, 5, tick))
  const lat = -31.5262 + jitter(0, 0.000015, 6, tick)
  const lon = -64.4630 + jitter(0, 0.000015, 7, tick)

  const rssiTone = rssi <= -80 ? 'text-[#ff4d5e]' : rssi <= -70 ? 'text-[#ffb020]' : 'text-[#3ddc84]'
  const tempTone = temp >= 34 ? 'text-[#ffb020]' : 'text-foreground'
  const accelTone = accel > 20 ? 'text-[#ff4d5e]' : 'text-foreground'

  return (
    <Card className="relative gap-0 overflow-hidden border-[#ffb020]/25 bg-card/60 py-0">
      <span className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-[#ffb020]/80 to-transparent" />
      <div className="flex flex-col gap-3 border-b border-border/50 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 items-center gap-3">
          <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-[#ffb020]/40 bg-[#ffb020]/10 px-2.5 py-1 font-mono text-[9.5px] font-semibold uppercase tracking-[0.16em] text-[#ffb020]">
            <span className="size-1.5 animate-pulse rounded-full bg-[#ffb020]" />
            Simulación
          </span>
          <div className="min-w-0">
            <h3 className="truncate text-[13px] font-semibold text-foreground">Evolución de telemetría</h3>
            <p className="truncate text-[10.5px] text-muted-foreground">Ciclo automático · un estado cada 3 s</p>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2 font-mono text-[10px] text-muted-foreground">
          <span className="size-1.5 rounded-full" style={{ background: current.color }} />
          <span style={{ color: current.color }}>{current.phase}</span>
          <span className="text-muted-foreground/40">·</span>
          <span>{step + 1}/{STEPS.length}</span>
        </div>
      </div>

      <div className="h-0.5 bg-border/30">
        <motion.div
          key={step}
          className="h-full"
          style={{ background: current.color }}
          initial={{ width: '0%' }}
          animate={{ width: '100%' }}
          transition={{ duration: STEP_MS / 1000, ease: 'linear' }}
        />
      </div>

      <div className="grid gap-1.5 border-b border-border/50 px-4 py-2.5 sm:grid-cols-2 lg:grid-cols-4">
        {STEPS.map((s, i) => {
          const active = i === step
          return (
            <div
              key={s.id}
              className={`flex min-w-0 items-center gap-2 rounded-md border px-2.5 py-1.5 transition-colors ${
                active ? 'border-foreground/20 bg-muted/35' : 'border-transparent bg-transparent'
              }`}
            >
              <span
                className="grid size-4 shrink-0 place-items-center rounded-full font-mono text-[8.5px]"
                style={active
                  ? { background: `${s.color}22`, color: s.color, border: `1px solid ${s.color}66` }
                  : { color: 'var(--muted-foreground)', border: '1px solid var(--border)' }}
              >
                {i + 1}
              </span>
              <span className={`truncate text-[10px] ${active ? 'text-foreground' : 'text-muted-foreground/70'}`}>
                {s.short}
              </span>
            </div>
          )
        })}
      </div>

      <div className="grid gap-2 p-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-6">
        <Metric
          icon={Radio}
          label="RSSI"
          value={num(rssi, 0)}
          unit="dBm"
          sub={rssi <= -80 ? 'enlace débil' : rssi <= -70 ? 'enlace marginal' : 'enlace normal'}
          tone={rssiTone}
        />
        <Metric
          icon={Thermometer}
          label="Temperatura"
          value={num(temp, 1)}
          unit="°C"
          sub={temp >= 34 ? 'temperatura elevada' : 'sensor BME280'}
          tone={tempTone}
        />
        <Metric
          icon={Gauge}
          label="Presión"
          value={num(pressure, 1)}
          unit="hPa"
          sub={current.id === 'apogeo' ? 'base 700 · presión menor' : 'base 700 hPa'}
          tone="text-[#a9b8c8]"
        />
        <Metric
          icon={MountainSnow}
          label="Altitud"
          value={num(altitude, 0)}
          unit="m"
          sub={current.id === 'apogeo' ? 'apogeo del perfil' : 'referencia de tierra'}
          tone="text-[#7dd3fc]"
        />
        <Metric
          icon={MapPin}
          label="GPS"
          value="FIX"
          sub={`${num(lat, 5)}, ${num(lon, 5)}`}
          tone="text-[#3ddc84]"
        />
        <Metric
          icon={Activity}
          label="Aceleración"
          value={num(accel, 1)}
          unit="m/s²"
          sub={`${num(accel / 9.80665, 1)} g · MPU6050`}
          tone={accelTone}
        />
      </div>

      <div className="flex flex-col gap-1 border-t border-border/50 px-4 py-2.5 text-[10px] text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
        <span className="text-foreground/75">{current.detail}</span>
        <span className="font-mono text-muted-foreground/70">Datos sintéticos · no son telemetría de la misión</span>
      </div>
    </Card>
  )
}
