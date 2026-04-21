"""Servis ham Excel → işlenmiş DataFrame + analiz şeetleri."""
import io, asyncio
import pandas as pd
import numpy as np
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from app.services.ai_categorizer import categorize

COL_MAP = {
    "Bölge": 1, "Bayi": 3, "Bayi Grubu": 4, "Müşteri": 6,
    "İş Emri Numarası": 7, "Şasi No": 9, "İş Emri Tarihi": 11,
    "Anket Tarihi": 12, "Uzun Anket Mi": 14, "Tavsiye": 16,
    "Tavsiye Notu": 19,
    "Randevu Aldınız Mı": 22,
    "Randevunuzu İstediğiniz Zamana Planlayabildiniz Mi": 23,
    "Randevuya Uygun Zamanda Kabul Edildiniz Mi": 24,
    "Ön Kontrol Birlikte Mi Gerçekleştirildi": 25,
    "İşlem ve Detaylar Paylaşıldı Mı": 26,
    "Bakım/Onarım Tutarı Paylaşıldı Mı": 27,
    "BYD Kasko Hk Bilgilendirme": 28, "BYD Asistanım Hk Bilgilendirme": 29,
    "İlgi ve Ağırlama": 30, "Teslim Zamanında Hazır Olma": 31,
    "İşlemler ve Fatura Detayları Hk Bilgilendirme": 32,
    "Aracın Genel Temizliği Yeterli Mi": 33, "Tek seferde Bakım/Onarım": 34,
    "Bayi ve BYD ile Paylaşım": 37, "Genel Not": 38,
}

SURVEY_COLS = [
    "Randevu Aldınız Mı", "Randevunuzu İstediğiniz Zamana Planlayabildiniz Mi",
    "Randevuya Uygun Zamanda Kabul Edildiniz Mi",
    "Ön Kontrol Birlikte Mi Gerçekleştirildi",
    "İşlem ve Detaylar Paylaşıldı Mı", "Bakım/Onarım Tutarı Paylaşıldı Mı",
    "BYD Kasko Hk Bilgilendirme", "BYD Asistanım Hk Bilgilendirme",
    "İlgi ve Ağırlama", "Teslim Zamanında Hazır Olma",
    "İşlemler ve Fatura Detayları Hk Bilgilendirme",
    "Aracın Genel Temizliği Yeterli Mi", "Tek seferde Bakım/Onarım",
]

FINAL_COLS = [
    "Bölge", "Bayi", "Bayi Grubu", "Müşteri", "İş Emri Numarası", "Şasi No",
    "İş Emri Tarihi", "AY", "Anket Tarihi", "Uzun Anket Mi",
    "Tavsiye", "TON", "Tavsiye Notu", "SENTIMENTAL 1", "SENTIMENTAL 2",
] + SURVEY_COLS + ["Bayi ve BYD ile Paylaşım", "Genel Not"]

AY_MAP = {1:"Ocak",2:"Şubat",3:"Mart",4:"Nisan",5:"Mayıs",6:"Haziran",
           7:"Temmuz",8:"Ağustos",9:"Eylül",10:"Ekim",11:"Kasım",12:"Aralık"}

DISPLAY_MAP = {
    "Randevu Aldınız Mı": "Randevu Alma",
    "Randevunuzu İstediğiniz Zamana Planlayabildiniz Mi": "Randevu Zamanı",
    "Randevuya Uygun Zamanda Kabul Edildiniz Mi": "Randevuya Kabul",
    "Ön Kontrol Birlikte Mi Gerçekleştirildi": "Ön Kontrol",
    "İşlem ve Detaylar Paylaşıldı Mı": "İşlem Bilgi",
    "Bakım/Onarım Tutarı Paylaşıldı Mı": "Tutar Bilgi",
    "BYD Kasko Hk Bilgilendirme": "Kasko Bilgi",
    "BYD Asistanım Hk Bilgilendirme": "Asistanım Bilgi",
    "İlgi ve Ağırlama": "İlgi/Ağırlama",
    "Teslim Zamanında Hazır Olma": "Teslim Zamanı",
    "İşlemler ve Fatura Detayları Hk Bilgilendirme": "Fatura Bilgi",
    "Aracın Genel Temizliği Yeterli Mi": "Araç Temizlik",
    "Tek seferde Bakım/Onarım": "Tek Seferde Onarım",
}


def _ton(x):
    try:
        v = float(x)
        return "pozitif" if v >= 9 else ("nötr" if v >= 7 else "negatif")
    except Exception:
        return None

def _eh(x):
    s = str(x).strip()
    return 1 if s == "Evet" else (0 if s == "Hayır" else np.nan)

def _calc_nps(sub):
    t = len(sub); p = (sub["TON"]=="pozitif").sum()
    n = (sub["TON"]=="negatif").sum(); nu = (sub["TON"]=="nötr").sum()
    return t, int(n), int(nu), int(p), (p-n)/t if t>0 else np.nan


async def process(file_bytes: bytes, batch_id: str) -> tuple[pd.DataFrame, bytes]:
    raw = pd.read_excel(io.BytesIO(file_bytes), sheet_name=0, header=None)
    data = raw.iloc[6:].copy().reset_index(drop=True)
    data.columns = range(len(data.columns))

    df = pd.DataFrame({col: data[idx].values for col, idx in COL_MAP.items()})
    df["AY"] = pd.to_datetime(df["İş Emri Tarihi"], errors="coerce").dt.month.map(AY_MAP)
    df["TON"] = df["Tavsiye"].apply(_ton)
    for c in SURVEY_COLS:
        df[c] = df[c].apply(_eh)

    df["İş Emri Tarihi"] = pd.to_datetime(df["İş Emri Tarihi"], errors="coerce")
    df["Anket Tarihi"]   = pd.to_datetime(df["Anket Tarihi"],   errors="coerce")
    df = df.sort_values("İş Emri Tarihi").reset_index(drop=True)

    df["SENTIMENTAL 1"] = pd.Series(dtype=object)
    df["SENTIMENTAL 2"] = pd.Series(dtype=object)

    tasks = [
        categorize(str(row["Tavsiye Notu"]), str(row["TON"]), "servis")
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


# Re-use same style helpers from satis_processor pattern
H  = PatternFill("solid", start_color="1F4E79")
B  = PatternFill("solid", start_color="2E75B6")
T  = PatternFill("solid", start_color="D6E4F0")
NTR= PatternFill("solid", start_color="FFF2CC")
NEG= PatternFill("solid", start_color="FFE0E0")
HF = Font(name="Arial", bold=True, color="FFFFFF", size=10)
TF = Font(name="Arial", bold=True, color="1F4E79", size=10)
BF = Font(name="Arial", bold=True, color="FFFFFF", size=10)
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
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(w+2,mn), mx)


def _sheet_data(ws, df):
    ws.title = "data"; ws.freeze_panes = "A2"
    headers = list(df.columns)
    for ci, h in enumerate(headers, 1): _sh(ws.cell(1, ci, h))
    ton_ci = headers.index("TON") + 1
    for ri, row in enumerate(df.itertuples(index=False), 2):
        for ci, val in enumerate(row, 1):
            v = None if (isinstance(val, float) and np.isnan(val)) else val
            if isinstance(v, pd.Timestamp): v = v.strftime("%d.%m.%Y")
            cell = ws.cell(ri, ci, v)
            fill = NTR if (ci==ton_ci and v=="nötr") else (NEG if (ci==ton_ci and v=="negatif") else None)
            _sc(cell, fill=fill)
    last_col = get_column_letter(len(headers))
    tbl = Table(displayName="ServisData", ref=f"A1:{last_col}{len(df)+1}")
    tbl.tableStyleInfo = TableStyleInfo(name="TableStyleMedium9", showRowStripes=True)
    ws.add_table(tbl)
    _aw(ws)


def _sheet_nps(ws, df):
    ws.freeze_panes = "A4"
    hdrs = ["Bölge/Bayi","Anket Katılımı","Negatif","Nötr","Pozitif","NPS"]
    for ci, h in enumerate(hdrs, 1): _sh(ws.cell(3,ci,h))
    ri = 4
    for bolge in sorted(df["Bölge"].dropna().unique()):
        bdf = df[df["Bölge"]==bolge]
        t,n,nu,p,nps = _calc_nps(bdf)
        ws.cell(ri,1,str(bolge)); _sc(ws.cell(ri,1),bold=True,fill=B); ws.cell(ri,1).font=BF
        for ci2,v in zip([2,3,4,5,6],[t,n or None,nu or None,p,nps]):
            cell=ws.cell(ri,ci2,v); _sc(cell,bold=True,fill=B,align=CTR); cell.font=BF
            if ci2==6 and v is not None: cell.number_format="0.0%"
        ri+=1
        for bayi in sorted(bdf["Bayi"].dropna().unique()):
            bydf=bdf[bdf["Bayi"]==bayi]; t2,n2,nu2,p2,nps2=_calc_nps(bydf)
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
    long_df = df[df["Uzun Anket Mi"]=="Evet"]
    cols = ["Bayi"] + list(DISPLAY_MAP.values())
    for ci,h in enumerate(cols,1): _sh(ws.cell(3,ci,h))
    ri=4
    for bayi in sorted(long_df["Bayi"].dropna().unique()):
        bdf=long_df[long_df["Bayi"]==bayi]
        ws.cell(ri,1,bayi); _sc(ws.cell(ri,1))
        for ci2,(orig,_) in enumerate(DISPLAY_MAP.items(),2):
            vals=bdf[orig].dropna(); v=vals.mean() if len(vals)>0 else None
            cell=ws.cell(ri,ci2,round(v,4) if v is not None else None)
            _sc(cell,align=CTR)
            if v is not None: cell.number_format="0.0%"
        ri+=1
    ws.cell(ri,1,"Grand Total"); _sc(ws.cell(ri,1),bold=True,fill=T); ws.cell(ri,1).font=TF
    for ci2,(orig,_) in enumerate(DISPLAY_MAP.items(),2):
        vals=long_df[orig].dropna(); v=vals.mean() if len(vals)>0 else None
        cell=ws.cell(ri,ci2,round(v,4) if v is not None else None)
        _sc(cell,bold=True,fill=T,align=CTR); cell.font=TF
        if v is not None: cell.number_format="0.0%"
    _aw(ws)


def _sheet_sentiment(ws, df):
    sent=df[df["SENTIMENTAL 1"].notna()][["SENTIMENTAL 1","SENTIMENTAL 2"]]
    _sh(ws.cell(3,1,"Row Labels")); _sh(ws.cell(3,2,"Count"))
    ri=4
    for ana in sent["SENTIMENTAL 1"].unique():
        sub=sent[sent["SENTIMENTAL 1"]==ana]
        ws.cell(ri,1,ana); _sc(ws.cell(ri,1),bold=True,fill=T); ws.cell(ri,1).font=TF
        ws.cell(ri,2,len(sub)); _sc(ws.cell(ri,2),bold=True,fill=T,align=CTR); ws.cell(ri,2).font=TF
        ri+=1
        for alt,cnt in sub["SENTIMENTAL 2"].value_counts().items():
            ws.cell(ri,1,"    "+str(alt)); _sc(ws.cell(ri,1))
            ws.cell(ri,2,int(cnt)); _sc(ws.cell(ri,2),align=CTR); ri+=1
    ws.cell(ri,1,"Grand Total"); _sc(ws.cell(ri,1),bold=True,fill=T); ws.cell(ri,1).font=TF
    ws.cell(ri,2,len(sent)); _sc(ws.cell(ri,2),bold=True,fill=T,align=CTR); ws.cell(ri,2).font=TF
    _aw(ws)


def _sheet_prim(ws, df):
    _sh(ws.cell(1,1,"Bayi")); _sh(ws.cell(1,2,"Toplam Katılım"))
    _sh(ws.cell(1,3,"NPS")); _sh(ws.cell(1,4,"Prim Oranı")); _sh(ws.cell(1,5,"Not"))
    G075=PatternFill("solid",start_color="E2EFDA")
    G050=PatternFill("solid",start_color="FFF2CC")
    R=PatternFill("solid",start_color="FFE0E0")
    ri=2
    rows=[]
    for bayi in sorted(df["Bayi"].dropna().unique()):
        t,n,nu,p,nps=_calc_nps(df[df["Bayi"]==bayi])
        prim = 1.0 if (nps is not None and not np.isnan(nps) and nps>=0.75) else \
               0.75 if (nps is not None and not np.isnan(nps) and nps>=0.70) else \
               0.50 if (nps is not None and not np.isnan(nps) and nps>=0.65) else 0.0
        rows.append((bayi,t,nps,prim))
    rows.sort(key=lambda x: x[2] if x[2] is not None and not np.isnan(x[2]) else -1, reverse=True)
    for bayi,t,nps,prim in rows:
        f=G075 if prim>=1.0 else (G050 if prim>=0.5 else R)
        ws.cell(ri,1,bayi); _sc(ws.cell(ri,1))
        ws.cell(ri,2,t); _sc(ws.cell(ri,2),align=CTR)
        nc=ws.cell(ri,3,nps); _sc(nc,align=CTR); nc.number_format="0.0%"
        pc=ws.cell(ri,4,prim); _sc(pc,fill=f,align=CTR); pc.font=Font(name="Arial",size=10,bold=True)
        ri+=1
    _aw(ws)
