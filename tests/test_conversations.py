import pytest

from tronclass.conversations import ConversationRepository, ConversationConflict, ConversationError


def test_rooms_restore_history_focus_and_records_without_crossing_scope(tmp_path):
    path = tmp_path / "chat.db"
    repo = ConversationRepository(path, "source", "student")
    first = repo.create("作業")
    second = repo.create("規劃")
    focus = {"candidates": [{"type": "assignment", "course_id": "C02", "entity_id": "C02-HW2"}], "confirmed": True}
    repo.append(first["id"], 0, "作業二", "哪門課？", {"result": {"answer": "哪門課？"}}, focus)
    restored = ConversationRepository(path, "source", "student").load(first["id"])
    assert [m["content"] for m in restored["messages"]] == ["作業二", "哪門課？"]
    assert restored["focus"] == focus and len(restored["records"]) == 1
    assert repo.load(second["id"])["messages"] == []
    repo.rename(first["id"], "作業成績")
    assert repo.load(first["id"])["name"] == "作業成績"
    for other in (ConversationRepository(path, "other-source", "student"),
                  ConversationRepository(path, "source", "other-student")):
        assert other.list_rooms() == []
        with pytest.raises(ConversationError):
            other.load(first["id"])
        with pytest.raises(ConversationError):
            other.delete(first["id"], restored["revision"])


def test_stale_append_and_deleted_room_cannot_overwrite_or_resurrect(tmp_path):
    repo = ConversationRepository(tmp_path / "chat.db", "source", "student")
    room = repo.create("作業")
    repo.append(room["id"], 0, "q", "a", {}, {})
    with pytest.raises(ConversationConflict):
        repo.append(room["id"], 0, "stale", "stale", {}, {})
    with pytest.raises(ConversationConflict):
        repo.clear(room["id"], 0)
    assert len(repo.load(room["id"])["messages"]) == 2
    repo.clear(room["id"], 1)
    cleared = repo.load(room["id"])
    assert cleared["messages"] == [] and cleared["focus"] == {} and cleared["records"] == []
    repo.delete(room["id"], cleared["revision"])
    with pytest.raises(ConversationError):
        repo.append(room["id"], cleared["revision"], "q", "a", {}, {})
    assert repo.list_rooms() == []


def test_failed_transaction_keeps_complete_previous_turn(tmp_path):
    repo = ConversationRepository(tmp_path / "chat.db", "source", "student")
    room = repo.create("作業")
    with pytest.raises((TypeError, ValueError)):
        repo.append(room["id"], 0, "q", "a", {"invalid": object()}, {})
    assert repo.load(room["id"])["messages"] == []
    assert repo.load(room["id"])["revision"] == 0


def test_last_selected_room_is_remembered_and_delete_selects_a_survivor(tmp_path):
    repo = ConversationRepository(tmp_path / "chat.db", "source", "student")
    first, second = repo.create("一"), repo.create("二")
    repo.select(first["id"])
    assert ConversationRepository(tmp_path / "chat.db", "source", "student").last_room() == first["id"]
    repo.delete(first["id"], 0)
    assert repo.last_room() == second["id"]
