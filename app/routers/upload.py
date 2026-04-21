import uuid
from datetime import datetime
from fastapi import APIRouter, UploadFile, File, Depends, HTTPException, BackgroundTasks
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.models.database import get_db, UploadTask, SurveyRecord
from app.services import satis_processor, servis_processor

router = APIRouter()


async def _process_and_save(batch_id: str, file_bytes: bytes, tip: str):
    """Arka planda işle, sonucu DB'ye yaz."""
    db = next(get_db())
    try:
        if tip == "satis":
            df, excel_bytes = await satis_processor.process(file_bytes, batch_id)
        else:
            df, excel_bytes = await servis_processor.process(file_bytes, batch_id)

        ton_counts = df["TON"].value_counts().to_dict()
        preview = _df_to_preview(df)

        task = db.query(UploadTask).filter(UploadTask.id == batch_id).first()
        task.status     = "done"
        task.total      = len(df)
        task.ton_counts = ton_counts
        task.preview    = preview
        task.excel_data = excel_bytes
        db.commit()

        # Aynı anda survey kayıtlarını da DB'ye yaz
        records = _df_to_records(df, tip, batch_id)
        db.bulk_save_objects(records)
        db.commit()

        # Task tamamlandı, status güncelle
        task.status = "committed"
        db.commit()

    except Exception as e:
        task = db.query(UploadTask).filter(UploadTask.id == batch_id).first()
        if task:
            task.status = "error"
            task.error_msg = str(e)
            db.commit()
    finally:
        db.close()


@router.post("/satis")
async def upload_satis(background_tasks: BackgroundTasks, file: UploadFile = File(...),
                       db: Session = Depends(get_db)):
    if not file.filename.endswith((".xlsx", ".xls")):
        raise HTTPException(400, "Lütfen .xlsx dosyası yükleyin.")
    batch_id = str(uuid.uuid4())
    file_bytes = await file.read()
    task = UploadTask(id=batch_id, tip="satis", status="processing")
    db.add(task); db.commit()
    background_tasks.add_task(_process_and_save, batch_id, file_bytes, "satis")
    return {"batch_id": batch_id, "status": "processing"}


@router.post("/servis")
async def upload_servis(background_tasks: BackgroundTasks, file: UploadFile = File(...),
                        db: Session = Depends(get_db)):
    if not file.filename.endswith((".xlsx", ".xls")):
        raise HTTPException(400, "Lütfen .xlsx dosyası yükleyin.")
    batch_id = str(uuid.uuid4())
    file_bytes = await file.read()
    task = UploadTask(id=batch_id, tip="servis", status="processing")
    db.add(task); db.commit()
    background_tasks.add_task(_process_and_save, batch_id, file_bytes, "servis")
    return {"batch_id": batch_id, "status": "processing"}


@router.get("/status/{batch_id}")
async def get_status(batch_id: str, db: Session = Depends(get_db)):
    task = db.query(UploadTask).filter(UploadTask.id == batch_id).first()
    if not task:
        raise HTTPException(404, "Oturum bulunamadı.")
    if task.status == "processing":
        return {"status": "processing"}
    if task.status == "error":
        return {"status": "error", "error": task.error_msg or "Bilinmeyen hata"}
    # done veya committed
    return {
        "status": "done",
        "batch_id": batch_id,
        "total": task.total,
        "ton_counts": task.ton_counts or {},
        "preview": task.preview or [],
        "auto_committed": task.status == "committed",
    }


@router.get("/download/{batch_id}")
async def download_excel(batch_id: str, db: Session = Depends(get_db)):
    task = db.query(UploadTask).filter(UploadTask.id == batch_id).first()
    if not task or task.status not in ("done", "committed"):
        raise HTTPException(404, "Dosya henüz hazır değil.")
    tip = task.tip
    filename = f"islenmis_{tip}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return Response(
        content=task.excel_data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/commit/{batch_id}")
async def commit_to_db(batch_id: str, db: Session = Depends(get_db)):
    """Manuel commit — zaten otomatik yapılıyor ama frontend için endpoint."""
    task = db.query(UploadTask).filter(UploadTask.id == batch_id).first()
    if not task:
        raise HTTPException(404, "Oturum bulunamadı.")
    if task.status == "committed":
        return {"saved": task.total or 0, "tip": task.tip, "already_done": True}
    if task.status != "done":
        raise HTTPException(400, f"İşlem henüz tamamlanmadı: {task.status}")
    # Zaten _process_and_save'de kaydedildi, sadece status güncelle
    task.status = "committed"
    db.commit()
    return {"saved": task.total or 0, "tip": task.tip}


def _df_to_preview(df, max_rows=50):
    preview = []
    for _, row in df.head(max_rows).iterrows():
        rec = {}
        for col, val in row.items():
            if isinstance(val, float) and val != val: rec[col] = None
            elif hasattr(val, "strftime"): rec[col] = val.strftime("%d.%m.%Y")
            else: rec[col] = val
        preview.append(rec)
    return preview


def _df_to_records(df, tip, batch_id):
    skip = {"Bölge","Bayi","Bayi Grubu","Müşteri","Şasi No","İş Emri Numarası",
            "Fatura Tarihi","İş Emri Tarihi","AY","Anket Tarihi","Uzun Anket Mi",
            "Tavsiye","TON","Tavsiye Notu","SENTIMENTAL 1","SENTIMENTAL 2",
            "Marka Tercih Sebebi","Bayi ve BYD ile Paylaşım","Genel not","Genel Not"}
    records = []
    for _, row in df.iterrows():
        def s(col): return str(row.get(col,"") or "").strip() or None
        def dt(col):
            v = row.get(col)
            if v is None or (isinstance(v,float) and v!=v): return None
            try: return v.to_pydatetime() if hasattr(v,"to_pydatetime") else None
            except: return None
        def f(col):
            v = row.get(col)
            if v is None or (isinstance(v,float) and v!=v): return None
            try: return float(v)
            except: return None
        survey_data = {c: (None if (isinstance(row.get(c),float) and row.get(c)!=row.get(c)) else row.get(c))
                       for c in df.columns if c not in skip}
        tarihi_col = "Fatura Tarihi" if tip=="satis" else "İş Emri Tarihi"
        records.append(SurveyRecord(
            tip=tip, bolge=s("Bölge"), bayi=s("Bayi"), bayi_grubu=s("Bayi Grubu"),
            musteri=s("Müşteri"), sasi_no=s("Şasi No"), is_emri_no=s("İş Emri Numarası"),
            fatura_tarihi=dt(tarihi_col), anket_tarihi=dt("Anket Tarihi"),
            ay=s("AY"), uzun_anket_mi=s("Uzun Anket Mi"),
            tavsiye=f("Tavsiye"), ton=s("TON"), tavsiye_notu=s("Tavsiye Notu"),
            sentimental_1=s("SENTIMENTAL 1"), sentimental_2=s("SENTIMENTAL 2"),
            survey_data=survey_data, upload_batch=batch_id,
        ))
    return records
