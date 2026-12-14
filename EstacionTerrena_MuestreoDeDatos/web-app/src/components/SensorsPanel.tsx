/* Panel de sensores a bordo: lo que realmente transmite el CanSat.
 *
 * Los valores actuales salen del enlace RX (si está activo) y caen al último
 * frame del pipeline. Los históricos se arman con los frames procesados:
 * temperatura, humedad y presión. El MPU6050 se muestra como instrumento de
 * actitud (horizonte artificial + rumbo) y barras de velocidad angular, que se
 * leen mucho mejor que tres líneas de Euler.
 *
 * La altitud, el apogeo, la velocidad vertical y el QNH quedan en una tira
 * compacta al final: son contexto de vuelo, no el protagonista. */
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import {
  Area, AreaChart, CartesianGrid, ReferenceLine,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { Compass, Droplets, Gauge, Thermometer } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { useMission } from '@/store/mission'
import { num } from '@/lib/format'
import { parseEuler } from '@/lib/attitude'
import { displayAltitude } from '@/lib/altitude'
import { apogeo, liveMissionPhase, tasaAnomala, verticalSpeed } from '@/lib/missionState'
import type { LiveState } from '@/hooks/useLive'

interface Row {
  t: number
  temp: number | null
  hum: number | null
  p: number | null
  alt: number | null
  roll: number | null
  pitch: number | null
  yaw: number | null
  gx: number | null
  gy: number | null
  gz: number | null
  src: string
}

interface TipField {
  key: keyof Row
  label: string
  unit: string
  decimals?: number
}

const F_TEMP: TipField[] = [
  { key: 'temp', label: 'Temperatura', unit: ' °C' },
  { key: 'hum', label: 'Humedad', unit: ' %' },
]
const F_PRES: TipField[] = [
  { key: 'p', label: 'Presión', unit: ' hPa' },
  { key: 'alt', label: 'Altitud', unit: ' m' },
]

const n = (v: unknown): number | null => {
  if (v === null || v === undefined || v === '') return null
  const x = Number(v)
  return Number.isNaN(x) ? null : x
}

/** El enlace puede mandar euler como objeto JSON o como "roll,pitch,yaw".
 *  La normalización (yaw a [-180,180], outliers) vive en lib/attitude. */

/** Diferencia angular normalizada a [-180, 180]. */
function delta(a: number, b: number): number {
  let d = a - b
  while (d > 180) d -= 360
  while (d < -180) d += 360
  // Zona muerta: el MPU tiene ruido de ±1-3° aun quieto. Mostrar 0 evita que
  // el operador vea "−2°" cuando el CanSat está perfectamente derecho.
  return Math.abs(d) < 1.5 ? 0 : d
}

function SensorTip({
  active, payload, fields,
}: {
  active?: boolean
  payload?: Array<{ payload: Row }>
  fields: TipField[]
}) {
  if (!active || !payload?.length) return null
  const d = payload[0].payload
  return (
    <div className="rounded-lg border border-border/70 bg-popover/95 px-3 py-2 font-mono text-[11px] leading-relaxed text-popover-foreground shadow-lg">
      <div className="font-semibold">{d.src}</div>
      <div className="mb-1 text-muted-foreground">t {num(d.t, 1)} s</div>
      {fields.map(f => (
        <div key={f.key} className="text-muted-foreground">
          {f.label}: {d[f.key] == null ? '—' : `${num(d[f.key] as number, f.decimals ?? 1)}${f.unit}`}
        </div>
      ))}
    </div>
  )
}

function Stat({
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
      <div className={`mt-2 font-mono text-[24px] font-semibold leading-none tabular-nums ${tone}`}>
        {value}
        {unit && <span className="ml-1 text-[11px] font-normal text-muted-foreground">{unit}</span>}
      </div>
      <div className="mt-2 truncate font-mono text-[10px] text-muted-foreground/80">{sub}</div>
    </Card>
  )
}

function ChartCard({
  title, hint, legends, children,
}: {
  title: string
  hint: string
  legends: Array<{ label: string; color: string }>
  children: ReactNode
}) {
  return (
    <Card className="border-border/60 bg-card/60">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/50 px-4 py-2.5">
        <h3 className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">{title}</h3>
        <div className="flex flex-wrap items-center gap-2">
          {legends.map(l => (
            <span key={l.label} className="flex items-center gap-1 font-mono text-[9px] text-muted-foreground/80">
              <span className="size-1.5 rounded-full" style={{ background: l.color }} />
              {l.label}
            </span>
          ))}
          <span className="font-mono text-[9.5px] text-muted-foreground/60">{hint}</span>
        </div>
      </div>
      <div className="h-[178px] px-2 py-2">{children}</div>
    </Card>
  )
}

function SummaryItem({ label, value, unit, tone }: { label: string; value: string; unit?: string; tone?: string }) {
  return (
    <span className="flex items-baseline gap-1.5 whitespace-nowrap">
      <span className="text-[9px] uppercase tracking-[0.12em] text-muted-foreground/70">{label}</span>
      <span className={`font-mono text-[13px] font-semibold tabular-nums ${tone ?? 'text-foreground/90'}`}>
        {value}
        {unit && <span className="ml-0.5 text-[9.5px] font-normal text-muted-foreground">{unit}</span>}
      </span>
    </span>
  )
}

/* ── Instrumento MPU6050: horizonte artificial + rumbo + giro ─────────────── */

function AttitudeDial({ roll, pitch, yaw }: { roll: number; pitch: number; yaw: number }) {
  const pitchPx = Math.max(-58, Math.min(58, pitch)) * 1.7
  const rollDeg = Math.max(-90, Math.min(90, roll))
  const yawDeg = ((yaw % 360) + 360) % 360
  const rollTicks = [-60, -45, -30, -20, -10, 0, 10, 20, 30, 45, 60]
  const yawTicks = Array.from({ length: 24 }, (_, i) => i * 15)
  return (
    <svg viewBox="0 0 240 240" className="mx-auto h-[220px] w-[220px]" role="img" aria-label={`Actitud: roll ${roll.toFixed(0)} grados, pitch ${pitch.toFixed(0)} grados, rumbo ${yaw.toFixed(0)} grados`}>
      <defs>
        <clipPath id="ah-clip"><circle cx="120" cy="120" r="82" /></clipPath>
      </defs>

      {/* anillo exterior: rumbo relativo */}
      <circle cx="120" cy="120" r="112" fill="rgba(8,18,24,.72)" stroke="#263241" strokeWidth="1.5" />
      {yawTicks.map(a => (
        <line
          key={`yt${a}`}
          x1="120" y1="10" x2="120" y2={a % 45 === 0 ? 18 : 14}
          stroke={a % 90 === 0 ? '#8bc8dc' : '#3a4b5e'}
          strokeWidth={a % 90 === 0 ? 1.6 : 1}
          transform={`rotate(${a} 120 120)`}
        />
      ))}
      <g transform={`rotate(${yawDeg} 120 120)`}>
        <line x1="120" y1="22" x2="120" y2="38" stroke="#70e4b0" strokeWidth="2.5" />
        <polygon points="120,15 115,24 125,24" fill="#70e4b0" />
      </g>
      <text x="120" y="52" textAnchor="middle" fill="#8bc8dc" fontFamily="ui-monospace, monospace" fontSize="9" letterSpacing="1">Δ RUMBO</text>

      {/* horizonte artificial */}
      <g clipPath="url(#ah-clip)">
        <g transform={`translate(0 ${pitchPx}) rotate(${-rollDeg} 120 120)`}>
          <rect x="-90" y="-110" width="420" height="230" fill="#14384a" />
          <rect x="-90" y="120" width="420" height="230" fill="#3b2a18" />
          <line x1="-90" y1="120" x2="330" y2="120" stroke="#dbe4ee" strokeWidth="1.8" strokeOpacity="0.9" />
          {[-30, -20, -10, 10, 20, 30].map(p => (
            <line
              key={`pl${p}`} x1={120 - (p % 20 === 0 ? 34 : 22)} x2={120 + (p % 20 === 0 ? 34 : 22)}
              y1={120 + p * 1.7} y2={120 + p * 1.7}
              stroke="#dbe4ee" strokeOpacity="0.45" strokeWidth="1"
            />
          ))}
        </g>
      </g>

      {/* puntero de roll y escala fija */}
      <circle cx="120" cy="120" r="82" fill="none" stroke="#263241" strokeWidth="2" />
      {rollTicks.map(a => (
        <line
          key={`rt${a}`} x1="120" y1="34" x2="120" y2={a === 0 ? 44 : 40}
          stroke="#7d8c9d" strokeWidth={a === 0 ? 2 : 1}
          transform={`rotate(${a} 120 120)`}
        />
      ))}
      <polygon
        points="120,34 115,45 125,45" fill="#ffd08a"
        transform={`rotate(${rollDeg} 120 120)`}
      />

      {/* símbolo fijo del CanSat */}
      <g stroke="#ffd08a" strokeWidth="2.5" strokeLinecap="round">
        <line x1="90" y1="120" x2="110" y2="120" />
        <line x1="130" y1="120" x2="150" y2="120" />
        <line x1="120" y1="113" x2="120" y2="120" />
      </g>
      <circle cx="120" cy="120" r="2.6" fill="#ffd08a" />
    </svg>
  )
}

function GyroBar({ label, value, color, max }: { label: string; value: number; color: string; max: number }) {
  const pct = Math.min(50, (Math.abs(value) / Math.max(1, max)) * 50)
  const positive = value >= 0
  return (
    <div className="grid grid-cols-[52px_minmax(0,1fr)_64px] items-center gap-2">
      <span className="font-mono text-[10px] text-muted-foreground">{label}</span>
      <div className="relative h-2 overflow-hidden rounded-full border border-border/40 bg-muted/20">
        <span className="absolute left-1/2 top-0 h-full w-px bg-border/80" />
        <span
          className="absolute top-0 h-full rounded-full transition-[width,left] duration-500"
          style={{
            background: color,
            width: `${pct}%`,
            left: positive ? '50%' : `${50 - pct}%`,
          }}
        />
      </div>
      <span className="text-right font-mono text-[10.5px] tabular-nums text-foreground/90">
        {num(value, 1)}<span className="ml-0.5 text-[8.5px] text-muted-foreground">°/s</span>
      </span>
    </div>
  )
}

function MpuInstrument({
  row, base, calibrated, sourceLabel, baseLabel, onCalibrate, onReset,
}: {
  row: Row | null
  base: { roll: number | null; pitch: number | null; yaw: number | null } | null
  calibrated: boolean
  sourceLabel: string
  baseLabel: string
  onCalibrate: () => void
  onReset: () => void
}) {
  const rel = (a: number | null, b: number | null) => a == null ? 0 : delta(a, b ?? 0)
  const roll = rel(row?.roll ?? null, base?.roll ?? null)
  const pitch = rel(row?.pitch ?? null, base?.pitch ?? null)
  const yaw = rel(row?.yaw ?? null, base?.yaw ?? null)
  const gx = row?.gx ?? 0
  const gy = row?.gy ?? 0
  const gz = row?.gz ?? 0
  const gmax = Math.max(5, Math.ceil(Math.max(Math.abs(gx), Math.abs(gy), Math.abs(gz), 1) / 5) * 5)
  const noData = row == null

  return (
    <Card className="border-border/60 bg-card/60">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/50 px-4 py-2.5">
        <h3 className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">MPU6050 · actitud y giro</h3>
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-[10px] text-muted-foreground/70">
            {baseLabel} · {sourceLabel}
          </span>
          <Button
            size="sm" variant="outline"
            className="h-6 gap-1 px-2 font-mono text-[9.5px] border-[#3ddc84]/35 text-[#7ee8b0] hover:bg-[#3ddc84]/10"
            onClick={onCalibrate}
            disabled={row?.roll == null}
            title="Toma la actitud de este frame como cero. Hacelo con el CanSat quieto en la posición vertical de montaje."
          >
            Calibrar con este frame
          </Button>
          {calibrated && (
            <Button
              size="sm" variant="ghost"
              className="h-6 gap-1 px-2 font-mono text-[9.5px] text-muted-foreground"
              onClick={onReset}
              title="Volver a usar el primer frame como referencia"
            >
              Restablecer
            </Button>
          )}
        </div>
      </div>
      <div className="grid gap-5 p-5 md:grid-cols-[240px_minmax(0,1fr)]">
        <div className="flex flex-col items-center justify-center">
          <AttitudeDial roll={roll} pitch={pitch} yaw={yaw} />
          <span className="mt-1 font-mono text-[9px] uppercase tracking-[0.14em] text-muted-foreground/60">
            horizonte · rumbo
          </span>
        </div>

        <div className="flex min-w-0 flex-col justify-center gap-4">
          <div className="grid grid-cols-3 gap-2">
            <MiniMpu label="Roll" value={`${num(roll, 0)}°`} sub={`abs ${num(row?.roll, 0)}°`} color="#70e4b0" />
            <MiniMpu label="Pitch" value={`${num(pitch, 0)}°`} sub={`abs ${num(row?.pitch, 0)}°`} color="#8bc8dc" />
            <MiniMpu label="Yaw" value={`${num(yaw, 0)}°`} sub={`abs ${num(row?.yaw, 0)}°`} color="#ffb020" />
          </div>

          <div className="rounded-xl border border-border/50 bg-muted/10 px-3 py-3">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-[9px] font-semibold uppercase tracking-[0.14em] text-muted-foreground/80">Velocidad angular</span>
              <span className="font-mono text-[9px] text-muted-foreground/60">escala ±{gmax} °/s</span>
            </div>
            <div className="flex flex-col gap-2.5">
              <GyroBar label="Giro X" value={gx} color="#ff8f9b" max={gmax} />
              <GyroBar label="Giro Y" value={gy} color="#ffd08a" max={gmax} />
              <GyroBar label="Giro Z" value={gz} color="#a8d4f5" max={gmax} />
            </div>
          </div>

          <p className="font-mono text-[9.5px] leading-relaxed text-muted-foreground/70">
            {noData
              ? 'Sin datos del MPU6050 en este frame.'
              : 'El MPU va montado en vertical mirando hacia arriba: el horizonte se muestra relativo al cero calibrado (o a la primera muestra RX / primer frame si todavía no calibraste). Los valores absolutos del sensor quedan en cada mini-tarjeta.'}
          </p>
        </div>
      </div>
    </Card>
  )
}

function MiniMpu({ label, value, sub, color }: { label: string; value: string; sub: string; color: string }) {
  return (
    <div className="rounded-lg border border-border/50 bg-muted/10 px-2.5 py-2">
      <span className="block text-[9px] uppercase tracking-[0.12em] text-muted-foreground">{label}</span>
      <span className="block font-mono text-[17px] font-semibold tabular-nums" style={{ color }}>{value}</span>
      <span className="block truncate font-mono text-[9px] text-muted-foreground/70">{sub}</span>
    </div>
  )
}

/* ── Panel principal ─────────────────────────────────────────────────────── */

export function SensorsPanel({ live }: { live: LiveState }) {
  const frames = useMission(s => s.frames)
  const p0 = useMission(s => s.p0_hPa)
  const selected = useMission(s => s.selected)
  const mpuZero = useMission(s => s.mpuZero)
  const setMpuZero = useMission(s => s.setMpuZero)
  const pushToast = useMission(s => s.pushToast)
  const liveAgeS = live.lastPacketAt === null
    ? null
    : Math.max(0, (Date.now() - live.lastPacketAt) / 1000)
  const liveFresh = liveAgeS !== null && liveAgeS <= 5
  const livePh = liveFresh
    ? liveMissionPhase(live.data?.fase ?? live.status?.fase ?? live.pi?.uart?.fase ?? null)
    : null
  const connected = live.status?.connected ?? (live.data !== null)
  // El resumen del panel es del enlace actual. No se reutiliza la fase de la
  // última misión guardada para no mostrar "aterrizado" durante un PRE.
  const phase = livePh ?? {
    id: 'sin-tlm' as const,
    label: connected ? 'sin telemetría' : 'sin enlace',
    color: '#6b7a8c',
  }

  const rows = useMemo<Row[]>(() => {
    const list = [...frames].sort((a, b) => (Number(a.t_s) || 0) - (Number(b.t_s) || 0))
    return list.map(f => {
      const eu = f.euler
      return {
        t: Number(f.t_s) || 0,
        temp: n(f.temp_c),
        hum: n(f.hum_pct),
        p: n(f.p_hpa),
        alt: displayAltitude({ p_hpa: n(f.p_hpa), alt_m: n(f.alt_m) }, p0),
        roll: n(eu?.roll),
        pitch: n(eu?.pitch),
        yaw: n(eu?.yaw),
        gx: n(f.gx),
        gy: n(f.gy),
        gz: n(f.gz),
        src: f.src,
      }
    })
  }, [frames])

  const last = rows.length ? rows[rows.length - 1] : null
  const selectedRow = rows.find(r => r.src === selected) ?? last
  const baseRow = rows.find(r => r.roll != null && r.pitch != null && r.yaw != null) ?? null

  /* El MPU del enlace es el valor ACTUAL. Si no hay RX, cae al frame
     seleccionado. Así no parece que "falta el MPU" cuando en realidad el
     pipeline de frames todavía no trajo la muestra nueva. */
  const liveEuler = parseEuler(live.data?.euler)
  const liveMpuRow: Row | null = live.data && (liveEuler || live.data.gx != null || live.data.gy != null || live.data.gz != null)
    ? {
        t: n(live.data.t_s) ?? 0,
        temp: n(live.data.temp_C),
        hum: n(live.data.hum_pct),
        p: n(live.data.p_hPa),
        alt: displayAltitude({ p_hpa: n(live.data.p_hPa), alt_m: n(live.data.alt_m) }, p0),
        roll: liveEuler?.roll ?? null,
        pitch: liveEuler?.pitch ?? null,
        yaw: liveEuler?.yaw ?? null,
        gx: n(live.data.gx),
        gy: n(live.data.gy),
        gz: n(live.data.gz),
        src: 'enlace RX',
      }
    : null
  const [liveBase, setLiveBase] = useState<{ roll: number; pitch: number; yaw: number } | null>(null)
  useEffect(() => {
    if (liveBase || !liveMpuRow) return
    if (liveMpuRow.roll == null || liveMpuRow.pitch == null || liveMpuRow.yaw == null) return
    setLiveBase({ roll: liveMpuRow.roll, pitch: liveMpuRow.pitch, yaw: liveMpuRow.yaw })
  }, [liveMpuRow, liveBase])
  const mpuRow = liveMpuRow ?? selectedRow
  const baseAtt = mpuZero ?? (liveMpuRow ? liveBase : baseRow)
  const baseLabel = mpuZero
    ? 'calibrado en reposo'
    : liveMpuRow ? 'Δ desde la primera muestra RX' : 'Δ desde el primer frame'
  const mpuSource = liveMpuRow ? 'enlace RX' : selectedRow?.src ?? 'sin frame'
  const relRoll = mpuRow?.roll == null ? null : delta(mpuRow.roll, baseAtt?.roll ?? 0)
  const relPitch = mpuRow?.pitch == null ? null : delta(mpuRow.pitch, baseAtt?.pitch ?? 0)
  const relYaw = mpuRow?.yaw == null ? null : delta(mpuRow.yaw, baseAtt?.yaw ?? 0)
  const currentAtt = mpuRow?.roll != null && mpuRow.pitch != null && mpuRow.yaw != null
    ? { roll: mpuRow.roll, pitch: mpuRow.pitch, yaw: mpuRow.yaw }
    : null
  const cur = {
    temp: n(live.data?.temp_C) ?? last?.temp ?? null,
    hum: n(live.data?.hum_pct) ?? last?.hum ?? null,
    p: n(live.data?.p_hPa) ?? last?.p ?? null,
    alt: displayAltitude({
      p_hpa: n(live.data?.p_hPa) ?? last?.p,
      alt_m: n(live.data?.alt_m) ?? last?.alt,
    }, p0),
  }
  const fromLink = n(live.data?.temp_C) != null || n(live.data?.hum_pct) != null || n(live.data?.p_hPa) != null
  const vs = verticalSpeed(frames)
  const apo = apogeo(frames)
  const anomala = tasaAnomala(phase.id, vs)
  const selectedT = selectedRow?.t ?? null
  const hasHistory = rows.length >= 2

  const playhead = selectedT != null && hasHistory
    ? <ReferenceLine x={selectedT} stroke="#70e4b0" strokeDasharray="3 3" strokeOpacity={0.65} />
    : null

  return (
    <section className="flex flex-col gap-4">
      <div className="mission-section-heading">
        <div>
          <span>02 / sensores a bordo</span>
          <h2>Temperatura, humedad, presión y MPU</h2>
        </div>
        <p>
          {fromLink ? 'valores actuales del enlace RX' : 'último frame del pipeline'}
          {' '}· históricos sobre {frames.length} frame{frames.length === 1 ? '' : 's'}
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat
          icon={<Thermometer className="size-4" />}
          label="Temperatura"
          value={num(cur.temp, 1)}
          unit="°C"
          sub={cur.temp == null ? 'sin lectura' : fromLink ? 'BME280 · enlace RX' : 'BME280 · último frame'}
          tone="text-[#ffd08a]"
        />
        <Stat
          icon={<Droplets className="size-4" />}
          label="Humedad"
          value={num(cur.hum, 1)}
          unit="%"
          sub={cur.hum == null ? 'sin lectura' : fromLink ? 'BME280 · enlace RX' : 'BME280 · último frame'}
          tone="text-[#8bc8dc]"
        />
        <Stat
          icon={<Gauge className="size-4" />}
          label="Presión"
          value={num(cur.p, 1)}
          unit="hPa"
          sub={cur.p == null ? 'sin lectura' : 'BME280 · barómetro'}
          tone="text-[#7ee8b0]"
        />
        <Stat
          icon={<Compass className="size-4" />}
          label="MPU · roll Δ"
          value={num(relRoll, 0)}
          unit="°"
          sub={`pitch Δ ${num(relPitch, 0)}° · yaw Δ ${num(relYaw, 0)}°`}
          tone="text-[#a8d4f5]"
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <ChartCard
          title="Temperatura"
          hint="°C · histórico"
          legends={[{ label: 'T', color: '#70e4b0' }]}
        >
          {hasHistory ? (
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={rows} margin={{ top: 8, right: 10, bottom: 0, left: 0 }}>
                <defs>
                  <linearGradient id="sensor-temp" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#70e4b0" stopOpacity={0.38} />
                    <stop offset="100%" stopColor="#70e4b0" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="#16212a" vertical={false} />
                <XAxis
                  dataKey="t" type="number" domain={['dataMin', 'dataMax']}
                  tickFormatter={v => `${Math.round(Number(v))} s`}
                  tick={{ fill: '#7d8c9d', fontSize: 10 }} axisLine={{ stroke: '#1c2530' }} tickLine={false}
                />
                <YAxis
                  domain={['dataMin - 0.5', 'dataMax + 0.5']} width={46}
                  tickFormatter={v => num(Number(v), 1, '°')}
                  tick={{ fill: '#7d8c9d', fontSize: 10 }} axisLine={false} tickLine={false}
                />
                <Tooltip content={<SensorTip fields={F_TEMP} />} cursor={{ stroke: '#263241', strokeDasharray: '3 3' }} />
                {playhead}
                <Area
                  type="monotone" dataKey="temp" stroke="#70e4b0" strokeWidth={2}
                  fill="url(#sensor-temp)" connectNulls isAnimationActive animationDuration={550}
                />
              </AreaChart>
            </ResponsiveContainer>
          ) : <EmptyChart text="La temperatura histórica aparece con el segundo frame." />}
        </ChartCard>

        <ChartCard
          title="Humedad relativa"
          hint="% · histórico"
          legends={[{ label: 'HR', color: '#8bc8dc' }]}
        >
          {hasHistory ? (
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={rows} margin={{ top: 8, right: 10, bottom: 0, left: 0 }}>
                <defs>
                  <linearGradient id="sensor-hum" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#8bc8dc" stopOpacity={0.36} />
                    <stop offset="100%" stopColor="#8bc8dc" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="#16212a" vertical={false} />
                <XAxis
                  dataKey="t" type="number" domain={['dataMin', 'dataMax']}
                  tickFormatter={v => `${Math.round(Number(v))} s`}
                  tick={{ fill: '#7d8c9d', fontSize: 10 }} axisLine={{ stroke: '#1c2530' }} tickLine={false}
                />
                <YAxis
                  domain={[0, 100]} width={40}
                  tickFormatter={v => `${Math.round(Number(v))}%`}
                  tick={{ fill: '#7d8c9d', fontSize: 10 }} axisLine={false} tickLine={false}
                />
                <Tooltip content={<SensorTip fields={F_TEMP} />} cursor={{ stroke: '#263241', strokeDasharray: '3 3' }} />
                {playhead}
                <Area
                  type="monotone" dataKey="hum" stroke="#8bc8dc" strokeWidth={2}
                  fill="url(#sensor-hum)" connectNulls isAnimationActive animationDuration={550}
                />
              </AreaChart>
            </ResponsiveContainer>
          ) : <EmptyChart text="La humedad histórica aparece con el segundo frame." />}
        </ChartCard>

        <ChartCard
          title="Presión barométrica"
          hint="hPa · histórico"
          legends={[{ label: 'P', color: '#ffb020' }]}
        >
          {hasHistory ? (
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={rows} margin={{ top: 8, right: 10, bottom: 0, left: 0 }}>
                <defs>
                  <linearGradient id="sensor-pres" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#ffb020" stopOpacity={0.32} />
                    <stop offset="100%" stopColor="#ffb020" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="#16212a" vertical={false} />
                <XAxis
                  dataKey="t" type="number" domain={['dataMin', 'dataMax']}
                  tickFormatter={v => `${Math.round(Number(v))} s`}
                  tick={{ fill: '#7d8c9d', fontSize: 10 }} axisLine={{ stroke: '#1c2530' }} tickLine={false}
                />
                <YAxis
                  domain={['dataMin - 0.3', 'dataMax + 0.3']} width={52}
                  tickFormatter={v => num(Number(v), 1)}
                  tick={{ fill: '#7d8c9d', fontSize: 10 }} axisLine={false} tickLine={false}
                />
                <Tooltip content={<SensorTip fields={F_PRES} />} cursor={{ stroke: '#263241', strokeDasharray: '3 3' }} />
                {playhead}
                <Area
                  type="monotone" dataKey="p" stroke="#ffb020" strokeWidth={2}
                  fill="url(#sensor-pres)" connectNulls isAnimationActive animationDuration={550}
                />
              </AreaChart>
            </ResponsiveContainer>
          ) : <EmptyChart text="La presión histórica aparece con el segundo frame." />}
        </ChartCard>
      </div>

      <MpuInstrument
        row={mpuRow}
        base={baseAtt}
        calibrated={mpuZero != null}
        sourceLabel={mpuSource}
        baseLabel={baseLabel}
        onCalibrate={() => {
          if (!currentAtt) {
            pushToast('Ese frame no trae actitud del MPU6050')
            return
          }
          setMpuZero(currentAtt)
          pushToast(`MPU calibrado en ${mpuSource}`)
        }}
        onReset={() => {
          setMpuZero(null)
          pushToast('Cero del MPU restablecido')
        }}
      />

      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-xl border border-border/50 bg-muted/10 px-4 py-2.5">
        <span className="text-[9px] font-semibold uppercase tracking-[0.14em] text-muted-foreground/70">Resumen del enlace</span>
        <SummaryItem label="Altitud" value={num(cur.alt, 1)} unit="m" />
        <SummaryItem
          label="VS" value={vs == null ? '—' : num(Math.abs(vs), 1)} unit="m/s"
          tone={anomala ? 'text-[#ffb020]' : 'text-[#7ee8b0]'}
        />
        <SummaryItem label="Apogeo" value={apo ? num(apo.alt, 0) : '—'} unit="m" />
        <SummaryItem label="p₀" value={num(p0, 1)} unit="hPa" tone="text-[#ffd08a]" />
        <span className="ml-auto font-mono text-[9.5px] text-muted-foreground/60">
          QNH ajustable en Muestreo · {phase.label}
        </span>
      </div>

      {!frames.length && (
        <p className="rounded-xl border border-border/50 bg-muted/10 px-4 py-3 text-center text-xs text-muted-foreground">
          Esperando telemetría del pipeline. La barra de enlace muestra el último paquete del RX.
        </p>
      )}
    </section>
  )
}

function EmptyChart({ text }: { text: string }) {
  return (
    <div className="flex h-full items-center justify-center px-4 text-center text-xs text-muted-foreground">
      {text}
    </div>
  )
}
