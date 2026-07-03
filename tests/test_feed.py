"""
tests/test_feed.py — Mixtape

Tests for the Friends Listening Now feed logic.
"""

import pytest
from datetime import datetime, timedelta, timezone
from app import create_app, db
from models import User, Song, ListeningEvent, friendships
from services.feed_service import get_friends_listening_now


@pytest.fixture
def app():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    with app.app_context():
        db.create_all()
        yield app
        db.drop_all()


@pytest.fixture
def seed_friends(app):
    """Create two users who are friends, with a shared song."""
    with app.app_context():
        alice = User(username="alice", email="alice@example.com")
        bob = User(username="bob", email="bob@example.com")
        db.session.add_all([alice, bob])
        db.session.flush()

        # Make bob a friend of alice
        db.session.execute(
            friendships.insert().values(user_id=alice.id, friend_id=bob.id)
        )

        song = Song(title="Night Owl", artist="The Insomniacs", shared_by=alice.id)
        db.session.add(song)
        db.session.flush()

        db.session.commit()
        yield {"alice": alice, "bob": bob, "song": song}


def test_friend_listening_recently_appears(app, seed_friends):
    """A friend who listened within the last few minutes should appear."""
    with app.app_context():
        alice_id = seed_friends["alice"].id
        bob_id = seed_friends["bob"].id
        song_id = seed_friends["song"].id

        recent = datetime.now(timezone.utc) - timedelta(minutes=5)
        event = ListeningEvent(user_id=bob_id, song_id=song_id, listened_at=recent)
        db.session.add(event)
        db.session.commit()

        results = get_friends_listening_now(alice_id)
        friend_ids = [r["friend"]["id"] for r in results]
        assert bob_id in friend_ids


def test_friend_listening_two_hours_ago_does_not_appear(app, seed_friends):
    """
    A friend who listened 2 hours ago should NOT appear in Friends Listening Now.
    """
    with app.app_context():
        alice_id = seed_friends["alice"].id
        bob_id = seed_friends["bob"].id
        song_id = seed_friends["song"].id

        two_hours_ago = datetime.now(timezone.utc) - timedelta(hours=2)
        event = ListeningEvent(user_id=bob_id, song_id=song_id, listened_at=two_hours_ago)
        db.session.add(event)
        db.session.commit()

        results = get_friends_listening_now(alice_id)
        friend_ids = [r["friend"]["id"] for r in results]
        assert bob_id not in friend_ids  # Fails: 2 hrs < 24 hr threshold, so bob appears
