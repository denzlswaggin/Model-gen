import { useEffect, useRef } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";

/** Shows a generated part's mesh: drag to turn, scroll to zoom. */
export function Viewer({ stl }: { stl: ArrayBuffer }) {
  const host = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const element = host.current;
    if (!element) return;

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    element.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.add(new THREE.HemisphereLight(0xffffff, 0x8892b0, 1.5));
    const key = new THREE.DirectionalLight(0xffffff, 2.2);
    scene.add(key);

    // Parts are built with their axis on Z; keep Z up so they sit as drawn.
    const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 10000);
    camera.up.set(0, 0, 1);

    const geometry = new STLLoader().parse(stl);
    geometry.computeVertexNormals();
    geometry.center();
    geometry.computeBoundingSphere();
    const radius = geometry.boundingSphere?.radius ?? 50;
    const material = new THREE.MeshStandardMaterial({ color: 0x2347ff, roughness: 0.45, metalness: 0.05 });
    scene.add(new THREE.Mesh(geometry, material));

    const direction = new THREE.Vector3(0.55, -0.75, 0.7).normalize();
    camera.position.copy(direction.multiplyScalar(radius * 3.4));
    camera.near = radius / 50;
    camera.far = radius * 50;
    key.position.set(radius * 2, -radius * 3, radius * 4);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.minDistance = radius * 1.3;
    controls.maxDistance = radius * 8;

    const resize = () => {
      const { clientWidth: width, clientHeight: height } = element;
      renderer.setSize(width, height);
      camera.aspect = width / Math.max(height, 1);
      camera.updateProjectionMatrix();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    resize();

    renderer.setAnimationLoop(() => {
      controls.update();
      renderer.render(scene, camera);
    });

    return () => {
      renderer.setAnimationLoop(null);
      observer.disconnect();
      controls.dispose();
      geometry.dispose();
      material.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [stl]);

  return <div ref={host} className="viewer" role="img" aria-label="3D model of the part" />;
}
