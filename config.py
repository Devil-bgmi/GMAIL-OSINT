# config.py
import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    # Telegram Bot Token
    BOT_TOKEN = os.getenv("BOT_TOKEN")
    
    # Intelbase API Keys
    INTELBASE_API_KEYS = {
        "primary": os.getenv("INTELBASE_API_KEY_1"),
        "secondary": os.getenv("INTELBASE_API_KEY_2", os.getenv("INTELBASE_API_KEY_1"))
    }
    
    # Admin Configuration
    ADMIN_ID = int(os.getenv("ADMIN_ID", 0))
    
    # Database
    DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///users.db")
    
    # Rate Limits
    DAILY_LIMIT_USER = 20
    DAILY_LIMIT_ADMIN = 1000
    
    # Bulk processing
    BULK_MAX_EMAILS = 100
    BULK_DELAY_SECONDS = 0.5
    
    @classmethod
    def validate(cls):
        missing = []
        if not cls.BOT_TOKEN:
            missing.append("BOT_TOKEN")
        if not cls.INTELBASE_API_KEYS["primary"]:
            missing.append("INTELBASE_API_KEY_1")
        if not cls.ADMIN_ID:
            missing.append("ADMIN_ID")
        
        if missing:
            raise ValueError(f"Missing environment variables: {', '.join(missing)}")
        return True