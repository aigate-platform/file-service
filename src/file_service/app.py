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


from file_service.backend import BackendUnavailable
from file_service.library_repository import PostgresLibraryRepository
from file_service.library_listing import LibraryListing
from file_service.library_details import LibraryDetails
from file_service.library_content import LibraryContent
from file_service.library_routes import create_library_routes


class UnavailableObjectReader:
    async def read_original(self, kind, document_id):
        raise BackendUnavailable()


def create_app(storage=None):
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

    library_repository = PostgresLibraryRepository(database_url)

    library_listing = LibraryListing(
        backend, library_repository
    )

    library_details = LibraryDetails(
        backend, library_repository
    )

    library_content = LibraryContent(
        backend,
        library_repository,
        storage if storage is not None else UnavailableObjectReader(),
    )

    app.include_router(
        create_library_routes(
            library_listing,
            library_details,
            library_content,
            token,
        )
    )

    return app
