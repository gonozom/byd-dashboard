"""Satış ham Excel → işlenmiş DataFrame + analiz şeetleri."""
import io, asyncio
import pandas as pd
import numpy as np
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from app.services.ai_categorizer import categorize

# ── Sütun eşlemeleri (ham dosyadaki index → isim) ─────────────
COL_MAP = {
    "Bölge": 1, "Bayi": 2, "Bayi Grubu": 4, "Müşteri": 5,
    "Şasi No": 7, "Fatura Tarihi": 9, "Anket Tarihi": 10,
    "Uzun Anket Mi": 11, "Tavsiye": 14, "Tavsiye Notu": 15,
    "Karşılama ve Danışmana Yönlendirme": 16,
    "İhtiyaç Analizi ve Model Önerisi": 17,
    "Ürün Bilgisi ve Hakimiyet": 18,
    "Test Sürüş Teklifi": 19, "Test Sürüş Yaptı Mı": 20,
    "Test Sürüş Aracı Genel Durum": 21, "Rota ve Süre Yeterliliği": 22,
    "BYD Kasko Hk Bilgilendirme": 23,
    "Güncel Kampanyalar Hk Bilgilendirme": 24,
    "Şarj Etme Yöntemleri Hk Bilgilendirme": 25,
    "Araç Teslimat Zamanı Hk Bilgilendirme": 26,
    "Teslimat Söz Verilen Zamanda Gerçekleşti Mi": 27,
    "Temiz ve Eksiksiz Teslimat Gerçekleşti Mi": 28,
    "Araç Tanıtım ve Bilgilendirme Yapıldı Mı": 29,
    "Servis Ekibi ile Tanıştırıldı Mı": 30,
    "Bakım Periyodları Hk Bilgilendirme": 31,
    "Yolyardım ve Garanti Süreleri Hk Bilgilendirme": 32,
    "Marka Tercih Sebebi": 33, "Bayi ve BYD ile Paylaşım": 34,
    "Genel not": 35,
}

SURVEY_COLS = [
    "Karşılama ve Danışmana Yönlendirme", "İhtiyaç Analizi ve Model Önerisi",
    "Ürün Bilgisi ve Hakimiyet", "Test Sürüş Teklifi", "Test Sürüş Yaptı Mı",
    "Test Sürüş Aracı Genel Durum", "Rota ve Süre Yeterliliği",
    "BYD Kasko Hk Bilgilendirme", "Güncel Kampanyalar Hk Bilgilendirme",
    "Şarj Etme Yöntemleri Hk Bilgilendirme", "Araç Teslimat Zamanı Hk Bilgilendirme",
    "Teslimat Söz Verilen Zamanda Gerçekleşti Mi",
    "Temiz ve Eksiksiz Teslimat Gerçekleşti Mi",
    "Araç Tanıtım ve Bilgilendirme Yapıldı Mı", "Servis Ekibi ile Tanıştırıldı Mı",
    "Bakım Periyodları Hk Bilgilendirme",
    "Yolyardım ve Garanti Süreleri Hk Bilgilendirme",
]

FINAL_COLS = [
    "Bölge", "Bayi", "Bayi Grubu", "Müşteri", "Şasi No",
    "Fatura Tarihi", "AY", "Anket Tarihi", "Uzun Anket Mi",
    "Tavsiye", "TON", "Tavsiye Notu", "SENTIMENTAL 1", "SENTIMENTAL 2",
] + SURVEY_COLS + ["Marka Tercih Sebebi", "Bayi ve BYD ile Paylaşım", "Genel not"]

AY_MAP = {1:"Ocak",2:"Şubat",3:"Mart",4:"Nisan",5:"Mayıs",6:"Haziran",
           7:"Temmuz",8:"Ağustos",9:"Eylül",10:"Ekim",11:"Kasım",12:"Aralık"}


def _ton(x):
    try:
        v = float(x)
        return "pozitif" if v >= 9 else ("nötr" if v >= 7 else "negatif")
    except Exception:
        return None

def _eh(x):
    s = str(x).strip()
    return 1 if s == "Evet" else (0 if s == "Hayır" else np.nan)


async def process(file_bytes: bytes, batch_id: str) -> tuple[pd.DataFrame, bytes]:
    """
    Ham Excel bytes → (temiz DataFrame, işlenmiş Excel bytes)
    """
    raw = pd.read_excel(io.BytesIO(file_bytes), sheet_name=0, header=None)
    data = raw.iloc[6:].copy().reset_index(drop=True)
    data.columns = range(len(data.columns))

    df = pd.DataFrame({col: data[idx].values for col, idx in COL_MAP.items()})
    df["AY"] = pd.to_datetime(df["Fatura Tarihi"], errors="coerce").dt.month.map(AY_MAP)
    df["TON"] = df["Tavsiye"].apply(_ton)
    for c in SURVEY_COLS:
        df[c] = df[c].apply(_eh)

    df["Fatura Tarihi"] = pd.to_datetime(df["Fatura Tarihi"], errors="coerce")
    df["Anket Tarihi"]  = pd.to_datetime(df["Anket Tarihi"],  errors="coerce")
    df = df.sort_values("Fatura Tarihi").reset_index(drop=True)

    # SENTIMENTAL — Claude API (asyncio concurrent)
    df["SENTIMENTAL 1"] = pd.Series(dtype=object)
    df["SENTIMENTAL 2"] = pd.Series(dtype=object)

    tasks = [
        categorize(str(row["Tavsiye Notu"]), str(row["TON"]), "satis")
        for _, row in df.iterrows()
    ]
    results = []
    for i in range(0, len(tasks), 5):
        batch = tasks[i:i+5]
        br = await asyncio.gather(*batch, return_exceptions=True)
        for r in br:
            results.append(r if not isinstance(r, Exception) else (None, None))
        if i + 5 < len(tasks):
            await asyncio.sleep(0.5)
    for i, (s1, s2) in enumerate(results):
        df.at[i, "SENTIMENTAL 1"] = s1
        df.at[i, "SENTIMENTAL 2"] = s2

    df = df[FINAL_COLS]
    excel_bytes = _build_excel(df)
    return df, excel_bytes


def _build_excel(df: pd.DataFrame) -> bytes:
    wb = Workbook()
    _sheet_data(wb.active, df)
    _sheet_nps(wb.create_sheet("nps"), df)
    _sheet_uzun(wb.create_sheet("uzun anket sonuçları"), df)
    _sheet_sentiment(wb.create_sheet("sentiment"), df)
    _sheet_prim(wb.create_sheet("prim notlar"), df)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── Style helpers ──────────────────────────────────────────────
H  = PatternFill("solid", start_color="1F4E79")
B  = PatternFill("solid", start_color="2E75B6")
T  = PatternFill("solid", start_color="D6E4F0")
NTR= PatternFill("solid", start_color="FFF2CC")
NEG= PatternFill("solid", start_color="FFE0E0")
HF = Font(name="Arial", bold=True, color="FFFFFF", size=10)
TF = Font(name="Arial", bold=True, color="1F4E79", size=10)
BF = Font(name="Arial", bold=True, color="FFFFFF", size=10)
CF = Font(name="Arial", size=10)
THIN = Side(style="thin", color="BDD7EE")
TB   = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
CTR  = Alignment(horizontal="center", vertical="center")
MID  = Alignment(vertical="center")

def _sh(cell, fill=None, font=None):
    cell.fill = fill or H; cell.font = font or HF
    cell.alignment = CTR; cell.border = TB

def _sc(cell, bold=False, fill=None, align=None):
    cell.font = Font(name="Arial", size=10, bold=bold)
    cell.alignment = align or MID; cell.border = TB
    if fill: cell.fill = fill

def _aw(ws, mn=8, mx=50):
    for col in ws.columns:
        w = max((len(str(c.value or "")) for c in col), default=mn)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(w+2, mn), mx)

def _calc_nps(sub):
    t = len(sub); p = (sub["TON"]=="pozitif").sum()
    n = (sub["TON"]=="negatif").sum(); nu = (sub["TON"]=="nötr").sum()
    return t, int(n), int(nu), int(p), (p-n)/t if t>0 else np.nan


def _sheet_data(ws, df):
    ws.title = "data"; ws.freeze_panes = "A2"
    headers = list(df.columns)
    for ci, h in enumerate(headers, 1): _sh(ws.cell(1, ci, h))
    ton_ci = headers.index("TON") + 1
    for ri, row in enumerate(df.itertuples(index=False), 2):
        for ci, val in enumerate(row, 1):
            v = None if (isinstance(val, float) and np.isnan(val)) else val
            if isinstance(v, pd.Timestamp): v = v.strftime("%d.%m.%Y %H:%M") if v.hour else v.strftime("%d.%m.%Y")
            cell = ws.cell(ri, ci, v)
            fill = NTR if (ci == ton_ci and v == "nötr") else (NEG if (ci == ton_ci and v == "negatif") else None)
            _sc(cell, fill=fill)
    last_col = get_column_letter(len(headers))
    tbl = Table(displayName="SatisData", ref=f"A1:{last_col}{len(df)+1}")
    tbl.tableStyleInfo = TableStyleInfo(name="TableStyleMedium9", showRowStripes=True)
    ws.add_table(tbl)
    _aw(ws)


def _sheet_nps(ws, df):
    ws.freeze_panes = "A4"
    hdrs = ["Bölge/Bayi", "Anket Katılımı", "Negatif", "Nötr", "Pozitif", "NPS"]
    for ci, h in enumerate(hdrs, 1): _sh(ws.cell(3, ci, h))
    ri = 4
    for bolge in sorted(df["Bölge"].dropna().unique()):
        bdf = df[df["Bölge"] == bolge]
        t, n, nu, p, nps = _calc_nps(bdf)
        ws.cell(ri, 1, str(bolge)); _sc(ws.cell(ri,1), bold=True, fill=B); ws.cell(ri,1).font=BF
        for ci2,v in zip([2,3,4,5,6],[t, n or None, nu or None, p, nps]):
            cell=ws.cell(ri,ci2,v); _sc(cell, bold=True, fill=B, align=CTR); cell.font=BF
            if ci2==6 and v is not None: cell.number_format="0.0%"
        ri += 1
        for bayi in sorted(bdf["Bayi"].dropna().unique()):
            bydf = bdf[bdf["Bayi"]==bayi]; t2,n2,nu2,p2,nps2=_calc_nps(bydf)
            ws.cell(ri,1,bayi); _sc(ws.cell(ri,1))
            for ci2,v in zip([2,3,4,5,6],[t2,n2 or None,nu2 or None,p2,nps2]):
                cell=ws.cell(ri,ci2,v); _sc(cell,align=CTR)
                if ci2==6 and v is not None: cell.number_format="0.0%"
            ri+=1
    t0,n0,nu0,p0,nps0=_calc_nps(df)
    ws.cell(ri,1,"Total"); _sc(ws.cell(ri,1),bold=True,fill=T); ws.cell(ri,1).font=TF
    for ci2,v in zip([2,3,4,5,6],[t0,n0 or None,nu0 or None,p0,nps0]):
        cell=ws.cell(ri,ci2,v); _sc(cell,bold=True,fill=T,align=CTR); cell.font=TF
        if ci2==6 and v is not None: cell.number_format="0.0%"
    _aw(ws)


def _sheet_uzun(ws, df):
    display_map = {
        "Karşılama ve Danışmana Yönlendirme": "Karşılama ve Yönlendirme",
        "İhtiyaç Analizi ve Model Önerisi": "İhtiyaç Analizi",
        "Ürün Bilgisi ve Hakimiyet": "Ürün Bilgisi",
        "Test Sürüş Teklifi": "Test Sürüş Teklifi",
        "Test Sürüş Yaptı Mı": "Test Sürüşü",
        "Test Sürüş Aracı Genel Durum": "Araç Durumu",
        "Rota ve Süre Yeterliliği": "Rota/Süre",
        "BYD Kasko Hk Bilgilendirme": "Kasko Bilgi",
        "Güncel Kampanyalar Hk Bilgilendirme": "Kampanya Bilgi",
        "Şarj Etme Yöntemleri Hk Bilgilendirme": "Şarj Bilgi",
        "Araç Teslimat Zamanı Hk Bilgilendirme": "Teslimat Bilgi",
        "Teslimat Söz Verilen Zamanda Gerçekleşti Mi": "Teslim Zamanı",
        "Temiz ve Eksiksiz Teslimat Gerçekleşti Mi": "Temiz Teslim",
        "Araç Tanıtım ve Bilgilendirme Yapıldı Mı": "Araç Tanıtım",
        "Servis Ekibi ile Tanıştırıldı Mı": "Servis Tanıtım",
        "Bakım Periyodları Hk Bilgilendirme": "Bakım Bilgi",
        "Yolyardım ve Garanti Süreleri Hk Bilgilendirme": "Garanti Bilgi",
    }
    long_df = df[df["Uzun Anket Mi"] == "Evet"]
    cols = ["Bayi"] + list(display_map.values())
    for ci, h in enumerate(cols, 1): _sh(ws.cell(3, ci, h))
    ri = 4
    for bayi in sorted(long_df["Bayi"].dropna().unique()):
        bdf = long_df[long_df["Bayi"] == bayi]
        ws.cell(ri,1,bayi); _sc(ws.cell(ri,1))
        for ci2, (orig, _) in enumerate(display_map.items(), 2):
            vals = bdf[orig].dropna(); v = vals.mean() if len(vals)>0 else None
            cell=ws.cell(ri,ci2, round(v,4) if v is not None else None)
            _sc(cell,align=CTR)
            if v is not None: cell.number_format="0.0%"
        ri += 1
    ws.cell(ri,1,"Grand Total"); _sc(ws.cell(ri,1),bold=True,fill=T); ws.cell(ri,1).font=TF
    for ci2, (orig, _) in enumerate(display_map.items(), 2):
        vals=long_df[orig].dropna(); v=vals.mean() if len(vals)>0 else None
        cell=ws.cell(ri,ci2, round(v,4) if v is not None else None)
        _sc(cell,bold=True,fill=T,align=CTR); cell.font=TF
        if v is not None: cell.number_format="0.0%"
    _aw(ws)


def _sheet_sentiment(ws, df):
    sent = df[df["SENTIMENTAL 1"].notna()][["SENTIMENTAL 1","SENTIMENTAL 2"]]
    _sh(ws.cell(3,1,"Row Labels")); _sh(ws.cell(3,2,"Count"))
    ri = 4
    for ana in sent["SENTIMENTAL 1"].unique():
        sub = sent[sent["SENTIMENTAL 1"]==ana]
        ws.cell(ri,1,ana); _sc(ws.cell(ri,1),bold=True,fill=T); ws.cell(ri,1).font=TF
        ws.cell(ri,2,len(sub)); _sc(ws.cell(ri,2),bold=True,fill=T,align=CTR); ws.cell(ri,2).font=TF
        ri += 1
        for alt, cnt in sub["SENTIMENTAL 2"].value_counts().items():
            ws.cell(ri,1,"    "+str(alt)); _sc(ws.cell(ri,1))
            ws.cell(ri,2,int(cnt)); _sc(ws.cell(ri,2),align=CTR)
            ri += 1
    ws.cell(ri,1,"Grand Total"); _sc(ws.cell(ri,1),bold=True,fill=T); ws.cell(ri,1).font=TF
    ws.cell(ri,2,len(sent)); _sc(ws.cell(ri,2),bold=True,fill=T,align=CTR); ws.cell(ri,2).font=TF
    _aw(ws)


def _sheet_prim(ws, df):
    _sh(ws.cell(1,1,"Bayi")); _sh(ws.cell(1,2,"Toplam Katılım"))
    _sh(ws.cell(1,3,"NPS")); _sh(ws.cell(1,4,"Prim"))
    G = PatternFill("solid",start_color="E2EFDA")
    R = PatternFill("solid",start_color="FFE0E0")
    ri = 2
    rows = []
    for bayi in sorted(df["Bayi"].dropna().unique()):
        t,n,nu,p,nps = _calc_nps(df[df["Bayi"]==bayi])
        prim = 1 if (nps is not None and not np.isnan(nps) and nps>=0.75) else 0
        rows.append((bayi,t,nps,prim))
    rows.sort(key=lambda x: x[2] if x[2] is not None and not np.isnan(x[2]) else -1, reverse=True)
    for bayi,t,nps,prim in rows:
        f = G if prim else R
        ws.cell(ri,1,bayi); _sc(ws.cell(ri,1))
        ws.cell(ri,2,t); _sc(ws.cell(ri,2),align=CTR)
        nc=ws.cell(ri,3,nps); _sc(nc,align=CTR); nc.number_format="0.0%"
        pc=ws.cell(ri,4,prim); _sc(pc,fill=f,align=CTR); pc.font=Font(name="Arial",size=10,bold=True)
        ri+=1
    t0,n0,nu0,p0,nps0=_calc_nps(df)
    ws.cell(ri,1,"Total"); _sc(ws.cell(ri,1),bold=True,fill=T); ws.cell(ri,1).font=TF
    ws.cell(ri,2,t0); _sc(ws.cell(ri,2),bold=True,fill=T,align=CTR); ws.cell(ri,2).font=TF
    nc=ws.cell(ri,3,nps0); _sc(nc,bold=True,fill=T,align=CTR); nc.number_format="0.0%"; nc.font=TF
    _aw(ws)
