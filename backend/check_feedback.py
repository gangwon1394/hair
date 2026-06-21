from database import SessionLocal
from models import Feedback

db = SessionLocal()
items = db.query(Feedback).order_by(Feedback.created_at.desc()).all()
print(f"피드백 {len(items)}건")
for f in items:
    contact = f" (연락처: {f.contact})" if f.contact else ""
    print(f"\n[{f.created_at}] #{f.id}{contact}\n{f.message}")
db.close()
