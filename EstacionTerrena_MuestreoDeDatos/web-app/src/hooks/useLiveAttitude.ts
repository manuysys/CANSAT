import { useEffect, useRef, useState } from 'react'
import type { LiveState } from '@/hooks/useLive'
import { blendEuler, clamp, parseEuler, wrap180, type Euler } from '@/lib/attitude'

interface BaseAttitude {
  att: Euler
  t: number
  gx: number
  gy: number
  gz: number
}

function angDiff(a: number, b: number): number {
  return Math.abs(wrap180(a - b))
}

/** Actitud viva del RX, extrapolada entre paquetes con el giroscopio.
 *
 * El enlace llega a 1 Hz: si esperáramos cada paquete, el 3D se movería a
 * saltos y con ~1 s de retraso. Acá tomamos el euler del paquete como base y
 * usamos gx/gy/gz para predecir el movimiento a 10 Hz. Cuando llega el paquete
 * siguiente, la base se corrige. El firmware nuevo manda el giroscopio en °/s;
 * el viejo mandaba rad/s, pero en ese caso el aporte es chico y no rompe nada.
 */
export function useLiveAttitude(live: LiveState | null): Euler | null {
  const [attitude, setAttitude] = useState<Euler | null>(null)
  const lastKey = useRef('')
  const base = useRef<BaseAttitude | null>(null)

  useEffect(() => {
    const data = live?.data
    if (!data) return
    const key = `${data.pkt ?? ''}:${data.n ?? ''}`
    if (key === lastKey.current) return
    lastKey.current = key

    // Descartar paquetes con euler fuera de rango físico (el firmware viejo
    // a veces manda yaw=-300 cuando el acelerómetro no es confiable).
    const raw = parseEuler(data.euler, false)
    if (!raw) return
    if (Math.abs(raw.roll) > 180 || Math.abs(raw.pitch) > 90
        || raw.yaw < -180 || raw.yaw > 180) return
    const euler = parseEuler(data.euler)
    if (!euler) return

    const gx = Number(data.gx) || 0
    const gy = Number(data.gy) || 0
    const gz = Number(data.gz) || 0
    const prev = base.current?.att
    if (prev) {
      const jump = Math.max(
        angDiff(euler.roll, prev.roll),
        angDiff(euler.pitch, prev.pitch),
        angDiff(euler.yaw, prev.yaw),
      )
      const gyroMag = Math.hypot(gx, gy, gz)
      // Un salto grande sin giro real es un glitch del MPU, no movimiento.
      if (jump > 60 && gyroMag < 10) return
    }

    base.current = { att: euler, t: performance.now(), gx, gy, gz }
    setAttitude(current => blendEuler(current, euler, 0.7))
  }, [live?.data])

  useEffect(() => {
    const id = window.setInterval(() => {
      const b = base.current
      if (!b) return
      const dt = Math.min(1.2, Math.max(0, (performance.now() - b.t) / 1000))
      if (dt < 0.02) return
      const gx = clamp(b.gx, -400, 400)
      const gy = clamp(b.gy, -400, 400)
      const gz = clamp(b.gz, -400, 400)
      const predicted: Euler = {
        roll: clamp(b.att.roll + gx * dt, -180, 180),
        pitch: clamp(b.att.pitch + gy * dt, -90, 90),
        yaw: wrap180(b.att.yaw + gz * dt),
      }
      setAttitude(current => blendEuler(current, predicted, 0.45))
    }, 100)
    return () => window.clearInterval(id)
  }, [])

  return attitude
}
