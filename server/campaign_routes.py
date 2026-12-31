"""HTTP surface for the guest's private chapter. The client never submits an outcome."""
from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import Field

from quorune.card_programs.adapters import CardProgramSourceMismatch
from quorune.runtime import GameActorClosed, GameActorUnavailable, GameLifecycleConflict

from .campaign_content import catalog, edition
from .campaign_state import CampaignError
from .request_auth import (
    HEX_ID_32_PATTERN, StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error, private_no_store,
)
from .store_errors import StoreConflict, StoreForbidden, StoreNotFound


class CampaignRequest(StrictModel):
    campaign_id: str | None = Field(pattern=HEX_ID_32_PATTERN)
    revision: int = Field(ge=0, strict=True)
    action: dict[str, Any] = Field(min_length=1, max_length=6)


async def _receive(operation: Awaitable[Any]):
    try:
        return await operation
    except (StoreConflict, StoreForbidden, StoreNotFound) as exc:
        raise _translate_store_error(exc) from exc
    except CampaignError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (GameActorClosed, GameActorUnavailable, GameLifecycleConflict) as exc:
        raise HTTPException(409, "The match is recovering. Reopen your campaign to check its progress.") from exc
    except (CardProgramSourceMismatch, ValueError, KeyError) as exc:
        raise HTTPException(409, "The selected cards or rules need a fresh review. Your save is preserved.") from exc


def register_campaign_routes(app: FastAPI) -> None:
    @app.get("/campaign", include_in_schema=False)
    async def campaign_entry():
        return RedirectResponse("/#/campaign", status_code=307)

    @app.get("/api/v1/campaign/catalog")
    async def campaign_catalog(version: str | None = None, runtime=Depends(_runtime)):
        content, public, _ = await _receive(runtime.campaign.load())
        if not version or version == content["version"]:
            return public
        try:
            return catalog(edition(content, version))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/v1/campaign")
    async def campaign_save(request: Request, response: Response, guest=Depends(_guest), runtime=Depends(_runtime)):
        private_no_store(response)
        return await _receive(runtime.campaign.get(guest["guest_id"], _bearer(request) or ""))

    @app.post("/api/v1/campaign", dependencies=[Depends(_csrf)])
    async def campaign_command(
        body: CampaignRequest, request: Request, response: Response,
        guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        private_no_store(response)
        return await _receive(runtime.campaign.execute(
            guest["guest_id"], _bearer(request) or "", body.campaign_id, body.revision, body.action,
        ))
