import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2 import pool
import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from config import Config
from logger import logger

class Database:
    _connection_pool = None
    
    @classmethod
    def get_pool(cls):
        if cls._connection_pool is None:
            try:
                cls._connection_pool = psycopg2.pool.ThreadedConnectionPool(
                    1, 20,
                    host=Config.DB_HOST,
                    port=Config.DB_PORT,
                    database=Config.DB_NAME,
                    user=Config.DB_USER,
                    password=Config.DB_PASSWORD
                )
                logger.info("Database connection pool created")
            except Exception as e:
                logger.error("Error creating connection pool", e)
                raise
        return cls._connection_pool
    
    @classmethod
    def get_connection(cls):
        return cls.get_pool().getconn()
    
    @classmethod
    def return_connection(cls, conn):
        cls.get_pool().putconn(conn)
    
    @classmethod
    def close_all(cls):
        if cls._connection_pool:
            cls._connection_pool.closeall()
