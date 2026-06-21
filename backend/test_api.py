import asyncio, os, traceback
from dotenv import load_dotenv

load_dotenv()

from database import engine
from models import Base, Salon, Price
from database import SessionLocal

Base.metadata.create_all(bind=engine)

from naver_api import search_nearby_salons


async def main():
    print("=== 네이버 API 검색 테스트 ===")
    salons = await search_nearby_salons(37.5665, 126.9780, 1000)
    print(f"검색 결과: {len(salons)}개")
    for s in salons:
        print(f"  [{s['naver_id'][:8]}] {s['name']} | {s['road_address']}")

    print("\n=== DB 저장 테스트 ===")
    db = SessionLocal()
    try:
        for data in salons:
            existing = db.query(Salon).filter(Salon.naver_id == data["naver_id"]).first()
            if not existing:
                salon = Salon(**data)
                db.add(salon)
                db.commit()
                db.refresh(salon)
                print(f"  저장됨: {salon.name} (id={salon.id})")
            else:
                print(f"  이미 존재: {existing.name} (id={existing.id})")
    except Exception:
        traceback.print_exc()
        db.rollback()
    finally:
        db.close()
    print("완료")


asyncio.run(main())
