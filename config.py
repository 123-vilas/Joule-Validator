# config.py
import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    # SAP HANA Cloud Central
    HANA_CLOUD_URL = os.getenv('SAP_HANA_CLOUD_URL')
    
    # SAP AI Core
    AI_CORE_AUTH_URL = os.getenv('AI_CORE_AUTH_URL')
    AI_CORE_CLIENT_ID = os.getenv('AI_CORE_CLIENT_ID')
    AI_CORE_CLIENT_SECRET = os.getenv('AI_CORE_CLIENT_SECRET')
    AI_CORE_BASE_URL = os.getenv('AI_CORE_BASE_URL')
    AI_CORE_RESOURCE_GROUP = os.getenv('AI_CORE_RESOURCE_GROUP', 'e2etools')
    AI_CORE_DEPLOYMENT_ID = os.getenv('AI_CORE_DEPLOYMENT_ID')
    AI_CORE_MODEL_NAME = os.getenv('AI_CORE_MODEL_NAME')
    
    # Paths
    SCREENSHOT_DIR = 'screenshots'
    RESULTS_DIR = 'results'
    LOG_DIR = 'logs'
    
    # Timeouts (seconds)
    NAVIGATION_TIMEOUT = 30
    ELEMENT_TIMEOUT = 10
    PAGE_LOAD_TIMEOUT = 60

    # Wait times for Joule processing (NEW)
    JOULE_RESPONSE_WAIT = 10      # Wait for Joule to respond
    JOULE_NAVIGATION_WAIT = 8    # Wait for navigation after Joule action
    CONFIRMATION_WAIT = 8        # Wait after sending confirmation