/* Control de modo del TX desde la estación.
 *
 * El comando viaja por USB al RX y el RX lo repite por LoRa; por eso funciona
 * aunque el CanSat no tenga WiFi. El TX sólo escucha comandos antes del
 * despegue y confirma el modo en la línea # MODO + # ACK.
 *
 * La página no considera exitoso un comando sólo porque el POST respondió:
 * espera un ACK nuevo y el estado declarado por el TX. Si no llega, reintenta
 * sola con una espera corta para no saturar el enlace LoRa.
 */
import { useEffect, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle2, Loader2, Rocket, TestTube2, Zap } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { useLive } from '@/hooks/useLive'
import { fetchLiveStatus, sendLiveCommand } from '@/lib/api'
import type { LiveStatus } from '@/lib/types'
import { useMission } from '@/store/mission'

type FaseConexion = 'conectando' | 'reintentando' | 'confirmado' | 'fallido'

interface Conexion {
  cmd: string
  fase: FaseConexion
  intento: number
  max: number
  inicio: number
  latenciaMs?: number
  error?: string
}

const MAX_INTENTOS = 30
const ESPERA_ACK_MS = 2500
const PAUSA_REINTENTO_MS = 700

const esperar = (ms: number) => new Promise<void>(resolve => setTimeout(resolve, ms))

function estadoTexto(
  modo?: string | null,
  preparado?: number | null,
  preheat?: number | null,
  listo?: number | null,
  power?: number | null,
  sensores?: number | null,
): string {
  if (!modo) return 'TX sin estado'
  if (power === 0) return 'APAGADO'
  if (modo === 'TEST') {
    if (sensores === 1) return 'TEST · SENSORES ON'
    return preparado ? 'TEST · PI ON' : 'MODO TEST'
  }
  if (preheat) return 'PRECALENTANDO PI/CÁMARA'
  if (sensores === 1) return 'ARMADO · SENSORES ON'
  if (listo || preparado) return 'PI/CÁMARA LISTA · FALTA ARMAR'
  return 'LANZAMIENTO · sin preparar'
}

/** Un ACK nuevo evita confundir una confirmación vieja con la de este clic. */
function objetivoCumplido(cmd: string, status: LiveStatus, ackInicial: number): boolean {
  const ackN = status.ack_n ?? 0
  if (ackN <= ackInicial) return false
  const edadAck = status.ack_age_s
  if (edadAck != null && edadAck > 8) return false

  if (cmd === 'MODO TEST') {
    return status.modo === 'TEST' && status.preparado === 1
      && status.sensores === 1
  }
  if (cmd === 'PREPARAR') {
    return status.modo === 'LANZAMIENTO'
      && (status.preparado === 1 || status.preheat === 1)
  }
  if (cmd === 'ARMAR') {
    return status.modo === 'LANZAMIENTO'
      && status.preparado === 1
      && status.preheat === 0
      && status.sensores === 1
  }
  if (cmd === 'ABORTAR') {
    return status.modo === 'TEST' && status.preparado === 0
  }
  return false
}

async function leerEstado(): Promise<LiveStatus | null> {
  try {
    return await fetchLiveStatus()
  } catch {
    return null
  }
}

export function FlightModeControl() {
  const live = useLive()
  const pushToast = useMission(s => s.pushToast)
  const [conexion, setConexion] = useState<Conexion | null>(null)
  const tokenRef = useRef(0)
  const montadoRef = useRef(true)
  const avisoListoRef = useRef(false)

  useEffect(() => () => {
    montadoRef.current = false
    tokenRef.current += 1
  }, [])

  // El estado # MODO viaja aparte del LB135 y se actualiza aun cuando el TX
  // apaga la carga. Por eso status manda: si se usa la copia del último
  // paquete, después del auto-apagado la página podría seguir mostrando
  // power=1 y "CONECTADO" con datos viejos.
  const modo = live.status?.modo ?? live.data?.modo ?? null
  const preparado = live.status?.preparado ?? live.data?.preparado ?? null
  const preheat = live.status?.preheat ?? live.data?.preheat ?? null
  const listo = live.status?.listo ?? live.data?.listo ?? null
  const power = live.status?.power ?? live.data?.power ?? null
  // null = firmware viejo que no informa sensores; 0/1 = estado real del TX.
  const sensores = live.status?.sensores ?? live.data?.sensores ?? null
  // El modo llega por una línea # MODO independiente del LB135; no exigir
  // que haya un paquete de misión para poder mostrarlo.
  const sinEnlace = !modo

  // Aviso cuando termina el preheat de PREPARAR: antes de ARMAR los sensores
  // siguen apagados, así que no alcanza con que el badge diga "LISTO".
  useEffect(() => {
    const listoParaArmar = modo === 'LANZAMIENTO'
      && preparado === 1
      && preheat === 0
      && sensores !== 1
    if (listoParaArmar && !avisoListoRef.current) {
      pushToast('Precalentamiento terminado: Pi/cámara lista. Falta presionar ARMAR.')
    }
    avisoListoRef.current = listoParaArmar
  }, [modo, preparado, preheat, sensores, pushToast])

  const ocupado = conexion != null
    && (conexion.fase === 'conectando' || conexion.fase === 'reintentando')
  // Al apagarse por seguridad, el estado "CONECTADO" ya no aplica. Se deriva
  // en el render en vez de setear estado desde un efecto.
  const conexionVisible = conexion?.fase === 'confirmado' && power === 0
    ? null
    : conexion

  const enviar = async (cmd: string, confirmar?: string) => {
    if (confirmar && !window.confirm(confirmar)) return
    if (ocupado) return

    const token = ++tokenRef.current
    const inicio = Date.now()
    setConexion({ cmd, fase: 'conectando', intento: 1, max: MAX_INTENTOS, inicio })

    const estadoInicial = await leerEstado()
    const ackInicial = estadoInicial?.ack_n ?? 0
    let ultimoError = ''

    for (let intento = 1; intento <= MAX_INTENTOS; intento++) {
      if (!montadoRef.current || tokenRef.current !== token) return

      setConexion(prev => prev && {
        ...prev,
        fase: intento === 1 ? 'conectando' : 'reintentando',
        intento,
        error: undefined,
      })

      try {
        await sendLiveCommand(cmd)
      } catch (error) {
        ultimoError = (error as Error).message
        if (!montadoRef.current || tokenRef.current !== token) return
        setConexion(prev => prev && {
          ...prev,
          fase: 'reintentando',
          intento,
          error: ultimoError,
        })
        await esperar(PAUSA_REINTENTO_MS)
        continue
      }

      // El POST sólo confirma que el comando salió al RX. La conexión real
      // se confirma con un ACK nuevo y el modo/preparación que reporta el TX.
      const finEspera = Date.now() + ESPERA_ACK_MS
      while (Date.now() < finEspera) {
        await esperar(250)
        if (!montadoRef.current || tokenRef.current !== token) return
        const status = await leerEstado()
        if (status && objetivoCumplido(cmd, status, ackInicial)) {
          const latenciaMs = Date.now() - inicio
          setConexion({
            cmd,
            fase: 'confirmado',
            intento,
            max: MAX_INTENTOS,
            inicio,
            latenciaMs,
          })
          pushToast(`Conexión confirmada: ${cmd} (${latenciaMs} ms)`)
          return
        }
      }

      if (!montadoRef.current || tokenRef.current !== token) return
      setConexion(prev => prev && {
        ...prev,
        fase: 'reintentando',
        intento,
        error: 'sin ACK nuevo del TX',
      })
      await esperar(PAUSA_REINTENTO_MS)
    }

    if (!montadoRef.current || tokenRef.current !== token) return
    setConexion(prev => prev && {
      ...prev,
      fase: 'fallido',
      intento: MAX_INTENTOS,
      error: ultimoError || 'sin ACK nuevo del TX',
    })
    pushToast(`No se pudo confirmar "${cmd}" después de ${MAX_INTENTOS} intentos`)
  }

  const etiquetaConexion = (() => {
    if (!conexionVisible) return null
    if (conexionVisible.fase === 'confirmado') {
      return `CONECTADO · ${conexionVisible.latenciaMs ?? 0} ms`
    }
    if (conexionVisible.fase === 'fallido') return 'FALLÓ · tocá de nuevo para reintentar'
    return `${conexionVisible.fase === 'reintentando' ? 'SIN RESPUESTA' : 'CONECTANDO'} · intento ${conexionVisible.intento}/${conexionVisible.max}`
  })()

  return (
    <div className="flex flex-col gap-2.5 rounded-xl border border-border/60 bg-card/50 px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted-foreground">
            Control TX
          </span>
          <Badge
            variant="secondary"
            className={`font-mono text-[10px] ${
              sinEnlace
                ? 'border-[#ff4d5e]/40 bg-[#ff4d5e]/10 text-[#ff4d5e]'
                : power === 0
                  ? 'border-muted-foreground/30 bg-muted/40 text-muted-foreground'
                  : modo === 'LANZAMIENTO'
                    ? 'border-[#ffb020]/40 bg-[#ffb020]/10 text-[#ffb020]'
                    : 'border-[#3ddc84]/40 bg-[#3ddc84]/10 text-[#3ddc84]'
            }`}
            title={sinEnlace ? 'No hay telemetría fresca del TX' : 'Estado declarado por el TX por LoRa'}
          >
            {sinEnlace ? 'SIN ENLACE' : estadoTexto(modo, preparado, preheat, listo, power, sensores)}
          </Badge>
          {power !== null && (
            <Badge
              variant="secondary"
              className={`font-mono text-[10px] ${
                power === 1
                  ? 'border-[#3ddc84]/30 bg-[#3ddc84]/10 text-[#3ddc84]'
                  : 'border-muted-foreground/30 bg-muted/40 text-muted-foreground'
              }`}
              title={power === 1 ? 'Pi y/o Ve energizados; los sensores dependen de ARMAR' : 'Carga apagada; el próximo TEST/PREPARAR reenergiza'}
            >
              {power === 1 ? 'CARGA ON' : 'CARGA OFF'}
            </Badge>
          )}
          {sensores !== null && (
            <Badge
              variant="secondary"
              className={`font-mono text-[10px] ${
                sensores === 1
                  ? 'border-[#3ddc84]/30 bg-[#3ddc84]/10 text-[#3ddc84]'
                  : 'border-[#ffb020]/30 bg-[#ffb020]/10 text-[#ffb020]'
              }`}
              title={sensores === 1 ? 'GPS/BME/MPU inicializados y detector armado' : 'Sensores apagados; se encienden con ARMAR'}
            >
              {sensores === 1 ? 'SENSORES ON' : 'SENSORES OFF'}
            </Badge>
          )}
          {conexionVisible && (
            <Badge
              variant="secondary"
              className={`font-mono text-[10px] ${
                conexionVisible.fase === 'confirmado'
                  ? 'border-[#3ddc84]/40 bg-[#3ddc84]/10 text-[#3ddc84]'
                  : conexionVisible.fase === 'fallido'
                    ? 'border-[#ff4d5e]/40 bg-[#ff4d5e]/10 text-[#ff4d5e]'
                    : 'border-[#ffb020]/40 bg-[#ffb020]/10 text-[#ffb020]'
              }`}
              title={conexionVisible.error ?? 'Confirmación por ACK del TX'}
            >
              {etiquetaConexion}
            </Badge>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            className="h-7 gap-1.5 font-mono text-[10px]"
            disabled={ocupado}
            onClick={() => void enviar('MODO TEST')}
            title="Modo banco: enciende Pi/cámara, GPS y sensores y arma el detector"
          >
            {conexion?.cmd === 'MODO TEST' && ocupado
              ? <Loader2 className="size-3 animate-spin" />
              : <TestTube2 className="size-3" />}
            TEST
          </Button>
          <Button
            size="sm"
            variant="default"
            className="h-7 gap-1.5 font-mono text-[10px]"
            disabled={ocupado}
            onClick={() => void enviar(
              'PREPARAR',
              '¿Preparar lanzamiento? Se enciende sólo la Pi/cámara y se esperan 120 s de preheat; GPS/BME/MPU se encienden al ARMAR.',
            )}
            title="Enciende Pi/cámara y espera el preheat; los sensores quedan para ARMAR"
          >
            {conexion?.cmd === 'PREPARAR' && ocupado
              ? <Loader2 className="size-3 animate-spin" />
              : <Rocket className="size-3" />}
            PREPARAR LANZAMIENTO
          </Button>
          <Button
            size="sm"
            variant="secondary"
            className="h-7 gap-1.5 font-mono text-[10px]"
            disabled={ocupado}
            onClick={() => void enviar(
              'ARMAR',
              '¿Armar ahora? Se encienden Ve, GPS, BME y MPU y se inicializa el detector. La Pi/cámara ya debe estar encendida y lista; no espera 120 s.',
            )}
            title="Enciende GPS/BME/MPU y arma para una cuenta de 10 s; la Pi ya debe estar encendida"
          >
            {conexion?.cmd === 'ARMAR' && ocupado
              ? <Loader2 className="size-3 animate-spin" />
              : <Zap className="size-3" />}
            ARMAR
          </Button>
          <Button
            size="sm"
            variant="outline"
            className="h-7 gap-1.5 border-[#ff4d5e]/40 font-mono text-[10px] text-[#ff4d5e] hover:bg-[#ff4d5e]/10 hover:text-[#ff4d5e]"
            disabled={ocupado}
            onClick={() => void enviar('ABORTAR', '¿Cortar la alimentación y volver a TEST? Se apagan Ve/Pi/sensores.')}
            title="Corta la alimentación de carga; no comanda una misión ya en vuelo"
          >
            {conexion?.cmd === 'ABORTAR' && ocupado
              ? <Loader2 className="size-3 animate-spin" />
              : <AlertTriangle className="size-3" />}
            ABORTAR
          </Button>
        </div>

        <span className="ml-auto flex items-center gap-1.5 font-mono text-[10px] text-muted-foreground">
          {ocupado
            ? <><Loader2 className="size-3 animate-spin text-[#ffb020]" /> reintentando solo</>
            : conexionVisible?.fase === 'fallido'
              ? <><AlertTriangle className="size-3 text-[#ff4d5e]" /> sin confirmación</>
              : preheat
                ? <><Loader2 className="size-3 animate-spin text-[#ffb020]" /> precalentando</>
                : sensores === 1
                  ? <><CheckCircle2 className="size-3 text-[#3ddc84]" /> armado</>
                  : listo || preparado
                    ? <><CheckCircle2 className="size-3 text-[#ffb020]" /> Pi lista · falta armar</>
                    : <><span className="size-1.5 rounded-full bg-muted-foreground/50" /> esperando comando</>}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-border/40 pt-2 font-mono text-[9.5px] text-muted-foreground/65">
        <span>ACK del TX antes de confirmar</span>
        <span>Sin auto-apagado: sólo ABORTAR corta la energía</span>
        {power === 0 && (
          <span className="text-[#ffb020]">Carga apagada: TEST reenergiza todo; PREPARAR sólo la Pi y ARMAR los sensores.</span>
        )}
      </div>
    </div>
  )
}
