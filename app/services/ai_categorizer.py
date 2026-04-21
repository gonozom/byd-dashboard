"""
Otomatik SENTIMENTAL kategorileme — Claude Haiku kullanır.
Negatif/nötr müşteri notlarını analiz edip ANA + ALT başlık atar.
"""
import os, json, httpx

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
MODEL = "claude-haiku-4-5-20251001"

KATEGORILER = {
    "satis": {
        "ana": [
            "Teslimat Deneyimi",
            "İletişim & İlgi & Karşılama & Ağırlama",
            "Ürün Tanıtımı",
            "Tesis",
            "Fiyat",
            "Ürün",
            "Diğer",
        ],
        "alt": [
            "Araç Teslim Sürecinde Gecikme",
            "Araç Temizliği / Teslimat Hazırlığı Eksikliği",
            "Teslim Sonrası Fark Edilen Arıza",
            "Teslim Esnasında Araçta Hasar",
            "Teslim Esnasında Araçta Arıza",
            "Satış Danışmanı İlgisizliği",
            "Satış Danışmanı Bilgilendirme Yetersizliği",
            "Bayiye ulaşamama",
            "Test Sürüşü Yapamama",
            "Zorunlu Aksesuar/Hizmet Satışı",
            "Aksesuar Teslimi / Montaj/Uygulama Süreciyle İlgili Sorunlar",
            "Hediye Beklentisi",
            "Showroom Fiziksel Koşulları",
            "Araç Bulunurluğu / Stok Sorunu",
            "Araç Özellikleriyle İlgili Memnuniyetsizlik",
            "Fiyat",
            "Diğer",
        ],
    },
    "servis": {
        "ana": [
            "Onarım Kalitesi & İlk  Seferde Onarım",
            "Müşteri İletişimi & Proaktif İletişim",
            "Yedek Parça Tedarik Süreci",
            "Araç Teslimi",
            "Fiyat",
            "Tesis",
            "Ürün",
            "Diğer",
        ],
        "alt": [
            "Eksik/Özensiz İşlem Yapılması - Sorunun Hala Devam Etmesi",
            "İlk Müdahalede Sorunun Giderilememesi",
            "Servis Hizmeti Gecikmesi",
            "Servis Randevusu Gecikmesi",
            "Danışman Teknik Bilgilendirme Yetersizliği",
            "Orijinal Olmayan Ürün",
            "Araçta İşlem Kaynaklı Hasar",
            "Araçta İşlem Kaynaklı Sorun",
            "Yeterli danışman bulunmaması",
            "Garanti Süreci Memnuniyetsizliği",
            "Danışman İlgisizliği",
            "Bayiye Ulaşamama",
            "Müşteri Ağırlama/İkram Eksikliği",
            "Randevu Alamama",
            "İkame Araç Temini ile İlgili Sorunlar",
            "Araç Temizlik Durumu / Teslim Kalitesi",
            "Fiyat",
            "Bekleme Alanı",
            "Servis Alanı",
            "Yedek Parça Tedarik Süreci",
            "Araç Özellikleriyle İlgili Memnuniyetsizlik",
            "Diğer",
        ],
    },
}


async def categorize(note: str, ton: str, tip: str) -> tuple[str | None, str | None]:
    """
    Müşteri notunu analiz edip (ANA BAŞLIK, ALT BAŞLIK) döner.
    Pozitif müşteriler için (None, None) döner.
    API key yoksa kural tabanlı fallback çalışır.
    """
    if ton == "pozitif" or not (note or "").strip():
        return None, None

    if not ANTHROPIC_API_KEY:
        return _rule_based(note, tip)

    kat = KATEGORILER.get(tip, KATEGORILER["servis"])
    prompt = f"""Aşağıdaki Türkçe müşteri geri bildirimini analiz et ve en uygun kategoriyi seç.

Müşteri notu: "{note}"

ANA BAŞLIKLAR (birini seç):
{json.dumps(kat['ana'], ensure_ascii=False)}

ALT BAŞLIKLAR (birini seç):
{json.dumps(kat['alt'], ensure_ascii=False)}

Kural: Eğer hiçbir kategori uymuyorsa "Diğer" seç.
Sadece JSON döndür, başka hiçbir şey yazma:
{{"sentimental_1": "<ANA BAŞLIK>", "sentimental_2": "<ALT BAŞLIK>"}}"""

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": ANTHROPIC_API_KEY,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": MODEL,
                    "max_tokens": 120,
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            r.raise_for_status()
            text = r.json()["content"][0]["text"].strip()
            data = json.loads(text)
            return data.get("sentimental_1"), data.get("sentimental_2")
    except Exception:
        return _rule_based(note, tip)


def _rule_based(note: str, tip: str) -> tuple[str, str]:
    """API olmadan basit anahtar kelime eşleşmesi."""
    note_l = note.lower()
    if tip == "satis":
        if any(k in note_l for k in ["gecik", "teslim", "bekle", "süre"]):
            return "Teslimat Deneyimi", "Araç Teslim Sürecinde Gecikme"
        if any(k in note_l for k in ["ilgi", "ilgilenmedi", "danışman", "ulaşamadım"]):
            return "İletişim & İlgi & Karşılama & Ağırlama", "Satış Danışmanı İlgisizliği"
        if any(k in note_l for k in ["fiyat", "pahalı", "zam"]):
            return "Fiyat", "Fiyat"
        if any(k in note_l for k in ["temiz", "kirli", "toz"]):
            return "Teslimat Deneyimi", "Araç Temizliği / Teslimat Hazırlığı Eksikliği"
    else:
        if any(k in note_l for k in ["çözülmedi", "giderilmedi", "yine aynı", "hâlâ"]):
            return "Onarım Kalitesi & İlk  Seferde Onarım", "Eksik/Özensiz İşlem Yapılması - Sorunun Hala Devam Etmesi"
        if any(k in note_l for k in ["uzun süre", "bekledim", "gecikti", "saatler"]):
            return "Onarım Kalitesi & İlk  Seferde Onarım", "Servis Hizmeti Gecikmesi"
        if any(k in note_l for k in ["fiyat", "pahalı", "ücret"]):
            return "Fiyat", "Fiyat"
        if any(k in note_l for k in ["temiz", "kirli", "toz", "leке"]):
            return "Araç Teslimi", "Araç Temizlik Durumu / Teslim Kalitesi"
        if any(k in note_l for k in ["bilgi", "bilgilendirme", "anlatmadı"]):
            return "Müşteri İletişimi & Proaktif İletişim", "Danışman Teknik Bilgilendirme Yetersizliği"
    return "Diğer", "Diğer"
