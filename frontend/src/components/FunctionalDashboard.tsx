"use client";

import { useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import {
  Activity,
  ArrowLeft,
  ArrowUpRight,
  BellRing,
  Check,
  Clock3,
  FileText,
  Mail,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Upload,
} from "lucide-react";
import {
  requestJson,
  requestNoContent,
  type Alert,
  type MarketHistory,
  type MonitoringResult,
  type TriggerLog,
} from "@/lib/api";

type DashboardTab = "alerts" | "reports" | "market";
type Analysis = {
  sentiment: "BULLISH" | "BEARISH" | "NEUTRAL";
  reason_summary: string;
  risk_level: "LOW" | "MEDIUM" | "HIGH";
  action_recommendation: string;
};

const standardSymbols = ["BTC", "XAU", "USDTRY", "EURTRY"];

function formatPrice(value: number, symbol: string): string {
  return new Intl.NumberFormat("tr-TR", {
    style: "currency",
    currency: symbol === "USDTRY" || symbol === "EURTRY" ? "TRY" : "USD",
    maximumFractionDigits: symbol === "BTC" ? 2 : 4,
  }).format(value);
}

function formatDate(value: string): string {
  return new Intl.DateTimeFormat("tr-TR", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

function parseAnalysis(value: string): Analysis | null {
  try {
    const parsed: unknown = JSON.parse(value);
    if (
      typeof parsed === "object" &&
      parsed !== null &&
      "sentiment" in parsed &&
      "reason_summary" in parsed &&
      "risk_level" in parsed &&
      "action_recommendation" in parsed
    ) {
      return parsed as Analysis;
    }
  } catch {
    return null;
  }
  return null;
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Beklenmeyen bir hata oluştu.";
}

export default function FunctionalDashboard({
  onBack,
  initialTarget = "",
}: {
  onBack: () => void;
  initialTarget?: string;
}) {
  const [tab, setTab] = useState<DashboardTab>("alerts");
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [logs, setLogs] = useState<TriggerLog[]>([]);
  const [history, setHistory] = useState<MarketHistory[]>([]);
  const [loadingData, setLoadingData] = useState(true);
  const [error, setError] = useState("");
  const [symbol, setSymbol] = useState("BTC");
  const [customSymbol, setCustomSymbol] = useState("");
  const [minPrice, setMinPrice] = useState("");
  const [maxPrice, setMaxPrice] = useState(initialTarget);
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState("");
  const [savingAlert, setSavingAlert] = useState(false);
  const [runningAlertId, setRunningAlertId] = useState<number | null>(null);
  const [testMessages, setTestMessages] = useState<Record<number, string>>({});
  const [deletingAlertId, setDeletingAlertId] = useState<number | null>(null);
  const [ragTitle, setRagTitle] = useState("");
  const [ragContent, setRagContent] = useState("");
  const [ragMessage, setRagMessage] = useState("");
  const [uploadingRag, setUploadingRag] = useState(false);

  useEffect(() => {
    let active = true;
    const loadData = async () => {
      try {
        const [nextAlerts, nextLogs, historyGroups] = await Promise.all([
          requestJson<Alert[]>("alerts"),
          requestJson<TriggerLog[]>("logs"),
          Promise.all(
            standardSymbols.map((item) =>
              requestJson<MarketHistory[]>(`market/history?symbol=${item}&limit=50`),
            ),
          ),
        ]);
        if (!active) return;
        setAlerts(nextAlerts);
        setLogs(nextLogs);
        setHistory(historyGroups.flat());
        setError("");
      } catch (loadError) {
        if (active) setError(errorText(loadError));
      } finally {
        if (active) setLoadingData(false);
      }
    };

    void loadData();
    const interval = window.setInterval(() => void loadData(), 15_000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, []);

  async function createAlert(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage("");
    const parsedMin = Number(minPrice);
    const parsedMax = Number(maxPrice);
    const normalizedSymbol =
      symbol === "CUSTOM" ? customSymbol.trim().toUpperCase() : symbol;

    if (!normalizedSymbol || !/^[A-Z0-9.^=_-]{1,32}$/.test(normalizedSymbol)) {
      setMessage("Geçerli bir piyasa sembolü girin.");
      return;
    }
    if (
      !Number.isFinite(parsedMin) ||
      !Number.isFinite(parsedMax) ||
      parsedMin <= 0 ||
      parsedMax <= parsedMin
    ) {
      setMessage("Pozitif fiyat girin; alt limit üst limitten küçük olmalı.");
      return;
    }

    setSavingAlert(true);
    try {
      const created = await requestJson<Alert>("alerts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbol: normalizedSymbol,
          min_price: parsedMin,
          max_price: parsedMax,
          email: email.trim(),
        }),
      });
      setAlerts((current) => [created, ...current]);
      setMinPrice("");
      setMaxPrice("");
      setEmail("");
      setCustomSymbol("");
      setSymbol("BTC");
      setMessage(`${created.symbol} alarmı kaydedildi.`);
    } catch (createError) {
      setMessage(errorText(createError));
    } finally {
      setSavingAlert(false);
    }
  }

  async function testAlert(alert: Alert) {
    setRunningAlertId(alert.id);
    setTestMessages((current) => ({ ...current, [alert.id]: "" }));
    try {
      const result = await requestJson<MonitoringResult>("agent/run-now", {
        method: "POST",
      });
      const triggered = result.triggered_alerts.find(
        (item) => item.alert_id === alert.id,
      );
      const failure = result.failed_alerts.find(
        (item) => item.alert_id === alert.id,
      );
      const status = triggered
        ? triggered.email_sent
          ? "Mail gönderim sonucu başarılı; 3D rapor kaydedildi."
          : "Alarm tetiklendi ancak e-posta gönderilemedi."
        : failure
          ? `İşlem başarısız: ${failure.reason}`
          : "Bu alarmın fiyat eşiği aşılmadı; mail gönderilmedi.";
      setTestMessages((current) => ({ ...current, [alert.id]: status }));
      if (triggered) {
        const refreshedLogs = await requestJson<TriggerLog[]>("logs");
        setLogs(refreshedLogs);
      }
    } catch (testError) {
      setTestMessages((current) => ({
        ...current,
        [alert.id]: errorText(testError),
      }));
    } finally {
      setRunningAlertId(null);
    }
  }

  async function deleteAlert(alert: Alert) {
    setDeletingAlertId(alert.id);
    setMessage("");
    try {
      await requestNoContent(`alerts/${alert.id}`, { method: "DELETE" });
      setAlerts((current) => current.filter((item) => item.id !== alert.id));
      setMessage(`${alert.symbol} alarmı silindi.`);
    } catch (deleteError) {
      setMessage(errorText(deleteError));
    } finally {
      setDeletingAlertId(null);
    }
  }

  async function uploadStrategy(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setRagMessage("");
    setUploadingRag(true);
    try {
      const result = await requestJson<{ title: string; chunks_created: number }>(
        "rag/upload",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title: ragTitle.trim(), content: ragContent.trim() }),
        },
      );
      setRagMessage(`${result.chunks_created} strateji parçası yüklendi.`);
      setRagTitle("");
      setRagContent("");
    } catch (uploadError) {
      setRagMessage(errorText(uploadError));
    } finally {
      setUploadingRag(false);
    }
  }

  return (
    <main className="dashboard" style={{ background: "#F8F7F4" }}>
      <header className="topbar">
        <Link className="brand" href="/" aria-label="Aurumpulse ana sayfa">
          <span className="brand-mark">A</span>
          <span className="brand-copy">
            <strong>AURUMPULSE 3D</strong>
            <span>FİNANSAL İSTİHBARAT</span>
          </span>
        </Link>
        <nav className="dashboard-nav" aria-label="Kontrol paneli">
          <button className={tab === "alerts" ? "active" : ""} onClick={() => setTab("alerts")}>
            <BellRing size={13} /> Alarmlar
          </button>
          <button className={tab === "reports" ? "active" : ""} onClick={() => setTab("reports")}>
            <Mail size={13} /> Mailler & AI raporları
          </button>
          <button className={tab === "market" ? "active" : ""} onClick={() => setTab("market")}>
            <Activity size={13} /> Piyasa & strateji
          </button>
        </nav>
      </header>

      <div className="dashboard-body">
        <div className="dashboard-heading">
          <div>
            <div className="eyebrow" style={{ color: "#a17b36" }}>
              <span className="tab-dot" style={{ background: "#c5a45e" }} />
              CANLI FİNANSAL KONTROL
            </div>
            <h1>
              {tab === "alerts"
                ? "Kontrol paneliniz"
                : tab === "reports"
                  ? "Mail ve AI raporları"
                  : "Piyasa kayıtları ve strateji"}
            </h1>
            <p>Backend verileri 15 saniyede bir yenilenir.</p>
          </div>
          <span className="live-chip">
            <span className="status-dot" />
            {loadingData ? "Bağlanıyor…" : "Canlı backend"}
          </span>
        </div>

        {error && <p className="form-message" role="alert">{error}</p>}

        {tab === "alerts" && (
          <>
            <section className="alarm-card" aria-labelledby="create-alarm-heading">
              <div className="card-title-row">
                <span className="card-icon"><BellRing size={17} /></span>
                <div>
                  <h2 id="create-alarm-heading">Yeni fiyat alarmı</h2>
                  <p>Fiyat aralığı aşıldığında arka plan ajanı e-posta gönderir.</p>
                </div>
              </div>
              <form
                className="alarm-form"
                style={{ gridTemplateColumns: "repeat(auto-fit, minmax(155px, 1fr))" }}
                onSubmit={createAlert}
              >
                <div className="form-field">
                  <label htmlFor="alert-symbol">Varlık</label>
                  <select
                    id="alert-symbol"
                    value={symbol}
                    onChange={(event) => setSymbol(event.target.value)}
                  >
                    {standardSymbols.map((item) => <option key={item} value={item}>{item}</option>)}
                    <option value="CUSTOM">Özel sembol</option>
                  </select>
                </div>
                {symbol === "CUSTOM" && (
                  <div className="form-field">
                    <label htmlFor="custom-symbol">Borsa sembolü</label>
                    <input
                      id="custom-symbol"
                      value={customSymbol}
                      maxLength={32}
                      onChange={(event) => setCustomSymbol(event.target.value)}
                      placeholder="Örn. ETH-USD"
                      required
                    />
                  </div>
                )}
                <div className="form-field">
                  <label htmlFor="min-price">Alt limit</label>
                  <input
                    id="min-price"
                    type="number"
                    min="0"
                    step="any"
                    value={minPrice}
                    onChange={(event) => setMinPrice(event.target.value)}
                    required
                  />
                </div>
                <div className="form-field">
                  <label htmlFor="max-price">Üst limit</label>
                  <input
                    id="max-price"
                    type="number"
                    min="0"
                    step="any"
                    value={maxPrice}
                    onChange={(event) => setMaxPrice(event.target.value)}
                    required
                  />
                </div>
                <div className="form-field">
                  <label htmlFor="alert-email">Müşteri e-posta adresi</label>
                  <input
                    id="alert-email"
                    type="email"
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    placeholder="name@example.com"
                    required
                  />
                </div>
                <button className="dark-button" type="submit" disabled={savingAlert}>
                  <Plus size={14} /> {savingAlert ? "Kaydediliyor…" : "Alarmı kaydet"}
                </button>
              </form>
              {message && <p className="form-message" role="status">{message}</p>}
            </section>

            <div className="section-heading">
              <h2>Aktif alarmlar</h2>
              <span>{alerts.filter((item) => item.is_active).length} aktif</span>
            </div>
            {alerts.length === 0 ? (
              <div className="empty-state">
                <div><ShieldCheck size={25} /><p>Henüz kayıtlı alarm yok.</p></div>
              </div>
            ) : (
              <div className="alarm-grid">
                {alerts.map((alert) => (
                  <article className="data-card" key={alert.id}>
                    <div className="alarm-card-row">
                      <span className="asset-badge">
                        <span className="asset-glyph">{alert.symbol.slice(0, 3)}</span>
                        {alert.symbol}
                      </span>
                      <span className="alarm-status">
                        <span className="status-dot" />
                        {alert.is_active ? "İzleniyor" : "Pasif"}
                      </span>
                    </div>
                    <div className="alarm-price">
                      {formatPrice(alert.min_price, alert.symbol)}
                      <small> ile </small>
                      {formatPrice(alert.max_price, alert.symbol)}
                    </div>
                    <div className="range-track"><span /></div>
                    <div className="range-labels">
                      <span>{alert.email}</span>
                      <span>{alert.last_triggered_at ? `Son tetikleme: ${formatDate(alert.last_triggered_at)}` : "Henüz tetiklenmedi"}</span>
                    </div>
                    <div className="mt-4 flex flex-wrap gap-2">
                      <button
                        type="button"
                        className="dark-button"
                        onClick={() => void testAlert(alert)}
                        disabled={runningAlertId === alert.id || !alert.is_active}
                      >
                        <RefreshCw size={13} />
                        {runningAlertId === alert.id ? "Kontrol ediliyor…" : "Şimdi Test Et & 3D Mail Gönder"}
                      </button>
                      <button
                        type="button"
                        className="dark-button"
                        onClick={() => void deleteAlert(alert)}
                        disabled={deletingAlertId === alert.id}
                        aria-label={`${alert.symbol} alarmını sil`}
                      >
                        <Trash2 size={13} />
                        {deletingAlertId === alert.id ? "Siliniyor…" : "Sil"}
                      </button>
                    </div>
                    {testMessages[alert.id] && (
                      <p className="form-message" role="status">{testMessages[alert.id]}</p>
                    )}
                  </article>
                ))}
              </div>
            )}
          </>
        )}

        {tab === "reports" && (
          <>
            <div className="section-heading">
              <h2>Tetiklenen alarmlar ve AI raporları</h2>
              <span>{logs.length} kayıt</span>
            </div>
            {logs.length === 0 ? (
              <div className="empty-state">
                <div><Mail size={25} /><p>Henüz tetiklenen alarm veya e-posta kaydı yok.</p></div>
              </div>
            ) : (
              <div className="alarm-grid">
                {logs.map((log) => {
                  const analysis = parseAnalysis(log.ai_summary_json);
                  const loggedAlert = alerts.find((item) => item.id === log.alert_id);
                  const loggedSymbol = loggedAlert?.symbol;
                  const crossedThreshold =
                    log.direction === "ABOVE"
                      ? loggedAlert?.max_price
                      : loggedAlert?.min_price;
                  return (
                    <article className="data-card" key={log.id}>
                      <div className="alarm-card-row">
                        <span className="asset-badge">
                          <span className="mail-icon"><Mail size={15} /></span>
                          Alarm #{log.alert_id}
                        </span>
                        <span className={`alarm-status ${log.direction === "ABOVE" ? "text-emerald-700" : "text-rose-700"}`}>
                          {log.direction === "ABOVE" ? "↑ Üst eşik" : "↓ Alt eşik"}
                        </span>
                      </div>
                      <div className="alarm-price">
                        {crossedThreshold !== undefined && loggedSymbol
                          ? `Kırılan eşik: ${formatPrice(crossedThreshold, loggedSymbol)}`
                          : `Tetikleme fiyatı: ${loggedSymbol ? formatPrice(log.triggered_price, loggedSymbol) : new Intl.NumberFormat("tr-TR").format(log.triggered_price)}`}
                      </div>
                      <p className="mb-3 text-xs text-stone-500">
                        Gerçekleşen fiyat: {loggedSymbol
                          ? formatPrice(log.triggered_price, loggedSymbol)
                          : new Intl.NumberFormat("tr-TR").format(log.triggered_price)}
                      </p>
                      <div className="email-preview">
                        <span className="mail-icon"><Check size={15} /></span>
                        <div className="email-preview-copy">
                          <strong>{analysis?.sentiment ?? "AI raporu"}</strong>
                          <span>{analysis ? `Risk: ${analysis.risk_level}` : "AI raporu okunamadı"}</span>
                        </div>
                        <time>{formatDate(log.created_at)}</time>
                      </div>
                      {analysis && (
                        <div className="mt-3 space-y-2 text-xs text-slate-600">
                          <p><strong className="text-slate-800">Özet:</strong> {analysis.reason_summary}</p>
                          <p><strong className="text-slate-800">Öneri:</strong> {analysis.action_recommendation}</p>
                        </div>
                      )}
                      <div className="range-labels" style={{ marginTop: 12 }}>
                        <span><Clock3 size={11} /> {log.direction} · {formatDate(log.created_at)}</span>
                        <span>{log.screenshot_path ? "3D ekran görüntüsü alındı" : "3D ekran görüntüsü yok"}</span>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </>
        )}

        {tab === "market" && (
          <>
            <section className="alarm-card">
              <div className="card-title-row">
                <span className="card-icon"><Activity size={17} /></span>
                <div>
                  <h2>Günlük piyasa kayıtları</h2>
                  <p>MarketHistory tablosundan alınan son kayıtlar.</p>
                </div>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-stone-200 text-stone-500">
                      <th className="px-3 py-3 font-semibold">Varlık</th>
                      <th className="px-3 py-3 font-semibold">Fiyat</th>
                      <th className="px-3 py-3 font-semibold">24s değişim</th>
                      <th className="px-3 py-3 font-semibold">Kayıt zamanı</th>
                    </tr>
                  </thead>
                  <tbody>
                    {history.map((item, index) => (
                      <tr className="border-b border-stone-100 last:border-0" key={`${item.symbol}-${item.recorded_at}-${index}`}>
                        <td className="px-3 py-3 font-semibold text-stone-800">{item.symbol}</td>
                        <td className="px-3 py-3 font-mono text-stone-700">{formatPrice(item.price, item.symbol)}</td>
                        <td className={`px-3 py-3 font-semibold ${item.change_24h < 0 ? "text-rose-700" : "text-emerald-700"}`}>
                          {item.change_24h >= 0 ? "+" : ""}{item.change_24h.toFixed(2)}%
                        </td>
                        <td className="px-3 py-3 text-stone-500">{formatDate(item.recorded_at)}</td>
                      </tr>
                    ))}
                    {history.length === 0 && (
                      <tr><td className="px-3 py-8 text-center text-stone-500" colSpan={4}>Henüz piyasa kaydı yok.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="alarm-card mt-5">
              <div className="card-title-row">
                <span className="card-icon"><FileText size={17} /></span>
                <div>
                  <h2>RAG strateji yükleme</h2>
                  <p>Risk yönetimi veya yatırım stratejinizi analiz bağlamına ekleyin.</p>
                </div>
              </div>
              <form className="space-y-3" onSubmit={uploadStrategy}>
                <div className="form-field">
                  <label htmlFor="rag-title">Belge başlığı</label>
                  <input
                    id="rag-title"
                    value={ragTitle}
                    onChange={(event) => setRagTitle(event.target.value)}
                    maxLength={200}
                    required
                  />
                </div>
                <div className="form-field">
                  <label htmlFor="rag-content">Strateji metni</label>
                  <textarea
                    id="rag-content"
                    className="min-h-32 w-full rounded-lg border border-stone-200 bg-white p-3 text-xs text-stone-800 focus:outline-none focus:ring-2 focus:ring-amber-200"
                    value={ragContent}
                    onChange={(event) => setRagContent(event.target.value)}
                    maxLength={1_000_000}
                    required
                  />
                </div>
                <button className="dark-button" type="submit" disabled={uploadingRag}>
                  <Upload size={14} /> {uploadingRag ? "Yükleniyor…" : "Stratejiyi vektör veritabanına yükle"}
                </button>
                {ragMessage && <p className="form-message" role="status">{ragMessage}</p>}
              </form>
            </section>
          </>
        )}
      </div>

      <button className="showcase-return" onClick={onBack}>
        <ArrowLeft size={14} /> 3D arayüz <ArrowUpRight size={12} />
      </button>
    </main>
  );
}
