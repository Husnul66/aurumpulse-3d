"use client";

import { useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";

type GoldBarModelProps = {
  speed?: number;
  accent?: string;
  focus?: number;
};

function createStampTexture() {
  if (typeof document === "undefined") return null;

  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 256;
  const context = canvas.getContext("2d");
  if (!context) return null;

  context.clearRect(0, 0, canvas.width, canvas.height);
  context.strokeStyle = "rgba(91, 56, 8, 0.75)";
  context.lineWidth = 3;
  context.strokeRect(32, 24, 448, 208);
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.fillStyle = "rgba(83, 49, 7, 0.82)";
  context.font = "italic 600 43px Georgia, serif";
  context.fillText("FINE GOLD", 256, 83);
  context.font = "600 27px Georgia, serif";
  context.fillText("999.9", 256, 132);
  context.font = "600 20px Georgia, serif";
  context.fillText("NET WT  ·  1000 g", 256, 181);

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

function createCoinFaceTexture() {
  if (typeof document === "undefined") return null;

  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 256;
  const context = canvas.getContext("2d");
  if (!context) return null;

  const gradient = context.createLinearGradient(0, 0, 256, 256);
  gradient.addColorStop(0, "#ffe99a");
  gradient.addColorStop(1, "#d78d12");
  context.fillStyle = gradient;
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.strokeStyle = "#8a570f";
  context.lineWidth = 8;
  context.strokeRect(16, 16, 224, 224);
  context.fillStyle = "#70430b";
  context.font = "bold 112px Georgia, serif";
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.fillText("Au", 128, 132);

  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

function GoldCoin({
  position,
  scale,
  spinSpeed,
  phase,
  sideMaterial,
  rimMaterial,
  faceMaterial,
}: {
  position: [number, number, number];
  scale: number;
  spinSpeed: number;
  phase: number;
  sideMaterial: THREE.MeshPhysicalMaterial;
  rimMaterial: THREE.MeshPhysicalMaterial;
  faceMaterial: THREE.MeshPhysicalMaterial;
}) {
  const coin = useRef<THREE.Group>(null);

  useFrame((state, delta) => {
    if (!coin.current) return;
    const time = state.clock.elapsedTime + phase;
    coin.current.rotation.y += delta * spinSpeed;
    coin.current.rotation.z = Math.sin(time * 0.45) * 0.08;
    coin.current.position.y = position[1] + Math.sin(time * 0.6) * 0.04;
  });

  return (
    <group ref={coin} position={position} scale={scale}>
      <mesh rotation={[Math.PI / 2, 0, 0]} castShadow receiveShadow>
        <cylinderGeometry args={[0.5, 0.5, 0.12, 64]} />
        <primitive object={sideMaterial} attach="material" />
      </mesh>
      <mesh position={[0, 0, 0.066]}>
        <circleGeometry args={[0.39, 64]} />
        <primitive object={faceMaterial} attach="material" />
      </mesh>
      <mesh position={[0, 0, 0.072]}>
        <torusGeometry args={[0.43, 0.035, 12, 64]} />
        <primitive object={rimMaterial} attach="material" />
      </mesh>
    </group>
  );
}

function GoldIngot({
  geometry,
  material,
  stampMaterial,
  position,
  rotation,
  scale,
}: {
  geometry: THREE.ExtrudeGeometry;
  material: THREE.MeshPhysicalMaterial;
  stampMaterial: THREE.MeshBasicMaterial;
  position: [number, number, number];
  rotation: [number, number, number];
  scale: number;
}) {
  return (
    <group position={position} rotation={rotation} scale={scale}>
      <mesh castShadow receiveShadow geometry={geometry} position={[0, 0, -0.27]} material={material} />
      <mesh position={[0, 0, 0.365]} renderOrder={1}>
        <planeGeometry args={[2.3, 1.15]} />
        <primitive object={stampMaterial} attach="material" />
      </mesh>
      <mesh position={[0, 0.62, 0.363]}>
        <boxGeometry args={[1.5, 0.018, 0.012]} />
        <meshStandardMaterial color="#fff0a8" metalness={0.82} roughness={0.22} />
      </mesh>
    </group>
  );
}

export default function GoldBarModel({
  speed = 0.26,
  accent = "#D4AF37",
  focus = 0,
}: GoldBarModelProps) {
  const group = useRef<THREE.Group>(null);
  const geometry = useMemo(() => {
    const shape = new THREE.Shape();
    shape.moveTo(-1.4, -0.75);
    shape.lineTo(1.4, -0.75);
    shape.lineTo(1.4, 0.75);
    shape.lineTo(-1.4, 0.75);
    shape.closePath();
    return new THREE.ExtrudeGeometry(shape, {
      depth: 0.54,
      bevelEnabled: true,
      bevelSegments: 5,
      steps: 1,
      bevelSize: 0.1,
      bevelThickness: 0.09,
      curveSegments: 8,
    });
  }, []);
  const goldMaterial = useMemo(
    () =>
      new THREE.MeshPhysicalMaterial({
        color: new THREE.Color(accent).lerp(new THREE.Color("#F7D15A"), 0.7),
        metalness: 0.76,
        roughness: 0.17,
        clearcoat: 0.9,
        clearcoatRoughness: 0.12,
        envMapIntensity: 1.7,
        emissive: "#4A3108",
        emissiveIntensity: 0.08,
      }),
    [accent]
  );
  const coinFaceTexture = useMemo(() => createCoinFaceTexture(), []);
  const coinSideMaterial = useMemo(
    () =>
      new THREE.MeshPhysicalMaterial({
        color: "#E9AD2F",
        metalness: 0.88,
        roughness: 0.2,
        clearcoat: 0.65,
      }),
    []
  );
  const coinRimMaterial = useMemo(
    () =>
      new THREE.MeshPhysicalMaterial({
        color: "#FFF0A3",
        metalness: 0.9,
        roughness: 0.16,
      }),
    []
  );
  const coinFaceMaterial = useMemo(
    () =>
      new THREE.MeshPhysicalMaterial({
        color: "#FFD66B",
        map: coinFaceTexture,
        metalness: 0.72,
        roughness: 0.24,
      }),
    [coinFaceTexture]
  );
  const stampTexture = useMemo(() => createStampTexture(), []);
  const stampMaterial = useMemo(
    () =>
      new THREE.MeshBasicMaterial({
        map: stampTexture,
        transparent: true,
        opacity: 0.88,
        depthWrite: false,
        toneMapped: false,
        polygonOffset: true,
        polygonOffsetFactor: -1,
      }),
    [stampTexture]
  );

  useFrame((state, delta) => {
    if (!group.current) return;
    group.current.rotation.y += delta * speed * 1.4;
    group.current.rotation.x = -0.1 + Math.sin(state.clock.elapsedTime * 0.24) * 0.025;
    group.current.rotation.z = Math.sin(state.clock.elapsedTime * 0.28) * 0.025;
    group.current.position.y = Math.sin(state.clock.elapsedTime * 0.4) * 0.06;
  });

  return (
    <group scale={focus === 2 ? 1.3 : 1.22}>
      <group ref={group}>
        <GoldIngot
          geometry={geometry}
          material={goldMaterial}
          stampMaterial={stampMaterial}
          position={[0, 0, 0]}
          rotation={[0.06, -0.08, 0.05]}
          scale={1}
        />
      </group>
      <GoldCoin
        position={[2.35, 0, -0.65]}
        scale={0.9}
        spinSpeed={speed * 0.45}
        phase={0}
        sideMaterial={coinSideMaterial}
        rimMaterial={coinRimMaterial}
        faceMaterial={coinFaceMaterial}
      />
      <GoldCoin
        position={[-2.35, 0, -0.65]}
        scale={0.7}
        spinSpeed={speed * 0.3}
        phase={1.4}
        sideMaterial={coinSideMaterial}
        rimMaterial={coinRimMaterial}
        faceMaterial={coinFaceMaterial}
      />
      <GoldCoin
        position={[0, 1.6, -0.65]}
        scale={0.7}
        spinSpeed={speed * 0.25}
        phase={3}
        sideMaterial={coinSideMaterial}
        rimMaterial={coinRimMaterial}
        faceMaterial={coinFaceMaterial}
      />
      <GoldCoin
        position={[0, -1.6, -0.65]}
        scale={0.7}
        spinSpeed={speed * 0.28}
        phase={4.6}
        sideMaterial={coinSideMaterial}
        rimMaterial={coinRimMaterial}
        faceMaterial={coinFaceMaterial}
      />
    </group>
  );
}
