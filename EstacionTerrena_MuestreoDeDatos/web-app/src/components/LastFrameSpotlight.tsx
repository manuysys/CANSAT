/* Tarjeta del último frame procesado, dentro de la sección Evidencia.
 *
 * En "En vivo" el protagonista es el 3D y la telemetría; las fotos y todo lo
 * que produce la IA (veredicto, daño, detecciones) se muestran acá, junto al
 * detalle completo del frame. La imagen va centrada y completa (object-contain)
 * para que no se corte. */
import { ArrowUpRight, Camera, Car, ImageOff, Users } from 'lucide-react'
import { Card } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Scramble } from '@/components/Scramble'
import { useMission } from '@/store/mission'
import { imgURL } from '@/lib/api'
import { displayAltitude } from '@/lib/altitude'
import { intOr, num } from '@/lib/format'
import { verdictClass } from '@/lib/vocab'
import type { ImgKey } from '@/lib/types'

export function LastFrameSpotlight() {
  const frames = useMission(s => s.frames)
  const select = useMission(s => s.select)
  const p0 = useMission(s => s.p0_hPa)
  const f = frames.length ? frames[frames.length - 1] : null
  if (!f) return null

  const url = imgURL(f.files?.enhanced ?? f.files?.high_res ?? f.files?.vis ?? f.files?.thumb)
  const bucket: ImgKey = f.files?.enhanced ? 'enhanced' : f.files?.high_res ? 'high_res' : 'vis'
  const vClass = verdictClass(f.verdict)
  const vTone = vClass === 'v-ok' ? 'border-[#3ddc84]/35 bg-[#3ddc84]/8 text-[#7ee8b0]'
    : vClass === 'v-mod' ? 'border-[#ffb020]/35 bg-[#ffb020]/8 text-[#ffd08a]'
      : vClass === 'v-high' ? 'border-[#ff4d5e]/35 bg-[#ff4d5e]/8 text-[#ff8f9b]'
        : 'border-border/60 bg-muted/20 text-muted-foreground'
  const dmg = Number(f.danado_pct) || 0
  const alt = displayAltitude(f, p0)
  const verdict = f.verdict === 'SIN IA' && f.files?.masks_dano2 ? 'ANALIZADO IA' : f.verdict

  return (
    <Card className="overflow-hidden border-border/60 bg-card/60">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/50 px-5 py-2.5">
        <h2 className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">
          <Camera className="size-3.5 text-muted-foreground/60" />
          <Scramble text="Último frame procesado" />
        </h2>
        <span className="font-mono text-[10.5px] text-muted-foreground/70">
          {f.src} · IA post-vuelo
        </span>
      </div>

      <div className="grid md:grid-cols-[minmax(0,0.95fr)_minmax(0,1.05fr)]">
        <div className="flex min-h-[240px] flex-col gap-3 overflow-hidden border-b border-border/50 bg-black/30 p-4 md:border-b-0 md:border-r md:p-5">
          <div className="flex items-center">
            <span className="rounded-full border border-[#3ddc84]/40 bg-[#071116]/85 px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.12em] text-[#7ee8b0]">
              procesado a bordo
            </span>
          </div>
          <div className="flex min-h-[180px] w-full flex-1 items-center justify-center rounded-xl border border-border/60 bg-black/40 p-3">
            {url ? (
              <img
                src={url}
                alt={`Último frame procesado ${f.src}`}
                className="mx-auto max-h-[300px] w-auto max-w-full rounded-lg object-contain"
              />
            ) : (
              <div className="grid h-full min-h-[180px] w-full place-items-center text-muted-foreground/60">
                <ImageOff className="size-6" />
              </div>
            )}
          </div>
        </div>

        <div className="flex min-w-0 flex-col items-center justify-center gap-3 p-5 text-center">
          <div className="flex flex-wrap items-center justify-center gap-x-4 gap-y-1 font-mono text-[11px] text-muted-foreground">
            <span>t {num(f.t_s, 1)} s</span>
            <span>{num(alt, 1)} m</span>
            <span>{num(f.p_hpa, 1)} hPa</span>
            <span>{num(f.temp_c, 1)} °C</span>
          </div>

          <div className="flex flex-wrap items-center justify-center gap-2">
            <span className={`rounded-full border px-2.5 py-1 text-[10.5px] font-semibold uppercase tracking-[0.08em] ${vTone}`}>
              {verdict || 'sin veredicto'}
            </span>
            <span className={`rounded-full border px-2.5 py-1 font-mono text-[10.5px] ${dmg >= 40 ? 'border-[#ff4d5e]/35 bg-[#ff4d5e]/8 text-[#ff8f9b]' : dmg >= 15 ? 'border-[#ffb020]/35 bg-[#ffb020]/8 text-[#ffd08a]' : 'border-[#3ddc84]/35 bg-[#3ddc84]/8 text-[#7ee8b0]'}`}>
              daño {num(f.danado_pct, 1)}%
            </span>
            <span className="flex items-center gap-1 rounded-full border border-border/60 bg-muted/20 px-2.5 py-1 font-mono text-[10.5px] text-muted-foreground">
              <Users className="size-3" /> {intOr(f.people)}
            </span>
            <span className="flex items-center gap-1 rounded-full border border-border/60 bg-muted/20 px-2.5 py-1 font-mono text-[10.5px] text-muted-foreground">
              <Car className="size-3" /> {intOr(f.vehicles)}
            </span>
          </div>

          <p className="max-w-xl text-[11.5px] leading-relaxed text-muted-foreground">
            El frame ya pasó por el sampler y la IA de a bordo. Abajo están el detalle
            completo, Grad-CAM, las máscaras y la telemetría del descenso.
          </p>

          <div className="flex flex-wrap items-center justify-center gap-3">
            <Button
              size="sm" variant="outline"
              className="h-8 gap-1.5 border-[#3ddc84]/35 text-[#7ee8b0] hover:bg-[#3ddc84]/10"
              onClick={() => {
                select(f.src, bucket)
                window.setTimeout(() => {
                  document.getElementById('tour-detalle')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                }, 60)
              }}
            >
              Abrir detalle del frame <ArrowUpRight className="size-3.5" />
            </Button>
            <span className="font-mono text-[10px] text-muted-foreground/60">
              {f.diag || 'sin diagnóstico'}
            </span>
          </div>
        </div>
      </div>
    </Card>
  )
}
