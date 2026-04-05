class AddressContract:
    street: str
    city: str
    zip_code: str

class UserContract:
    name: str
    email: str
    address: AddressContract