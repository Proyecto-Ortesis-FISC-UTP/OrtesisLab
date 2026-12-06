import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { PatternBand } from "../api/types";
import { actions, useStore } from "../state/orthosisStore";
import { loadMesh, type LoadedMesh } from "./meshLoader";

type Status = "vacio" | "cargando" | "listo" | "error";

function buildGeometry(mesh: LoadedMesh): THREE.BufferGeometry {
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(mesh.positions, 3));
  geometry.setAttribute("normal", new THREE.BufferAttribute(mesh.normals, 3));
  geometry.computeBoundingSphere();
  return geometry;
}

const EMPTY_BANDS: PatternBand[] = [];

/** Visor 3D: dibuja la malla con WebGL y captura los clics para trazar lineas. */
export function Viewer() {
  const host = useRef<HTMLDivElement>(null);
  const three = useRef<{
    scene: THREE.Scene;
    camera: THREE.PerspectiveCamera;
    renderer: THREE.WebGLRenderer;
    controls: OrbitControls;
    render: () => void;
    main: THREE.Mesh | null;
    compare: THREE.Mesh | null;
    draft: THREE.Group;
    bands: THREE.Group;
    framedFor: string;
  } | null>(null);

  const viewStage = useStore((s) => s.view.stage);
  const compareWith = useStore((s) => s.view.compareWith);
  const revision = useStore((s) => s.meshRevision);
  const originPath = useStore((s) => s.origin?.path ?? null);
  const tracing = useStore((s) => s.line.tracing);
  const draft = useStore((s) => s.line.draft);
  const bandPicking = useStore((s) => s.band.picking);
  const draftStart = useStore((s) => s.band.draftStart);
  const bandCurves = useStore((s) => s.band.curves);
  const bands = useStore((s) => s.config?.tramos) ?? EMPTY_BANDS;

  const [status, setStatus] = useState<Status>("vacio");
  const [message, setMessage] = useState<string>("");
  const [stale, setStale] = useState(false);
  const [info, setInfo] = useState<{ triangles: number; stage: string } | null>(null);
  const tracingRef = useRef(tracing);
  tracingRef.current = tracing;
  const bandPickingRef = useRef(bandPicking);
  bandPickingRef.current = bandPicking;

  // --- escena (una vez) ---------------------------------------------------
  useEffect(() => {
    const el = host.current;
    if (!el) return;
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x14181d);
    const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100000);
    camera.position.set(0, -200, 120);
    camera.up.set(0, 0, 1);
    scene.add(new THREE.HemisphereLight(0xffffff, 0x303844, 1.1));
    const key = new THREE.DirectionalLight(0xffffff, 1.4);
    key.position.set(1, -1, 2);
    scene.add(key);
    const draftGroup = new THREE.Group();
    scene.add(draftGroup);
    const bandsGroup = new THREE.Group();
    scene.add(bandsGroup);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = false;
    const render = () => renderer.render(scene, camera);
    controls.addEventListener("change", render);

    const resize = () => {
      const { clientWidth: w, clientHeight: h } = el;
      if (!w || !h) return;
      renderer.setSize(w, h);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      render();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(el);
    resize();

    // Un clic sin arrastre sobre la malla fija un extremo de tramo o un punto de linea.
    let downAt: { x: number; y: number } | null = null;
    const onDown = (e: PointerEvent) => (downAt = { x: e.clientX, y: e.clientY });
    const onUp = (e: PointerEvent) => {
      const t = three.current;
      const activePick = bandPickingRef.current !== null || tracingRef.current;
      if (!downAt || !t || !activePick || !t.main) return;
      if (Math.hypot(e.clientX - downAt.x, e.clientY - downAt.y) > 4) return;
      const rect = renderer.domElement.getBoundingClientRect();
      const ndc = new THREE.Vector2(
        ((e.clientX - rect.left) / rect.width) * 2 - 1,
        -(((e.clientY - rect.top) / rect.height) * 2 - 1),
      );
      const raycaster = new THREE.Raycaster();
      raycaster.setFromCamera(ndc, camera);
      const hit = raycaster.intersectObject(t.main, false)[0];
      if (!hit) return;
      const pt: [number, number, number] = [hit.point.x, hit.point.y, hit.point.z];
      if (bandPickingRef.current !== null) void actions.pickBandPoint(pt);
      else actions.addLinePoint(pt);
    };
    renderer.domElement.addEventListener("pointerdown", onDown);
    renderer.domElement.addEventListener("pointerup", onUp);

    three.current = {
      scene,
      camera,
      renderer,
      controls,
      render,
      main: null,
      compare: null,
      draft: draftGroup,
      bands: bandsGroup,
      framedFor: "",
    };
    return () => {
      observer.disconnect();
      renderer.domElement.removeEventListener("pointerdown", onDown);
      renderer.domElement.removeEventListener("pointerup", onUp);
      controls.dispose();
      renderer.dispose();
      renderer.domElement.remove();
      three.current = null;
    };
  }, []);

  // --- malla principal ----------------------------------------------------
  useEffect(() => {
    let cancelled = false;
    const t = three.current;
    if (!t) return;
    if (!originPath) {
      if (t.main) {
        t.scene.remove(t.main);
        t.main.geometry.dispose();
        t.main = null;
        t.render();
      }
      setStatus("vacio");
      setInfo(null);
      return;
    }
    setStatus("cargando");
    loadMesh(viewStage)
      .then((mesh) => {
        if (cancelled || !three.current) return;
        if (t.main) {
          t.scene.remove(t.main);
          t.main.geometry.dispose();
        }
        const material = new THREE.MeshStandardMaterial({
          color: mesh.stale ? 0xb9a46a : 0x8fb4d9,
          roughness: 0.65,
          metalness: 0.05,
          side: THREE.DoubleSide,
        });
        t.main = new THREE.Mesh(buildGeometry(mesh), material);
        t.scene.add(t.main);
        const center = new THREE.Vector3(
          (mesh.min[0] + mesh.max[0]) / 2,
          (mesh.min[1] + mesh.max[1]) / 2,
          (mesh.min[2] + mesh.max[2]) / 2,
        );
        const size = Math.max(mesh.max[0] - mesh.min[0], mesh.max[1] - mesh.min[1], mesh.max[2] - mesh.min[2], 1);
        if (t.framedFor !== originPath) {
          t.framedFor = originPath;
          t.controls.target.copy(center);
          t.camera.position.copy(center).add(new THREE.Vector3(0, -size * 2, size * 1.1));
          t.camera.near = size / 100;
          t.camera.far = size * 100;
          t.camera.updateProjectionMatrix();
          t.controls.update();
        }
        t.render();
        setStale(mesh.stale);
        setInfo({ triangles: mesh.triangles, stage: viewStage });
        setStatus("listo");
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setStatus("error");
        setMessage(error instanceof Error ? error.message : "No se pudo cargar la malla.");
        setInfo(null);
      });
    return () => {
      cancelled = true;
    };
  }, [viewStage, revision, originPath]);

  // --- capa de comparacion ------------------------------------------------
  useEffect(() => {
    let cancelled = false;
    const t = three.current;
    if (!t) return;
    const clear = () => {
      if (t.compare) {
        t.scene.remove(t.compare);
        t.compare.geometry.dispose();
        t.compare = null;
      }
    };
    clear();
    if (!compareWith || !originPath) {
      t.render();
      return;
    }
    loadMesh(compareWith)
      .then((mesh) => {
        if (cancelled) return;
        clear();
        const material = new THREE.MeshBasicMaterial({ color: 0xe0a458, wireframe: true, transparent: true, opacity: 0.35 });
        t.compare = new THREE.Mesh(buildGeometry(mesh), material);
        t.scene.add(t.compare);
        t.render();
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [compareWith, revision, originPath]);

  // --- puntos de la linea en trazado --------------------------------------
  useEffect(() => {
    const t = three.current;
    if (!t) return;
    t.draft.clear();
    const radius = (t.main?.geometry.boundingSphere?.radius ?? 50) / 80;
    for (const p of draft) {
      const dot = new THREE.Mesh(new THREE.SphereGeometry(radius, 12, 12), new THREE.MeshBasicMaterial({ color: 0xff5a5f }));
      dot.position.set(p[0], p[1], p[2]);
      t.draft.add(dot);
    }
    if (draft.length > 1) {
      const line = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints(draft.map((p) => new THREE.Vector3(p[0], p[1], p[2]))),
        new THREE.LineBasicMaterial({ color: 0xff5a5f }),
      );
      t.draft.add(line);
    }
    t.render();
  }, [draft]);

  // --- curvas de tramos desde el servidor ---------------------------------
  useEffect(() => {
    if (originPath && bands.length > 0) void actions.refreshBandCurves();
  }, [bands, revision, originPath]);

  // --- marcadores y curvas de tramos --------------------------------------
  useEffect(() => {
    const t = three.current;
    if (!t) return;
    t.bands.clear();
    const radius = (t.main?.geometry.boundingSphere?.radius ?? 50) / 55;
    const addDot = (p: [number, number, number], color: number) => {
      const dot = new THREE.Mesh(
        new THREE.SphereGeometry(radius, 14, 14),
        new THREE.MeshBasicMaterial({ color }),
      );
      dot.position.set(p[0], p[1], p[2]);
      t.bands.add(dot);
    };
    const addCurve = (pts: [number, number, number][], color: number) => {
      if (pts.length < 2) return;
      const line = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints(pts.map((p) => new THREE.Vector3(p[0], p[1], p[2]))),
        new THREE.LineBasicMaterial({ color }),
      );
      t.bands.add(line);
    };
    if (draftStart) addDot(draftStart, 0x4cd964);
    for (const band of bands) {
      addDot(band.inicio, 0x4cd964);
      addDot(band.fin, 0xff5a5f);
      const curves = bandCurves[band.id];
      if (curves) {
        addCurve(curves.curva_inicio, 0x4cd964);
        addCurve(curves.curva_fin, 0xff5a5f);
      }
    }
    t.render();
  }, [bands, bandCurves, draftStart, status]);

  return (
    <div className="viewer" data-testid="viewer" data-status={status} data-stage={info?.stage ?? ""} data-triangles={info?.triangles ?? 0}>
      <div
        ref={host}
        className="viewer-canvas"
        style={{ cursor: tracing || bandPicking !== null ? "crosshair" : "grab" }}
      />
      {status === "vacio" && <div className="viewer-overlay">Importa un STL para empezar.</div>}
      {status === "cargando" && <div className="viewer-overlay subtle">Cargando malla...</div>}
      {status === "error" && <div className="viewer-overlay warn">{message}</div>}
      {status === "listo" && stale && (
        <div className="viewer-banner warn">Esta malla esta obsoleta: cambiaron sus parametros o su entrada.</div>
      )}
      {info && (
        <div className="viewer-info">
          {info.stage} · {info.triangles.toLocaleString("es")} caras
        </div>
      )}
    </div>
  );
}
