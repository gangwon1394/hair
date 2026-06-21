"""
네이버 API 연동 모듈.

좌표 기반 미용실 검색 흐름:
  1. NCP Reverse Geocoding API → (lat, lng) → 동/읍/면 이름 추출
  2. Naver Local Search API → "동네 미용실" 쿼리 → 최대 5개 결과
  3. 각 결과의 mapx/mapy(좌표)를 WGS84로 변환 후 반환

주의: 로컬 검색 API는 장소 ID를 반환하지 않으므로
      naver_id는 name+address 의 MD5 해시로 대체한다.
"""
import hashlib
import httpx
import os
import re
from urllib.parse import quote

NAVER_MAP_CLIENT_ID = os.getenv("NAVER_MAP_CLIENT_ID", "")
NAVER_MAP_CLIENT_SECRET = os.getenv("NAVER_MAP_CLIENT_SECRET", "")
NAVER_CLIENT_ID = os.getenv("NAVER_CLIENT_ID", "")
NAVER_CLIENT_SECRET = os.getenv("NAVER_CLIENT_SECRET", "")

REVERSE_GEO_URL = "https://maps.apigw.ntruss.com/map-reversegeocode/v2/gc"
LOCAL_SEARCH_URL = "https://openapi.naver.com/v1/search/local.json"


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text)


def _make_naver_id(name: str, address: str) -> str:
    """장소 ID가 없으므로 이름+주소 MD5를 식별자로 사용"""
    key = f"{name}|{address}".encode("utf-8")
    return hashlib.md5(key).hexdigest()


def _coord_to_float(value: str) -> float:
    """네이버 로컬 API의 mapx/mapy (정수 * 1e7) → 소수점 도"""
    return int(value) / 1e7


async def _get_district_name(lat: float, lng: float) -> str:
    """NCP Reverse Geocoding으로 좌표 → 법정동/행정동 이름 추출"""
    if not NAVER_MAP_CLIENT_ID:
        return ""
    headers = {
        "X-NCP-APIGW-API-KEY-ID": NAVER_MAP_CLIENT_ID,
        "X-NCP-APIGW-API-KEY": NAVER_MAP_CLIENT_SECRET,
    }
    params = {"coords": f"{lng},{lat}", "orders": "admcode", "output": "json"}
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(REVERSE_GEO_URL, headers=headers, params=params)
            data = resp.json()
        results = data.get("results", [])
        if results:
            region = results[0].get("region", {})
            area3 = region.get("area3", {}).get("name", "")
            area2 = region.get("area2", {}).get("name", "")
            return area3 or area2 or ""
    except Exception:
        pass
    return ""


async def search_nearby_salons(lat: float, lng: float, radius: int = 1000) -> list[dict]:
    """좌표 반경 내 미용실 검색 (최대 20개, 페이지네이션)"""
    if not NAVER_CLIENT_ID:
        return []

    district = await _get_district_name(lat, lng)
    query = f"{district} 미용실" if district else "미용실"

    headers = {
        "X-Naver-Client-Id": NAVER_CLIENT_ID,
        "X-Naver-Client-Secret": NAVER_CLIENT_SECRET,
    }

    # 네이버 로컬 검색: 1회 최대 5개, 페이지네이션으로 20개까지
    raw_items: list[dict] = []
    async with httpx.AsyncClient(timeout=10) as client:
        for start in range(1, 20, 5):
            params = {"query": query, "display": 5, "start": start, "sort": "comment"}
            resp = await client.get(LOCAL_SEARCH_URL, headers=headers, params=params)
            resp.raise_for_status()
            data = resp.json()
            items = data.get("items", [])
            raw_items.extend(items)
            if len(items) < 5:
                break

    results = []
    seen_ids: set[str] = set()
    for item in raw_items:
        name = _strip_html(item.get("title", ""))
        address = item.get("roadAddress", "") or item.get("address", "")
        if not name:
            continue

        salon_lat = _coord_to_float(item["mapy"])
        salon_lng = _coord_to_float(item["mapx"])

        # 직선 거리 필터 (단위: m) — 동네 검색이므로 2배 여유
        dlat = abs(salon_lat - lat) * 111320
        dlng = abs(salon_lng - lng) * 111320 * 0.75
        dist = (dlat**2 + dlng**2) ** 0.5
        if dist > radius * 2:
            continue

        naver_id = _make_naver_id(name, address)
        if naver_id in seen_ids:
            continue
        seen_ids.add(naver_id)
        search_query = quote(f"{name} {address}")

        results.append({
            "naver_id": naver_id,
            "name": name,
            "address": item.get("address", ""),
            "road_address": address,
            "lat": salon_lat,
            "lng": salon_lng,
            "phone": item.get("telephone", ""),
            "naver_url": f"https://map.naver.com/v5/search/{search_query}",
        })

    return results
