import secrets
import hashlib
from typing import Optional
from passlib.context import CryptContext
from ngoab.auth.database import AuthDatabase

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class AuthService:
    TOKEN_EXPIRY_MINUTES = 60 * 24  # 24 hours

    def __init__(self):
        self.db = AuthDatabase()

    # Password handling 

    def hash_password(self, password: str) -> str:
        return pwd_context.hash(password)

    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        return pwd_context.verify(plain_password, hashed_password)

    # Token utilities 

    def _hash_token(self, token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def create_access_token(self, username: str) -> str:
        raw_token = secrets.token_urlsafe(48)

        token_hash = self._hash_token(raw_token)

        self.db.save_token(
            token_hash,
            username,
            expires_in_minutes=self.TOKEN_EXPIRY_MINUTES
        )

        return raw_token

    def validate_token(self, raw_token: str):
        token_hash = self._hash_token(raw_token)
        return self.db.validate_token(token_hash)

    # Authentication

    def authenticate_user(
        self,
        username: str,
        password: str
    ) -> Optional[str]:
        user_data = self.db.get_user(username)

        if not user_data:
            return None

        if not self.verify_password(password, user_data[1]):
            return None

        return username