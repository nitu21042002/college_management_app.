from flask import Blueprint

from routes.portal import register

bp = Blueprint("student", __name__, url_prefix="/student")
register(bp, "student")
