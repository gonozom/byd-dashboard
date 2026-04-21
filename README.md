# BYD Çağrı Merkezi Dashboard

FastAPI + SQLite + vanilla JS ile BYD çağrı merkezi memnuniyet anketi yönetim sistemi.

## Özellikler

- **Ham Excel → İşlenmiş Excel** otomatik dönüşümü (pandas + openpyxl)
- **Claude AI** ile otomatik SENTIMENTAL kategorileme (negatif/nötr müşteriler)
- **Satış / Servis** ayrı analiz, tek dashboardda toggle
- **Anket Tarihi** bazlı tarih filtresi
- **NPS, Uzun Anket, Sentiment, Prim** sekmeleri + görselleştirme
- **SQLite** (başlangıç) → PostgreSQL'e kolay geçiş

---

## Yerel Geliştirme

```bash
# 1. Repo klonla
git clone https://github.com/KULLANICIADINIZ/byd-dashboard.git
cd byd-dashboard

# 2. Ortam dosyası
cp .env.example .env
# .env dosyasını düzenle, ANTHROPIC_API_KEY ekle

# 3. Python ortamı
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 4. Çalıştır
uvicorn app.main:app --reload --port 8000

# Tarayıcı: http://localhost:8000
```

---

## Hostinger VPS Deploy

### 1. VPS Hazırlık

```bash
# SSH ile bağlan
ssh root@VPS_IP

# Docker yükle
curl -fsSL https://get.docker.com | sh
usermod -aG docker $USER

# Docker Compose yükle
apt-get install -y docker-compose-plugin

# Proje klasörü
mkdir ~/byd-dashboard && cd ~/byd-dashboard
git clone https://github.com/KULLANICIADINIZ/byd-dashboard.git .

# Ortam dosyası
cp .env.example .env
nano .env   # ANTHROPIC_API_KEY ve diğerlerini doldur
```

### 2. Uygulama Başlat

```bash
# İlk başlatma
docker compose up -d --build

# Logları izle
docker compose logs -f app
```

### 3. Nginx Kurulum

```bash
apt-get install -y nginx certbot python3-certbot-nginx

# Config kopyala
cp nginx/default.conf /etc/nginx/sites-available/byd-dashboard
# yourdomain.com'u kendi domaininizle değiştir
nano /etc/nginx/sites-available/byd-dashboard

ln -s /etc/nginx/sites-available/byd-dashboard /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx

# SSL (domain DNS'i sunucuya yönlenmiş olmalı)
certbot --nginx -d yourdomain.com -d www.yourdomain.com
```

### 4. GitHub Actions (Otomatik Deploy)

GitHub repo → Settings → Secrets → Actions:

| Secret | Değer |
|--------|-------|
| `VPS_HOST` | Sunucu IP adresi |
| `VPS_USER` | `root` (veya kullanıcı adı) |
| `VPS_SSH_KEY` | SSH private key (`cat ~/.ssh/id_rsa`) |

Artık `main` branch'e her push'ta otomatik deploy!

---

## Kullanım

1. Tarayıcıda dashboard'u aç
2. **📤 Yükle** sekmesine git
3. Üstten **Satış** veya **Servis** seç
4. Ham Excel'i sürükle/bırak
5. Claude AI kategorize eder → önizleme gösterilir
6. **⬇ İşlenmiş Excel İndir** ile Excel al
7. **✓ Onayla** ile veritabanına ekle → Dashboard güncellenir

---

## Ortam Değişkenleri

| Değişken | Açıklama | Varsayılan |
|----------|----------|------------|
| `ANTHROPIC_API_KEY` | Claude API key | — |
| `DATABASE_URL` | DB bağlantısı | `sqlite:////app/data/byd_dashboard.db` |

---

## PostgreSQL'e Geçiş

```bash
# .env dosyasında DATABASE_URL'yi değiştir:
DATABASE_URL=postgresql://user:password@localhost:5432/byd

# PostgreSQL kur (Hostinger'da zaten varsa atla)
apt-get install -y postgresql postgresql-contrib
sudo -u postgres createuser byd_user
sudo -u postgres createdb byd_dashboard -O byd_user

# requirements.txt'e ekle:
# psycopg2-binary==2.9.9

# Yeniden başlat
docker compose up -d --build
```
