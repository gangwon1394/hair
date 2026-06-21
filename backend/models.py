from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from datetime import datetime
from database import Base


class Salon(Base):
    __tablename__ = "salons"

    id = Column(Integer, primary_key=True, index=True)
    naver_id = Column(String, unique=True, index=True)
    name = Column(String, nullable=False)
    address = Column(String)
    road_address = Column(String)
    lat = Column(Float)
    lng = Column(Float)
    phone = Column(String)
    naver_url = Column(String)
    crawled_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    prices = relationship("Price", back_populates="salon", cascade="all, delete-orphan")


class Price(Base):
    __tablename__ = "prices"

    id = Column(Integer, primary_key=True, index=True)
    salon_id = Column(Integer, ForeignKey("salons.id"), nullable=False)
    menu_name = Column(String, nullable=False)
    price = Column(Integer, nullable=False)
    source = Column(String, default="user")  # crawler(레거시) | user
    verified = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    salon = relationship("Salon", back_populates="prices")


class SalonSuggestion(Base):
    __tablename__ = "salon_suggestions"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    address = Column(String, nullable=False)
    phone = Column(String)
    cut_price = Column(Integer, nullable=True)   # 알고 있는 커트 가격
    note = Column(Text)                          # 제보자 메모
    status = Column(String, default="pending")   # pending | approved | rejected
    created_at = Column(DateTime, default=datetime.utcnow)


class Feedback(Base):
    __tablename__ = "feedback"

    id = Column(Integer, primary_key=True, index=True)
    message = Column(Text, nullable=False)
    contact = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)
