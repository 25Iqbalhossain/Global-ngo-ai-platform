from fastapi import Header, HTTPException, Depends
from ngoab.auth.auth_service import AuthService

auth_service = AuthService()

async def get_current_user(authorization: str = Header(None, alias="Authorization")):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid Authorization header. Use: Bearer <token>"
        )
    
    token = authorization.split(" ")[1]
    username = auth_service.validate_token(token)
    
    if not username:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token"
        )
    
    return username