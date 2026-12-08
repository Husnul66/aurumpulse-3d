"use client";

import { Suspense, useEffect, useState, type CSSProperties } from "react";
import { useSearchParams } from "next/navigation";
import { Canvas } from "@react-three/fiber";
import BitcoinModel from "@/components/models/BitcoinModel";
import CurrencyOrbitModel from "@/components/models/CurrencyOrbitModel";
import GoldBarModel from "@/components/models/GoldBarModel";
import {
  requestJson,
  type Alert,
  type MarketPrice,
} from "@/lib/api";

type SnapshotData = {
  symbol: string;
  name: string;
  price: number;
  threshold: number | null;
  direction: "ABOVE" | "BELOW" | "";
  accent: string;
};

const ASSETS: Record<string, { name: string; accent: string }> = {
  BTC: { name: "Bitcoin", accent: "#F7931A" },
  XAU: { name: "Ons Altın · PAX Gold", accent: "#D4AF37" },
  USDTRY: { name: "USD / TRY", accent: "#10B981" },
  EURTRY: { name: "EUR / TRY", accent: "#60A5FA" },
};

function parsePrice(value: string | null): number | null {
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}

function makeSnapshot(
  symbol: string,
  price: number,
  direction: "ABOVE" | "BELOW" | "",
  threshold: number | null,
): SnapshotData {
  const normalizedSymbol = symbol.trim().toUpperCase();
  const asset = ASSETS[normalizedSymbol] ?? {
    name: normalizedSymbol,
    accent: "#D4AF37",
  };
  return {
    symbol: normalizedSymbol,
    name: asset.name,
    price,
    threshold,
    direction,
    accent: asset.accent,
  };
}

function formatPrice(price: number, symbol: string): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: symbol === "USDTRY" || symbol === "EURTRY" ? "TRY" : "USD",
    maximumFractionDigits: symbol === "BTC" ? 2 : 4,
  }).format(price);
}

function isDirection(value: string | null): value is "ABOVE" | "BELOW" {
  return value === "ABOVE" || value === "BELOW";
}

function SnapshotScene({ snapshot }: { snapshot: SnapshotData }) {
  return (
    <Canvas
      className="snapshot-canvas"
      dpr={[1, 2]}
      camera={{ position: [0, 0.2, 8], fov: 40 }}
      gl={{ antialias: true, alpha: true, powerPreference: "high-performance" }}
    >
      <ambientLight intensity={1.4} />
      <hemisphereLight args={["#fff0d4", "#30230f", 1.1]} />
      <directionalLight position={[4, 5, 6]} intensity={3} />
      <pointLight position={[-3, 0, 3]} color={snapshot.accent} intensity={42} distance={10} />
      <Suspense fallback={null}>
        {snapshot.symbol === "BTC" ? (
          <BitcoinModel speed={0.24} accent={snapshot.accent} />
        ) : snapshot.symbol === "XAU" ? (
          <GoldBarModel speed={0.22} accent={snapshot.accent} />
        ) : (
          <CurrencyOrbitModel speed={0.28} accent={snapshot.accent} />
        )}
      </Suspense>
    </Canvas>
  );
}

function SnapshotContent({ id }: { id: string }) {
  const searchParams = useSearchParams();
  const querySymbol = searchParams.get("symbol");
  const queryPrice = parsePrice(searchParams.get("price"));
  const rawDirection = searchParams.get("direction");
  const queryDirection = isDirection(rawDirection) ? rawDirection : "";
  const [snapshot, setSnapshot] = useState<SnapshotData | null>(() =>
    querySymbol && queryPrice
      ? makeSnapshot(querySymbol, queryPrice, queryDirection, null)
      : null,
  );
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const alertRequest = /^\d+$/.test(id)
      ? requestJson<Alert>(`alerts/${id}`).then((alert) => alert).catch(() => null)
      : Promise.resolve(null);
    const priceRequest = requestJson<MarketPrice[]>("market/live")
      .then((prices) => prices)
      .catch(() => null);

    void Promise.all([alertRequest, priceRequest]).then(([alert, prices]) => {
      if (!active) return;
      const symbol = querySymbol?.trim().toUpperCase() || alert?.symbol || "BTC";
      const livePrice = prices?.find((item) => item.symbol === symbol)?.price;
      const price = queryPrice ?? livePrice;
      if (!price || price <= 0) {
        setError("Gerçek piyasa fiyatı alınamadı.");
        return;
      }

      const direction =
        queryDirection ||
        (alert && price > alert.max_price
          ? "ABOVE"
          : alert && price < alert.min_price
            ? "BELOW"
            : "");
      const threshold = alert
        ? direction === "ABOVE"
          ? alert.max_price
          : direction === "BELOW"
            ? alert.min_price
            : null
        : null;
      setSnapshot(makeSnapshot(symbol, price, direction, threshold));
      setError("");
    });

    return () => {
      active = false;
    };
  }, [id, queryDirection, queryPrice, querySymbol]);

  return (
    <main
      className="snapshot-page"
      style={{ "--accent": snapshot?.accent ?? "#D4AF37" } as CSSProperties}
    >
      {snapshot && <SnapshotScene snapshot={snapshot} />}
      <section className="snapshot-card" aria-label="Fiyat eşiği bildirimi">
        <span className="eyebrow" style={{ color: snapshot?.accent ?? "#D4AF37" }}>
          <span className="tab-dot" /> AURUMPULSE · FİYAT UYARISI
        </span>
        <h1>{snapshot?.name ?? "Piyasa Uyarısı"}</h1>
        <p>{snapshot?.symbol ?? "Gerçek piyasa verisi"}</p>
        <div className="snapshot-price">
          {snapshot ? formatPrice(snapshot.price, snapshot.symbol) : error || "Fiyat yükleniyor…"}
        </div>
        <div className="snapshot-level">
          <span>Kırılan eşik</span>
          <strong>
            {snapshot?.threshold !== null && snapshot?.threshold !== undefined
              ? formatPrice(snapshot.threshold, snapshot.symbol)
              : "—"}
          </strong>
        </div>
        {snapshot?.direction && (
          <span className={`snapshot-badge ${snapshot.direction === "ABOVE" ? "up" : "down"}`}>
            {snapshot.direction === "ABOVE" ? "↑ Üst fiyat eşiği aşıldı" : "↓ Alt fiyat eşiğinin altına indi"}
          </span>
        )}
        {error && !snapshot && <p role="alert">{error}</p>}
      </section>
    </main>
  );
}

export default function SnapshotView({ id }: { id: string }) {
  return <SnapshotContent id={id} />;
}
