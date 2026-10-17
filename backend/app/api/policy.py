from fastapi import APIRouter

from app.policy.store import active_policy, public_policy


def create_policy_router(connection_factory):
    router = APIRouter(prefix="/api/policy", tags=["Mapping governance"])

    @router.get("/status")
    def status():
        with connection_factory() as connection:
            return public_policy(active_policy(connection))

    return router
