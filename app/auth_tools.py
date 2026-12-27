import getpass

from app.authentication import hash_password


def main():
    password = getpass.getpass("New administrator password (minimum 12 characters): ")
    confirmation = getpass.getpass("Confirm password: ")
    if password != confirmation:
        raise SystemExit("Passwords do not match.")
    if len(password) < 12:
        raise SystemExit("Password must be at least 12 characters long.")
    print(hash_password(password))


if __name__ == "__main__":
    main()
