from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from contextlib import asynccontextmanager
from app.models.database import init_db
from app.routers import upload, data


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="BYD Çağrı Merkezi Dashboard",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(upload.router, prefix="/api/upload", tags=["upload"])
app.include_router(data.router,   prefix="/api/data",   tags=["data"])

app.mount("/static", StaticFiles(directory="app/static"), name="static")


@app.get("/", include_in_schema=False)
async def serve_dashboard():
    return FileResponse("app/static/index.html")
