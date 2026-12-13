from getpass import getpass
from werkzeug.security import generate_password_hash
from db import get_connection

name = input("Full name: ")
email = input("Email: ").strip().lower()
password = getpass("Password: ")


conn = get_connection()
conn.cursor().execute(
      """INSERT INTO Users (RoleID, FullName, Email, PasswordHash)
      SELECT RoleID, ?, ?, ? FROM Roles WHERE RoleName = 'Administrator'""", (name, email, generate_password_hash(password)))
conn.commit()
conn.close()
print(f"Admin user {name} created successfully.")
