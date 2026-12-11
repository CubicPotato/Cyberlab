from flask_httpauth import HTTPBasicAuth, HTTPTokenAuth, MultiAuth
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

basic_auth = HTTPBasicAuth()
token_auth = HTTPTokenAuth(scheme="Bearer")

# Les routes protégées acceptent "Authorization: Basic ..." ou "Authorization: Bearer <jeton>"
auth = MultiAuth(basic_auth, token_auth)
