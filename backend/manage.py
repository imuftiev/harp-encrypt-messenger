import argparse
import asyncio
from getpass import getpass
from time import perf_counter

from pydantic import ValidationError
from sqlalchemy import delete, select

from core.db.session import SessionFactory, engine
from core.dependencies.dependencies import get_message_crypto, get_password_hash
from core.exception.exceptions import ConflictError
from model.auth_session import AuthSession
from model.mfa import AuthFlow, MfaFactor, PasswordReset
from model.role import UserRole
from model.user import User
from repository.user_repository import UserRepository
from schema.user import UserCreate
from service.user_service import UserService


async def create_admin(data: UserCreate) -> None:
    try:
        async with SessionFactory() as session:
            await UserService(UserRepository(session), get_password_hash()).create(data, UserRole.ADMIN)
    finally:
        await engine.dispose()


async def reset_mfa(username: str) -> bool:
    try:
        async with SessionFactory() as session:
            user = (await session.scalars(
                select(User).where(User.username == username).with_for_update()
            )).one_or_none()
            if user is None:
                return False
            for model in (MfaFactor, AuthFlow, PasswordReset, AuthSession):
                await session.execute(delete(model).where(model.user_id == user.user_id))
            await session.commit()
            return True
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage Harp")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="Create a new administrator account")
    admin.add_argument("username")
    admin.add_argument("email")
    reset = commands.add_parser("reset-mfa", help="Remove an account's MFA factors and revoke sessions")
    reset.add_argument("username")
    commands.add_parser("generate-rsa32k", help="Generate the local 32768-bit RSA key")
    args = parser.parse_args()
    if args.command == "reset-mfa":
        if input(f"Введите имя {args.username} для подтверждения сброса MFA: ") != args.username:
            parser.error("Сброс отменён")
        if not asyncio.run(reset_mfa(args.username)):
            parser.error("Пользователь не найден")
        print("MFA сброшена. При следующем входе потребуется новая настройка.")
        return
    if args.command == "generate-rsa32k":
        print("Generating a 32768-bit RSA key. This can take several minutes or longer.", flush=True)
        try:
            started = perf_counter()
            path = get_message_crypto().generate_rsa()
        except FileExistsError:
            parser.error("An RSA key already exists")
        print(f"RSA key saved to {path}")
        print(f"Key generation time: {perf_counter() - started:.2f} seconds")
        return
    password = getpass("Password: ")
    if password != getpass("Repeat password: "):
        parser.error("Passwords do not match")
    try:
        data = UserCreate(username=args.username, email=args.email, password=password)
        asyncio.run(create_admin(data))
    except ValidationError as error:
        parser.error("; ".join(str(item["loc"][0]) + ": " + item["msg"] for item in error.errors()))
    except ConflictError as error:
        parser.error(error.message)
    print(f"Administrator {data.username} created.")


if __name__ == "__main__":
    main()
