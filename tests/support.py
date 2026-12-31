"""HTTP tests use an isolated in-memory store, never the operator's run database."""
import copy
from fastapi.testclient import TestClient as BaseClient
from run_store import RunStore

class TestClient(BaseClient):
    def __enter__(self):
        import app as application
        self.original_store, self.original_runs = application.store, application.runs
        application.store = RunStore(":memory:")
        application.runs = copy.deepcopy(application.runs)
        try:
            return super().__enter__()
        except BaseException:
            application.store.close()
            application.store, application.runs = self.original_store, self.original_runs
            raise

    def __exit__(self, *args):
        import app as application
        try:
            return super().__exit__(*args)
        finally:
            application.store.close()
            application.store, application.runs = self.original_store, self.original_runs
