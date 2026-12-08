"use client";

import React, { useMemo, useRef } from "react";
import * as THREE from "three";
import { useFrame } from "@react-three/fiber";

type BitcoinModelProps = {
  speed?: number;
  accent?: string;
  focus?: number;
  subMode?: string;
};

function createBitcoinSurfaceTextures() {
  if (typeof document === "undefined") {
    return { colorMap: null, bumpMap: null, roughnessMap: null };
  }

  const size = 1024;
  const cx = size / 2;
  const cy = size / 2;

  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d")!;

  ctx.fillStyle = "#7a7a7a";
  ctx.fillRect(0, 0, size, size);

  ctx.beginPath();
  ctx.arc(cx, cy, 435, 0, Math.PI * 2);
  ctx.fillStyle = "#626262";
  ctx.fill();

  const drawRing = (radius: number, width: number, color: string) => {
    ctx.beginPath();
    ctx.arc(cx, cy, radius, 0, Math.PI * 2);
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.stroke();
  };

  drawRing(492, 24, "#ffffff");
  drawRing(466, 10, "#d8d8d8");
  drawRing(442, 14, "#ffffff");

  for (let i = 0; i < 180; i++) {
    const angle = (i / 180) * Math.PI * 2;
    const r1 = 448;
    const r2 = 462;
    ctx.beginPath();
    ctx.moveTo(cx + Math.cos(angle) * r1, cy + Math.sin(angle) * r1);
    ctx.lineTo(cx + Math.cos(angle) * r2, cy + Math.sin(angle) * r2);
    ctx.strokeStyle = i % 2 === 0 ? "#ffffff" : "#404040";
    ctx.lineWidth = 2.5;
    ctx.stroke();
  }

  // Elektronik Devre (PCB) Yolları
  ctx.strokeStyle = "#e8e8e8";
  ctx.fillStyle = "#ffffff";
  ctx.lineCap = "round";

  const traceCount = 48;
  for (let i = 0; i < traceCount; i++) {
    const baseAngle = (i / traceCount) * Math.PI * 2;
    const innerR = 175 + (i % 3) * 22;
    const midR = 285 + (i % 4) * 18;
    const outerR = 395 + (i % 3) * 10;
    const bendAngle = baseAngle + (i % 2 === 0 ? 0.06 : -0.06);

    ctx.lineWidth = i % 3 === 0 ? 4.5 : 2.8;
    ctx.beginPath();
    ctx.moveTo(cx + Math.cos(baseAngle) * innerR, cy + Math.sin(baseAngle) * innerR);
    ctx.lineTo(cx + Math.cos(baseAngle) * midR, cy + Math.sin(baseAngle) * midR);
    ctx.lineTo(cx + Math.cos(bendAngle) * outerR, cy + Math.sin(bendAngle) * outerR);
    ctx.stroke();

    const nodeX = cx + Math.cos(bendAngle) * outerR;
    const nodeY = cy + Math.sin(bendAngle) * outerR;
    ctx.beginPath();
    ctx.arc(nodeX, nodeY, 5.5, 0, Math.PI * 2);
    ctx.fill();

    ctx.beginPath();
    ctx.arc(nodeX, nodeY, 2.2, 0, Math.PI * 2);
    ctx.fillStyle = "#505050";
    ctx.fill();
    ctx.fillStyle = "#ffffff";
  }

  ctx.beginPath();
  ctx.arc(cx, cy, 165, 0, Math.PI * 2);
  ctx.fillStyle = "#6e6e6e";
  ctx.fill();
  drawRing(166, 5, "#dcdcdc");

  const bumpMap = new THREE.CanvasTexture(canvas);
  bumpMap.anisotropy = 8;
  bumpMap.needsUpdate = true;

  const roughnessMap = new THREE.CanvasTexture(canvas);
  roughnessMap.anisotropy = 8;
  roughnessMap.needsUpdate = true;

  const colorCanvas = document.createElement("canvas");
  colorCanvas.width = size;
  colorCanvas.height = size;
  const colorCtx = colorCanvas.getContext("2d")!;
  colorCtx.fillStyle = "#6b430e";
  colorCtx.fillRect(0, 0, size, size);
  colorCtx.beginPath();
  colorCtx.arc(cx, cy, 435, 0, Math.PI * 2);
  colorCtx.fillStyle = "#9a650f";
  colorCtx.fill();

  for (let radius = 190; radius <= 428; radius += 8) {
    colorCtx.beginPath();
    colorCtx.arc(cx, cy, radius, 0, Math.PI * 2);
    colorCtx.strokeStyle = radius % 16 === 14 ? "#f2c14e" : "#b47a1d";
    colorCtx.globalAlpha = radius % 16 === 14 ? 0.9 : 0.78;
    colorCtx.lineWidth = radius % 32 === 30 ? 3 : 1.5;
    colorCtx.stroke();
  }
  colorCtx.globalAlpha = 1;

  for (let index = 0; index < 144; index++) {
    const angle = (index / 144) * Math.PI * 2;
    const inner = index % 4 === 0 ? 190 : 222;
    const outer = 420;
    colorCtx.beginPath();
    colorCtx.moveTo(cx + Math.cos(angle) * inner, cy + Math.sin(angle) * inner);
    colorCtx.lineTo(cx + Math.cos(angle) * outer, cy + Math.sin(angle) * outer);
    colorCtx.strokeStyle = index % 4 === 0 ? "#f2c14e" : "#a87520";
    colorCtx.globalAlpha = index % 4 === 0 ? 0.9 : 0.68;
    colorCtx.lineWidth = index % 4 === 0 ? 2 : 1;
    colorCtx.stroke();
  }
  colorCtx.globalAlpha = 1;

  const legend = "BITCOIN · DIGITAL VALUE · DECENTRALIZED · ";
  colorCtx.font = "600 17px Georgia, serif";
  colorCtx.textAlign = "center";
  colorCtx.textBaseline = "middle";
  colorCtx.fillStyle = "#d4a84e";
  for (let index = 0; index < legend.length; index++) {
    const angle = (index / legend.length) * Math.PI * 2 - Math.PI / 2;
    colorCtx.save();
    colorCtx.translate(cx + Math.cos(angle) * 462, cy + Math.sin(angle) * 462);
    colorCtx.rotate(angle + Math.PI / 2);
    colorCtx.fillText(legend[index], 0, 0);
    colorCtx.restore();
  }
  colorCtx.beginPath();
  colorCtx.arc(cx, cy, 158, 0, Math.PI * 2);
  colorCtx.fillStyle = "#89580f";
  colorCtx.fill();
  colorCtx.strokeStyle = "#b68a3a";
  colorCtx.lineWidth = 3;
  colorCtx.stroke();

  const colorMap = new THREE.CanvasTexture(colorCanvas);
  colorMap.colorSpace = THREE.SRGBColorSpace;
  colorMap.anisotropy = 8;
  colorMap.needsUpdate = true;

  return { colorMap, bumpMap, roughnessMap };
}

function createEdgeRidgesTexture() {
  if (typeof document === "undefined") return null;
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 64;
  const ctx = canvas.getContext("2d")!;

  for (let x = 0; x < 512; x += 4) {
    ctx.fillStyle = x % 8 === 0 ? "#ffffff" : "#222222";
    ctx.fillRect(x, 0, 2, 64);
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(8, 1);
  tex.needsUpdate = true;
  return tex;
}

function createBitcoinSymbolGeometry() {
  const shape = new THREE.Shape();

  shape.moveTo(-0.34, -0.54);
  shape.lineTo(-0.34, 0.54);
  shape.lineTo(-0.21, 0.54);
  shape.lineTo(-0.21, 0.76);
  shape.lineTo(-0.09, 0.76);
  shape.lineTo(-0.09, 0.54);
  shape.lineTo(0.03, 0.54);
  shape.lineTo(0.03, 0.76);
  shape.lineTo(0.15, 0.76);
  shape.lineTo(0.15, 0.54);

  shape.bezierCurveTo(0.47, 0.54, 0.47, 0.06, 0.17, 0.03);
  shape.bezierCurveTo(0.53, 0.01, 0.53, -0.54, 0.16, -0.54);

  shape.lineTo(0.15, -0.54);
  shape.lineTo(0.15, -0.76);
  shape.lineTo(0.03, -0.76);
  shape.lineTo(0.03, -0.54);
  shape.lineTo(-0.09, -0.54);
  shape.lineTo(-0.09, -0.76);
  shape.lineTo(-0.21, -0.76);
  shape.lineTo(-0.21, -0.54);
  shape.closePath();

  const topHole = new THREE.Path();
  topHole.moveTo(-0.13, 0.38);
  topHole.lineTo(0.09, 0.38);
  topHole.bezierCurveTo(0.27, 0.38, 0.27, 0.11, 0.09, 0.11);
  topHole.lineTo(-0.13, 0.11);
  topHole.closePath();
  shape.holes.push(topHole);

  const bottomHole = new THREE.Path();
  bottomHole.moveTo(-0.13, -0.08);
  bottomHole.lineTo(0.12, -0.08);
  bottomHole.bezierCurveTo(0.32, -0.08, 0.32, -0.38, 0.12, -0.38);
  bottomHole.lineTo(-0.13, -0.38);
  bottomHole.closePath();
  shape.holes.push(bottomHole);

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: 0.055,
    bevelEnabled: true,
    bevelSegments: 5,
    steps: 1,
    bevelSize: 0.014,
    bevelThickness: 0.016,
    curveSegments: 32,
  });
  geo.center();
  return geo;
}

export default function BitcoinModel({
  speed = 1,
  accent = "#10B981",
  focus = 0,
}: BitcoinModelProps) {
  const coinGroupRef = useRef<THREE.Group>(null);
  const outerRingRef = useRef<THREE.Mesh>(null);
  const innerRingRef = useRef<THREE.Mesh>(null);

  const { colorMap, bumpMap, roughnessMap } = useMemo(
    () => createBitcoinSurfaceTextures(),
    []
  );
  const edgeBumpMap = useMemo(() => createEdgeRidgesTexture(), []);
  const symbolGeo = useMemo(() => createBitcoinSymbolGeometry(), []);

  const goldFaceMaterial = useMemo(
    () =>
      new THREE.MeshPhysicalMaterial({
        color: new THREE.Color("#F2B52B"),
        metalness: 0.8,
        roughness: 0.26,
        map: colorMap,
        bumpMap,
        bumpScale: 0.048,
        roughnessMap,
        clearcoat: 0.48,
        clearcoatRoughness: 0.16,
        envMapIntensity: 1.2,
      }),
    [bumpMap, colorMap, roughnessMap]
  );

  const goldSymbolMaterial = useMemo(
    () =>
      new THREE.MeshPhysicalMaterial({
        color: new THREE.Color("#FFE0A0"),
        metalness: 0.9,
        roughness: 0.2,
        clearcoat: 0.55,
        clearcoatRoughness: 0.13,
        envMapIntensity: 1.2,
      }),
    []
  );

  const goldEdgeMaterial = useMemo(
    () =>
      new THREE.MeshPhysicalMaterial({
        color: new THREE.Color("#A85F12"),
        metalness: 0.95,
        roughness: 0.25,
        bumpMap: edgeBumpMap,
        bumpScale: 0.025,
        envMapIntensity: 1.1,
      }),
    [edgeBumpMap]
  );

  const symbolInlayMaterial = useMemo(
    () =>
      new THREE.MeshPhysicalMaterial({
        color: "#A66B14",
        metalness: 0.82,
        roughness: 0.24,
        clearcoat: 0.5,
        clearcoatRoughness: 0.18,
      }),
    []
  );

  useFrame((state, delta) => {
    const t = state.clock.getElapsedTime();
    const multiplier = speed || 1;

    if (coinGroupRef.current) {
      coinGroupRef.current.rotation.y =
        t * 1.5 * multiplier + Math.sin(t * 0.28 * multiplier) * 0.24;
      coinGroupRef.current.position.y = Math.sin(t * 1.6) * 0.12;
      coinGroupRef.current.rotation.x = Math.sin(t * 0.9) * 0.08;
    }

    if (outerRingRef.current) {
      outerRingRef.current.rotation.z += delta * 0.7 * multiplier;
      outerRingRef.current.rotation.x = Math.PI / 2.4 + Math.sin(t * 0.7) * 0.08;
    }

    if (innerRingRef.current) {
      innerRingRef.current.rotation.z -= delta * multiplier;
    }
  });

  const modelScale = focus === 2 ? 1.24 : 1.16;

  return (
    <group position={[0.25, 0.05, 0]}>
      <group ref={coinGroupRef} scale={modelScale}>
        {/* Tırtıklı Madeni Para Gövdesi */}
        <mesh rotation={[Math.PI / 2, 0, 0]} material={goldEdgeMaterial} castShadow>
          <cylinderGeometry args={[1.45, 1.45, 0.18, 128, 1, true]} />
        </mesh>

        {/* Ön ve Arka PCB Devre Yüzeyleri */}
        <mesh position={[0, 0, 0.091]} material={goldFaceMaterial}>
          <circleGeometry args={[1.45, 128]} />
        </mesh>
        <mesh
          position={[0, 0, -0.091]}
          rotation={[0, Math.PI, 0]}
          material={goldFaceMaterial}
        >
          <circleGeometry args={[1.45, 128]} />
        </mesh>

        {/* Dış Çerçeve Halkaları */}
        <mesh position={[0, 0, 0.09]} material={goldSymbolMaterial}>
          <torusGeometry args={[1.42, 0.038, 24, 128]} />
        </mesh>
        <mesh position={[0, 0, -0.09]} material={goldSymbolMaterial}>
          <torusGeometry args={[1.42, 0.038, 24, 128]} />
        </mesh>

        {[1.31, 1.23, 1.15].map((radius) => (
          <mesh key={radius} position={[0, 0, 0.101]} material={goldSymbolMaterial}>
            <torusGeometry args={[radius, 0.009, 8, 128]} />
          </mesh>
        ))}

        {/* Gold relief with a dark inlay keeps the symbol readable while the coin turns. */}
        <mesh
          geometry={symbolGeo}
          material={goldSymbolMaterial}
          position={[0, 0, 0.115]}
          rotation={[0, 0, -0.22]}
          scale={[1.28, 1.28, 1]}
        />
        <mesh
          geometry={symbolGeo}
          material={symbolInlayMaterial}
          position={[0, 0, 0.16]}
          rotation={[0, 0, -0.22]}
          scale={[1.13, 1.13, 1]}
        />
        <mesh
          geometry={symbolGeo}
          material={goldSymbolMaterial}
          position={[0, 0, -0.115]}
          rotation={[0, Math.PI, -0.22]}
          scale={[1.28, 1.28, 1]}
        />
        <mesh
          geometry={symbolGeo}
          material={symbolInlayMaterial}
          position={[0, 0, -0.16]}
          rotation={[0, Math.PI, -0.22]}
          scale={[1.13, 1.13, 1]}
        />
      </group>

      {/* Yörünge Halkaları */}
      <mesh ref={outerRingRef} rotation={[Math.PI / 2.4, 0.15, 0]}>
        <torusGeometry args={[2.35, 0.012, 16, 120]} />
        <meshStandardMaterial
          color="#D97706"
          metalness={0.85}
          roughness={0.2}
          transparent
          opacity={0.55}
        />
      </mesh>

      <mesh ref={innerRingRef} rotation={[Math.PI / 2.1, -0.25, 0]}>
        <torusGeometry args={[2.05, 0.008, 16, 100]} />
        <meshStandardMaterial
          color={accent}
          emissive={accent}
          emissiveIntensity={0.35}
          transparent
          opacity={0.45}
        />
      </mesh>
    </group>
  );
}