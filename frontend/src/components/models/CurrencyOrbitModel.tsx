"use client";

import { useMemo, useRef } from "react";
import { useFrame, useLoader } from "@react-three/fiber";
import * as THREE from "three";

type CurrencyOrbitModelProps = {
  speed?: number;
  accent?: string;
  focus?: number;
};

function CurrencyToken({
  symbol,
  color,
  position,
  focus,
}: {
  symbol: string;
  color: string;
  position: [number, number, number];
  focus: number;
}) {
  const group = useRef<THREE.Group>(null);
  const tokenIndex = symbol === "$" ? 0 : symbol === "€" ? 1 : 2;
  const textureUrl = useMemo(
    () =>
      `data:image/svg+xml,${encodeURIComponent(
        `<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><text x="50%" y="54%" dominant-baseline="middle" text-anchor="middle" font-family="Arial,sans-serif" font-size="166" font-weight="700" fill="#fff8e6">${symbol}</text></svg>`,
      )}`,
    [symbol],
  );
  const texture = useLoader(THREE.TextureLoader, textureUrl);

  useFrame((state, delta) => {
    if (!group.current) return;
    group.current.rotation.y += delta * (tokenIndex === focus ? 1.2 : 0.7);
    group.current.position.y = position[1] + Math.sin(state.clock.elapsedTime * 0.75 + tokenIndex * 1.8) * 0.12;
  });

  return (
    <group ref={group} position={position}>
      <mesh rotation={[Math.PI / 2, 0, 0]} castShadow>
        <cylinderGeometry args={[0.76, 0.76, 0.2, 56]} />
        <meshStandardMaterial color={color} metalness={0.93} roughness={0.18} />
      </mesh>
      <mesh position={[0, 0, 0.106]}>
        <circleGeometry args={[0.59, 56]} />
        <meshStandardMaterial color={color} metalness={0.75} roughness={0.24} />
      </mesh>
      <mesh position={[0, 0, 0.116]}>
        <planeGeometry args={[0.72, 0.72]} />
        <meshBasicMaterial map={texture} transparent toneMapped={false} />
      </mesh>
      <mesh position={[0, 0, 0.11]}>
        <torusGeometry args={[0.66, 0.025, 10, 56]} />
        <meshStandardMaterial color="#f6e8c1" metalness={0.96} roughness={0.16} />
      </mesh>
    </group>
  );
}

export default function CurrencyOrbitModel({
  speed = 0.3,
  accent = "#10B981",
  focus = 0,
}: CurrencyOrbitModelProps) {
  const group = useRef<THREE.Group>(null);

  useFrame((state, delta) => {
    if (!group.current) return;
    group.current.rotation.y += delta * speed * 0.75;
    group.current.position.y = Math.sin(state.clock.elapsedTime * 0.55) * 0.09;
  });

  return (
    <group ref={group} rotation={[0.1, -0.24, -0.08]} scale={1}>
      <mesh position={[0, 0, -0.2]} castShadow>
        <icosahedronGeometry args={[1.05, 2]} />
        <meshPhysicalMaterial
          color="#d9f3e7"
          metalness={0.35}
          roughness={0.1}
          transmission={0.82}
          thickness={1.4}
          ior={1.32}
          transparent
          opacity={0.74}
        />
      </mesh>
      <CurrencyToken symbol="$" color={accent} position={[0, 1.48, 0.8]} focus={focus} />
      <CurrencyToken symbol="€" color="#e2e8f0" position={[-1.4, -0.62, 0.15]} focus={focus} />
      <CurrencyToken symbol="₺" color="#91d9bd" position={[1.46, -0.5, -0.1]} focus={focus} />
      <mesh rotation={[1.16, 0.2, 0.25]}>
        <torusGeometry args={[2.55, 0.015, 8, 100]} />
        <meshStandardMaterial
          color="#91b9aa"
          metalness={0.92}
          roughness={0.24}
          transparent
          opacity={0.62}
        />
      </mesh>
      <mesh position={[2.46, 0.4, 0.1]}>
        <octahedronGeometry args={[0.12, 0]} />
        <meshStandardMaterial color="#e2e8f0" metalness={0.9} roughness={0.18} />
      </mesh>
    </group>
  );
}
