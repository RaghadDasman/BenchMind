from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class BenchMindError(Exception):
    status_code: int = 500
    detail: str = "Internal server error"

    def __init__(self, detail: str | None = None):
        self.detail = detail or self.__class__.detail
        super().__init__(self.detail)


class NotFoundError(BenchMindError):
    status_code = 404
    detail = "Resource not found"


class UnauthorizedError(BenchMindError):
    status_code = 401
    detail = "Authentication required"


class ForbiddenError(BenchMindError):
    status_code = 403
    detail = "Insufficient permissions"


class ValidationError(BenchMindError):
    status_code = 422
    detail = "Validation failed"


class ConflictError(BenchMindError):
    status_code = 409
    detail = "Resource already exists"


class DatasetImportError(BenchMindError):
    status_code = 422
    detail = "Dataset import failed"


class EvaluationError(BenchMindError):
    status_code = 500
    detail = "Evaluation pipeline error"


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(BenchMindError)
    async def benchmind_error_handler(request: Request, exc: BenchMindError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": exc.__class__.__name__, "detail": exc.detail},
        )
