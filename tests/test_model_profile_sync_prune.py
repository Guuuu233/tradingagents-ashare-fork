"""Syncing the fetched gateway model list must prune profiles the gateway no
longer lists (2026-12-02: the role picker had accumulated 1,034 entries), while
never touching profiles that are still in use."""
from uuid import uuid4

from api.database import Base, ModelProfileDB, ProviderDB, RoleBindingDB, UserDB
from api.services.role_routing_service import sync_model_profiles_from_names

GATEWAY = "http://127.0.0.1:3425/v1"


def _make_session():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    return sessionmaker(autocommit=False, autoflush=False, bind=engine)()


def _provider(db, user_id, base_url=GATEWAY):
    pid = uuid4().hex
    db.add(
        ProviderDB(
            id=pid, user_id=user_id, provider_type="openai", base_url=base_url,
            display_name="默认厂商 (openai)", enabled=True,
        )
    )
    return pid


def _profile(db, user_id, provider_id, name, display=None, tier=None, is_default=False):
    pid = uuid4().hex
    db.add(
        ModelProfileDB(
            id=pid, user_id=user_id, provider_id=provider_id, model_name=name,
            display_name=display or name, tier=tier, is_default=is_default,
        )
    )
    return pid


def _seed():
    db = _make_session()
    user_id = uuid4().hex
    db.add(UserDB(id=user_id, email=f"{user_id}@test.local"))
    main = _provider(db, user_id)
    twin = _provider(db, user_id, base_url=GATEWAY + "/")  # same gateway, trailing slash
    other = _provider(db, user_id, base_url="http://other-gateway.local/v1")
    ids = {
        "listed": _profile(db, user_id, main, "gpt-5.5"),
        "stale": _profile(db, user_id, main, "old-model-2025"),
        "stale_on_twin": _profile(db, user_id, twin, "gemini-3.5-flash-low", display="常规模型 (gemini-3.5-flash-low)"),
        "tier_unlisted": _profile(db, user_id, main, "tier-model", display="推理模型 (tier-model)", tier="deep"),
        "default_unlisted": _profile(db, user_id, main, "default-model", is_default=True),
        "bound_unlisted": _profile(db, user_id, main, "bound-model"),
        "other_gateway": _profile(db, user_id, other, "other-only-model"),
        "dup_labelled": _profile(db, user_id, main, "claude-opus-4-8", display="推理模型 (claude-opus-4-8)"),
        "dup_plain": _profile(db, user_id, main, "claude-opus-4-8"),
    }
    db.add(
        RoleBindingDB(
            id=uuid4().hex, user_id=user_id, target_type="role",
            target_key="bull_researcher", model_profile_id=ids["bound_unlisted"],
        )
    )
    db.commit()
    return db, user_id, main, ids


def _remaining_ids(db, user_id):
    return {p.id for p in db.query(ModelProfileDB).filter(ModelProfileDB.user_id == user_id).all()}


def test_sync_prunes_unlisted_and_keeps_in_use_profiles():
    db, user_id, main, ids = _seed()

    result = sync_model_profiles_from_names(db, user_id, ["gpt-5.5", " claude-opus-4-8 ", "new-model"], main)

    remaining = _remaining_ids(db, user_id)
    assert ids["listed"] in remaining
    assert ids["stale"] not in remaining
    assert ids["stale_on_twin"] not in remaining
    assert ids["tier_unlisted"] in remaining
    assert ids["default_unlisted"] in remaining
    assert ids["bound_unlisted"] in remaining
    assert ids["other_gateway"] in remaining
    assert ids["dup_plain"] in remaining
    assert ids["dup_labelled"] not in remaining
    names = sorted(p["model_name"] for p in result)
    assert names == sorted(
        ["gpt-5.5", "claude-opus-4-8", "new-model", "tier-model", "default-model", "bound-model", "other-only-model"]
    )


def test_sync_with_empty_list_never_prunes():
    db, user_id, main, ids = _seed()

    sync_model_profiles_from_names(db, user_id, ["", "   "], main)

    assert _remaining_ids(db, user_id) == set(ids.values())


def test_sync_without_provider_id_uses_first_enabled_provider_and_prunes():
    db, user_id, _main, ids = _seed()

    sync_model_profiles_from_names(db, user_id, ["gpt-5.5"])

    remaining = _remaining_ids(db, user_id)
    assert ids["stale"] not in remaining
    assert ids["listed"] in remaining
    assert ids["bound_unlisted"] in remaining
