/* Barra de estado del enlace RX. Deliberadamente compacta: los valores de los
 * sensores viven en las tarjetas y gráficos de SensorsPanel, no acá.
 *
 * Fuente: /api/live y /api/live/status (proxy a pi/web_telemetry.py).
 * Si la consola no está corriendo, conserva el último dato y avisa "sin enlace". */
import { Cpu, Radio, Signal, TimerReset } from 'lucide-react'
import type { LiveState } from '@/hooks/useLive'

function fmt(v: number | null | undefined, d = 1, suffix = ''): string {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—'
  return Number(v).toFixed(d) + suffix
}

/* La fuente de energía no se muestra: con USB y batería el ADC puede dar el
 * mismo valor y la estación no puede diferenciarlas de forma confiable. */

function Mini({ label, value, tone = 'text-foreground', hint }: {
  label: string; value: string; tone?: string; hint?: string
}) {
  return (
    <span className="live-mini" title={hint}>
      <span className="live-mini-label">{label}</span>
      <span className={`live-mini-value ${tone}`}>{value}</span>
    </span>
  )
}

export function LiveRail({ state }: { state: LiveState }) {
  const { data, status, error, loading, lastPacketAt } = state
  const ageS = lastPacketAt ? Math.max(0, Math.round((Date.now() - lastPacketAt) / 1000)) : null
  const stale = ageS !== null && ageS > 5
  const connected = status?.connected ?? data !== null
  const hasData = data !== null && status?.has_data !== false
  const live = connected && hasData && !stale && !error

  const label = error
    ? 'SIN ENLACE'
    : loading && !status && !data
      ? 'CONECTANDO'
      : !connected
        ? 'SIN PUERTO'
        : !hasData
          ? 'ESPERANDO'
          : stale
            ? 'SIN DATOS'
            : 'LIVE'
  const labelTone = live
    ? 'text-[#3ddc84]'
    : error || stale
      ? 'text-[#ff4d5e]'
      : 'text-[#ffb020]'

  const uart = state.pi?.uart
  const gpsFix = uart?.gps_fix ?? data?.gps_fix ?? status?.gps_fix
  const rssi = data?.rssi ?? status?.rssi ?? null
  const snr = data?.snr ?? status?.snr ?? null
  const rssiTone = rssi === null ? 'text-muted-foreground'
    : rssi > -80 ? 'text-[#3ddc84]'
      : rssi > -100 ? 'text-[#ffb020]'
        : 'text-[#ff4d5e]'
  const staleTone = stale ? 'text-muted-foreground' : 'text-foreground'
  const lat = data?.lat
  const lon = data?.lon
  const hasCoords = lat !== null && lat !== undefined && lon !== null && lon !== undefined
    && Number.isFinite(Number(lat)) && Number.isFinite(Number(lon))
    && (Number(lat) !== 0 || Number(lon) !== 0)
  const gps = hasCoords
    ? `${Number(lat).toFixed(4)}, ${Number(lon).toFixed(4)}`
    : 'sin coordenadas'
  const gpsMode = gpsFix === true ? ' · REAL' : gpsFix === false ? ' · SIM' : ''
  const gpsTitle = gpsFix === false
    ? 'GPS sin fix: lat/lon son el perfil simulado declarado'
    : gpsFix === true
      ? 'GPS con fix real'
      : 'Lat/lon del contrato; el firmware puede estar enviando el perfil simulado'
  const evento = status?.evento?.evento ?? null
  const rawFase = uart?.fase ?? data?.fase ?? status?.fase ?? null
  const fase = typeof rawFase === 'string' && rawFase.trim() ? rawFase.trim() : null
  const port = status?.port ?? 'RX'
  const baud = status?.baud ?? 115200
  const pkt = data?.pkt ?? status?.pkt ?? null
  const total = status?.count ?? null
  const piOk = state.pi?.ok === true
  const piKnown = state.pi != null
  const piPower = status?.pi_power ?? data?.pi_power ?? null
  const piTone = piKnown
    ? (piOk ? 'text-[#3ddc84]' : 'text-[#ff4d5e]')
    : piPower === 1 ? 'text-[#3ddc84]'
      : piPower === 0 ? 'text-muted-foreground'
        : 'text-muted-foreground/70'
  const piLabel = piKnown
    ? (piOk ? 'PI OK' : 'PI SIN LINK')
    : piPower === 1 ? 'PI ON'
      : piPower === 0 ? 'PI OFF'
        : 'PI —'

  return (
    <section className="live-rail no-print" aria-label="Estado del enlace en vivo">
      <div className="live-rail-inner">
        <div className="live-rail-brand">
          <span className={`live-dot ${live ? 'is-live' : 'is-off'}`} aria-hidden />
          <Radio className="size-3.5 shrink-0 text-muted-foreground/70" strokeWidth={1.8} />
          <span className={`live-rail-state ${labelTone}`}>{label}</span>
          <span className="live-rail-port" title={status?.error || 'Puerto de la consola de enlace'}>
            {port} · {baud}
          </span>
          {loading && <span className="text-[10px] text-muted-foreground/60">…</span>}
        </div>

        <div className="live-rail-flight" title={stale ? 'Último paquete recibido; el enlace no está actualizando' : 'Valores del último paquete LB135'}>
          <Mini label="ALT" value={fmt(data?.alt_m, 1, ' m')} tone={staleTone} hint="Altitud del último paquete LB135" />
          <Mini label="P" value={fmt(data?.p_hPa, 1, ' hPa')} tone={stale ? 'text-muted-foreground' : 'text-[#8bc8dc]'} hint="Presión barométrica" />
          <Mini label="T" value={fmt(data?.temp_C, 1, ' °C')} tone={stale ? 'text-muted-foreground' : 'text-[#ffd08a]'} hint="Temperatura del BME280" />
          <Mini label="HR" value={fmt(data?.hum_pct, 0, ' %')} tone={stale ? 'text-muted-foreground' : 'text-[#a8d4f5]'} hint="Humedad relativa del BME280" />
        </div>

        <div className="live-rail-mini">
          <Mini
            label="RSSI" value={fmt(rssi, 0, ' dBm')} tone={rssiTone}
            hint="Potencia recibida por el RX LoRa; > −80 dBm es bueno, < −100 dBm es débil"
          />
          <Mini
            label="SNR" value={fmt(snr, 1, ' dB')} tone={rssiTone}
            hint="Relación señal/ruido del enlace LoRa"
          />
          <Mini
            label="PKT" value={pkt === null ? '-' : String(pkt)}
            hint={total === null ? 'Último paquete' : `${total} paquetes en memoria`}
          />
        </div>

        <div className="live-rail-meta">
          <span className={`live-rail-pi ${piTone}`} title={piKnown ? (state.pi?.error || (piOk ? 'Pi y servicio de estado respondiendo' : 'Sin respuesta del estado de la Pi')) : piPower === 1 ? 'Switch de 5 V de la Pi encendido según el TX por LoRa; no confirma que la cámara esté capturando' : piPower === 0 ? 'Switch de 5 V de la Pi apagado según el TX por LoRa' : 'Sin estado de alimentación de la Pi por LoRa'}>
            <Cpu className="size-3 shrink-0" />
            <span>{piLabel}</span>
          </span>
          <span className="live-rail-gps" title={gpsTitle}>
            <Signal className="size-3 shrink-0" />
            <span className="truncate">{gps}{gpsMode}</span>
          </span>
          <span
            className={`live-rail-event ${evento ? 'text-[#ffb020]' : 'text-muted-foreground/70'}`}
            title={fase && !stale
              ? `Evento de vuelo reportado por el MPU6050 · fase ${fase}`
              : 'Evento de vuelo reportado por el MPU6050'}
          >
            {evento ? evento.toUpperCase() : 'sin evento'}
            {/* No mostrar una fase vieja como si fuera el estado actual. */}
            {fase && !stale && <span className="hidden text-[#7ee8b0] sm:inline"> · {fase.toUpperCase()}</span>}
          </span>
          <span
            className={`live-rail-age ${stale ? 'text-[#ff4d5e]' : 'text-muted-foreground/70'}`}
            title={error || 'Edad del último paquete recibido'}
          >
            <TimerReset className="size-3" />
            {ageS === null ? '—' : ageS <= 1 ? 'ahora' : `hace ${ageS}s`}
          </span>
        </div>
      </div>
    </section>
  )
}
