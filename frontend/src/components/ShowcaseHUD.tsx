"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import { Canvas } from "@react-three/fiber";
import {
  ContactShadows,
  Environment,
  Lightformer,
  OrbitControls,
} from "@react-three/drei";
import {
  Activity,
  ArrowUpRight,
  BellRing,
  ChevronLeft,
  ChevronRight,
  Cpu,
  Radio,
  Rotate3d,
  TrendingUp,
} from "lucide-react";
import {
  requestJson,
  type MarketNews,
  type MarketPrice,
  type Telemetry,
} from "@/lib/api";
import BitcoinModel from "./models/BitcoinModel";
import CurrencyOrbitModel from "./models/CurrencyOrbitModel";
import GoldBarModel from "./models/GoldBarModel";
import SentinelCoreModel from "./models/SentinelCoreModel";

interface ShowcaseHUDProps {
  activeTab: number;
  setActiveTab: (index: number) => void;
  subMode: string;
  setSubMode: (mode: string) => void;
  onOpenDashboard: (prefillTarget?: string) => void;
}

const MODULES = [
  {
    id: "01",
    tabName: "Bitcoin (BTC)",
    badge: "VARLIK 01 · KRİPTO PİYASASI",
    title: "Bitcoin Pulse",
    watermark: "BITCOIN",
    description: "BTC/USD canlı fiyatını, 24 saatlik aralığını ve piyasa haberlerini izleyin.",
    subModes: ["BTC / USD", "Volatilite", "Derinlik"],
    accentColor: "#10B981",
    glowColor: "rgba(245, 158, 11, 0.18)",
  },
  {
    id: "02",
    tabName: "Altın (XAU)",
    badge: "VARLIK 02 · DEĞERLİ MADENLER",
    title: "Bullion Vault",
    watermark: "BULLION",
    description: "PAX Gold ons fiyatını, günlük hareketini ve güncel altın haberlerini izleyin.",
    subModes: ["Ons (XAU)", "Volatilite", "Külçe"],
    accentColor: "#D97706",
    glowColor: "rgba(212, 175, 55, 0.22)",
  },
  {
    id: "03",
    tabName: "Döviz (FX)",
    badge: "VARLIK 03 · KÜRESEL PARİTELER",
    title: "Forex Matrix",
    watermark: "FOREX",
    description: "USD/TRY ve EUR/TRY canlı kurlarını ve piyasa haberlerini izleyin.",
    subModes: ["Dolar ($)", "Euro (€)", "TL (₺)"],
    accentColor: "#059669",
    glowColor: "rgba(16, 185, 129, 0.16)",
  },
  {
    id: "04",
    tabName: "AI Alarm Motoru",
    badge: "MODÜL 04 · OTONOM AJAN MİMARİSİ",
    title: "Sentinel Core",
    watermark: "SENTINEL",
    description: "Fiyat uyarılarını, LangGraph akışını ve AI destekli e-posta bildirimlerini izleyin.",
    subModes: ["Eşik İzleme", "RAG Analiz", "Oto-Mail"],
    accentColor: "#F59E0B",
    glowColor: "rgba(245, 158, 11, 0.16)",
  },
] as const;

function formatPrice(price: number, symbol: string): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: symbol === "USDTRY" || symbol === "EURTRY" ? "TRY" : "USD",
    maximumFractionDigits: symbol === "BTC" ? 2 : 4,
  }).format(price);
}

function formatVolume(volume: number): string {
  if (volume <= 0) return "—";
  return new Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 2,
  }).format(volume);
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Beklenmeyen bir hata oluştu.";
}

export default function ShowcaseHUD({
  activeTab,
  setActiveTab,
  subMode,
  setSubMode,
  onOpenDashboard,
}: ShowcaseHUDProps) {
  const current = MODULES[activeTab] ?? MODULES[0];
  const [livePrices, setLivePrices] = useState<MarketPrice[]>([]);
  const [news, setNews] = useState<MarketNews | null>(null);
  const [telemetry, setTelemetry] = useState<Telemetry | null>(null);
  const [priceError, setPriceError] = useState("");
  const [newsError, setNewsError] = useState("");
  const [telemetryError, setTelemetryError] = useState("");
  const [targetInput, setTargetInput] = useState("");
  const [emailInput, setEmailInput] = useState("");
  const [quickMessage, setQuickMessage] = useState("");
  const [quickMessageType, setQuickMessageType] = useState<"success" | "error" | "info">("info");
  const [sendingTest, setSendingTest] = useState(false);

  const selectedSymbol =
    activeTab === 1
      ? "XAU"
      : activeTab === 2
        ? subMode === "Euro (€)" ? "EURTRY" : "USDTRY"
        : "BTC";
  const selectedPrice = livePrices.find((item) => item.symbol === selectedSymbol);
  const subModeIndex = Math.max(0, current.subModes.findIndex((mode) => mode === subMode));
  const modelSpeed = subModeIndex === 1 ? 1.8 : subModeIndex === 2 ? 0.55 : 1;
  const currency = selectedSymbol === "USDTRY" || selectedSymbol === "EURTRY" ? "TRY" : "USD";

  const switchModule = useCallback((nextIdx: number) => {
    setActiveTab(nextIdx);
    setSubMode(MODULES[nextIdx].subModes[0]);
  }, [setActiveTab, setSubMode]);

  useEffect(() => {
    let active = true;
    const refresh = () => {
      void requestJson<MarketPrice[]>("market/live")
        .then((prices) => {
          if (active) {
            setLivePrices(prices);
            setPriceError("");
          }
        })
        .catch((error: unknown) => {
          if (active) setPriceError(errorText(error));
        });

      void requestJson<MarketNews>(`market/news?symbol=${selectedSymbol}`)
        .then((result) => {
          if (active) {
            setNews(result);
            setNewsError("");
          }
        })
        .catch((error: unknown) => {
          if (active) setNewsError(errorText(error));
        });

      void requestJson<Telemetry>("telemetry")
        .then((result) => {
          if (active) {
            setTelemetry(result);
            setTelemetryError("");
          }
        })
        .catch((error: unknown) => {
          if (active) setTelemetryError(errorText(error));
        });
    };

    refresh();
    const timer = window.setInterval(refresh, 15_000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [selectedSymbol]);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "ArrowRight") {
        switchModule((activeTab + 1) % MODULES.length);
      } else if (event.key === "ArrowLeft") {
        switchModule((activeTab - 1 + MODULES.length) % MODULES.length);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [activeTab, switchModule]);

  async function sendQuickTest(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setQuickMessage("");
    setQuickMessageType("error");
    const target = Number(targetInput);
    if (!Number.isFinite(target) || target <= 0) {
      setQuickMessage("Pozitif bir hedef fiyat girin.");
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(emailInput.trim())) {
      setQuickMessage("Geçerli bir e-posta adresi girin.");
      return;
    }

    setSendingTest(true);
    try {
      const result = await requestJson<{ email_sent: boolean }>("alerts/test-now", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbol: selectedSymbol,
          target_price: target,
          email: emailInput.trim(),
        }),
      });
      if (result.email_sent) {
        setQuickMessageType("success");
        setQuickMessage("Mail gönderim sonucu başarılı; 3D alarm raporu oluşturuldu.");
      } else {
        setQuickMessage("Mail gönderimi başarısız oldu.");
        setQuickMessageType("error");
      }
    } catch (error) {
      setQuickMessage(errorText(error));
      setQuickMessageType("error");
    } finally {
      setSendingTest(false);
    }
  }

  return (
    <div className="relative h-screen w-screen overflow-hidden bg-gradient-to-br from-slate-50 via-white to-slate-200/90 text-slate-900 select-none">
      <div
        className="pointer-events-none absolute inset-0 transition-all duration-700"
        style={{
          background: `radial-gradient(circle at 56% 48%, ${current.glowColor} 0%, rgba(255,255,255,0) 62%)`,
        }}
      />
      <div className="pointer-events-none absolute inset-0 flex items-center justify-center overflow-hidden">
        <span className="text-[17vw] font-black tracking-tighter text-slate-900/[0.045] transition-all duration-500">
          {current.watermark}
        </span>
      </div>

      <div className="absolute inset-y-0 left-[35%] right-[24%] z-10 max-md:left-0 max-md:right-0">
        <Canvas
          shadows
          dpr={[1, 2]}
          camera={{ position: [0, 0.2, 8.2], fov: 50 }}
          gl={{ antialias: true, alpha: true, toneMappingExposure: 1.15 }}
        >
          <ambientLight intensity={1} color="#FFFBEB" />
          <directionalLight position={[5, 8, 6]} intensity={2.4} color="#FFF7ED" castShadow />
          <directionalLight position={[-6, -3, 4]} intensity={1.1} color="#FDE68A" />
          <pointLight position={[0, 0.5, 4.5]} intensity={3.2} color="#FFF4E0" />
          <Environment resolution={256}>
            <Lightformer
              form="rect"
              intensity={3.2}
              color="#FFFFFF"
              scale={[10, 4, 1]}
              position={[0, 5, 2]}
              rotation={[Math.PI / 2.5, 0, 0]}
            />
            <Lightformer
              form="rect"
              intensity={2.5}
              color="#FEF3C7"
              scale={[6, 8, 1]}
              position={[-6, 1, 3]}
              rotation={[0, Math.PI / 3, 0]}
            />
            <Lightformer
              form="rect"
              intensity={2.8}
              color="#FFFFFF"
              scale={[5, 8, 1]}
              position={[6, 1, 3]}
              rotation={[0, -Math.PI / 3, 0]}
            />
            <Lightformer
              form="ring"
              intensity={1.4}
              color="#FDE68A"
              scale={8}
              position={[0, -4, 0]}
              rotation={[-Math.PI / 2, 0, 0]}
            />
          </Environment>
          <Suspense fallback={null}>
            {activeTab === 0 && (
              <BitcoinModel speed={modelSpeed} accent={current.accentColor} focus={subModeIndex} subMode={subMode} />
            )}
            {activeTab === 1 && (
              <GoldBarModel speed={modelSpeed} accent={current.accentColor} focus={subModeIndex} />
            )}
            {activeTab === 2 && (
              <CurrencyOrbitModel speed={modelSpeed} accent={current.accentColor} focus={subModeIndex} />
            )}
            {activeTab === 3 && (
              <SentinelCoreModel speed={modelSpeed} accent={current.accentColor} focus={subModeIndex} />
            )}
            <ContactShadows
              position={[0.25, -2.15, 0]}
              opacity={0.25}
              scale={9}
              blur={2.4}
              far={4.5}
              color="#92400E"
            />
          </Suspense>
          <OrbitControls enablePan={false} enableZoom minDistance={4.2} maxDistance={9} />
        </Canvas>
      </div>

      <header className="relative z-20 flex items-center justify-between px-8 pt-6">
        <div className="flex items-center gap-3.5">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-amber-500/30 bg-amber-500/10 font-bold text-amber-600 shadow-sm">
            A
          </div>
          <div>
            <div className="text-sm font-bold tracking-wider text-slate-900">AURUMPULSE 3D</div>
            <div className="text-[10px] font-medium tracking-[0.2em] text-slate-500">
              FİNANSAL İSTİHBARAT · VİTRİN
            </div>
          </div>
        </div>
        <nav className="flex items-center gap-1.5 rounded-full border border-slate-200/90 bg-white/85 p-1.5 shadow-sm backdrop-blur-md">
          {MODULES.map((module, index) => (
            <button
              key={module.id}
              onClick={() => switchModule(index)}
              className={`flex items-center gap-2 rounded-full px-4 py-1.5 text-xs font-semibold transition-all ${
                index === activeTab
                  ? "bg-slate-900 text-white shadow-sm"
                  : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
              }`}
            >
              {index === activeTab && <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />}
              {module.tabName}
            </button>
          ))}
        </nav>
        <button
          onClick={() => onOpenDashboard(targetInput)}
          className="flex items-center gap-2 rounded-full bg-amber-500 px-5 py-2.5 text-xs font-bold text-slate-950 shadow-md shadow-amber-500/20 transition hover:bg-amber-400"
        >
          Alarm Kur & Canlı Panel
          <ArrowUpRight className="h-4 w-4" />
        </button>
      </header>

      <aside className="relative z-20 ml-8 mt-6 max-h-[calc(100vh-125px)] w-[415px] overflow-y-auto rounded-2xl border border-slate-200/90 bg-white/90 p-5 shadow-[0_20px_50px_rgba(15,23,42,0.07)] backdrop-blur-xl">
        <div className="flex items-center justify-between">
          <span className="flex items-center gap-1.5 text-[11px] font-bold tracking-wider text-amber-600">
            <span className="h-2 w-2 rounded-full bg-amber-500" />
            {current.badge}
          </span>
          <span className="flex items-center gap-1 rounded-full bg-emerald-500/10 px-2.5 py-0.5 text-[10px] font-bold text-emerald-700">
            <Radio className="h-3 w-3 animate-pulse text-emerald-600" />
            CANLI AKIŞ
          </span>
        </div>

        <div className="mt-2 flex items-baseline justify-between gap-3">
          <h1 className="text-3xl font-extrabold tracking-tight text-slate-900">{current.title}</h1>
          <div className="text-right">
            <div className="font-mono text-xl font-extrabold text-slate-900">
              {selectedPrice ? formatPrice(selectedPrice.price, selectedSymbol) : "—"}
            </div>
            <div className={`text-xs font-bold ${selectedPrice && selectedPrice.change_24h < 0 ? "text-rose-600" : "text-emerald-600"}`}>
              {selectedPrice ? `${selectedPrice.change_24h >= 0 ? "+" : ""}${selectedPrice.change_24h.toFixed(2)}% (24s)` : "Canlı fiyat bekleniyor"}
            </div>
          </div>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-slate-600">{current.description}</p>
        {priceError && <p className="mt-2 text-xs text-rose-700" role="alert">{priceError}</p>}

        <div className="mt-3.5 grid grid-cols-2 gap-2">
          <div className="rounded-xl border border-slate-200/80 bg-slate-50/90 px-3 py-2">
            <div className="text-[10px] font-semibold text-slate-500">24s En Yüksek / Düşük</div>
            <div className="mt-0.5 font-mono text-xs font-bold text-slate-800">
              {selectedPrice && selectedPrice.high_24h > 0 ? formatPrice(selectedPrice.high_24h, selectedSymbol) : "—"}
              <span className="text-slate-500"> / {selectedPrice && selectedPrice.low_24h > 0 ? formatPrice(selectedPrice.low_24h, selectedSymbol) : "—"}</span>
            </div>
          </div>
          <div className="rounded-xl border border-slate-200/80 bg-slate-50/90 px-3 py-2">
            <div className="text-[10px] font-semibold text-slate-500">24s İşlem Hacmi</div>
            <div className="mt-0.5 font-mono text-xs font-bold text-slate-800">
              {selectedPrice ? `${formatVolume(selectedPrice.volume_24h)} ${currency}` : "—"}
            </div>
          </div>
        </div>

        <div className="mt-3.5 rounded-xl border border-slate-200/80 bg-slate-50/80 p-2.5">
          <div className="mb-1.5 flex items-center justify-between text-[10px] font-bold uppercase tracking-wider text-slate-500">
            <span className="flex items-center gap-1">
              <TrendingUp className="h-3 w-3 text-amber-600" />
              {news?.source === "fallback" ? "Haber bağlantısı" : "Gerçek İnternet Haberi"}
            </span>
            <span>{news?.source || "Haber akışı"}</span>
          </div>
          {news ? (
            <div className="rounded-lg border border-slate-100 bg-white px-2.5 py-2 text-[11px]">
              <strong className="block text-slate-800">{news.title}</strong>
              <p className="mt-1 line-clamp-3 text-slate-600">{news.text}</p>
            </div>
          ) : (
            <p className="text-[11px] text-slate-500">{newsError || "Haberler yükleniyor…"}</p>
          )}
        </div>

        <form onSubmit={sendQuickTest} className="mt-3.5 space-y-2 rounded-xl border border-amber-500/30 bg-amber-50/70 p-3">
          <div className="flex items-center gap-1 text-[10px] font-bold text-amber-700">
            <BellRing className="h-3 w-3" />
            Hızlı 3D Mail Testi · {selectedSymbol}
          </div>
          <input
            type="number"
            min="0"
            step="any"
            required
            value={targetInput}
            onChange={(event) => setTargetInput(event.target.value)}
            placeholder={`Hedef fiyat (${currency})`}
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-amber-300"
          />
          <input
            type="email"
            required
            value={emailInput}
            onChange={(event) => setEmailInput(event.target.value)}
            placeholder="E-posta adresi"
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-amber-300"
          />
          <button
            type="submit"
            disabled={sendingTest}
            className="w-full rounded-lg bg-slate-900 px-3 py-2 text-xs font-bold text-white transition hover:bg-slate-800 disabled:cursor-wait disabled:opacity-60"
          >
            {sendingTest ? "Test hazırlanıyor…" : "[ Test Et & Mail At ]"}
          </button>
          {quickMessage && (
            <p
              className={`rounded-lg px-3 py-2 text-[10px] leading-relaxed ${
                quickMessageType === "success"
                  ? "bg-emerald-100 text-emerald-800"
                  : quickMessageType === "error"
                    ? "bg-rose-100 text-rose-800"
                    : "bg-amber-100 text-amber-900"
              }`}
              role="status"
            >
              {quickMessage}
            </p>
          )}
        </form>

        {telemetryError && <p className="mt-2 text-[10px] text-rose-700">{telemetryError}</p>}
      </aside>

      <aside className="absolute right-8 top-1/2 z-20 w-56 -translate-y-1/2 rounded-2xl border border-slate-200/90 bg-white/85 p-4 shadow-[0_15px_40px_rgba(15,23,42,0.06)] backdrop-blur-xl">
        <div className="text-[10px] font-bold tracking-widest text-slate-400">GÖRÜNÜM & HIZ MODU</div>
        <div className="mt-0.5 text-sm font-bold text-slate-900">Odak Seçin</div>
        <div className="mt-3 space-y-2">
          {current.subModes.map((mode) => {
            const active = subMode === mode;
            return (
              <button
                key={mode}
                onClick={() => setSubMode(mode)}
                className={`flex w-full items-center gap-2.5 rounded-xl border px-3.5 py-2.5 text-left text-xs font-semibold transition-all ${
                  active
                    ? "border-amber-500/50 bg-amber-500/10 text-slate-900 shadow-xs"
                    : "border-slate-200/80 bg-white/60 text-slate-600 hover:bg-slate-100"
                }`}
              >
                <span className={`h-2 w-2 rounded-full ${active ? "bg-amber-500" : "bg-slate-300"}`} />
                {mode}
              </button>
            );
          })}
        </div>
        <div className="mt-4 flex items-center gap-2 border-t border-slate-200/80 pt-3 text-[11px] text-slate-500">
          <Rotate3d className="h-4 w-4 text-amber-600" />
          <span>3D modeli fareyle 360° döndür</span>
        </div>
      </aside>

      <footer className="absolute bottom-5 left-8 right-8 z-20 flex items-center justify-between">
        <div className="font-mono text-xs font-bold text-slate-500">
          <span className="text-slate-900">{current.id}</span> / 04
        </div>
        <div className="flex items-center gap-3 rounded-full border border-slate-200/90 bg-white/85 px-3 py-1.5 shadow-sm backdrop-blur-md">
          <button
            onClick={() => switchModule((activeTab - 1 + MODULES.length) % MODULES.length)}
            className="rounded-full p-1 text-slate-600 hover:bg-slate-100 hover:text-slate-900"
            aria-label="Önceki sekme"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <div className="flex items-center gap-1.5">
            {MODULES.map((module, index) => (
              <button
                key={module.id}
                onClick={() => switchModule(index)}
                aria-label={`${module.tabName} sekmesini aç`}
                className={`h-1.5 rounded-full transition-all ${index === activeTab ? "w-6 bg-amber-500" : "w-1.5 bg-slate-300"}`}
              />
            ))}
          </div>
          <button
            onClick={() => switchModule((activeTab + 1) % MODULES.length)}
            className="rounded-full p-1 text-slate-600 hover:bg-slate-100 hover:text-slate-900"
            aria-label="Sonraki sekme"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
        <div className="flex items-center gap-3 rounded-full border border-slate-200/90 bg-white/85 px-4 py-1.5 text-[11px] font-medium text-slate-600 shadow-sm backdrop-blur-md">
          <span className="flex items-center gap-1.5">
            <Cpu className="h-3.5 w-3.5 text-amber-600" />
            LangGraph: <strong className="text-slate-900">{telemetry?.visited_nodes.join(" → ") || "IDLE"}</strong>
          </span>
          <span className="text-slate-300">|</span>
          <span className="flex items-center gap-1">
            <Activity className="h-3.5 w-3.5 text-emerald-600" />
            Cache: <strong className="text-emerald-700">
              {selectedPrice
                ? `${selectedPrice.cache_status} (${selectedPrice.latency_ms.toFixed(1)} ms)`
                : "—"}
            </strong>
            {telemetry && <span>· {telemetry.cache.hits}/{telemetry.cache.misses}</span>}
          </span>
        </div>
      </footer>
    </div>
  );
}
