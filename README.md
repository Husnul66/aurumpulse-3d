# AurumPulse 3D — Otonom Yapay Zeka Destekli 3D Finansal Takip ve Uyarı Platformu

**AurumPulse 3D**; canlı kripto para, altın ve döviz piyasalarını gerçek zamanlı olarak 3 boyutlu (WebGL / Three.js) bir sahnede görselleştiren, belirlenen fiyat eşikleri aşıldığında **LangGraph + Google Gemini AI + RAG** mimarisiyle piyasa analizi üreten, **Playwright** ile o anki 3D sahnenin ekran görüntüsünü yakalayıp kullanıcıya e-posta olarak gönderen tam kapsamlı (Full-Stack) bir bulut uygulamasıdır.

veritabani linki: https://aurumpulse-3d.onrender.com/api/db/inspect
---

## Temel Özellikler

* **Gerçek Zamanlı 3D Finansal Vitrin:** Next.js ve Three.js tabanlı arayüzde **BTC**, **XAU (Ons Altın)**, **USD/TRY** ve **EUR/TRY** verilerinin anlık fiyat, 24 saatlik değişim ve hacim bilgilerine dinamik tepki veren 3D sahne.
* **4 Katmanlı Kesintisiz Veri Mimarisi:** Harici piyasa API'lerinde hız sınırı (`HTTP 429`) veya bölge engeli oluşsa dahi sistem hata vermez; sırasıyla Birincil Canlı API, İkincil Canlı API, Bellek İçi Önbellek (`TelemetryCache`) ve **Aiven Cloud MySQL** son kayıt yedeğinden veriyi kesintisiz sunar.
* **Otonom LangGraph & Gemini AI Ajanı:** Arka plan işçisi (`monitor_worker`) her döngüde canlı fiyatları veritabanındaki alarmlarla karşılaştırır. Eşik aşıldığında Google News RSS haberlerini çeker, yüklenen strateji belgelerinde **RAG (Anlamsal Arama)** yapar ve **Gemini AI** ile duygu durumu (`BULLISH` / `BEARISH` / `NEUTRAL`), neden özeti ve aksiyon önerisi üretir.
* **Headless Chromium ile 3D Ekran Görüntüsü:** Uyarı anında Playwright tarayıcı motoru arka planda 3D sahneyi `1280x720` çözünürlükte render ederek anlık fotoğrafını (`snapshot.png`) rapora ekler.
* **Bulut Uyumlu Çift Modlu E-Posta Motoru:** Bulut sunuculardaki (Render) giden SMTP port kısıtlamalarını aşmak için **HTTPS Webhook (Google Apps Script)** köprüsünü kullanır; yerel ortamda ise otomatik olarak `STARTTLS (587)` / `SMTP_SSL (465)` protokollerine geçer.
* **Yerleşik Bulut Veritabanı Gezgini (`/api/db/inspect`):** Harici bir SQL istemcisine ihtiyaç duymadan tarayıcı üzerinden Aiven MySQL tablolarını (`market_history`, `alerts`, `trigger_logs`) gerçek zamanlı görüntüleme arayüzü.

---

## Sistem İşleyiş Akışı (Uçtan Uca Yaşam Döngüsü)


```mermaid
flowchart TD
    UI[Next.js 3D Frontend - Vercel] -->|REST API / JSON| API[FastAPI Backend - Render Docker]
    
    subgraph VeriKatmani [1. Canlı Veri ve 4 Katmanlı Yedekleme]
        API --> Cache{Telemetry Cache HIT?}
        Cache -->|Evet| FastResp[Anlık Önbellek Yanıtı]
        Cache -->|Hayır| Primary[Binance Vision & Open ER-API]
        Primary -->|Hata / Kota| Secondary[Yahoo Finance & CoinGecko]
        Secondary -->|Hata / Kota| DBFallback[(Aiven MySQL Son Kayıt)]
    end

    subgraph OtonomAjan [2. Arka Plan İzleme ve LangGraph AI Ajanı]
        Worker[Monitor Worker Döngüsü] --> DB[(Aiven Cloud MySQL 8.4)]
        Worker -->|Eşik Aşıldı| Graph[LangGraph State Machine]
        Graph --> News[Google News RSS Kazıyıcı]
        Graph --> RAG[Strateji Belgeleri Anlamsal Arama]
        News & RAG --> Gemini[Google Gemini AI Analizi]
        Gemini --> PW[Playwright 3D Ekran Görüntüsü]
    end

    subgraph Bildirim [3. Raporlama ve Kayıt]
        PW --> Mail{EMAIL_WEBHOOK_URL?}
        Mail -->|Bulut Ortamı| Webhook[HTTPS Webhook - Google Apps Script]
        Mail -->|Yerel Ortam| SMTP[SMTP STARTTLS / SSL]
        Webhook & SMTP --> Inbox[Kullanıcı Gelen Kutusu]
        Gemini --> DB
    end
```

---

## Teknoloji Yığını ve Bulut Altyapısı

| Katman | Kullanılan Teknolojiler | Barındırma / Servis |
| :--- | :--- | :--- |
| **Frontend** | Next.js, React, TypeScript, Three.js / React Three Fiber | **Vercel** |
| **Backend** | Python 3.11, FastAPI, AsyncIO, Uvicorn, Pydantic v2 | **Render (Docker)** |
| **Yapay Zeka & RAG** | LangGraph, Google Gemini API (`langchain-google-genai`), BeautifulSoup4 | **Google AI Studio** |
| **Veritabanı** | MySQL 8.4, SQLAlchemy (Async), `aiomysql`, SSL/TLS | **Aiven Cloud** |
| **Görsel & Bildirim** | Playwright (Headless Chromium + SwiftShader), Google Apps Script Webhook | **Render + Google Cloud** |

---

## Veritabanı Mimarisi (`defaultdb`)

Backend servisi başlatıldığında SQLAlchemy tarafından Aiven MySQL üzerinde aşağıdaki 3 ilişkisel tablo otomatik olarak oluşturulur:

1. **`market_history`:** Arka plan işçisi ve canlı sorgular tarafından kaydedilen `BTC`, `XAU`, `USDTRY` ve `EURTRY` fiyatlarını, 24 saatlik değişim oranlarını, en yüksek/düşük değerleri ve zaman damgasını (`recorded_at`) saklar.
2. **`alerts`:** Kullanıcıların tanımladığı hedef varlık (`symbol`), alt/üst fiyat eşikleri (`min_price`, `max_price`), alıcı e-posta adresi (`email`) ve aktiflik durumunu (`is_active`) tutar.
3. **`trigger_logs`:** Tetiklenen alarmların `alert_id` yabancı anahtarını, tetiklenme fiyatını, yönünü (`ABOVE` / `BELOW`), Gemini AI tarafından üretilen analiz özetini, 3D ekran görüntüsü dosya yolunu ve e-posta iletim durumunu kaydeder.

---

## Proje Dizin Yapısı

```text
aurumpulse-3d/
├── backend/
│   ├── app/
│   │   ├── agents/          # LangGraph durum makinesi (sentinel_graph.py)
│   │   ├── api/             # REST API uç noktaları ve DB Gezgini (routes.py)
│   │   ├── core/            # Yapılandırma, SSL MySQL bağlantısı ve önbellek
│   │   ├── models/          # SQLAlchemy ORM modelleri ve Pydantic şemaları
│   │   ├── services/        # Piyasa verisi, Gemini LLM, RAG, Haber ve Mail servisleri
│   │   └── workers/         # Periyodik arka plan fiyat izleme işçisi
│   ├── Dockerfile           # Python 3.11 + Playwright Chromium imajı
│   └── requirements.txt
└── frontend/
    ├── src/                 # Next.js sayfaları, 3D sahne bileşenleri ve API istemcisi
    └── package.json
```

---

## Kurulum ve Çalıştırma

### 1. Ortam Değişkenleri (`backend/.env`)

```env
DATABASE_URL=mysql+aiomysql://KULLANICI:SIFRE@HOST:PORT/defaultdb
GEMINI_API_KEY=AIzaSy_GEMINI_API_ANAHTARINIZ
FRONTEND_URL=http://localhost:3000

# Bulut Ortamı (Render) İçin HTTPS Mail Köprüsü
EMAIL_WEBHOOK_URL=[https://script.google.com/macros/s/SCRIPT_ID/exec](https://script.google.com/macros/s/SCRIPT_ID/exec)

# Yerel Ortam İçin Klasik SMTP Yedeği
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=ornek@gmail.com
SMTP_PASS=uygulama_sifresi
```

### 2. Backend'i Yerelde Çalıştırma

```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend'i Yerelde Çalıştırma

```bash
cd frontend
npm install
npm run dev
```

---

## Temel API Uç Noktaları

* `GET /api/market/live` — Canlı BTC, XAU, USDTRY ve EURTRY fiyatlarını döndürür.
* `GET /api/market/news?symbol=BTC` — İlgili varlık için güncel Google News RSS başlıklarını getirir.
* `POST /api/alerts` & `GET /api/alerts` — Yeni fiyat alarmı oluşturur ve kayıtlı alarmları listeler.
* `POST /api/alerts/test-now` — LangGraph + Gemini + Playwright + Mail hattını anlık olarak uçtan uca test eder.
* `POST /api/rag/upload` & `GET /api/rag/search` — Yatırım strateji metinlerini sisteme yükler ve anlamsal arama yapar.
* `GET /api/db/inspect` — Aiven Cloud MySQL tablolarını tarayıcı üzerinde etkileşimli tablo arayüzü olarak sunar.
