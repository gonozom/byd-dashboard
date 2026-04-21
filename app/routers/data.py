from datetime import datetime
from collections import defaultdict
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.database import get_db, SurveyRecord

router = APIRouter()


def _nps(pos, neg, total):
    return round((pos - neg) / total, 6) if total > 0 else None


def _apply_date_filter(q, start, end):
    if start:
        try: q = q.filter(SurveyRecord.anket_tarihi >= datetime.fromisoformat(start))
        except: pass
    if end:
        try: q = q.filter(SurveyRecord.anket_tarihi <= datetime.fromisoformat(end + "T23:59:59"))
        except: pass
    return q


def _record_to_dict(r):
    return {
        "id": r.id, "bolge": r.bolge, "bayi": r.bayi, "bayi_grubu": r.bayi_grubu,
        "musteri": r.musteri, "sasi_no": r.sasi_no,
        "fatura_tarihi": r.fatura_tarihi.strftime("%d.%m.%Y") if r.fatura_tarihi else None,
        "anket_tarihi": r.anket_tarihi.strftime("%d.%m.%Y") if r.anket_tarihi else None,
        "ay": r.ay, "uzun_anket_mi": r.uzun_anket_mi,
        "tavsiye": r.tavsiye, "ton": r.ton,
        "tavsiye_notu": r.tavsiye_notu,
        "sentimental_1": r.sentimental_1, "sentimental_2": r.sentimental_2,
        "survey_data": r.survey_data or {},
    }


@router.get("/summary")
def get_summary(tip: str = Query(...), start: str = Query(None), end: str = Query(None),
                db: Session = Depends(get_db)):
    q = db.query(SurveyRecord).filter(SurveyRecord.tip == tip)
    q = _apply_date_filter(q, start, end)
    records = q.all()
    total = len(records)
    if total == 0:
        return {"total": 0, "pos": 0, "neg": 0, "ntr": 0, "nps": None, "bayiler": 0}
    pos = sum(1 for r in records if r.ton == "pozitif")
    neg = sum(1 for r in records if r.ton == "negatif")
    return {"total": total, "pos": pos, "neg": neg, "ntr": total - pos - neg,
            "nps": _nps(pos, neg, total),
            "bayiler": len(set(r.bayi for r in records if r.bayi))}


@router.get("/records")
def get_records(tip: str = Query(...), start: str = Query(None), end: str = Query(None),
                bayi: str = Query(None), ton: str = Query(None),
                db: Session = Depends(get_db)):
    q = db.query(SurveyRecord).filter(SurveyRecord.tip == tip)
    q = _apply_date_filter(q, start, end)
    if bayi: q = q.filter(SurveyRecord.bayi == bayi)
    if ton:  q = q.filter(SurveyRecord.ton  == ton)
    return [_record_to_dict(r) for r in q.order_by(SurveyRecord.anket_tarihi).all()]


@router.get("/nps")
def get_nps(tip: str = Query(...), start: str = Query(None), end: str = Query(None),
            db: Session = Depends(get_db)):
    q = db.query(SurveyRecord).filter(SurveyRecord.tip == tip)
    q = _apply_date_filter(q, start, end)
    records = q.all()
    by_bolge: dict = {}
    for r in records:
        b = r.bolge or "?"; by_ = r.bayi or "?"
        by_bolge.setdefault(b, {}).setdefault(by_, {"pos": 0, "neg": 0, "ntr": 0, "total": 0})
        by_bolge[b][by_]["total"] += 1
        if r.ton == "pozitif":  by_bolge[b][by_]["pos"] += 1
        elif r.ton == "negatif": by_bolge[b][by_]["neg"] += 1
        else:                    by_bolge[b][by_]["ntr"] += 1
    result = []
    for bolge, bayiler in sorted(by_bolge.items()):
        b_tot = b_pos = b_neg = b_ntr = 0
        bayi_list = []
        for bayi, d in sorted(bayiler.items()):
            nps = _nps(d["pos"], d["neg"], d["total"])
            bayi_list.append({**d, "bayi": bayi, "nps": nps})
            b_tot += d["total"]; b_pos += d["pos"]; b_neg += d["neg"]; b_ntr += d["ntr"]
        result.append({"bolge": bolge, "total": b_tot, "pos": b_pos, "neg": b_neg, "ntr": b_ntr,
                        "nps": _nps(b_pos, b_neg, b_tot),
                        "bayiler": sorted(bayi_list, key=lambda x: -(x["nps"] or 0))})
    tot = sum(r["total"] for r in result)
    pos = sum(r["pos"]   for r in result)
    neg = sum(r["neg"]   for r in result)
    return {"bolge_data": result, "total": tot, "pos": pos, "neg": neg,
            "ntr": tot - pos - neg, "nps": _nps(pos, neg, tot)}


@router.get("/uzun")
def get_uzun(tip: str = Query(...), start: str = Query(None), end: str = Query(None),
             db: Session = Depends(get_db)):
    q = db.query(SurveyRecord).filter(SurveyRecord.tip == tip,
                                       SurveyRecord.uzun_anket_mi == "Evet")
    q = _apply_date_filter(q, start, end)
    records = q.all()
    if not records:
        return {"bayiler": [], "grand_total": {}}
    by_bayi: dict = {}; all_surveys: dict = {}
    for r in records:
        bayi = r.bayi or "?"
        by_bayi.setdefault(bayi, {})
        for k, v in (r.survey_data or {}).items():
            if v is not None:
                by_bayi[bayi].setdefault(k, []).append(float(v))
                all_surveys.setdefault(k, []).append(float(v))
    def avg(lst): return round(sum(lst) / len(lst), 4) if lst else None
    return {
        "bayiler": [{"bayi": b, **{k: avg(vs) for k, vs in sd.items()}}
                    for b, sd in sorted(by_bayi.items())],
        "grand_total": {k: avg(vs) for k, vs in all_surveys.items()},
    }


@router.get("/sentiment")
def get_sentiment(tip: str = Query(...), start: str = Query(None), end: str = Query(None),
                  db: Session = Depends(get_db)):
    q = db.query(SurveyRecord).filter(SurveyRecord.tip == tip,
                                       SurveyRecord.sentimental_1.isnot(None))
    q = _apply_date_filter(q, start, end)
    by_ana: dict = {}
    for r in q.all():
        ana = r.sentimental_1 or "Diğer"; alt = r.sentimental_2 or "Diğer"; bayi = r.bayi or "?"
        by_ana.setdefault(ana, {"count": 0, "alt": {}, "bayiler": {}})
        by_ana[ana]["count"] += 1
        by_ana[ana]["alt"][alt] = by_ana[ana]["alt"].get(alt, 0) + 1
        by_ana[ana]["bayiler"].setdefault(bayi, 0)
        by_ana[ana]["bayiler"][bayi] += 1
    return {
        "categories": [{"ana": ana, "count": d["count"],
                         "alt": [{"name": k, "count": v} for k, v in sorted(d["alt"].items(), key=lambda x: -x[1])],
                         "bayiler": d["bayiler"]}
                        for ana, d in sorted(by_ana.items(), key=lambda x: -x[1]["count"])],
        "total": sum(d["count"] for d in by_ana.values()),
    }


@router.get("/prim")
def get_prim(tip: str = Query(...), start: str = Query(None), end: str = Query(None),
             db: Session = Depends(get_db)):
    q = db.query(SurveyRecord).filter(SurveyRecord.tip == tip)
    q = _apply_date_filter(q, start, end)
    by_bayi: dict = {}
    for r in q.all():
        bayi = r.bayi or "?"
        by_bayi.setdefault(bayi, {"pos": 0, "neg": 0, "ntr": 0, "total": 0})
        by_bayi[bayi]["total"] += 1
        if r.ton == "pozitif":  by_bayi[bayi]["pos"] += 1
        elif r.ton == "negatif": by_bayi[bayi]["neg"] += 1
        else:                    by_bayi[bayi]["ntr"] += 1
    def prim_rate(nps):
        if nps is None: return 0
        if tip == "satis": return 1 if nps >= 0.75 else 0
        return 1.0 if nps >= 0.75 else 0.75 if nps >= 0.70 else 0.50 if nps >= 0.65 else 0.0
    rows = []
    for bayi, d in by_bayi.items():
        nps = _nps(d["pos"], d["neg"], d["total"])
        rows.append({**d, "bayi": bayi, "nps": nps, "prim": prim_rate(nps)})
    rows.sort(key=lambda x: -(x["nps"] or 0))
    tot = sum(r["total"] for r in rows)
    pos = sum(r["pos"]   for r in rows)
    neg = sum(r["neg"]   for r in rows)
    return {"bayiler": rows, "total": tot, "total_nps": _nps(pos, neg, tot)}


@router.get("/mukayese")
def get_mukayese(tip: str = Query(...), db: Session = Depends(get_db)):
    """Son 4 ayın bayi x ay NPS karşılaştırması + sentiment top5"""
    records = db.query(SurveyRecord).filter(SurveyRecord.tip == tip).all()
    if not records:
        return {"aylar": [], "bayiler": [], "genel": {}}

    # Mevcut ayları sırala
    AY_ORDER = ["Ocak","Şubat","Mart","Nisan","Mayıs","Haziran",
                "Temmuz","Ağustos","Eylül","Ekim","Kasım","Aralık"]
    mevcut_aylar = sorted(set(r.ay for r in records if r.ay),
                          key=lambda x: AY_ORDER.index(x) if x in AY_ORDER else 99)
    son4 = mevcut_aylar[-4:]  # son 4 ay

    # Bayi x Ay NPS
    by_bayi_ay: dict = defaultdict(lambda: defaultdict(lambda: {"pos":0,"neg":0,"ntr":0,"total":0}))
    sent_by_bayi_ay: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))

    for r in records:
        if r.ay not in son4: continue
        bayi = r.bayi or "?"
        by_bayi_ay[bayi][r.ay]["total"] += 1
        if r.ton == "pozitif":  by_bayi_ay[bayi][r.ay]["pos"] += 1
        elif r.ton == "negatif": by_bayi_ay[bayi][r.ay]["neg"] += 1
        else:                    by_bayi_ay[bayi][r.ay]["ntr"] += 1
        if r.sentimental_1:
            key = f"{(r.sentimental_1 or '').strip()}||{(r.sentimental_2 or '').strip()}"
            sent_by_bayi_ay[bayi][r.ay][key] += 1

    # Genel NPS by ay
    genel: dict = {}
    for ay in son4:
        sub = [r for r in records if r.ay == ay]
        pos = sum(1 for r in sub if r.ton == "pozitif")
        neg = sum(1 for r in sub if r.ton == "negatif")
        genel[ay] = {"nps": _nps(pos, neg, len(sub)), "total": len(sub)}

    # Bayi listesi
    bayi_rows = []
    for bayi in sorted(by_bayi_ay.keys()):
        nps_by_ay = {}
        for ay in son4:
            d = by_bayi_ay[bayi][ay]
            nps_by_ay[ay] = {"nps": _nps(d["pos"], d["neg"], d["total"]) if d["total"] else None,
                              "total": d["total"]}
        vals = [v["nps"] for v in nps_by_ay.values() if v["nps"] is not None]
        ort  = round(sum(vals) / len(vals), 4) if vals else None

        # Sentiment top5 per ay
        sent = {}
        for ay in son4:
            ay_sent = sent_by_bayi_ay[bayi][ay]
            sorted_sent = sorted(ay_sent.items(), key=lambda x: -x[1])[:5]
            sent[ay] = [{"ana": k.split("||")[0], "alt": k.split("||")[1], "count": v}
                        for k, v in sorted_sent]

        bayi_rows.append({"bayi": bayi, "nps_by_ay": nps_by_ay, "ort": ort, "sentiment": sent})

    bayi_rows.sort(key=lambda x: -(x["ort"] or 0))
    return {"aylar": son4, "bayiler": bayi_rows, "genel": genel}


@router.get("/dates")
def get_date_range(tip: str = Query(...), db: Session = Depends(get_db)):
    q = db.query(func.min(SurveyRecord.anket_tarihi),
                 func.max(SurveyRecord.anket_tarihi)).filter(SurveyRecord.tip == tip).first()
    return {
        "min": q[0].strftime("%Y-%m-%d") if q[0] else None,
        "max": q[1].strftime("%Y-%m-%d") if q[1] else None,
    }
