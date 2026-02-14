import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    DB_HOST = os.getenv('DB_HOST', 'localhost')
    DB_PORT = int(os.getenv('DB_PORT', 5432))
    DB_NAME = os.getenv('DB_NAME', 'expenses')
    DB_USER = os.getenv('DB_USER', 'postgres')
    DB_PASSWORD = os.getenv('DB_PASSWORD', 'postgres')
    
    LLM_MODE = os.getenv('LLM_MODE', 'mock')  # 'mock' or 'real'
    LLM_API_URL = os.getenv('LLM_API_URL', 'https://api.openai.com/v1/chat/completions')
    LLM_API_KEY = os.getenv('LLM_API_KEY', '')
    
    POLL_INTERVAL = int(os.getenv('POLL_INTERVAL', 2))  # seconds
    MAX_ATTEMPTS = int(os.getenv('MAX_ATTEMPTS', 5))
