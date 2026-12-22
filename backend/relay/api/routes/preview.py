"""Public practice desk. Browser capabilities never grant access to the live TMS."""

import re
import secrets
from dataclasses import dataclass, replace

from fastapi import APIRouter, Depends, Header, HTTPException

from relay.api.deps import get_engine
from relay.api.routes import desk, ops
from relay.api.schemas import ChatInput, CustomerMessage, DoneRequest, SolveRequest, TakeoverRequest
from relay.bootstrap import build_engine
from relay.conversation.engine import Engine
from relay.db.models import Conversation, Ndr
from relay.simulators.faketms.core import FakeTmsCore
from relay.simulators.faketms.transport import fake_tms_transport

router = APIRouter(prefix="/api/preview")


@dataclass
class Visitor:
    engine: Engine
    fake: FakeTmsCore
    key: str
    tenant: str

    def seed(self, awb, ndr_id, reason, language):
        self.fake.seed_ndr(
            self.key,
            {
                "awb": awb,
                "ndr_id": ndr_id,
                "reason_code": reason,
                "brand": "Demo Store",
                "payment_mode": "COD",
                "attempt_no": 1,
                "customer": {"preferred_language": language},
                "address": {"city": "Hyderabad"},
                "attempted_at": self.engine.clock.now().isoformat(),
            },
        )


def visitor(authorization: str = Header(default=""), engine: Engine = Depends(get_engine)):
    if not re.fullmatch(r"Bearer demo_[a-f0-9]{32}", authorization):
        raise HTTPException(401)
    key = engine.vault.fingerprint("practice:" + authorization)
    fake = FakeTmsCore(engine.clock)
    fake.create_tenant("practice", api_key=key)
    config = replace(engine.settings, tms_base_url="http://tms.test", model_mode="offline-rules")
    sim = build_engine(config, engine.sf, engine.clock, transport=fake_tms_transport(fake))
    return Visitor(sim, fake, key, "ten_" + engine.vault.fingerprint(key)[:32])


def owned(cid: str, v: Visitor = Depends(visitor)):
    with v.engine.sf() as db:
        conv = db.get(Conversation, cid)
        if not conv or conv.channel != "demo" or conv.tenant_id != v.tenant:
            raise HTTPException(404)
        ndr = db.get(Ndr, conv.ndr_pk)
        v.seed(ndr.awb, ndr.ndr_id, ndr.reason_code, conv.language)
    return v


@router.post("/demo")
def create(body: desk.Scenario, v: Visitor = Depends(visitor)):
    awb = "DEMO" + secrets.token_hex(5).upper()
    v.seed(awb, "NDR-" + awb, body.reason, body.language)
    cid, _ = v.engine.start_conversation(v.key, awb, channel="demo")
    return {"conversation_id": cid}


@router.get("/metrics")
def metrics(v: Visitor = Depends(visitor)):
    return desk.scoped_metrics(v.engine, v.tenant)


@router.get("/conversations")
def queue(wanted: ops.QueueFilter = Depends(), v: Visitor = Depends(visitor)):
    return ops.queue(v.engine.sf, wanted, tenant_id=v.tenant)


@router.get("/conversations/{cid}")
def detail(cid: str, v: Visitor = Depends(owned)):
    return ops.ops_detail(cid, v.engine)


@router.get("/conversations/{cid}/link")
def link(cid: str, v: Visitor = Depends(owned)):
    return {"link": f"/chat?practice#{cid}.demo"}


@router.post("/conversations/{cid}/takeover")
def takeover(cid: str, body: TakeoverRequest, v: Visitor = Depends(owned)):
    return ops.ops_takeover(cid, body, v.engine)


@router.post("/conversations/{cid}/release")
def release(cid: str, body: TakeoverRequest, v: Visitor = Depends(owned)):
    return ops.ops_release(cid, body, v.engine)


@router.post("/conversations/{cid}/resolve")
def solve(cid: str, body: SolveRequest, v: Visitor = Depends(owned)):
    return ops.ops_resolve(cid, body, v.engine)


@router.post("/conversations/{cid}/recheck")
def recheck(cid: str, body: TakeoverRequest, v: Visitor = Depends(owned)):
    return ops.ops_recheck(cid, body, v.engine)


@router.post("/conversations/{cid}/done")
def done(cid: str, body: DoneRequest, v: Visitor = Depends(owned)):
    return ops.ops_done(cid, body, v.engine)


@router.post("/conversations/{cid}/reply")
def reply(cid: str, body: CustomerMessage, v: Visitor = Depends(owned)):
    return desk.reply(cid, body, v.engine)


@router.post("/conversations/{cid}/refresh")
def refresh(cid: str, v: Visitor = Depends(owned)):
    return {"status": None, "note": "Practice shipment: no courier has it, so there is no scan to read."}


@router.get("/chat/{cid}")
def read(cid: str, v: Visitor = Depends(owned)):
    return desk.read_chat(cid, v.engine)


@router.post("/chat/{cid}")
def send(cid: str, body: ChatInput, v: Visitor = Depends(owned)):
    if not body.text.strip():
        raise HTTPException(422)
    v.engine.handle_customer_message(
        cid, body.text, channel="demo_voice" if body.dictated else "demo", ref=body.ref
    )
    return read(cid, v)
