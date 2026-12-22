import os

from fastapi import FastAPI

from file_service.errors import register_error_handlers
from file_service.backend import BackendClient

from file_service.skills import SkillService
from file_service.skills_api import create_skills_router
from file_service.skills_repository import PostgresSkillRepository

from file_service.binding import BindingService
from file_service.binding_api import create_binding_router
from file_service.binding_repository import PostgresBindingRepository


def create_app():
    app = FastAPI(title="File Service")
    register_error_handlers(app)

    backend = BackendClient.from_env()
    database_url = os.environ["DATABASE_URL"]
    token = os.environ["FILE_SERVICE_TOKEN"]

    skills_repository = PostgresSkillRepository(database_url)
    skills_service = SkillService(backend, skills_repository)

    app.include_router(
        create_skills_router(skills_service, token)
    )

    binding_repository = PostgresBindingRepository(database_url)
    binding_service = BindingService(backend, binding_repository)

    app.include_router(
        create_binding_router(binding_service, token)
    )

    return app
