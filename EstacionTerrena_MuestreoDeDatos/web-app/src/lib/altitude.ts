/** Altitud barométrica relativa al QNH configurado.
 *
 * El TX puede mandar una altitud cruda calculada con 1013.25 hPa; si la
 * presión de suelo es 1015 hPa, esa altitud queda negativa. La UI usa esta
 * conversión con el p0 real (por defecto el de la estación) y nunca muestra
 * metros negativos en tierra.
 */
export function pressureAltitude(
  p_hPa: number | null | undefined,
  p0_hPa: number | null | undefined,
): number | null {
  const p = Number(p_hPa)
  const p0 = Number(p0_hPa)
  if (!Number.isFinite(p) || !Number.isFinite(p0) || p <= 0 || p0 <= 0) return null
  const ratio = Math.min(1, Math.max(0, p / p0))
  return 44330 * (1 - Math.pow(ratio, 1 / 5.2558))
}

/** Altitud a mostrar para un frame: calibrada por presión, con fallback al
 * valor crudo y piso en 0 m para la estación en tierra. */
export function displayAltitude(
  frame: { p_hpa?: number | null; alt_m?: number | null },
  p0_hPa: number | null | undefined,
): number | null {
  const calibrated = pressureAltitude(frame.p_hpa, p0_hPa)
  const value = calibrated ?? frame.alt_m
  if (value == null) return null
  return Math.max(0, Number(value))
}
