/** Utilidades de actitud para el MPU6050.
 *
 * El firmware puede mandar el euler como objeto JSON, como string JSON o como
 * "roll,pitch,yaw" compacto. No confiamos en el rango: el yaw suele venir
 * fuera de [-180,180] y los valores pueden traer outliers. Acá normalizamos
 * todo antes de dibujar el instrumento o mover el modelo 3D.
 */
export interface Euler {
  roll: number
  pitch: number
  yaw: number
}

export function wrap180(value: number): number {
  let v = value % 360
  if (v > 180) v -= 360
  if (v <= -180) v += 360
  return v
}

export function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value))
}

function finite(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null
  const n = Number(value)
  return Number.isFinite(n) ? n : null
}

/** Parsea y normaliza. Devuelve null si no hay ningún ángulo válido. */
export function parseEuler(value: unknown, normalize = true): Euler | null {
  if (value === null || value === undefined) return null
  let object: Record<string, unknown> | null = null

  if (typeof value === 'object') {
    object = value as Record<string, unknown>
  } else if (typeof value === 'string') {
    try {
      const parsed = JSON.parse(value) as unknown
      if (parsed && typeof parsed === 'object') {
        object = parsed as Record<string, unknown>
      }
    } catch {
      const parts = value.split(',').map(Number)
      if (parts.length >= 3 && parts.every(Number.isFinite)) {
        object = { roll: parts[0], pitch: parts[1], yaw: parts[2] }
      }
    }
  }

  if (!object) return null
  const roll = finite(object.roll)
  const pitch = finite(object.pitch)
  const yaw = finite(object.yaw)
  if (roll === null && pitch === null && yaw === null) return null
  const out = { roll: roll ?? 0, pitch: pitch ?? 0, yaw: yaw ?? 0 }
  if (!normalize) return out
  return {
    roll: clamp(out.roll, -180, 180),
    pitch: clamp(out.pitch, -90, 90),
    yaw: wrap180(out.yaw),
  }
}

/** Suaviza sin cruzar el salto de -180/180. */
export function blendEuler(prev: Euler | null, next: Euler, alpha = 0.35): Euler {
  if (!prev) return next
  const a = clamp(alpha, 0, 1)
  return {
    roll: prev.roll + (next.roll - prev.roll) * a,
    pitch: prev.pitch + (next.pitch - prev.pitch) * a,
    yaw: wrap180(prev.yaw + wrap180(next.yaw - prev.yaw) * a),
  }
}
