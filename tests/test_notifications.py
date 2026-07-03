"""
tests/test_notifications.py — Mixtape

Tests for notification creation logic.
"""

import pytest
from app import create_app, db
from models import User, Song, Notification
from services.notification_service import rate_song, get_notifications


@pytest.fixture
def app():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    with app.app_context():
        db.create_all()
        yield app
        db.drop_all()


@pytest.fixture
def seed_users_and_song(app):
    """Create a sharer and a rater, with a song shared by the sharer."""
    with app.app_context():
        sharer = User(username="sharer", email="sharer@example.com")
        rater = User(username="rater", email="rater@example.com")
        db.session.add_all([sharer, rater])
        db.session.flush()

        song = Song(title="Golden Hour", artist="Solo Artist", shared_by=sharer.id)
        db.session.add(song)
        db.session.commit()
        yield {"sharer": sharer, "rater": rater, "song": song}


def test_rating_a_song_notifies_the_sharer(app, seed_users_and_song):
    """
    When a user rates a song, the person who shared that song should
    receive a 'song_rated' notification.
    """
    with app.app_context():
        sharer_id = seed_users_and_song["sharer"].id
        rater_id = seed_users_and_song["rater"].id
        song_id = seed_users_and_song["song"].id

        rate_song(user_id=rater_id, song_id=song_id, score=5)

        notifications = get_notifications(sharer_id)
        types = [n["type"] for n in notifications]
        assert "song_rated" in types  # Fails: rate_song() never creates a notification


def test_rating_own_song_does_not_notify_yourself(app, seed_users_and_song):
    """Ratring your own song should not generate a notification for yourself."""
    with app.app_context():
        sharer_id = seed_users_and_song["sharer"].id
        song_id = seed_users_and_song["song"].id

        rate_song(user_id=sharer_id, song_id=song_id, score=4)

        notifications = get_notifications(sharer_id)
        assert notifications == []  # No self-notification expected
