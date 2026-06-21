import os
import asyncio
import httpx
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from dotenv import load_dotenv

load_dotenv()

from database import engine, get_db
from models import Base, Salon, Price, SalonSuggestion, Feedback
from naver_api import search_nearby_salons

Base.metadata.create_all(bind=engine)

app = FastAPI(title="가성비미용실찾기 API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── Pydantic schemas ──────────────────────────────────────────────────────────

class PriceReport(BaseModel):
    menu_name: str
    price: int


class SalonSuggestionCreate(BaseModel):
    name: str
    address: str
    phone: str = ""
    cut_price: Optional[int] = None
    note: str = ""


class FeedbackCreate(BaseModel):
    message: str
    contact: str = ""


class SalonResponse(BaseModel):
    id: int
    naver_id: str
    name: str
    address: str
    road_address: str
    lat: float
    lng: float
    phone: str
    naver_url: str
    prices: list[dict]
    min_price: Optional[int]
    crawled: bool


# ─── API Routes ────────────────────────────────────────────────────────────────

@app.get("/api/salons", response_model=list[SalonResponse])
async def get_salons(
    lat: float,
    lng: float,
    radius: int = 1000,
    db: Session = Depends(get_db),
):
    """좌표 반경 내 미용실 목록 + 성인 커트 가격 반환"""
    naver_salons = await search_nearby_salons(lat, lng, radius)

    results = []
    for data in naver_salons:
        salon = db.query(Salon).filter(Salon.naver_id == data["naver_id"]).first()

        if not salon:
            salon = Salon(**data)
            db.add(salon)
            db.commit()
            db.refresh(salon)

        prices = db.query(Price).filter(Price.salon_id == salon.id).all()
        price_list = [{"menu_name": p.menu_name, "price": p.price, "source": p.source} for p in prices]
        min_price = min((p.price for p in prices), default=None)

        results.append(SalonResponse(
            id=salon.id,
            naver_id=salon.naver_id,
            name=salon.name,
            address=salon.address or "",
            road_address=salon.road_address or "",
            lat=salon.lat,
            lng=salon.lng,
            phone=salon.phone or "",
            naver_url=salon.naver_url,
            prices=price_list,
            min_price=min_price,
            crawled=salon.crawled_at is not None,
        ))

    results.sort(key=lambda x: x.min_price if x.min_price else 999999)
    return results


@app.get("/api/salons/{salon_id}", response_model=SalonResponse)
def get_salon_detail(salon_id: int, db: Session = Depends(get_db)):
    salon = db.query(Salon).filter(Salon.id == salon_id).first()
    if not salon:
        raise HTTPException(status_code=404, detail="미용실을 찾을 수 없습니다")

    prices = db.query(Price).filter(Price.salon_id == salon.id).all()
    price_list = [{"menu_name": p.menu_name, "price": p.price, "source": p.source} for p in prices]
    min_price = min((p.price for p in prices), default=None)

    return SalonResponse(
        id=salon.id,
        naver_id=salon.naver_id,
        name=salon.name,
        address=salon.address or "",
        road_address=salon.road_address or "",
        lat=salon.lat,
        lng=salon.lng,
        phone=salon.phone or "",
        naver_url=salon.naver_url,
        prices=price_list,
        min_price=min_price,
        crawled=salon.crawled_at is not None,
    )


@app.post("/api/salons/{salon_id}/prices")
def report_price(
    salon_id: int,
    report: PriceReport,
    db: Session = Depends(get_db),
):
    """사용자 가격 제보"""
    salon = db.query(Salon).filter(Salon.id == salon_id).first()
    if not salon:
        raise HTTPException(status_code=404, detail="미용실을 찾을 수 없습니다")

    if report.price < 3000 or report.price > 200000:
        raise HTTPException(status_code=400, detail="올바른 가격 범위가 아닙니다 (3,000~200,000원)")

    price = Price(
        salon_id=salon_id,
        menu_name=report.menu_name,
        price=report.price,
        source="user",
        verified=False,
    )
    db.add(price)
    db.commit()
    return {"message": "가격 제보 감사합니다!", "id": price.id}


@app.get("/api/lookup")
async def lookup_salon(name: str):
    """가게 제보 자동완성 - 이름으로 네이버 검색, 유사 후보 반환"""
    import re as _re
    if not name or len(name) < 2:
        return []
    local_id = os.getenv("NAVER_CLIENT_ID", "")
    local_secret = os.getenv("NAVER_CLIENT_SECRET", "")
    if not local_id:
        return []
    async with httpx.AsyncClient(timeout=5) as client:
        r = await client.get(
            "https://openapi.naver.com/v1/search/local.json",
            headers={"X-Naver-Client-Id": local_id, "X-Naver-Client-Secret": local_secret},
            params={"query": name, "display": 5},
        )
        items = r.json().get("items", [])
    def _s(t): return _re.sub(r"<[^>]+>", "", t)
    return [
        {
            "name": _s(i.get("title", "")),
            "address": i.get("roadAddress", "") or i.get("address", ""),
            "phone": i.get("telephone", ""),
        }
        for i in items if _s(i.get("title", ""))
    ]


@app.get("/api/geocode")
async def geocode(query: str):
    """주소/장소명 → 좌표 변환.
    1순위: NCP Geocoding API (정확한 주소)
    2순위: Naver Local Search API (장소명 - 강남역, 홍대입구 등)
    """
    map_id = os.getenv("NAVER_MAP_CLIENT_ID", "")
    map_secret = os.getenv("NAVER_MAP_CLIENT_SECRET", "")

    # 1. NCP Geocoding (주소 형식)
    if map_id:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(
                "https://maps.apigw.ntruss.com/map-geocode/v2/geocode",
                headers={"X-NCP-APIGW-API-KEY-ID": map_id, "X-NCP-APIGW-API-KEY": map_secret},
                params={"query": query},
            )
            addresses = r.json().get("addresses", [])
        if addresses:
            return {"lat": float(addresses[0]["y"]), "lng": float(addresses[0]["x"]),
                    "address": addresses[0].get("roadAddress", "")}

    # 2. Naver Local Search (장소명)
    local_id = os.getenv("NAVER_CLIENT_ID", "")
    local_secret = os.getenv("NAVER_CLIENT_SECRET", "")
    if local_id:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(
                "https://openapi.naver.com/v1/search/local.json",
                headers={"X-Naver-Client-Id": local_id, "X-Naver-Client-Secret": local_secret},
                params={"query": query, "display": 1},
            )
            items = r.json().get("items", [])
        if items:
            return {"lat": int(items[0]["mapy"]) / 1e7, "lng": int(items[0]["mapx"]) / 1e7,
                    "address": items[0].get("roadAddress", "")}

    return {"lat": None, "lng": None}


def _normalize(text: str) -> str:
    import re
    return re.sub(r"[\s\-_\(\)·,.]", "", text).lower()


def _fuzzy_match(a: str, b: str) -> bool:
    """공백·특수문자 무시 후 이름 유사도 비교 (한쪽이 다른 쪽을 포함하거나, 3글자 이상 공통 부분 문자열)"""
    na, nb = _normalize(a), _normalize(b)
    if na in nb or nb in na:
        return True
    # 3글자 이상 연속 부분 문자열 공통 여부
    for i in range(len(na) - 2):
        if na[i:i+3] in nb:
            return True
    return False


async def _verify_on_naver(name: str, address: str):
    """
    네이버 로컬 검색으로 가게 존재 여부 확인.
    1차: 이름+주소 검색 (정확도 높음)
    2차: 이름만 검색 (폭넓게)
    반환: {"name", "address", "road_address", "lat", "lng", "phone", "naver_id", "naver_url"} or None
    """
    import hashlib
    from urllib.parse import quote as uquote
    import re

    local_id = os.getenv("NAVER_CLIENT_ID", "")
    local_secret = os.getenv("NAVER_CLIENT_SECRET", "")
    if not local_id:
        return None

    headers = {"X-Naver-Client-Id": local_id, "X-Naver-Client-Secret": local_secret}

    async def _search(query: str, display: int = 5) -> list:
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                r = await client.get(
                    "https://openapi.naver.com/v1/search/local.json",
                    headers=headers,
                    params={"query": query, "display": display},
                )
                return r.json().get("items", [])
        except Exception:
            return []

    def _make_result(item: dict) -> dict:
        raw_name = re.sub(r"<[^>]+>", "", item.get("title", ""))
        road_address = item.get("roadAddress", "") or item.get("address", "")
        lat = int(item["mapy"]) / 1e7
        lng = int(item["mapx"]) / 1e7
        naver_id = hashlib.md5(f"{raw_name}|{road_address}".encode()).hexdigest()
        search_q = uquote(f"{raw_name} {road_address}")
        return {
            "naver_id": naver_id, "name": raw_name,
            "address": item.get("address", ""), "road_address": road_address,
            "lat": lat, "lng": lng, "phone": item.get("telephone", ""),
            "naver_url": f"https://map.naver.com/v5/search/{search_q}",
        }

    # 1차: 이름 + 주소 앞부분
    for item in await _search(f"{name} {address[:20]}", display=5):
        raw = re.sub(r"<[^>]+>", "", item.get("title", ""))
        if _fuzzy_match(name, raw):
            return _make_result(item)

    # 2차: 이름만으로 검색 (주소 없이)
    for item in await _search(name, display=5):
        raw = re.sub(r"<[^>]+>", "", item.get("title", ""))
        if _fuzzy_match(name, raw):
            return _make_result(item)

    return None


@app.post("/api/suggestions")
async def submit_suggestion(
    suggestion: SalonSuggestionCreate,
    db: Session = Depends(get_db),
):
    """가게 제보 → 네이버에서 확인 후 즉시 등록 or 미확인 저장"""
    name = suggestion.name.strip()
    address = suggestion.address.strip()

    if not name or not address:
        raise HTTPException(status_code=400, detail="가게명과 주소는 필수입니다")
    if suggestion.cut_price and (suggestion.cut_price < 3000 or suggestion.cut_price > 200000):
        raise HTTPException(status_code=400, detail="올바른 가격 범위가 아닙니다 (3,000~200,000원)")

    # 네이버에서 존재 확인
    naver_data = await _verify_on_naver(name, address)

    if naver_data:
        # 이미 DB에 있는지 확인
        existing = db.query(Salon).filter(Salon.naver_id == naver_data["naver_id"]).first()
        if existing:
            return {"message": f"'{existing.name}'은 이미 등록된 미용실입니다!", "registered": True}

        # 새로 등록
        salon = Salon(**naver_data)
        db.add(salon)
        db.commit()
        db.refresh(salon)

        # 제보한 가격이 있으면 함께 저장
        if suggestion.cut_price:
            db.add(Price(
                salon_id=salon.id,
                menu_name="커트",
                price=suggestion.cut_price,
                source="user",
            ))
            db.commit()

        return {"message": f"✅ '{salon.name}' 네이버에서 확인 후 등록했습니다!", "registered": True}
    else:
        # 네이버에서 자동 확인 불가 → 제보 저장 후 수동 검토
        row = SalonSuggestion(
            name=name,
            address=address,
            phone=suggestion.phone.strip(),
            cut_price=suggestion.cut_price,
            note=suggestion.note.strip(),
            status="pending",
        )
        db.add(row)
        db.commit()
        return {"message": f"📝 '{name}' 제보가 접수됐습니다! 확인 후 지도에 반영할게요.", "registered": False}


@app.post("/api/feedback")
def submit_feedback(feedback: FeedbackCreate, db: Session = Depends(get_db)):
    """사용자 피드백 접수"""
    message = feedback.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="피드백 내용을 입력해 주세요")
    if len(message) > 2000:
        raise HTTPException(status_code=400, detail="피드백이 너무 길어요 (2,000자 이하)")

    row = Feedback(message=message, contact=feedback.contact.strip())
    db.add(row)
    db.commit()
    return {"message": "피드백을 보내주셔서 감사합니다!"}


@app.get("/api/health")
def health():
    return {"status": "ok"}


# ─── Frontend serving ──────────────────────────────────────────────────────────

app.mount("/", StaticFiles(directory="../frontend", html=True), name="frontend")
