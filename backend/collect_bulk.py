# coding: utf-8
"""
대규모 미용실 데이터 수집
네이버 로컬 검색은 텍스트 기반이므로 동네 이름을 쿼리에 포함해야 함.
예) "역삼동 미용실", "홍대 헤어샵" 등

실행: python collect_bulk.py
"""
import asyncio
import hashlib
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import httpx
from dotenv import load_dotenv
load_dotenv()

from database import SessionLocal
from models import Salon
from urllib.parse import quote

NAVER_CLIENT_ID     = os.getenv("NAVER_CLIENT_ID", "")
NAVER_CLIENT_SECRET = os.getenv("NAVER_CLIENT_SECRET", "")
LOCAL_SEARCH_URL    = "https://openapi.naver.com/v1/search/local.json"

KEYWORDS = ["미용실", "헤어샵", "이발소"]
PAGES    = 10      # 10 × 5 = 50결과/쿼리
SLEEP    = 0.22   # API 호출 간격(초)


# ─── 서울 424개 동(洞) ────────────────────────────────────────────────────────

SEOUL_DONGS = [
    # 강남구
    "역삼동","논현동","청담동","삼성동","대치동","개포동","압구정동","도곡동","일원동","수서동","세곡동",
    # 서초구
    "서초동","방배동","반포동","잠원동","양재동","우면동","내곡동","신원동","염곡동","원지동",
    # 송파구
    "잠실동","가락동","문정동","장지동","거여동","마천동","방이동","오금동","풍납동","암사동","천호동",
    # 강동구
    "강일동","상일동","명일동","고덕동","길동","둔촌동","성내동","천호동",
    # 마포구
    "홍대","합정동","망원동","연남동","서교동","동교동","상수동","신수동","공덕동","아현동","도화동","용강동","대흥동","염리동","노고산동","창전동","토정동","현석동","구수동",
    # 용산구
    "이태원동","한남동","서빙고동","동빙고동","보광동","용산동","원효로","청파동","효창동","후암동",
    # 중구
    "명동","충무로","을지로","신당동","황학동","회현동","장충동","약수동","청구동","다산동","만리동",
    # 종로구
    "인사동","혜화동","창신동","숭인동","명륜동","부암동","평창동","청운동","효자동","통의동","체부동","필운동","누상동","누하동","옥인동",
    # 성동구
    "성수동","왕십리","마장동","사근동","행당동","응봉동","금호동","옥수동","하왕십리동","상왕십리동",
    # 광진구
    "건대입구","자양동","화양동","군자동","광장동","중곡동","능동","구의동","워커힐",
    # 동대문구
    "청량리","회기동","전농동","용두동","신설동","제기동","이문동","휘경동","답십리동",
    # 중랑구
    "상봉동","면목동","망우동","중화동","묵동","신내동",
    # 성북구
    "길음동","미아동","정릉동","석관동","종암동","안암동","보문동","성북동","삼선동","동소문동",
    # 강북구
    "수유동","미아동","번동","우이동",
    # 도봉구
    "쌍문동","방학동","창동","도봉동",
    # 노원구
    "노원역","상계동","중계동","하계동","공릉동","월계동",
    # 은평구
    "연신내","불광동","갈현동","구산동","응암동","녹번동","진관동","신사동",
    # 서대문구
    "신촌","홍제동","홍은동","연희동","북가좌동","남가좌동","천연동","냉천동",
    # 강서구
    "화곡동","방화동","마곡동","가양동","등촌동","발산동","공항동","염창동","신정동",
    # 양천구
    "목동","신정동","신월동",
    # 영등포구
    "여의도","당산동","문래동","영등포동","신길동","대림동","도림동",
    # 동작구
    "사당동","노량진","상도동","흑석동","본동","동작동","신대방동",
    # 관악구
    "신림동","봉천동","남현동",
    # 금천구
    "가산동","독산동","시흥동",
    # 구로구
    "신도림","구로동","개봉동","오류동","고척동","항동",
]

# ─── 전국 주요 지역 ───────────────────────────────────────────────────────────

OTHER_AREAS = [
    # 부산
    "부산 서면","부산 해운대","부산 남포동","부산 중구","부산 동래","부산 수영구","부산 금정구",
    "부산 사상구","부산 강서구","부산 기장군","부산 북구","부산 동구","부산 영도구",
    "부산 연제구","부산 사하구","부산 진구",
    # 인천
    "인천 부평","인천 송도","인천 구월동","인천 계양","인천 서구","인천 남동구",
    "인천 연수구","인천 중구","인천 동구","인천 강화군",
    # 대구
    "대구 중구","대구 서구","대구 동구","대구 수성구","대구 달서구","대구 북구","대구 달성군",
    "대구 반월당","대구 동성로",
    # 대전
    "대전 중구","대전 유성구","대전 동구","대전 서구","대전 대덕구",
    "대전 둔산동","대전 노은동",
    # 광주
    "광주 동구","광주 북구","광주 남구","광주 서구","광주 광산구",
    "광주 충장로","광주 상무지구",
    # 울산
    "울산 남구","울산 동구","울산 중구","울산 북구","울산 울주군",
    # 세종
    "세종시 아름동","세종시 소담동","세종시 나성동",
    # 경기
    "수원 팔달구","수원 영통구","수원 장안구","수원 권선구",
    "성남 분당","성남 수정구","성남 중원구",
    "고양 일산","고양 덕양구",
    "용인 기흥","용인 수지","용인 처인구",
    "부천 중동","부천 상동","부천 소사구",
    "안산 상록구","안산 단원구",
    "안양 만안구","안양 동안구",
    "화성 동탄","화성 봉담",
    "남양주","평택","시흥","파주","의정부","하남","광명","김포","군포","오산","이천","안성","광주시",
    # 강원
    "춘천","원주","강릉","속초","삼척","동해","태백",
    # 충북
    "청주 흥덕구","청주 상당구","충주","제천",
    # 충남
    "천안 서북구","천안 동남구","아산","공주","논산","당진",
    # 전북
    "전주 완산구","전주 덕진구","익산","군산","정읍","남원",
    # 전남
    "여수","순천","목포","나주","광양",
    # 경북
    "포항 북구","포항 남구","경주","구미","안동","경산","김천","영주",
    # 경남
    "창원 성산구","창원 의창구","창원 마산합포구","진주","통영","거제","김해","양산",
    # 제주
    "제주시 연동","제주시 노형동","서귀포 중앙동","제주시 이도동",
]


# ─── 헬퍼 ──────────────────────────────────────────────────────────────────────

def _strip(text):
    return re.sub(r"<[^>]+>", "", text)

def _id(name, addr):
    return hashlib.md5(f"{name}|{addr}".encode()).hexdigest()

def _coord(v):
    return int(v) / 1e7


# ─── API 검색 ──────────────────────────────────────────────────────────────────

async def search_query(client, query):
    headers = {
        "X-Naver-Client-Id": NAVER_CLIENT_ID,
        "X-Naver-Client-Secret": NAVER_CLIENT_SECRET,
    }
    items = []
    for start in range(1, PAGES * 5, 5):
        try:
            r = await client.get(
                LOCAL_SEARCH_URL,
                headers=headers,
                params={"query": query, "display": 5, "start": start, "sort": "comment"},
                timeout=10,
            )
            batch = r.json().get("items", [])
            items.extend(batch)
            if len(batch) < 5:
                break
            await asyncio.sleep(SLEEP)
        except Exception:
            await asyncio.sleep(1)
            break
    return items


async def collect_area(client, area, db, seen):
    added = 0
    for kw in KEYWORDS:
        query = f"{area} {kw}"
        items = await search_query(client, query)
        for item in items:
            name = _strip(item.get("title", ""))
            addr = item.get("roadAddress", "") or item.get("address", "")
            if not name or not addr:
                continue
            nid = _id(name, addr)
            if nid in seen:
                continue
            seen.add(nid)
            existing = db.query(Salon).filter(Salon.naver_id == nid).first()
            if existing:
                continue
            db.add(Salon(
                naver_id=nid, name=name,
                address=item.get("address", ""),
                road_address=addr,
                lat=_coord(item["mapy"]),
                lng=_coord(item["mapx"]),
                phone=item.get("telephone", ""),
                naver_url=f"https://map.naver.com/v5/search/{quote(f'{name} {addr}')}",
            ))
            added += 1
        if added:
            db.commit()
    return added


# ─── 메인 ──────────────────────────────────────────────────────────────────────

async def main():
    if not NAVER_CLIENT_ID:
        print("NAVER_CLIENT_ID not set. Check .env file.")
        return

    db = SessionLocal()
    before = db.query(Salon).count()
    seen = set(r[0] for r in db.query(Salon.naver_id).all())

    # 서울 동이름은 "역삼동 미용실" 형태로 → 지역 특화 결과
    # 기타 지역은 "부산 서면 미용실" 형태
    all_areas = SEOUL_DONGS + OTHER_AREAS
    total = len(all_areas)
    total_added = 0
    start_ts = time.time()

    print(f"Current DB: {before} salons")
    print(f"Searching {total} areas x {len(KEYWORDS)} keywords x {PAGES} pages\n")

    async with httpx.AsyncClient() as client:
        for i, area in enumerate(all_areas, 1):
            added = await collect_area(client, area, db, seen)
            total_added += added
            current = before + total_added

            elapsed = time.time() - start_ts
            eta = (elapsed / i) * (total - i) if i > 0 else 0
            pct = i * 100 // total
            line = (
                f"\r[{pct:3d}%] {i}/{total}  area:{area:<12}  "
                f"+new:{total_added}  total:{current}  "
                f"ETA:{int(eta//60)}m{int(eta%60)}s  "
            )
            sys.stdout.write(line)
            sys.stdout.flush()

    db.close()
    elapsed = time.time() - start_ts
    after = before + total_added
    print(f"\n\n{'='*55}")
    print(f"Done in {int(elapsed//60)}min {int(elapsed%60)}sec")
    print(f"  Before: {before}  After: {after}  Added: {total_added}")


if __name__ == "__main__":
    asyncio.run(main())
