from flask_sqlalchemy import SQLAlchemy
from flask_apscheduler import APScheduler
from flask_cors import CORS
from flask_jwt_extended import JWTManager

db = SQLAlchemy()
scheduler = APScheduler()
cors = CORS()
jwt = JWTManager()
