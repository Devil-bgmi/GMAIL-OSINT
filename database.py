# database.py
from sqlalchemy import create_engine, Column, Integer, String, DateTime, Boolean, Text, ForeignKey
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from datetime import datetime
import json

Base = declarative_base()

class User(Base):
    __tablename__ = 'users'
    
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, unique=True, nullable=False)
    username = Column(String(100))
    first_name = Column(String(100))
    last_name = Column(String(100))
    is_verified = Column(Boolean, default=False)
    is_admin = Column(Boolean, default=False)
    terms_accepted = Column(Boolean, default=False)
    verification_requested = Column(DateTime, nullable=True)
    verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_active = Column(DateTime, default=datetime.utcnow)
    daily_limit = Column(Integer, default=20)
    emails_checked_today = Column(Integer, default=0)
    total_checks = Column(Integer, default=0)
    
    searches = relationship("SearchHistory", back_populates="user")

class SearchHistory(Base):
    __tablename__ = 'search_history'
    
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.user_id'))
    email = Column(String(255), nullable=False)
    result = Column(Text)
    timestamp = Column(DateTime, default=datetime.utcnow)
    source = Column(String(50))
    api_used = Column(String(20))
    
    user = relationship("User", back_populates="searches")

class VerificationRequest(Base):
    __tablename__ = 'verification_requests'
    
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False)
    username = Column(String(100))
    message = Column(Text, nullable=True)
    status = Column(String(20), default='pending')
    processed_by = Column(Integer, nullable=True)
    processed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Database:
    def __init__(self, db_url="sqlite:///users.db"):
        self.engine = create_engine(db_url)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
    
    def get_session(self):
        return self.Session()
    
    def add_user(self, user_id, username, first_name, last_name):
        with self.get_session() as session:
            user = session.query(User).filter_by(user_id=user_id).first()
            if not user:
                user = User(
                    user_id=user_id,
                    username=username,
                    first_name=first_name,
                    last_name=last_name
                )
                session.add(user)
                session.commit()
            return user
    
    def get_user(self, user_id):
        with self.get_session() as session:
            return session.query(User).filter_by(user_id=user_id).first()
    
    def update_user(self, user_id, **kwargs):
        with self.get_session() as session:
            user = session.query(User).filter_by(user_id=user_id).first()
            if user:
                for key, value in kwargs.items():
                    setattr(user, key, value)
                session.commit()
            return user
    
    def add_search(self, user_id, email, result, source='single', api_used='primary'):
        with self.get_session() as session:
            search = SearchHistory(
                user_id=user_id,
                email=email,
                result=json.dumps(result) if isinstance(result, dict) else result,
                source=source,
                api_used=api_used
            )
            session.add(search)
            
            user = session.query(User).filter_by(user_id=user_id).first()
            if user:
                user.last_active = datetime.utcnow()
                user.emails_checked_today += 1
                user.total_checks += 1
                session.commit()
            
            return search
    
    def add_verification_request(self, user_id, username, message=None):
        with self.get_session() as session:
            request = VerificationRequest(
                user_id=user_id,
                username=username,
                message=message,
                status='pending'
            )
            session.add(request)
            session.commit()
            return request
    
    def get_pending_verifications(self):
        with self.get_session() as session:
            return session.query(VerificationRequest).filter_by(
                status='pending'
            ).order_by(VerificationRequest.created_at.desc()).all()
    
    def approve_verification(self, user_id, admin_id):
        with self.get_session() as session:
            # Update user
            user = session.query(User).filter_by(user_id=user_id).first()
            if user:
                user.is_verified = True
                user.verified_at = datetime.utcnow()
            
            # Update request
            request = session.query(VerificationRequest).filter_by(
                user_id=user_id,
                status='pending'
            ).first()
            
            if request:
                request.status = 'approved'
                request.processed_by = admin_id
                request.processed_at = datetime.utcnow()
            
            session.commit()
            return True
    
    def reject_verification(self, user_id, admin_id):
        with self.get_session() as session:
            request = session.query(VerificationRequest).filter_by(
                user_id=user_id,
                status='pending'
            ).first()
            
            if request:
                request.status = 'rejected'
                request.processed_by = admin_id
                request.processed_at = datetime.utcnow()
                session.commit()
                return True
            return False
    
    def get_all_searches(self):
        with self.get_session() as session:
            return session.query(SearchHistory).order_by(
                SearchHistory.timestamp.desc()
            ).all()
    
    def get_all_users(self):
        with self.get_session() as session:
            return session.query(User).all()
    
    def reset_daily_counts(self):
        with self.get_session() as session:
            session.query(User).update({User.emails_checked_today: 0})
            session.commit()
            return True