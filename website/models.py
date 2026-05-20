from .import db
from flask_login import UserMixin
from sqlalchemy.sql import func

class User(db.Model,UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True)
    username = db.Column(db.String(150), unique=True)
    password = db.Column(db.String(150))
    date_created = db.Column(db.DateTime(timezone=True), default=func.now())

class TakeoverFinding(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    domain = db.Column(db.String(255))
    subdomain = db.Column(db.String(255))
    signature = db.Column(db.String(255))
    info = db.Column(db.Text)
    confidence = db.Column(db.String(50))
    more_info_url = db.Column(db.String(500))
    created_at = db.Column(db.DateTime(timezone=True), default=func.now())
