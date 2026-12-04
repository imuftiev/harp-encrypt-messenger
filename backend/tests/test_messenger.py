import asyncio
from base64 import b64decode, b64encode
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit
from uuid import UUID, uuid4

from pwdlib import PasswordHash as LegacyPasswordHash
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

os.environ.setdefault("POSTGRES_PASSWORD", "test-password")
os.environ.setdefault("SECRET_KEY", "isolated-test-key-not-for-deployments")

from app import create_app
from core.db.base import Base
from core.db.session import get_session
from core.dependencies.dependencies import get_message_crypto, get_password_hash
from core.security.encryption.messages import message_context, seal_kuznyechik
from core.security.encrypt_password import PasswordHasher
from model.encryption import Encryption
from model.message import Message
from model.user import User
from model.role import UserRole
from repository.user_repository import UserRepository
from schema.user import UserCreate
from service.user_service import UserService


class LocalSession:
    """Expose the ORM operations used by the app over a temporary SQLite session."""

    def __init__(self, session):
        self.session = session

    def add(self, instance):
        self.session.add(instance)

    async def execute(self, stmt):
        return self.session.execute(stmt)

    async def scalars(self, stmt):
        return self.session.scalars(stmt)

    async def get(self, model, key):
        return self.session.get(model, key)

    async def commit(self):
        self.session.commit()

    async def rollback(self):
        self.session.rollback()


class MessengerTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        keys = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(get_message_crypto(), "directory", Path(keys)))
        self.enterContext(patch.object(PasswordHasher, "rounds", 2))
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)

        @event.listens_for(self.engine, "connect")
        def enforce_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(self.engine)
        self.app = create_app()
        self.app.dependency_overrides[get_session] = self.override_session

    async def override_session(self):
        with Session(self.engine, expire_on_commit=False) as session:
            yield LocalSession(session)

    async def request(self, method, url, expected, body=None, token=None):
        target = urlsplit(url)
        headers = [(b"content-type", b"application/json")] if body is not None else []
        if token:
            headers.append((b"authorization", ("Bearer " + token).encode()))
        scope = {
            "type": "http",
            "method": method,
            "path": target.path,
            "raw_path": target.path.encode(),
            "query_string": target.query.encode(),
            "headers": headers,
            "scheme": "http",
            "root_path": "",
            "server": ("test", 80),
            "client": ("test", 1),
            "asgi": {"version": "3.0", "spec_version": "2.4"},
        }
        incoming = asyncio.Queue()
        incoming.put_nowait({
            "type": "http.request",
            "body": json.dumps(body).encode() if body is not None else b"",
            "more_body": False,
        })
        sent = []

        async def send(message):
            sent.append(message)

        await self.app(scope, incoming.get, send)
        status = next(message["status"] for message in sent if message["type"] == "http.response.start")
        data = b"".join(message.get("body", b"") for message in sent if message["type"] == "http.response.body")
        self.assertEqual(status, expected, f"{method} {url}: {data.decode()}")
        return json.loads(data) if data else None

    async def signup(self, name):
        return await self.request("POST", "/users/signup", 201, {
            "username": name,
            "email": f"{name}@example.com",
            "password": "test-password",
        })

    async def login(self, name):
        result = await self.request("POST", "/auth/login/", 200, {
            "login": name,
            "password": "test-password",
        })
        return result["access_token"]

    async def make_admin(self):
        with Session(self.engine, expire_on_commit=False) as session:
            service = UserService(UserRepository(LocalSession(session)), get_password_hash())
            await service.create(
                UserCreate(username="harp_admin", email="admin@example.com", password="test-password"),
                role=UserRole.ADMIN,
            )
        return await self.login("harp_admin")

    async def history(self, token, username, **params):
        return await self.request(
            "GET", "/messages/?" + urlencode({"username": username, **params}), 200, token=token,
        )

    async def encrypted_request(self, token, receiver, text, client_id=None):
        params = await self.request("GET", "/messages/crypto/parameters", 200, token=token)
        keys = params["kuznyechik"]
        client_id = client_id or uuid4()
        context = message_context(UUID(params["sender_id"]), receiver, client_id)
        ciphertext = seal_kuznyechik(text.encode(), context, b64decode(keys["key"]), b64decode(keys["mac_key"]))
        return {
            "receiver": receiver,
            "client_message_id": str(client_id),
            "encrypt_type": "KUZNYECHIK",
            "ciphertext": b64encode(ciphertext).decode(),
            "key_id": keys["key_id"],
        }

    async def test_roles_and_revocation(self):
        await self.signup("alice")
        regular = await self.login("alice")
        admin = await self.make_admin()
        await self.request("GET", "/admin/users/all", 401)
        await self.request("GET", "/admin/users/all", 403, token=regular)
        await self.request("GET", "/admin/messages", 403, token=regular)
        await self.request("GET", "/users/search?username=alice", 401)

        users = await self.request("GET", "/admin/users/all", 200, token=admin)
        account = next(user for user in users if user["username"] == "alice")
        self.assertEqual(account["role"], "USER")
        self.assertNotIn("password_hash", account)

        role_url = "/admin/users/" + account["user_id"] + "/role"
        await self.request("PATCH", role_url, 403, {"role": "GUEST"}, regular)
        await self.request("PATCH", role_url, 200, {"role": "GUEST"}, admin)
        current = await self.request("GET", "/users/me", 200, token=regular)
        self.assertEqual(current["role"], "GUEST")
        await self.request("GET", "/messages/conversations", 403, token=regular)

        await self.request("PATCH", role_url, 200, {"role": "USER"}, admin)
        current = await self.request("GET", "/users/me", 200, token=regular)
        self.assertEqual(current["role"], "USER")
        await self.request("POST", "/auth/logout/", 204, token=regular)
        await self.request("GET", "/users/me", 401, token=regular)

    async def test_conversation_pagination_and_receipts(self):
        for name in ("alice", "boris", "carol"):
            await self.signup(name)
        alice, boris, carol = [await self.login(name) for name in ("alice", "boris", "carol")]
        result = await self.request("GET", "/users/search?username=boris", 200, token=alice)
        self.assertEqual(result, {"username": "boris"})

        payload = await self.encrypted_request(alice, "boris", "Первое")
        first = await self.request("POST", "/messages/", 201, payload, alice)
        self.assertEqual(first["status"], "stored")
        repeat = await self.request("POST", "/messages/", 201, payload, alice)
        self.assertEqual(first["message_id"], repeat["message_id"])
        with Session(self.engine) as session:
            stored = session.scalars(select(Message)).one()
            self.assertIsNone(stored.message)
            self.assertEqual(stored.ciphertext, payload["ciphertext"])
        changed = await self.encrypted_request(alice, "boris", "Другое", UUID(payload["client_message_id"]))
        await self.request("POST", "/messages/", 409, changed, alice)
        reply = await self.encrypted_request(boris, "alice", "Ответ")
        second = await self.request("POST", "/messages/", 201, reply, boris)
        unknown = await self.encrypted_request(alice, "unknown", "Текст")
        await self.request("POST", "/messages/", 404, unknown, alice)
        blank = await self.encrypted_request(alice, "boris", "   ")
        await self.request("POST", "/messages/", 422, blank, alice)

        admin = await self.make_admin()
        result = await self.request("GET", "/admin/messages?sender=alice", 200, token=admin)
        self.assertEqual(
            [(item["sender"], item["receiver"], item["message"], item["encrypt_type"]) for item in result["items"]],
            [("alice", "boris", "Первое", "KUZNYECHIK")],
        )
        await self.request("GET", "/admin/messages?sender=alice", 403, token=carol)

        inbox = await self.request("GET", "/messages/conversations", 200, token=boris)
        self.assertEqual([(item["username"], item["unread_count"]) for item in inbox], [("alice", 1)])
        newest = await self.history(alice, "boris", limit=1)
        self.assertEqual(newest["items"][0]["message_id"], second["message_id"])
        self.assertEqual(newest["items"][0]["direction"], "incoming")
        older = await self.history(alice, "boris", limit=1, cursor=newest["next_cursor"])
        self.assertEqual(older["items"][0]["message_id"], first["message_id"])
        self.assertEqual(older["items"][0]["message"], "Первое")
        self.assertEqual(older["items"][0]["encrypt_type"], "KUZNYECHIK")
        self.assertIsNone(older["next_cursor"])
        self.assertEqual((await self.history(carol, "alice"))["items"], [])

        for status in ("delivered", "read"):
            await self.request("POST", "/messages/receipts/", 204, {
                "message_ids": [first["message_id"]],
                "status": status,
            }, boris)
            history = await self.history(alice, "boris")
            sent = next(item for item in history["items"] if item["message_id"] == first["message_id"])
            self.assertEqual(sent["status"], status)
            self.assertEqual(sent["direction"], "outgoing")

        inbox = await self.request("GET", "/messages/conversations", 200, token=boris)
        self.assertEqual(inbox[0]["unread_count"], 0)

    async def test_validation_and_credentials(self):
        await self.signup("alice")
        await self.request("POST", "/users/signup", 409, {
            "username": "another",
            "email": "alice@example.com",
            "password": "test-password",
        })
        for login in ("alice", "missing"):
            result = await self.request("POST", "/auth/login/", 401, {
                "login": login,
                "password": "wrong-password",
            })
            self.assertEqual(result["error"]["message"], "Invalid login or password")

    async def test_legacy_account_and_message_are_preserved(self):
        old_hash = LegacyPasswordHash.recommended().hash("test-password")
        with Session(self.engine, expire_on_commit=False) as session:
            repository = UserRepository(LocalSession(session))
            legacy = await repository.create("legacy", "legacy@example.com", old_hash)
            other = await repository.create("recipient", "recipient@example.com", old_hash)
            session.add(Message(
                sender_id=legacy.user_id, receiver_id=other.user_id,
                message="Старое сообщение", encrypt_type=Encryption.STREEBOG,
            ))
            session.commit()
        token = await self.login("legacy")
        page = await self.history(token, "recipient")
        self.assertEqual(page["items"][0]["encrypt_type"], "PLAIN")
        self.assertEqual(page["items"][0]["message"], "Старое сообщение")
        with Session(self.engine) as session:
            user = session.scalar(select(User).where(User.username == "legacy"))
            self.assertTrue(user.password_hash.startswith("$pbkdf2-streebog512$"))
            other = session.scalar(select(User).where(User.username == "recipient"))
            self.assertTrue(other.password_hash.startswith("$argon2id$"))
