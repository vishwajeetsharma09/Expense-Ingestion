import logging
import sys
from datetime import datetime

class Logger:
    def __init__(self):
        logging.basicConfig(
            level=logging.INFO,
            format='[%(levelname)s] %(asctime)s %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S',
            handlers=[
                logging.StreamHandler(sys.stdout)
            ]
        )
        self.logger = logging.getLogger(__name__)
    
    def info(self, message, meta=None):
        if meta:
            self.logger.info(f"{message} {meta}")
        else:
            self.logger.info(message)
    
    def error(self, message, error=None):
        if error:
            self.logger.error(f"{message} {error}")
        else:
            self.logger.error(message)
    
    def warn(self, message, meta=None):
        if meta:
            self.logger.warning(f"{message} {meta}")
        else:
            self.logger.warning(message)
    
    def debug(self, message, meta=None):
        if meta:
            self.logger.debug(f"{message} {meta}")
        else:
            self.logger.debug(message)

logger = Logger()
