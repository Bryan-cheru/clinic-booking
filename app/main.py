from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.deps import Db
from app.errors import ApiError
from app.routes import admin, appointments, doctors, patients
from app.schemas import ErrorOut

app = FastAPI(
    title="Clinic booking API",
    version="0.1.0",
    responses={code: {"model": ErrorOut} for code in (401, 404, 409, 422)},
)
for module in (doctors, appointments, patients, admin):
    app.include_router(module.router)
# Doctors' portraits, named by doctor id (1.jpg). The page shows initials for a doctor without one.
portraits = Path(__file__).parent / "static" / "doctors"
app.mount("/static/doctors", StaticFiles(directory=portraits, check_dir=False))


@app.exception_handler(ApiError)
def api_error(_: Request, error: ApiError) -> JSONResponse:
    return JSONResponse({"code": error.code, "message": error.message}, error.status)


@app.exception_handler(RequestValidationError)
def invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
    """The same shape as every other error. Submitted values are left out: they can be personal."""
    problems = []
    for item in error.errors():
        field = ".".join(str(part) for part in item["loc"][1:])
        problems.append(f"{field}: {item['msg'].removeprefix('Value error, ')}" if field else item["msg"])
    return JSONResponse({"code": "invalid_request", "message": "; ".join(problems)}, 422)


@app.get("/", include_in_schema=False)
def booking_page() -> FileResponse:
    # Browsers must check for a new version, or patients could see an old page after a deploy.
    page = Path(__file__).parent / "static" / "index.html"
    return FileResponse(page, headers={"Cache-Control": "no-cache"})


@app.get("/health", include_in_schema=False)
def health(db: Db) -> dict[str, str]:
    db.execute(text("select 1"))
    return {"status": "ok"}
