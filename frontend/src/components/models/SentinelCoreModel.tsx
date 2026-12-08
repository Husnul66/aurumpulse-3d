"use client";

import { useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";

type SentinelCoreModelProps = {
  speed?: number;
  accent?: string;
  focus?: number;
};

const nodes: [number, number, number][] = [
  [-2.15, 0.9, 0.1],
  [-1.6, -1.42, 0.35],
  [0.2, 1.8, -0.18],
  [1.95, 1.16, 0.25],
  [2.12, -0.83, -0.2],
  [0.35, -1.85, 0.3],
];

export default function SentinelCoreModel({
  speed = 0.25,
  accent = "#D6AA59",
  focus = 0,
}: SentinelCoreModelProps) {
  const core = useRef<THREE.Group>(null);
  const network = useRef<THREE.Group>(null);
  const connections = useMemo(
    () =>
      nodes.map((position, index) => {
        const next = nodes[(index + 1) % nodes.length];
        const geometry = new THREE.BufferGeometry().setFromPoints([
          new THREE.Vector3(...position),
          new THREE.Vector3(...next),
        ]);
        const material = new THREE.LineBasicMaterial({
          color: "#c3a86f",
          transparent: true,
          opacity: 0.33,
        });
        return new THREE.Line(geometry, material);
      }),
    [],
  );

  useFrame((state, delta) => {
    if (core.current) {
      core.current.rotation.y += delta * speed * (focus === 1 ? 0.8 : 0.32);
      core.current.rotation.x = Math.sin(state.clock.elapsedTime * 0.27) * 0.1;
      core.current.position.y = Math.sin(state.clock.elapsedTime * 0.6) * 0.12;
    }
    if (network.current) network.current.rotation.y -= delta * 0.08;
  });

  return (
    <group>
      <group ref={core} scale={1.15}>
        <mesh castShadow>
          <icosahedronGeometry args={[1.02, 1]} />
          <meshPhysicalMaterial
            color={accent}
            metalness={0.28}
            roughness={0.08}
            transmission={0.87}
            thickness={1.4}
            ior={1.42}
            transparent
            opacity={0.62}
          />
        </mesh>
        <mesh scale={0.72}>
          <octahedronGeometry args={[1, 0]} />
          <meshStandardMaterial
            color="#f3d899"
            emissive="#a66c1c"
            emissiveIntensity={0.34}
            metalness={0.8}
            roughness={0.22}
            wireframe
          />
        </mesh>
        <mesh>
          <sphereGeometry args={[0.18, 24, 24]} />
          <meshStandardMaterial
            color="#fff4d4"
            emissive="#d79e3c"
            emissiveIntensity={1.4}
            metalness={0.5}
            roughness={0.16}
          />
        </mesh>
      </group>
      <group ref={network}>
        {nodes.map((position, index) => (
          <group key={index} position={position}>
            <mesh>
              <sphereGeometry args={[index === focus ? 0.13 : 0.09, 20, 20]} />
              <meshStandardMaterial
                color={index % 2 ? "#e7e5df" : accent}
                emissive={index % 2 ? "#756f5f" : accent}
                emissiveIntensity={0.45}
                metalness={0.78}
                roughness={0.22}
              />
            </mesh>
          </group>
        ))}
        {connections.map((connection, index) => (
          <primitive key={`link-${index}`} object={connection} />
        ))}
        <mesh rotation={[0.8, 0.2, 0.3]}>
          <torusGeometry args={[2.5, 0.012, 8, 100]} />
          <meshStandardMaterial color="#b4a57f" metalness={0.92} roughness={0.18} />
        </mesh>
      </group>
    </group>
  );
}
