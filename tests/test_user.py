import unittest

class TestUser(unittest.TestCase):
    def test_user_creation(self):
        user = User(name="John Doe", email="john.doe@example.com", address=Address(street="123 Elm St", city="Springfield", zip_code="62704"))
        self.assertEqual(user.name, "John Doe")
        self.assertEqual(user.email, "john.doe@example.com")
        self.assertEqual(user.address.street, "123 Elm St")
        self.assertEqual(user.address.city, "Springfield")
        self.assertEqual(user.address.zip_code, "62704")

    def test_user_email_validation(self):
        with self.assertRaises(ValueError):
            User(name="John Doe", email="invalid-email.com", address=Address(street="123 Elm St", city="Springfield", zip_code="62704"))