import os

from fastapi import FastAPI
from file_service.errors import register_error_handlers

from file_service.backend import BackendClient
from file_service.skills import SkillService
from file_service.skills_api import create_skills_router
from file_service.skills_repository import PostgresSkillRepository


def create_app():
    app = FastAPI(title="File Service")
    register_error_handlers(app)

    backend = BackendClient.from_env()

    repository = PostgresSkillRepository(
        os.environ["DATABASE_URL"]
    )

    service = SkillService(backend, repository)

    app.include_router(
        create_skills_router(
            service,
            os.environ["FILE_SERVICE_TOKEN"],
        )
    )

    return app
