from pydantic import BaseModel

class AddressSchema(BaseModel):
    street: str
    city: str
    zip_code: str

class UserSchema(BaseModel):
    name: str
    email: str
    address: AddressSchema