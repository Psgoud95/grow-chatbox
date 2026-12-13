import pytest

from app.ingest.manifest import load_manifest
from app.services.orchestrator import Orchestrator


@pytest.fixture(scope="session")
def manifest():
    return load_manifest()


@pytest.fixture(scope="session")
def orchestrator():
    return Orchestrator()


@pytest.fixture(scope="session")
def retriever(orchestrator):
    return orchestrator.retriever
