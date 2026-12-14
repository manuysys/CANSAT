/* Escena 3D del descenso (three.js + @react-three/fiber).
   - CanSat detallado: paracaídas de domo con cuerdas ancladas al borde de la
     tela, cuerpo con paneles, banda emisiva, antena con baliza que titila,
     gimbal de cámara abajo y aletas; sombra proyectada y haz del corredor.
   - La altitud sigue al frame seleccionado; ▶ Descenso reproduce la misión
     entera sin robar el scroll (lib/fly) y llevando la cámara al panel.
   - ● EN VIVO: sigue el último frame que arriva del pipeline (telemetría
     GPS/IMU escribiendo telemetry.csv durante el vuelo real).
   - Sin WebGL → perfil SVG. prefers-reduced-motion → cámara quieta. */
import { useEffect, useMemo, useRef, useState } from 'react'
import * as THREE from 'three'
import { Canvas, useFrame } from '@react-three/fiber'
import { motion } from 'motion/react'
import { Box, Pause, Play } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Scramble } from '@/components/Scramble'
import { useMission } from '@/store/mission'
import { useLiveAttitude } from '@/hooks/useLiveAttitude'
import type { LiveState } from '@/hooks/useLive'
import { num } from '@/lib/format'
import { fly } from '@/lib/fly'
import { missionPhase } from '@/lib/missionState'
import { webglOK } from '@/lib/webgl'

/* ── Geometrías ────────────────────────────────────────────────────────── */
function useTerrain() {
  return useMemo(() => {
    const g = new THREE.PlaneGeometry(74, 38, 64, 34)
    g.rotateX(-Math.PI / 2)
    const pos = g.attributes.position as THREE.BufferAttribute
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i)
      const z = pos.getZ(i)
      const y =
        Math.sin(x * 0.16) * Math.cos(z * 0.21) * 1.15 +
        Math.sin(x * 0.42 + z * 0.33) * 0.4 +
        Math.cos(z * 0.11) * 0.55
      pos.setY(i, y)
    }
    g.computeVertexNormals()
    return g
  }, [])
}

function useStars() {
  return useMemo(() => {
    const n = 460
    const arr = new Float32Array(n * 3)
    for (let i = 0; i < n; i++) {
      // Semilla determinista para que la escena sea pura y estable entre renders.
      const wave = (value: number) => (Math.sin(value * 12.9898) * 43758.5453) % 1
      arr[i * 3] = (wave(i + 1) - 0.5) * 95
      arr[i * 3 + 1] = 4 + Math.abs(wave(i + 17)) * 36
      arr[i * 3 + 2] = -18 - Math.abs(wave(i + 31)) * 42
    }
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.BufferAttribute(arr, 3))
    return g
  }, [])
}

/* Cuerdas: del BORDE del domo (r=1.53) al anillo de anclaje sobre el cuerpo.
   ⚠ Antes eran LineSegments de 1 px que terminaban DENTRO de la silueta del
   cuerpo (radio 0.3 < 0.42) y el domo/cuerpo oscilaban por separado: no
   parecían sostener nada. Ahora son cilindros finos (visibles), convergen en
   un hardpoint real y viven en el MISMO grupo que el domo y el cuerpo, así
   que los extremos no se separan nunca. */
const DOME_Y = 2.08        // altura del borde del domo (espacio del conjunto)
const RIM_R = 1.53         // radio del borde del domo
const HARD_Y = 0.74        // tapa superior del cuerpo: pivote real del conjunto
const N_CUERDAS = 8

function useCuerdas() {
  return useMemo(() => {
    const out: { pos: [number, number, number]; rot: [number, number, number]; len: number }[] = []
    const up = new THREE.Vector3(0, 1, 0)
    const bot = new THREE.Vector3(0, HARD_Y, 0)
    for (let i = 0; i < N_CUERDAS; i++) {
      const a = (i / N_CUERDAS) * Math.PI * 2
      const top = new THREE.Vector3(Math.cos(a) * RIM_R, DOME_Y, Math.sin(a) * RIM_R)
      const mid = top.clone().add(bot).multiplyScalar(0.5)
      const dir = bot.clone().sub(top)
      const len = dir.length()
      const q = new THREE.Quaternion().setFromUnitVectors(up, dir.normalize())
      const e = new THREE.Euler().setFromQuaternion(q)
      out.push({ pos: [mid.x, mid.y, mid.z], rot: [e.x, e.y, e.z], len })
    }
    return out
  }, [])
}

/* ── CanSat detallado ──────────────────────────────────────────────────── */
function CanSat({ stowed, landed, euler, zero }: { stowed: boolean; landed: boolean; euler: { roll: number; pitch: number; yaw: number } | null; zero: { roll: number; pitch: number; yaw: number } | null }) {
  const beacon = useRef<THREE.MeshStandardMaterial>(null)
  const chute = useRef<THREE.Group>(null)     // sway del conjunto (domo+cuerdas+cuerpo)
  const dome = useRef<THREE.Group>(null)      // domo: despliegue (scale) y colapso
  const cuerdas = useRef<THREE.Group>(null)   // opacidad de las cuerdas
  const body = useRef<THREE.Group>(null)
  const eulerBase = useRef<{ roll: number; pitch: number; yaw: number } | null>(null)
  const segs = useCuerdas()

  useFrame((st, dt) => {
    const t = st.clock.elapsedTime
    if (beacon.current) beacon.current.emissiveIntensity = Math.sin(t * 7) > 0.2 ? 3.2 : 0.25
    // El CONJUNTO entero oscila: los extremos de las cuerdas no se separan.
    if (chute.current) {
      chute.current.rotation.z = THREE.MathUtils.damp(
        chute.current.rotation.z, Math.sin(t * 0.5) * 0.05, 2, dt)
      chute.current.rotation.x = Math.cos(t * 0.42) * 0.035
    }
    if (dome.current) {
      // Desplegado: scale 1 a y=2.08. Plegado o aterrizado: tela chica y
      // apoyada sobre el cuerpo, para que no parezca un casco gigante.
      const targetScale = stowed ? 0.14 : landed ? 0.18 : 1
      const sc = THREE.MathUtils.damp(dome.current.scale.x, targetScale, 3, dt)
      dome.current.scale.set(sc, sc, sc)
      dome.current.position.y = THREE.MathUtils.damp(
        dome.current.position.y, landed ? 0.58 : DOME_Y, 2, dt)
    }
    // Cuerdas: visibles en descenso; se desvanecen plegadas o aterrizado.
    if (cuerdas.current) {
      const targetOp = stowed || landed ? 0 : 0.92
      cuerdas.current.traverse(o => {
        const m = (o as THREE.Mesh).material as THREE.MeshStandardMaterial | undefined
        if (m && 'opacity' in m) m.opacity = THREE.MathUtils.damp(m.opacity, targetOp, 4, dt)
      })
    }
    if (body.current) {
      /* Euler del MPU6050 en GRADOS (contrato del protocolo). El cuerpo pivota
         SOBRE LA TAPA (HARD_Y), así el anillo de las cuerdas y el cuerpo nunca
         se separan. Se usa la primera actitud como cero relativo: el CanSat
         cuelga derecho y los gráficos muestran el resto del movimiento. */
      if (euler?.roll != null || euler?.pitch != null || euler?.yaw != null) {
        if (!eulerBase.current) {
          eulerBase.current = {
            roll: euler.roll ?? 0,
            pitch: euler.pitch ?? 0,
            yaw: euler.yaw ?? 0,
          }
        }
      }
      const base = zero ?? eulerBase.current
      if (base && euler) {
        const delta = (a: number, b: number) => {
          let d = a - b
          while (d > 180) d -= 360
          while (d < -180) d += 360
          return d
        }
        const max = THREE.MathUtils.degToRad(24)
        const tx = THREE.MathUtils.clamp(THREE.MathUtils.degToRad(delta(euler.pitch ?? 0, base.pitch)), -max, max)
        const ty = THREE.MathUtils.clamp(THREE.MathUtils.degToRad(delta(euler.yaw ?? 0, base.yaw)), -max, max)
        const tz = THREE.MathUtils.clamp(THREE.MathUtils.degToRad(delta(euler.roll ?? 0, base.roll)), -max, max)
        body.current.rotation.x = THREE.MathUtils.damp(body.current.rotation.x, tx, 3, dt)
        body.current.rotation.y = THREE.MathUtils.damp(body.current.rotation.y, ty, 3, dt)
        body.current.rotation.z = THREE.MathUtils.damp(body.current.rotation.z, tz, 3, dt)
      }
    }
  })

  return (
    <group ref={chute}>
      {/* anillo de anclaje: donde convergen las cuerdas, sobre el cuerpo */}
      <mesh position={[0, HARD_Y, 0]} rotation-x={Math.PI / 2}>
        <torusGeometry args={[0.12, 0.022, 8, 24]} />
        <meshStandardMaterial color="#22303f" roughness={0.5} metalness={0.4} />
      </mesh>

      {/* cuerdas: cilindros finos del borde del domo al anillo */}
      <group ref={cuerdas}>
        {segs.map((s, i) => (
          <mesh key={i} position={s.pos} rotation={s.rot}>
            <cylinderGeometry args={[0.016, 0.016, s.len, 6]} />
            <meshStandardMaterial color="#dbe4ee" metalness={0.45} roughness={0.4} transparent opacity={0.92} />
          </mesh>
        ))}
      </group>

      {/* ─ paracaídas: domo + borde + ventral ─ */}
      <group ref={dome} position={[0, DOME_Y, 0]}>
        <mesh scale={[1, 0.78, 1]}>
          <sphereGeometry args={[1.55, 36, 18, 0, Math.PI * 2, 0, Math.PI / 2]} />
          <meshStandardMaterial color="#e9eff7" roughness={0.55} metalness={0.05} side={THREE.DoubleSide} />
        </mesh>
        {/* gore decorativo: franja verde cada 90° */}
        {[0, 1, 2, 3].map(i => (
          <mesh key={i} rotation-y={(i / 4) * Math.PI * 2 + Math.PI / 4} scale={[1, 0.78, 1]}>
            <sphereGeometry args={[1.56, 8, 12, -0.22, 0.44, 0, Math.PI / 2]} />
            <meshStandardMaterial color="#3ddc84" roughness={0.6} side={THREE.DoubleSide} transparent opacity={0.85} />
          </mesh>
        ))}
        <mesh rotation-x={Math.PI / 2}>
          <torusGeometry args={[1.55, 0.035, 10, 48]} />
          <meshStandardMaterial color="#22303f" roughness={0.5} metalness={0.4} />
        </mesh>
        {/* herrajes visibles en el borde: las cuerdas sí están cosidas a la tela */}
        {Array.from({ length: N_CUERDAS }).map((_, i) => {
          const a = (i / N_CUERDAS) * Math.PI * 2
          return (
            <mesh key={`anchor-${i}`} position={[Math.cos(a) * 1.55, 0, Math.sin(a) * 1.55]}>
              <sphereGeometry args={[0.045, 8, 8]} />
              <meshStandardMaterial color="#22303f" roughness={0.45} metalness={0.5} />
            </mesh>
          )
        })}
        <mesh position={[0, 1.2, 0]} rotation-x={Math.PI / 2}>
          <torusGeometry args={[0.26, 0.03, 8, 24]} />
          <meshStandardMaterial color="#22303f" roughness={0.5} />
        </mesh>
      </group>

      {/* ─ cuerpo del cansat: pivota desde la tapa, no desde su centro ─ */}
      <group ref={body} position={[0, HARD_Y, 0]}>
        <group position={[0, -HARD_Y, 0]}>
        <mesh>
          <cylinderGeometry args={[0.42, 0.46, 1.15, 28]} />
          <meshStandardMaterial color="#1b2532" metalness={0.65} roughness={0.32} />
        </mesh>
        <mesh position={[0, 0.66, 0]}>
          <cylinderGeometry args={[0.34, 0.42, 0.18, 28]} />
          <meshStandardMaterial color="#22303f" metalness={0.5} roughness={0.4} />
        </mesh>
        <mesh position={[0, 0.18, 0]}>
          <cylinderGeometry args={[0.435, 0.435, 0.14, 28]} />
          <meshStandardMaterial color="#3ddc84" emissive="#1d9b58" emissiveIntensity={1.1} roughness={0.4} />
        </mesh>
        {/* rieles/paneles laterales */}
        {[0, 1, 2, 3].map(i => {
          const a = (i / 4) * Math.PI * 2 + Math.PI / 4
          return (
            <mesh key={i} position={[Math.cos(a) * 0.46, -0.05, Math.sin(a) * 0.46]} rotation-y={-a}>
              <boxGeometry args={[0.03, 0.72, 0.18]} />
              <meshStandardMaterial color="#2c3a4b" metalness={0.5} roughness={0.45} />
            </mesh>
          )
        })}
        {/* baliza de recuperación */}
        <mesh position={[0, 0.82, 0]}>
          <cylinderGeometry args={[0.05, 0.07, 0.12, 12]} />
          <meshStandardMaterial ref={beacon} color="#3a0d12" emissive="#ff4d5e" emissiveIntensity={2} />
        </mesh>
        {/* antena de telemetría */}
        <mesh position={[0.22, 1.15, 0]} rotation-z={-0.18}>
          <cylinderGeometry args={[0.012, 0.012, 0.85, 8]} />
          <meshStandardMaterial color="#8b9aab" metalness={0.7} roughness={0.3} />
        </mesh>
        <mesh position={[0.3, 1.56, 0]}>
          <sphereGeometry args={[0.045, 12, 12]} />
          <meshStandardMaterial color="#0b0e14" emissive="#7ee8b0" emissiveIntensity={1.6} />
        </mesh>
        {/* aletas inferiores */}
        {[0, 1, 2].map(i => {
          const a = (i / 3) * Math.PI * 2
          return (
            <mesh key={i} position={[Math.cos(a) * 0.48, -0.42, Math.sin(a) * 0.48]} rotation-y={-a}>
              <boxGeometry args={[0.03, 0.46, 0.3]} />
              <meshStandardMaterial color="#22303f" roughness={0.5} metalness={0.3} />
            </mesh>
          )
        })}
        {/* gimbal de cámara */}
        <group position={[0, -0.72, 0]}>
          <mesh>
            <boxGeometry args={[0.2, 0.16, 0.2]} />
            <meshStandardMaterial color="#111823" metalness={0.6} roughness={0.35} />
          </mesh>
          <mesh position={[0, -0.12, 0.06]} rotation-x={Math.PI / 2.4}>
            <cylinderGeometry args={[0.07, 0.09, 0.12, 16]} />
            <meshStandardMaterial color="#0b0e14" emissive="#3ddc84" emissiveIntensity={2.4} />
          </mesh>
        </group>
        <pointLight position={[0, 0.5, 0]} intensity={5} distance={7} decay={2} color="#3ddc84" />
        </group>
      </group>
    </group>
  )
}

/* ── Escena ────────────────────────────────────────────────────────────── */
function SceneRig({ targetY, stowed, landed, sol, euler, zero }: { targetY: number; stowed: boolean; landed: boolean; sol: boolean; euler: { roll: number; pitch: number; yaw: number } | null; zero: { roll: number; pitch: number; yaw: number } | null }) {
  const rig = useRef<THREE.Group>(null)
  const shadow = useRef<THREE.Mesh>(null)
  const lookY = useRef(3.2)
  const terra = useTerrain()
  const stars = useStars()
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches

  useEffect(() => () => {
    terra.dispose()
    stars.dispose()
  }, [terra, stars])

  useFrame((st, dt) => {
    const t = st.clock.elapsedTime
    const g = rig.current
    if (g) {
      g.position.y = THREE.MathUtils.damp(g.position.y, targetY, 1.7, dt)
      g.position.x = reduced ? 0 : Math.sin(t * 0.32) * 0.35
      g.position.z = reduced ? 0 : Math.cos(t * 0.27) * 0.25
      // El conjunto solo mece suavemente: la orientación real del MPU6050 se
      // aplica al cuerpo en CanSat, nunca al paracaídas.
      g.rotation.y += reduced ? 0 : dt * 0.16
      g.rotation.z = reduced ? 0 : Math.sin(t * 0.5) * 0.05
    }
    if (shadow.current && g) {
      const h = THREE.MathUtils.clamp((g.position.y - 1.4) / 8.4, 0, 1)
      shadow.current.scale.setScalar(0.55 + h * 1.6)
      ;(shadow.current.material as THREE.MeshBasicMaterial).opacity = 0.4 * (1 - h * 0.78)
      shadow.current.position.x = g.position.x
      shadow.current.position.z = g.position.z
    }
    if (!reduced) {
      /* Cámara de persecución: acompaña la altura del conjunto y lo mira
         levemente desde arriba. Antes la cámara quedaba fija y, en altitud
         alta, miraba el paracaídas desde abajo (se veía "dado vuelta"). */
      st.camera.position.x = THREE.MathUtils.damp(st.camera.position.x, 8.6 + st.pointer.x * 1.5, 2, dt)
      st.camera.position.y = THREE.MathUtils.damp(st.camera.position.y, targetY + 3.8 + st.pointer.y * 0.9, 2, dt)
      lookY.current = THREE.MathUtils.damp(lookY.current, targetY + 1.1, 2, dt)
      st.camera.lookAt(0, lookY.current, 0)
    }
  })

  return (
    <>
      <fog attach="fog" args={[sol ? '#edf1f4' : '#070a10', 22, 62]} />
      <ambientLight intensity={0.55} />
      <directionalLight position={[7, 15, 6]} intensity={1.15} color="#dfe9ff" />
      <pointLight position={[-8, 4, -6]} intensity={2.4} color="#3f8fd1" distance={40} />

      {!sol && (
        <points geometry={stars}>
          <pointsMaterial size={0.09} color="#bcd8ff" transparent opacity={0.75} depthWrite={false} sizeAttenuation />
        </points>
      )}

      <mesh geometry={terra}>
        <meshStandardMaterial color={sol ? '#c7d2da' : '#0d141d'} flatShading roughness={0.95} metalness={0.05} />
      </mesh>
      <mesh geometry={terra} position-y={0.03}>
        <meshBasicMaterial color={sol ? '#0c7a45' : '#3ddc84'} wireframe transparent opacity={sol ? 0.14 : 0.08} />
      </mesh>

      <mesh ref={shadow} rotation-x={-Math.PI / 2} position-y={0.12}>
        <circleGeometry args={[1.05, 32]} />
        <meshBasicMaterial color="#000000" transparent opacity={0.35} depthWrite={false} />
      </mesh>

      <mesh position={[0, 6.4, 0]}>
        <cylinderGeometry args={[0.014, 0.014, 11.5, 6]} />
        <meshBasicMaterial color="#3ddc84" transparent opacity={0.22} />
      </mesh>

      <group ref={rig} position={[0, 9, 0]}>
        <CanSat stowed={stowed} landed={landed} euler={euler} zero={zero} />
      </group>
    </>
  )
}

/* ── Perfil SVG de respaldo (sin WebGL) ────────────────────────────────── */
function FallbackProfile() {
  const frames = useMission(s => s.frames)
  const selected = useMission(s => s.selected)
  const select = useMission(s => s.select)
  if (!frames.length) return <div className="grid h-full place-items-center text-xs text-muted-foreground">Sin telemetría todavía.</div>
  const alts = frames.map(f => Number(f.alt_m) || 0)
  const aMax = Math.max(...alts, 1)
  const aMin = Math.min(...alts, 0)
  const pts = frames.map((f, i) => {
    const x = 8 + (i / Math.max(1, frames.length - 1)) * 84
    const y = 8 + (1 - ((Number(f.alt_m) || 0) - aMin) / Math.max(1, aMax - aMin)) * 84
    return { f, x, y }
  })
  return (
    <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="h-full w-full">
      <polyline points={pts.map(p => `${p.x},${p.y}`).join(' ')} fill="none" stroke="#3ddc84" strokeWidth={0.6} strokeDasharray="2 1.4" />
      {pts.map(p => (
        <circle
          key={p.f.src} cx={p.x} cy={p.y} r={p.f.src === selected ? 2 : 1.2}
          fill={p.f.src === selected ? '#3ddc84' : '#6b7a8c'}
          className="cursor-pointer" onClick={() => select(p.f.src)}
        />
      ))}
    </svg>
  )
}

/* ── Panel completo ────────────────────────────────────────────────────── */
export function DescentScene({ telemetry }: { telemetry?: LiveState }) {
  const frames = useMission(s => s.frames)
  const selected = useMission(s => s.selected)
  const select = useMission(s => s.select)
  const [playing, setPlaying] = useState(false)
  const [live, setLive] = useState(false)
  const ok = useMemo(() => webglOK(), [])
  const wrap = useRef<HTMLDivElement>(null)
  const [inView, setInView] = useState(true)
  const presenting = useMission(s => s.present.on)
  const jurado = useMission(s => s.jurado)
  const sol = useMission(s => s.sol)
  const summary = useMission(s => s.summary)
  const p0_hPa = useMission(s => s.p0_hPa)
  const mpuZero = useMission(s => s.mpuZero)
  const liveEuler = useLiveAttitude(telemetry ?? null)
  const liveData = telemetry?.data ?? null
  const liveAgeS = liveData?.age_s ?? telemetry?.status?.age_s ?? null
  const liveFresh = liveAgeS !== null && liveAgeS <= 5
  // No mostrar un valor viejo como si fuera la lectura actual en la tarjeta
  // de espera; si el enlace está caído, las métricas quedan en guion.
  const liveSnapshot = liveFresh ? liveData : null
  const liveRssi = liveSnapshot?.rssi ?? null

  useEffect(() => {
    const el = wrap.current
    if (!el || !('IntersectionObserver' in window)) return
    const io = new IntersectionObserver(en => setInView(en.some(e => e.isIntersecting)), { threshold: 0 })
    io.observe(el)
    return () => io.disconnect()
  }, [])
  useEffect(() => () => { fly.on = false }, [])

  const alts = frames.map(f => Number(f.alt_m) || 0)
  const altMax = frames.length ? Math.max(...alts) : 250
  const liveFrame = frames.length ? frames[frames.length - 1] : null
  const sel = frames.find(f => f.src === selected)
  const focus = playing || !live ? sel ?? null : liveFrame
  const alt = focus ? Number(focus.alt_m) || 0 : altMax
  // Escala 0 → techo redondeado (mínimo 20 m): con una captura estática
  // (10 m fijos) los ticks no colapsan todos en el mismo valor.
  const escalaMax = Math.max(20, Math.ceil(altMax / 10) * 10)

  /* Euler: demo oscilador suave cuando no hay gyro real del MPU6050.
     El contrato del protocolo expresa roll/pitch/yaw en GRADOS. */
  const euler = useMemo(() => {
    // Prioridad: actitud viva del RX (MPU6050). Si no hay enlace, cae al
    // frame seleccionado y, por ultimo, al oscilador de demo.
    if (liveEuler) return liveEuler
    // Si el frame trae euler del MPU6050, úsalo directo (grados).
    if (focus?.euler?.roll != null) {
      return {
        roll: focus.euler.roll ?? 0,
        pitch: focus.euler.pitch ?? 0,
        yaw: focus.euler.yaw ?? 0,
      }
    }

    const progress = focus
      ? (focus.t_s ?? 0) / Math.max(1e-9, (frames[frames.length - 1]?.t_s) ?? 1)
      : 0
    const sin = Math.sin, cos = Math.cos, PI = Math.PI
    const toDeg = 180 / PI
    return {
      roll: (sin(progress * PI * 3.7 + 1.2) * 0.09 + cos(progress * PI * 2.1 + 0.5) * 0.035) * toDeg,
      pitch: (cos(progress * PI * 2.9 + 0.8) * 0.07 + sin(progress * PI * 4.3 + 2) * 0.025) * toDeg,
      yaw: (sin(progress * PI * 1.5 + 2.6) * 0.11 + cos(progress * PI * 3.1 + 0.8) * 0.045) * toDeg,
    }
  }, [focus, frames, liveEuler])

  /* Altitud calibrada: 44330 × (1 − (p/p₀)^(1/5.2558)).
     Usa la presión cruda del frame (p_hpa del protocolo) con el p₀
     calibrado por el usuario en la card QNH de Sampling. */
  const altCalibrada = (() => {
    if (!focus || !p0_hPa) return alt
    if (focus.p_hpa == null) return alt
    const p = focus.p_hpa
    if (p <= 0) return alt
    // Evita NaN cuando p ≈ p₀ (en tierra)
    const ratio = Math.max(0, Math.min(1, p / p0_hPa))
    const power = 1 / 5.2558
    return 44330 * (1 - Math.pow(ratio, power))
  })()

  // Usa la altitud calibrada para la escena 3D y la regla visual
  const normCal = Math.min(1, Math.max(0, (altCalibrada ?? alt) / escalaMax))

  // ▶ Descenso: reproduce la misión sin robar el scroll de la página.
  useEffect(() => {
    if (!playing) { fly.on = false; return }
    fly.on = true
    wrap.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    const id = window.setInterval(() => {
      const st = useMission.getState()
      const list = st.frames
      if (!list.length) { setPlaying(false); return }
      const i = list.findIndex(f => f.src === st.selected)
      if (i < 0 || i >= list.length - 1) { setPlaying(false); return }
      st.select(list[i + 1].src)
    }, 700)
    return () => window.clearInterval(id)
  }, [playing])

  const ticks = [1, 0.75, 0.5, 0.25, 0].map(p => Math.round(escalaMax * p))
  const phase = missionPhase(frames, summary)
  // El paracaídas se pliega SOLO en el ascenso real. Antes 'sin-tlm' también
  // lo plegaba: con un dropout de telemetría la tela se encogía a mitad del
  // descenso (bug visual reportado en el ensayo del 2026-10-03).
  const stowed = phase.id === 'ascenso'
  // El paracaídas sigue al FRAME que se está mirando (focus), no al resumen de
  // la misión: en post-vuelo se puede estar viendo un frame de descenso a
  // 108 m y debe verse desplegado con las cuerdas sosteniendo el CanSat.
  // Durante la reproducción no se considera aterrizado: así se ve el descenso
  // aun cuando el altímetro de mesa haya quedado plano.
  const landed = !playing && alt <= 3
  const frameIdx = focus ? frames.findIndex(f => f.src === focus.src) : -1
  const playbackY = playing && frameIdx >= 0
    ? 1.5 + (1 - frameIdx / Math.max(1, frames.length - 1)) * 8.2
    : null
  const targetY = playing ? (playbackY ?? 1.5) : landed ? 0.8 : 1.5 + normCal * 8.2

  return (
    <Card className="flex h-full flex-col overflow-hidden">
      <span className="corners" />
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border/50 px-5 py-2.5">
        <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">
          <Scramble text="Descenso 3D · corredor" />
          <span className="ml-2 font-normal normal-case tracking-normal text-muted-foreground/55">
            {frames.length ? `${frames.length} frames de la Pi` : 'esperando frames de la Pi'}
          </span>
        </h2>
        <div className="flex items-center gap-2">
          <span className="hidden font-mono text-[10.5px] text-muted-foreground/70 md:inline">
            {ok ? 'webgl · three.js' : 'modo compatibilidad'}
          </span>
          <Button
            variant="outline" size="sm"
            className={`h-7 gap-1.5 text-xs ${live ? 'border-[#ff4d5e]/50 text-[#ff8f9b] hover:bg-[#ff4d5e]/10' : ''}`}
            title="Seguir el último frame que llega del pipeline (vuelo real con GPS/IMU)"
            onClick={() => setLive(v => !v)}
            disabled={!frames.length}
          >
            <span className={`size-1.5 rounded-full ${live ? 'animate-pulse bg-[#ff4d5e]' : 'bg-[#6b7a8c]'}`} />
            {live ? 'En vivo' : 'Live'}
          </Button>
          <Button
            variant="outline" size="sm" className="h-7 gap-1.5 text-xs"
            title="Reproducir el descenso completo (selecciona frames en orden)"
            onClick={() => {
              if (!playing && frames.length) select(frames[0].src)
              setPlaying(p => !p)
            }}
            disabled={!frames.length}
          >
            {playing ? <Pause className="size-3" /> : <Play className="size-3" />}
            {playing ? 'Pausar' : 'Descenso'}
          </Button>
        </div>
      </div>

      <div ref={wrap} className="relative min-h-[360px] flex-1 md:min-h-[440px]">
        {ok && frames.length > 0 ? (
          <Canvas
            frameloop={inView && !presenting && !jurado ? 'always' : 'never'}
            dpr={[1, 1.75]}
            gl={{ alpha: true, antialias: true, powerPreference: 'high-performance' }}
            camera={{ position: [8.4, 4.6, 11.2], fov: 42 }}
            className="!absolute !inset-0"
          >
            <SceneRig targetY={targetY} stowed={stowed} landed={landed} sol={sol} euler={euler} zero={mpuZero} />
          </Canvas>
        ) : !ok && frames.length > 0 ? (
          <div className="absolute inset-0 p-6"><FallbackProfile /></div>
        ) : null}

        {/* regla de altitud */}
        <div className="pointer-events-none absolute bottom-4 left-4 top-4 w-12">
          <div className="relative h-full border-l border-dashed border-[#3ddc84]/25">
            {ticks.map((t, i) => (
              <span
                key={i}
                className="absolute left-0 -translate-y-1/2 pl-2 font-mono text-[9.5px] text-muted-foreground/70"
                style={{ top: `${(1 - [1, 0.75, 0.5, 0.25, 0][i]) * 100}%` }}
              >
                {t} m
              </span>
            ))}
            <motion.span
              className="absolute left-[-4px] size-2 rounded-full bg-[#3ddc84] shadow-[0_0_10px_2px_rgba(61,220,132,.6)]"
              animate={{ top: `${(1 - normCal) * 100}%` }}
              transition={{ type: 'spring', stiffness: 120, damping: 20 }}
            />
          </div>
        </div>

        {/* progreso del ▶ Descenso: deja claro que avanza aunque la captura
            de banco tenga una altitud casi constante. */}
        {playing && focus && (
          <div className="pointer-events-none absolute inset-x-4 bottom-3 z-10">
            <div className="mb-1 flex items-center justify-between gap-3 font-mono text-[9.5px] text-muted-foreground">
              <span className="rounded-full border border-[#3ddc84]/35 bg-[#071116]/85 px-2 py-0.5 text-[#7ee8b0]">
                reproduciendo · frame {Math.max(1, frameIdx + 1)}/{frames.length}
              </span>
              <span>t {num(focus.t_s, 1)} s · alt {num(altCalibrada, 1)} m</span>
            </div>
            <div className="h-1 overflow-hidden rounded-full bg-white/10">
              <motion.div
                className="h-full rounded-full bg-[#3ddc84]"
                initial={false}
                animate={{ width: `${((frameIdx + 1) / Math.max(1, frames.length)) * 100}%` }}
                transition={{ type: 'spring', stiffness: 120, damping: 24 }}
              />
            </div>
          </div>
        )}

        {!frames.length && (
          <div className="absolute inset-0 z-10 grid place-items-center bg-[#071116] p-6">
            <div className="w-full max-w-xl">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/50 pb-3">
                <span className="flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">
                  <Box className="size-4" /> Sin frames del pipeline
                </span>
                <span className={`font-mono text-[10px] ${liveFresh ? 'text-[#3ddc84]' : 'text-[#ffb020]'}`}>
                  {liveFresh ? `enlace RX activo · hace ${Math.round(liveAgeS ?? 0)} s` : 'sin enlace RX'}
                </span>
              </div>
              <h3 className="mt-4 text-[22px] font-semibold tracking-[-0.03em]">
                Esperando la imagen del descenso
              </h3>
              <p className="mt-2 max-w-[46ch] text-xs leading-relaxed text-muted-foreground">
                {liveFresh
                  ? 'La telemetría LoRa ya está llegando. El 3D se llena cuando la Pi publique frames del pipeline.'
                  : 'Iniciá la consola de enlace y encendé la TX. El panel de control confirma cada comando por ACK.'}
              </p>
              <div className="mt-5 grid grid-cols-2 gap-x-5 gap-y-3 sm:grid-cols-4">
                {[
                  ['ALT', num(liveSnapshot?.alt_m, 1, ' m')],
                  ['P', num(liveSnapshot?.p_hPa, 1, ' hPa')],
                  ['T', num(liveSnapshot?.temp_C, 1, ' °C')],
                  ['RSSI', num(liveRssi, 0, ' dBm')],
                ].map(([label, value]) => (
                  <span key={label} className="flex flex-col gap-1">
                    <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-muted-foreground/70">{label}</span>
                    <span className="font-mono text-[15px] font-semibold tabular-nums text-foreground/90">{value}</span>
                  </span>
                ))}
              </div>
              <p className="mt-5 font-mono text-[9.5px] text-muted-foreground/60">
                La tira de enlace superior muestra el resto de los valores del RX.
              </p>
            </div>
          </div>
        )}
      </div>
    </Card>
  )
}
