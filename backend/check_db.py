from database import SessionLocal
from models import Salon, Price
db = SessionLocal()
price_count = db.query(Price).count()
salons_with_prices = db.query(Salon).join(Price).distinct().count()
print(f"가격 데이터 수: {price_count}")
print(f"가격 있는 미용실: {salons_with_prices}개")
prices = db.query(Price).limit(15).all()
for p in prices:
    salon = db.query(Salon).filter(Salon.id == p.salon_id).first()
    name = salon.name if salon else "?"
    print(f"  [{name}] {p.menu_name}: {p.price}원")
db.close()
