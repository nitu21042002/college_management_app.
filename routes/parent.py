from flask import Blueprint

from routes.portal import register

bp = Blueprint("parent", __name__, url_prefix="/parent")
register(bp, "parent")
