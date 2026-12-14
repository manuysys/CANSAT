/* Galería de validación de las IAs.
 *
 * Muestra las pruebas visuales que ya existen en el repo de vuelo: terreno,
 * daño, inundación, fuego, severidad, Grad-CAM, NPU de la Pi y escenas de
 * desastre (huracán/tsunami) que no entraron al pipeline principal pero sirven
 * para mostrar qué se probó.
 */
import { useEffect, useState } from 'react'
import { ExternalLink, Image as ImageIcon } from 'lucide-react'
import { Card } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { fetchGallery } from '@/lib/api'
import type { GalleryItem } from '@/lib/types'

function GalleryCard({ item }: { item: GalleryItem }) {
  return (
    <Card className="group overflow-hidden border-border/60 bg-card/60">
      <a
        href={item.src}
        target="_blank"
        rel="noreferrer"
        className="relative block aspect-[16/10] overflow-hidden bg-[#070b11]"
        title={`Abrir ${item.titulo}`}
      >
        <img
          src={item.src}
          alt={item.titulo}
          loading="lazy"
          className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-[1.03]"
        />
        <span className="absolute right-2 top-2 rounded-md bg-black/55 p-1.5 text-white/80 opacity-0 backdrop-blur transition-opacity group-hover:opacity-100">
          <ExternalLink className="size-3.5" />
        </span>
      </a>
      <div className="flex flex-col gap-1.5 p-3.5">
        <div className="flex items-start justify-between gap-2">
          <h3 className="text-sm font-semibold leading-tight">{item.titulo}</h3>
          <Badge variant="outline" className="shrink-0 font-mono text-[9px] uppercase">
            {item.categoria}
          </Badge>
        </div>
        <p className="text-[11px] leading-relaxed text-muted-foreground">{item.descripcion}</p>
      </div>
    </Card>
  )
}

export function ValidacionView() {
  const [items, setItems] = useState<GalleryItem[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const ctrl = new AbortController()
    fetchGallery(ctrl.signal)
      .then(payload => {
        if (payload.ok) setItems(payload.items ?? [])
        else setError('La galería no está disponible')
      })
      .catch(err => {
        if ((err as Error).name !== 'AbortError') setError('No se pudo cargar la galería')
      })
    return () => ctrl.abort()
  }, [])

  return (
    <div className="mission-page flex flex-col gap-5">
      <div className="mission-section-heading">
        <div>
          <span>05 / validación</span>
          <h2>Pruebas visuales de las IAs</h2>
        </div>
        <p>
          Imágenes reales del pipeline y de los datasets: terreno, daño,
          inundación, fuego, severidad, NPU y escenas de desastre.
        </p>
      </div>

      {error ? (
        <Card className="border-[#ffb020]/40 bg-[#ffb020]/10 p-5 text-sm text-[#ffd08a]">
          {error}. Verificá que el repo de vuelo esté en <code>../cansat_seg_poc</code>{' '}
          y que las carpetas <code>outputs/</code> y <code>docs/evidencia/</code> existan.
        </Card>
      ) : items.length === 0 ? (
        <Card className="flex items-center gap-3 p-5 text-sm text-muted-foreground">
          <ImageIcon className="size-4" /> Cargando galería…
        </Card>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {items.map(item => <GalleryCard key={item.src} item={item} />)}
        </div>
      )}

      <p className="rounded-xl border border-border/50 bg-muted/10 px-4 py-2.5 font-mono text-[10px] leading-relaxed text-muted-foreground">
        Las imágenes de huracán/tsunami y las clases descartadas se muestran
        como evidencia de lo probado, no como una predicción operativa. La
        galería se sirve desde el repo de vuelo, sin duplicar archivos.
      </p>
    </div>
  )
}
